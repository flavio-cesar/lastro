"""From a queue item to the card the Decisions screen shows.

A card reads top to bottom the way a person decides:

    summary   one sentence: what is wrong and why Lastro proposes what it proposes
    sides     the sentences themselves, A and B, each with its file and line (A is the one
              the proposal keeps, when there is one)
    options   the answers, with words for this case ("the new one wins", "a different scope"),
              each mapped to one answer of `lastro decide`

An item may carry its own `options` (contract: `resolution.options`, written
by the agent that resolved the queue). Those are used as they are, minus any
answer `lastro decide` would refuse for that item. Otherwise each kind of
item gets its default options below.
"""

from __future__ import annotations

import re
from typing import Any

from lastro.app.knowledge import Snapshot, claim_date, claim_text
from lastro.decide.record import has_winner
from lastro.schema.contracts import is_valid

SUMMARY = {
    "en": {
        "conflict": "Two notes say opposite things", "stale_copy": "An old copy of a changed rule",
        "superseded_cited": "A replaced rule is still written", "newer_memory": "Your newer words are only in memory",
        "duplicate": "The same rule in two places", "undated": "An undated note against a dated one",
        "seal": "A revoked rule still looks in force", "dated": "your words of {date} replace {side}",
        "revoked_or_superseded_by_owner": "your dated words replace {side}", "owner_over_agent": "your words beat an agent's note",
        "seal_dated": "your words of {date} revoked this rule", "seal_undated": "your dated words revoked this rule",
        "side": "note {letter}", "this": "this note",
        "law_over_memory": "the rule outranks the other note", "law_over_memory_newer": "{fl} still says the old thing",
        "newer_same_level": "the newer date wins",
        "dated_over_undated": "the dated one holds until you check",
        "settled": "the notes already say so: approve to close",
        # the facts of a case with no winner and of a copy (QA-2026-12-09-024: a fact, never an instruction)
        "two_dates": "A of {da}, B of {db}", "a_dated": "A of {da}; B has no date", "b_dated": "A has no date; B of {db}",
        "no_dates": "neither note has a date", "one_date": "a note of {da}", "one_undated": "a note with no date",
        "copies": "the same text in {n} places",
        "read_two": "A {ma}; B {mb}", "read_same": "both {mb}",
        "read": {"always": "is read always", "on_task": "is read for a task", "on_demand": "is only linked",
                 "unreached": "has no reader"},
        "read_both": {"always": "are read always", "on_task": "are read for a task", "on_demand": "are only linked",
                      "unreached": "have no reader"},
    },
    "pt": {
        "conflict": "Duas notas dizem o contrário", "stale_copy": "Cópia antiga de uma regra que mudou",
        "superseded_cited": "Regra substituída ainda está escrita", "newer_memory": "Sua fala nova está só na memória",
        "duplicate": "A mesma regra em dois lugares", "undated": "Nota sem data contra uma datada",
        "seal": "Regra revogada ainda parece valer", "dated": "sua fala de {date} substitui {side}",
        "revoked_or_superseded_by_owner": "sua fala datada substitui {side}", "owner_over_agent": "sua fala vence a nota do agente",
        "seal_dated": "sua fala de {date} revogou esta regra", "seal_undated": "sua fala datada revogou esta regra",
        "side": "a nota {letter}", "this": "esta nota",
        "law_over_memory": "a regra está acima da outra nota", "law_over_memory_newer": "{fl} ainda diz o antigo",
        "newer_same_level": "vale a data mais nova",
        "dated_over_undated": "a datada vale até você conferir",
        "settled": "as notas já dizem isso: aprove para fechar",
        "two_dates": "A de {da}, B de {db}", "a_dated": "A de {da}; B sem data", "b_dated": "A sem data; B de {db}",
        "no_dates": "nenhuma das duas notas tem data", "one_date": "nota de {da}", "one_undated": "nota sem data",
        "copies": "o mesmo texto em {n} lugares",
        "read_two": "A {ma}; B {mb}", "read_same": "as duas {mb}",
        "read": {"always": "é lida sempre", "on_task": "é lida por tarefa", "on_demand": "só abre por link",
                 "unreached": "não tem leitor"},
        "read_both": {"always": "são lidas sempre", "on_task": "são lidas por tarefa", "on_demand": "só abrem por link",
                      "unreached": "não têm leitor"},
    },
}

LABELS = {
    "en": {
        "new_wins": "The new one wins", "old_holds": "The old one holds", "scope": "Different scope",
        "not_conflict": "Not a conflict", "a_wins": "Option A wins", "b_wins": "Option B wins",
        "one_copy": "Keep just one", "reinforce": "Keep both", "mark_revoked": "Mark it revoked",
        "still_rule": "It is still a rule", "memory_wins": "Your newer words win", "law_holds": "The rule still holds",
        "dated_wins": "The dated one holds", "undated_wins": "The undated one holds", "write": "Other: write it",
        "close": "Close it", "a_holds": "A holds", "b_holds": "B holds",
    },
    "pt": {
        "new_wins": "A nova vence", "old_holds": "A antiga vale", "scope": "Escopo diferente",
        "not_conflict": "Não é conflito", "a_wins": "Opção A vence", "b_wins": "Opção B vence",
        "one_copy": "Fica uma só", "reinforce": "Manter as duas", "mark_revoked": "Marcar como revogada",
        "still_rule": "Ainda é regra", "memory_wins": "Sua fala nova vence", "law_holds": "A regra continua valendo",
        "dated_wins": "A datada vale", "undated_wins": "A sem data vale", "write": "Outra: escrever",
        "close": "Fechar", "a_holds": "A vale", "b_holds": "B vale",
    },
}

DEFAULTS = {
    "duplicate": [("one", "approve", "one_copy"), ("both", "keep_both", "reinforce")],
    # no proposal: the person picks a side (approve = the first of "<a> or <b>", invert = the second)
    "no_winner": [("a", "approve", "a_holds"), ("b", "invert", "b_holds"), ("scope", "keep_both", "scope"),
                  ("not", "refuse", "not_conflict")],
    "seal": [("revoke", "approve", "mark_revoked"), ("rule", "invert", "still_rule")],
    "settled": [("close", "approve", "close"), ("old", "invert", "old_holds")],
    "newer_memory": [("new", "approve", "memory_wins"), ("law", "invert", "law_holds"), ("scope", "keep_both", "scope"),
                     ("write", "edit", "write")],
    "superseded_cited": [("new", "approve", "new_wins"), ("old", "invert", "old_holds"), ("scope", "keep_both", "scope"),
                         ("write", "edit", "write")],
    "stale_copy": [("new", "approve", "new_wins"), ("old", "invert", "old_holds"), ("write", "edit", "write")],
    "undated": [("dated", "approve", "dated_wins"), ("undated", "invert", "undated_wins"), ("scope", "keep_both", "scope")],
    "conflict": [("a", "approve", "a_wins"), ("b", "invert", "b_wins"), ("scope", "keep_both", "scope"),
                 ("not", "refuse", "not_conflict"), ("write", "edit", "write")],
}
RULE_WHY = ("owner_over_agent", "law_over_memory", "newer_same_level", "dated_over_undated")
SETTLED_MARKS =("Already written in the notes", "Já está escrito nas notas")


def shape(item: dict[str, Any]) -> str:
    """Which default set fits the item."""
    kind, title = item.get("kind"), item.get("title")
    if kind == "duplicate":
        return "duplicate"
    winner = has_winner(title)
    if winner is False:
        return "no_winner"
    if winner is None:
        return "seal"
    if any(mark in (item.get("proposal") or "") for mark in SETTLED_MARKS):
        return "settled"
    return kind if kind in DEFAULTS else "conflict"


def allowed(item: dict[str, Any], effect: str) -> bool:
    """What `lastro decide` accepts for this item (record.refusal, without the vault)."""
    if item.get("status") == "applied":
        return False
    if item.get("kind") == "duplicate" and effect in ("invert", "edit"):
        return False
    return not (has_winner(item.get("title")) is False and effect == "edit")


def options(item: dict[str, Any], record: dict[str, Any] | None, lang: str) -> list[dict[str, Any]]:
    """The answers of a card, in order: the choices, then "Other: write it" (the text becomes the decision,
    `decide --edit`) when the item takes a text. The answer that does what Lastro proposes is marked
    `suggested` (none when Lastro proposes no winner)."""
    given = (record or {}).get("options")
    chosen: list[dict[str, Any]] = []
    if given and is_valid({**record, "options": given}, "resolution"):
        chosen = [dict(o) for o in given if o["effect"] != "defer" and allowed(item, o["effect"])]
    if not chosen:
        words = LABELS[lang]
        chosen = [{"id": oid, "label": words[key], "effect": effect}
                  for oid, effect, key in DEFAULTS[shape(item)] if allowed(item, effect)]
    chosen.sort(key=lambda o: o["effect"] == "edit")  # writing your own is always the last alternative
    if shape(item) != "no_winner":
        for option in chosen:
            if option["effect"] == "approve":
                option["suggested"] = True
                break
    return chosen


def _file(side: dict[str, Any] | None) -> str:
    return (side or {}).get("path", "").rsplit("/", 1)[-1] or "?"


def _day(value: str | None, lang: str) -> str | None:
    if not value or len(value) != 10:
        return value
    return f"{value[8:10]}/{value[5:7]}/{value[:4]}" if lang == "pt" else value


def summary(item: dict[str, Any], found: list[dict[str, Any]], lang: str) -> tuple[str, str]:
    """What is wrong (a title of at most 8 words) and why Lastro proposes what it proposes (one short line).

    The files are not named here: each side of the card shows its own (docs/brand.md: 20 words a card)."""
    words = SUMMARY[lang]
    kind_shape = shape(item)
    a = found[0] if found else None
    b = found[1] if len(found) > 1 else a
    kept = next((s for s in found if s.get("role") == "kept"), None)
    changed = next((s for s in found if s.get("role") == "changed"), None) or (a if kind_shape == "seal" else b)
    head = words["seal"] if kind_shape == "seal" and item.get("kind") == "superseded_cited" else words.get(item.get("kind") or "", words["conflict"])
    head = head.format(fa=_file(a), fb=_file(b), fl=_file(changed), fw=_file(kept or a))
    rule = item.get("rule_applied") or "owner_decides"
    if kind_shape == "settled":
        why = words["settled"]
    elif rule == "law_over_memory" and item.get("kind") == "newer_memory":
        why = words["law_over_memory_newer"].format(fl=_file(changed))
    elif rule == "revoked_or_superseded_by_owner" and len(found) < 2:
        date = next((s.get("date") for s in found if s.get("date")), None)
        why = words["seal_dated"].format(date=_day(date, lang)) if date else words["seal_undated"]
    elif rule == "revoked_or_superseded_by_owner" and kept:
        # a whole sentence: whose words replace which side (QA-2026-12-09-015)
        side = words["side"].format(letter="AB"[found.index(changed)]) if changed in found[:2] else words["this"]
        why = (words["dated"] if kept.get("date") else words["revoked_or_superseded_by_owner"]).format(
            date=_day(kept.get("date"), lang), side=side)
    elif kind_shape == "duplicate":
        why = _read_fact(found, words)
    elif rule in RULE_WHY:
        why = words[rule]
    else:
        why = _date_fact(found, words, lang)
    return head, why[:1].upper() + why[1:] + "."


def _date_fact(found: list[dict[str, Any]], words: dict[str, Any], lang: str) -> str:
    """When Lastro proposes no winner, the fact that leaves it to you: the dates of the notes."""
    da = _day((found[0] if found else {}).get("date"), lang)
    if len(found) < 2:
        return words["one_date"].format(da=da) if da else words["one_undated"]
    db = _day(found[1].get("date"), lang)
    key = "two_dates" if da and db else "a_dated" if da else "b_dated" if db else "no_dates"
    return words[key].format(da=da, db=db)


def _read_fact(found: list[dict[str, Any]], words: dict[str, Any]) -> str:
    """For a copy: who reads each place, which is what choosing the one to keep depends on."""
    modes = [s.get("read_mode") for s in found[:2]]
    if len(modes) == 2 and all(m in words["read"] for m in modes):
        if modes[0] == modes[1]:
            return words["read_same"].format(mb=words["read_both"][modes[1]])
        return words["read_two"].format(ma=words["read"][modes[0]], mb=words["read"][modes[1]])
    return words["copies"].format(n=max([s.get("copies") or 0 for s in found] + [2]))


def _side(snap: Snapshot, claim_id: str, mention: dict[str, Any] | None, role: str | None) -> dict[str, Any]:
    props = snap.claims.get(claim_id, {})
    mention = mention or snap.mention_for(claim_id) or {}
    return {
        "claim": claim_id, "category": (props.get("label") or claim_id.split("/", 1)[0]).lower(), "role": role,
        "text": claim_text(props), "quote": mention.get("quote") or props.get("quote") or "",
        "status": props.get("status"), "date": claim_date(props), "authority": props.get("authority"),
        "path": mention.get("path"), "line": mention.get("line_start"), "line_end": mention.get("line_end"),
        "read_mode": mention.get("read_mode") or props.get("read_mode"), "copy_state": mention.get("copy_state"),
        "copies": len(snap.mentions.get(claim_id) or []),
    }


def sides(snap: Snapshot, item: dict[str, Any]) -> list[dict[str, Any]]:
    """A then B. With a winner, A is the side the proposal keeps."""
    about = item["about"]
    title = item.get("title") or ""
    if item.get("kind") == "duplicate" and len(about) == 1:
        rows = snap.mentions.get(about[0]) or []
        return [_side(snap, about[0], row, None) for row in rows[:2]] or [_side(snap, about[0], None, None)]
    if " over " in title:
        win_name, lose_name = title.split(" over ", 1)
        win = next((a for a in about if a.split("/", 1)[1] == win_name), None)
        lose = next((a for a in about if a.split("/", 1)[1] == lose_name), None)
        if win and lose:
            return [_side(snap, win, None, "kept"), _side(snap, lose, None, "changed")]
    if " or " in title:  # no winner: A and B in the order of the title, which "A holds" and "B holds" follow
        first, second = title.split(" or ", 1)
        a = next((x for x in about if x.split("/", 1)[1] == first), None)
        b = next((x for x in about if x.split("/", 1)[1] == second), None)
        if a and b:
            return [_side(snap, a, None, None), _side(snap, b, None, None)]
    return [_side(snap, claim, None, None) for claim in about[:2]]


def twin_key(snap: Snapshot, item: dict[str, Any]) -> tuple:
    """Items with the same key are one case on screen: the same places (file:line) and the same title.

    Several detectors, or several claims read on the same lines, can leave more than one item about the
    same pair of lines (QA-2026-12-09-002). A side with no place counts by its claim, so two items about
    claims that were never located are not joined by accident."""
    found = sides(snap, item)
    places = frozenset((s["path"], s["line"]) if s.get("path") else ("claim", s["claim"]) for s in found)
    return places, summary(item, found, "en")[0]


def twins(snap: Snapshot, items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The items grouped by `twin_key`, in the order given: each group is led by its first item (the most
    urgent, when the items come sorted), which is the card; the others ride with it."""
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for item in items:
        groups.setdefault(twin_key(snap, item), []).append(item)
    return list(groups.values())


def edit_place(item: dict[str, Any], found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Where `lastro apply` puts a written answer ("Other: write it"), as `decide.apply` does for `edited`
    (QA-2026-12-09-003): in place of the sentence of the side that changes; for a newer memory, on a new line
    below the law's sentence; for a seal, on the seal line. One place when it is known, both sides when the
    card cannot tell which one changes, none when no side has a file. `below` is true when the text goes on a
    new line under `line`."""
    def at(side: dict[str, Any], line: Any, below: bool = False) -> dict[str, Any]:
        return {"path": side["path"], "line": line, "below": below}

    if shape(item) == "seal":
        side = found[0] if found else {}
        if not side.get("path"):
            return []
        pair = str(item.get("pair") or "")
        line = side.get("line")
        if pair.startswith("seal:") and pair.rsplit(":", 1)[-1].isdigit():
            line = int(pair.rsplit(":", 1)[-1])
        return [at(side, line)]
    changed = next((s for s in found if s.get("role") == "changed"), None)
    if changed and changed.get("path"):
        if item.get("kind") == "newer_memory":
            return [at(changed, changed.get("line_end") or changed.get("line"), True)]
        return [at(changed, changed.get("line"))]
    return [at(s, s.get("line")) for s in found[:2] if s.get("path")]


RULE_WORD = re.compile(r"\b(lei|leis|law|laws)\b", re.IGNORECASE)
RULE_FOR = {"lei": "regra", "leis": "regras", "law": "rule", "laws": "rules"}


def rule_words(text: Any) -> Any:
    """A card says "Regra" / "rule", as every other screen does (QA-2026-12-09-207). The words of the queue
    (`pairs/`, the proposal) and of an agent's own options are kept as they are on disk and only said so here."""
    if not isinstance(text, str):
        return text

    def swap(m: re.Match) -> str:
        word = RULE_FOR[m.group(0).lower()]
        return word[:1].upper() + word[1:] if m.group(0)[:1].isupper() else word

    return RULE_WORD.sub(swap, text)


def card(snap: Snapshot, item: dict[str, Any], record: dict[str, Any] | None, lang: str,
         others: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    found = sides(snap, item)
    title, why = summary(item, found, lang)
    answers = [{**o, "label": rule_words(o.get("label"))} for o in options(item, record, lang)]
    return {
        "id": item["name"], "twins": [o["name"] for o in others or []],
        "notebook": item.get("notebook"), "priority": item.get("priority"),
        "kind": item.get("kind"), "shape": shape(item), "status": item.get("status"),
        "title": title, "why": why, "summary": f"{title}: {why[:1].lower()}{why[1:]}",
        "proposal": rule_words(item.get("proposal")), "rule": item.get("rule_applied"),
        "sides": found, "options": answers,
        "edit_at": edit_place(item, found) if any(o["effect"] == "edit" for o in answers) else [],
        "decided_by": item.get("decided_by"), "decided_on": item.get("decided_on"), "reason": item.get("reason"),
    }
