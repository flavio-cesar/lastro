"""init: map a notebook that exists (a proposed lastro.yaml), or create a minimal one.

    lastro init FOLDER [--out FILE] [--write]
    lastro init --new FOLDER [--notebook NAME] [--vault DIR]

Lastro maps; it never moves or renames anything. `init FOLDER` only reads the
folder and prints a proposed profile (lastro_profile: 1, see
`schema/profile.py`), with a comment under each choice that says why. The
person's agent reviews it; `--write` writes it (to `--out`, by default
FOLDER/lastro.yaml, never over an existing file).

The heuristics, all deterministic (the same folder gives the same proposal):

    files        every note file below FOLDER (.md, .markdown, .txt, .rst, .org,
                 .adoc, plus any extension passed with --ext), outside dot-folders,
                 node_modules and the folders Relate or tools own; `include` lists
                 only the extensions actually found (so a Markdown-only folder gets
                 ["**/*.md"], and one with Markdown and text gets ["**/*.md", "**/*.txt"])
    law          the agents' instruction files (CLAUDE.md, AGENTS.md, GEMINI.md,
                 .github/copilot-instructions.md, CONVENTIONS.md), skills (SKILL.md),
                 an index (00-index.md, index.md at the top), and files or folders whose
                 name says rules, constitution, guide, policy, principles (in Portuguese
                 or English: regras, constituicao, guia, politica, principios, lei...)
    state        names that say state, status, focus, pending, now, todo (estado, foco,
                 pendencias, agora...)
    log          dated file names (2026-12-07.md, 07-12-2026.md) and folders that say log,
                 diary, journal, agenda, sessions, decisions (registro, diario, decisoes...)
    plan         names that say plan, roadmap, backlog (plano, planejamento...)
    research     names that say research, docs, references, reports, studies (pesquisa,
                 documentos, referencias, relatorios, estudos...)
                 A folder rule becomes `folder/**`, a file rule the file's path. The first
                 layer that claims a file keeps it, in the order law, state, log, plan,
                 research (the order `Profile.layer_of` reads them).
    read_order   the instruction files at the top, then the files their "read in this
                 order" lists name (`inventory.links.read_list_items`) that exist
    exclude      folders that say secret, private, credentials (segredos, privado...)
    catalog_only folders that say leads, contacts, clients (contatos, clientes...)
    marks        the decision marks that appear at least twice in law, state and log
                 files, from a fixed list (Decisão, Decided, REVOGADA, Revoked, NUNCA,
                 NEVER, SEMPRE, ALWAYS, "✅ Regra", "Rule:"...)
    dates        the date formats found, most frequent first (YYYY-MM-DD, DD/MM/YYYY,
                 MM/DD/YYYY when the first number passes 12... DD/MM)
    language     pt-BR or en, by the function words of the instruction and law files

`init --new FOLDER` creates a notebook with neutral names: `rules.md` (law),
`state.md` (state), `decisions/` (law), `log/` (log), `research/` (research),
its lastro.yaml, a vault (by default FOLDER/.lastro/vault, outside every
pattern of the profile) with an empty BRIEF.md, and the managed block in
CLAUDE.md, AGENTS.md and GEMINI.md. FOLDER must be empty or not exist.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from lastro import guard
from lastro.inventory.links import read_list_items
from lastro.protocol import block, brief
from lastro.protocol.context import ProtocolError, Target, remember
from lastro.schema.contracts import NOTEBOOK_RE
from lastro.schema.vaultmark import init_vault

SKIP_DIRS = frozenset({".git", ".obsidian", ".relate", ".lastro", ".trash", "node_modules", "__pycache__", ".venv", "venv"})
NOTE_SUFFIXES = (".md", ".markdown", ".txt", ".rst", ".org", ".adoc")
NON_NOTE_TXT = frozenset({
    "requirements.txt", "constraints.txt", "cmakelists.txt", "robots.txt",
    "license.txt", "copying.txt", "notice.txt",
})
INSTRUCTION_FILES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md", "CONVENTIONS.md")
INSTRUCTION_PATHS = (".github/copilot-instructions.md",)
LAYER_WORDS: dict[str, tuple[str, ...]] = {
    "law": ("regras", "regra", "rules", "rule", "constituicao", "constitution", "guia", "guias", "guide", "guides",
            "guidelines", "politica", "politicas", "policy", "policies", "principios", "principles", "lei", "leis",
            "law", "laws", "manifesto", "manifest", "conventions", "convencoes", "instrucoes", "instructions"),
    "state": ("estado", "estados", "state", "status", "foco", "focus", "pendencias", "pendencia", "pending",
              "agora", "now", "todo", "atual", "current"),
    "log": ("agenda", "agendas", "diario", "diary", "journal", "log", "logs", "registro", "registros", "sessoes",
            "sessions", "daily", "decisoes", "decisions", "changelog", "historico", "history"),
    "plan": ("plano", "planos", "planejamento", "plan", "plans", "planning", "roadmap", "backlog"),
    "research": ("pesquisa", "pesquisas", "research", "documentos", "docs", "referencias", "references", "reports",
                 "relatorios", "estudos", "studies", "notes-research"),
}
EXCLUDE_WORDS = ("segredos", "segredo", "secrets", "secret", "privado", "private", "credenciais", "credentials")
CATALOG_WORDS = ("leads", "contatos", "contacts", "clientes", "clients", "customers")
MARKS = ("Decisão", "Decisao", "Decidido", "Decision", "Decided", "REVOGADA", "REVOGADO", "Revogada", "Revoked",
         "REVOKED", "Substituída", "Superseded", "NUNCA", "NEVER", "SEMPRE", "ALWAYS", "✅ Regra", "Regra:", "Rule:",
         "Registrado por:", "DEPRECATED")
DATED = re.compile(r"^(?:\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4})(?:[-_ ].*)?\.(?:md|markdown|txt|rst|org|adoc)$", re.IGNORECASE)
ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SLASHED = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
SHORT = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
PT_WORDS = frozenset("não que para com uma os as do da dos das em é são está mas por mais como ao se também ou você isso".split())
EN_WORDS = frozenset("the is are and to of that it you for with this not be have but or by from can will".split())


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _normalize_ext(ext: str) -> str:
    clean = ext.strip().lower()
    if not clean:
        raise ProtocolError("--ext must not be empty")
    if not clean.startswith("."):
        clean = "." + clean
    if not re.match(r"^\.[a-z0-9][a-z0-9_-]{0,15}$", clean):
        raise ProtocolError(f"--ext {ext!r} must be a file extension like .txt or .org")
    return clean


def _walk(root: Path, suffixes: tuple[str, ...] = NOTE_SUFFIXES, extra_suffixes: tuple[str, ...] = ()) -> list[str]:
    allowed = tuple(dict.fromkeys(s.casefold() for s in (*suffixes, *extra_suffixes)))
    explicit = {s.casefold() for s in extra_suffixes}
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            low = name.casefold()
            ext = Path(low).suffix
            if ext not in allowed:
                continue
            if low in NON_NOTE_TXT and ext not in explicit:
                continue
            found.append((Path(folder) / name).relative_to(root).as_posix())
    return sorted(found)


def _name_words(part: str, suffixes: tuple[str, ...] = NOTE_SUFFIXES) -> set[str]:
    low = part.casefold()
    stem = Path(part).stem if any(low.endswith(s) for s in suffixes) else part
    return set(re.split(r"[^a-z0-9]+", _plain(stem))) - {""}


def _layer_hits(files: list[str], suffixes: tuple[str, ...] = NOTE_SUFFIXES) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Patterns per layer, and why each was chosen."""
    patterns: dict[str, list[str]] = {name: [] for name in LAYER_WORDS}
    why: dict[str, list[str]] = {name: [] for name in LAYER_WORDS}

    def add(layer: str, pattern: str, reason: str) -> None:
        if pattern not in patterns[layer]:
            patterns[layer].append(pattern)
            why[layer].append(f"{pattern} ({reason})")

    for rel in files:
        parts = rel.split("/")
        name = parts[-1]
        if (len(parts) == 1 and name in INSTRUCTION_FILES) or rel in INSTRUCTION_PATHS:
            add("law", rel, "an agent's instruction file")
            continue
        if name.casefold() == "skill.md":
            add("law", rel, "a skill")
            continue
        if len(parts) == 1 and Path(name.casefold()).stem in ("00-index", "index"):
            add("law", rel, "the index")
            continue
        placed = False
        for depth, folder in enumerate(parts[:-1]):
            words = _name_words(folder, suffixes)
            for layer, vocabulary in LAYER_WORDS.items():
                hit = words & set(vocabulary)
                if hit:
                    add(layer, "/".join(parts[: depth + 1]) + "/**", f"folder name: {sorted(hit)[0]}")
                    placed = True
                    break
            if placed:
                break
        if placed:
            continue
        if DATED.match(name):
            folder = "/".join(parts[:-1])
            add("log", (folder + "/**") if folder else rel, "dated file names")
            continue
        words = _name_words(name, suffixes)
        for layer, vocabulary in LAYER_WORDS.items():
            hit = words & set(vocabulary)
            if hit:
                add(layer, rel, f"file name: {sorted(hit)[0]}")
                break
    return patterns, why


def _folders_with(files: list[str], vocabulary: tuple[str, ...]) -> list[str]:
    found = []
    for rel in files:
        parts = rel.split("/")[:-1]
        for depth, folder in enumerate(parts):
            if _name_words(folder) & set(vocabulary):
                pattern = "**/" + folder + "/**" if depth else folder + "/**"
                if pattern not in found:
                    found.append(pattern)
                break
    return sorted(found)


def _read(root: Path, rel: str) -> str:
    try:
        return (root / rel).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _date_formats(texts: list[str]) -> list[str]:
    counts: Counter[str] = Counter()
    for text in texts:
        counts["YYYY-MM-DD"] += len(ISO.findall(text))
        for first, second, _ in SLASHED.findall(text):
            if int(second) > 12:
                counts["MM/DD/YYYY"] += 1
            else:
                counts["DD/MM/YYYY"] += 1
        stripped = SLASHED.sub(" ", ISO.sub(" ", text))
        counts["DD/MM"] += sum(1 for a, b in SHORT.findall(stripped) if int(a) <= 31 and int(b) <= 12)
    return [fmt for fmt, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if n]


def _language(texts: list[str]) -> str:
    words = re.findall(r"[a-zà-ÿ]+", " ".join(texts).casefold())
    pt = sum(1 for w in words if w in PT_WORDS)
    en = sum(1 for w in words if w in EN_WORDS)
    if pt == en == 0:
        return ""
    return "pt-BR" if pt > en else "en"


def _marks(texts: list[str]) -> list[str]:
    counts = {mark: sum(text.count(mark) for text in texts) for mark in MARKS}
    return [mark for mark, n in sorted(counts.items(), key=lambda kv: (-kv[1], MARKS.index(kv[0]))) if n >= 2]


def propose(folder: str | Path, out: str | Path | None = None, extra_exts: tuple[str, ...] = ()) -> dict[str, Any]:
    """Read a notebook folder and propose its profile. Writes nothing."""
    root = Path(folder).resolve()
    if not root.is_dir():
        raise ProtocolError(f"{root} is not a folder")
    extras = tuple(dict.fromkeys(_normalize_ext(e) for e in extra_exts))
    suffixes = tuple(dict.fromkeys((*NOTE_SUFFIXES, *extras)))
    files = _walk(root, NOTE_SUFFIXES, extras)
    if not files:
        raise ProtocolError(f"{root} holds no note file ({', '.join(suffixes)}): for a new notebook use `lastro init --new`")
    seen_exts = {Path(rel).suffix.casefold() for rel in files}
    formats = [ext for ext in suffixes if ext in seen_exts]
    include = [f"**/*{ext}" for ext in formats]
    patterns, why = _layer_hits(files, suffixes)
    exclude = _folders_with(files, EXCLUDE_WORDS)
    catalog = _folders_with(files, CATALOG_WORDS)
    tops = [name for name in INSTRUCTION_FILES if name in files]
    read_order = list(tops)
    for name in tops:
        for item in read_list_items(_read(root, name)):
            target = re.sub(r"^\[\[|\]\]$|`", "", item.split(" — ")[0].split(" - ")[0].strip()).strip()
            target = target.split("|")[0].strip()
            if not target:
                continue
            for candidate in (target, *(target + ext for ext in formats)):
                if candidate in files and candidate not in read_order:
                    read_order.append(candidate)
                    break
    from lastro.schema.profile import Profile

    trial = Profile(notebook="x", root=root, layers={k: tuple(v) for k, v in patterns.items() if v}, include=tuple(include))
    ruling = [rel for rel in files if trial.layer_of(rel) in ("law", "state", "log")]
    texts = [_read(root, rel) for rel in ruling[:400]]
    language = _language([_read(root, rel) for rel in files if trial.layer_of(rel) == "law"][:100])
    name = guard.slugify(root.name)[:31].strip("-") or "notebook"
    if not NOTEBOOK_RE.match(name):
        name = "notebook"
    out_path = Path(out).resolve() if out else root / "lastro.yaml"
    try:
        root_text = os.path.relpath(root, out_path.parent).replace("\\", "/")
    except ValueError:
        root_text = root.as_posix()
    profile = {
        "lastro_profile": 1, "notebook": name, "title": root.name, "root": root_text or ".",
        "language": language, "layers": {k: v for k, v in patterns.items() if v}, "read_order": read_order,
        "include": include, "exclude": exclude, "catalog_only": catalog,
        "decision_marks": _marks(texts), "date_formats": _date_formats(texts),
    }
    counts = Counter(trial.layer_of(rel) for rel in files)
    return {"folder": str(root), "out": str(out_path), "profile": profile, "why": why,
            "files": len(files), "formats": formats, "by_layer": dict(sorted(counts.items())), "yaml": render(profile, why, counts)}


def _q(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _list(values: list[str]) -> str:
    return "[" + ", ".join(_q(v) for v in values) + "]"


def render(profile: dict[str, Any], why: dict[str, list[str]], counts: Counter[str]) -> str:
    """The proposal as YAML, with a comment under each choice. Every value is quoted as JSON is."""
    lines = [
        "# Proposed by `lastro init`: a map of this notebook. Lastro never moves or renames a file.",
        "# Review every line (or ask your agent to), then keep it as lastro.yaml.",
        f"# Files by layer with this map: {', '.join(f'{k} {v}' for k, v in sorted(counts.items()))}.",
        "lastro_profile: 1",
        f"notebook: {_q(profile['notebook'])}",
        f"title: {_q(profile['title'])}",
        f"root: {_q(profile['root'])}",
        f"language: {_q(profile['language'])}" + ("" if profile["language"] else "  # not enough text to tell"),
        "layers:                  # the first layer that claims a file keeps it",
    ]
    for layer, patterns in profile["layers"].items():
        lines.append(f"  {layer}: {_list(patterns)}")
        for reason in why.get(layer, [])[:12]:
            lines.append(f"    # {reason}")
    if not profile["layers"]:
        lines.append("  {}")
    lines += [
        f"read_order: {_list(profile['read_order'])}   # instruction files, then what their reading lists name",
        f"include: {_list(profile['include'])}   # add patterns like \"**/*.txt\" or \"**/*.rst\" for other note formats",
        f"exclude: {_list(profile['exclude'])}   # never read, not even by content",
        f"catalog_only: {_list(profile['catalog_only'])}   # listed by name and size, never sent to a model",
        f"decision_marks: {_list(profile['decision_marks'])}   # marks seen at least twice",
        f"date_formats: {_list(profile['date_formats'])}   # most frequent first",
    ]
    return "\n".join(lines) + "\n"


def write_proposal(result: dict[str, Any]) -> Path:
    path = Path(result["out"])
    if path.exists():
        raise ProtocolError(f"{path} already exists; Lastro does not write over it (compare it with the proposal instead)")
    path.write_bytes(result["yaml"].encode("utf-8"))
    return path


NEW_FILES = {
    "rules.md": "# Rules\n\nWhat every agent must do, or must never do, in this notebook. One rule per line, with the date and who said it.\n",
    "state.md": "# State\n\nWhere things stand now, with the date. A newer state of a subject replaces the older one.\n",
    "decisions/README.md": "# Decisions\n\nOne file per decision: the date, who decided, what, and why.\n",
    "log/README.md": "# Log\n\nOne file per day or per session (YYYY-MM-DD.md): what was done and what was learned.\n",
    "research/README.md": "# Research\n\nStudies, references and reports. Read on demand, never at every start.\n",
}


def new_notebook(folder: str | Path, notebook: str | None = None, vault: str | Path | None = None) -> dict[str, Any]:
    """Create a minimal notebook, its profile, its vault and the managed block. Returns what was made."""
    root = Path(folder).resolve()
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise ProtocolError(f"{root} is not empty: `init --new` only creates a notebook in a new or empty folder")
    name = notebook or guard.slugify(root.name)[:31].strip("-") or "notebook"
    if name != "global" and not NOTEBOOK_RE.match(name):
        raise ProtocolError(f"'{name}' is not a notebook name: a lowercase slug of up to 31 characters")
    vault_path = Path(vault).resolve() if vault else root / ".lastro" / "vault"
    root.mkdir(parents=True, exist_ok=True)
    made = []
    for rel, text in NEW_FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        made.append(rel)
    profile = {
        "lastro_profile": 1, "notebook": name, "title": root.name, "root": ".", "language": "",
        "layers": {"law": ["rules.md", "decisions/**", "CLAUDE.md", "AGENTS.md", "GEMINI.md"], "state": ["state.md"],
                   "log": ["log/**"], "research": ["research/**"]},
        "read_order": ["CLAUDE.md", "rules.md", "state.md"],
        "include": ["rules.md", "state.md", "decisions/**/*.md", "log/**/*.md", "research/**/*.md",
                    "CLAUDE.md", "AGENTS.md", "GEMINI.md"],
        "exclude": [], "catalog_only": [], "decision_marks": [], "date_formats": ["YYYY-MM-DD"],
    }
    why = {"law": ["rules.md and decisions/ (created here)"], "state": ["state.md (created here)"],
           "log": ["log/ (created here)"], "research": ["research/ (created here)"]}
    profile_path = root / "lastro.yaml"
    profile_path.write_bytes(render(profile, why, Counter()).encode("utf-8"))
    made.append("lastro.yaml")
    init_vault(vault_path, name)
    target = Target(notebook=name, vault=vault_path, profile=profile_path)
    remember(target)
    brief.write_brief_file(target)
    changes = block.plan_install(root, block.lines_for(target.brief_file, vault_path, block.language_of(profile_path)),
                                 create_missing=True)
    block.apply(changes)
    made += [c.path.name for c in changes]
    return {"folder": str(root), "notebook": name, "vault": str(vault_path), "profile": str(profile_path),
            "brief_file": str(target.brief_file), "made": made}


def short_text(result: dict[str, Any]) -> str:
    if "made" in result:
        return "\n".join([f"created notebook '{result['notebook']}' in {result['folder']}:"] +
                         [f"  {name}" for name in result["made"]] +
                         [f"  vault: {result['vault']}", f"  brief: {result['brief_file']}"])
    formats = result.get("formats", [".md"])
    kind = "Markdown files" if formats == [".md"] else f"note files ({', '.join(formats)})"
    head = f"# {result['files']} {kind} in {result['folder']}\n"
    tail = f"\n# Not written. `lastro init {result['folder']} --write` writes it to {result['out']}.\n"
    return head + result["yaml"] + tail
