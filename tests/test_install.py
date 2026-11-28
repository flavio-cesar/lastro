"""`lastro install` wires an agent inside one project folder, and `lastro uninstall` takes it out again."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO
from lastro import install
from lastro.guard import GuardError

SANDBOX = REPO / "sandbox" / "workstation"
WIRED = (
    ".claude/hooks/lastro_hook.py", ".claude/settings.json", ".mcp.json", "CLAUDE.md",
    "AGENTS.md",
    ".agents/hooks/lastro_hook.py", ".agents/hooks.json", ".agents/mcp_config.json", "GEMINI.md",
)


def files(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()}


def test_the_example_project_is_wired_exactly_as_install_would_wire_it(tmp_path):
    install.install(tmp_path, python="python")
    fresh = files(tmp_path)
    assert sorted(fresh) == sorted(WIRED)
    committed = files(SANDBOX)
    for name in WIRED:
        assert committed[name] == fresh[name], name


def test_the_installed_hook_is_the_packaged_hook(tmp_path):
    install.install(tmp_path)
    packaged = (REPO / "src" / "lastro" / "hook.py").read_bytes()
    assert (tmp_path / ".claude" / "hooks" / "lastro_hook.py").read_bytes() == packaged
    assert (tmp_path / ".agents" / "hooks" / "lastro_hook.py").read_bytes() == packaged


def test_installing_twice_changes_nothing(tmp_path):
    install.install(tmp_path, python="python")
    first = files(tmp_path)
    install.install(tmp_path, python="python")
    assert files(tmp_path) == first


def test_what_the_project_already_had_is_kept_and_survives_uninstall(tmp_path):
    (tmp_path / ".claude").mkdir()
    settings = {
        "permissions": {"allow": ["Bash(npm test)"]},
        "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "python lint.py"}]}]},
    }
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {"docs": {"type": "http", "url": "http://127.0.0.1:9/mcp"}}}), encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("# House rules\n\nRun the tests.\n", encoding="utf-8")

    install.install(tmp_path, ["claude-code"], python="python3")
    merged = json.loads((tmp_path / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert merged["permissions"] == settings["permissions"]
    assert len(merged["hooks"]["PreToolUse"]) == 2 and merged["hooks"]["PreToolUse"][0]["matcher"] == "Edit"
    assert merged["hooks"]["SessionStart"][0]["hooks"][0]["command"] == "python3 -I .claude/hooks/lastro_hook.py"
    assert set(json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]) == {"docs", "lastro"}
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# House rules") and install.START in text and "rules_for" in text
    assert not (tmp_path / "AGENTS.md").exists() and not (tmp_path / ".agents").exists()

    done = install.uninstall(tmp_path)
    assert len(done["claude-code"]) == 4 and done["codex"] == [] and done["agy"] == []
    assert json.loads((tmp_path / ".claude" / "settings.json").read_text(encoding="utf-8")) == settings
    assert json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"] == {"docs": {"type": "http", "url": "http://127.0.0.1:9/mcp"}}
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == "# House rules\n\nRun the tests.\n"
    assert not (tmp_path / ".claude" / "hooks" / "lastro_hook.py").exists()


def test_uninstall_removes_the_files_that_held_only_lastro(tmp_path):
    install.install(tmp_path)
    install.uninstall(tmp_path)
    left = files(tmp_path)
    assert not [name for name in left if name.endswith((".md", ".py"))]
    for name, data in left.items():
        assert b"lastro" not in data, name


def test_nothing_is_ever_written_to_a_home_or_agent_configuration_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    with pytest.raises(GuardError, match="only installs into a project folder"):
        install.install(tmp_path)
    for name in (".claude", ".codex", ".gemini"):
        (tmp_path / name).mkdir()
        with pytest.raises(GuardError, match="only installs into a project folder"):
            install.install(tmp_path / name)
    with pytest.raises(GuardError, match="not a folder"):
        install.install(tmp_path / "missing")
    (tmp_path / "project").mkdir()
    with pytest.raises(GuardError, match="not an agent"):
        install.install(tmp_path / "project", ["cursor"])
    assert files(tmp_path) == {}


def test_a_broken_settings_file_is_reported_and_left_alone(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(GuardError, match="not valid JSON"):
        install.install(tmp_path, ["claude-code"])
    assert (tmp_path / ".claude" / "settings.json").read_text(encoding="utf-8") == "{not json"


def test_the_command_line_installs_and_uninstalls(tmp_path):
    def run(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-m", "lastro", *arguments], capture_output=True, text=True, encoding="utf-8", timeout=120)

    done = run("install", str(tmp_path), "--agent", "codex")
    assert done.returncode == 0, done.stderr
    assert "mcp_servers.lastro.url" in done.stdout and (tmp_path / "AGENTS.md").is_file()
    assert sorted(files(tmp_path)) == ["AGENTS.md"]
    gone = run("uninstall", str(tmp_path))
    assert gone.returncode == 0 and "took the Lastro line out of AGENTS.md" in gone.stdout
    assert files(tmp_path) == {}
