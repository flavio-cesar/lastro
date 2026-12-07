"""The app's Markdown renderer (src/lastro/app/assets/markdown.js), run by Node: tests/app_js/markdown.test.mjs.

The renderer builds nodes only; the test's fake DOM throws if anything sets innerHTML, and a
<script> in a note has to come out escaped, as text.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parent / "app_js" / "markdown.test.mjs"
ASSETS = Path(__file__).resolve().parents[1] / "src" / "lastro" / "app" / "assets"


def test_markdown_renderer_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed: the renderer's suite needs it")
    done = subprocess.run([node, str(SUITE)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "FAIL" not in done.stdout


def test_no_asset_parses_html_from_data():
    """No module of the front sets innerHTML, outerHTML or insertAdjacentHTML, nor uses eval."""
    for path in ASSETS.rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        for word in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "eval(", "new Function("):
            assert word not in text, f"{path.name} uses {word}"


def test_front_modules_stay_small():
    for path in list(ASSETS.rglob("*.js")) + list(ASSETS.rglob("*.css")) + list(ASSETS.parent.glob("*.py")):
        lines = path.read_text(encoding="utf-8").count("\n")
        assert lines <= 420, f"{path.name} has {lines} lines; split it"


def test_styles_use_only_the_brand_tokens():
    """Colours and fonts come from --lt-* variables: no hex colour or font family outside tokens.css."""
    import re

    for path in ASSETS.glob("*.css"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", text), f"{path.name} has a loose colour"
        assert not re.search(r"\brgba?\(|\bhsla?\(", text), f"{path.name} has a loose colour"
        for match in re.finditer(r"font(?:-family)?\s*:\s*([^;]+);", text):
            assert "var(--lt-font" in match.group(1) or match.group(1).strip() in ("inherit",), f"{path.name}: {match.group(0)}"
