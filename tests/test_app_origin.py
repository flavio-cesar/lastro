"""QA-2026-12-10 F-17: the app shows where a file really is.

Two copies of one skill, in `.agents/` and `.claude/`, were named by the last parts of their paths
and read as the same file on a "Repeated" card. The server now sends the real place of each file
(home written `~`), on every card side and with every note it reads.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from lastro.app import start
from lastro.app.api import Api
from lastro.app.files import shown_origin


def test_origin_writes_home_as_tilde_and_keeps_every_folder(tmp_path: Path) -> None:
    home = tmp_path / "Someone Private"
    a = home / "Projetos" / "ws" / ".agents" / "skills" / "orq" / "SKILL.md"
    b = home / "Projetos" / "ws" / ".claude" / "skills" / "orq" / "SKILL.md"
    shown_a, shown_b = shown_origin(a, home), shown_origin(b, home)
    assert shown_a == str(Path("~") / "Projetos" / "ws" / ".agents" / "skills" / "orq" / "SKILL.md")
    assert shown_a != shown_b and ".claude" in shown_b
    assert "Someone Private" not in shown_a
    outside = tmp_path / "elsewhere" / "AGENTS.md"
    assert shown_origin(outside, home) == str(outside)


@pytest.fixture()
def demo():
    ctx = start.demo_context("en")
    try:
        yield ctx
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)


def test_every_card_side_and_every_note_carry_their_origin(demo) -> None:
    api = Api(demo)
    sides = [s for item in api.queue()["items"] for s in item["sides"] if s.get("path")]
    assert sides, "the demo queue has cards with files"
    for side in sides:
        tail = side["path"].split("/", 1)[1].replace("@extra/~/", "").replace("@extra/", "").split("/")
        assert Path(side["origin"]).parts[-len(tail):] == tuple(tail), side
    note = api.read_file(sides[0]["path"])
    assert note["origin"] == sides[0]["origin"]
