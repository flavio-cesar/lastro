"""The fictitious notebook of `examples/notebook-demo/`, and what the demo and the bench share.

Everything in that folder is invented: Ana, her two projects (harvest-board
and kiln-site), her agents' notes. It reproduces, with other words and other
subjects, the patterns a real notebook shows after a year of agents writing
in it (see the folder's README).

    copy_notebook(target)   copy the notebook, its profiles and the agent memory
                            to `target`, every file dated FIXED_MTIME, so the
                            inventory reads the same bytes and dates on any machine
    estimated_tokens()      count tokens by size while it is active: the o200k
                            table is never downloaded, nothing touches the network
    recorded_runner(file)   a judge that answers from a file of recorded `pair`
                            records instead of calling a model
    shipped_packs()         the reading packs made by `lastro audit --plan`

The notebook is read from a clone of the repository, like the v1 demo's
starter vault: a wheel does not ship `examples/`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from lastro import queries

NAME = "notebook-demo"
# What the notebook is made of. The rest of the folder (recorded answers,
# packs, bench) is about the notebook, not part of it.
PARTS = ("workspace.yaml", "profiles", "work", "home", "agent-memory")
TODAY = "2026-12-07"  # the day the notebook stands at: weights count their 90 days from here
FIXED_MTIME = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc).timestamp()
READER_MODEL = "recorded"  # who wrote the recorded answers, as load-graph's extracted_by says it


class ExampleMissing(FileNotFoundError):
    """The example folder is not there: the command runs from a clone of the repository."""


def folder() -> Path:
    """`examples/notebook-demo/` of this clone."""
    return queries.directory().parent / "examples" / NAME


def require() -> Path:
    root = folder()
    missing = [part for part in PARTS if not (root / part).exists()]
    if missing:
        raise ExampleMissing(f"the fictitious notebook is not at {root} (missing: {', '.join(missing)}); run this from a clone of the repository")
    return root


def shipped_packs() -> Path:
    return folder() / "packs"


def recorded() -> Path:
    return folder() / "recorded"


def notebook_files(root: Path | None = None) -> list[Path]:
    """Every file the notebook is made of, sorted by its path inside the example folder."""
    root = root or folder()
    files: list[Path] = []
    for part in PARTS:
        path = root / part
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files += [p for p in path.rglob("*") if p.is_file()]
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def copy_notebook(target: Path, source: Path | None = None) -> Path:
    """Copy the notebook to `target` (a folder named after the example) and date every file FIXED_MTIME.

    Git does not keep file times, and the inventory records them (and a file
    with no date in its name takes its date from them). Fixed times make the
    inventory of any clone the same.
    """
    source = source or require()
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    for part in PARTS:
        origin = source / part
        if origin.is_dir():
            shutil.copytree(origin, target / part)
        else:
            shutil.copyfile(origin, target / part)
    for path in sorted(target.rglob("*")):
        if path.is_file():
            os.utime(path, (FIXED_MTIME, FIXED_MTIME))
    return target


@contextmanager
def estimated_tokens() -> Iterator[None]:
    """Count tokens as ceil(bytes / 3.2) while active, even where tiktoken is installed.

    tiktoken downloads its o200k table the first time it is used. The demo and
    the bench promise no network, and the same numbers on every machine.
    """
    from lastro.inventory import scan
    from lastro.pairs import judge

    original = scan.load_encoding
    scan.load_encoding = lambda: None
    judge._encoding.cache_clear()
    try:
        yield
    finally:
        scan.load_encoding = original
        judge._encoding.cache_clear()


# --- the recorded judge ---------------------------------------------------------------

_ANSWER_LINE = re.compile(r"^answer: (\{.*\})$", re.MULTILINE)


def load_recorded_pairs(path: str | Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Recorded answers by (pair id, level). A level with no answer of its own falls back to the cheap one."""
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("kind") != "pair":
            raise ValueError(f"{path}, line {number}: not a pair record")
        found[(record["id"], record["level"])] = record
    return found


def recorded_runner(path: str | Path):  # noqa: ANN201 - a lastro.pairs.judge.Runner
    """A judge runner that writes the recorded answer of every pair in the request.

    It reads the request the way a model does (the answer line under each
    pair), fills it from the recorded file, and writes answers.jsonl. A pair
    with no recorded answer gets no line, so the judge counts it as missing
    and asks again, exactly as with a model that skipped it.
    """
    from lastro.pairs.judge import RunResult

    answers = load_recorded_pairs(path)

    def run(call: Any) -> RunResult:
        request = (call.workdir / call.request).read_text(encoding="utf-8")
        lines = []
        for match in _ANSWER_LINE.finditer(request):
            template = json.loads(match.group(1))
            record = answers.get((template["id"], call.level)) or answers.get((template["id"], "cheap"))
            if record is None:
                continue
            lines.append(json.dumps({**template, **{k: record[k] for k in ("verdict", "winner", "confidence", "why")}},
                                    ensure_ascii=False))
        (call.workdir / call.answers).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
        return RunResult(returncode=0, seconds=0.0, calls=[], answer="DONE")

    return run
