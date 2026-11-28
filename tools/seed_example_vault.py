#!/usr/bin/env python3
"""Build the starter vault: five generic rules written from scratch.

The notes in `examples/starter-vault/` were produced by this script, through the same code
path every other write uses, so they are in the exact form Relate writes.
Running it again into an empty folder gives the same notes byte for byte.

    python tools/seed_example_vault.py --vault some/empty/folder

The target must hold a copy of `examples/starter-vault/ontology.yaml` and no notes yet.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lastro.model import LABELS, IncidentDraft, RuleDraft
from lastro.store import Store

FORCE_PUSH = IncidentDraft(
    name="force-push-erased-review-fixes",
    title="A force-push erased two review fixes",
    happened_on="2026-09-18",
    what_happened=(
        "An agent rebased a shared branch and force-pushed it. Two commits a reviewer had pushed "
        "that morning were gone, and nobody noticed until the release notes came out wrong."
    ),
)
LOCKFILE = IncidentDraft(
    name="two-lockfiles-broke-the-build",
    title="Two package managers, two lockfiles, one broken build",
    happened_on="2026-10-06",
    what_happened=(
        "One session installed with npm and another with pnpm. The two lockfiles disagreed, CI "
        "installed different versions than the workstation, and a day went into finding out why "
        "the tests only passed locally."
    ),
)
MIGRATION = IncidentDraft(
    name="migration-dropped-a-live-column",
    title="A migration dropped a column that still held data",
    happened_on="2026-10-21",
    what_happened=(
        "A schema migration ran straight against the shared database. It dropped a column that "
        "still held data, and the most recent backup was a day old."
    ),
)


def seed(store: Store) -> None:
    store.ensure_node("Project", "workstation", title="Example workstation")
    # `match` tells the before-tool hook which commands are this tool and this kind of task.
    store.ensure_node("Tool", "git", title="git", match="git")
    store.ensure_node("TaskKind", "push", title="Pushing commits", match="git push")
    store.ensure_node("TaskKind", "install", title="Installing dependencies")
    store.ensure_node("TaskKind", "migrate", title="Running a schema migration")
    store.ensure_node("TaskKind", "cleanup", title="Cleaning the working tree")
    store.ensure_node(
        "Family",
        "destructive-commands",
        title="Destructive commands",
        description="Commands that destroy work when they go wrong, with no undo.",
    )
    store.ensure_node(
        "Family",
        "package-management",
        title="Package management",
        description="Keeping installs reproducible across machines.",
    )
    store.record_anchor(
        "workstation-package-manager",
        kind="file",
        target="sandbox/workstation/package.json",
        expect='contains:"packageManager": "pnpm@',
        title="The workstation declares pnpm as its package manager",
        state="ok",  # true of sandbox/workstation/package.json as shipped
    )

    store.record_rule(
        RuleDraft(
            name="no-force-push-on-shared-branches",
            title="No force-push on shared branches",
            rule=(
                "Never force-push to a branch other people pull from. Add a new commit, or use "
                "--force-with-lease on a branch that is yours alone."
            ),
            why=(
                "A force-push silently discards commits that exist only on the remote. It cost a "
                "reviewer's work once and nobody noticed for a day."
            ),
            how_to_apply=(
                "Before any push that rewrites history, check who else has pushed to the branch. "
                "If anyone has, stop and ask."
            ),
            origin="human",
            severity="high",
            # A rule a machine can recognise may also refuse the command outright.
            enforce="deny git push --force | git push -f",
            created_on="2026-09-18",
            tools=("git",),
            task_kinds=("push",),
            family="destructive-commands",
            incident=FORCE_PUSH,
        ),
        status="active",
        confirmed_on="2026-09-19",
    )
    store.record_rule(
        RuleDraft(
            name="install-with-npm",
            title="Install with npm",
            rule="Install dependencies with npm install.",
            why="The project started on npm and kept a package-lock.json.",
            origin="human",
            severity="medium",
            created_on="2026-08-11",
            projects=("workstation",),
            task_kinds=("install",),
            family="package-management",
        ),
        status="superseded",
        confirmed_on="2026-08-11",
    )
    store.record_rule(
        RuleDraft(
            name="install-with-pnpm",
            title="Install with pnpm",
            rule="Install dependencies with pnpm, never with npm or yarn, so the project keeps a single lockfile.",
            why=(
                "Two package managers produced two lockfiles that disagreed, and CI built something "
                "different from the workstation."
            ),
            how_to_apply="Run pnpm install. If a guide says npm, use the pnpm equivalent.",
            origin="human",
            severity="medium",
            created_on="2026-10-06",
            projects=("workstation",),
            task_kinds=("install",),
            family="package-management",
            incident=LOCKFILE,
            anchors=("workstation-package-manager",),
            supersedes=("install-with-npm",),
        ),
        status="active",
        confirmed_on="2026-10-07",
    )
    store.record_rule(
        RuleDraft(
            name="rehearse-migrations-on-a-copy",
            title="Rehearse migrations on a copy",
            rule="Run every schema migration against a fresh copy of the database before it touches the shared one.",
            why="A migration that looked safe dropped a column that still held data.",
            how_to_apply=(
                "Restore the latest backup into a scratch database, run the migration there, compare "
                "row counts, and only then run it for real."
            ),
            origin="human",
            severity="high",
            created_on="2026-10-21",
            task_kinds=("migrate",),
            family="destructive-commands",
            incident=MIGRATION,
        ),
        status="active",
        confirmed_on="2026-10-22",
    )
    store.record_rule(
        RuleDraft(
            name="ask-before-cleaning-untracked-files",
            title="Ask before cleaning untracked files",
            rule="Ask before removing untracked files. Show the list first and wait for a yes.",
            why="Untracked files are often the only copy of someone's work in progress.",
            origin="human",
            severity="medium",
            created_on="2026-11-03",
            original_pt="Pergunte antes de remover arquivos não rastreados. Mostre a lista e espere o sim.",
            tools=("git",),
            task_kinds=("cleanup",),
            family="destructive-commands",
        ),
        status="active",
        confirmed_on="2026-11-03",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, metavar="DIR", help="empty folder that already holds a copy of ontology.yaml")
    args = parser.parse_args(argv)

    vault = Path(args.vault)
    if not (vault / "ontology.yaml").is_file():
        print(f"{vault} has no ontology.yaml: copy examples/starter-vault/ontology.yaml there first", file=sys.stderr)
        return 2
    if any((vault / label).exists() for label in LABELS):
        print(f"{vault} already holds notes: seed into an empty folder", file=sys.stderr)
        return 2

    store = Store(vault)
    with store.batch():
        seed(store)
    counts = store.stats()
    print("seeded:", ", ".join(f"{n} {label}" for label, n in counts["nodes"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
