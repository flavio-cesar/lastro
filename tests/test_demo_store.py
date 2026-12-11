"""The Relate store kept in examples/notebook-demo/store/ is the one `lastro demo-v2` builds, and opens as it is."""

from __future__ import annotations

import sys
from pathlib import Path

from lastro.graphload import queries as vault_queries

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import demo_store  # noqa: E402


def test_the_committed_store_matches_what_the_demo_builds(tmp_path: Path) -> None:
    fresh = demo_store.build(tmp_path / "store")
    found = demo_store.differences(demo_store.STORE, fresh)
    assert not found, "the store is out of date; run `python tools/demo_store.py`:\n" + "\n".join(found[:20])
    # and the check sees a change: one note edited by hand is caught
    note = next((fresh / "studio" / "Rule").glob("*.md"))
    note.write_bytes(note.read_bytes() + b"\n")
    assert demo_store.differences(demo_store.STORE, fresh) == [f"studio/Rule/{note.name}: differs"]


def test_the_committed_store_answers_a_query_and_stays_as_it_was() -> None:
    vault = demo_store.STORE / "studio"
    before = {r: (vault / r).read_bytes() for r in demo_store._kept(vault)}
    rows = vault_queries.run(vault, "coverage", today="2026-12-10")
    assert rows[0]["missing_cards"] == 0 and rows[0]["claims"] > 0
    assert {r: (vault / r).read_bytes() for r in demo_store._kept(vault)} == before


def test_the_readme_query_on_the_store_prints_what_the_readme_shows() -> None:
    import re
    import subprocess

    text = (REPO / "README.md").read_text(encoding="utf-8")
    section = text.split("### Open the store", 1)[1]
    code, shown = re.findall(r"```python\n(.*?)```\n\n```\n(.*?)```", section, re.S)[0]
    done = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == shown.strip()
