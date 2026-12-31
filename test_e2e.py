"""End-to-end controller tests with synthetic commands; no external services."""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import run_labs as m


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        for name in ('logs', 'junit', 'evidence', 'artifacts'):
            (self.out / name).mkdir()
        self.args = argparse.Namespace(config=None, repo_url=m.DEFAULT_REPO, ref=None, route='auto',
                                       timeout=10, setup_timeout=10, kube_context=None)
        self.r = m.EndToEndRunner(self.args, self.out)
        self.r.code.mkdir(parents=True)

    def spec(self, name, shell='true', **kw):
        return dict(id='C01.1.'+name, lab='C01.1', shell=shell, cwd='', requires=[], deps=[], when='always', **kw)

    def test_plan_inventories_all_23_and_every_lab_has_evidence_gate(self):
        plan = m.build_workflow()
        self.assertGreater(len(plan), 100)
        self.assertEqual(len({s['lab'] for s in plan if s['lab'] != 'PLATFORM'}), 23)
        self.assertEqual(len({s['id'] for s in plan}), len(plan))
        for lab, *_ in m.LABS:
            self.assertEqual(sum(s['id'] == lab+'.evidence-check' for s in plan), 1)

    def test_topological_order_includes_final_evidence_checks(self):
        plan = m.build_workflow()
        done = set()
        for s in plan:
            self.assertTrue(set(s.get('deps', []) + s.get('after', [])) <= done, s['id'])
            done.add(s['id'])

    def test_all_shell_recipes_parse_and_helper_python_compiles(self):
        compile(m.HELPER_SOURCE, 'runner_helpers.py', 'exec')
        for s in m.build_workflow():
            p = subprocess.run(['bash', '-n'], input=m.SHELL_PREAMBLE+'\n'+s['shell'], text=True, capture_output=True)
            self.assertEqual(p.returncode, 0, s['id']+': '+p.stderr)

    def test_missing_inputs_report_without_executing_command(self):
        spec = self.spec('missing', shell='touch should-not-exist')
        spec['requires'] = ['value:NOT_SUPPLIED']
        self.r.workflow = [spec]
        with redirect_stdout(io.StringIO()): self.r.execute_workflow(True)
        self.assertEqual(self.r.workflow_results[spec['id']]['status'], 'MISSING_PREREQUISITE')
        self.assertFalse((self.r.code/'should-not-exist').exists())

    def test_failure_blocks_dependent_but_independent_step_runs(self):
        a = self.spec('bad', shell='exit 7')
        b = self.spec('dependent'); b['deps'] = [a['id']]
        c = self.spec('independent', shell='echo still-running')
        self.r.workflow = [a, b, c]
        with redirect_stdout(io.StringIO()): self.r.execute_workflow(True)
        self.assertEqual([self.r.workflow_results[s['id']]['status'] for s in [a,b,c]], ['FAILED','BLOCKED','PASSED'])
        xml = ET.parse(self.out/'junit.xml')
        self.assertEqual(len(xml.findall('.//failure')), 1)
        self.assertEqual(len(xml.findall('.//skipped')), 1)

    def test_setup_failure_still_accounts_for_every_step(self):
        self.r.workflow = [self.spec('one'), self.spec('two')]
        self.r.execute_workflow(False)
        self.assertEqual(len(self.r.workflow_results), 2)
        self.assertTrue(all(v['status']=='BLOCKED' for v in self.r.workflow_results.values()))

    def test_cpu_profile_skips_gpu_even_when_advertised(self):
        self.r.capabilities = {'local_gpu': {'ok': True}, 'gpu_nodes': [{'allocatable':'2'}]}
        self.args.route = 'cpu'
        self.assertFalse(self.r.selected(dict(when='local-gpu')))
        self.assertFalse(self.r.selected(dict(when='cluster-gpu')))
        self.assertTrue(self.r.selected(dict(when='no-local-gpu')))

    def test_cpu_pass_cannot_hide_required_missing_cluster_step(self):
        a,b=self.spec('local'),self.spec('cluster')
        self.r.workflow=[a,b]
        self.r.workflow_results={a['id']:{'status':'PASSED','label':a['id']},b['id']:{'status':'MISSING_PREREQUISITE','label':b['id']}}
        self.assertEqual(self.r.summaries()[0]['full_lab_status'],'INCOMPLETE')

    def test_completed_route_requires_all_selected_gates(self):
        a,b=self.spec('local'),self.spec('gpu',when_unused=True)
        b.pop('when_unused');b['when']='local-gpu'
        self.r.workflow=[a,b]
        self.r.workflow_results={a['id']:{'status':'PASSED','label':a['id']},b['id']:{'status':'SKIPPED','label':b['id']}}
        self.assertEqual(self.r.summaries()[0]['full_lab_status'],'COMPLETED_SELECTED_ROUTE')

    def test_semantic_gpu_ladder_check_rejects_cpu_fallback(self):
        helper=self.out/'helper.py';helper.write_text(m.HELPER_SOURCE)
        data=self.out/'ladder.json';data.write_text(json.dumps({'lanes':[{'ep':'CPU','active_providers':['CPUExecutionProvider']}]}))
        p=subprocess.run([sys.executable,str(helper),'verify-gpu-ladder',str(data)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('CUDA did not execute',p.stderr)

    def test_real_endpoint_check_rejects_mock(self):
        self.r.env['LLM_URL']='http://localhost:8000/v1'
        context=unittest.mock.MagicMock()
        context.__enter__.return_value.read.return_value=b'{"data":[{"id":"mock"}]}'
        with patch('run_labs.urllib.request.urlopen',return_value=context):
            missing=self.r.prerequisites(dict(requires=['endpoint:LLM_URL']))
        self.assertTrue(any('mock' in x for x in missing))

    def test_config_cannot_redirect_kubeconfig_or_controller_paths(self):
        cfg=self.out/'bad.json';cfg.write_text(json.dumps({'values':{'KUBECONFIG':'some-other-cluster'}}))
        self.args.config=cfg
        with self.assertRaises(ValueError):m.EndToEndRunner(self.args,self.out)

    def test_unknown_site_override_rejected(self):
        cfg=self.out/'bad.json';cfg.write_text(json.dumps({'values':{},'overrides':{'not-a-step':{'shell':'true'}}}))
        self.args.config=cfg
        with self.assertRaises(ValueError):m.EndToEndRunner(self.args,self.out)

    def test_reports_escape_external_error_text(self):
        self.r.workflow=[]
        self.r.steps=[dict(lab='TEST',label='<script>alert(1)</script>',status='ERROR',message='<img src=x>',seconds=0,log='')]
        self.r.write_report()
        text=(self.out/'report.html').read_text()
        self.assertIn('&lt;script&gt;',text);self.assertNotIn('<script>alert',text)


if __name__=='__main__':unittest.main()
