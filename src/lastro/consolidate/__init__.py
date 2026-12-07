"""B9: the agents' own memories, consolidated into the notebooks without losing a word.

An agent keeps notes on its own, outside the notebooks (Claude Code's
`memory/` folder with its MEMORY.md index, Codex's memories, Antigravity's
brain). This step copies all of them, routes each note to a notebook, gives it
a label, reconciles it with what the notebook already says, and proves that
nothing was left behind:

    notes.py      walk and read the memory folders (only reads; `segredos/` is never entered)
    freeze.py     the frozen copy, checked by hash, with its manifest
    route.py      which notebook: keywords from a file in the output folder, then the readers
    reconcile.py  which label, and copy, newer, conflict, stale state or new
    build.py      the ledger rows, the queue items and one plan per vault
    prove.py      the three accounts of the coverage proof
    command.py    `lastro consolidate`

The memory folders and the notebooks are never written. Vaults are written
only with `--load`.
"""

from __future__ import annotations


class ConsolidateError(RuntimeError):
    """Consolidation cannot run. The message says which file or option and why."""


from lastro.consolidate.command import run, short_text  # noqa: E402  (after the error the steps import)

__all__ = ["ConsolidateError", "run", "short_text"]
