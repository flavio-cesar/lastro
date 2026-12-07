"""The sweep: an incremental pass by hash over a notebook's files. No model is called.

    lastro sweep --workspace FILE [--notebook NAME] [--inventory FILE] [--json]

It walks what the inventory walks for this notebook (its own files, the global
notebook and the agent memories of the workspace; or only the notebook's
profile, with --vault and --profile), with the same rules (`inventory.scan`),
and compares every file with the last time it was seen:

    same size and same modification time   unchanged, not read
    otherwise                              read and hashed: new, changed, or unchanged
    a file excluded as secret              never opened: size and time decide
    seen before and not found now          vanished

What it was compared with, in this order: the state of the last sweep
(`<vault>/.lastro/protocol/sweep-state.json`); the inventory given with
`--inventory` (B1's inventory.jsonl); the Source nodes of the vault (their
hash and time). With none of them, the first sweep only takes the baseline.

Then one read of the vault says which changed or vanished files a claim in
force mentions: "12 files changed; 2 touch a rule in force". The list waits in
`sweep-pending.json` for the next reading round; nothing is read by a model
here. A file that came and went between two readings leaves the list.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lastro import inventory
from lastro.graphload.vault import open_read
from lastro.inventory import scan
from lastro.protocol.context import ProtocolError, Target, read_json, write_json
from lastro.schema.profile import NotebookEntry, ProfileError, Workspace, load_profile

STATE_FILE = "sweep-state.json"
PENDING_FILE = "sweep-pending.json"
STATE_VERSION = 1
CHUNK = 1 << 20

TOUCHING = """
MATCH (c)-[:MENTIONED_IN]->(s:Source)
WHERE s.name IN $ids AND c.status = 'active' AND labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory']
RETURN s.name AS id, s.path AS path, collect(DISTINCT c.name) AS claims
ORDER BY id
"""
SOURCES = "MATCH (s:Source) RETURN s.name AS id, s.path AS path, s.sha256 AS sha256, s.mtime AS mtime"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _mtime_seconds(st_mtime: float) -> str:
    return datetime.fromtimestamp(st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scope(target: Target) -> tuple[Workspace, dict[str, Any]]:
    """The workspace slice a sweep of this notebook walks: the notebook, the global one and the agent memories."""
    if target.workspace is not None:
        try:
            ws, profiles = inventory.load(target.workspace)
        except (OSError, ProfileError) as exc:
            raise ProtocolError(f"{target.workspace}: {exc}") from exc
        own = tuple(entry for entry in ws.notebooks if entry.name == target.notebook)
        names = {entry.name for entry in own} | ({ws.global_notebook.name} if ws.global_notebook else set())
        sliced = replace(ws, notebooks=own or ws.notebooks[:0])
        if not own and (ws.global_notebook is None or ws.global_notebook.name != target.notebook):
            raise ProtocolError(f"{target.workspace} has no notebook named '{target.notebook}'")
        return sliced, {name: profile for name, profile in profiles.items() if name in names}
    if target.profile is not None:
        try:
            profile = load_profile(target.profile)
        except (OSError, ProfileError) as exc:
            raise ProtocolError(f"{target.profile}: {exc}") from exc
        entry = NotebookEntry(name=profile.notebook, profile=target.profile, vault=target.vault)
        if profile.notebook == "global":
            ws = Workspace(notebooks=(), global_notebook=entry, agent_memory=(), source=target.profile)
        else:
            ws = Workspace(notebooks=(entry,), global_notebook=None, agent_memory=(), source=target.profile)
        return ws, {profile.notebook: profile}
    raise ProtocolError(
        f"the sweep of '{target.notebook}' needs its profile: give --workspace FILE, or --vault DIR with --profile FILE"
    )


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _baseline(target: Target, inventory_file: str | Path | None) -> tuple[dict[str, dict[str, Any]], str]:
    """{source id: what was seen} and where it came from."""
    state = read_json(target.state / STATE_FILE, None)
    if isinstance(state, dict) and state.get("version") == STATE_VERSION and isinstance(state.get("files"), dict):
        return state["files"], "last sweep"
    if inventory_file:
        found = {}
        with open(inventory_file, encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    record = json.loads(line)
                    if record.get("kind") == "source":
                        found[record["id"]] = {"path": f"{record['root']}/{record['relpath']}", "bytes": record.get("bytes"),
                                               "mtime": record.get("mtime"), "sha256": record.get("sha256")}
        return found, "inventory"
    if target.loaded:
        with open_read(target.vault) as session:
            rows = session.read(SOURCES)
        return {row["id"]: {"path": row.get("path"), "bytes": None, "mtime": row.get("mtime"), "sha256": row.get("sha256")}
                for row in rows}, "vault"
    return {}, "none"


def _same_time(old: dict[str, Any], stat: Any) -> bool:
    if old.get("mtime_ns") is not None:
        return old["mtime_ns"] == stat.st_mtime_ns
    return bool(old.get("mtime")) and old["mtime"] == _mtime_seconds(stat.st_mtime)


def _merge_pending(pending: dict[str, dict[str, Any]], status: str, ident: str, path: str, day: str) -> None:
    """Fold one finding into the list that waits for the next reading."""
    before = pending.get(ident)
    if before is None:
        pending[ident] = {"status": status, "path": path, "since": day}
        return
    old = before["status"]
    if old == "new" and status == "vanished":
        del pending[ident]  # came and went between two readings
    elif old == "vanished" and status == "new":
        before.update(status="changed", path=path)
    elif old == "new":
        before["path"] = path
    else:
        before.update(status=status, path=path)


def _touching(target: Target, ids: list[str]) -> list[dict[str, Any]]:
    if not ids or not target.loaded:
        return []
    with open_read(target.vault) as session:
        return session.read(TOUCHING, {"ids": sorted(ids)})


def run(target: Target, inventory_file: str | Path | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Sweep one notebook. Returns the summary; keeps the new state and the pending list in the vault."""
    started = time.perf_counter()
    moment = now or now_utc()
    ws, profiles = scope(target)
    problems: list[dict[str, Any]] = []
    found = scan.discover(ws, profiles, problems)
    with target.lock():
        previous, baseline = _baseline(target, inventory_file)
        files: dict[str, dict[str, Any]] = {}
        new, changed = [], []
        hashed = 0
        for item in found:
            try:
                stat = item.path.stat()
            except OSError:
                continue  # vanished while the walk ran: counted below as gone
            path = f"{item.root}/{item.relpath}"
            entry = {"path": path, "bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns, "sha256": None}
            old = previous.get(item.id)
            same_size = old is not None and (old.get("bytes") is None or old.get("bytes") == stat.st_size)
            if old is not None and same_size and _same_time(old, stat):
                entry["sha256"] = old.get("sha256")
            elif item.excluded == "secret":
                if old is None:
                    new.append(item.id)
                else:
                    changed.append(item.id)  # never opened: a new size or time is all we can tell
            else:
                try:
                    entry["sha256"] = _hash(item.path)
                except OSError:
                    continue
                hashed += 1
                if old is None:
                    new.append(item.id)
                elif old.get("sha256") in (None, scan.NO_CONTENT_SHA) or old["sha256"] != entry["sha256"]:
                    changed.append(item.id)
            files[item.id] = entry
        vanished = sorted(ident for ident in previous if ident not in files)
        first = baseline == "none"
        touching = [] if first else _touching(target, changed + vanished)
        pending = read_json(target.state / PENDING_FILE, {})
        pending = pending.get("files", {}) if isinstance(pending, dict) else {}
        day = moment.date().isoformat()
        if not first:
            for ident in new:
                _merge_pending(pending, "new", ident, files[ident]["path"], day)
            for ident in changed:
                _merge_pending(pending, "changed", ident, files[ident]["path"], day)
            for ident in vanished:
                _merge_pending(pending, "vanished", ident, previous[ident].get("path") or ident, day)
        summary = {
            "notebook": target.notebook,
            "baseline": baseline,
            "first": first,
            "files": len(files),
            "hashed": hashed,
            "new": [files[i]["path"] for i in sorted(new, key=lambda i: files[i]["path"])],
            "changed": [files[i]["path"] for i in sorted(changed, key=lambda i: files[i]["path"])],
            "vanished": [previous[i].get("path") or i for i in vanished],
            "changed_count": 0 if first else len(new) + len(changed) + len(vanished),
            "touching_in_force": [{"path": row["path"], "claims": sorted(row["claims"])} for row in touching],
            "touching_count": len({row["id"] for row in touching}),
            "pending": len(pending),
            "problems": problems[:20],
            "swept_at": _iso(moment),
        }
        summary["message"] = message(summary)
        write_json(target.state / STATE_FILE, {"version": STATE_VERSION, "notebook": target.notebook,
                                                "swept_at": _iso(moment), "files": files})
        write_json(target.state / PENDING_FILE, {"version": STATE_VERSION, "files": pending,
                                                  "last": {"swept_at": _iso(moment), "message": summary["message"]}})
    summary["seconds"] = round(time.perf_counter() - started, 3)
    return summary


def message(summary: dict[str, Any]) -> str:
    if summary["first"]:
        return f"first sweep: {summary['files']} files catalogued (nothing earlier to compare with)"
    n = summary["changed_count"]
    if not n:
        return "no file changed since the last sweep"
    parts = f"{len(summary['new'])} new, {len(summary['changed'])} changed, {len(summary['vanished'])} gone"
    m = summary["touching_count"]
    return f"{n} file{'s' if n != 1 else ''} changed ({parts}); {m} touch{'es' if m == 1 else ''} a rule in force"


def last(target: Target) -> dict[str, Any]:
    """When the last sweep ran and what it said ({} before the first)."""
    data = read_json(target.state / PENDING_FILE, {})
    found = data.get("last") if isinstance(data, dict) else None
    return found if isinstance(found, dict) else {}


def last_sweep(target: Target) -> datetime | None:
    stamp = last(target).get("swept_at")
    if not stamp:
        return None
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def pending_files(target: Target) -> dict[str, dict[str, Any]]:
    """The files that wait for the next reading, by source id."""
    data = read_json(target.state / PENDING_FILE, {})
    files = data.get("files") if isinstance(data, dict) else None
    return files if isinstance(files, dict) else {}


def due(target: Target, minutes: float, now: datetime | None = None) -> bool:
    """True when the last sweep is older than `minutes` (0: always; a negative number: never)."""
    if minutes < 0:
        return False
    last = last_sweep(target)
    return last is None or ((now or now_utc()) - last).total_seconds() >= minutes * 60


def short_text(summary: dict[str, Any]) -> str:
    lines = [f"sweep of {summary['notebook']}: {summary['message']} ({summary['files']} files, "
             f"{summary['hashed']} read, {summary['seconds']} s; compared with: {summary['baseline']})"]
    for key in ("new", "changed", "vanished"):
        for path in summary[key][:20]:
            lines.append(f"  {key:8} {path}")
    for row in summary["touching_in_force"][:20]:
        lines.append(f"  touches  {row['path']}: {', '.join(row['claims'][:5])}")
    if summary["pending"]:
        lines.append(f"  {summary['pending']} file(s) wait for the next reading (sweep-pending.json)")
    return "\n".join(lines)
