"""B11: deciding an item of the queue and applying it, item by item, on a made-up notebook in a git repository.

Everything is invented and lives in tmp_path: a notebook "norte" in its own git
repository (author "Dona Teste"), a notebook "sul" with no repository, an agent
memory, the inventory (real B1 code), the unified claims (real `lastro pairs`
code), a queue written by hand with one item of each kind, and the two vaults
(real load). The tests decide, look at the diffs, write, commit and revert.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from lastro import inventory
from lastro.cli import main
from lastro.decide import DecideError, edits, item_name, where
from lastro.decide import apply as apply_mod
from lastro.decide import record
from lastro.graphload import load as load_mod
from lastro.graphload.vault import open_read
from lastro.pairs.claims import unify, write_jsonl
from lastro.pairs.queue import TEMPLATES
from lastro.schema.contracts import claim_id, pair_id, validate

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

TODAY = "2026-12-07"
AUTHOR = "Dona Teste <dona@example.com>"

NORTE = {
    "constituicao.md": (
        "# Constituição\n\n## ✅ Regra 01/11/2026: respostas no fórum\n\n"
        "- Responder no fórum público em nome da dona, com assinatura.\n\n## Entregas\n\n"
        "- O relatório semanal sai na segunda-feira.\n- Notas sempre em português simples, sem jargão.\n"
        "- Datas no formato ISO, como 2026-12-07.\n"
    ),
    "CLAUDE.md": (
        "# Norte\n\nToda revisão de texto passa primeiro pelo agente reserva.\n\n"
        "Antes de qualquer commit, rodar os testes.\n\nResponda sempre em frases curtas.\n"
    ),
    "AGENTS.md": "# Norte\n\nAntes de qualquer commit, rodar os testes.\n\nResponda sempre em frases curtas.\n",
    "regras-antigas.md": "# Regras antigas\n\n- Notas em português simples.\n- **Datas** no formato dia/mês.\n",
    "agenda/2026-11-05.md": (
        "# 05/11\n\nDecisão: responder no fórum público em nome da dona fica proibido desde 02/11/2026.\n\n"
        "Decisão: a revisão de texto deixa de passar pelo agente reserva, desde 05/11/2026.\n\n"
        "Decisão: o manifesto antigo foi trocado pelo filtro de verdade, desde 21/11/2026.\n"
    ),
    "guia.md": (
        "# Guia\n\n- Antes de fechar um roteiro: reler o manifesto antigo na constituição.\n"
        "- Para revisar, consultar o roteiro antigo na pasta velha, sempre antes de gravar.\n"
    ),
}
SUL = {"notes.md": "# Notes\n\n- Backups run every Friday night.\n\n- Backups run every Sunday night, since 2026-11-20.\n"}
MEMORIA = {"nota-estilo.md": "---\nname: estilo\n---\nA dona quer o relatório semanal na quarta-feira.\n\nRelatórios vão sempre em PDF.\n"}

PROFILES = {
    "norte": {"lastro_profile": 1, "notebook": "norte", "root": "../cadernos/norte", "language": "pt-BR",
              "decision_marks": ["✅ Regra"],
              "layers": {"law": ["constituicao.md", "CLAUDE.md", "AGENTS.md", "regras-antigas.md", "guia.md"],
                         "log": ["agenda/**"]}},
    "sul": {"lastro_profile": 1, "notebook": "sul", "root": "../cadernos/sul", "language": "en",
            "layers": {"law": ["notes.md"]}},
}
WORKSPACE = {
    "lastro_workspace": 1,
    "notebooks": [{"name": "norte", "profile": "perfis/norte.json", "vault": "cofres/norte"},
                  {"name": "sul", "profile": "perfis/sul.json", "vault": "cofres/sul"}],
    "agent_memory": [{"name": "mem-claude", "agent": "claude", "kind": "claude-memory", "path": "memoria"}],
    "reader": {"owner": "Dona Teste"},
}

# short name -> (file, quote, category, status, authority, notebook, date, line when the quote is not written as is)
CLAIMS = {
    "C_forum": ("norte/constituicao.md", "Responder no fórum público em nome da dona, com assinatura.", "rule", "superseded", "agent_note", "norte", "2026-11-01", None),
    "D_forum": ("norte/agenda/2026-11-05.md", "Decisão: responder no fórum público em nome da dona fica proibido desde 02/11/2026.", "decision", "in_force", "owner_quote", "norte", "2026-11-02", None),
    "A_reserva": ("norte/CLAUDE.md", "Toda revisão de texto passa primeiro pelo agente reserva.", "rule", "in_force", "agent_note", "norte", None, None),
    "D_reserva": ("norte/agenda/2026-11-05.md", "Decisão: a revisão de texto deixa de passar pelo agente reserva, desde 05/11/2026.", "decision", "in_force", "owner_quote", "norte", "2026-11-05", None),
    "R_old": ("norte/constituicao.md", "O relatório semanal sai na segunda-feira.", "rule", "in_force", "owner_quote", "norte", "2026-10-01", None),
    "M_new": ("memoria/nota-estilo.md", "A dona quer o relatório semanal na quarta-feira.", "memory", "in_force", "owner_quote", "norte", "2026-12-01", None),
    "N_new": ("norte/constituicao.md", "Notas sempre em português simples, sem jargão.", "rule", "in_force", "owner_quote", "norte", "2026-11-20", None),
    "N_old": ("norte/regras-antigas.md", "Notas em português simples.", "rule", "in_force", "agent_note", "norte", None, None),
    "T_new": ("norte/constituicao.md", "Datas no formato ISO, como 2026-12-07.", "rule", "in_force", "owner_quote", "norte", "2026-11-20", None),
    "T_old": ("norte/regras-antigas.md", "Datas no formato dia/mês.", "rule", "in_force", "agent_note", "norte", None, 4),
    "K1": ("norte/CLAUDE.md", "Antes de qualquer commit, rodar os testes.", "rule", "in_force", "agent_note", "norte", None, None),
    "K2": ("norte/AGENTS.md", "Antes de qualquer commit, rodar os testes.", "rule", "in_force", "agent_note", "norte", None, None),
    "F1": ("norte/CLAUDE.md", "Responda sempre em frases curtas.", "rule", "in_force", "agent_note", "norte", None, None),
    "F2": ("norte/AGENTS.md", "Responda sempre em frases curtas.", "rule", "in_force", "agent_note", "norte", None, None),
    "P_mem": ("memoria/nota-estilo.md", "Relatórios vão sempre em PDF.", "rule", "in_force", "agent_note", "norte", None, None),
    "S_old": ("sul/notes.md", "Backups run every Friday night.", "rule", "in_force", "agent_note", "sul", None, None),
    "G_old": ("norte/guia.md", "Antes de fechar um roteiro: reler o manifesto antigo na constituição.", "rule", "in_force", "agent_note", "norte", None, None),
    "G_new": ("norte/agenda/2026-11-05.md", "Decisão: o manifesto antigo foi trocado pelo filtro de verdade, desde 21/11/2026.", "decision", "in_force", "owner_quote", "norte", "2026-11-21", None),
    "G_part": ("norte/guia.md", "Para revisar, consultar o roteiro antigo na pasta velha", "rule", "in_force", "agent_note", "norte", None, None),
    "S_new": ("sul/notes.md", "Backups run every Sunday night, since 2026-11-20.", "rule", "in_force", "owner_quote", "sul", "2026-11-20", None),
}

SETTLED = TEMPLATES["pt"]["settled"].format(
    ql="Responder no fórum público em nome da dona", fl="constituicao.md:5", status="substituída",
    qw="Decisão: responder no fórum público", fw="2026-11-05.md:3", dw=", 2026-11-02",
)

# id -> (a, b, kind, priority, winner, rule, notebook, proposal); a seal item has pair seal:<source>:<line>
QUEUE = {
    "r-selo": ("C_forum", "C_forum", "superseded_cited", "blocking", None, "revoked_or_superseded_by_owner", "norte", "Marcar como revogado o texto em constituicao.md:3."),
    "r-forum": ("D_forum", "C_forum", "superseded_cited", "can_wait", "a", "revoked_or_superseded_by_owner", "norte", SETTLED),
    "r-reserva": ("D_reserva", "A_reserva", "superseded_cited", "important", "a", "revoked_or_superseded_by_owner", "norte", "Tirar de vigor a regra do agente reserva."),
    "r-notas": ("N_new", "N_old", "stale_copy", "important", "a", "newer_same_level", "norte", "Atualizar a cópia antiga das notas."),
    "r-datas": ("T_new", "T_old", "stale_copy", "can_wait", "a", "newer_same_level", "norte", "Atualizar a cópia antiga das datas."),
    "r-memoria": ("R_old", "M_new", "newer_memory", "important", "b", "law_over_memory", "norte", "Atualizar a lei do relatório com a fala nova."),
    "r-memoria-escrita": ("R_old", "M_new", "newer_memory", "important", "b", "law_over_memory", "norte", SETTLED),
    "r-dup1": ("K1", "K2", "duplicate", "can_wait", None, "copy", "norte", "Mesmo texto em dois arquivos (testes)."),
    "r-dup2": ("F1", "F2", "duplicate", "can_wait", None, "copy", "norte", "Mesmo texto em dois arquivos (frases)."),
    "r-fora": ("D_forum", "P_mem", "superseded_cited", "can_wait", "a", "revoked_or_superseded_by_owner", "norte", "Tirar de vigor a nota da memória."),
    "r-empate": ("A_reserva", "N_new", "conflict", "can_wait", None, "owner_decides", "norte", "Decidir qual vale."),
    "r-guia": ("G_new", "G_old", "superseded_cited", "important", "a", "revoked_or_superseded_by_owner", "norte", "Tirar de vigor a leitura do manifesto antigo."),
    "r-guia2": ("G_new", "G_part", "superseded_cited", "can_wait", "a", "revoked_or_superseded_by_owner", "norte", "Tirar de vigor a consulta ao roteiro antigo."),
    "r-sul": ("S_new", "S_old", "superseded_cited", "important", "a", "revoked_or_superseded_by_owner", "sul", "Take the Friday backup rule out of force."),
}


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, (args, proc.stderr)
    return proc.stdout


class Made:
    """The made-up workspace on disk."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.workspace = root / "workspace.json"
        self.norte = root / "cadernos" / "norte"
        self.sul = root / "cadernos" / "sul"
        self.memoria = root / "memoria"
        self.vaults = {"norte": root / "cofres" / "norte", "sul": root / "cofres" / "sul"}
        self.inv_dir = root / "rodada" / "inventario"
        self.ver_dir = root / "rodada" / "conferido"
        self.inventory = self.inv_dir / "inventory.jsonl"
        self.claims = root / "rodada" / "pares" / "claims.jsonl"
        self.resolutions = root / "rodada" / "fila" / "resolutions.jsonl"
        self.records: dict[str, dict[str, Any]] = {}
        self.ids: dict[str, str] = {}

    def sid(self, suffix: str) -> str:
        hits = [r["id"] for r in self.records.values() if r["path"].endswith(suffix)]
        assert len(hits) == 1, (suffix, hits)
        return hits[0]

    def file(self, name: str) -> Path:
        return {"norte": self.norte, "sul": self.sul, "memoria": self.memoria}[name.split("/", 1)[0]] / name.split("/", 1)[1]

    def where(self, **kw: Any):
        return where(self.workspace, **kw)

    def apply(self, item: str | None = None, write: bool = False, **kw: Any) -> dict[str, Any]:
        return apply_mod.run(self.where(**kw), self.resolutions, self.claims, self.inventory, item=item,
                             write_files=write, today=TODAY)

    def decide(self, item: str, answer: str = "approve", **kw: Any) -> dict[str, Any]:
        kw.setdefault("by", "Dona Teste")
        kw.setdefault("today", TODAY)
        return record.decide(self.where(), item, answer, **kw)

    def resolution(self, item: str, vault: str = "norte") -> dict[str, Any]:
        with open_read(self.vaults[vault]) as s:
            rows = s.read("MATCH (q:Resolution {name: $n}) RETURN q.status AS status, q.decided_by AS decided_by, "
                          "q.decided_on AS decided_on, q.reason AS reason", {"n": item})
        assert len(rows) == 1, (item, rows)
        return rows[0]

    def log(self, vault: str = "norte") -> list[dict[str, Any]]:
        path = self.vaults[vault].parent / (self.vaults[vault].name + ".decisions.jsonl")
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def item(self, report: dict[str, Any], name: str) -> dict[str, Any]:
        found = [i for i in report["items"] if i["item"] == name]
        assert len(found) == 1, (name, [i["item"] for i in report["items"]])
        return found[0]


def build(root: Path) -> Made:
    m = Made(root)
    for base, files in ((m.norte, NORTE), (m.sul, SUL), (m.memoria, MEMORIA)):
        for rel, text in files.items():
            path = base / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
    hooks = root / "sem-ganchos"
    hooks.mkdir()
    git(m.norte, "init", "-q")
    for key, value in (("user.name", "Dona Teste"), ("user.email", "dona@example.com"), ("commit.gpgsign", "false"),
                       ("core.autocrlf", "false"), ("core.hooksPath", hooks.as_posix())):
        git(m.norte, "config", key, value)
    git(m.norte, "add", "-A")
    git(m.norte, "commit", "-q", "-m", "base")
    for name, data in PROFILES.items():
        path = root / "perfis" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    m.workspace.write_text(json.dumps(WORKSPACE), encoding="utf-8")

    ws, profiles = inventory.load(m.workspace)
    records, chains, summary = inventory.build(ws, profiles)
    inventory.write(m.inv_dir, records, chains, summary)
    m.records = {r["id"]: r for r in records}

    entries = []
    for short, (where_, quote, category, status, authority, notebook, when, line) in CLAIMS.items():
        sid = m.sid(where_.split("/", 1)[1])
        text = m.file(where_).read_text(encoding="utf-8")
        line = line or next(i for i, ln in enumerate(text.splitlines(), 1) if quote in ln)
        claim = {"kind": "claim", "pack": "T1-claude-01", "source": sid, "line_start": line, "line_end": line,
                 "quote": quote, "statement": quote, "category": category, "authority": authority, "status": status,
                 "notebook": notebook, "confidence": "high", "date": when}
        assert validate(claim, "claim") == [], validate(claim, "claim")
        m.ids[short] = claim_id(sid, quote)
        entries.append({"claim": claim, "claim_id": m.ids[short], "line_fix": None, "platform": "claude", "pack": "T1-claude-01"})
    m.ver_dir.mkdir(parents=True)
    write_jsonl(m.ver_dir / "verified-claims.jsonl", entries)
    write_jsonl(m.ver_dir / "cards.jsonl", [])
    unified, held, _ = unify(entries, records, ["norte", "sul"])
    assert not held, held
    m.claims.parent.mkdir(parents=True)
    write_jsonl(m.claims, unified)

    queue = []
    for ident, (a, b, kind, priority, winner, rule, notebook, proposal) in QUEUE.items():
        pair = f"seal:{m.sid('norte/constituicao.md')}:3" if ident == "r-selo" else pair_id(m.ids[a], m.ids[b])
        item = {"kind": "resolution", "id": ident, "pair": pair, "a": m.ids[a], "b": m.ids[b], "notebook": notebook,
                "resolution_kind": kind, "priority": priority, "proposal": proposal, "winner": winner,
                "rule_applied": rule, "status": "open"}
        assert validate(item, "resolution") == [], (ident, validate(item, "resolution"))
        queue.append(item)
    m.resolutions.parent.mkdir(parents=True)
    write_jsonl(m.resolutions, queue)
    report = load_mod.run(m.workspace, m.inv_dir, m.ver_dir, root / "rodada" / "carga", None, m.resolutions, TODAY,
                          claims=m.claims)
    assert report["ok"], report
    return m


def hashes(*folders: Path) -> dict[str, str]:
    found = {}
    for folder in folders:
        for path in sorted(folder.rglob("*")):
            rel = path.relative_to(folder)
            if path.is_file() and ".git" not in rel.parts and ".relate" not in rel.parts and ".lastro" not in rel.parts:
                found[path.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


@pytest.fixture
def made(tmp_path: Path) -> Made:
    return build(tmp_path)


# --- the item id ---------------------------------------------------------------------------------


def test_the_item_id_is_taken_as_the_graph_page_shows_it():
    assert item_name("r-abc123") == "r-abc123"
    assert item_name("Resolution/r-abc123") == "r-abc123"
    assert item_name("[[Resolution/r-abc123]]") == "r-abc123"
    assert item_name("Resolution/r-abc123.md") == "r-abc123"
    for bad in ("Rule/r-abc123", "abc123", "r-", "../r-abc"):
        with pytest.raises(DecideError):
            item_name(bad)


# --- decide ----------------------------------------------------------------------------------------


def test_decide_writes_the_vault_and_the_log_and_touches_no_notebook_file(made):
    before = hashes(made.norte, made.sul, made.memoria)
    result = made.decide("Resolution/r-reserva", "approve", reason="a decisão de 05/11 vale")
    assert result["status"] == "approved" and result["previous"] == "open"
    assert hashes(made.norte, made.sul, made.memoria) == before
    assert made.resolution("r-reserva") == {"status": "approved", "decided_by": "Dona Teste", "decided_on": TODAY,
                                            "reason": "a decisão de 05/11 vale"}
    note = (made.vaults["norte"] / "Resolution" / "r-reserva.md").read_text(encoding="utf-8")
    assert "status: approved" in note and "decided_by: Dona Teste" in note
    (event,) = made.log()
    assert event["kind"] == "decision" and event["item"] == "r-reserva" and event["status"] == "approved"
    assert event["decided_by"] == "Dona Teste" and event["decided_on"] == TODAY and event["previous"] == "open"
    assert git(made.norte, "status", "--porcelain") == ""
    # the log lives beside the vault, outside it
    assert not list(made.vaults["norte"].rglob("*.decisions.jsonl"))


def test_every_answer_gives_its_status_and_edit_keeps_its_text_in_the_log(made):
    for item, answer, status in (("r-reserva", "invert", "inverted"), ("r-notas", "keep_both", "kept_both"),
                                 ("r-datas", "defer", "deferred"), ("r-memoria", "refuse", "refused")):
        made.decide(item, answer)
        assert made.resolution(item)["status"] == status
    made.decide("r-selo", "edit", text="  SUSPENSA   até março ")
    assert made.resolution("r-selo")["status"] == "edited"
    assert made.log()[-1]["text"] == "SUSPENSA até março"
    # a deferred item can still be decided; the owner of the workspace decides by default
    result = record.decide(made.where(), "r-datas", "approve", today=TODAY)
    assert result["decided_by"] == "Dona Teste" and made.resolution("r-datas")["status"] == "approved"


def test_answers_that_make_no_sense_are_refused(made):
    with pytest.raises(DecideError, match="no winner"):  # no proposal: no losing line to write a text in
        made.decide("r-empate", "edit", text="vale a revisão")
    with pytest.raises(DecideError, match="identical copy"):
        made.decide("r-dup1", "invert")
    with pytest.raises(DecideError, match="needs the text"):
        made.decide("r-notas", "edit", text="  ")
    with pytest.raises(DecideError, match="no item r-nada"):
        made.decide("r-nada", "approve")
    with pytest.raises(DecideError, match="characters"):
        made.decide("r-notas", "approve", reason="x" * 301)
    assert made.log() == []
    made.decide("r-empate", "keep_both", reason="escopos diferentes")
    assert made.resolution("r-empate")["status"] == "kept_both"


def test_the_batch_approves_only_duplicates_and_only_with_yes(made):
    listed = record.approve_duplicates(made.where(), yes=False, by="Dona Teste", today=TODAY)
    assert [i["item"] for i in listed["items"]] == ["r-dup1", "r-dup2"] and listed["written"] is False
    assert made.resolution("r-dup1")["status"] == "open" and made.log() == []
    done = record.approve_duplicates(made.where(), yes=True, by="Dona Teste", today=TODAY, reason="cópias iguais")
    assert done["written"] is True
    assert made.resolution("r-dup1")["status"] == made.resolution("r-dup2")["status"] == "approved"
    for other in ("r-reserva", "r-selo", "r-notas", "r-empate"):
        assert made.resolution(other)["status"] == "open"
    assert sorted(e["item"] for e in made.log()) == ["r-dup1", "r-dup2"]
    assert record.approve_duplicates(made.where(), yes=True, by="Dona Teste", today=TODAY)["count"] == 0


def test_the_command_line_decides_and_lists_the_batch(made, capsys):
    ws = str(made.workspace)
    assert main(["decide", "--approve-duplicates", "--workspace", ws, "--by", "Dona Teste"]) == 0
    assert "repeat with --yes" in capsys.readouterr().out
    assert made.resolution("r-dup1")["status"] == "open"
    assert main(["decide", "Resolution/r-reserva", "--approve", "--workspace", ws, "--by", "Dona Teste",
                 "--today", TODAY, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "approved"
    assert main(["decide", "r-empate", "--edit", "vale a revisão", "--workspace", ws]) == 1
    assert "no winner" in capsys.readouterr().err
    assert main(["decide", "--approve-duplicates", "--yes", "--workspace", ws, "--notebook", "norte", "--by", "Dona Teste"]) == 0
    assert made.resolution("r-dup2")["status"] == "approved"


# --- apply: the diffs ------------------------------------------------------------------------------


def approve_all(made: Made) -> None:
    for item in ("r-selo", "r-forum", "r-reserva", "r-notas", "r-datas", "r-memoria", "r-memoria-escrita", "r-dup1",
                 "r-fora", "r-sul"):
        made.decide(item, "approve")


def test_each_kind_of_item_makes_the_right_diff(made):
    approve_all(made)
    report = made.apply()
    assert report["mode"] == "dry-run"
    # seal: the heading of the section is marked revoked, with the date and place of the decision that revoked it
    selo = made.item(report, "r-selo")
    assert selo["file"].endswith("cadernos/norte/constituicao.md") and selo["line"] == 3 and not selo["refused"]
    assert "-## ✅ Regra 01/11/2026: respostas no fórum" in selo["diff"]
    assert "+## ✅ Regra 01/11/2026: respostas no fórum #revogada (2026-11-02 · ver 2026-11-05.md:3)" in selo["diff"]
    # superseded and cited: the losing line is marked as replaced, with the winner's date and place
    reserva = made.item(report, "r-reserva")
    assert "+Toda revisão de texto passa primeiro pelo agente reserva. #substituida (2026-11-05 · ver 2026-11-05.md:5)" in reserva["diff"]
    # stale copy written as is: the old sentence is replaced by the newer wording
    notas = made.item(report, "r-notas")
    assert "-- Notas em português simples." in notas["diff"]
    assert "+- Notas sempre em português simples, sem jargão." in notas["diff"]
    # stale copy not written as is (bold in the file): marked, and the newer wording goes below it
    datas = made.item(report, "r-datas")
    assert "+- **Datas** no formato dia/mês. #substituida (2026-11-20 · ver constituicao.md:11)" in datas["diff"]
    assert "+- Datas no formato ISO, como 2026-12-07." in datas["diff"]
    # newer memory: the owner's newer words go right below the old law line, with the date and the source
    memoria = made.item(report, "r-memoria")
    assert "+- Atualizado em 2026-12-01: A dona quer o relatório semanal na quarta-feira. (fonte: nota-estilo.md:4)" in memoria["diff"]
    assert " - O relatório semanal sai na segunda-feira." in memoria["diff"]
    assert "-- O relatório semanal sai na segunda-feira." not in memoria["diff"]
    # English notebook: English marker
    sul = made.item(report, "r-sul")
    assert "+- Backups run every Friday night. #superseded (2026-11-20 · see notes.md:5)" in sul["diff"]
    # duplicate and already settled: nothing in the text
    for name, words in (("r-dup1", "cópia igual"), ("r-forum", "já está escrito"), ("r-memoria-escrita", "já está escrito")):
        item = made.item(report, name)
        assert item["nothing"] and not item["diff"] and words in item["action"]
    # nothing deletes a line: every diff only adds, or changes a line in place
    for item in report["items"]:
        removed = [ln for ln in item["diff"].splitlines() if ln.startswith("-") and not ln.startswith("---")]
        added = [ln for ln in item["diff"].splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        assert len(added) >= len(removed)
    assert report["counts"]["to_write"] == 6 and report["counts"]["nothing_to_change"] == 3


@pytest.mark.parametrize("answer", ["approve", "invert"])
def test_with_no_winner_the_side_the_person_picks_holds_and_the_other_is_marked(made, answer):
    """QA-2026-12-09-004: "r-empate" is "<A_reserva> or <N_new>" (two laws, Lastro proposes no winner).
    Approved, the first holds and the second's line is marked; inverted, the other way round. The place is the
    side that holds, the date is the decision's; nothing is written without --write."""
    before = hashes(made.norte)
    done = made.decide("r-empate", answer)
    assert done["status"] == {"approve": "approved", "invert": "inverted"}[answer]
    item = made.item(made.apply(), "r-empate")
    assert not item["refused"], item["refused"]
    if answer == "approve":
        assert item["file"].endswith("cadernos/norte/constituicao.md") and item["line"] == 10
        assert f"+- Notas sempre em português simples, sem jargão. #substituida ({TODAY} · ver CLAUDE.md:3)" in item["diff"]
        assert "CLAUDE.md" not in item["file"]
    else:
        assert item["file"].endswith("cadernos/norte/CLAUDE.md") and item["line"] == 3
        assert f"+Toda revisão de texto passa primeiro pelo agente reserva. #substituida ({TODAY} · ver constituicao.md:10)" in item["diff"]
    removed = [ln for ln in item["diff"].splitlines() if ln.startswith("-") and not ln.startswith("---")]
    added = [ln for ln in item["diff"].splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    assert len(removed) == len(added) == 1, "the line is marked in place, nothing is deleted"
    assert hashes(made.norte) == before, "the dry run writes nothing"
    written = made.item(made.apply(item="r-empate", write=True), "r-empate")
    assert written["written"] and made.resolution("r-empate")["status"] == "applied"


def test_inverted_and_edited_items_change_the_other_side_or_write_the_persons_text(made):
    made.decide("r-reserva", "invert")
    made.decide("r-notas", "edit", text="Notas em português claro.")
    made.decide("r-selo", "edit", text="SUSPENSA até março")
    made.decide("r-memoria", "invert")
    report = made.apply()
    reserva = made.item(report, "r-reserva")
    assert reserva["file"].endswith("agenda/2026-11-05.md")
    assert f"#substituida ({TODAY} · ver CLAUDE.md:3)" in reserva["diff"]
    notas = made.item(report, "r-notas")
    assert f"+- Notas em português claro. (atualizado em {TODAY} · ver constituicao.md:10)" in notas["diff"] and "-- Notas em português simples." in notas["diff"]
    assert "+## ✅ Regra 01/11/2026: respostas no fórum (SUSPENSA até março)" in made.item(report, "r-selo")["diff"]
    memoria = made.item(report, "r-memoria")
    assert memoria["nothing"] and "a lei vale" in memoria["action"]


def test_a_file_outside_the_notebooks_is_refused_and_the_dry_run_lists_it(made):
    made.decide("r-fora", "approve")
    item = made.item(made.apply(), "r-fora")
    assert item["refused"] == ["o arquivo não está dentro de um caderno do workspace"] and not item["diff"]


def test_the_dry_run_writes_nothing(made):
    approve_all(made)
    before = hashes(made.norte, made.sul, made.memoria, made.root / "cofres")
    head = git(made.norte, "rev-parse", "HEAD")
    report = made.apply()
    assert report["counts"]["to_write"] == 6
    assert hashes(made.norte, made.sul, made.memoria, made.root / "cofres") == before
    assert git(made.norte, "rev-parse", "HEAD") == head and git(made.norte, "status", "--porcelain") == ""
    assert made.resolution("r-selo")["status"] == "approved"
    assert all(e["kind"] == "decision" for e in made.log())


# --- apply: writing ------------------------------------------------------------------------------


def test_write_commits_each_item_alone_with_the_repository_author_and_marks_it_applied(made, monkeypatch):
    approve_all(made)
    base = git(made.norte, "rev-parse", "HEAD").strip()
    for var in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):  # what an agent's shell may carry must not sign the commit
        monkeypatch.setenv(var, "Outra Pessoa")
    report = made.apply(write=True)
    c = report["counts"]
    assert c["written"] == 6 and c["refused"] == 1 and c["nothing_to_change"] == 3  # r-fora is refused
    commits = git(made.norte, "rev-list", f"{base}..HEAD").split()
    assert len(commits) == 5  # five items of norte, one commit each; sul has no repository
    for commit in commits:
        author = git(made.norte, "show", "-s", "--format=%an <%ae>", commit).strip()
        message = git(made.norte, "show", "-s", "--format=%B", commit).strip()
        files = git(made.norte, "show", "--name-only", "--format=", commit).split()
        assert author == AUTHOR
        assert message.startswith("Lastro r-") and "\n" not in message
        assert "co-authored-by" not in message.casefold() and "anthropic" not in message.casefold()
        assert len(files) == 1
    assert git(made.norte, "status", "--porcelain") == ""
    assert lines(made.norte / "constituicao.md")[2].endswith("#revogada (2026-11-02 · ver 2026-11-05.md:3)")
    assert lines(made.norte / "constituicao.md")[9] == "- Atualizado em 2026-12-01: A dona quer o relatório semanal na quarta-feira. (fonte: nota-estilo.md:4)"
    assert lines(made.norte / "regras-antigas.md")[2] == "- Notas sempre em português simples, sem jargão."
    assert lines(made.sul / "notes.md")[2].endswith("#superseded (2026-11-20 · see notes.md:5)")
    for item in ("r-selo", "r-reserva", "r-notas", "r-datas", "r-memoria", "r-memoria-escrita", "r-forum", "r-dup1"):
        assert made.resolution(item)["status"] == "applied", item
    assert made.resolution("r-sul", vault="sul")["status"] == "applied"
    assert made.resolution("r-fora")["status"] == "approved"
    applied = {e["item"]: e for e in made.log() if e["kind"] == "applied"}
    assert applied["r-selo"]["commit"] in commits and applied["r-dup1"]["commit"] is None
    assert [e for e in made.log("sul") if e["kind"] == "applied"][0]["commit"] is None
    # a second run finds nothing left to write; an applied item cannot be decided again
    again = made.apply(write=True)
    assert again["counts"]["written"] == 0 and git(made.norte, "rev-list", f"{base}..HEAD").split() == commits
    assert again["counts"]["applied_before"] == 9 and [i["item"] for i in again["items"]] == ["r-fora"]
    with pytest.raises(DecideError, match="already applied"):
        made.decide("r-selo", "invert")


def test_items_in_the_same_file_can_be_written_one_run_at_a_time(made):
    made.decide("r-selo", "approve")
    made.decide("r-memoria", "approve")
    first = made.apply(item="r-selo", write=True)
    assert made.item(first, "r-selo")["written"]
    # the file changed since the inventory, but by Lastro's own write: the log lets the next item follow it
    second = made.apply(item="r-memoria", write=True)
    memoria = made.item(second, "r-memoria")
    assert memoria["written"] and not memoria["refused"]
    text = lines(made.norte / "constituicao.md")
    assert text[2].endswith("#revogada (2026-11-02 · ver 2026-11-05.md:3)")
    assert text[9].startswith("- Atualizado em 2026-12-01:")
    assert len(text) == len(NORTE["constituicao.md"].splitlines()) + 1


def test_reverting_one_commit_leaves_the_others(made):
    approve_all(made)
    made.apply(write=True)
    applied = {e["item"]: e["commit"] for e in made.log() if e["kind"] == "applied" and e["commit"]}
    git(made.norte, "revert", "--no-edit", applied["r-selo"])
    text = lines(made.norte / "constituicao.md")
    assert text[2] == "## ✅ Regra 01/11/2026: respostas no fórum"  # back as it was
    assert text[9].startswith("- Atualizado em 2026-12-01:")  # the other item in the same file stays
    assert lines(made.norte / "CLAUDE.md")[2].endswith("#substituida (2026-11-05 · ver 2026-11-05.md:5)")
    assert lines(made.norte / "regras-antigas.md")[2] == "- Notas sempre em português simples, sem jargão."


def test_a_file_changed_since_it_was_read_is_refused(made):
    made.decide("r-reserva", "approve")
    path = made.norte / "CLAUDE.md"
    path.write_bytes(path.read_bytes() + "Nova linha escrita depois da leitura.\n".encode("utf-8"))
    git(made.norte, "commit", "-q", "-am", "edit after reading")
    before = path.read_bytes()
    dry = made.item(made.apply(item="r-reserva"), "r-reserva")
    assert dry["refused"] == ["o arquivo mudou desde a leitura; leia de novo"]
    assert dry["preview"] and "#substituida (2026-11-05" in dry["diff"]
    report = made.apply(item="r-reserva", write=True)
    assert report["counts"]["refused"] == 1 and report["counts"]["written"] == 0
    assert path.read_bytes() == before and made.resolution("r-reserva")["status"] == "approved"


def test_a_quote_no_longer_on_its_line_is_refused(made):
    made.decide("r-reserva", "approve")
    path = made.norte / "CLAUDE.md"
    path.write_bytes(("Uma linha nova no topo.\n" + NORTE["CLAUDE.md"]).encode("utf-8"))
    git(made.norte, "commit", "-q", "-am", "line on top")
    # a fresh inventory knows the new bytes; the claims still point at line 3
    fresh = hashlib.sha256(path.read_bytes()).hexdigest()
    records = [json.loads(ln) for ln in made.inventory.read_text(encoding="utf-8").splitlines()]
    for rec in records:
        if rec["path"].endswith("cadernos/norte/CLAUDE.md"):
            rec["sha256"] = fresh
    write_jsonl(made.inventory, records)
    item = made.item(made.apply(item="r-reserva", write=True), "r-reserva")
    assert item["refused"] == ["a citação não está mais na linha 3"] and not item["written"] and not item["diff"]


def test_uncommitted_changes_in_the_target_file_are_refused_and_elsewhere_left_alone(made):
    made.decide("r-reserva", "approve")
    made.decide("r-notas", "approve")
    target = made.norte / "CLAUDE.md"
    original = target.read_bytes()
    target.write_bytes(original + b"staged change\n")
    git(made.norte, "add", "CLAUDE.md")
    target.write_bytes(original)  # the work tree has the bytes the claim read; the index does not
    other = made.norte / "AGENTS.md"
    other.write_bytes(other.read_bytes() + b"not committed\n")
    report = made.apply(write=True)
    reserva = made.item(report, "r-reserva")
    assert reserva["refused"] == ["o arquivo tem mudanças que o git não registrou; faça o commit ou descarte antes"]
    assert target.read_bytes() == original and made.resolution("r-reserva")["status"] == "approved"
    notas = made.item(report, "r-notas")
    assert notas["written"] and not notas["refused"]
    # the commit took regras-antigas.md alone: the staged and the unstaged changes stay out of it
    assert git(made.norte, "show", "--name-only", "--format=", notas["commit"]).split() == ["regras-antigas.md"]
    status = git(made.norte, "status", "--porcelain")
    assert "CLAUDE.md" in status and "AGENTS.md" in status


def test_a_failed_commit_puts_the_file_back(made, monkeypatch):
    made.decide("r-reserva", "approve")
    path = made.norte / "CLAUDE.md"
    before = path.read_bytes()

    def boom(*_args: Any, **_kw: Any) -> str:
        raise apply_mod.gitops.GitError("a hook said no")

    monkeypatch.setattr(apply_mod.gitops, "commit", boom)
    item = made.item(made.apply(item="r-reserva", write=True), "r-reserva")
    assert item["refused"] == ["o commit falhou (a hook said no); o arquivo voltou ao que era"]
    assert path.read_bytes() == before and made.resolution("r-reserva")["status"] == "approved"


def test_apply_needs_the_workspace_and_explains_an_item_not_decided(made, capsys):
    common = ["--resolutions", str(made.resolutions), "--claims", str(made.claims), "--inventory", str(made.inventory)]
    assert main(["apply", "--vault", str(made.vaults["norte"]), *common]) == 1
    assert "workspace" in capsys.readouterr().err
    assert main(["apply", "--workspace", str(made.workspace), "--item", "r-reserva", *common]) == 1
    assert "decide it first" in capsys.readouterr().err
    made.decide("r-reserva", "approve")
    assert main(["apply", "--workspace", str(made.workspace), "--item", "Resolution/r-reserva", "--json", *common]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "dry-run" and out["items"][0]["item"] == "r-reserva" and out["items"][0]["diff"]
    assert main(["apply", "--workspace", str(made.workspace), "--item", "r-reserva", "--write", *common]) == 0
    assert "written; commit" in capsys.readouterr().out
    assert made.resolution("r-reserva")["status"] == "applied"


def test_the_seal_names_the_first_revocation_not_a_later_memory_that_repeats_it():
    def view(cid: str, source: str, level: str, when: str | None, line: int, authority: str = "agent_note",
             status: str = "in_force") -> dict[str, Any]:
        return {"id": cid, "source": source, "level": level, "date": when, "lines": [line, line], "status": status,
                "authority": authority, "path": f"norte/{source}.md"}

    views = {
        "c-old": view("c-old", "lei", "law", "2026-11-01", 20, status="superseded"),
        "c-memoria": view("c-memoria", "memoria", "memory", "2026-12-06", 3, authority="owner_approved"),
        "c-lei-9": view("c-lei-9", "lei", "law", "2026-11-02", 9),
        "c-lei-7": view("c-lei-7", "lei", "law", "2026-11-02", 7),
        "c-outra": view("c-outra", "outra", "law", "2026-11-02", 1),
        "c-fora": view("c-fora", "lei", "law", "2026-10-01", 2, status="revoked"),
    }

    def item(ident: str, winner: str) -> dict[str, Any]:
        return {"id": ident, "pair": f"p-{ident}", "a": winner, "b": "c-old", "winner": "a"}

    rnd = apply_mod.Round({f"r-{i}": item(f"r-{i}", w) for i, w in enumerate(views) if w != "c-old"}, views, {})
    assert apply_mod.revoker("c-old", rnd)["id"] == "c-lei-7"
    del rnd.resolutions["r-3"]  # without c-lei-7: the same date, same file, line 9
    assert apply_mod.revoker("c-old", rnd)["id"] == "c-lei-9"


# --- the text edits alone --------------------------------------------------------------------------


def test_edits_keep_line_ends_and_never_drop_a_line():
    text = "a\r\nb  \r\nc"
    new, inserted = edits.apply_ops(text, [edits.Op("mark", 2, " (X)"), edits.Op("insert", 3, "d"), edits.Op("insert", 1, "a2")])
    assert new == "a\r\na2\r\nb (X)  \r\nc\r\nd"
    assert inserted == [2, 5]
    assert edits.shift(3, inserted) == 4 and edits.shift(1, inserted) == 1
    with pytest.raises(ValueError):
        edits.apply_ops("x x\n", [edits.Op("replace", 1, "y", old="x")])
    assert edits.quote_on(["- **Datas** no formato dia/mês."], 1, 1, "Datas no formato dia/mês.")
    assert not edits.quote_on(["outra coisa"], 1, 1, "Datas no formato dia/mês.")


# --- B11b: the tags, read again; a replaced reading, redirected -------------------------------------


def test_the_tags_take_the_line_out_of_force_in_the_next_reading(made):
    from lastro.pairs.claims import load_unified
    from lastro.pairs.seals import find_seals, has_revocation_tag, revocation_marks
    from lastro.verify.marks import MarkSet

    unified = list(load_unified(made.claims).values())
    ws, profiles = inventory.load(made.workspace)
    before, _ = find_seals(unified, inventory.build(ws, profiles)[0], profiles, made.inv_dir)
    assert [s["seal_line"] for s in before] == [3]  # "## ✅ Regra ..." still reads as a rule in force
    made.decide("r-selo", "approve")
    assert made.item(made.apply(item="r-selo", write=True), "r-selo")["written"]
    assert lines(made.norte / "constituicao.md")[2] == "## ✅ Regra 01/11/2026: respostas no fórum #revogada (2026-11-02 · ver 2026-11-05.md:3)"
    # the next reading (a fresh inventory of the new bytes): the tag takes the seal away
    after, stats = find_seals(unified, inventory.build(ws, profiles)[0], profiles, made.inv_dir)
    assert after == [] and stats["marked_revoked"] == 1
    for tagged in ("x #revogada (2026-11-02)", "x #Substituída", "x #substituida", "## y #revoked", "z #superseded (d)"):
        assert has_revocation_tag(tagged), tagged
    for plain in ("x #revogadas", "issue#revoked", "revogada sem tag", "#substituidas"):
        assert not has_revocation_tag(plain), plain
    assert "#revogada" in revocation_marks(profiles["norte"], []) and "#superseded" in revocation_marks(None, [])
    assert {"#revogada", "#substituida", "#revoked", "#superseded"} <= set(MarkSet.build(["✅ Regra"], []).marks)


def test_a_replaced_reading_is_redirected_to_the_new_one(made):
    made.decide("r-guia", "approve")
    item = made.item(made.apply(item="r-guia"), "r-guia")
    assert not item["refused"]
    assert ("+- Antes de fechar um roteiro: reler o manifesto antigo na constituição. #substituida (2026-11-21 · ver 2026-11-05.md:7)"
            in item["diff"])
    assert ("+- → Ler no lugar: Decisão: o manifesto antigo foi trocado pelo filtro de verdade, desde 21/11/2026. "
            f"(ver 2026-11-05.md:7 · decidido em {TODAY})") in item["diff"]
    assert item["action"] == "marca como substituída a linha 3 de guia.md e aponta a leitura nova logo abaixo"
    # a replaced rule that sends nobody to read anything is only marked
    made.decide("r-reserva", "approve")
    assert "Ler no lugar" not in made.item(made.apply(item="r-reserva"), "r-reserva")["diff"]
    assert apply_mod.reading_instruction("Antes de fechar um roteiro: reler o manifesto.")
    assert apply_mod.reading_instruction("Always read the release notes first.")
    assert not apply_mod.reading_instruction("Datas no formato ISO, como na lei válida.")


def test_the_persons_own_words_redirect_the_reading_in_place(made):
    made.decide("r-guia", "edit", text="Antes de fechar um roteiro: reler o filtro de verdade (atualização de 21/11 na agenda).")
    item = made.item(made.apply(item="r-guia", write=True), "r-guia")
    assert item["written"] and item["commit"]
    assert lines(made.norte / "guia.md")[:3] == [
        "# Guia", "",
        f"- Antes de fechar um roteiro: reler o filtro de verdade (atualização de 21/11 na agenda). (atualizado em {TODAY} · ver 2026-11-05.md:7)",
    ]
    assert made.resolution("r-guia")["status"] == "applied"


def test_an_edit_of_part_of_a_line_keeps_the_rest_and_puts_the_note_at_the_end(made):
    made.decide("r-guia2", "edit", text="Para revisar, consultar o filtro de verdade")
    item = made.item(made.apply(item="r-guia2"), "r-guia2")
    assert (f"+- Para revisar, consultar o filtro de verdade, sempre antes de gravar. (atualizado em {TODAY} · ver 2026-11-05.md:7)"
            in item["diff"])
    assert item["action"] == "troca o texto antigo pelo novo na linha 4 de guia.md"
