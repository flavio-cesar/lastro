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
