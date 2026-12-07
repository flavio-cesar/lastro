"""The graph page: a layout that means something, data that are checked, a folder that opens from disk."""

from __future__ import annotations

import copy
import json
import math
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from lastro.cli import main
from lastro.graphview import demo_data
from lastro.graphview.export import GraphDataError, detail_js, write_graph
from lastro.graphview.layout import RING_OF_TYPE, layout
from lastro.schema.contracts import validate_graph


@pytest.fixture(scope="module")
def demo():
    return demo_data.demo_notebook()


def everything(demo) -> list[dict]:
    skeleton, details = demo
    return skeleton["nodes"] + details["research"]["members"]["nodes"]


def bare(nodes: list[dict]) -> list[dict]:
    """The nodes as a loader would hand them over: no position yet."""
    return [{k: v for k, v in n.items() if k not in ("x", "y", "ring", "size")} for n in nodes]


# --- layout -----------------------------------------------------------------


def test_layout_gives_the_same_bytes_twice_and_ignores_input_order(demo) -> None:
    nodes = bare(everything(demo))
    first = json.dumps(layout(nodes), sort_keys=True)
    assert first == json.dumps(layout(copy.deepcopy(nodes)), sort_keys=True)
    shuffled = copy.deepcopy(nodes)
    random.Random(3).shuffle(shuffled)
    by_id = {n["id"]: (n["x"], n["y"]) for n in layout(shuffled)}
    assert by_id == {n["id"]: (n["x"], n["y"]) for n in layout(nodes)}


def test_no_two_nodes_overlap(demo) -> None:
    nodes = everything(demo)
    for i, a in enumerate(nodes):
        for b in nodes[i + 1:]:
            gap = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) - a["size"] - b["size"]
            assert gap > 0, f"{a['id']} and {b['id']} overlap by {-gap:.2f}"


def test_rings_follow_the_hierarchy(demo) -> None:
    spans: dict[int, list[float]] = {}
    for n in everything(demo):
        assert n["ring"] == RING_OF_TYPE[n["type"]]
        spans.setdefault(n["ring"], []).append(math.hypot(n["x"], n["y"]))
    rings = sorted(spans)
    assert rings == [0, 1, 2, 3, 5, 6, 7, 8]  # laws, decisions, states, memories, files, agents, research, queue
    for inner, outer in zip(rings, rings[1:]):
        assert max(spans[inner]) < min(spans[outer]), f"ring {inner} reaches into ring {outer}"


def test_heavier_notes_sit_closer_to_the_centre_inside_a_slice(demo) -> None:
    rows: dict[tuple[int, str], list[tuple[int, float]]] = {}
    for n in everything(demo):
        if n["type"] in ("Agent", "Group"):
            continue
        rows.setdefault((n["ring"], n["sector"]), []).append((n["weight"] or 0, math.hypot(n["x"], n["y"])))
    checked = 0
    for (ring, sector), items in rows.items():
        items.sort(key=lambda item: -item[0])
        for (w1, r1), (w2, r2) in zip(items, items[1:]):
            if w1 > w2:
                # same row, or a row nearer the centre (positions are rounded to 0.01)
                assert r1 <= r2 + 0.05, f"ring {ring}, {sector}: weight {w1} sits outside weight {w2}"
                checked += 1
    assert checked > 20


def test_each_subject_keeps_its_own_slice(demo) -> None:
    angles: dict[str, list[float]] = {}
    for n in demo[0]["nodes"]:
        if n["ring"] <= 5 and n["type"] not in ("Agent", "Group"):
            angles.setdefault(n["sector"], []).append(math.atan2(n["x"], -n["y"]) % (2 * math.pi))
    spans = sorted((min(a), max(a), name) for name, a in angles.items())
    assert spans[0][2] == "global"  # global starts at the top
    for (_, end, name), (start, _, other) in zip(spans, spans[1:]):
        assert end < start, f"{name} and {other} share an angle"


def test_layout_refuses_a_node_it_cannot_place() -> None:
    with pytest.raises(ValueError, match="no ring"):
        layout([{"id": "x", "type": "Project", "sector": "a"}])
    with pytest.raises(ValueError, match="sector"):
        layout([{"id": "x", "type": "Rule", "sector": ""}])


# --- data ---------------------------------------------------------------------


def test_demo_and_synthetic_data_follow_the_contract(demo) -> None:
    skeleton, details = demo
    assert validate_graph(skeleton) == []
    kinds = [n["type"] for n in skeleton["nodes"]]
    assert kinds.count("Rule") == 40 and kinds.count("Decision") == 80 and kinds.count("Memory") == 150
    assert kinds.count("State") == 60 and kinds.count("Agent") == 3 and kinds.count("Group") == 1
    assert 350 <= len(skeleton["nodes"]) <= 450
    states = {e["state"] for e in skeleton["edges"]}
    assert {"conflict", "superseded", "suspect", "normal"} <= states
    assert details["queue"]["queue"] and details["research"]["members"]["nodes"]
    giant = demo_data.synthetic()
    assert len(giant["nodes"]) == 10_000 and len(giant["edges"]) == 30_000
    assert validate_graph(giant) == []


def test_an_invalid_skeleton_is_refused_and_nothing_is_written(demo, tmp_path: Path) -> None:
    broken = copy.deepcopy(demo[0])
    broken["edges"].append({"id": "e-x", "source": "r-001", "target": "nowhere", "type": "CITES", "state": "normal"})
    del broken["nodes"][0]["label"]
    with pytest.raises(GraphDataError) as caught:
        write_graph(broken, {}, tmp_path / "out")
    text = str(caught.value)
    assert "label is missing" in text and "'nowhere' is not a node" in text
    assert not (tmp_path / "out").exists()

    path = tmp_path / "broken.json"
    path.write_text(json.dumps(broken), encoding="utf-8")
    assert main(["graph", "--data", str(path), "--out", str(tmp_path / "cli")]) == 1
    assert not (tmp_path / "cli").exists()


def test_group_names_must_be_file_names(demo, tmp_path: Path) -> None:
    skeleton = copy.deepcopy(demo[0])
    skeleton["nodes"][0]["group"] = "../outside"
    with pytest.raises(GraphDataError, match="lowercase slug"):
        write_graph(skeleton, {}, tmp_path / "out")


def test_a_detail_file_must_match_its_group(demo, tmp_path: Path) -> None:
    skeleton, details = demo
    with pytest.raises(GraphDataError, match="no group in the skeleton"):
        write_graph(skeleton, {"nowhere": {"version": 1, "group": "nowhere"}}, tmp_path / "a")
    wrong = {"rules": {"version": 1, "group": "rules", "nodes": {"r-001": {"line": 0, "colour": "red"}}}}
    with pytest.raises(GraphDataError) as caught:
        write_graph(skeleton, wrong, tmp_path / "b")
    assert "line must be a line number" in str(caught.value) and "colour is not a detail field" in str(caught.value)


def test_it_will_not_write_over_a_folder_that_is_not_a_graph_page(demo, tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(GraphDataError, match="not a Lastro graph page"):
        write_graph(demo[0], demo[1], tmp_path)
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"


# --- the exported folder ------------------------------------------------------


def files_of(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_the_folder_opens_from_disk_with_no_network(demo, tmp_path: Path) -> None:
    write_graph(*demo, tmp_path / "page")
    files = files_of(tmp_path / "page")
    expected = {"index.html", "assets/graph.js", "assets/graph.css", "data/skeleton.js", "data/sectors.js"}
    expected |= {f"data/detail-{g}.js" for g in demo[1]}
    assert set(files) == expected
    for name in ("index.html", "assets/graph.js", "assets/graph.css", "data/skeleton.js", "data/sectors.js"):
        text = files[name].decode("utf-8")
        assert "fetch(" not in text, name
        assert "XMLHttpRequest" not in text, name
        assert not re.search(r"^\s*(import|export)\s", text, re.M), f"{name} uses ES modules"
        assert "import(" not in text and 'type="module"' not in text, name
        assert not re.search(r'(src|href)\s*=\s*["\']?(https?:)?//', text, re.I), f"{name} points to the network"
        assert "http://" not in text and "https://" not in text, name
    html = files["index.html"].decode("utf-8")
    scripts = re.findall(r'<script src="([^"]+)"', html)
    assert scripts == ["data/skeleton.js", "data/sectors.js", "assets/graph.js"]
    assert '<link rel="stylesheet" href="assets/graph.css">' in html
    assert files["data/skeleton.js"].decode("utf-8").startswith("window.LASTRO_GRAPH = {")
    script = files["assets/graph.js"].decode("utf-8")
    assert 'getContext("2d")' in script and "createElementNS" not in script  # nodes are drawn on a canvas, never as SVG
    assert 'src = "data/detail-" + group + ".js"' in script  # a group's detail comes in by a script tag


def test_two_exports_of_the_same_input_are_identical(demo, tmp_path: Path) -> None:
    write_graph(*demo, tmp_path / "one")
    write_graph(*demo_data.demo_notebook(), tmp_path / "two")
    assert files_of(tmp_path / "one") == files_of(tmp_path / "two")
    # writing again into an earlier page replaces it and leaves no stale detail behind
    (tmp_path / "one" / "data" / "detail-gone.js").write_text("x", encoding="utf-8")
    write_graph(*demo, tmp_path / "one")
    assert files_of(tmp_path / "one") == files_of(tmp_path / "two")


def test_a_detail_file_assigns_into_window_lastro_details(demo, tmp_path: Path) -> None:
    write_graph(*demo, tmp_path / "page")
    text = (tmp_path / "page" / "data" / "detail-queue.js").read_text(encoding="utf-8")
    prefix = '(window.LASTRO_DETAILS = window.LASTRO_DETAILS || {})["queue"] = '
    assert text.startswith(prefix) and text.endswith(";\n")
    assert json.loads(text[len(prefix):-2]) == demo[1]["queue"]
    assert detail_js("rules", {"a": 1}) == prefix.replace("queue", "rules") + '{"a":1};\n'


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_scripts_parse_and_the_detail_lands_where_the_page_reads_it(demo, tmp_path: Path) -> None:
    write_graph(*demo, tmp_path / "page")
    page = tmp_path / "page"
    assert subprocess.run(["node", "--check", str(page / "assets" / "graph.js")], capture_output=True).returncode == 0
    probe = (
        "const fs=require('fs');const window={};"
        f"eval(fs.readFileSync({json.dumps(str(page / 'data' / 'detail-rules.js'))},'utf8'));"
        f"eval(fs.readFileSync({json.dumps(str(page / 'data' / 'skeleton.js'))},'utf8'));"
        "console.log(JSON.stringify([Object.keys(window.LASTRO_DETAILS), window.LASTRO_GRAPH.nodes.length]));"
    )
    out = subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [["rules"], len(demo[0]["nodes"])]


def test_cli_writes_the_demo_in_either_language(tmp_path: Path, capsys) -> None:
    assert main(["graph", "--demo", "notebook", "--out", str(tmp_path / "en")]) == 0
    assert "graph page written" in capsys.readouterr().out
    assert main(["graph", "--demo", "notebook", "--lang", "pt", "--out", str(tmp_path / "pt")]) == 0
    assert '<html lang="pt-BR">' in (tmp_path / "pt" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in (tmp_path / "en" / "index.html").read_text(encoding="utf-8")


# --- the calm page (owner's review, 07/12) ---------------------------------------


def test_queue_items_sit_outside_everything_the_map_shows(demo) -> None:
    nodes = everything(demo)
    queue = [math.hypot(n["x"], n["y"]) for n in nodes if n["type"] == "Resolution"]
    rest = [math.hypot(n["x"], n["y"]) + n["size"] for n in nodes if n["type"] != "Resolution"]
    assert queue and min(queue) > max(rest)  # off the frame: the page marks them on their notes instead


def test_slices_get_names_a_person_reads(demo, tmp_path: Path) -> None:
    from lastro.graphview.export import readable, sector_names

    assert readable("global", "pt") == "Regras globais" and readable("memory-feedback", "en") == "Memory: how to work"
    assert readable("00-index", "pt") == "Índice" and readable("mobile-app", "pt") == "Mobile app"
    names = sector_names(*demo, "pt", {"billing": "Cobrança"})
    assert names["billing"] == "Cobrança" and names["global"] == "Regras globais"
    assert set(names) == {n["sector"] for n in everything(demo)}
    given = tmp_path / "names.json"
    given.write_text(json.dumps({"billing": "Cobrança"}), encoding="utf-8")
    assert main(["graph", "--demo", "notebook", "--lang", "pt", "--sector-names", str(given), "--out", str(tmp_path / "page")]) == 0
    text = (tmp_path / "page" / "data" / "sectors.js").read_text(encoding="utf-8")
    assert text.startswith("window.LASTRO_SECTORS = {") and '"billing":"Cobrança"' in text


def test_bad_slice_names_are_refused(tmp_path: Path) -> None:
    given = tmp_path / "names.json"
    given.write_text(json.dumps({"billing": 3}), encoding="utf-8")
    assert main(["graph", "--demo", "notebook", "--sector-names", str(given), "--out", str(tmp_path / "page")]) == 1
    assert not (tmp_path / "page").exists()


def test_the_page_opens_calm_and_keeps_its_motion(demo, tmp_path: Path) -> None:
    write_graph(*demo, tmp_path / "page")
    script = (tmp_path / "page" / "assets" / "graph.js").read_text(encoding="utf-8")
    style = (tmp_path / "page" / "assets" / "graph.css").read_text(encoding="utf-8")
    # no line and no file until a question or a click asks for them
    assert "allLinks: false, context: false" in script
    assert "if (isQueue(i)) return false;" in script and 'type: "PAIR"' in script
    # the alert colour is a ring on the note, by the queue's priority
    assert "NPR[i] !== rank" in script and "PRIO_RANK" in script
    # motion is always on: the owner asked for it explicitly
    assert "prefers-reduced-motion" not in script and "prefers-reduced-motion" not in style


def test_the_page_has_focus_on_hover_a_tree_a_key_and_a_flat_fallback(demo, tmp_path: Path) -> None:
    write_graph(*demo, tmp_path / "page")
    html = (tmp_path / "page" / "index.html").read_text(encoding="utf-8")
    script = (tmp_path / "page" / "assets" / "graph.js").read_text(encoding="utf-8")
    assert 'id="tree"' in html and 'id="tree-q"' in html and 'id="key"' in html and 'id="overlay"' in html
    # pointing at a note lights it and its neighbours, after a short intent, and dims the rest
    assert "function setHover(i)" in script and "hoverIntent(hit)" in script and "focusIndex()" in script
    # files are named as a person reads them: no root folder, hash or extension
    assert "function humanLabel(n)" in script
    # depth is drawn with two sprites and falls back to the flat map on a slow device or a giant map
    assert "makeSprites" in script and 'setAttribute("data-quality", "flat")' in script and "rich = N <= 4000" in script
