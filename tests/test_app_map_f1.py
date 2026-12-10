"""The Map of `lastro app --demo` against the owner's QA of 10/12/2026, front F1 (mouse and camera), in a real
headless Chrome (skipped without one). Each test fails on the code he used (c2e1706)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from graph_browser import Browser, find_chrome  # noqa: E402
from test_app_map_qa import MAP, NODE, App, open_map, resize  # noqa: E402

chrome = pytest.mark.skipif(find_chrome() is None, reason="Chrome is not installed")
DRAWER_OPEN = "document.querySelector('.mp .note-drawer') && !document.querySelector('.mp .note-drawer').hidden"
CANVAS = "JSON.stringify(document.querySelector('.mp canvas.map').getBoundingClientRect())"


@pytest.fixture()
def app():
    running = App()
    yield running
    running.stop()


def mouse(b: Browser, kind: str, x: float, y: float, button: str = "none", buttons: int = 0) -> None:
    b.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": button, "buttons": buttons, "clickCount": 1, "pointerType": "mouse"})


def at(b: Browser, node: str) -> dict:
    """Where a note is on the page, and the canvas."""
    c = json.loads(b.eval(CANVAS))
    p = json.loads(b.eval(f"JSON.stringify({MAP}.where({json.dumps(node)}))"))
    return {"x": c["left"] + p["x"], "y": c["top"] + p["y"], "r": p["r"], "canvas": c}


def view(b: Browser) -> dict:
    return json.loads(b.eval(f"JSON.stringify({MAP}.inspect())"))


def escape(b: Browser) -> None:
    b.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})


# --- F-01: the mouse's three buttons ----------------------------------------------------------------

@chrome
def test_only_the_left_button_opens_the_wheel_only_drags_the_right_one_asks_for_the_map_menu(app):
    """F-01: the three buttons dragged the map and opened notes, and the right one showed Chrome's menu."""
    watch = ("window.__ev=[];['contextmenu','pointerdown','auxclick'].forEach(function(t){document.addEventListener(t,function(e){"
             "window.__ev.push([t,e.button,e.defaultPrevented]);});});true")
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        b.eval(watch)
        node = at(b, NODE)
        orb = view(b)["orb"]
        # the right button on a note: no note opens, nothing moves, and the browser's menu is refused
        mouse(b, "mouseMoved", node["x"], node["y"])
        mouse(b, "mousePressed", node["x"], node["y"], "right", 2)
        for step in range(1, 6):
            mouse(b, "mouseMoved", node["x"] + step * 30, node["y"] + step * 20, "right", 2)
        mouse(b, "mouseReleased", node["x"] + 150, node["y"] + 100, "right", 0)
        time.sleep(0.5)
        after = view(b)
        assert after["selected"] is None, "the right button opened a note"
        assert abs(after["orb"]["x"] - orb["x"]) < 1 and abs(after["orb"]["y"] - orb["y"]) < 1, ("the right button dragged the map", orb, after["orb"])
        menus = [e for e in json.loads(b.eval("JSON.stringify(window.__ev)")) if e[0] == "contextmenu"]
        assert menus and all(e[2] for e in menus), ("the browser's own menu was not refused", menus)
        escape(b)
        # the wheel's button on a note: it opens nothing, and the browser's autoscroll is refused
        mouse(b, "mousePressed", node["x"], node["y"], "middle", 4)
        mouse(b, "mouseReleased", node["x"], node["y"], "middle", 0)
        time.sleep(0.4)
        assert view(b)["selected"] is None, "the wheel's button opened a note"
        downs = [e for e in json.loads(b.eval("JSON.stringify(window.__ev)")) if e[0] == "pointerdown" and e[1] == 1]
        assert downs and all(e[2] for e in downs), ("autoscroll was not refused", downs)
        # ... but it drags
        orb = view(b)["orb"]
        mouse(b, "mousePressed", 900, 500, "middle", 4)
        for step in range(1, 6):
            mouse(b, "mouseMoved", 900 - step * 20, 500 - step * 10, "middle", 4)
        mouse(b, "mouseReleased", 800, 450, "middle", 0)
        time.sleep(0.3)
        moved = view(b)["orb"]
        assert abs(moved["x"] - orb["x"] + 100) < 3 and abs(moved["y"] - orb["y"] + 50) < 3, ("the wheel's button does not drag", orb, moved)
        assert view(b)["selected"] is None
        # the left button still opens
        node = at(b, NODE)
        b.click(node["x"], node["y"])
        b.wait_for(DRAWER_OPEN, 5)
        assert view(b)["selected"] == NODE


# --- F-02: the map's own menu -------------------------------------------------------------------------

CTX_ITEMS = "JSON.stringify(Array.from(document.querySelectorAll('.mp-ctx [role=menuitem]')).map(function(i){return i.textContent;}))"
CTX_BOX = ("JSON.stringify((function(){var m=document.querySelector('.mp-ctx');if(!m)return null;var r=m.getBoundingClientRect();"
           "return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,w:innerWidth,h:innerHeight,"
           "focus:m.contains(document.activeElement),role:m.getAttribute('role')};})())")


def right_click(b: Browser, x: float, y: float) -> None:
    mouse(b, "mouseMoved", x, y)
    mouse(b, "mousePressed", x, y, "right", 2)
    mouse(b, "mouseReleased", x, y, "right", 0)
    b.wait_for("!!document.querySelector('.mp-ctx')", 5)
    time.sleep(0.3)  # its entrance done


def pick(b: Browser, label: str) -> None:
    b.eval("Array.from(document.querySelectorAll('.mp-ctx [role=menuitem]')).find(function(i){return i.textContent === %s;}).click()" % json.dumps(label))


@chrome
def test_the_right_button_opens_the_maps_own_menu_for_a_note_and_for_the_map(app):
    """F-02: on a note, open it, its decisions, its neighbours, its path and a new rule tied to it; on the empty map,
    center, everything, files and agents and a new rule. The look of the "more" menu: arrows, Escape gives the focus
    back, a click outside closes, never off the screen."""
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        node = at(b, NODE)
        right_click(b, node["x"], node["y"])
        items = json.loads(b.eval(CTX_ITEMS))
        assert items == ["Abrir nota", "Ver decisões desta nota", "Focar nos vizinhos", "Copiar caminho", "Nova regra ligada a esta nota"], items
        box = json.loads(b.eval(CTX_BOX))
        assert box["role"] == "menu" and box["focus"], box
        # at the pointer: below it, or above it when there is no room below
        assert abs(box["left"] - node["x"]) < 2 and min(abs(box["top"] - node["y"]), abs(box["bottom"] - node["y"])) < 2, (box, node)
        b.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "ArrowDown", "code": "ArrowDown", "windowsVirtualKeyCode": 40})
        assert b.eval("document.activeElement.textContent") == "Ver decisões desta nota"
        escape(b)
        assert b.eval("!document.querySelector('.mp-ctx')")
        assert b.eval("document.activeElement === document.querySelector('.mp canvas.map')"), "Escape gives the focus back to the map"
        assert view(b)["selected"] is None, "Escape on the menu leaves the map as it was"
        # focus on its neighbours: in focus, no drawer
        right_click(b, node["x"], node["y"])
        pick(b, "Focar nos vizinhos")
        b.wait_for(f"{MAP}.inspect().selected === {json.dumps(NODE)}", 5)
        time.sleep(0.4)
        assert b.eval("document.querySelector('.mp .note-drawer').hidden"), "focus on the neighbours opens no drawer"
        # open the note from the menu
        node = at(b, NODE)
        right_click(b, node["x"], node["y"])
        pick(b, "Abrir nota")
        b.wait_for(DRAWER_OPEN, 5)
        # on the empty map, near the bottom right corner: the menu opens whole on screen
        c = json.loads(b.eval(CANVAS))
        empty = next((x, y) for x, y in ((c["right"] - 6, c["bottom"] - 6), (c["left"] + 8, c["bottom"] - 6))
                     if b.eval(f"(function(){{var r=document.querySelector('.mp canvas.map').getBoundingClientRect();return {MAP}.inspect().dots.every(function(d){{return Math.hypot(r.left+d.x-{x},r.top+d.y-{y})>d.r+12;}});}})()"))
        right_click(b, *empty)
        items = json.loads(b.eval(CTX_ITEMS))
        assert items[:2] == ["Centralizar mapa", "Tudo"] and "Mostrar arquivos e agentes" in items and items[-1] == "Nova regra", items
        box = json.loads(b.eval(CTX_BOX))
        assert box["left"] >= 0 and box["top"] >= 0 and box["right"] <= box["w"] and box["bottom"] <= box["h"], box
        mouse(b, "mousePressed", 700, 400, "left", 1)  # a click outside closes it
        mouse(b, "mouseReleased", 700, 400, "left", 0)
        assert b.eval("!document.querySelector('.mp-ctx')")
        # files and agents come on, and the item says it can put them away
        right_click(b, *empty)
        pick(b, "Mostrar arquivos e agentes")
        assert b.eval(f"{MAP}.contextShown()")
        right_click(b, *empty)
        assert "Esconder arquivos e agentes" in json.loads(b.eval(CTX_ITEMS))
        escape(b)
        # center: the whole map back in view after zooming in
        b.eval(f"{MAP}.fit()")
        time.sleep(1.0)
        fit = view(b)["orb"]
        b.eval(f"document.querySelector('.mp .lt-graph [id$=\"z-in\"]').click()")
        time.sleep(0.8)
        assert abs(view(b)["orb"]["r"] - fit["r"]) > 1
        right_click(b, *empty)
        pick(b, "Centralizar mapa")
        time.sleep(1.0)
        assert abs(view(b)["orb"]["r"] - fit["r"]) < 0.5


@chrome
def test_read_only_hides_new_rule_from_the_menu(app):
    """F-02 / F-16: "new rule" writes a draft, so it is not offered in "Read only"."""
    app.ctx.read_only = True
    app.api.ctx.read_only = True
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        node = at(b, NODE)
        right_click(b, node["x"], node["y"])
        assert not any("regra" in i.lower() for i in json.loads(b.eval(CTX_ITEMS)))


# --- F-03: a trip timed by its distance -----------------------------------------------------------------

TRACK = """(function(id){window.__trk=[];var g=%s,c=document.querySelector('.mp canvas.map');var t0=performance.now();
function tick(){setTimeout(function(){var p=g.where(id);window.__trk.push([performance.now()-t0,p.x,p.y]);
if(performance.now()-t0<1400)requestAnimationFrame(tick);},0);}requestAnimationFrame(tick);g.focus(id);return true;})(%%s)""" % MAP


def trip(b: Browser, node: str) -> dict:
    b.eval(TRACK % json.dumps(node))
    time.sleep(1.6)
    rows = json.loads(b.eval("JSON.stringify(window.__trk)"))
    x0, y0, (_, x1, y1) = rows[0][1], rows[0][2], rows[-1]
    whole = max(1e-6, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
    done = [(t, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / whole ** 2) for t, x, y in rows]
    t95 = next(t for t, f in done if f >= 0.95)
    early = max(f for t, f in done if t <= 40)
    return {"px": whole, "t95": t95, "early": early}


@chrome
def test_a_far_trip_takes_its_time_and_sets_off_softly_a_hop_stays_as_it_was(app):
    """F-03: a click on a far note dragged the map there "fast and forced": the spring took the same time for any
    distance, at full speed from the first frame. A far trip now lasts longer and leaves softly; a hop to a note
    nearby, the drawer open (which the owner praised), keeps the spring."""
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        rest = view(b)
        home = next(d for d in rest["dots"] if d["id"] == NODE)
        apart = lambda d: ((d["x"] - home["x"]) ** 2 + (d["y"] - home["y"]) ** 2) ** 0.5  # noqa: E731
        far_dot = max((d for d in rest["dots"] if d["r"] >= 2), key=apart)
        near_dot = min((d for d in rest["dots"] if d["id"] != NODE and 40 < apart(d) < 90), key=apart)
        b.eval(f"{MAP}.focus({json.dumps(NODE)})")
        b.wait_for(DRAWER_OPEN, 5)
        time.sleep(1.5)
        near = trip(b, near_dot["id"])  # a hop from the note open
        far = trip(b, far_dot["id"])  # then across the map
        assert far["px"] > 600 and near["px"] < 250, (far, near)
        assert 400 <= far["t95"] <= 800, ("a far trip takes as long as a near one", far, near)
        assert far["early"] < 0.06, ("the far trip leaves at full speed", far)
        assert near["t95"] <= 420, ("a hop got slower", near)


# --- F-04: the map slides with the drawer -----------------------------------------------------------

SAMPLE = """(function(id, act){window.__f4=[];var g=%s,d=document.querySelector('.mp .note-drawer'),body=document.querySelector('.mp-body');
var t0=performance.now();function read(){var cv=document.querySelector('.mp canvas.map'),p=g.where(id),c=cv.getBoundingClientRect();
var cs=getComputedStyle(d),r=d.getBoundingClientRect(),m=/matrix\\(([^)]+)\\)/.exec(cs.transform),tx=m?+m[1].split(',')[4]:0;
window.__f4.push({t:performance.now()-t0,x:c.left+p.x,op:d.hidden?0:+cs.opacity,cls:d.className,dl:r.left-tx,cl:c.left,cr:c.right,
br:body.getBoundingClientRect().right,hidden:d.hidden,stale:Math.round(c.width*devicePixelRatio)!==cv.width});}
function tick(){setTimeout(function(){read();if(performance.now()-t0<900)requestAnimationFrame(tick);},0);}
read();requestAnimationFrame(tick);setTimeout(act,40);return true;})(%%s, function(){%%s})""" % MAP


def slide(b: Browser, node: str, act: str) -> list[dict]:
    b.eval(SAMPLE % (json.dumps(node), act))
    time.sleep(1.2)
    return json.loads(b.eval("JSON.stringify(window.__f4)"))


def follows(rows: list[dict], opening: bool) -> dict:
    """How far the note's progress from its old place to its new one strays from the drawer's own progress (its
    opacity runs on the drawer's duration and curve), frame by frame. The sampler reads after each frame's
    callbacks, so it can catch, between two frames, a layout the map has not drawn yet (the canvas resized,
    the drawer just hidden): those reads are no frame anyone saw, and are left out."""
    rows = [r for n, r in enumerate(rows) if not r["stale"] and not (r["hidden"] and n and not rows[n - 1]["hidden"])]
    x0, x1 = rows[0]["x"], rows[-1]["x"]
    moving = [r for r in rows if r["op"] not in (0, 1) or abs(r["x"] - x0) > 0.5 and abs(r["x"] - x1) > 0.5]
    errs = [(abs((r["x"] - x0) / (x1 - x0) - (r["op"] if opening else 1 - r["op"])), r) for r in moving]
    worst = max(errs, key=lambda e: e[0], default=(1, None))
    return {"shift": x1 - x0, "frames": len(moving), "worst": worst[0], "at": worst[1],
            "rows": [(round(r["t"]), round((r["x"] - x0) / (x1 - x0), 3), round(r["op"], 3), r["cls"][-6:]) for r in rows[:40]]}


@chrome
def test_the_map_slides_with_the_drawer_when_a_note_opens_and_closes(app):
    """F-04: the note in focus went to the new middle on its own time and curve, not the drawer's: "the map moves, but
    the screen does not". It now follows the drawer frame by frame, opening and closing, and ends in the middle of
    the room left in view (closing: of the whole map, not back to the view before)."""
    with Browser(size=(1440, 900)) as b:
        for width, height in ((1440, 900), (1100, 700), (1000, 700)):
            resize(b, width, height)
            open_map(b, app)
            b.eval(f"{MAP}.focus({json.dumps(NODE)})")  # a note open, the camera landed
            b.wait_for(DRAWER_OPEN, 5)
            time.sleep(1.5)
            rows = slide(b, NODE, "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            closed = follows(rows, False)
            assert abs(closed["shift"]) > 100 and closed["frames"] >= 3, (width, "closing", closed)
            assert closed["worst"] < 0.05, (width, "closing: the map does not slide with the drawer", closed)
            end = rows[-1]
            assert abs(end["x"] - (end["cl"] + end["cr"]) / 2) < 3, (width, "closing: the note is not in the middle of the whole map", end)
            assert view(b)["selected"] is None  # QA-2026-12-09-502 still holds
            time.sleep(0.3)
            rows = slide(b, NODE, f"{MAP}.focus({json.dumps(NODE)})")  # the same note again, from the middle
            opened = follows(rows, True)
            assert abs(opened["shift"]) > 100 and opened["frames"] >= 3, (width, "opening", opened)
            assert opened["worst"] < 0.05, (width, "opening: the map does not slide with the drawer", opened)
            end = rows[-1]
            assert abs(end["x"] - (end["cl"] + end["dl"]) / 2) < 3, (width, "opening: the note is not in the middle of the room left", end)


# --- F-05: a click fills no hidden panel ----------------------------------------------------------------

@chrome
def test_a_click_on_a_note_fills_no_hidden_panel_and_fetches_no_detail(app):
    """F-05 (one of the long frames on a click): embedded, the block's own note panel stays shut, yet every click filled
    it (laid out, hidden) and fetched the note's group detail for it."""
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        b.eval("window.__det=0;var f=window.fetch;window.fetch=function(u){if(String(u).indexOf('/detail')>=0)window.__det++;return f.apply(this,arguments);};true")
        node = at(b, NODE)
        b.click(node["x"], node["y"])
        b.wait_for(DRAWER_OPEN, 5)
        time.sleep(0.6)
        assert b.eval("document.querySelector('.mp .lt-graph [id$=\"p-body\"]').childElementCount") == 0
        assert b.eval("window.__det") == 0


# --- F-06 and F-07: the questions and the notebooks ------------------------------------------------------

NOTEBOOKS = "JSON.stringify(Array.from(document.querySelectorAll('.mp .nb-seg a')).map(function(a){return a.textContent;}))"


@chrome
def test_global_is_the_first_notebook(app):
    """F-07: "global" holds for every notebook, and it came last in the Map's list."""
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        names = json.loads(b.eval(NOTEBOOKS))
        assert len(names) > 1 and names[0] == "global", names


PRESSED = "JSON.stringify(Array.from(document.querySelectorAll('.mp .mp-ask[aria-pressed]')).map(function(e){return [e.textContent, e.getAttribute('aria-pressed')];}))"


def lit(b: Browser) -> int:
    time.sleep(0.9)
    return len(view(b)["lit"])


@chrome
def test_a_second_click_on_the_question_that_is_on_takes_it_off(app):
    """F-06: "what holds", "what each agent reads", "where is there conflict" stayed on after a second click, even in
    another notebook; the way back was More > Everything."""
    with Browser(size=(1440, 900)) as b:
        open_map(b, app)
        names = json.loads(b.eval(NOTEBOOKS))
        everything = lit(b)
        for n in range(3):
            button = f"document.querySelectorAll('.mp .mp-asks > .mp-ask')[{n}]"
            b.eval(f"{button}.click()")
            assert json.loads(b.eval(PRESSED))[n][1] == "true"
            on = lit(b)
            b.eval(f"{button}.click()")
            assert json.loads(b.eval(PRESSED))[n][1] == "false", (n, "a second click leaves the question on")
            assert lit(b) == everything, (n, on, everything)
        # in another notebook, the question on is still the one pressed, and a click takes it off there too
        b.eval("document.querySelectorAll('.mp .mp-asks > .mp-ask')[2].click()")
        other = names[1] if names[0] == "studio" else next(n for n in names if n != "studio")
        b.eval(f"location.hash = '#/mapa?nb={other}'")
        b.wait_for(f"{MAP} && document.documentElement.getAttribute('data-entrance-done-ms') && "
                   f"document.querySelector('.mp .nb-seg a[aria-pressed=true]').textContent === {json.dumps(other)}", 20)
        assert json.loads(b.eval(PRESSED))[2][1] == "true"
        b.eval("document.querySelectorAll('.mp .mp-asks > .mp-ask')[2].click()")
        assert all(p[1] == "false" for p in json.loads(b.eval(PRESSED)))
        # and in "more": the one on comes off too
        b.eval("document.querySelector('.mp .mp-more').click()")
        b.eval("document.querySelectorAll('.mp .menu [role=menuitem]')[1].click()")
        b.eval("document.querySelector('.mp .mp-more').click()")
        assert b.eval("document.querySelectorAll('.mp .menu [role=menuitem]')[1].classList.contains('on')")
        b.eval("document.querySelectorAll('.mp .menu [role=menuitem]')[1].click()")
        b.eval("document.querySelector('.mp .mp-more').click()")
        assert not b.eval("document.querySelectorAll('.mp .menu [role=menuitem]')[1].classList.contains('on')")
