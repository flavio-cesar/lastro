"""The only module that opens the Relate vault.

Relate allows one writer per store, and in the Markdown format a second
process that merely opens the vault while the writer is checkpointing makes
the writer fail. So every operation here follows the same steps:

    take the lock -> open -> work -> flush -> refresh index.json -> close -> release

The lock is a file next to the vault, held across threads and processes.
Because the store is closed between operations, a person can edit any note in
Obsidian in the meantime; the edit is picked up by the next open.

After each operation that ends cleanly, the notes are copied to
`.lastro/last-good/`. `lastro repair` restores from that copy when Relate
refuses to open the vault.

Nothing in this module removes a node. A rule that stops holding changes
status and stays in the vault.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterator

import relate

from lastro import guard, lifecycle, queries, vaultfiles
from lastro.export import INDEX_QUERY, TRIGGER_QUERY, build_index, write_index
from lastro.guard import GuardError
from lastro.model import (
    ANCHOR_STATES,
    BODY_PROPERTIES,
    LABELS,
    ORIGINS,
    RELATIONSHIPS,
    SEVERITIES,
    STATUSES,
    IncidentDraft,
    RuleDraft,
)

# How Relate must read and write this store. Set on every open: the engine
# does not remember these between sessions.
RELATE_ENV = {
    "RELATE_SNAPSHOT_FORMAT": "markdown",
    "RELATE_MARKDOWN_BODY_PROPERTIES": ",".join(BODY_PROPERTIES),
}


class VaultError(RuntimeError):
    """The vault could not complete the operation. The message says what to do."""


class VaultBusy(VaultError):
    """Someone else holds the vault and did not let go in time."""


class VaultChanged(VaultError):
    """Notes changed on disk while an earlier write was still unsaved. `lastro repair` sorts it out."""


class NotFound(VaultError):
    """The named note does not exist."""


# A checkpoint that another opener broke is tried again this many times.
FLUSH_ATTEMPTS = 6


# --- one opener at a time ---------------------------------------------------

if os.name == "nt":
    import msvcrt

    def _lock_file(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock_file(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock_file(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock_file(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class VaultLock:
    """Exclusive access to one vault, across threads and across processes.

    The operating system drops the file lock if the holder dies, so a crash
    never leaves the vault locked. The thread that holds the lock may take it
    again: `repair` holds it across several opens.

    A waiter tries again every few milliseconds, so a process that writes in
    a loop could take the lock back before anyone else noticed it was free.
    To keep that from starving the others, a waiter leaves a mark next to the
    lock file, and whoever lets go while the mark is fresh steps aside for a
    moment before it returns.
    """

    RETRY = 0.02  # how often a waiter tries again
    STEP_ASIDE = 0.08  # how long a holder waits after letting go, when someone is waiting
    FRESH = 1.0  # a waiting mark older than this is from someone who gave up or got in

    _threads: dict[str, threading.RLock] = {}
    _held: dict[str, list[int]] = {}  # path -> [file descriptor, depth], touched only by the holder
    _registry = threading.Lock()

    def __init__(self, path: Path, timeout: float = 60.0) -> None:
        self.path = path
        self.timeout = timeout
        self._thread_lock: threading.RLock | None = None

    @property
    def _waiting_mark(self) -> Path:
        return self.path.with_name(self.path.name + ".waiting")

    def _say_waiting(self) -> None:
        try:
            self._waiting_mark.write_bytes(b"")
        except OSError:
            pass  # the mark is a courtesy: without it the lock still works, only less fairly

    def _someone_waits(self) -> bool:
        try:
            return time.time() - self._waiting_mark.stat().st_mtime < self.FRESH
        except OSError:
            return False

    def __enter__(self) -> "VaultLock":
        deadline = time.monotonic() + self.timeout
        key = str(self.path)
        with VaultLock._registry:
            thread_lock = VaultLock._threads.setdefault(key, threading.RLock())
        if not thread_lock.acquire(timeout=self.timeout):
            raise VaultBusy(f"another thread held the vault for more than {self.timeout:.0f} s")
        try:
            held = VaultLock._held.get(key)
            if held:
                held[1] += 1
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
                try:
                    said = 0.0
                    while True:
                        try:
                            _lock_file(fd)
                            break
                        except OSError:
                            now = time.monotonic()
                            if now >= deadline:
                                raise VaultBusy(
                                    f"another process held the vault for more than {self.timeout:.0f} s"
                                ) from None
                            if now - said >= self.FRESH / 4:
                                self._say_waiting()
                                said = now
                            time.sleep(self.RETRY)
                except BaseException:
                    os.close(fd)
                    raise
                VaultLock._held[key] = [fd, 1]
        except BaseException:
            thread_lock.release()
            raise
        self._thread_lock = thread_lock
        return self

    def __exit__(self, *exc_info: object) -> None:
        assert self._thread_lock is not None
        key = str(self.path)
        held = VaultLock._held[key]
        held[1] -= 1
        let_go = held[1] == 0
        try:
            if let_go:
                del VaultLock._held[key]
                try:
                    _unlock_file(held[0])
                finally:
                    os.close(held[0])
        finally:
            self._thread_lock.release()
            self._thread_lock = None
        if let_go and self._someone_waits():
            time.sleep(self.STEP_ASIDE)


# --- one open store ---------------------------------------------------------


class Session:
    """A store that is open right now. Only `Store` creates these."""

    def __init__(self, conn: "relate.Connection") -> None:
        self._conn = conn
        self.dirty = False
        self._depth = 0  # how many atomic() blocks are open
        self._failed = False  # a block inside the outermost one raised

    def read(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return [dict(row) for row in self._conn.execute(query, params or {}).fetchall()]

    def write(self, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Run a statement that may change the graph. Returns its rows, if it returns any."""
        cursor = self._conn.execute(query, params or {})
        rows = [dict(row) for row in cursor.fetchall()]
        if any((cursor.stats or {}).values()):
            self.dirty = True
        return rows

    @contextmanager
    def atomic(self) -> Iterator[None]:
        """Group statements: all of them land, or none.

        Blocks may nest. Only the outermost one saves, and it saves nothing if
        any block inside it failed, even when the caller caught the error.
        """
        if self._depth:
            self._depth += 1
            try:
                yield
            except BaseException:
                self._failed = True
                raise
            finally:
                self._depth -= 1
            return
        self._conn.autocommit = False
        self._depth = 1
        try:
            yield
            if self._failed:
                raise VaultError("a step inside this block failed, so nothing in the block was saved")
            self._conn.commit()
        except BaseException:
            self._conn.rollback()
            raise
        finally:
            self._depth = 0
            self._failed = False
            self._conn.autocommit = True

    def read_only(self, statement: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Run a statement and undo anything it changed. Inside atomic() it just runs: that block decides."""
        if self._depth:
            return self.read(statement, params)
        self._conn.autocommit = False
        try:
            return self.read(statement, params)
        finally:
            self._conn.rollback()
            self._conn.autocommit = True


def _link_statement(relationship: str, target_label: str) -> str:
    if target_label not in RELATIONSHIPS.get(relationship, ()):
        raise GuardError(f"{relationship} cannot point at {target_label}")
    return (
        f"MATCH (rule:Rule {{name: $rule}}), (target:{target_label} {{name: $target}}) "
        f"MERGE (rule)-[:{relationship}]->(target) "
        "RETURN target.name AS name"
    )


class Store:
    """A Lastro vault: a folder of notes that Relate reads as a graph."""

    def __init__(
        self,
        vault: str | os.PathLike[str],
        state_dir: str | os.PathLike[str] | None = None,
        today: Callable[[], str] | None = None,
        lock_timeout: float = 60.0,
    ) -> None:
        self.vault = Path(vault).resolve()
        self.state_dir = Path(state_dir).resolve() if state_dir else self.vault.parent / ".lastro"
        self.index_path = self.state_dir / "index.json"
        self.lock_timeout = lock_timeout
        self._today = today or (lambda: date.today().isoformat())
        self._batch = threading.local()  # the open session of a batch() block, per thread

    # -- session plumbing --

    def today(self) -> str:
        return self._today()

    def _connect(self) -> "relate.Connection":
        os.environ.update(RELATE_ENV)
        deadline = time.monotonic() + 5.0
        while True:
            try:
                return relate.connect(str(self.vault))
            except relate.Error as exc:
                if "storage locked" not in str(exc) or time.monotonic() >= deadline:
                    raise self._explain(exc) from exc
                time.sleep(0.1)  # a foreign opener may be on its way out

    def _explain(self, exc: Exception) -> VaultError:
        """Turn an engine error into a sentence a person can act on."""
        text = str(exc).replace("\\\\?\\", "")
        if "storage locked" in text:
            return VaultBusy(
                "another program has the vault open. Lastro must be its only opener: "
                "close that program, or explore a copy with `lastro explore`"
            )
        if "changed on disk while uncheckpointed writes were pending" in text:
            return VaultChanged(
                "notes changed on disk while an earlier write was still unsaved, so Relate will not open "
                "the vault. Run `lastro doctor` to see which notes, then `lastro repair`"
            )
        if "appears twice" in text or "re-split" in text:
            detail = text.split("storage error:", 1)[-1].strip()
            return VaultError(
                f"a note repeats a section heading ({detail}). Open that note, merge the "
                "duplicated '## ...' sections into one and try again"
            )
        if "ConstraintValidationFailed" in text and "property type" in text:
            return VaultError(
                "a note holds a value the ontology does not accept, usually a number or a checkbox "
                f"where text is expected. Fix the note and try again ({text})"
            )
        return VaultError(text)

    def lock(self) -> VaultLock:
        """The lock every operation takes. Hold it to keep the vault across several operations."""
        return VaultLock(self.state_dir / "vault.lock", self.lock_timeout)

    def _flush(self, conn: "relate.Connection") -> None:
        """Write the notes to disk, trying again when another opener broke the checkpoint.

        In relate-db 1.4.0 a second process that opens a Markdown vault during
        a checkpoint removes the writer's journal, and the checkpoint fails
        with an I/O error. The writes are still in the log, so the same flush
        works once that process is gone.
        """
        delay = 0.05
        for attempt in range(1, FLUSH_ATTEMPTS + 1):
            try:
                conn.flush()
                return
            except relate.Error as exc:
                text = str(exc)
                if not text.startswith("io error"):
                    raise
                if attempt == 1:
                    vaultfiles.record_event(self.state_dir, "checkpoint-interrupted", vaultfiles.short_error(text))
                if attempt == FLUSH_ATTEMPTS:
                    raise VaultBusy(
                        "another program kept opening the vault while Lastro was saving. Nothing is lost: "
                        "the write is in the log and the next operation saves it. Close that program, "
                        "Lastro has to be the only opener"
                    ) from exc
                time.sleep(delay)
                delay *= 2

    @contextmanager
    def batch(self) -> Iterator["Store"]:
        """Do several operations with one open, one save and one close.

        Meant for scripts that write many notes in a row, such as the seed
        scripts. Everything inside lands together, or nothing does: if a step
        fails, the whole block is undone. The vault stays locked for the whole
        block, so keep it short: nobody else can use the vault meanwhile, and
        an edit made in Obsidian during the block would collide with the save.
        """
        with self._session() as session:
            self._batch.session = session
            try:
                with session.atomic():
                    yield self
            finally:
                self._batch.session = None

    @contextmanager
    def _session(self) -> Iterator[Session]:
        current = getattr(self._batch, "session", None)
        if current is not None:
            yield current  # inside batch(): the block that opened the vault saves and closes it
            return
        if not (self.vault / "ontology.yaml").is_file():
            raise VaultError(f"no vault at {self.vault}: ontology.yaml is missing")
        with self.lock():
            conn = self._connect()
            session = Session(conn)
            try:
                self._reconcile(session)
                yield session
                if session.dirty:
                    self._flush(conn)
                write_index(self.index_path, build_index(session.read(INDEX_QUERY), session.read(TRIGGER_QUERY)))
            except relate.Error as exc:
                raise self._explain(exc) from exc
            finally:
                try:
                    conn.close()
                except relate.Error as exc:
                    if sys.exc_info()[0] is None:
                        raise self._explain(exc) from exc
            # Reached only when everything above worked: the disk and the engine agree.
            try:
                vaultfiles.remember(self.vault, self.state_dir)
            except OSError as exc:
                vaultfiles.record_event(self.state_dir, "last-good-not-saved", exc.strerror or type(exc).__name__)

    def _reconcile(self, session: Session) -> None:
        """Absorb what a person did in Obsidian since the last open."""
        today = self.today()
        # A note created by hand has no status yet: it is a draft until someone says otherwise.
        session.write(
            "MATCH (r:Rule) WHERE r.status IS NULL "
            "SET r.status = 'draft', r.origin = coalesce(r.origin, 'human'), "
            "r.created_on = coalesce(r.created_on, $today)",
            {"today": today},
        )
        # A status flipped to active in the note is a promotion: record when it happened.
        session.write(
            "MATCH (r:Rule) WHERE r.status = 'active' AND r.confirmed_on IS NULL SET r.confirmed_on = $today",
            {"today": today},
        )
        # A rule a person put back in force by hand: the old reason no longer applies.
        session.write(
            "MATCH (r:Rule) WHERE r.status = 'active' AND r.review_reason IS NOT NULL "
            "SET r.review_reason = null, r.confirmed_on = $today",
            {"today": today},
        )
        # A rule in force replaces the rules it supersedes, however it got there.
        session.write(
            "MATCH (:Rule {status: 'active'})-[:SUPERSEDES]->(old:Rule) "
            "WHERE old.status IN ['active', 'under_review'] SET old.status = 'superseded'"
        )
        # A rule past its valid_until stops being in force and waits for a person.
        session.write(lifecycle.EXPIRE_STATEMENT, {"today": today})

    # -- reading --

    def sync(self) -> dict[str, Any]:
        """Open, absorb manual edits, refresh index.json. Returns the counts."""
        return self.stats()

    def stats(self) -> dict[str, Any]:
        with self._session() as s:
            labels = s.read("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")
            statuses = s.read("MATCH (r:Rule) RETURN r.status AS status, count(*) AS n")
            links = s.read("MATCH ()-[x]->() RETURN type(x) AS type, count(*) AS n")
        return {
            "nodes": {row["label"]: row["n"] for row in sorted(labels, key=lambda r: str(r["label"]))},
            "rules_by_status": {str(row["status"]): row["n"] for row in sorted(statuses, key=lambda r: str(r["status"]))},
            "relationships": {row["type"]: row["n"] for row in sorted(links, key=lambda r: r["type"])},
        }

    def links(self) -> list[dict[str, str]]:
        """Every relationship in the vault as {'from', 'type', 'to'}, with ends written 'Label/name'."""
        with self._session() as s:
            rows = s.read(
                "MATCH (a)-[x]->(b) RETURN labels(a)[0] AS a_label, a.name AS a_name, type(x) AS type, "
                "labels(b)[0] AS b_label, b.name AS b_name"
            )
        links = [
            {"from": f"{row['a_label']}/{row['a_name']}", "type": row["type"], "to": f"{row['b_label']}/{row['b_name']}"}
            for row in rows
        ]
        return sorted(links, key=lambda link: (link["from"], link["type"], link["to"]))

    def query(self, name: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Run one of the named queries in `queries/` and return its rows."""
        text = queries.load(name)
        with self._session() as s:
            return s.read(text, params or {})

    def rules_for(
        self,
        project: str | None = None,
        tool: str | None = None,
        task_kind: str | None = None,
        strict: bool = False,
    ) -> dict[str, list[dict[str, Any]]]:
        """Rules that apply to this project AND this tool AND this kind of task."""
        text = queries.load("in-force")
        params = {
            "project": project or None,
            "tool": tool or None,
            "task_kind": task_kind or None,
            "strict": bool(strict),
            "today": self.today(),
        }
        with self._session() as s:
            in_force = s.read(text, {**params, "status": "active"})
            under_review = s.read(text, {**params, "status": "under_review"})
        for row in in_force + under_review:
            for axis in ("projects", "tools", "task_kinds"):
                row[axis] = sorted(row[axis])
        return {"in_force": in_force, "under_review": under_review}

    def why(self, rule: str) -> dict[str, Any]:
        """A rule together with the incidents that created it."""
        rows = self.query("why", {"rule": rule})
        if not rows:
            raise NotFound(f"no rule named '{rule}'")
        first = rows[0]
        incidents = []
        families = []
        for row in rows:
            if row["incident"] and all(i["name"] != row["incident"] for i in incidents):
                incidents.append(
                    {
                        "name": row["incident"],
                        "title": row["incident_title"],
                        "happened_on": row["happened_on"],
                        "what_happened": row["what_happened"],
                    }
                )
            if row["family"] and row["family"] not in families:
                families.append(row["family"])
        keep = ("rule", "title", "status", "text", "why", "how_to_apply", "origin", "created_on", "confirmed_on", "review_reason")
        return {**{key: first[key] for key in keep}, "incidents": incidents, "families": families}

    def supersession_chain(self, rule: str | None = None) -> list[dict[str, Any]]:
        """Each chain of rules that replaced one another, newest first."""
        return self.query("supersession-chain", {"rule": rule or None})

    def conflicts(self, include_settled: bool = False) -> list[dict[str, Any]]:
        """Pairs of rules in force that say opposite things. Open ones can both apply at once."""
        return self.query("open-conflicts", {"include_settled": bool(include_settled)})

    def anchor_drift(self) -> list[dict[str, Any]]:
        """Rules whose anchor broke, or that are still under review because it once did."""
        return self.query("anchor-drift")

    def reoffending_families(self, min_incidents: int = 2) -> list[dict[str, Any]]:
        """Families of mistakes with at least `min_incidents` incidents behind their rules."""
        return self.query("reoffending-families", {"min_incidents": int(min_incidents)})

    def read_only(self, query: str, params: dict[str, Any] | None = None, limit: int = 200) -> list[dict[str, Any]]:
        """Run a caller's Cypher that may only read.

        Two fences: statements with a word that writes are refused before they
        run, and the query runs in a transaction that is always rolled back.
        """
        statement = guard.read_only_statement(query)
        with self._session() as s:
            rows = s.read_only(statement, params)
        return rows[: max(1, int(limit))]

    def get_rule(self, rule: str) -> dict[str, Any]:
        with self._session() as s:
            rows = s.read("MATCH (r:Rule {name: $rule}) RETURN properties(r) AS props", {"rule": rule})
        if not rows:
            raise NotFound(f"no rule named '{rule}'")
        return dict(rows[0]["props"])

    def note_path(self, label: str, name: str) -> Path:
        return self.vault / guard.check_label(label) / f"{name}.md"

    # -- writing --

    def ensure_node(self, label: str, name: str, **props: str) -> str:
        """Create a node if no node of that label has the name, in any letter case."""
        with self._session() as s:
            return self._ensure(s, label, name, props)

    def _ensure(self, s: Session, label: str, name: str, props: dict[str, Any] | None = None) -> str:
        guard.check_label(label)
        existing = s.read(
            f"MATCH (n:{label}) WHERE toLower(n.name) = toLower($name) RETURN n.name AS name", {"name": name}
        )
        if existing:
            return existing[0]["name"]
        guard.check_name(name)
        clean = {key: guard.clean_text(value) for key, value in (props or {}).items() if value}
        created = s.write(guard.create_statement(label), {"name": name, "props": clean})
        if not created:
            raise GuardError(f"could not create {label} '{name}': the name is not allowed or just appeared")
        return name

    def _link(self, s: Session, rule: str, relationship: str, label: str, target: str) -> None:
        if not s.write(_link_statement(relationship, label), {"rule": rule, "target": target}):
            raise NotFound(f"cannot link '{rule}' with {relationship}: no {label} named '{target}'")

    def draft_rule(self, draft: RuleDraft) -> dict[str, Any]:
        """Record a proposed rule. It stays a draft until a person promotes it."""
        return self._record(draft, status="draft", confirmed_on="")

    def record_rule(self, draft: RuleDraft, status: str, confirmed_on: str = "") -> dict[str, Any]:
        """Record a rule with a chosen status.

        For trusted callers only: seed scripts and tools a person runs on purpose.
        Agents reach the vault through `draft_rule`, which cannot set a status.
        """
        return self._record(draft, status=status, confirmed_on=confirmed_on)

    def _record(self, draft: RuleDraft, status: str, confirmed_on: str) -> dict[str, Any]:
        name = guard.check_name(draft.name)
        if status not in STATUSES:
            raise GuardError(f"'{status}' is not a status (known: {', '.join(STATUSES)})")
        if draft.origin not in ORIGINS:
            raise GuardError(f"'{draft.origin}' is not an origin (known: {', '.join(ORIGINS)})")
        if draft.severity not in SEVERITIES:
            raise GuardError(f"'{draft.severity}' is not a severity (known: {', '.join(SEVERITIES)})")
        text = guard.clean_text(draft.rule)
        if not text:
            raise GuardError("a rule needs its text: say what to do or what never to do")
        why = guard.clean_text(draft.why)
        how = guard.clean_text(draft.how_to_apply)
        title = guard.clean_text(draft.title).replace("\n", " ") or name
        guard.refuse_echo(title, text, why, how)
        guard.refuse_unsafe(title, text, why, how, draft.original_pt, *draft.extra.values())
        if draft.incident:
            guard.refuse_unsafe(draft.incident.title, draft.incident.what_happened)

        props: dict[str, Any] = {
            "title": title,
            "status": status,
            "rule": text,
            "origin": draft.origin,
            "severity": draft.severity,
            "enforce": guard.clean_text(draft.enforce) or "none",
            "created_on": draft.created_on or self.today(),
        }
        optional = {
            "why": why,
            "how_to_apply": how,
            "confirmed_on": confirmed_on,
            "valid_until": draft.valid_until,
            "original_pt": guard.clean_text(draft.original_pt),
        }
        props.update({key: value for key, value in optional.items() if value})
        for key, value in draft.extra.items():
            if key in props or key == "name":
                raise GuardError(f"'{key}' is set by Lastro and cannot be passed as an extra field")
            props[key] = guard.clean_text(value)

        with self._session() as s:
            with s.atomic():
                if not s.write(guard.create_statement("Rule"), {"name": name, "props": props}):
                    raise GuardError(f"a rule named '{name}' already exists. Drafts never overwrite: pick another name")
                scope = (("Project", draft.projects), ("Tool", draft.tools), ("TaskKind", draft.task_kinds))
                for label, targets in scope:
                    for target in targets:
                        self._link(s, name, "APPLIES_TO", label, self._ensure(s, label, target, {"title": target}))
                if draft.family:
                    self._link(s, name, "IN_FAMILY", "Family", self._ensure(s, "Family", draft.family, {"title": draft.family}))
                if draft.incident:
                    self._link(s, name, "BORN_FROM", "Incident", self._ensure_incident(s, draft.incident))
                for anchor in draft.anchors:
                    self._link(s, name, "ANCHORED_ON", "Anchor", anchor)
                for other in draft.supersedes:
                    self._link(s, name, "SUPERSEDES", "Rule", other)
                for other in draft.conflicts_with:
                    self._link(s, name, "CONFLICTS_WITH", "Rule", other)
        return {"name": name, "status": status, "note": f"Rule/{name}.md"}

    def _ensure_incident(self, s: Session, incident: IncidentDraft) -> str:
        return self._ensure(
            s,
            "Incident",
            incident.name,
            {
                "title": incident.title or incident.name,
                "what_happened": incident.what_happened,
                "happened_on": incident.happened_on,
            },
        )

    def record_incident(self, incident: IncidentDraft) -> str:
        with self._session() as s:
            return self._ensure_incident(s, incident)

    def record_anchor(
        self, name: str, kind: str, target: str, expect: str = "exists", title: str = "", state: str = "unknown"
    ) -> str:
        """Declare something a rule depends on: a file, a tool, a version or a date.

        `state` is what is known when the anchor is written down. A vault that
        ships together with the files its anchors look at can say `ok`, so the
        first `lastro check` on a fresh clone changes no note.
        """
        if state not in ANCHOR_STATES:
            raise GuardError(f"'{state}' is not an anchor state (known: {', '.join(ANCHOR_STATES)})")
        with self._session() as s:
            return self._ensure(
                s, "Anchor", name, {"title": title or name, "kind": kind, "target": target, "expect": expect, "state": state}
            )

    def promote(self, rule: str) -> dict[str, Any]:
        """Make a rule active. Only a person calls this (see `lastro promote`).

        Rules the promoted one supersedes stop being in force, and stay in the vault.
        """
        with self._session() as s:
            rows = s.read("MATCH (r:Rule {name: $rule}) RETURN r.status AS status, r.rule AS text", {"rule": rule})
            if not rows:
                raise NotFound(f"no rule named '{rule}'")
            status, text = rows[0]["status"], rows[0]["text"]
            if status == "active":
                return {"name": rule, "status": "active", "changed": False, "superseded": []}
            if status not in ("draft", "under_review"):
                raise VaultError(f"'{rule}' is {status}: only a draft or a rule under review can be promoted")
            valid_until = s.read("MATCH (r:Rule {name: $rule}) RETURN toString(r.valid_until) AS until", {"rule": rule})[0]["until"]
            if lifecycle.is_past(valid_until, self.today()):
                raise VaultError(
                    f"'{rule}' has valid_until {valid_until}, which has passed. "
                    "Change or remove that date in the note first, then promote it"
                )
            if not (text or "").strip():
                raise VaultError(f"'{rule}' has no rule text yet. Write it in the note first")
            with s.atomic():
                s.write(
                    "MATCH (r:Rule {name: $rule}) SET r.status = 'active', r.confirmed_on = $today, r.review_reason = null",
                    {"rule": rule, "today": self.today()},
                )
                replaced = s.write(
                    "MATCH (:Rule {name: $rule})-[:SUPERSEDES]->(old:Rule) "
                    "WHERE old.status IN ['active', 'under_review'] "
                    "SET old.status = 'superseded' RETURN old.name AS name",
                    {"rule": rule},
                )
        return {"name": rule, "status": "active", "changed": True, "superseded": sorted(r["name"] for r in replaced)}

    def send_to_review(self, rule: str, reason: str) -> dict[str, Any]:
        """Take an active rule out of force until a person looks at it again."""
        reason = " ".join(guard.clean_text(reason).split())
        if not reason:
            raise GuardError("say why the rule needs a second look")
        return self._move(rule, "under_review", reason)

    def archive(self, rule: str, reason: str = "") -> dict[str, Any]:
        """Retire a rule. It stays in the vault, with its incident, and is no longer handed to agents."""
        return self._move(rule, "archived", " ".join(guard.clean_text(reason).split()))

    def _move(self, rule: str, new: str, reason: str) -> dict[str, Any]:
        with self._session() as s:
            rows = s.read("MATCH (r:Rule {name: $rule}) RETURN r.status AS status", {"rule": rule})
            if not rows:
                raise NotFound(f"no rule named '{rule}'")
            old = rows[0]["status"]
            if old == new:
                return {"name": rule, "status": new, "changed": False}
            lifecycle.check_move(rule, old, new)
            s.write(
                "MATCH (r:Rule {name: $rule}) SET r.status = $new, "
                "r.review_reason = CASE WHEN $reason = '' THEN r.review_reason ELSE $reason END",
                {"rule": rule, "new": new, "reason": reason},
            )
        return {"name": rule, "status": new, "changed": True, "was": old}

    def review_queue(self) -> dict[str, list[dict[str, Any]]]:
        """What waits for a person: drafts to promote and rules to look at again."""
        with self._session() as s:
            rows = s.read(
                "MATCH (r:Rule) WHERE r.status IN ['draft', 'under_review'] "
                "RETURN r.name AS rule, r.title AS title, r.status AS status, r.origin AS origin, "
                "r.severity AS severity, r.created_on AS created_on, r.rule AS text, r.why AS why, "
                "r.review_reason AS review_reason, r.needs_why AS needs_why, r.source AS source "
                "ORDER BY r.status, r.created_on, r.name"
            )
        return {
            "drafts": [row for row in rows if row["status"] == "draft"],
            "under_review": [row for row in rows if row["status"] == "under_review"],
        }

    # -- anchors --

    def anchors(self) -> list[dict[str, Any]]:
        """Every anchor with the rules that depend on it."""
        with self._session() as s:
            rows = s.read(
                "MATCH (a:Anchor) OPTIONAL MATCH (r:Rule)-[:ANCHORED_ON]->(a) "
                "RETURN a.name AS name, a.kind AS kind, a.target AS target, a.expect AS expect, "
                "a.state AS state, a.detail AS detail, collect(r.name) AS rules"
            )
        for row in rows:
            row["rules"] = sorted(row["rules"])
        return sorted(rows, key=lambda row: row["name"])

    def apply_anchor_states(self, results: list[dict[str, str]]) -> list[dict[str, Any]]:
        """Store what an anchor check found and demote the rules behind a broken anchor.

        `results` holds one {"name", "state", "detail"} per anchor. A rule that
        goes under review does not come back on its own when the anchor recovers.

        A person may look at a demoted rule and put it back in force while the
        anchor is still broken: "yes, it holds on the new machine too". That
        answer stands. The next check leaves the rule alone, until what the
        check finds changes again.
        """
        today = self.today()
        report = []
        with self._session() as s:
            for result in results:
                state = result["state"]
                if state not in ANCHOR_STATES:
                    raise GuardError(f"'{state}' is not an anchor state")
                detail = guard.clean_text(result.get("detail", ""))
                # Touch the note only when the verdict changed, so a routine check leaves no diff.
                changed = s.write(
                    "MATCH (a:Anchor {name: $name}) "
                    "WHERE coalesce(a.state, '') <> $state OR coalesce(a.detail, '') <> $detail "
                    "SET a.state = $state, a.checked_on = $today, "
                    "a.detail = CASE WHEN $detail = '' THEN null ELSE $detail END "
                    "RETURN a.name AS name",
                    {"name": result["name"], "state": state, "detail": detail, "today": today},
                )
                demoted: list[dict[str, Any]] = []
                if state == "broken":
                    # With nothing new found, a rule confirmed on or after the day the anchor broke
                    # was confirmed by someone who knew. A date cut to a year or a month cannot say that.
                    demoted = s.write(
                        "MATCH (r:Rule)-[:ANCHORED_ON]->(a:Anchor {name: $name}) "
                        "WHERE r.status = 'active' AND ($changed "
                        "  OR size(toString(coalesce(r.confirmed_on, ''))) < 10 "
                        "  OR toString(r.confirmed_on) < toString(coalesce(a.checked_on, $today))) "
                        "SET r.status = 'under_review', "
                        "r.review_reason = 'anchor ' + $name + ' broke on ' + toString(coalesce(a.checked_on, $today)) + ': ' + $detail "
                        "RETURN r.name AS name",
                        {"name": result["name"], "changed": bool(changed), "today": today, "detail": detail},
                    )
                report.append({**result, "demoted": sorted(row["name"] for row in demoted)})
        return report


__all__ = ["LABELS", "NotFound", "Session", "Store", "VaultBusy", "VaultChanged", "VaultError", "VaultLock"]
