"""Lab selection, generated dependencies, CUDA regression and scoped setup checks."""
import argparse
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import run_labs as m
import setup_labs as setup
import lab_selection as selection
import verify_platform
from cluster_support import cpu_agent_command


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.catalog=[row[0] for row in m.LABS]
        self.graph=selection.dependency_graph(m.build_workflow())
        self.env=patch.dict(os.environ,dict(os.environ),clear=True)
        self.env.start();self.addCleanup(self.env.stop)

    def make_runner(self, labs, suffix='out'):
        out=self.root/suffix;out.mkdir()
        for name in ('logs','junit','evidence','artifacts'):(out/name).mkdir()
        args=argparse.Namespace(config=None,repo_url=m.DEFAULT_REPO,ref=None,route='cpu',
                                timeout=10,setup_timeout=10,kube_context=None,lab=labs)
        r=m.EndToEndRunner(args,out)
        r.code.mkdir(parents=True)
        return r

    def test_every_lab_has_complete_transitive_closure_and_its_evidence_gate(self):
        for lab in self.catalog:
            plan=selection.select_workflow(self.graph,[lab]);known={s['id'] for s in plan}
            self.assertIn(lab+'.evidence-check',known)
            for s in plan:
                self.assertTrue(set(s.get('deps',[])+s.get('after',[]))<=known,(lab,s['id']))
                for group in s.get('needs_one',[]):self.assertTrue(set(group)<=known)
            other_gates=[s['id'] for s in plan if s['id'].endswith('.evidence-check') and s['lab']!=lab]
            self.assertEqual(other_gates,[])

    def test_every_scoped_plan_has_prerequisites_before_consumers(self):
        for lab in self.catalog:
            done=set()
            for s in selection.select_workflow(self.graph,[lab]):
                refs=s.get('deps',[])+s.get('after',[])+[d for g in s.get('needs_one',[]) for d in g]
                self.assertTrue(set(refs)<=done,(lab,s['id'],refs-done if isinstance(refs,set) else refs))
                done.add(s['id'])

    def test_lab1_contains_only_its_runtime_and_platform_setup(self):
        r=self.make_runner(['C01.1'])
        self.assertEqual(len(r.workflow),7)
        self.assertEqual({s['lab'] for s in r.workflow},{'C01.1','PLATFORM'})
        self.assertFalse(r.scope['feast'])
        self.assertNotIn('PLATFORM.ray-dependencies',{s['id'] for s in r.workflow})
        self.assertNotIn('trtexec',r.scope['tools'])
        self.assertNotIn('APPROVER',setup.required_inputs(r.workflow))

    def test_standalone_serving_generates_its_model(self):
        r=self.make_runner(['C05.1'])
        ids={s['id'] for s in r.workflow}
        self.assertIn(selection.MODEL_PRODUCER,ids)
        self.assertIn('C03.1.distributed-training-and-recovery',ids)
        self.assertIn('PLATFORM.ray-dependencies',ids)
        self.assertIn('PLATFORM.course-image',ids)
        self.assertNotIn('C03.2.real-llm-judge',ids)

    def test_every_model_file_consumer_gets_model_producer(self):
        for lab in self.catalog:
            plan=selection.select_workflow(self.graph,[lab]);ids={s['id'] for s in plan}
            if any(any(r.startswith('file:$CODE/artifacts/candidates/baseline/') for r in s['requires']) for s in plan):
                self.assertIn(selection.MODEL_PRODUCER,ids)

    def test_cpu_only_lab_does_not_require_docker_or_cluster(self):
        r=self.make_runner(['C02.2'])
        self.assertFalse(r.scope['docker']);self.assertFalse(r.scope['cluster'])
        self.assertEqual({s['lab'] for s in r.workflow},{'C02.2'})

    def test_feast_included_only_when_needed(self):
        for lab in ('C02.1','C10.2','X3'):
            self.assertTrue(selection.scope_needs(selection.select_workflow(self.graph,[lab]))['feast'])
        self.assertFalse(selection.scope_needs(selection.select_workflow(self.graph,['C01.1']))['feast'])

    def test_multiple_lab_selection_is_deduplicated(self):
        targets=selection.normalized_labs(['c01.1','C05.1','C01.1'],self.catalog)
        plan=selection.select_workflow(self.graph,targets)
        self.assertEqual(targets,['C01.1','C05.1'])
        self.assertEqual(len(plan),len({s['id'] for s in plan}))
        self.assertEqual(sum(s['id']=='PLATFORM.bootstrap' for s in plan),1)

    def test_all_keeps_all_114_workflows(self):
        all_labs=selection.normalized_labs(['ALL'],self.catalog)
        plan=selection.select_workflow(self.graph,all_labs)
        self.assertEqual(len(plan),114)
        self.assertEqual({s['id'] for s in plan},{s['id'] for s in m.build_workflow()})

    def test_invalid_or_ambiguous_selection_rejected_before_setup(self):
        with patch.object(setup.Assistant,'initialize',side_effect=AssertionError('no installation')),patch('sys.stderr',new_callable=io.StringIO):
            for argv in (['--lab','C99.1'],['--lab','all','--lab','C01.1']):
                with self.assertRaises(SystemExit) as e:m.main(argv)
                self.assertEqual(e.exception.code,2)

    def test_list_and_scoped_plan_never_probe_or_install(self):
        with patch.object(setup.Assistant,'initialize',side_effect=AssertionError('no install')), \
             patch('run_labs.subprocess.Popen',side_effect=AssertionError('no subprocess')), \
             patch('setup_labs.fetch',side_effect=AssertionError('no download')),redirect_stdout(io.StringIO()):
            self.assertEqual(m.main(['--list-labs']),0)
            self.assertEqual(m.main(['--lab','C01.1','--setup-plan']),0)
            self.assertEqual(m.main(['--lab','C05.1','--plan','--work-dir',str(self.root/'plans')]),0)
        report=json.loads(next((self.root/'plans').glob('*/report.json')).read_text())
        self.assertEqual(report['metadata']['requested_labs'],['C05.1'])
        self.assertEqual({l['lab'] for l in report['labs']},{'C05.1','C03.1'})

    def test_prerequisite_lab_is_never_claimed_complete(self):
        r=self.make_runner(['C05.1'])
        r.workflow_results={s['id']:{'status':'PASSED','label':s['id']} for s in r.workflow}
        rows={s['lab']:s for s in r.summaries()}
        self.assertEqual(rows['C05.1']['full_lab_status'],'COMPLETED_SELECTED_ROUTE')
        self.assertEqual(rows['C03.1']['full_lab_status'],'PREREQUISITE_ONLY')

    def test_publish_probe_requires_one_actual_runtime_success(self):
        r=self.make_runner(['C01.1'])
        def spec(name,when='always',shell='true',**kw):
            return dict(id=name,lab='C01.1',when=when,shell=shell,cwd='',requires=[],deps=[],**kw)
        r.workflow=[spec('cpu','no-local-gpu'),spec('gpu','local-gpu'),spec('publish',needs_one=[['cpu','gpu']])]
        with redirect_stdout(io.StringIO()):r.execute_workflow(True)
        self.assertEqual(r.workflow_results['publish']['status'],'PASSED')
        self.assertEqual(r.workflow_results['gpu']['status'],'SKIPPED')

    def test_missing_alternative_cannot_pass_publishing(self):
        r=self.make_runner(['C01.1'])
        r.workflow=[dict(id='publish',lab='C01.1',when='always',shell='touch should-not-exist',cwd='',requires=[],deps=[],needs_one=[['missing-a','missing-b']])]
        with redirect_stdout(io.StringIO()):r.execute_workflow(True)
        self.assertEqual(r.workflow_results['publish']['status'],'BLOCKED')
        self.assertFalse((r.code/'should-not-exist').exists())

    def test_failed_dependency_blocks_selected_work(self):
        r=self.make_runner(['C05.1'])
        r.workflow=[dict(id='train',lab='C03.1',when='always',shell='exit 7',cwd='',requires=[],deps=[]),
                    dict(id='serve',lab='C05.1',when='always',shell='touch should-not-exist',cwd='',requires=[],deps=['train'])]
        with redirect_stdout(io.StringIO()):r.execute_workflow(True)
        self.assertEqual(r.workflow_results['serve']['status'],'BLOCKED')
        self.assertFalse((r.code/'should-not-exist').exists())

    def test_cuda_probe_uses_complete_course_tag(self):
        self.assertEqual(setup.cuda_probe_image({'CUDA':'12.8.1'}),'nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04')
        self.assertEqual(setup.cuda_probe_image({}),'nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04')
        with self.assertRaises(setup.SetupError):setup.cuda_probe_image({'CUDA':'latest'})

    def test_ast_test_selection_uses_lab_module_aliases_and_excludes_other_tests(self):
        source='''from pathlib import Path
C011=Path("labs/C01.1-gpu-container-isolation")
C062=Path("labs/C06.2-multicamera-capacity")
def test_cuda():
    assert C011
def test_camera():
    assert C062
class Mixed:
    def test_isolation(self):
        assert C011
'''
        self.assertEqual(selection.regression_nodes(source,{'C01.1'},m.LABS),['test_cuda','Mixed::test_isolation'])

    def test_scoped_tools_installer_avoids_unrelated_clis(self):
        args=argparse.Namespace(setup_dir=self.root/'state',config=self.root/'config.json',setup_timeout=30,
                               non_interactive=True,cluster='k3s',edit_config=False,scope_plan=self.make_runner(['C01.1']).scope)
        a=setup.Assistant(args);installed=[]
        with patch.object(a,'github_install',side_effect=lambda t,*_:installed.append(t)), \
             patch.object(a,'direct_install',side_effect=lambda t,*_:installed.append(t)), \
             patch.object(a,'terraform_install',side_effect=AssertionError('unrelated terraform')),redirect_stdout(io.StringIO()):
            a.install_tools({})
        self.assertEqual(set(installed),{'kind','yq','kubectl','helm'})

    def test_selective_platform_check_does_not_require_unrelated_controllers(self):
        calls=[]
        def run(argv,**kw):
            calls.append(argv)
            data={'items':[{'status':{'conditions':[{'type':'Ready','status':'True'}]}}]}
            return subprocess.CompletedProcess(argv,0,json.dumps(data),'')
        with redirect_stdout(io.StringIO()):verify_platform.verify(['cert-manager','kueue'],run=run)
        self.assertFalse(any('argocd' in ' '.join(c) or 'kserve' in ' '.join(c) for c in calls))

    def test_gpu_platform_check_rejects_fake_gpu_capacity(self):
        data={'items':[{'metadata':{'labels':{'nvidia.com/gpu.product':'FAKE-L4'}},'status':{'conditions':[{'type':'Ready','status':'True'}],'allocatable':{'nvidia.com/gpu':'4'}}}]}
        def run(argv,**kw):return subprocess.CompletedProcess(argv,0,json.dumps(data),'')
        with self.assertRaises(RuntimeError):verify_platform.verify([],True,run=run)

    def test_all_recipe_and_adapter_shells_parse(self):
        for s in self.graph:
            p=subprocess.run(['bash','-n'],input=m.SHELL_PREAMBLE+'\n'+s['shell'],text=True,capture_output=True)
            self.assertEqual(p.returncode,0,s['id']+p.stderr)
        p=subprocess.run(['bash','-n'],input=m.SHELL_PREAMBLE+'\n'+setup.K3S_GPU_BOOTSTRAP+'\n'+selection.TENANCY,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)

    def test_generated_prerequisites_are_visibly_identified(self):
        r=self.make_runner(['C05.1'])
        r.write_report()
        report=json.loads((r.out/'report.json').read_text())
        self.assertIn(selection.MODEL_PRODUCER,report['metadata']['prerequisite_steps'])
        self.assertEqual(next(s for s in report['workflow'] if s['id']==selection.MODEL_PRODUCER)['selection_role'],'prerequisite')

    def test_single_command_setup_configuration_execution_and_report(self):
        events=[]
        config=self.root/'input.json';config.write_text(json.dumps({'values':{'APPROVER':'Actual reviewer'}}))
        class FixtureRunner(m.EndToEndRunner):
            def __init__(self,args,out):
                super().__init__(args,out)
                self.workflow=[dict(id='C01.1.fixture',lab='C01.1',when='always',shell='echo executed > selected.txt',cwd='',requires=['value:APPROVER'],deps=[],selection_role='requested')]
            def setup(self):
                self.code.mkdir(parents=True)
                self.args.assistant.prepare(self)
                return True
            def discover(self):
                self.capabilities={'local_gpu':{'ok':False},'gpu_nodes':[],'kubernetes':{'ok':False},'docker':{'ok':False}}
            def tests(self):events.append('scoped-tests')
        def initialize(a):events.append('host-setup');a.save()
        def install(a,matrix):
            events.append('tools')
            os.environ['CT_CHART_YAML_SCHEMA']='fixture-schema';os.environ['CT_LINT_CONF']='fixture-lint'
        with patch('run_labs.EndToEndRunner',FixtureRunner),patch.object(setup.Assistant,'initialize',initialize), \
             patch.object(setup.Assistant,'install_tools',install),redirect_stdout(io.StringIO()):
            code=m.main(['--lab','C01.1','--config',str(config),'--setup-dir',str(self.root/'state'),
                         '--work-dir',str(self.root/'runs'),'--non-interactive'])
        self.assertEqual(code,0)
        self.assertEqual(events,['host-setup','tools','scoped-tests'])
        run=next((self.root/'runs').iterdir())
        self.assertTrue((run/'repository/Code/selected.txt').exists())
        report=json.loads((run/'report.json').read_text())
        self.assertEqual(len(report['labs']),1)
        self.assertEqual(report['labs'][0]['lab'],'C01.1')
        self.assertEqual(report['labs'][0]['full_lab_status'],'COMPLETED_SELECTED_ROUTE')

    def test_cpu_worker_command_has_unique_node_runtime_and_private_token_mount(self):
        command=cpu_agent_command(self.root,'172.20.0.1',setup.K3S_VERSION)
        self.assertIn('rancher/k3s:v1.34.1-k3s1',command)
        self.assertIn('tahakom-cpu',command)
        self.assertIn('NVIDIA_VISIBLE_DEVICES=void',command)
        self.assertIn('nvidia.com/gpu.deploy.operands=false',command)
        self.assertIn('--token-file',command)
        self.assertNotIn('--token',command)
        self.assertIn('https://tahakom-server.internal:6443',command)

    def test_cpu_worker_creation_and_readiness_use_only_owned_objects(self):
        args=argparse.Namespace(setup_dir=self.root/'state',config=self.root/'config.json',setup_timeout=10,
                               non_interactive=True,cluster='k3s',edit_config=False)
        a=setup.Assistant(args);calls=[]
        net=[{'Labels':{'tahakom.setup':'k3s'},'IPAM':{'Config':[{'Gateway':'172.20.0.1'}]}}]
        def command(argv,**kw):
            calls.append(list(map(str,argv)))
            if argv[:3]==['docker','network','inspect']:return subprocess.CompletedProcess(argv,0,json.dumps(net),'')
            if argv[:2]==['docker','inspect']:return subprocess.CompletedProcess(argv,1,'','missing')
            return subprocess.CompletedProcess(argv,0,'','')
        with patch.object(a,'command',side_effect=command),patch.object(a,'sudo'):
            a.k3s_cpu_worker()
        self.assertTrue(any('rancher/k3s:v1.34.1-k3s1' in c for c in calls))
        self.assertTrue(any('node/tahakom-cpu' in c and 'wait' in c for c in calls))
        self.assertIn('kind-registry:5000',(a.state/'cpu-registries.yaml').read_text())

    def test_cpu_worker_rejects_unowned_network(self):
        args=argparse.Namespace(setup_dir=self.root/'state',config=None,setup_timeout=10,
                               non_interactive=True,cluster='k3s',edit_config=False)
        a=setup.Assistant(args)
        net=[{'Labels':{},'IPAM':{'Config':[{'Gateway':'172.20.0.1'}]}}]
        with patch.object(a,'command',return_value=subprocess.CompletedProcess([],0,json.dumps(net),'')),patch.object(a,'sudo',side_effect=AssertionError('must not mutate')):
            with self.assertRaises(setup.SetupError):a.k3s_cpu_worker()


if __name__=='__main__':unittest.main()
