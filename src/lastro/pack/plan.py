"""B2b: the planner. Which file goes in which pack, for which platform, within each model's budget.

    python -m lastro audit --plan --inventory inventory.jsonl --workspace workspace.yaml --out PACKS

writes, for every pack, `<out>/<platform>/<id>.txt` (the single file a reader
gets: header, then the files with numbered lines, see `render.py`) and
`<id>.json` (its manifest: the format of `verify/ledger.py` plus the numbers of
its budget), and `<out>/plan-summary.json`. The same inventory and settings
write the same bytes. No model is called.

The rules (plan, section 3)
---------------------------
1. A file is never cut, unless its rendered text is larger than the piece of
   its pack: then it is cut at Markdown headings (`split.py`). A pack never
   holds two parts of one file.
2. Affinity: within a layer, files go in the order notebook, root, folder,
   date (agendas only) and path, so a pack holds files that look alike.
3. Excluded files and copies (`duplicate_of`) never enter a pack.
4. One pack per piece, one text file each; the reader works in batches of 5
   files (the header says so).
5. Budget per call, counted with o200k on the rendered text:
       content <= piece of the layer for the model (models.json, overrides included)
       base + header + content + output reserve <= min(hard_limit, share x window)
   so a pack is filled to the smaller of the two (`Budget.cap`). Without tiktoken or its
   o200k table the count is ceil(bytes / 3.2), as in the inventory, and the summary
   (`tokenizer`, `tokens_estimated`) and the table say so.
6. Who reads what: T1 goes to every platform; T2 in thirds; T3 50% antigravity,
   30% codex, 20% claude, by tokens (configurable). A folder is cut into runs of
   at most a third of the smallest piece, and the runs go to the platforms by
   smooth weighted round robin on tokens, so every platform gets a mix of
   notebooks. 5% of the T2 and T3 files (a fixed-seed draw) are also read by a
   second platform: the cross-check.
7. Pack ids: `T1-claude-01`; retry packs `R-T2-codex-01` (`retry.py`).
8. Parts: a manifest says `"parts": {"s-...": [n, m]}` (part n of m) for every
   source of the pack that is a part, and `files` gives each part's lines; the
   ledger counts a split file as carded when its m parts have a card.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.guard import GuardError
from lastro.pack.render import PackFile, fill_header, header_values, render_file, render_pack
from lastro.pack.split import Unsplittable, cut
from lastro.schema import MODELS_TABLE
from lastro.schema.contracts import DATE_RE, LAYERS, PLATFORMS, validate


class PlanError(ValueError):
    """An input of the planner is wrong, or a budget leaves no room. The message says which."""


DEFAULT_MODELS = {"claude": "claude-haiku-5-5", "codex": "gpt-6-luna", "antigravity": "gemini-4-hydrogen-low"}
# Tokens a reader holds before it reads anything, measured on 2026-12-06 (plan, B4).
DEFAULT_BASE = {"claude": 4796, "codex": 17718, "antigravity": 18607}
DEFAULT_SHARES = {
    "T2": {"claude": 1.0, "codex": 1.0, "antigravity": 1.0},
    "T3": {"antigravity": 50.0, "codex": 30.0, "claude": 20.0},
}
CROSS_RATE = 0.05
SEED = "lastro-cross-check-v1"
UNIT_DIVISOR = 3  # a folder run sent to one platform is at most this fraction of the smallest piece
PART_MARGIN = 16  # tokens kept free in a part, for the numbers of its marker
WHOLE_SLACK = 4  # a whole file fits when its rendered tokens plus this are within the piece
JOIN = 2  # the blank line between two files of a pack
SUMMARY_FILE = "plan-summary.json"
PACK_FILE_RE = re.compile(r"^(?:R-)?T[123]-(?:claude|codex|antigravity)-\d{2,}\.(?:txt|json)$")
DATE_IN_PATH = re.compile(r"(?<!\d)(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?!\d)")
COMPLETE_RE = re.compile(r"\b(complete|completa|completo)\b", re.IGNORECASE)
NOT_COMPLETE_RE = re.compile(r"\b(incomplete|incompleta|incompleto|partial|parcial)\b", re.IGNORECASE)


# --- tokens and budgets -------------------------------------------------------------


class Tokens:
    """o200k_base, the count every budget of the plan is written in.

    Without tiktoken or its o200k_base table (a core install, or offline before
    the first download), the count is the inventory's estimate, ceil(bytes / 3.2),
    and `estimated` is set: the plan says so in its summary and its table.
    """

    def __init__(self, encoding: Any = None) -> None:
        from lastro.inventory.scan import ESTIMATE, TOKENIZER, load_encoding

        if encoding is None:
            encoding = load_encoding()
        self.encoding = encoding
        self.estimated = encoding is None
        self.name = ESTIMATE if self.estimated else TOKENIZER

    def count(self, text: str) -> int:
        if self.encoding is None:
            from lastro.inventory.scan import estimate_tokens

            return estimate_tokens(len(text.encode("utf-8")))
        return len(self.encoding.encode_ordinary(text))

    def many(self, texts: list[str]) -> list[int]:
        if not texts:
            return []
        if self.encoding is None:
            return [self.count(text) for text in texts]
        return [len(tokens) for tokens in self.encoding.encode_ordinary_batch(texts, num_threads=8)]


def load_table() -> dict[str, Any]:
    return json.loads(MODELS_TABLE.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Budget:
    platform: str
    layer: str
    model: str
    chunk: int  # the piece of the layer for this model
    output_reserve: int
    base: int  # tokens the reader holds before reading (measured)
    header: int  # tokens of the filled header, measured for the longest pack id
    limit: int  # min(hard_limit, share x window)

    @property
    def cap(self) -> int:
        """What a pack's content is filled to: the piece, or less when the call limit is closer."""
        return min(self.chunk, self.limit - self.base - self.header - self.output_reserve)

    def as_dict(self) -> dict[str, Any]:
        return {
            "model": self.model, "chunk": self.chunk, "cap": self.cap, "base": self.base, "header": self.header,
            "output_reserve": self.output_reserve, "limit": self.limit,
        }


def make_budget(table: dict[str, Any], platform: str, layer: str, model: str, base: int, header: int) -> Budget:
    models = table["models"]
    if model not in models:
        raise PlanError(f"model {model} is not in models.json")
    budget = table["budget"]
    target = budget["targets"][layer]
    override = budget.get("overrides", {}).get(model, {})
    chunk = int(override.get("chunks", {}).get(layer, target["chunk"]))
    window = int(models[model]["window"])
    limit = min(int(budget["hard_limit"]), math.floor(round(budget["hard_limit_window_share"] * window, 6)))
    result = Budget(platform, layer, model, chunk, int(target["output_reserve"]), int(base), int(header), limit)
    if result.cap < 1000:
        raise PlanError(
            f"{platform} {layer} ({model}): base {base} + header {header} + output reserve {result.output_reserve} "
            f"leave {result.cap} tokens under the limit of {limit}"
        )
    return result


# --- settings ---------------------------------------------------------------------


@dataclass
class Settings:
    platforms: tuple[str, ...] = PLATFORMS
    layers: tuple[str, ...] = LAYERS
    models: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MODELS))
    base: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_BASE))
    base_from: dict[str, str] = field(default_factory=lambda: {p: "default (measured 2026-12-06)" for p in PLATFORMS})
    shares: dict[str, dict[str, float]] = field(default_factory=lambda: {k: dict(v) for k, v in DEFAULT_SHARES.items()})
    cross_rate: float = CROSS_RATE
    seed: str = SEED

    def __post_init__(self) -> None:
        unknown = [p for p in self.platforms if p not in PLATFORMS] + [x for x in self.layers if x not in LAYERS]
        if unknown or not self.platforms or not self.layers:
            raise PlanError(f"platforms must come from {', '.join(PLATFORMS)} and layers from {', '.join(LAYERS)} (got {unknown or 'none'})")
        self.platforms = tuple(p for p in PLATFORMS if p in self.platforms)
        self.layers = tuple(x for x in LAYERS if x in self.layers)
        for platform in self.platforms:
            if platform not in self.models or platform not in self.base:
                raise PlanError(f"{platform} needs a reader model and a measured base")
        if not 0 <= self.cross_rate <= 1:
            raise PlanError("the cross-check rate is a fraction between 0 and 1")

    def as_dict(self) -> dict[str, Any]:
        return {
            "platforms": list(self.platforms), "layers": list(self.layers),
            "models": {p: self.models[p] for p in self.platforms},
            "base": {p: self.base[p] for p in self.platforms},
            "base_from": {p: self.base_from.get(p, "given") for p in self.platforms},
            "shares": {layer: {p: w for p, w in self.shares.get(layer, {}).items() if p in self.platforms} for layer in ("T2", "T3") if layer in self.layers},
            "cross_rate": self.cross_rate, "seed": self.seed, "unit_divisor": UNIT_DIVISOR,
        }


# --- the files --------------------------------------------------------------------


def file_date(record: dict[str, Any]) -> str:
    """The file's own date: a YYYY-MM-DD in its name or path, else the day of its mtime."""
    name = record["relpath"].rsplit("/", 1)[-1]
    for text in (name, record["relpath"]):
        match = DATE_IN_PATH.search(text)
        if match:
            return "-".join(match.groups())
    day = str(record.get("mtime", ""))[:10]
    return day if DATE_RE.match(day) else "unknown"


def file_label(record: dict[str, Any]) -> str:
    """The path a reader sees: an agent memory file also names its root (whose memory it is)."""
    return record["relpath"] if record["root"] == record["notebook"] else f"{record['root']}/{record['relpath']}"


@dataclass(frozen=True)
class Doc:
    record: dict[str, Any]
    text: str
    lines: list[str]
    date: str

    @property
    def id(self) -> str:
        return self.record["id"]

    @property
    def layer(self) -> str:
        return self.record["layer"]

    def folder_key(self) -> tuple[str, ...]:
        r = self.record
        folder = r["relpath"].rsplit("/", 1)[0] if "/" in r["relpath"] else ""
        return (r["layer"], r["notebook"], r["root"], folder)

    def affinity(self) -> tuple[str, ...]:
        r = self.record
        return (*self.folder_key(), self.date if r["file_kind"] == "agenda" else "", r["relpath"], r["id"])

    def pack_file(self, text: str | None = None, first_line: int = 1, part: tuple[int, int] | None = None,
                  context: tuple[str, ...] = ()) -> PackFile:
        return PackFile(
            self.id, self.record["notebook"], file_label(self.record), self.date, self.text if text is None else text,
            first_line=first_line, part=part, total_lines=len(self.lines) if part else None, context=context,
        )


def source_path(record: dict[str, Any], base_dir: Path) -> Path:
    path = Path(record["path"])
    return path if path.is_absolute() else base_dir / path


def read_doc(record: dict[str, Any], base_dir: Path) -> Doc | str:
    """The file as the quote verifier reads it, or why it cannot be packed ("missing", "changed")."""
    try:
        data = source_path(record, base_dir).read_bytes()
    except OSError:
        return "missing"
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        return "changed"
    text = data.decode("utf-8-sig", errors="replace")
    return Doc(record, text, text.splitlines(), file_date(record))


def is_eligible(record: dict[str, Any]) -> bool:
    return not record.get("excluded") and not record.get("duplicate_of")


# --- who reads what -------------------------------------------------------------------


def _digest(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _runs(docs: list[Doc], run_cap: int) -> list[list[Doc]]:
    """Consecutive files of one folder, cut when a run would pass `run_cap` tokens."""
    runs: list[list[Doc]] = []
    current: list[Doc] = []
    size, key = 0, None
    for doc in docs:
        tokens = doc.record["tokens"]
        if current and (doc.folder_key() != key or size + tokens > run_cap):
            runs.append(current)
            current, size = [], 0
        current.append(doc)
        size += tokens
        key = doc.folder_key()
    if current:
        runs.append(current)
    return runs


def _round_robin(runs: list[list[Doc]], shares: dict[str, float]) -> dict[str, str]:
    """Smooth weighted round robin on tokens: each run goes to the platform furthest below its share."""
    order = [p for p in PLATFORMS if p in shares]
    weight = sum(shares.values())
    given = {p: 0 for p in order}
    seen = 0
    owner: dict[str, str] = {}
    for run in runs:
        tokens = sum(doc.record["tokens"] for doc in run)
        seen += tokens
        best = max(order, key=lambda p: (shares[p] / weight * seen - given[p], -order.index(p)))
        given[best] += tokens
        for doc in run:
            owner[doc.id] = best
    return owner


def assign(docs: list[Doc], settings: Settings, caps: dict[tuple[str, str], int]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Per source, the platforms that read it (the main reader first); and the cross-check pairs."""
    readers: dict[str, list[str]] = {}
    cross: dict[str, list[str]] = {}
    for layer in settings.layers:
        mine = [doc for doc in docs if doc.layer == layer]
        if not mine:
            continue
        if layer == "T1":
            for doc in mine:
                readers[doc.id] = list(settings.platforms)
            continue
        shares = {p: float(w) for p, w in settings.shares.get(layer, {}).items() if p in settings.platforms and w > 0}
        if not shares:
            raise PlanError(f"no platform reads {layer}: give one of {', '.join(settings.platforms)} a share")
        run_cap = max(1, min(caps[(p, layer)] for p in shares) // UNIT_DIVISOR)
        owner = _round_robin(_runs(mine, run_cap), shares)
        for doc in mine:
            readers[doc.id] = [owner[doc.id]]
        if len(settings.platforms) < 2 or settings.cross_rate <= 0:
            continue
        ids = [doc.id for doc in mine]
        drawn = sorted(ids, key=lambda sid: _digest(settings.seed, layer, sid))
        for sid in sorted(drawn[: min(len(ids), max(1, round(settings.cross_rate * len(ids))))]):
            first = readers[sid][0]
            others = [p for p in settings.platforms if p != first]
            second = others[int(_digest(settings.seed, "second", sid)[:8], 16) % len(others)]
            readers[sid].append(second)
            cross[sid] = [first, second]
    return readers, cross


# --- items and packs ------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    """A whole file or one part of it, rendered as a reader sees it."""

    file: PackFile
    tokens: int  # o200k of render_file(file)
    first: int  # first line (0 for an empty file)
    last: int

    @property
    def sid(self) -> str:
        return self.file.source_id

    @property
    def key(self) -> tuple[str, tuple[int, int] | None]:
        return (self.sid, self.file.part)

    def entry(self) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "source": self.sid, "notebook": self.file.notebook, "relpath": self.file.relpath, "date": self.file.date,
            "lines": [self.first, self.last], "tokens": self.tokens,
        }
        if self.file.part:
            entry["part"] = list(self.file.part)
            entry["context"] = list(self.file.context)
        return entry


def whole_items(docs: list[Doc], counter: Tokens) -> dict[str, Item]:
    files = [doc.pack_file() for doc in docs]
    counts = counter.many([render_file(f) for f in files])
    return {doc.id: Item(f, n, 1 if doc.lines else 0, len(doc.lines)) for doc, f, n in zip(docs, files, counts)}


def part_item(doc: Doc, start: int, end: int, part: tuple[int, int], context: tuple[str, ...], tokens: int = 0) -> Item:
    """Lines start..end-1 (0-based) of a file as part n of m. The text ends with a newline so a blank last line stays."""
    text = "\n".join(doc.lines[start:end]) + "\n"
    return Item(doc.pack_file(text, first_line=start + 1, part=part, context=context), tokens, start + 1, end)


def split_doc(doc: Doc, cap: int, counter: Tokens) -> list[Item]:
    """The parts of a file larger than `cap`, each, rendered, within `cap - PART_MARGIN`. Raises Unsplittable."""
    limit = cap - PART_MARGIN
    width = max(4, len(str(len(doc.lines))))
    line_tokens = [n + 1 for n in counter.many([f"{i:0{width}d}| {line}" for i, line in enumerate(doc.lines, 1)])]

    def overhead(start: int, context: tuple[str, ...]) -> int:
        probe = doc.pack_file("", first_line=start + 1, part=(99, 99), context=context)
        return counter.count(render_file(probe)) + 4

    margin = 0
    for _ in range(12):
        pieces = cut(doc.lines, limit - margin, line_tokens, overhead)
        if len(pieces) < 2:
            margin += 64
            continue
        items = [part_item(doc, s, e, (n, len(pieces)), ctx) for n, (s, e, ctx) in enumerate(pieces, 1)]
        counts = counter.many([render_file(item.file) for item in items])
        worst = max(n - limit for n in counts)
        if worst <= 0:
            return [Item(item.file, n, item.first, item.last) for item, n in zip(items, counts)]
        margin += worst + 8
    raise PlanError(f"{doc.id}: the parts would not come out under {limit} tokens")


@dataclass
class Pack:
    id: str
    platform: str
    layer: str
    budget: Budget
    items: list[Item]
    text: str
    header_tokens: int
    content_tokens: int
    pack_tokens: int
    total_tokens: int
    retry: bool = False
    cross: frozenset[str] = frozenset()

    def fits(self) -> bool:
        return self.content_tokens <= self.budget.chunk and self.total_tokens <= self.budget.limit

    def manifest(self) -> dict[str, Any]:
        b = self.budget
        return {
            "id": self.id, "platform": self.platform, "layer": self.layer, "retry": self.retry,
            "sources": [item.sid for item in self.items],
            "parts": {item.sid: list(item.file.part) for item in self.items if item.file.part},
            "cross_check": [item.sid for item in self.items if item.sid in self.cross],
            "model": b.model, "content_tokens": self.content_tokens, "base_tokens": b.base,
            "header_tokens": self.header_tokens, "output_reserve": b.output_reserve, "pack_tokens": self.pack_tokens,
            "total_tokens": self.total_tokens, "limit": b.limit, "chunk": b.chunk,
            "files": [item.entry() for item in self.items],
        }


def measure(pack_id: str, items: list[Item], budget: Budget, context: dict[str, str], counter: Tokens,
            retry: bool = False, cross: frozenset[str] = frozenset()) -> Pack:
    """Render a pack and count it exactly: header, content (the files), the whole text and the call."""
    header = fill_header(header_values(pack_id, budget.layer, context))
    text = render_pack(header, [item.file for item in items])
    content = text[len(header.rstrip("\n")) + 2:]
    h, c, t = counter.many([header, content, text])
    total = budget.base + max(t, h + c) + budget.output_reserve
    return Pack(pack_id, budget.platform, budget.layer, budget, list(items), text, h, c, t, total, retry, cross)


def _greedy(items: list[Item], limit: int) -> list[list[Item]]:
    """Items in order; a new pack when the next item would pass `limit` or is another part of a file already in."""
    groups: list[list[Item]] = []
    current: list[Item] = []
    size = 0
    for item in items:
        cost = item.tokens + JOIN
        if current and (size + cost > limit or any(other.sid == item.sid for other in current)):
            groups.append(current)
            current, size = [], 0
        current.append(item)
        size += cost
    if current:
        groups.append(current)
    return groups


def group(items: list[Item], cap: int) -> list[list[Item]]:
    """Items in order, in as few packs as fit under `cap`, and those packs as even as the order allows.

    Filling to `cap` gives the fewest packs; then the smallest fill that still
    gives that many is found by bisection, so the last pack is not a crumb.
    """
    if not items:
        return []
    fewest = _greedy(items, cap)
    low = max(max(item.tokens + JOIN for item in items), math.ceil(sum(item.tokens + JOIN for item in items) / len(fewest)))
    high = cap
    while low < high:
        middle = (low + high) // 2
        if len(_greedy(items, middle)) <= len(fewest):
            high = middle
        else:
            low = middle + 1
    even = _greedy(items, min(low, cap))
    return even if len(even) <= len(fewest) else fewest


def build_packs(groups: list[list[Item]], budget: Budget, context: dict[str, str], counter: Tokens, prefix: str = "",
                start: int = 1, retry: bool = False, cross: frozenset[str] = frozenset()) -> list[Pack]:
    """Name and count the packs; a pack over its budget hands its last item to the next one, until all fit."""
    groups = [list(g) for g in groups if g]
    cache: dict[tuple[Any, ...], Pack] = {}
    while True:
        width = max(2, len(str(start + len(groups) - 1)))
        ids = [f"{prefix}{budget.layer}-{budget.platform}-{start + n:0{width}d}" for n in range(len(groups))]
        packs: list[Pack] = []
        for n, (pack_id, items) in enumerate(zip(ids, groups)):
            key = (pack_id, tuple(item.key for item in items))
            if key not in cache:
                cache[key] = measure(pack_id, items, budget, context, counter, retry, cross)
            pack = cache[key]
            if pack.fits():
                packs.append(pack)
                continue
            if len(items) == 1:
                raise PlanError(f"{pack_id}: {items[0].sid} alone does not fit ({pack.content_tokens} content, {pack.total_tokens} of {budget.limit})")
            last = items.pop()
            if n + 1 < len(groups) and all(other.sid != last.sid for other in groups[n + 1]):
                groups[n + 1].insert(0, last)
            else:
                groups.insert(n + 1, [last])
            break
        else:
            return packs


# --- the whole plan ---------------------------------------------------------------------


@dataclass
class Plan:
    packs: list[Pack]
    summary: dict[str, Any]


def check_coverage(packs: list[Pack], docs: list[Doc], readers: dict[str, list[str]], unpackable: set[tuple[str, str]]) -> None:
    """Every file in exactly one pack per platform that reads it (every part once), and in no other platform."""
    seen: dict[tuple[str, str], list[tuple[int, int] | None]] = {}
    for pack in packs:
        for item in pack.items:
            seen.setdefault((item.sid, pack.platform), []).append(item.file.part)
    problems = []
    for doc in docs:
        for platform in PLATFORMS:
            got = seen.get((doc.id, platform), [])
            wanted = platform in readers.get(doc.id, []) and (doc.id, platform) not in unpackable
            if not wanted:
                if got:
                    problems.append(f"{doc.id} is packed for {platform}, which should not read it")
                continue
            if got == [None]:
                continue
            parts = sorted(p for p in got if p)
            count = parts[0][1] if parts else 0
            if not got or None in got or count < 2 or [p[0] for p in parts] != list(range(1, count + 1)) or any(p[1] != count for p in parts):
                problems.append(f"{doc.id} on {platform}: packed as {got}")
    if problems:
        raise PlanError("coverage broken: " + "; ".join(problems[:5]))


def plan(records: list[dict[str, Any]], base_dir: Path, context: dict[str, str], settings: Settings,
         counter: Tokens | None = None, table: dict[str, Any] | None = None,
         runs: dict[str, dict[str, Any]] | None = None) -> Plan:
    """The packs of an inventory, and the summary. Nothing is written."""
    counter = counter or Tokens()
    table = table or load_table()
    budgets: dict[tuple[str, str], Budget] = {}
    for platform in settings.platforms:
        for layer in settings.layers:
            header = counter.count(fill_header(header_values(f"R-{layer}-{platform}-999", layer, context)))
            budgets[(platform, layer)] = make_budget(table, platform, layer, settings.models[platform], settings.base[platform], header)

    chosen = [r for r in records if r["layer"] in settings.layers and is_eligible(r)]
    docs: list[Doc] = []
    skipped: dict[str, list[str]] = {"changed": [], "missing": []}
    for record in chosen:
        doc = read_doc(record, base_dir)
        if isinstance(doc, str):
            skipped[doc].append(record["id"])
        else:
            docs.append(doc)
    docs.sort(key=Doc.affinity)
    readers, cross = assign(docs, settings, {key: b.cap for key, b in budgets.items()})
    wholes = whole_items(docs, counter)

    packs: list[Pack] = []
    splits: list[dict[str, Any]] = []
    unpackable: list[dict[str, Any]] = []
    cut_cache: dict[tuple[str, int], list[Item] | str] = {}
    for layer in settings.layers:
        for platform in settings.platforms:
            budget = budgets[(platform, layer)]
            items: list[Item] = []
            for doc in docs:
                if doc.layer != layer or platform not in readers[doc.id]:
                    continue
                whole = wholes[doc.id]
                if whole.tokens + WHOLE_SLACK <= budget.cap:
                    items.append(whole)
                    continue
                key = (doc.id, budget.cap)
                if key not in cut_cache:
                    try:
                        cut_cache[key] = split_doc(doc, budget.cap, counter)
                    except Unsplittable as exc:
                        cut_cache[key] = str(exc)
                parts = cut_cache[key]
                if isinstance(parts, str):
                    unpackable.append({"source": doc.id, "platform": platform, "layer": layer, "tokens": whole.tokens, "reason": parts})
                    continue
                splits.append({"source": doc.id, "platform": platform, "layer": layer, "tokens": whole.tokens,
                               "cap": budget.cap, "parts": [[p.first, p.last, p.tokens] for p in parts]})
                items.extend(parts)
            here = frozenset(sid for sid, pair in cross.items() if pair[1] == platform)
            packs.extend(build_packs(group(items, budget.cap), budget, context, counter, cross=here))

    check_coverage(packs, docs, readers, {(u["source"], u["platform"]) for u in unpackable})
    summary = summarize(packs, records, docs, skipped, settings, budgets, splits, unpackable, cross)
    summary["tokenizer"] = counter.name
    summary["tokens_estimated"] = counter.estimated
    summary["projection"] = projection(packs, runs or {}, settings)
    return Plan(packs, summary)


def summarize(packs: list[Pack], records: list[dict[str, Any]], docs: list[Doc], skipped: dict[str, list[str]],
              settings: Settings, budgets: dict[tuple[str, str], Budget], splits: list[dict[str, Any]],
              unpackable: list[dict[str, Any]], cross: dict[str, list[str]]) -> dict[str, Any]:
    by_platform: dict[str, dict[str, Any]] = {}
    for platform in settings.platforms:
        for layer in settings.layers:
            mine = [p for p in packs if p.platform == platform and p.layer == layer]
            if not mine:
                continue
            largest = max(mine, key=lambda p: (p.content_tokens, p.id))
            heaviest = max(mine, key=lambda p: (p.total_tokens, p.id))
            by_platform.setdefault(platform, {})[layer] = {
                **budgets[(platform, layer)].as_dict(),
                "packs": len(mine),
                "files": len({item.sid for p in mine for item in p.items}),
                "parts": sum(1 for p in mine for item in p.items if item.file.part),
                "cross_check": sum(len(p.manifest()["cross_check"]) for p in mine),
                "content_tokens": sum(p.content_tokens for p in mine),
                "pack_tokens": sum(p.pack_tokens for p in mine),
                "largest_content": largest.content_tokens, "largest_pack": largest.id,
                "largest_total": heaviest.total_tokens, "heaviest_pack": heaviest.id,
            }
    eligible = {layer: {"files": 0, "tokens": 0} for layer in settings.layers}
    for doc in docs:
        eligible[doc.layer]["files"] += 1
        eligible[doc.layer]["tokens"] += doc.record["tokens"]
    cross_by_layer: dict[str, dict[str, int]] = {}
    by_id = {doc.id: doc for doc in docs}
    for sid in cross:
        entry = cross_by_layer.setdefault(by_id[sid].layer, {"files": 0, "tokens": 0})
        entry["files"] += 1
        entry["tokens"] += by_id[sid].record["tokens"]
    worst = max(packs, key=lambda p: (p.total_tokens / p.budget.limit, p.id), default=None)
    return {
        "version": 1,
        "settings": settings.as_dict(),
        "inventory": {
            "sources": len(records),
            "excluded": sum(1 for r in records if r.get("excluded")),
            "duplicates": sum(1 for r in records if not r.get("excluded") and r.get("duplicate_of")),
            "other_layers": sum(1 for r in records if is_eligible(r) and r["layer"] not in settings.layers),
            "packed": eligible,
        },
        "skipped": {"changed": sorted(skipped["changed"]), "missing": sorted(skipped["missing"]), "unpackable": unpackable},
        "packs": len(packs),
        "by_platform": by_platform,
        "closest_to_limit": None if worst is None else {
            "pack": worst.id, "total_tokens": worst.total_tokens, "limit": worst.budget.limit,
            "content_tokens": worst.content_tokens, "chunk": worst.budget.chunk,
        },
        "splits": splits,
        "cross_check": {"by_layer": cross_by_layer, "sources": {sid: cross[sid] for sid in sorted(cross)}},
    }


# --- consumption: measured bases and the projection --------------------------------------


def read_consumption(path: str | Path) -> tuple[dict[str, int], dict[str, dict[str, Any]], list[str]]:
    """From a consumption log: the last BASE input per platform, the last complete reading run, and lines skipped.

    A reading run counts for the projection only when it read a real pack, did
    not compact, and its `notes` say it was complete (complete/completo/completa,
    and not partial/parcial/incomplete).
    """
    bases: dict[str, int] = {}
    runs: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            notes.append(f"line {number}: not JSON")
            continue
        if not isinstance(record, dict) or record.get("kind") != "consumption":
            continue
        problems = validate(record, "consumption")
        if problems:
            notes.append(f"line {number}: {problems[0]}")
            continue
        if record["pack"] == "BASE":
            bases[record["platform"]] = record["input_tokens"]
            continue
        text = record.get("notes") or ""
        if record["pack_tokens_o200k"] > 0 and not record["compacted"] and COMPLETE_RE.search(text) and not NOT_COMPLETE_RE.search(text):
            runs[record["platform"]] = record
    return bases, runs, notes


def projection(packs: list[Pack], runs: dict[str, dict[str, Any]], settings: Settings) -> dict[str, Any]:
    """Per platform: input tokens summed per pack token in a complete run, times the pack tokens of the plan."""
    out: dict[str, Any] = {}
    for platform in settings.platforms:
        tokens = sum(p.pack_tokens for p in packs if p.platform == platform)
        run = runs.get(platform)
        entry: dict[str, Any] = {"pack_tokens": tokens, "run": None}
        if run is not None and run["reader_model"] != settings.models[platform]:
            entry["note"] = f"the complete run {run['pack']} used {run['reader_model']}, not {settings.models[platform]}"
        elif run is not None:
            per_in = run["input_tokens"] / run["pack_tokens_o200k"]
            per_out = run["output_tokens"] / run["pack_tokens_o200k"]
            entry.update({
                "run": run["pack"], "run_pack_tokens": run["pack_tokens_o200k"], "run_input_tokens": run["input_tokens"],
                "input_per_pack_token": round(per_in, 3), "projected_input_tokens": round(per_in * tokens),
                "output_per_pack_token": round(per_out, 4), "projected_output_tokens": round(per_out * tokens),
            })
        out[platform] = entry
    return out


# --- writing -------------------------------------------------------------------------


def dump(data: Any) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def source_roots(records: list[dict[str, Any]], base_dir: Path) -> list[Path]:
    roots = set()
    for record in records:
        path = source_path(record, base_dir).as_posix()
        relpath = record["relpath"]
        if path.endswith("/" + relpath):
            roots.add(path[: -len(relpath) - 1])
    return [Path(root) for root in sorted(roots)]


def check_out(out: str | Path, records: list[dict[str, Any]], base_dir: Path) -> None:
    """Lastro never writes inside a notebook or an agent memory."""
    target = Path(out).resolve()
    for root in source_roots(records, base_dir):
        root = root.resolve()
        if target == root or root in target.parents:
            raise GuardError(f"the packs folder {target.as_posix()} is inside {root.as_posix()}, a folder the inventory reads; pick one outside")


def clear(out: Path, retry_too: bool = True) -> None:
    """Remove the pack files an earlier plan wrote (only names this planner makes) and its summary."""
    for platform in PLATFORMS:
        folder = out / platform
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file() and PACK_FILE_RE.match(path.name) and (retry_too or not path.name.startswith("R-")):
                path.unlink()
    (out / SUMMARY_FILE).unlink(missing_ok=True)


def write_packs(out: str | Path, packs: list[Pack]) -> None:
    out = Path(out)
    for pack in packs:
        folder = out / pack.platform
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{pack.id}.txt").write_bytes(pack.text.encode("utf-8"))
        (folder / f"{pack.id}.json").write_bytes(dump(pack.manifest()))


def write(out: str | Path, result: Plan) -> None:
    """Replace an earlier plan in `out` with this one."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    clear(out)
    write_packs(out, result.packs)
    (out / SUMMARY_FILE).write_bytes(dump(result.summary))


# --- the table --------------------------------------------------------------------------


def _n(value: int) -> str:
    return f"{value:,}"


def table_text(summary: dict[str, Any]) -> list[str]:
    inv = summary["inventory"]
    packed = inv["packed"]
    lines = [
        f"to read: {_n(sum(v['files'] for v in packed.values()))} files, {_n(sum(v['tokens'] for v in packed.values()))} tokens ("
        + ", ".join(f"{layer} {_n(v['files'])} files {_n(v['tokens'])}" for layer, v in packed.items())
        + f"); left out: {_n(inv['excluded'])} excluded, {_n(inv['duplicates'])} copies",
        f"{'platform':12} {'layer':5} {'model':22} {'packs':>5} {'files':>6} {'content tokens':>15} {'largest / cap':>19} {'largest call / limit':>23}",
    ]
    if summary.get("tokens_estimated"):
        lines.insert(0, f"tokens ESTIMATED ({summary['tokenizer']}): tiktoken or its o200k_base table is not here "
                        "(pip install lastro[audit], once online); every budget below is an estimate")
    for platform, layers in summary["by_platform"].items():
        for layer, s in layers.items():
            extra = []
            if s["parts"]:
                extra.append(f"{s['parts']} parts")
            if s["cross_check"]:
                extra.append(f"{s['cross_check']} cross-check")
            lines.append(
                f"{platform:12} {layer:5} {s['model']:22} {s['packs']:>5} {s['files']:>6} {_n(s['content_tokens']):>15} "
                f"{_n(s['largest_content']) + ' / ' + _n(s['cap']):>19} {_n(s['largest_total']) + ' / ' + _n(s['limit']):>23}"
                + (f"  ({', '.join(extra)})" if extra else "")
            )
    for platform, layers in summary["by_platform"].items():
        lines.append(f"{platform}: {sum(s['packs'] for s in layers.values())} packs, "
                     f"{_n(sum(s['pack_tokens'] for s in layers.values()))} pack tokens, base {_n(next(iter(layers.values()))['base'])}")
    worst = summary["closest_to_limit"]
    if worst:
        lines.append(f"closest to the limit: {worst['pack']}, call {_n(worst['total_tokens'])} of {_n(worst['limit'])} "
                     f"({100 * worst['total_tokens'] / worst['limit']:.1f}%), content {_n(worst['content_tokens'])} of a {_n(worst['chunk'])} piece")
    if summary["splits"]:
        lines.append(f"cut into parts: {len(summary['splits'])} (file, platform): "
                     + "; ".join(f"{s['source']} {s['platform']} {_n(s['tokens'])} tokens in {len(s['parts'])}" for s in summary["splits"][:6])
                     + (" ..." if len(summary["splits"]) > 6 else ""))
    cross = summary["cross_check"]["by_layer"]
    if cross:
        lines.append("cross-check: " + ", ".join(f"{layer} {v['files']} files {_n(v['tokens'])} tokens" for layer, v in sorted(cross.items())))
    skipped = summary["skipped"]
    if skipped["changed"] or skipped["missing"]:
        lines.append(f"NOT PACKED: {len(skipped['changed'])} changed and {len(skipped['missing'])} missing since the inventory "
                     "(run `lastro inventory` again)")
    if skipped["unpackable"]:
        lines.append(f"NOT PACKED: {len(skipped['unpackable'])} with a line larger than the piece (listed in the summary)")
    for platform, p in summary.get("projection", {}).items():
        if p.get("run"):
            lines.append(f"projection {platform}: {p['input_per_pack_token']} input tokens per pack token (run {p['run']}) x "
                         f"{_n(p['pack_tokens'])} = {_n(p['projected_input_tokens'])} input tokens, {_n(p['projected_output_tokens'])} output")
        elif p.get("note"):
            lines.append(f"projection {platform}: none ({p['note']})")
    return lines
