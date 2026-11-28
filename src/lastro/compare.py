"""grep against the graph: ten questions about the same rules, asked two ways.

The rules of the vault are first written out as one flat memory file, the way
an agent's memory usually accumulates: every rule anyone ever wrote, one after
another, each with its text and its reason, and nothing that says which one
still holds. That is the corpus grep searches.

Then each question is answered twice. The graph answer comes from a named
query or a relationship, and is exact by construction: it is how the question
is defined. The grep answer is the set of rules whose text matches the
expression a person would plausibly type.

The comparison is not a race. The graph knows what it knows because someone
filled in the relationships. The table shows which questions a flat file can
still answer from its text, and which ones it cannot answer at all: what was
replaced, what conflicts, what depends on a fact that changed.

The questions are written for the vault this repository ships with.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

from lastro.store import Store, VaultError

# Statuses a flat file would hold: everything a person ever accepted. Nobody goes back to remove an old line.
WRITTEN_DOWN = ("active", "under_review", "superseded", "archived")

_ALL_RULES = (
    "MATCH (r:Rule) WHERE r.status IN $statuses "
    "RETURN r.name AS name, r.title AS title, r.status AS status, r.rule AS rule, "
    "r.why AS why, r.how_to_apply AS how ORDER BY r.name"
)


def flat_memory(store: Store) -> tuple[str, dict[str, str]]:
    """The vault as one flat memory file. Returns (text, {rule name: its section})."""
    rows = store.read_only(_ALL_RULES, {"statuses": list(WRITTEN_DOWN)}, limit=10_000)
    sections: dict[str, str] = {}
    for row in rows:
        parts = [f"## {row['title'] or row['name']}", "", (row["rule"] or "").strip()]
        if row["why"]:
            parts += ["", f"**Why:** {row['why'].strip()}"]
        if row["how"]:
            parts += ["", f"**How to apply:** {row['how'].strip()}"]
        sections[row["name"]] = "\n".join(parts)
    text = "# Memory\n\n" + "\n\n".join(sections.values()) + "\n"
    return text, sections


def grep(sections: dict[str, str], pattern: str) -> list[str]:
    """Names of the rules whose section matches the expression, case-insensitive."""
    expression = re.compile(pattern, re.IGNORECASE)
    return sorted(name for name, section in sections.items() if expression.search(section))


def _scoped(rows: list[dict[str, Any]]) -> list[str]:
    """Rules in force that name the situation, leaving out the ones that hold everywhere."""
    return sorted(row["rule"] for row in rows if row["projects"] or row["tools"] or row["task_kinds"])


def _linked_to(store: Store, relationship: str, target: str) -> list[str]:
    return sorted(link["from"].split("/", 1)[1] for link in store.links() if link["type"] == relationship and link["to"] == target)


def _replaced(store: Store) -> list[str]:
    return sorted({name for chain in store.supersession_chain() for name in chain["chain"][1:]})


def _successor(store: Store, rule: str) -> list[str]:
    return sorted({chain["chain"][0] for chain in store.supersession_chain(rule)})


def _in_conflict(store: Store) -> list[str]:
    return sorted({name for row in store.conflicts() for name in (row["rule"], row["other"])})


def _most_repeated_family(store: Store) -> list[str]:
    families = store.reoffending_families()
    return _linked_to(store, "IN_FAMILY", f"Family/{families[0]['family']}") if families else []


def _in_force_for_project(store: Store, project: str) -> list[str]:
    return sorted(row["rule"] for row in store.rules_for(project=project)["in_force"] if project in row["projects"])


# (question, how the graph answers, what answers it, expression a person would grep for, what to notice)
QUESTIONS: list[tuple[str, str, Callable[[Store], list[str]], str, str]] = [
    (
        "Which rules are about syncing folders?",
        "in-force (tool: file-sync, task: sync)",
        lambda s: _scoped(s.rules_for(tool="file-sync", task_kind="sync", strict=True)["in_force"]),
        r"sync|robocopy|rsync",
        "A question about a topic: the words are in the text.",
    ),
    (
        "Which rules are about rendering a video in the video channel?",
        "in-force (project: video-channel, task: render)",
        lambda s: _scoped(s.rules_for(project="video-channel", task_kind="render", strict=True)["in_force"]),
        r"render",
        "A question about a topic. grep returns every rule that mentions rendering.",
    ),
    (
        "Which rules are about replying to someone on the social network?",
        "in-force (tool: social-network, task: reply)",
        lambda s: _scoped(s.rules_for(tool="social-network", task_kind="reply", strict=True)["in_force"]),
        r"repl(y|ies|ying)",
        "A question about a topic: the words are in the text.",
    ),
    (
        "Which rules apply only to the video channel project?",
        "in-force (project: video-channel), APPLIES_TO a Project",
        lambda s: _in_force_for_project(s, "video-channel"),
        r"video",
        "The scope is a link, not a word: grep returns every rule that says 'video'.",
    ),
    (
        "Which rules stopped holding because a newer one replaced them?",
        "supersession-chain",
        _replaced,
        r"no longer|replac|supersed|obsolete|old rule",
        "A flat file keeps the old line and nothing marks it as replaced.",
    ),
    (
        "The rule that every session starts its own tool servers: what holds now?",
        "supersession-chain (rule: every-session-adds-its-own-set-of-tool-servers)",
        lambda s: _successor(s, "every-session-adds-its-own-set-of-tool-servers"),
        r"tool server",
        "grep finds the rule that holds and the one it replaced, with nothing to tell them apart.",
    ),
    (
        "Which rules in force contradict each other and can both apply at once?",
        "open-conflicts",
        _in_conflict,
        r"conflict|contradict|unless|except",
        "A contradiction is a relationship between two notes. No word in either says so.",
    ),
    (
        "Which rules were written for a machine with 16 GB of memory?",
        "ANCHORED_ON the-workstation-has-16-gb",
        lambda s: _linked_to(s, "ANCHORED_ON", "Anchor/the-workstation-has-16-gb"),
        r"16 ?GB|memory",
        "The two rules come back only because they say 'memory', among others that do. Nothing in the text says which ones depend on the number.",
    ),
    (
        "Which rules wait for a person to look at them again?",
        "status under_review",
        lambda s: sorted(row["rule"] for row in s.review_queue()["under_review"]),
        r"review|confirm|check again|still appl",
        "A flat file has no status. All grep has is every rule that says 'review' or 'confirm'.",
    ),
    (
        "Which kind of mistake came back most often, and which rules are about it?",
        "reoffending-families, IN_FAMILY",
        _most_repeated_family,
        r"memory|RAM",
        "The rules come back because they say 'memory'. Which kind of mistake came back most is not in any text: it is a count over links.",
    ),
]


def run(store: Store) -> dict[str, Any]:
    """Answer the ten questions both ways. The result holds no time and no path, so it is the same on every run."""
    text, sections = flat_memory(store)
    statuses = store.stats()["rules_by_status"]
    # Rules a flat file still shows although they are no longer in force.
    stale = {
        row["name"]
        for row in store.read_only("MATCH (r:Rule) WHERE r.status IN ['superseded', 'archived'] RETURN r.name AS name", limit=10_000)
    }
    questions = []
    for number, (question, how, answer, pattern, note) in enumerate(QUESTIONS, 1):
        try:
            expected = answer(store)
        except VaultError as exc:
            raise VaultError(f"question {number} could not be answered on this vault: {exc}") from exc
        returned = grep(sections, pattern)
        found = sorted(set(expected) & set(returned))
        extra = sorted(set(returned) - set(expected))
        questions.append(
            {
                "number": number,
                "question": question,
                "graph": {"how": how, "answer": expected},
                "grep": {
                    "expression": pattern,
                    "returned": len(returned),
                    "found": found,
                    "missed": sorted(set(expected) - set(returned)),
                    "extra": extra,
                    "stale_among_extra": sorted(name for name in extra if name in stale),
                    "characters_returned": sum(len(sections[name]) for name in returned),
                },
                "note": note,
            }
        )
    expected_total = sum(len(q["graph"]["answer"]) for q in questions)
    found_total = sum(len(q["grep"]["found"]) for q in questions)
    return {
        "vault": {"rules_written_down": len(sections), "by_status": statuses},
        "flat_file": {
            "characters": len(text),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        },
        "questions": questions,
        "totals": {
            "rules_the_graph_named": expected_total,
            "of_those_grep_found": found_total,
            "rules_grep_returned_that_were_not_asked_for": sum(len(q["grep"]["extra"]) for q in questions),
            "questions_grep_answered_in_full": sum(1 for q in questions if not q["grep"]["missed"]),
            "questions_grep_answered_in_full_with_nothing_extra": sum(
                1 for q in questions if not q["grep"]["missed"] and not q["grep"]["extra"]
            ),
        },
    }


def dump(result: dict[str, Any]) -> bytes:
    return (json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def digest(result: dict[str, Any]) -> str:
    return hashlib.sha256(dump(result)).hexdigest()


def table(result: dict[str, Any]) -> str:
    """The comparison as text for a terminal."""
    lines = [
        f"{result['vault']['rules_written_down']} rules written down "
        f"({', '.join(f'{n} {status}' for status, n in result['vault']['by_status'].items())}). "
        f"As one flat file: {result['flat_file']['characters']} characters.",
        "",
        f"{'#':>2}  {'question':66}  {'graph':>5}  {'grep found':>10}  {'extra':>5}",
    ]
    for q in result["questions"]:
        named = len(q["graph"]["answer"])
        lines.append(
            f"{q['number']:>2}  {q['question'][:66]:66}  {named:>5}  "
            f"{str(len(q['grep']['found'])) + ' of ' + str(named):>10}  {len(q['grep']['extra']):>5}"
        )
        stale = len(q["grep"]["stale_among_extra"])
        lines.append(f"      grep '{q['grep']['expression']}'. {q['note']}" + (f" ({stale} of the extra no longer in force)" if stale else ""))
    totals = result["totals"]
    lines += [
        "",
        f"The graph named {totals['rules_the_graph_named']} rules. grep found {totals['of_those_grep_found']} of them "
        f"and returned {totals['rules_grep_returned_that_were_not_asked_for']} that were not asked for.",
        f"In {totals['questions_grep_answered_in_full']} of {len(result['questions'])} questions grep returned every rule the graph named, "
        f"and in {totals['questions_grep_answered_in_full_with_nothing_extra']} of them nothing else.",
        "The graph answers are exact by construction: they come from relationships a person filled in.",
        f"sha256 of this result: {digest(result)}",
    ]
    return "\n".join(lines)


def write(result: dict[str, Any], flat_text: str, folder: Path) -> list[Path]:
    """Write the flat file and the result under `folder` (the repository's eval/ folder)."""
    baseline = folder / "baselines" / "flat-memory.md"
    outcome = folder / "results" / "compare.json"
    for path, data in ((baseline, flat_text.encode("utf-8")), (outcome, dump(result))):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return [baseline, outcome]
