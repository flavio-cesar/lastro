"""From a judged pair to an item of the decision queue: precedence, priority, proposal.

Pure functions: a pair record and the views of its two claims (as
`claims.claim_view` builds them) in, a `resolution` record out. Nothing is
decided here: every item starts `open` and only a person changes that.

Precedence (plan 4.3), tried in this order; the first that applies names the
proposal's winner and goes to `rule_applied`:

    copy                            the same claim in two places (not a conflict)
    revoked_or_superseded_by_owner  the replacing claim (the judge's winner of a `supersedes`, or,
                                    in a `conflicts`, the only side with a `supersedes_hint`) has a
                                    date and the owner's words, and is not older than the other;
                                    or the judge's winner of a `supersedes` is in force and the
                                    loser is already out of force (the notebook already records the
                                    replacement: an old rule in the owner's words, already revoked,
                                    never wins back through the rules below)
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

Kind:

    duplicate         every `copy` pair: no winner, can wait, approved in batch with the other copies;
                      except a copy whose readings disagree on force (one out of force, the other
                      still in force): that is a replacement, ruled as a `supersedes` won by the
                      out-of-force reading (`as_ruled`). Copies come in two classes (`copy_class`):
                        reinforcement  repeated on purpose: one copy carries emphasis (bold, a warning
                                       sign, IMPORTANTE/ATENÇÃO), or, with the agents' reading chains
                                       known (--boot-chain), no agent reads both files. Not an item:
                                       counted as `reinforcement` in the summary.
                        redundant      twice in the same file, or in two files one agent reads: an item
                                       that can wait, proposal "one is enough".
                      Two files with no chain known stay a plain duplicate.
    newer_memory      a newer memory in the owner's words wins over a higher claim: update it
    stale_copy        a `supersedes` whose loser is in another file and says the same thing in an
                      older version: same category, the winner in force, content words overlapping
                      by at least STALE_COPY_MIN (Jaccard)
    superseded_cited  any other replacement still written somewhere
    undated / conflict

Priority (plan 5.2), the first that applies:

    blocking   a live disagreement (a conflict, or a replacement whose loser still reads as in
               force) that touches a public or irreversible action (IRREVERSIBLE_TERMS, in the
               quote, the statement, the subject or the scope); or a conflict between two claims
               in force, both law or decision, both read always
    important  a newer memory with the owner's words over a law; a replaced claim (stale copy or
               not) that is still read always, or still reads as in force and is read on task;
               a live conflict where either side is read always or on task
    can_wait   the rest: copies, undated notes, what no agent reads often

A replacement the notebook already writes down (`already_settled`: the judge's
winner is in force, the loser already out of force and not read always) stays
an item, so the conflict is still visible, but it can wait and its proposal
says there is nothing to change: approve to close.

Not items: `different_scope` and `unrelated` pairs (not decisions), and any pair
with a side read in an agent memory index (`MEMORY.md`): each line there only
sums up a note, so a `copy` of it is a truncated mention of the note, written to
`truncated.jsonl` for the graph load (`copy_state: truncated`); other verdicts
on such a line are counted and listed in the summary.

Stale seals (`seals.jsonl`, see seals.py) become items too: kind
`superseded_cited`, rule `revoked_or_superseded_by_owner` (the revocation holds;
the text has to say so), `a` = `b` = the first claim out of force under that
seal, one item per seal line. Important; blocking when the seal or the claim
touches a public or irreversible action (plan 5.2: a rule that still reads as in
force about such an action is a live conflict).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from lastro.pairs import PairsError
from lastro.pairs.claims import LEVEL_RANK, OUT_OF_FORCE, claim_view, load_unified, read_jsonl, write_json, write_jsonl
from lastro.pairs.text import content_words, jaccard, plain
from lastro.schema.contracts import MAX_STATEMENT_CHARS, PRIORITIES, normalize_text, pair_id, strip_markdown, validate

OWNER = ("owner_quote", "owner_approved")
READS_IN_FORCE = ("in_force", "unknown")
NOT_QUEUED = ("different_scope", "unrelated")
STALE_COPY_MIN = 0.3

# Public or irreversible actions, in Portuguese and English. Matched on the
# text without accents and in lowercase, as whole words or word starts.
IRREVERSIBLE_TERMS: dict[str, tuple[str, ...]] = {
    "publish": (
        r"\bpublic(a|ar|am|ou|ado|ada|ados|adas|acao|acoes|o|os)\b", r"\bpublish\w*", r"\bpostar\b",
        r"\bpostage(m|ns)\b", r"\bpost(s|ed|ing)?\b", r"\btweet\w*", r"\bmake public\b",
        # public channels: what is written there is seen by others and stays
        r"\breddit\b", r"\bsubreddit\w*", r"\btwitter\b", r"\binstagram\b", r"\blinkedin\b", r"\btiktok\b",
        r"\byoutube\b", r"\bfacebook\b", r"\bforum\w*",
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
        return "copy", None  # a copy is a duplicate, approved in batch: no winner
    # 1. a dated revocation or replacement with the owner's words; or a replacement the notebook
    #    already records: the judge's winner is in force and the loser is already out of force
    replacing = None
    if verdict == "supersedes":
        replacing = pair["winner"]
        if side[replacing]["status"] in READS_IN_FORCE and side[_other(replacing)]["status"] in OUT_OF_FORCE:
            return "revoked_or_superseded_by_owner", replacing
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


def is_stale_copy(winner: dict[str, Any], loser: dict[str, Any]) -> bool:
    """The loser says the same thing as the winner, in an older version, in another file."""
    return (
        winner["source"] != loser["source"] and winner["category"] == loser["category"]
        and winner["status"] == "in_force"
        and jaccard(content_words(f"{winner['statement']} {winner['quote']}"),
                    content_words(f"{loser['statement']} {loser['quote']}")) >= STALE_COPY_MIN
    )


def kind_of(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any], rule: str, winner: str | None) -> str:
    side = {"a": a, "b": b}
    if pair["verdict"] == "copy":
        return "duplicate"
    if winner:
        w, other = side[winner], side[_other(winner)]
        if (w["level"] == "memory" and LEVEL_RANK[other["level"]] > LEVEL_RANK["memory"]
                and w["authority"] in OWNER and _newer(w, other)):
            return "newer_memory"
    eff = winner or (pair.get("winner") if pair["verdict"] == "supersedes" else None)
    if pair["verdict"] == "supersedes" and eff and is_stale_copy(side[eff], side[_other(eff)]):
        return "stale_copy"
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
    if kind in ("superseded_cited", "stale_copy") and loser and (
        loser["read_mode"] == "always" or (loser["status"] in READS_IN_FORCE and loser["read_mode"] == "on_task")
    ):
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
        "redundant": 'The same rule twice in one reading flow, "{qa}" ({fa}) and ({fb}): one is enough; it can be approved with the other copies.',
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
        "seal": 'Mark the text at {fs} ("{qs}") as revoked: "{q}" (line {line}) is {status}, and the text still reads as a rule in force{more}.',
        "seal_more": "; {n} claims under it are out of force",
        "settled": 'Already written in the notes: "{ql}" ({fl}) is marked {status} and "{qw}" ({fw}{dw}) holds; nothing to change, approve to close.',
        "revoked": "revoked", "suspended": "suspended", "superseded": "superseded",
    },
    "pt": {
        "duplicate": 'Mesmo texto em dois arquivos, "{qa}" ({fa}) e ({fb}): manter um como fonte e o outro como menção; dá para aprovar junto com as outras cópias.',
        "redundant": 'A mesma regra duas vezes no mesmo fluxo de leitura, "{qa}" ({fa}) e ({fb}): pode ficar uma só; dá para aprovar junto com as outras cópias.',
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
        "seal": 'Marcar como revogado o texto em {fs} ("{qs}"): "{q}" (linha {line}) está {status}, e o texto ainda parece regra em vigor{more}.',
        "seal_more": "; {n} afirmações abaixo dele estão fora de vigor",
        "settled": 'Já está escrito nas notas: "{ql}" ({fl}) está marcada como {status} e vale "{qw}" ({fw}{dw}); nada a mudar, aprove para fechar.',
        "revoked": "revogada", "suspended": "suspensa", "superseded": "substituída",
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


def proposal(kind: str, rule: str, winner: str | None, a: dict[str, Any], b: dict[str, Any], lang: str = "en",
             settled: bool = False, redundant: bool = False) -> str:
    """One sentence saying what to do, with both claims quoted short."""
    words = TEMPLATES[lang]
    for size in (SHORT_QUOTE, 40, 24):
        values = {"qa": short_quote(a["quote"], size), "qb": short_quote(b["quote"], size), "fa": file_label(a), "fb": file_label(b)}
        if winner:
            w, loser = (a, b) if winner == "a" else (b, a)
            values.update(qw=short_quote(w["quote"], size), ql=short_quote(loser["quote"], size), fw=file_label(w),
                          fl=file_label(loser), dw=f", {w['date']}" if w.get("date") else "",
                          ll=LEVEL_NAMES[lang][loser["level"]], status=words.get(loser["status"], loser["status"]))
            reason = words.get(rule, "")
            if rule == "law_over_memory":
                names = LEVEL_NAMES[lang]
                reason = reason.format(lw=names[w["level"]], ll=names[loser["level"]])
            values["reason"] = reason
            template = words[kind] if kind in ("stale_copy", "superseded_cited", "newer_memory", "undated") else words["conflict"]
            if settled:
                template = words["settled"]
        else:
            values["none"] = words["two_laws"] if a["level"] == b["level"] == "law" else words["tie"]
            template = words["decide"]
            if kind == "duplicate":
                template = words["redundant"] if redundant else words["duplicate"]
        text = template.format(**values)
        if len(text) <= MAX_STATEMENT_CHARS:
            return text
    return text[: MAX_STATEMENT_CHARS - 1] + "…"


def already_settled(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any]) -> bool:
    """A replacement the notebook already writes down: the judge's winner is in force, the loser is already out of
    force and is not read always. (When the winner is the revocation itself, it may still have to be written
    where the rule is: not settled.)"""
    if pair["verdict"] != "supersedes":
        return False
    winner, loser = (a, b) if pair["winner"] == "a" else (b, a)
    return winner["status"] in READS_IN_FORCE and loser["status"] in OUT_OF_FORCE and loser["read_mode"] != "always"


def notebook_of(a: dict[str, Any], b: dict[str, Any]) -> str | None:
    """The notebook of a pair: the local one, or global when both are global. None: two local notebooks."""
    routes = {a["notebook"], b["notebook"]} - {"global"}
    if len(routes) > 1:
        return None
    return routes.pop() if routes else "global"


def as_ruled(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """A `copy` whose two readings disagree on force, read as the replacement it is.

    The same words read twice, once out of force (the line that records the
    revocation) and once still in force (a copy that never got it), are a
    replacement, not a duplicate: the out-of-force reading wins, as the judge
    rules it ("a line that records that a rule was revoked replaces that rule").
    Without this, a copy found by its exact quote (no model) became a duplicate
    that can wait, while the same two texts sent to the judge became a replaced
    rule still cited: the item depended on which copy the pair finder took as
    canonical. Every other pair is returned as it is.
    """
    if pair["verdict"] != "copy":
        return pair
    out_a, out_b = a["status"] in OUT_OF_FORCE, b["status"] in OUT_OF_FORCE
    if out_a == out_b or not ((b if out_a else a)["status"] in READS_IN_FORCE):
        return pair
    return {**pair, "verdict": "supersedes", "winner": "a" if out_a else "b"}


# Emphasis that says a copy was written on purpose. Matched on the quote as the reader wrote it.
EMPHASIS = re.compile(r"\*\*|__|\u26a0|\U0001f534|\u2757|\u203c|\b(?:IMPORTANTE|IMPORTANT|ATEN[CÇ][AÃ]O|ATTENTION|REFOR[CÇ]O|LEMBRETE|REMINDER)\b")


def copy_class(a: dict[str, Any], b: dict[str, Any], chains: list[set[str]] | None = None) -> str:
    """"reinforcement", "redundant" or "duplicate" for two claims a `copy` pair joins (see the module text)."""
    if EMPHASIS.search(a["quote"]) or EMPHASIS.search(b["quote"]):
        return "reinforcement"
    if a["source"] == b["source"]:
        return "redundant"
    if chains is None:
        return "duplicate"
    together = any(a["source"] in chain and b["source"] in chain for chain in chains)
    return "redundant" if together else "reinforcement"


def load_chains(path: str | Path) -> list[set[str]]:
    """The source ids each agent reads (boot-chain.json of `lastro inventory`), one set per agent."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise PairsError(f"{path}: not a boot chain ({exc})") from exc
    agents = data.get("agents") if isinstance(data, dict) else None
    if not isinstance(agents, dict):
        raise PairsError(f"{path}: not a boot chain (no agents)")
    return [{e["source_id"] for e in info.get("chain", []) if isinstance(e, dict) and e.get("source_id")}
            for info in agents.values() if isinstance(info, dict)]


def resolve_pair(pair: dict[str, Any], a: dict[str, Any], b: dict[str, Any], lang: str = "en",
                 chains: list[set[str]] | None = None) -> dict[str, Any]:
    """The `resolution` record of one judged pair (copy, supersedes or conflicts)."""
    pair = as_ruled(pair, a, b)
    rule, winner = precedence(pair, a, b)
    kind = kind_of(pair, a, b, rule, winner)
    eff = effective_winner(pair, winner)
    notebook = notebook_of(a, b)
    if notebook is None:
        raise PairsError(f"pair {pair['id']} joins two notebooks ({a['notebook']}, {b['notebook']}): it should never have been a candidate")
    return {
        "kind": "resolution", "id": "r-" + pair["id"][2:], "pair": pair["id"], "a": a["id"], "b": b["id"],
        "notebook": notebook, "resolution_kind": kind, "priority": priority_of(pair, a, b, kind, eff),
        "proposal": proposal(kind, rule, winner, a, b, lang, settled=already_settled(pair, a, b) and winner == pair["winner"],
                             redundant=kind == "duplicate" and copy_class(a, b, chains) == "redundant"),
        "winner": winner, "rule_applied": rule, "status": "open",
    }


def resolve_seals(seals: list[dict[str, Any]], views: dict[str, dict[str, Any]], lang: str = "en") -> list[dict[str, Any]]:
    """One item per stale seal line: mark the text as revoked."""
    words = TEMPLATES[lang]
    by_line: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for seal in seals:
        if seal.get("claim") in views:
            by_line.setdefault((seal["source"], seal["seal_line"]), []).append(seal)
    items = []
    for (source, line), group in sorted(by_line.items()):
        group.sort(key=lambda s: (s["claim_lines"][0], s["claim"]))
        first = group[0]
        view = views[first["claim"]]
        more = words["seal_more"].format(n=len(group)) if len(group) > 1 else ""
        fs = f"{first['path'].rsplit('/', 1)[-1]}:{line}"
        for size in (SHORT_QUOTE, 40, 24):
            text = words["seal"].format(fs=fs, qs=short_quote(first["seal_text"], size), q=short_quote(view["quote"], size),
                                        line=first["claim_lines"][0], status=words[first["status"]], more=more)
            if len(text) <= MAX_STATEMENT_CHARS:
                break
        else:
            text = text[: MAX_STATEMENT_CHARS - 1] + "…"
        public = irreversible(view, {"quote": first["seal_text"]})
        pid = pair_id(first["claim"], f"seal:{source}:{line}")
        items.append({
            "kind": "resolution", "id": "r-" + pid[2:], "pair": f"seal:{source}:{line}", "a": first["claim"],
            "b": first["claim"], "notebook": view["notebook"], "resolution_kind": "superseded_cited",
            "priority": "blocking" if public else "important", "proposal": text, "winner": None,
            "rule_applied": "revoked_or_superseded_by_owner", "status": "open",
        })
    return items


def load_seals(path: Path) -> list[dict[str, Any]]:
    found = []
    for number, record, problem in read_jsonl(path):
        if problem or not isinstance(record, dict) or record.get("kind") != "seal":
            raise PairsError(f"{path}, line {number}: not a seal record ({problem or 'kind is not seal'})")
        found.append(record)
    return found


# --- the command ------------------------------------------------------------------------


def run_resolve(pairs_file: str | Path, claims_file: str | Path, out: str | Path, lang: str = "en",
                seals_file: str | Path | None = None, boot_chain: str | Path | None = None) -> dict[str, Any]:
    """Write resolutions.jsonl (queue order: priority, notebook, id), truncated.jsonl and resolve-summary.json.

    Stale seals come from `seals_file`, or from the seals.jsonl next to the claims file when there is one.
    `boot_chain` (boot-chain.json) tells a copy repeated across reading chains (a reinforcement, not an
    item) from one repeated inside a chain.
    """
    chains = load_chains(boot_chain) if boot_chain else None
    reinforcement: list[str] = []
    claims = load_unified(claims_file)
    views = {cid: claim_view(item) for cid, item in claims.items()}
    found: dict[str, dict[str, Any]] = {}
    truncated: list[dict[str, Any]] = []
    index_other: list[str] = []
    skipped: Counter[str] = Counter()
    settled = 0
    for _, pair, problem in read_jsonl(Path(pairs_file)):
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
        if a["memory_index"] or b["memory_index"]:
            if pair["verdict"] == "copy" and a["memory_index"] != b["memory_index"]:
                index, note = (a, b) if a["memory_index"] else (b, a)
                truncated.append({"kind": "truncated_mention", "pair": pair["id"], "index_claim": index["id"],
                                  "note_claim": note["id"], "index_path": index["path"], "index_lines": index["lines"],
                                  "note_path": note["path"], "note_lines": note["lines"]})
                skipped["memory_index_mention"] += 1
            else:
                index_other.append(pair["id"])
                skipped["memory_index_other"] += 1
            continue
        if as_ruled(pair, a, b)["verdict"] == "copy" and copy_class(a, b, chains) == "reinforcement":
            reinforcement.append(pair["id"])
            skipped["reinforcement"] += 1
            continue
        if already_settled(pair, a, b):
            settled += 1
        record = resolve_pair(pair, a, b, lang, chains)
        problems = validate(record, "resolution")
        if problems:
            raise PairsError(f"pair {pair['id']}: the resolution breaks the contract: {'; '.join(problems)}")
        found[record["id"]] = record
    seals_path = Path(seals_file) if seals_file else Path(claims_file).with_name("seals.jsonl")
    seals = load_seals(seals_path) if seals_path.is_file() else []
    for record in resolve_seals(seals, views, lang):
        problems = validate(record, "resolution")
        if problems:
            raise PairsError(f"seal {record['pair']}: the resolution breaks the contract: {'; '.join(problems)}")
        found[record["id"]] = record
    queue = sorted(found.values(), key=lambda r: (PRIORITY_ORDER[r["priority"]], r["notebook"], r["id"]))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "resolutions.jsonl", queue)
    write_jsonl(out / "truncated.jsonl", truncated)

    def count(key: str) -> dict[str, int]:
        return dict(sorted(Counter(r[key] for r in queue).items()))

    summary = {
        "resolutions": len(queue),
        "by_priority": {p: sum(1 for r in queue if r["priority"] == p) for p in PRIORITIES},
        "by_rule": count("rule_applied"), "by_kind": count("resolution_kind"), "by_notebook": count("notebook"),
        "from_seals": sum(1 for r in queue if r["pair"].startswith("seal:")),
        "seals_file": seals_path.as_posix() if seals_path.is_file() else None,
        "truncated_mentions": len(truncated), "memory_index_other_pairs": sorted(index_other),
        "already_settled": settled, "not_queued": dict(sorted(skipped.items())),
        "reinforcement_pairs": sorted(reinforcement), "boot_chain": Path(boot_chain).as_posix() if boot_chain else None,
        "blocking": [{"id": r["id"], "notebook": r["notebook"], "proposal": r["proposal"]} for r in queue if r["priority"] == "blocking"],
    }
    write_json(out / "resolve-summary.json", summary)
    return summary
