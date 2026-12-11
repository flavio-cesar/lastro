"""The app as a static site: the invented notebook's answers saved as JSON, beside a copy of the app's files.

    export_static(out, lang="en") -> dict    the folder `out`, ready for any static host (GitHub Pages)

It runs `lastro app --demo` without a server: the same `Context` (start.demo_context) and the same
`Api` the server calls, asked every question the front can ask, the answers written under
static-data/. The front sees `<meta name="lastro-static">` in index.html and reads those files
instead of /api/ (assets/static-api.js); a decision, a saved note or a new rule then lives only in
the open tab. tools/build_static_demo.py calls this; docs/static-demo.md says how.

Paths: every absolute /assets/, /brand/, /graph/ and /logos/ of the copied files becomes relative, so
the site opens from any folder (https://<owner>.github.io/<repo>/ too). No path of this computer
reaches the JSON: the temporary copy of the notebook is written examples/notebook-demo/, and the
export refuses to finish if the home folder, the user name or the temporary folder is still in it.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from lastro.app.api import Api, ApiError
from lastro.app.files import DEMO_SHOWN_AS

ASSETS = Path(__file__).resolve().parent / "assets"
BRAND = Path(__file__).resolve().parent.parent / "brand"
GRAPH = Path(__file__).resolve().parent.parent / "graphview" / "assets"
SHOWN_AS = DEMO_SHOWN_AS  # where the invented notebook lives in the repository
DATA = "static-data"
COPIED = {".html", ".js", ".css", ".svg", ".woff2", ".png", ".json", ".txt"}
REWRITTEN = {".html", ".js", ".css"}
ROOTS = ("assets", "brand", "graph", "logos")
# an ES module's import() resolves from the module, everything else (href, src, fetch) from the page
_IMPORT = re.compile(r"""(\bimport\(\s*)(["'])/(%s)/""" % "|".join(ROOTS))
_ABSOLUTE = re.compile(r"""(["'`(=])/(%s)/""" % "|".join(ROOTS))
STATIC_META = '<meta name="lastro-static" content="static-data/">'
# the server's own policy (server.APP_CSP) as a meta tag: frame-ancestors only works as a header
STATIC_CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'self\'; script-src \'self\'; '
              "style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-src 'self'; "
              "base-uri 'none'; form-action 'none'; object-src 'none'\">")


class ExportLeak(RuntimeError):
    """A path of this computer is still in the exported data."""


def relative_paths(text: str, served_at: str) -> str:
    """`served_at` is the file's place in the site ("assets/screens/mapa.js"): its absolute links made relative."""
    folder = posixpath.dirname(served_at)

    def from_module(m: re.Match[str]) -> str:
        rel = posixpath.relpath(m.group(3), folder or ".")
        return f"{m.group(1)}{m.group(2)}{'' if rel.startswith('.') else './'}{rel}/"

    text = _IMPORT.sub(from_module, text)
    return _ABSOLUTE.sub(lambda m: f"{m.group(1)}./{m.group(2)}/", text)


def _copy_tree(src: Path, dest: Path, served_at: str) -> int:
    count = 0
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.suffix.casefold() not in COPIED or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(src).as_posix()
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.casefold() in REWRITTEN:
            text = path.read_text(encoding="utf-8")
            target.write_text(relative_paths(text, f"{served_at}/{rel}"), encoding="utf-8", newline="\n")
        else:
            shutil.copyfile(path, target)
        count += 1
    return count


def static_index(html: str) -> str:
    """The app's index.html for a static host: the marker the front looks for, the CSP, relative links."""
    head = f"{STATIC_META}\n{STATIC_CSP}\n"
    html = html.replace('<meta name="referrer" content="no-referrer">', '<meta name="referrer" content="no-referrer">\n' + head, 1)
    if STATIC_META not in html:
        raise RuntimeError("index.html has no referrer meta to put the static marker after")
    return relative_paths(html, "index.html")


# --- the answers ------------------------------------------------------------------------------


def _ask(call: Any, *args: Any) -> Any:
    try:
        return call(*args)
    except ApiError:
        return None


def _paths_of(roots: list[dict[str, Any]]) -> list[str]:
    """Every note of the tree (files.tree: each root's relpaths) as the front names it: <root>/<relpath>."""
    return [f"{root['root']}/{rel}" for root in roots for rel in root.get("files") or []]


def collect(api: Api) -> dict[str, Any]:
    """Every answer the front can ask for, by route (api.js): {name: JSON}."""
    out: dict[str, Any] = {"state": api.state(), "queue": api.queue(), "tree": api.tree(), "graph": api.graph()}
    files = {}
    for path in _paths_of(out["tree"]["roots"]):
        note = _ask(api.read_file, path)
        if note is not None:
            files[path] = note
    out["files"] = files
    maps = {}
    for nb in out["graph"]["notebooks"]:
        data = api.graph_data(nb)
        loaded = api.graphs.load(nb)
        groups = {g: api.graph_detail(nb, g) for g in sorted(loaded["details"])}
        nodes = {}
        for node_id in sorted(loaded["index"]["skeleton"]):
            found = _ask(api.node, nb, node_id)
            if found is not None:
                nodes[node_id] = found
        maps[nb] = {"data": data, "details": groups, "nodes": nodes}
    out["maps"] = maps
    return out


def _scrub(value: Any, swaps: list[tuple[str, str]]) -> Any:
    if isinstance(value, str):
        for old, new in swaps:
            if old in value:
                value = value.replace(old, new)
                if new == SHOWN_AS:
                    value = value.replace("\\", "/")
        return value
    if isinstance(value, list):
        return [_scrub(v, swaps) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v, swaps) for k, v in value.items()}
    return value


def scrub(data: Any, notebook: Path, workdir: Path) -> Any:
    """The temporary copy of the notebook written as the repository's examples/notebook-demo/."""
    from lastro.app.files import shown_origin

    swaps: list[tuple[str, str]] = []
    for base in {notebook, notebook.resolve()}:
        for form in (shown_origin(base), str(base), base.as_posix()):
            swaps.append((form, SHOWN_AS))
            swaps.append((form.replace("\\", "/"), SHOWN_AS))
    for base in {workdir, workdir.resolve()}:
        for form in (shown_origin(base), str(base), base.as_posix()):
            swaps.append((form, "demo"))
            swaps.append((form.replace("\\", "/"), "demo"))
    swaps = sorted(set(swaps), key=lambda s: -len(s[0]))  # the longest first: the notebook before its folder
    return _scrub(data, swaps)


def leaks(text: str, workdir: Path) -> list[str]:
    """Pieces of this computer's paths still in `text`: home folder, user name, temporary folder."""
    found = []
    home = Path.home()
    words = {str(home), home.as_posix(), str(workdir), workdir.as_posix(), workdir.name, tempfile.gettempdir(),
             Path(tempfile.gettempdir()).as_posix()}
    user = os.environ.get("USERNAME") or os.environ.get("USER") or home.name
    if user and len(user) > 2:  # as a folder of a path: the word alone ("runner") may be in a note
        words |= {f"/{user}/", f"\\{user}\\", f"/{user}\"", f"\\{user}\""}
    for word in words:
        if word and (word in text or word.replace("\\", "\\\\") in text):
            found.append(word)
    return sorted(found)


# --- the command ------------------------------------------------------------------------------


def export_static(out: Path, lang: str = "en") -> dict[str, Any]:
    """Write the static demo into `out` (emptied first) and say what is in it."""
    from lastro import example
    from lastro.app import start
    from lastro.app.graphs import list_logos, logo_folder

    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    ctx = start.demo_context(lang)
    try:
        api = Api(ctx)
        answers = collect(api)
        logos = {"logos": list_logos(logo_folder(ctx.where))}
        notebook = ctx.workdir / "round" / example.NAME
        answers = scrub(answers, notebook, ctx.workdir)
        data = out / DATA
        data.mkdir()
        written: dict[str, str] = {}
        maps = answers.pop("maps")
        index = {"maps": {}}
        for k, (nb, found) in enumerate(maps.items()):
            name = f"map-{k}.json"
            index["maps"][nb] = name
            written[name] = json.dumps(found, ensure_ascii=False, separators=(",", ":"))
        for name, value in answers.items():
            written[f"{name}.json"] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        written["index.json"] = json.dumps(index, ensure_ascii=False)
        problems = sorted({w for text in written.values() for w in leaks(text, ctx.workdir)})
        if problems:
            raise ExportLeak("a path of this computer is still in the static data: " + ", ".join(problems))
        for name, text in written.items():
            (data / name).write_text(text, encoding="utf-8", newline="\n")
        if logos["logos"]:
            raise ExportLeak("the invented notebook has no logos folder: refusing to copy one")
        (out / "logos").mkdir()
        (out / "logos" / "index.html").write_text(json.dumps(logos), encoding="utf-8")  # GET logos/ answers it
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    files = _copy_tree(ASSETS, out / "assets", "assets") + _copy_tree(BRAND, out / "brand", "brand")
    files += _copy_tree(GRAPH, out / "graph", "graph")
    (out / "assets" / "index.html").unlink(missing_ok=True)  # the page is the root one
    (out / "index.html").write_text(static_index((ASSETS / "index.html").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / ".nojekyll").write_text("", encoding="utf-8")  # GitHub Pages serves every file as it is
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    return {"out": str(out), "bytes": size, "files": sum(1 for p in out.rglob("*") if p.is_file()),
            "notes": len(answers["files"]), "cards": len(answers["queue"]["items"]), "maps": list(index["maps"])}
