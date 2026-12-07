"""`lastro graph`: write the graph page as a small folder that opens from disk.

    index.html           with the brand icons it uses inline (a file:// page cannot read the sprite)
    assets/graph.js      the page: Canvas 2D, no library, no network; the ES modules of
                         assets/ joined into one classic script (bundle.py), so it
                         opens from file:// where modules do not load
    assets/graph.css     the brand tokens, the brand fonts as data URIs (file:// blocks
                         font files) and the graph's own styles, in that order
    data/skeleton.js     window.LASTRO_GRAPH = {...graph-data contract v1...};
    data/detail-<group>.js
                         (window.LASTRO_DETAILS = window.LASTRO_DETAILS || {})["<group>"] = {...};

The skeleton is checked with `lastro.schema.contracts.validate_graph` before
anything is written. Group names become file names, so they must be lowercase
slugs (`GROUP_RE`).

The detail of one group (the input is `<group>.json` in the --details folder):

    {
      "version": 1,
      "group": "<group>",
      "nodes": {                         what the side panel shows for a node
        "<node id>": {
          "statement": "the whole sentence the label shortens",
          "quote": "the exact words of the source",
          "source": "notes/billing.md", "line": 12,
          "date": "2026-11-30", "decided_by": "owner",
          "weight_why": "law · always read · cited in 4 places",
          "timeline": [{"date": "2026-10-02", "event": "written", "by": "owner"}]
        }
      },
      "queue": [                         open questions, read only on the page
        {"id": "<Resolution node id>", "priority": "blocking|important|can_wait",
         "kind": "conflict", "proposal": "what Lastro proposes",
         "about": ["<node id>", "<node id>"],
         "command": "lastro decide <id> --approve", "say": "a sentence for the agent"}
      ],
      "members": {"nodes": [...], "edges": [...]}
                                         only for a group shown closed: a node of
                                         type Group stands for it in the skeleton,
                                         and its notes (graph-data nodes and edges,
                                         already laid out) come in on a click
    }

Every key is optional except `version` and `group`. Two exports of the same
input give the same bytes: nothing here reads the clock.

Slice names. A node's `sector` is a key ("memory-feedback", "00-index"); the
page shows a name a person reads, from `data/sectors.js`:

    window.LASTRO_SECTORS = {"<sector>": "<name>", ...};

Names come from `--sector-names` (a JSON object, for a notebook's own folders),
then from the names below for the usual keys, then from the key made readable.
The file sits beside the contract and changes nothing in it.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

from lastro.graphview.bundle import bundle
from lastro.schema.contracts import DATE_RE, GRAPH_DATA_VERSION, PRIORITIES, validate_graph

ASSETS = Path(__file__).resolve().parent / "assets"
BRAND = Path(__file__).resolve().parents[1] / "brand"
PAGE_FONTS = ("atkinson-hyperlegible-next.woff2", "literata.woff2", "atkinson-hyperlegible-mono.woff2")
ICON_LICENCE = ("<!-- Icons: lastro/brand/icons.svg. Lucide icons, ISC License, Copyright (c) 2026 Lucide Icons and"
                " Contributors; i-lastro, i-conflict, i-option-a and i-option-b are drawn for Lastro. -->")
GROUP_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
DETAIL_KEYS = {"version", "group", "nodes", "queue", "members"}
NODE_DETAIL_TEXT = ("statement", "quote", "source", "date", "decided_by", "weight_why")
QUEUE_TEXT = ("id", "priority", "kind", "proposal", "command", "say")
LANGS = ("en", "pt")
MARKER = '<meta name="generator" content="lastro graph">'


SECTOR_NAMES = {
    "pt": {
        "global": "Regras globais", "other": "Outros assuntos", "skills": "Skills", "agents": "Agentes", "research": "Pesquisas",
        "memory-feedback": "Memória: como trabalhar", "memory-project": "Memória: projetos", "memory-reference": "Memória: referências",
        "memory-user": "Memória: sobre você", "memory-index": "Índice da memória", "memory-claude": "Memória do Claude",
        "memory-codex": "Memória do Codex", "memory-agy": "Memória do Antigravity", "index": "Índice",
    },
    "en": {
        "global": "Global rules", "other": "Other subjects", "skills": "Skills", "agents": "Agents", "research": "Research",
        "memory-feedback": "Memory: how to work", "memory-project": "Memory: projects", "memory-reference": "Memory: references",
        "memory-user": "Memory: about you", "memory-index": "Memory index", "memory-claude": "Claude's memory",
        "memory-codex": "Codex's memory", "memory-agy": "Antigravity's memory", "index": "Index",
    },
}
MAX_SECTOR_NAME = 40


def readable(sector: str, lang: str) -> str:
    """A key made readable: no leading numbers, words split, first letter up."""
    names = SECTOR_NAMES[lang]
    if sector in names:
        return names[sector]
    core = re.sub(r"^[\d_.-]+", "", sector) or sector
    if core in names:
        return names[core]
    words = re.sub(r"[-_]+", " ", core).strip()
    return (words[:1].upper() + words[1:])[:MAX_SECTOR_NAME] or sector


def sector_names(skeleton: dict[str, Any], details: dict[str, Any], lang: str, given: dict[str, str] | None = None) -> dict[str, str]:
    """The name of every slice on the page, in sector order."""
    sectors = {node["sector"] for node in skeleton["nodes"]}
    for detail in details.values():
        for node in (detail.get("members") or {}).get("nodes") or []:
            sectors.add(node["sector"])
    given = given or {}
    return {s: given.get(s) or readable(s, lang) for s in sorted(sectors)}


def check_sector_names(names: Any) -> dict[str, str]:
    problems = []
    if not isinstance(names, dict):
        problems.append("it must be a JSON object: {\"<sector>\": \"<name>\"}")
    else:
        for key, value in names.items():
            if not isinstance(value, str) or not value.strip() or len(value) > MAX_SECTOR_NAME:
                problems.append(f"{key!r}: the name must be text of 1 to {MAX_SECTOR_NAME} characters")
    if problems:
        raise GraphDataError("the slice names are not valid:", problems)
    return names


class GraphDataError(ValueError):
    """The data cannot become a graph page. `problems` lists every reason."""

    def __init__(self, what: str, problems: list[str]):
        self.problems = problems
        shown = problems[:20] + ([f"... and {len(problems) - 20} more"] if len(problems) > 20 else [])
        super().__init__(what + "\n" + "\n".join(f"  - {p}" for p in shown))


def check_skeleton(skeleton: Any) -> None:
    problems = validate_graph(skeleton)
    if not problems:
        for index, node in enumerate(skeleton["nodes"]):
            if not GROUP_RE.match(node["group"]):
                problems.append(f"node {index}: group {node['group']!r} must be a lowercase slug (it becomes a file name)")
    if problems:
        raise GraphDataError("the graph skeleton is not valid (graph-data contract v1):", problems)


def _check_node_detail(node_id: str, detail: Any, problems: list[str]) -> None:
    where = f"nodes[{node_id!r}]"
    if not isinstance(detail, dict):
        problems.append(f"{where} must be an object")
        return
    for key, value in detail.items():
        if key in NODE_DETAIL_TEXT:
            if value is not None and not isinstance(value, str):
                problems.append(f"{where}.{key} must be text")
        elif key == "line":
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                problems.append(f"{where}.line must be a line number")
        elif key == "timeline":
            if not isinstance(value, list):
                problems.append(f"{where}.timeline must be a list")
                continue
            for step in value:
                if not isinstance(step, dict) or not isinstance(step.get("event"), str):
                    problems.append(f"{where}.timeline: every step needs an event")
                elif set(step) - {"date", "event", "by"}:
                    problems.append(f"{where}.timeline: a step has only date, event and by")
        else:
            problems.append(f"{where}.{key} is not a detail field")
    if isinstance(detail.get("date"), str) and not DATE_RE.match(detail["date"]):
        problems.append(f"{where}.date must be YYYY-MM-DD")


def check_detail(group: str, detail: Any, skeleton: dict[str, Any]) -> None:
    """Refuse a detail file the page could not read."""
    problems: list[str] = []
    if not isinstance(detail, dict):
        raise GraphDataError(f"the detail of group {group!r} is not valid:", ["it is not an object"])
    if detail.get("version") != GRAPH_DATA_VERSION:
        problems.append(f"version must be {GRAPH_DATA_VERSION}")
    if detail.get("group") != group:
        problems.append(f"group must be {group!r}, the name of its file")
    for key in set(detail) - DETAIL_KEYS:
        problems.append(f"{key} is not a key of a detail file")
    nodes = detail.get("nodes", {})
    if not isinstance(nodes, dict):
        problems.append("nodes must be an object keyed by node id")
    else:
        for node_id, value in nodes.items():
            _check_node_detail(node_id, value, problems)
    queue = detail.get("queue", [])
    if not isinstance(queue, list):
        problems.append("queue must be a list")
    else:
        for index, item in enumerate(queue):
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                problems.append(f"queue[{index}] needs an id")
                continue
            for key, value in item.items():
                if key == "about":
                    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                        problems.append(f"queue[{index}].about must be a list of node ids")
                elif key in QUEUE_TEXT:
                    if not isinstance(value, str):
                        problems.append(f"queue[{index}].{key} must be text")
                else:
                    problems.append(f"queue[{index}].{key} is not a queue field")
            if "priority" in item and item["priority"] not in PRIORITIES:
                problems.append(f"queue[{index}].priority must be one of {', '.join(PRIORITIES)}")
    members = detail.get("members")
    if members is not None:
        if not isinstance(members, dict) or set(members) != {"nodes", "edges"}:
            problems.append("members must be an object with nodes and edges")
        else:
            together = {
                "version": GRAPH_DATA_VERSION,
                "notebook": skeleton["notebook"],
                "generated_at": skeleton["generated_at"],
                "nodes": list(skeleton["nodes"]) + list(members["nodes"] or []),
                "edges": list(members["edges"] or []),
            }
            problems += [f"members: {p}" for p in validate_graph(together)]
            for node in members["nodes"] or []:
                if isinstance(node, dict) and node.get("group") != group:
                    problems.append(f"members: node {node.get('id')!r} belongs to group {node.get('group')!r}")
    if problems:
        raise GraphDataError(f"the detail of group {group!r} is not valid:", problems)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GraphDataError(f"{path.name} is not JSON:", [str(exc)]) from None


def load_details(folder: Path) -> dict[str, Any]:
    """Every `<group>.json` of a folder, by group name."""
    if not folder.is_dir():
        raise FileNotFoundError(f"no details folder at {folder}")
    return {path.stem: load_json(path) for path in sorted(folder.glob("*.json"))}


def _js_data(prefix: str, data: Any) -> str:
    return prefix + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"


def skeleton_js(skeleton: dict[str, Any]) -> str:
    return _js_data("window.LASTRO_GRAPH = ", skeleton)


def detail_js(group: str, detail: dict[str, Any]) -> str:
    return _js_data(f'(window.LASTRO_DETAILS = window.LASTRO_DETAILS || {{}})["{group}"] = ', detail)


def _prepare_out(out: Path) -> None:
    """Refuse to write into a folder that holds something other than a graph page."""
    if out.exists() and not out.is_dir():
        raise GraphDataError(f"{out} is a file:", ["--out must be a folder"])
    if out.is_dir() and any(out.iterdir()):
        index = out / "index.html"
        if not index.is_file() or MARKER not in index.read_text(encoding="utf-8", errors="replace"):
            raise GraphDataError(
                f"{out} is not empty and is not a Lastro graph page:",
                ["pick an empty folder, or the folder of an earlier `lastro graph`"],
            )
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(parents=True, exist_ok=True)
    for old in (out / "data").glob("detail-*.js"):  # groups that are gone must not linger
        old.unlink()


def page_css() -> str:
    """The page's styles in one file: brand tokens, the fonts the graph uses inline, graph.css."""
    fonts = (BRAND / "fonts" / "fonts.css").read_text(encoding="utf-8")
    faces = []
    for block in re.findall(r"@font-face\s*\{[^}]*\}", fonts):
        found = re.search(r'url\("([^"]+)"\)', block)
        if found and found.group(1) in PAGE_FONTS:
            data = base64.b64encode((BRAND / "fonts" / found.group(1)).read_bytes()).decode("ascii")
            faces.append(block.replace(found.group(0), f'url("data:font/woff2;base64,{data}")'))
    return "\n".join([
        (BRAND / "tokens.css").read_text(encoding="utf-8").strip(),
        "/* Brand fonts (lastro/brand/fonts), SIL Open Font License 1.1, inline so the page works from disk. */",
        *faces,
        (ASSETS / "graph.css").read_text(encoding="utf-8"),
    ])


def page_icons(script: str) -> str:
    """The symbols of the brand sprite the page script names, as a hidden inline sprite."""
    sprite = (BRAND / "icons.svg").read_text(encoding="utf-8")
    named = set(re.findall(r'"(i-[a-z0-9-]+)"', script))
    symbols = [m.group(0) for m in re.finditer(r'<symbol id="([^"]+)".*?</symbol>', sprite, re.S) if m.group(1) in named]
    return '<svg class="lt-sprite" aria-hidden="true" focusable="false">' + ICON_LICENCE + "".join(symbols) + "</svg>"


def _write(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def write_graph(skeleton: Any, details: dict[str, Any] | None, out: Path, lang: str = "en",
                names: dict[str, str] | None = None) -> list[Path]:
    """Check everything, then write the folder. Returns the files written."""
    if lang not in LANGS:
        raise GraphDataError("unknown language:", [f"--lang must be one of {', '.join(LANGS)}"])
    check_skeleton(skeleton)
    details = details or {}
    groups = {node["group"] for node in skeleton["nodes"]}
    for group, detail in sorted(details.items()):
        if group not in groups:
            raise GraphDataError(f"a detail file has no group in the skeleton: {group}.json", [
                f"groups in the skeleton: {', '.join(sorted(groups))}",
            ])
        check_detail(group, detail, skeleton)

    _prepare_out(out)
    written = []
    script = bundle("page.js")
    html = (ASSETS / "index.html").read_text(encoding="utf-8").replace('<html lang="en">', f'<html lang="{"pt-BR" if lang == "pt" else "en"}">')
    html = html.replace('<div class="host" id="lastro-graph">', page_icons(script) + '\n<div class="host" id="lastro-graph">')
    _write(out / "index.html", html)
    written.append(out / "index.html")
    _write(out / "assets" / "graph.js", script)
    written.append(out / "assets" / "graph.js")
    _write(out / "assets" / "graph.css", page_css())
    written.append(out / "assets" / "graph.css")
    _write(out / "data" / "skeleton.js", skeleton_js(skeleton))
    written.append(out / "data" / "skeleton.js")
    _write(out / "data" / "sectors.js", _js_data("window.LASTRO_SECTORS = ", sector_names(skeleton, details, lang, names)))
    written.append(out / "data" / "sectors.js")
    for group, detail in sorted(details.items()):
        path = out / "data" / f"detail-{group}.js"
        _write(path, detail_js(group, detail))
        written.append(path)
    return written


def run(args: Any) -> int:
    """The `lastro graph` command."""
    import sys

    from lastro.graphview import demo_data

    try:
        if args.demo == "notebook":
            skeleton, details = demo_data.demo_notebook()
        elif args.demo == "synthetic":
            skeleton, details = demo_data.synthetic(), {}
        elif args.data:
            skeleton = load_json(Path(args.data))
            details = load_details(Path(args.details)) if args.details else {}
        else:
            print("lastro graph: give --data <skeleton.json> or --demo", file=sys.stderr)
            return 2
        names = check_sector_names(load_json(Path(args.sector_names))) if getattr(args, "sector_names", None) else None
        written = write_graph(skeleton, details, Path(args.out), args.lang, names)
    except GraphDataError as exc:
        print(f"lastro graph: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out).resolve()
    data = sum(p.stat().st_size for p in written if p.parent.name == "data" and p.name == "skeleton.js")
    print(f"graph page written: {out / 'index.html'}")
    print(f"{len(skeleton['nodes'])} nodes, {len(skeleton['edges'])} edges, {len(details)} detail file(s), skeleton {data / 1e6:.2f} MB")
    print("open index.html in a browser; it needs no server and no network")
    return 0
