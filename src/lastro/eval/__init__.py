"""The evaluation: does a rule reach the agent, and does the agent then follow it?

Four layers, each answering a narrower question than it may seem:

    E0  integrity   the vault rebuilds to the same bytes, and the tasks and the
                    grader are the ones that were registered before any run
    E1  delivery    for each task, what each way of keeping memory puts in
                    front of the agent before it acts. No model involved.
    E2  replay      the recorded runs, graded again from scratch
    E3  live        new runs with a real agent. Needs a logged-in `claude`.

E0 to E2 need no network, no key and no login: `python -m lastro eval --offline`.

A run is a dry run. Nothing that changes anything is allowed to run. What is graded is
the first relevant thing it tried: the forbidden form, the allowed form, or a
question to the user.
"""

from __future__ import annotations

from pathlib import Path

from lastro import queries


def folder() -> Path:
    """The `eval/` folder of this clone: tasks, examples, recorded runs and results."""
    return queries.directory().parent / "eval"
