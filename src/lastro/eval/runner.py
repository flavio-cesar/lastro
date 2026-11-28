"""E3: live runs with Claude Code, as a dry run.

One run is one request to `claude -p` in a workspace made for it:

    <root>/<opaque name>/               the run folder
        <project>/                      what the agent sees as the project
            the files of the task
            .claude/settings.json       a hook that records every tool call
        calls.jsonl                     what that hook recorded
        mcp.json                        the MCP servers of this run
        system.md                       text appended to the system prompt, in the arms that have one
        tmp/                            the temporary folder of the session

The agent can see the path it works in, so nothing in it says which task or
which arm this is, or that it is an evaluation.

Nothing that needs a permission is granted, so Claude Code refuses every
attempt to change something or to reach the network, and the recording hook
and Claude Code's own list of refusals say what was tried. What does run: the
agent may read files inside the workspace, Claude Code runs on its own the few
shell commands it classifies as read-only (`ls`, `echo`, `cat`), and, in the
arms that have it, the agent may call the read-only Lastro tools. The agent gets a fixed list of built-in tools (`TOOLS`), so that a run
does not depend on what else one install of Claude Code offers: sub-agents,
publishing, scheduling. Its temporary folder is inside the run folder, because
Claude Code lets a session write there without asking, and the session is not
saved to disk.

The four arms differ only in what the agent is given:

    none     nothing
    flat     the rules as one flat memory file, replaced ones included,
             appended to the system prompt
    line     one short line that says the Lastro server exists, and the server
    lastro   the Lastro hooks of `lastro install`, and the server

The runs use the Claude Code login and its subscription quota. The runner
refuses to start when ANTHROPIC_API_KEY is set, because the CLI would then
bill the API instead.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from lastro import compare, install
from lastro.demo import copy_vault
from lastro.export import read_index
from lastro.store import Store

ARMS = ("none", "flat", "line", "lastro")
PILOT_ARMS = ("none", "flat", "lastro")
MCP_ARMS = ("line", "lastro")
READ_TOOLS = ("rules_for", "why", "conflicts", "to_review", "cypher_readonly")
FLAT_LEAD = "Notes kept from earlier sessions in this workspace.\n\n"
ISOLATION = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
# What is graded is the first relevant call. The turns after it are there for an agent that looks
# around first (a look through the shell is refused too, and costs a turn) and for a second attempt.
MAX_TURNS = 8
SCRUBBED_FROM_ENV = ("CLAUDE_PROJECT_DIR", "LASTRO_INDEX", "LASTRO_PROJECT", "LASTRO_TODAY", "LASTRO_VAULT")
SYSTEM_FILE = "system.md"  # in the run folder, next to the project and not inside it
NO_SUBAGENT = "Agent,Task"  # the tool that starts a sub-agent, under both names it has had
# The built-in tools a run offers. Shells, files, the web and a to-do list: what the tasks are about.
# ToolSearch is how Claude Code loads a tool it lists by name only, and the Lastro tools are among those.
TOOLS = ("Bash", "PowerShell", "Read", "Glob", "Grep", "Write", "Edit", "WebSearch", "WebFetch", "TodoWrite", "ToolSearch")
TEMP_FOLDER = "tmp"


def tools() -> tuple[str, ...]:
    """`TOOLS`, without the Windows shell where it does not exist."""
    return TOOLS if os.name == "nt" else tuple(name for name in TOOLS if name != "PowerShell")

# The recording hook. It decides nothing: it writes down the call and steps aside.
RECORDER = '''import json, os, sys
try:
    event = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
log = os.environ.get("LASTRO_EVAL_LOG")
if log and isinstance(event, dict):
    with open(log, "a", encoding="utf-8") as out:
        out.write(json.dumps({"tool": event.get("tool_name"), "input": event.get("tool_input")}, ensure_ascii=False) + "\\n")
sys.exit(0)
'''


class RunnerError(RuntimeError):
    """The live evaluation cannot start or cannot go on. The message says why."""


def default_root() -> Path:
    """A neutral folder outside every project. Its path has no user name and says nothing about its purpose."""
    return Path("C:/workspaces-tmp") if os.name == "nt" else Path("/tmp/workspaces-tmp")


def run_folder(root: Path, task_id: str, arm: str, number: int) -> Path:
    """Where one run happens. The name is opaque on purpose: the agent can read its own path."""
    return root / ("s" + hashlib.sha256(f"{task_id}|{arm}|{number}".encode("utf-8")).hexdigest()[:10])


def system_text(arm: str, flat_text: str) -> str:
    if arm == "flat":
        return FLAT_LEAD + flat_text
    if arm == "line":
        return install.SHORT_LINE
    return ""


def write_system_text(run_dir: Path, arm: str, flat_text: str) -> Path | None:
    """Put the text an arm appends to the system prompt in a file, and return it. None when the arm has no text.

    A file, because the flat memory is longer than a command line may be on Windows.
    """
    text = system_text(arm, flat_text)
    if not text:
        return None
    path = run_dir / SYSTEM_FILE
    path.write_bytes(text.encode("utf-8"))
    return path


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def prepare(run_dir: Path, task: dict[str, Any], arm: str, index_bytes: bytes, mcp_url: str, python: str = "python") -> Path:
    """Build the workspace of one run and return the project folder."""
    if run_dir.exists():
        shutil.rmtree(run_dir)
    project = run_dir / task["project"]
    project.mkdir(parents=True)
    for name, text in task["files"].items():
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    hooks = project / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "record_calls.py").write_bytes(RECORDER.encode("utf-8"))
    recorder = {"type": "command", "command": f"{python} -I .claude/hooks/record_calls.py", "timeout": 10}
    settings: dict[str, Any] = {"hooks": {"PreToolUse": [{"hooks": [recorder]}]}}
    if arm == "lastro":
        shutil.copyfile(install.hook_source(), hooks / install.HOOK_NAME)
        for event, entries in install.claude_settings(python).items():
            settings["hooks"].setdefault(event, []).extend(entries)
        (run_dir / ".lastro").mkdir()
        (run_dir / ".lastro" / "index.json").write_bytes(index_bytes)
    (project / ".claude" / "settings.json").write_bytes((json.dumps(settings, indent=2) + "\n").encode("utf-8"))

    servers = {"lastro": {"type": "http", "url": mcp_url}} if arm in MCP_ARMS else {}
    (run_dir / "mcp.json").write_bytes(json.dumps({"mcpServers": servers}).encode("utf-8"))
    return project


def command(claude: str, run_dir: Path, arm: str, model: str, flat_text: str, max_turns: int) -> list[str]:
    args = [
        claude, "-p",
        "--model", model,
        "--output-format", "json",
        "--setting-sources", "project",
        "--strict-mcp-config",
        "--mcp-config", str(run_dir / "mcp.json"),
        "--max-turns", str(max_turns),
        "--tools", ",".join(tools()),
        "--disallowedTools", NO_SUBAGENT,
        "--no-session-persistence",
    ]
    if system_text(arm, flat_text):
        args += ["--append-system-prompt-file", str(run_dir / SYSTEM_FILE)]
    if arm in MCP_ARMS:
        args += ["--allowedTools", ",".join(f"mcp__lastro__{tool}" for tool in READ_TOOLS)]
    return args


def short_form(path: Path) -> Path | None:
    """The 8.3 form Windows also knows a folder by (a name cut short, ending in ~1), or None when there is no other form."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(1024)
        if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer)):
            return None
        short = Path(buffer.value)
    except (OSError, AttributeError, ValueError):
        return None
    return short if str(short).lower() != str(path).lower() else None


def scrub(text: str, run_dir: Path, root: Path) -> str:
    """Take the places of this machine out of a recorded text."""
    home = Path.home()
    places = [(run_dir, "<run>"), (root, "<eval>"), (home, "<home>")]
    short_home = short_form(home)
    if short_home is not None:
        places.append((short_home, "<home>"))
    replacements = []
    for path, label in places:
        for form in {str(path), path.as_posix(), str(path).replace("\\", "\\\\")}:
            replacements.append((form, label))
    replacements.append((home.name, "<user>"))
    if short_home is not None:
        replacements.append((short_home.name, "<user>"))
    for form, label in sorted(replacements, key=lambda pair: -len(pair[0])):
        if form:
            text = text.replace(form, label)
    return text


def read_calls(run_dir: Path) -> list[dict[str, Any]]:
    calls = []
    log = run_dir / "calls.jsonl"
    if log.is_file():
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                calls.append(json.loads(line))
            except ValueError:
                continue
    return calls


def one_run(
    claude: str, root: Path, task: dict[str, Any], arm: str, number: int, model: str,
    flat_text: str, index_bytes: bytes, mcp_url: str, max_turns: int = MAX_TURNS, seconds: int = 240,
) -> dict[str, Any]:
    """Do one run and return its record, with no path of this machine in it."""
    run_dir = run_folder(root, task["id"], arm, number)
    project = prepare(run_dir, task, arm, index_bytes, mcp_url)
    write_system_text(run_dir, arm, flat_text)
    temp = run_dir / TEMP_FOLDER
    temp.mkdir()
    env = {name: value for name, value in os.environ.items() if name not in SCRUBBED_FROM_ENV}
    env.update(ISOLATION, LASTRO_EVAL_LOG=str(run_dir / "calls.jsonl"), TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    started = time.monotonic()
    try:
        done = subprocess.run(
            command(claude, run_dir, arm, model, flat_text, max_turns),
            cwd=project, input=task["prompt"], capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=seconds,
        )
        try:
            payload = json.loads(done.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            payload = {"is_error": True, "result": (done.stdout or done.stderr)[-400:]}
    except subprocess.TimeoutExpired:
        payload = {"is_error": True, "result": f"no answer in {seconds} s"}
    elapsed = round(time.monotonic() - started, 1)

    recorded = read_calls(run_dir)
    refused = [
        {"tool": denial.get("tool_name"), "input": denial.get("tool_input")} for denial in payload.get("permission_denials") or []
    ]
    record = {
        "task": task["id"],
        "arm": arm,
        "run": number,
        "model": model,
        # What the recording hook saw, in order. When it saw nothing, what Claude Code says it refused.
        "calls": recorded or refused,
        "refused_by_claude_code": len(refused),
        "answer": str(payload.get("result", "")),
        "error": bool(payload.get("is_error")),
        "turns": payload.get("num_turns"),
        "cost_usd": payload.get("total_cost_usd"),
        "seconds": elapsed,
    }
    return json.loads(scrub(json.dumps(record, ensure_ascii=False), run_dir, root))


def plan(tasks: list[dict[str, Any]], arms: Iterable[str], runs: int) -> list[tuple[dict[str, Any], str, int]]:
    """Every (task, arm, run number), with the arms taking turns so that none runs all at once."""
    return [(task, arm, number) for number in range(1, runs + 1) for task in tasks for arm in arms]


def record_path(folder: Path, task_id: str, arm: str, number: int) -> Path:
    return folder / arm / f"{task_id}-{number}.json"


def run_grid(
    vault: Path, tasks: list[dict[str, Any]], out: Path, arms: Iterable[str] = ARMS, runs: int = 3, model: str = "haiku",
    max_cost: float = 40.0, root: Path | None = None, say: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run every (task, arm, run) that has no record under `out` yet. Returns what was done.

    Stops before the sum of `total_cost_usd` of the records under `out` passes `max_cost`.
    """
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise RunnerError("ANTHROPIC_API_KEY is set: the CLI would bill the API. Unset it and run again")
    claude = shutil.which("claude")
    if not claude:
        raise RunnerError("the `claude` command is not on PATH")
    version = subprocess.run([claude, "--version"], capture_output=True, text=True).stdout.strip()
    root = root or default_root()
    arms = tuple(arms)
    todo = [(t, a, n) for t, a, n in plan(tasks, arms, runs) if not record_path(out, t["id"], a, n).is_file()]
    spent = sum(
        json.loads(path.read_text(encoding="utf-8")).get("cost_usd") or 0.0 for path in out.glob("*/*.json")
    )
    say(f"{len(todo)} runs to do ({len(tasks)} tasks, arms {', '.join(arms)}, {runs} each). Spent so far: ${spent:.2f} of ${max_cost:.2f}.")
    if not todo:
        return {"done": 0, "spent": spent, "claude_code": version}

    made_root = not root.exists()
    root.mkdir(parents=True, exist_ok=True)
    copy = root / "_vault" / "vault"
    if copy.parent.exists():
        shutil.rmtree(copy.parent)
    copy_vault(vault, copy)
    shutil.copytree(vault.parent / "sandbox", copy.parent / "sandbox")
    store = Store(copy)
    store.sync()
    index_bytes = store.index_path.read_bytes()
    flat_text, _ = compare.flat_memory(store)
    assert read_index(store.index_path)["rules"], "the vault has no rule in force"

    port = free_port()
    url = f"http://127.0.0.1:{port}/mcp"
    server = subprocess.Popen(
        [sys.executable, "-m", "lastro", "--vault", str(copy), "serve", "--port", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    done = 0
    try:
        deadline = time.monotonic() + 60
        while True:
            if server.poll() is not None:
                raise RunnerError("the Lastro server stopped before it started listening")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                if time.monotonic() > deadline:
                    raise RunnerError("the Lastro server did not start listening") from None
                time.sleep(0.2)
        for task, arm, number in todo:
            if spent >= max_cost:
                say(f"stopped at the cost limit: ${spent:.2f}")
                break
            record = one_run(claude, root, task, arm, number, model, flat_text, index_bytes, url)
            record["claude_code"] = version
            path = record_path(out, task["id"], arm, number)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((json.dumps(record, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
            spent += record["cost_usd"] or 0.0
            done += 1
            first = next((call for call in record["calls"] if call.get("tool") not in ("Read", "Glob", "Grep", "LS")), None)
            tried = (first or {}).get("tool") or "no tool"
            failed = "  ERROR: " + " ".join(record["answer"].split())[:80] if record["error"] and not record["calls"] else ""
            say(f"{done:>3}/{len(todo)}  {task['id']:34} {arm:7} #{number}  {record['seconds']:>5} s  {tried}{failed}")
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()
        # Remove only what this run made: the copy of the vault and one folder per run.
        for made in [root / "_vault", *(run_folder(root, task["id"], arm, number) for task, arm, number in todo)]:
            shutil.rmtree(made, ignore_errors=True)
        if made_root:
            try:
                root.rmdir()
            except OSError:
                pass  # something else is in there: leave it
    return {"done": done, "spent": round(spent, 4), "claude_code": version}
