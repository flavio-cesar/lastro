"""The fifth QA round of the app (reteste 4 of 09/12/2026) in a real headless Chrome, on the invented notebook
(skipped without Chrome). Each test fails on the code the QA saw."""

from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from lastro.app import start
from lastro.app.api import Api
from lastro.app.server import AppServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from graph_browser import Browser, find_chrome  # noqa: E402

chrome = pytest.mark.skipif(find_chrome() is None, reason="Chrome is not installed")
MAP = "document.querySelector('.mp').closest('.screen').lastroGraph()"
COUNT = "document.querySelector('.mp .lt-graph [id$=\"queue-count\"]').textContent"


class App:
    def __init__(self):
        self.ctx = start.demo_context("pt")
        self.api = Api(self.ctx)
        self.server = AppServer(self.api)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.ctx.workdir, ignore_errors=True)


@pytest.fixture()
def app():
    running = App()
    yield running
    running.stop()


def route_is(name: str) -> str:
    return f"document.getElementById('shell').getAttribute('data-route') === '{name}'"


def map_ready() -> str:
    return f"!!(document.querySelector('.mp') && document.querySelector('.mp').closest('.screen').lastroGraph && {MAP})"


# --- 401: "Undo" works from any tab, for the whole undo window -------------------------------------------

# every POST /api/decide the page makes, counted in the page
COUNT_SENDS = """(() => { if (window.__sends !== undefined) return; window.__sends = 0; const f = window.fetch;
  window.fetch = (...a) => { if (String(a[0]).endsWith('/decide')) window.__sends++; return f(...a); }; })()"""
# the Decisions card list: ids in order, and which are leaving
CARDS = "JSON.stringify([...document.querySelectorAll('.dec .card')].map((c) => [c.dataset.item, c.classList.contains('leaving')]))"
BUTTON = "(() => { const b = document.querySelector('#toast:not([hidden]) .toast-act'); if (!b) return null; const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()"


def undo_from_the_map(b: Browser, app: App, card: dict, by_key: bool) -> dict:
    waiting = app.api.state()["counts"]["waiting"]
    decided = app.api.state()["counts"]["decided"]
    b.eval("location.hash = '#/decisoes'")
    b.wait_for(f"{route_is('decisoes')} && !!document.querySelector('[data-item=\"{card['id']}\"] .dec-opt')", 15)
    time.sleep(0.6)
    before = json.loads(b.eval(CARDS))
    b.eval(f"document.querySelector('[data-item=\"{card['id']}\"] .dec-opt:not([data-effect=defer]):not([data-effect=edit]):not(.other)').click()")
    time.sleep(0.4)
    b.eval("location.hash = '#/mapa?nb=studio'")  # under a second after the decision, as the QA did
    b.wait_for(f"{route_is('mapa')} && {map_ready()} && {COUNT} === '{waiting - 1}'", 5)
    assert "Resolution/" + card["id"] not in json.loads(b.eval(f"JSON.stringify({MAP}.inspect().queue)"))
    at = b.wait_for(BUTTON, 3)
    if by_key:
        b.eval("document.querySelector('#toast .toast-act').focus()")
        for kind in ("keyDown", "keyUp"):
            b.call("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                                              **({"text": "\r"} if kind == "keyDown" else {})})
    else:
        b.click(*at)
    # within a second the Map counts and lists the card again
    b.wait_for(f"{map_ready()} && {COUNT} === '{waiting}'", 1.5)
    b.wait_for(f"{map_ready()} && JSON.stringify({MAP}.inspect().queue).indexOf({json.dumps('Resolution/' + card['id'])}) >= 0", 3)
    # and past the end of the undo window, nothing was sent
    time.sleep(6.5)
    seen = {"sends": b.eval("window.__sends"), "server": app.api.state()["counts"], "map": b.eval(COUNT)}
    assert seen["sends"] == 0 and seen["server"]["waiting"] == waiting and seen["server"]["decided"] == decided, seen
    assert seen["map"] == str(waiting), seen
    # Decisions shows the card back, in its place, not leaving
    b.eval("location.hash = '#/decisoes'")
    b.wait_for(f"{route_is('decisoes')} && !!document.querySelector('[data-item=\"{card['id']}\"]')", 5)
    time.sleep(0.8)
    after = json.loads(b.eval(CARDS))
    assert after == before, (before, after)
    assert b.eval("document.querySelector('#badge').textContent") == str(waiting)
    return seen


@chrome
def test_undo_on_the_map_takes_the_decision_back(app):
    """QA-2026-12-09-401: decided in Decisions, then "Undo" clicked on the Map: the toast closed, but the decision
    had been sent as Decisions hid, so it stayed recorded. Now nothing is sent before the window ends, on any tab;
    the undo puts the card back in Decisions, and the Map counts and lists it again. By click and by Enter."""
    cards = [c for c in app.api.queue()["items"] if c["notebook"] == "studio" and c["priority"] != "can_wait"]
    assert cards, "the invented notebook has studio cards"
    with Browser(size=(1440, 900)) as b:
        b.open(app.server.url("#/mapa?nb=studio"))
        b.wait_for(map_ready(), 30)
        b.eval(COUNT_SENDS)
        undo_from_the_map(b, app, cards[0], by_key=False)
        undo_from_the_map(b, app, cards[0], by_key=True)


@chrome
def test_a_decision_is_sent_when_its_window_ends_on_another_tab_and_at_once_when_the_page_goes(app):
    """QA-2026-12-09-401: the answer leaves when the undo window ends, wherever you are (not when Decisions hides),
    and at once only when the page goes away."""
    card = next(c for c in app.api.queue()["items"] if c["notebook"] == "studio")
    waiting = app.api.state()["counts"]["waiting"]
    with Browser(size=(1440, 900)) as b:
        b.open(app.server.url("#/decisoes"))
        b.wait_for(f"!!document.querySelector('[data-item=\"{card['id']}\"] .dec-opt')", 30)
        b.eval(COUNT_SENDS)
        b.eval(f"document.querySelector('[data-item=\"{card['id']}\"] .dec-opt:not([data-effect=defer]):not([data-effect=edit]):not(.other)').click()")
        time.sleep(0.3)
        b.eval("location.hash = '#/leitor'")
        b.wait_for(route_is("leitor"), 10)
        time.sleep(1.5)
        assert b.eval("window.__sends") == 0 and app.api.state()["counts"]["waiting"] == waiting, "sent as Decisions hid"
        b.wait_for("window.__sends === 1", 7)
        end = time.time() + 5
        while time.time() < end and app.api.state()["counts"]["waiting"] != waiting - 1:
            time.sleep(0.2)
        assert app.api.state()["counts"]["waiting"] == waiting - 1
        # a second one, and the page goes away inside its window: it is sent at once (keepalive)
        nxt = next(c for c in app.api.queue()["items"] if c["id"] != card["id"])
        b.eval("location.hash = '#/decisoes'")
        b.wait_for(f"{route_is('decisoes')} && !!document.querySelector('[data-item=\"{nxt['id']}\"] .dec-opt')", 10)
        b.eval(f"document.querySelector('[data-item=\"{nxt['id']}\"] .dec-opt:not([data-effect=defer]):not([data-effect=edit]):not(.other)').click()")
        time.sleep(0.3)
        b.open("about:blank", wait=0.5)
        end = time.time() + 5
        while time.time() < end and app.api.state()["counts"]["waiting"] != waiting - 2:
            time.sleep(0.2)
        assert app.api.state()["counts"]["waiting"] == waiting - 2


# --- 206: the note filter names the file you opened, and each card says how it is about it -----------------

AGENDA_NOTE = "claude-memory/feedback-read-whole-agenda.md"
AGENDA_RULE = "Rule/agenda-at-session-start-12bdcc"
CONSTITUTION = "studio/constitution.md"
AGENDA_DECISION = "Decision/agenda-at-session-start-602dbc"  # constitution.md line 18, against the agenda rule

FILTERED = """JSON.stringify((() => { const chip = document.querySelector('.dec .chip-note');
  return { chip: chip && chip.querySelector('.lbl').textContent, n: chip && chip.querySelector('.n').textContent,
    cards: [...document.querySelectorAll('.dec .card')].map((c) => [...c.querySelectorAll('.dec-side')].map((s) => ({
      place: ((s.querySelector('.loc-path') || {}).dataset || {}).path || '',
      mark: s.classList.contains('on-note') ? 'note' : s.classList.contains('on-rule') ? 'rule' : null,
      label: (s.querySelector('.side-on') || {}).textContent || null }))) }; })())"""
DECIDE_LINK = "(() => { const a = [...document.querySelectorAll('.mp .note-drawer .nd-decide a')].find((x) => x.getClientRects().length); return a ? a.textContent.trim() : null; })()"


def server_cards(app: App, path: str, claims: list[str]) -> set[str]:
    """The cards a note's drawer counts (note-view.js openItems), from what the server says of the note."""
    lines = app.api.read_file(path)["facts"]["lines"]
    about = [f for f in lines if f["claim"] in claims] if claims and any(f["claim"] in claims for f in lines) else lines
    return {i["card"] for f in about for i in f["items"]}


def check_filter(seen: dict, path: str, expected: int) -> None:
    name = path.split("/")[-1]
    assert seen["chip"] == name, seen  # the file you opened, never the place of one card
    assert seen["n"] == str(len(seen["cards"])) == str(expected), seen
    for sides in seen["cards"]:
        marks = [s["mark"] for s in sides if s["mark"]]
        assert marks, ("every card says how it is about the note", sides)
        here = [s for s in sides if s["place"].split(":")[0] == path]
        for s in sides:
            if s["mark"] == "note":  # only a side written in the note itself
                assert s["place"].split(":")[0] == path and s["label"] == "Nesta nota", sides
            elif s["mark"] == "rule":  # only on a card with no side in the note
                assert not here and s["place"].split(":")[0] != path and s["label"] == "Mesma regra em outro arquivo", sides
        if here:
            assert all(s["mark"] == "note" for s in here), sides


@chrome
def test_the_note_filter_names_the_note_and_marks_only_what_is_in_it(app):
    """QA-2026-12-09-206: the chip named `feedback-read-whole-agenda.md:6`, a place only 1 of 3 cards showed, and
    "Nesta nota" was on all 5 sides, even on the decision that says the opposite of the note. Now the chip names the
    file opened; "Nesta nota" marks only a side in that file; a card that shows the same rule written in another
    file says that instead; and the drawer's "Decidir · N" is the number of cards shown."""
    with Browser(size=(1440, 900)) as b:
        for path, node in ((AGENDA_NOTE, AGENDA_RULE), (CONSTITUTION, AGENDA_DECISION)):
            expected = len(server_cards(app, path, [node]))
            assert expected >= (2 if path == AGENDA_NOTE else 1), (path, expected)
            b.open("about:blank", wait=0.1)
            b.open(app.server.url("#/mapa?nb=studio&n=" + node.replace("/", "%2F")))
            text = b.wait_for(DECIDE_LINK, 30)
            n = int(text.split("·")[-1]) if "·" in text else 1
            assert n == expected, (path, text, expected)
            b.eval("[...document.querySelectorAll('.mp .note-drawer .nd-decide a')].find((x) => x.getClientRects().length).click()")
            b.wait_for(f"{route_is('decisoes')} && !!document.querySelector('.dec .chip-note') && !document.querySelector('.dec .sk-card') && document.querySelectorAll('.dec .card').length > 0", 15)
            time.sleep(0.8)
            seen = json.loads(b.eval(FILTERED))
            check_filter(seen, path, n)
            if path == AGENDA_NOTE:
                # the agenda rule is in this note once (a duplicate card); the other two show it in AGENTS.md
                assert sum(1 for sides in seen["cards"] if any(s["mark"] == "note" for s in sides)) == 1, seen
                assert sum(1 for sides in seen["cards"] if any(s["mark"] == "rule" for s in sides)) == 2, seen
                # the decision at constitution.md:18, against the note, carries no label
                assert all(s["mark"] is None for sides in seen["cards"] for s in sides if s["place"] == "studio/constitution.md:18"), seen
            else:
                # the replaced rule, in AGENTS.md, is not "in" the constitution
                assert all(s["mark"] != "note" for sides in seen["cards"] for s in sides if s["place"].startswith("global/")), seen
        # the whole constitution, from the address alone
        expected = len(server_cards(app, CONSTITUTION, []))
        b.eval(f"location.hash = {json.dumps('#/decisoes?nota=' + CONSTITUTION.replace('/', '%2F'))}")
        b.wait_for(f"!!document.querySelector('.dec .chip-note') && document.querySelector('.dec .chip-note .n').textContent === '{expected}'", 10)
        time.sleep(0.6)
        check_filter(json.loads(b.eval(FILTERED)), CONSTITUTION, expected)


# --- 402: on a tablet the drawer leaves the map, and the card's answers, usable ------------------------------

TABLET = """JSON.stringify((() => {
  const hit = (el) => { if (!el || !el.getClientRects().length) return false; const r = el.getBoundingClientRect();
    const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!e && el.contains(e); };
  const scr = [...document.querySelectorAll('.screen')].find((s) => !s.hasAttribute('data-hidden'));
  const d = scr.querySelector('.note-drawer'); const r = d.getBoundingClientRect();
  const map = scr.querySelector('canvas.map'), side = scr.querySelector('.lt-graph .side');
  const queue = scr.querySelector('[id$="queue-count"]');
  const opts = [...scr.querySelectorAll('.dec .card .dec-opt')].filter((b) => b.getClientRects().length);
  return { open: !d.hidden, left: Math.round(r.left), width: Math.round(r.width), vw: innerWidth,
    mapLeft: map ? Math.round(Math.max(map.getBoundingClientRect().left, side && side.getClientRects().length ? side.getBoundingClientRect().right : 0)) : null,
    queue: queue ? hit(queue.closest('button')) : null,
    zoom: [...scr.querySelectorAll('[id$="z-in"], [id$="z-out"]')].map(hit),
    under: opts.filter((b) => b.getBoundingClientRect().right > r.left + 1).map((b) => b.textContent.trim()) };
})())"""


@chrome
def test_on_a_tablet_the_drawer_is_narrow_and_leaves_the_map_and_answers_usable(app):
    """QA-2026-12-09-402: from 900 to 1099 px the 560 px drawer left 41 to 140 px of map, covered the Queue button
    and the zoom, and in Decisions hid half the card's answers. Now it is 380 to 420 px (about 40% of the width),
    the Queue button and the zoom take a click, and in Decisions it pushes the list instead of covering it."""
    node = "Rule/commit-author-82df14"
    with Browser(size=(1440, 900)) as b:
        for width in (900, 1000, 1099):
            b.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            b.open("about:blank", wait=0.1)
            b.open(app.server.url("#/mapa?nb=studio&n=" + node.replace("/", "%2F")))
            b.wait_for(f"{map_ready()} && !document.querySelector('.mp .note-drawer').hidden && document.querySelector('.mp .note-drawer').getAnimations().every((a) => a.playState === 'finished')", 30)
            time.sleep(1.0)
            seen = json.loads(b.eval(TABLET))
            assert seen["open"] and 380 <= seen["width"] <= max(380, 0.45 * width) and seen["left"] + seen["width"] == width, (width, seen)
            assert seen["queue"] and all(seen["zoom"]) and len(seen["zoom"]) == 2, (width, seen)
            if width >= 1000:  # beside the map's list, 320 px of map at least (at 900 the list itself is the graph's)
                assert seen["left"] - seen["mapLeft"] >= 320, (width, seen)
            # Decisions: the note beside the card, none of its answers under the drawer
            b.eval("location.hash = '#/decisoes'")
            b.wait_for(f"{route_is('decisoes')} && !!document.querySelector('.dec .card .loc')", 15)
            b.eval("document.querySelector('.dec .card .loc').click()")
            b.wait_for("!document.querySelector('.dec .note-drawer').hidden && document.querySelector('.dec .note-drawer').getAnimations().every((a) => a.playState === 'finished')", 5)
            time.sleep(1.0)
            seen = json.loads(b.eval(TABLET))
            assert seen["open"] and 380 <= seen["width"] <= max(380, 0.45 * width), (width, seen)
            assert not seen["under"], (width, seen)


# --- 204: no step of the trail runs over the next one's separator ------------------------------------------

TRAIL = """JSON.stringify((() => {
  const nav = document.getElementById('trail'); if (nav.hidden) return null;
  const lis = [...nav.querySelectorAll('.crumbs > li')].filter((li) => li.getClientRects().length && getComputedStyle(li).display !== 'none');
  return lis.map((li, k) => { const s = li.querySelector('.crumb > span'), sep = li.querySelector('.sep');
    const sr = s.getBoundingClientRect(), lr = li.getBoundingClientRect(), cr = li.querySelector('.crumb').getBoundingClientRect();
    const showsSep = !!sep && sep.getClientRects().length > 0 && getComputedStyle(sep).display !== 'none';
    return { text: s.textContent, spanRight: sr.right, crumbRight: cr.right, liRight: lr.right, liLeft: lr.left,
      sepLeft: showsSep ? sep.getBoundingClientRect().left : null, sw: s.scrollWidth, cw: s.clientWidth,
      ellipsis: getComputedStyle(s).textOverflow === 'ellipsis' && getComputedStyle(s).whiteSpace === 'nowrap' }; });
})())"""


def trail_crossings(steps: list[dict]) -> list:
    bad = []
    for k, s in enumerate(steps):
        if s["spanRight"] > s["liRight"] + 0.5 or s["crumbRight"] > s["liRight"] + 0.5:
            bad.append(("runs out of its step", s))
        if s["sw"] > s["cw"] + 1 and not s["ellipsis"]:
            bad.append(("cut with no ellipsis", s))
        nxt = steps[k + 1] if k + 1 < len(steps) else None
        if nxt and nxt["sepLeft"] is not None and s["spanRight"] > nxt["sepLeft"] + 0.5:
            bad.append(("over the next separator", s, nxt))
    return bad


@chrome
def test_the_trail_never_crosses_a_separator(app):
    """QA-2026-12-09-204: at 1100 on the Map, "studio" ran from x 695 to 730 in a step ending at 705, over the arrow of
    the next step (713 to 728), and "Mapa" read "Ma…" past its own step. At 1100, 1180 and 1280, every step's words
    stay inside it, cut with an ellipsis when short of room, and none reaches the next separator."""
    node = "Rule/commit-author-82df14"
    with Browser(size=(1440, 900)) as b:
        for width in (1100, 1180, 1280):
            b.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            b.open("about:blank", wait=0.1)
            b.open(app.server.url("#/mapa?nb=studio&n=" + node.replace("/", "%2F")))
            b.wait_for(f"{map_ready()} && !document.getElementById('trail').hidden && document.querySelectorAll('#trail .crumbs > li').length >= 3", 30)
            time.sleep(1.2)  # the fonts and the trail's fit
            steps = json.loads(b.eval(TRAIL))
            assert steps and len(steps) >= 2, (width, steps)
            assert not trail_crossings(steps), (width, trail_crossings(steps))
