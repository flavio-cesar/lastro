"""`lastro scan`: a project's agent files, asked through Relate, with no model and nothing written in the project."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from lastro import cli, scan
from lastro.app.api import Api
from lastro.app.server import AppServer
from lastro.scan import agents

SKILL = """---
name: x
description: Ship a change safely.
---
# Ship

- Run the tests before every commit.
- Never push straight to main.
- Write the changelog entry in English.
- {last}
"""
FILES = {
    "AGENTS.md": "# Agents\n\n- Use pnpm for every install, never npm.\n- Never push straight to main.\n- Keep functions short and named.\n",
    "CLAUDE.md": "# Claude\n\n- Use npm for every install, never pnpm.\n- Never push straight to main.\n- Ask before deleting any file.\n",
    ".claude/skills/x/SKILL.md": SKILL.format(last="Tag the release after the merge."),
    ".agents/skills/x/SKILL.md": SKILL.format(last="Tag the release before the merge."),
    ".cursor/rules/a.mdc": "---\nalwaysApply: true\n---\n- Prefer small pull requests over big ones.\n",
}


def make_project(root: Path) -> Path:
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def tree(root: Path) -> dict[str, str]:
    """Every file below root (folders too), with the hash of its bytes."""
    found = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        found[rel] = "dir" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
    return found


@pytest.fixture(scope="module")
def scanned(tmp_path_factory):
    base = tmp_path_factory.mktemp("scan")
    project = make_project(base / "proj")
    report = scan.run(project, base / "out")
    return project, report


def test_summary_and_headline(scanned):
    _, report = scanned
    assert report["summary"] == {"agents": 3, "instruction_files": 5, "rules": 10, "copies": 1, "drift": 1,
                                 "gap": 9, "suspected": 2}
    assert scan.headline(report) == ("3 agents · 5 instruction files · 1 copy (1 drifted) · "
                                     "9 rules one agent never reads · 2 suspected conflicts")
    assert scan.text(report).splitlines()[1] == scan.headline(report)


def test_each_agent_reading_chain(scanned):
    _, report = scanned
    chains = {a["name"]: [(f["order"], f["path"], f["mode"]) for f in a["files"]] for a in report["agents"]}
    assert chains == {
        "claude-code": [(1, "CLAUDE.md", "always"), (2, ".claude/skills/x/SKILL.md", "on_task")],
        "codex": [(1, "AGENTS.md", "always"), (2, ".agents/skills/x/SKILL.md", "on_task")],
        "cursor": [(1, ".cursor/rules/a.mdc", "always"), (2, "AGENTS.md", "always")],
    }
    assert [a["title"] for a in report["agents"]] == ["Claude Code", "Codex", "Cursor"]


def test_copies_that_drifted(scanned):
    _, report = scanned
    assert report["copies"] == [{
        "a": ".agents/skills/x/SKILL.md", "b": ".claude/skills/x/SKILL.md", "identical": False,
        "shared": 3, "a_rules": 4, "b_rules": 4, "differ": 2,
    }]


def test_rules_one_agent_never_reads(scanned):
    _, report = scanned
    groups = {(tuple(g["read_by"]), tuple(g["not_read_by"])): (g["rules"], g["files"]) for g in report["gap"]}
    assert groups == {
        (("claude-code",), ("codex", "cursor")): (3, [".claude/skills/x/SKILL.md", "CLAUDE.md"]),
        (("claude-code", "codex"), ("cursor",)): (2, [".agents/skills/x/SKILL.md", ".claude/skills/x/SKILL.md"]),
        (("codex", "cursor"), ("claude-code",)): (2, ["AGENTS.md"]),
        (("codex",), ("claude-code", "cursor")): (1, [".agents/skills/x/SKILL.md"]),
        (("cursor",), ("claude-code", "codex")): (1, [".cursor/rules/a.mdc"]),
    }
    rules = {r["rule"] for r in report["gap_rules"]}
    assert "Never push straight to main." not in rules  # read by all three, through four files
    assert "Ask before deleting any file." in rules


def test_suspected_conflicts_are_never_verdicts(scanned):
    _, report = scanned
    pairs = {frozenset([(s["a"]["path"], s["a"]["rule"]), (s["b"]["path"], s["b"]["rule"])]) for s in report["suspected"]}
    assert pairs == {
        frozenset([("AGENTS.md", "Use pnpm for every install, never npm."), ("CLAUDE.md", "Use npm for every install, never pnpm.")]),
        frozenset([(".claude/skills/x/SKILL.md", "Tag the release after the merge."),
                   (".agents/skills/x/SKILL.md", "Tag the release before the merge.")]),
    }
    assert {s["status"] for s in report["suspected"]} == {"suspected"}


def test_queries_and_store_are_shown(scanned):
    project, report = scanned
    assert set(report["queries"]) == {"agents", "copies", "gap", "suspected"}
    assert "boot-chain" in report["queries"]["agents"] and "visibility-gap" in report["queries"]["gap"]
    store = Path(report["store"])
    assert (store / ".relate").is_dir() and project not in store.parents
    assert report["open_with"] == f'lastro query --vault "{store.as_posix()}" boot-chain'
    assert "relate -d" not in scan.text(report)
    text = scan.text(report)
    for line in ("Agents and what each reads, in order", "Copies of one file in different places",
                 "Rules one agent reads and another never does", "How each section was asked"):
        assert line in text


def test_nothing_is_written_in_the_project(tmp_path, capsys):
    project = make_project(tmp_path / "proj")
    (project / "src").mkdir()
    (project / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    before = tree(project)
    assert cli.main(["scan", str(project), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    try:
        assert report["summary"]["agents"] == 3
        assert tree(project) == before
        assert not Path(report["out"]).is_relative_to(project)
    finally:
        shutil.rmtree(report["out"], ignore_errors=True)


def test_out_inside_the_project_is_refused(tmp_path, capsys):
    project = make_project(tmp_path / "proj")
    before = tree(project)
    assert cli.main(["scan", str(project), "--out", str(project / "lastro-out")]) == 1
    assert "never writes in the project" in capsys.readouterr().err
    assert tree(project) == before


def test_a_project_with_no_agent_file(tmp_path, capsys):
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "README.md").write_text("# Hello\n\n- Just a readme here.\n", encoding="utf-8")
    assert cli.main(["scan", str(tmp_path / "proj"), "--out", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert "0 agents · 0 instruction files" in out and "No agent instruction file here" in out


def test_rule_lines_skip_headings_code_and_front_matter():
    text = "---\nname: x\ndescription: words words words\n---\n# A heading with many words\n\n```\n- not a rule at all\n```\n" \
           "- [ ] Check the box before you merge.\n| a | b | c |\nShort one.\nA sentence line counts as a rule.\n" \
           "\n- Use the skill\n  studio-orchestrator for the site.\n- Next item here now.\n"
    assert scan.rule_lines(text) == [
        (10, 10, "- [ ] Check the box before you merge.", "Check the box before you merge."),
        (12, 13, "Short one. A sentence line counts as a rule.", "Short one. A sentence line counts as a rule."),
        (15, 16, "- Use the skill studio-orchestrator for the site.", "Use the skill studio-orchestrator for the site."),
        (17, 17, "- Next item here now.", "Next item here now."),
    ]


def test_index_lines_are_not_rules_to_compare():
    for line in ("focus-and-pending: where things stand", "README.md: how to start", "docs/api_v2: the endpoints"):
        assert scan.INDEX_LINE.match(line), line
    for line in ("Rule: never push to main.", "Never push to main: ask first.", "Use npm: it is the standard here."):
        assert not scan.INDEX_LINE.match(line), line


def test_suspected_pairs_seen_through_a_copy_or_an_index_line_drop_out(tmp_path):
    project = tmp_path / "proj"
    skill = "- Tag the release before the merge.\n- At the end, write where things stand in focus-and-pending.\n"
    for rel, text in {
        "CLAUDE.md": "- Tag the release after the merge.\n- focus-and-pending: where things stand today.\n",
        "AGENTS.md": "- Keep functions short and named.\n",
        ".claude/skills/y/SKILL.md": skill, ".agents/skills/y/SKILL.md": skill,
    }.items():
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text(text, encoding="utf-8")
    report = scan.run(project, tmp_path / "out")
    assert [(s["a"]["path"], s["a"]["line"], s["b"]["path"], s["b"]["line"]) for s in report["suspected"]] == [
        (".agents/skills/y/SKILL.md", 1, "CLAUDE.md", 1)]
    assert report["copies"][0]["identical"] is True


def test_cursor_rule_without_always_apply_is_on_task(tmp_path):
    rule = tmp_path / ".cursor" / "rules" / "b.mdc"
    rule.parent.mkdir(parents=True)
    rule.write_text("---\nglobs: src/**\n---\n- Only for src files here.\n", encoding="utf-8")
    assert agents.placed(tmp_path, ".cursor/rules/b.mdc", agents.by_name("cursor")) == ("on_task", False)
    assert agents.placed(tmp_path, "pkg/CLAUDE.md", agents.by_name("claude")) == ("on_task", False)
    assert agents.placed(tmp_path, "AGENTS.md", agents.by_name("cursor")) == ("always", True)


def test_heavy_and_ignored_folders_stay_out_and_fast(tmp_path):
    """2 000 files in a fake node_modules (agent files among them), a gitignored folder and a hidden one: none counts."""
    import time

    project = make_project(tmp_path / "proj")
    for i in range(400):
        package = project / "node_modules" / f"pkg{i}"
        package.mkdir(parents=True)
        for name in ("CLAUDE.md", "AGENTS.md", "README.md", "index.js", "package.json"):
            (package / name).write_text("- Never trust this package rule at all.\n", encoding="utf-8")
    for folder in ("generated", ".cache/tool"):
        (project / folder).mkdir(parents=True)
        (project / folder / "CLAUDE.md").write_text("- A rule nobody should ever see here.\n", encoding="utf-8")
    (project / ".gitignore").write_text("# build output\ngenerated/\n*.log\n", encoding="utf-8")
    before = tree(project)
    started = time.monotonic()
    report = scan.run(project, tmp_path / "out")
    assert time.monotonic() - started < 30
    assert report["summary"]["instruction_files"] == 5 and report["summary"]["rules"] == 10
    seen = json.dumps(report)
    assert "node_modules" not in seen and "generated/" not in seen and ".cache" not in seen
    assert report["warnings"] == []
    assert tree(project) == before


def test_limits_cut_with_a_note(tmp_path, monkeypatch):
    project = make_project(tmp_path / "proj")
    notes = "".join(f"- [note {i}](docs/n{i}.md)\n" for i in range(5))
    (project / "CLAUDE.md").write_text("# Claude\n\nRead these first:\n" + notes + "- Ask before deleting any file.\n", encoding="utf-8")
    (project / "docs").mkdir()
    for i in range(5):
        (project / "docs" / f"n{i}.md").write_text(f"- Note number {i} holds one rule.\n", encoding="utf-8")
    (project / "docs" / "n4.md").write_text("- big\n" + "x" * 300, encoding="utf-8")
    monkeypatch.setattr(scan, "MAX_LINKED", 3)
    monkeypatch.setattr(scan, "MAX_LINKED_BYTES", 200)
    monkeypatch.setattr(scan, "MAX_RULES", 6)
    report = scan.run(project, tmp_path / "out")
    assert report["linked_files"] == ["docs/n0.md", "docs/n1.md", "docs/n2.md"]
    assert report["warnings"] == [
        "1 linked file(s) over 200 bytes left out",
        "only the first 3 of 4 linked files followed",
        "only the first 6 of 17 rules loaded (files read at every start first)",
    ]
    assert report["summary"]["rules"] <= 6
    claude = next(a for a in report["agents"] if a["name"] == "claude-code")
    assert [f["path"] for f in claude["files"]][:4] == ["CLAUDE.md", "docs/n0.md", "docs/n1.md", "docs/n2.md"]
    assert "note: only the first 3 of 4 linked files followed" in scan.text(report)


def test_progress_goes_to_stderr(tmp_path, capsys):
    project = make_project(tmp_path / "proj")
    assert cli.main(["scan", str(project), "--out", str(tmp_path / "out"), "--json"]) == 0
    captured = capsys.readouterr()
    json.loads(captured.out)  # stdout stays pure JSON
    assert "scanning" in captured.err and "loading 15 rules into Relate" in captured.err


# --- --app ------------------------------------------------------------------------------------


def _get(port: int, path: str, token: str | None = None):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Host": f"127.0.0.1:{port}"})
    if token:
        request.add_header("X-Lastro-Token", token)
    with urllib.request.urlopen(request, timeout=60) as res:
        body = res.read()
        return res.status, json.loads(body) if "json" in (res.headers.get("Content-Type") or "") else body


def test_app_on_the_scan_is_read_only_and_has_no_decisions(scanned):
    import threading

    project, report = scanned
    before = tree(project)
    ctx = scan.app_context(report)
    assert ctx.read_only and ctx.backups is None
    server = AppServer(Api(ctx))
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        status, state = _get(server.port, "/api/state", server.token)
        assert status == 200 and state["read_only"] is True and state["source"] == "scan"
        status, queue = _get(server.port, "/api/queue", server.token)
        assert status == 200 and queue["items"] == []
        status, files = _get(server.port, "/api/tree", server.token)
        assert status == 200 and "CLAUDE.md" in json.dumps(files)
        status, graph = _get(server.port, "/api/graph", server.token)
        assert status == 200
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert tree(project) == before


def test_scan_app_command_starts_and_stops(tmp_path):
    """The real command: `lastro scan PATH --app --no-browser`, then the process is ended by its own PID."""
    project = make_project(tmp_path / "proj")
    before = tree(project)
    import queue
    import threading

    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen([sys.executable, "-m", "lastro", "scan", str(project), "--out", str(tmp_path / "out"),
                             "--app", "--no-browser"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                            text=True, encoding="utf-8")
    lines: queue.Queue[str] = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in proc.stdout], daemon=True).start()
    try:
        url = port = None
        while url is None:
            line = lines.get(timeout=90)  # raises queue.Empty instead of hanging
            found = re.search(r"Lastro is open at (http://127\.0\.0\.1:(\d+)\S*)", line)
            if found:
                url, port = found.group(1), int(found.group(2))
        assert url.endswith("#/mapa"), url  # the scan judges nothing: the printed address opens the map
        status, page = _get(port, "/")
        assert status == 200 and b"<html" in page.lower()
    finally:
        proc.terminate()
        proc.wait(timeout=20)
    assert proc.poll() is not None
    assert tree(project) == before


def test_app_from_the_scan_opens_on_the_map_and_never_says_all_decided():
    """router.js `home()` run by Node; Decisions' empty list says the scan judges nothing (QA: "Every item is decided")."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    assets = Path(__file__).resolve().parents[1] / "src" / "lastro" / "app" / "assets"
    script = (f"import {{ home }} from {json.dumps((assets / 'router.js').as_uri())};"
              "console.log(JSON.stringify([home({source: 'scan'}), home({source: null}), home({demo: true}), home(null)]));")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["#/mapa", "#/decisoes", "#/decisoes", "#/decisoes"]
    main = (assets / "main.js").read_text(encoding="utf-8")
    assert 'history.replaceState(null, "", home(state))' in main
    decisions = (assets / "screens" / "decisoes.js").read_text(encoding="utf-8")
    assert 'ctx.state.source === "scan" ? scanEmpty() : empty()' in decisions
    card = (assets / "screens" / "decisoes-card.js").read_text(encoding="utf-8")
    assert "lastro scan does not judge: no decisions here." in card
    assert 'if (ctx.state.source === "scan" && !state.items.length) clear(head);' in decisions
    server = (assets.parents[0] / "server.py").read_text(encoding="utf-8")
    assert 'server.url("#/mapa" if ctx.source == "scan" else "#/decisoes")' in server
