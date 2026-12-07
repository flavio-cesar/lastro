"""The managed block: a few lines in CLAUDE.md, AGENTS.md and GEMINI.md that point an agent at Lastro.

    lastro install-block   FOLDER (--workspace FILE [--notebook N] | --vault DIR) [--create-missing] [--write]
    lastro uninstall-block FOLDER [--write]

The block sits between `<!-- lastro:begin -->` and `<!-- lastro:end -->` and
holds at most five lines: the path of BRIEF.md and the protocol (brief, check
before a step that is hard to undo, capture a lesson as a draft), in the
language of the notebook (`language` of its lastro.yaml: pt or pt-BR gives
Portuguese, anything else English). By default nothing is written: the diff of
every file is shown. `--write` writes it.

What it promises, and the tests hold it to:

    idempotent      a second install changes nothing; an install with another vault
                    rewrites only the lines between the marks
    byte for byte   everything outside the block stays as it was, line ends and a
                    byte-order mark included; uninstall gives back the exact bytes the
                    file had before install
    no trace        a file the install created (it did not exist) is removed by the
                    uninstall; a file that existed stays, even if it was empty

How it stays reversible: the block is appended after exactly one line end
(the file's own, `\\r\\n` or `\\n`): after a file that ends with a line end that
leaves a blank line, after one that does not it ends the last line. The
uninstall takes the block and that one line end away. A file that did not exist
gets the block alone, and a file that holds only the block is removed.

The v1 installer writes its own block between `<!-- lastro:start -->` and
`<!-- lastro:end -->`; each block is found from its own first mark, so the two
can live in one file. By default only the files that exist are touched;
`--create-missing` creates the others.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lastro.protocol.context import ProtocolError

BEGIN, END = "<!-- lastro:begin -->", "<!-- lastro:end -->"
FILES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md")
MAX_LINES = 5
BOM = "﻿"


def language_of(profile: str | Path | None) -> str:
    """'pt' when the notebook's profile (lastro.yaml) says pt or pt-BR, else 'en' (also when there is no profile)."""
    if not profile:
        return "en"
    from lastro.schema.profile import ProfileError, load_profile

    try:
        language = load_profile(profile).language
    except (OSError, ProfileError):
        return "en"
    return "pt" if language.casefold().startswith("pt") else "en"


def lines_for(brief_file: str | Path, vault: str | Path, lang: str = "en") -> list[str]:
    """The lines of the block (at most five) for a vault and its BRIEF.md, in English or Portuguese."""
    brief = Path(brief_file).as_posix()
    where = Path(vault).as_posix()
    if lang == "pt":
        return [
            f"O Lastro guarda as regras deste caderno. Antes de começar, leia `{brief}`: é um resumo curto, refeito a cada mudança, "
            "com as regras que valem agora (as mais pesadas primeiro) e o que está travado esperando decisão do dono.",
            f"Antes de qualquer passo difícil de desfazer (push, publicar, mandar mensagem, apagar, pagar), rode "
            f"`lastro check-action --vault \"{where}\" \"<o comando>\"`: se ele sair com código 3, não faça e pergunte ao dono.",
            f"Aprendeu algo que vale guardar? Rode `lastro capture --vault \"{where}\" --text \"...\"`: fica como rascunho até uma pessoa aprovar.",
            "Com o servidor MCP do Lastro (`lastro agent-serve`), as ferramentas brief, check, capture, audit_review e timeline fazem o mesmo.",
        ]
    return [
        f"Lastro keeps the rules of this notebook. Before you work, read `{brief}`: a short summary, rewritten on every change, "
        "of the rules that hold now (heaviest first) and what is blocked waiting for the owner's decision.",
        f"Before any step that is hard to undo (push, publish, send a message, delete, pay), run "
        f"`lastro check-action --vault \"{where}\" \"<the command>\"`: if it exits with code 3, do not do it and ask the owner.",
        f"Learned something worth keeping? Run `lastro capture --vault \"{where}\" --text \"...\"`: it stays a draft until a person approves it.",
        "With the Lastro MCP server (`lastro agent-serve`), the tools brief, check, capture, audit_review and timeline do the same.",
    ]


@dataclass
class Change:
    path: Path
    before: bytes | None  # None: the file does not exist
    after: bytes | None   # None: the file goes away

    @property
    def action(self) -> str:
        if self.before == self.after:
            return "unchanged"
        if self.before is None:
            return "create"
        if self.after is None:
            return "delete"
        return "update"


def _decode(path: Path, data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProtocolError(f"{path} is not UTF-8 text; Lastro leaves it alone") from exc


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _core(lines: list[str], nl: str) -> str:
    if not lines or len(lines) > MAX_LINES:
        raise ProtocolError(f"the block holds 1 to {MAX_LINES} lines")
    if any(BEGIN in line or END in line or "\n" in line or "\r" in line for line in lines):
        raise ProtocolError("a line of the block may not hold a line end or a mark")
    return BEGIN + nl + nl.join(lines) + nl + END


def _span(text: str, path: Path) -> tuple[int, int] | None:
    """Where the block is: from its first mark to the end of its last mark."""
    begin = text.find(BEGIN)
    if begin < 0:
        return None
    end = text.find(END, begin + len(BEGIN))
    if end < 0:
        raise ProtocolError(f"{path} has {BEGIN} and no {END} after it; fix it by hand")
    if text.find(BEGIN, begin + len(BEGIN), end) >= 0:
        raise ProtocolError(f"{path} has two {BEGIN} marks; fix it by hand")
    return begin, end + len(END)


def put(text: str | None, lines: list[str], path: Path) -> str:
    """The text with the block in it. `None` means the file does not exist."""
    if text is None:
        return _core(lines, "\n") + "\n"
    nl = _newline(text)
    span = _span(text, path)
    if span is not None:
        begin, end = span
        inner_nl = "\r\n" if text[begin + len(BEGIN):].startswith("\r\n") else nl
        return text[:begin] + _core(lines, inner_nl) + text[end:]
    return text + nl + _core(lines, nl) + nl


def take(text: str, path: Path) -> str | None:
    """The text without the block; None when the file held only the block (the install created it)."""
    span = _span(text, path)
    if span is None:
        return text
    begin, end = span
    nl = "\r\n" if text[begin + len(BEGIN):].startswith("\r\n") else "\n"
    if text.startswith(nl, end):
        end += len(nl)
    head, tail = text[:begin], text[end:]
    if not head and not tail:
        return None
    if head.endswith(nl):
        head = head[: -len(nl)]
    return head + tail


def _folder(folder: str | Path) -> Path:
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise ProtocolError(f"{root} is not a folder")
    if root == Path.home().resolve() or root.name in (".claude", ".codex", ".gemini"):
        raise ProtocolError(f"{root} is a home or agent configuration folder; the block goes in a project or notebook folder")
    return root


def plan_install(folder: str | Path, lines: list[str], files: tuple[str, ...] = FILES,
                 create_missing: bool = False) -> list[Change]:
    root = _folder(folder)
    changes = []
    for name in files:
        path = root / name
        before = path.read_bytes() if path.is_file() else None
        if before is None and not create_missing:
            continue
        text = None if before is None else _decode(path, before)
        changes.append(Change(path, before, put(text, lines, path).encode("utf-8")))
    return changes


def plan_uninstall(folder: str | Path, files: tuple[str, ...] = FILES) -> list[Change]:
    root = _folder(folder)
    changes = []
    for name in files:
        path = root / name
        if not path.is_file():
            continue
        before = path.read_bytes()
        after = take(_decode(path, before), path)
        changes.append(Change(path, before, None if after is None else after.encode("utf-8")))
    return changes


def diff(change: Change, root: Path | None = None) -> str:
    name = change.path.name if root is None else change.path.relative_to(root).as_posix()
    old = "" if change.before is None else change.before.decode("utf-8")
    new = "" if change.after is None else change.after.decode("utf-8")
    lines = difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True),
        fromfile="/dev/null" if change.before is None else f"a/{name}",
        tofile="/dev/null" if change.after is None else f"b/{name}",
    )
    out = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    return out.replace("\r\n", "\n")


def apply(changes: list[Change]) -> list[str]:
    done = []
    for change in changes:
        if change.action == "unchanged":
            continue
        if change.after is None:
            change.path.unlink()
        else:
            change.path.write_bytes(change.after)
        done.append(f"{change.action}d {change.path.name}" if change.action != "update" else f"updated {change.path.name}")
    return done


def report(changes: list[Change], write: bool, root: Path) -> dict[str, Any]:
    diffs = [diff(c, root) for c in changes if c.action != "unchanged"]
    done = apply(changes) if write else []
    return {
        "folder": str(root), "written": write,
        "files": [{"file": c.path.name, "action": c.action} for c in changes],
        "diff": "".join(diffs), "done": done,
    }


def short_text(result: dict[str, Any]) -> str:
    lines = []
    if result["diff"]:
        lines.append(result["diff"].rstrip("\n"))
    for item in result["files"]:
        lines.append(f"{item['file']}: {item['action']}")
    if not result["files"]:
        lines.append("no instruction file here (CLAUDE.md, AGENTS.md, GEMINI.md); --create-missing creates them")
    if result["written"]:
        lines.append("written" if result["done"] else "nothing to write")
    elif any(item["action"] != "unchanged" for item in result["files"]):
        lines.append("dry run: nothing was written. Run again with --write to write it.")
    return "\n".join(lines)
