"""audit_review: the agent judges the new suspect pairs, a few per session.

    lastro audit-review --workspace FILE --agent NAME [--session ID] [--limit 10] [--candidates FILE]
    lastro audit-review --workspace FILE --agent NAME [--session ID] --answers FILE   (or - for stdin)

Asking hands the agent at most `--limit` pairs per session (default 10). A
session is what the agent says it is (`--session`, for example the session id
Claude Code passes to a hook); without one, it is the agent's day. A pair
handed out in a session is not handed out again in that session.

Where the pairs come from:

    --candidates FILE   candidates.jsonl of `lastro pairs` (B6b): the pairs that wait for
                        a judge (a `copy` found by the exact quote needs none); `a` and `b`
                        are claim ids, so the verdicts can go to `lastro resolve` as they are
    otherwise           the claims of the vault, through the same candidate finder
                        (`pairs.candidates.find`); `a` and `b` are the names of the nodes

A pair is new when no verdict of this vault's review log names it and the
vault has not settled it already (SUPERSEDES or CONFLICTS_WITH between the two,
or a queue item about both). First come the pairs with a draft (what an agent
captured), then those whose claims a file of the sweep's pending list
mentions, then the strongest by score.

Answering records each verdict as a `pair` record of the contract, with
`level: "cheap"` and `judge` = the agent's name, in
`<vault>/.lastro/protocol/review-pairs.jsonl`. Only a pair handed to this agent
in this session is taken, and each record is checked with
`contracts.validate` before it is kept. Nothing changes in the graph: a verdict
is one more input for the queue, and a person decides.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from lastro.pairs.candidates import find
from lastro.protocol import match, sweep
from lastro.protocol.context import ProtocolError, Target, read_json, safe_file_part, write_atomic, write_json
from lastro.schema.contracts import VERDICTS, validate

DEFAULT_LIMIT = 10
LOG_FILE = "review-pairs.jsonl"
SESSIONS_DIR = "review-sessions"
STATUS_BACK = {"active": "in_force", "superseded": "superseded", "archived": "revoked", "draft": "proposed",
               "under_review": "unknown"}
LEVEL_OF = {"Rule": "law", "Decision": "decision", "State": "state", "Memory": "memory"}
INSTRUCTIONS = (
    "For each pair, say what A and B are to each other: copy (the same thing), supersedes (one replaces the "
    "other: winner is the one that holds now), conflicts (an agent cannot follow both; winner only when a date or "
    "the owner's words make it clear), different_scope (different projects, tools or situations: both hold), "
    "unrelated. Dates and the owner's words weigh more than an agent's note. confidence: high or low. why: one "
    "short sentence. Answer with audit_review(answers=[{id, verdict, winner, confidence, why}, ...])."
)


def _log(target: Target) -> Path:
    return target.state / LOG_FILE


def judged(target: Target) -> dict[str, list[dict[str, Any]]]:
    """Every verdict of the review log, by pair id."""
    found: dict[str, list[dict[str, Any]]] = {}
    try:
        lines = _log(target).read_text(encoding="utf-8").splitlines()
    except OSError:
        return found
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get("id"):
            found.setdefault(record["id"], []).append(record)
    return found


def _session_file(target: Target, agent: str, session: str | None) -> Path:
    name = f"{safe_file_part(agent, 40)}--{safe_file_part(session or date.today().isoformat())}.json"
    return target.state / SESSIONS_DIR / name


def _unified(claim: match.Claim, notebook: str) -> dict[str, Any]:
    """A vault claim in the shape `pairs.candidates.find` reads."""
    first = claim.mentions[0] if claim.mentions else {}
    path = first.get("path") or ""
    root, _, relpath = path.partition("/")
    line = int(first.get("line") or 1)
    return {
        "claim_id": claim.name,
        "claim": {"category": claim.category, "status": STATUS_BACK.get(claim.status, "unknown"),
                  "authority": claim.authority or "agent_note", "date": claim.date, "statement": claim.text,
                  "quote": claim.quote or claim.text, "subject": claim.subject,
                  "scope": {k: v for k, v in (("projects", claim.projects), ("tools", claim.tools),
                                              ("task_kinds", claim.task_kinds)) if v},
                  "supersedes_hint": None, "decided_by": None, "confidence": claim.confidence or "high",
                  "line_start": line, "line_end": line},
        "source": {"id": first.get("source"), "root": root, "relpath": relpath, "file_kind": first.get("kind")},
        "platforms": [], "line_fix": None, "source_date": None,
        "route": "global" if claim.notebook == "global" else notebook,
        "level": LEVEL_OF[claim.label], "read_mode": claim.read_mode or "unreached",
    }


def _from_vault(target: Target) -> tuple[list[dict[str, Any]], set[frozenset[str]], match.Notebook]:
    nb = match.read_notebook(target.vault)
    found, _ = find([_unified(c, target.notebook) for c in nb.claims])
    return [c for c in found if c["verdict"] is None], nb.settled, nb


def _from_file(path: str | Path) -> list[dict[str, Any]]:
    items = []
    with open(path, encoding="utf-8-sig") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except ValueError as exc:
                raise ProtocolError(f"{path}, line {number}: not JSON ({exc})") from exc
            if isinstance(item, dict) and item.get("kind") == "candidate" and item.get("verdict") is None:
                items.append(item)
    return items


def _side(view: dict[str, Any]) -> dict[str, Any]:
    lines = view.get("lines") or [None, None]
    where = f"{view.get('path')}:{lines[0]}" if view.get("source") and view.get("path") and lines[0] else ""
    return {"id": view["id"], "category": view.get("category"), "status": view.get("status"),
            "authority": view.get("authority"), "date": view.get("date"), "text": view.get("statement"),
            "quote": view.get("quote"), "where": where, "scope": view.get("scope") or {}}


def suspects(target: Target, agent: str, session: str | None = None, limit: int = DEFAULT_LIMIT,
             candidates: str | Path | None = None) -> dict[str, Any]:
    """Hand the agent the next new suspect pairs of this session, at most `limit` in the session."""
    if limit < 1:
        raise ProtocolError("the limit per session is at least 1")
    if candidates:
        pool, settled, drafts, pending_claims = _from_file(candidates), set(), set(), set()
    elif target.loaded:
        pool, settled, nb = _from_vault(target)
        drafts = {c.name for c in nb.claims if c.status == "draft"}
        pending_paths = {item.get("path") for item in sweep.pending_files(target).values()}
        pending_claims = {c.name for c in nb.claims if any(m.get("path") in pending_paths for m in c.mentions)}
    else:
        pool, settled, drafts, pending_claims = [], set(), set(), set()
    done = judged(target)
    path = _session_file(target, agent, session)
    with target.lock():
        state = read_json(path, {})
        given: dict[str, dict[str, Any]] = state.get("pairs", {}) if isinstance(state, dict) else {}
        left = max(0, limit - len(given))
        fresh = [c for c in pool if c["pair_id"] not in done and c["pair_id"] not in given
                 and frozenset((c["a"]["id"], c["b"]["id"])) not in settled]

        def order(c: dict[str, Any]) -> tuple[Any, ...]:
            ids = {c["a"]["id"], c["b"]["id"]}
            return (not (ids & drafts), not (ids & pending_claims), -float(c.get("score") or 0), c["pair_id"])

        fresh.sort(key=order)
        handed = fresh[:left]
        for c in handed:
            given[c["pair_id"]] = {"a": c["a"]["id"], "b": c["b"]["id"]}
        write_json(path, {"agent": agent, "session": session or date.today().isoformat(), "limit": limit, "pairs": given})
    pairs = [{"id": c["pair_id"], "reasons": c.get("reasons", []), "a": _side(c["a"]), "b": _side(c["b"]),
              "answer": {"id": c["pair_id"], "verdict": "", "winner": None, "confidence": "", "why": ""}} for c in handed]
    message = (f"{len(pairs)} pair(s) to judge" if pairs else
               "the limit of this session is reached" if not left else "no new suspect pair")
    return {"notebook": target.notebook, "agent": agent, "session": session or date.today().isoformat(),
            "limit": limit, "handed_in_session": len(given), "waiting": max(0, len(fresh) - len(handed)),
            "pairs": pairs, "instructions": INSTRUCTIONS if pairs else "", "message": message}


def record(target: Target, agent: str, answers: list[dict[str, Any]], session: str | None = None) -> dict[str, Any]:
    """Keep the agent's verdicts as `pair` records (level cheap, judge = agent). Returns what was kept and refused."""
    if not isinstance(answers, list):
        raise ProtocolError("answers must be a list of objects: {id, verdict, winner, confidence, why}")
    path = _session_file(target, agent, session)
    accepted, refused = [], []
    with target.lock():
        given = read_json(path, {}).get("pairs", {})
        done = judged(target)
        lines = []
        for number, answer in enumerate(answers, 1):
            if not isinstance(answer, dict) or not isinstance(answer.get("id"), str):
                refused.append({"answer": number, "why": "not an object with the pair id"})
                continue
            pid = answer["id"]
            if pid not in given:
                refused.append({"answer": number, "id": pid, "why": "this pair was not handed to this agent in this session"})
                continue
            if any(r.get("judge") == agent for r in done.get(pid, [])) or pid in {r["id"] for r in accepted}:
                refused.append({"answer": number, "id": pid, "why": "this agent already judged this pair"})
                continue
            pair = {
                "kind": "pair", "id": pid, "a": given[pid]["a"], "b": given[pid]["b"],
                "verdict": answer.get("verdict"), "winner": answer.get("winner"),
                "confidence": answer.get("confidence"), "why": " ".join(str(answer.get("why") or "").split()),
                "judge": agent, "level": "cheap",
            }
            problems = validate(pair, "pair")
            if answer.get("verdict") in VERDICTS and answer.get("verdict") in ("different_scope", "unrelated") and pair["winner"]:
                problems.append("winner must be null for different_scope and unrelated")
            if problems:
                refused.append({"answer": number, "id": pid, "why": "; ".join(problems)})
                continue
            accepted.append(pair)
            lines.append(json.dumps(pair, ensure_ascii=False, sort_keys=True))
        if lines:
            log = _log(target)
            before = log.read_bytes() if log.is_file() else b""
            if before and not before.endswith(b"\n"):
                before += b"\n"
            write_atomic(log, before + ("\n".join(lines) + "\n").encode("utf-8"))
    return {"notebook": target.notebook, "agent": agent, "accepted": len(accepted), "refused": refused,
            "pairs": accepted, "log": str(_log(target)),
            "message": f"kept {len(accepted)} verdict(s)" + (f", refused {len(refused)}" if refused else "")}


def short_text(result: dict[str, Any]) -> str:
    if "accepted" in result:
        lines = [result["message"] + f" in {result['log']}"]
        lines += [f"  refused answer {r['answer']}: {r['why']}" for r in result["refused"]]
        return "\n".join(lines)
    lines = [f"{result['message']} (session {result['session']}: {result['handed_in_session']} of {result['limit']} handed out; "
             f"{result['waiting']} more waiting)"]
    for pair in result["pairs"]:
        lines.append(f"\npair {pair['id']} ({', '.join(pair['reasons'])})")
        for mark in ("a", "b"):
            side = pair[mark]
            lines.append(f"  {mark.upper()}: [{side['category']}, {side['status']}, {side['authority']}, {side['date'] or 'no date'}] "
                         f"{side['text']}" + (f" ({side['where']})" if side["where"] else ""))
        lines.append("  answer: " + json.dumps(pair["answer"], ensure_ascii=False))
    if result["pairs"]:
        lines.append("\n" + result["instructions"])
    return "\n".join(lines)
