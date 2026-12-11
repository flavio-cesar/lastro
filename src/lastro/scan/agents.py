"""Which agent reads which instruction file of a project, and in what order. No model.

A fixed table, one row per agent. A pattern is matched at the top of the
project first; the same pattern deeper down (a package of a monorepo) also
counts, read `on_task`, because the agent reads it when it works in that
folder. `own` files make an agent "detected"; `shared` files are read by it
but do not detect it on their own (`.agents/skills/` is read by Codex and by
Antigravity; Cursor and Copilot also read `AGENTS.md`).

    agent        always (at the top)                          on_task
    claude       CLAUDE.md, CLAUDE.local.md, .claude/CLAUDE.md .claude/skills/*/SKILL.md, .claude/commands/**,
                                                               .claude/agents/**
    codex        AGENTS.md, AGENTS.override.md                 .agents/skills/*/SKILL.md, .codex/skills/*/SKILL.md
    antigravity  GEMINI.md, .gemini/GEMINI.md, .agent/rules/** .agent/skills/*/SKILL.md, .agents/skills/*/SKILL.md,
                                                               .agent/workflows/**
    cursor       .cursorrules, .cursor/rules/** (alwaysApply), .cursor/rules/** (the other rules)
                 AGENTS.md
    copilot      .github/copilot-instructions.md, AGENTS.md    .github/instructions/**, .github/prompts/**
    windsurf     .windsurfrules, .windsurf/rules/**

Inside every file an agent reads, the "read these first" lists
(`inventory.links.read_list_items`) add the files they name, with the mode of
the file that holds the list; other links to notes add the note as
`on_demand`. One hop: a file reached that way does not add more.

The walk is one pass with `os.scandir` that never enters SKIP_DIRS, hidden
folders other than the agents' own, or plain folder names the project's
.gitignore lists; it keeps only file names an agent reads (KNOWN_NAMES) and
files inside an agent folder, and stops after MAX_ENTRIES entries.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from lastro.schema.profile import match_glob

SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".relate", ".lastro", ".obsidian", ".trash", ".next", ".nuxt", "dist", "build", "target", ".idea",
    ".gradle", "vendor",
})
MAX_DEPTH = 8
MAX_ENTRIES = 400_000          # files and folders the walk looks at before it stops (and says so)
AGENT_DIRS = frozenset({".claude", ".agents", ".agent", ".codex", ".gemini", ".cursor", ".github", ".windsurf"})
LINKED_SUFFIXES = (".md", ".mdc", ".txt", ".rst", ".org", ".adoc")
KNOWN_NAMES = frozenset({"claude.md", "claude.local.md", "agents.md", "agents.override.md", "gemini.md", ".cursorrules",
                         ".windsurfrules", "copilot-instructions.md", "skill.md"})

# Global agent files in the user's home folder (`lastro scan --global`).
# Only these exact files and folders are touched; the rest of the home folder is never walked.
GLOBAL_FILES = (
    ".claude/CLAUDE.md",
    ".codex/AGENTS.md",
    ".codex/AGENTS.override.md",
    ".gemini/GEMINI.md",
)
GLOBAL_DIRS = (
    ".claude/skills",
    ".claude/commands",
    ".claude/agents",
    ".codex/skills",
    ".gemini/antigravity/rules",
    ".gemini/antigravity/skills",
    ".gemini/config/skills",
    ".agent/rules",
    ".agent/skills",
    ".agents/skills",
    ".cursor/rules",
    ".windsurf/rules",
)


@dataclass(frozen=True)
class Spot:
    pattern: str
    mode: str          # always or on_task, at the top of the project
    shared: bool = False


@dataclass(frozen=True)
class Agent:
    name: str          # the name in boot-chain.json (claude becomes the node claude-code)
    title: str
    spots: tuple[Spot, ...]


AGENTS = (
    Agent("claude", "Claude Code", (
        Spot("CLAUDE.md", "always"), Spot("CLAUDE.local.md", "always"), Spot(".claude/CLAUDE.md", "always"),
        Spot(".claude/skills/*/SKILL.md", "on_task"), Spot(".claude/commands/**/*.md", "on_task"),
        Spot(".claude/agents/**/*.md", "on_task"),
    )),
    Agent("codex", "Codex", (
        Spot("AGENTS.md", "always"), Spot("AGENTS.override.md", "always"),
        Spot(".codex/skills/*/SKILL.md", "on_task"), Spot(".agents/skills/*/SKILL.md", "on_task", shared=True),
    )),
    Agent("antigravity", "Antigravity", (
        Spot("GEMINI.md", "always"), Spot(".gemini/GEMINI.md", "always"), Spot(".agent/rules/**/*.md", "always"),
        Spot(".agent/skills/*/SKILL.md", "on_task"), Spot(".agent/workflows/**/*.md", "on_task"),
        Spot(".agents/skills/*/SKILL.md", "on_task", shared=True),
    )),
    Agent("cursor", "Cursor", (
        Spot(".cursorrules", "always"), Spot(".cursor/rules/**/*.mdc", "always"), Spot(".cursor/rules/**/*.md", "always"),
        Spot("AGENTS.md", "always", shared=True),
    )),
    Agent("copilot", "Copilot", (
        Spot(".github/copilot-instructions.md", "always"), Spot(".github/instructions/**/*.md", "on_task"),
        Spot(".github/prompts/**/*.md", "on_task"), Spot("AGENTS.md", "always", shared=True),
    )),
    Agent("windsurf", "Windsurf", (
        Spot(".windsurfrules", "always"), Spot(".windsurf/rules/**/*.md", "always"),
    )),
)
GLOBAL_AGENTS = (
    Agent("claude", "Claude Code", (
        Spot(".claude/CLAUDE.md", "always"),
        Spot(".claude/skills/*/SKILL.md", "on_task"),
        Spot(".claude/commands/**/*.md", "on_task"),
        Spot(".claude/agents/**/*.md", "on_task"),
    )),
    Agent("codex", "Codex", (
        Spot(".codex/AGENTS.md", "always"),
        Spot(".codex/AGENTS.override.md", "always"),
        Spot(".codex/skills/*/SKILL.md", "on_task"),
        Spot(".agents/skills/*/SKILL.md", "on_task", shared=True),
    )),
    Agent("antigravity", "Antigravity", (
        Spot(".gemini/GEMINI.md", "always"),
        Spot(".gemini/antigravity/rules/**/*.md", "always"),
        Spot(".gemini/antigravity/skills/*/SKILL.md", "on_task"),
        Spot(".gemini/config/skills/*/SKILL.md", "on_task"),
        Spot(".agent/rules/**/*.md", "always"),
        Spot(".agent/skills/*/SKILL.md", "on_task"),
        Spot(".agents/skills/*/SKILL.md", "on_task", shared=True),
    )),
    Agent("cursor", "Cursor", (
        Spot(".cursor/rules/**/*.mdc", "always"),
        Spot(".cursor/rules/**/*.md", "always"),
    )),
    Agent("windsurf", "Windsurf", (
        Spot(".windsurf/rules/**/*.md", "always"),
    )),
)
TITLES = {agent.name: agent.title for agent in AGENTS} | {"claude-code": "Claude Code"}
ALWAYS_APPLY = re.compile(r"^alwaysApply:\s*true\s*$", re.IGNORECASE | re.MULTILINE)


def ignored_names(root: Path) -> set[str]:
    """Folder names the project's own .gitignore leaves out: plain names only (`dist/`, `/out`), no wildcards."""
    try:
        lines = (root / ".gitignore").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return set()
    names = set()
    for line in lines:
        entry = line.strip()
        if not entry or entry.startswith(("#", "!")) or any(ch in entry for ch in "*?[]"):
            continue
        entry = entry.strip("/")
        if entry and "/" not in entry:
            names.add(entry.casefold())
    return names


@dataclass
class Walked:
    """What the walk kept: files an agent may read, every Markdown note (for links), and what it skipped."""

    candidates: list[str]
    notes: list[str]
    entries: int = 0
    cut: bool = False


def walk(root: Path, max_entries: int = MAX_ENTRIES) -> Walked:
    """One pass with os.scandir, never into SKIP_DIRS or folders the .gitignore names (agent folders always).

    Only names an agent reads (KNOWN_NAMES) and files inside an agent folder are kept as candidates.
    """
    skip = (SKIP_DIRS | ignored_names(root)) - AGENT_DIRS
    walked = Walked([], [])
    stack: list[tuple[Path, str, int, bool]] = [(root, "", 0, False)]
    while stack and not walked.cut:
        folder, rel, depth, in_agent = stack.pop()
        try:
            with os.scandir(folder) as listing:
                entries = list(listing)
        except OSError:
            continue
        for entry in entries:
            walked.entries += 1
            if walked.entries > max_entries:
                walked.cut = True
                break
            name = entry.name
            low = name.casefold()
            relpath = f"{rel}/{name}" if rel else name
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                hidden = low.startswith(".") and low not in AGENT_DIRS  # .cache, .vscode, .npm: never instructions
                if low not in skip and not hidden and depth < MAX_DEPTH:
                    stack.append((Path(entry.path), relpath, depth + 1, in_agent or low in AGENT_DIRS))
                continue
            if low.endswith(LINKED_SUFFIXES):
                walked.notes.append(relpath)
            if low in KNOWN_NAMES or in_agent:
                walked.candidates.append(relpath)
    walked.candidates.sort()
    walked.notes.sort()
    return walked


def _frontmatter(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").lstrip("﻿")
    except OSError:
        return ""
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    return text[3:end] if end > 0 else ""


def placed(root: Path, relpath: str, agent: Agent) -> tuple[str, bool] | None:
    """(mode, shared) when `agent` reads this file, else None."""
    for spot in agent.spots:
        if match_glob(relpath, spot.pattern):
            mode = spot.mode
            if agent.name == "cursor" and relpath.casefold().endswith(".mdc") and not ALWAYS_APPLY.search(_frontmatter(root / relpath)):
                mode = "on_task"
            return mode, spot.shared
        if match_glob(relpath, "**/" + spot.pattern):
            return "on_task", spot.shared
    return None


def instruction_files(root: Path, files: list[str]) -> dict[str, dict[str, tuple[str, bool]]]:
    """For each agent, the files it reads: relpath -> (mode, shared)."""
    found: dict[str, dict[str, tuple[str, bool]]] = {}
    for agent in AGENTS:
        for relpath in files:
            hit = placed(root, relpath, agent)
            if hit:
                found.setdefault(agent.name, {})[relpath] = hit
    return found


def detected(found: dict[str, dict[str, tuple[str, bool]]]) -> list[str]:
    """Agents with at least one file of their own, in table order."""
    return [a.name for a in AGENTS if any(not shared for _, shared in found.get(a.name, {}).values())]


def order_key(agent: Agent, relpath: str, mode: str) -> tuple[int, int, int, str]:
    """always before on_task; the top of the project before deeper folders; then table order."""
    rank = 0 if mode == "always" else 1
    for i, spot in enumerate(agent.spots):
        if match_glob(relpath, spot.pattern):
            return (rank, 0, i, relpath)
        if match_glob(relpath, "**/" + spot.pattern):
            return (rank, 1, i, relpath)
    return (rank, 2, 99, relpath)


def by_name(name: str) -> Agent:
    return next(agent for agent in AGENTS if agent.name == name)


def global_by_name(name: str) -> Agent | None:
    return next((agent for agent in GLOBAL_AGENTS if agent.name == name), None)


def walk_global(home: Path, max_entries: int = MAX_ENTRIES) -> Walked:
    """Walk only the known global agent files and folders inside `home`. Never lists `home` itself."""
    walked = Walked([], [])
    for rel in GLOBAL_FILES:
        target = home / rel
        try:
            if target.is_file():
                walked.entries += 1
                walked.candidates.append(rel)
                if rel.casefold().endswith(LINKED_SUFFIXES):
                    walked.notes.append(rel)
        except OSError:
            continue
    for rel_dir in GLOBAL_DIRS:
        start = home / rel_dir
        try:
            if not start.is_dir():
                continue
        except OSError:
            continue
        stack: list[tuple[Path, str, int]] = [(start, rel_dir, 0)]
        while stack and not walked.cut:
            folder, rel, depth = stack.pop()
            try:
                with os.scandir(folder) as listing:
                    entries = list(listing)
            except OSError:
                continue
            for entry in entries:
                walked.entries += 1
                if walked.entries > max_entries:
                    walked.cut = True
                    break
                name = entry.name
                low = name.casefold()
                relpath = f"{rel}/{name}"
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir:
                    if low not in SKIP_DIRS and not low.startswith(".") and depth < MAX_DEPTH:
                        stack.append((Path(entry.path), relpath, depth + 1))
                    continue
                if low.endswith(LINKED_SUFFIXES):
                    walked.notes.append(relpath)
                    walked.candidates.append(relpath)
    walked.candidates = sorted(set(walked.candidates))
    walked.notes = sorted(set(walked.notes))
    return walked


def global_instruction_files(home: Path, files: list[str]) -> dict[str, dict[str, tuple[str, bool]]]:
    """For each agent, the global files it reads under `home`: relpath -> (mode, shared)."""
    found: dict[str, dict[str, tuple[str, bool]]] = {}
    for agent in GLOBAL_AGENTS:
        for relpath in files:
            for spot in agent.spots:
                if match_glob(relpath, spot.pattern):
                    mode = spot.mode
                    if agent.name == "cursor" and relpath.casefold().endswith(".mdc") and not ALWAYS_APPLY.search(_frontmatter(home / relpath)):
                        mode = "on_task"
                    found.setdefault(agent.name, {})[relpath] = (mode, spot.shared)
                    break
    return found


def global_order_key(agent_name: str, relpath: str, mode: str) -> tuple[int, int, int, str]:
    rank = 0 if mode == "always" else 1
    agent = global_by_name(agent_name)
    if agent is not None:
        for i, spot in enumerate(agent.spots):
            if match_glob(relpath, spot.pattern):
                return (rank, 0, i, relpath)
    return (rank, 2, 99, relpath)
