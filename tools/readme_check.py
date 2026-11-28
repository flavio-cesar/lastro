#!/usr/bin/env python3
"""Run every Lastro command the README shows, and fail if one of them fails.

A README command is a line inside a fenced code block that starts with
`python -m lastro` (also `python3` and the two `.venv` forms). Each one runs
from the repository root with the interpreter running this script.

Left out, because they cannot run unattended: commands with a placeholder
(`path/to/...`, `<...>`), the server, the live evaluation, and the commands
that ask a person to type a name.

After the last command the clone must still be clean: nothing the README
tells a reader to run may change a tracked file.

    python tools/readme_check.py [README.md ...]
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COMMAND = re.compile(r"^\s*(?:\$ )?(?:python3?|\.venv[\\/](?:Scripts|bin)[\\/]python)\s+-m\s+lastro\b(.*)$")
NOT_UNATTENDED = (" serve", "--live", "--pilot", " promote ", " review ", " archive ", "path/to/", "<", "some/empty")


def commands(text: str) -> list[str]:
    """The arguments of every `python -m lastro ...` line inside a fenced block, in order, once each."""
    found: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        match = COMMAND.match(line) if fenced else None
        if not match:
            continue
        arguments = match.group(1).split("  #", 1)[0].strip()
        if any(word in f" {arguments} " for word in NOT_UNATTENDED):
            continue
        if arguments not in found:
            found.append(arguments)
    return found


def main(argv: list[str]) -> int:
    documents = [Path(name) for name in argv] or [REPO / "README.md"]
    failed = 0
    ran = 0

    def status() -> str:
        return subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout.strip()

    before = status()
    for document in documents:
        for arguments in commands(document.read_text(encoding="utf-8")):
            started = time.monotonic()
            done = subprocess.run(
                [sys.executable, "-m", "lastro", *shlex.split(arguments)],
                cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
            )
            ran += 1
            verdict = "ok  " if done.returncode == 0 else "FAIL"
            print(f"{verdict} {time.monotonic() - started:5.1f} s  python -m lastro {arguments}")
            if done.returncode != 0:
                failed += 1
                print("       " + "\n       ".join((done.stdout + done.stderr).strip().splitlines()[-8:]))
    if not ran:
        print("no command found: is the README missing its code blocks?")
        return 1
    after = status()
    if after != before:
        failed += 1
        changed = sorted(set(after.splitlines()) - set(before.splitlines()))
        print("FAIL the commands changed the clone:\n       " + "\n       ".join(changed[:10]))
    print(f"{ran} commands, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
