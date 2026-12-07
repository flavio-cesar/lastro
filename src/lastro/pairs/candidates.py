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

Content words are the words of the statement and the quote, lowercased,
without accents, without the short list of empty words below (articles,
prepositions, and on purpose the polarity words "sempre/nunca/always/never",
so that "always X" and "never X" look alike), a final "s" taken off words
longer than four letters.

Thresholds, chosen on the fictitious fixtures and to be checked on the first
real run (they are constants, so the run can move them and say so):

    LEXICAL_MIN = 0.5        half the content words in common: two wordings of one rule
    SCOPE_LEXICAL_MIN = 0.25 with a shared scope, a quarter is enough to look
    STATUS_LEXICAL_MIN = 0.25
    TOP_K = 5                per claim, the 5 best partners by score (same subject +0.5,
                             shared scope +0.1, plus the Jaccard); a pair stays when it is in
                             the best 5 of either claim
    STATUS_TOP_K = 10        per out-of-force claim, its 10 best in-force partners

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
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from lastro.pairs import PairsError
from lastro.pairs.claims import (
    LEVEL_RANK, OUT_OF_FORCE, READ_RANK, claim_view, read_verified, unify, write_json, write_jsonl,
)
from lastro.schema.contracts import normalize_text, pair_id, strip_markdown

LEXICAL_MIN = 0.5
SCOPE_LEXICAL_MIN = 0.25
STATUS_LEXICAL_MIN = 0.25
TOP_K = 5
STATUS_TOP_K = 10
SUBJECT_BONUS = 0.5
SCOPE_BONUS = 0.1
FREQUENT_WORD_SHARE = 0.02
FREQUENT_WORD_MIN = 50

# Accents are taken off before this list is used.
STOPWORDS = frozenset("""
a o as os um uma uns umas de da do das dos em na no nas nos num numa por pelo pela pelos pelas para pra pro
com sem e ou que se ser sao foi era esta este isso isto essa esse aquele aquela ao aos como mais mas muito ja
so tambem quando onde seu sua seus suas ele ela eles elas lhe nao sim sempre nunca todo toda todos todas cada
ate apos antes depois entre sobre ter tem vai vao fica ficam deve devem pode podem agente agentes regra
the an of to in on at for with without and or is are be been was were it its this that these those by from as
not no never always do does did only also any each every all their there than then into before after must
should can may will agent agents rule
""".split())

_WORD = re.compile(r"[a-z0-9]+")
_LEAD = re.compile(r"^\W+")
_TRAIL = re.compile(r"\W+$")


def plain(text: str) -> str:
    """Lowercase, no accents, no emphasis markers."""
    decomposed = unicodedata.normalize("NFKD", strip_markdown(text).casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def content_words(text: str) -> frozenset[str]:
    words = set()
    for word in _WORD.findall(plain(text)):
        if word in STOPWORDS or (len(word) < 3 and not word.isdigit()):
            continue
        if len(word) > 4 and word.endswith("s"):
            word = word[:-1]
        words.add(word)
    return frozenset(words)


def quote_key(quote: str) -> str:
    """What two quotes share when they are the same text: words in order, case, list marks and end punctuation aside."""
    text = normalize_text(strip_markdown(quote)).casefold()
    return _TRAIL.sub("", _LEAD.sub("", text))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    shared = len(a & b)
    return shared / (len(a) + len(b) - shared)


def scope_tokens(scope: dict[str, Any]) -> frozenset[str]:
    out = set()
    for key, mark in (("projects", "p"), ("tools", "t"), ("task_kinds", "k")):
        for item in scope.get(key) or ():
            out.add(f"{mark}:{plain(item).strip()}")
    return frozenset(out)


class _Member:
    __slots__ = ("view", "local", "words", "key", "scope", "out", "state")

    def __init__(self, view: dict[str, Any], local: bool) -> None:
        self.view = view
        self.local = local
        self.words = content_words(f"{view['statement']} {view['quote']}")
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

    for pair in sorted(kept | set(status)):
        i, j = pair
        reasons, score, jac = info.get(pair, (set(), 0.0, 0.0))
        if pair in status:
            reasons = reasons | {"status"}
            score = max(score, status[pair][0])
            jac = status[pair][1]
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
        "by_reason": {k: stats[k] for k in ("same_quote", "same_subject", "shared_scope", "lexical", "status")},
        "by_notebook": per_notebook, "dropped_by_cap": stats["capped"],
        "frequent_words_skipped": stats["frequent_words_skipped"],
        "thresholds": {"lexical_min": LEXICAL_MIN, "scope_lexical_min": SCOPE_LEXICAL_MIN,
                       "status_lexical_min": STATUS_LEXICAL_MIN, "top_k": TOP_K, "status_top_k": STATUS_TOP_K},
    }
    summary["by_reason"]["same_quote"] = stats["copy"]
    return found, summary


# --- the command ------------------------------------------------------------------------


def _notebook_roots(workspace_file: str | Path) -> tuple[list[str], list[tuple[str, Path]]]:
    from lastro import inventory
    from lastro.schema.profile import ProfileError

    try:
        ws, profiles = inventory.load(workspace_file)
    except (ProfileError, OSError) as exc:
        raise PairsError(f"{workspace_file}: {exc}") from exc
    names = [entry.name for entry in ws.all_notebooks()]
    roots = [(name, p.root) for name, p in profiles.items()] + [(m.name, m.path) for m in ws.agent_memory]
    return names, roots


def check_out(out: Path, roots: list[tuple[str, Path]]) -> None:
    """Lastro never writes in a notebook or an agent memory."""
    from lastro.guard import GuardError

    target = out.resolve()
    for name, root in roots:
        root = root.resolve()
        if target == root or root in target.parents:
            raise GuardError(f"the output folder {target.as_posix()} is inside {name} ({root.as_posix()}); pick a folder outside every notebook")


def run_pairs(verified: list[str | Path], inventory_file: str | Path, workspace_file: str | Path, out: str | Path) -> dict[str, Any]:
    """Unify the claims, find the candidates, write the four files. Returns the summary."""
    from lastro.verify import VerifyError
    from lastro.verify.ledger import load_inventory

    out = Path(out)
    names, roots = _notebook_roots(workspace_file)
    check_out(out, roots)
    try:
        inventory = load_inventory(inventory_file)
    except VerifyError as exc:
        raise PairsError(str(exc)) from exc
    entries, read_stats = read_verified(verified)
    unified, held, unify_stats = unify(entries, inventory, names)
    found, cand_stats = find(unified)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "claims.jsonl", unified)
    write_jsonl(out / "claims-held.jsonl", held)
    write_jsonl(out / "candidates.jsonl", found)
    summary = {"read": read_stats, "claims": unify_stats, "candidates": cand_stats, "notebooks": names}
    write_json(out / "pairs-summary.json", summary)
    return summary
