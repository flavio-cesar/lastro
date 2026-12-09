"""The graph page in a real (headless) Chrome, opened from file:// as a person
opens it. Skipped when Chrome is not installed. Each test guards against the
return of one bug the owner found on 07/12."""

from __future__ import annotations

import copy
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from lastro.graphview import demo_data
from lastro.graphview.export import write_graph

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from graph_browser import Browser, find_chrome  # noqa: E402

pytestmark = pytest.mark.skipif(find_chrome() is None, reason="Chrome is not installed")


@pytest.fixture(scope="module")
def page(tmp_path_factory) -> Path:
    """The demo notebook in Portuguese, its agent reading list written the way the loader writes it."""
    skeleton, details = copy.deepcopy(demo_data.demo_notebook())
    labels = {n["id"]: n["label"] for n in skeleton["nodes"]}
    loads = [labels[e["target"]] for e in skeleton["edges"] if e["type"] == "LOADS" and e["source"] == "a-claude"]
    listed = "; ".join(f"{k + 1}. {path} ({(k + 1) * 1137} tokens)" for k, path in enumerate(loads))
    details["agents"]["nodes"]["a-claude"]["statement"] = f"Reads at start: {listed}"
    out = tmp_path_factory.mktemp("graph") / "page"
    write_graph(skeleton, details, out, lang="pt")
    return out / "index.html"


@pytest.fixture(scope="module")
def browser():
    with Browser(size=(1440, 900), scheme="dark") as b:
        yield b


def open_page(b: Browser, page: Path, fragment: str = "") -> None:
    b.open("about:blank", wait=0.1)
    b.open(page.as_uri() + (f"#{fragment}" if fragment else ""))
    b.wait_for("document.documentElement.getAttribute('data-entrance-done-ms')", 20)
    time.sleep(0.9)


def inspect(b: Browser) -> dict:
    return json.loads(b.eval("JSON.stringify(window.LASTRO_VIEW.inspect())"))


def screen_of(b: Browser, node_id: str) -> tuple[float, float]:
    spot = json.loads(b.eval("JSON.stringify((function(){var r=document.querySelector('.lt-graph .map').getBoundingClientRect();"
                             f"var p=window.LASTRO_VIEW.where({json.dumps(node_id)});return [r.left+p.x, r.top+p.y];}})())"))
    return spot[0], spot[1]


def test_the_page_opens_from_file_and_draws(browser: Browser, page: Path) -> None:
    open_page(browser, page)
    attrs = json.loads(browser.eval("JSON.stringify(Object.fromEntries([...document.documentElement.attributes].map(a=>[a.name,a.value])))"))
    assert browser.eval("location.protocol") == "file:"
    assert float(attrs["data-first-draw-ms"]) > 0 and int(attrs["data-nodes"]) > 300
    # something was drawn: the names layer holds cards and the notes layer is not blank
    assert inspect(browser)["cards"]
    painted = browser.eval("(function(){var c=document.querySelector('.lt-graph .map');var d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;"
                           "var seen={};for(var i=0;i<d.length;i+=4097*4){seen[d[i]+','+d[i+1]+','+d[i+2]]=1;}return Object.keys(seen).length;})()")
    assert painted > 20


def test_the_tip_never_repeats_a_card(browser: Browser, page: Path) -> None:
    open_page(browser, page, "node=r-001")
    seen = inspect(browser)
    assert "r-001" in [c["id"] for c in seen["cards"]]
    checked = 0
    for node in ["r-001"] + [c["id"] for c in seen["cards"]][:6] + [n["id"] for n in seen["lit"]][:12]:
        x, y = screen_of(browser, node)
        browser.move(x, y)
        time.sleep(0.45)
        now = inspect(browser)
        cards = {c["id"] for c in now["cards"]}
        if now["tip"]:
            assert now["tip"]["node"] not in cards, f"tip and card together on {now['tip']['node']}"
        if now["hovered"] in cards:
            assert now["tip"] is None, f"{now['hovered']} wears a card and a tip"
            checked += 1
    assert checked >= 3


def test_hovering_a_note_shows_its_card_without_a_tip_first(browser: Browser, page: Path) -> None:
    """09/12: with nothing selected, the tip flashed by the pointer for a frame before the card came."""
    open_page(browser, page)
    rest = inspect(browser)
    carded = {c["id"] for c in rest["cards"]}  # a note already wearing a card at rest never flashed
    nodes = [n["id"] for n in sorted(rest["lit"], key=lambda n: -n["r"]) if n["id"] not in carded][:6]
    assert len(nodes) >= 3
    checked = 0
    for node in nodes:
        browser.move(5, 5)
        time.sleep(0.5)
        browser.eval("(function(){var t=document.querySelector('.lt-graph .tip');window.__tips=0;"
                     "if(window.__tipObs)window.__tipObs.disconnect();"
                     "window.__tipObs=new MutationObserver(function(){if(!t.hidden)window.__tips++;});"
                     "window.__tipObs.observe(t,{attributes:true});})()")
        x, y = screen_of(browser, node)
        end = time.time() + 0.45
        step = 0
        while time.time() < end:  # the pointer keeps moving a little over the note, as a hand does
            browser.move(x + (step % 3) - 1, y + (step % 2))
            step += 1
            time.sleep(0.008)
        now = inspect(browser)
        if now["hovered"] in {c["id"] for c in now["cards"]}:
            assert browser.eval("window.__tips") == 0, f"the tip showed before the card of {now['hovered']}"
            checked += 1
    assert checked >= 3


def test_names_sit_on_the_top_layer_and_cards_never_overlap(browser: Browser, page: Path) -> None:
    open_page(browser, page, "node=r-001")
    seen = inspect(browser)
    assert seen["layers"] == ["map", "overlay", "labels"]
    cards = seen["cards"]
    assert len(cards) >= 3
    for i, a in enumerate(cards):
        for b in cards[i + 1:]:
            apart = a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]
            assert apart, f"cards {a['id']} and {b['id']} overlap"
        for dot in seen["lit"]:  # no card hides a lit note
            nx = min(max(dot["x"], a["x"]), a["x"] + a["w"])
            ny = min(max(dot["y"], a["y"]), a["y"] + a["h"])
            assert (nx - dot["x"]) ** 2 + (ny - dot["y"]) ** 2 >= (dot["r"] * 0.9) ** 2, f"card {a['id']} covers {dot['id']}"
    stacking = browser.eval("Array.from(document.querySelectorAll('.lt-graph .stage canvas')).map(c=>getComputedStyle(c).pointerEvents).join(',')")
    assert stacking == "auto,none,none"


def test_the_agent_panel_is_a_short_list_not_raw_text(browser: Browser, page: Path) -> None:
    open_page(browser, page, "node=" + quote("a-claude", safe=""))
    browser.wait_for("document.querySelectorAll('.lt-graph .read-item').length > 0", 10)
    text = browser.eval("document.querySelector('.lt-graph [id$=\"p-body\"]').textContent")
    assert "Reads at start" not in text and "tokens)" not in text and "Lê ao começar" in text
    items = json.loads(browser.eval("JSON.stringify(Array.from(document.querySelectorAll('.lt-graph .read-item')).map(b=>[b.querySelector('.txt').textContent,b.querySelector('.tok').textContent]))"))
    assert len(items) == 3 and all(tok for _, tok in items)
    assert not any(name.endswith(".md") for name, _ in items)  # human names, no extension
    browser.eval("document.querySelector('.lt-graph .read-item').click()")
    time.sleep(0.4)
    assert inspect(browser)["selected"] != "a-claude"  # a click goes to the file on the map


def test_the_note_panel_and_the_queue_say_it_once_with_no_copy_blocks(browser: Browser, page: Path) -> None:
    open_page(browser, page, "node=r-001")
    browser.wait_for("!document.querySelector('.lt-graph .loading')", 10)
    title = browser.eval("document.querySelector('.lt-graph .panel-title').textContent")
    said = json.loads(browser.eval("JSON.stringify(Array.from(document.querySelectorAll('.lt-graph [id$=\"p-body\"] .statement, "
                                   ".lt-graph [id$=\"p-body\"] blockquote')).map(e=>e.textContent))"))
    clean = lambda s: s.strip().rstrip(".").lower()  # noqa: E731
    assert clean(title) not in [clean(s) for s in said]  # the title is not said again as a summary or a quote
    assert browser.eval("!!document.querySelector('.lt-graph [id$=\"p-body\"] .cite')")  # the file and line stay
    open_page(browser, page, "ask=pending")
    browser.wait_for("document.querySelectorAll('.lt-graph .queue-list .summary-line').length > 0", 10)
    whole = browser.eval("document.querySelector('.lt-graph').innerText")
    for gone in ("Copiar comando", "Copiar frase", "lastro decide"):
        assert gone not in whole, gone
    assert "decidir no app" in whole
    heights = json.loads(browser.eval("JSON.stringify(Array.from(document.querySelectorAll('.lt-graph .summary-line')).map(e=>e.getBoundingClientRect().height))"))
    assert heights and max(heights) < 26  # one line each


def test_mount_graph_in_an_app_with_callbacks_and_destroy(browser: Browser, page: Path) -> None:
    open_page(browser, page)
    script = """(async function(){
      window.LASTRO_VIEW.destroy();
      var calls = [], el = document.getElementById('lastro-graph');
      var g = LastroGraph.mountGraph(el, {data: window.LASTRO_GRAPH, details: function (group) { return new Promise(function (ok) {
          var s = document.createElement('script'); s.src = 'data/detail-' + group + '.js';
          s.onload = s.onerror = function () { ok(window.LASTRO_DETAILS[group]); }; document.head.appendChild(s); }); }, lang: 'en', theme: 'light', icons: 'brand/icons.svg',
        onOpenFile: function (p, l) { calls.push(['open', p, l]); }, onSelect: function (id) { calls.push(['select', id]); },
        onDecide: function (item) { calls.push(['decide', item.id]); }});
      await new Promise(function (r) { setTimeout(r, 1800); });
      g.focus('r-001');
      await new Promise(function (r) { setTimeout(r, 900); });
      var decide = el.querySelector('[data-decide]'), open = el.querySelector('[data-open-file]');
      if (decide) decide.click();
      if (open) open.click();
      var theme = el.firstElementChild.getAttribute('data-theme');
      var sprite = !!el.querySelector('use[href="brand/icons.svg#i-close"]');
      g.setTheme('dark');
      var dark = el.firstElementChild.getAttribute('data-theme');
      g.setQuestion('conflict');
      g.destroy();
      return JSON.stringify({calls: calls, theme: theme, dark: dark, empty: el.childElementCount === 0, copy: !!document.body.innerText.match(/Copy command/), sprite: sprite});
    })()"""
    result = json.loads(browser.eval(script))
    kinds = [c[0] for c in result["calls"]]
    assert ["select", "r-001"] in result["calls"] and "decide" in kinds and "open" in kinds
    assert result["theme"] == "light" and result["dark"] == "dark" and result["empty"] and not result["copy"]
    assert result["sprite"]  # in the app the icons come from the brand sprite file
