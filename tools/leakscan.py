#!/usr/bin/env python3
"""Leak scanner for this repository.

Refuses content that carries a private term, a personal filesystem path, an
e-mail address outside the allowlist, or something shaped like a secret.

It reads git itself (staged changes, tracked files or the whole history),
needs nothing outside the standard library and never prints a full match.

Private terms live outside this repository. Point the scanner at them with the
LASTRO_DENYLIST environment variable or with `git config lastro.denylist`:
one term per line, `#` starts a comment, a `re:` prefix marks a regular
expression. Plain terms match whole words, ignoring case and accents.

Exit codes: 0 clean, 1 findings, 2 usage or configuration error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

EXPECTED_AUTHOR = "Flavio Cesar <inzsuporte@gmail.com>"

ALLOWED_EMAILS = {
    "inzsuporte@gmail.com",  # the one public identity of this repository
    "noreply@anthropic.com",  # AI co-author trailer in commit messages
    "noreply@github.com",
    "git@github.com",  # SSH remote syntax, not a mailbox
}
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "users.noreply.github.com")

# Names that stand for "whoever you are" in documentation and CI logs.
PLACEHOLDER_USERS = {
    "user", "username", "you", "yourname", "your-name", "name", "me",
    "public", "default", "shared", "runner", "runneradmin", "example",
}

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")

HOME_PATTERNS = [
    ("windows-home", re.compile(r"(?i)\b[a-z]:(?:\\\\|[\\/])+users(?:\\\\|[\\/])+([^\\/\"'`<>|*?\r\n]+)")),
    ("msys-home", re.compile(r"(?i)(?<![\w.])(?:/mnt)?/[a-z]/users/([^/\s\"'`<>|*?]+)")),
    ("posix-home", re.compile(r"(?<![\w.~-])/(?:Users|home)/([A-Za-z0-9][A-Za-z0-9._-]*)")),
]

SECRET_PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    (
        "assigned-secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token|passwd|password)\b\s*[:=]\s*[\"']([A-Za-z0-9_\-/+=.]{20,})[\"']"
        ),
    ),
]


class ScanError(Exception):
    """The scan could not run (bad arguments, git failure, unreadable denylist)."""


@dataclass(frozen=True)
class Unit:
    """One line of text to inspect. `line` is 0 when the unit is a file name."""

    source: str
    line: int
    text: str


@dataclass(frozen=True)
class Finding:
    source: str
    line: int
    rule: str
    shown: str

    def render(self) -> str:
        where = f"{self.source}:{self.line}" if self.line else f"{self.source} (file name)"
        return f"{where}: [{self.rule}] {self.shown}"


@dataclass(frozen=True)
class DenyTerm:
    rule: str
    pattern: re.Pattern[str]
    folded: bool  # plain terms are matched on accent-folded, case-folded text


def fold(text: str) -> str:
    """Lowercase and strip accents, so 'Ação' and 'acao' compare equal."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def mask(match: str) -> str:
    """Show enough to locate the problem without repeating it."""
    match = match.strip()
    if len(match) <= 4:
        return match[:1] + "***"
    return f"{match[:3]}*** ({len(match)} chars)"


def git(args: list[str], check: bool = True) -> str:
    try:
        proc = subprocess.run(["git", "-c", "core.quotepath=off", *args], capture_output=True)
    except FileNotFoundError as exc:
        raise ScanError("git is not on PATH") from exc
    if check and proc.returncode != 0:
        message = proc.stderr.decode("utf-8", errors="replace").strip()
        raise ScanError(f"git {' '.join(args[:2])} failed: {message}")
    return proc.stdout.decode("utf-8", errors="replace")


# --- denylist -------------------------------------------------------------


def resolve_denylist(cli_value: str | None) -> str | None:
    if cli_value:
        return cli_value
    from_env = os.environ.get("LASTRO_DENYLIST", "").strip()
    if from_env:
        return from_env
    return git(["config", "--get", "lastro.denylist"], check=False).strip() or None


def load_denylist(path: str) -> list[DenyTerm]:
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise ScanError(f"cannot read the denylist: {exc.strerror}") from exc
    terms: list[DenyTerm] = []
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        rule = f"denylist line {number}"
        if line.startswith("re:"):
            try:
                terms.append(DenyTerm(rule, re.compile(line[3:].strip(), re.IGNORECASE), False))
            except re.error as exc:
                raise ScanError(f"{rule}: invalid regular expression ({exc})") from exc
        else:
            body = re.escape(fold(line))
            terms.append(DenyTerm(rule, re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])"), True))
    return terms


# --- what to scan ---------------------------------------------------------

HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def units_from_diff(diff: str, prefix: str = "") -> Iterator[Unit]:
    """Yield the lines a unified diff adds, with the line numbers they get."""
    path: str | None = None
    lineno = 0
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
            path = None
            continue
        hunk = HUNK.match(line)
        if hunk:
            in_hunk = True
            lineno = int(hunk.group(1))
            continue
        if not in_hunk:
            if line.startswith("+++ "):
                target = line[4:].rstrip("\t")
                if target == "/dev/null":
                    path = None
                else:
                    path = target[2:] if target.startswith("b/") else target
                    yield Unit(prefix + path, 0, path)
            continue
        if line.startswith("+"):
            if path is not None:
                yield Unit(prefix + path, lineno, line[1:])
            lineno += 1


def staged_units() -> Iterator[Unit]:
    diff = git(["diff", "--cached", "--no-color", "--no-ext-diff", "-U0", "--diff-filter=ACMR"])
    yield from units_from_diff(diff)


def tree_units() -> Iterator[Unit]:
    for path in git(["ls-files", "-z"]).split("\0"):
        if path:
            yield from file_units(Path(path), path)


def file_units(path: Path, label: str) -> Iterator[Unit]:
    yield Unit(label, 0, label)
    try:
        data = path.read_bytes()
    except OSError:
        return
    if b"\0" in data[:8192]:
        return  # binary
    for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
        yield Unit(label, number, line)


def path_units(paths: Iterable[str]) -> Iterator[Unit]:
    for raw in paths:
        root = Path(raw)
        if root.is_dir():
            for item in sorted(p for p in root.rglob("*") if p.is_file()):
                yield from file_units(item, item.as_posix())
        elif root.is_file():
            yield from file_units(root, root.as_posix())
        else:
            raise ScanError(f"no such file or folder: {raw}")


def message_units(path: str) -> Iterator[Unit]:
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise ScanError(f"cannot read the commit message: {exc.strerror}") from exc
    for number, line in enumerate(lines, 1):
        if not line.startswith("#"):
            yield Unit("commit message", number, line)


def history(expect_author: str) -> tuple[list[Unit], list[Finding]]:
    """Every commit reachable from any ref: message, added lines and identities."""
    fmt = "%x01%H%x02%an <%ae>%x02%cn <%ce>%x02%B%x03"
    log = git(["log", "--all", "-m", "-p", "-U0", "--no-color", "--no-ext-diff", f"--format={fmt}"])
    units: list[Unit] = []
    findings: list[Finding] = []
    for chunk in log.split("\x01")[1:]:
        head, _, diff = chunk.partition("\x03")
        sha, author, committer, body = (head.split("\x02") + ["", "", ""])[:4]
        short = sha[:9]
        for role, identity in (("author", author), ("committer", committer)):
            if identity != expect_author:
                findings.append(Finding(short, 0, f"unexpected-{role}", mask(identity)))
        for number, line in enumerate(body.splitlines(), 1):
            units.append(Unit(f"{short}:message", number, line))
        units.extend(units_from_diff(diff, prefix=f"{short}:"))
    return units, findings


# --- the checks -----------------------------------------------------------


def is_placeholder_user(segment: str) -> bool:
    segment = segment.strip()
    if not segment or segment[0] in "%${<":
        return True
    if not segment.strip("." + chr(0x2026)):
        return True  # `C:\Users\...`: an ellipsis stands for "whoever", it names nobody
    return segment.split()[0].lower().strip(".") in PLACEHOLDER_USERS


def is_allowed_email(address: str) -> bool:
    address = address.lower()
    if address in ALLOWED_EMAILS:
        return True
    domain = address.rsplit("@", 1)[-1]
    return any(domain == allowed or domain.endswith("." + allowed) for allowed in ALLOWED_EMAIL_DOMAINS)


def inspect(unit: Unit, deny: list[DenyTerm]) -> Iterator[Finding]:
    text = unit.text
    for rule, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            yield Finding(unit.source, unit.line, rule, mask(match.group(0)))
    for rule, pattern in HOME_PATTERNS:
        for match in pattern.finditer(text):
            if not is_placeholder_user(match.group(1)):
                yield Finding(unit.source, unit.line, rule, mask(match.group(0)))
    for match in EMAIL.finditer(text):
        if not is_allowed_email(match.group(0)):
            yield Finding(unit.source, unit.line, "email", mask(match.group(0)))
    if deny:
        folded = fold(text)
        for term in deny:
            match = term.pattern.search(folded if term.folded else text)
            if match:
                yield Finding(unit.source, unit.line, term.rule, mask(match.group(0)))


def scan(units: Iterable[Unit], deny: list[DenyTerm]) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    count = 0
    for unit in units:
        count += 1
        findings.extend(inspect(unit, deny))
    return findings, count


# --- command line ---------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="scan what `git commit` is about to record")
    mode.add_argument("--tree", action="store_true", help="scan every tracked file")
    mode.add_argument("--history", action="store_true", help="scan every commit: message, added lines, identities")
    mode.add_argument("--message-file", metavar="FILE", help="scan a commit message")
    mode.add_argument("--paths", nargs="+", metavar="PATH", help="scan these files or folders (git not needed)")
    parser.add_argument("--denylist", metavar="FILE", help="private terms (default: LASTRO_DENYLIST or git config)")
    parser.add_argument("--require-denylist", action="store_true", help="fail when no denylist is configured")
    parser.add_argument("--expect-author", default=EXPECTED_AUTHOR, help="identity every commit must carry (--history)")
    return parser


def run(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.paths and not args.denylist and not os.environ.get("LASTRO_DENYLIST"):
        deny_path = None  # --paths may run outside a repository; do not ask git
    else:
        deny_path = resolve_denylist(args.denylist)
    if deny_path is None and args.require_denylist:
        raise ScanError("no denylist configured: set LASTRO_DENYLIST or `git config lastro.denylist <file>`")
    deny = load_denylist(deny_path) if deny_path else []

    findings: list[Finding] = []
    if args.staged:
        units: Iterable[Unit] = staged_units()
    elif args.tree:
        units = tree_units()
    elif args.history:
        units, findings = history(args.expect_author)
    elif args.message_file:
        units = message_units(args.message_file)
    else:
        units = path_units(args.paths)

    found, count = scan(units, deny)
    findings.extend(found)

    coverage = f"{len(deny)} private terms" if deny else "built-in checks only, no private denylist"
    if findings:
        for finding in findings:
            print(finding.render())
        print(f"leakscan: {len(findings)} finding(s) in {count} lines ({coverage}). Nothing was committed.")
        return 1
    print(f"leakscan: clean, {count} lines ({coverage})")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        return run(argv)
    except ScanError as exc:
        print(f"leakscan: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
