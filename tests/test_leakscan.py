"""The leak scanner, and the commit hooks that run it.

Planted secrets are assembled at run time, so this file never contains a
string the scanner would flag.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("leakscan", REPO / "tools" / "leakscan.py")
leakscan = importlib.util.module_from_spec(spec)
sys.modules["leakscan"] = leakscan  # dataclasses look the module up while it is being loaded
spec.loader.exec_module(leakscan)

FAKE_KEY = "sk-" + "ant-" + "api03-" + "A1b2C3d4" * 5
FAKE_TOKEN = "gh" + "p_" + "0123456789abcdefghijABCDEFGHIJ012345"
HOME_PATH = "C:" + "\\Users\\" + "Some Person" + "\\Documents\\notes.txt"
OTHER_MAIL = "someone" + "@" + "private-mail.dev"


def rules_hit(text: str, deny=()) -> set[str]:
    return {finding.rule for finding in leakscan.inspect(leakscan.Unit("file.txt", 1, text), list(deny))}


def test_secrets_paths_and_foreign_mail_are_flagged():
    assert "anthropic-key" in rules_hit(f"key = {FAKE_KEY}")
    assert "github-token" in rules_hit(f"token: {FAKE_TOKEN}")
    assert "private-key" in rules_hit("-----BEGIN " + "RSA PRIVATE KEY-----")
    assert "windows-home" in rules_hit(f"opened {HOME_PATH}")
    assert "windows-home" in rules_hit("C:" + "/Users/" + "someone/x")
    assert "msys-home" in rules_hit("/c/" + "Users/" + "someone/x")
    assert "posix-home" in rules_hit("see /home/" + "someone/.config")
    assert "email" in rules_hit(f"write to {OTHER_MAIL}")


def test_ordinary_text_passes():
    for text in (
        "Flavio Cesar <inzsuporte@gmail.com>",
        "Co-Authored-By: Claude <noreply@anthropic.com>",
        "pnpm@9.12.0 and actions/checkout@v4",
        "C:\\Users\\<you>\\project and /home/user/project and ~/.claude",
        "a Windows path such as C:\\Users\\...\\Photos",  # an ellipsis names nobody
        "@pytest.mark.slow",
        "https://example.com/home/page and git@github.com:owner/repo.git",
        "token = load_token()",
    ):
        assert rules_hit(text) == set(), text


def test_private_terms_match_whole_words_ignoring_case_and_accents(tmp_path):
    listing = tmp_path / "deny.txt"
    listing.write_text("# private\nAcme Indústria\nzed\nre:ticket-\\d{4}\n", encoding="utf-8")
    deny = leakscan.load_denylist(str(listing))
    assert len(deny) == 3
    assert rules_hit("contract with ACME INDUSTRIA signed", deny) == {"denylist line 2"}
    assert rules_hit("the zed editor", deny) == {"denylist line 3"}
    assert rules_hit("zedboard and organized", deny) == set()
    assert rules_hit("see TICKET-1234", deny) == {"denylist line 4"}


def test_findings_never_repeat_the_match():
    finding = next(leakscan.inspect(leakscan.Unit("f", 3, FAKE_KEY), []))
    assert FAKE_KEY not in finding.render() and "f:3" in finding.render()


def git(cwd, *args, env=None, check=True):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if check:
        assert done.returncode == 0, done.stdout + done.stderr
    return done


@pytest.fixture
def repo(tmp_path):
    """A throwaway repository with this project's scanner and hooks installed."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = tmp_path / "repo"
    (root / "tools" / "hooks").mkdir(parents=True)
    shutil.copy(REPO / "tools" / "leakscan.py", root / "tools" / "leakscan.py")
    for hook in ("pre-commit", "commit-msg"):
        shutil.copy(REPO / "tools" / "hooks" / hook, root / "tools" / "hooks" / hook)
        os.chmod(root / "tools" / "hooks" / hook, 0o755)
    listing = tmp_path / "deny.txt"
    listing.write_text("Acme Rockets\n", encoding="utf-8")
    env = {**os.environ, "LASTRO_DENYLIST": str(listing)}
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "Flavio Cesar")
    git(root, "config", "user.email", "inzsuporte@gmail.com")
    git(root, "config", "core.autocrlf", "false")
    git(root, "config", "core.hooksPath", "tools/hooks")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "scanner and hooks", env=env)
    return root, env


def test_the_hook_refuses_a_private_term(repo):
    root, env = repo
    (root / "notes.md").write_text("Meeting with acme rockets on Monday.\n", encoding="utf-8")
    git(root, "add", "notes.md")
    refused = git(root, "commit", "-m", "add notes", env=env, check=False)
    assert refused.returncode != 0
    assert "denylist line 1" in refused.stdout + refused.stderr
    assert "acme rockets" not in (refused.stdout + refused.stderr).lower()  # the output masks the match
    assert git(root, "log", "--oneline").stdout.count("\n") == 1  # nothing was committed


def test_the_hook_refuses_a_planted_key(repo):
    root, env = repo
    (root / "config.py").write_text(f'API = "{FAKE_KEY}"\n', encoding="utf-8")
    git(root, "add", "config.py")
    refused = git(root, "commit", "-m", "add config", env=env, check=False)
    assert refused.returncode != 0 and "anthropic-key" in refused.stdout + refused.stderr


def test_the_hook_refuses_a_private_term_in_the_commit_message(repo):
    root, env = repo
    (root / "ok.md").write_text("Nothing to see.\n", encoding="utf-8")
    git(root, "add", "ok.md")
    refused = git(root, "commit", "-m", "notes for Acme Rockets", env=env, check=False)
    assert refused.returncode != 0 and "commit message" in refused.stdout + refused.stderr


def test_clean_commits_pass_and_history_scans_clean(repo):
    root, env = repo
    (root / "ok.md").write_text("Nothing to see.\n", encoding="utf-8")
    git(root, "add", "ok.md")
    git(root, "commit", "-q", "-m", "add a clean note", env=env)
    scan = subprocess.run(
        ["python", "tools/leakscan.py", "--history", "--require-denylist"], cwd=root, capture_output=True, text=True, env=env
    )
    assert scan.returncode == 0, scan.stdout + scan.stderr
    assert "clean" in scan.stdout


def test_history_scan_reports_a_commit_by_someone_else(repo):
    root, env = repo
    (root / "ok.md").write_text("Nothing to see.\n", encoding="utf-8")
    git(root, "add", "ok.md")
    git(root, "-c", "user.name=Somebody Else", "-c", "user.email=inzsuporte@gmail.com", "commit", "-q", "-m", "other author", env=env)
    scan = subprocess.run(["python", "tools/leakscan.py", "--history"], cwd=root, capture_output=True, text=True, env=env)
    assert scan.returncode == 1 and "unexpected-author" in scan.stdout
