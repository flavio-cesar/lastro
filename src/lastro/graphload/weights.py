"""The weight of a claim: a small sum, always shown with its reason (plan, 4.3).

    hierarchy   a rule read in a law file 5 (law, instructions, skill or index),
                decision 4, state 3, memory 2, a rule only mentioned in a log,
                agenda, plan or loose note 1, reference 0. A rule takes the
                best file it is mentioned in: state file 3, memory note 2.
    reach       always read +2, read on task +1 (the best mention)
    citations   up to +2: min(2, floor(log2(number of mentions)))
    confirmed   +1 when a person said it or approved it (owner_quote,
                owner_approved) on a date at most 90 days before today

`weight_why` explains the sum in a few words, in the order above, naming only
what added points besides the hierarchy, in the language asked for (`lang`,
English by default):

    en  "law · always read · 4 mentions · confirmed on 2026-12-05"
    pt  "lei · sempre lida · 4 menções · confirmada em 05/12"

Weight never decides a conflict. Precedence does (contracts.PRECEDENCE_RULES),
and recency only breaks ties when two weights are equal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Iterable

LAW_KINDS = frozenset({"law", "instructions", "skill", "index"})
CONFIRMATION_DAYS = 90
LANGS = ("en", "pt")

LABELS = {
    "en": {
        "law": "law", "decision": "decision", "state": "state", "memory": "memory", "log": "log", "reference": "reference",
        "always": "always read", "on_task": "read on task", "mentions": "{n} mentions", "confirmed": "confirmed on {iso}",
    },
    "pt": {
        "law": "lei", "decision": "decisão", "state": "estado", "memory": "memória", "log": "registro", "reference": "referência",
        "always": "sempre lida", "on_task": "lida por tarefa", "mentions": "{n} menções", "confirmed": "confirmada em {dm}",
    },
}

# category -> points. A rule is placed by the files it is mentioned in.
_FIXED = {"decision": 4, "state": 3, "memory": 2, "reference": 0}


@dataclass(frozen=True)
class Weight:
    value: int
    why: str
    parts: tuple[tuple[str, int], ...]  # (label, points) of every term that counted


def _words(lang: str) -> dict[str, str]:
    if lang not in LABELS:
        raise ValueError(f"lang must be one of {', '.join(LANGS)}")
    return LABELS[lang]


def hierarchy(category: str, source_kinds: Iterable[str], lang: str = "en") -> tuple[int, str]:
    """Points and label of the hierarchy term."""
    words = _words(lang)
    if category in _FIXED:
        return _FIXED[category], words[category]
    if category != "rule":
        raise ValueError(f"unknown category {category!r}")
    kinds = set(source_kinds)
    if kinds & LAW_KINDS:
        return 5, words["law"]
    if "state" in kinds:
        return 3, words["state"]
    if "memory" in kinds:
        return 2, words["memory"]
    return 1, words["log"]


def reach(read_modes: Iterable[str], lang: str = "en") -> tuple[int, str]:
    modes = set(read_modes)
    if "always" in modes:
        return 2, _words(lang)["always"]
    if "on_task" in modes:
        return 1, _words(lang)["on_task"]
    return 0, ""


def citations(mentions: int, lang: str = "en") -> tuple[int, str]:
    if mentions < 2:
        return 0, ""
    return min(2, int(math.floor(math.log2(mentions)))), _words(lang)["mentions"].format(n=mentions)


def _as_date(value: str | date | None) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def confirmed(authority: str | None, when: str | date | None, today: str | date, lang: str = "en") -> tuple[int, str]:
    """+1 when a person stands behind it, dated at most 90 days before today (never in the future)."""
    if authority not in ("owner_quote", "owner_approved"):
        return 0, ""
    day, now = _as_date(when), _as_date(today)
    if day is None or now is None:
        return 0, ""
    age = (now - day).days
    if 0 <= age <= CONFIRMATION_DAYS:
        return 1, _words(lang)["confirmed"].format(iso=day.isoformat(), dm=f"{day.day:02d}/{day.month:02d}")
    return 0, ""


def compute(
    category: str,
    source_kinds: Iterable[str],
    read_modes: Iterable[str],
    mentions: int,
    authority: str | None,
    when: str | date | None,
    today: str | date,
    lang: str = "en",
) -> Weight:
    """The weight of one claim node and the sentence that explains it, in `lang` (en or pt)."""
    terms = [
        hierarchy(category, source_kinds, lang),
        reach(read_modes, lang),
        citations(mentions, lang),
        confirmed(authority, when, today, lang),
    ]
    parts = tuple((label, points) for i, (points, label) in enumerate(terms) if i == 0 or points)
    return Weight(value=sum(points for points, _ in terms), why=" · ".join(label for label, _ in parts), parts=parts)
