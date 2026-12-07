"""What each agent reads when it starts (the boot chain), and the read mode of every file.

Only fixed rules, no model. For each agent (claude, codex, antigravity):

always, in this order
  1. Its instruction file in its home folder, when a profile lists it as an
     extra file: `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`
     (the file name, in a folder called `.claude`, `.codex` or `.gemini`).
  2. Its instruction file at the root of a notebook (`CLAUDE.md`, `AGENTS.md`,
     `GEMINI.md`): the global notebook first, then the others. That file is the
     agent's way into the notebook, so the notebook's `read_order` completes it.
  3. Claude only: `MEMORY.md` of its main memory, the first claude memory the
     workspace lists. Claude Code loads it at the start of every session.

on_task, in this order
  4. Claude only: the notes `MEMORY.md` links to, in the order of its lines.
  5. For each notebook, its orchestrator skill: a `SKILL.md` the profile lists
     as an extra file, inside a skills folder of this agent (below). The skill
     is the agent's way into the notebook when it is called, so the notebook's
     `read_order` completes it.

Inside every instruction file of steps 1 and 2, and every orchestrator skill
of step 5, the "Leia SEMPRE" / "Leia nesta ordem" / "ler nesta ordem" lists
(`links.read_list_items`) add files in their order, with the mode of the file
that holds the list. A file is listed once, at its first place. A notebook
the agent has no way into adds nothing. Another agent's instruction file and
a skill in another agent's skills folder are never in an agent's chain.

Skills folders: Claude Code reads `.claude/skills/`; Codex reads
`.agents/skills/` and `~/.codex/skills/`; Antigravity reads `.agent/skills/`,
`.agents/skills/`, `~/.gemini/config/skills/` and `~/.gemini/antigravity/global_skills/`.

Read mode of a file
  always     it is in some agent's chain as always
  on_task    it is in some chain as on_task; or an always file or any
             `SKILL.md` links to it; or it is a `SKILL.md`, or a file under the
             `references/` folder of a skill
  on_demand  at least one other file links to it
  unreached  nothing above
`always` and `on_task` weigh `daily`; the rest weighs `heavy`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lastro.inventory.links import Resolver, item_refs
from lastro.inventory.scan import file_name
from lastro.schema.contracts import source_id
from lastro.schema.profile import Profile, Workspace


@dataclass(frozen=True)
class Agent:
    name: str
    instruction: str
    home: str
    skill_dirs: tuple[str, ...]
    reads_memory_index: bool


AGENTS = (
    Agent("claude", "CLAUDE.md", ".claude", (".claude/skills/",), True),
    Agent("codex", "AGENTS.md", ".codex", (".agents/skills/", ".codex/skills/"), False),
    # Antigravity also discovers the workspace's .agents/skills and the user's ~/.gemini/config/skills
    # (where installed skills live on a real machine, seen on 2026-12-07).
    Agent("antigravity", "GEMINI.md", ".gemini",
          (".agent/skills/", ".agents/skills/", ".gemini/config/skills/", "antigravity/global_skills/"), False),
)


def _in_folder(path: str, fragment: str) -> bool:
    return ("/" + fragment.casefold()) in ("/" + path.replace("\\", "/").casefold())


class _Chain:
    def __init__(self, agent: Agent, records: dict[str, dict[str, Any]], resolver: Resolver, lists: dict[str, list[str]]):
        self.agent = agent
        self.records = records
        self.resolver = resolver
        self.lists = lists
        self.entries: list[dict[str, Any]] = []
        self.unresolved: list[dict[str, str]] = []
        self.seen: set[str] = set()

    def foreign(self, key: str) -> bool:
        """Another agent's instruction file, or a skill in another agent's skills folder."""
        record = self.records[key]
        name = file_name(record["relpath"]).casefold()
        if any(name == other.instruction.casefold() for other in AGENTS if other is not self.agent):
            return True
        if name == "skill.md" and not any(_in_folder(record["path"], d) for d in self.agent.skill_dirs):
            return any(_in_folder(record["path"], d) for other in AGENTS for d in other.skill_dirs)
        return False

    def add(self, key: str, mode: str) -> bool:
        if key in self.seen or key not in self.records or self.foreign(key):
            return False
        self.seen.add(key)
        record = self.records[key]
        self.entries.append({
            "order": len(self.entries) + 1, "source_id": key, "relpath": record["relpath"],
            "root": record["root"], "mode": mode, "tokens": record["tokens"],
        })
        return True

    def follow_lists(self, key: str, mode: str) -> None:
        holder = self.records[key]
        for item in self.lists.get(key, ()):
            for kind, raw in item_refs(item):
                hit, target = self.resolver.ref(key, kind, raw)
                if target is None:
                    continue
                if hit is None or hit not in self.records:
                    self.unresolved.append({"root": holder["root"], "from": holder["relpath"], "item": target})
                    continue
                self.add(hit, mode)

    def follow_read_order(self, root: str, profile: Profile, mode: str) -> None:
        for relpath in profile.read_order:
            key = source_id(root, relpath)
            if key not in self.records:
                self.unresolved.append({"root": root, "from": "read_order", "item": relpath})
                continue
            self.add(key, mode)

    def result(self) -> dict[str, Any]:
        always = sum(e["tokens"] for e in self.entries if e["mode"] == "always")
        on_task = sum(e["tokens"] for e in self.entries if e["mode"] == "on_task")
        return {
            "files": len(self.entries),
            "files_always": sum(1 for e in self.entries if e["mode"] == "always"),
            "tokens_always": always,
            "tokens_on_task": on_task,
            "tokens": always + on_task,
            "chain": self.entries,
            "unresolved": self.unresolved,
        }


def build_chains(ws: Workspace, profiles: dict[str, Profile], records: dict[str, dict[str, Any]],
                 lists: dict[str, list[str]], resolver: Resolver) -> dict[str, dict[str, Any]]:
    """The boot chain of every agent, by the rules of this module's docstring."""
    by_root: dict[str, dict[str, str]] = {}
    for key, record in records.items():
        by_root.setdefault(record["root"], {})[record["relpath"].casefold()] = key
    notebooks = list(ws.all_notebooks())
    global_first = ([ws.global_notebook] if ws.global_notebook else []) + list(ws.notebooks)
    chains = {}
    for agent in AGENTS:
        chain = _Chain(agent, records, resolver, lists)
        # 1. the instruction file in the agent's home folder
        for key in sorted(records):
            record = records[key]
            parts = record["path"].split("/")
            if (record["relpath"].startswith("@extra/") and parts[-1].casefold() == agent.instruction.casefold()
                    and len(parts) > 1 and parts[-2].casefold() == agent.home):
                if chain.add(key, "always"):
                    chain.follow_lists(key, "always")
        # 2. the instruction file at the root of a notebook, completed by its read_order
        for entry in global_first:
            key = by_root.get(entry.name, {}).get(agent.instruction.casefold())
            if key and chain.add(key, "always"):
                chain.follow_lists(key, "always")
                chain.follow_read_order(entry.name, profiles[entry.name], "always")
        # 3. the memory index of the main memory
        memory_index = None
        if agent.reads_memory_index:
            main = next((m for m in ws.agent_memory if m.agent == agent.name), None)
            memory_index = by_root.get(main.name, {}).get("memory.md") if main else None
            if memory_index:
                chain.add(memory_index, "always")
        # 4. the notes the memory index points to
        if memory_index:
            for target in records[memory_index]["links"]:
                chain.add(target, "on_task")
        # 5. each notebook's orchestrator skill, completed by its read_order
        for entry in notebooks:
            profile = profiles[entry.name]
            skills = [
                source_id(entry.name, extra.relpath) for extra in profile.extra
                if extra.path.name.casefold() == "skill.md"
                and any(_in_folder(extra.path.as_posix(), d) for d in agent.skill_dirs)
            ]
            entered = False
            for key in skills:
                if chain.add(key, "on_task"):
                    chain.follow_lists(key, "on_task")
                entered = entered or key in chain.seen
            if entered:
                chain.follow_read_order(entry.name, profile, "on_task")
        chains[agent.name] = chain.result()
    return chains


def _skill_part(record: dict[str, Any], by_root: dict[str, set[str]]) -> bool:
    parts = record["relpath"].split("/")
    if parts[-1].casefold() == "skill.md":
        return True
    for k in range(1, len(parts) - 1):
        if parts[k].casefold() == "references" and ("/".join(parts[:k]) + "/skill.md").casefold() in by_root[record["root"]]:
            return True
    return False


def apply_read_modes(records: dict[str, dict[str, Any]], chains: dict[str, dict[str, Any]]) -> None:
    """Fill `read_mode` and `weight_class` of every record (rules in the module docstring)."""
    always = {e["source_id"] for c in chains.values() for e in c["chain"] if e["mode"] == "always"}
    on_task = {e["source_id"] for c in chains.values() for e in c["chain"] if e["mode"] == "on_task"}
    by_root: dict[str, set[str]] = {}
    for record in records.values():
        by_root.setdefault(record["root"], set()).add(record["relpath"].casefold())
    linked: set[str] = set()
    cited_daily: set[str] = set()
    for key, record in records.items():
        daily_source = key in always or file_name(record["relpath"]).casefold() == "skill.md"
        for target in record["links"]:
            linked.add(target)
            if daily_source:
                cited_daily.add(target)
    for key, record in records.items():
        if key in always:
            mode = "always"
        elif key in on_task or key in cited_daily or _skill_part(record, by_root):
            mode = "on_task"
        elif key in linked:
            mode = "on_demand"
        else:
            mode = "unreached"
        record["read_mode"] = mode
        record["weight_class"] = "daily" if mode in ("always", "on_task") else "heavy"
