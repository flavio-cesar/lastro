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
TITLES = {agent.name: agent.title for agent in AGENTS} | {"claude-code": "Claude Code"}
ALWAYS_APPLY = re.compile(r"^alwaysApply:\s*true\s*$", re.IGNORECASE | re.MULTILINE)


def walk(root: Path) -> list[str]:
    """Every file below `root`, as sorted relative paths, outside the folders tools own."""
    found: list[str] = []
    top = len(root.parts)
    for folder, dirs, files in os.walk(root):
        depth = len(Path(folder).parts) - top
        dirs[:] = sorted(d for d in dirs if d.casefold() not in SKIP_DIRS and depth < MAX_DEPTH)
        rel = Path(folder).relative_to(root).as_posix()
        for name in files:
            found.append(name if rel == "." else f"{rel}/{name}")
    return sorted(found)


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
