#!/usr/bin/env bash
# One-command entry point, including Python bootstrap on Ubuntu 22.04+ / Vast VM.
set -euo pipefail
TASK_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd -- "$TASK_DIR"
for TASK_ARG in "$@"; do
  if [[ "$TASK_ARG" == --setup-plan || "$TASK_ARG" == --plan || "$TASK_ARG" == --list-labs ]]; then
    if ! command -v python3 >/dev/null 2>&1; then
      echo 'Python is required to display the plan. No packages were installed.' >&2
      exit 1
    fi
    exec python3 "$TASK_DIR/run_labs.py" "$@"
  fi
done
if ! command -v python3 >/dev/null 2>&1; then
  if [[ ! -r /etc/os-release ]]; then
    echo 'Use Ubuntu 22.04+ / Ubuntu in WSL2 / Vast VM, or install Python 3.11+ and run with --no-setup.' >&2
    exit 1
  fi
  # Read only OS metadata; do not execute its contents.
  TASK_OS_ID="$(sed -n 's/^ID=//p' /etc/os-release | tr -d '"')"
  TASK_OS_VERSION="$(sed -n 's/^VERSION_ID=//p' /etc/os-release | tr -d '"')"
  if [[ "$TASK_OS_ID" != ubuntu || "${TASK_OS_VERSION%%.*}" -lt 22 ]]; then
    echo 'Automatic Python bootstrap needs Ubuntu 22.04+ / Ubuntu in WSL2 / Vast VM.' >&2
    exit 1
  fi
  TASK_SUDO=()
  if [[ "$EUID" != 0 ]]; then TASK_SUDO=(sudo); fi
  "${TASK_SUDO[@]}" apt-get update
  "${TASK_SUDO[@]}" apt-get install -y python3 python3-venv
fi
# Shell success (0) means the interpreter is in the course-supported range.
# Passing the boolean directly reverses this: True exits 1, False exits 0.
if ! python3 -c 'import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] <= (3,12) else 1)'; then
  exec python3 "$TASK_DIR/bootstrap_python.py" "$@"
fi
exec python3 "$TASK_DIR/run_labs.py" "$@"
