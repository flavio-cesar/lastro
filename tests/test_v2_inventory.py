"""B1: the deterministic inventory, on a made-up workspace.

Two notebooks (alfa, beta), a global notebook with the instruction files, an
agent memory, a home folder with the agents' own instruction files, a secret
folder that must never be opened, an identical copy, an ambiguous wikilink, a
broken one and a catalog-only file.
"""

from __future__ import annotations

import builtins
import io
import json
import os
import pathlib
from pathlib import Path
from typing import Any

import pytest

from lastro import inventory
from lastro.cli import main
from lastro.guard import GuardError
from lastro.inventory import links as inv_links
from lastro.inventory import scan
from lastro.schema.contracts import source_id, validate
from lastro.schema.profile import ProfileError, load_profile

SKILL = """---
name: orq-alfa
---
# Orquestrador do caderno alfa

Antes de qualquer decisão relevante, ler nesta ordem:

1. `caderno-alfa/00-index.md`
2. [[constituicao]] — a lei
3. Agenda mais recente em `caderno-alfa/agenda/`

Depois disso, siga o pedido.
"""

FILES = {
    "casa/.codex/AGENTS.md": "Responda curto.\n",
    "casa/.gemini/GEMINI.md": "Regras gerais do assistente.\n",
    "area/CLAUDE.md": (
        "# Instruções\n\n## Leia SEMPRE antes de qualquer tarefa\n"
        "1. `regras/aprendizados.md` — o que funciona\n"
        "2. `regras/erros.md` — erros conhecidos\n"
        "   - detalhe aninhado `regras/fora-da-lista.md`\n\n"
        "## Estrutura\n- `regras/fora-da-lista.md` não é leitura obrigatória\n"
    ),
    "area/AGENTS.md": "# Regras do workspace\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `regras/erros.md`\n",
    "area/regras/aprendizados.md": "# Aprendizados\n\nO que funciona. Mais em [[detalhes]].\n",
    "area/regras/detalhes.md": "# Detalhes\n\nSó um arquivo lido sempre aponta para cá.\n",
    "area/regras/erros.md": "# Erros\n\nErros conhecidos.\n",
    "area/regras/fora-da-lista.md": "# Fora\n\nNão é leitura obrigatória.\n",
    "area/regras/ordem.md": "# Ordem\n\nSó o perfil manda ler.\n",
    "area/projeto-grande/codigo.md": "# Fora de qualquer caderno\n",
    "area/.claude/skills/orq-alfa/SKILL.md": SKILL,
    "area/.agents/skills/orq-alfa/SKILL.md": SKILL,
    "area/caderno-alfa/00-index.md": "# Índice\n\n- [[constituicao]]\n- [[nota-solta]]\n- [[foco-e-pendencias|Foco]]\n",
    "area/caderno-alfa/constituicao.md": "# Constituição\n\nRegra: tudo em português.\n\nVer [[00-index#Topo]].\n",
    "area/caderno-alfa/foco-e-pendencias.md": "# Foco\n\nPendência um.\n",
    "area/caderno-alfa/agenda/2026-01-02.md": "# 02/01\n\nRevisei [[pesquisa-a]].\n",
    "area/caderno-alfa/documentos/pesquisa-a.md": "# Pesquisa A\n\nTexto de pesquisa sobre um assunto qualquer, com várias palavras.\n",
    "area/caderno-alfa/documentos/kit/SKILL.md": "# Kit\n\nVeja [guia](references/guia-kit.md).\n",
    "area/caderno-alfa/documentos/kit/references/guia-kit.md": "# Guia do kit\n",
    "area/caderno-alfa/ideias/ideia.md": "# Ideia perto\n",
    "area/caderno-alfa/arquivo/ideia.md": "# Ideia longe\n",
    "area/caderno-alfa/ideias/sub/rascunho.md": "# Rascunho\n\nLigado a [[ideia]].\n",
    "area/caderno-alfa/nota-solta.md": (
        "# Nota solta\n\nQuebrado: [[inexistente]].\n"
        "Relativo: [ver pesquisa](documentos/pesquisa-a.md).\n"
        "Ideia: [[ideia]] (o caderno beta tem uma mais curta, mas o mesmo caderno vence).\n"
        "Outro caderno: [[nota-beta]].\nFoto: ![[foto.png]].\n"
        "Site: [site](https://example.com/pagina.md) e [[https://example.com/outra]].\n\n"
        "```\n[[falso-em-bloco]]\n```\n\nEm linha: `[[falso-em-linha]]`.\n"
    ),
    "area/caderno-alfa/orfa.md": "# Órfã\n\nVeja [[caderno-alfa/ideias/ideia]] e [[sub/rascunho]].\n",
    "area/caderno-alfa/copia.md": "Texto repetido igual nos dois cadernos.\n",
    "area/caderno-alfa/segredos/chave.md": "SEGREDO-NAO-LER alfa\n",
    "area/caderno-alfa/leads/lista.md": "# Lista\n\n- Pessoa A\n- Pessoa B\n",
    "area/caderno-alfa/.obsidian/workspace.md": "ignorado\n",
    "area/caderno-beta/00-index.md": "# Beta\n\n- [[copia-b]]\n",
    "area/caderno-beta/copia-b.md": "Texto repetido igual nos dois cadernos.\n",
    "area/caderno-beta/nota-beta.md": "# Nota beta\n",
    "area/caderno-beta/ideia.md": "# Ideia do outro caderno\n",
    "memoria/MEMORY.md": "# Memória\n\n- [Um](nota-um.md) — primeira\n- [Dois](nota-dois.md) — segunda\n",
    "memoria/nota-um.md": "---\nname: um\n---\nNota um.\n",
    "memoria/nota-dois.md": "Nota dois.\n",
    "memoria/nota-tres.md": "Nota três, sem índice.\n",
    "memoria/segredos/x.md": "SEGREDO-NAO-LER memoria\n",
}

PROFILES = {
    "alfa": {
        "lastro_profile": 1, "notebook": "alfa", "root": "../area/caderno-alfa",
        "extra": [
            {"path": "../area/.claude/skills/orq-alfa/SKILL.md", "layer": "law"},
            {"path": "../area/.agents/skills/orq-alfa/SKILL.md", "layer": "law"},
        ],
        "layers": {
            "law": ["constituicao*.md", "00-index.md"], "state": ["foco-e-pendencias*.md"], "log": ["agenda/**"],
            "plan": ["documentos/*/SKILL.md", "documentos/*/references/**"], "research": ["documentos/**"],
        },
        "read_order": ["@extra/.claude/skills/orq-alfa/SKILL.md", "00-index.md", "constituicao.md", "foco-e-pendencias.md"],
        "exclude": ["**/segredos/**"], "catalog_only": ["**/leads/**"],
    },
    "beta": {
        "lastro_profile": 1, "notebook": "beta", "root": "../area/caderno-beta",
        "layers": {"law": ["00-index.md"]}, "read_order": ["00-index.md"],
    },
    "global": {
        "lastro_profile": 1, "notebook": "global", "root": "../area",
        "include": ["CLAUDE.md", "AGENTS.md", "GEMINI.md", "regras/**/*.md"],
        "extra": [{"path": "../casa/.codex/AGENTS.md", "layer": "law"}, {"path": "../casa/.gemini/GEMINI.md", "layer": "law"}],
        "layers": {"law": ["CLAUDE.md", "AGENTS.md", "GEMINI.md", "regras/*.md"]},
        "read_order": ["CLAUDE.md", "AGENTS.md", "regras/aprendizados.md", "regras/ordem.md"],
        "exclude": ["**/segredos/**"],
    },
}

WORKSPACE = {
    "lastro_workspace": 1,
    "notebooks": [{"name": "alfa", "profile": "perfis/alfa.json"}, {"name": "beta", "profile": "perfis/beta.json"}],
    "global": {"name": "global", "profile": "perfis/global.json"},
    "agent_memory": [{"name": "mem-claude", "agent": "claude", "kind": "claude-memory", "path": "memoria", "exclude": ["segredos/**"]}],
}


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    for relpath, text in FILES.items():
        path = tmp_path / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    for name, data in PROFILES.items():
        path = tmp_path / "perfis" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    path = tmp_path / "workspace.yaml"
    path.write_text(json.dumps(WORKSPACE), encoding="utf-8")
    return path


@pytest.fixture
def secret_guard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Any attempt to open a file under a `segredos/` folder fails the test."""
    touched: list[str] = []

    def guarded(original: Any) -> Any:
        def inner(*args: Any, **kwargs: Any) -> Any:
            target = args[0] if args else kwargs.get("file", "")
            if "segredos" in str(target).replace("\\", "/").split("/"):
                touched.append(str(target))
                raise AssertionError(f"opened a file that must stay closed: {target}")
            return original(*args, **kwargs)

        return inner

    for owner, name in ((pathlib.Path, "read_bytes"), (pathlib.Path, "read_text"), (pathlib.Path, "open"),
                        (builtins, "open"), (io, "open"), (os, "open")):
        monkeypatch.setattr(owner, name, guarded(getattr(owner, name)))
    return touched


def _build(ws: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any], dict[str, Any]]:
    records, chains, summary = inventory.build(*inventory.load(ws))
    return {(r["root"], r["relpath"]): r for r in records}, chains, summary


def _id(root: str, relpath: str) -> str:
    return source_id(root, relpath)


def _home(ws: Path, folder: str) -> str:
    profile = load_profile(ws.parent / "perfis" / "global.json")
    return next(x.relpath for x in profile.extra if x.path.parent.name == folder)


def test_records_layers_kinds_and_exclusions(ws: Path, secret_guard: list[str]) -> None:
    by_path, _, summary = _build(ws)
    for record in by_path.values():
        assert validate(record, "source") == [], record["relpath"]
    assert ("alfa", ".obsidian/workspace.md") not in by_path  # ignored folder
    assert not any(r["relpath"].startswith("projeto-grande") for r in by_path.values())  # outside every include
    assert summary["files"] == len(by_path) == 35

    expected = {
        ("alfa", "constituicao.md"): ("T1", "law"), ("alfa", "foco-e-pendencias.md"): ("T1", "state"),
        ("alfa", "00-index.md"): ("T1", "index"), ("alfa", "agenda/2026-01-02.md"): ("T2", "agenda"),
        ("alfa", "documentos/pesquisa-a.md"): ("T3", "research"), ("alfa", "documentos/kit/SKILL.md"): ("T2", "skill"),
        ("alfa", "documentos/kit/references/guia-kit.md"): ("T2", "plan"), ("alfa", "nota-solta.md"): ("T2", "other"),
        ("alfa", "@extra/.claude/skills/orq-alfa/SKILL.md"): ("T1", "skill"), ("global", "CLAUDE.md"): ("T1", "instructions"),
        ("mem-claude", "nota-um.md"): ("T1", "memory"),
    }
    for key, (layer, kind) in expected.items():
        assert (by_path[key]["layer"], by_path[key]["file_kind"]) == (layer, kind), key
    memory = by_path[("mem-claude", "MEMORY.md")]
    assert memory["notebook"] == "ambiguous" and memory["agent_origin"] == "claude"
    assert by_path[("alfa", "constituicao.md")]["notebook"] == "alfa" and by_path[("alfa", "constituicao.md")]["agent_origin"] is None

    catalog = by_path[("alfa", "leads/lista.md")]
    assert catalog["excluded"] == "third_party" and catalog["tokens"] > 0 and catalog["sha256"] != "0" * 64
    for key in (("alfa", "segredos/chave.md"), ("mem-claude", "segredos/x.md")):
        secret = by_path[key]
        assert secret["excluded"] == "secret" and secret["sha256"] == "0" * 64
        assert secret["tokens"] == secret["words"] == 0 and secret["links"] == []
        assert secret["bytes"] == len(FILES[("area/caderno-alfa/" if key[0] == "alfa" else "memoria/") + key[1]].encode("utf-8"))
    assert secret_guard == []
    assert summary["excluded"] == {"secret": 2, "third_party": 1, "binary": 0, "unreadable": 0,
                                   "too_large_unsplittable": 0, "not_markdown": 0}

    pesquisa = by_path[("alfa", "documentos/pesquisa-a.md")]
    text = FILES["area/caderno-alfa/documentos/pesquisa-a.md"]
    assert pesquisa["words"] == len(text.split())
    assert pesquisa["tokens_estimated"] is (scan.load_encoding() is None) and pesquisa["tokens"] > 0
    assert summary["by_layer"]["T1"]["files"] + summary["by_layer"]["T2"]["files"] + summary["by_layer"]["T3"]["files"] == 35


def test_secret_content_never_reaches_the_output(ws: Path, secret_guard: list[str]) -> None:
    out = ws.parent / "saida"
    inventory.run(ws, out)
    assert secret_guard == []
    for name in inventory.FILES:
        assert "SEGREDO-NAO-LER" not in (out / name).read_text(encoding="utf-8")


def test_identical_copies_point_to_the_first_by_id(ws: Path) -> None:
    by_path, _, summary = _build(ws)
    for a, b in ((("alfa", "copia.md"), ("beta", "copia-b.md")),
                 (("alfa", "@extra/.claude/skills/orq-alfa/SKILL.md"), ("alfa", "@extra/.agents/skills/orq-alfa/SKILL.md"))):
        first, second = sorted((by_path[a], by_path[b]), key=lambda r: r["id"])
        assert first["duplicate_of"] is None and second["duplicate_of"] == first["id"]
    assert summary["duplicates"]["copies"] == 2 and summary["duplicates"]["groups"] == 2
    # files never read (the two secrets) share the zero hash but are not copies of each other
    assert by_path[("alfa", "segredos/chave.md")]["duplicate_of"] is None
    assert by_path[("mem-claude", "segredos/x.md")]["duplicate_of"] is None


def test_links_resolve_like_obsidian(ws: Path) -> None:
    by_path, _, summary = _build(ws)
    assert by_path[("alfa", "ideias/sub/rascunho.md")]["links"] == [_id("alfa", "ideias/ideia.md")]  # nearest of two
    assert by_path[("alfa", "orfa.md")]["links"] == [_id("alfa", "ideias/ideia.md"), _id("alfa", "ideias/sub/rascunho.md")]
    # [[ideia]] from the root of alfa: beta's ideia.md is shorter, but the same root wins; then alphabetical
    assert by_path[("alfa", "nota-solta.md")]["links"] == [_id("alfa", "documentos/pesquisa-a.md"), _id("alfa", "arquivo/ideia.md")]
    assert by_path[("alfa", "00-index.md")]["links"] == [
        _id("alfa", "constituicao.md"), _id("alfa", "nota-solta.md"), _id("alfa", "foco-e-pendencias.md")]
    assert by_path[("alfa", "constituicao.md")]["links"] == [_id("alfa", "00-index.md")]
    assert by_path[("alfa", "documentos/kit/SKILL.md")]["links"] == [_id("alfa", "documentos/kit/references/guia-kit.md")]
    assert by_path[("mem-claude", "MEMORY.md")]["links"] == [_id("mem-claude", "nota-um.md"), _id("mem-claude", "nota-dois.md")]
    # [[inexistente]] is the one broken link; [[nota-beta]] lives in another root;
    # the image, the web address and the links written as code are not counted
    assert summary["links"] == {"resolved": summary["links"]["resolved"], "cross_root": 1, "unresolved": 1}
    assert summary["unresolved_links"] == 1


def _labels(chain: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [(e["root"], e["relpath"], e["mode"]) for e in chain["chain"]]


def test_boot_chain_of_each_agent(ws: Path) -> None:
    by_path, chains, summary = _build(ws)
    agents = chains["agents"]
    assert _labels(agents["claude"]) == [
        ("global", "CLAUDE.md", "always"),
        ("global", "regras/aprendizados.md", "always"),
        ("global", "regras/erros.md", "always"),
        ("global", "regras/ordem.md", "always"),  # the global read_order completes CLAUDE.md
        ("mem-claude", "MEMORY.md", "always"),
        ("mem-claude", "nota-um.md", "on_task"),
        ("mem-claude", "nota-dois.md", "on_task"),
        ("alfa", "@extra/.claude/skills/orq-alfa/SKILL.md", "on_task"),
        ("alfa", "00-index.md", "on_task"),
        ("alfa", "constituicao.md", "on_task"),
        ("alfa", "foco-e-pendencias.md", "on_task"),  # the notebook's read_order completes the skill
    ]
    assert _labels(agents["codex"]) == [
        ("global", _home(ws, ".codex"), "always"),
        ("global", "AGENTS.md", "always"),
        ("global", "regras/erros.md", "always"),
        ("global", "regras/aprendizados.md", "always"),
        ("global", "regras/ordem.md", "always"),
        ("alfa", "@extra/.agents/skills/orq-alfa/SKILL.md", "on_task"),
        ("alfa", "00-index.md", "on_task"),
        ("alfa", "constituicao.md", "on_task"),
        ("alfa", "foco-e-pendencias.md", "on_task"),
    ]
    # no GEMINI.md in the workspace; Antigravity also discovers the workspace's .agents/skills,
    # so it reaches the notebook through the same skill as Codex
    assert _labels(agents["antigravity"]) == [
        ("global", _home(ws, ".gemini"), "always"),
        ("alfa", "@extra/.agents/skills/orq-alfa/SKILL.md", "on_task"),
        ("alfa", "00-index.md", "on_task"),
        ("alfa", "constituicao.md", "on_task"),
        ("alfa", "foco-e-pendencias.md", "on_task"),
    ]

    claude = agents["claude"]
    assert [e["order"] for e in claude["chain"]] == list(range(1, 12))
    assert claude["tokens"] == sum(e["tokens"] for e in claude["chain"]) == claude["tokens_always"] + claude["tokens_on_task"]
    assert claude["tokens_always"] == sum(by_path[(e["root"], e["relpath"])]["tokens"] for e in claude["chain"] if e["mode"] == "always")
    assert {"root": "alfa", "from": "@extra/.claude/skills/orq-alfa/SKILL.md", "item": "caderno-alfa/agenda/"} in claude["unresolved"]
    assert summary["boot_chain"]["claude"]["files"] == 11 and summary["boot_chain"]["antigravity"]["files"] == 5


def test_read_modes_and_weight(ws: Path) -> None:
    by_path, _, summary = _build(ws)
    expected = {
        "always": [("global", "CLAUDE.md"), ("global", "AGENTS.md"), ("global", "regras/ordem.md"),
                   ("mem-claude", "MEMORY.md"), ("global", _home(ws, ".gemini"))],
        "on_task": [("mem-claude", "nota-um.md"), ("alfa", "foco-e-pendencias.md"),
                    ("alfa", "@extra/.agents/skills/orq-alfa/SKILL.md"), ("alfa", "documentos/kit/SKILL.md"),
                    ("alfa", "documentos/kit/references/guia-kit.md"),
                    ("global", "regras/detalhes.md")],  # only an always file links to it
        "on_demand": [("alfa", "nota-solta.md"), ("alfa", "documentos/pesquisa-a.md"), ("alfa", "ideias/ideia.md"),
                      ("alfa", "ideias/sub/rascunho.md"), ("alfa", "arquivo/ideia.md"), ("beta", "copia-b.md")],
        "unreached": [("alfa", "orfa.md"), ("global", "regras/fora-da-lista.md"),
                      ("mem-claude", "nota-tres.md"), ("beta", "nota-beta.md"), ("beta", "ideia.md"),
                      ("alfa", "segredos/chave.md"), ("alfa", "agenda/2026-01-02.md")],
    }
    for mode, keys in expected.items():
        for key in keys:
            assert by_path[key]["read_mode"] == mode, key
            assert by_path[key]["weight_class"] == ("daily" if mode in ("always", "on_task") else "heavy"), key
    assert sum(v["files"] for v in summary["by_read_mode"].values()) == 35


def test_two_runs_write_the_same_bytes(ws: Path) -> None:
    first, second = ws.parent / "um", ws.parent / "dois"
    inventory.run(ws, first)
    inventory.run(ws, second)
    for name in inventory.FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name
    lines = (first / "inventory.jsonl").read_text(encoding="utf-8").splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert ids == sorted(ids) and len(ids) == 35


def test_estimate_when_the_tokenizer_is_missing(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scan, "load_encoding", lambda: None)
    by_path, _, summary = _build(ws)
    record = by_path[("alfa", "documentos/pesquisa-a.md")]
    size = len(FILES["area/caderno-alfa/documentos/pesquisa-a.md"].encode("utf-8"))
    assert record["tokens_estimated"] is True and record["tokens"] == -(-size * 10 // 32)
    assert summary["tokens_estimated"] is True and summary["tokenizer"] == scan.ESTIMATE


def test_unreadable_and_binary_files_do_not_stop_the_walk(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (ws.parent / "area/caderno-alfa/binario.md").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\xff\xfe")
    (ws.parent / "area/caderno-alfa/nulo.md").write_bytes("Nota com um byte zero \x00 perdido no meio.\n".encode("utf-8"))
    (ws.parent / "area/caderno-alfa/latin.md").write_bytes("Nota em latin-1: ação.\n".encode("latin-1"))
    original = pathlib.Path.read_bytes

    def refuse(self: Path) -> bytes:
        if self.name == "orfa.md":
            raise PermissionError("locked")
        return original(self)

    monkeypatch.setattr(pathlib.Path, "read_bytes", refuse)
    by_path, _, summary = _build(ws)
    locked = by_path[("alfa", "orfa.md")]
    assert locked["excluded"] == "unreadable" and locked["sha256"] == "0" * 64 and locked["tokens"] == 0
    assert {"problem": "unreadable", "root": "alfa", "relpath": "orfa.md", "error": "PermissionError"} in summary["problems"]
    binary = by_path[("alfa", "binario.md")]
    assert binary["excluded"] == "binary" and binary["tokens"] == 0 and binary["sha256"] != "0" * 64
    # a stray zero byte in valid UTF-8 is still a note; text that is not UTF-8 is read with replacement
    for name, problem in (("nulo.md", "nul_byte"), ("latin.md", "not_utf8")):
        assert by_path[("alfa", name)]["excluded"] is None and by_path[("alfa", name)]["tokens"] > 0
        assert {"problem": problem, "root": "alfa", "relpath": name} in summary["problems"]
    assert by_path[("alfa", "constituicao.md")]["tokens"] > 0 and summary["files"] == 38


def test_read_list_takes_only_the_items_right_below() -> None:
    text = (
        "Intro.\n\nLeia nesta ordem:\n\n1. `a.md`\n   continuação `x.md`\n   - aninhado `y.md`\n\n2. [[b]]\n"
        "Parágrafo que fecha a lista `z.md`.\n- `fora.md`\n"
    )
    items = inv_links.read_list_items(text)
    assert items == ["`a.md`", "[[b]]"]
    assert inv_links.item_refs("`pasta/c.md` e [d](d.md) e `[[e]]`") == [("path", "pasta/c.md"), ("md", "d.md"), ("wiki", "e")]


def test_cli_writes_the_three_files(ws: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = ws.parent / "cli"
    assert main(["inventory", "--workspace", str(ws), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "inventory: 35 files" in printed and "boot chain: claude 11 files" in printed
    assert all((out / name).is_file() for name in inventory.FILES)


def test_output_inside_a_notebook_is_refused(ws: Path) -> None:
    out = ws.parent / "area" / "caderno-alfa" / "saida"
    with pytest.raises(GuardError):
        inventory.run(ws, out)
    assert not out.exists()
    assert main(["inventory", "--workspace", str(ws), "--out", str(out)]) == 1


def test_profile_must_carry_the_name_the_workspace_gives(ws: Path) -> None:
    data = json.loads(ws.read_text(encoding="utf-8"))
    data["notebooks"][1]["name"] = "outro"
    ws.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProfileError, match="listed in the workspace"):
        inventory.load(ws)
    assert main(["inventory", "--workspace", str(ws), "--out", str(ws.parent / "x")]) == 1
