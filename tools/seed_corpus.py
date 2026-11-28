#!/usr/bin/env python3
"""Build the vault this repository ships with.

The lessons come from a real workstation: they are rules a person gave to
coding agents, rewritten in English with generic labels for people, accounts,
platforms and paths. The incidents are told with invented details (numbers,
order of events, context), and some are invented from start to finish. Dates
carry only the year. The files the anchors look at, in `sandbox/workstation/`,
are example data too.

The notes in `vault/` were produced by this script from `tools/corpus.json`,
through the same code path every other write uses, so they are in the exact
form Relate writes. Running it again into an empty folder gives the same notes
byte for byte:

    python tools/seed_corpus.py --vault some/empty/folder

The target must hold a copy of `vault/ontology.yaml` and no notes yet.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from lastro.model import LABELS, IncidentDraft, RuleDraft
from lastro.store import Store

DATA = Path(__file__).resolve().with_name("corpus.json")

# The vocabulary a rule can be scoped to, in the order the notes are written.
VOCABULARY = (("Project", "projects"), ("Tool", "tools"), ("TaskKind", "task_kinds"), ("Family", "families"))


def load(path: Path = DATA) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def seed(store: Store, corpus: dict[str, Any]) -> None:
    for label, key in VOCABULARY:
        for entry in corpus[key]:
            store.ensure_node(label, **entry)
    incidents = {entry["name"]: IncidentDraft(**entry) for entry in corpus["incidents"]}
    for incident in incidents.values():
        store.record_incident(incident)
    for anchor in corpus["anchors"]:
        store.record_anchor(
            anchor["name"], anchor["kind"], anchor["target"], anchor["expect"], anchor["title"], anchor.get("state", "unknown")
        )

    # A rule only points at rules that already exist, so the order in the file matters.
    for rule in corpus["rules"]:
        store.record_rule(
            RuleDraft(
                name=rule["name"],
                title=rule["title"],
                rule=rule["rule"],
                why=rule["why"],
                how_to_apply=rule["how_to_apply"],
                origin="human",
                severity=rule["severity"],
                enforce=rule.get("enforce", "none"),
                created_on=rule["created_on"],
                original_pt=rule["original_pt"],
                projects=tuple(rule.get("projects", ())),
                tools=tuple(rule.get("tools", ())),
                task_kinds=tuple(rule.get("task_kinds", ())),
                family=rule["family"],
                incident=incidents.get(rule.get("incident", "")),
                anchors=tuple(rule.get("anchors", ())),
                supersedes=tuple(rule.get("supersedes", ())),
                conflicts_with=tuple(rule.get("conflicts_with", ())),
                extra={"review_reason": rule["review_reason"]} if rule.get("review_reason") else {},
            ),
            status=rule["status"],
            confirmed_on=rule["created_on"],  # dates carry only the year
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, metavar="DIR", help="empty folder that already holds a copy of ontology.yaml")
    args = parser.parse_args(argv)

    vault = Path(args.vault)
    if not (vault / "ontology.yaml").is_file():
        print(f"{vault} has no ontology.yaml: copy vault/ontology.yaml there first", file=sys.stderr)
        return 2
    if any((vault / label).exists() for label in LABELS):
        print(f"{vault} already holds notes: seed into an empty folder", file=sys.stderr)
        return 2

    store = Store(vault)
    with store.batch():  # one open, one save: about a hundred notes land together
        seed(store, load())
    counts = store.stats()
    print("seeded:", ", ".join(f"{n} {label}" for label, n in counts["nodes"].items()))
    print("rules by status:", ", ".join(f"{n} {status}" for status, n in counts["rules_by_status"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
