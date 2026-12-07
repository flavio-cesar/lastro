"""What a notebook vault holds for the protocol, and how an action or a task touches it.

`read_notebook` opens the vault read-only once and returns every claim (with
its scope and its mentions: file, line), the tool and task words, the open
blocking items of the queue and the pairs already settled.

An action touches a claim in force, in this order of strength:

    deny      the claim says `enforce: deny <phrase> | <phrase>` and a phrase matches
              the command, with the v1 hook's reading of a command line (quotes kept,
              `bash -c "..."` read inside, the phrase where a command word sits)
    scope     the claim applies to tools or kinds of task (APPLIES_TO) and the action
              is one of them: a Tool or TaskKind node of the vault carries `match`
              phrases (`robocopy, rsync`), recognised in a command where a command word
              sits, and anywhere in a sentence; every axis the claim restricts must agree
    words     the action and the claim share at least WORDS_MIN content words (words of
              the title, text, subject and quote; lowercase, no accents, no empty words,
              `pairs.candidates.content_words`)
    command   for a command, one word it names is a word of the claim: the program
              (`robocopy`, `adb`; a launcher such as python, node or nohup is skipped),
              or the subcommand or script right after it (`rclone sync`,
              `node tools/render.mjs`), of four letters or more. A segment that only
              moves around or prints (cd, ls, cat, echo) names nothing

A blocking item touches an action when one of its claims does (any of the three
ways, whatever the claim's status), or when the action and the item's claims
name the same kind of public or irreversible action (`pairs.queue.irreversible`:
publish, git, message, money, delete).

A sentence ("publish the release notes on the site") and a command
(`git push --force`) are read differently: `looks_like_command` decides, and a
caller that knows (the hook: always a command) says so.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro import guard
from lastro import hook as v1_hook  # read-only use of the frozen v1 command reader
from lastro.graphload.vault import open_read
from lastro.pairs.candidates import content_words
from lastro.pairs.queue import irreversible

CLAIM_LABELS = ("Rule", "Decision", "State", "Memory")
WORDS_MIN = 2
# Words that start a command and only hand over to the next word (the real program).
LAUNCHERS = frozenset(v1_hook.SHELLS) | frozenset(
    "python python3 py node npx sudo env nohup time start deno bun ruby perl".split()
)
# Commands that only move around or print: they name nothing a rule is about.
SKIP_SEGMENT = frozenset(
    "cd pushd popd ls dir cat type echo printf true false test exit set export source "
    "get-content set-content write-output write-host select-object where-object foreach-object".split()
)
GENERIC_COMMANDS = LAUNCHERS | SKIP_SEGMENT
_OPTION = re.compile(r"^(?:-|/[A-Za-z?])")
_SHELL_MARKS = re.compile(r"[|&;$<>`]|\s--?\w")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_BARE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
_SCRIPT = re.compile(r"\.(?:py|mjs|cjs|js|ts|ps1|sh|bash|rb|pl|bat|cmd|lua)$", re.IGNORECASE)

CLAIMS = """
MATCH (c)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory']
OPTIONAL MATCH (c)-[:APPLIES_TO]->(p:Project)
WITH c, collect(DISTINCT p.name) AS projects
OPTIONAL MATCH (c)-[:APPLIES_TO]->(t:Tool)
WITH c, projects, collect(DISTINCT t.name) AS tools
OPTIONAL MATCH (c)-[:APPLIES_TO]->(k:TaskKind)
WITH c, projects, tools, collect(DISTINCT k.name) AS task_kinds
OPTIONAL MATCH (c)-[m:MENTIONED_IN]->(s:Source)
WITH c, projects, tools, task_kinds,
     collect({source: s.name, path: s.path, line: m.line_start, read_mode: s.read_mode, kind: s.kind,
              copy_state: m.copy_state}) AS mentions
RETURN labels(c)[0] AS label, c.name AS name, c.title AS title, coalesce(c.rule, c.statement) AS text,
       c.status AS status, c.subject AS subject, c.quote AS quote, c.weight AS weight, c.weight_why AS weight_why,
       c.enforce AS enforce, c.authority AS authority, c.notebook AS notebook, c.read_mode AS read_mode,
       c.confidence AS confidence, coalesce(c.date_on, c.decided_on, c.as_of, c.first_seen) AS date,
       projects, tools, task_kinds, mentions
ORDER BY name
"""
SCOPE_NODES = "MATCH (t) WHERE labels(t)[0] IN ['Tool', 'TaskKind', 'Project'] RETURN labels(t)[0] AS label, t.name AS name, t.title AS title, t.match AS match ORDER BY name"
BLOCKING = """
MATCH (q:Resolution)-[:ABOUT]->(x)
WHERE q.priority = 'blocking' AND q.status IN ['open', 'deferred']
RETURN q.name AS name, q.kind AS kind, q.proposal AS proposal, q.rule_applied AS rule_applied, q.status AS status,
       q.title AS title, collect(x.name) AS about
ORDER BY name
"""
SETTLED = """
MATCH (a)-[r]->(b)
WHERE type(r) IN ['SUPERSEDES', 'CONFLICTS_WITH']
RETURN a.name AS a, b.name AS b
UNION ALL
MATCH (q:Resolution)-[:ABOUT]->(x)
WITH q, collect(x.name) AS about
WHERE size(about) = 2
RETURN about[0] AS a, about[1] AS b
"""
AGENTS = "MATCH (a:Agent) RETURN a.name AS name ORDER BY name"


@dataclass
class Claim:
    label: str
    name: str
    title: str
    text: str
    status: str
    subject: str | None = None
    quote: str | None = None
    weight: int | None = None
    weight_why: str | None = None
    enforce: str | None = None
    authority: str | None = None
    notebook: str | None = None
    read_mode: str | None = None
    confidence: str | None = None
    date: str | None = None
    projects: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    task_kinds: list[str] = field(default_factory=list)
    mentions: list[dict[str, Any]] = field(default_factory=list)
    _words: frozenset[str] | None = None

    @property
    def category(self) -> str:
        return self.label.lower()

    @property
    def in_force(self) -> bool:
        return self.status == "active"

    @property
    def words(self) -> frozenset[str]:
        if self._words is None:
            self._words = content_words(" ".join(filter(None, (
                self.title, self.text, (self.subject or "").replace("-", " "), self.quote))))
        return self._words

    def where(self) -> str:
        """`path:line` of the first mention (a file read always first), or '' when it has none."""
        if not self.mentions:
            return ""
        rank = {"always": 0, "on_task": 1, "on_demand": 2}
        best = min(self.mentions, key=lambda m: (rank.get(m.get("read_mode") or "", 3), m.get("path") or "", m.get("line") or 0))
        return f"{best['path']}:{best['line']}" if best.get("line") else str(best.get("path") or "")

    def deny_phrases(self) -> list[str]:
        enforce = (self.enforce or "").strip()
        if not enforce.casefold().startswith("deny "):
            return []
        return [part.strip() for part in enforce[5:].split("|") if part.strip()]

    def view(self) -> dict[str, Any]:
        """What `pairs.queue.irreversible` reads."""
        return {"quote": self.quote or "", "statement": self.text or "", "subject": self.subject or "",
                "scope": {"tools": self.tools, "task_kinds": self.task_kinds}}


@dataclass
class Notebook:
    """What one read of a vault returns."""

    notebook: str
    claims: list[Claim]
    scope_nodes: dict[str, dict[str, dict[str, Any]]]  # label -> name -> {title, phrases}
    blocking: list[dict[str, Any]]
    settled: set[frozenset[str]]
    agents: list[str]

    def by_name(self) -> dict[str, Claim]:
        return {c.name: c for c in self.claims}

    def triggers(self) -> dict[str, dict[str, list[str]]]:
        return {label: {name: node["phrases"] for name, node in nodes.items() if node["phrases"]}
                for label, nodes in self.scope_nodes.items()}


def phrases(match: str | None) -> list[str]:
    return [part.strip() for part in (match or "").split(",") if part.strip()]


def read_notebook(vault: Path) -> Notebook:
    """One read-only opening of the vault: claims, scope words, blocking items, settled pairs, agents."""
    with open_read(vault) as session:
        rows = session.read(CLAIMS)
        scope_rows = session.read(SCOPE_NODES)
        blocking = session.read(BLOCKING)
        settled_rows = session.read(SETTLED)
        agents = [row["name"] for row in session.read(AGENTS)]
        notebook = session.notebook
    claims = []
    for row in rows:
        mentions = [m for m in row.pop("mentions") or [] if m.get("source")]
        claims.append(Claim(
            label=row["label"], name=row["name"], title=row.get("title") or row["name"], text=row.get("text") or "",
            status=row.get("status") or "under_review", subject=row.get("subject"), quote=row.get("quote"),
            weight=row.get("weight"), weight_why=row.get("weight_why"), enforce=row.get("enforce"),
            authority=row.get("authority"), notebook=row.get("notebook"), read_mode=row.get("read_mode"),
            confidence=row.get("confidence"), date=row.get("date"), projects=sorted(row.get("projects") or []),
            tools=sorted(row.get("tools") or []), task_kinds=sorted(row.get("task_kinds") or []),
            mentions=sorted(mentions, key=lambda m: (m.get("path") or "", m.get("line") or 0)),
        ))
    scope_nodes: dict[str, dict[str, dict[str, Any]]] = {"Tool": {}, "TaskKind": {}, "Project": {}}
    for row in scope_rows:
        scope_nodes[row["label"]][row["name"]] = {"title": row.get("title") or row["name"], "phrases": phrases(row.get("match"))}
    settled = {frozenset((row["a"], row["b"])) for row in settled_rows if row.get("a") and row.get("b")}
    return Notebook(notebook=notebook, claims=claims, scope_nodes=scope_nodes, blocking=blocking, settled=settled, agents=agents)


# --- reading an action ---------------------------------------------------------------------


def looks_like_command(text: str) -> bool:
    """A command line, or a sentence? A sentence has four words or more and no option, path or shell mark."""
    words = text.split()
    if len(words) < 4:
        return True
    if _SHELL_MARKS.search(" " + text):
        return True
    return any(_OPTION.match(w) or "/" in w or "\\" in w or ":" in w.rstrip(":") for w in words)


def _contiguous(words: list[str], phrase: str) -> bool:
    wanted = [v1_hook._word(t) for t in phrase.split() if v1_hook._word(t)]
    if not wanted:
        return False
    size = len(wanted)
    return any(words[i:i + size] == wanted for i in range(len(words) - size + 1))


def phrase_hit(text: str, phrase_list: list[str], as_command: bool) -> bool:
    """A command: v1's reading (where a command word sits). A sentence: the words in a row, anywhere."""
    if as_command:
        return v1_hook.matches(text, phrase_list)
    segments = v1_hook.segments(text)
    return any(_contiguous(words, phrase) for words in segments for phrase in phrase_list)


def recognise(text: str, notebook: Notebook, as_command: bool) -> tuple[set[str], set[str]]:
    """The tools and kinds of task of the vault this action or task names, by their `match` phrases."""
    tools = {name for name, node in notebook.scope_nodes["Tool"].items() if node["phrases"] and phrase_hit(text, node["phrases"], as_command)}
    kinds = {name for name, node in notebook.scope_nodes["TaskKind"].items() if node["phrases"] and phrase_hit(text, node["phrases"], as_command)}
    return tools, kinds


def _raw_segments(text: str) -> list[list[str]]:
    """The simple commands of a line as raw words (quotes kept together, backslashes kept)."""
    found = []
    for part in re.split(r"&&|\|\||[;|&\n]", text or ""):
        try:
            words = shlex.split(part, posix=False)
        except ValueError:
            words = part.split()
        if words:
            found.append(words)
    return found


def _stem(token: str) -> str:
    name = token.strip("\"'").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[0] if "." in name[1:] else name


def command_words(text: str) -> set[str]:
    """What each command of a line names: the program (a launcher like python or nohup skipped), and
    the subcommand or script right after it (`rclone sync`, `node tools/render.mjs`, `Export-Video.ps1`).

    Content words of those names; a subcommand word needs four letters. A segment that only moves
    around or prints (cd, ls, cat, echo...) names nothing.
    """
    found: set[str] = set()
    for words in _raw_segments(text):
        rest = [w for w in words if not _ENV_ASSIGN.match(w)]
        while rest and (rest[0].casefold() in LAUNCHERS or rest[0].startswith("-")):
            rest = rest[1:]
        if not rest:
            continue
        program = _stem(rest[0]).casefold()
        if program in SKIP_SEGMENT or program in GENERIC_COMMANDS:
            continue
        found.update(content_words(program.replace("_", " ")))
        following = [w for w in rest[1:] if not w.startswith("-")]
        if following:
            nxt = following[0].strip("\"'")
            if _BARE.match(nxt):
                found.update(w for w in content_words(nxt) if len(w) >= 4)
            elif _SCRIPT.search(nxt):
                found.update(w for w in content_words(_stem(nxt).replace("_", " ")) if len(w) >= 4)
    return found


@dataclass(frozen=True)
class Action:
    """An action or a task, read once: its words, its tools and kinds, its public or irreversible kinds."""

    text: str
    as_command: bool
    words: frozenset[str]
    tools: frozenset[str]
    kinds: frozenset[str]
    commands: frozenset[str]
    groups: frozenset[str]


def read_action(text: str, notebook: Notebook, as_command: bool | None = None) -> Action:
    command = looks_like_command(text) if as_command is None else as_command
    tools, kinds = recognise(text, notebook, command)
    return Action(
        text=text, as_command=command, words=content_words(text), tools=frozenset(tools), kinds=frozenset(kinds),
        commands=frozenset(command_words(text)) if command else frozenset(),
        groups=frozenset(irreversible({"quote": text})),
    )


def touches(claim: Claim, action: Action) -> str | None:
    """Why this action touches this claim ('deny ...', 'scope ...', 'words ...'), or None."""
    deny = claim.deny_phrases()
    if deny and action.as_command and v1_hook.matches(action.text, deny):
        return "deny: " + " | ".join(deny)
    if claim.tools or claim.task_kinds:
        tools_ok = not claim.tools or bool(set(claim.tools) & action.tools)
        kinds_ok = not claim.task_kinds or bool(set(claim.task_kinds) & action.kinds)
        if tools_ok and kinds_ok:
            named = sorted((set(claim.tools) & action.tools) | (set(claim.task_kinds) & action.kinds))
            return "scope: " + ", ".join(named)
    shared = sorted(claim.words & action.words)
    if len(shared) >= WORDS_MIN:
        return "words: " + ", ".join(shared[:6])
    for command in sorted(action.commands):
        parts = content_words(command)
        if parts and parts <= claim.words:
            return f"command: {command}"
    return None


def in_project(claim: Claim, project: str | None) -> bool:
    return not claim.projects or project is None or project in claim.projects


def resolve_scope(value: str | None, label: str, notebook: Notebook) -> tuple[str | None, bool]:
    """A word a person or an agent typed ('rclone', 'Git') -> the vault's node name, and whether it is known.

    By name, then by title, then by a `match` phrase. Unknown words come back as a slug.
    """
    if not value or not value.strip():
        return None, True
    nodes = notebook.scope_nodes.get(label, {})
    slug = guard.slugify(value) or value.strip().casefold()
    if slug in nodes:
        return slug, True
    for name, node in sorted(nodes.items()):
        if (guard.slugify(node["title"]) or "") == slug:
            return name, True
    wanted = value.strip().casefold()
    for name, node in sorted(nodes.items()):
        if any(p.casefold() == wanted or p.casefold().split()[0] == wanted for p in node["phrases"]):
            return name, True
    return slug, False


def blocking_touched(notebook: Notebook, action: Action, touched: dict[str, str]) -> list[dict[str, Any]]:
    """Open blocking items whose claims the action touches, or that name the same public or irreversible action."""
    claims = notebook.by_name()
    hits = []
    for item in notebook.blocking:
        about = [claims[n] for n in item["about"] if n in claims]
        reasons = []
        for claim in about:
            why = touched.get(claim.name) or touches(claim, action)
            if why:
                reasons.append(f"{claim.name}: {why}")
        groups = set()
        for claim in about:
            groups.update(irreversible(claim.view()))
        common = sorted(groups & action.groups)
        if common:
            reasons.append("irreversible: " + ", ".join(common))
        if reasons:
            hits.append({**item, "claims": about, "why": "; ".join(reasons)})
    return hits
