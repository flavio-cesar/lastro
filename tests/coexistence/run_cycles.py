"""Rounds of an agent, a person and a second process sharing one vault.

Each round does what a normal day does to the vault:

1. an agent drafts a rule through the MCP server;
2. a person edits that note on disk and promotes it (status: active), sometimes
   rewording the rule, adding a property or saving with Windows line endings;
3. the anchor check runs in a process of its own, while the server is up;
4. two MCP clients read at the same time and both must see the promoted rule.

Twice along the way the project changes under an anchor, to see the rule
behind it go to review and stay there.

    python tests/coexistence/run_cycles.py            # 20 rounds
    python tests/coexistence/run_cycles.py --cycles 5

The person is imitated by rewriting the file in place. What was checked with
the real Obsidian is listed in docs/coexistence-test.md.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import harness
from lastro import doctor
from lastro.store import Store

PACKAGE = Path("sandbox") / "workstation" / "package.json"


class RoundFailed(AssertionError):
    pass


def expect(condition: Any, message: str) -> None:
    if not condition:
        raise RoundFailed(message)


def one_round(n: int, workspace: Path, agent: harness.McpClient, readers: list[harness.McpClient]) -> None:
    vault = workspace / "vault"
    name = f"cycle-rule-{n:02d}"
    text = f"Rule number {n} written by an agent."

    # 1. an agent drafts through MCP
    saved = agent.call(
        "draft_rule",
        title=f"Cycle rule {n:02d}",
        rule=text,
        why="The coexistence test needs one rule per round.",
        tool="git",
        task_kind="push",
        incident_title=f"Round {n:02d} of the coexistence test",
        incident_what_happened="An agent recorded a lesson while a person had the vault open.",
    )
    expect(saved["name"] == name and saved["status"] == "draft", f"unexpected draft: {saved}")
    note = vault / "Rule" / f"{name}.md"
    expect(note.is_file(), "the draft is not on disk right after the call")
    seen = readers[0].call("rules_for", tool="git", task_kind="push")
    expect(all(rule["name"] != name for rule in seen["in_force"]), "a draft showed up as a rule in force")

    # 2. a person edits the note on disk
    def by_hand(body: str) -> str:
        expect("status: draft" in body, "the note has no 'status: draft' line")
        body = body.replace("status: draft", "status: active", 1)
        if n % 2 == 0:
            body = body.replace(text, text[:-1] + ", reworded by a person.")
        if n % 5 == 0:
            body = body.replace("status: active", 'status: active\nreviewed_by: "a person"', 1)
        return body

    harness.edit_note(note, by_hand, crlf=(n % 3 == 0))

    # 3. the anchor check runs in another process while the server is up
    package = workspace / PACKAGE
    if n % 8 == 4:
        package.write_text(package.read_text(encoding="utf-8").replace('"pnpm@', '"npm@'), encoding="utf-8", newline="\n")
    if n % 8 == 5:
        package.write_text(package.read_text(encoding="utf-8").replace('"npm@', '"pnpm@'), encoding="utf-8", newline="\n")
    done = subprocess.run(
        [sys.executable, "-m", "lastro", "--vault", str(vault), "check", "--root", str(workspace), "--json"],
        capture_output=True, text=True, encoding="utf-8",
    )
    expect(done.returncode == 0, f"the anchor check failed: {done.stderr[-400:]}")
    anchor = json.loads(done.stdout)[0]
    if n % 8 == 4:
        expect(anchor["state"] == "broken", "the anchor did not break when the project changed")
    if n % 8 == 5:
        expect(anchor["state"] == "ok", "the anchor did not recover")

    # 4. two clients read at the same time
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda client: client.call("rules_for", tool="git", task_kind="push"), readers))
    for client, answer in zip(readers, answers):
        mine = [rule for rule in answer["in_force"] if rule["name"] == name]
        expect(len(mine) == 1, f"{client.name} does not see the promoted rule")
        if n % 2 == 0:
            expect("reworded by a person" in mine[0]["rule"], f"{client.name} got the text from before the edit")

    # what the person did reached the note, and the note is still a clean file
    data = note.read_bytes()
    expect(b"confirmed_on:" in data, "the promotion was not recorded in the note")
    expect(b"\r\n" not in data, "the note still has Windows line endings")
    if n % 5 == 0:
        expect(b"reviewed_by" in data, "a property added by hand was lost")
    if n >= 4:
        install = readers[0].call("rules_for", project="workstation", task_kind="install")
        expect(
            [rule["name"] for rule in install["under_review"]] == ["install-with-pnpm"] and not install["in_force"],
            "the rule behind the broken anchor is not under review",
        )


def run(cycles: int = 20, say: Callable[[str], None] = print) -> dict[str, Any]:
    workspace = harness.make_workspace()
    vault = workspace / "vault"
    rounds = []
    try:
        Store(vault).stats()
        with harness.Server(vault) as server:
            agent = server.client("agent")
            readers = [server.client("reader-a"), server.client("reader-b")]
            for n in range(1, cycles + 1):
                started = time.monotonic()
                try:
                    one_round(n, workspace, agent, readers)
                    outcome = {"round": n, "passed": True}
                except Exception as exc:  # noqa: BLE001 - a round that raises is a round that failed
                    outcome = {"round": n, "passed": False, "error": f"{type(exc).__name__}: {exc}"}
                outcome["seconds"] = round(time.monotonic() - started, 2)
                rounds.append(outcome)
                say(f"round {n:02d}: {'ok' if outcome['passed'] else 'FAILED ' + outcome['error']}  ({outcome['seconds']} s)")
            server_output = server.output()

        store = Store(vault)
        counts = store.stats()
        health = doctor.diagnose(store)
        passed = sum(1 for outcome in rounds if outcome["passed"])
        problems = []
        if counts["nodes"]["Rule"] != 5 + cycles:
            problems.append(f"expected {5 + cycles} rules, found {counts['nodes']['Rule']}")
        expected_active = 4 + cycles - (1 if cycles >= 4 else 0)
        if counts["rules_by_status"].get("active") != expected_active:
            problems.append(f"expected {expected_active} active rules, found {counts['rules_by_status'].get('active')}")
        if not health["healthy"] or health["totals"]["warning"]:
            problems.append("the doctor found: " + ", ".join(finding["code"] for finding in health["findings"]))
        if "Traceback" in server_output or "checkpoint failed" in server_output:
            problems.append("the server logged an error: " + server_output[-400:])
        return {
            "cycles": cycles,
            "passed": passed,
            "ok": passed == cycles and not problems,
            "problems": problems,
            "rules": counts["nodes"]["Rule"],
            "rules_by_status": counts["rules_by_status"],
            "seconds": round(sum(outcome["seconds"] for outcome in rounds), 1),
            "rounds": rounds,
        }
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cycles", type=int, default=20)
    parser.add_argument("--json-out", metavar="FILE")
    args = parser.parse_args()
    report = run(args.cycles)
    print(f"\n{report['passed']} of {report['cycles']} rounds passed in {report['seconds']} s. "
          f"Rules in the vault: {report['rules']} ({report['rules_by_status']}).")
    for problem in report["problems"]:
        print("PROBLEM: " + problem)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
