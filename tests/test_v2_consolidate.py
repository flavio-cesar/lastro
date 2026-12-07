"""B9: an agent memory consolidated into the notebooks, with nothing lost and the proof run.

Everything here is invented: two notebooks ("norte" and "sul"), a global one,
a Claude memory with its MEMORY.md index and a `segredos/` folder, and a Codex
memory with a catalog-only folder. The vaults are seeded with a few notebook
claims, as `lastro load-graph` would leave them, so every reconciliation case
has something to meet: a copy, a contradiction, a newer note with the owner's
words, a stale state, a note a reader already turned into a node, and new
notes.
"""

from __future__ import annotations

import builtins
import csv
import hashlib
import io
import json
import os
import pathlib
from pathlib import Path
from typing import Any

import pytest

from lastro import inventory
from lastro.cli import main
from lastro.consolidate import ConsolidateError, prove
from lastro.consolidate import build as build_mod
from lastro.consolidate import notes as notes_mod
from lastro.consolidate import reconcile as rec
from lastro.consolidate import route as route_mod
from lastro.graphload.vault import VaultWriter, open_read
from lastro.schema.contracts import COVERAGE_COLUMNS, normalize_text, source_id, validate
from lastro.schema.profile import load_workspace
from lastro.schema.vaultmark import init_vault

TODAY = "2026-12-07"
ZERO = "0" * 64

MEMORY = {
    "MEMORY.md": (
        "# Memória\n\n"
        "- [Autor dos commits](feedback-git-autor.md) — commits com o nome do dono\n"
        "- [Farol revisão](feedback-farol-revisao.md) — relatório sempre revisado\n"
        "- [Estudo](reference-ancora-estudo.md) — estudo da âncora\n"
        "- [Preferências](user-preferencias.md) — leitura\n"
        "- [Sumida](nota-que-nao-existe.md) — link quebrado\n"
    ),
    "feedback-git-autor.md": (
        "---\nname: git-autor\ndescription: Commits com o nome do dono\nmetadata:\n  type: feedback\n"
        "  modified: 2026-11-20T10:00:00.000Z\n---\n\n"
        "Commits saem sempre com o nome do dono, sem coautor.\n\n**Why:** o dono pediu assim.\n"
    ),
    "feedback-farol-revisao.md": (
        "---\nname: farol-revisao\ndescription: Relatório do farol sempre revisado\ntype: feedback\n---\n\n"
        "O relatório do farol nunca sai sem revisão, nem com o prazo apertado.\n\n"
        "**How to apply:** pedir revisão antes de mandar.\n"
    ),
    "project-farol-lancamento.md": (
        "---\nname: farol-lancamento\ndescription: Lançamento do farol previsto para dezembro\nmetadata:\n  type: project\n"
        "  modified: 2026-11-02T10:00:00.000Z\n---\n\n"
        "Estado em 01/11/2026: lançamento do farol previsto para dezembro.\n"
    ),
    "project-ancora-servidor.md": (
        "---\nname: ancora-servidor\ndescription: Servidor da âncora\nmetadata:\n  type: project\n"
        "  modified: 2026-11-11T10:00:00.000Z\n---\n\n"
        "Decidido em 10/11/2026: a âncora passa a usar o servidor novo.\n\nMotivo: o antigo caía toda noite.\n"
    ),
    "feedback-ancora-resumos.md": (
        "---\nname: ancora-resumos\ndescription: Resumos da âncora\nmetadata:\n  type: feedback\n"
        "  modified: 2026-12-02T10:00:00.000Z\n---\n\n"
        "Resumos sempre em tópicos curtos e numerados.\n\n"
        "O dono disse em 01/12/2026: \"quero resumos em tópicos curtos, nada de parágrafos longos\".\n"
    ),
    "reference-ancora-estudo.md": (
        "---\nname: ancora-estudo\ndescription: Estudo comparando três servidores para a âncora\nmetadata:\n  type: reference\n---\n\n"
        "Comparação de três servidores para a âncora, com custo e tempo de resposta.\n"
    ),
    "user-preferencias.md": (
        "---\nname: preferencias\ndescription: Preferências de leitura\nmetadata:\n  type: user\n---\n\n"
        "Prefere ler resumos no fim do dia.\n"
    ),
    "feedback-farol-checklist.md": (
        "---\nname: farol-checklist\ndescription: Checklist do farol\ntype: feedback\n---\n\n"
        "Antes de publicar o farol, rodar o checklist de links.\n"
    ),
    "nota-solta.md": "# Lista de compras\n\nComprar café e pão.\n",
    "segredos/chave.md": "SEGREDO-NAO-LER memoria\n",
}
CODEX = {
    "raw_memories.md": "# Memórias do Codex\n\nO projeto usa testes antes de cada entrega.\n",
    "extensoes/leia.md": "# Extensão de terceiros\n\nTexto de terceiros.\n",
    "segredos/x.md": "SEGREDO-NAO-LER codex\n",
}
NOTEBOOK_FILES = {
    "area/norte/constituicao.md": "# Constituição\n\nO relatório do farol sai sem revisão quando o prazo aperta.\n",
    "area/norte/foco.md": "# Foco\n\nEstado em 20/11/2026: lançamento do farol adiado para janeiro.\n",
    "area/sul/regras.md": "# Regras\n\nResumos sempre em parágrafos curtos e numerados.\n",
    "area/geral/regras.md": "# Regras gerais\n\nCommits saem sempre com o nome do dono, sem coautor.\n",
}
PROFILES = {
    "norte": {"lastro_profile": 1, "notebook": "norte", "root": "../area/norte", "layers": {"law": ["constituicao.md"], "state": ["foco.md"]}},
    "sul": {"lastro_profile": 1, "notebook": "sul", "root": "../area/sul", "layers": {"law": ["regras.md"]}},
    "global": {"lastro_profile": 1, "notebook": "global", "root": "../area/geral", "layers": {"law": ["regras.md"]}},
}
WORKSPACE = {
    "lastro_workspace": 1,
    "notebooks": [
        {"name": "norte", "profile": "perfis/norte.json", "vault": "cofres/norte"},
        {"name": "sul", "profile": "perfis/sul.json", "vault": "cofres/sul"},
    ],
    "global": {"name": "global", "profile": "perfis/global.json", "vault": "cofres/global"},
    "agent_memory": [
        {"name": "mem-claude", "agent": "claude", "kind": "claude-memory", "path": "memoria", "exclude": ["segredos/**"]},
        {"name": "mem-codex", "agent": "codex", "kind": "codex-memory", "path": "memoria-codex", "catalog_only": ["extensoes/**"]},
    ],
    "reader": {"owner": "Dono", "owner_aliases": "o dono, dono"},
}
ROUTING = {
    "lastro_routing": 1,
    "notebooks": {"norte": ["farol*", "norte"], "sul": ["ancora", "sul"], "global": ["git", "idioma"]},
    "memories": {"mem-codex": "sul"},
}

SID = {name: source_id("mem-claude", name) for name in MEMORY}
R_RELATORIO = "relatorio-farol-aaaaaa"
R_AUTOR = "autor-commits-bbbbbb"
S_LANCAMENTO = "lancamento-farol-cccccc"
R_RESUMOS = "resumos-paragrafos-dddddd"
R_CHECKLIST = "checklist-farol-eeeeee"


# --- the made-up workspace --------------------------------------------------------------------


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def _source(notebook: str, path: str, kind: str = "law", mode: str = "always") -> dict[str, Any]:
    return {"path": path, "sha256": ZERO, "layer": "T1", "kind": kind, "tokens": 10, "read_mode": mode,
            "weight_class": "daily", "notebook": notebook, "mtime": "2026-11-01T00:00:00Z"}


def _mention(quote: str, line: int = 3) -> dict[str, Any]:
    return {"line_start": line, "line_end": line, "quote": quote, "copy_state": "current"}


def _seed(path: Path, notebook: str, sources: dict[str, dict[str, Any]], claims: list[tuple[str, str, dict[str, Any], str]]) -> None:
    """A vault as a load would leave it: sources, claim nodes and one mention each."""
    init_vault(path, notebook)
    with VaultWriter(path).session() as session:
        session.merge_nodes("Source", sorted(sources.items()))
        for label, name, props, _ in claims:
            session.merge_nodes(label, [(name, props)])
        for label, name, props, sid in claims:
            session.link("MENTIONED_IN", label, "Source", [(name, sid, _mention(props["quote"]))], ("line_start",))


def _rule(quote: str, notebook: str, date: str | None, authority: str = "owner_quote", mode: str = "always", by: str = "claude:haiku") -> dict[str, Any]:
    return {"title": quote[:60], "rule": quote, "status": "active", "quote": quote, "authority": authority,
            "notebook": notebook, "date_on": date, "read_mode": mode, "extracted_by": by}


class Space:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.workspace = root / "workspace.json"
        self.inv = root / "rodada" / "inventario"
        self.ver = root / "rodada" / "conferido"
        self.out = root / "saida"
        self.vaults = {name: root / "cofres" / name for name in ("norte", "sul", "global")}

    def args(self, *extra: str, out: Path | None = None) -> list[str]:
        return ["consolidate", "--workspace", str(self.workspace), "--inventory", str(self.inv), "--verified", str(self.ver),
                "--vaults-from-workspace", "--out", str(out or self.out), "--today", TODAY, *extra]

    def rows(self, out: Path | None = None) -> dict[str, dict[str, str]]:
        with open((out or self.out) / "cobertura.csv", encoding="utf-8", newline="") as handle:
            return {row["path"]: row for row in csv.DictReader(handle)}

    def plan_notes(self, out: Path | None = None) -> dict[str, dict[str, Any]]:
        return prove.read_plan(out or self.out)[0]

    def report(self, out: Path | None = None) -> dict[str, Any]:
        return json.loads(((out or self.out) / "relatorio.json").read_text(encoding="utf-8"))


@pytest.fixture
def space(tmp_path: Path) -> Space:
    _write(tmp_path / "memoria", MEMORY)
    _write(tmp_path / "memoria-codex", CODEX)
    _write(tmp_path, NOTEBOOK_FILES)
    for name, data in PROFILES.items():
        _write(tmp_path / "perfis", {f"{name}.json": json.dumps(data)})
    _write(tmp_path, {"workspace.json": json.dumps(WORKSPACE)})
    sp = Space(tmp_path)
    # the inventory, by the real B1 code
    records, chains, summary = inventory.build(*inventory.load(sp.workspace))
    inventory.write(sp.inv, records, chains, summary)
    # one verified claim read in the user note, routed to norte by its reader
    quote = "Prefere ler resumos no fim do dia."
    claim = {"kind": "claim", "pack": "p1", "source": SID["user-preferencias.md"], "line_start": 7, "line_end": 7,
             "quote": quote, "statement": "Prefere ler resumos no fim do dia", "category": "memory",
             "authority": "agent_note", "status": "in_force", "notebook": "norte", "confidence": "high"}
    assert validate(claim) == []
    sp.ver.mkdir(parents=True)
    entry = {"claim": claim, "claim_id": "c-" + hashlib.sha1(b"x").hexdigest()[:12], "line_fix": None, "platform": "claude", "pack": "p1"}
    (sp.ver / "verified-claims.jsonl").write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")
    (sp.ver / "cards.jsonl").write_text("", encoding="utf-8")
    # the vaults, as a load left them
    g_src = source_id("global", "regras.md")
    _seed(sp.vaults["global"], "global", {g_src: _source("global", "global/regras.md")}, [
        ("Rule", R_AUTOR, _rule("Commits saem sempre com o nome do dono, sem coautor.", "global", "2026-11-01"), g_src),
    ])
    n_law, n_state, n_mem = source_id("norte", "constituicao.md"), source_id("norte", "foco.md"), SID["feedback-farol-checklist.md"]
    _seed(sp.vaults["norte"], "norte", {
        n_law: _source("norte", "norte/constituicao.md"), n_state: _source("norte", "norte/foco.md", "state"),
        n_mem: _source("ambiguous", "mem-claude/feedback-farol-checklist.md", "memory", "on_demand"),
    }, [
        ("Rule", R_RELATORIO, _rule("O relatório do farol sai sem revisão quando o prazo aperta.", "norte", "2026-10-10"), n_law),
        ("State", S_LANCAMENTO, {"title": "Lançamento adiado", "statement": "Lançamento do farol adiado para janeiro",
                                 "status": "active", "subject": "lancamento-farol", "as_of": "2026-11-20", "stale": "no",
                                 "quote": "Estado em 20/11/2026: lançamento do farol adiado para janeiro.",
                                 "authority": "owner_quote", "notebook": "norte", "read_mode": "always"}, n_state),
        ("Rule", R_CHECKLIST, _rule("Antes de publicar o farol, rodar o checklist de links.", "norte", None, "agent_note", "on_demand"), n_mem),
    ])
    s_law = source_id("sul", "regras.md")
    _seed(sp.vaults["sul"], "sul", {s_law: _source("sul", "sul/regras.md")}, [
        ("Rule", R_RESUMOS, _rule("Resumos sempre em parágrafos curtos e numerados.", "sul", "2026-10-01", "agent_note", "on_task"), s_law),
    ])
    sp.out.mkdir()
    (sp.out / route_mod.ROUTING_FILE).write_text(json.dumps(ROUTING), encoding="utf-8")
    return sp


def _snapshot(*folders: Path) -> dict[str, tuple[bytes, int]]:
    found = {}
    for folder in folders:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                found[path.relative_to(folder.parent).as_posix()] = (path.read_bytes(), path.stat().st_mtime_ns)
    return found


@pytest.fixture
def secret_guard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Any attempt to open or list something under a `segredos/` folder fails the test."""
    touched: list[str] = []

    def guarded(original: Any) -> Any:
        def inner(*args: Any, **kwargs: Any) -> Any:
            target = args[0] if args else kwargs.get("file", kwargs.get("path", ""))
            if isinstance(target, int):
                return original(*args, **kwargs)
            if "segredos" in str(target).replace("\\", "/").split("/"):
                touched.append(str(target))
                raise AssertionError(f"touched a folder that must stay closed: {target}")
            return original(*args, **kwargs)

        return inner

    owners = [(pathlib.Path, "read_bytes"), (pathlib.Path, "read_text"), (pathlib.Path, "open"), (builtins, "open"),
              (io, "open"), (os, "open"), (os, "scandir"), (os, "listdir"), (pathlib.Path, "iterdir")]
    for owner, name in owners:
        monkeypatch.setattr(owner, name, guarded(getattr(owner, name)))
    accessor = getattr(pathlib, "_NormalAccessor", None)  # Python 3.10: Path.open goes through it
    if accessor is not None and hasattr(accessor, "open"):
        monkeypatch.setattr(accessor, "open", staticmethod(guarded(accessor.__dict__["open"])))
    return touched


def _vault_rows(vault: Path, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with open_read(vault) as session:
        return session.read(query, params)


# --- the whole run ---------------------------------------------------------------------------


def test_full_run_routes_classifies_reconciles_loads_and_proves(space: Space) -> None:
    assert main(space.args("--freeze", "--load", "--prove")) == 0
    rows = space.rows()
    notes = space.plan_notes()
    resolutions = [json.loads(line) for line in (space.out / "resolucoes.jsonl").read_text(encoding="utf-8").splitlines()]
    by_a = {r["a"]: r for r in resolutions}
    assert all(validate(r) == [] for r in resolutions)

    # one row per note, never a secret
    assert len(rows) == len(MEMORY) - 1 + len(CODEX) - 1
    assert not any("segredos" in path for path in rows)
    with open(space.out / "cobertura.csv", encoding="utf-8", newline="") as handle:
        assert tuple(next(csv.reader(handle))) == COVERAGE_COLUMNS

    def row(name: str, memory: str = "mem-claude") -> dict[str, str]:
        return rows[f"{memory}/{name}"]

    # copy: the global note says what the global rule says
    git = row("feedback-git-autor.md")
    assert (git["notebook"], git["situation"], git["node"], git["target_ref"]) == ("global", "copy_of", f"Rule/{R_AUTOR}", f"Rule/{R_AUTOR}")
    assert notes["mem-claude/feedback-git-autor.md"]["route"] == "keywords"
    assert notes["mem-claude/feedback-git-autor.md"]["text_vaults"] == ["global", "norte", "sul"]

    # contradiction: a new node and a conflict item
    farol = row("feedback-farol-revisao.md")
    assert (farol["notebook"], farol["situation"]) == ("norte", "mapped") and farol["node"].startswith("Rule/")
    item = by_a[farol["node"]]
    assert (item["resolution_kind"], item["b"], item["status"], farol["target_ref"]) == ("conflict", f"Rule/{R_RELATORIO}", "open", item["id"])
    assert item["priority"] == "important"  # the canonical rule is read always; nothing public or irreversible

    # stale state
    state = row("project-farol-lancamento.md")
    assert (state["situation"], state["target_ref"]) == ("stale_state", f"State/{S_LANCAMENTO}") and state["node"].startswith("State/")

    # a dated choice is a Decision, new
    decision = row("project-ancora-servidor.md")
    assert (decision["notebook"], decision["situation"]) == ("sul", "mapped") and decision["node"].startswith("Decision/")

    # newer, with the owner's words: "update the canonical", important
    resumo = row("feedback-ancora-resumos.md")
    item = by_a[resumo["node"]]
    assert (item["resolution_kind"], item["priority"], item["winner"], item["rule_applied"]) == ("newer_memory", "important", "a", "law_over_memory")
    assert item["proposal"].startswith("Atualizar")

    # reference, user (routed by its reader), a node a reader already made, the codex memory, the ambiguous one
    assert row("reference-ancora-estudo.md")["node"].startswith("Reference/")
    user = row("user-preferencias.md")
    assert (user["notebook"], user["node"][:7]) == ("norte", "Memory/") and notes["mem-claude/user-preferencias.md"]["route"] == "readers"
    assert row("feedback-farol-checklist.md")["node"] == f"Rule/{R_CHECKLIST}"
    codex = row("raw_memories.md", "mem-codex")
    assert (codex["notebook"], codex["situation"], codex["node"][:7], codex["agent"]) == ("sul", "mapped", "Memory/", "codex")
    assert notes["mem-codex/raw_memories.md"]["route"] == "memory"
    loose_note = row("nota-solta.md")
    assert (loose_note["notebook"], loose_note["situation"], loose_note["node"]) == ("ambiguous", "archived", "")
    assert loose_note["target_ref"].startswith(f"memoria-congelada/{TODAY}/mem-claude/")
    third = row("extensoes/leia.md", "mem-codex")
    assert (third["note_kind"], third["situation"], third["notebook"]) == ("third_party", "archived", "")
    with open(space.out / "ambiguas.csv", encoding="utf-8", newline="") as handle:
        assert [r["path"] for r in csv.DictReader(handle)] == ["mem-claude/nota-solta.md"]

    # MEMORY.md maps to its Source, read always
    index = row("MEMORY.md")
    assert (index["situation"], index["node"], index["notebook"]) == ("mapped", f"Source/{SID['MEMORY.md']}", "global")

    # what the vaults hold after --load
    norte, sul, glob = space.vaults["norte"], space.vaults["sul"], space.vaults["global"]
    stale = _vault_rows(norte, "MATCH (n:State)-[:SUPERSEDES]->(o:State) RETURN n.name AS new, o.name AS old, o.stale AS stale, o.status AS status")
    assert stale == [{"new": S_LANCAMENTO, "old": state["node"].split("/", 1)[1], "stale": "yes", "status": "superseded"}]
    copy = _vault_rows(glob, "MATCH (r:Rule)-[m:MENTIONED_IN]->(s:Source) WHERE s.name = $sid RETURN r.name AS name, m.copy_state AS state",
                       {"sid": SID["feedback-git-autor.md"]})
    assert copy == [{"name": R_AUTOR, "state": "current"}]
    kept = _vault_rows(norte, "MATCH (m:Memory) WHERE m.name = $name RETURN m.original_text AS text, m.status AS status",
                       {"name": user["node"].split("/", 1)[1]})
    assert kept == [{"text": MEMORY["user-preferencias.md"], "status": "active"}]
    queue = _vault_rows(sul, "MATCH (q:Resolution)-[:ABOUT]->(c) RETURN q.kind AS kind, q.priority AS priority, c.name AS name")
    assert {(r["kind"], r["name"]) for r in queue} == {("newer_memory", R_RESUMOS), ("newer_memory", resumo["node"].split("/", 1)[1])}

    # the proof, read back from the vaults
    report = space.report()
    assert report["ok"] and report["proof"]["ok"] and report["proof"]["read_back_from_vaults"]
    proof = json.loads((space.out / "prova.json").read_text(encoding="utf-8"))
    assert proof["notes_equal_rows"]["origin"] == proof["notes_equal_rows"]["rows"] == len(rows)
    assert proof["every_row_has_destination"]["archived_with_text"] == 2
    assert proof["every_sentence_kept"]["failures"] == 0

    # a second run converges: same rows, same nodes
    before = {label: _vault_rows(norte, f"MATCH (n:{label}) RETURN count(n) AS n")[0]["n"] for label in ("Rule", "Memory", "State", "Source")}
    assert main(space.args("--load", "--prove")) == 0
    assert space.rows() == rows
    after = {label: _vault_rows(norte, f"MATCH (n:{label}) RETURN count(n) AS n")[0]["n"] for label in ("Rule", "Memory", "State", "Source")}
    assert after == before


def test_memory_index_gives_truncated_mentions_and_the_cut(space: Space) -> None:
    assert main(space.args("--freeze", "--load")) == 0
    item = space.report()["memory_index"][0]
    text = MEMORY["MEMORY.md"]
    assert (item["lines"], item["bytes"]) == (len(text.splitlines()), len(text.encode("utf-8")))
    assert (item["max_lines"], item["max_bytes"]) == (200, 25_000)
    assert (item["lines_left"], item["bytes_left"]) == (200 - item["lines"], 25_000 - item["bytes"])
    assert not item["over_limit"] and item["last_line_loaded"] == len(text.splitlines())
    assert (item["links"], item["links_broken"]) == (5, ["nota-que-nao-existe.md"])
    # git note: 3 vaults (canonical rule in global, companion elsewhere); farol, estudo (companion), preferencias: 1 each
    assert item["truncated_mentions"] == 6
    index_sid = SID["MEMORY.md"]
    found = []
    for vault in space.vaults.values():
        found += _vault_rows(vault, "MATCH (c)-[m:MENTIONED_IN]->(s:Source) WHERE s.name = $sid AND m.copy_state = 'truncated' "
                                    "RETURN labels(c)[0] AS label, m.line_start AS line", {"sid": index_sid})
    assert sorted(r["line"] for r in found) == [3, 3, 3, 4, 5, 6]
    assert {r["label"] for r in found} == {"Rule", "Memory"}
    always = _vault_rows(space.vaults["global"], "MATCH (s:Source) WHERE s.name = $sid RETURN s.read_mode AS mode", {"sid": index_sid})
    assert always == [{"mode": "always"}]


def test_index_cut_by_lines_and_by_bytes() -> None:
    def index(text: str) -> notes_mod.Note:
        note = notes_mod.Note(memory="m", agent="claude", memory_kind="claude-memory", relpath="MEMORY.md", path=Path("MEMORY.md"), sid="s-000000000000")
        note.text = text
        return note

    assert build_mod.index_cut(index("".join(f"- linha {i}\n" for i in range(250)))) == 200
    assert build_mod.index_cut(index(("x" * 300 + "\n") * 100)) == 83  # 83 lines of 301 bytes fit in 25,000
    assert build_mod.index_cut(index("a\nb\n")) == 2


# --- the frozen copy and the origin ------------------------------------------------------------


def test_freeze_checks_hashes_and_leaves_the_origin_untouched(space: Space) -> None:
    origin = [space.root / "memoria", space.root / "memoria-codex"]
    before = _snapshot(*origin)
    assert main(space.args("--freeze", "--load", "--prove")) == 0
    assert _snapshot(*origin) == before  # byte for byte, and not even touched

    folder = space.out / "memoria-congelada" / TODAY
    manifest = json.loads((folder / "manifesto.json").read_text(encoding="utf-8"))
    files = {(f["memory"], f["relpath"]): f for f in manifest["files"]}
    expected = {("mem-claude", k) for k in MEMORY if not k.startswith("segredos/")} | {("mem-codex", k) for k in CODEX if not k.startswith("segredos/")}
    assert set(files) == expected
    for (memory, relpath), item in files.items():
        copy = folder / item["copy"]
        original = (space.root / ("memoria" if memory == "mem-claude" else "memoria-codex") / relpath).read_bytes()
        assert copy.read_bytes() == original
        assert item["sha256"] == hashlib.sha256(original).hexdigest() and item["bytes"] == len(original)
    assert not (folder / "mem-claude" / "segredos").exists()
    freeze = space.report()["freeze"]
    assert (freeze["reused"], freeze["files"], freeze["verified"], freeze["mismatches"]) == (False, len(expected), len(expected), [])

    # the same notes again: the same folder, reused
    assert main(space.args("--freeze")) == 0
    assert space.report()["freeze"]["reused"] is True

    # a note changed: a new folder; the earlier copy stays as it was
    earlier = (folder / "mem-claude" / "nota-solta.md").read_bytes()
    (space.root / "memoria" / "nota-solta.md").write_bytes("# Lista de compras\n\nComprar café, pão e leite.\n".encode("utf-8"))
    assert main(space.args("--freeze", "--prove")) == 0
    assert space.report()["freeze"]["folder"] == f"memoria-congelada/{TODAY}-2"
    assert (folder / "mem-claude" / "nota-solta.md").read_bytes() == earlier
    assert space.rows()["mem-claude/nota-solta.md"]["target_ref"] == f"memoria-congelada/{TODAY}-2/mem-claude/nota-solta.md"


def test_frozen_copy_detects_a_bad_copy(space: Space, monkeypatch: pytest.MonkeyPatch) -> None:
    from lastro.consolidate import freeze as freeze_mod

    real = freeze_mod._sha
    monkeypatch.setattr(freeze_mod, "_sha", lambda path: "f" * 64 if path.name == "nota-solta.md" else real(path))
    assert main(space.args("--freeze")) == 1
    assert space.report()["freeze"]["mismatches"] == ["mem-claude/nota-solta.md"]


def test_secret_folders_are_never_listed_nor_opened(space: Space, secret_guard: list[str]) -> None:
    assert main(space.args("--freeze", "--load", "--prove")) == 0
    assert secret_guard == []
    assert not any("segredos" in path for path in space.rows())
    walked = space.report()["memories"]
    assert walked["mem-claude"]["pruned_folders"] == 1  # excluded in the workspace
    assert walked["mem-codex"]["pruned_folders"] == 1  # not excluded there, never entered all the same


def test_output_inside_a_memory_is_refused(space: Space) -> None:
    assert main(space.args(out=space.root / "memoria" / "saida")) == 1
    assert not (space.root / "memoria" / "saida").exists()


# --- routing ---------------------------------------------------------------------------------


def make_note(relpath: str, text: str, memory: str = "mem-claude", kind: str = "claude-memory", catalog: bool = False) -> notes_mod.Note:
    note = notes_mod.Note(memory=memory, agent="claude", memory_kind=kind, relpath=relpath, path=Path(relpath),
                          sid=source_id(memory, relpath), catalog_only=catalog)
    note.text = text
    note.mtime = "2026-12-01T00:00:00Z"
    notes_mod.parse_into(note)
    return note


def fm(kind: str, description: str = "", body: str = "Texto.\n", modified: str | None = None) -> str:
    extra = f"  modified: {modified}T00:00:00.000Z\n" if modified else ""
    return f"---\nname: x\ndescription: {description}\nmetadata:\n  type: {kind}\n{extra}---\n\n{body}"


CONFIG = route_mod.RoutingConfig(
    keywords={
        "norte": tuple(route_mod._keyword(k, "t") for k in ("farol*", "relatorio semanal")),
        "sul": tuple(route_mod._keyword(k, "t") for k in ("ancora",)),
        "global": tuple(route_mod._keyword(k, "t") for k in ("git",)),
    },
    memories={"mem-codex": "sul"},
)


@pytest.mark.parametrize(("relpath", "text", "readers", "card", "config", "expected"), [
    ("feedback-ancora.md", fm("feedback"), {}, None, CONFIG, ("sul", "keywords")),
    ("faroleiro.md", fm("feedback"), {}, None, CONFIG, ("norte", "keywords")),  # farol* takes every word that starts so
    ("nota.md", fm("feedback", "O relatório semanal sai na segunda"), {}, None, CONFIG, ("norte", "keywords")),
    ("nota.md", fm("feedback", "O relatório sai na segunda"), {}, None, CONFIG, ("ambiguous", "none")),  # one word of two
    ("nota.md", fm("user"), {"norte": 2, "global": 1}, None, CONFIG, ("norte", "readers")),
    ("nota.md", fm("user"), {"norte": 1, "sul": 1}, "sul", CONFIG, ("sul", "cards")),
    ("nota.md", fm("user"), {"ambiguous": 3}, None, CONFIG, ("ambiguous", "none")),
    ("farol-ancora.md", fm("feedback"), {"sul": 1}, None, CONFIG, ("sul", "readers")),  # a tie of keywords goes to the readers
    ("farol-ancora.md", fm("feedback"), {}, None, CONFIG, ("ambiguous", "none")),
    ("farol-ancora.md", fm("feedback"), {}, None,
     route_mod.RoutingConfig(keywords=CONFIG.keywords, tie_break=("sul", "norte")), ("sul", "tie_break")),
    ("nota.md", fm("feedback"), {}, None, route_mod.RoutingConfig(), ("ambiguous", "none")),
])
def test_routing_cases(relpath: str, text: str, readers: dict[str, int], card: str | None, config: route_mod.RoutingConfig,
                       expected: tuple[str, str]) -> None:
    from collections import Counter

    routed = route_mod.route_note(make_note(relpath, text), config, Counter(readers), card)
    assert (routed.notebook, routed.method) == expected


def test_routing_by_memory_and_first_heading() -> None:
    from collections import Counter

    codex = make_note("raw_memories.md", "# Memórias\n\nTexto solto.\n", memory="mem-codex", kind="codex-memory")
    assert (route_mod.route_note(codex, CONFIG, Counter(), None).method) == "memory"
    titled = make_note("task.md", "# Plano do farol\n\n- [ ] passo um\n", memory="mem-agy", kind="agy-brain")
    assert titled.title == "Plano do farol"
    assert route_mod.route_note(titled, CONFIG, Counter(), None).notebook == "norte"


def test_routing_file_is_checked(tmp_path: Path) -> None:
    path = tmp_path / "roteamento.yaml"
    assert route_mod.load_config(path, {"norte"}, {"m"}) == route_mod.RoutingConfig()  # missing: readers alone
    for data, words in (
        ({"lastro_routing": 2}, "lastro_routing must be 1"),
        ({"lastro_routing": 1, "notebooks": {"leste": ["x"]}}, "not a notebook"),
        ({"lastro_routing": 1, "notebooks": {"norte": ["***"]}}, "no letters"),
        ({"lastro_routing": 1, "tie_break": ["leste"]}, "tie_break"),
        ({"lastro_routing": 1, "memories": {"outra": "norte"}}, "not an agent memory"),
        ({"lastro_routing": 1, "memories": {"m": "leste"}}, "not a notebook"),
    ):
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(ConsolidateError, match=words):
            route_mod.load_config(path, {"norte"}, {"m"})


# --- classification ----------------------------------------------------------------------------


@pytest.mark.parametrize(("relpath", "text", "catalog", "label"), [
    ("a.md", fm("feedback"), False, "Rule"),
    ("a.md", fm("project", body="Decidimos em 10/11/2026 trocar o servidor.\n", modified="2026-11-12"), False, "Decision"),
    ("a.md", fm("project", body="Decidimos trocar o servidor um dia.\n"), False, "State"),  # a choice with no date
    ("a.md", fm("project", body="Estado em 10/11/2026: servidor no ar.\n", modified="2026-11-12"), False, "State"),
    ("a.md", fm("reference"), False, "Reference"),
    ("a.md", fm("user"), False, "Memory"),
    ("a.md", fm("case_history"), False, "Memory"),
    ("a.md", "Sem frontmatter nenhum.\n", False, "Memory"),
    ("MEMORY.md", "# Índice\n", False, None),
    ("ext/a.md", fm("feedback"), True, None),
])
def test_classification(relpath: str, text: str, catalog: bool, label: str | None) -> None:
    assert rec.classify(make_note(relpath, text, catalog=catalog)) == label


def test_dates_lead_and_owner_words() -> None:
    note = make_note("project-x-15jul.md", fm("project", body="## Contexto\n\nEm 03/12 ficou combinado.\n\nPrazo 20/12/2026.\n", modified="2026-12-05"))
    assert note.lead == "Em 03/12 ficou combinado." and note.lead_line == 11
    assert note.text_dates == ["2026-07-15", "2026-12-03", "2026-12-20"]
    assert notes_mod.note_date(note) == "2026-12-03"  # a deadline after the note was written is not its date
    said = make_note("a.md", fm("feedback", body='Regra.\n\nO dono disse: "nada de parágrafos longos aqui".\n'))
    assert notes_mod.owner_words(said, ("dono",)) and notes_mod.owner_words(said, ())
    assert not notes_mod.owner_words(said, ("outra pessoa",))
    assert not notes_mod.owner_words(make_note("b.md", fm("feedback", body='Usar "Short" no título.\n')), ())


# --- reconciliation, case by case -----------------------------------------------------------------


def canon(label: str, name: str, quote: str, date: str | None = None, in_notebook: bool = True, status: str = "active",
          sources: set[str] | None = None) -> rec.Canon:
    return rec.Canon(label=label, name=name, quote=quote, status=status, date=date, in_notebook=in_notebook,
                     sources=sources or {"s-notebook"}, authority="owner_quote", read_mode="always", path="n/regras.md", line=3)


def test_reconcile_unit_cases() -> None:
    rule = make_note("feedback-a.md", fm("feedback", body="O relatório do farol nunca sai sem revisão.\n"))
    same_text = canon("Rule", "r1", "O relatório do farol nunca sai sem revisão.")
    assert rec.reconcile(rule, "Rule", [same_text], None, False).situation == "copy_of"
    short = canon("Rule", "r2", "Sem revisão.")  # too short to call the note its copy
    assert rec.reconcile(rule, "Rule", [short], None, False).situation == "mapped"
    only_memory = canon("Rule", "r3", "O relatório do farol nunca sai sem revisão.", in_notebook=False, sources={rule.sid})
    out = rec.reconcile(rule, "Rule", [only_memory], None, False)
    assert (out.situation, out.target, out.reuse.name) == ("mapped", None, "r3")  # not canonical, but reused
    unrelated = canon("Rule", "r4", "Nunca publicar fotos de clientes sem autorização escrita.")
    assert rec.reconcile(rule, "Rule", [unrelated], None, False).queue is None  # a negation alone is no conflict
    against = canon("Rule", "r5", "O relatório do farol sai sem revisão quando o prazo aperta.")
    assert rec.reconcile(rule, "Rule", [against], None, False).queue == "conflict"
    archived = canon("Rule", "r6", "O relatório do farol sai sem revisão quando o prazo aperta.", status="archived")
    assert rec.reconcile(rule, "Rule", [archived], None, False).queue is None  # out of force: nothing to contradict

    newer = make_note("feedback-b.md", fm("feedback", body="Resumos sempre em tópicos curtos e numerados.\n"))
    older = canon("Rule", "r7", "Resumos sempre em parágrafos curtos e numerados.", "2026-10-01")
    assert rec.reconcile(newer, "Rule", [older], "2026-12-01", True).queue == "newer_memory"
    assert rec.reconcile(newer, "Rule", [older], "2026-12-01", False).queue is None  # no owner's words
    assert rec.reconcile(newer, "Rule", [older], "2026-09-01", True).queue is None  # not newer

    state = make_note("project-c.md", fm("project", body="Estado em 01/11/2026: lançamento do farol previsto para dezembro.\n"))
    later = canon("State", "s1", "Estado em 20/11/2026: lançamento do farol adiado para janeiro.", "2026-11-20")
    assert rec.reconcile(state, "State", [later], "2026-11-01", False).situation == "stale_state"
    assert rec.reconcile(state, "State", [later], "2026-11-25", False).situation != "stale_state"
    assert rec.reconcile(state, "State", [later], None, False).situation != "stale_state"  # an undated state is never stale


# --- the three accounts ----------------------------------------------------------------------------


def test_the_three_accounts_close_and_each_one_fails(space: Space) -> None:
    assert main(space.args("--freeze")) == 0
    ws = load_workspace(space.workspace)
    assert prove.check(space.out, ws)["ok"]

    # 3: a sentence goes missing from a kept text
    plan_file = space.out / "plano.jsonl"
    original = plan_file.read_text(encoding="utf-8")
    lines = []
    for line in original.splitlines():
        item = json.loads(line)
        if item["kind"] == "node" and item["name"].startswith("texto-feedback-farol-revisao"):
            item["props"]["original_text"] = item["props"]["original_text"].replace("pedir revisão antes de mandar.", "")
        lines.append(json.dumps(item, ensure_ascii=False))
    plan_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    proof = prove.check(space.out, ws)
    assert not proof["ok"] and proof["notes_equal_rows"]["ok"] and proof["every_row_has_destination"]["ok"]
    assert not proof["every_sentence_kept"]["ok"]
    assert proof["every_sentence_kept"]["missing"][0]["path"] == "mem-claude/feedback-farol-revisao.md"
    assert proof["every_sentence_kept"]["missing"][0]["sentence"] == normalize_text("**How to apply:** pedir revisão antes de mandar.")
    plan_file.write_text(original, encoding="utf-8")

    # 1: a row goes missing from the ledger
    ledger = space.out / "cobertura.csv"
    text = ledger.read_text(encoding="utf-8")
    ledger.write_text("\n".join(line for line in text.splitlines() if "nota-solta" not in line) + "\n", encoding="utf-8")
    proof = prove.check(space.out, ws)
    assert not proof["notes_equal_rows"]["ok"] and proof["notes_equal_rows"]["missing"] == ["mem-claude/nota-solta.md"]
    ledger.write_text(text, encoding="utf-8")

    # 2: a destination node goes missing from the plan
    plan_file.write_text("\n".join(l for l in original.splitlines() if '"kind": "node"' not in l or "Decision" not in l) + "\n", encoding="utf-8")
    proof = prove.check(space.out, ws)
    assert not proof["every_row_has_destination"]["ok"]
    assert any(f["path"] == "mem-claude/project-ancora-servidor.md" for f in proof["every_row_has_destination"]["failed"])
    plan_file.write_text(original, encoding="utf-8")
    assert prove.check(space.out, ws)["ok"]


def test_prove_fails_the_command_when_archived_notes_have_no_frozen_copy(space: Space) -> None:
    fresh = space.root / "outra-saida"
    fresh.mkdir()
    (fresh / route_mod.ROUTING_FILE).write_text(json.dumps(ROUTING), encoding="utf-8")
    assert main(space.args("--prove", out=fresh)) == 1  # no --freeze: the ambiguous and the third-party note keep no text
    proof = json.loads((fresh / "prova.json").read_text(encoding="utf-8"))
    failed = {f["path"] for f in proof["every_row_has_destination"]["failed"]}
    assert failed == {"mem-claude/nota-solta.md", "mem-codex/extensoes/leia.md"}
    assert proof["notes_equal_rows"]["ok"]
    assert main(space.args("--freeze", "--prove", out=fresh)) == 0


def test_load_needs_the_vaults(space: Space) -> None:
    args = [a for a in space.args("--load") if a != "--vaults-from-workspace"]
    assert main(args) == 1


def test_build_without_vaults_maps_and_archives(space: Space) -> None:
    """With no vault named, nothing is reconciled and every routed note has nowhere to go: archived."""
    args = [a for a in space.args("--freeze", "--prove") if a != "--vaults-from-workspace"]
    assert main(args) == 0
    rows = space.rows()
    assert {r["situation"] for r in rows.values()} == {"archived"}
    assert all(r["target_ref"].startswith("memoria-congelada/") for r in rows.values())
