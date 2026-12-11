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


def communities(demo) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for n in everything(demo):
        if n["type"] != "Resolution":
            groups.setdefault(n["sector"], []).append(n)
    return groups


def test_kinds_keep_their_ring_and_the_orb_stays_free(demo) -> None:
    from lastro.graphview.layout import ORB

    for n in everything(demo):
        assert n["ring"] == RING_OF_TYPE[n["type"]]
        if n["type"] != "Resolution":
            assert math.hypot(n["x"], n["y"]) - n["size"] >= ORB, f"{n['id']} sits on the notebook's orb"


def test_the_heaviest_note_of_a_subject_is_its_core(demo) -> None:
    checked = 0
    for name, members in communities(demo).items():
        notes = [n for n in members if n["type"] in ("Rule", "Decision", "State", "Memory", "Reference")]
        if len(notes) < 4:
            continue
        cx = sum(n["x"] for n in members) / len(members)
        cy = sum(n["y"] for n in members) / len(members)
        heaviest = max(notes, key=lambda n: (n["weight"] or 0, n["id"] < "~"))
        lightest = min(notes, key=lambda n: (n["weight"] or 0))
        if (heaviest["weight"] or 0) > (lightest["weight"] or 0):
            assert math.hypot(heaviest["x"] - cx, heaviest["y"] - cy) < math.hypot(lightest["x"] - cx, lightest["y"] - cy), name
            checked += 1
    assert checked >= 4


def test_each_subject_is_one_community_that_does_not_mix_with_another(demo) -> None:
    hulls = {}
    for name, members in communities(demo).items():
        cx = sum(n["x"] for n in members) / len(members)
        cy = sum(n["y"] for n in members) / len(members)
        hulls[name] = (cx, cy, max(math.hypot(n["x"] - cx, n["y"] - cy) + n["size"] for n in members))
    for name, members in communities(demo).items():
        for n in members:
            own = math.hypot(n["x"] - hulls[name][0], n["y"] - hulls[name][1])
            for other, (ox, oy, _) in hulls.items():
                if other != name:
                    assert own <= math.hypot(n["x"] - ox, n["y"] - oy) + 1e-6, f"{n['id']} sits closer to {other} than to {name}"


def test_the_layout_is_not_a_grid(demo) -> None:
    # a grid shows as many notes sharing the same x (or y) to the hundredth; an organic packing does not
    nodes = [n for n in everything(demo) if n["type"] != "Resolution"]
    xs = {}
    for n in nodes:
        xs[n["x"]] = xs.get(n["x"], 0) + 1
    assert max(xs.values()) <= 3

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
    # One fetch is allowed, in graph.js: the app's own logos (render/logos.js). It needs an option the
    # static page never passes, and it never runs from file://.
    guarded = 'if (base && window.fetch && location.protocol !== "file:") {\n    fetch(base, { credentials: "same-origin" })'
    static_mount = "data: window.LASTRO_GRAPH, sectors: window.LASTRO_SECTORS || {}, theme: saved, hash: true\n  });"
    for name in ("index.html", "assets/graph.js", "assets/graph.css", "data/skeleton.js", "data/sectors.js"):
        text = files[name].decode("utf-8")
        if name == "assets/graph.js":
            assert text.count("fetch(") == 1 and text.count(guarded) == 1, "graph.js asks the network outside the logos guard"
            assert text.count("mountGraph(host, {") == 1 and static_mount in text, "the static page passes more options"
            text = text.replace(guarded, "")
            # the SVG namespace of the agents' logos is a name, never fetched (they become data: URLs)
            assert text.count('xmlns="http://www.w3.org/2000/svg"') == 1
            text = text.replace('xmlns="http://www.w3.org/2000/svg"', "")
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
    script = (tmp_path / "page" / "assets" / "graph.js").read_text(encoding="utf-8")
    for part in ('tree" id="', 'tree-q" type="search"', 'class="key"', 'class="overlay"', 'class="labels"'):
        assert part in script, part  # the block's markup lives in dom.js, written by mountGraph
    # pointing at a note lights it and its neighbours, after a short intent, and dims the rest
    assert "function setHover(i)" in script and "hoverIntent(hit)" in script and "focusIndex()" in script
    # files are named as a person reads them: no root folder, hash or extension
    assert "function humanLabel(n)" in script
    # depth is drawn with two sprites and falls back to the flat map on a slow device or a giant map
    assert "makeSprites" in script and 'setAttribute("data-quality", "flat")' in script and "rich = N <= 4000" in script


def test_the_page_never_scrolls_only_its_panels_do(demo, tmp_path: Path) -> None:
    # the measured check runs in a browser (tools/measure_graph.py overflow); this keeps the rules in place
    write_graph(*demo, tmp_path / "page")
    style = (tmp_path / "page" / "assets" / "graph.css").read_text(encoding="utf-8")
    html = (tmp_path / "page" / "index.html").read_text(encoding="utf-8")
    assert "html:has(#lastro-graph), html:has(#lastro-graph) body { margin: 0; height: 100%; overflow: hidden;" in style
    block = re.search(r"^\.lt-graph \{([^}]*)\}", style, re.M).group(1)
    assert "position: relative" in block and "overflow: hidden" in block and "height: 100%" in block
    assert "100dvh" in re.search(r"^\.host \{([^}]*)\}", style, re.M).group(1)
    for panel in (r"^\.side \{([^}]*)\}", r"^\.panel \{([^}]*)\}"):
        assert "overflow: auto" in re.search(panel, style, re.M).group(1)
    assert "100vw" not in style  # a width tied to the window is how a page grows a sideways scroll
    assert 'id="lastro-graph"' in html  # the static page is one host the graph mounts into
    assert "data-lastro-graph" in (tmp_path / "page" / "assets" / "graph.js").read_text(encoding="utf-8")
