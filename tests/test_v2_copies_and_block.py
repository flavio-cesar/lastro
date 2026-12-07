"""B11b: two classes of identical copies in the queue, and the managed block in the notebook's language.

Everything is invented: a small garden notebook, two agents with their reading chains.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from lastro.cli import main
from lastro.pairs.queue import copy_class, load_chains, resolve_pair, run_resolve
from lastro.protocol import block
from lastro.schema.contracts import pair_id
from lastro.schema.vaultmark import init_vault

RULE = "Water the seedlings before nine in the morning."


def view(cid: str, source: str, quote: str = RULE, line: int = 3) -> dict[str, Any]:
    return {
        "id": cid, "notebook": "garden", "category": "rule", "status": "in_force", "authority": "agent_note", "date": None,
        "source_date": None, "read_mode": "always", "level": "law", "file_kind": "law", "statement": quote, "quote": quote,
        "subject": "seedlings", "scope": {}, "supersedes_hint": None, "decided_by": None, "confidence": "high",
        "platforms": ["claude"], "source": source, "path": f"garden/{source}.md", "lines": [line, line], "memory_index": False,
    }


def copy(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "pair", "id": pair_id(a["id"], b["id"]), "a": a["id"], "b": b["id"], "verdict": "copy",
            "winner": None, "confidence": "high", "why": "invented", "judge": "exact-quote", "level": "cheap"}


CHAINS = [{"s-claude", "s-rules"}, {"s-codex", "s-rules"}]  # each agent reads its own file and the shared rules


def test_the_two_classes_of_copies():
    one, two = view("c-000000000001", "s-claude"), view("c-000000000002", "s-claude", line=9)
    assert copy_class(one, two) == "redundant"  # twice in the same file
    assert copy_class(one, view("c-3", "s-codex"), CHAINS) == "reinforcement"  # no agent reads both
    assert copy_class(one, view("c-4", "s-rules"), CHAINS) == "redundant"  # Claude reads both
    assert copy_class(one, view("c-5", "s-codex")) == "duplicate"  # two files, chains unknown: as before
    bold = view("c-6", "s-claude", quote=f"**{RULE}**", line=12)
    assert copy_class(one, bold) == "reinforcement"  # written again on purpose, with emphasis
    assert copy_class(one, view("c-7", "s-rules", quote=f"IMPORTANTE: {RULE}"), CHAINS) == "reinforcement"
    assert copy_class(one, view("c-8", "s-rules", quote=f"⚠️ {RULE}"), CHAINS) == "reinforcement"


def test_a_redundant_copy_proposes_to_keep_one():
    one, two = view("c-000000000001", "s-claude"), view("c-000000000002", "s-claude", line=9)
    item = resolve_pair(copy(one, two), one, two)
    assert (item["resolution_kind"], item["priority"], item["winner"]) == ("duplicate", "can_wait", None)
    assert item["proposal"].startswith("The same rule twice in one reading flow")
    pt = resolve_pair(copy(one, two), one, two, "pt")
    assert "pode ficar uma só" in pt["proposal"]
    other = view("c-000000000003", "s-codex")
    assert resolve_pair(copy(one, other), one, other)["proposal"].startswith("Same text in two files")


def _unified(cid: str, source: str, quote: str, line: int) -> dict[str, Any]:
    claim = {"kind": "claim", "pack": "T1-claude-01", "source": source, "line_start": line, "line_end": line, "quote": quote,
             "statement": quote, "category": "rule", "authority": "agent_note", "status": "in_force", "notebook": "garden",
             "confidence": "high"}
    return {"claim_id": cid, "claim": claim, "platforms": ["claude"], "readings": 1, "merged_ids": [], "line_fix": None,
            "disagree": [], "route": "garden", "level": "law", "read_mode": "always", "memory_index": False,
            "source": {"id": source, "root": "garden", "relpath": f"{source}.md", "notebook": "garden", "layer": "T1",
                       "file_kind": "law", "read_mode": "always", "weight_class": "daily", "agent_origin": None,
                       "mtime": "2026-12-01T00:00:00Z"}, "source_date": "2026-12-01", "copies": []}


def test_resolve_leaves_reinforcements_out_and_counts_them(tmp_path):
    claims = [_unified("c-000000000001", "s-claude", RULE, 3), _unified("c-000000000002", "s-codex", RULE, 3),
              _unified("c-000000000003", "s-rules", RULE, 5)]
    (tmp_path / "claims.jsonl").write_text("".join(json.dumps(c) + "\n" for c in claims), encoding="utf-8")
    views = {c["claim_id"]: view(c["claim_id"], c["source"]["id"]) for c in claims}
    pairs = [copy(views["c-000000000001"], views["c-000000000002"]), copy(views["c-000000000001"], views["c-000000000003"])]
    (tmp_path / "pairs.jsonl").write_text("".join(json.dumps(p) + "\n" for p in pairs), encoding="utf-8")
    chain = {"version": 1, "agents": {
        "claude": {"chain": [{"order": 1, "source_id": "s-claude", "mode": "always"}, {"order": 2, "source_id": "s-rules", "mode": "always"}]},
        "codex": {"chain": [{"order": 1, "source_id": "s-codex", "mode": "always"}, {"order": 2, "source_id": "s-rules", "mode": "always"}]},
    }}
    (tmp_path / "boot-chain.json").write_text(json.dumps(chain), encoding="utf-8")
    assert load_chains(tmp_path / "boot-chain.json") == CHAINS
    summary = run_resolve(tmp_path / "pairs.jsonl", tmp_path / "claims.jsonl", tmp_path / "with", boot_chain=tmp_path / "boot-chain.json")
    assert summary["resolutions"] == 1 and summary["not_queued"]["reinforcement"] == 1
    assert summary["reinforcement_pairs"] == [pairs[0]["id"]]
    (item,) = [json.loads(line) for line in (tmp_path / "with" / "resolutions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert item["pair"] == pairs[1]["id"] and item["proposal"].startswith("The same rule twice in one reading flow")
    # without the chains, both stay plain duplicates, as before
    plain = run_resolve(tmp_path / "pairs.jsonl", tmp_path / "claims.jsonl", tmp_path / "without")
    assert plain["resolutions"] == 2 and "reinforcement" not in plain["not_queued"]
    # and from the command line
    assert main(["resolve", "--pairs", str(tmp_path / "pairs.jsonl"), "--claims", str(tmp_path / "claims.jsonl"),
                 "--out", str(tmp_path / "cli"), "--boot-chain", str(tmp_path / "boot-chain.json")]) == 0


# --- the managed block ------------------------------------------------------------------------------


def test_the_block_is_in_the_notebooks_language_and_short(tmp_path):
    for language, expected in (("pt-BR", "pt"), ("pt", "pt"), ("en", "en"), ("", "en")):
        path = tmp_path / f"perfil-{expected}-{language or 'none'}.json"
        path.write_text(json.dumps({"lastro_profile": 1, "notebook": "jardim", "root": ".", "language": language}), encoding="utf-8")
        assert block.language_of(path) == expected, language
    assert block.language_of(None) == "en" and block.language_of(tmp_path / "missing.json") == "en"
    pt = block.lines_for("cofre/BRIEF.md", "cofre", "pt")
    en = block.lines_for("cofre/BRIEF.md", "cofre")
    assert len(pt) <= block.MAX_LINES and len(en) <= block.MAX_LINES and len(pt) == len(en)
    assert pt[0].startswith("O Lastro guarda as regras deste caderno. Antes de começar, leia `cofre/BRIEF.md`: é um resumo curto")
    assert "check-action" in pt[1] and "código 3" in pt[1] and "difícil de desfazer" in pt[1]
    assert "rascunho" in pt[2] and en[0].startswith("Lastro keeps the rules of this notebook.")


def test_install_block_writes_portuguese_for_a_portuguese_notebook_and_only_shows_it(tmp_path, capsys):
    notebook = tmp_path / "caderno"
    notebook.mkdir()
    (notebook / "CLAUDE.md").write_bytes("# Regras\n\nResponda curto.\n".encode("utf-8"))
    profile = tmp_path / "perfil.json"
    profile.write_text(json.dumps({"lastro_profile": 1, "notebook": "jardim", "root": "caderno", "language": "pt-BR"}), encoding="utf-8")
    init_vault(tmp_path / "cofre", "jardim")
    workspace = tmp_path / "workspace.json"
    workspace.write_text(json.dumps({"lastro_workspace": 1, "notebooks": [{"name": "jardim", "profile": "perfil.json", "vault": "cofre"}]}),
                         encoding="utf-8")
    before = hashlib.sha256((notebook / "CLAUDE.md").read_bytes()).hexdigest()
    assert main(["install-block", str(notebook), "--workspace", str(workspace), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert "+O Lastro guarda as regras deste caderno." in result["diff"] and "Lastro keeps" not in result["diff"]
    assert hashlib.sha256((notebook / "CLAUDE.md").read_bytes()).hexdigest() == before
    english = tmp_path / "perfil-en.json"
    english.write_text(json.dumps({"lastro_profile": 1, "notebook": "jardim", "root": "caderno"}), encoding="utf-8")
    assert main(["install-block", str(notebook), "--vault", str(tmp_path / "cofre"), "--profile", str(english), "--json"]) == 0
    assert "+Lastro keeps the rules of this notebook." in json.loads(capsys.readouterr().out)["diff"]
