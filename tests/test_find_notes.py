"""Tests for multi-format init, multi-folder/global scan, verified `lastro ingest` and the find-notes skill."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from lastro import cli, inventory, scan
from lastro.graphload import queries as gq
from lastro.graphload.vault import VaultWriter
from lastro.protocol import brief, ingest, init, match
from lastro.protocol.context import resolve
from lastro.schema.contracts import source_id
from lastro.schema.profile import load_profile
from lastro.schema.vaultmark import init_vault

REPO = Path(__file__).resolve().parents[1]


def _make_notebook(root: Path) -> dict[str, Path]:
    notes = root / "caderno"
    notes.mkdir(parents=True)
    regras = notes / "regras.md"
    regras.write_text("# Rules\n\nDeploys happen on Tuesday.\nDeploys happen on Thursday.\n", encoding="utf-8")
    (root / "perfis").mkdir()
    profile_path = root / "perfis" / "norte.json"
    profile_path.write_text(json.dumps({
        "lastro_profile": 1, "notebook": "norte", "root": "../caderno",
        "layers": {"law": ["regras.md"]},
    }), encoding="utf-8")
    ws = root / "workspace.json"
    ws.write_text(json.dumps({
        "lastro_workspace": 1,
        "notebooks": [{"name": "norte", "profile": "perfis/norte.json", "vault": "cofres/norte"}],
    }), encoding="utf-8")
    vault = init_vault(root / "cofres" / "norte", "norte")
    sid = source_id("norte", "regras.md")
    with VaultWriter(vault).session() as s:
        s.merge_nodes("Source", [(sid, {
            "path": "norte/regras.md", "sha256": hashlib.sha256(regras.read_bytes()).hexdigest(),
            "layer": "T1", "kind": "law", "read_mode": "always", "weight_class": "daily",
            "notebook": "norte", "mtime": "2026-12-07T00:00:00Z",
        })])
        s.merge_nodes("Tool", [("file-sync", {"title": "Folder sync", "match": "robocopy, rsync"})])
        s.merge_nodes("Decision", [
            ("deploy-tuesday", {"title": "Deploys on Tuesday", "statement": "Deploys happen on Tuesday.",
                                "status": "active", "weight": 6, "weight_why": "law", "notebook": "norte",
                                "subject": "deploy-day", "quote": "Deploys happen on Tuesday.", "authority": "owner_quote"}),
            ("deploy-thursday", {"title": "Deploys on Thursday", "statement": "Deploys happen on Thursday.",
                                 "status": "active", "weight": 6, "weight_why": "law", "notebook": "norte",
                                 "subject": "deploy-day", "quote": "Deploys happen on Thursday.", "authority": "owner_quote"}),
        ])
        s.merge_nodes("Rule", [
            ("mirror-sync", {"title": "Never sync in mirror mode",
                             "rule": "Never sync folders in mirror mode because it erases destination files.",
                             "status": "active", "weight": 8, "weight_why": "law", "notebook": "norte",
                             "quote": "Never sync folders in mirror mode.", "authority": "owner_quote"}),
        ])
        s.link("MENTIONED_IN", "Decision", "Source", [
            ("deploy-tuesday", sid, {"line_start": 3, "line_end": 3, "quote": "Deploys happen on Tuesday.", "copy_state": "current"}),
            ("deploy-thursday", sid, {"line_start": 4, "line_end": 4, "quote": "Deploys happen on Thursday.", "copy_state": "current"}),
        ], key=("line_start",))
    return {"root": root, "notes": notes, "workspace": ws, "vault": vault, "profile": profile_path}


def tree(root: Path) -> dict[str, str]:
    found = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        found[rel] = "dir" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
    return found


# --- 1. init accepts non-Markdown note formats ---------------------------------------------------


def test_init_detects_md_txt_rst_skips_requirements_and_inventories_them(tmp_path):
    folder = tmp_path / "mixed-notes"
    files = {
        "CLAUDE.md": "# Team Notes\n\n## Read these first\n1. `rules.txt`\n2. `state.txt`\n",
        "rules.txt": "NEVER push straight to main. Decision on 2026-11-20.\nNEVER skip the quote check. Decision on 2026-11-21.\n",
        "state.txt": "Status: release candidate waiting for review.\n",
        "log/2026-11-20.txt": "Decision: deploys go only through CI.\n",
        "research/notes.rst": "Study\n=====\n\nBenchmarks of small readers.\n",
        "requirements.txt": "pytest>=8\n",
    }
    for rel, text in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    before = tree(folder)
    result = init.propose(folder)
    assert tree(folder) == before  # nothing written

    profile = result["profile"]
    assert profile["include"] == ["**/*.md", "**/*.txt", "**/*.rst"]
    assert result["formats"] == [".md", ".txt", ".rst"]
    assert profile["read_order"] == ["CLAUDE.md", "rules.txt", "state.txt"]
    assert "requirements.txt" not in json.dumps(profile)

    written = init.write_proposal(result)
    loaded = load_profile(written)
    assert loaded.layer_of("CLAUDE.md") == "law"
    assert loaded.layer_of("rules.txt") == "law"
    assert loaded.layer_of("state.txt") == "state"
    assert loaded.layer_of("log/2026-11-20.txt") == "log"
    assert loaded.layer_of("research/notes.rst") == "research"

    # End-to-end: inventory reads all three formats from the proposed profile
    ws_path = tmp_path / "workspace.json"
    ws_path.write_text(json.dumps({
        "lastro_workspace": 1,
        "notebooks": [{"name": loaded.notebook, "profile": str(written)}],
    }), encoding="utf-8")
    summary = inventory.run(ws_path, tmp_path / "inv")
    inv_lines = [json.loads(line) for line in (tmp_path / "inv" / "inventory.jsonl").read_text(encoding="utf-8").splitlines()]
    relpaths = {r["relpath"] for r in inv_lines}
    assert {"CLAUDE.md", "rules.txt", "state.txt", "log/2026-11-20.txt", "research/notes.rst"} <= relpaths
    assert summary["files"] >= 5


def test_init_works_on_txt_only_folder_and_custom_ext(tmp_path, capsys):
    folder = tmp_path / "plain-notes"
    folder.mkdir()
    (folder / "rules.txt").write_text("NEVER deploy on Fridays.\n", encoding="utf-8")
    (folder / "ideas.notes").write_text("Keep the CLI fast.\n", encoding="utf-8")

    res_default = init.propose(folder)
    assert res_default["profile"]["include"] == ["**/*.txt"]
    assert res_default["files"] == 1

    assert cli.main(["init", str(folder), "--ext", ".notes"]) == 0
    out = capsys.readouterr().out
    assert "**/*.txt" in out and "**/*.notes" in out
    assert not (folder / "lastro.yaml").exists()


# --- 2. scan across multiple folders and global home agent files ---------------------------------


def test_scan_multiple_projects_and_global_home_without_writing_anything(tmp_path, capsys):
    proj_a = tmp_path / "proj-a"
    proj_b = tmp_path / "proj-b"
    fake_home = tmp_path / "home-dir"

    def write(base: Path, rel: str, text: str) -> None:
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    write(proj_a, "CLAUDE.md", "# A\n\n- Use pnpm for every install in project A.\n- See [extra rules](notes/extra.txt).\n")
    write(proj_a, "notes/extra.txt", "- Never commit binary artifacts into git.\n")
    write(proj_b, "AGENTS.md", "# B\n\n- Use npm for every install in project A.\n- Keep functions short and named.\n")

    skill_a = "# Deploy\n\n- Run tests before every commit.\n- Never push straight to main.\n- Tag the release after the merge.\n"
    skill_b = "# Deploy\n\n- Run tests before every commit.\n- Never push straight to main.\n- Tag the release before the merge.\n"
    write(fake_home, ".claude/CLAUDE.md", "# Global Claude\n\n- Always ask before deleting any file.\n")
    write(fake_home, ".claude/skills/deploy/SKILL.md", skill_a)
    write(fake_home, ".codex/AGENTS.md", "# Global Codex\n\n- Never force-push to the shared branch.\n")
    write(fake_home, ".codex/skills/deploy/SKILL.md", skill_b)
    write(fake_home, ".gemini/GEMINI.md", "# Global Antigravity\n\n- Answer in the owner's language.\n")
    # Files outside global agent instruction spots: must NEVER be touched or read
    write(fake_home, "Documents/private.md", "# Secret diary\n\n- Personal note never for scan.\n")
    write(fake_home, ".claude/projects/demo/memory/MEMORY.md", "# Private memory\n\n- Do not include memory in global agent scan.\n")

    before_a, before_b, before_home = tree(proj_a), tree(proj_b), tree(fake_home)
    out_dir = tmp_path / "scan-out"
    rc = cli.main(["scan", str(proj_a), str(proj_b), "--global", "--home", str(fake_home), "--out", str(out_dir), "--json"])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)

    # Zero bytes changed in any scanned folder or home
    assert tree(proj_a) == before_a
    assert tree(proj_b) == before_b
    assert tree(fake_home) == before_home

    # Private home files stay completely out
    dumped = json.dumps(report)
    assert "Documents/private.md" not in dumped
    assert "Personal note never for scan" not in dumped
    assert "Do not include memory" not in dumped
    assert "home-dir" not in dumped  # real home folder name never leaks into paths

    # All 3 agents detected, global paths shown with ~/, drifted global skill copy detected
    agent_names = [a["name"] for a in report["agents"]]
    assert agent_names == ["claude-code", "codex", "antigravity"]
    claude_files = [f["path"] for f in report["agents"][0]["files"]]
    assert "~/.claude/CLAUDE.md" in claude_files
    assert "proj-a/notes/extra.txt" in claude_files  # .txt link followed
    assert any(
        {c["a"], c["b"]} == {"~/.claude/skills/deploy/SKILL.md", "~/.codex/skills/deploy/SKILL.md"} and not c["identical"]
        for c in report["copies"]
    )
    assert report["summary"]["gap"] > 0
    assert report["summary"]["suspected"] >= 1
    assert "Nothing was written in any scanned folder." in scan.text(report)


def test_scan_global_only_and_refuses_out_inside_agent_dir(tmp_path, capsys):
    fake_home = tmp_path / "home-only"
    p = fake_home / ".claude" / "CLAUDE.md"
    p.parent.mkdir(parents=True)
    p.write_text("# Global\n\n- Always run tests before a push.\n", encoding="utf-8")
    before = tree(fake_home)

    assert cli.main(["scan", "--global", "--home", str(fake_home), "--out", str(fake_home / ".claude" / "out")]) == 1
    assert "outside agent directories" in capsys.readouterr().err

    out_dir = tmp_path / "out-global"
    assert cli.main(["scan", "--global", "--home", str(fake_home), "--out", str(out_dir), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["global"] is True and report["paths"] == []
    assert report["summary"]["agents"] == 1 and report["summary"]["instruction_files"] == 1
    assert tree(fake_home) == before


# --- 3. lastro ingest: verified entry point for agent findings -----------------------------------


def test_ingest_verifies_quotes_refuses_invented_and_surfaces_related(tmp_path, capsys):
    nb = _make_notebook(tmp_path)
    notes = nb["notes"]

    # Add a source-code file and a plain-text file inside the project
    code_file = notes / "src" / "deploy.py"
    code_file.parent.mkdir(parents=True)
    code_file.write_text(
        "def run_deploy():\n"
        "    # NOTE: Deploys happen on Friday after QA signs off.\n"
        "    # NEVER run git push --force on the release branch.\n"
        "    return True\n",
        encoding="utf-8",
    )
    txt_file = notes / "ops-notes.txt"
    txt_file.write_text(
        "Operations notes\n"
        "----------------\n"
        "Never sync folders in mirror mode without running the test suite first.\n",
        encoding="utf-8",
    )

    findings = [
        # 1. Valid code comment (line deliberately shifted by 1 to check line_fix or exact match)
        {
            "path": "src/deploy.py",
            "line_start": 2,
            "line_end": 2,
            "quote": "NOTE: Deploys happen on Friday after QA signs off.",
            "statement": "Deploys happen on Friday after QA signs off.",
            "category": "decision",
            "subject": "deploy-day",
            "agent": "claude-code",
        },
        # 2. Valid plain-text note
        {
            "path": "ops-notes.txt",
            "line_start": 3,
            "line_end": 3,
            "quote": "Never sync folders in mirror mode without running the test suite first.",
            "statement": "Never sync folders in mirror mode without running the test suite first.",
            "category": "rule",
            "tools": ["file-sync"],
            "agent": "codex",
        },
        # 3. FALSE / INVENTED quote: must be refused!
        {
            "path": "src/deploy.py",
            "line_start": 3,
            "line_end": 3,
            "quote": "ALWAYS force-push straight to production without running tests.",
            "statement": "Always force-push straight to production without running tests.",
            "category": "rule",
            "agent": "claude-code",
        },
        # 4. Missing file: must be refused!
        {
            "path": "src/does-not-exist.py",
            "line_start": 1,
            "line_end": 1,
            "quote": "Some quote from a file that is not there at all.",
            "statement": "Some quote from a missing file.",
            "category": "rule",
        },
        # 5. Duplicate of #1 inside the same batch
        {
            "path": "src/deploy.py",
            "line_start": 2,
            "line_end": 2,
            "quote": "NOTE: Deploys happen on Friday after QA signs off.",
            "statement": "Deploys happen on Friday after QA signs off.",
            "category": "decision",
        },
    ]
    findings_file = tmp_path / "findings.jsonl"
    findings_file.write_text("\n".join(json.dumps(f) for f in findings) + "\n", encoding="utf-8")

    before_code = code_file.read_bytes()
    before_txt = txt_file.read_bytes()
    target = resolve(workspace=nb["workspace"])
    claims_before = {c.name for c in match.read_notebook(target.vault).claims}

    # Dry run: checks everything, finds related contradictions, writes NOTHING
    dry = ingest.ingest(target, findings_file.read_text(encoding="utf-8"), root=notes, dry_run=True)
    assert dry["counts"] == {"accepted": 2, "duplicates": 1, "rejected": 2, "with_related": 2}
    reasons = {r["reason"] for r in dry["rejected"]}
    assert reasons == {"invented", "source_missing"}
    assert {c.name for c in match.read_notebook(target.vault).claims} == claims_before

    # The code comment about Friday deploys surfaces the existing Tuesday/Thursday deploy decisions!
    code_item = dry["accepted"][0]
    related_names = {r["name"] for r in code_item["related"]}
    assert "deploy-tuesday" in related_names and "deploy-thursday" in related_names

    # Real CLI run with --strict fails because of the invented quote, while still saving valid drafts
    rc = cli.main(["ingest", "--workspace", str(nb["workspace"]), "--from", str(findings_file), "--root", str(notes), "--strict", "--json"])
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert out["counts"]["accepted"] == 2 and out["counts"]["rejected"] == 2

    # Source files on disk were never touched
    assert code_file.read_bytes() == before_code
    assert txt_file.read_bytes() == before_txt

    # Accepted findings live in the vault ONLY as drafts, never in force
    nbk = match.read_notebook(target.vault)
    in_force = {row["name"] for row in gq.run(target.vault, "in-force")}
    brief_names = {i["name"] for i in brief.build(target, minutes=-1, write_file=False)["items"]}
    for item in out["accepted"]:
        node = nbk.by_name()[item["name"]]
        assert node.status == "draft"
        assert item["name"] not in in_force
        assert item["name"] not in brief_names
        assert node.mentions and node.mentions[0]["line"] == item["lines"][0]
        assert node.mentions[0]["path"].endswith(item["path"])

    # The invented quote is nowhere in the vault
    all_texts = " ".join(c.text + " " + c.quote for c in nbk.claims)
    assert "force-push straight to production" not in all_texts

    # Clean file passes with --strict exit code 0 and reports duplicates on re-run
    clean_file = tmp_path / "clean.jsonl"
    clean_file.write_text(json.dumps(findings[0]) + "\n", encoding="utf-8")
    assert cli.main(["ingest", "--workspace", str(nb["workspace"]), "--from", str(clean_file), "--root", str(notes), "--strict", "--json"]) == 0
    rerun = json.loads(capsys.readouterr().out)
    assert rerun["counts"]["accepted"] == 0 and rerun["counts"]["duplicates"] == 1 and rerun["counts"]["rejected"] == 0


# --- 4. The find-notes skill exists and covers every boundary ------------------------------------


def test_find_notes_skill_exists_and_documents_workflow():
    skill = REPO / "skills" / "lastro-find-notes" / "SKILL.md"
    assert skill.is_file()
    text = skill.read_text(encoding="utf-8")
    assert "name: lastro-find-notes" in text
    for needle in ("lastro scan", "--global", "lastro init", "lastro ingest", "--dry-run", "draft", "smaller model"):
        assert needle in text
