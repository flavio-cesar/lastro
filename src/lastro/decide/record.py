"""`lastro decide`: write a person's answer on an item of the decision queue. No notebook file changes.

The answer lands on the `Resolution` node of every vault that holds the item
(a global item is loaded in every vault), in one transaction per vault:
`status`, `decided_by`, `decided_on` and `reason`. Then one `decision` line goes
to the decisions log beside each of those vaults, with the edited text when
the answer is `--edit` (the vault has no field for it; `apply` reads it there).

What an answer may do:

    approve, invert   the proposal, or its other side: a duplicate cannot be inverted. Where Lastro
                      proposes no winner ("<a> or <b>"), the person picks one: approve means <a>
                      holds, invert means <b> holds (the same "winner over loser" as a proposal)
    edit              the text the person wants written instead of the proposal; not on a duplicate,
                      and not on an item with no winner, where there is no losing line to write it in
    keep_both, defer, refuse
                      always
    anything          never on an item already applied: revert its commit instead

`approve_duplicates` approves every open duplicate of the vaults at once, and
only with `yes`: without it, it lists them and writes nothing.
"""

from __future__ import annotations

import getpass
from datetime import date
from typing import Any

from lastro import guard
from lastro.decide import ANSWERS, OPEN, DecideError, Vault, Where, append_log, item_name, now, read_log
from lastro.graphload.vault import VaultWriter, open_read
from lastro.guard import GuardError
from lastro.schema.contracts import DATE_RE, MAX_STATEMENT_CHARS, MAX_WHY_CHARS, RESOLUTION_SPEC

ITEM_QUERY = (
    "MATCH (q:Resolution {name: $name}) "
    "RETURN q.name AS name, q.kind AS kind, q.status AS status, q.priority AS priority, q.title AS title, "
    "q.proposal AS proposal, q.notebook AS notebook, q.decided_by AS decided_by, q.decided_on AS decided_on"
)
DUPLICATES_QUERY = (
    f"MATCH (q:Resolution) WHERE q.kind = 'duplicate' AND q.status IN {list(OPEN)} "
    "RETURN q.name AS name, q.kind AS kind, q.status AS status, q.priority AS priority, q.title AS title, "
    "q.proposal AS proposal, q.notebook AS notebook ORDER BY q.name"
)


def has_winner(title: str | None) -> bool | None:
    """True for "<winner> over <loser>", False for "<a> or <b>", None for one name (an item about one claim)."""
    if title and " over " in title:
        return True
    if title and " or " in title:
        return False
    return None


def _one_line(value: str | None, what: str, limit: int) -> str | None:
    if value is None:
        return None
    text = " ".join(guard.clean_text(value).split())
    if not text:
        return None
    try:
        guard.refuse_unsafe(text)
    except GuardError as exc:
        raise DecideError(f"{what}: {exc}") from exc
    if len(text) > limit:
        raise DecideError(f"{what} has {len(text)} characters; keep it to {limit}")
    return text


def who(by: str | None, where: Where) -> str:
    """--by, else the owner the workspace names, else the user logged in."""
    name = by or (where.workspace.reader_context.get("owner") if where.workspace else None) or getpass.getuser()
    name = _one_line(name, "--by", 80)
    if not name:
        raise DecideError("say who decides: --by NAME")
    return name


def _today(today: str | None) -> str:
    value = today or date.today().isoformat()
    if not DATE_RE.match(value):
        raise DecideError(f"--today must be YYYY-MM-DD, got '{value}'")
    return value


def _check_fields(by: str, on: str, reason: str | None) -> None:
    for field, value in (("decided_by", by), ("decided_on", on), ("reason", reason)):
        problem = RESOLUTION_SPEC[field][1](value)
        if problem:
            raise DecideError(f"{field} {problem}")


def find(vaults: list[Vault], name: str) -> list[tuple[Vault, dict[str, Any]]]:
    found = []
    for vault in vaults:
        with open_read(vault.path) as session:
            rows = session.read(ITEM_QUERY, {"name": name})
        if rows:
            found.append((vault, rows[0]))
    return found


def applied_commit(vaults: list[Vault], name: str) -> str | None:
    for vault in vaults:
        for event in reversed(read_log(vault.log)):
            if event.get("kind") == "applied" and event.get("item") == name:
                return event.get("commit")
    return None


def refusal(row: dict[str, Any], answer: str, vaults: list[Vault]) -> str | None:
    """Why this answer cannot be given to this item, or None."""
    name, kind, status = row["name"], row.get("kind"), row.get("status")
    if status == "applied":
        commit = applied_commit(vaults, name)
        undo = f"; to undo it, revert its commit (git revert {commit[:12]})" if commit else ""
        return f"{name} is already applied{undo}"
    if kind == "duplicate" and answer in ("invert", "edit"):
        return f"{name} is an identical copy: there is no other side to invert and no text to edit (approve, keep both, defer or refuse)"
    if has_winner(row.get("title")) is False and answer == "edit":
        return (f"Lastro proposes no winner for {name} (two laws, or a tie): there is no losing line to write a text in; "
                "pick one with --approve (the first holds) or --invert (the second holds), or answer --keep-both, "
                "--defer or --refuse, or change the file yourself")
    return None


def _write(vault: Vault, rows: list[tuple[str, dict[str, Any]]]) -> None:
    writer = VaultWriter(vault.path)
    with writer.session() as session:
        names = [name for name, _ in rows]
        there = {r["name"] for r in session.read("MATCH (q:Resolution) WHERE q.name IN $names RETURN q.name AS name", {"names": names})}
        missing = sorted(set(names) - there)
        if missing:
            raise DecideError(f"{vault.path}: no item {', '.join(missing)} (the vault changed while deciding)")
        session.merge_nodes("Resolution", rows)


def decide(where: Where, item: str, answer: str, text: str | None = None, reason: str | None = None,
           by: str | None = None, today: str | None = None) -> dict[str, Any]:
    """Record one answer on one item. Returns what was written."""
    if answer not in ANSWERS:
        raise DecideError(f"unknown answer '{answer}' (use {', '.join(ANSWERS)})")
    name = item_name(item)
    status = ANSWERS[answer]
    text = _one_line(text, "--edit", MAX_STATEMENT_CHARS)
    if answer == "edit" and not text:
        raise DecideError("--edit needs the text to write instead of the proposal")
    if answer != "edit" and text:
        raise DecideError("only --edit takes a text")
    reason = _one_line(reason, "--reason", MAX_WHY_CHARS)
    person = who(by, where)
    on = _today(today)
    _check_fields(person, on, reason)
    found = find(where.vaults, name)
    if not found:
        raise DecideError(f"no item {name} in {', '.join(v.path.as_posix() for v in where.vaults)}")
    for _, row in found:
        problem = refusal(row, answer, where.vaults)
        if problem:
            raise DecideError(problem)
    props = {"status": status, "decided_by": person, "decided_on": on, "reason": reason}
    row = found[0][1]
    for vault, current in found:
        _write(vault, [(name, props)])
        append_log(vault.log, {
            "kind": "decision", "item": name, "notebook": current.get("notebook"), "vault": vault.path.as_posix(),
            "status": status, "previous": current.get("status"), "decided_by": person, "decided_on": on,
            "reason": reason, "text": text, "resolution_kind": current.get("kind"), "at": now(),
        })
    return {
        "item": name, "status": status, "previous": row.get("status"), "kind": row.get("kind"),
        "priority": row.get("priority"), "notebook": row.get("notebook"), "proposal": row.get("proposal"),
        "decided_by": person, "decided_on": on, "reason": reason, "text": text,
        "vaults": [v.path.as_posix() for v, _ in found], "logs": [v.log.as_posix() for v, _ in found],
    }


def open_duplicates(where: Where) -> list[dict[str, Any]]:
    """Every open or deferred duplicate of the vaults, once each, with the vaults that hold it."""
    by_name: dict[str, dict[str, Any]] = {}
    for vault in where.vaults:
        with open_read(vault.path) as session:
            rows = session.read(DUPLICATES_QUERY)
        for row in rows:
            entry = by_name.setdefault(row["name"], {**row, "vaults": []})
            entry["vaults"].append(vault)
    return [by_name[name] for name in sorted(by_name)]


def approve_duplicates(where: Where, yes: bool = False, reason: str | None = None, by: str | None = None,
                       today: str | None = None) -> dict[str, Any]:
    """Approve every open duplicate at once, with the list in view. Without `yes`, only the list."""
    reason = _one_line(reason, "--reason", MAX_WHY_CHARS)
    person = who(by, where)
    on = _today(today)
    _check_fields(person, on, reason)
    items = open_duplicates(where)
    listed = [{"item": i["name"], "notebook": i.get("notebook"), "status": i.get("status"), "proposal": i.get("proposal"),
               "vaults": [v.path.as_posix() for v in i["vaults"]]} for i in items]
    result = {"items": listed, "count": len(listed), "written": False, "decided_by": person, "decided_on": on, "reason": reason}
    if not yes or not items:
        return result
    props = {"status": "approved", "decided_by": person, "decided_on": on, "reason": reason}
    for vault in where.vaults:
        mine = [i for i in items if vault in i["vaults"]]
        if not mine:
            continue
        _write(vault, [(i["name"], props) for i in mine])
        for i in mine:
            append_log(vault.log, {
                "kind": "decision", "item": i["name"], "notebook": i.get("notebook"), "vault": vault.path.as_posix(),
                "status": "approved", "previous": i.get("status"), "decided_by": person, "decided_on": on,
                "reason": reason, "text": None, "resolution_kind": "duplicate", "batch": True, "at": now(),
            })
    result["written"] = True
    return result


def short_text(result: dict[str, Any]) -> str:
    lines = [f"{result['item']} ({result.get('notebook')}, {result.get('priority')}, {result.get('kind')}): "
             f"{result['status']} by {result['decided_by']} on {result['decided_on']} (was {result.get('previous')})"]
    if result.get("proposal"):
        lines.append(f"  proposal: {result['proposal']}")
    if result.get("text"):
        lines.append(f"  text to write instead: {result['text']}")
    if result.get("reason"):
        lines.append(f"  why: {result['reason']}")
    lines.append(f"  written to {len(result['vaults'])} vault(s) and to {', '.join(result['logs'])}; no notebook file was touched")
    if result["status"] in ("approved", "inverted", "edited"):
        lines.append(f"  next: lastro apply --item {result['item']} shows the change in the file; add --write to write it")
    return "\n".join(lines)


def duplicates_text(result: dict[str, Any]) -> str:
    if not result["items"]:
        return "no open duplicate to approve"
    lines = [f"{result['count']} open duplicate(s):"]
    for item in result["items"]:
        lines.append(f"  {item['item']} ({item['notebook']}): {item['proposal']}")
    if result["written"]:
        lines.append(f"approved all {result['count']} by {result['decided_by']} on {result['decided_on']}; no notebook file was touched")
    else:
        lines.append("nothing was written: read the list and repeat with --yes to approve them all")
    return "\n".join(lines)
