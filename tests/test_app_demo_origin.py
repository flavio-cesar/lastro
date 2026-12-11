"""`lastro app --demo` shows each file where the invented notebook lives in the repository (examples/notebook-demo/...),
never its temporary copy; a real notebook keeps its real path. And the part of a path that differs between the two
sides of a card reads at AA contrast in both themes."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest

from lastro.app import start
from lastro.app.api import Api
from lastro.app.files import DEMO_SHOWN_AS, demo_origin, shown_origin
from test_brand import blocks, contrast

DECISIONS_CSS = Path(__file__).resolve().parents[1] / "src" / "lastro" / "app" / "assets" / "decisions.css"


def test_a_demo_file_is_named_by_its_place_in_the_repository(tmp_path):
    copy = tmp_path / "round" / "notebook-demo"
    assert demo_origin(copy / "work" / "studio" / "constitution.md", copy) == DEMO_SHOWN_AS + "/work/studio/constitution.md"
    assert demo_origin(tmp_path / "elsewhere.md", copy) is None


def test_the_demo_shows_no_temporary_path_and_a_real_notebook_its_own():
    ctx = start.demo_context("en")
    try:
        api = Api(ctx)
        origins = [side["origin"] for card in api.queue()["items"] for side in card.get("sides") or [] if side.get("origin")]
        note = api.read_file("studio/constitution.md")
        origins.append(note["origin"])
        assert len(origins) > 10
        user = os.environ.get("USERNAME") or os.environ.get("USER") or Path.home().name
        for origin in origins:
            assert origin.startswith(DEMO_SHOWN_AS + "/"), origin
            assert "AppData" not in origin and "Temp" not in origin and "lastro-app-demo" not in origin, origin
            assert user not in origin.split("/"), origin
        assert note["origin"] == DEMO_SHOWN_AS + "/work/studio/constitution.md"
        # the same files opened as a real notebook (not --demo): their real place, home written ~
        api.files.demo_copy = None
        real = api.read_file("studio/constitution.md")["origin"]
        assert real == shown_origin(Path(ctx.where.workspace.source).parent / "work" / "studio" / "constitution.md")
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)


def _rule(selector: str) -> dict[str, str]:
    css = re.sub(r"/\*.*?\*/", "", DECISIONS_CSS.read_text(encoding="utf-8"), flags=re.S)
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if sel.strip() == selector:
            return {k: re.search(r"var\((--[\w-]+)\)", v).group(1) for k, v in re.findall(r"([\w-]+)\s*:\s*([^;]+);", body) if "var(" in v}
    raise AssertionError(f"no rule {selector}")


@pytest.mark.parametrize("theme", [":root", '[data-theme="dark"]'])
def test_the_differing_part_of_a_path_reads_at_aa(theme):
    t = {**blocks()[":root"], **blocks()[theme]}
    mark = _rule(".loc-diff")
    ink = t[mark["color"]]
    for background in (mark["background"], _rule(".dec-side.kept .loc-diff")["background"]):
        assert contrast(ink, t[background]) >= 4.5, (theme, mark["color"], background, round(contrast(ink, t[background]), 2))
