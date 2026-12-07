"""The map: one graph page per notebook, written on demand into the app's own temporary folder.

The page is the one `lastro graph` writes (`lastro.graphview`), from the
graph-data contract `lastro export-graph` reads out of the vault. The app
never edits it: the Map screen embeds it and talks to it through
`assets/screens/graph-adapter.js` until the page exposes `mountGraph`.

A decision changes the vault, so it marks every page stale; the next visit
writes it again. The details kept here also answer "what is this node?" for
the drawer the Map screen opens beside the page.
"""

from __future__ import annotations

import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lastro.decide import Vault


class Graphs:
    def __init__(self, vaults: list[Vault], folder: Path, lang: str):
        self.vaults = {v.notebook: v for v in vaults}
        self.folder = folder
        self.lang = lang
        self._lock = threading.Lock()
        self._fresh: set[str] = set()
        self._details: dict[str, dict[str, Any]] = {}

    def notebooks(self) -> list[str]:
        names = list(self.vaults)
        return [n for n in names if n != "global"] + [n for n in names if n == "global"]

    def stale(self) -> None:
        with self._lock:
            self._fresh.clear()

    def page(self, notebook: str) -> Path:
        """The folder of the notebook's page, written now if it is missing or stale."""
        from lastro.graphload.export import export
        from lastro.graphview.export import load_details, load_json, write_graph

        if notebook not in self.vaults:
            raise KeyError(notebook)
        with self._lock:
            out = self.folder / "pages" / notebook
            if notebook in self._fresh and (out / "index.html").is_file():
                return out
            data = self.folder / "data" / notebook
            if data.exists():
                shutil.rmtree(data)
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            export(self.vaults[notebook].path, data, generated_at=stamp, lang=self.lang)
            skeleton = load_json(data / "skeleton.json")
            details = load_details(data / "details")
            write_graph(skeleton, details, out, self.lang)
            index: dict[str, Any] = {"nodes": {}, "queue": [], "skeleton": {n["id"]: n for n in skeleton["nodes"]}}
            for detail in details.values():
                index["nodes"].update(detail.get("nodes") or {})
                index["queue"] += detail.get("queue") or []
                for member in (detail.get("members") or {}).get("nodes") or []:
                    index["skeleton"].setdefault(member["id"], member)
            self._details[notebook] = index
            self._fresh.add(notebook)
            return out

    def node(self, notebook: str, node_id: str) -> dict[str, Any] | None:
        """What the page knows about one node: its skeleton entry, its detail and the open items about it."""
        self.page(notebook)
        index = self._details.get(notebook) or {}
        base = (index.get("skeleton") or {}).get(node_id)
        if base is None:
            return None
        detail = (index.get("nodes") or {}).get(node_id) or {}
        queue = [q for q in index.get("queue") or [] if node_id in (q.get("about") or []) or q.get("id") == node_id]
        return {
            "id": node_id, "type": base.get("type"), "label": base.get("label"), "status": base.get("status"),
            "weight": base.get("weight"), "agents": base.get("agents") or [], "read_mode": base.get("read_mode"),
            "statement": detail.get("statement"), "quote": detail.get("quote"), "source": detail.get("source"),
            "line": detail.get("line"), "date": detail.get("date"), "weight_why": detail.get("weight_why"),
            "items": [{"id": q["id"].split("/", 1)[-1], "priority": q.get("priority"), "proposal": q.get("proposal")}
                      for q in queue],
        }

    def file(self, notebook: str, relpath: str) -> Path | None:
        """A file of a written page, refusing anything outside it."""
        root = self.page(notebook).resolve()
        target = (root / relpath).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return None
        return target if target.is_file() else None
