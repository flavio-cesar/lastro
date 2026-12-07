"""Join the graph's ES modules into one classic script, with no build tool.

The source of the page lives in `assets/` as native ES modules (`main.js` and
the files it imports). A browser will not load modules from `file://`, and the
page written by `lastro graph` must open from disk with two clicks, so the
export writes them as one script: each module in import order, its `import`
lines dropped and the word `export` taken off, all inside one function.

That works because the modules keep to a small subset, checked here:

    import { a, b } from "./x.js";      one line, relative, named, no `as`
    export function f() {} / export const X = ...
    every top-level name is unique across the modules

A served app can import `assets/main.js` as a module instead (`mountGraph`).
"""

from __future__ import annotations

import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
IMPORT = re.compile(r'^import\s+\{([^}]*)\}\s+from\s+"(\.{1,2}/[^"]+\.js)";[ \t]*$', re.M)
EXPORT = re.compile(r"^export\s+(?=(?:function|const|let|var)\b)", re.M)
TOP_NAME = re.compile(r"^(?:function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*))", re.M)


class BundleError(ValueError):
    pass


def _imports(path: Path) -> list[Path]:
    text = path.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("import") and not IMPORT.match(line):
            raise BundleError(f"{path.name}: an import the bundle cannot join: {line.strip()}")
        if line.startswith("export") and not EXPORT.match(line):
            raise BundleError(f"{path.name}: an export the bundle cannot join: {line.strip()}")
    found = []
    for names, target in IMPORT.findall(text):
        if " as " in names:
            raise BundleError(f"{path.name}: renamed imports are not joined ({names.strip()})")
        found.append((path.parent / target).resolve())
    return found


def module_order(entry: str = "page.js", root: Path = ASSETS) -> list[Path]:
    """Every module the entry needs, each after the ones it imports."""
    order: list[Path] = []
    seen: set[Path] = set()

    def visit(path: Path, trail: tuple[Path, ...]) -> None:
        if path in trail:
            raise BundleError("modules import each other in a circle: " + " -> ".join(p.name for p in trail + (path,)))
        if path in seen:
            return
        if not path.is_file():
            raise BundleError(f"missing module: {path}")
        for dep in _imports(path):
            visit(dep, trail + (path,))
        seen.add(path)
        order.append(path)

    visit((root / entry).resolve(), ())
    return order


def bundle(entry: str = "page.js", root: Path = ASSETS) -> str:
    """The modules of `entry`, joined into one script that needs no module loader."""
    parts, owner = [], {}
    for path in module_order(entry, root):
        text = path.read_text(encoding="utf-8")
        name = path.relative_to(root.resolve()).as_posix()
        body = EXPORT.sub("", IMPORT.sub("", text)).strip("\n")
        for match in TOP_NAME.finditer(body):
            top = match.group(1) or match.group(2)
            if top in owner:
                raise BundleError(f"{name} and {owner[top]} both declare {top} at the top")
            owner[top] = name
        parts.append(f"// --- {name} ---\n{body}\n")
    return ("/* Lastro graph page: the modules of lastro/graphview/assets joined into one script\n"
            " * (lastro/graphview/bundle.py), so the folder opens from disk. Do not edit here. */\n"
            "(function () {\n\"use strict\";\n" + "\n".join(parts) + "})();\n")
