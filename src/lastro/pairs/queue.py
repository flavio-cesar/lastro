"""From a judged pair to an item of the decision queue: precedence, priority, proposal.

Pure functions: a pair record and the views of its two claims (as
`claims.claim_view` builds them) in, a `resolution` record out. Nothing is
decided here: every item starts `open` and only a person changes that.

Precedence (plan 4.3), tried in this order; the first that applies names the
proposal's winner and goes to `rule_applied`:

    copy                            the same claim in two places (not a conflict)
    revoked_or_superseded_by_owner  the replacing claim (the judge's winner of a `supersedes`, or,
                                    in a `conflicts`, the only side with a `supersedes_hint`) has a
                                    date and the owner's words, and is not older than the other
    owner_over_agent                the owner's words (owner_quote or owner_approved) win over an
                                    agent's note
    law_over_memory                 the hierarchy, every step of it (law > decision > state > memory
                                    > log > reference): the higher one wins; but when the lower one
                                    is newer and has the owner's words, it wins and the proposal is
                                    "update the higher one" (kind newer_memory when it is a memory)
    owner_decides                   two laws: no proposal, the person decides
    newer_same_level                same level: the newer date wins
    dated_over_undated              same level, one dated: it wins, marked for checking (kind undated)
    owner_decides                   anything left is a tie: the person decides

Priority (plan 5.2), the first that applies:

    blocking   a live disagreement (a conflict, or a replacement whose loser still reads as in
               force) that touches a public or irreversible action (IRREVERSIBLE_TERMS, in the
               quote, the statement, the subject or the scope); or a conflict between two claims
               in force, both law or decision, both read always
    important  a newer memory with the owner's words over a law; a replaced claim that is still
               read always, or still reads as in force and is read on task; a stale copy in a file
               read always; a live conflict where either side is read always or on task
    can_wait   the rest: identical copies, undated notes, what no agent reads often

`different_scope` and `unrelated` pairs are not decisions: they make no item.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from lastro.pairs import PairsError
from lastro.pairs.candidates import plain, quote_key
from lastro.pairs.claims import LEVEL_RANK, claim_view, load_unified, read_jsonl, write_json, write_jsonl
from lastro.schema.contracts import MAX_STATEMENT_CHARS, PRIORITIES, normalize_text, strip_markdown, validate

OWNER = ("owner_quote", "owner_approved")
READS_IN_FORCE = ("in_force", "unknown")
NOT_QUEUED = ("different_scope", "unrelated")

# Public or irreversible actions, in Portuguese and English. Matched on the
# text without accents and in lowercase, as whole words or word starts.
IRREVERSIBLE_TERMS: dict[str, tuple[str, ...]] = {
    "publish": (
        r"\bpublic(a|ar|am|ou|ado|ada|ados|adas|acao|acoes|o|os)\b", r"\bpublish\w*", r"\bpostar\b",
        r"\bpostage(m|ns)\b", r"\bpost(s|ed|ing)?\b", r"\btweet\w*", r"\bmake public\b",
    ),
    "git": (r"\bgit\b", r"\bpush\w*", r"\bcommit\w*", r"\bmerge\w*", r"\brebase\w*", r"\bdeploy\w*"),
    "message": (
        r"\bmensage(m|ns)\b", r"\be-?mails?\b", r"\bwhats\s?app\b", r"\bdms?\b", r"\bclientes?\b",
        r"\benvi(ar|o|os|e|ou|ado|ada|ados|adas)\b", r"\bmessag(e|es|ing)\b", r"\bclients?\b",
        r"\bcustomers?\b", r"\bsend(s|ing)?\b", r"\bsent\b",
    ),
    "money": (
        r"\bdinheiro\b", r"\bpag(ar|amento|amentos|ue|ou)\b", r"\bcobr(ar|anca|ancas|e)\b", r"\breembols\w*",
        r"\bprecos?\b", r"\bcompra(r|s)?\b", r"\bpix\b", r"\bfatura\w*", r"\btransfer\w*", r"r\$\s?\d",
        r"\bmoney\b", r"\bpay(s|ing|ment|ments)?\b", r"\bpaid\b", r"\bcharg(e|es|ed|ing)\b",
        r"\brefund\w*", r"\bpurchas\w*", r"\binvoic\w*", r"\bprices?\b",
    ),
    "delete": (
        r"\bapag(ar|ue|ou|ado|ada)\b", r"\bdelet\w*", r"\berase\w*", r"\bwipe\w*", r"\brm\s+-rf\b",
        r"\bdrop\s+(table|database)\b", r"\bdestru\w*", r"\bdestroy\w*", r"\bsem volta\b",
        r"\birrevers\w*", r"\bsobrescrev\w*", r"\boverwrit\w*",
    ),
}
_TERMS = [(group, re.compile(pattern)) for group, patterns in IRREVERSIBLE_TERMS.items() for pattern in patterns]

PRIORITY_ORDER = {name: index for index, name in enumerate(PRIORITIES)}
SHORT_QUOTE = 70


def irreversible(*views: dict[str, Any]) -> list[str]:
    """The groups of public or irreversible actions the claims talk about."""
    found = set()
    for view in views:
        scope = view.get("scope") or {}
        text = " ".join([
            view.get("quote") or "", view.get("statement") or "", (view.get("subject") or "").replace("-", " "),
            *(scope.get("tools") or ()), *(scope.get("task_kinds") or ()),
        ])
        flat = plain(text)
        found.update(group for group, pattern in _TERMS if pattern.search(flat))
    return sorted(found)


def _other(side: str) -> str:
    return "b" if side == "a" else "a"


def _newer(x: dict[str, Any], y: dict[str, Any]) -> bool:
    """x has a date and y has none or an older one."""
    return bool(x.get("date")) and (not y.get("date") or x["date"] > y["date"])


def precedence(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any]) -> tuple[str, str | None]:
    """(rule applied, winner "a" | "b" | None) for a judged pair."""
    side = {"a": a, "b": b}
    verdict = pair["verdict"]
    if verdict == "copy":
        if quote_key(a["quote"]) == quote_key(b["quote"]):
            return "copy", None
        if pair.get("winner"):
            return "copy", pair["winner"]
        if a.get("date") and b.get("date") and a["date"] != b["date"]:
            return "copy", "a" if a["date"] > b["date"] else "b"
        return "copy", None
    # 1. a dated revocation or replacement with the owner's words
    replacing = None
    if verdict == "supersedes":
        replacing = pair["winner"]
    else:
        hinted = [s for s in ("a", "b") if side[s].get("supersedes_hint")]
        replacing = hinted[0] if len(hinted) == 1 else None
    if replacing:
        new, old = side[replacing], side[_other(replacing)]
        if new.get("date") and new["authority"] in OWNER and (not old.get("date") or old["date"] <= new["date"]):
            return "revoked_or_superseded_by_owner", replacing
    # 2. the owner's words over an agent's note
    owner_a, owner_b = a["authority"] in OWNER, b["authority"] in OWNER
    if owner_a != owner_b:
        return "owner_over_agent", "a" if owner_a else "b"
    # 3. the hierarchy; a newer lower claim with the owner's words updates the higher one
    rank_a, rank_b = LEVEL_RANK[a["level"]], LEVEL_RANK[b["level"]]
    if rank_a != rank_b:
        high, low = ("a", "b") if rank_a > rank_b else ("b", "a")
        if side[low]["authority"] in OWNER and _newer(side[low], side[high]):
            return "law_over_memory", low
        return "law_over_memory", high
    # 6 (first half). two laws: the person decides
    if a["level"] == "law":
        return "owner_decides", None
    # 4. same level: the newer date
    if a.get("date") and b.get("date") and a["date"] != b["date"]:
        return "newer_same_level", "a" if a["date"] > b["date"] else "b"
    # 5. dated over undated
    if bool(a.get("date")) != bool(b.get("date")):
        return "dated_over_undated", "a" if a.get("date") else "b"
    # 6. a tie
    return "owner_decides", None


def kind_of(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any], rule: str, winner: str | None) -> str:
    side = {"a": a, "b": b}
    if pair["verdict"] == "copy":
        return "stale_copy" if winner else "duplicate"
    if winner:
        w, other = side[winner], side[_other(winner)]
        if (w["level"] == "memory" and LEVEL_RANK[other["level"]] > LEVEL_RANK["memory"]
                and w["authority"] in OWNER and _newer(w, other)):
            return "newer_memory"
    if pair["verdict"] == "supersedes" or rule == "revoked_or_superseded_by_owner":
        return "superseded_cited"
    if rule == "dated_over_undated":
        return "undated"
    return "conflict"


def effective_winner(pair: dict[str, Any], winner: str | None) -> str | None:
    """The proposal's winner, or, for a replacement the person must decide, the judge's."""
    if winner:
        return winner
    return pair.get("winner") if pair["verdict"] == "supersedes" else None


def is_live(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any], eff: str | None) -> bool:
    """A disagreement an agent can still trip on: the losing side (or, with no winner, either) reads as in force."""
    if pair["verdict"] not in ("conflicts", "supersedes"):
        return False
    side = {"a": a, "b": b}
    if eff:
        return side[_other(eff)]["status"] in READS_IN_FORCE
    return a["status"] in READS_IN_FORCE or b["status"] in READS_IN_FORCE


def priority_of(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any], kind: str, eff: str | None) -> str:
    live = is_live(pair, a, b, eff)
    if live and irreversible(a, b):
        return "blocking"
    if pair["verdict"] == "conflicts" and live and all(
        s["status"] == "in_force" and s["level"] in ("law", "decision") and s["read_mode"] == "always" for s in (a, b)
    ):
        return "blocking"
    loser = {"a": b, "b": a}[eff] if eff else None
    if kind == "newer_memory":
        return "important"
    if kind == "superseded_cited" and loser and (
        loser["read_mode"] == "always" or (loser["status"] in READS_IN_FORCE and loser["read_mode"] == "on_task")
    ):
        return "important"
    if kind == "stale_copy" and loser and loser["read_mode"] == "always":
        return "important"
    if kind == "conflict" and live and any(s["read_mode"] in ("always", "on_task") for s in (a, b)):
        return "important"
    return "can_wait"


# --- the proposal -------------------------------------------------------------------------

LEVEL_NAMES = {
    "en": {"law": "law", "decision": "decision", "state": "state", "memory": "memory", "log": "log", "reference": "reference"},
    "pt": {"law": "lei", "decision": "decisão", "state": "estado", "memory": "memória", "log": "registro", "reference": "referência"},
}
TEMPLATES = {
    "en": {
        "duplicate": 'Same text in two files, "{qa}" ({fa}) and ({fb}): keep one as the source and the other as a mention; it can be approved with the other copies.',
        "stale_copy": 'Update the older copy "{ql}" ({fl}) to the newer wording "{qw}" ({fw}).',
        "superseded_cited": 'Take "{ql}" ({fl}) out of force: "{qw}" ({fw}{dw}) replaced it.',
        "newer_memory": 'Update the {ll} "{ql}" ({fl}) to the owner\'s newer words "{qw}" ({fw}{dw}).',
        "undated": 'Check the undated "{ql}" ({fl}): the dated "{qw}" ({fw}{dw}) holds until you say otherwise.',
        "conflict": 'Keep "{qw}" ({fw}) and change "{ql}" ({fl}): {reason}.',
        "decide": 'Decide which holds, "{qa}" ({fa}) or "{qb}" ({fb}): {none}, Lastro proposes nothing.',
        "owner_over_agent": "the owner's words win over an agent's note",
        "law_over_memory": "{lw} wins over {ll}",
        "newer_same_level": "same level, the newer date wins",
        "revoked_or_superseded_by_owner": "a dated replacement in the owner's words",
        "dated_over_undated": "the dated one wins until checked",
        "two_laws": "two laws",
        "tie": "a tie",
    },
    "pt": {
        "duplicate": 'Mesmo texto em dois arquivos, "{qa}" ({fa}) e ({fb}): manter um como fonte e o outro como menção; dá para aprovar junto com as outras cópias.',
        "stale_copy": 'Atualizar a cópia antiga "{ql}" ({fl}) para o texto novo "{qw}" ({fw}).',
        "superseded_cited": 'Tirar de vigor "{ql}" ({fl}): "{qw}" ({fw}{dw}) substituiu.',
        "newer_memory": 'Atualizar "{ql}" ({fl}, {ll}) com a fala mais nova do dono "{qw}" ({fw}{dw}).',
        "undated": 'Conferir "{ql}" ({fl}), sem data: vale o datado "{qw}" ({fw}{dw}) até você dizer o contrário.',
        "conflict": 'Manter "{qw}" ({fw}) e mudar "{ql}" ({fl}): {reason}.',
        "decide": 'Decidir qual vale, "{qa}" ({fa}) ou "{qb}" ({fb}): {none}, o Lastro não propõe.',
        "owner_over_agent": "fala do dono vence nota de agente",
        "law_over_memory": "{lw} vence {ll}",
        "newer_same_level": "mesmo nível, vale a data mais nova",
        "revoked_or_superseded_by_owner": "substituição datada com fala do dono",
        "dated_over_undated": "o datado vale até a conferência",
        "two_laws": "duas leis",
        "tie": "empate",
    },
}


def short_quote(text: str, size: int = SHORT_QUOTE) -> str:
    flat = re.sub(r"^\W+", "", normalize_text(strip_markdown(text))).replace('"', "'")  # no list marks or emoji in front
    if len(flat) <= size:
        return flat
    cut = flat[: size - 1].rsplit(" ", 1)[0]
    return (cut or flat[: size - 1]) + "…"


def file_label(view: dict[str, Any]) -> str:
    return f"{view['path'].rsplit('/', 1)[-1]}:{view['lines'][0]}"


def proposal(kind: str, rule: str, winner: str | None, a: dict[str, Any], b: dict[str, Any], lang: str = "en") -> str:
    """One sentence saying what to do, with both claims quoted short."""
    words = TEMPLATES[lang]
    for size in (SHORT_QUOTE, 40, 24):
        values = {"qa": short_quote(a["quote"], size), "qb": short_quote(b["quote"], size), "fa": file_label(a), "fb": file_label(b)}
        if winner:
            w, loser = (a, b) if winner == "a" else (b, a)
            values.update(qw=short_quote(w["quote"], size), ql=short_quote(loser["quote"], size), fw=file_label(w),
                          fl=file_label(loser), dw=f", {w['date']}" if w.get("date") else "",
                          ll=LEVEL_NAMES[lang][loser["level"]])
            reason = words.get(rule, "")
            if rule == "law_over_memory":
                names = LEVEL_NAMES[lang]
                reason = reason.format(lw=names[w["level"]], ll=names[loser["level"]])
            values["reason"] = reason
            template = words[kind] if kind in ("stale_copy", "superseded_cited", "newer_memory", "undated") else words["conflict"]
        else:
            values["none"] = words["two_laws"] if a["level"] == b["level"] == "law" else words["tie"]
            template = words["duplicate"] if kind == "duplicate" else words["decide"]
        text = template.format(**values)
        if len(text) <= MAX_STATEMENT_CHARS:
            return text
    return text[: MAX_STATEMENT_CHARS - 1] + "…"


def notebook_of(a: dict[str, Any], b: dict[str, Any]) -> str | None:
    """The notebook of a pair: the local one, or global when both are global. None: two local notebooks."""
    routes = {a["notebook"], b["notebook"]} - {"global"}
    if len(routes) > 1:
        return None
    return routes.pop() if routes else "global"


def resolve_pair(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any], lang: str = "en") -> dict[str, Any]:
    """The `resolution` record of one judged pair (copy, supersedes or conflicts)."""
    rule, winner = precedence(pair, a, b)
    kind = kind_of(pair, a, b, rule, winner)
    eff = effective_winner(pair, winner)
    notebook = notebook_of(a, b)
    if notebook is None:
        raise PairsError(f"pair {pair['id']} joins two notebooks ({a['notebook']}, {b['notebook']}): it should never have been a candidate")
    return {
        "kind": "resolution", "id": "r-" + pair["id"][2:], "pair": pair["id"], "a": a["id"], "b": b["id"],
        "notebook": notebook, "resolution_kind": kind, "priority": priority_of(pair, a, b, kind, eff),
        "proposal": proposal(kind, rule, winner, a, b, lang), "winner": winner, "rule_applied": rule, "status": "open",
    }


# --- the command ------------------------------------------------------------------------


def run_resolve(pairs_file: str | Path, claims_file: str | Path, out: str | Path, lang: str = "en") -> dict[str, Any]:
    """Write resolutions.jsonl (queue order: priority, notebook, id) and resolve-summary.json."""
    claims = load_unified(claims_file)
    views = {cid: claim_view(item) for cid, item in claims.items()}
    found: dict[str, dict[str, Any]] = {}
    skipped: Counter[str] = Counter()
    for number, pair, problem in read_jsonl(Path(pairs_file)):
        if problem or validate(pair, "pair"):
            skipped["invalid_pair"] += 1
            continue
        if pair["verdict"] in NOT_QUEUED:
            skipped[pair["verdict"]] += 1
            continue
        a, b = views.get(pair["a"]), views.get(pair["b"])
        if a is None or b is None:
            skipped["claim_unknown"] += 1
            continue
        if notebook_of(a, b) is None:
            skipped["cross_notebook"] += 1
            continue
        record = resolve_pair(pair, a, b, lang)
        problems = validate(record, "resolution")
        if problems:
            raise PairsError(f"pair {pair['id']}: the resolution breaks the contract: {'; '.join(problems)}")
        found[record["id"]] = record
    queue = sorted(found.values(), key=lambda r: (PRIORITY_ORDER[r["priority"]], r["notebook"], r["id"]))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "resolutions.jsonl", queue)

    def count(key: str) -> dict[str, int]:
        return dict(sorted(Counter(r[key] for r in queue).items()))

    summary = {
        "resolutions": len(queue),
        "by_priority": {p: sum(1 for r in queue if r["priority"] == p) for p in PRIORITIES},
        "by_rule": count("rule_applied"), "by_kind": count("resolution_kind"), "by_notebook": count("notebook"),
        "not_queued": dict(sorted(skipped.items())),
        "blocking": [{"id": r["id"], "notebook": r["notebook"], "proposal": r["proposal"]} for r in queue if r["priority"] == "blocking"],
    }
    write_json(out / "resolve-summary.json", summary)
    return summary
