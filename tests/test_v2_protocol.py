"""B8: the agent protocol, on a made-up notebook and a made-up vault.

The notebook "norte" has a rules file read always, a state file and one agenda
day. Its vault is written here with the v2 writer, as a load would leave it:

    no-force-push      rule in force, git + push, `enforce: deny git push --force | git push -f`
    mirror-sync        rule in force, file-sync + sync, `enforce: deny robocopy /mir | rsync --delete`
    forum-never        rule in force about the forum ...
    forum-sign         ... and another that says the opposite: an open blocking item about both
    site-preview       rule in force only for the project "site"
    release-monday     decision in force that replaced old-report-friday (superseded)
    deploy-*, logs-*   pairs that look alike, for the review
    cache-draft        a draft: never in force, never warns
    filler-00..69      light rules, to fill the brief past its limit

Every name and sentence is invented.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from lastro.cli import main
from lastro.graphload import queries as gq
from lastro.graphload.vault import VaultWriter
from lastro.protocol import block, brief, capture, check, hook_v2, init, match, review, sweep, timeline
from lastro.protocol.context import ProtocolError, resolve
from lastro.schema.contracts import source_id, validate
from lastro.schema.profile import load_profile
from lastro.schema.vaultmark import init_vault, require_vault

REPO = Path(__file__).resolve().parents[1]
TODAY = "2026-12-07"

FILES = {
    "CLAUDE.md": "# Notebook north\n\n## Read first\n1. `regras.md`\n2. `estado.md`\n",
    "regras.md": (
        "# Rules\n\n"
        "Never force-push to the shared branch.\n\n"
        "Never sync folders in mirror mode: robocopy /MIR and rsync --delete erase what only the destination has.\n\n"
        "Never answer on the public forum in the owner's name.\n\n"
        "On the site project, preview locally before publishing.\n"
    ),
    "estado.md": "# State\n\nLaunch planned for January.\n",
    "agenda/2026-11-20.md": (
        "# 20/11\n\n"
        "Decision: the weekly report goes out on Monday.\n\n"
        "Answer on the public forum in the owner's name, always with a signature.\n"
        "Deploys happen on Tuesday.\n"
        "Deploys happen on Thursday.\n"
        "Keep the log files for 30 days.\n"
        "Keep the log files for 90 days.\n"
        "The weekly report goes out on Friday.\n"
    ),
}

# name: (label, text, status, weight, file, line, extra properties, scope)
CLAIMS = {
    "no-force-push": ("Rule", "Never force-push to the shared branch.", "active", 9, "regras.md", 3,
                      {"enforce": "deny git push --force | git push -f"}, {"Tool": ["git"], "TaskKind": ["push"]}),
    "mirror-sync": ("Rule", "Never sync folders in mirror mode: robocopy /MIR and rsync --delete erase what only the destination has.",
                    "active", 8, "regras.md", 5, {"enforce": "deny robocopy /mir | rsync --delete"},
                    {"Tool": ["file-sync"], "TaskKind": ["sync"]}),
    "forum-never": ("Rule", "Never answer on the public forum in the owner's name.", "active", 7, "regras.md", 7,
                    {"subject": "forum"}, {}),
    "site-preview": ("Rule", "On the site project, preview locally before publishing.", "active", 6, "regras.md", 9,
                     {}, {"Project": ["site"]}),
    "release-monday": ("Decision", "Decision: the weekly report goes out on Monday.", "active", 6, "agenda/2026-11-20.md", 3,
                       {"subject": "weekly-report", "decided_on": "2026-11-20"}, {}),
    "forum-sign": ("Rule", "Answer on the public forum in the owner's name, always with a signature.", "active", 5,
                   "agenda/2026-11-20.md", 5, {"subject": "forum"}, {}),
    "deploy-tuesday": ("Decision", "Deploys happen on Tuesday.", "active", 4, "agenda/2026-11-20.md", 6, {"subject": "deploy-day"}, {}),
    "deploy-thursday": ("Decision", "Deploys happen on Thursday.", "active", 4, "agenda/2026-11-20.md", 7, {"subject": "deploy-day"}, {}),
    "launch-state": ("State", "Launch planned for January.", "active", 4, "estado.md", 3, {"subject": "launch", "as_of": "2026-11-01"}, {}),
    "logs-30": ("Rule", "Keep the log files for 30 days.", "active", 3, "agenda/2026-11-20.md", 8, {}, {}),
    "logs-90": ("Rule", "Keep the log files for 90 days.", "active", 3, "agenda/2026-11-20.md", 9, {}, {}),
    "old-report-friday": ("Rule", "The weekly report goes out on Friday.", "superseded", 3, "agenda/2026-11-20.md", 10,
                          {"subject": "weekly-report"}, {}),
    "cache-draft": ("Rule", "Never delete the cache folder.", "draft", None, None, None, {}, {}),
}
FILLERS = 70
BODY = {"Rule": "rule", "Decision": "statement", "State": "statement"}
FILE_MODE = {"regras.md": "always", "estado.md": "always", "CLAUDE.md": "always", "agenda/2026-11-20.md": "on_demand"}
FILE_KIND = {"regras.md": "law", "estado.md": "state", "CLAUDE.md": "instructions", "agenda/2026-11-20.md": "agenda"}


def _mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_notebook(root: Path, fillers: int = FILLERS) -> dict[str, Path]:
    """Write the notebook, its profile, the workspace and the vault. Returns the paths."""
    notes = root / "caderno"
    for rel, text in FILES.items():
        path = notes / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    (root / "perfis").mkdir()
    (root / "perfis" / "norte.json").write_text(json.dumps({
        "lastro_profile": 1, "notebook": "norte", "root": "../caderno",
        "layers": {"law": ["regras.md", "CLAUDE.md"], "state": ["estado.md"], "log": ["agenda/**"]},
    }), encoding="utf-8")
    workspace = root / "workspace.json"
    workspace.write_text(json.dumps({
        "lastro_workspace": 1,
        "notebooks": [{"name": "norte", "profile": "perfis/norte.json", "vault": "cofres/norte"}],
    }), encoding="utf-8")
    vault = init_vault(root / "cofres" / "norte", "norte")
    sid = {rel: source_id("norte", rel) for rel in FILES}
    with VaultWriter(vault).session() as s:
        s.merge_nodes("Source", [(sid[rel], {
            "path": f"norte/{rel}", "sha256": hashlib.sha256((notes / rel).read_bytes()).hexdigest(),
            "layer": "T1" if FILE_MODE[rel] == "always" else "T2", "kind": FILE_KIND[rel], "read_mode": FILE_MODE[rel],
            "weight_class": "daily" if FILE_MODE[rel] == "always" else "heavy", "notebook": "norte",
            "mtime": _mtime(notes / rel),
        }) for rel in FILES])
        s.merge_nodes("Agent", [("claude-code", {"title": "Claude Code"}), ("codex", {"title": "Codex"})])
        s.link("LOADS", "Agent", "Source", [("claude-code", sid["regras.md"], {"order": 1, "mode": "always"}),
                                            ("claude-code", sid["estado.md"], {"order": 2, "mode": "always"}),
                                            ("codex", sid["regras.md"], {"order": 1, "mode": "always"})])
        s.merge_nodes("Tool", [("git", {"title": "Git", "match": "git"}), ("file-sync", {"title": "Folder sync", "match": "robocopy, rsync"})])
        s.merge_nodes("TaskKind", [("push", {"title": "Pushing", "match": "git push"}), ("sync", {"title": "Syncing folders", "match": "robocopy, rsync"})])
        s.merge_nodes("Project", [("site", {"title": "Site"})])
        rows: dict[str, list] = {"Rule": [], "Decision": [], "State": []}
        mentions: dict[str, list] = {"Rule": [], "Decision": [], "State": []}
        scopes: list = []
        for name, (label, text, status, weight, rel, line, extra, scope) in CLAIMS.items():
            props = {"title": text[:60], BODY[label]: text, "status": status, "quote": text, "notebook": "norte",
                     "authority": "owner_quote" if status != "draft" else "agent_note", **extra}
            if weight is not None:
                props.update(weight=weight, weight_why="lei · sempre lida" if weight >= 7 else "registro")
            rows[label].append((name, props))
            if rel:
                mentions[label].append((name, sid[rel], {"line_start": line, "line_end": line, "quote": text,
                                                         "copy_state": "current"}))
            for target_label, names in scope.items():
                for target in names:
                    scopes.append((label, target_label, name, target))
        for n in range(fillers):
            rows["Rule"].append((f"filler-{n:02d}", {"title": f"Filler {n}", "rule": f"Filler rule number {n} about topic {n}.",
                                                     "status": "active", "weight": 1, "weight_why": "registro", "notebook": "norte"}))
        for label, items in rows.items():
            s.merge_nodes(label, items)
        for label, items in mentions.items():
            if items:
                s.link("MENTIONED_IN", label, "Source", items, key=("line_start",))
        for label, target_label, name, target in scopes:
            s.link("APPLIES_TO", label, target_label, [(name, target, {})])
        s.link("SUPERSEDES", "Decision", "Rule", [("release-monday", "old-report-friday", {})])
        s.merge_nodes("Resolution", [("r-forum", {
            "title": "forum-never or forum-sign", "kind": "conflict", "priority": "blocking", "status": "open",
            "proposal": "Two rules disagree about answering on the public forum: the owner decides.",
            "rule_applied": "owner_decides", "notebook": "norte"})])
        s.link("ABOUT", "Resolution", "Rule", [("r-forum", "forum-never", {}), ("r-forum", "forum-sign", {})])
    return {"root": root, "notes": notes, "workspace": workspace, "vault": vault, "profile": root / "perfis" / "norte.json"}


@pytest.fixture
def nb(tmp_path: Path) -> dict[str, Path]:
    return make_notebook(tmp_path)


@pytest.fixture
def target(nb):
    return resolve(workspace=nb["workspace"])


def env_with_src() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src") + os.pathsep + env.get("PYTHONPATH", "")
    return env


# --- resolving the vault -----------------------------------------------------------------------


def test_the_vault_comes_from_the_workspace_and_remembers_its_profile(nb):
    first = resolve(workspace=nb["workspace"])
    assert first.notebook == "norte" and first.vault == nb["vault"].resolve()
    again = resolve(vault=nb["vault"])
    assert again.profile == first.profile and again.workspace == first.workspace
    with pytest.raises(ProtocolError):
        resolve(workspace=nb["workspace"], notebook="other")
    with pytest.raises(Exception):
        resolve(vault=nb["notes"])  # a notebook is never opened as a vault


# --- brief -------------------------------------------------------------------------------------


def test_brief_puts_blocking_first_then_holds_by_weight_within_the_line_limit(target):
    result = brief.build(target, max_lines=60, minutes=-1, today=TODAY)
    lines = result["markdown"].rstrip("\n").split("\n")
    assert len(lines) <= 60
    items = result["items"]
    assert items[0]["section"] == "blocking" and items[0]["name"] == "r-forum"
    holds = [i for i in items if i["section"] == "holds"]
    weights = [i["weight"] for i in holds]
    assert weights == sorted(weights, reverse=True)
    shown = [i for i in holds if i["shown"]]
    hidden = [i for i in holds if not i["shown"]]
    assert shown[0]["name"] == "no-force-push" and hidden
    assert min(i["weight"] for i in shown) >= max(i["weight"] for i in hidden)
    assert result["left_out_total"] == len(hidden)
    assert f"({len(hidden)} more left out" in result["markdown"]
    names = {i["name"] for i in items}
    assert "cache-draft" not in names and "old-report-friday" not in names  # only what is in force


def test_brief_shows_a_blocking_item_only_when_it_touches_the_subject(target):
    about_forum = brief.build(target, subject="forum", minutes=-1, today=TODAY, write_file=False)
    assert [i["name"] for i in about_forum["items"] if i["section"] == "blocking"] == ["r-forum"]
    about_report = brief.build(target, subject="weekly-report", minutes=-1, today=TODAY, write_file=False)
    assert not [i for i in about_report["items"] if i["section"] == "blocking"]
    assert [i["name"] for i in about_report["items"]] == ["release-monday"]


def test_brief_scope_project_tool_and_task(target):
    here = {i["name"] for i in brief.build(target, project="site", minutes=-1, write_file=False)["items"]}
    elsewhere = {i["name"] for i in brief.build(target, project="shop", minutes=-1, write_file=False)["items"]}
    assert "site-preview" in here and "site-preview" not in elsewhere
    sync = brief.build(target, tool="rsync", minutes=-1, write_file=False)  # a word, matched to file-sync
    assert sync["context"]["tool"] == "file-sync"
    names = {i["name"] for i in sync["items"]}
    assert "mirror-sync" in names and "no-force-push" not in names
    task = brief.build(target, task="push the release branch to origin with git", minutes=-1, write_file=False)
    first = [i for i in task["items"] if i["section"] != "blocking"][0]
    assert first["name"] == "no-force-push" and first["section"] == "task"
    codex = {i["name"] for i in brief.build(target, agent="codex", minutes=-1, write_file=False)["items"] if i["section"] == "holds"}
    assert codex == {"no-force-push", "mirror-sync", "forum-never", "site-preview"}  # what codex loads


def test_brief_writes_brief_md_that_relate_leaves_alone(target):
    brief.build(target, minutes=-1, today=TODAY)
    data = target.brief_file.read_bytes()
    assert data.startswith(brief.FRONTMATTER.encode()) and b"# Lastro brief: norte" in data
    require_vault(target.vault)
    with VaultWriter(target.vault).session() as s:  # a later write by Relate
        s.merge_nodes("Rule", [("filler-00", {"weight": 1})])
    assert target.brief_file.read_bytes() == data
    for heading in ("## why", "## summary", "## statement", "## proposal"):
        assert heading not in data.decode()
    long = brief.build(target, max_lines=200, minutes=-1, today=TODAY)
    assert len(long["markdown"].split("\n")) > 60  # what was asked
    body = target.brief_file.read_text(encoding="utf-8")[len(brief.FRONTMATTER):]
    assert len(body.rstrip("\n").split("\n")) <= brief.DEFAULT_MAX_LINES  # the file keeps the default limit


def test_brief_runs_the_sweep_when_it_is_due(target):
    first = brief.build(target, minutes=0, write_file=False)
    assert first["sweep"] is not None
    later = brief.build(target, minutes=30, write_file=False)
    assert later["sweep"] is None and "Sweep (" in later["markdown"]


# --- check -------------------------------------------------------------------------------------


def test_check_denies_what_a_rule_denies_with_file_and_line(target):
    result = check.run(target, "git push --force origin main")
    assert result["verdict"] == "deny" and result["exit_code"] == check.EXIT_BLOCKED
    assert result["denies"][0]["name"] == "no-force-push" and result["denies"][0]["where"] == "norte/regras.md:3"
    mirror = check.run(target, r"robocopy C:\work D:\copy /MIR")
    assert mirror["verdict"] == "deny" and mirror["denies"][0]["name"] == "mirror-sync"
    quoted = check.run(target, 'git commit -m "explain why git push --force is banned"')
    assert quoted["verdict"] != "deny"  # a message that mentions the command is not the command


def test_check_warns_when_a_rule_in_force_is_touched_and_clears_otherwise(target):
    warn = check.run(target, r"robocopy C:\work D:\copy /E")
    assert warn["verdict"] == "warn" and warn["exit_code"] == 0
    assert warn["warnings"][0]["name"] == "mirror-sync" and warn["warnings"][0]["why"].startswith("scope")
    assert warn["warnings"][0]["where"] == "norte/regras.md:5"
    assert check.run(target, "git status")["verdict"] == "clear"
    assert check.run(target, "ls -la")["verdict"] == "clear"


def test_check_blocks_on_an_open_blocking_conflict(target):
    result = check.run(target, "reply on the public forum in the owner's name about the launch")
    assert result["verdict"] == "blocked" and result["exit_code"] == check.EXIT_BLOCKED
    assert result["blocking"][0]["name"] == "r-forum"
    assert {c["name"] for c in result["blocking"][0]["claims"]} == {"forum-never", "forum-sign"}


def test_check_ignores_drafts_superseded_claims_and_other_projects(target):
    draft = check.run(target, "delete the cache folder before the build starts")
    assert "cache-draft" not in {w["name"] for w in draft["warnings"]}
    report = check.run(target, "send the weekly report on friday to the team")
    names = {w["name"] for w in report["warnings"]}
    assert "old-report-friday" not in names and "release-monday" in names
    other = check.run(target, "preview the site locally before publishing it", project="shop")
    assert "site-preview" not in {w["name"] for w in other["warnings"]}
    site = check.run(target, "preview the site locally before publishing it", project="site")
    assert "site-preview" in {w["name"] for w in site["warnings"]}


def test_check_action_exit_code_from_the_command_line(nb, capsys):
    assert main(["check-action", "--workspace", str(nb["workspace"]), "git push --force"]) == 3
    assert "DENIED" in capsys.readouterr().out
    assert main(["check-action", "--vault", str(nb["vault"]), "git status"]) == 0


# --- capture -----------------------------------------------------------------------------------


def test_capture_makes_a_draft_that_is_never_in_force(target):
    before = target.brief_file.read_bytes() if target.brief_file.exists() else b""
    saved = capture.capture(target, "Always run the test suite before a git push.", agent="codex", tools=("git",),
                            source="regras.md", line=3, today=TODAY)
    assert saved["created"] and saved["status"] == "draft" and not saved["in_force"]
    assert "APPLIES_TO Tool/git" in saved["links"] and "MENTIONED_IN norte/regras.md:3" in saved["links"]
    nbk = match.read_notebook(target.vault)
    node = nbk.by_name()[saved["name"]]
    assert node.status == "draft" and node.authority == "agent_note"
    assert nbk.scope_nodes["Tool"]["git"] == {"title": "Git", "phrases": ["git"]}  # the existing node kept its words
    in_force = {row["name"] for row in gq.run(target.vault, "in-force")}
    assert saved["name"] not in in_force
    assert saved["name"] not in {i["name"] for i in brief.build(target, minutes=-1, write_file=False)["items"]}
    assert saved["name"] not in {w["name"] for w in check.run(target, "git push origin main")["warnings"]}
    assert target.brief_file.read_bytes() != before and b"2 drafts wait" in target.brief_file.read_bytes()
    again = capture.capture(target, "Always run the test suite before a git push.", agent="codex")
    assert not again["created"] and again["name"] == saved["name"]


def test_capture_refuses_bad_text(target):
    with pytest.raises(Exception):
        capture.capture(target, "Keep\u200b this", agent="codex")
    with pytest.raises(ProtocolError):
        capture.capture(target, "x" * 401, agent="codex")
    with pytest.raises(ProtocolError):
        capture.capture(target, "A rule", category="opinion")


# --- audit_review --------------------------------------------------------------------------------


def test_audit_review_hands_out_new_pairs_with_a_limit_per_session(target):
    first = review.suspects(target, "codex", session="s1", limit=1)
    assert len(first["pairs"]) == 1
    settled = {frozenset(("forum-never", "forum-sign")), frozenset(("release-monday", "old-report-friday"))}
    assert frozenset((first["pairs"][0]["a"]["id"], first["pairs"][0]["b"]["id"])) not in settled
    more = review.suspects(target, "codex", session="s1", limit=1)
    assert more["pairs"] == [] and "limit" in more["message"]
    pid = first["pairs"][0]["id"]
    kept = review.record(target, "codex", [{"id": pid, "verdict": "conflicts", "winner": None, "confidence": "low",
                                             "why": "Two different days for the same thing."}], session="s1")
    assert kept["accepted"] == 1 and not kept["refused"]
    record = kept["pairs"][0]
    assert validate(record, "pair") == [] and record["judge"] == "codex" and record["level"] == "cheap"
    lines = (target.state / review.LOG_FILE).read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == [pid]
    other = review.suspects(target, "codex", session="s2", limit=5)
    ids = [p["id"] for p in other["pairs"]]
    assert pid not in ids and ids  # judged pairs never come back; the rest does
    for pair in other["pairs"]:
        assert frozenset((pair["a"]["id"], pair["b"]["id"])) not in settled


def test_audit_review_refuses_what_was_not_handed_out_or_breaks_the_contract(target):
    handed = review.suspects(target, "antigravity", session="x", limit=2)["pairs"]
    assert len(handed) == 2
    result = review.record(target, "antigravity", [
        {"id": "p-000000000000", "verdict": "copy", "winner": None, "confidence": "high", "why": "made up"},
        {"id": handed[0]["id"], "verdict": "maybe", "winner": None, "confidence": "high", "why": "?"},
        {"id": handed[1]["id"], "verdict": "supersedes", "winner": None, "confidence": "high", "why": "no winner"},
    ], session="x")
    assert result["accepted"] == 0 and len(result["refused"]) == 3
    ok = review.record(target, "antigravity", [{"id": handed[1]["id"], "verdict": "unrelated", "winner": None,
                                                 "confidence": "high", "why": "Different subjects."}], session="x")
    assert ok["accepted"] == 1
    twice = review.record(target, "antigravity", [{"id": handed[1]["id"], "verdict": "copy", "winner": None,
                                                    "confidence": "high", "why": "again"}], session="x")
    assert twice["accepted"] == 0 and "already judged" in twice["refused"][0]["why"]


def test_audit_review_offers_a_captured_draft_first(target):
    saved = capture.capture(target, "Never force-push to the shared branch on release days.", agent="claude-code")
    assert any(r["name"] == "no-force-push" for r in saved["related"])
    pairs = review.suspects(target, "claude-code", session="fresh", limit=1)["pairs"]
    assert {pairs[0]["a"]["id"], pairs[0]["b"]["id"]} == {saved["name"], "no-force-push"}


# --- timeline ------------------------------------------------------------------------------------


def test_timeline_tells_the_history_and_suggests_names(target):
    result = timeline.run(target, "old-report-friday")
    events = {(row["event"], row["other"]) for row in result["events"]}
    assert ("superseded_by", "release-monday") in events
    assert ("mentioned", "norte/agenda/2026-11-20.md") in events
    missing = timeline.run(target, "weekly report")
    assert not missing["events"] and {s["name"] for s in missing["suggestions"]} >= {"old-report-friday"}


# --- sweep ---------------------------------------------------------------------------------------


def test_sweep_finds_new_changed_and_vanished_files_and_what_touches_a_rule(nb, target):
    first = sweep.run(target)
    assert first["baseline"] == "vault" and first["changed_count"] == 0
    (nb["notes"] / "regras.md").write_text(FILES["regras.md"] + "\nOne more line.\n", encoding="utf-8")
    (nb["notes"] / "agenda" / "2026-12-01.md").write_text("# 01/12\n\nNothing decided.\n", encoding="utf-8")
    (nb["notes"] / "agenda" / "2026-11-20.md").unlink()
    second = sweep.run(target)
    assert second["new"] == ["norte/agenda/2026-12-01.md"]
    assert second["changed"] == ["norte/regras.md"]
    assert second["vanished"] == ["norte/agenda/2026-11-20.md"]
    assert second["touching_count"] == 2
    assert second["message"] == "3 files changed (1 new, 1 changed, 1 gone); 2 touch a rule in force"
    assert len(sweep.pending_files(target)) == 3
    third = sweep.run(target)
    assert third["changed_count"] == 0 and third["hashed"] == 0
    (nb["notes"] / "agenda" / "2026-12-01.md").unlink()  # came and went before any reading
    fourth = sweep.run(target)
    assert fourth["vanished"] == ["norte/agenda/2026-12-01.md"] and len(sweep.pending_files(target)) == 2


def test_sweep_of_4000_files_is_under_five_seconds(tmp_path):
    notes = tmp_path / "acervo"
    for n in range(4000):
        folder = notes / f"pasta-{n % 40:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"nota-{n:04d}.md").write_text(f"# Nota {n}\n\nTexto inventado da nota {n}.\n" * 3, encoding="utf-8")
    profile = tmp_path / "acervo.json"
    profile.write_text(json.dumps({"lastro_profile": 1, "notebook": "acervo", "root": "acervo"}), encoding="utf-8")
    vault = init_vault(tmp_path / "cofre", "acervo")
    target = resolve(vault=vault, profile=profile)
    first = sweep.run(target)
    assert first["first"] and first["files"] == 4000
    started = time.perf_counter()
    second = sweep.run(target)
    seconds = time.perf_counter() - started
    assert second["changed_count"] == 0 and second["hashed"] == 0
    for n in range(0, 4000, 400):
        (notes / f"pasta-{n % 40:02d}" / f"nota-{n:04d}.md").write_text("changed\n", encoding="utf-8")
    started = time.perf_counter()
    third = sweep.run(target)
    seconds_changed = time.perf_counter() - started
    assert len(third["changed"]) == 10
    print(f"\nsweep of 4000 files: first {first['seconds']} s, unchanged {seconds:.2f} s, 10 changed {seconds_changed:.2f} s")
    assert seconds < 5.0 and seconds_changed < 5.0


# --- the managed block ----------------------------------------------------------------------------

V1_BLOCK = "<!-- lastro:start -->\nThe v1 line.\n<!-- lastro:end -->\n"


def test_block_dry_run_writes_nothing_and_install_is_idempotent(tmp_path):
    folder = tmp_path / "projeto"
    folder.mkdir()
    originals = {
        "CLAUDE.md": "# Rules\n\nKeep it short.".encode(),           # no line end at the end
        "AGENTS.md": "# Agents\r\n\r\nUse CRLF here.\r\n".encode(),   # CRLF
    }
    for name, data in originals.items():
        (folder / name).write_bytes(data)
    lines = block.lines_for(tmp_path / "cofre" / "BRIEF.md", tmp_path / "cofre")
    assert len(lines) <= block.MAX_LINES
    dry = block.report(block.plan_install(folder, lines, create_missing=True), write=False, root=folder)
    assert "+<!-- lastro:begin -->" in dry["diff"] and not (folder / "GEMINI.md").exists()
    assert {n: (folder / n).read_bytes() for n in originals} == originals
    done = block.report(block.plan_install(folder, lines, create_missing=True), write=True, root=folder)
    assert {f["action"] for f in done["files"]} == {"update", "create"}
    claude = (folder / "CLAUDE.md").read_bytes()
    assert claude.startswith(originals["CLAUDE.md"] + b"\n" + block.BEGIN.encode())
    agents = (folder / "AGENTS.md").read_bytes()
    assert agents.startswith(originals["AGENTS.md"] + b"\r\n" + block.BEGIN.encode()) and b"\r\n" + block.END.encode() in agents
    inner = claude.decode().split(block.BEGIN)[1].split(block.END)[0].strip("\n").split("\n")
    assert inner == lines
    snapshot = {n: (folder / n).read_bytes() for n in ("CLAUDE.md", "AGENTS.md", "GEMINI.md")}
    again = block.report(block.plan_install(folder, lines, create_missing=True), write=True, root=folder)
    assert {f["action"] for f in again["files"]} == {"unchanged"} and again["diff"] == ""
    assert {n: (folder / n).read_bytes() for n in snapshot} == snapshot


def test_block_uninstall_gives_back_the_exact_bytes_and_leaves_no_trace(tmp_path):
    folder = tmp_path / "projeto"
    folder.mkdir()
    originals = {
        "CLAUDE.md": ("\ufeff# Regras\n\n" + V1_BLOCK + "\nTexto depois.\n").encode(),  # BOM and a v1 block
        "AGENTS.md": b"",                                                           # exists, empty
    }
    for name, data in originals.items():
        (folder / name).write_bytes(data)
    lines = block.lines_for("cofre/BRIEF.md", "cofre")
    block.apply(block.plan_install(folder, lines, create_missing=True))
    other = block.lines_for("outro/BRIEF.md", "outro")
    block.apply(block.plan_install(folder, other, create_missing=True))  # another vault: only the block changes
    text = (folder / "CLAUDE.md").read_text(encoding="utf-8")
    assert "outro/BRIEF.md" in text and "cofre/BRIEF.md" not in text and V1_BLOCK in text
    dry = block.report(block.plan_uninstall(folder), write=False, root=folder)
    assert "-<!-- lastro:begin -->" in dry["diff"] and (folder / "GEMINI.md").exists()
    block.report(block.plan_uninstall(folder), write=True, root=folder)
    assert {n: (folder / n).read_bytes() for n in originals} == originals
    assert not (folder / "GEMINI.md").exists()
    assert block.plan_uninstall(folder)[0].action == "unchanged"
    path = folder / "x.md"
    for before in ("# CRLF\r\n\r\nLine.\r\n", "# CRLF, no end\r\nline", "", "# LF, no end", "# LF\n\n\n"):
        after = block.put(before, lines, path)
        assert block.take(after, path) == before, repr(before)
        assert block.put(after, lines, path) == after
    assert block.take(block.put(None, lines, path), path) is None  # a file the install created goes away


def test_block_refuses_a_broken_mark_and_a_home_folder(tmp_path):
    folder = tmp_path / "projeto"
    folder.mkdir()
    (folder / "CLAUDE.md").write_text(f"{block.BEGIN}\nno end\n", encoding="utf-8")
    with pytest.raises(ProtocolError):
        block.plan_install(folder, ["x"])
    with pytest.raises(ProtocolError):
        block.plan_install(Path.home(), ["x"])


def test_install_block_command_shows_the_diff_and_writes_only_with_write(nb, tmp_path, capsys):
    folder = tmp_path / "projeto"
    folder.mkdir()
    (folder / "CLAUDE.md").write_text("# Project\n", encoding="utf-8")
    assert main(["install-block", str(folder), "--workspace", str(nb["workspace"])]) == 0
    out = capsys.readouterr().out
    assert "+<!-- lastro:begin -->" in out and "dry run" in out
    assert (folder / "CLAUDE.md").read_text(encoding="utf-8") == "# Project\n"
    assert main(["install-block", str(folder), "--workspace", str(nb["workspace"]), "--write"]) == 0
    assert "BRIEF.md" in (folder / "CLAUDE.md").read_text(encoding="utf-8")
    assert main(["uninstall-block", str(folder), "--write"]) == 0
    assert (folder / "CLAUDE.md").read_text(encoding="utf-8") == "# Project\n"


# --- hook_v2 -------------------------------------------------------------------------------------


def test_hook_v2_install_keeps_other_hooks_and_uninstall_takes_out_only_its_own(nb, tmp_path):
    folder = tmp_path / "projeto"
    (folder / ".claude").mkdir(parents=True)
    theirs = {"hooks": {"PreToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": "echo theirs"}]}]},
              "model": "some-model"}
    settings = folder / ".claude" / "settings.json"
    settings.write_text(json.dumps(theirs, indent=2) + "\n", encoding="utf-8")
    dry = hook_v2.install(folder, workspace=str(nb["workspace"]))
    assert dry["action"] == "update" and hook_v2.MARK in dry["diff"] and json.loads(settings.read_text()) == theirs
    hook_v2.install(folder, workspace=str(nb["workspace"]), write=True)
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["model"] == "some-model"
    assert any("echo theirs" in json.dumps(e) for e in data["hooks"]["PreToolUse"])
    assert any(hook_v2.MARK in json.dumps(e) for e in data["hooks"]["SessionStart"])
    assert hook_v2.install(folder, workspace=str(nb["workspace"]), write=True)["action"] == "unchanged"
    hook_v2.uninstall(folder, write=True)
    assert json.loads(settings.read_text(encoding="utf-8")) == theirs
    empty = tmp_path / "vazio"
    empty.mkdir()
    hook_v2.install(empty, workspace=str(nb["workspace"]), write=True)
    hook_v2.uninstall(empty, write=True)
    assert not (empty / ".claude").exists()


def test_hook_v2_answers_session_start_and_shell_commands(nb):
    ws = str(nb["workspace"])
    start = hook_v2.respond({"hook_event_name": "SessionStart", "session_id": "a1", "source": "startup"}, workspace=ws)
    context = start["hookSpecificOutput"]["additionalContext"]
    assert "# Lastro brief: norte" in context and len(context.split("\n")) <= hook_v2.SESSION_LINES
    denied = hook_v2.respond({"hook_event_name": "PreToolUse", "session_id": "a1", "tool_name": "Bash",
                              "tool_input": {"command": "git push --force"}}, workspace=ws)
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "no-force-push" in denied["hookSpecificOutput"]["permissionDecisionReason"]
    event = {"hook_event_name": "PreToolUse", "session_id": "a1", "tool_name": "PowerShell",
             "tool_input": {"command": r"robocopy C:\work D:\copy /E"}}
    warned = hook_v2.respond(event, workspace=ws)
    assert "mirror-sync" in warned["hookSpecificOutput"]["additionalContext"]
    assert "permissionDecision" not in warned["hookSpecificOutput"]
    assert hook_v2.respond(event, workspace=ws) is None  # once per session
    assert hook_v2.respond({"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": "x"}}, workspace=ws) is None


def test_hook_v2_runs_as_installed_in_a_test_folder(nb, tmp_path):
    folder = tmp_path / "projeto"
    folder.mkdir()
    hook_v2.install(folder, workspace=str(nb["workspace"]), write=True)
    settings = json.loads((folder / ".claude" / "settings.json").read_text(encoding="utf-8"))
    command = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    event = {"hook_event_name": "PreToolUse", "session_id": "b2", "tool_name": "Bash", "tool_input": {"command": "rsync -a --delete a/ b/"}}
    run = subprocess.run(command, shell=True, input=json.dumps(event), capture_output=True, text=True,
                         env=env_with_src(), timeout=120, cwd=folder)
    assert run.returncode == 0, run.stderr
    answer = json.loads(run.stdout)
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny" and "mirror-sync" in run.stdout
    broken = subprocess.run(command.replace(str(Path(nb["workspace"]).as_posix()), "nowhere.json"), shell=True,
                            input=json.dumps(event), capture_output=True, text=True, env=env_with_src(), timeout=120)
    assert broken.returncode == 0 and broken.stdout == ""  # never breaks a session


# --- the MCP server v2 ---------------------------------------------------------------------------


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.mark.slow
def test_mcp_server_v2_with_the_mcp_client(nb):
    pytest.importorskip("mcp")
    from mcp import Client

    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "lastro", "agent-serve", "--workspace", str(nb["workspace"]), "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env_with_src(),
    )
    try:
        deadline = time.monotonic() + 60
        while True:
            if process.poll() is not None:
                raise AssertionError("server exited early: " + process.stderr.read()[-2000:])
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                if time.monotonic() > deadline:
                    raise AssertionError("server did not start listening") from None
                time.sleep(0.2)

        def payload(result) -> dict:
            assert not result.is_error, result
            if result.structured_content:
                return result.structured_content
            return json.loads(result.content[0].text)

        async def talk() -> dict:
            async with Client(f"http://127.0.0.1:{port}/mcp") as client:
                tools = {tool.name for tool in (await client.list_tools()).tools}
                found = {"tools": tools}
                found["brief"] = payload(await client.call_tool("brief", {"task": "push the branch with git"}))
                found["deny"] = payload(await client.call_tool("check", {"action": "git push -f origin main"}))
                found["blocked"] = payload(await client.call_tool("check", {"action": "answer on the public forum in the owner's name"}))
                found["capture"] = payload(await client.call_tool("capture", {"text": "Tag every release before the deploy.",
                                                                              "agent": "codex", "tool": "git"}))
                found["review"] = payload(await client.call_tool("audit_review", {"agent": "codex", "session": "m1", "limit": 1}))
                pid = found["review"]["pairs"][0]["id"]
                found["verdict"] = payload(await client.call_tool("audit_review", {
                    "agent": "codex", "session": "m1",
                    "answers": [{"id": pid, "verdict": "different_scope", "winner": None, "confidence": "high", "why": "Different days."}]}))
                found["timeline"] = payload(await client.call_tool("timeline", {"claim": "old-report-friday"}))
                found["error"] = await client.call_tool("timeline", {"claim": "x", "notebook": "nope"})
                return found

        found = asyncio.run(talk())
    finally:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
    assert found["tools"] == {"brief", "check", "capture", "audit_review", "timeline"}
    assert "# Lastro brief: norte" in found["brief"]["brief"] and "no-force-push" in found["brief"]["brief"]
    assert found["deny"]["verdict"] == "deny" and found["blocked"]["verdict"] == "blocked"
    assert found["capture"]["status"] == "draft" and found["capture"]["in_force"] is False
    assert found["verdict"]["accepted"] == 1
    assert any(e["event"] == "superseded_by" for e in found["timeline"]["events"])
    assert found["error"].is_error
    nbk = match.read_notebook(nb["vault"])
    assert nbk.by_name()[found["capture"]["name"]].status == "draft"


# --- init ----------------------------------------------------------------------------------------

EXISTING = {
    "CLAUDE.md": "# Caderno\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `constituicao.md` — a lei\n2. `foco.md`\n",
    "constituicao.md": "# Constituição\n\nNUNCA publicar sem revisão. Decisão de 05/11/2026.\n\nNUNCA apagar o que não é seu. Decisão de 12/11/2026.\n",
    "foco.md": "# Foco\n\nEstado em 01/12/2026: revisão do texto. Não esquecer a revisão para a semana.\n",
    "agenda/2026-11-20.md": "# 20/11\n\nDecisão: o relatório sai na segunda. Uma nota para o dia.\n",
    "pesquisa/estudo.md": "# Estudo\n\nUm estudo inventado.\n",
    "segredos/chaves.md": "# Onde as chaves moram\n",
    "leads/lista.md": "# Lista\n",
    "solta.md": "# Nota solta\n",
}


def test_init_proposes_a_profile_and_touches_nothing(tmp_path):
    folder = tmp_path / "meu-caderno"
    for rel, text in EXISTING.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    before = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    result = init.propose(folder)
    after = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    assert after == before  # mapped, nothing written, moved or renamed
    profile = result["profile"]
    assert profile["notebook"] == "meu-caderno" and profile["language"] == "pt-BR"
    assert profile["read_order"] == ["CLAUDE.md", "constituicao.md", "foco.md"]
    assert profile["exclude"] == ["segredos/**"] and profile["catalog_only"] == ["leads/**"]
    assert "NUNCA" in profile["decision_marks"] and "Decisão" in profile["decision_marks"]
    assert profile["date_formats"][0] == "DD/MM/YYYY"
    written = init.write_proposal(result)
    loaded = load_profile(written)
    assert loaded.root == folder.resolve()
    layers = {rel: loaded.layer_of(rel) for rel in EXISTING}
    assert layers["CLAUDE.md"] == "law" and layers["constituicao.md"] == "law" and layers["foco.md"] == "state"
    assert layers["agenda/2026-11-20.md"] == "log" and layers["pesquisa/estudo.md"] == "research"
    assert layers["solta.md"] == "loose" and loaded.is_excluded("segredos/chaves.md")
    with pytest.raises(ProtocolError):
        init.write_proposal(result)  # never over an existing file
    assert init.propose(folder)["yaml"] == result["yaml"]  # the same folder, the same proposal


def test_init_new_creates_a_minimal_notebook_with_vault_brief_and_block(tmp_path):
    folder = tmp_path / "novo"
    made = init.new_notebook(folder)
    for rel in ("rules.md", "state.md", "decisions/README.md", "log/README.md", "research/README.md", "lastro.yaml"):
        assert (folder / rel).is_file()
    profile = load_profile(folder / "lastro.yaml")
    assert profile.layer_of("rules.md") == "law" and profile.layer_of("log/2026-12-07.md") == "log"
    assert profile.layer_of("decisions/x.md") == "law" and profile.layer_of("research/x.md") == "research"
    vault = Path(made["vault"])
    assert require_vault(vault)["notebook"] == "novo"
    for name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md"):
        assert block.BEGIN in (folder / name).read_text(encoding="utf-8")
    target = resolve(vault=vault)
    assert target.profile == (folder / "lastro.yaml").resolve()
    first = sweep.run(target)
    assert first["first"] and not any(".lastro" in p for p in first["new"])
    saved = capture.capture(target, "Write the date on every log entry.", agent="codex")
    assert saved["status"] == "draft"
    assert "1 draft waits for a person" in target.brief_file.read_text(encoding="utf-8")
    with pytest.raises(ProtocolError):
        init.new_notebook(folder)  # not empty


def test_init_command_line(tmp_path, capsys):
    folder = tmp_path / "caderno"
    folder.mkdir()
    (folder / "CLAUDE.md").write_text("# Notes\n\nThe rules of this folder.\n", encoding="utf-8")
    assert main(["init", str(folder)]) == 0
    assert "lastro_profile: 1" in capsys.readouterr().out and not (folder / "lastro.yaml").exists()
    assert main(["init", str(folder), "--write"]) == 0 and (folder / "lastro.yaml").is_file()
    assert main(["init", "--new", str(tmp_path / "outro")]) == 0
