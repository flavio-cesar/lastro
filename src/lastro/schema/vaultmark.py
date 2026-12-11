"""Notebook vaults carry a marker, and Lastro opens nothing without it.

Relate rewrites the notes of any folder it opens as a Markdown vault: it adds
frontmatter, generates `index.md` and `log.md`, and a careless statement can
delete files. A notebook (the agents' own notes) must never be opened that
way. So every vault Lastro v2 creates gets a `.lastro-vault` file, and
`require_vault` refuses any folder that lacks it, that looks like a notebook,
or that holds anything a vault does not hold.

A vault may live inside a notebook folder (for example `<notebook>/.lastro/vault`)
once its owner agrees: what matters is that the folder Relate opens is the
vault itself, never the notebook.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from lastro.schema import LABELS_V2, ONTOLOGY_V2

MARKER = ".lastro-vault"
MARKER_VERSION = 2

# Files that mean "this folder is someone's notes, not a vault".
NOTEBOOK_SIGNS = ("CLAUDE.md", "AGENTS.md", "GEMINI.md", "constituicao.md", "00-index.md", "lastro.yaml")

# Files a vault holds at its top, besides the label folders and dot-files.
ALLOWED_TOP_FILES = ("ontology.yaml", "index.md", "log.md", "BRIEF.md")


class NotAVault(RuntimeError):
    """The folder is not a Lastro notebook vault. The message says why."""


def init_vault(path: str | Path, notebook: str) -> Path:
    """Create an empty notebook vault: the folder, the v2 ontology and the marker.

    Refuses a folder that already holds anything other than an earlier vault
    of the same notebook.
    """
    root = Path(path).resolve()
    if root.exists():
        if (root / MARKER).is_file():
            data = read_marker(root)
            if data.get("notebook") != notebook:
                raise NotAVault(f"{root} is the vault of notebook '{data.get('notebook')}', not '{notebook}'")
            _refuse_foreign_content(root)
            _write_ontology(root)
            return root
        if any(root.iterdir()):
            raise NotAVault(f"{root} is not empty and has no {MARKER}: a vault goes in a folder of its own")
    root.mkdir(parents=True, exist_ok=True)
    _write_ontology(root)
    (root / MARKER).write_text(
        json.dumps({"lastro_vault": MARKER_VERSION, "notebook": notebook}, indent=2) + "\n",
        encoding="utf-8", newline="\n",  # the same bytes on every system: the demo store is compared byte for byte
    )
    return root


def _write_ontology(root: Path) -> None:
    shutil.copyfile(ONTOLOGY_V2, root / "ontology.yaml")


def read_marker(root: Path) -> dict:
    try:
        data = json.loads((root / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotAVault(f"{root / MARKER} cannot be read: {exc}") from exc
    if not isinstance(data, dict) or data.get("lastro_vault") != MARKER_VERSION:
        raise NotAVault(f"{root / MARKER} is not a Lastro v2 marker")
    return data


def require_vault(path: str | Path) -> dict:
    """Return the marker of a notebook vault, or raise NotAVault.

    Call this before anything opens the folder with Relate.
    """
    root = Path(path).resolve()
    if not root.is_dir():
        raise NotAVault(f"{root} does not exist")
    if not (root / MARKER).is_file():
        raise NotAVault(
            f"{root} has no {MARKER}, so Lastro will not open it: Relate rewrites the notes of any folder "
            "it opens. Create a vault with `lastro init` in a folder of its own"
        )
    for sign in NOTEBOOK_SIGNS:
        if (root / sign).exists():
            raise NotAVault(f"{root} holds {sign}: it looks like a notebook, and a notebook is never opened as a vault")
    if not (root / "ontology.yaml").is_file():
        raise NotAVault(f"{root} has a marker but no ontology.yaml")
    _refuse_foreign_content(root)
    return read_marker(root)


def _refuse_foreign_content(root: Path) -> None:
    """A vault holds only label folders, the ontology, the marker and Relate's own files.

    A loose note at the top would become a node and be rewritten; a folder
    that is not a label of the ontology means someone else's notes live here.
    """
    for entry in root.iterdir():
        if entry.name.startswith(".") or entry.name in ALLOWED_TOP_FILES:
            continue
        if entry.is_dir() and entry.name in LABELS_V2:
            continue
        raise NotAVault(f"{root} holds {entry.name}, which is not part of a vault: a vault goes in a folder of its own")
