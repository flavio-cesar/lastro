"""Which notebook vault a command works on, and where the protocol keeps its state.

A command names its vault in one of two ways:

    --workspace FILE [--notebook NAME]   the workspace file lists the notebooks, their
                                         profiles and their vaults (LASTRO_WORKSPACE
                                         stands for --workspace)
    --vault DIR [--profile FILE]         one notebook vault; the profile is only needed
                                         by the sweep

With a workspace and no --notebook, the notebook is the only one that has a
vault (the global notebook counts only when it is the only one). A vault found
through a workspace remembers that workspace and its profile in
`<vault>/.lastro/protocol/links.json`, so a later `--vault DIR` can still sweep.

Every vault passes `require_vault` before anything opens it. The protocol's
own files live in `<vault>/.lastro/protocol/`: a folder whose name starts with
a dot, which a vault may hold and Relate never reads as notes.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lastro.schema.profile import ProfileError, load_workspace
from lastro.schema.vaultmark import NotAVault, require_vault
from lastro.store import Store

ENV_WORKSPACE = "LASTRO_WORKSPACE"
STATE_DIR = ".lastro"
PROTOCOL_DIR = "protocol"
LINKS_FILE = "links.json"

# How agents are named in the vault (Agent nodes) and how people type them.
AGENT_NAMES = {
    "claude": "claude-code", "claude-code": "claude-code", "claudecode": "claude-code",
    "codex": "codex",
    "agy": "antigravity", "antigravity": "antigravity", "gemini": "antigravity",
}

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


class ProtocolError(ValueError):
    """A protocol command cannot run as asked. The message says what to change."""


def agent_name(value: str | None) -> str | None:
    """The vault's name for an agent ('claude' -> 'claude-code'); other names pass as typed, in lowercase."""
    if not value or not value.strip():
        return None
    key = value.strip().casefold()
    return AGENT_NAMES.get(key, key)


def safe_file_part(value: str, limit: int = 80) -> str:
    """A piece of a file name made from free text (a session id, an agent name)."""
    return (_SAFE.sub("_", value.strip()) or "_")[:limit]


def write_atomic(path: Path, data: bytes) -> None:
    """Write a whole file at once: a reader sees the old bytes or the new ones, never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    scratch.write_bytes(data)
    os.replace(scratch, path)


def write_json(path: Path, data: Any) -> None:
    write_atomic(path, (json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


@dataclass(frozen=True)
class Target:
    """One notebook vault, and what is known about its notebook."""

    notebook: str
    vault: Path
    profile: Path | None = None
    workspace: Path | None = None

    @property
    def state(self) -> Path:
        return self.vault / STATE_DIR / PROTOCOL_DIR

    @property
    def brief_file(self) -> Path:
        return self.vault / "BRIEF.md"

    @property
    def loaded(self) -> bool:
        """True once Relate has opened the vault (a load or a capture wrote it)."""
        return (self.vault / ".relate").is_dir()

    def lock(self) -> Any:
        """The vault lock every opening takes (reentrant inside one thread)."""
        return Store(self.vault, state_dir=self.vault / STATE_DIR).lock()


def _recall(vault: Path) -> dict[str, str]:
    data = read_json(vault / STATE_DIR / PROTOCOL_DIR / LINKS_FILE, {})
    return data if isinstance(data, dict) else {}


def remember(target: Target) -> None:
    """Keep the workspace and profile of a vault, for a later `--vault` alone."""
    wanted = {key: str(value) for key, value in (("workspace", target.workspace), ("profile", target.profile)) if value}
    if wanted and _recall(target.vault) != wanted:
        write_json(target.state / LINKS_FILE, wanted)


def _from_workspace(path: Path, notebook: str | None) -> Target:
    try:
        ws = load_workspace(path)
    except (OSError, ProfileError) as exc:
        raise ProtocolError(f"{path}: {exc}") from exc
    entries = [entry for entry in ws.all_notebooks() if entry.vault is not None]
    if notebook:
        chosen = [entry for entry in ws.all_notebooks() if entry.name == notebook]
        if not chosen:
            raise ProtocolError(f"{path} has no notebook named '{notebook}' (it has: {', '.join(e.name for e in ws.all_notebooks())})")
        entry = chosen[0]
        if entry.vault is None:
            raise ProtocolError(f"notebook '{notebook}' names no vault in {path}")
    else:
        local = [entry for entry in entries if entry.name != "global"]
        if len(local) == 1:
            entry = local[0]
        elif not local and len(entries) == 1:
            entry = entries[0]
        elif not entries:
            raise ProtocolError(f"no notebook of {path} names a vault")
        else:
            raise ProtocolError(f"{path} has several notebook vaults; pick one with --notebook ({', '.join(e.name for e in entries)})")
    return Target(notebook=entry.name, vault=entry.vault.resolve(), profile=entry.profile, workspace=path.resolve())


def resolve(workspace: str | Path | None = None, notebook: str | None = None,
            vault: str | Path | None = None, profile: str | Path | None = None,
            must_exist: bool = True) -> Target:
    """The vault a command works on. Raises ProtocolError or NotAVault with a sentence."""
    if vault:
        root = Path(vault).resolve()
        marker = require_vault(root)
        if notebook and marker["notebook"] != notebook:
            raise ProtocolError(f"{root} is the vault of notebook '{marker['notebook']}', not '{notebook}'")
        links = _recall(root)
        ws_path = Path(workspace).resolve() if workspace else (Path(links["workspace"]) if links.get("workspace") else None)
        prof = Path(profile).resolve() if profile else (Path(links["profile"]) if links.get("profile") else None)
        target = Target(notebook=marker["notebook"], vault=root, profile=prof, workspace=ws_path)
        if workspace or profile:
            remember(target)
        return target
    ws_text = str(workspace) if workspace else os.environ.get(ENV_WORKSPACE, "").strip()
    if not ws_text:
        raise ProtocolError(f"say which notebook: --workspace FILE (or {ENV_WORKSPACE}) or --vault DIR")
    target = _from_workspace(Path(ws_text).resolve(), notebook)
    if profile:
        target = Target(target.notebook, target.vault, Path(profile).resolve(), target.workspace)
    if must_exist:
        require_vault(target.vault)
        remember(target)
    return target


def all_targets(workspace: str | Path) -> list[Target]:
    """Every notebook of a workspace that has a vault on disk, the global one last."""
    path = Path(workspace).resolve()
    try:
        ws = load_workspace(path)
    except (OSError, ProfileError) as exc:
        raise ProtocolError(f"{path}: {exc}") from exc
    found = []
    for entry in ws.all_notebooks():
        if entry.vault is None:
            continue
        try:
            require_vault(entry.vault)
        except NotAVault:
            continue
        found.append(Target(notebook=entry.name, vault=entry.vault.resolve(), profile=entry.profile, workspace=path))
    return found
