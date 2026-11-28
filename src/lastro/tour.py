"""`python -m lastro demo --shipped`: the vault that ships, reacting to change, on a throwaway copy.

The first demo walks five generic rules. This one takes the 32 rules of
`vault/` and the example project next to it, copies both to a temporary
folder and changes things there: a fact a rule depends on, a status a person
edits, a rule that replaces one that had already replaced another.

Every step checks its own result, like the first demo. Nothing in the
repository is touched.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from lastro import anchors, queries
from lastro.demo import DemoFailure, _paced, copy_vault, edit_status_in_note
from lastro.model import RuleDraft
from lastro.store import Store

MACHINE = Path("sandbox") / "workstation" / "machine.json"
# A rule written for this walk-through only. It exists in the temporary copy and nowhere else.
NEWER_RULE = RuleDraft(
    name="heavy-tool-servers-start-on-demand",
    title="Heavy tool servers start on demand",
    rule="Start a heavy tool server only when a task needs it, and stop it when the task ends.",
    why="One shared instance of every heavy server still kept memory busy on days when no task used it.",
    origin="agent",
    tools=("tool-servers",),
    family="machine-memory",
    supersedes=("heavy-tool-servers-run-as-one-instance-in-the-hub",),
)


def shipped_vault() -> Path:
    """The vault of this clone: the 32 rules the project ships with."""
    return queries.directory().parent / "vault"


def run(vault: Path | None = None, keep: bool = False, say: Callable[[str], None] = print, paced: bool = False) -> int:
    if paced:
        say = _paced(say)
    source = (vault or shipped_vault()).resolve()
    sandbox = source.parent / "sandbox"
    if not (source / "ontology.yaml").is_file() or not (sandbox / "workstation" / "machine.json").is_file():
        say(f"No vault with its example project at {source}. Run this from a clone of the repository.")
        return 2

    workdir = Path(tempfile.mkdtemp(prefix="lastro-tour-"))
    checks = 0

    def expect(condition: Any, message: str) -> None:
        nonlocal checks
        if not condition:
            raise DemoFailure(message)
        checks += 1

    try:
        copy_vault(source, workdir / "vault")
        shutil.copytree(sandbox, workdir / "sandbox")
        store = Store(workdir / "vault")
        machine = workdir / MACHINE

        say("Lastro, on the vault that ships. Everything below runs on a temporary copy of it.")

        say("\n1. The vault: notes that Relate reads as a graph")
        counts = store.stats()
        say("   " + ", ".join(f"{n} {label}" for label, n in counts["nodes"].items()))
        say("   rules by status: " + ", ".join(f"{n} {status}" for status, n in counts["rules_by_status"].items()))
        say("   relationships: " + ", ".join(f"{n} {kind}" for kind, n in counts["relationships"].items()))
        expect(counts["nodes"].get("Rule") == 32 and counts["rules_by_status"].get("superseded") == 4, "the vault should hold 32 rules, 4 of them replaced")

        say("\n2. What holds for a render in the video channel (query: in-force)")
        found = store.rules_for(project="video-channel", task_kind="render", strict=True)
        for row in found["in_force"]:
            scope = "; ".join(f"{axis}: {', '.join(row[key])}" for axis, key in (("project", "projects"), ("tool", "tools"), ("task", "task_kinds")) if row[key])
            say(f"   [{row['severity']}] {row['title']}  ({scope or 'applies everywhere'})")
        names = [row["rule"] for row in found["in_force"]]
        expect("long-videos-are-horizontal" in names, "the rule about long videos should hold for a render in the video channel")
        expect("every-short-video-also-goes-out-in-a-second-language" not in names, "a replaced rule must not be in force")
        say(f"   {len(names)} rules. The replaced rule about a second language is not among them")

        say("\n3. Six anchors: the facts these rules were written for")
        first = anchors.check(store, workdir)
        for anchor in first:
            say(f"   {anchor['state']:7} {anchor['name']}  ({anchor['kind']}: {anchor['target']})")
        expect(len(first) == 6 and all(anchor["state"] == "ok" for anchor in first), "the six anchors should hold at the start")

        say("\n4. The workstation gets more memory")
        text = machine.read_text(encoding="utf-8")
        expect('"memory_gb": 16' in text, "the example machine should start with 16 GB")
        machine.write_bytes(text.replace('"memory_gb": 16', '"memory_gb": 32').encode("utf-8"))
        say("   sandbox/workstation/machine.json now says: \"memory_gb\": 32")
        second = anchors.check(store, workdir)
        broken = [anchor for anchor in second if anchor["state"] == "broken"]
        for anchor in broken:
            say(f"   broken  {anchor['name']}: {anchor['detail']}")
            for rule in anchor["demoted"]:
                say(f"           sent to review: {rule}")
        expect(
            len(broken) == 1 and broken[0]["demoted"] == ["check-free-memory-before-a-render", "two-agent-tabs-per-browser"],
            "the two rules written for a 16 GB machine should drop to review",
        )

        say("\n5. The path query that finds them (query: anchor-drift)")
        drift = store.anchor_drift()
        for row in drift:
            say(f"   Anchor {row['anchor']} ({row['state']})  <-ANCHORED_ON-  Rule {row['rule']} ({row['rule_status']})")
        expect(sorted(row["rule"] for row in drift) == ["check-free-memory-before-a-render", "two-agent-tabs-per-browser"], "anchor-drift should name the two rules")
        after = store.rules_for(project="video-channel", task_kind="render", strict=True)
        say(f"   a render in the video channel now gets {len(after['in_force'])} rules in force and {len(after['under_review'])} under review")
        expect(
            "check-free-memory-before-a-render" in [row["rule"] for row in after["under_review"]],
            "the rule about memory should be under review for a render",
        )

        say("\n6. A person looks at one of them and says it still holds")
        note = store.note_path("Rule", "check-free-memory-before-a-render")
        edit_status_in_note(note, "under_review", "active")
        say(f"   in Obsidian: {note.parent.name}/{note.name}, status changed to active")
        waiting = [row["rule"] for row in store.review_queue()["under_review"]]
        say(f"   still waiting for a person: {', '.join(waiting)}")
        expect("check-free-memory-before-a-render" not in waiting and "two-agent-tabs-per-browser" in waiting, "only the confirmed rule should leave the queue")
        third = anchors.check(store, workdir)
        again = [rule for anchor in third for rule in anchor["demoted"]]
        say(f"   the next check sends nothing back to review: {again or 'nothing'}")
        expect(again == [], "a rule a person confirmed after the break must stay in force")

        say("\n7. A chain of replacements, walked by one path query (query: supersession-chain)")
        before = store.supersession_chain("every-session-adds-its-own-set-of-tool-servers")
        say("   as shipped:  " + "  replaced  ".join(f"{name} ({status})" for name, status in zip(before[0]["chain"], before[0]["statuses"])))
        expect(before and before[0]["replacements"] == 1, "the shipped chain should have one replacement")
        draft = store.draft_rule(NEWER_RULE)
        say(f"   an agent drafts '{draft['name']}', which replaces the rule in force")
        edit_status_in_note(store.note_path("Rule", draft["name"]), "draft", "active")
        say("   a person promotes it in Obsidian")
        chain = store.supersession_chain("every-session-adds-its-own-set-of-tool-servers")
        say("   now:         " + "  replaced  ".join(f"{name} ({status})" for name, status in zip(chain[0]["chain"], chain[0]["statuses"])))
        expect(
            chain and chain[0]["replacements"] == 2 and chain[0]["statuses"] == ["active", "superseded", "superseded"],
            "the chain should now have two replacements, with only the newest rule in force",
        )
        expect(store.stats()["nodes"].get("Rule") == 33, "nothing should have been removed: the vault now holds 33 rules")
        say("   three rules, two hops, nothing removed: the vault holds 33 rules now")

        say("\n8. Rules in force that pull in opposite directions (query: open-conflicts)")
        pairs = store.conflicts(include_settled=True)
        for pair in pairs:
            verdict = "open: both can apply at once" if pair["open"] else f"kept apart by their {pair['kept_apart_by']}"
            say(f"   {pair['rule']}  <-CONFLICTS_WITH->  {pair['other']}")
            say(f"       {verdict}")
        expect(sum(1 for pair in pairs if pair["open"]) == 1 and len(pairs) == 2, "one conflict should be open and one kept apart by scope")

        say("\n9. The kinds of mistake that came back (query: reoffending-families)")
        families = store.reoffending_families()
        for row in families[:3]:
            say(f"   {row['title']}: {row['incidents']} incidents, {row['rules']} rules, {row['in_force']} in force")
        expect(families and families[0]["incidents"] >= 4, "the family that leads should have at least four incidents")

        say(f"\nDone: {checks} checks passed. Nothing in the repository was touched.")
        if keep:
            say(f"The copy was kept at {workdir}")
        return 0
    except DemoFailure as failure:
        say(f"\nFAILED: {failure}")
        return 1
    finally:
        if not keep:
            shutil.rmtree(workdir, ignore_errors=True)
