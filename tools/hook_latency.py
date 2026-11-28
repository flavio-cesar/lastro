#!/usr/bin/env python3
"""How long an agent waits for the Lastro hook: the hook file, run as an agent runs it.

Builds the index of the shipped vault in a throwaway folder, then starts the
hook as a new process for each call, the way Claude Code does, and prints the
median and the worst time for a session start and for a command.

    python tools/hook_latency.py [--runs 20]
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from lastro.demo import copy_vault
from lastro.store import Store

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / "src" / "lastro" / "hook.py"


def timed(event: dict, runs: int) -> list[float]:
    times = []
    for _ in range(runs):
        started = time.perf_counter()
        subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(event), capture_output=True, text=True, check=True)
        times.append((time.perf_counter() - started) * 1000)
    return times


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=20)
    args = parser.parse_args(argv)

    workdir = Path(tempfile.mkdtemp(prefix="lastro-latency-"))
    try:
        copy_vault(REPO / "vault", workdir / "vault")
        shutil.copytree(REPO / "sandbox", workdir / "sandbox")
        rules = Store(workdir / "vault").stats()["rules_by_status"]
        project = str(workdir / "sandbox" / "workstation")
        events = {
            "session start": {"hook_event_name": "SessionStart", "source": "startup", "cwd": project},
            "before a command": {"hook_event_name": "PreToolUse", "cwd": project, "tool_name": "Bash", "tool_input": {"command": "git status"}},
        }
        print(f"vault: {sum(rules.values())} rules ({rules.get('active', 0)} in force); {args.runs} runs each; Python {sys.version.split()[0]}")
        for name, event in events.items():
            times = timed(event, args.runs)
            print(f"{name:18} median {statistics.median(times):6.0f} ms   worst {max(times):6.0f} ms")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
