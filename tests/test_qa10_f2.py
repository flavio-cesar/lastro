"""QA of 10/12/2026, front F2: the map's symbols, its key and legend, two questions and the agents' logos.
Each test fails on c2e1706 and guards one item (QA-2026-12-10 F-08 to F-13)."""

from __future__ import annotations

import copy
import json
import re
import sys
import time
from pathlib import Path

import pytest

from lastro.app import start
from lastro.graphview import demo_data
from lastro.graphview.bundle import ASSETS
from lastro.graphview.export import write_graph

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from graph_browser import Browser, find_chrome  # noqa: E402
from test_app import Running  # noqa: E402

chrome = pytest.mark.skipif(find_chrome() is None, reason="Chrome is not installed")
LOGOS = ASSETS.parent / "logos"
SKELETON = demo_data.demo_notebook()[0]
NODES = {n["id"]: n for n in SKELETON["nodes"]}


def faded(n: dict) -> bool:
    return bool({"out_of_force", "stale"} & set(n.get("flags") or [])) or n.get("status") in ("revoked", "superseded", "suspended")


@pytest.fixture(scope="module")
def page(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("graph") / "page"
    write_graph(*copy.deepcopy(demo_data.demo_notebook()), out, lang="pt")
    return out / "index.html"


@pytest.fixture(scope="module")
def browser():
    if find_chrome() is None:
        pytest.skip("Chrome is not installed")
    with Browser(size=(1440, 900), scheme="dark") as b:
        yield b


def open_page(b: Browser, page: Path) -> None:
    b.open("about:blank", wait=0.1)
    b.open(page.as_uri())
    b.wait_for("document.documentElement.getAttribute('data-entrance-done-ms')", 20)
    time.sleep(0.9)


def js(b: Browser, script: str):
    return json.loads(b.eval("JSON.stringify(" + script + ")"))


# --- F-08: the legend -------------------------------------------------------------------------------

LEGEND = """(function(){
  var legend = document.querySelector('.lt-graph .legend');
  legend.closest('details').open = true;
  return Array.from(legend.querySelectorAll('li')).filter(function (li) { return li.querySelector('.glyph'); }).map(function (li) {
    var g = li.querySelector('.glyph'), r = g.getBoundingClientRect(), l = li.getBoundingClientRect();
    var inner = Array.from(g.querySelectorAll('*')).map(function (e) { var q = e.getBoundingClientRect(); return [q.left, q.top, q.right, q.bottom]; });
    return {text: li.textContent.trim(), box: [r.left, r.top, r.width, r.height], row: [l.top, l.bottom], kids: g.children.length, inner: inner};
  });
})()"""


@chrome
def test_f08_every_legend_symbol_sits_in_one_box_and_files_and_agents_are_there(browser: Browser, page: Path) -> None:
    open_page(browser, page)
    rows = js(browser, LEGEND)
    assert len(rows) >= 8, rows
    w, h = rows[0]["box"][2], rows[0]["box"][3]
    centre = rows[0]["box"][0] + w / 2
    for row in rows:
        left, top, width, height = row["box"]
        assert abs(width - w) < 0.5 and abs(height - h) < 0.5, row  # one box size for every symbol
        assert abs(left + width / 2 - centre) < 0.5, row  # one column, centres aligned
        assert row["row"][0] - 0.5 <= top and top + height <= row["row"][1] + 0.5, row  # never into the row above
        assert row["kids"] == 1, row  # one drawing per row, as on the map
        for x0, y0, x1, y1 in row["inner"]:
            assert left - 0.5 <= x0 and x1 <= left + width + 0.5 and top - 0.5 <= y0 and y1 <= top + height + 0.5, row
    texts = [r["text"] for r in rows]
    assert "Arquivo" in texts, texts
    for agent in ("Claude Code", "Codex", "Antigravity"):
        assert agent in texts, texts


# --- F-09: no link under a file or an agent -----------------------------------------------------------

def bend_point(ax: float, ay: float, bx: float, by: float, t: float) -> tuple[float, float]:
    dx, dy = bx - ax, by - ay
    cx, cy = (ax + bx) / 2 - dy * 0.16, (ay + by) / 2 + dx * 0.16
    u = 1 - t
    return u * u * ax + 2 * u * t * cx + t * t * bx, u * u * ay + 2 * u * t * cy + t * t * by


PIXELS = """(function(){var c=document.querySelector('.lt-graph .map'),d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
  var out=[];for(var i=0;i<d.length;i+=4)out.push(d[i]+d[i+1]+d[i+2]);return {w:c.width,h:c.height,px:out};})()"""


@chrome
def test_f09_no_link_disappears_under_a_file_or_an_agent(browser: Browser, page: Path) -> None:
    """With files and agents on the map and every link drawn, each spot where a link crosses a file or an agent it does not
    end at must change when the links come on: a link drawn under the symbol leaves the pixels as they were."""
    open_page(browser, page)
    browser.eval("document.querySelector('.lt-graph [id$=\"f-context\"]').click()")
    time.sleep(2.2)
    before = js(browser, PIXELS)
    dots = {d["id"]: d for d in js(browser, "window.LASTRO_VIEW.inspect()")["dots"]}
    browser.eval("document.querySelector('.lt-graph [id$=\"f-edges\"]').click()")
    time.sleep(1.6)
    after = js(browser, PIXELS)
    assert js(browser, "window.LASTRO_VIEW.inspect()")["dots"] and before["w"] == after["w"]
    w = before["w"]
    context = [d for i, d in dots.items() if NODES.get(i, {}).get("type") in ("Agent", "Source") and d["r"] >= 3.5]
    assert len(context) >= 10, len(context)
    crossings, hidden = 0, []
    for e in SKELETON["edges"]:
        a, b = dots.get(e["source"]), dots.get(e["target"])
        if not a or not b:
            continue
        for c in context:
            if c["id"] in (e["source"], e["target"]):
                continue
            inside = []
            for k in range(1, 400):
                x, y = bend_point(a["x"], a["y"], b["x"], b["y"], k / 400)
                if (x - c["x"]) ** 2 + (y - c["y"]) ** 2 < (c["r"] * 0.6) ** 2:
                    inside.append((int(round(x)), int(round(y))))
            if not inside:
                continue
            crossings += 1
            # a 1 px line lands on one pixel or another of a 3x3 spot round each point of its curve
            change = max(abs(before["px"][(y + dy) * w + x + dx] - after["px"][(y + dy) * w + x + dx])
                         for x, y in inside for dx in (-1, 0, 1) for dy in (-1, 0, 1))
            if change < 24:
                hidden.append((e["source"], e["target"], c["id"]))
    assert crossings >= 3, crossings
    assert not hidden, hidden[:8]


# --- F-10: the key opens and closes ------------------------------------------------------------------

SHOWN = "getComputedStyle(document.querySelector('.lt-graph .key')).display !== 'none'"
BUTTON = "getComputedStyle(document.querySelector('.lt-graph .key-btn')).display !== 'none'"


@chrome
def test_f10_the_key_folds_and_opens_at_any_width_and_remembers(browser: Browser, page: Path) -> None:
    try:
        open_page(browser, page)
        browser.eval("localStorage.removeItem('lastro-key')")
        open_page(browser, page)
        assert browser.eval(SHOWN) and browser.eval(BUTTON)
        browser.eval("document.querySelector('.lt-graph .key-btn').click()")
        time.sleep(0.2)
        assert not browser.eval(SHOWN)
        assert browser.eval("document.querySelector('.lt-graph .key-btn').getAttribute('aria-expanded')") == "false"
        open_page(browser, page)
        assert not browser.eval(SHOWN) and browser.eval(BUTTON)  # the choice is kept
        browser.eval("document.querySelector('.lt-graph .key-btn').click()")
        time.sleep(0.2)
        assert browser.eval(SHOWN)
    finally:
        browser.eval("localStorage.removeItem('lastro-key')")
    panels = (ASSETS / "panels.js").read_text(encoding="utf-8")
    assert "v.toggleKey = function (open)" in panels  # the map's own menu (F-02) opens and closes it too


# --- F-11: which rule weighs most ----------------------------------------------------------------------

RANK = """(function(){var p=document.querySelector('.lt-graph [id$="rank"]');
  return {open: !!p && p.hasAttribute('data-open'), rows: p ? Array.from(p.querySelectorAll('.rank-list li')).map(function (li) {
    return [li.querySelector('.txt').textContent, +li.querySelector('.num').textContent]; }) : []};})()"""


@chrome
def test_f11_the_heaviest_question_ranks_every_rule(browser: Browser, page: Path) -> None:
    open_page(browser, page)
    browser.eval("window.LASTRO_VIEW.setQuestion('heaviest')")
    time.sleep(1.6)
    rules = [n for n in SKELETON["nodes"] if n["type"] == "Rule" and not faded(n)]
    seen = js(browser, "window.LASTRO_VIEW.inspect()")
    shown = {d["id"]: d for d in seen["dots"]}
    assert seen["selected"] is None  # not one rule: all of them
    assert {n["id"] for n in rules} <= set(shown), set(n["id"] for n in rules) - set(shown)
    heavy = max(rules, key=lambda n: n["weight"] or 0)
    light = min(rules, key=lambda n: n["weight"] or 0)
    assert shown[heavy["id"]]["r"] > shown[light["id"]]["r"]
    rank = js(browser, RANK)
    assert rank["open"] and len(rank["rows"]) == min(30, len(rules)), rank  # the first 30, then "show more"
    browser.eval("(document.querySelector('.lt-graph [id$=\"rank\"] .more') || {click: function () {}}).click()")
    rank = js(browser, RANK)
    assert len(rank["rows"]) == len(rules), rank
    weights = [w for _, w in rank["rows"]]
    assert weights == sorted(weights, reverse=True) and weights[0] == heavy["weight"], weights
    browser.eval("document.querySelector('.lt-graph .rank-list li button').click()")
    time.sleep(0.4)
    picked = js(browser, "window.LASTRO_VIEW.inspect()")["selected"]
    assert NODES[picked]["weight"] == heavy["weight"] and NODES[picked]["type"] == "Rule"


# --- F-12: what was left behind --------------------------------------------------------------------------

@chrome
def test_f12_left_behind_names_the_notes_or_says_why_it_is_empty(browser: Browser, page: Path) -> None:
    open_page(browser, page)
    browser.eval("window.LASTRO_VIEW.setQuestion('behind')")
    time.sleep(1.8)
    seen = js(browser, "window.LASTRO_VIEW.inspect()")
    behind = {i for i, n in NODES.items() if faded(n)}
    notes = {d["id"] for d in seen["dots"] if NODES.get(d["id"], {}).get("type") not in ("Agent", "Source", "Group")}
    assert notes and notes <= behind, notes - behind
    assert {c["id"] for c in seen["cards"]} & behind, seen["cards"]  # named on the map, not 30% grey dots alone
    assert not browser.eval("!!document.querySelector('.lt-graph .empty-ask:not([hidden])')")
    script = """(async function(){
      window.LASTRO_VIEW.destroy();
      var data = JSON.parse(JSON.stringify(window.LASTRO_GRAPH));
      data.nodes.forEach(function (n) { n.flags = (n.flags || []).filter(function (f) { return f !== 'out_of_force' && f !== 'stale'; });
        if (n.status === 'superseded' || n.status === 'revoked') n.status = 'in_force'; });
      var el = document.getElementById('lastro-graph');
      var g = LastroGraph.mountGraph(el, {data: data, lang: 'pt'});
      await new Promise(function (r) { setTimeout(r, 1500); });
      g.setQuestion('behind');
      await new Promise(function (r) { setTimeout(r, 400); });
      var box = el.querySelector('.empty-ask:not([hidden])');
      var out = box ? box.textContent : null;
      g.setQuestion('all');
      await new Promise(function (r) { setTimeout(r, 200); });
      var after = !!el.querySelector('.empty-ask:not([hidden])');
      g.destroy();
      return JSON.stringify([out, after]);
    })()"""
    text, after = json.loads(browser.eval(script))
    assert text and "Nenhuma nota ficou para trás" in text, text
    assert not after


# --- F-13: the agents' logos -------------------------------------------------------------------------------

def logo_paths() -> dict[str, str]:
    found = {}
    for name in ("claude", "openai", "antigravity"):
        found[name] = re.search(r' d="([^"]+)"', (LOGOS / f"{name}.svg").read_text(encoding="utf-8")).group(1)
    return found


def test_f13_the_logo_files_and_their_notice_are_in_the_repository() -> None:
    script = (ASSETS / "render" / "logos.js").read_text(encoding="utf-8")
    for name, d in logo_paths().items():
        assert d in script, name  # the page carries the same drawing as the file
    notice = (LOGOS / "NOTICE.md").read_text(encoding="utf-8")
    for word in ("Simple Icons", "CC0", "Lobe Icons", "MIT", "belong to their companies"):
        assert word in notice, word
    doc = (ASSETS.parents[2].parent / "docs" / "logos-dos-agentes.md").read_text(encoding="utf-8")
    for word in ("workspace.yaml", "logos/", ".svg", ".png", ".webp", "Português", "English"):
        assert word in doc, word


DRAWN = """(async function(){
  window.LASTRO_VIEW.destroy();
  var drawn = [], letters = [], proto = CanvasRenderingContext2D.prototype, di = proto.drawImage, ft = proto.fillText;
  proto.drawImage = function (img, x, y, w, h) { if (img && img.src && this.canvas.classList.contains('map')) drawn.push([decodeURIComponent(img.src).slice(0, 600), x + w / 2, y + h / 2]); return di.apply(this, arguments); };
  proto.fillText = function (t, x, y) { if (this.canvas.classList.contains('map')) letters.push([t, x, y]); return ft.apply(this, arguments); };
  var data = JSON.parse(JSON.stringify(window.LASTRO_GRAPH));
  data.nodes.forEach(function (n) { if (n.id === 'a-antigravity') { n.label = 'Zed Agent'; n.agents = ['Zed Agent']; } });
  data.nodes.push({id: 'a-agy', type: 'Agent', label: 'agy', sector: 'global', category: 'agent', group: 'agents', x: 30, y: -420, size: 10, ring: 6, flags: [], agents: ['agy']});
  var el = document.getElementById('lastro-graph'), g = LastroGraph.mountGraph(el, {data: data, lang: 'pt'});
  g.setQuestion('always');
  await new Promise(function (r) { setTimeout(r, 2200); });
  var at = {}; ['a-claude', 'a-codex', 'a-antigravity', 'a-agy'].forEach(function (id) { at[id] = g.where(id); });
  proto.drawImage = di; proto.fillText = ft;
  g.destroy();
  return JSON.stringify({drawn: drawn.slice(-400), letters: letters.slice(-400), at: at});
})()"""


@chrome
def test_f13_agent_nodes_draw_their_logo_or_their_initial(browser: Browser, page: Path) -> None:
    open_page(browser, page)
    got = json.loads(browser.eval(DRAWN))
    paths = logo_paths()

    def drew(logo: str, node: str) -> bool:
        p = got["at"][node]
        key = paths[logo][:60]
        return any(key in src and abs(x - p["x"]) < 2 and abs(y - p["y"]) < 2 for src, x, y in got["drawn"])

    assert drew("claude", "a-claude"), got["drawn"][-5:]
    assert drew("openai", "a-codex")
    assert drew("antigravity", "a-agy")  # "agy" is Antigravity
    z = got["at"]["a-antigravity"]  # renamed "Zed Agent": no logo, a seal with its initial
    assert any(t == "Z" and abs(x - z["x"]) < 2 and abs(y - z["y"]) < 3 for t, x, y in got["letters"]), got["letters"][-5:]


@pytest.fixture(scope="module")
def app():
    running = Running(start.demo_context("en"))
    yield running
    running.stop()


def test_f13_the_logo_route_serves_the_workspace_folder_and_nothing_outside_it(app) -> None:
    home = app.ctx.where.workspace.source.parent
    folder = home / "logos"
    folder.mkdir(exist_ok=True)
    (folder / "zed-agent.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/></svg>', encoding="utf-8")
    (folder / "cursor.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    (folder / "notes.txt").write_text("not a logo", encoding="utf-8")
    (home / "secret.svg").write_text("<svg/>", encoding="utf-8")
    status, listed, _ = app.call("GET", "/logos/", token=False)
    assert status == 200 and listed == {"logos": {"cursor": "cursor.png", "zed-agent": "zed-agent.svg"}}, listed
    status, body, res = app.call("GET", "/logos/zed-agent.svg", token=False)
    assert status == 200 and res.getheader("Content-Type") == "image/svg+xml" and b"circle" in body
    assert "default-src 'none'" in res.getheader("Content-Security-Policy")
    status, _, res = app.call("GET", "/logos/cursor.png", token=False)
    assert status == 200 and res.getheader("Content-Type") == "image/png"
    for bad in ("/logos/../secret.svg", "/logos/..%2Fsecret.svg", "/logos/%2e%2e/secret.svg", "/logos/notes.txt",
                "/logos/..\\secret.svg", "/logos/sub/x.svg", "/logos/.svg", "/logos/missing.svg", "/logos/%00.svg"):
        status, body, _ = app.call("GET", bad, token=False)
        assert status == 404 and b"<svg/>" not in (body if isinstance(body, bytes) else b""), bad
    status, _, _ = app.call("GET", "/logos/", token=False, headers={"Host": "evil.example"})
    assert status == 421
    status, _, _ = app.call("GET", "/logos/", token=False, headers={"Sec-Fetch-Site": "cross-site"})
    assert status == 403
