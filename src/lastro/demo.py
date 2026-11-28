"""`python -m lastro demo`: the whole idea in one run, on a throwaway copy of the starter vault.

The starter vault (`examples/starter-vault/`) holds five generic rules, few
enough to follow one by one. Nothing here touches the repository: the demo
copies the notes and the example project to a temporary folder, works there
and removes it.
Every step checks its own result, so the demo doubles as a smoke test: it
exits with 0 only if everything behaved as described.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from lastro import anchors, hook, queries
from lastro.export import CONTEXT_LIMIT
from lastro.model import IncidentDraft, RuleDraft
from lastro.store import Store

GENERATED = ("index.md", "log.md")


class DemoFailure(AssertionError):
    """A step did not produce what it promises."""


def default_vault() -> Path:
    """The starter vault of this clone: the five rules this walk-through is written for."""
    return queries.directory().parent / "examples" / "starter-vault"


def copy_vault(source: Path, target: Path) -> Path:
    """Copy the notes and the ontology, leaving engine state and generated files behind."""

    def skip(folder: str, names: list[str]) -> list[str]:
        return [n for n in names if n.startswith(".") or n in GENERATED]

    shutil.copytree(source, target, ignore=skip)
    return target


def edit_status_in_note(note: Path, old: str, new: str) -> None:
    """Change the status line of a note, the way a person does in Obsidian's Properties panel."""
    text = note.read_text(encoding="utf-8")
    changed, count = re.subn(rf"(?m)^status: {re.escape(old)}$", f"status: {new}", text, count=1)
    if count != 1:
        raise DemoFailure(f"{note.name} has no 'status: {old}' line")
    note.write_bytes(changed.encode("utf-8"))


def _paced(say: Callable[[str], None]) -> Callable[[str], None]:
    """Wait for Enter before each numbered step after the first, for a screen recording."""
    steps = 0

    def paced(text: str) -> None:
        nonlocal steps
        if re.match(r"\n\d+\. ", text):
            steps += 1
            if steps > 1:
                try:
                    input("\n[Enter]")
                except EOFError:
                    pass  # nobody at the keyboard: go on
        say(text)

    return paced


# What an agent's hook would find in the environment of a real session. The demo
# sets them aside so that it shows the same thing wherever it runs.
HOOK_ENVIRONMENT = ("LASTRO_INDEX", "LASTRO_PROJECT", "LASTRO_TODAY", "CLAUDE_PROJECT_DIR")


def run(
    vault: Path | None = None, keep: bool = False, say: Callable[[str], None] = print, paced: bool = False
) -> int:
    if paced:
        say = _paced(say)
    source = (vault or default_vault()).resolve()
    if not (source / "ontology.yaml").is_file():
        say(f"No vault at {source}. Run the demo from a clone of the repository.")
        return 2
    sandbox = source.parent / "sandbox"
    if not sandbox.is_dir():
        sandbox = queries.directory().parent / "sandbox"  # the starter vault uses the example project of the clone
    if not sandbox.is_dir():
        say(f"The example project is missing ({sandbox}). Run the demo from a clone of the repository.")
        return 2

    workdir = Path(tempfile.mkdtemp(prefix="lastro-demo-"))
    checks = 0

    def expect(condition: Any, message: str) -> None:
        nonlocal checks
        if not condition:
            raise DemoFailure(message)
        checks += 1

    def names(rows: list[dict[str, Any]]) -> list[str]:
        return [row["rule"] for row in rows]

    try:
        copy_vault(source, workdir / "vault")
        shutil.copytree(sandbox, workdir / "sandbox")
        store = Store(workdir / "vault")
        package_json = workdir / "sandbox" / "workstation" / "package.json"

        say("Lastro demo. Everything below runs on a temporary copy of the starter vault.")

        say("\n1. The vault is a folder of notes that Relate reads as a graph")
        counts = store.stats()
        say("   " + ", ".join(f"{n} {label}" for label, n in counts["nodes"].items()))
        say("   rules by status: " + ", ".join(f"{n} {status}" for status, n in counts["rules_by_status"].items()))
        expect(counts["nodes"].get("Rule") == 5, "the starter vault should hold 5 rules")

        say("\n2. What holds here and now: project AND tool AND kind of task")
        pushing = store.rules_for(project="workstation", tool="git", task_kind="push")
        say("   pushing with git in 'workstation':")
        for row in pushing["in_force"]:
            say(f"     [{row['severity']}] {row['rule']}: {row['text']}")
        expect(names(pushing["in_force"]) == ["no-force-push-on-shared-branches"], "one rule should apply to a git push")
        installing = store.rules_for(project="workstation", task_kind="install")
        say("   installing dependencies in 'workstation':")
        for row in installing["in_force"]:
            say(f"     [{row['severity']}] {row['rule']}: {row['text']}")
        expect(names(installing["in_force"]) == ["install-with-pnpm"], "only the current install rule should be in force")
        elsewhere = store.rules_for(project="another-project", task_kind="install")
        say(f"   installing in another project: {len(elsewhere['in_force'])} rules, because that rule is tied to 'workstation'")
        expect(names(elsewhere["in_force"]) == [], "a project rule must not leak into another project")

        say("\n3. Why a rule exists: the incident behind it")
        reason = store.why("no-force-push-on-shared-branches")
        for incident in reason["incidents"]:
            say(f"   {incident['happened_on']}  {incident['title']}")
            say(f"   {incident['what_happened']}")
        expect(len(reason["incidents"]) == 1, "the rule should point at one incident")

        say("\n4. Nothing is deleted, only superseded")
        chains = store.supersession_chain("install-with-npm")
        for chain in chains:
            steps = [f"{name} ({status})" for name, status in zip(chain["chain"], chain["statuses"])]
            say("   " + "  replaced  ".join(steps))
        expect(
            chains and chains[0]["chain"] == ["install-with-pnpm", "install-with-npm"],
            "the old install rule should still be reachable from the new one",
        )

        say("\n5. Agents only draft. A person promotes")
        draft = store.draft_rule(
            RuleDraft(
                name="run-the-tests-before-pushing",
                title="Run the tests before pushing",
                rule="Run the test suite before every push and do not push while it fails.",
                why="A push with failing tests blocked everyone who pulled that afternoon.",
                origin="agent",
                tools=("git",),
                task_kinds=("push",),
                incident=IncidentDraft(
                    name="red-main-blocked-the-team",
                    title="A red main branch blocked the team",
                    what_happened="An agent pushed without running the tests. Main stayed red for three hours.",
                    happened_on="2026-11-20",
                ),
            )
        )
        say(f"   the agent drafted '{draft['name']}' (status: {draft['status']})")
        still = store.rules_for(project="workstation", tool="git", task_kind="push")
        say(f"   rules in force for a git push: {len(still['in_force'])}. The draft does not count")
        expect(names(still["in_force"]) == ["no-force-push-on-shared-branches"], "a draft must not be in force")

        note = store.note_path("Rule", draft["name"])
        expect(note.is_file(), "the draft should be a note on disk")
        edit_status_in_note(note, "draft", "active")
        say(f"   a person opens {note.parent.name}/{note.name} in Obsidian and changes status to active")
        after = store.rules_for(project="workstation", tool="git", task_kind="push")
        say(f"   rules in force for a git push: {len(after['in_force'])}")
        expect(
            sorted(names(after["in_force"])) == ["no-force-push-on-shared-branches", "run-the-tests-before-pushing"],
            "the promoted rule should now be in force",
        )
        promoted = store.get_rule(draft["name"])
        say(f"   Lastro noticed the edit and recorded confirmed_on = {promoted.get('confirmed_on')}")
        expect(promoted.get("confirmed_on") == store.today(), "the promotion date should be recorded")

        say("\n6. A rule that knows when it stops holding")
        first = anchors.check(store, workdir)
        say(f"   anchor '{first[0]['name']}' looks at {first[0]['target']}: {first[0]['state']}")
        expect([a["state"] for a in first] == ["ok"], "the anchor should hold at the start")

        original = package_json.read_text(encoding="utf-8")
        package_json.write_text(original.replace('"pnpm@9.12.0"', '"npm@10.9.0"'), encoding="utf-8")
        say("   the project switches its package manager: package.json now says npm")
        broken = anchors.check(store, workdir)
        say(f"   anchor: {broken[0]['state']} ({broken[0]['detail']})")
        say(f"   sent to review: {', '.join(broken[0]['demoted'])}")
        expect(broken[0]["state"] == "broken" and broken[0]["demoted"] == ["install-with-pnpm"], "the rule should drop to review")
        now = store.rules_for(project="workstation", task_kind="install")
        say(f"   installing in 'workstation': {len(now['in_force'])} in force, {len(now['under_review'])} under review")
        expect(names(now["in_force"]) == [] and names(now["under_review"]) == ["install-with-pnpm"], "the rule should be under review, not in force")
        say(f"   reason kept in the note: {now['under_review'][0]['review_reason']}")

        package_json.write_text(original, encoding="utf-8")
        restored = anchors.check(store, workdir)
        again = store.rules_for(project="workstation", task_kind="install")
        say(f"   package.json goes back to pnpm: anchor {restored[0]['state']}, rule still under review")
        say("   it does not come back on its own. A person decides whether it still holds")
        expect(restored[0]["state"] == "ok" and names(again["under_review"]) == ["install-with-pnpm"], "a recovered anchor must not restore the rule")

        # From here on the demo runs the hook an agent runs. It reads index.json, never the database.
        project_dir = workdir / "sandbox" / "workstation"
        set_aside = {name: os.environ.pop(name) for name in HOOK_ENVIRONMENT if name in os.environ}

        def hook_says(event: dict[str, Any]) -> dict[str, Any]:
            reply = hook.respond("claude", "", {"session_id": "demo", "cwd": str(project_dir), **event})
            return (reply or {}).get("hookSpecificOutput", {})

        def before(command: str) -> dict[str, Any]:
            return hook_says({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})

        try:
            say("\n7. A session opens: some rules in full, the others by title")
            block = hook_says({"hook_event_name": "SessionStart", "source": "startup"}).get("additionalContext", "")
            for line in block.splitlines():
                say("   " + line)
            say(f"   ({len(block)} characters, limit {CONTEXT_LIMIT})")
            expect(0 < len(block) <= CONTEXT_LIMIT, "the injected block should fit the limit")
            expect("[lastro:rehearse-migrations-on-a-copy]" in block, "delivered rules should carry their tag")
            expect("[lastro:no-force-push-on-shared-branches]" not in block, "the full rule about a push should wait for the push")
            expect("- No force-push on shared branches" in block, "a rule that waits for its action should be listed by title")

            say("\n8. With the action: the full rules about a push come when the agent pushes")
            say("   $ git status")
            say("     nothing to say: no rule is about that")
            expect(before("git status") == {}, "a command no rule is about should get no text")
            say("   $ git push origin main")
            arrived = before("git push origin main").get("additionalContext", "")
            for line in arrived.splitlines():
                say("     " + line)
            expect(
                "[lastro:no-force-push-on-shared-branches]" in arrived and "[lastro:run-the-tests-before-pushing]" in arrived,
                "both rules about a push should come with the push",
            )
            say("     (the agent reads this with the result of the command: in time for the next step, too late for this one)")
            say("   $ git push origin main   (later, same session)")
            say("     nothing: a rule is not repeated in the same session")
            expect(before("git push origin main") == {}, "a rule already delivered should not be repeated")

            say("\n9. A rule a machine can recognise can also say no")
            refused = before("git push --force origin main")
            say("   $ git push --force origin main")
            say(f"     DENIED. {refused.get('permissionDecisionReason', '')}")
            expect(refused.get("permissionDecision") == "deny", "a force-push should be refused")
            expect("What to do instead" in refused.get("permissionDecisionReason", ""), "a refusal should say what to do instead")
            say("   $ git push --force-with-lease origin my-branch")
            say("     allowed: the rule itself names this as the safe form")
            expect(before("git push --force-with-lease origin my-branch") == {}, "the safe form should not be refused")
        finally:
            os.environ.update(set_aside)

        say(f"\nDemo finished: {checks} checks passed. Nothing in the repository was touched.")
        if keep:
            say(f"The copy was kept at {workdir}")
        return 0
    except DemoFailure as failure:
        say(f"\nDemo FAILED: {failure}")
        return 1
    finally:
        if not keep:
            shutil.rmtree(workdir, ignore_errors=True)
