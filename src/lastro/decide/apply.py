"""`lastro apply`: the text change each decided item makes in its source file, as a diff; written only with --write.

It takes the items the vaults say are `approved`, `inverted` or `edited` (not
`applied`), and the round they came from: `--resolutions` (the queue of
`lastro resolve`, for the two claims, the winner and the seal line),
`--claims` (the unified claims of `lastro pairs`, for each claim's file,
lines, quote and date) and `--inventory` (each file's absolute path and the
sha256 the claim was read in).

What each kind of item does to the text (markers in the language of the
notebook's profile; nothing is ever deleted):

    superseded_cited, from a stale seal (`pair` = seal:<source>:<line>)
        the seal line (the line or the section heading that still reads as a rule in force) gets
        " #revogada (<date> · ver <file:line>)" / " #revoked (<date> · see <file:line>)": the date and the
        place of the claim that revoked it first (the winner of another item over the same claim, see
        `revoker`), or the date of the decision when there is none. Inverted: the revocation does not hold, nothing changes.
    superseded_cited, conflict, undated (a pair with a winner)
        the losing line gets " #substituida (<date> · ver <file:line>)" / " #superseded (...)", with
        the winner's date and place. Inverted: the other side is marked, with the date of the decision.
    conflict with no winner ("<a> or <b>": two laws, or a tie), where the person picked a side
        approved: <a> holds and <b>'s line is marked as above; inverted: <b> holds and <a>'s line is
        marked; the place is the side that holds, the date is the decision's (neither side had
        precedence before it). Edited is refused: there is no losing line to write the text in.
        When the losing line tells an agent to read or consult something (ler, reler, consultar, read,
        open), the reading is redirected too: right below it goes "→ Ler no lugar: <the winner, short>
        (ver <file:line> · decidido em <date>)" / "→ Read instead: ...".
    any item approved whose proposal says the notes already settle it ("Already written in the notes" /
        "Já está escrito nas notas", see `pairs.queue`): nothing changes
    stale_copy
        the old sentence is replaced by the newer wording when it is written once, as is, on one line;
        otherwise the line is marked as superseded and the newer wording goes on a new line below it
    newer_memory
        the owner's newer words go on a new line right below the old one in the law file, with the date
        and the source: "Atualizado em <date>: <text> (fonte: <file:line>)". Inverted: the law holds,
        nothing changes (the memory is not a notebook file).
    duplicate
        nothing: the copy stays recorded as a mention
    edited
        the person's text instead of the proposal: in place of the old sentence (or below the marked
        line), with "(atualizado em <date> · ver <file:line>)" / "(updated on ...)" at the end of the line; as the
        seal's marker; or as the newer words of a newer_memory item. This is how a person redirects a
        reading in words of their own ("reler o filtro de verdade ...").

The tags (#revogada, #substituida, #revoked, #superseded) are fixed: any Markdown editor shows them as
tags, and the next reading takes the line as out of force (`pairs.seals` and the verifier know them).

Before anything is written, and in a dry run too, an item is refused when:

    the file is not a file of the notebook the inventory gives it, in the workspace (an agent's own
    memory never is); it is gone or not UTF-8 text
    its sha256 is not the one the claim was read in, nor one Lastro itself wrote since (the decisions
    log keeps those): "the file changed since it was read; read it again"
    the quote is no longer on its lines (`normalize_text`, or the same once Markdown is set aside)
    the file is in a git repository that does not track it, or it has changes git has not committed

A dry run (the default) lists every item: the diff, what it would refuse and
why. A refused item whose quote is still in place shows its diff as a preview.
With --write, each item that passes is written, committed alone when its file
is in a git repository (`Lastro <item>: <what changed>`, the repository's own
author, no trailer), logged, and marked `applied` in every vault that holds
it. An item with nothing to change is marked `applied` too, with no commit.
If the commit fails, the file gets its old bytes back.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from lastro.decide import APPLIABLE, DecideError, Vault, Where, append_log, events_of, item_name, notebook_file, now
from lastro.decide import edits, gitops
from lastro.decide.edits import Op
from lastro.graphload.vault import VaultWriter, open_read
from lastro.pairs import PairsError
from lastro.pairs.claims import LEVEL_RANK, claim_view, read_jsonl
from lastro.pairs.queue import READS_IN_FORCE, TEMPLATES, file_label, short_quote
from lastro.pairs.seals import has_revocation_tag
from lastro.pairs.text import plain
from lastro.schema.contracts import PRIORITIES

DECIDED_QUERY = (
    f"MATCH (q:Resolution) WHERE q.status IN {list(APPLIABLE) + ['applied']} "
    "RETURN q.name AS name, q.status AS status, q.kind AS kind, q.priority AS priority, q.notebook AS notebook, "
    "q.title AS title, q.proposal AS proposal, q.decided_by AS decided_by, q.decided_on AS decided_on, q.reason AS reason"
)
STATUS_QUERY = "MATCH (q:Resolution {name: $name}) RETURN q.status AS status"

WORDS: dict[str, dict[str, str]] = {
    "en": {
        "revoked": " #revoked ({date} · see {ref})",
        "revoked_noref": " #revoked ({date})",
        "superseded": " #superseded ({date} · see {ref})",
        "redirect": "→ Read instead: {text} (see {ref} · decided on {date})",
        "note": " (updated on {date} · see {ref})",
        "updated": "Updated on {date}: {text} (source: {ref})",
        "decided_by": "decided by {by}",
        "edited_mark": " ({text})",
        "do_revoked": "mark line {line} of {file} as revoked",
        "do_superseded": "mark line {line} of {file} as superseded",
        "do_replace": "replace the old wording on line {line} of {file}",
        "do_insert": "add the newer wording below line {line} of {file}",
        "do_edited_mark": "mark line {line} of {file} with the decided text",
        "do_mark_insert": "mark line {line} of {file} as superseded and add the new wording below it",
        "do_redirect": "mark line {line} of {file} as superseded and point to the new reading right below it",
        "duplicate": "identical copy: nothing changes in the text (it stays recorded as a mention)",
        "settled": "already written in the notes: nothing to change",
        "seal_inverted": "the revocation does not hold: the text stays as it is",
        "memory_inverted": "the law holds: nothing changes in the law",
        "already_marked": "line {line} of {file} already carries Lastro's mark: nothing to change",
        "changed": "the file changed since it was read; read it again",
        "quote_gone": "the quote is no longer on line {line}",
        "line_gone": "line {line} is not in the file any more",
        "dirty": "the file has changes git has not committed; commit or discard them first",
        "untracked": "git does not track the file; commit it first",
        "outside": "the file is not inside a notebook of the workspace",
        "missing": "the file is not there any more",
        "unreadable": "the file cannot be read as UTF-8 text",
        "excluded": "the inventory left the file out ({why})",
        "not_in_round": "the item is not in the round files given (--resolutions)",
        "claim_unknown": "claim {claim} is not in --claims",
        "source_unknown": "source {source} is not in --inventory",
        "no_winner": "the item has no winner: there is no losing line to write the text in (pick a side instead)",
        "no_text": "the item was edited, but its text is not in the decisions log",
        "commit_failed": "the commit failed ({detail}); the file is back as it was",
        "git_failed": "git cannot check the file ({detail})",
    },
    "pt": {
        "revoked": " #revogada ({date} · ver {ref})",
        "revoked_noref": " #revogada ({date})",
        "superseded": " #substituida ({date} · ver {ref})",
        "redirect": "→ Ler no lugar: {text} (ver {ref} · decidido em {date})",
        "note": " (atualizado em {date} · ver {ref})",
        "updated": "Atualizado em {date}: {text} (fonte: {ref})",
        "decided_by": "decisão de {by}",
        "edited_mark": " ({text})",
        "do_revoked": "marca como revogada a linha {line} de {file}",
        "do_superseded": "marca como substituída a linha {line} de {file}",
        "do_replace": "troca o texto antigo pelo novo na linha {line} de {file}",
        "do_insert": "acrescenta a fala nova abaixo da linha {line} de {file}",
        "do_edited_mark": "marca a linha {line} de {file} com o texto decidido",
        "do_mark_insert": "marca como substituída a linha {line} de {file} e acrescenta o texto novo abaixo",
        "do_redirect": "marca como substituída a linha {line} de {file} e aponta a leitura nova logo abaixo",
        "duplicate": "cópia igual: nada muda no texto (fica registrada como menção)",
        "settled": "já está escrito nas notas: nada a mudar",
        "seal_inverted": "a revogação não vale: o texto fica como está",
        "memory_inverted": "a lei vale: nada muda na lei",
        "already_marked": "a linha {line} de {file} já tem a marca do Lastro: nada a mudar",
        "changed": "o arquivo mudou desde a leitura; leia de novo",
        "quote_gone": "a citação não está mais na linha {line}",
        "line_gone": "a linha {line} não está mais no arquivo",
        "dirty": "o arquivo tem mudanças que o git não registrou; faça o commit ou descarte antes",
        "untracked": "o git não acompanha o arquivo; faça o commit dele antes",
        "outside": "o arquivo não está dentro de um caderno do workspace",
        "missing": "o arquivo não existe mais",
        "unreadable": "o arquivo não se lê como texto UTF-8",
        "excluded": "o inventário deixou o arquivo de fora ({why})",
        "not_in_round": "o item não está nos arquivos da rodada (--resolutions)",
        "claim_unknown": "a afirmação {claim} não está em --claims",
        "source_unknown": "a fonte {source} não está em --inventory",
        "no_winner": "o item não tem vencedor: não há linha perdedora onde escrever o texto (escolha um lado)",
        "no_text": "o item foi editado, mas o texto não está no registro de decisões",
        "commit_failed": "o commit falhou ({detail}); o arquivo voltou ao que era",
        "git_failed": "o git não consegue conferir o arquivo ({detail})",
    },
}
# a line that holds a revocation tag (#revogada, #substituida, #revoked, #superseded) is already marked; so is
# one with the markers of the first version of `apply`
OLD_MARKS = ("(REVOKED on ", "(SUPERSEDED on ", "(REVOGADA em ", "(SUBSTITUÍDA em ")
# an instruction to read or consult something: when it is replaced, `apply` points to the new reading
_READING = re.compile(r"\b(?:re)?(?:ler|leia|leiam|lido|lida)\b|\bconsult(?:ar|e|em|a|ando)?\b|\babr(?:ir|a)\b"
                      r"|\b(?:re-?)?read(?:s|ing)?\b|\bopen\b")
SETTLED = tuple(TEMPLATES[lang]["settled"].split("{")[0] for lang in TEMPLATES)
PRIORITY_ORDER = {name: i for i, name in enumerate(PRIORITIES)}


def reading_instruction(quote: str) -> bool:
    """The claim tells an agent to read, re-read or consult something (ler, reler, consultar, read, open...)."""
    return bool(_READING.search(plain(quote)))


def already_marked(line: str) -> bool:
    return has_revocation_tag(line) or any(mark in line for mark in OLD_MARKS)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def one_line(text: str) -> str:
    return " ".join(text.split())


# --- the round ------------------------------------------------------------------------------


@dataclass
class Round:
    resolutions: dict[str, dict[str, Any]]
    views: dict[str, dict[str, Any]]  # claim id, or an id it absorbed -> its view
    sources: dict[str, dict[str, Any]]  # source id -> inventory record


def _records(path: str | Path) -> list[Any]:
    try:
        return [record for _, record, problem in read_jsonl(Path(path)) if problem is None]
    except PairsError as exc:
        raise DecideError(str(exc)) from exc


def read_round(resolutions: str | Path, claims: str | Path, inventory: str | Path) -> Round:
    found: dict[str, dict[str, Any]] = {}
    for record in _records(resolutions):
        if isinstance(record, dict) and record.get("kind") == "resolution" and isinstance(record.get("id"), str):
            found[item_name(record["id"])] = record
    views: dict[str, dict[str, Any]] = {}
    for item in _records(claims):
        if not isinstance(item, dict) or "claim_id" not in item or "route" not in item:
            continue
        try:
            view = claim_view(item)
        except (KeyError, TypeError, ValueError):
            continue
        views[item["claim_id"]] = view
        for absorbed in item.get("merged_ids") or ():
            views.setdefault(absorbed, view)
    sources = {r["id"]: r for r in _records(inventory) if isinstance(r, dict) and r.get("kind") == "source" and "id" in r}
    return Round(found, views, sources)


def revoker(claim: str, rnd: Round) -> dict[str, Any] | None:
    """The claim that took this one out of force: the winner of another item over it.

    The first revocation is the one that counts: in force, dated, the earliest date; then the one written in
    the same file, then the higher level (law before memory), then the first line. A later memory that
    repeats the revocation in the owner's words does not move the date.
    """
    target = rnd.views[claim]["id"]
    found = {}
    for record in rnd.resolutions.values():
        if not record.get("winner") or str(record.get("pair", "")).startswith("seal:"):
            continue
        winner = rnd.views.get(record[record["winner"]])
        loser = rnd.views.get(record["b"] if record["winner"] == "a" else record["a"])
        if winner and loser and loser["id"] == target and winner["id"] != target:
            found[winner["id"]] = winner
    if not found:
        return None
    source = rnd.views[claim]["source"]
    return min(found.values(), key=lambda v: (v["status"] not in READS_IN_FORCE, not v.get("date"), v.get("date") or "",
                                               v["source"] != source, -LEVEL_RANK.get(v["level"], 0), v["lines"][0], v["id"]))


# --- one item ------------------------------------------------------------------------------


@dataclass
class Intent:
    """What an item wants in its file, before the file is read."""

    kind: str  # mark | insert | replace
    line: int  # mark: the line; insert: the line it goes below; replace: the last line of the old sentence
    text: str  # marker, new line, or new words
    action: str  # key of WORDS for what it does
    first: int = 0  # replace: the first line of the old sentence
    old: str = ""  # replace: the old sentence
    fallback: str = ""  # replace: the marker when the old sentence is not written as is
    below: str = ""  # redirect: the line that points to the new reading
    note: str = ""  # replace with a person's text: what goes at the end of the line (date and place)


@dataclass
class Plan:
    item: str
    status: str
    row: dict[str, Any]
    vaults: list[Vault]
    lang: str = "en"
    kind: str | None = None
    action: str = ""
    nothing: bool = False
    refused: list[str] = field(default_factory=list)
    source: str | None = None
    claim: dict[str, Any] | None = None  # the claim whose quote must still be in place
    intent: Intent | None = None
    file: Path | None = None
    label: str = ""
    line: int | None = None
    ops: list[Op] = field(default_factory=list)
    diff: str = ""
    preview: bool = False
    applied_before: dict[str, Any] | None = None
    commit: str | None = None
    written: bool = False
    marked: bool = False
    # kept between the check and the write
    data: bytes = b""
    text: str = ""
    bom: bool = False
    new_text: str = ""
    inserted: list[int] = field(default_factory=list)
    sha_before: str = ""
    repo: Path | None = None

    @property
    def words(self) -> dict[str, str]:
        return WORDS[self.lang]

    def refuse(self, key: str, **values: Any) -> None:
        text = self.words[key].format(**values)
        if text not in self.refused:
            self.refused.append(text)

    def as_dict(self) -> dict[str, Any]:
        return {
            "item": self.item, "status": self.status, "kind": self.kind, "priority": self.row.get("priority"),
            "notebook": self.row.get("notebook"), "decided_by": self.row.get("decided_by"),
            "decided_on": self.row.get("decided_on"), "reason": self.row.get("reason"), "proposal": self.row.get("proposal"),
            "file": self.file.as_posix() if self.file else None, "label": self.label or None, "line": self.line,
            "action": self.action, "nothing": self.nothing, "refused": list(self.refused), "diff": self.diff,
            "preview": self.preview, "applied_before": self.applied_before, "commit": self.commit,
            "written": self.written, "marked_applied": self.marked,
        }


def edited_text(item: str, events: list[dict[str, Any]]) -> str | None:
    last = None
    for event in events:
        if event.get("kind") == "decision" and event.get("item") == item:
            last = event
    return last.get("text") if last and last.get("status") == "edited" else None


def intend(plan: Plan, rnd: Round, events: list[dict[str, Any]]) -> None:
    """Fill the plan with what the item wants, or with why nothing changes, or with why it is refused."""
    res = rnd.resolutions.get(plan.item)
    words = plan.words
    if res is None:
        plan.refuse("not_in_round")
        return
    plan.kind = res["resolution_kind"]
    if plan.kind == "duplicate":
        plan.nothing, plan.action = True, words["duplicate"]
        return
    seal = str(res.get("pair", "")).startswith("seal:")
    for side in ("a", "b"):
        if res[side] not in rnd.views:
            plan.refuse("claim_unknown", claim=res[side])
    if plan.refused:
        return
    a, b = rnd.views[res["a"]], rnd.views[res["b"]]
    decided_on = plan.row.get("decided_on") or date.today().isoformat()
    text = None
    if plan.status == "edited":
        text = edited_text(plan.item, events)
        if not text:
            plan.refuse("no_text")
            return
    if seal:
        if plan.status == "inverted":
            plan.nothing, plan.action = True, words["seal_inverted"]
            return
        _, source, line = str(res["pair"]).split(":", 2)
        by = revoker(res["a"], rnd)
        when = (by or {}).get("date") or decided_on
        if text:
            marker, action = words["edited_mark"].format(text=text), "do_edited_mark"
        elif by:
            marker, action = words["revoked"].format(date=when, ref=file_label(by)), "do_revoked"
        else:
            marker, action = words["revoked_noref"].format(date=when), "do_revoked"
        plan.source, plan.claim = source, a
        plan.intent = Intent("mark", int(line), marker, action)
        return
    # Lastro proposed no winner ("<a> or <b>"): the person picked one, in the order of the title, which is
    # the order of the resolution (approved: a holds; inverted: b holds). An edit has no losing line to go in.
    chosen = not res.get("winner")
    if chosen and plan.status not in ("approved", "inverted"):
        plan.refuse("no_winner")
        return
    if plan.status == "approved" and str(res.get("proposal", "")).startswith(SETTLED):
        plan.nothing, plan.action = True, words["settled"]  # any kind: the proposal itself says nothing changes
        return
    winner, loser = (a, b) if (res.get("winner") or "a") == "a" else (b, a)
    if plan.status == "inverted":
        winner, loser = loser, winner
    if plan.kind == "newer_memory":
        if plan.status == "inverted":
            plan.nothing, plan.action = True, words["memory_inverted"]
            return
        if text:
            new = words["updated"].format(date=decided_on, text=text, ref=words["decided_by"].format(by=plan.row.get("decided_by")))
        else:
            new = words["updated"].format(date=winner.get("date") or decided_on, text=one_line(winner["quote"]), ref=file_label(winner))
        plan.source, plan.claim = loser["source"], loser
        plan.intent = Intent("insert", loser["lines"][1], new, "do_insert")
        return
    # an inverted proposal, or a side the person picked with no proposal, holds from the day of the decision
    when = decided_on if plan.status == "inverted" or chosen else (winner.get("date") or decided_on)
    marker = words["superseded"].format(date=when, ref=file_label(winner))
    plan.source, plan.claim = loser["source"], loser
    first, last = loser["lines"]
    if text:
        note = words["note"].format(date=decided_on, ref=file_label(winner))
        plan.intent = Intent("replace", last, text, "do_replace", first=first, old=loser["quote"], fallback=marker, note=note)
    elif plan.kind == "stale_copy":
        plan.intent = Intent("replace", last, one_line(winner["quote"]), "do_replace", first=first,
                             old=loser["quote"], fallback=marker)
    elif reading_instruction(loser["quote"]):
        below = words["redirect"].format(text=short_quote(winner["quote"], 110), ref=file_label(winner), date=decided_on)
        plan.intent = Intent("redirect", last, marker, "do_redirect", below=below)
    else:
        plan.intent = Intent("mark", last, marker, "do_superseded")


def known_states(original: str, path: Path, events: list[dict[str, Any]]) -> dict[str, list[int]]:
    """sha256 of the file -> lines Lastro inserted since the claim read it (positions in order)."""
    states: dict[str, list[int]] = {original: []}
    key = os.path.normcase(os.path.normpath(str(path.resolve())))
    for event in events:
        if event.get("kind") != "applied" or not event.get("file"):
            continue
        if os.path.normcase(os.path.normpath(str(event["file"]))) != key:
            continue
        before, after = event.get("sha_before"), event.get("sha_after")
        if before in states and after and after not in states:
            states[after] = states[before] + [int(n) for n in event.get("inserted") or ()]
    return states


def check(plan: Plan, rnd: Round, where: Where, events: list[dict[str, Any]]) -> None:
    """Read the file, check it, build the edits and the diff. Writes nothing."""
    intent, words = plan.intent, plan.words
    record = rnd.sources.get(plan.source or "")
    if record is None:
        plan.refuse("source_unknown", source=plan.source)
        return
    path = Path(record["path"])
    plan.file, plan.label = path, f"{record['root']}/{record['relpath']}"
    name = path.name
    if record.get("excluded"):
        plan.refuse("excluded", why=record["excluded"])
        return
    if where.workspace is None or not notebook_file(path, record.get("notebook"), where.profiles, where.workspace):
        plan.refuse("outside")
        return
    if not path.is_file():
        plan.refuse("missing")
        return
    plan.data = path.read_bytes()
    try:
        plan.text, plan.bom = edits.decode(plan.data)
    except UnicodeDecodeError:
        plan.refuse("unreadable")
        return
    plan.sha_before = sha256(plan.data)
    shifts = known_states(record["sha256"], path, events).get(plan.sha_before)
    if shifts is None:
        plan.refuse("changed")
        shifts = []

    def at(n: int) -> int:
        return edits.shift(n, shifts)

    lines = edits.split(plan.text)
    first, last = plan.claim["lines"]
    in_place = edits.quote_on(lines, at(first), at(last), plan.claim["quote"])
    if not in_place:
        plan.refuse("quote_gone", line=at(first))
    line = at(intent.line)
    plan.line = line
    if line > len(lines):
        plan.refuse("line_gone", line=line)
        in_place = False
    if in_place:
        current = edits.body(lines[line - 1])
        if intent.kind in ("mark", "redirect") and already_marked(current):
            plan.nothing, plan.action = True, words["already_marked"].format(line=line, file=name)
            plan.refused.clear()
            return
        if intent.kind == "mark":
            plan.ops = [Op("mark", line, intent.text)]
            plan.action = words[intent.action].format(line=line, file=name)
        elif intent.kind == "insert":
            plan.ops = [Op("insert", line, intent.text)]
            plan.action = words[intent.action].format(line=line, file=name)
        elif intent.kind == "redirect":
            plan.ops = [Op("mark", line, intent.text), Op("insert", line, intent.below)]
            plan.action = words[intent.action].format(line=line, file=name)
        else:
            hit = edits.verbatim_line(lines, at(intent.first), line, intent.old)
            if hit is not None:
                plan.ops = [Op("replace", hit, intent.text, old=intent.old)] + ([Op("mark", hit, intent.note)] if intent.note else [])
                plan.line = hit
                plan.action = words["do_replace"].format(line=hit, file=name)
            else:
                plan.ops = [Op("mark", line, intent.fallback), Op("insert", line, intent.text + intent.note)]
                plan.action = words["do_mark_insert"].format(line=line, file=name)
    else:
        plan.action = words[intent.action].format(line=line, file=name)
    try:
        plan.repo = gitops.repository(path)
        if plan.repo is not None:
            if not gitops.tracked(path):
                plan.refuse("untracked")
            elif gitops.dirty(path):
                plan.refuse("dirty")
    except gitops.GitError as exc:
        plan.refuse("git_failed", detail=str(exc))
    if plan.ops:
        plan.new_text, plan.inserted = edits.apply_ops(plan.text, plan.ops)
        plan.diff = edits.diff(plan.text, plan.new_text, plan.label)
        plan.preview = bool(plan.refused)


# --- writing ---------------------------------------------------------------------------------


def mark_applied(vaults: list[Vault], item: str) -> None:
    for vault in vaults:
        with VaultWriter(vault.path).session() as session:
            if session.read("MATCH (q:Resolution {name: $name}) RETURN q.name AS name", {"name": item}):
                session.merge_nodes("Resolution", [(item, {"status": "applied"})])


def write(plan: Plan, today: str) -> None:
    """Write one checked item, commit it alone when there is a repository, log it, mark it applied."""
    event: dict[str, Any] = {"kind": "applied", "item": plan.item, "decision": plan.status, "file": None,
                             "sha_before": None, "sha_after": None, "inserted": [], "commit": None, "repo": None,
                             "on": today}
    if plan.ops:
        path = plan.file
        before, after = len(edits.split(plan.text)), len(edits.split(plan.new_text))
        if after != before + len(plan.inserted):  # never a line less
            raise DecideError(f"{plan.item}: the edit would change the line count unexpectedly; nothing written")
        path.write_bytes(edits.encode(plan.new_text, plan.bom))
        if plan.repo is not None:
            message = f"Lastro {plan.item}: {plan.action}"
            try:
                plan.commit = gitops.commit(path, message)
            except gitops.GitError as exc:
                path.write_bytes(plan.data)
                plan.refuse("commit_failed", detail=str(exc))
                return
        plan.written = True
        event.update(file=path.resolve().as_posix(), sha_before=plan.sha_before, sha_after=sha256(path.read_bytes()),
                     inserted=plan.inserted, commit=plan.commit, repo=plan.repo.as_posix() if plan.repo else None)
    event["at"] = now()
    for vault in plan.vaults:
        append_log(vault.log, {**event, "vault": vault.path.as_posix()})
    mark_applied(plan.vaults, plan.item)
    plan.marked = True


# --- the command -----------------------------------------------------------------------------


def decided(where: Where) -> dict[str, dict[str, Any]]:
    """Every item the vaults say is approved, inverted, edited or applied, with the vaults that hold it."""
    items: dict[str, dict[str, Any]] = {}
    for vault in where.vaults:
        with open_read(vault.path) as session:
            rows = session.read(DECIDED_QUERY)
        for row in rows:
            entry = items.setdefault(row["name"], {"row": row, "vaults": [], "applied": False})
            entry["vaults"].append(vault)
            if row["status"] == "applied":
                entry["applied"] = True
            elif entry["row"]["status"] == "applied":
                entry["row"] = row
    return items


def _status(where: Where, name: str) -> str | None:
    for vault in where.vaults:
        with open_read(vault.path) as session:
            rows = session.read(STATUS_QUERY, {"name": name})
        if rows:
            return rows[0]["status"]
    return None


def run(where: Where, resolutions: str | Path, claims: str | Path, inventory: str | Path, item: str | None = None,
        write_files: bool = False, today: str | None = None) -> dict[str, Any]:
    """Plan (and with `write_files`, write) every decided item. Returns the report."""
    if where.workspace is None:
        raise DecideError("apply needs the workspace (--workspace FILE): it lists the notebooks Lastro may change")
    today = today or date.today().isoformat()
    rnd = read_round(resolutions, claims, inventory)
    items = decided(where)
    events = events_of(where.vaults)
    applied_in_log = {e["item"]: e for e in events if e.get("kind") == "applied" and e.get("item")}
    wanted = None
    if item:
        wanted = item_name(item)
        if wanted not in items:
            status = _status(where, wanted)
            if status is None:
                raise DecideError(f"no item {wanted} in {', '.join(v.path.as_posix() for v in where.vaults)}")
            raise DecideError(f"nothing to apply: {wanted} is {status}" + (
                f"; decide it first (lastro decide {wanted} --approve)" if status in ("open", "deferred") else ""))
    names = [n for n in items if wanted in (None, n)]
    names.sort(key=lambda n: (PRIORITY_ORDER.get(items[n]["row"].get("priority"), 9), n))
    done = [n for n in names if wanted is None and items[n]["row"]["status"] == "applied"]  # applied in every vault
    names = [n for n in names if n not in done]
    plans: list[Plan] = []
    for name in names:
        entry = items[name]
        row = entry["row"]
        res = rnd.resolutions.get(name)
        plan = Plan(item=name, status=row["status"], row=row, vaults=entry["vaults"],
                    lang=where.language((res or row).get("notebook")), kind=row.get("kind"))
        plans.append(plan)
        if entry["applied"] or name in applied_in_log:
            plan.applied_before = applied_in_log.get(name) or {"commit": None}
            plan.nothing = True
            plan.action = "applied earlier" + (f" (commit {plan.applied_before['commit'][:12]})" if plan.applied_before.get("commit") else "")
            if write_files and row["status"] != "applied":  # the log says applied, a vault does not yet
                mark_applied(entry["vaults"], name)
                plan.marked = True
            continue
        intend(plan, rnd, events)
        if plan.intent is not None and not plan.refused:
            check(plan, rnd, where, events)
        if not write_files or plan.refused:
            continue
        if plan.nothing or plan.ops:
            write(plan, today)
            if plan.written:
                events = events_of(where.vaults)  # the next item in the same file follows this write
    counts = {
        "items": len(plans),
        "to_write": sum(1 for p in plans if p.ops and not p.refused and not p.written),
        "written": sum(1 for p in plans if p.written),
        "nothing_to_change": sum(1 for p in plans if p.nothing and not p.applied_before),
        "applied_before": len(done) + sum(1 for p in plans if p.applied_before),
        "refused": sum(1 for p in plans if p.refused),
        "marked_applied": sum(1 for p in plans if p.marked),
    }
    return {"mode": "write" if write_files else "dry-run", "counts": counts, "items": [p.as_dict() for p in plans]}


def short_text(report: dict[str, Any]) -> str:
    out = []
    for item in report["items"]:
        out.append(f"{item['item']}  {item['priority']}  {item['kind']}  {item['status']} by {item['decided_by']} on {item['decided_on']}")
        if item["label"]:
            out.append(f"  file:   {item['label']}" + (f" (line {item['line']})" if item["line"] else ""))
        if item["action"]:
            out.append(f"  change: {item['action']}")
        if item["diff"]:
            out.extend("    " + line for line in item["diff"].splitlines())
        for reason in item["refused"]:
            out.append(f"  REFUSED: {reason}")
        if item["preview"]:
            out.append("  (the diff is only a preview: nothing is written while the item is refused)")
        if item["written"]:
            out.append(f"  written; commit {item['commit'][:12]}" if item["commit"] else "  written (the file is in no git repository)")
        if item["marked_applied"]:
            out.append("  marked applied in the vault")
        out.append("")
    c = report["counts"]
    if report["mode"] == "write":
        out.append(f"apply: {c['written']} written, {c['nothing_to_change']} with nothing to change, {c['refused']} refused, "
                   f"{c['applied_before']} applied earlier; {c['marked_applied']} marked applied")
    else:
        out.append(f"apply (dry run): {c['to_write']} to write, {c['nothing_to_change']} with nothing to change, "
                   f"{c['refused']} refused, {c['applied_before']} applied earlier. Nothing was written; "
                   "add --write (with --item ID to take one at a time) to write")
    if not report["items"]:
        out.insert(0, "no decided item waits to be applied")
    return "\n".join(out)
