"""Two processes writing at the same time: no error, no lost note."""

from __future__ import annotations

import subprocess
import sys

import pytest

from lastro.export import read_index
from lastro.store import Store

WORKER = """
import sys
from lastro.model import RuleDraft
from lastro.store import Store

vault, worker, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
store = Store(vault)
for n in range(count):
    if n % 5 == 4:
        store.rules_for(project="workstation", tool="git", task_kind="push")  # readers take the same lock
    store.draft_rule(RuleDraft(name=f"{worker}-rule-{n:02d}", title=f"{worker} {n}", rule=f"Rule {n} from {worker}.", tools=("git",)))
print("done", worker)
"""


@pytest.mark.slow
def test_two_processes_fifty_writes_each(workspace):
    vault = workspace / "vault"
    Store(vault).stats()  # first open happens once, before the race
    workers = [
        subprocess.Popen([sys.executable, "-c", WORKER, str(vault), name, "50"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for name in ("alpha", "beta")
    ]
    results = [worker.communicate(timeout=600) for worker in workers]
    for worker, (out, err) in zip(workers, results):
        assert worker.returncode == 0, err[-2000:]
        assert out.startswith("done")
        assert "checkpoint failed" not in err, err[-2000:]

    store = Store(vault)
    counts = store.stats()
    assert counts["nodes"]["Rule"] == 5 + 100
    assert counts["rules_by_status"]["draft"] == 100
    notes = {path.stem for path in (vault / "Rule").glob("*.md")} - {"index"}
    expected = {f"{name}-rule-{n:02d}" for name in ("alpha", "beta") for n in range(50)}
    assert expected <= notes and len(notes) == 105
    # Drafts are not in force, so the index still lists the four active rules only.
    assert len(read_index(store.index_path)["rules"]) == 4
