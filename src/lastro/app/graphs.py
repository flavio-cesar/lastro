"""The map's data: the graph-data contract of each notebook, read out of its vault on demand.

The Map screen mounts the graph of `lastro.graphview` (`mountGraph`, an ES module the
server hands out under /graph/) and feeds it from here: the skeleton and the slice
names at once, the detail of a group when the graph asks for it. The export goes to
the app's own temporary folder; nothing is written near a notebook.

A decision changes the vault, so it marks every notebook stale; the next visit reads
it again. The details kept here also answer "what is this node?" for the drawer the
Map screen opens beside the graph.
"""

from __future__ import annotations

import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lastro.decide import Vault


WAITING = ("open", "deferred")  # the queue's rule (Api.state): only these still wait for the person

# The logos of the person's own agents (QA-2026-12-10 F-13): a folder `logos/` beside the workspace.yaml,
# one file per agent, `<agent name in lowercase, words joined by ->.svg|png|webp` (docs/logos-dos-agentes.md).
# Read only, and never a file outside that folder: the name is checked before any path is made of it.
LOGO_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}\.(svg|png|webp)$")
LOGO_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}
LOGO_MAX = 512_000  # bytes: a logo, not a photo


def logo_folder(where: Any) -> Path | None:
    """The folder of agent logos beside the workspace.yaml; None without a workspace."""
    workspace = getattr(where, "workspace", None)
    return Path(workspace.source).parent / "logos" if workspace is not None else None


def logo_file(folder: Path | None, name: Any) -> Path | None:
    """The logo file called `name` in `folder`, or None for a bad name, a missing file or anything outside it."""
    if folder is None or not isinstance(name, str) or not LOGO_NAME.match(name) or ".." in name:
        return None
    try:
        root = folder.resolve(strict=True)
        target = (root / name).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if target.parent != root or not target.is_file() or target.stat().st_size > LOGO_MAX:
        return None
    return target


def list_logos(folder: Path | None) -> dict[str, str]:
    """{agent slug: file name} of every logo the folder holds (the first format found wins for one slug)."""
    if folder is None or not folder.is_dir():
        return {}
    found: dict[str, str] = {}
    for path in sorted(folder.iterdir(), key=lambda p: p.name):
        if logo_file(folder, path.name) is not None:
            found.setdefault(path.stem, path.name)
    return found


def _waits(node: dict[str, Any]) -> bool:
    return node.get("status") in WAITING


class Graphs:
    def __init__(self, vaults: list[Vault], folder: Path, lang: str):
        self.vaults = {v.notebook: v for v in vaults}
        self.folder = folder
        self.lang = lang
        self._lock = threading.Lock()
        self._loaded: dict[str, dict[str, Any]] = {}

    def notebooks(self) -> list[str]:
        names = list(self.vaults)
        return [n for n in names if n != "global"] + [n for n in names if n == "global"]

    def stale(self) -> None:
        with self._lock:
            self._loaded.clear()

    def load(self, notebook: str) -> dict[str, Any]:
        """{skeleton, details, sectors, index} of one notebook, exported now if missing or stale."""
        from lastro.graphload.export import export
        from lastro.graphview.export import check_skeleton, load_details, load_json, sector_names

        if notebook not in self.vaults:
            raise KeyError(notebook)
        with self._lock:
            if notebook in self._loaded:
                return self._loaded[notebook]
            data = self.folder / "data" / notebook
            if data.exists():
                shutil.rmtree(data)
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            export(self.vaults[notebook].path, data, generated_at=stamp, lang=self.lang)
            skeleton = load_json(data / "skeleton.json")
            check_skeleton(skeleton)
            details = load_details(data / "details")
            index: dict[str, Any] = {"nodes": {}, "queue": [], "skeleton": {n["id"]: n for n in skeleton["nodes"]}}
            for detail in details.values():
                index["nodes"].update(detail.get("nodes") or {})
                index["queue"] += detail.get("queue") or []
                for member in (detail.get("members") or {}).get("nodes") or []:
                    index["skeleton"].setdefault(member["id"], member)
            loaded = {"skeleton": skeleton, "details": details, "sectors": sector_names(skeleton, details, self.lang),
                      "index": index}
            self._loaded[notebook] = loaded
            return loaded

    def data(self, notebook: str) -> dict[str, Any]:
        loaded = self.load(notebook)
        return {"notebook": notebook, "data": loaded["skeleton"], "sectors": loaded["sectors"]}

    def detail(self, notebook: str, group: str) -> dict[str, Any] | None:
        return self.load(notebook)["details"].get(group)

    def node(self, notebook: str, node_id: str) -> dict[str, Any] | None:
        """What the map knows about one node: its skeleton entry, its detail and the open items about it."""
        loaded = self.load(notebook)
        index = loaded["index"]
        base = index["skeleton"].get(node_id)
        if base is None:
            return None
        detail = index["nodes"].get(node_id) or {}
        queue = [q for q in index["queue"] if (node_id in (q.get("about") or []) or q.get("id") == node_id)
                 and _waits(index["skeleton"].get(q.get("id")) or {})]
        return {
            "id": node_id, "type": base.get("type"), "label": base.get("label"), "status": base.get("status"),
            "weight": base.get("weight"), "agents": base.get("agents") or [], "read_mode": base.get("read_mode"),
            "sector": loaded["sectors"].get(base.get("sector") or "", base.get("sector")),
            "statement": detail.get("statement"), "quote": detail.get("quote"), "source": detail.get("source"),
            "line": detail.get("line"), "date": detail.get("date"), "weight_why": detail.get("weight_why"),
            "items": [{"id": q["id"].split("/", 1)[-1], "priority": q.get("priority"), "proposal": q.get("proposal")}
                      for q in queue],
        }
