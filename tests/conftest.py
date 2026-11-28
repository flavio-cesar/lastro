"""Shared fixtures. Every test works on a private copy of a vault, never on the ones in the repository."""

from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path

import pytest

from lastro.demo import copy_vault
from lastro.store import Store

REPO = Path(__file__).resolve().parents[1]
STARTER = REPO / "examples" / "starter-vault"  # five generic rules: what most tests work on
CORPUS = REPO / "vault"  # the rules the project ships with

# The coexistence harness doubles as a set of runnable scripts, so it lives in a folder of its own.
sys.path.insert(0, str(REPO / "tests" / "coexistence"))
TODAY = "2026-12-01"


def note_hashes(vault: Path) -> dict[str, str]:
    """Hash of every file git would track in a vault: the ontology and the notes."""
    hashes = {}
    for path in sorted(vault.rglob("*")):
        relative = path.relative_to(vault)
        if not path.is_file() or any(part.startswith(".") for part in relative.parts):
            continue
        if path.name in ("index.md", "log.md"):
            continue
        hashes[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A copy of the starter vault and the example project, in a folder of its own."""
    copy_vault(STARTER, tmp_path / "vault")
    shutil.copytree(REPO / "sandbox", tmp_path / "sandbox")
    return tmp_path


@pytest.fixture
def store(workspace: Path) -> Store:
    return Store(workspace / "vault", today=lambda: TODAY)
