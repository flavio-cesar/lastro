"""Open one notebook vault to write a load, or to read it.

Every opening follows the steps of `lastro.store`, with the v2 contract:

    require_vault -> take the VaultLock -> open with RELATE_ENV_V2 -> work -> flush -> close

A load is one session and one transaction: everything lands, or nothing does.
Before a relationship is written, `check_link` checks it against the v2
ontology (relate-db 1.4.0 checks neither the endpoints nor the type), and the
properties of every node and relationship are checked against the ontology
too: an unknown property, a text where a number goes or a value outside
`one_of` is refused with a sentence before Relate sees it.

Nothing here removes a node or a relationship. What stops holding changes
`status` and stays.

The lock and the session state live in `<vault>/.lastro/`: a folder whose name
starts with a dot is allowed in a vault and is never read as notes.
"""

from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

import relate

from lastro import guard
from lastro.schema import LABELS_V2, ONTOLOGY_V2, RELATE_ENV_V2, check_link
from lastro.schema.vaultmark import require_vault
from lastro.store import Store, VaultError

STATE_DIR = ".lastro"
CHUNK = 500  # rows per UNWIND statement

_NODE = re.compile(r"^  ([A-Z][A-Za-z]*):\s*$")
_PROP = re.compile(r"^\s+([a-z_][a-z0-9_]*):\s*\{type:\s*(STRING|INTEGER)(.*)\}\s*$")
_ONE_OF = re.compile(r"one_of:\s*\[([^\]]*)\]")
_REL_TYPE = re.compile(r"\btype:\s*([A-Z][A-Z0-9_]*)")


def _one_of(rest: str) -> tuple[str, ...] | None:
    match = _ONE_OF.search(rest)
    if not match:
        return None
    return tuple(item.strip().strip('"').strip("'") for item in match.group(1).split(","))


@lru_cache(maxsize=1)
def node_properties() -> dict[str, dict[str, tuple[str, tuple[str, ...] | None]]]:
    """label -> property -> (type, allowed values or None), read from the v2 ontology."""
    lines = ONTOLOGY_V2.read_text(encoding="utf-8").splitlines()
    start, end = lines.index("nodes:") + 1, lines.index("relationships:")
    table: dict[str, dict[str, tuple[str, tuple[str, ...] | None]]] = {}
    label = None
    for line in lines[start:end]:
        node = _NODE.match(line)
        if node:
            label = node.group(1)
            table[label] = {}
            continue
        prop = _PROP.match(line)
        if prop and label and line.startswith("      "):
            table[label][prop.group(1)] = (prop.group(2), _one_of(prop.group(3)))
    return table


@lru_cache(maxsize=1)
def relationship_properties() -> dict[str, dict[str, tuple[str, tuple[str, ...] | None]]]:
    """relationship type -> property -> (type, allowed values or None)."""
    lines = ONTOLOGY_V2.read_text(encoding="utf-8").splitlines()
    table: dict[str, dict[str, tuple[str, tuple[str, ...] | None]]] = {}
    current = None
    for line in lines[lines.index("relationships:") + 1:]:
        if re.match(r"^  [A-Z][A-Z0-9_]*:", line):
            kind = _REL_TYPE.search(line)
            current = kind.group(1) if kind else None
            if current:
                table.setdefault(current, {})
            continue
        kind = _REL_TYPE.match(line.strip()) if line.strip().startswith("type:") else None
        if kind:
            current = kind.group(1)
            table.setdefault(current, {})
            continue
        prop = _PROP.match(line)
        if prop and current and line.startswith("      "):
            table[current][prop.group(1)] = (prop.group(2), _one_of(prop.group(3)))
    return table


def check_properties(where: str, props: dict[str, Any], declared: dict[str, tuple[str, tuple[str, ...] | None]]) -> None:
    for key, value in props.items():
        if key not in declared:
            raise VaultError(f"{where}: the notebook ontology has no property {key!r}")
        if value is None:
            continue
        kind, allowed = declared[key]
        if kind == "INTEGER" and (isinstance(value, bool) or not isinstance(value, int)):
            raise VaultError(f"{where}: {key} must be a whole number, got {value!r}")
        if kind == "STRING" and not isinstance(value, str):
            raise VaultError(f"{where}: {key} must be text, got {value!r}")
        if allowed is not None and value not in allowed:
            raise VaultError(f"{where}: {key} must be one of {', '.join(allowed)}, got {value!r}")


def _connect(path: Path, read_only: bool, store: Store) -> "relate.Connection":
    os.environ.update(RELATE_ENV_V2)
    deadline = time.monotonic() + 5.0
    while True:
        try:
            return relate.connect(str(path), read_only=read_only)
        except relate.Error as exc:
            if "storage locked" not in str(exc) or time.monotonic() >= deadline:
                raise store._explain(exc) from exc
            time.sleep(0.1)  # a foreign opener may be on its way out


class WriteSession:
    """The open vault of one load. Every write goes through `merge_nodes` and `link`."""

    def __init__(self, conn: "relate.Connection") -> None:
        self._conn = conn
        self.dirty = False
        self.written: dict[str, int] = {}

    def read(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return [dict(row) for row in self._conn.execute(query, params or {}).fetchall()]

    def _write(self, query: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        cursor = self._conn.execute(query, params)
        rows = [dict(row) for row in cursor.fetchall()]
        if any((cursor.stats or {}).values()):
            self.dirty = True
        return rows

    def merge_nodes(self, label: str, rows: list[tuple[str, dict[str, Any]]]) -> int:
        """MERGE each (name, properties) by name and set the properties. A None value clears a property."""
        if label not in LABELS_V2:
            raise VaultError(f"{label!r} is not a label of the notebook ontology")
        declared = node_properties()[label]
        payload = []
        for name, props in rows:
            guard.check_name(name)
            check_properties(f"{label}/{name}", props, declared)
            payload.append({"name": name, "props": props})
        for start in range(0, len(payload), CHUNK):
            self._write(
                f"UNWIND $rows AS row MERGE (n:{label} {{name: row.name}}) SET n += row.props",
                {"rows": payload[start:start + CHUNK]},
            )
        self.written[label] = self.written.get(label, 0) + len(payload)
        return len(payload)

    def link(
        self,
        rel_type: str,
        from_label: str,
        to_label: str,
        rows: list[tuple[str, str, dict[str, Any]]],
        key: tuple[str, ...] = (),
    ) -> int:
        """MERGE each (from name, to name, properties). `key` names the properties that tell two links apart.

        `check_link` runs first: a relationship the ontology does not declare
        raises LinkRefused and nothing of it is written. Both ends must exist.
        """
        check_link(rel_type, from_label, to_label)
        declared = relationship_properties().get(rel_type, {})
        payload = []
        for a, b, props in rows:
            check_properties(f"{rel_type} {from_label}/{a} -> {to_label}/{b}", props, declared)
            missing = [k for k in key if props.get(k) is None]
            if missing:
                raise VaultError(f"{rel_type} {from_label}/{a} -> {to_label}/{b}: {', '.join(missing)} is needed to tell links apart")
            payload.append({"a": a, "b": b, "props": props, **{k: props[k] for k in key}})
        pattern = "{" + ", ".join(f"{k}: row.{k}" for k in key) + "}" if key else ""
        statement = (
            f"UNWIND $rows AS row MATCH (a:{from_label} {{name: row.a}}) MATCH (b:{to_label} {{name: row.b}}) "
            f"MERGE (a)-[r:{rel_type} {pattern}]->(b) SET r += row.props RETURN count(r) AS n"
        )
        for start in range(0, len(payload), CHUNK):
            part = payload[start:start + CHUNK]
            done = self._write(statement, {"rows": part})[0]["n"]
            if done != len(part):
                raise VaultError(f"{rel_type} {from_label} -> {to_label}: {len(part) - done} link(s) point at a node that is not in the vault")
        self.written[rel_type] = self.written.get(rel_type, 0) + len(payload)
        return len(payload)


class VaultWriter:
    """A notebook vault, opened for writing one load."""

    def __init__(self, path: str | Path, lock_timeout: float = 60.0) -> None:
        self.path = Path(path).resolve()
        self.marker = require_vault(self.path)
        self.notebook = self.marker["notebook"]
        self._store = Store(self.path, state_dir=self.path / STATE_DIR, lock_timeout=lock_timeout)

    @contextmanager
    def session(self) -> Iterator[WriteSession]:
        """One open, one transaction, one flush. If anything inside raises, nothing is saved."""
        with self._store.lock():
            require_vault(self.path)  # the folder may have changed while we waited
            conn = _connect(self.path, read_only=False, store=self._store)
            session = WriteSession(conn)
            try:
                conn.autocommit = False
                try:
                    yield session
                    conn.commit()
                except BaseException:
                    try:
                        conn.rollback()
                    except relate.Error:
                        pass
                    raise
                finally:
                    conn.autocommit = True
                if session.dirty:
                    self._store._flush(conn)
            except relate.Error as exc:
                raise self._store._explain(exc) from exc
            finally:
                try:
                    conn.close()
                except relate.Error:
                    pass


class ReadSession:
    """A vault opened read-only: queries run, writes are refused by Relate itself."""

    def __init__(self, conn: "relate.Connection", marker: dict[str, Any]) -> None:
        self._conn = conn
        self.marker = marker
        self.notebook = marker["notebook"]

    def read(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        try:
            return [dict(row) for row in self._conn.execute(query, params or {}).fetchall()]
        except relate.Error as exc:
            raise VaultError(str(exc)) from exc


@contextmanager
def open_read(path: str | Path, lock_timeout: float = 60.0) -> Iterator[ReadSession]:
    """Open a notebook vault to read it. Takes the lock, so no write is under way while it reads."""
    root = Path(path).resolve()
    marker = require_vault(root)
    if not (root / ".relate").is_dir():
        raise VaultError(f"{root} has never been loaded: run `lastro load-graph` first")
    store = Store(root, state_dir=root / STATE_DIR, lock_timeout=lock_timeout)
    with store.lock():
        conn = _connect(root, read_only=True, store=store)
        try:
            yield ReadSession(conn, marker)
        finally:
            try:
                conn.close()
            except relate.Error:
                pass
