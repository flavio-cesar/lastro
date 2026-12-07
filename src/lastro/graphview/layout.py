"""Where every node of the graph page sits. A pure function, no physics.

The map is a set of communities around the notebook. The page draws the
notebook itself as an orb in the centre; around it, one community per subject
(the node's `sector`). Inside a community the notes grow out from a core:

    core     the heaviest note of the subject sits in the middle of its community
    spiral   the others follow by weight on a golden-angle spiral, each pushed out
             just far enough not to touch any note already placed, so the shape is
             round and organic and never a grid; lighter notes end up on the rim
    context  source files come after the notes of their subject, on the outside
             of the community (the page hides them until asked)
    ring     still the node's kind (`RING_OF_TYPE`): the page uses it for its
             filters and its timing, not for distance
    around   communities sit round the orb in sector order ("global" first, then
             alphabetical, clockwise from the top), as close as they can without
             overlapping; queue items sit outside everything (the page marks them
             on their notes and does not draw them)

Same nodes in, same numbers out, whatever their order. Nothing overlaps: every
note is placed only where it clears every other one by `GAP`.
"""

from __future__ import annotations

import math
from typing import Any

RING_OF_TYPE = {
    "Rule": 0,
    "Decision": 1,
    "State": 2,
    "Memory": 3,
    "Source": 5,
    "Agent": 6,
    "Reference": 7,
    "Group": 7,
    "Resolution": 8,
}
CLAIM_TYPES = ("Rule", "Decision", "State", "Memory", "Reference", "Group")

GAP = 2.6  # clear space between two notes, in layout units
ORB = 80.0  # radius kept free in the centre: the notebook's orb (46) and its name under it
COMMUNITY_GAP = 26.0  # clear space between two communities
GOLDEN = math.pi * (3 - math.sqrt(5))


def node_size(node: dict[str, Any]) -> float:
    """Radius of a node: the weight decides it, steeply, so the heavy notes lead."""
    kind = node["type"]
    weight = max(0, min(node.get("weight") or 0, 12))
    if kind == "Agent":
        return 10.0
    if kind == "Group":
        return round(min(26.0, 8.0 + 2.2 * math.log2(1 + max(node.get("weight") or 0, 0))), 2)
    if kind == "Resolution":
        return 4.0
    if kind == "Source":
        return round(2.4 + 0.22 * min(weight, 10), 2)
    return round(2.0 + 12.0 * (min(weight, 10) / 10) ** 1.6, 2)


def _sector_order(names: set[str]) -> list[str]:
    return sorted(names, key=lambda name: (name != "global", name))


class _Grid:
    """A spatial hash: which placed circles could touch a new one."""

    def __init__(self, cell: float):
        self.cell = cell
        self.cells: dict[tuple[int, int], list[tuple[float, float, float]]] = {}

    def clear(self, x: float, y: float, r: float, reach: float) -> bool:
        c = self.cell
        span = int(math.ceil((r + reach + GAP) / c))
        cx, cy = int(math.floor(x / c)), int(math.floor(y / c))
        for i in range(cx - span, cx + span + 1):
            for j in range(cy - span, cy + span + 1):
                for ox, oy, orr in self.cells.get((i, j), ()):
                    if (ox - x) ** 2 + (oy - y) ** 2 < (orr + r + GAP) ** 2:
                        return False
        return True

    def add(self, x: float, y: float, r: float) -> None:
        self.cells.setdefault((int(math.floor(x / self.cell)), int(math.floor(y / self.cell))), []).append((x, y, r))


def _community(members: list[int], nodes: list[dict[str, Any]], sizes: list[float]) -> tuple[dict[int, tuple[float, float]], float]:
    """Pack one community round its heaviest note. Returns local positions and the radius."""
    claims = [m for m in members if nodes[m]["type"] in CLAIM_TYPES]
    others = [m for m in members if nodes[m]["type"] not in CLAIM_TYPES]
    key = lambda m: (-(nodes[m].get("weight") or 0), nodes[m]["id"])  # noqa: E731
    order = sorted(claims, key=key) + sorted(others, key=key)
    biggest = max(sizes[m] for m in order)
    grid = _Grid(max(8.0, 2 * biggest + GAP))
    placed: dict[int, tuple[float, float]] = {}
    radius, reach, area = 0.0, 0.0, 0.0
    step = 0.9  # how far a note is pushed out each time it would touch another
    for index, member in enumerate(order):
        r = sizes[member]
        angle = index * GOLDEN
        # start where a disc holding everything placed so far would end, packed tight; then edge out
        dist = 0.0 if index == 0 else max(0.0, math.sqrt(area / (math.pi * 0.72)) - r)
        while True:
            x, y = dist * math.cos(angle), dist * math.sin(angle)
            if grid.clear(x, y, r, reach):
                break
            dist += step
        grid.add(x, y, r)
        area += math.pi * (r + GAP / 2) ** 2
        reach = max(reach, r)
        placed[member] = (x, y)
        radius = max(radius, math.hypot(x, y) + r)
    return placed, radius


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
    sizes = [node_size(node) for node in nodes]
    groups: dict[str, list[int]] = {}
    queue: list[int] = []
    for index, node in enumerate(nodes):
        if node["type"] == "Resolution":
            queue.append(index)
        else:
            groups.setdefault(node["sector"], []).append(index)

    packs = {name: _community(members, nodes, sizes) for name, members in groups.items()}
    names = _sector_order(set(packs))
    centres: dict[str, tuple[float, float]] = {}
    total = sum(2 * packs[n][1] + COMMUNITY_GAP for n in names) or 1.0
    start = 0.0
    for name in names:
        r = packs[name][1]
        share = (2 * r + COMMUNITY_GAP) / total * 2 * math.pi
        angle = start + share / 2  # clockwise from the top
        start += share
        dist = ORB + COMMUNITY_GAP + r
        ux, uy = math.sin(angle), -math.cos(angle)
        # out along its own direction until it clears every community already set
        while any(math.hypot(ux * dist - ox, uy * dist - oy) < r + packs[other][1] + COMMUNITY_GAP
                  for other, (ox, oy) in centres.items()):
            dist += 2.0
        centres[name] = (ux * dist, uy * dist)

    positions: dict[int, tuple[float, float]] = {}
    outer = ORB
    for name in names:
        ox, oy = centres[name]
        for member, (x, y) in packs[name][0].items():
            positions[member] = (ox + x, oy + y)
        outer = max(outer, math.hypot(ox, oy) + packs[name][1])
    queue.sort(key=lambda i: nodes[i]["id"])
    ring_r = max(outer + 40.0, len(queue) * (2 * 4.0 + GAP) / (2 * math.pi))
    for k, member in enumerate(queue):
        angle = 2 * math.pi * k / max(1, len(queue))
        positions[member] = (ring_r * math.sin(angle), -ring_r * math.cos(angle))

    placed = []
    for index, node in enumerate(nodes):
        x, y = positions[index]
        copy = dict(node)
        copy["x"] = round(x, 2) + 0.0
        copy["y"] = round(y, 2) + 0.0
        copy["ring"] = RING_OF_TYPE[node["type"]]
        copy["size"] = sizes[index]
        placed.append(copy)
    return placed
