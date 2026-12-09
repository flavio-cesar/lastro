"""What the card of the note under the pointer must be, on the static page of `lastro graph` and on the app's Map.

The owner's call of 09/12/2026 (QA-2026-12-09-009, 104, 105, 303, 304): the note under the pointer always wears a
card of its own, fixed right by it (at most REACH px off its edge), with its whole name and state. Of the places round
the note it takes the one that covers the fewest points and cards; it may cover a neighbour, as any tip does, but never
the selected note's card, a control or a panel. It never follows the pointer, never flashes and never moves; one card
per note, never two. These helpers read `inspect()` of the mounted graph and the frames recorded while hovering.
"""

from __future__ import annotations

import math

REACH = 24  # px from the note's edge to its hover card, at most
ANGLES = [0, 30, 60, 90, 120, 150, 180, -150, -120, -90, -60, -30]
RINGS = [0, 16]
WIDEST = 300  # a hover card this wide may end its name in an ellipsis (after two lines)
SEL_RING = 10  # QA-2026-12-09-403: the selected note and its ring, this far beyond its edge, no hover card covers
TOUCH = 3  # QA-2026-12-09-404: a card nearer than this to another note's edge touches it

# Every frame while the pointer sits on a note: every card drawn and the note under the pointer.
WATCH = """(function(){
  window.__frames = []; window.__watch = true;
  (function tick(){ if (!window.__watch) return;
    var s = %s.inspect();
    window.__frames.push({cards: s.cards, hovered: s.hovered, selected: s.selected, dots: s.dots, blocked: s.blocked, tied: s.tied, size: s.size,
      tip: !!document.querySelector('.lt-graph .tip, .lt-graph .strip')});
    requestAnimationFrame(tick); })();
})()"""
STOP = "(function(){window.__watch=false;return JSON.stringify(window.__frames);})()"


def overlaps(a: dict, b: dict) -> bool:
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


def covers(box: dict, dot: dict) -> bool:
    nx = min(max(dot["x"], box["x"]), box["x"] + box["w"])
    ny = min(max(dot["y"], box["y"]), box["y"] + box["h"])
    return (nx - dot["x"]) ** 2 + (ny - dot["y"]) ** 2 < (dot["r"] - 0.5) ** 2


def gap_to(box: dict, dot: dict) -> float:
    """How far the box is from the edge of the note's circle."""
    nx = min(max(dot["x"], box["x"]), box["x"] + box["w"])
    ny = min(max(dot["y"], box["y"]), box["y"] + box["h"])
    return max(0.0, math.hypot(nx - dot["x"], ny - dot["y"]) - dot["r"])


def steady(frames: list[dict], node: str, own: bool = False) -> list[str]:
    """Nothing flashes, nothing moves, nothing follows the pointer: once the card of `node` shows, it stays, in one place,
    and no note ever has two cards; no element that follows the pointer is in the page. `own`: the note wore its card
    before the hover; that same card says its whole name once the hover intent has passed, grown from the edge that
    faces its note (that edge and its height stay)."""
    bad = []
    if any(f["tip"] for f in frames):
        bad.append("a tip or strip element is in the page")
    for f in frames:
        ids = [c["id"] for c in f["cards"]]
        if len(ids) != len(set(ids)):
            bad.append(f"a note with two cards: {sorted({i for i in ids if ids.count(i) > 1})[:2]}")
            break
    places = []
    for f in frames:
        mine = [c for c in f["cards"] if c["id"] == node]
        if places and not mine:
            bad.append(f"the card of {node} went away and came back")
            break
        if mine:
            places.append(tuple(round(mine[0][k], 1) for k in ("x", "y", "w", "h")))
    shapes = list(dict.fromkeys(places))  # in the order they came
    if own and len(shapes) == 2:
        (x0, y0, w0, h0), (x1, y1, w1, h1) = shapes
        kept = abs(x0 - x1) <= 0.2 or abs(x0 + w0 - x1 - w1) <= 0.2 or abs(x0 + w0 / 2 - x1 - w1 / 2) <= 0.2
        # a name on two lines grows the card in height too, from the edge that faces its note
        held = abs(y0 - y1) <= 0.2 or abs(y0 + h0 - y1 - h1) <= 0.2 or abs(y0 + h0 / 2 - y1 - h1 / 2) <= 0.2
        grew = w1 >= w0 and h1 >= h0 and (w1 > w0 or h1 > h0)
        if not (kept and held and grew and places.index(shapes[1]) > 0 and shapes[0] not in places[places.index(shapes[1]):]):
            bad.append(f"the card of {node} moved: {shapes}")
    elif len(shapes) > 1:
        bad.append(f"the card of {node} moved: {shapes[:3]}")
    return bad


def chosen_at(frames: list[dict], now: dict, node: str) -> dict:
    """The frame in which the card of `node` took the place and shape it has now: what the map saw when it chose."""
    last = next((c for c in now["cards"] if c["id"] == node), None)
    if last is None:
        return now
    key = tuple(round(last[k], 1) for k in ("x", "y", "w", "h"))
    for f in frames:
        mine = next((c for c in f["cards"] if c["id"] == node), None)
        if mine and tuple(round(mine[k], 1) for k in ("x", "y", "w", "h")) == key and "dots" in f:
            return f
    return now


def problems(now: dict, node: str, label: str | None = None, weight: float | None = None, own: bool = False) -> list[str]:
    """The card of `node`, the note under the pointer, against the owner's rules. `own`: the note wore a card before the
    hover (that card shows, whole, where it was), so the place was not chosen for the hover."""
    cards = [c for c in now["cards"] if c["id"] == node]
    if len(cards) != 1:
        return [f"{node} wears {len(cards)} cards"]
    card = cards[0]
    dot = next((d for d in now["dots"] if d["id"] == node), None)
    if dot is None:
        return [f"{node} is not drawn"]
    bad = []
    gap = gap_to(card, dot)
    # further out only when no place right by it is free of the selected note, its card and the controls
    if gap > REACH + 0.5 and least_covering(now, node, card, dot) is not None:
        bad.append(f"the card of {node} is {gap:.0f} px off its note")
    selected = now["selected"]
    mine = next((c for c in now["cards"] if c["id"] == selected), None) if selected and selected != node else None
    if mine and overlaps(card, mine):
        bad.append(f"the card of {node} covers the selected note's card")
    ring = selected_ring(now, node)
    if ring and covers(card, ring):
        bad.append(f"the card of {node} covers the selected note or its ring")
    for box in now["blocked"]:
        if overlaps(card, box):
            bad.append(f"the card of {node} covers a control or a panel at {box}")
    size = now["size"]
    if card["x"] < 0 or card["y"] < 0 or card["x"] + card["w"] > size["w"] or card["y"] + card["h"] > size["h"]:
        bad.append(f"the card of {node} runs off the map")
    if label is not None:
        title = card.get("title", "")
        widest = min(WIDEST, size["w"] - now.get("cover", {}).get("right", 0) - 16)
        whole = title == label or (title.endswith("…") and label.startswith(title[:-1].rstrip()) and card["w"] >= widest)
        if not whole:
            bad.append(f"the card of {node} says {title!r}, not its whole name {label!r}")
    if weight is not None and f"peso {weight:g}" not in card.get("sub", "") and f"weight {weight:g}" not in card.get("sub", ""):
        bad.append(f"the card of {node} does not say its weight: {card.get('sub')!r}")
    if not own:
        best = least_covering(now, node, card, dot)
        chosen = cost(now, node, card["x"], card["y"], card["w"], card["h"])
        if best is not None and chosen > best:
            bad.append(f"the card of {node} covers and touches {chosen} where a place round it does {best}")
    return bad


def selected_ring(now: dict, node: str) -> dict | None:
    """The selected note with its ring, as a circle no hover card covers (QA-2026-12-09-403)."""
    selected = now["selected"]
    dot = next((d for d in now["dots"] if d["id"] == selected), None) if selected and selected != node else None
    return {"x": dot["x"], "y": dot["y"], "r": dot["r"] + SEL_RING + 0.5} if dot else None


def cost(now: dict, node: str, x: float, y: float, w: float, h: float) -> tuple[int, int]:
    """What a hover card there would cover: each point drawn, and twice each card placed before it (with a note
    selected every other card is placed first; with none the hover card goes first); then, between places that cover
    as much, the points it would touch without covering (QA-2026-12-09-404)."""
    box = {"x": x, "y": y, "w": w, "h": h}
    others = [d for d in now["dots"] if d["id"] != node]
    hit = sum(1 for d in others if covers(box, d))
    if now["selected"]:
        tied = set(now.get("tied") or ())  # a name tied to the selected note weighs 50, as in labels.js (QA-2026-12-09-503)
        hit += sum(50 if c["id"] in tied else 2 for c in now["cards"] if c["id"] != node and overlaps(box, c))
    touch = sum(1 for d in others if not covers(box, d) and gap_to(box, d) < TOUCH)
    return hit, touch


def least_covering(now: dict, node: str, card: dict, dot: dict) -> tuple[int, int] | None:
    w, h, size = card["w"], card["h"], now["size"]
    no = list(now["blocked"])
    selected = now["selected"]
    if selected and selected != node:
        no += [c for c in now["cards"] if c["id"] == selected]
    sel_ring = selected_ring(now, node)
    best = None
    for ring in RINGS:
        off = dot["r"] + 8 + ring
        for angle in ANGLES:
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            ax, ay = dot["x"] + c * off, dot["y"] + s * off
            x = ax if c > 0.35 else ax - w if c < -0.35 else ax - w / 2
            y = ay if s > 0.35 else ay - h if s < -0.35 else ay - h / 2
            if x < 4 or y < 4 or x + w > size["w"] - 4 or y + h > size["h"] - 4:
                continue
            if any(overlaps({"x": x, "y": y, "w": w, "h": h}, b) for b in no):
                continue
            if sel_ring and covers({"x": x, "y": y, "w": w, "h": h}, sel_ring):
                continue
            here = cost(now, node, x, y, w, h)
            best = here if best is None else min(best, here)
    return best
