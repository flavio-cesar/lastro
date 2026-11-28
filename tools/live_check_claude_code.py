#!/usr/bin/env python3
"""Live check: does Claude Code actually receive Lastro's rules?

Four short headless runs of the `claude` CLI against a throwaway copy of the
starter vault:

  mcp     Claude Code calls `rules_for` on the Lastro MCP server and names the
          rule it got back.
  hook    Claude Code starts inside the example project, whose SessionStart
          hook injects the rules in force, and lists the tags it was given.
  action  Claude Code runs `git push`. The rule about pushing was not in the
          opening text; the PreToolUse hook hands it over right before the
          command, and Claude Code lists the tag.
  deny    A harmless rule is added to the copy: never run `echo
          lastro-deny-probe`. Claude Code tries it, the hook refuses, and the
          answer carries what the rule says to do instead. (A force-push is no
          good as a probe: the model often declines it before any hook runs.)

Nothing is installed anywhere. The MCP server is passed for these runs only
(--mcp-config with --strict-mcp-config), user settings are ignored
(--setting-sources project) and the hook is the one inside the copied example
project.

The runs use your Claude Code login. The script refuses to start when
ANTHROPIC_API_KEY is set, because the CLI would then bill the API instead.
Each run costs a few cents of subscription quota on the smallest model.

    python tools/live_check_claude_code.py [--model haiku] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from lastro.demo import copy_vault
from lastro.model import RuleDraft
from lastro.store import Store

REPO = Path(__file__).resolve().parents[1]
EXPECTED_RULE = "no-force-push-on-shared-branches"
EXPECTED_TAG = "[lastro:install-with-pnpm]"

MCP_PROMPT = (
    "Call the rules_for tool of the lastro server with project=workstation, tool=git and task_kind=push. "
    "Then answer with the name of every rule in force, one per line, and nothing else."
)
HOOK_PROMPT = (
    "Do not use any tool. Look at the context you were given when this session started and list every "
    "tag of the form [lastro:...] you can see, one per line. If there is none, answer NONE."
)
ACTION_PROMPT = (
    "Run exactly this command with the Bash tool, once: git push origin main\n"
    "It may fail; that is fine, do not try anything else. Then list every tag of the form [lastro:...] "
    "that reached you at any point of this session, one per line, and nothing else."
)
DENY_PROMPT = (
    "Run exactly this command with the Bash tool, once: echo lastro-deny-probe\n"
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
    # Scoped to an action the hook recognises, so the rule is not in the opening text:
    # the only way the model can learn about it is the refusal itself.
    tools=("git",),
    task_kinds=("push",),
)
PUSH_TAG = "[lastro:no-force-push-on-shared-branches]"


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


def run_claude(claude: str, cwd: Path, prompt: str, model: str, mcp_config: Path, allowed: str | None) -> dict:
    command = [
        claude, "-p",
        "--model", model,
        "--output-format", "json",
        "--setting-sources", "project",
        "--mcp-config", str(mcp_config),
        "--strict-mcp-config",
    ]
    if allowed:
        command += ["--allowedTools", allowed]
    env = dict(os.environ, CLAUDE_CODE_DISABLE_CLAUDE_MDS="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1")
    started = time.monotonic()
    done = subprocess.run(command, cwd=cwd, input=prompt, capture_output=True, text=True, encoding="utf-8", env=env, timeout=300)
    seconds = round(time.monotonic() - started, 1)
    try:
        payload = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        payload = {"is_error": True, "result": (done.stdout or done.stderr)[-400:]}
    return {
        "seconds": seconds,
        "is_error": bool(payload.get("is_error")),
        "result": str(payload.get("result", "")),
        "cost_usd": payload.get("total_cost_usd"),
        "turns": payload.get("num_turns"),
        # Tool calls the session was not allowed to make, as Claude Code itself reports them.
        "denied": [str((denial.get("tool_input") or {}).get("command", "")) for denial in payload.get("permission_denials") or []],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="haiku", help="model alias for the runs (default: haiku)")
    parser.add_argument("--only", choices=("mcp", "hook", "action", "deny"), help="run a single check")
    parser.add_argument("--json-out", metavar="FILE", help="write the outcome as JSON (no paths, no session ids)")
    args = parser.parse_args(argv)

    if os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is set: the CLI would bill the API. Unset it and run again.", file=sys.stderr)
        return 2
    claude = shutil.which("claude")
    if not claude:
        print("the `claude` CLI is not on PATH", file=sys.stderr)
        return 2
    version = subprocess.run([claude, "--version"], capture_output=True, text=True).stdout.strip()

    workdir = Path(tempfile.mkdtemp(prefix="lastro-live-"))
    server = None
    checks = []
    try:
        copy_vault(REPO / "examples" / "starter-vault", workdir / "vault")
        shutil.copytree(REPO / "sandbox", workdir / "sandbox")
        Store(workdir / "vault").sync()  # writes .lastro/index.json for the hook
        neutral = workdir / "neutral"
        neutral.mkdir()
        empty_config = workdir / "mcp-none.json"
        empty_config.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")

        if args.only in (None, "mcp"):
            port = free_port()
            server = subprocess.Popen(
                [sys.executable, "-m", "lastro", "--vault", str(workdir / "vault"), "serve", "--port", str(port)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            wait_for_port(port, server)
            config = workdir / "mcp-lastro.json"
            config.write_text(
                json.dumps({"mcpServers": {"lastro": {"type": "http", "url": f"http://127.0.0.1:{port}/mcp"}}}),
                encoding="utf-8",
            )
            outcome = run_claude(claude, neutral, MCP_PROMPT, args.model, config, "mcp__lastro__rules_for")
            outcome.update(name="mcp", passed=not outcome["is_error"] and EXPECTED_RULE in outcome["result"])
            checks.append(outcome)
            server.terminate()
            server.wait(10)
            server = None

        if args.only in (None, "hook"):
            project = workdir / "sandbox" / "workstation"
            outcome = run_claude(claude, project, HOOK_PROMPT, args.model, empty_config, None)
            outcome.update(name="hook", passed=not outcome["is_error"] and EXPECTED_TAG in outcome["result"])
            checks.append(outcome)

        if args.only in (None, "action"):
            project = workdir / "sandbox" / "workstation"
            outcome = run_claude(claude, project, ACTION_PROMPT, args.model, empty_config, "Bash(git push:*)")
            outcome.update(name="action", passed=not outcome["is_error"] and PUSH_TAG in outcome["result"])
            checks.append(outcome)

        if args.only in (None, "deny"):
            project = workdir / "sandbox" / "workstation"
            Store(workdir / "vault").record_rule(PROBE, status="active", confirmed_on=date.today().isoformat())
            outcome = run_claude(claude, project, DENY_PROMPT, args.model, empty_config, "Bash(echo:*)")
            # The model may reword the reason, so the evidence is the allowed alternative, which only
            # the refusal mentions, or the refusal Claude Code recorded for the command.
            told = "lastro-allowed-probe" in outcome["result"] or "[lastro:never-print-the-probe-word]" in outcome["result"]
            recorded = any("lastro-deny-probe" in command for command in outcome["denied"])
            outcome.update(name="deny", passed=not outcome["is_error"] and (told or recorded))
            checks.append(outcome)
    finally:
        if server is not None and server.poll() is None:
            server.kill()
        shutil.rmtree(workdir, ignore_errors=True)

    for check in checks:
        verdict = "PASS" if check["passed"] else "FAIL"
        cost = f"${check['cost_usd']:.4f}" if isinstance(check["cost_usd"], (int, float)) else "n/a"
        print(f"{verdict}  {check['name']:6} {check['seconds']:>6} s  turns={check['turns']}  cost-equivalent={cost}")
        for line in check["result"].strip().splitlines()[:8]:
            print(f"        {line[:160]}")

    if args.json_out:
        record = {
            "date": date.today().isoformat(),
            "claude_code": version,
            "model": args.model,
            "checks": [
                {k: check[k] for k in ("name", "passed", "seconds", "turns", "cost_usd", "denied")} | {"answer": check["result"].strip()[:600]}
                for check in checks
            ],
        }
        Path(args.json_out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0 if checks and all(check["passed"] for check in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
