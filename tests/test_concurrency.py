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


HOLDER = """
import sys, time
from pathlib import Path
from lastro.store import VaultLock

lock = VaultLock(Path(sys.argv[1]))
with lock:
    print("holding", flush=True)
    time.sleep(0.3)
for _ in range(120):  # six seconds of taking the lock straight back
    with lock:
        time.sleep(0.05)
"""


@pytest.mark.slow
def test_a_process_that_takes_the_lock_in_a_loop_does_not_starve_another(tmp_path):
    import time

    from lastro.store import VaultLock

    path = tmp_path / "state" / "vault.lock"
    holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "holding"
        started = time.monotonic()
        with VaultLock(path, timeout=30):
            waited = time.monotonic() - started
        # Without the waiting mark, the loop above gives the lock up for microseconds at a time
        # and a waiter gets in only when the loop ends.
        assert waited < 3.0, waited
        assert holder.poll() is None, "the holder was still in its loop when the waiter got in"
    finally:
        holder.kill()
        holder.communicate()
