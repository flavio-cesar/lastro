"""ingest: bring findings discovered by a user's agent (in any text note or source code) into a vault as drafts,
checking every quote word for word against its real file on disk.

    lastro ingest (--workspace FILE [--notebook NAME] | --vault DIR) --from FILE
                  [--root DIR] [--agent NAME] [--dry-run] [--strict] [--json]

Input is JSON Lines (one finding per line) or a JSON list, or `-` for stdin:

    {"path": "src/deploy.py", "line_start": 14, "line_end": 15,
     "quote": "NEVER run deploy.sh from a laptop; CI only",
     "statement": "Deploys go only through CI, never from a laptop.",
     "category": "rule", "authority": "agent_note", "subject": "deploy"}

Every finding is checked before anything enters the vault:
  - the file must exist on disk and be readable text (never binary, never modified);
  - `quote` must appear word for word in that file (`lastro.verify.quotes.check_quote`);
    a false or altered quote is refused (`reason: "invented"`), never written;
  - text is checked by `lastro.guard` (no hidden characters, secrets or delivery tags);
  - accepted findings are written in one transaction as `status: "draft"` linked to their
    `Source` node via `MENTIONED_IN`, and never take effect until a person approves them.

Each accepted item also reports `related` claims already in the vault (same subject or
shared content words) so potential contradictions surface immediately for the user.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from lastro import guard
from lastro.graphload.plan import node_name, title_of
from lastro.graphload.vault import VaultWriter, open_read
from lastro.protocol import brief, capture, match
from lastro.protocol.context import ProtocolError, Target
from lastro.schema.contracts import (
    AUTHORITIES,
    CATEGORY_LABEL,
    DATE_RE,
    MAX_STATEMENT_CHARS,
    claim_id,
    normalize_text,
    source_id,
)
from lastro.schema.profile import extra_relpath, load_profile
from lastro.verify.quotes import SourceText, check_quote

CATEGORIES = capture.CATEGORIES
BODY = capture.BODY
DATE_PROP = capture.DATE


def _iso_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_input(raw: str) -> list[tuple[int, Any, str | None]]:
    """Return [(input_line, obj_or_None, error_or_None), ...]. Accepts JSONL or a JSON array."""
    stripped = raw.lstrip("\ufeff").strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        try:
            data = json.loads(stripped)
        except ValueError as exc:
            return [(1, None, f"invalid JSON array: {exc}")]
        if not isinstance(data, list):
            return [(1, None, "input must be JSON Lines or a JSON array of objects")]
        return [(idx, item, None) for idx, item in enumerate(data, 1)]
    rows: list[tuple[int, Any, str | None]] = []
    for lineno, line in enumerate(raw.lstrip("\ufeff").splitlines(), 1):
        text = line.strip()
        if not text:
            continue
        try:
            rows.append((lineno, json.loads(text), None))
        except ValueError as exc:
            rows.append((lineno, None, f"invalid JSON: {exc}"))
    return rows


def _base_root(target: Target, root: str | Path | None) -> Path | None:
    if root is not None:
        resolved = Path(root).resolve()
        if not resolved.is_dir():
            raise ProtocolError(f"--root {resolved.as_posix()} is not a folder")
        return resolved
    if target.profile is not None and target.profile.is_file():
        try:
            return load_profile(target.profile).root.resolve()
        except Exception:  # noqa: BLE001
            return None
    return None


def _resolve_file(raw_path: str, search_roots: list[Path]) -> tuple[Path | None, str]:
    """Resolve `raw_path` to a real file and choose a clean notebook-relative label."""
    candidate = Path(raw_path).expanduser()
    if candidate.is_absolute():
        real = candidate.resolve()
        for base in search_roots:
            try:
                rel = real.relative_to(base).as_posix()
                return (real if real.is_file() else None), rel
            except ValueError:
                continue
        return (real if real.is_file() else None), extra_relpath(real)

    clean_rel = raw_path.replace("\\", "/").lstrip("./")
    for base in search_roots:
        real = (base / raw_path).resolve()
        if real.is_file():
            try:
                rel = real.relative_to(base).as_posix()
            except ValueError:
                rel = extra_relpath(real)
            return real, rel
    fallback = (Path.cwd() / raw_path).resolve()
    if fallback.is_file():
        return fallback, clean_rel or extra_relpath(fallback)
    return None, clean_rel or raw_path


class _FileCache:
    """Read and hash each referenced source file at most once."""

    def __init__(self) -> None:
        self._items: dict[Path, tuple[SourceText, str, str] | tuple[str, str]] = {}

    def load(self, path: Path) -> tuple[SourceText, str, str] | tuple[str, str]:
        if path in self._items:
            return self._items[path]
        try:
            data = path.read_bytes()
        except OSError as exc:
            err = ("source_missing", f"{path.as_posix()} cannot be read: {exc.strerror or exc}")
            self._items[path] = err
            return err
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            if b"\x00" in data:
                err = ("binary", f"{path.as_posix()} is binary, not a text file")
                self._items[path] = err
                return err
            text = data.decode("utf-8", errors="replace")
        text = text.lstrip("\ufeff")
        loaded = (SourceText(text), hashlib.sha256(data).hexdigest(), _iso_mtime(path))
        self._items[path] = loaded
        return loaded


def _string_tuple(value: Any, field: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value.strip(),) if value.strip() else ()
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return tuple(v.strip() for v in value if v.strip())
    raise ProtocolError(f"{field} must be a list of strings")


def _source_kind(relpath: str) -> str:
    suffix = Path(relpath).suffix.casefold()
    if suffix in (".md", ".markdown", ".txt", ".rst", ".org", ".adoc"):
        return "other"
    return "other"


def ingest(
    target: Target,
    raw: str,
    root: str | Path | None = None,
    default_agent: str = "agent",
    dry_run: bool = False,
    today: str | None = None,
) -> dict[str, Any]:
    """Validate, verify every quote on disk and write accepted findings as drafts in one transaction."""
    rows = _parse_input(raw)
    today = today or date.today().isoformat()
    base = _base_root(target, root)
    search_roots = [base] if base is not None else []
    notebook = match.read_notebook(target.vault) if target.loaded else None
    empty = match.Notebook(target.notebook, [], {"Tool": {}, "TaskKind": {}, "Project": {}}, [], set(), [])
    existing_sources: list[dict[str, Any]] = []
    if target.loaded:
        with open_read(target.vault) as session:
            existing_sources = session.read("MATCH (s:Source) RETURN s.name AS name, s.path AS path")

    existing_keys: dict[str, str] = {}
    taken_names: set[str] = set()
    if notebook is not None:
        for claim in notebook.claims:
            taken_names.add(claim.name)
            if claim.quote:
                existing_keys[normalize_text(claim.quote)] = claim.name
            existing_keys[normalize_text(claim.text)] = claim.name

    cache = _FileCache()
    accepted: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    to_write: list[dict[str, Any]] = []
    sources_to_merge: dict[str, dict[str, Any]] = {}
    batch_keys: dict[str, str] = {}

    def refuse(lineno: int, reason: str, detail: str, item: Any = None) -> None:
        entry: dict[str, Any] = {"input_line": lineno, "reason": reason, "detail": detail}
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            entry["path"] = item["path"]
        rejected.append(entry)

    for lineno, item, parse_error in rows:
        if parse_error:
            refuse(lineno, "invalid_json", parse_error)
            continue
        if not isinstance(item, dict):
            refuse(lineno, "invalid_record", "each finding must be a JSON object")
            continue
        raw_path = item.get("path")
        raw_quote = item.get("quote")
        raw_statement = item.get("statement") or item.get("text")
        line_start = item.get("line_start")
        line_end = item.get("line_end", line_start)
        if not isinstance(raw_path, str) or not raw_path.strip():
            refuse(lineno, "invalid_record", "path is missing", item)
            continue
        if isinstance(line_start, bool) or not isinstance(line_start, int) or line_start < 1:
            refuse(lineno, "invalid_record", "line_start must be a whole number >= 1", item)
            continue
        if isinstance(line_end, bool) or not isinstance(line_end, int) or line_end < line_start:
            refuse(lineno, "invalid_record", "line_end must be >= line_start", item)
            continue
        if not isinstance(raw_quote, str) or not raw_quote.strip():
            refuse(lineno, "invalid_record", "quote is missing", item)
            continue
        if not isinstance(raw_statement, str) or not raw_statement.strip():
            refuse(lineno, "invalid_record", "statement is missing", item)
            continue
        category = str(item.get("category") or "rule").strip().lower()
        if category not in CATEGORIES:
            refuse(lineno, "invalid_record", f"category must be one of {', '.join(CATEGORIES)}", item)
            continue
        authority = str(item.get("authority") or "agent_note").strip()
        if authority not in AUTHORITIES:
            refuse(lineno, "invalid_record", f"authority must be one of {', '.join(AUTHORITIES)}", item)
            continue
        item_date = item.get("date")
        if item_date is not None and (not isinstance(item_date, str) or not DATE_RE.match(item_date)):
            refuse(lineno, "invalid_record", "date must be YYYY-MM-DD or null", item)
            continue
        try:
            statement = capture._clean(raw_statement)
            clean_quote = guard.clean_text(raw_quote)
            guard.refuse_unsafe(clean_quote)
            guard.refuse_echo(clean_quote)
            agent = " ".join(str(item.get("agent") or default_agent or "agent").split())[:60] or "agent"
            guard.refuse_unsafe(agent)
            title = item.get("title")
            if title is not None:
                title = guard.clean_text(str(title))[:100]
                guard.refuse_unsafe(title)
            projects = _string_tuple(item.get("projects"), "projects")
            tools = _string_tuple(item.get("tools"), "tools")
            task_kinds = _string_tuple(item.get("task_kinds"), "task_kinds")
        except (guard.GuardError, ProtocolError) as exc:
            refuse(lineno, "unsafe_or_invalid", str(exc), item)
            continue

        real, relpath = _resolve_file(raw_path.strip(), search_roots)
        if real is None:
            refuse(lineno, "source_missing", f"{raw_path} does not exist on disk", item)
            continue
        loaded = cache.load(real)
        if len(loaded) == 2:
            refuse(lineno, loaded[0], loaded[1], item)
            continue
        source_text, sha, mtime = loaded
        quote_check = check_quote({"line_start": line_start, "line_end": line_end, "quote": clean_quote}, source_text)
        if not quote_check.ok:
            refuse(lineno, "invented", quote_check.reason or "the quote is not in the source", item)
            continue

        matched_quote = quote_check.quote or normalize_text(clean_quote)
        actual_start, actual_end = quote_check.lines or (line_start, line_end)
        stmt_key = normalize_text(statement)
        quote_key = normalize_text(matched_quote)
        dup_name = (
            existing_keys.get(quote_key)
            or existing_keys.get(stmt_key)
            or batch_keys.get(quote_key)
            or batch_keys.get(stmt_key)
        )
        if dup_name is not None:
            duplicates.append({
                "input_line": lineno, "path": relpath, "lines": [actual_start, actual_end],
                "existing": dup_name, "statement": statement,
            })
            continue

        source_row = capture._source_of(existing_sources, relpath)
        if source_row is not None:
            src_name = source_row["name"]
            src_path = source_row["path"]
        else:
            src_name = source_id(target.notebook, relpath)
            src_path = f"{target.notebook}/{relpath}"
            sources_to_merge[src_name] = {
                "path": src_path, "sha256": sha, "layer": "T2", "kind": _source_kind(relpath),
                "read_mode": "on_demand", "weight_class": "heavy", "notebook": target.notebook, "mtime": mtime,
            }

        subject_raw = item.get("subject")
        subject_slug = (guard.slugify(str(subject_raw))[:60].strip("-") or None) if subject_raw else None
        label = CATEGORY_LABEL[category]
        ident = claim_id(src_name, matched_quote)
        name, size = node_name(subject_slug or statement, ident, category), 6
        while name in taken_names and size < 12:
            size += 2
            name = node_name(subject_slug or statement, ident, category, size)
        guard.check_name(name)
        taken_names.add(name)
        batch_keys[quote_key] = name
        batch_keys[stmt_key] = name

        props: dict[str, Any] = {
            "title": title or title_of(statement),
            BODY[label]: statement,
            "status": "draft",
            "authority": authority,
            "notebook": target.notebook,
            "subject": subject_slug,
            "quote": matched_quote[:MAX_STATEMENT_CHARS],
            "extracted_by": f"ingest:{agent}",
            DATE_PROP[label]: item_date or today,
        }
        if label == "Memory":
            props.update(agent_origin=agent, about=subject_slug, first_seen=item_date or today)
        if label == "State":
            props["stale"] = "no"
        props = {k: v for k, v in props.items() if v is not None}

        scope_rows: list[tuple[str, str, dict[str, Any] | None]] = []
        for values, scope_label in ((projects, "Project"), (tools, "Tool"), (task_kinds, "TaskKind")):
            for value in values:
                if label == "State" and scope_label != "Project":
                    continue
                resolved, known = match.resolve_scope(value, scope_label, notebook or empty)
                if not resolved:
                    continue
                guard.check_name(resolved)
                scope_rows.append((scope_label, resolved, None if known else {"title": guard.clean_text(value)[:100]}))

        rel_hits = capture.related(statement, subject_slug, notebook, exclude=name) if notebook is not None else []
        to_write.append({
            "name": name, "label": label, "props": props, "src_name": src_name, "src_path": src_path,
            "line_start": actual_start, "line_end": actual_end, "quote": matched_quote[:MAX_STATEMENT_CHARS],
            "scope_rows": scope_rows,
        })
        accepted.append({
            "input_line": lineno, "name": name, "label": label, "status": "draft",
            "path": relpath, "lines": [actual_start, actual_end],
            "line_fix": list(quote_check.line_fix) if quote_check.line_fix else None,
            "markdown_relaxed": quote_check.markdown_relaxed,
            "statement": statement, "related": rel_hits,
        })

    if to_write and not dry_run:
        writer = VaultWriter(target.vault)
        with writer.session() as session:
            if sources_to_merge:
                session.merge_nodes("Source", sorted(sources_to_merge.items()))
            for row in to_write:
                session.merge_nodes(row["label"], [(row["name"], row["props"])])
                session.link("MENTIONED_IN", row["label"], "Source", [(row["name"], row["src_name"], {
                    "line_start": row["line_start"], "line_end": row["line_end"],
                    "quote": row["quote"], "copy_state": "current",
                })], key=("line_start",))
                for scope_label, scope_name, new_props in row["scope_rows"]:
                    session.merge_nodes(scope_label, [(scope_name, new_props or {})])
                    session.link("APPLIES_TO", row["label"], scope_label, [(row["name"], scope_name, {})])
        brief.write_brief_file(target, today=today)

    return {
        "notebook": target.notebook,
        "dry_run": dry_run,
        "total": len(rows),
        "accepted": accepted,
        "duplicates": duplicates,
        "rejected": rejected,
        "counts": {
            "accepted": len(accepted),
            "duplicates": len(duplicates),
            "rejected": len(rejected),
            "with_related": sum(1 for a in accepted if a["related"]),
        },
    }


def short_text(result: dict[str, Any]) -> str:
    c = result["counts"]
    prefix = "dry run (nothing written): " if result["dry_run"] else ""
    lines = [
        f"{prefix}ingest into '{result['notebook']}': {c['accepted']} accepted as draft, "
        f"{c['duplicates']} duplicate(s), {c['rejected']} refused"
    ]
    for item in result["accepted"]:
        where = f"{item['path']}:{item['lines'][0]}"
        fix = f" (lines fixed to {item['line_fix'][0]}-{item['line_fix'][1]})" if item["line_fix"] else ""
        lines.append(f"  + `{item['name']}` ({item['label']}, draft)  {where}{fix}")
        for rel in item["related"]:
            lines.append(f"      may touch `{rel['name']}` ({rel['status']}, {rel['similarity']}): {rel['text']}")
    for item in result["duplicates"]:
        lines.append(f"  = line {item['input_line']}: already in vault as `{item['existing']}` ({item['path']}:{item['lines'][0]})")
    for item in result["rejected"]:
        where = f" ({item['path']})" if item.get("path") else ""
        lines.append(f"  x line {item['input_line']}{where}: [{item['reason']}] {item['detail']}")
    if result["accepted"] and not result["dry_run"]:
        lines.append("Drafts are never in force on their own. Run `lastro audit-review` or review them before approving.")
    return "\n".join(lines)
