"""Where every node of the graph page sits. A pure function, no physics.

The drawing means something: how far a node is from the centre says what kind
of note it is, the slice of the circle says what it is about, and inside one
slice the heavier notes sit closer to the centre.

    ring    by type: laws in the centre, then decisions, states, memories,
            source files, the agents and research at the edge; open questions
            (queue items) sit outside everything: the page marks them on the notes
            they are about and does not draw them
    sector  one slice per subject (the node's `sector`), in alphabetical order
            from the top, clockwise; "global" comes first; a slice's angle is
            proportional to how many notes of rings 0 to 5 it holds
    order   inside a ring and a slice: heaviest first, then by id, filling arcs
            from the inside out; a row that is not full is centred in its slice

Same nodes in, same numbers out, whatever their order. Nothing overlaps: every
node of a ring gets the slot of the ring's largest node, rows of one ring are a
slot apart, rings are a gap apart, and a node never crosses its slice border.
"""

from __future__ import annotations

import math
from typing import Any

# Distance from the centre, by node type. Agents and research live outside the
# notes they read or summarise.
RING_OF_TYPE = {
    "Rule": 0,
    "Decision": 1,
    "State": 2,
    "Memory": 3,
    "Resolution": 8,
    "Source": 5,
    "Agent": 6,
    "Reference": 7,
    "Group": 7,
}
RING_NAMES = ("laws", "decisions", "states", "memories", "", "sources", "agents", "research", "queue")
SECTOR_RINGS = range(0, 6)  # the rings that decide how wide each slice is

GAP = 3.0  # space between two nodes, in layout units
RING_GAP = 18.0  # empty band between two rings, so each ring reads as one band
LABEL_GAP = 46.0  # extra band before the agents ring: where the page writes the slice names
START_RADIUS = 30.0  # the empty disc in the centre
SECTOR_PAD = math.radians(1.6)  # empty angle between two slices
MIN_SECTOR_SHARE = 0.025  # no slice narrower than this fraction of the circle


def node_size(node: dict[str, Any]) -> float:
    """Radius of a node in layout units, from its type and weight."""
    kind = node["type"]
    weight = node.get("weight") or 0
    if kind == "Agent":
        return 13.0
    if kind == "Group":
        return round(min(30.0, 9.0 + 2.4 * math.log2(1 + max(weight, 0))), 2)
    if kind == "Resolution":
        return 6.0
    if kind == "Source":
        return round(3.5 + 0.35 * min(max(weight, 0), 10), 2)
    return round(3.0 + 0.8 * min(max(weight, 0), 12), 2)


def _sector_order(names: set[str]) -> list[str]:
    return sorted(names, key=lambda name: (name != "global", name))


def _sector_wedges(nodes: list[dict[str, Any]], rings: list[int]) -> dict[str, tuple[float, float]]:
    """Start and end angle of each slice, clockwise from the top."""
    counts: dict[str, int] = {}
    for node, ring in zip(nodes, rings):
        if ring in SECTOR_RINGS:
            counts[node["sector"]] = counts.get(node["sector"], 0) + 1
    for node in nodes:  # a subject seen only at the edge still gets a slice; agents and groups use none
        if node["type"] not in ("Agent", "Group"):
            counts.setdefault(node["sector"], 0)
    total = sum(counts.values()) or 1
    names = _sector_order(set(counts))
    shares = {name: max(counts[name] / total, MIN_SECTOR_SHARE) for name in names}
    scale = 2 * math.pi / sum(shares.values())
    wedges, start = {}, 0.0
    for name in names:
        end = start + shares[name] * scale
        wedges[name] = (start, end)
        start = end
    return wedges


def _even_track(
    members: list[int], radius: float, slot: float, angles: dict[int, tuple[float, float]], offset: float = 0.0
) -> float:
    """Spread a few nodes evenly round one circle, starting `offset` after the top. Returns the radius used."""
    count = len(members)
    if count > 1:
        radius = max(radius, slot / (2 * math.sin(math.pi / count)))
    for index, member in enumerate(members):
        angles[member] = (radius, offset + 2 * math.pi * index / count)
    return radius


def _fill_ring(
    members: list[int],
    nodes: list[dict[str, Any]],
    inner: float,
    slot: float,
    wedges: dict[str, tuple[float, float]],
    angles: dict[int, tuple[float, float]],
) -> float:
    """Place a ring's nodes slice by slice, row by row. Returns the radius of the last row."""
    waiting: dict[str, list[int]] = {}
    for member in members:
        waiting.setdefault(nodes[member]["sector"], []).append(member)
    for queue in waiting.values():
        queue.sort(key=lambda m: (-(nodes[m].get("weight") or 0), nodes[m]["id"]))
    row, radius = 0, inner
    while any(waiting.values()):
        radius = inner + slot / 2 + row * slot
        half = math.asin(min(1.0, slot / (2 * radius)))  # half the angle one node takes
        step = 2 * half
        for name in _sector_order(set(waiting)):
            queue = waiting[name]
            if not queue:
                continue
            start, end = wedges[name]
            low, high = start + SECTOR_PAD / 2 + half, end - SECTOR_PAD / 2 - half
            if high < low:
                continue  # too narrow this close to the centre: try the next row
            capacity = int((high - low) / step + 1e-9) + 1
            taken, waiting[name] = queue[:capacity], queue[capacity:]
            first = low if len(taken) == capacity else (low + high) / 2 - step * (len(taken) - 1) / 2
            for index, member in enumerate(taken):
                angles[member] = (radius, first + index * step)
        row += 1
        if row > 100_000:
            raise RuntimeError("layout did not converge")
    return radius


def layout(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copies of the nodes with `x`, `y`, `ring` and `size` filled in.

    Each node needs `id`, `type` (one of RING_OF_TYPE) and `sector`; `weight`
    is optional (missing counts as 0). Other fields are kept as they are.
    The result is in the same order as the input.
    """
    for node in nodes:
        if node.get("type") not in RING_OF_TYPE:
            raise ValueError(f"node {node.get('id')!r}: type {node.get('type')!r} has no ring")
        if not isinstance(node.get("sector"), str) or not node["sector"].strip():
            raise ValueError(f"node {node.get('id')!r}: sector is missing")
    rings = [RING_OF_TYPE[node["type"]] for node in nodes]
    sizes = [node_size(node) for node in nodes]
    wedges = _sector_wedges(nodes, rings)
    angles: dict[int, tuple[float, float]] = {}

    outer = START_RADIUS
    for ring in sorted(set(rings)):
        members = [i for i, r in enumerate(rings) if r == ring]
        members.sort(key=lambda i: nodes[i]["id"])
        slot = 2 * max(sizes[i] for i in members) + GAP
        if ring == RING_OF_TYPE["Agent"]:
            outer += LABEL_GAP
            # half a step off the top, so no agent sits right under a research group
            last = _even_track(members, outer + slot / 2, slot, angles, offset=math.pi / len(members))
        else:
            groups = [i for i in members if nodes[i]["type"] == "Group"]
            notes = [i for i in members if nodes[i]["type"] != "Group"]
            last = outer
            if groups:
                group_slot = 2 * max(sizes[i] for i in groups) + GAP
                last = _even_track(groups, outer + group_slot / 2, group_slot, angles)
                outer = last + group_slot / 2
                slot = 2 * max([sizes[i] for i in notes] or [0.0]) + GAP
            if notes:
                last = _fill_ring(notes, nodes, outer, slot, wedges, angles)
        outer = last + slot / 2 + RING_GAP

    placed = []
    for index, node in enumerate(nodes):
        radius, angle = angles[index]
        copy = dict(node)
        copy["x"] = round(radius * math.sin(angle), 2) + 0.0
        copy["y"] = round(-radius * math.cos(angle), 2) + 0.0
        copy["ring"] = rings[index]
        copy["size"] = sizes[index]
        placed.append(copy)
    return placed
