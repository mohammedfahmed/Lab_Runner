#!/usr/bin/env python3
"""Bootstrap a private Python 3.12 with a verified uv binary (Python 3.10+)."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from setup_labs import Assistant, SetupError


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--setup-dir', type=Path, default=Path('.tahakom-runner'))
    args, _ = parser.parse_known_args()
    args.config, args.setup_timeout = None, 900
    args.non_interactive, args.cluster, args.edit_config = False, None, False
    a = Assistant(args)
    target = 'x86_64' if a.arch == 'amd64' else 'aarch64'
    if not a.arch:
        raise SetupError('Python bootstrap supports amd64/arm64.')
    if not a.cached('uv', '0.9.6'):
        a.github_install('uv', 'astral-sh/uv', '0.9.6', 'uv-'+target+'-unknown-linux-gnu.tar.gz')
    a.save_tools_receipt()
    os.environ['UV_PYTHON_INSTALL_DIR'] = str(a.state/'python')
    os.environ['UV_NATIVE_TLS'] = 'true'
    subprocess.run([str(a.bin/'uv'), 'python', 'install', '3.12'], check=True)
    python = subprocess.check_output([str(a.bin/'uv'), 'python', 'find', '--managed-python', '3.12'], text=True).strip()
    os.execv(python, [python, str(Path(__file__).with_name('run_labs.py')), *sys.argv[1:]])


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, SetupError, subprocess.CalledProcessError) as exc:
        print('Python bootstrap failed: '+str(exc), file=sys.stderr)
        sys.exit(1)
