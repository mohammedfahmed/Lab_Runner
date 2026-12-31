"""Installer contract tests: private temporary files, synthetic binaries, no sudo/network."""
import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import run_labs as runner
import setup_labs as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.args = argparse.Namespace(setup_dir=self.root / 'state', config=self.root / 'config.json',
                                       setup_timeout=30, non_interactive=True, cluster='none', edit_config=False,
                                       kube_context=None, route='auto')
        self.env = patch.dict(os.environ, dict(os.environ), clear=True)
        self.env.start(); self.addCleanup(self.env.stop)
        self.a = setup.Assistant(self.args)

    def test_atomic_private_config_preserves_original_on_failure(self):
        setup.private_json(self.args.config, {'values': {'APPROVER': 'reviewer'}})
        self.assertEqual(self.args.config.stat().st_mode & 0o777, 0o600)
        with patch('setup_labs.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                setup.private_json(self.args.config, {'values': {}})
        self.assertEqual(json.loads(self.args.config.read_text())['values']['APPROVER'], 'reviewer')
        self.assertFalse(list(self.root.glob('.config.json*')))

    def test_config_symlink_is_not_followed(self):
        target = self.root / 'other'; target.write_text('keep')
        link = self.root / 'link'; link.symlink_to(target)
        with self.assertRaises(setup.SetupError): setup.private_json(link, {})
        self.assertEqual(target.read_text(), 'keep')

    def test_unknown_config_metadata_and_overrides_survive_save(self):
        self.a.config.update({'notes': 'keep', 'overrides': {'C01.1.example': {'shell': 'true'}}})
        self.a.save()
        loaded = json.loads(self.args.config.read_text())
        self.assertEqual(loaded['notes'], 'keep')
        self.assertIn('C01.1.example', loaded['overrides'])

    def test_matrix_is_parsed_as_data_never_executed(self):
        path = self.root / 'versions.env'
        path.write_text('TERRAFORM=1.13.0 # pin\nKYVERNO=v1.18.0\nPATH=$(touch injected)\nsource evil\n')
        self.assertEqual(setup.matrix_values(path), {'TERRAFORM': '1.13.0', 'KYVERNO': 'v1.18.0'})

    def test_checksum_mismatch_and_missing_digest_rejected(self):
        for digest in ['', 'sha256:' + '0'*64]:
            with self.assertRaises(setup.SetupError): setup.verified_payload(b'binary', digest)
        digest = hashlib.sha256(b'binary').hexdigest()
        self.assertEqual(setup.verified_payload(b'binary', 'sha256:' + digest), b'binary')

    def test_failed_verification_keeps_old_binary(self):
        target = self.a.bin / 'kind'; target.write_bytes(b'previous')
        release = {'assets': [{'name': 'kind-linux-amd64', 'digest': 'sha256:'+'0'*64,
                               'browser_download_url': 'https://example.test/binary'}]}
        self.a.system, self.a.arch = 'linux', 'amd64'
        with patch.object(self.a, 'release', return_value=release), patch('setup_labs.fetch', return_value=b'bad'):
            with self.assertRaises(setup.SetupError):
                self.a.github_install('kind', 'kubernetes-sigs/kind', 'v0.30.0', 'kind-{os}-{arch}')
        self.assertEqual(target.read_bytes(), b'previous')

    def test_verified_install_and_cache_detect_tampering(self):
        data = b'#!/bin/sh\necho synthetic\n'
        digest = hashlib.sha256(data).hexdigest()
        self.a.put_binary('sample', data, 'v1', 'https://example.test/sample', digest)
        setup.private_json(self.a.state / 'installed-tools.json', self.a.installations)
        self.assertTrue(self.a.cached('sample', 'v1'))
        self.assertFalse(self.a.cached('sample', 'v2'))
        (self.a.bin / 'sample').write_bytes(b'tampered')
        self.assertFalse(self.a.cached('sample', 'v1'))

    def test_archive_ignores_traversal_and_symlink_entries(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w:gz') as archive:
            regular = tarfile.TarInfo('../../elsewhere/tool'); regular.size = 4
            archive.addfile(regular, io.BytesIO(b'good'))
            link = tarfile.TarInfo('link/tool'); link.type = tarfile.SYMTYPE; link.linkname = '/etc/passwd'
            archive.addfile(link)
        self.assertEqual(setup.archive_file(data.getvalue(), 'tool', 'tar'), b'good')
        self.assertFalse((self.root / 'elsewhere').exists())

    def test_https_is_required(self):
        with self.assertRaises(setup.SetupError): setup.fetch('http://example.test/file')

    def test_installation_errors_do_not_hide_other_tools(self):
        installed = []
        def install(name, *args):
            installed.append(name)
            if name == 'kind': raise setup.SetupError('download failed')
        with patch.object(self.a, 'github_install', side_effect=install), \
             patch.object(self.a, 'direct_install', side_effect=install), \
             patch.object(self.a, 'terraform_install', side_effect=lambda v: installed.append('terraform')), \
             redirect_stdout(io.StringIO()):
            self.a.install_tools({'KYVERNO':'v1.18.0', 'KIND_NODE_IMAGE':'kindest/node:v1.34.0'})
        self.assertIn('terraform', installed)
        self.assertIn('k6', installed)
        self.assertEqual(self.a.errors[0]['tool'], 'kind')

    def test_course_versions_override_bootstrap_defaults(self):
        calls = []
        with patch.object(self.a, 'github_install', side_effect=lambda *a: calls.append(a)), \
             patch.object(self.a, 'direct_install', side_effect=lambda *a: calls.append(a)), \
             patch.object(self.a, 'terraform_install', side_effect=lambda v: calls.append(('terraform', v))), \
             redirect_stdout(io.StringIO()):
            self.a.install_tools({'KYVERNO':'v9.0.0', 'ARGOCD':'v8.0.0', 'ARGO_ROLLOUTS':'v7.0.0',
                                  'KIND_NODE_IMAGE':'kindest/node:v1.34.1', 'TERRAFORM':'1.99.0'})
        indexed = {a[0]: a for a in calls}
        self.assertEqual(indexed['kyverno'][2], 'v9.0.0')
        self.assertEqual(indexed['argocd'][2], 'v8.0.0')
        self.assertEqual(indexed['kubectl'][1], 'v1.34.1')
        self.assertEqual(indexed['terraform'][1], '1.99.0')

    def test_input_inventory_covers_all_workflow_prerequisites(self):
        inputs = setup.required_inputs(runner.build_workflow())
        self.assertGreater(len(inputs), 40)
        self.assertTrue(inputs['MODEL_CARD_FILE']['file'])
        self.assertTrue(inputs['GGUF_MODEL']['file'])
        self.assertIn('REGISTRY', inputs)

    def test_wizard_saves_real_values_and_preserves_overrides(self):
        r = argparse.Namespace(workflow=[{'id':'C04.1.review', 'requires':['value:APPROVER', 'value-file:MODEL_CARD_FILE']}])
        card = self.root/'reviewed.md'; card.write_text('Actual reviewed document')
        self.a.config['overrides'] = {'C04.1.review': {'shell':'site-command'}}
        answers = iter(['Actual Instructor', str(card)])
        self.a.interactive = True
        with patch('builtins.input', side_effect=lambda _: next(answers)), redirect_stdout(io.StringIO()):
            self.a.configuration_guide(r)
        config = json.loads(self.args.config.read_text())
        self.assertEqual(config['values']['APPROVER'], 'Actual Instructor')
        self.assertEqual(config['values']['MODEL_CARD_FILE'], str(card))
        self.assertEqual(config['overrides']['C04.1.review']['shell'], 'site-command')

    def test_environment_config_survives_deliberate_runner_env_reset(self):
        os.environ['MODEL_URL']='http://localhost:8888'
        r = argparse.Namespace(workflow=[{'id':'C10.2.test','requires':['value:MODEL_URL']}])
        with redirect_stdout(io.StringIO()): self.a.configuration_guide(r)
        self.assertEqual(self.a.config['values']['MODEL_URL'], 'http://localhost:8888')

    def test_noninteractive_does_not_invent_inputs(self):
        r = argparse.Namespace(workflow=[{'id':'C04.1.test','requires':['value-file:MODEL_CARD_FILE']}])
        with patch('builtins.input', side_effect=AssertionError('must not prompt')), redirect_stdout(io.StringIO()):
            self.a.configuration_guide(r)
        self.assertFalse(self.a.config['values'].get('MODEL_CARD_FILE'))
        self.assertIn('MODEL_CARD_FILE', (self.a.state/'setup-inputs.md').read_text())

    def test_prompt_eof_is_recoverable_without_discarding_config(self):
        self.a.interactive=True
        self.a.config['values']['APPROVER']='keep'; self.a.save()
        with patch('builtins.input', side_effect=EOFError):
            with self.assertRaises(setup.SetupError): self.a.ask('new input')
        self.assertEqual(json.loads(self.args.config.read_text())['values']['APPROVER'],'keep')

    def test_evidence_can_be_supplied_when_experiment_finishes(self):
        path = self.root/'receipt.json'; path.write_text('{"actual":"receipt"}')
        r = argparse.Namespace(env={}, values={}, out=self.root)
        spec = {'id':'C10.2.evidence', 'requires':['value-file:DEMO_RECEIPT']}
        self.a.interactive=True
        with patch('builtins.input', return_value=str(path)), redirect_stdout(io.StringIO()):
            self.a.resolve_step_inputs(r,spec,['missing receipt'])
        self.assertEqual(r.env['DEMO_RECEIPT'],str(path))
        self.assertEqual(json.loads(self.args.config.read_text())['values']['DEMO_RECEIPT'],str(path))

    def test_cluster_none_does_not_mutate_kubeconfig(self):
        r = argparse.Namespace(args=self.args, env={})
        with patch.object(self.a,'command',side_effect=AssertionError('no cluster commands')):
            self.a.managed_cluster(r)
        self.assertEqual(self.a.config['kube_context'],'')

    def test_existing_context_is_selected_explicitly(self):
        self.args.cluster='existing'; self.args.kube_context='lab'
        r=argparse.Namespace(args=self.args,env={})
        result=subprocess.CompletedProcess([],0,'production\nlab\n','')
        with patch.object(self.a,'command',return_value=result) as command, redirect_stdout(io.StringIO()):
            self.a.managed_cluster(r)
        self.assertEqual(self.a.config['kube_context'],'lab')
        self.assertEqual(command.call_count,1) # listing only; mutation happens after private copy

    def test_invalid_context_is_rejected(self):
        self.args.cluster='existing'; self.args.kube_context='missing'
        r=argparse.Namespace(args=self.args,env={})
        result=subprocess.CompletedProcess([],0,'lab\n','')
        with patch.object(self.a,'command',return_value=result), redirect_stdout(io.StringIO()):
            with self.assertRaises(setup.SetupError):self.a.managed_cluster(r)

    def test_unowned_kind_cluster_is_retained_in_noninteractive_mode(self):
        self.args.cluster='kind'
        r=argparse.Namespace(args=self.args,env={},code=self.root)
        result=subprocess.CompletedProcess([],0,'mlops\n','')
        with patch.object(self.a,'command',return_value=result) as command:
            with self.assertRaises(setup.SetupError):self.a.managed_cluster(r)
        self.assertEqual(command.call_count,1)

    def test_read_only_cli_modes_never_provision(self):
        with patch.object(setup.Assistant,'initialize',side_effect=AssertionError('no install')), \
             patch('setup_labs.fetch',side_effect=AssertionError('no download')), \
             patch('run_labs.subprocess.Popen',side_effect=AssertionError('no commands')), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(['--setup-plan']),0)
            self.assertEqual(runner.main(['--plan','--work-dir',str(self.root/'plan')]),0)

    def test_default_cli_initializes_guided_setup(self):
        with patch.object(setup.Assistant,'initialize',side_effect=setup.SetupError('synthetic stop')) as initialize, \
             redirect_stdout(io.StringIO()), patch('sys.stderr',new_callable=io.StringIO):
            code=runner.main(['--setup-dir',str(self.root/'cli-state')])
        initialize.assert_called_once()
        self.assertEqual(code,1)

    def test_probe_preserves_large_machine_readable_json(self):
        args=argparse.Namespace(config=None,repo_url=runner.DEFAULT_REPO,ref=None,route='auto',
                                timeout=10,setup_timeout=10,kube_context=None)
        out=self.root/'large';out.mkdir()
        r=runner.EndToEndRunner(args,out)
        result=subprocess.CompletedProcess([],0,json.dumps({'items':[{'name':'node','padding':'x'*20000}]}),'')
        with patch('run_labs.subprocess.run',return_value=result):
            data=r.probe(['kubectl','get','nodes','-o','json'])
        self.assertEqual(json.loads(data['stdout'])['items'][0]['name'],'node')

    def test_fake_gpu_capacity_is_excluded_from_hardware_routes(self):
        args=argparse.Namespace(config=None,repo_url=runner.DEFAULT_REPO,ref=None,route='auto',
                                timeout=10,setup_timeout=10,kube_context='lab')
        out=self.root/'discovery';out.mkdir()
        for name in ('logs','junit','evidence','artifacts'):(out/name).mkdir()
        r=runner.EndToEndRunner(args,out)
        def node(name,product):
            return {'metadata':{'name':name,'labels':{'nvidia.com/gpu.product':product}},
                    'status':{'conditions':[{'type':'Ready','status':'True'}], 'allocatable':{'nvidia.com/gpu':'4'}}}
        nodes={'items':[node('fake','FAKE-L4'),node('real','NVIDIA-L4')]}
        def probe(argv,**kwargs):
            if 'nodes' in argv:return {'ok':True,'stdout':json.dumps(nodes)}
            if argv[0]=='nvidia-smi':return {'ok':False}
            return {'ok':True,'stdout':''}
        with patch.object(r,'probe',side_effect=probe),patch('run_labs.subprocess.check_output',return_value=b'apiVersion: v1\n'):
            r.discover()
        self.assertEqual([n['name'] for n in r.capabilities['gpu_nodes']],['real'])

    def test_full_prepare_pipeline_preserves_real_config_and_reports_gaps(self):
        args=argparse.Namespace(config=None,repo_url=runner.DEFAULT_REPO,ref=None,route='cpu',
                                timeout=10,setup_timeout=10,kube_context=None)
        out=self.root/'run'; out.mkdir()
        for name in ('logs','junit','evidence','artifacts'):(out/name).mkdir()
        r=runner.EndToEndRunner(args,out)
        r.code.mkdir(parents=True)
        r.workflow=[{'id':'C04.1.review','lab':'C04.1','shell':'true','requires':['value:APPROVER'],
                     'deps':[],'when':'always','cwd':''}]
        self.a.config['values']['APPROVER']='Actual Instructor'
        def discover():
            r.capabilities={'tools':{},'docker':{'ok':False},'kubernetes':{'ok':False},'local_gpu':{'ok':False},'gpu_nodes':[]}
        with patch.object(self.a,'install_tools') as install, patch.object(self.a,'gpu_guidance'), \
             patch.object(self.a,'ensure_llama'), patch.object(r,'discover',side_effect=discover), \
             redirect_stdout(io.StringIO()):
            # install_tools normally exports these for ct.
            os.environ['CT_CHART_YAML_SCHEMA']='schema';os.environ['CT_LINT_CONF']='lint'
            self.a.prepare(r)
            r.execute_workflow(True)
        install.assert_called_once()
        self.assertEqual(r.workflow_results['C04.1.review']['status'],'PASSED')
        self.assertEqual(r.values['APPROVER'],'Actual Instructor')
        self.assertTrue((self.a.state/'setup-report.json').is_file())

    def test_container_host_stops_before_system_install(self):
        self.a.ubuntu=True
        self.args.cluster=None
        with patch('setup_labs.platform.freedesktop_os_release',return_value={'ID':'ubuntu','VERSION_ID':'24.04'}), \
             patch('setup_labs.host_environment',return_value={'container':True,'systemd':False,'disk_free_gib':32}), \
             patch.object(self.a,'sudo',side_effect=AssertionError('must not change system')),redirect_stdout(io.StringIO()):
            with self.assertRaises(setup.SetupError):self.a.initialize()
        self.assertTrue((self.a.state/'host-check.json').is_file())

    def test_vast_partial_mode_never_attempts_nested_docker_install(self):
        self.a.ubuntu=True
        self.args.cluster='none'
        with patch('setup_labs.platform.freedesktop_os_release',return_value={'ID':'ubuntu','VERSION_ID':'24.04'}), \
             patch('setup_labs.host_environment',return_value={'container':True,'systemd':False,'disk_free_gib':200}), \
             patch.object(self.a,'sudo'),patch.object(self.a,'ensure_docker',side_effect=AssertionError('no nested daemon')),redirect_stdout(io.StringIO()):
            self.a.initialize()

    def test_k3s_profile_rejects_container(self):
        with patch('setup_labs.host_environment',return_value={'container':True,'systemd':False}):
            with self.assertRaises(setup.SetupError):self.a.k3s_cluster(argparse.Namespace())

    def test_gpu_vm_wizard_defaults_to_k3s(self):
        self.args.cluster=None
        self.a.interactive=True
        r=argparse.Namespace(args=self.args,env={})
        with patch('setup_labs.host_environment',return_value={'systemd':True}), \
             patch('setup_labs.shutil.which',return_value='/bin/nvidia-smi'), \
             patch('builtins.input',return_value=''),patch.object(self.a,'k3s_cluster') as provision,redirect_stdout(io.StringIO()):
            self.a.managed_cluster(r)
        provision.assert_called_once_with(r)

    def test_k3s_bootstrap_preserves_driver_and_toolkit_and_parses(self):
        self.assertIn('--set driver.enabled=false',setup.K3S_GPU_BOOTSTRAP)
        self.assertIn('--set toolkit.enabled=false',setup.K3S_GPU_BOOTSTRAP)
        p=subprocess.run(['bash','-n'],input=runner.SHELL_PREAMBLE+'\n'+setup.K3S_GPU_BOOTSTRAP,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)

    def test_selected_ca_bundle_is_shared_without_overriding_git_configuration(self):
        ca=self.root/'trusted.pem';ca.write_text('test CA data')
        with patch.dict(os.environ,{'SSL_CERT_FILE':str(ca),'GIT_SSL_CAINFO':'explicit.pem'}):
            os.environ.pop('PIP_CERT',None)
            setup.Assistant(self.args)
            self.assertEqual(os.environ['GIT_SSL_CAINFO'],'explicit.pem')
            self.assertEqual(os.environ['PIP_CERT'],str(ca))

    def test_tool_receipt_updates_keep_bootstrap_and_cluster_cache(self):
        self.a.put_binary('uv',b'uv','0.9.6','https://example.test/uv','sha256:'+'0'*64)
        self.a.save_tools_receipt()
        self.a.installations=[]
        self.a.put_binary('kind',b'kind','v0.30.0','https://example.test/kind','sha256:'+'0'*64)
        self.a.save_tools_receipt()
        self.assertTrue(self.a.cached('uv','0.9.6'))
        self.assertTrue(self.a.cached('kind','v0.30.0'))


if __name__=='__main__': unittest.main()
