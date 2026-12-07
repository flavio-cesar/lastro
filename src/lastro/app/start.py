"""Build the `Context` an app runs on: the workspace the person names, or the invented notebook (--demo)."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

from lastro.app.api import Context
from lastro.decide import DecideError, Where, where

LANGS = ("en", "pt")


def language(asked: str | None, found: Where) -> str:
    """--lang, else the language of the first notebook's profile, else English."""
    if asked:
        if asked not in LANGS:
            raise DecideError(f"--lang must be one of {', '.join(LANGS)}")
        return asked
    names = [v.notebook for v in found.vaults if v.notebook != "global"] or [v.notebook for v in found.vaults]
    return found.language(names[0]) if names else "en"


def backups_folder(found: Where) -> Path | None:
    """Beside the vaults, outside every notebook: copies of a note before the app writes it."""
    if not found.vaults:
        return None
    return found.vaults[0].path.parent / "lastro-app-backups"


def demo_context(lang: str | None, read_only: bool = False) -> Context:
    """The invented notebook, run through the whole flow in a temporary folder. No key, no network."""
    from lastro import demo_v2

    workdir = Path(tempfile.mkdtemp(prefix="lastro-app-demo-"))
    try:
        workspace = demo_v2.prepare(workdir / "round", lang or "en")
        found = where(workspace)
    except BaseException:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    run = workdir / "round" / "run"
    return Context(where=found, lang=language(lang, found), read_only=read_only, workdir=workdir,
                   backups=backups_folder(found), resolutions=[run / "queue" / "resolutions.jsonl"], demo=True)


def workspace_context(args: Any) -> Context:
    found = where(args.workspace, args.notebook, args.nb_vault)
    workdir = Path(tempfile.mkdtemp(prefix="lastro-app-"))
    resolutions = [Path(p) for p in (args.resolutions or [])]
    return Context(where=found, lang=language(args.lang, found), read_only=args.read_only, workdir=workdir,
                   backups=None if args.read_only else backups_folder(found), resolutions=resolutions)
