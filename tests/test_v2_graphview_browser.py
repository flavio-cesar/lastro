"""The graph page in a real (headless) Chrome, opened from file:// as a person
opens it. Skipped when Chrome is not installed. Each test guards against the
return of one bug the owner found on 07/12."""

from __future__ import annotations

import copy
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from lastro.graphview import demo_data
from lastro.graphview.export import write_graph

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import map_hover  # noqa: E402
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
    # the static page has no host around it: its stage is the page's one main landmark (QA-2026-12-09-405)
    assert browser.eval("document.querySelectorAll('main').length === 1 && !!document.querySelector('main.stage')")
    # something was drawn: the names layer holds cards and the notes layer is not blank
    assert inspect(browser)["cards"]
    painted = browser.eval("(function(){var c=document.querySelector('.lt-graph .map');var d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;"
                           "var seen={};for(var i=0;i<d.length;i+=4097*4){seen[d[i]+','+d[i+1]+','+d[i+2]]=1;}return Object.keys(seen).length;})()")
    assert painted > 20


NO_TIP = "!document.querySelector('.lt-graph .tip, .lt-graph .strip')"
NODES = {n["id"]: n for n in demo_data.demo_notebook()[0]["nodes"]}


def hover_frames(b: Browser, x: float, y: float, view: str = "window.LASTRO_VIEW", wait: float = 0.45) -> list[dict]:
    """Move onto (x, y) and keep moving a little over it, as a hand does, recording every frame."""
    b.eval(map_hover.WATCH % view)
    end, step = time.time() + wait, 0
    while time.time() < end:
        b.move(x + (step % 3) - 1, y + (step % 2))
        step += 1
        time.sleep(0.008)
    time.sleep(0.05)
    return json.loads(b.eval(map_hover.STOP))


def hover_check(b: Browser, node: str, rest: dict) -> list[str] | None:
    """Hover `node` and hold the pointer there; None when the pointer did not land on it, else what is wrong."""
    b.move(5, 5)
    time.sleep(0.3)
    x, y = screen_of(b, node)
    frames = hover_frames(b, x, y)
    now = inspect(b)
    if now["hovered"] != node:
        return None
    meta = NODES.get(node, {})
    own = node in {c["id"] for c in rest["cards"]} and node != rest["selected"]
    label = meta.get("label") if meta.get("type") not in (None, "Source", "Group") else None
    at = map_hover.chosen_at(frames, now, node)
    return map_hover.steady(frames, node, own) + map_hover.problems(at, node, label, meta.get("weight"), own)


def test_the_hovered_note_wears_one_card_that_stays_put(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-009: one card per note under the pointer, never two recipients, nothing that follows the pointer,
    nothing that flashes or moves."""
    open_page(browser, page, "node=r-001")
    seen = inspect(browser)
    assert "r-001" in [c["id"] for c in seen["cards"]]
    assert browser.eval(NO_TIP), "an element that follows the pointer is still in the page"
    checked, size = 0, seen["size"]
    inside = [n["id"] for n in seen["dots"] if n["id"] != "r-001" and 40 < n["x"] < size["w"] - 440 and 40 < n["y"] < size["h"] - 40 and n["r"] >= 3]
    for node in [c["id"] for c in seen["cards"] if c["id"] != "r-001"][:6] + inside[:16]:
        bad = hover_check(browser, node, seen)
        if bad is None:
            continue
        assert not bad, bad
        checked += 1
    assert checked >= 6


def test_with_nothing_selected_the_hovered_note_wears_its_card_close_by(browser: Browser, page: Path) -> None:
    """09/12: with nothing selected, hovering a note must show its card, by it, without anything flashing first."""
    open_page(browser, page)
    rest = inspect(browser)
    carded = {c["id"] for c in rest["cards"]}
    nodes = [n["id"] for n in sorted(rest["lit"], key=lambda n: -n["r"]) if n["id"] not in carded][:8]
    assert len(nodes) >= 3
    checked = 0
    for node in nodes:
        bad = hover_check(browser, node, rest)
        if bad is None:
            continue
        assert not bad, bad
        checked += 1
    assert checked >= 3


LATENCY = """(function(id){
  window.__lat = {hov: null, card: null};
  (function tick(){ var s = window.LASTRO_VIEW.inspect(), t = performance.now();
    if (s.hovered === id && window.__lat.hov === null) window.__lat.hov = t;
    if (window.__lat.hov !== null && window.__lat.card === null && s.cards.some(function (c) { return c.id === id; })) window.__lat.card = t;
    if (window.__lat.card === null) requestAnimationFrame(tick); })();
})(%s)"""


def test_with_nothing_selected_the_hover_card_comes_quickly(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-310: with nothing selected, the card of the note under the pointer took 213 to 304 ms to show.
    It waits out a short hover intent (so passing over the map flashes nothing), then shows in the next frame."""
    open_page(browser, page)
    rest = inspect(browser)
    carded = {c["id"] for c in rest["cards"]}
    nodes = [n["id"] for n in sorted(rest["lit"], key=lambda n: -n["r"]) if n["id"] not in carded][:6]
    times = []
    for node in nodes:
        browser.move(5, 5)
        time.sleep(0.5)
        x, y = screen_of(browser, node)
        browser.eval(LATENCY % json.dumps(node))
        end, step = time.time() + 0.6, 0
        while time.time() < end:
            browser.move(x + (step % 3) - 1, y + (step % 2))
            step += 1
            time.sleep(0.008)
        lat = json.loads(browser.eval("JSON.stringify(window.__lat)"))
        if lat["hov"] is None:
            continue
        assert lat["card"] is not None, f"{node} never wore its card"
        times.append(lat["card"] - lat["hov"])
    assert len(times) >= 3, times
    assert max(times) <= 130, f"the hover card took {[round(t) for t in times]} ms"
    assert min(times) >= 50, f"the hover card came before the hover intent: {[round(t) for t in times]} ms"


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


# --- QA 09/12/2026 -----------------------------------------------------------------------------


def resize(b: Browser, width: int, height: int) -> None:
    b.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})


@pytest.fixture(scope="module")
def decided_page(tmp_path_factory) -> tuple[Path, set[str], set[str]]:
    """The demo notebook with every blocking queue item already decided, as a later export writes it."""
    skeleton, details = copy.deepcopy(demo_data.demo_notebook())
    decided = {q["id"] for q in details["queue"]["queue"] if q["priority"] == "blocking"}
    for node in skeleton["nodes"]:
        if node["id"] in decided:
            node["status"], node["flags"] = "approved", []
    still = {q["id"] for q in details["queue"]["queue"]} - decided
    out = tmp_path_factory.mktemp("graph-decided") / "page"
    write_graph(skeleton, details, out, lang="pt")
    return out / "index.html", decided, still


def test_decided_queue_items_neither_count_nor_ring(browser: Browser, decided_page) -> None:
    """QA-2026-12-09-001: the map counted every queue item, decided or not, as waiting and blocking."""
    page, decided, still = decided_page
    open_page(browser, page, "ask=pending")
    browser.wait_for("document.querySelectorAll('.lt-graph .queue-list > li').length > 0", 10)
    time.sleep(0.4)
    seen = inspect(browser)
    assert set(seen["queue"]) == still
    assert browser.eval("document.querySelector('.lt-graph [id$=\"queue-count\"]').textContent") == str(len(still))
    summary = browser.eval("document.querySelector('.lt-graph .summary').textContent")
    assert f"{len(still)} esperando" in summary and "bloqueante" not in summary
    assert browser.eval("document.querySelectorAll('.lt-graph .queue-list > li').length") == len(still)
    listed = json.loads(browser.eval("JSON.stringify(Array.from(document.querySelectorAll('.lt-graph [data-decide-in-app]')).map(a=>a.getAttribute('data-decide-in-app')))"))
    assert not decided & set(listed)
    assert not [a for a in seen["alerts"] if a["rank"] == 3], "a decided blocking item still rings its notes"


def test_the_queue_panel_has_no_instruction_line(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-024: "Most urgent first. A click opens the note." under the queue title."""
    open_page(browser, page, "ask=pending")
    browser.wait_for("document.querySelectorAll('.lt-graph .queue-list > li').length > 0", 10)
    after = browser.eval("document.querySelector('.lt-graph [id$=\"q-title\"]').nextElementSibling.tagName")
    assert after == "OL"
    whole = browser.eval("document.querySelector('.lt-graph [id$=\"queue\"]').innerText")
    assert "Um clique abre" not in whole and "Do mais urgente" not in whole


def cards_clear_of_notes(seen: dict) -> list[str]:
    bad = []
    cards = seen["cards"]
    for k, a in enumerate(cards):
        for b in cards[k + 1:]:
            if not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]):
                bad.append(f"cards {a['id']} and {b['id']} overlap")
        for dot in seen["lit"]:
            nx = min(max(dot["x"], a["x"]), a["x"] + a["w"])
            ny = min(max(dot["y"], a["y"]), a["y"] + a["h"])
            if (nx - dot["x"]) ** 2 + (ny - dot["y"]) ** 2 < (dot["r"] - 0.5) ** 2:
                bad.append(f"card {a['id']} covers {dot['id']}")
    return bad


def test_cards_never_cover_a_note_at_rest_or_on_a_question(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-008: at rest and on "what holds", cards sat on the notes around them."""
    try:
        for width, height in ((1440, 900), (1100, 700), (390, 844)):
            resize(browser, width, height)
            for fragment in ("", "ask=holds"):
                open_page(browser, page, fragment)
                seen = inspect(browser)
                assert seen["cards"] or width < 760, f"no card at all at {width}"
                assert not cards_clear_of_notes(seen), (width, fragment, cards_clear_of_notes(seen)[:5])
    finally:
        resize(browser, 1440, 900)


def test_with_a_note_selected_every_hovered_note_wears_its_card_close_by(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-009, 105 and the owner's call on 303/304: with a note selected, some hovered notes said their name
    only in a strip at the foot of the map, far from them and cut at 25 letters. Every hovered note wears its card,
    right by it, with its whole name and weight, over neither the selected note's card nor a control."""
    open_page(browser, page, "node=r-001")
    rest = inspect(browser)
    mine = next(c for c in rest["cards"] if c["id"] == "r-001")
    assert browser.eval(NO_TIP), "an element that follows the pointer is still in the page"
    assert "foot" not in rest and "strip" not in rest, "the map keeps a foot of its own"
    notes = [n for n, m in NODES.items() if m["type"] in ("Rule", "Decision", "State", "Memory") and n != "r-001"]
    width = browser.eval("document.querySelector('.lt-graph .map').clientWidth")
    near = []
    for node in notes:
        spot = json.loads(browser.eval(f"JSON.stringify(window.LASTRO_VIEW.where({json.dumps(node)}))"))
        if spot and 40 < spot["x"] < width - 440 and 60 < spot["y"] < 840 and spot["r"] >= 4:
            near.append((abs(spot["x"] - mine["x"]) + abs(spot["y"] - mine["y"]), node))
    near.sort()
    checked = 0
    for _, node in near[:14]:
        bad = hover_check(browser, node, rest)
        assert inspect(browser)["selected"] == "r-001"
        if bad is None:
            continue
        assert not bad, bad
        checked += 1
    assert checked >= 8, checked


def test_with_a_note_selected_its_card_stays_while_others_are_hovered(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-104: with a note selected, hovering a neighbour moved the selected note's card 80 px."""
    open_page(browser, page, "node=r-001")
    rest = inspect(browser)
    mine = next(c for c in rest["cards"] if c["id"] == "r-001")
    width = browser.eval("document.querySelector('.lt-graph .map').clientWidth")
    near = sorted((abs(d["x"] - mine["x"] - mine["w"] / 2) + abs(d["y"] - mine["y"] - mine["h"] / 2), d["id"]) for d in rest["dots"]
                  if d["id"] != "r-001" and 30 < d["x"] < width - 440 and 40 < d["y"] < 860 and d["r"] >= 3)
    hovered = 0
    for _, node in near[:14]:
        browser.move(5, 5)
        time.sleep(0.3)
        x, y = screen_of(browser, node)
        end, step = time.time() + 0.45, 0
        while time.time() < end:
            browser.move(x + (step % 3) - 1, y + (step % 2))
            step += 1
            time.sleep(0.008)
        now = inspect(browser)
        assert now["selected"] == "r-001"
        if now["hovered"] != node:
            continue
        hovered += 1
        same = next(c for c in now["cards"] if c["id"] == "r-001")
        assert all(abs(same[k] - mine[k]) < 0.5 for k in ("x", "y", "w", "h")), f"hovering {node} moved the selected card: {mine} -> {same}"
        assert node in {c["id"] for c in now["cards"]}, f"{node} wears no card"
    assert hovered >= 8


def test_search_results_are_options_of_the_list_box(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-018: a screen reader got an empty list box; the active result was not said."""
    open_page(browser, page)
    browser.eval("(function(){var q=document.querySelector('.lt-graph input[role=combobox]');q.focus();q.value='write';"
                 "q.dispatchEvent(new Event('input',{bubbles:true}));})()")
    browser.wait_for("!document.querySelector('.lt-graph .q-list').hidden", 5)
    shown = json.loads(browser.eval("JSON.stringify(Array.from(document.querySelectorAll('.lt-graph .q-list li')).map(li=>li.querySelector('.txt').textContent))"))
    assert len(shown) == 8
    tree = browser.call("Accessibility.getFullAXTree")["nodes"]
    options = [n for n in tree if (n.get("role") or {}).get("value") == "option" and not n.get("ignored")]
    names = [(n.get("name") or {}).get("value", "") for n in options]
    assert len(options) == 8 and all(any(name.startswith(text) for name in names) for text in shown), names
    state = lambda: json.loads(browser.eval("JSON.stringify((function(){var q=document.querySelector('.lt-graph input[role=combobox]');"  # noqa: E731
                                            "var on=document.querySelector('.lt-graph .q-list [aria-selected=true]');"
                                            "return [q.getAttribute('aria-activedescendant'), on && on.id];})())"))
    first = state()
    assert first[0] and first[0] == first[1]
    browser.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "ArrowDown", "code": "ArrowDown", "windowsVirtualKeyCode": 40})
    second = state()
    assert second[0] == second[1] and second[0] != first[0]


@pytest.mark.skipif(os.environ.get("CI") == "true", reason="measures text width, which depends on the fonts of the CI runner; checked on a desktop Chrome")
def test_the_search_placeholder_is_short_and_whole(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-020: the placeholder was cut ("Busque uma anotação, arquivo ou assu")."""
    measure = ("(function(){var q=document.querySelector('.lt-graph input[role=combobox]'),s=getComputedStyle(q),"
               "c=document.createElement('canvas').getContext('2d');c.font=s.fontWeight+' '+s.fontSize+' '+s.fontFamily;"
               "return [c.measureText(q.placeholder).width, q.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)];})()")
    try:
        for width, height in ((1440, 900), (1100, 700), (390, 844)):
            resize(browser, width, height)
            open_page(browser, page)
            need, room = json.loads(browser.eval(f"JSON.stringify({measure})"))
            assert need <= room, (width, need, room)
    finally:
        resize(browser, 1440, 900)


def test_on_a_phone_the_key_folds_behind_a_button(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-023: on a phone the key (about 229x113) sat over the bottom of the map."""
    shown = "getComputedStyle(document.querySelector('.lt-graph .key')).display !== 'none'"
    button = "getComputedStyle(document.querySelector('.lt-graph .key-btn')).display !== 'none'"
    try:
        resize(browser, 390, 844)
        open_page(browser, page)
        assert browser.eval(button) and not browser.eval(shown)
        browser.eval("document.querySelector('.lt-graph .key-btn').click()")
        assert browser.eval(shown) and browser.eval("document.querySelector('.lt-graph .key-btn').getAttribute('aria-expanded')") == "true"
        browser.eval("localStorage.removeItem('lastro-key')")  # the choice is kept (QA-2026-12-10 F-10): start clean
        resize(browser, 1440, 900)
        open_page(browser, page)
        assert browser.eval(shown) and browser.eval(button)  # wide: open, and its button folds it at any width (F-10)
    finally:
        browser.eval("localStorage.removeItem('lastro-key')")
        resize(browser, 1440, 900)


def test_a_host_gives_the_counts_and_the_twins_of_its_queue(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-001 with the cards of Decisions: the app counts cases, and twins are one line in the queue."""
    open_page(browser, page)
    script = """(async function(){
      window.LASTRO_VIEW.destroy();
      var el = document.getElementById('lastro-graph');
      var g = LastroGraph.mountGraph(el, {data: window.LASTRO_GRAPH, lang: 'pt', icons: 'brand/icons.svg',
        counts: {waiting: 5, blocking: 1}, twins: {'q-02': 'q-01', 'q-03': 'q-01'}, onDecide: function () {}});
      await new Promise(function (r) { setTimeout(r, 1500); });
      g.setQuestion('pending');
      await new Promise(function (r) { setTimeout(r, 900); });
      var out = {count: el.querySelector('[id$="queue-count"]').textContent, summary: el.querySelector('.summary').textContent,
        queue: g.inspect().queue};
      g.destroy();
      return JSON.stringify(out);
    })()"""
    got = json.loads(browser.eval(script))
    assert got["count"] == "5" and "5 esperando" in got["summary"] and "1 bloqueante" in got["summary"]
    assert "q-01" in got["queue"] and "q-02" not in got["queue"] and "q-03" not in got["queue"]


def test_a_host_queue_lists_the_cases_of_another_notebook_too(browser: Browser, page: Path) -> None:
    """QA-2026-12-09-102: the map's queue list left out the cases of another notebook that the bar counted. With the
    host's whole queue (opts.queue), every case is listed; one of another notebook names it and goes there on a click."""
    open_page(browser, page)
    script = """(async function(){
      window.LASTRO_VIEW.destroy();
      var el = document.getElementById('lastro-graph'), picked = [];
      var mine = window.LASTRO_GRAPH.nodes.filter(function (n) { return n.type === 'Resolution' && (n.status === 'open' || n.status === 'deferred'); })
        .map(function (n) { return {id: n.id, notebook: 'demo', priority: 'can_wait', kind: 'duplicate', proposal: n.label, about: []}; });
      var away = {id: 'Resolution/r-invented', notebook: 'outro', priority: 'blocking', kind: 'conflict', proposal: 'Uma regra de outro caderno', about: ['Rule/invented']};
      var g = LastroGraph.mountGraph(el, {data: window.LASTRO_GRAPH, lang: 'pt', icons: 'brand/icons.svg', embedded: true,
        counts: {waiting: mine.length + 1, blocking: 1}, queue: mine.concat([away]),
        onDecide: function (q) { picked.push(['decide', q.id]); }, onElsewhere: function (q) { picked.push(['elsewhere', q.id, q.notebook]); }});
      await new Promise(function (r) { setTimeout(r, 1500); });
      var head = Array.from(el.querySelectorAll('.tree-head')).filter(function (b) { return b.querySelector('.name').textContent === 'Fila'; })[0];
      head.click();
      var rows = el.querySelectorAll('.tree-list .tree-item').length, tree = head.querySelector('.n').textContent;
      var where = el.querySelector('.tree-item .where');
      var out = {mine: mine.length, tree: tree, rows: Array.from(head.parentNode.querySelectorAll('.tree-item')).length,
        where: where && where.getAttribute('data-notebook'), first: head.parentNode.querySelector('.tree-item .txt').textContent,
        bar: el.querySelector('[id$="queue-count"]').textContent};
      where.closest('.tree-item').click();
      g.setQuestion('pending');
      await new Promise(function (r) { setTimeout(r, 700); });
      out.panel = el.querySelectorAll('.queue-list > li').length;
      out.panelWhere = el.querySelectorAll('.queue-list > li .where').length;
      el.querySelector('.queue-list > li .where').closest('li').querySelector('.summary-line').click();
      out.picked = picked;
      g.destroy();
      return JSON.stringify(out);
    })()"""
    got = json.loads(browser.eval(script))
    total = got["mine"] + 1
    assert got["tree"] == got["bar"] == str(total) and got["rows"] == total, got
    assert got["where"] == "outro" and got["first"] == "Uma regra de outro caderno", got  # blocking comes first
    assert got["panel"] == total and got["panelWhere"] == 1, got
    assert got["picked"] == [["elsewhere", "Resolution/r-invented", "outro"]] * 2, got


def test_the_bar_and_the_side_count_the_same_notes_when_a_group_opens(browser: Browser, tmp_path: Path) -> None:
    """The bar said "68 notes" while the side said "All 72 on the map are shown": a closed group without its
    weight counted as no note, and the bar was not counted again when the group opened (11/12)."""
    skeleton, details = copy.deepcopy(demo_data.demo_notebook())
    for node in skeleton["nodes"]:
        if node["type"] == "Group":
            node.pop("weight", None)  # as the notebook export wrote it before
    write_graph(skeleton, details, tmp_path / "page", lang="en")
    open_page(browser, tmp_path / "page" / "index.html")
    said = r"(function(){var s=document.querySelector('.lt-graph [id$=summary]').textContent.match(/^(\d+) notes/);" \
           r"var w=document.querySelector('.lt-graph [id$=showing]').textContent.match(/(\d+) on the map/);return s[1]+' '+w[1];})()"
    bar, side = browser.eval(said).split()
    assert bar == side
    browser.eval("window.LASTRO_VIEW.focus('g-research')")
    browser.wait_for("[...document.querySelectorAll('.lt-graph button')].some(b=>/^Put the/.test(b.textContent))", 10)
    browser.eval("[...document.querySelectorAll('.lt-graph button')].find(b=>/^Put the/.test(b.textContent)).click()")
    browser.wait_for("/^All|of the/.test(document.querySelector('.lt-graph [id$=showing]').textContent) && "
                     f"!document.querySelector('.lt-graph [id$=showing]').textContent.includes(' {side} on the map')", 10)
    bar, opened = browser.eval(said).split()
    assert int(opened) > int(side) and bar == opened
