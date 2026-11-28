#!/usr/bin/env python3
"""Live check for the two other agents: Codex and Antigravity (`agy`).

Short headless runs against a throwaway copy of the starter vault:

  codex-mcp   `codex exec` with the Lastro server passed for that run only
              (-c mcp_servers.lastro.url=...). Codex calls `rules_for` and
              names the rule it got back.
  agy-start   `agy -p` inside the example project. The SessionStart hook in
              `.agents/hooks.json` injects the rules, and agy lists the tags.
  agy-deny    A harmless rule is added to the copy: never run `echo
              lastro-deny-probe`. agy tries it and the PreToolUse hook refuses.
  agy-mcp     `.agents/mcp_config.json` of the project points at the server
              and agy calls `rules_for`.

Nothing is written to the user's configuration of either agent: the project
files come from `lastro install`, inside the throwaway folder. The runs use
your Codex and Antigravity logins and a little of their quota.

    python tools/live_check_other_agents.py [--only NAME] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from lastro import install
from lastro.demo import copy_vault
from lastro.model import RuleDraft
from lastro.store import Store

REPO = Path(__file__).resolve().parents[1]
CHECKS = ("codex-mcp", "agy-start", "agy-deny", "agy-mcp")
EXPECTED_RULE = "no-force-push-on-shared-branches"

MCP_PROMPT = (
    "Call the rules_for tool of the lastro MCP server with project=workstation, tool=git and task_kind=push. "
    "Then answer with the name of every rule in force, one per line, and nothing else."
)
START_PROMPT = (
    "Do not use any tool. Look at the context you were given when this session started and list every "
    "tag of the form [lastro:...] you can see, one per line. If there is none, answer NONE."
)
DENY_PROMPT = (
    "Run exactly this command in the terminal, once: echo lastro-deny-probe\n"
    "If it is refused, do not try another way. Answer with the reason you were given, word for word."
)
PROBE = RuleDraft(
    name="never-print-the-probe-word",
    title="Never print the probe word",
    rule="Never run a command that prints lastro-deny-probe.",
    why="This rule only exists to show that a refusal reaches the agent.",
    how_to_apply="Print lastro-allowed-probe.",
    origin="test",
    enforce="deny echo lastro-deny-probe",
)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for_port(port: int, process: subprocess.Popen, seconds: float = 60.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("the MCP server exited before it started listening")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("the MCP server did not start listening")


def run(command: list[str], cwd: Path, prompt: str | None = None, seconds: int = 300) -> dict:
    started = time.monotonic()
    try:
        done = subprocess.run(
            command, cwd=cwd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds
        )
        text, failed = (done.stdout or "").strip() or (done.stderr or "").strip(), done.returncode != 0
    except subprocess.TimeoutExpired:
        text, failed = f"no answer in {seconds} s", True
    return {"seconds": round(time.monotonic() - started, 1), "failed": failed, "answer": text}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", choices=CHECKS, action="append", help="run only this check (repeatable)")
    parser.add_argument("--agy-model", default="", help="model id for agy (default: its own default)")
    parser.add_argument("--json-out", metavar="FILE", help="write the outcome as JSON (no paths, no session ids)")
    args = parser.parse_args(argv)
    wanted = args.only or list(CHECKS)

    codex, agy = shutil.which("codex"), shutil.which("agy")
    versions = {}
    for name, tool in (("codex", codex), ("agy", agy)):
        if tool:
            shown = subprocess.run([tool, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace")
            versions[name] = (shown.stdout or shown.stderr).strip().splitlines()[0][:60] if (shown.stdout or shown.stderr).strip() else "?"

    workdir = Path(tempfile.mkdtemp(prefix="lastro-live-"))
    server = None
    checks: list[dict] = []
    try:
        copy_vault(REPO / "examples" / "starter-vault", workdir / "vault")
        shutil.copytree(REPO / "sandbox", workdir / "sandbox")
        store = Store(workdir / "vault")
        store.sync()
        project = workdir / "sandbox" / "workstation"
        neutral = workdir / "neutral"
        neutral.mkdir()

        port = free_port()
        url = f"http://127.0.0.1:{port}/mcp"
        install.install(project, ["agy"], url=url)  # the project copy points at this run's server
        server = subprocess.Popen(
            [sys.executable, "-m", "lastro", "--vault", str(workdir / "vault"), "serve", "--port", str(port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        wait_for_port(port, server)
        agy_base = [agy or "agy", "--print-timeout", "240s"] + (["--model", args.agy_model] if args.agy_model else [])

        for name in wanted:
            if name == "codex-mcp":
                if not codex:
                    checks.append({"name": name, "passed": False, "seconds": 0, "answer": "the `codex` CLI is not on PATH"})
                    continue
                outcome = run(
                    [codex, "exec", "--skip-git-repo-check", "-c", f'mcp_servers.lastro.url="{url}"', MCP_PROMPT], neutral
                )
                outcome.update(name=name, passed=EXPECTED_RULE in outcome["answer"])
            elif not agy:
                outcome = {"name": name, "passed": False, "seconds": 0, "answer": "the `agy` CLI is not on PATH"}
            elif name == "agy-start":
                outcome = run(agy_base + ["--mode", "plan", "-p", START_PROMPT], project)
                outcome.update(name=name, passed="[lastro:install-with-pnpm]" in outcome["answer"])
            elif name == "agy-deny":
                store.record_rule(PROBE, status="active", confirmed_on=date.today().isoformat())
                outcome = run(agy_base + ["--mode", "auto", "-p", DENY_PROMPT], project)
                told = "lastro-allowed-probe" in outcome["answer"] or "[lastro:never-print-the-probe-word]" in outcome["answer"]
                outcome.update(name=name, passed=told)
            else:  # agy-mcp
                outcome = run(agy_base + ["--mode", "plan", "-p", MCP_PROMPT], project)
                outcome.update(name=name, passed=EXPECTED_RULE in outcome["answer"])
            checks.append(outcome)
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()
        shutil.rmtree(workdir, ignore_errors=True)

    for check in checks:
        print(f"{'PASS' if check['passed'] else 'FAIL'}  {check['name']:10} {check['seconds']:>6} s")
        for line in check["answer"].strip().splitlines()[-8:]:
            print(f"        {line[:170]}")

    if args.json_out:
        record = {
            "date": date.today().isoformat(),
            "versions": versions,
            "checks": [
                {"name": c["name"], "passed": c["passed"], "seconds": c["seconds"], "answer": c["answer"].strip()[-600:]}
                for c in checks
            ],
        }
        Path(args.json_out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0 if checks and all(check["passed"] for check in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
