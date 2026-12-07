"""B0: the notebook profile and the workspace file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lastro.schema.profile import ProfileError, load_profile, load_workspace, match_glob


def _write(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


PROFILE = {
    "lastro_profile": 1, "notebook": "demo", "root": "../notes", "language": "pt-BR",
    "layers": {"law": ["constituicao.md", "guia/**"], "state": ["foco-e-pendencias.md"],
               "log": ["agenda/**"], "research": ["documentos/**"]},
    "read_order": ["00-index.md", "constituicao.md"],
    "exclude": ["**/segredos/**"], "catalog_only": ["**/leads/**"],
    "decision_marks": ["Decisão", "REVOGADA"], "date_formats": ["DD/MM/YYYY"],
}


@pytest.mark.parametrize("path, pattern, expected", [
    ("guia/producao.md", "guia/**", True),
    ("guia/sub/x.md", "guia/**", True),
    ("guiax/y.md", "guia/**", False),
    ("documentos/acessos/segredos/a.md", "**/segredos/**", True),
    ("segredos/a.md", "**/segredos/**", True),
    ("Constituicao.md", "constituicao.md", True),
    ("agenda/2026-12-06.md", "agenda/*.md", True),
    ("agenda/2026/12.md", "agenda/*.md", False),
    ("a\\b.md", "a/*.md", True),
])
def test_glob(path: str, pattern: str, expected: bool) -> None:
    assert match_glob(path, pattern) is expected


def test_profile_layers_tiers_and_exclusions(tmp_path: Path) -> None:
    profile = load_profile(_write(tmp_path / "profiles" / "demo.lastro.yaml", PROFILE))
    assert profile.root == (tmp_path / "notes").resolve()
    assert profile.layer_of("constituicao.md") == "law" and profile.tier_of("constituicao.md") == "T1"
    assert profile.tier_of("foco-e-pendencias.md") == "T1"
    assert profile.tier_of("agenda/2026-12-06.md") == "T2"
    assert profile.layer_of("ideias-soltas.md") == "loose" and profile.tier_of("ideias-soltas.md") == "T2"
    assert profile.tier_of("documentos/pesquisa/x.md") == "T3"
    assert profile.is_excluded("documentos/segredos/token.md")
    assert profile.is_catalog_only("documentos/leads/lista.md")
    assert not profile.is_excluded("constituicao.md")


@pytest.mark.parametrize("change, message", [
    ({"lastro_profile": 2}, "lastro_profile must be 1"),
    ({"notebook": "My Notes"}, "lowercase slug"),
    ({"root": ""}, "root is missing"),
    ({"layers": {"laws": ["x"]}}, "unknown layer"),
    ({"exclude": "segredos"}, "exclude must be a list"),
])
def test_bad_profiles_say_what_is_wrong(tmp_path: Path, change: dict, message: str) -> None:
    with pytest.raises(ProfileError, match=message):
        load_profile(_write(tmp_path / "p.json", {**PROFILE, **change}))


def test_workspace(tmp_path: Path) -> None:
    _write(tmp_path / "profiles" / "demo.lastro.yaml", PROFILE)
    ws_path = _write(tmp_path / "workspace.yaml", {
        "lastro_workspace": 1,
        "notebooks": [{"name": "demo", "profile": "profiles/demo.lastro.yaml", "vault": "vaults/demo"}],
        "global": {"name": "global", "profile": "profiles/demo.lastro.yaml"},
        "agent_memory": [{"agent": "claude", "kind": "claude-memory", "path": "mem"}],
    })
    ws = load_workspace(ws_path)
    assert [n.name for n in ws.all_notebooks()] == ["demo", "global"]
    assert ws.notebooks[0].vault == (tmp_path / "vaults" / "demo").resolve()
    assert ws.agent_memory[0].path == (tmp_path / "mem").resolve()


def test_workspace_refuses_repeated_names_and_unknown_memory(tmp_path: Path) -> None:
    entry = {"name": "demo", "profile": "p.yaml"}
    with pytest.raises(ProfileError, match="repeats"):
        load_workspace(_write(tmp_path / "a.json", {"lastro_workspace": 1, "notebooks": [entry, entry]}))
    with pytest.raises(ProfileError, match="kind must be one of"):
        load_workspace(_write(tmp_path / "b.json", {"lastro_workspace": 1, "notebooks": [entry],
                                                     "agent_memory": [{"kind": "notes", "path": "x"}]}))


def test_include_and_extra_files(tmp_path: Path) -> None:
    data = {**PROFILE, "include": ["**/*.md"], "extra": [
        {"path": "../agents/.claude/skills/orq/SKILL.md", "layer": "law"},
        {"path": "../agents/.agents/skills/orq/SKILL.md"},
    ]}
    profile = load_profile(_write(tmp_path / "profiles" / "demo.lastro.yaml", data))
    assert profile.includes("agenda/x.md") and not profile.includes("img/x.png")
    names = [e.relpath for e in profile.extra]
    assert names == ["@extra/.claude/skills/orq/SKILL.md", "@extra/.agents/skills/orq/SKILL.md"]
    assert profile.extra[0].path == (tmp_path / "agents/.claude/skills/orq/SKILL.md").resolve()
    assert all(profile.tier_of(n) == "T1" for n in names)
    with pytest.raises(ProfileError, match="unknown layer"):
        load_profile(_write(tmp_path / "bad.json", {**PROFILE, "extra": [{"path": "x.md", "layer": "rules"}]}))


def test_extra_files_under_home_never_carry_the_user_name(tmp_path: Path) -> None:
    from lastro.schema.profile import extra_relpath

    home = tmp_path / "Users" / "Someone Private"
    assert extra_relpath(home / ".codex" / "AGENTS.md", home) == "@extra/~/.codex/AGENTS.md"
    deep = home / "Documents" / "work" / "ws" / ".claude" / "skills" / "orq" / "SKILL.md"
    assert extra_relpath(deep, home) == "@extra/.claude/skills/orq/SKILL.md"
    outside = tmp_path / "elsewhere" / "a" / "b" / "c" / "d.md"
    assert extra_relpath(outside, home) == "@extra/a/b/c/d.md"
    assert "Someone Private" not in extra_relpath(home / "x.md", home)


def test_yaml_profiles_load_when_pyyaml_is_there(tmp_path: Path) -> None:
    pytest.importorskip("yaml")
    path = tmp_path / "demo.lastro.yaml"
    path.write_text(
        "lastro_profile: 1\nnotebook: demo\nroot: .\nlayers:\n  law: [constituicao.md]\n", encoding="utf-8"
    )
    assert load_profile(path).layer_of("constituicao.md") == "law"
