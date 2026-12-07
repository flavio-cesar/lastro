"""B11: a person decides an item of the decision queue, and Lastro applies it, item by item.

    lastro decide <item> --approve | --invert | --keep-both | --defer | --edit "<text>" | --refuse
                  [--reason "..."] [--by NAME] [--workspace FILE [--notebook N] | --vault DIR]
    lastro decide --approve-duplicates [--notebook N] [--yes]
    lastro apply --workspace FILE [--notebook N | --vault DIR] --resolutions FILE --claims FILE
                 --inventory FILE [--item ID] [--dry-run | --write]

`decide` writes the decision on the `Resolution` node of every vault that holds
the item (status, decided_by, decided_on, reason) and appends it to the
decisions log, a JSON Lines file beside the vault and outside it
(`<vault>.decisions.jsonl`). It never touches a notebook file. The item is the
`r-...` id, or the id the graph page shows (`Resolution/r-...`).

`apply` turns each item approved, inverted or edited, and not applied yet, into
a text change in the file the claim was read in, and shows it as a unified
diff. Nothing is written without `--write`. With `--write`, each item is
written on its own and, when the file is in a git repository, committed on its
own (one commit per item, so one can be reverted without touching the
others); then its `Resolution` becomes `applied`. See `apply.py` for what each
kind of item does to the text and for the checks that refuse an item.

The decisions log also lets a later `apply` follow the files Lastro itself
changed: an `applied` line keeps the file's sha256 before and after and the
lines it inserted, so a second item in the same file is still checked against
what the claim saw.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lastro.schema.profile import Profile, ProfileError, Workspace, load_profile, load_workspace
from lastro.schema.vaultmark import NotAVault, require_vault

ENV_WORKSPACE = "LASTRO_WORKSPACE"
LOG_SUFFIX = ".decisions.jsonl"

# what a person can answer, and the status each answer gives the item
ANSWERS = {
    "approve": "approved", "invert": "inverted", "keep_both": "kept_both",
    "defer": "deferred", "edit": "edited", "refuse": "refused",
}
OPEN = ("open", "deferred")
APPLIABLE = ("approved", "inverted", "edited")

_ITEM = re.compile(r"^r-[a-z0-9][a-z0-9-]{0,78}$")


class DecideError(ValueError):
    """A decision or an apply cannot run as asked. The message says what to change."""


def item_name(value: str) -> str:
    """'r-abc', 'Resolution/r-abc', '[[Resolution/r-abc]]' or 'Resolution/r-abc.md' -> 'r-abc'."""
    text = (value or "").strip().replace("\\", "/")
    if text.startswith("[[") and text.endswith("]]"):
        text = text[2:-2]
    if "/" in text:
        label, _, text = text.rpartition("/")
        if label.rsplit("/", 1)[-1] != "Resolution":
            raise DecideError(f"'{value}' is not an item of the decision queue (those are r-... or Resolution/r-...)")
    if text.endswith(".md"):
        text = text[:-3]
    text = text.casefold()
    if not _ITEM.match(text):
        raise DecideError(f"'{value}' is not an item of the decision queue (those are r-... or Resolution/r-...)")
    return text


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class Vault:
    """One notebook vault, and its decisions log beside it."""

    notebook: str
    path: Path

    @property
    def log(self) -> Path:
        return self.path.parent / (self.path.name + LOG_SUFFIX)

    @property
    def loaded(self) -> bool:
        return (self.path / ".relate").is_dir()


@dataclass
class Where:
    """The vaults a command works on, and the workspace when there is one."""

    vaults: list[Vault]
    workspace: Workspace | None
    profiles: dict[str, Profile]

    def language(self, notebook: str | None) -> str:
        """'pt' or 'en', from the language of the notebook's profile (en when unknown)."""
        profile = self.profiles.get(notebook or "")
        lang = (profile.language if profile else "").casefold()
        return "pt" if lang.startswith("pt") else "en"


def _profiles(ws: Workspace) -> dict[str, Profile]:
    found = {}
    for entry in ws.all_notebooks():
        try:
            found[entry.name] = load_profile(entry.profile)
        except (OSError, ProfileError) as exc:
            raise DecideError(f"{entry.profile}: {exc}") from exc
    return found


def where(workspace: str | Path | None = None, notebook: str | None = None, vault: str | Path | None = None,
          need_workspace: bool = False) -> Where:
    """The vaults named by --vault, or by the workspace (all its loaded vaults, or the one of --notebook)."""
    ws_text = str(workspace) if workspace else os.environ.get(ENV_WORKSPACE, "").strip()
    ws = None
    if ws_text:
        try:
            ws = load_workspace(ws_text)
        except (OSError, ProfileError) as exc:
            raise DecideError(f"{ws_text}: {exc}") from exc
    if need_workspace and ws is None:
        raise DecideError(f"say which workspace: --workspace FILE (or {ENV_WORKSPACE}); it lists the notebooks Lastro may change")
    profiles = _profiles(ws) if ws else {}
    names = {entry.name for entry in ws.all_notebooks()} if ws else set()
    if vault:
        root = Path(vault).resolve()
        try:
            marker = require_vault(root)
        except NotAVault as exc:
            raise DecideError(str(exc)) from exc
        if notebook and marker["notebook"] != notebook:
            raise DecideError(f"{root} is the vault of notebook '{marker['notebook']}', not '{notebook}'")
        if ws is not None and marker["notebook"] not in names:
            raise DecideError(f"{root} is the vault of notebook '{marker['notebook']}', which {ws.source} does not list")
        found = [Vault(marker["notebook"], root)]
    else:
        if ws is None:
            raise DecideError(f"say which notebook: --workspace FILE (or {ENV_WORKSPACE}) or --vault DIR")
        entries = [e for e in ws.all_notebooks() if e.vault is not None and (not notebook or e.name == notebook)]
        if notebook and not entries:
            raise DecideError(f"{ws.source} has no notebook named '{notebook}' with a vault")
        found = []
        for entry in entries:
            try:
                require_vault(entry.vault)
            except NotAVault:
                continue
            found.append(Vault(entry.name, entry.vault.resolve()))
    found = [v for v in found if v.loaded]
    if not found:
        raise DecideError("no loaded vault to work on: run `lastro load-graph` first")
    if ws is not None:
        for v in found:
            check_outside_notebooks(v.log, ws, profiles)
    return Where(found, ws, profiles)


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(os.path.normcase(str(path.resolve()))).relative_to(os.path.normcase(str(root.resolve())))
        return True
    except ValueError:
        return False


def check_outside_notebooks(path: Path, ws: Workspace, profiles: dict[str, Profile]) -> None:
    """Lastro never writes its own files inside a notebook or an agent memory."""
    roots = [(name, p.root) for name, p in profiles.items()] + [(m.name, m.path) for m in ws.agent_memory]
    for name, root in roots:
        if _inside(path, root):
            raise DecideError(f"{path.as_posix()} would be inside {name} ({root.as_posix()}); keep the vault outside every notebook")


def notebook_file(path: Path, notebook: str | None, profiles: dict[str, Profile], ws: Workspace) -> bool:
    """The file belongs to that notebook of the workspace: under its root, or one of its extra files.

    A file of an agent memory never counts, even when a notebook root holds it.
    """
    profile = profiles.get(notebook or "")
    if profile is None:
        return False
    if any(_inside(path, m.path) for m in ws.agent_memory):
        return False
    target = os.path.normcase(str(path.resolve()))
    if any(os.path.normcase(str(extra.path.resolve())) == target for extra in profile.extra):
        return True
    return _inside(path, profile.root)


# --- the decisions log ------------------------------------------------------------------


def read_log(path: Path) -> list[dict[str, Any]]:
    """The events of a decisions log, in order. A broken line is skipped."""
    try:
        data = path.read_bytes()
    except OSError:
        return []
    events = []
    for raw in data.split(b"\n"):
        raw = raw.strip()
        if not raw:
            continue
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def append_log(path: Path, event: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def events_of(vaults: list[Vault]) -> list[dict[str, Any]]:
    """Every event of the logs of these vaults, once each, in time order."""
    seen, found = set(), []
    for vault in vaults:
        for event in read_log(vault.log):
            key = json.dumps({k: v for k, v in event.items() if k != "vault"}, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                found.append(event)
    return sorted(found, key=lambda e: str(e.get("at", "")))
