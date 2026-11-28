#!/bin/sh
# Everything the Windows side ran, on Linux or WSL, from a clone of the repository.
#
#   git clone /path/to/the/repository ~/lastro-check
#   cd ~/lastro-check && sh tools/linux_check.sh
#
# Run it from a clone on the Linux file system. Under WSL, a folder below
# /mnt/c is a Windows folder seen through a bridge, and file locking and
# timing there are not what a Linux user gets.
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
cd "$here"
venv=$(mktemp -d)
trap 'rm -rf "$venv"' EXIT

step() { printf '\n== %s\n' "$1"; }

step "environment"
uname -sr
python3 --version
python3 -m venv "$venv"
. "$venv/bin/activate"
start=$(date +%s)
python -m pip install -q --disable-pip-version-check -e ".[dev]"
echo "installed in $(( $(date +%s) - start )) s"
python -m lastro --version

step "demo, three times"
for n in 1 2 3; do
  python -m lastro demo > /dev/null
  echo "demo $n: exit 0"
done
test -z "$(git status --porcelain)"
echo "git status: clean"

step "tests"
python -m pytest

step "coexistence: 20 rounds"
python tests/coexistence/run_cycles.py | tail -n 2

step "coexistence: three faults"
python tests/coexistence/run_faults.py

step "leak scan"
python tools/leakscan.py --tree

step "done"
test -z "$(git status --porcelain)"
echo "git status: clean after everything"
