"""Regression checks for the four v3.2 review findings; no host installations."""
import argparse
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import bootstrap_python as bootstrap
import gpu_monitoring as metrics
import run_labs as runner
import setup_labs as setup


class ReviewFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(os.environ, dict(os.environ), clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_python310_plan_writes_scoped_report_without_setup_or_probes(self):
        with patch.object(sys, 'version_info', (3, 10, 12)), \
             patch.object(setup.Assistant, '__init__', side_effect=AssertionError('no installation')), \
             patch.object(runner.EndToEndRunner, 'probe', side_effect=AssertionError('no probes')), \
             redirect_stdout(io.StringIO()):
            code = runner.main(['--lab', 'C01.1', '--plan', '--work-dir', str(self.root / 'plans')])
        self.assertEqual(code, 0)
        report = json.loads(next((self.root / 'plans').glob('*/report.json')).read_text())
        self.assertEqual(report['metadata']['runner_version'], '3.3')
        self.assertEqual(report['metadata']['requested_labs'], ['C01.1'])
        self.assertEqual({s['status'] for s in report['steps']}, {'PLANNED'})
        self.assertFalse((self.root / '.tahakom-runner').exists())

    def test_python310_execution_still_requires_launcher_upgrade(self):
        with patch.object(sys, 'version_info', (3, 10, 12)), \
             patch.object(setup.Assistant, '__init__', side_effect=AssertionError('no installation')), \
             redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                runner.main(['--lab', 'C01.1', '--work-dir', str(self.root / 'runs')])
        self.assertEqual(e.exception.code, 2)
        self.assertFalse((self.root / 'runs').exists())

    def test_bootstrap_honors_config_timeout_and_argument_boundaries(self):
        (self.root / 'lab_config.json').write_text('{malformed unrelated default')
        config = self.root / 'chosen config.json'
        config.write_text('{"values":{"APPROVER":"chosen reviewer"}}')
        argv = ['--lab', 'C01.1', '--cluster', 'k3s', '--config', str(config),
                '--setup-dir', str(self.root / 'private cache'), '--setup-timeout', '17']
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            with patch.object(setup.Assistant, 'cached', return_value=True), \
                 patch.object(bootstrap.subprocess, 'run') as install, \
                 patch.object(bootstrap.subprocess, 'check_output', return_value='/private/python3.12\n') as find, \
                 patch.object(bootstrap.os, 'execv') as execute:
                bootstrap.main(argv)
            self.assertEqual(install.call_args.kwargs['timeout'], 17)
            self.assertEqual(find.call_args.kwargs['timeout'], 17)
            self.assertEqual(execute.call_args.args[0], '/private/python3.12')
            self.assertEqual(execute.call_args.args[1][2:], argv)
            self.assertEqual(json.loads(config.read_text())['values']['APPROVER'], 'chosen reviewer')
        finally:
            os.chdir(previous)

    def test_bootstrap_rejects_invalid_timeout_before_state_creation(self):
        with patch.object(bootstrap, 'Assistant', side_effect=AssertionError('no state')), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                bootstrap.main(['--setup-timeout', '0'])
        self.assertEqual(e.exception.code, 2)

    def test_bootstrap_does_not_hide_invalid_selected_configuration(self):
        config = self.root / 'selected.json'
        config.write_text('{bad selected config')
        with patch.object(bootstrap.subprocess, 'run', side_effect=AssertionError('no download')):
            with self.assertRaises(ValueError):
                bootstrap.main(['--config', str(config), '--setup-dir', str(self.root / 'state')])

    def probe_case(self, denial_exit=0):
        work = self.root / 'lab'
        (work / 'scripts').mkdir(parents=True)
        (work / 'manifests').mkdir()
        out = self.root / 'output'
        (out / 'artifacts').mkdir(parents=True)
        helper = self.root / 'helpers.py'
        helper.write_text(runner.HELPER_SOURCE)
        state = self.root / 'cluster.json'
        state.write_text(json.dumps({'time': 0, 'restarted': False, 'deleted': False}))
        job = {'apiVersion': 'batch/v1', 'kind': 'Job',
               'metadata': {'name': 'gpu-probe', 'namespace': 'team-a'},
               'spec': {'template': {'spec': {'containers': [{'name': 'probe',
                       'env': [{'name': 'PROBE_SLEEP', 'value': '120'}]}]}}}}
        (work / 'scripts/render.sh').write_text("printf '%s\\n' '" + json.dumps(job) + "'\n")
        (work / 'scripts/denial_tests.sh').write_text(
            '"$MLOPS_PY" - <<\'PY\'\nimport json,os\nfrom pathlib import Path\n'
            "p=Path(os.environ['TEST_CLUSTER']);s=json.loads(p.read_text());s['time']=500;p.write_text(json.dumps(s))\nPY\n"
            f'exit {denial_exit}\n')
        (work / 'scripts/record_evidence.py').write_text('import sys\n')
        binary = self.root / 'bin'
        binary.mkdir()
        yq = binary / 'yq'
        yq.write_text('#!' + sys.executable + '\nimport sys\nsys.stdout.write(sys.stdin.read())\n')
        yq.chmod(0o700)
        kubectl = binary / 'kubectl'
        kubectl.write_text('#!' + sys.executable + '\n' + '''
import json,os,sys
from pathlib import Path
p=Path(os.environ['TEST_CLUSTER']);s=json.loads(p.read_text());a=sys.argv[1:]
if 'apply' in a:
    for i,v in enumerate(a[:-1]):
        if v=='-f' and a[i+1].endswith('.json'):
            job=json.loads(Path(a[i+1]).read_text())
            s['owner']=job['metadata']['labels']['mlops.runner']
            s['lifetime']=int(next(e['value'] for e in job['spec']['template']['spec']['containers'][0]['env'] if e['name']=='PROBE_SLEEP'))
elif 'logs' in a: print(json.dumps({'restart_marker':s['restarted']}))
elif 'get' in a and 'pod' in a:
    if '-o' in a and a[a.index('-o')+1]=='json':
        print(json.dumps({'status':{'containerStatuses':[{'restartCount':int(s['restarted']),'ready':True}]}}))
    else: print('probe-pod',end='')
elif 'exec' in a:
    if s['time']>=s['lifetime']: raise SystemExit('cannot exec into a completed pod')
    s['restarted']=True
elif 'delete' in a:
    if '-l' in a and a[a.index('-l')+1]=='mlops.runner='+s.get('owner',''):
        s['deleted']=True
p.write_text(json.dumps(s))
''')
        kubectl.chmod(0o700)
        recipe = next(s['shell'] for s in runner.build_workflow() if s['id'] == 'C01.1.placement-denials-restart')
        env = dict(os.environ, PATH=str(binary) + os.pathsep + os.environ['PATH'],
                   MLOPS_PY=sys.executable, RUNNER_HELPERS=str(helper), OUT=str(out), CODE=str(work),
                   RUN_ID='test-owned-run', PROBE_IMAGE='test@sha256:abc', TEST_CLUSTER=str(state))
        result = subprocess.run(['bash'], input=runner.SHELL_PREAMBLE + '\n' + recipe,
                                text=True, capture_output=True, cwd=work, env=env, timeout=20)
        return result, json.loads(state.read_text()), work

    def test_probe_restart_survives_500_seconds_of_simulated_denial_checks(self):
        result, state, work = self.probe_case()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(state['restarted'])
        self.assertTrue(state['deleted'])
        self.assertFalse(json.loads((work / 'before.json').read_text())['restart_marker'])
        self.assertTrue(json.loads((work / 'after.json').read_text())['restart_marker'])

    def test_probe_cleanup_also_runs_when_denial_step_fails(self):
        result, state, _ = self.probe_case(7)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertTrue(state['deleted'])
        self.assertFalse(state['restarted'])


class MetricsCluster:
    def __init__(self):
        self.crd = True
        self.monitor = None
        self.calls = []
        self.port = 'gpu-metrics'
        self.targets = [{'health': 'up', 'labels': {'namespace': 'gpu-operator', 'service': 'nvidia-dcgm-exporter'}}]
        self.samples = [{'value': [12345, '0']}]

    def run(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        a = argv[1:]
        result = {}
        if a[:2] == ['get', 'crd']:
            if not self.crd:
                return subprocess.CompletedProcess(argv, 1, '', 'CRD not found')
        elif a[:2] == ['get', 'clusterpolicy']:
            result = {'metadata': {'name': 'cluster-policy', 'uid': 'real-policy-uid'}}
        elif 'service' in a:
            result = {'metadata': {'labels': {'app': 'nvidia-dcgm-exporter'}},
                      'spec': {'ports': [{'name': self.port, 'port': 9400}]}}
        elif 'servicemonitor' in a:
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.monitor) if self.monitor else '', '')
        elif a[0] == 'create':
            self.monitor = json.loads(kwargs['input'])
        elif '--raw' in a:
            if a[-1].endswith('/targets'):
                result = {'status': 'success', 'data': {'activeTargets': self.targets}}
            else:
                result = {'status': 'success', 'data': {'result': self.samples}}
        return subprocess.CompletedProcess(argv, 0, json.dumps(result), '')


class MonitoringTests(unittest.TestCase):
    def test_later_lab_creates_monitor_after_prometheus_crd_appears(self):
        c = MetricsCluster()
        c.crd = False
        with self.assertRaises(RuntimeError): metrics.ensure_monitor(c.run)
        self.assertFalse(any(a[1] in {'patch', 'create'} for a, _ in c.calls))
        c.crd = True
        metrics.ensure_monitor(c.run)
        self.assertEqual(c.monitor['metadata']['name'], 'nvidia-dcgm-exporter')
        self.assertEqual(c.monitor['metadata']['ownerReferences'][0]['uid'], 'real-policy-uid')
        self.assertEqual(c.monitor['spec']['selector']['matchLabels'], {'app': 'nvidia-dcgm-exporter'})
        self.assertEqual(c.monitor['spec']['endpoints'][0]['port'], 'gpu-metrics')
        self.assertTrue(any(a[1] == 'patch' for a, _ in c.calls))
        self.assertEqual(metrics.wait_for_metrics(0, c.run)['metric_series'], 1)

    def test_existing_monitor_configuration_is_retained(self):
        c = MetricsCluster()
        c.monitor = {'metadata': {'name': 'nvidia-dcgm-exporter'}, 'spec': {'custom': True}}
        before = json.dumps(c.monitor)
        metrics.ensure_monitor(c.run)
        self.assertEqual(json.dumps(c.monitor), before)
        self.assertFalse(any(a[1] == 'create' for a, _ in c.calls))

    def test_unknown_metrics_port_fails_without_changing_policy(self):
        c = MetricsCluster()
        c.port = None
        with self.assertRaises(RuntimeError): metrics.ensure_monitor(c.run)
        self.assertFalse(any(a[1] in {'patch', 'create'} for a, _ in c.calls))

    def test_scrape_check_rejects_missing_down_or_unrelated_targets(self):
        for targets in ([], [{'health': 'down', 'labels': {'namespace': 'gpu-operator', 'service': 'nvidia-dcgm-exporter'}}],
                        [{'health': 'up', 'labels': {'namespace': 'other', 'service': 'other'}}]):
            with self.subTest(targets=targets):
                c = MetricsCluster(); c.targets = targets
                with self.assertRaisesRegex(RuntimeError, 'missing or not UP'):
                    metrics.wait_for_metrics(0, c.run)

    def test_scrape_check_requires_actual_finite_gpu_samples(self):
        for samples in ([], [{'value': [12345, 'NaN']}], [{'value': [12345, '+Inf']}]):
            with self.subTest(samples=samples):
                c = MetricsCluster(); c.samples = samples
                with self.assertRaisesRegex(RuntimeError, 'no finite'):
                    metrics.wait_for_metrics(0, c.run)

    def test_scrape_check_retries_during_discovery(self):
        c = MetricsCluster(); c.targets = []
        now = [0]
        def sleep(seconds):
            now[0] += seconds
            c.targets = [{'health': 'up', 'scrapePool': 'serviceMonitor/gpu-operator/nvidia-dcgm-exporter/0'}]
        result = metrics.wait_for_metrics(20, c.run, sleep, lambda: now[0])
        self.assertEqual(result['up_exporter_targets'], 1)
        self.assertEqual(now[0], 5)

    def test_lab1_shell_does_not_require_or_install_monitoring(self):
        env = dict(os.environ, CLUSTER_HAS_GPU='1', INSTALL_PLATFORM='1',
                   RUNNER_PLATFORM_COMPONENTS='cert-manager,gpu-operator,kueue',
                   RUNNER_GPU_MONITORING='/must-not-run.py')
        result = subprocess.run(['bash', '-eu'], input=metrics.CHECK_SHELL, text=True,
                                capture_output=True, env=env, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_verify_only_existing_stack_does_not_request_mutation(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); helper = root / 'check.py'; calls = root / 'calls.json'
            helper.write_text('import json,sys\nfrom pathlib import Path\nPath(' + repr(str(calls)) + ').write_text(json.dumps(sys.argv[1:]))\n')
            env = dict(os.environ, CLUSTER_HAS_GPU='1', INSTALL_PLATFORM='0',
                       RUNNER_PLATFORM_COMPONENTS='monitoring,gpu-operator',
                       RUNNER_GPU_MONITORING=str(helper), OUT=str(root))
            result = subprocess.run(['bash', '-eu'], input=metrics.CHECK_SHELL,
                                    text=True, capture_output=True, env=env, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('--ensure', json.loads(calls.read_text()))


if __name__ == '__main__': unittest.main()
