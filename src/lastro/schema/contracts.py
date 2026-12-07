"""The record formats of Lastro v2, and a validator for each.

Every block that writes or reads one of these records uses this module, so a
reader on one platform, the verifier and the graph loader agree on every
field. Records travel as JSON Lines: one object per line, with a `kind`.

    source       inventory: one file of a notebook, deterministic (no model)
    claim        reader: one statement found in a source, with its exact quote
    card         reader: one line about a whole source file (the "ficha")
    batch_done   reader: the sources of a batch are finished (to resume)
    pair         judge: what two claims are to each other
    consumption  measurement: what one run cost, read from the platform logs

Also here: the identifiers (stable hashes), the reading ledger row, the memory
coverage row and the graph-data contract the graph page reads.

Only the orchestrator changes this file. A block that needs a field asks.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Callable

# --- vocabularies ------------------------------------------------------------

PLATFORMS = ("claude", "codex", "antigravity")
LAYERS = ("T1", "T2", "T3")
CLAIM_CATEGORIES = ("rule", "decision", "state", "memory")
CATEGORY_LABEL = {"rule": "Rule", "decision": "Decision", "state": "State", "memory": "Memory", "reference": "Reference"}
AUTHORITIES = ("owner_quote", "owner_approved", "agent_note")
CLAIM_STATUSES = ("in_force", "revoked", "suspended", "superseded", "proposed", "unknown")
CONFIDENCE = ("high", "low")
CARD_TYPES = (
    "law", "state", "decision_log", "agenda", "plan", "research", "report",
    "skill", "memory", "instructions", "index", "other",
)
VERDICTS = ("copy", "supersedes", "conflicts", "different_scope", "unrelated")
JUDGE_LEVELS = ("cheap", "medium", "person")
READ_MODES = ("always", "on_task", "on_demand", "unreached")
WEIGHT_CLASSES = ("daily", "heavy")
COPY_STATES = ("current", "stale", "divergent", "truncated")
PRIORITIES = ("blocking", "important", "can_wait")
RESOLUTION_KINDS = ("conflict", "stale_copy", "superseded_cited", "newer_memory", "duplicate", "undated")
RESOLUTION_STATUSES = ("open", "approved", "inverted", "kept_both", "deferred", "edited", "applied", "refused")
EXCLUSIONS = ("secret", "third_party", "binary", "unreadable", "too_large_unsplittable", "not_markdown")
COVERAGE_SITUATIONS = ("mapped", "copy_of", "superseded_by", "stale_state", "archived")

# Notebook names are short slugs. Two names are reserved: "global" (rules for
# every project) and "ambiguous" (a reader could not tell; a person routes it).
NOTEBOOK_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,58}[a-z0-9]$|^[a-z0-9]$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# A quote shorter than this must be a whole sentence of the source (B2a checks).
MIN_QUOTE_WORDS = 8
MAX_STATEMENT_CHARS = 400
MAX_SUMMARY_CHARS = 300
MAX_WHY_CHARS = 300


# --- identifiers -------------------------------------------------------------


def normalize_text(text: str) -> str:
    """What two quotes must share to be the same quote: words, in order.

    Unicode is normalized, every run of whitespace becomes one space and the
    usual quote and dash variants become one form. Case and accents stay.
    """
    text = unicodedata.normalize("NFC", text)
    for variants, plain in (("“”„«»", '"'), ("‘’‚`´", "'")):
        for ch in variants:
            text = text.replace(ch, plain)
    return " ".join(text.split())


_MD_PAIRS = re.compile(r"\*\*|__|`")
_MD_ITALIC = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![\w*])")
_MD_LINK = re.compile(r"!?\[([^\]\n]*)\]\([^)\n]*\)")
_WIKILINK = re.compile(r"\[\[([^\]|\n]+)(?:\|([^\]\n]+))?\]\]")


def strip_emphasis(text: str) -> str:
    """The text without emphasis and code markers (**, __, backticks, *one word*). Words stay.

    Claim ids use this one: changing it changes every id already written.
    """
    return _MD_ITALIC.sub(r"\1", _MD_PAIRS.sub("", text))


def strip_markdown(text: str) -> str:
    """The text without emphasis, code and link markup. Words stay.

    Everything `strip_emphasis` takes out, and also `[text](url)` keeps the
    text, `[[note|alias]]` keeps the alias, `[[note]]` the note. The quote
    verifier compares with this when the strict comparison fails.
    """
    text = _WIKILINK.sub(lambda m: m.group(2) or m.group(1), text)
    text = _MD_LINK.sub(r"\1", text)
    return strip_emphasis(text)


def normalize_path(path: str) -> str:
    return path.replace("\\", "/").strip("/")


def _short_hash(text: str, size: int = 12) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:size]


def source_id(root: str, relpath: str) -> str:
    """Stable id of a source file: its root (a notebook or an agent memory) and its path."""
    return "s-" + _short_hash(f"{root}\n{normalize_path(relpath)}")


def claim_id(source: str, quote: str) -> str:
    """Stable id of a claim: the source it was read in and its normalized quote.

    The same sentence read twice (two platforms, two runs) gets the same id,
    which is what the cross-reading and the recapture count rely on. Emphasis
    and code markers do not count: one reader keeps a bold, another drops it.
    """
    return "c-" + _short_hash(f"{normalize_path(source)}\n{normalize_text(strip_emphasis(quote))}")


def pair_id(a: str, b: str) -> str:
    first, second = sorted((a, b))
    return "p-" + _short_hash(f"{first}\n{second}")


def word_count(text: str) -> int:
    return len(normalize_text(text).split(" ")) if text.strip() else 0


# --- a tiny validator ----------------------------------------------------------
# Specs are dicts: field -> (required, check). A check returns an error string
# or None. Stdlib only: the core of Lastro depends on nothing but Relate.

Check = Callable[[Any], "str | None"]


def _text(max_chars: int | None = None, allow_empty: bool = False) -> Check:
    def check(value: Any) -> str | None:
        if not isinstance(value, str):
            return "must be text"
        if not allow_empty and not value.strip():
            return "must not be empty"
        if max_chars is not None and len(value) > max_chars:
            return f"must have at most {max_chars} characters"
        return None

    return check


def _one_of(options: tuple[str, ...]) -> Check:
    def check(value: Any) -> str | None:
        return None if value in options else f"must be one of {', '.join(options)}"

    return check


def _regex(pattern: re.Pattern[str], what: str, nullable: bool = False) -> Check:
    def check(value: Any) -> str | None:
        if value is None and nullable:
            return None
        if not isinstance(value, str) or not pattern.match(value):
            return f"must be {what}"
        return None

    return check


def _int(minimum: int = 0) -> Check:
    def check(value: Any) -> str | None:
        if isinstance(value, bool) or not isinstance(value, int):
            return "must be a whole number"
        return None if value >= minimum else f"must be at least {minimum}"

    return check


def _notebook(value: Any) -> str | None:
    if value in ("global", "ambiguous"):
        return None
    return None if isinstance(value, str) and NOTEBOOK_RE.match(value) else "must be a notebook name (lowercase slug), global or ambiguous"


def _string_list(value: Any) -> str | None:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        return "must be a list of non-empty texts"
    return None


def _scope(value: Any) -> str | None:
    if not isinstance(value, dict):
        return "must be an object with projects, tools and task_kinds"
    for key, items in value.items():
        if key not in ("projects", "tools", "task_kinds"):
            return f"has an unknown key {key!r}"
        problem = _string_list(items)
        if problem:
            return f"{key} {problem}"
    return None


def _bool(value: Any) -> str | None:
    return None if isinstance(value, bool) else "must be true or false"


def _const(expected: str) -> Check:
    def check(value: Any) -> str | None:
        return None if value == expected else f"must be {expected!r}"

    return check


def _nullable(check: Check) -> Check:
    def inner(value: Any) -> str | None:
        return None if value is None else check(value)

    return inner


def _number(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "must be a number"
    return None


Spec = dict[str, tuple[bool, Check]]

SOURCE_SPEC: Spec = {
    "kind": (True, _const("source")),
    "id": (True, _text()),
    "root": (True, _text()),
    "notebook": (True, _notebook),
    "relpath": (True, _text()),
    "path": (True, _text()),
    "sha256": (True, _regex(SHA256_RE, "a sha256 in lowercase hex")),
    "bytes": (True, _int()),
    "tokens": (True, _int()),
    "words": (True, _int()),
    "layer": (True, _one_of(LAYERS)),
    "file_kind": (True, _one_of(CARD_TYPES)),
    "read_mode": (True, _one_of(READ_MODES)),
    "weight_class": (True, _one_of(WEIGHT_CLASSES)),
    "agent_origin": (False, _nullable(_text())),
    "mtime": (True, _text()),
    "duplicate_of": (False, _nullable(_text())),
    "links": (False, _string_list),
    "excluded": (False, _nullable(_one_of(EXCLUSIONS))),
    "tokens_estimated": (False, _bool),
}

CLAIM_SPEC: Spec = {
    "kind": (True, _const("claim")),
    "pack": (True, _text()),
    "source": (True, _text()),
    "line_start": (True, _int(1)),
    "line_end": (True, _int(1)),
    "quote": (True, _text()),
    "statement": (True, _text(MAX_STATEMENT_CHARS)),
    "category": (True, _one_of(CLAIM_CATEGORIES)),
    "authority": (True, _one_of(AUTHORITIES)),
    "status": (True, _one_of(CLAIM_STATUSES)),
    "notebook": (True, _notebook),
    "confidence": (True, _one_of(CONFIDENCE)),
    "date": (False, _regex(DATE_RE, "an ISO date (YYYY-MM-DD) or null", nullable=True)),
    "date_raw": (False, _nullable(_text(80))),
    "decided_by": (False, _nullable(_text(80))),
    "subject": (False, _nullable(_regex(SLUG_RE, "a lowercase slug of at most 60 characters"))),
    "scope": (False, _scope),
    "supersedes_hint": (False, _nullable(_text(MAX_STATEMENT_CHARS))),
    "proposes_change": (False, _bool),
}

CARD_SPEC: Spec = {
    "kind": (True, _const("card")),
    "pack": (True, _text()),
    "source": (True, _text()),
    "type": (True, _one_of(CARD_TYPES)),
    "date": (True, _regex(DATE_RE, "an ISO date (YYYY-MM-DD) or null", nullable=True)),
    "summary": (True, _text(MAX_SUMMARY_CHARS)),
    "has_decision": (True, _bool),
    "notebook": (True, _notebook),
    "claims": (True, _int()),
    "confidence": (False, _one_of(CONFIDENCE)),
}

BATCH_DONE_SPEC: Spec = {
    "kind": (True, _const("batch_done")),
    "pack": (True, _text()),
    "sources": (True, _string_list),
}

PAIR_SPEC: Spec = {
    "kind": (True, _const("pair")),
    "id": (True, _text()),
    "a": (True, _text()),
    "b": (True, _text()),
    "verdict": (True, _one_of(VERDICTS)),
    "winner": (True, _nullable(_one_of(("a", "b")))),
    "confidence": (True, _one_of(CONFIDENCE)),
    "why": (True, _text(MAX_WHY_CHARS)),
    "judge": (True, _text()),
    "level": (True, _one_of(JUDGE_LEVELS)),
}

# An item of the decision queue, as the pair step writes it and the graph
# loader reads it. `proposal` is what Lastro suggests; nothing changes until a
# person decides. `rule_applied` names the precedence rule (see the plan, 4.3).
PRECEDENCE_RULES = (
    "revoked_or_superseded_by_owner",  # 1. dated revocation or replacement with the owner's words wins
    "owner_over_agent",                # 2. the owner's words win over an agent's note
    "law_over_memory",                 # 3. law wins over memory (newer memory with owner's words: update the law)
    "newer_same_level",                # 4. same level: the newer dated one wins
    "dated_over_undated",              # 5. dated wins over undated, marked for checking
    "owner_decides",                   # 6. two laws, or a tie: no proposal, the person decides
    "copy",                            # not a conflict: the same claim in two places
)
# The answers a person can give an item (`lastro decide --approve`, `--invert`...), named as the
# decisions log names them. An item may carry its own `options`: the buttons the app shows, each a
# label the agent wrote for this case ("the new one wins", "a different scope") and the answer it gives.
OPTION_EFFECTS = ("approve", "invert", "keep_both", "defer", "edit", "refuse")
OPTION_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_OPTION_LABEL = 60
MAX_OPTIONS = 6


def _options(value: Any) -> str | None:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_OPTIONS:
        return f"must be a list of 1 to {MAX_OPTIONS} options"
    seen = set()
    for index, option in enumerate(value):
        if not isinstance(option, dict) or set(option) != {"id", "label", "effect"}:
            return f"[{index}] must be an object with id, label and effect"
        if not isinstance(option["id"], str) or not OPTION_ID_RE.match(option["id"]):
            return f"[{index}].id must be a short lowercase slug"
        if option["id"] in seen:
            return f"[{index}].id {option['id']!r} is repeated"
        seen.add(option["id"])
        label = option["label"]
        if not isinstance(label, str) or not label.strip() or len(label) > MAX_OPTION_LABEL:
            return f"[{index}].label must be text of 1 to {MAX_OPTION_LABEL} characters"
        if option["effect"] not in OPTION_EFFECTS:
            return f"[{index}].effect must be one of {', '.join(OPTION_EFFECTS)}"
    return None


RESOLUTION_SPEC: Spec = {
    "kind": (True, _const("resolution")),
    "id": (True, _text()),
    "pair": (True, _text()),
    "a": (True, _text()),
    "b": (True, _text()),
    "notebook": (True, _notebook),
    "resolution_kind": (True, _one_of(RESOLUTION_KINDS)),
    "priority": (True, _one_of(PRIORITIES)),
    "proposal": (True, _text(MAX_STATEMENT_CHARS)),
    "winner": (True, _nullable(_one_of(("a", "b")))),
    "rule_applied": (True, _one_of(PRECEDENCE_RULES)),
    "status": (True, _one_of(RESOLUTION_STATUSES)),
    "decided_by": (False, _nullable(_text(80))),
    "decided_on": (False, _regex(DATE_RE, "an ISO date or null", nullable=True)),
    "reason": (False, _nullable(_text(MAX_WHY_CHARS))),
    "options": (False, _options),
}

CONSUMPTION_SPEC: Spec = {
    "kind": (True, _const("consumption")),
    "platform": (True, _one_of(PLATFORMS)),
    "plan": (True, _text()),
    "orchestrator_model": (False, _nullable(_text())),
    "reader_model": (True, _text()),
    "pack": (True, _text()),
    "pack_tokens_o200k": (True, _int()),
    "platform_tokens": (False, _nullable(_int())),
    "factor": (False, _nullable(_number)),
    "input_tokens": (True, _int()),
    "output_tokens": (True, _int()),
    "cache_read_tokens": (False, _nullable(_int())),
    "cache_write_tokens": (False, _nullable(_int())),
    "calls": (False, _nullable(_int())),
    "pct_5h_before": (False, _nullable(_number)),
    "pct_5h_after": (False, _nullable(_number)),
    "pct_week_before": (False, _nullable(_number)),
    "pct_week_after": (False, _nullable(_number)),
    "duration_s": (True, _number),
    "owner_active": (False, _nullable(_bool)),
    "compacted": (True, _bool),
    "peak_context_tokens": (False, _nullable(_int())),
    "started_at": (True, _text()),
    "log_path": (False, _nullable(_text())),
    "notes": (False, _nullable(_text(allow_empty=True))),
}

SPECS: dict[str, Spec] = {
    "source": SOURCE_SPEC,
    "claim": CLAIM_SPEC,
    "card": CARD_SPEC,
    "batch_done": BATCH_DONE_SPEC,
    "pair": PAIR_SPEC,
    "resolution": RESOLUTION_SPEC,
    "consumption": CONSUMPTION_SPEC,
}


def validate(record: Any, kind: str | None = None) -> list[str]:
    """Every problem of one record, as readable sentences. Empty list: valid.

    Unknown fields are refused too: a reader that invents a field is a reader
    that did not follow the format, and the run should know.
    """
    if not isinstance(record, dict):
        return ["the record is not a JSON object"]
    kind = kind or record.get("kind")
    spec = SPECS.get(kind) if isinstance(kind, str) else None
    if spec is None:
        return [f"unknown kind {record.get('kind')!r}"]
    problems = []
    for name, (required, check) in spec.items():
        if name not in record:
            if required:
                problems.append(f"{name} is missing")
            continue
        problem = check(record[name])
        if problem:
            problems.append(f"{name} {problem}")
    for name in record:
        if name not in spec:
            problems.append(f"{name} is not a field of {kind}")
    if kind == "claim" and not problems and record["line_end"] < record["line_start"]:
        problems.append("line_end is before line_start")
    if kind == "pair" and not problems:
        if record["a"] == record["b"]:
            problems.append("a and b are the same claim")
        if record["verdict"] == "supersedes" and record["winner"] is None:
            problems.append("a supersedes verdict names the winner")
    return problems


def is_valid(record: Any, kind: str | None = None) -> bool:
    return not validate(record, kind)


# --- tables written as CSV -----------------------------------------------------

# The reading ledger: every file of the inventory, and what became of it.
LEDGER_COLUMNS = ("source_id", "path", "sha256", "layer", "pack", "platform", "status", "claims", "retry_pack")
LEDGER_STATUSES = ("pending", "carded", "missing", "invalid", "retry", "excluded", "duplicate")

# The memory coverage ledger: every note of an agent memory, and where it went.
COVERAGE_COLUMNS = ("path", "sha256", "agent", "note_kind", "notebook", "node", "situation", "target_ref", "approved_by", "date")


# --- the graph-data contract (version 1) -----------------------------------------
# What the graph page reads. It never talks to Relate: an export step runs the
# named queries and writes these two shapes as JavaScript assignments, so the
# page opens straight from disk:
#
#   data/skeleton.js   window.LASTRO_GRAPH = {...GRAPH_SKELETON...};
#   data/detail-<group>.js
#                      (window.LASTRO_DETAILS = window.LASTRO_DETAILS || {})["<group>"] = {...};

GRAPH_DATA_VERSION = 1
GRAPH_NODE_TYPES = ("Rule", "Decision", "Memory", "State", "Reference", "Source", "Resolution", "Agent", "Group")
GRAPH_EDGE_STATES = ("normal", "conflict", "superseded", "suspect")
GRAPH_NODE_FLAGS = ("always_read", "conflict", "stale", "out_of_force", "pending", "global", "heavy")

GRAPH_NODE_SPEC: Spec = {
    "id": (True, _text()),
    "type": (True, _one_of(GRAPH_NODE_TYPES)),
    "label": (True, _text(160)),
    "x": (True, _number),
    "y": (True, _number),
    "size": (True, _number),
    "ring": (True, _int()),
    "sector": (True, _text()),
    "category": (True, _text()),
    "read_mode": (False, _nullable(_one_of(READ_MODES))),
    "status": (False, _nullable(_text())),
    "weight": (False, _nullable(_int())),
    "agents": (False, _string_list),
    "flags": (True, _string_list),
    "group": (True, _text()),
}
GRAPH_EDGE_SPEC: Spec = {
    "id": (True, _text()),
    "source": (True, _text()),
    "target": (True, _text()),
    "type": (True, _text()),
    "state": (True, _one_of(GRAPH_EDGE_STATES)),
}


def validate_graph(skeleton: Any) -> list[str]:
    """Problems of a graph skeleton: shape, ids, and edges that point nowhere."""
    if not isinstance(skeleton, dict):
        return ["the skeleton is not an object"]
    problems = []
    if skeleton.get("version") != GRAPH_DATA_VERSION:
        problems.append(f"version must be {GRAPH_DATA_VERSION}")
    for key in ("notebook", "generated_at"):
        if not isinstance(skeleton.get(key), str):
            problems.append(f"{key} is missing")
    nodes = skeleton.get("nodes")
    edges = skeleton.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return problems + ["nodes and edges must be lists"]
    ids = set()
    for index, node in enumerate(nodes):
        for name, (required, check) in GRAPH_NODE_SPEC.items():
            if name not in node:
                if required:
                    problems.append(f"node {index}: {name} is missing")
                continue
            problem = check(node[name])
            if problem:
                problems.append(f"node {index}: {name} {problem}")
        if node.get("id") in ids:
            problems.append(f"node {index}: id {node.get('id')!r} repeats")
        ids.add(node.get("id"))
    for index, edge in enumerate(edges):
        for name, (required, check) in GRAPH_EDGE_SPEC.items():
            if name not in edge:
                problems.append(f"edge {index}: {name} is missing")
                continue
            problem = check(edge[name])
            if problem:
                problems.append(f"edge {index}: {name} {problem}")
        for end in ("source", "target"):
            if edge.get(end) not in ids:
                problems.append(f"edge {index}: {end} {edge.get(end)!r} is not a node")
    return problems
