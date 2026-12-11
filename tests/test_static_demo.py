"""The static demo of the app (src/lastro/app/static_export.py, tools/build_static_demo.py): the invented notebook
with no server, for GitHub Pages. The export answers every route of api.js, keeps no path of this computer and
makes every link relative; in a real headless Chrome (needs Node and Chrome, skipped without) the three screens
work from a plain static server under a sub-path, as on https://<owner>.github.io/<repo>/.
"""

from __future__ import annotations

import functools
import json
import re
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from lastro.app.static_export import SHOWN_AS, export_static, leaks, relative_paths

TOOLS = Path(__file__).resolve().parents[1] / "tools"
ABSOLUTE = re.compile(r"""["'`(=]/(assets|brand|graph|logos)/""")


def test_links_become_relative_to_the_page_and_imports_to_the_module():
    js = 'const A = "/brand/icons.svg"; link.href = `/graph/graph.css`; import("/graph/main.js"); fetch("/api/state")'
    out = relative_paths(js, "assets/screens/mapa.js")
    assert '"./brand/icons.svg"' in out and "`./graph/graph.css`" in out
    assert 'import("../../graph/main.js")' in out, "an import() resolves from the module, not from the page"
    assert '"/api/state"' in out, "the API is not a file of the site: static-api.js answers it"
    assert relative_paths('import("/assets/x.js")', "assets/main.js") == 'import("./x.js")'
    assert relative_paths('<link href="/brand/tokens.css">', "index.html") == '<link href="./brand/tokens.css">'


def test_the_leak_check_finds_the_home_folder(tmp_path):
    work = tmp_path / "lastro-app-demo-abc"
    assert leaks(json.dumps({"origin": str(Path.home() / "x.md")}), work)
    assert leaks(json.dumps({"origin": str(work / "round" / "x.md")}), work)
    assert not leaks(json.dumps({"origin": SHOWN_AS + "/work/x.md"}), work)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("pages")
    report = export_static(root / "lastro")  # served under /lastro/, like GitHub Pages
    yield root, report


def test_the_export_answers_every_route_and_keeps_no_local_path(site):
    root, report = site
    out = root / "lastro"
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '<meta name="lastro-static" content="static-data/">' in html
    assert 'href="./assets/app.css"' in html and 'src="./assets/main.js"' in html
    for path in out.rglob("*"):
        if path.suffix in (".html", ".js", ".css"):
            assert not ABSOLUTE.search(path.read_text(encoding="utf-8")), f"an absolute link is left in {path.name}"
    data = out / "static-data"
    for name in ("state", "queue", "tree", "graph", "files", "index"):
        assert (data / f"{name}.json").is_file(), name
    state = json.loads((data / "state.json").read_text(encoding="utf-8"))
    queue = json.loads((data / "queue.json").read_text(encoding="utf-8"))
    tree = json.loads((data / "tree.json").read_text(encoding="utf-8"))
    files = json.loads((data / "files.json").read_text(encoding="utf-8"))
    index = json.loads((data / "index.json").read_text(encoding="utf-8"))
    assert state["demo"] and not state["read_only"] and state["counts"]["waiting"] == len(queue["items"]) > 5
    assert {f"{r['root']}/{rel}" for r in tree["roots"] for rel in r["files"]} == set(files)
    assert set(index["maps"]) == set(state["notebooks"])
    for nb, name in index["maps"].items():
        found = json.loads((data / name).read_text(encoding="utf-8"))
        skeleton = found["data"]["data"]
        assert found["data"]["notebook"] == nb and skeleton["nodes"]
        assert {n["id"] for n in skeleton["nodes"]} <= set(found["nodes"]), "every node of the map has its detail"
        assert found["details"], "the groups the map asks for"
    text = "".join(p.read_text(encoding="utf-8") for p in data.glob("*.json"))
    origins = re.findall(r'"origin":\s*"([^"]*)"', text)
    assert origins and all(o.startswith(SHOWN_AS + "/") for o in origins), origins[:3]
    assert "lastro-app-demo-" not in text and str(Path.home()) not in text and Path.home().as_posix() not in text
    assert (out / "logos" / "index.html").is_file() and (out / "graph" / "main.js").is_file()
    assert (out / "brand" / "fonts" / "fonts.css").is_file() and (out / ".nojekyll").is_file()
    assert report["bytes"] < 5_000_000


def _chrome() -> str | None:
    import sys

    sys.path.insert(0, str(TOOLS))
    try:
        from measure_graph import find_chrome
    finally:
        sys.path.pop(0)
    try:
        return find_chrome()
    except SystemExit:
        return None


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - the base class names it so
        pass


@pytest.mark.slow
def test_the_static_demo_in_chrome(site):
    node, browser = shutil.which("node"), _chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    root, _ = site
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/lastro/"
        done = subprocess.run([node, str(TOOLS / "static_demo_check.mjs"), browser, url],
                              capture_output=True, text=True, encoding="utf-8", timeout=180)
        report = json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        server.shutdown()
        server.server_close()
    assert "error" not in report, report
    assert report["loaded"] and report["cards"] > 5
    assert report["notice"]["shown"] and "changes stay in this tab" in report["notice"]["text"]
    assert report["notice"]["tag"] == "SPAN" and not report["notice"]["button"] and report["notice"]["cursor"] != "pointer"
    assert not report["urlHasToken"]
    assert report["gone"] and report["back"], "deciding takes the card away, undo brings it back"
    assert int(report["badgeAfterDecide"]) == int(report["badgeAfterUndo"]) - 1
    assert report["keptInTab"], "a decision past its undo window leaves this tab's queue"
    assert report["reader"], "the Reader opens a note"
    assert report["saved"] == {"changed": True, "kept": True, "newSha": True, "stale": True, "rule": True}
    assert report["map"] and report["dots"] > 5, "the Map draws its nodes"
    assert report["reloaded"], "a reload starts again from the exported answers"
    assert report["apiCalls"] == [] and report["foreign"] == [], (report["apiCalls"], report["foreign"])
    assert not report["failed"], report["failed"]
    assert not report["errors"], report["errors"]
