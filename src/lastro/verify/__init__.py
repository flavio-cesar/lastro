"""B2a: check what the readers wrote, with no model.

A cheap reader invents quotes and breaks the format. Everything here is
deterministic and runs in seconds:

    quotes.py   is the quote of a claim really in the file it names?
    outputs.py  one reader output file, line by line: valid records and why the rest is not
    ledger.py   the pack manifests, the reading ledger and the retry list
    marks.py    the owner's decision marks that no verified claim covers
    run.py      all of the above over a round, written to one folder

`python -m lastro verify --help` runs it.
"""

from __future__ import annotations


class VerifyError(ValueError):
    """An input of the verifier is wrong (inventory, manifest, profile). The message names the file."""
