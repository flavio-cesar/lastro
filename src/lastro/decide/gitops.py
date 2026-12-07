"""The few git commands `apply` needs, through the `git` command line. No library.

Every command runs in the folder of the file, with the file name as the
pathspec, and with `--no-optional-locks`, so the checks of a dry run never
write to the repository (not even the index refresh `git status` may do).

A commit names only the file of the item (`git commit --only -- <file>`):
whatever else is staged stays staged and out of it. The author is the one the
repository is configured with: the environment variables that would override
it (GIT_AUTHOR_*, GIT_COMMITTER_*) are dropped for the commit, and the message
is the one `apply` writes, with no trailer.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_DROPPED = (
    "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE",
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
)


class GitError(RuntimeError):
    """A git command failed. The message is git's first line."""


def _env() -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key not in _DROPPED}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.quotepath=off", *args], cwd=str(cwd),
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env(), timeout=120,
        )
    except FileNotFoundError as exc:
        raise GitError("git is not installed or not on the PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {' '.join(args[:1])} took too long") from exc


def _first_line(proc: subprocess.CompletedProcess[str]) -> str:
    text = (proc.stderr or proc.stdout or "").strip()
    return text.splitlines()[0] if text else f"git ended with code {proc.returncode}"


def _has_git_folder(path: Path) -> bool:
    return any((folder / ".git").exists() for folder in [path, *path.parents])


def repository(path: Path) -> Path | None:
    """The top folder of the git repository that holds the file, or None when there is none."""
    folder = path.parent
    try:
        proc = run(["rev-parse", "--show-toplevel"], folder)
    except GitError:
        if _has_git_folder(folder):
            raise
        return None
    if proc.returncode != 0:
        return None
    return Path(proc.stdout.strip())


def tracked(path: Path) -> bool:
    return run(["ls-files", "--error-unmatch", "--", path.name], path.parent).returncode == 0


def dirty(path: Path) -> bool:
    """The file has changes git has not committed (in the work tree or staged)."""
    proc = run(["status", "--porcelain", "--untracked-files=no", "--", path.name], path.parent)
    if proc.returncode != 0:
        raise GitError(_first_line(proc))
    return bool(proc.stdout.strip())


def commit(path: Path, message: str) -> str:
    """Commit this file alone with this message; returns the new commit's hash."""
    proc = run(["commit", "--only", "--quiet", "-m", message, "--", path.name], path.parent)
    if proc.returncode != 0:
        raise GitError(_first_line(proc))
    head = run(["rev-parse", "HEAD"], path.parent)
    if head.returncode != 0:
        raise GitError(_first_line(head))
    return head.stdout.strip()
