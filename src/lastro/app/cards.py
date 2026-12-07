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

from typing import Any

from lastro.app.knowledge import Snapshot, claim_date, claim_text
from lastro.decide.record import has_winner
from lastro.schema.contracts import is_valid

SUMMARY = {
    "en": {
        "conflict": "{fa} and {fb} say opposite things", "stale_copy": "{fl} keeps an old copy of a rule that changed",
        "superseded_cited": "{fl} still states a replaced rule", "newer_memory": "Your newer words live only in {fw}",
        "duplicate": "The same rule in {fa} and {fb}", "undated": "An undated note in {fl} against a dated one",
        "seal": "{fl} still seals a revoked rule as a rule", "dated": "your words of {date} replaced it",
        "revoked_or_superseded_by_owner": "your dated words replaced it", "owner_over_agent": "your words beat an agent's note",
        "law_over_memory": "the law outranks the other note", "law_over_memory_newer": "{fl} still says the old thing",
        "owner_decides": "Lastro does not pick: you decide", "newer_same_level": "the newer date wins",
        "dated_over_undated": "the dated one holds until you check", "copy": "one is enough",
        "settled": "the notes already say so: approve to close",
    },
    "pt": {
        "conflict": "{fa} e {fb} dizem coisas opostas", "stale_copy": "{fl} guarda uma cópia antiga de uma regra que mudou",
        "superseded_cited": "{fl} ainda traz uma regra substituída", "newer_memory": "Sua fala mais nova está só em {fw}",
        "duplicate": "A mesma regra em {fa} e {fb}", "undated": "Uma nota sem data em {fl} contra uma datada",
        "seal": "{fl} ainda sela como regra uma regra revogada", "dated": "sua fala de {date} substituiu",
        "revoked_or_superseded_by_owner": "sua fala datada substituiu", "owner_over_agent": "sua fala vence a nota do agente",
        "law_over_memory": "a lei está acima da outra nota", "law_over_memory_newer": "{fl} ainda diz o antigo",
        "owner_decides": "o Lastro não escolhe: você decide", "newer_same_level": "vale a data mais nova",
        "dated_over_undated": "a datada vale até você conferir", "copy": "basta uma",
        "settled": "as notas já dizem isso: aprove para fechar",
    },
}

LABELS = {
    "en": {
        "new_wins": "The new one wins", "old_holds": "The old one still holds", "scope": "Different scope, both hold",
        "not_conflict": "Not a conflict", "a_wins": "Option A wins", "b_wins": "Option B wins",
        "one_copy": "Repeated, keep one", "reinforce": "On purpose, keep both", "mark_revoked": "Mark it revoked",
        "still_rule": "It is still a rule", "memory_wins": "Your newer words win", "law_holds": "The law still holds",
        "dated_wins": "The dated one holds", "undated_wins": "The undated one holds", "write": "Write the right text",
        "close": "Close it",
    },
    "pt": {
        "new_wins": "A nova vence", "old_holds": "A antiga ainda vale", "scope": "Escopo diferente, valem as duas",
        "not_conflict": "Não é conflito", "a_wins": "Opção A vence", "b_wins": "Opção B vence",
        "one_copy": "Repetida, fica uma só", "reinforce": "É reforço, manter as duas", "mark_revoked": "Marcar como revogada",
        "still_rule": "Ainda é regra", "memory_wins": "Sua fala nova vence", "law_holds": "A lei continua valendo",
        "dated_wins": "A datada vale", "undated_wins": "A sem data vale", "write": "Escrever o texto certo",
        "close": "Fechar",
    },
}

DEFAULTS = {
    "duplicate": [("one", "approve", "one_copy"), ("both", "keep_both", "reinforce")],
    "no_winner": [("scope", "keep_both", "scope"), ("not", "refuse", "not_conflict")],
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
SETTLED_MARKS = ("Already written in the notes", "Já está escrito nas notas")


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
    return not (has_winner(item.get("title")) is False and effect in ("approve", "invert", "edit"))


def options(item: dict[str, Any], record: dict[str, Any] | None, lang: str) -> list[dict[str, str]]:
    given = (record or {}).get("options")
    if given and is_valid({**record, "options": given}, "resolution"):
        chosen = [dict(o) for o in given if o["effect"] != "defer" and allowed(item, o["effect"])]
        if chosen:
            return chosen
    words = LABELS[lang]
    return [{"id": oid, "label": words[key], "effect": effect}
            for oid, effect, key in DEFAULTS[shape(item)] if allowed(item, effect)]


def _file(side: dict[str, Any] | None) -> str:
    return (side or {}).get("path", "").rsplit("/", 1)[-1] or "?"


def _day(value: str | None, lang: str) -> str | None:
    if not value or len(value) != 10:
        return value
    return f"{value[8:10]}/{value[5:7]}/{value[:4]}" if lang == "pt" else value


def summary(item: dict[str, Any], found: list[dict[str, Any]], lang: str) -> str:
    """One sentence: what is wrong, where, and why Lastro proposes what it proposes."""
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
        why = words["law_over_memory_newer"]
    elif rule == "revoked_or_superseded_by_owner" and kept and kept.get("date"):
        why = words["dated"].format(date=_day(kept["date"], lang))
    else:
        why = words.get(rule, words["owner_decides"])
    return f"{head}: {why.format(fl=_file(changed))}."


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
    return [_side(snap, claim, None, None) for claim in about[:2]]


def card(snap: Snapshot, item: dict[str, Any], record: dict[str, Any] | None, lang: str) -> dict[str, Any]:
    found = sides(snap, item)
    return {
        "id": item["name"], "notebook": item.get("notebook"), "priority": item.get("priority"),
        "kind": item.get("kind"), "shape": shape(item), "status": item.get("status"),
        "summary": summary(item, found, lang), "proposal": item.get("proposal"), "rule": item.get("rule_applied"),
        "sides": found, "options": options(item, record, lang),
        "decided_by": item.get("decided_by"), "decided_on": item.get("decided_on"), "reason": item.get("reason"),
    }
