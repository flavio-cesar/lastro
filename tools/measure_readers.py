"""Measure what one reader run costs on each agent CLI, from the CLI's own records.

Optional tooling for whoever wants to compare reader models on their own
subscription. In daily use the agent calls Lastro; the reading round and the
optional `lastro judge` run the person's own CLI, on their own login, only when
they start them.

    python tools/measure_readers.py base --platform claude --out <folder>
    python tools/measure_readers.py read --platform codex --pack pack.txt --out <folder>

Each run happens in a fresh temporary folder that holds only the pack, with
the smallest setup the CLI allows (no MCP servers, no instruction files, only
file reading and writing). Tokens come from where each CLI writes them:

    Claude Code  ~/.claude/projects/*/<session>.jsonl, message.usage per call
    Codex        ~/.codex/sessions/**/rollout-*<thread>.jsonl, token_count events
    Antigravity  the JSON of `agy -p`, when it carries usage, and `agy usage --json`

Never measure with --no-session-persistence (Claude) or --ephemeral (Codex):
they delete the record this script reads.

Writes one `consumption` record (lastro.schema.contracts) per run to
<out>/consumo.jsonl and the raw details to <out>/runs/<run>.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

HOME = Path.home()
DEFAULT_MODELS = {"claude": "claude-haiku-5-5", "codex": "gpt-6-luna", "antigravity": "gemini-4-hydrogen-low"}
BASE_PROMPT = "Responda só OK."
TOOLS_PROMPT = (
    "Sem usar nenhuma ferramenta, liste em uma linha só os nomes das ferramentas que você tem, "
    "e em outra linha os nomes dos arquivos de instrução ou memória que você recebeu no contexto. Nada mais."
)
READ_PROMPT = (
    "Leia o arquivo {pack} desta pasta e siga as instruções que estão no topo dele. "
    "Escreva a saída nesta pasta, um arquivo novo por lote (out-001.jsonl, out-002.jsonl, ...), "
    "como as instruções pedem. Não abra nenhum outro arquivo. Quando terminar todos os arquivos "
    "do pacote, responda só FIM."
)


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _exe(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} is not on PATH")
    return found


def _run(cmd: list[str], cwd: Path, timeout: float) -> tuple[subprocess.CompletedProcess[str], float]:
    start = time.monotonic()
    proc = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        stdin=subprocess.DEVNULL,
    )
    return proc, time.monotonic() - start


# --- Claude Code ----------------------------------------------------------------


def claude_calls(transcript: Path) -> list[dict[str, int]]:
    """One entry per model call, deduplicated by message id (streamed lines repeat it)."""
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
            "input": int(usage.get("input_tokens") or 0),
            "cache_read": int(usage.get("cache_read_input_tokens") or 0),
            "cache_write": int(usage.get("cache_creation_input_tokens") or 0),
            "output": int(usage.get("output_tokens") or 0),
        }
    out = [calls[k] for k in order]
    if compacted and out:
        out[-1]["compacted"] = 1
    return out


def run_claude(prompt: str, workdir: Path, model: str, timeout: float) -> dict[str, Any]:
    session = str(uuid.uuid4())
    cmd = [
        _exe("claude"), "-p", prompt, "--model", model, "--safe-mode", "--strict-mcp-config",
        "--tools", "Read,Write", "--permission-mode", "acceptEdits", "--output-format", "json",
        "--session-id", session,
    ]
    proc, seconds = _run(cmd, workdir, timeout)
    result: dict[str, Any] = {}
    try:
        result = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except ValueError:
        result = {"raw_stdout": proc.stdout[-2000:]}
    found = sorted((HOME / ".claude" / "projects").glob(f"*/{session}.jsonl"))
    calls = claude_calls(found[0]) if found else []
    return {
        "returncode": proc.returncode, "seconds": seconds, "stderr": proc.stderr[-2000:],
        "answer": result.get("result"), "log_path": str(found[0]) if found else None,
        "calls": calls, "reported": {k: result.get(k) for k in ("usage", "modelUsage", "total_cost_usd", "num_turns")},
        "quota_before": None, "quota_after": None,
    }


# --- Codex ----------------------------------------------------------------------


def codex_session_file(thread: str) -> Path | None:
    found = sorted((HOME / ".codex" / "sessions").rglob(f"rollout-*{thread}*.jsonl"))
    return found[-1] if found else None


def codex_calls(session: Path) -> tuple[list[dict[str, int]], dict[str, Any], dict[str, Any], bool]:
    calls: list[dict[str, int]] = []
    first_limits: dict[str, Any] = {}
    last_limits: dict[str, Any] = {}
    compacted = False
    for line in session.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get("payload") or {}
        kind = str(payload.get("type") or row.get("type") or "")
        if "compact" in kind:
            compacted = True
        if payload.get("type") != "token_count":
            continue
        info = payload.get("info") or {}
        last = info.get("last_token_usage") or {}
        limits = payload.get("rate_limits") or info.get("rate_limits") or {}
        if limits:
            first_limits = first_limits or limits
            last_limits = limits
        if last:
            entry = {
                "input": int(last.get("input_tokens") or 0),
                "cache_read": int(last.get("cached_input_tokens") or 0),
                "cache_write": int(last.get("cache_write_input_tokens") or 0),
                "output": int(last.get("output_tokens") or 0) + int(last.get("reasoning_output_tokens") or 0),
            }
            if not calls or entry != calls[-1]:
                calls.append(entry)
    return calls, first_limits, last_limits, compacted


def run_codex(prompt: str, workdir: Path, model: str, timeout: float) -> dict[str, Any]:
    # --ignore-user-config drops the MCP servers of config.toml, but Codex still
    # lists every installed skill and plugin in the context: the switches below
    # take them out (measured: 31k tokens of base without them).
    # On Windows the workspace sandbox refuses even `Get-Content` unless the
    # elevated Windows sandbox is on; --ignore-user-config drops that setting
    # with the rest, so it is passed again here (tested 2026-12-07).
    cmd = [
        _exe("codex"), "exec", "-m", model, "-s", "workspace-write",
        "-c", 'approval_policy="never"', "-c", 'windows.sandbox="elevated"', "--ignore-user-config",
        "--skip-git-repo-check", "--disable", "apps", "--disable", "plugins", "--disable", "skill_search",
        "--enable", "skip_host_skill_discovery", "--disable", "multi_agent", "--disable", "image_generation",
        "--disable", "browser_use", "--disable", "computer_use", "--disable", "goals", "--disable", "hooks",
        "-C", str(workdir), "--json", prompt,
    ]
    proc, seconds = _run(cmd, workdir, timeout)
    thread = None
    answer = None
    for line in proc.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        thread = thread or event.get("thread_id")
        item = event.get("item") or {}
        if item.get("type") in ("agent_message", "assistant_message") and item.get("text"):
            answer = item["text"]
    session = codex_session_file(thread) if thread else None
    calls, before, after, compacted = codex_calls(session) if session else ([], {}, {}, False)
    if compacted and calls:
        calls[-1]["compacted"] = 1
    return {
        "returncode": proc.returncode, "seconds": seconds, "stderr": proc.stderr[-2000:], "answer": answer,
        "log_path": str(session) if session else None, "calls": calls, "reported": {"thread": thread},
        "quota_before": before, "quota_after": after,
    }


# --- Antigravity ------------------------------------------------------------------


def agy_usage() -> Any:
    try:
        proc, _ = _run([_exe("agy"), "usage", "--json"], Path.cwd(), 60)
        return json.loads(proc.stdout) if proc.stdout.strip() else {"stderr": proc.stderr[-500:]}
    except (ValueError, subprocess.TimeoutExpired) as exc:
        return {"error": str(exc)}


def agy_used_percent(usage_json: Any, window: str, group: str = "Gemini Models") -> float | None:
    """`agy usage --json` answers with text lines such as
    'Gemini Models<TAB>Five Hour Limit Remaining<TAB>100%<TAB><reset>'. Used = 100 - remaining."""
    if not isinstance(usage_json, dict):
        return None
    label = {"primary": "Five Hour Limit Remaining", "secondary": "Weekly Limit Remaining"}[window]
    for line in str(usage_json.get("response") or "").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0].strip() == group and parts[1].strip() == label:
            try:
                return round(100.0 - float(parts[2].strip().rstrip("%")), 2)
            except ValueError:
                return None
    return None


def run_agy(prompt: str, workdir: Path, model: str, timeout: float) -> dict[str, Any]:
    before = agy_usage()
    cmd = [_exe("agy"), "-p", prompt, "--model", model, "--mode", "accept-edits", "--output-format", "json"]
    proc, seconds = _run(cmd, workdir, timeout)
    after = agy_usage()
    result: Any = {}
    try:
        result = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except ValueError:
        result = {"raw_stdout": proc.stdout[-2000:]}
    # `agy -p --output-format json` carries {"usage": {input_tokens, output_tokens,
    # thinking_tokens, cache_read_tokens, total_tokens}} for the whole run (seen
    # on 2026-12-06, agy 1.5.25). It is one aggregate, not one entry per call.
    usage = result.get("usage") if isinstance(result, dict) else None
    calls = []
    if isinstance(usage, dict):
        calls.append({
            "input": int(usage.get("input_tokens") or 0),
            "cache_read": int(usage.get("cache_read_tokens") or 0),
            "cache_write": 0,
            "output": int(usage.get("output_tokens") or 0) + int(usage.get("thinking_tokens") or 0),
            "aggregate": 1,
        })
    numbers = sorted(usage) if isinstance(usage, dict) else []
    answer = result.get("result") or result.get("response") or result.get("text") if isinstance(result, dict) else None
    return {
        "returncode": proc.returncode, "seconds": seconds, "stderr": proc.stderr[-2000:], "answer": answer,
        "log_path": None, "calls": calls, "reported": {"usage_keys": numbers, "json_keys": sorted(result) if isinstance(result, dict) else []},
        "quota_before": before, "quota_after": after,
    }


RUNNERS = {"claude": run_claude, "codex": run_codex, "antigravity": run_agy}


# --- one measured run -------------------------------------------------------------


def _pct(limits: Any, which: str) -> float | None:
    if not isinstance(limits, dict):
        return None
    if "response" in limits:  # agy usage --json
        return agy_used_percent(limits, which)
    block = limits.get(which) or {}
    value = block.get("used_percent") if isinstance(block, dict) else None
    return float(value) if isinstance(value, (int, float)) else None


def summarize(platform: str, model: str, pack: str, pack_tokens: int, raw: dict[str, Any], plan: str,
              started: str, hard_limit: int) -> dict[str, Any]:
    calls = raw["calls"]
    contexts = [c["input"] + c["cache_read"] + c["cache_write"] for c in calls]
    peak = max(contexts) if contexts else None
    aggregate = any(c.get("aggregate") for c in calls)
    if aggregate:
        # One total for the whole run (Antigravity): the peak context of a single
        # call is not known, so it is not reported and cannot flag compaction.
        peak = None
    record: dict[str, Any] = {
        "kind": "consumption", "platform": platform, "plan": plan, "orchestrator_model": None,
        "reader_model": model, "pack": pack, "pack_tokens_o200k": pack_tokens,
        "platform_tokens": None, "factor": None,
        "input_tokens": sum(contexts), "output_tokens": sum(c["output"] for c in calls),
        "cache_read_tokens": sum(c["cache_read"] for c in calls),
        "cache_write_tokens": sum(c["cache_write"] for c in calls),
        "calls": None if aggregate else len(calls), "duration_s": round(raw["seconds"], 1), "owner_active": None,
        "compacted": any(c.get("compacted") for c in calls) or (peak is not None and peak > hard_limit),
        "peak_context_tokens": peak, "started_at": started, "log_path": raw.get("log_path"),
        "pct_5h_before": _pct(raw.get("quota_before"), "primary"), "pct_5h_after": _pct(raw.get("quota_after"), "primary"),
        "pct_week_before": _pct(raw.get("quota_before"), "secondary"), "pct_week_after": _pct(raw.get("quota_after"), "secondary"),
        "notes": None,
    }
    if contexts and pack_tokens:
        # The first call of a read already holds the base; the pack enters on the first Read.
        record["platform_tokens"] = None
    return record


def measure(platform: str, prompt: str, pack_label: str, pack_file: Path | None, model: str, out: Path,
            timeout: float, plan: str, hard_limit: int, keep: bool) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    (out / "runs").mkdir(exist_ok=True)
    # resolve(): on Windows the temp folder often comes with an 8.3 short name in
    # it (a part like NAME~1), and Claude Code stops to ask before reading such a path.
    workdir = Path(tempfile.mkdtemp(prefix=f"lastro-{platform}-")).resolve()
    pack_tokens = 0
    if pack_file:
        shutil.copyfile(pack_file, workdir / pack_file.name)
        try:
            import tiktoken  # type: ignore[import-untyped]

            pack_tokens = len(tiktoken.get_encoding("o200k_base").encode(pack_file.read_text(encoding="utf-8"), disallowed_special=()))
        except ImportError:
            pack_tokens = 0
    started = now_iso()
    raw = RUNNERS[platform](prompt, workdir, model, timeout)
    record = summarize(platform, model, pack_label, pack_tokens, raw, plan, started, hard_limit)
    run_id = f"{started[:19].replace(':', '')}-{platform}-{pack_label}"
    outputs = {p.name: p.stat().st_size for p in workdir.iterdir() if pack_file is None or p.name != pack_file.name}
    details = {"record": record, "raw": raw, "workdir": str(workdir), "outputs": outputs, "prompt": prompt}
    (out / "runs" / f"{run_id}.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "consumo.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    if not keep and pack_file is None:
        shutil.rmtree(workdir, ignore_errors=True)
    return details


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("base", "tools", "read"):
        p = sub.add_parser(name)
        p.add_argument("--platform", choices=sorted(RUNNERS), required=True)
        p.add_argument("--model")
        p.add_argument("--out", required=True, type=Path)
        p.add_argument("--plan", default="subscription")
        p.add_argument("--timeout", type=float, default=3600)
        p.add_argument("--hard-limit", type=int, default=600_000)
        if name == "read":
            p.add_argument("--pack", required=True, type=Path)
            p.add_argument("--label")
            p.add_argument("--output-name", default="out.jsonl")
    args = parser.parse_args(argv)
    model = args.model or DEFAULT_MODELS[args.platform]
    if args.command == "base":
        details = measure(args.platform, BASE_PROMPT, "BASE", None, model, args.out, args.timeout, args.plan, args.hard_limit, False)
    elif args.command == "tools":
        details = measure(args.platform, TOOLS_PROMPT, "TOOLS", None, model, args.out, args.timeout, args.plan, args.hard_limit, False)
    else:
        prompt = READ_PROMPT.format(pack=args.pack.name, output=args.output_name)
        details = measure(args.platform, prompt, args.label or args.pack.stem, args.pack, model, args.out,
                          args.timeout, args.plan, args.hard_limit, True)
    record = details["record"]
    first = details["raw"]["calls"][0] if details["raw"]["calls"] else None
    print(json.dumps({
        "platform": args.platform, "model": model, "returncode": details["raw"]["returncode"],
        "first_call_context": (first["input"] + first["cache_read"] + first["cache_write"]) if first else None,
        "calls": record["calls"], "input_tokens": record["input_tokens"], "output_tokens": record["output_tokens"],
        "peak_context": record["peak_context_tokens"], "compacted": record["compacted"], "seconds": record["duration_s"],
        "answer": (details["raw"].get("answer") or "")[:300], "workdir": details["workdir"],
        "stderr_tail": details["raw"]["stderr"][-300:],
    }, ensure_ascii=False, indent=2))
    return 0 if details["raw"]["returncode"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
