"""The judge: a cheap model reads a batch of pairs, a medium model reads again what matters.

    lastro judge --candidates DIR/candidates.jsonl --level cheap --out DIR [--dry-run]

Copy pairs found by the exact quote need no model: they go straight to
`pairs.jsonl`, with `judge: "exact-quote"` (the contract has no level for a
rule, so they carry the cheapest one, `cheap`).

Every other candidate is judged in batches of BATCH_SIZE pairs. A batch is one
request file (short instructions: the five verdicts, what `winner` means,
that dates and authority matter and that a different scope is not a conflict;
then each pair with both claims and one answer line to fill). An agent CLI
runs in a fresh temporary folder that holds only that file and writes
`answers.jsonl`: `pair` records of the contract, one per line. A line that is
not JSON, breaks the contract, names a pair that was not asked or swaps a and
b is counted, and its pair goes into a new request, as does a pair with no
answer; after MAX_ATTEMPTS the pair is listed as unanswered.

Goes up to the medium model (only when the run starts at `cheap`):
a cheap answer with `confidence: low`; a `conflicts` or `supersedes` that
would take out of force a rule or decision in force read always or on task
(the loser, or, with no winner, either side); and a pair the cheap judge never
answered. The medium answer replaces the cheap one.

The CLI is injected (`Runner`): the tests use a fake judge. The real one is
`claude -p` with the minimal reader of tools/measure_readers.py (no MCP, no
instruction files, only Read and Write), `claude-haiku-5-5` for `cheap` and
`claude-sonnet-5-5` for `medium`, one process at a time.

Written to the out folder:

    pairs.jsonl            the final verdict of every pair (sorted by id)
    judged-<level>.jsonl   every valid answer of that level, appended as it comes (a rerun
                           reuses them and asks only what is missing)
    unanswered.jsonl       candidates no judge answered
    consumption.jsonl      one `consumption` record per CLI run
    requests/, answers/    each request file and the raw answers, to audit
    judge-summary.json     counts per level, attempts, problems, escalation reasons

`--dry-run` writes the requests of the first level to requests/dry-run/ and
says how many runs and how many tokens it would take. It calls nothing.

`--reuse FILE` takes the final verdicts of an earlier pairs.jsonl for the pairs
that stayed the same (same pair id, same a and b) and asks only the others.
With `--dry-run` it also writes pairs.jsonl with what is already known (the
copies and the reused verdicts) and pending.jsonl with the pairs still to
judge, so the queue can be previewed without calling a model.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import tempfile
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from lastro.pairs import PairsError
from lastro.pairs.claims import read_jsonl, write_json, write_jsonl
from lastro.schema.contracts import normalize_text, validate

PLATFORM = "claude"
MODELS = {"cheap": "claude-haiku-5-5", "medium": "claude-sonnet-5-5"}
LEVELS = ("cheap", "medium")
BATCH_SIZE = 40
MAX_ATTEMPTS = 2  # the first try and one new try (plan 2.4: invalid output at most 2% after one new try)
TIMEOUT_S = 1800.0
REQUEST_NAME = "request.md"
ANSWERS_NAME = "answers.jsonl"
COPY_JUDGE = "exact-quote"
PROMPT = (
    f"Read {REQUEST_NAME} in this folder and follow the instructions at its top. "
    f"Write every answer to {ANSWERS_NAME} in this folder, in one single write. "
    "Open no other file. When the file is written, answer only DONE."
)

# For --dry-run. A minimal Claude reader starts with about 4.8k tokens (measured
# on 2026-12-06); a judge run makes about three model calls (read the request,
# write the answers, answer DONE), and each call reads the whole context again.
BASE_TOKENS = 4800
CALLS_PER_RUN = 3
ANSWER_TOKENS_PER_PAIR = 90

READ_LABEL = {"always": "read always", "on_task": "read on task", "on_demand": "read on demand", "unreached": "read by no agent"}


class JudgeError(PairsError):
    """The judge cannot run (no CLI, a broken candidates file)."""


@dataclass(frozen=True)
class JudgeCall:
    """One run of an agent CLI: the folder holds only the request file."""

    workdir: Path
    request: str
    answers: str
    prompt: str
    model: str
    level: str
    timeout: float


@dataclass
class RunResult:
    returncode: int
    seconds: float
    calls: list[dict[str, int]] = field(default_factory=list)  # input, cache_read, cache_write, output per model call
    log_path: str | None = None
    answer: str | None = None
    stderr: str = ""
    compacted: bool = False


Runner = Callable[[JudgeCall], RunResult]


# --- the request ----------------------------------------------------------------------------

INSTRUCTIONS = """# Lastro judge: {count} pairs (level {level}, request {name})

You compare pairs of statements found in the notes that one person (the owner)
and their coding agents wrote. For each pair, say what the two statements are
to each other. Read only this file. Open no other file, folder or tool.

## Verdicts
- `copy`: A and B say the same thing (the same rule, decision or fact), even in other words.
- `supersedes`: one replaces the other: it revokes, removes, suspends or changes it, or it is
  a newer version of the same rule. `winner` is the one that holds now. Required.
- `conflicts`: an agent cannot follow both in the same situation, and neither text says it
  replaced the other. `winner` is the one that should hold when dates or the owner's words
  make it clear; otherwise null.
- `different_scope`: they look opposite but apply to different projects, tools, tasks or
  situations, so both hold. This is never a conflict.
- `unrelated`: different subjects that only share words.

## How to decide
1. Dates matter. A dated revocation, removal or change replaces what came before it. A line
   that records that a rule was revoked or suspended replaces that rule: `supersedes`, with
   the revocation as winner. An old rule marked superseded is replaced by the newer one.
2. Authority matters. `owner_quote` (the owner's own words) and `owner_approved` weigh more
   than `agent_note` (what an agent wrote on its own).
3. A different scope is not a conflict. Read the scope and the words that limit each
   statement (a project, a tool, a kind of task, a channel, a period).
4. `winner` is "a", "b" or null. For `copy`: the newer or more complete one, or null when
   they are the same. For `different_scope` and `unrelated`: null.
5. `confidence` is "low" when you are not sure. A low answer goes to a stronger model; that
   is useful, not a failure.
6. `why`: one short sentence (at most 300 characters), in the language of the statements,
   naming what decided it (a date, the owner's words, a scope).

## What to write
Write `{answers}` in this folder, in one single write: one JSON object per line, one line
per pair, {count} lines, nothing else (no code fences, no comments). Copy the answer line
given under each pair and fill `verdict`, `winner`, `confidence` and `why`. Keep `id`, `a`,
`b`, `judge` and `level` as they are.

When the file is written, answer only DONE.
"""


def _scope_text(scope: dict[str, Any]) -> str:
    parts = [f"{label} {', '.join(scope[key])}" for key, label in (("projects", "projects"), ("tools", "tools"), ("task_kinds", "task kinds")) if scope.get(key)]
    return "; ".join(parts) or "everywhere"


def _claim_block(mark: str, view: dict[str, Any]) -> list[str]:
    lines = view["lines"]
    where = f"{view['path']}:{lines[0]}" + (f"-{lines[1]}" if lines[1] != lines[0] else "")
    head = (
        f"{mark}: {view['category']}, {view['status']}, {view['authority']}, date {view.get('date') or 'none'}, "
        f"{READ_LABEL.get(view['read_mode'], view['read_mode'])}, {view['level']} level · {where}"
    )
    out = [head, f"   statement: {normalize_text(view['statement'])}", f'   quote: "{normalize_text(view["quote"])}"',
           f"   scope: {_scope_text(view.get('scope') or {})}"]
    if view.get("supersedes_hint"):
        out.append(f"   says it replaces: {normalize_text(view['supersedes_hint'])}")
    return out


def answer_template(candidate: dict[str, Any], model: str, level: str) -> dict[str, Any]:
    return {
        "kind": "pair", "id": candidate["pair_id"], "a": candidate["a"]["id"], "b": candidate["b"]["id"],
        "verdict": "", "winner": None, "confidence": "", "why": "", "judge": model, "level": level,
    }


def render_request(batch: list[dict[str, Any]], level: str, name: str, model: str) -> str:
    parts = [INSTRUCTIONS.format(count=len(batch), level=level, name=name, answers=ANSWERS_NAME)]
    for number, candidate in enumerate(batch, 1):
        parts.append(f"## Pair {number} of {len(batch)} · {candidate['pair_id']}")
        parts += _claim_block("A", candidate["a"])
        parts += _claim_block("B", candidate["b"])
        parts.append("answer: " + json.dumps(answer_template(candidate, model, level), ensure_ascii=False))
        parts.append("")
    return "\n".join(parts)


def parse_answers(text: str, batch: dict[str, dict[str, Any]], model: str, level: str) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """The valid pair records of an answers file (the first per pair), and every problem."""
    valid: dict[str, dict[str, Any]] = {}
    problems: list[dict[str, Any]] = []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("```"):
            continue
        if stripped.casefold().startswith("answer:"):  # the label of the template line, copied along
            stripped = stripped[len("answer:"):].strip()
        try:
            record = json.loads(stripped)
        except ValueError:
            problems.append({"line": number, "reason": "not_json", "text": stripped[:200]})
            continue
        if not isinstance(record, dict):
            problems.append({"line": number, "reason": "not_an_object"})
            continue
        pid = record.get("id")
        candidate = batch.get(pid) if isinstance(pid, str) else None
        if candidate is None:
            problems.append({"line": number, "reason": "unknown_pair", "pair": str(pid)[:40]})
            continue
        if pid in valid:
            problems.append({"line": number, "reason": "repeated", "pair": pid})
            continue
        record = {**record, "judge": model, "level": level}  # the truth, whatever was copied
        issues = validate(record, "pair")
        if record.get("a") != candidate["a"]["id"] or record.get("b") != candidate["b"]["id"]:
            issues.append("a and b must be the claims of the pair, in the order given")
        if issues:
            problems.append({"line": number, "reason": "invalid", "pair": pid, "detail": "; ".join(issues)[:300]})
            continue
        valid[pid] = record
    return valid, problems


# --- tokens and consumption --------------------------------------------------------------------


@lru_cache(maxsize=1)
def _encoding() -> Any:
    from lastro.inventory.scan import load_encoding

    return load_encoding()


def count_tokens(text: str) -> tuple[int, bool]:
    """o200k tokens, or (estimate, True) when the tokenizer is not there."""
    encoding = _encoding()
    if encoding is None:
        from lastro.inventory.scan import estimate_tokens

        return estimate_tokens(len(text.encode("utf-8"))), True
    return len(encoding.encode_ordinary(text)), False


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def consumption(result: RunResult, model: str, name: str, request_tokens: int, started: str, notes: str) -> dict[str, Any]:
    contexts = [c.get("input", 0) + c.get("cache_read", 0) + c.get("cache_write", 0) for c in result.calls]
    record = {
        "kind": "consumption", "platform": PLATFORM, "plan": "subscription", "orchestrator_model": None,
        "reader_model": model, "pack": name, "pack_tokens_o200k": request_tokens, "platform_tokens": None, "factor": None,
        "input_tokens": sum(contexts), "output_tokens": sum(c.get("output", 0) for c in result.calls),
        "cache_read_tokens": sum(c.get("cache_read", 0) for c in result.calls),
        "cache_write_tokens": sum(c.get("cache_write", 0) for c in result.calls),
        "calls": len(result.calls), "duration_s": round(result.seconds, 1), "owner_active": None,
        "compacted": bool(result.compacted or any(c.get("compacted") for c in result.calls)),
        "peak_context_tokens": max(contexts) if contexts else None, "started_at": started,
        "log_path": result.log_path, "notes": notes,
    }
    problems = validate(record, "consumption")
    if problems:
        raise JudgeError(f"run {name}: the consumption record breaks the contract: {'; '.join(problems)}")
    return record


# --- the real CLI ------------------------------------------------------------------------------


def transcript_calls(transcript: Path) -> tuple[list[dict[str, int]], bool]:
    """One entry per model call of a Claude Code transcript (streamed lines repeat the message id)."""
    calls: dict[str, dict[str, int]] = {}
    order: list[str] = []
    compacted = False
    for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("isCompactSummary") or row.get("subtype") == "compact_boundary" or row.get("type") == "summary":
            compacted = True
        message = row.get("message") or {}
        usage = message.get("usage")
        if row.get("type") != "assistant" or not usage:
            continue
        key = message.get("id") or str(len(order))
        if key not in calls:
            order.append(key)
        calls[key] = {
            "input": int(usage.get("input_tokens") or 0), "cache_read": int(usage.get("cache_read_input_tokens") or 0),
            "cache_write": int(usage.get("cache_creation_input_tokens") or 0), "output": int(usage.get("output_tokens") or 0),
        }
    return [calls[k] for k in order], compacted


def claude_runner(call: JudgeCall) -> RunResult:
    """`claude -p` with the minimal reader: no MCP, no instruction files, only Read and Write.

    Never with --no-session-persistence: the transcript is where the tokens are read.
    """
    exe = shutil.which("claude")
    if not exe:
        raise JudgeError("claude is not on PATH")
    session = str(uuid.uuid4())
    cmd = [
        exe, "-p", call.prompt, "--model", call.model, "--safe-mode", "--strict-mcp-config", "--tools", "Read,Write",
        "--permission-mode", "acceptEdits", "--output-format", "json", "--session-id", session,
    ]
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, cwd=call.workdir, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=call.timeout, stdin=subprocess.DEVNULL,
        )
        code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        code, stdout, stderr = -1, "", f"timed out after {call.timeout:.0f} s"
    seconds = time.monotonic() - start
    answer = None
    try:
        answer = (json.loads(stdout) if stdout.strip() else {}).get("result")
    except (ValueError, AttributeError):
        answer = stdout[-500:]
    found = sorted((Path.home() / ".claude" / "projects").glob(f"*/{session}.jsonl"))
    calls, compacted = transcript_calls(found[0]) if found else ([], False)
    return RunResult(code, seconds, calls, str(found[0]) if found else None, answer, stderr[-2000:], compacted)


def default_runner() -> Runner:
    if not shutil.which("claude"):
        raise JudgeError("claude is not on PATH: install Claude Code, or use --dry-run to see the requests")
    return claude_runner


# --- one level ----------------------------------------------------------------------------------


def load_candidates(path: str | Path) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for number, record, problem in read_jsonl(Path(path)):
        if problem or not isinstance(record, dict) or record.get("kind") != "candidate" or not isinstance(record.get("a"), dict):
            raise JudgeError(f"{path}, line {number}: not a candidate ({problem or 'kind, a or b missing'})")
        found[record["pair_id"]] = record
    return [found[key] for key in sorted(found)]


def needs_medium(candidate: dict[str, Any], pair: dict[str, Any] | None) -> str | None:
    """Why a pair goes up to the medium model, or None."""
    if pair is None:
        return "no_valid_answer"
    if pair["confidence"] == "low":
        return "low_confidence"
    if pair["verdict"] in ("conflicts", "supersedes"):
        if pair["winner"]:
            losers = [candidate["b"] if pair["winner"] == "a" else candidate["a"]]
        else:
            losers = [candidate["a"], candidate["b"]]
        for view in losers:
            if view["category"] in ("rule", "decision") and view["status"] == "in_force" and view["read_mode"] in ("always", "on_task"):
                return "takes_rule_out_of_force"
    return None


def _chunks(items: list[Any], size: int) -> list[list[Any]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _append_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def _previous(path: Path, wanted: set[str], level: str) -> dict[str, dict[str, Any]]:
    """Valid answers of an earlier run of this level, for the pairs still wanted."""
    found: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return found
    for _, record, problem in read_jsonl(path):
        if problem or not isinstance(record, dict) or record.get("id") not in wanted:
            continue
        if record.get("level") == level and not validate(record, "pair"):
            found[record["id"]] = record
    return found


def _next_number(folder: Path, level: str) -> int:
    return len(list(folder.glob(f"{level}-*.md")))


def run_level(
    candidates: list[dict[str, Any]], level: str, out: Path, runner: Runner, *,
    batch_size: int = BATCH_SIZE, models: dict[str, str] = MODELS, timeout: float = TIMEOUT_S,
    max_attempts: int = MAX_ATTEMPTS,
) -> tuple[dict[str, dict[str, Any]], list[str], dict[str, Any]]:
    """Judge every candidate at one level. Returns the valid answers, the pairs left unanswered and the counts."""
    model = models[level]
    requests, answers = out / "requests", out / "answers"
    requests.mkdir(parents=True, exist_ok=True)
    answers.mkdir(parents=True, exist_ok=True)
    judged_file = out / f"judged-{level}.jsonl"
    results: dict[str, dict[str, Any]] = {}
    problems: Counter[str] = Counter()
    stats: dict[str, Any] = {"model": model, "asked": len(candidates), "runs": 0, "attempts": 0, "failed_runs": 0}
    pending = list(candidates)
    attempt = 0
    while pending and attempt < max_attempts:
        attempt += 1
        stats["attempts"] = attempt
        failed: list[dict[str, Any]] = []
        for batch in _chunks(pending, batch_size):
            name = f"{level}-{_next_number(requests, level) + 1:03d}"
            text = render_request(batch, level, name, model)
            (requests / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")
            tokens, estimated = count_tokens(text)
            workdir = Path(tempfile.mkdtemp(prefix="lastro-judge-")).resolve()
            try:
                (workdir / REQUEST_NAME).write_text(text, encoding="utf-8", newline="\n")
                started = now_iso()
                result = runner(JudgeCall(workdir, REQUEST_NAME, ANSWERS_NAME, PROMPT, model, level, timeout))
                produced = workdir / ANSWERS_NAME
                raw = produced.read_text(encoding="utf-8-sig", errors="replace") if produced.is_file() else ""
            finally:
                shutil.rmtree(workdir, ignore_errors=True)
            (answers / f"{name}.jsonl").write_text(raw, encoding="utf-8", newline="\n")
            valid, issues = parse_answers(raw, {c["pair_id"]: c for c in batch}, model, level)
            for issue in issues:
                problems[issue["reason"]] += 1
            missing = [c for c in batch if c["pair_id"] not in valid]
            # problems count lines; `missing` counts pairs no line named (forgotten, or on a line cut short)
            problems["missing"] += sum(1 for c in missing if not any(i.get("pair") == c["pair_id"] for i in issues))
            stats["runs"] += 1
            stats["failed_runs"] += result.returncode != 0
            note = (f"judge level {level}, {len(batch)} pairs, attempt {attempt}, {len(valid)} valid"
                    + (", tokens estimated" if estimated else "") + (f", exit {result.returncode}" if result.returncode else ""))
            _append_jsonl(out / "consumption.jsonl", [consumption(result, model, name, tokens, started, note)])
            _append_jsonl(judged_file, [valid[c["pair_id"]] for c in batch if c["pair_id"] in valid])
            results.update(valid)
            failed += missing
        pending = failed
    stats["answered"] = len(results)
    stats["unanswered"] = len(pending)
    stats["problems"] = dict(sorted(problems.items()))
    return results, [c["pair_id"] for c in pending], stats


def plan_level(candidates: list[dict[str, Any]], level: str, out: Path, *, batch_size: int = BATCH_SIZE,
               models: dict[str, str] = MODELS) -> dict[str, Any]:
    """--dry-run: the requests of one level, written, and what they would cost. Calls nothing."""
    folder = out / "requests" / "dry-run"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.md"):
        old.unlink()
    model = models[level]
    request_tokens = estimated_input = estimated_output = 0
    estimated = False
    batches = _chunks(candidates, batch_size)
    for number, batch in enumerate(batches, 1):
        name = f"{level}-{number:03d}"
        text = render_request(batch, level, name, model)
        (folder / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")
        tokens, guess = count_tokens(text)
        estimated = estimated or guess
        request_tokens += tokens
        estimated_input += CALLS_PER_RUN * (BASE_TOKENS + tokens)
        estimated_output += ANSWER_TOKENS_PER_PAIR * len(batch) + 50
    return {
        "level": level, "model": model, "pairs": len(candidates), "runs": len(batches), "batch_size": batch_size,
        "request_tokens": request_tokens, "tokens_estimated_by_size": estimated,
        "estimated_input_tokens": estimated_input, "estimated_output_tokens": estimated_output,
        "how_estimated": f"per run: {CALLS_PER_RUN} model calls x (base {BASE_TOKENS} + request); output {ANSWER_TOKENS_PER_PAIR} per pair",
        "requests": folder.as_posix(),
    }


# --- the command ----------------------------------------------------------------------------------


def copy_pair(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "pair", "id": candidate["pair_id"], "a": candidate["a"]["id"], "b": candidate["b"]["id"], "verdict": "copy",
        "winner": None, "confidence": "high", "why": "The same quote, word for word, in two files (found with no model).",
        "judge": COPY_JUDGE, "level": "cheap",
    }


def reused_verdicts(path: str | Path, todo: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Valid verdicts of an earlier pairs.jsonl for the same pairs (same id, same a and b), never copies by quote."""
    wanted = {c["pair_id"]: c for c in todo}
    found: dict[str, dict[str, Any]] = {}
    for _, record, problem in read_jsonl(Path(path)):
        if problem or not isinstance(record, dict) or validate(record, "pair") or record["judge"] == COPY_JUDGE:
            continue
        candidate = wanted.get(record["id"])
        if candidate and record["a"] == candidate["a"]["id"] and record["b"] == candidate["b"]["id"]:
            found[record["id"]] = record
    return found


def run_judge(
    candidates_file: str | Path, level: str, out: str | Path, runner: Runner | None = None, *,
    dry_run: bool = False, batch_size: int = BATCH_SIZE, escalate: bool = True, timeout: float = TIMEOUT_S,
    models: dict[str, str] = MODELS, reuse: str | Path | None = None,
) -> dict[str, Any]:
    """Judge the candidates. `reuse`: an earlier pairs.jsonl whose final verdicts stand for the same pairs
    (same pair id, same a and b); only the other pairs are asked. With `dry_run` and `reuse`, pairs.jsonl
    holds what is already known (copies and reused verdicts) and pending.jsonl the pairs still to judge."""
    if level not in LEVELS:
        raise JudgeError(f"level must be one of {', '.join(LEVELS)}")
    if batch_size < 1:
        raise JudgeError("the batch size must be at least 1")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    candidates = load_candidates(candidates_file)
    copies = [c for c in candidates if c.get("verdict") == "copy"]
    todo_all = [c for c in candidates if c.get("verdict") != "copy"]
    reused_final = reused_verdicts(reuse, todo_all) if reuse else {}
    todo = [c for c in todo_all if c["pair_id"] not in reused_final]
    known = {c["pair_id"]: copy_pair(c) for c in copies}
    known.update(reused_final)
    if dry_run:
        plan = plan_level(todo, level, out, batch_size=batch_size, models=models)
        if level == "cheap" and escalate:
            plan["medium_after"] = f"decided after the cheap answers: at most {len(todo)} pairs go up to {models['medium']}"
        summary = {"dry_run": True, "candidates": len(candidates), "copies_without_model": len(copies),
                   "reused": len(reused_final), "pending": len(todo), **plan}
        if reuse:
            write_jsonl(out / "pairs.jsonl", [known[key] for key in sorted(known)])
            write_jsonl(out / "pending.jsonl", todo)
        write_json(out / "judge-plan.json", summary)
        return summary

    runner = runner or default_runner()
    by_id = {c["pair_id"]: c for c in todo}
    final: dict[str, dict[str, Any]] = dict(known)
    levels: dict[str, Any] = {}
    reused = _previous(out / f"judged-{level}.jsonl", set(by_id), level)
    results, unanswered, levels[level] = run_level(
        [c for c in todo if c["pair_id"] not in reused], level, out, runner,
        batch_size=batch_size, models=models, timeout=timeout)
    first = {**reused, **results}
    levels[level]["reused"] = len(reused)
    final.update(first)
    escalation: Counter[str] = Counter()
    medium_missing: list[str] = []
    if level == "cheap" and escalate:
        reasons = {pid: needs_medium(c, first.get(pid)) for pid, c in by_id.items()}
        up = [by_id[pid] for pid in sorted(reasons) if reasons[pid]]
        escalation.update(r for r in reasons.values() if r)
        reused_medium = _previous(out / "judged-medium.jsonl", {c["pair_id"] for c in up}, "medium")
        results_m, _, levels["medium"] = run_level(
            [c for c in up if c["pair_id"] not in reused_medium], "medium", out, runner,
            batch_size=batch_size, models=models, timeout=timeout)
        medium = {**reused_medium, **results_m}
        levels["medium"]["reused"] = len(reused_medium)
        final.update(medium)
        medium_missing = [c["pair_id"] for c in up if c["pair_id"] not in medium and c["pair_id"] in first]
        unanswered = [c["pair_id"] for c in up if c["pair_id"] not in medium and c["pair_id"] not in first]
    pairs = [final[key] for key in sorted(final)]
    for record in pairs:
        problems = validate(record, "pair")
        if problems:
            raise JudgeError(f"pair {record['id']} breaks the contract: {'; '.join(problems)}")
    write_jsonl(out / "pairs.jsonl", pairs)
    write_jsonl(out / "unanswered.jsonl", [by_id[pid] for pid in sorted(unanswered)])
    summary = {
        "dry_run": False, "candidates": len(candidates), "copies_without_model": len(copies),
        "reused_from_file": len(reused_final), "judged": len(todo),
        "pairs": len(pairs), "unanswered": len(unanswered), "medium_failed_kept_cheap": len(medium_missing),
        "levels": levels, "escalated": dict(sorted(escalation.items())),
        "verdicts": dict(sorted(Counter(p["verdict"] for p in pairs).items())),
        "by_level": dict(sorted(Counter(p["level"] for p in pairs if p["judge"] != COPY_JUDGE).items())),
    }
    write_json(out / "judge-summary.json", summary)
    return summary
