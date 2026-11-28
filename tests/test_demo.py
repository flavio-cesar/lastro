"""The demo runs clean and the starter vault is exactly what its seed script writes."""

from __future__ import annotations

import shutil
import subprocess
import sys

from conftest import CORPUS, REPO, STARTER, note_hashes


def test_the_demo_passes_and_leaves_the_repository_alone():
    before = note_hashes(STARTER), note_hashes(CORPUS), note_hashes(REPO / "sandbox")
    done = subprocess.run([sys.executable, "-m", "lastro", "demo"], capture_output=True, text=True, cwd=REPO, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "checks passed" in done.stdout
    assert (note_hashes(STARTER), note_hashes(CORPUS), note_hashes(REPO / "sandbox")) == before


def test_the_starter_vault_is_what_the_seed_script_writes(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    shutil.copy(STARTER / "ontology.yaml", vault / "ontology.yaml")
    done = subprocess.run(
        [sys.executable, str(REPO / "tools" / "seed_example_vault.py"), "--vault", str(vault)],
        capture_output=True, text=True, cwd=REPO, timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert note_hashes(vault) == note_hashes(STARTER)


def test_the_seed_script_refuses_a_vault_that_already_has_notes(workspace):
    done = subprocess.run(
        [sys.executable, str(REPO / "tools" / "seed_example_vault.py"), "--vault", str(workspace / "vault")],
        capture_output=True, text=True, cwd=REPO, timeout=120,
    )
    assert done.returncode == 2 and "already holds notes" in done.stderr


def test_version_flag():
    done = subprocess.run([sys.executable, "-m", "lastro", "--version"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.startswith("lastro ")
