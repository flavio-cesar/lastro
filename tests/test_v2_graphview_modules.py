"""The graph page as modules (B15c): small files, one entry (`mountGraph`), a bundle
that opens from disk, and the panels the owner asked to be shorter."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from lastro.graphview import demo_data
from lastro.graphview.bundle import ASSETS, BundleError, bundle, module_order
from lastro.graphview.export import write_graph


def modules() -> list[Path]:
    return sorted(ASSETS.rglob("*.js"))


def test_no_module_is_long() -> None:
    lengths = {p.relative_to(ASSETS).as_posix(): len(p.read_text(encoding="utf-8").splitlines()) for p in modules()}
    assert len(lengths) >= 12, lengths
    assert max(lengths.values()) <= 400, lengths


def test_every_module_is_part_of_the_page_and_the_entry_says_how_to_mount() -> None:
    assert set(module_order("page.js")) == {p.resolve() for p in modules()}
    head = (ASSETS / "main.js").read_text(encoding="utf-8").split("*/")[0]
    for word in ("mountGraph(el", "data", "details", "lang", "theme", "onOpenFile(path, line)", "onSelect(id)", "onDecide(item)",
                 "focus(id)", "setQuestion(", "setTheme(", "destroy()"):
        assert word in head, word


def test_the_bundle_is_one_classic_script(tmp_path: Path) -> None:
    text = bundle("page.js")
    assert not re.search(r"^\s*(import|export)\s", text, re.M)
    assert "function mountGraph(el, opts)" in text and "window.LastroGraph" in text
    if shutil.which("node"):
        path = tmp_path / "graph.js"
        path.write_text(text, encoding="utf-8")
        assert subprocess.run(["node", "--check", str(path)], capture_output=True).returncode == 0


def test_the_bundle_refuses_what_it_cannot_join(tmp_path: Path) -> None:
    (tmp_path / "a.js").write_text('import thing from "./b.js";\n', encoding="utf-8")
    with pytest.raises(BundleError, match="cannot join"):
        bundle("a.js", tmp_path)
    (tmp_path / "a.js").write_text('import { f } from "./b.js";\nexport function g() { return f(); }\n', encoding="utf-8")
    (tmp_path / "b.js").write_text("export function f() { return 1; }\nfunction g() {}\n", encoding="utf-8")
    with pytest.raises(BundleError, match="both declare g"):
        bundle("a.js", tmp_path)
    (tmp_path / "b.js").write_text('import { g } from "./a.js";\nexport function f() { return 1; }\n', encoding="utf-8")
    with pytest.raises(BundleError, match="circle"):
        bundle("a.js", tmp_path)


def test_the_canvas_reads_the_brand_tokens_only(tmp_path: Path) -> None:
    style = (ASSETS / "graph.css").read_text(encoding="utf-8")
    used = set(re.findall(r"var\((--[a-z0-9-]+)", style))
    allowed = {f"--lt-{n}" for n in ("bg", "surface", "surface-2", "surface-3", "text", "text-2", "muted", "line", "accent", "accent-text",
                                     "danger", "warn", "ok", "focus", "font-ui", "font-read", "font-mono", "ease", "dur")}
    allowed |= {f"--lt-fam-{i}" for i in range(1, 9)} | {f"--lt-fs-{i}" for i in range(1, 7)}
    allowed |= {f"--lt-radius-{s}" for s in "sml"} | {"--lt-shadow-1", "--lt-shadow-2"}
    allowed |= {"--dc", "--qc"}  # a dot's and a quote's own colour, set inline from a token
    allowed |= {"--graph-cover-r"}  # how much of the block a host's drawer covers on the right, a length set inline (camera.js)
    assert used <= allowed, used - allowed
    script = bundle("page.js")
    assert 'return "--lt-" + (key.indexOf("fam-")' in script and "--lt-font-ui" in script  # families and fonts come from the tokens
    assert "prefers-reduced-motion" not in style and "prefers-reduced-motion" not in script
    assert not re.search(r"--lt-[a-z0-9-]+\s*:", style)  # graph.css only reads tokens; lastro/brand/tokens.css defines them


def test_the_static_page_carries_the_brand_with_it(tmp_path: Path) -> None:
    write_graph(*demo_data.demo_notebook(), tmp_path / "page")
    css = (tmp_path / "page" / "assets" / "graph.css").read_text(encoding="utf-8")
    html = (tmp_path / "page" / "index.html").read_text(encoding="utf-8")
    brand = ASSETS.parents[1] / "brand"
    assert css.startswith((brand / "tokens.css").read_text(encoding="utf-8").strip()[:200])
    assert css.count('url("data:font/woff2;base64,') == 3 and "url(\"atkinson" not in css  # file:// blocks font files
    script = bundle("page.js")
    named = set(re.findall(r'"(i-[a-z0-9-]+)"', script)) & set(re.findall(r'<symbol id="([^"]+)"', (brand / "icons.svg").read_text(encoding="utf-8")))
    inline = set(re.findall(r'<symbol id="([^"]+)"', html))
    assert named and inline == named  # the symbols the page uses, and only those
    assert "icons.svg#" not in script  # the static page points at its inline symbols


def test_the_panels_lost_the_copy_blocks_and_the_raw_reading_list(tmp_path: Path) -> None:
    script = bundle("page.js")
    for gone in ("Copiar comando", "Copy command", "Copiar frase", "navigator.clipboard", "execCommand"):
        assert gone not in script, gone
    assert "decidir no app" in script and "onDecide" in script and "onOpenFile" in script
    # the agent's statement is read for its tokens, never shown as it is
    panels = (ASSETS / "panels.js").read_text(encoding="utf-8")
    assert 'n.type === "Agent") { renderReads(' in panels


def test_labels_are_drawn_on_their_own_layer_above_the_notes() -> None:
    labels = (ASSETS / "render" / "labels.js").read_text(encoding="utf-8")
    assert "v.lctx" in labels and "v.ctx" not in labels  # never on the canvas of the notes
    for name in ("background.js", "edges.js", "nodes.js"):
        text = (ASSETS / "render" / name).read_text(encoding="utf-8")
        assert "fillText(v.labelText" not in text and "drawCard" not in text, name
    markup = (ASSETS / "dom.js").read_text(encoding="utf-8")
    assert markup.index('class="map"') < markup.index('class="overlay"') < markup.index('class="labels"')


def test_the_export_writes_the_bundle(tmp_path: Path) -> None:
    write_graph(*demo_data.demo_notebook(), tmp_path / "page")
    assert (tmp_path / "page" / "assets" / "graph.js").read_text(encoding="utf-8") == bundle("page.js")


def test_the_map_calls_a_rule_a_rule_as_the_drawer_and_the_reader_do() -> None:
    """QA-2026-12-09-207: the same kind was "Lei" on the Map (canvas, list, key) and "Regra" in the drawer and the Reader."""
    words = (ASSETS / "strings.js").read_text(encoding="utf-8")
    for old in ('"Lei"', '"Leis"', "lei pesa", '"Law"', '"Laws"', "law weighs"):
        assert old not in words, old
    for new in ('rule: "Regra"', 'rule: "Regras"', 'law: "Regra"', "Qual regra pesa mais?", 'rule: "Rule"', 'rule: "Rules"', 'law: "Rule"', "Which rule weighs most?"):
        assert new in words, new
    app = (ASSETS.parents[1] / "app" / "assets" / "i18n.js").read_text(encoding="utf-8")
    assert "Qual regra pesa mais" in app and "Which rule weighs most" in app and "lei pesa" not in app
