"""The hook: general rules when a session opens, the rule about an action right before it, and refusals."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time

import pytest

from conftest import REPO
from lastro import hook
from lastro.export import CONTEXT_LIMIT, read_index
from lastro.model import RuleDraft

PUSH = "[lastro:no-force-push-on-shared-branches]"
PNPM = "[lastro:install-with-pnpm]"
HOOK_FILE = REPO / "sandbox" / "workstation" / ".claude" / "hooks" / "lastro_hook.py"


@pytest.fixture
def project(store, workspace, monkeypatch):
    """The example project, with the index of the starter vault two folders up."""
    store.sync()
    for name in ("LASTRO_INDEX", "LASTRO_PROJECT", "LASTRO_TODAY", "CLAUDE_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    return workspace / "sandbox" / "workstation"


def start(project, session="s1", source="startup", agent="claude"):
    event = {"hook_event_name": "SessionStart", "source": source, "session_id": session, "cwd": str(project)}
    if agent == "agy":
        event = {"conversationId": session, "workspacePaths": [str(project)]}
    return hook.respond(agent, "SessionStart" if agent == "agy" else "", event)


def before(project, command, session="s1", tool="Bash", agent="claude"):
    event = {"hook_event_name": "PreToolUse", "session_id": session, "cwd": str(project), "tool_name": tool, "tool_input": {"command": command}}
    if agent == "agy":
        event = {"conversationId": session, "workspacePaths": [str(project)], "toolCall": {"name": "run_command", "args": {"CommandLine": command}}}
    return hook.respond(agent, "PreToolUse" if agent == "agy" else "", event)


def context(reply):
    return (reply or {}).get("hookSpecificOutput", {}).get("additionalContext", "")


def decision(reply):
    return (reply or {}).get("hookSpecificOutput", {}).get("permissionDecision")


def test_the_index_carries_what_the_hook_needs(store):
    store.sync()
    index = read_index(store.index_path)
    assert index["triggers"] == {"tools": {"git": ["git"]}, "task_kinds": {"push": ["git push"]}}
    push = next(entry for entry in index["rules"] if entry["slug"] == "no-force-push-on-shared-branches")
    assert push["enforce"] == "deny git push --force | git push -f"
    assert push["how"].startswith("Before any push that rewrites history")


def test_a_session_opens_with_full_rules_and_the_title_of_every_other(project):
    text = context(start(project))
    lines = text.splitlines()
    assert lines[0].startswith("Lastro rules in force here")
    # No command announces these three, so they come in full now.
    assert PNPM in text and "[lastro:rehearse-migrations-on-a-copy]" in text
    assert "[lastro:ask-before-cleaning-untracked-files]" in text
    # The hook recognises a push, so that rule is listed by title and its full text waits for the push.
    assert PUSH not in text
    assert lines[-2].startswith("Also in force, by title") and lines[-1] == "- No force-push on shared branches"
    assert len(text) <= CONTEXT_LIMIT


def test_when_room_is_short_reasons_go_first_and_then_the_least_severe_titles():
    def entry(n, severity, scoped):
        slug = f"rule-{n:02d}"
        rule = {"slug": slug, "tag": f"[lastro:{slug}]", "status": "active", "severity": severity, "title": f"Title of rule {n}",
                "rule": "Do the careful thing every single time.", "why": "It went wrong once and cost a day of work.",
                "tools": ["some-tool"] if scoped else [], "task_kinds": []}
        rule["line"] = f"- {rule['tag']} {rule['rule']} Why: {rule['why']}"
        return rule

    general = [entry(n, "high", False) for n in range(3)]
    scoped = [entry(n, "low" if n > 30 else "high", True) for n in range(10, 50)]
    text, shown = hook.session_start({}, general + scoped, [], 900, {})
    assert len(text) <= 900 and shown == ["rule-00", "rule-01", "rule-02"]
    assert "Why:" not in text  # the reasons made room for titles
    assert "- Title of rule 10" in text and "- Title of rule 49" not in text
    listed = sum(1 for line in text.splitlines() if line.startswith("- Title"))
    assert text.splitlines()[-1] == f"(+{40 - listed} more: ask the lastro rules_for tool)"
    # With room to spare the reasons stay.
    roomy, _ = hook.session_start({}, general + scoped[:3], [], 1500, {})
    assert roomy.count("Why:") == 6 and "by title" not in roomy  # nothing waits for an action here, so all six come in full


def test_the_rule_about_an_action_arrives_right_before_it(project):
    start(project)
    assert before(project, "git status") is None  # git, but not a push: nothing to say
    reply = before(project, "git push origin main")
    assert decision(reply) is None
    text = context(reply)
    assert text.startswith("Lastro rules about this action") and PUSH in text and "Why:" in text
    assert PNPM not in text


def test_a_rule_is_not_repeated_until_the_context_is_compacted(project):
    opening = context(start(project))
    assert context(before(project, "git push origin main")) != ""
    assert before(project, "git push origin main") is None
    assert start(project, source="resume") is None
    # Another session has seen nothing yet.
    assert PUSH in context(before(project, "git push", session="s2"))
    # After a compaction the earlier deliveries are gone from the context.
    assert context(start(project, source="compact")) == opening
    assert PUSH in context(before(project, "git push origin main"))


@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin main",
        "git push -f",
        "git -C ../repo push origin main --force",
        "cd repo && git push --force",
        'bash -lc "git push --force origin main"',
        "sudo git push -f",
        "C:/tools/git/bin/git.exe push --force",
        "echo done; (git push --force)",
    ],
)
def test_a_command_a_rule_denies_is_refused_with_what_to_do_instead(project, command):
    reply = before(project, command)
    assert decision(reply) == "deny"
    reason = reply["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith(f"{PUSH} Never force-push")
    assert "What to do instead: Before any push that rewrites history" in reason


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git push --force-with-lease origin my-branch",
        'git commit -m "never git push --force on main"',
        "echo 'git push -f is forbidden here'",
        "grep -r 'git push --force' docs/",
    ],
)
def test_what_only_mentions_a_denied_command_is_let_through(project, command):
    assert decision(before(project, command)) is None


def test_only_rules_in_force_refuse_and_a_rule_under_review_is_flagged(store, project):
    store.send_to_review("no-force-push-on-shared-branches", "The branch model changed.")
    reply = before(project, "git push --force origin main")
    assert decision(reply) is None
    text = context(reply)
    assert "Under review" in text and PUSH in text and "The branch model changed." in text


def test_rules_of_another_project_are_left_out(project, monkeypatch):
    monkeypatch.setenv("LASTRO_PROJECT", "another-project")
    text = context(start(project))
    assert PNPM not in text and "[lastro:rehearse-migrations-on-a-copy]" in text


def test_a_person_teaches_the_hook_a_new_action_in_the_note(store, project):
    note = store.vault / "TaskKind" / "install.md"
    note.write_bytes(note.read_bytes().replace(b"name: install\n", b"match: pnpm install, npm install\nname: install\n"))
    store.sync()
    assert PNPM not in context(start(project))  # it now waits for the install
    assert before(project, "pnpm add left-pad") is None
    assert PNPM in context(before(project, "pnpm install --frozen-lockfile"))


def test_a_stale_index_does_not_keep_an_expired_rule_in_force(store, project, monkeypatch):
    store.record_rule(
        RuleDraft(name="freeze-until-the-audit", title="Freeze until the audit", rule="No deploys.", origin="human", valid_until="2026-12-31"),
        status="active",
        confirmed_on="2026-11-01",
    )
    assert "[lastro:freeze-until-the-audit] No deploys." in context(start(project, session="before"))
    monkeypatch.setenv("LASTRO_TODAY", "2027-01-02")  # nobody opened the store since the date passed
    text = context(start(project, session="after"))
    assert "[lastro:freeze-until-the-audit] Freeze until the audit (valid_until 2026-12-31 passed" in text


def test_antigravity_gets_the_same_text_in_its_own_format(project):
    opening = start(project, agent="agy")
    text = opening["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert text == context(start(project, session="claude"))
    assert PNPM in text and "- No force-push on shared branches" in text
    assert before(project, "git status", agent="agy") == {"decision": "allow"}
    refusal = before(project, "git push --force", agent="agy")
    assert refusal["decision"] == "deny" and refusal["reason"].startswith(PUSH)


@pytest.mark.parametrize(
    "command, expected",
    [
        ("robocopy C:\\a D:\\b /MIR", [["robocopy", "a", "b", "/mir"]]),
        ('"C:\\Program Files\\Git\\bin\\git.exe" push', [["git", "push"]]),
        ("a && b || c; d | e", [["a"], ["b"], ["c"], ["d"], ["e"]]),
        ('git commit -m "fix; then push"', [["git", "commit", "-m", "fix; then push"]]),
        ("pwsh -Command \"robocopy a b /MIR\"", [["pwsh", "-command", "robocopy a b /mir"], ["robocopy", "a", "b", "/mir"]]),
        ("echo $(rsync --delete a b)", [["echo"], ["rsync", "--delete", "a", "b"]]),
        ("", []),
    ],
)
def test_a_command_line_is_read_as_words_per_command(command, expected):
    assert hook.segments(command) == expected


def test_a_phrase_matches_in_order_and_only_where_a_command_sits():
    assert hook.phrase_in(["git", "-c", "x", "push", "origin"], "git push")
    assert hook.phrase_in(["sudo", "rsync", "-a", "--delete"], "rsync --delete")
    assert not hook.phrase_in(["git", "pull"], "git push")
    assert not hook.phrase_in(["push", "git"], "git push")
    assert not hook.phrase_in(["echo", "one", "two", "three", "git", "push"], "git push")
    assert not hook.phrase_in(["git"], "")


def run_file(project, event, *arguments):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LASTRO_", "CLAUDE_"))}
    done = subprocess.run(
        [sys.executable, "-I", str(HOOK_FILE), *arguments],
        input=json.dumps(event), capture_output=True, text=True, env=env, timeout=30,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_the_hook_file_runs_alone_and_says_the_same_as_the_library(project):
    event = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "file", "cwd": str(project)}
    printed = json.loads(run_file(project, event))
    assert printed == start(project, session="library")
    refused = json.loads(run_file(project, {"hook_event_name": "PreToolUse", "session_id": "file", "cwd": str(project), "tool_name": "Bash", "tool_input": {"command": "git push -f"}}))
    assert refused["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_hook_is_silent_when_there_is_nothing_to_read(tmp_path, monkeypatch):
    event = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "x", "cwd": str(tmp_path)}
    assert run_file(tmp_path, event) == ""
    assert run_file(tmp_path, {"not": "an event"}) == ""
    broken = tmp_path / ".lastro" / "index.json"
    broken.parent.mkdir()
    broken.write_text("{not json", encoding="utf-8")
    assert run_file(tmp_path, event) == ""
    assert run_file(tmp_path, event, "--agent", "agy", "--event", "PreToolUse").strip() == '{"decision": "allow"}'


@pytest.mark.slow
def test_the_hook_answers_within_a_fraction_of_a_second(project):
    event = {"hook_event_name": "PreToolUse", "session_id": "speed", "cwd": str(project), "tool_name": "Bash", "tool_input": {"command": "git status"}}
    times = []
    for _ in range(20):
        began = time.perf_counter()
        run_file(project, event)
        times.append(time.perf_counter() - began)
    # The plan asks for a median under 300 ms on the author's workstation; a shared CI runner gets more room.
    assert statistics.median(times) < 1.5, sorted(times)
