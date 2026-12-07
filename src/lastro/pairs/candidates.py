"""The pairs worth judging, found with no model.

Comparing every claim with every other would send the whole notebook to a
model. Instead, inside each notebook, and between each notebook and the
global notebook (never a notebook against another), a pair becomes a
candidate when:

    same_quote    the same normalized quote in two different files: a `copy` pair
                  right away, never sent to a judge (a group of copies is joined
                  to one canonical copy, not every copy to every copy)
    same_subject  both claims carry the same `subject`
    shared_scope  they share a project, tool or kind of task and their content
                  words overlap by at least SCOPE_LEXICAL_MIN (Jaccard)
    lexical       their content words overlap by at least LEXICAL_MIN
    status        one is superseded, revoked or suspended and the other is in force,
                  on the same subject (or, when either has no subject, with words
                  overlapping by at least STATUS_LEXICAL_MIN)
    hint          one says it replaces, updates or revokes something (its
                  `supersedes_hint`, or a phrase such as "isso substitui X", "agora
                  é Y, não X", "em vez de X", "replaces X", "no longer X"), and the
                  other mentions what X names, however low their word overlap:
                  a quoted phrase of X, at least two of its key words (one, when X
                  has only one; a key word also matches a longer or shorter form
                  of five letters or more), or a date of X equal to the other's date
                  together with one key word (a date alone matched half the notebook
                  in the first real run)

Content words are those of `lastro.pairs.text`. The key words of X are its
content words minus the vocabulary of replacing itself (HINT_GENERIC_WORDS),
numbers, and the words found in more than a tenth of the pool's claims (at
least HINT_FREQUENT_MIN of them), such as the owner's name.

Thresholds, chosen on the fictitious fixtures and to be checked on the first
real run (they are constants, so the run can move them and say so):

    LEXICAL_MIN = 0.5        half the content words in common: two wordings of one rule
    SCOPE_LEXICAL_MIN = 0.25 with a shared scope, a quarter is enough to look
    STATUS_LEXICAL_MIN = 0.25
    TOP_K = 5                per claim, the 5 best partners by score (same subject +0.5,
                             shared scope +0.1, plus the Jaccard); a pair stays when it is in
                             the best 5 of either claim
    STATUS_TOP_K = 10        per out-of-force claim, its 10 best in-force partners
    HINT_TOP_K = 6           per claim that names what it replaces, its 6 best matches

Never a candidate: two State claims (a newer state wins alone, plan 4.1:
an old state is not a conflict), and two claims that are both out of force
(no rule in force is at stake). A word found in more than 2% of a notebook's
claims (and at least 50 of them) does not open a pair by itself; it still
counts in the Jaccard.

`candidates.jsonl`, one line per pair, sorted by pair id:

    {"kind": "candidate", "pair_id", "notebook", "verdict": "copy" | null, "reasons": [...],
     "score", "jaccard", "a": {claim view}, "b": {claim view}}

`a` is the claim with the smaller id, as `contracts.pair_id` sorts them.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from lastro.pairs import PairsError
from lastro.pairs.claims import (
    LEVEL_RANK, OUT_OF_FORCE, READ_RANK, claim_view, read_verified, unify, write_json, write_jsonl,
)
from lastro.pairs.text import STOPWORDS, content_words, jaccard, plain, quote_key  # noqa: F401 (used by callers)
from lastro.schema.contracts import normalize_text, pair_id

LEXICAL_MIN = 0.5
SCOPE_LEXICAL_MIN = 0.25
STATUS_LEXICAL_MIN = 0.25
TOP_K = 5
STATUS_TOP_K = 10
HINT_TOP_K = 6
SUBJECT_BONUS = 0.5
SCOPE_BONUS = 0.1
FREQUENT_WORD_SHARE = 0.02
FREQUENT_WORD_MIN = 50
HINT_FREQUENT_SHARE = 0.1
HINT_FREQUENT_MIN = 5
HINT_PREFIX_MIN = 5

# Where a text says what it replaces: the group is X. Matched on the text without accents, in lowercase.
REPLACE_PATTERNS = (
    re.compile(r"\bagora\b[^.;!?]*?,?\s+nao\s+(?:mais\s+)?(?:e\s+)?([^.;!?]+)"),
    re.compile(
        r"\b(?:substitui|substituiu|substituindo|substituira|atualiza|atualizou|revoga|revogou|anula|anulou|"
        r"cancela|cancelou|no lugar d[aoe]s?|em vez d[aoe]s?|ao inves d[aoe]s?)\s+([^.;!?]+)"
    ),
    re.compile(r"\b(?:replaces?|replaced|supersedes?|superseded|updates?|revokes?|revoked|overrides?|instead of|no longer)\s+([^.;!?]+)"),
)
HINT_GENERIC_WORDS = frozenset("""
regra padrao decisao nova novo antiga antigo anterior versao substitui substituida substituido removida removido
revogada revogado suspensa suspenso atualizacao old new previous version decision pattern replaced removed revoked
fazer faz feito hoje ainda primeiro primeira grande pequeno mandava mandar enviar usar passa passar manda
""".split())
_QUOTED = re.compile(r"[\"'`]([^\"'`]{3,60})[\"'`]")
_DATE_BR = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def hint_texts(view: dict[str, Any]) -> list[str]:
    """What a claim says it replaces: its supersedes_hint and every X of REPLACE_PATTERNS, plain."""
    texts = [plain(normalize_text(view["supersedes_hint"]))] if view.get("supersedes_hint") else []
    for text in (view["quote"], view["statement"]):
        flat = plain(normalize_text(text))
        for pattern in REPLACE_PATTERNS:
            texts += [m.group(1).strip() for m in pattern.finditer(flat)]
    return [t for t in dict.fromkeys(texts) if t]


def hint_keys(texts: list[str], frequent: set[str]) -> tuple[set[str], set[str], set[tuple[str | None, int, int]]]:
    """(quoted phrases, key words, dates) of what a claim says it replaces."""
    phrases, words, dates = set(), set(), set()
    for text in texts:
        phrases.update(p.strip() for p in _QUOTED.findall(text) if p.strip())
        words.update(w for w in content_words(text) if not w.isdigit() and w not in HINT_GENERIC_WORDS and w not in frequent)
        for day, month, year in _DATE_BR.findall(text):
            if 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
                dates.add((year or None, int(month), int(day)))
        for year, month, day in _DATE_ISO.findall(text):
            dates.add((year, int(month), int(day)))
    return phrases, words, dates


def _word_hits(keys: set[str], words: frozenset[str]) -> int:
    hits = 0
    for key in keys:
        if key in words or any(
            min(len(key), len(w)) >= HINT_PREFIX_MIN and (w.startswith(key) or key.startswith(w)) for w in words
        ):
            hits += 1
    return hits


def scope_tokens(scope: dict[str, Any]) -> frozenset[str]:
    out = set()
    for key, mark in (("projects", "p"), ("tools", "t"), ("task_kinds", "k")):
        for item in scope.get(key) or ():
            out.add(f"{mark}:{plain(item).strip()}")
    return frozenset(out)


class _Member:
    __slots__ = ("view", "local", "words", "key", "scope", "out", "state", "flat", "hint_words")

    def __init__(self, view: dict[str, Any], local: bool) -> None:
        self.view = view
        self.local = local
        self.words = content_words(f"{view['statement']} {view['quote']}")
        with_subject = f"{view['statement']} {view['quote']} {(view.get('subject') or '').replace('-', ' ')}"
        self.flat = plain(normalize_text(with_subject))
        self.hint_words = content_words(with_subject)
        self.key = quote_key(view["quote"])
        self.scope = scope_tokens(view["scope"])
        self.out = view["status"] in OUT_OF_FORCE
        self.state = view["category"] == "state"


def _record(a: _Member, b: _Member, notebook: str, reasons: set[str], score: float, jac: float, verdict: str | None) -> dict[str, Any]:
    first, second = sorted((a, b), key=lambda m: m.view["id"])
    return {
        "kind": "candidate", "pair_id": pair_id(first.view["id"], second.view["id"]), "notebook": notebook,
        "verdict": verdict, "reasons": sorted(reasons), "score": round(score, 3), "jaccard": round(jac, 3),
        "a": first.view, "b": second.view,
    }


def _pool(local: list[dict[str, Any]], others: list[dict[str, Any]], notebook: str, stats: Counter[str]) -> list[dict[str, Any]]:
    """The candidates among `local` and between `local` and `others` (never two of `others`)."""
    members = [_Member(v, True) for v in local] + [_Member(v, False) for v in others]
    n = len(members)
    out: list[dict[str, Any]] = []
    taken: set[tuple[int, int]] = set()

    def allowed(i: int, j: int) -> bool:
        x, y = members[i], members[j]
        return i != j and (x.local or y.local) and not (x.state and y.state)

    # 1. the same quote in two files: copy pairs, joined to one canonical copy
    groups: dict[str, list[int]] = defaultdict(list)
    for i, m in enumerate(members):
        if m.key:
            groups[m.key].append(i)
    for key in sorted(groups):
        group = groups[key]
        if len(group) < 2:
            continue
        canonical = min(group, key=lambda i: (
            -LEVEL_RANK[members[i].view["level"]], -READ_RANK[members[i].view["read_mode"]], members[i].view["id"]))
        for i in sorted(group, key=lambda i: members[i].view["id"]):
            if i == canonical or not allowed(i, canonical) or members[i].view["source"] == members[canonical].view["source"]:
                continue
            pair = (min(i, canonical), max(i, canonical))
            if pair in taken:
                continue
            taken.add(pair)
            x, y = members[i], members[canonical]
            out.append(_record(x, y, notebook, {"same_quote"}, 1.0, jaccard(x.words, y.words), "copy"))
            stats["copy"] += 1

    def judged_ok(i: int, j: int) -> bool:
        return allowed(i, j) and (min(i, j), max(i, j)) not in taken and not (members[i].out and members[j].out)

    # 2. pairs that share a rarer word or a subject
    index: dict[str, list[int]] = defaultdict(list)
    for i, m in enumerate(members):
        for word in m.words:
            index[word].append(i)
    limit = max(FREQUENT_WORD_MIN, int(n * FREQUENT_WORD_SHARE))
    near: set[tuple[int, int]] = set()
    for word in sorted(index):
        posting = index[word]
        if len(posting) > limit:
            stats["frequent_words_skipped"] += 1
            continue
        for x in range(len(posting)):
            for y in range(x + 1, len(posting)):
                near.add((posting[x], posting[y]))
    by_subject: dict[str, list[int]] = defaultdict(list)
    for i, m in enumerate(members):
        if m.view["subject"]:
            by_subject[m.view["subject"]].append(i)
    for group in by_subject.values():
        for x in range(len(group)):
            for y in range(x + 1, len(group)):
                near.add((min(group[x], group[y]), max(group[x], group[y])))

    info: dict[tuple[int, int], tuple[set[str], float, float]] = {}
    for i, j in sorted(near):
        if not judged_ok(i, j):
            continue
        x, y = members[i], members[j]
        jac = jaccard(x.words, y.words)
        same_subject = bool(x.view["subject"]) and x.view["subject"] == y.view["subject"]
        shared_scope = bool(x.scope & y.scope)
        reasons = set()
        if same_subject:
            reasons.add("same_subject")
        if shared_scope and jac >= SCOPE_LEXICAL_MIN:
            reasons.add("shared_scope")
        if jac >= LEXICAL_MIN:
            reasons.add("lexical")
        if reasons:
            score = jac + SUBJECT_BONUS * same_subject + SCOPE_BONUS * shared_scope
            info[(i, j)] = (reasons, score, jac)

    partners: dict[int, list[tuple[float, str, tuple[int, int]]]] = defaultdict(list)
    for pair, (_, score, _) in info.items():
        i, j = pair
        partners[i].append((-score, members[j].view["id"], pair))
        partners[j].append((-score, members[i].view["id"], pair))
    kept: set[tuple[int, int]] = set()
    for i, items in partners.items():
        kept.update(pair for _, _, pair in sorted(items)[:TOP_K])
    stats["capped"] += len(info) - len(kept)

    # 3. out of force against in force, on the same subject
    status: dict[tuple[int, int], tuple[float, float]] = {}
    for i, m in enumerate(members):
        if not m.out:
            continue
        found = []
        for j, other in enumerate(members):
            if other.view["status"] != "in_force" or not judged_ok(i, j):
                continue
            jac = jaccard(m.words, other.words)
            if m.view["subject"] and other.view["subject"]:
                if m.view["subject"] != other.view["subject"]:
                    continue
            elif jac < STATUS_LEXICAL_MIN:
                continue
            score = jac + SUBJECT_BONUS * (m.view["subject"] == other.view["subject"] and bool(m.view["subject"]))
            found.append((-score, other.view["id"], (min(i, j), max(i, j)), jac))
        found.sort()
        stats["capped"] += max(0, len(found) - STATUS_TOP_K)
        for neg, _, pair, jac in found[:STATUS_TOP_K]:
            status[pair] = (-neg, jac)

    # 4. a claim that names what it replaces, against the claims that mention it
    df: Counter[str] = Counter(word for m in members for word in m.hint_words)
    frequent = {w for w, count in df.items() if count > max(HINT_FREQUENT_MIN, HINT_FREQUENT_SHARE * n)}
    hinted: dict[tuple[int, int], float] = {}
    for i, m in enumerate(members):
        texts = hint_texts(m.view)
        if not texts:
            continue
        phrases, keys, dates = hint_keys(texts, frequent)
        if not (phrases or keys or dates):
            continue
        stats["hinted_claims"] += 1
        found_h = []
        for j, other in enumerate(members):
            if not judged_ok(i, j):
                continue
            said = sum(1 for p in phrases if p in other.flat)
            hits = _word_hits(keys, other.hint_words)
            date = other.view.get("date")
            dated = bool(date) and any(
                (year is None or date[:4] == year) and int(date[5:7]) == month and int(date[8:10]) == day
                for year, month, day in dates
            )
            # a date alone matches half a notebook: it counts only next to a phrase or a key word
            if not (said or (keys and hits >= min(2, len(keys))) or (dated and hits >= 1)):
                continue
            score = 3 * said + hits + 2 * dated + jaccard(m.words, other.words)
            found_h.append((-score, other.view["id"], (min(i, j), max(i, j))))
        found_h.sort()
        stats["capped"] += max(0, len(found_h) - HINT_TOP_K)
        for neg, _, pair in found_h[:HINT_TOP_K]:
            hinted[pair] = max(hinted.get(pair, 0.0), -neg)

    for pair in sorted(kept | set(status) | set(hinted)):
        i, j = pair
        reasons, score, jac = info.get(pair, (set(), 0.0, jaccard(members[i].words, members[j].words)))
        if pair in status:
            reasons = reasons | {"status"}
            score = max(score, status[pair][0])
            jac = status[pair][1]
        if pair in hinted:
            reasons = reasons | {"hint"}
            score = max(score, hinted[pair])
        out.append(_record(members[i], members[j], notebook, reasons, score, jac, None))
        for reason in reasons:
            stats[reason] += 1
        stats["to_judge"] += 1
    return out


def find(unified: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every candidate of every notebook (sorted by pair id) and the counts."""
    by_route: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in unified:
        by_route[item["route"]].append(claim_view(item))
    glob = by_route.get("global", [])
    stats: Counter[str] = Counter()
    per_notebook: dict[str, int] = {}
    found: list[dict[str, Any]] = []
    for notebook in sorted(r for r in by_route if r != "global"):
        pairs = _pool(by_route[notebook], glob, notebook, stats)
        per_notebook[notebook] = len(pairs)
        found += pairs
    if glob:
        pairs = _pool(glob, [], "global", stats)
        per_notebook["global"] = len(pairs)
        found += pairs
    found.sort(key=lambda r: r["pair_id"])
    summary = {
        "candidates": len(found), "copies": stats["copy"], "to_judge": stats["to_judge"],
        "by_reason": {k: stats[k] for k in ("same_quote", "same_subject", "shared_scope", "lexical", "status", "hint")},
        "by_notebook": per_notebook, "dropped_by_cap": stats["capped"], "claims_naming_what_they_replace": stats["hinted_claims"],
        "frequent_words_skipped": stats["frequent_words_skipped"],
        "thresholds": {"lexical_min": LEXICAL_MIN, "scope_lexical_min": SCOPE_LEXICAL_MIN,
                       "status_lexical_min": STATUS_LEXICAL_MIN, "top_k": TOP_K, "status_top_k": STATUS_TOP_K,
                       "hint_top_k": HINT_TOP_K},
    }
    summary["by_reason"]["same_quote"] = stats["copy"]
    return found, summary


# --- the command ------------------------------------------------------------------------


def _notebook_roots(workspace_file: str | Path) -> tuple[list[str], list[tuple[str, Path]], dict[str, Any]]:
    from lastro import inventory
    from lastro.schema.profile import ProfileError

    try:
        ws, profiles = inventory.load(workspace_file)
    except (ProfileError, OSError) as exc:
        raise PairsError(f"{workspace_file}: {exc}") from exc
    names = [entry.name for entry in ws.all_notebooks()]
    roots = [(name, p.root) for name, p in profiles.items()] + [(m.name, m.path) for m in ws.agent_memory]
    return names, roots, profiles


def check_out(out: Path, roots: list[tuple[str, Path]]) -> None:
    """Lastro never writes in a notebook or an agent memory."""
    from lastro.guard import GuardError

    target = out.resolve()
    for name, root in roots:
        root = root.resolve()
        if target == root or root in target.parents:
            raise GuardError(f"the output folder {target.as_posix()} is inside {name} ({root.as_posix()}); pick a folder outside every notebook")


def run_pairs(verified: list[str | Path], inventory_file: str | Path, workspace_file: str | Path, out: str | Path) -> dict[str, Any]:
    """Unify the claims, find the candidates and the stale seals, write the five files. Returns the summary."""
    from lastro.pairs.seals import find_seals
    from lastro.verify import VerifyError
    from lastro.verify.ledger import load_inventory

    out = Path(out)
    names, roots, profiles = _notebook_roots(workspace_file)
    check_out(out, roots)
    try:
        inventory = load_inventory(inventory_file)
    except VerifyError as exc:
        raise PairsError(str(exc)) from exc
    entries, read_stats = read_verified(verified)
    unified, held, unify_stats = unify(entries, inventory, names)
    found, cand_stats = find(unified)
    seals, seal_stats = find_seals(unified, inventory, profiles, Path(inventory_file).parent)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "claims.jsonl", unified)
    write_jsonl(out / "claims-held.jsonl", held)
    write_jsonl(out / "candidates.jsonl", found)
    write_jsonl(out / "seals.jsonl", seals)
    summary = {"read": read_stats, "claims": unify_stats, "candidates": cand_stats, "seals": seal_stats, "notebooks": names}
    write_json(out / "pairs-summary.json", summary)
    return summary
