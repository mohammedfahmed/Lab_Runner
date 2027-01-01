"""Execute the real Bash launcher with isolated Python dispatch/version shims.

No installers or course workloads run. The version predicate itself executes in
real Python with sys.version_info replaced by each test version.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.package = self.root / 'runner with spaces'
        self.package.mkdir()
        shutil.copyfile(Path(__file__).with_name('start.sh'), self.package / 'start.sh')
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.trace = self.root / 'calls.jsonl'
        self.env = dict(os.environ, LAUNCHER_TRACE=str(self.trace),
                        LAUNCHER_VERSION='3.12', LAUNCHER_EXIT='0')
        # Restrict PATH: a missing shim must never dispatch the host's Python or apt.
        self.env['PATH'] = str(self.bin)
        self.bash = shutil.which('bash')
        for name in ('dirname', 'sed', 'tr'):
            (self.bin / name).symlink_to(shutil.which(name))
        shim = self.bin / 'python3'
        shim.write_text('#!' + sys.executable + '\n' + '''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args and args[0] == '-c':
    if os.environ.get('LAUNCHER_PROBE_FAILURE'):
        raise SystemExit(19)
    sys.version_info = tuple(map(int, os.environ['LAUNCHER_VERSION'].split('.'))) + (0,)
    exec(args[1])
    raise SystemExit(0)
with Path(os.environ['LAUNCHER_TRACE']).open('a') as f:
    f.write(json.dumps(args) + '\\n')
raise SystemExit(int(os.environ['LAUNCHER_EXIT']))
''')
        shim.chmod(0o700)

    def launch(self, version='3.12', args=None, **env):
        result = subprocess.run([self.bash, str(self.package / 'start.sh'),
                                 *(args if args is not None else ['--lab', 'C01.1', '--cluster', 'k3s'])],
                                cwd=self.root, env=dict(self.env, LAUNCHER_VERSION=version, **env),
                                text=True, capture_output=True, timeout=15)
        calls = [json.loads(line) for line in self.trace.read_text().splitlines()] if self.trace.exists() else []
        self.trace.unlink(missing_ok=True)
        return result, calls

    def test_supported_versions_run_controller_without_bootstrap(self):
        for version in ('3.11', '3.12'):
            with self.subTest(version=version):
                result, calls = self.launch(version)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(calls), 1)
                self.assertEqual(Path(calls[0][0]).name, 'run_labs.py')

    def test_out_of_range_versions_bootstrap(self):
        for version in ('3.9', '3.10', '3.13', '3.14'):
            with self.subTest(version=version):
                result, calls = self.launch(version)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(calls), 1)
                self.assertEqual(Path(calls[0][0]).name, 'bootstrap_python.py')

    def test_argument_boundaries_survive_both_paths(self):
        args = ['--lab', 'C01.1', '--cluster', 'k3s', '--setup-dir', 'my private cache']
        for version in ('3.10', '3.12'):
            with self.subTest(version=version):
                result, calls = self.launch(version, args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[0][1:], args)
                self.assertEqual(Path(calls[0][0]).parent, self.package)

    def test_failed_version_probe_uses_bootstrap(self):
        result, calls = self.launch(LAUNCHER_PROBE_FAILURE='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(calls[0][0]).name, 'bootstrap_python.py')

    def test_controller_and_bootstrap_exit_codes_propagate(self):
        for version in ('3.10', '3.12'):
            with self.subTest(version=version):
                result, calls = self.launch(version, LAUNCHER_EXIT='23')
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual(len(calls), 1)

    def test_read_only_modes_bypass_bootstrap(self):
        for flag in ('--list-labs', '--plan', '--setup-plan'):
            with self.subTest(flag=flag):
                result, calls = self.launch('3.10', ['--lab', 'C01.1', flag])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(calls[0][0]).name, 'run_labs.py')
                self.assertEqual(calls[0][1:], ['--lab', 'C01.1', flag])

    def test_missing_python_on_unsupported_host_does_not_install(self):
        # The build host is Debian, so the bootstrap must reject it before apt.
        release = Path('/etc/os-release').read_text()
        if '\nID=ubuntu\n' in '\n' + release:
            self.skipTest('This negative case requires a non-Ubuntu host')
        (self.bin / 'python3').unlink()
        result, calls = self.launch()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('Automatic Python bootstrap needs Ubuntu', result.stderr)
        self.assertEqual(calls, [])

    def actual_python(self, executable):
        for source in Path(__file__).parent.glob('*.py'):
            if not source.name.startswith('test_'):
                shutil.copyfile(source, self.package / source.name)
        (self.bin / 'python3').unlink()
        (self.bin / 'python3').symlink_to(executable)

    def test_real_supported_python_reaches_controller_without_bootstrap(self):
        if not (3, 11) <= sys.version_info[:2] <= (3, 12):
            self.skipTest('Run this smoke test using Python 3.11 or 3.12')
        self.actual_python(sys.executable)
        result, calls = self.launch(args=['--lab', 'C01.1', '--no-setup', '--timeout', '0'])
        # Stop at argument validation, before setup or workloads can execute.
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('Timeouts must be positive', result.stderr)
        self.assertFalse((self.package / '.tahakom-runner').exists())
        self.assertEqual(calls, [])

    def test_real_newer_python_bootstraps_then_reexecs_controller(self):
        newer = shutil.which('python3.13', path=os.defpath)
        if not newer or not (3, 11) <= sys.version_info[:2] <= (3, 12):
            self.skipTest('Requires real Python 3.13 and a supported test interpreter')
        self.actual_python(newer)
        state = self.root / 'cached bootstrap'
        uv = state / 'bin' / 'uv'
        uv.parent.mkdir(parents=True)
        # Only the downloader/installer is stubbed. Both real Python processes,
        # bootstrap_python.py, setup cache verification and os.execv run normally.
        uv.write_text('#!' + sys.executable + '\n' + '''
import json, os, sys
from pathlib import Path
with Path(os.environ['LAUNCHER_TRACE']).open('a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
if sys.argv[1:3] == ['python', 'find']:
    print(sys.executable)
''')
        uv.chmod(0o700)
        (state / 'installed-tools.json').write_text(json.dumps([{
            'tool': 'uv', 'version': '0.9.6',
            'binary_sha256': hashlib.sha256(uv.read_bytes()).hexdigest()}]))
        result, calls = self.launch(args=['--lab', 'C01.1', '--cluster', 'k3s',
                                         '--setup-dir', str(state), '--no-setup', '--timeout', '0'])
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('Timeouts must be positive', result.stderr)
        self.assertEqual(calls, [['python', 'install', '3.12'],
                                 ['python', 'find', '--managed-python', '3.12']])


if __name__ == '__main__':
    unittest.main()
