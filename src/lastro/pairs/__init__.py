"""B6b: the pairs that may conflict, the judge and the decision queue.

Reading is local, comparing is global: no model ever sees the whole notebook.
The claims every platform found are unified and routed, a deterministic pass
finds the few pairs worth a look, a cheap model judges them, a medium model
judges again what is unsure or would take a rule out of force, and pure
functions turn every verdict into an item of the queue, with a proposal by
precedence. Nothing here writes in a notebook: a person approves each item.

    claims.py      one claim per claim id, the platforms that found it, its source and its route
    candidates.py  the pairs worth judging, with no model (same quote, subject, scope, words, status)
    judge.py       request files, one agent CLI run per batch, answers checked, retries, escalation
    queue.py       precedence (plan 4.3) and priority (plan 5.2): the `resolution` records

    lastro pairs    --verified ... --inventory ... --workspace ... --out DIR
    lastro judge    --candidates DIR/candidates.jsonl --level cheap --out DIR [--dry-run]
    lastro resolve  --pairs DIR/pairs.jsonl --claims DIR/claims.jsonl --out DIR
"""

from __future__ import annotations


class PairsError(ValueError):
    """An input of the pair step is wrong. The message names the file."""
