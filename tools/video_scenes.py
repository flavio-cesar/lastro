#!/usr/bin/env python3
"""The terminal scenes of the demo video, one at a time, on a throwaway copy of the vault.

Everything shown is a real command with its real output. The script only
types the command, waits for Enter and runs it.

    python tools/video_scenes.py prepare C:/demo/lastro-take
    python tools/video_scenes.py play C:/demo/lastro-take            every scene, Enter between them
    python tools/video_scenes.py play C:/demo/lastro-take --scene 4   one scene, for a retake

`prepare` copies the vault and the example project to the folder (which must
not exist) and says what to open in Obsidian. `play` runs the scenes there.
Scene 4 changes the copy (it breaks an anchor), so run `prepare` again on a
new folder before a retake of scenes 2 to 4.

Record in a folder whose path has no user name in it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from lastro.demo import copy_vault
from lastro.store import Store

REPO = Path(__file__).resolve().parents[1]
MACHINE = Path("sandbox") / "workstation" / "machine.json"


def typed(command: str, delay: float) -> None:
    """Print a command the way a person types it."""
    sys.stdout.write("\n$ ")
    for ch in command:
        sys.stdout.write(ch)
        sys.stdout.flush()
        time.sleep(delay)
    sys.stdout.write("\n")
    sys.stdout.flush()


def lastro(take: Path, arguments: list[str], delay: float) -> None:
    typed("lastro " + " ".join(arguments), delay)
    subprocess.run([sys.executable, "-m", "lastro", *arguments], cwd=take, check=False)


def scene_flat_file(take: Path, delay: float) -> None:
    """Scene 1: the same rules as one flat memory file, scrolling by."""
    typed("cat memory.md", delay)
    for line in (take / "memory.md").read_text(encoding="utf-8").splitlines():
        print(line)
        time.sleep(0.02)


def scene_what_holds(take: Path, delay: float) -> None:
    """Scene 3: what holds here and now, and why one of the rules exists."""
    lastro(take, ["rules-for", "--project", "video-channel", "--task", "render", "--strict"], delay)
    input("\n[Enter]")
    lastro(take, ["why", "long-videos-are-horizontal"], delay)


def scene_grep_and_graph(take: Path, delay: float) -> None:
    """Scene 6: ten questions, answered by the graph and by grep over the flat file."""
    lastro(take, ["compare"], delay)


def scene_anchor(take: Path, delay: float) -> None:
    """Scene 4: the machine gets more memory, and the rules written for the old one drop to review."""
    sheet = take / MACHINE
    lastro(take, ["check"], delay)
    input("\n[Enter]")
    # Not shown as a command: this script edits the file, the way a person would in an editor.
    text = sheet.read_text(encoding="utf-8")
    sheet.write_bytes(text.replace('"memory_gb": 16', '"memory_gb": 32').encode("utf-8"))
    print("\n# sandbox/workstation/machine.json was edited. The workstation now has:")
    print(next(line for line in sheet.read_text(encoding="utf-8").splitlines() if "memory_gb" in line))
    input("\n[Enter]")
    lastro(take, ["check"], delay)
    input("\n[Enter]")
    lastro(take, ["query", "anchor-drift"], delay)


def scene_queue(take: Path, delay: float) -> None:
    """Scene 5, the terminal part: what waits for a person, before and after the edit in Obsidian."""
    lastro(take, ["queue"], delay)
    input("\n[Now change `status` in the note, in Obsidian. Then Enter]")
    lastro(take, ["queue"], delay)


def scene_evaluation(take: Path, delay: float) -> None:
    """Scene 7: the evaluation, with no network and no login."""
    lastro(take, ["eval", "--offline"], delay)


def scene_demo(take: Path, delay: float) -> None:
    """Scene 9: the one command a reader runs first."""
    typed("python -m lastro demo", delay)
    subprocess.run([sys.executable, "-m", "lastro", "demo"], cwd=REPO, check=False)


# Scenes that read come before the one that changes the copy.
SCENES = {
    1: scene_flat_file,
    3: scene_what_holds,
    6: scene_grep_and_graph,
    7: scene_evaluation,
    4: scene_anchor,
    5: scene_queue,
    9: scene_demo,
}


def prepare(take: Path) -> int:
    if take.exists():
        print(f"{take} already exists: pick a folder that does not", file=sys.stderr)
        return 2
    copy_vault(REPO / "vault", take / "vault")
    shutil.copytree(REPO / "sandbox", take / "sandbox")
    shutil.copyfile(REPO / "eval" / "baselines" / "flat-memory.md", take / "memory.md")
    Store(take / "vault").sync()
    print(f"Ready: {take}")
    print(f"Open this folder as a vault in Obsidian: {take / 'vault'}")
    print(f"Then: python tools/video_scenes.py play {take}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("take", type=Path)
    play = commands.add_parser("play")
    play.add_argument("take", type=Path)
    play.add_argument("--scene", type=int, choices=sorted(SCENES), help="only this scene")
    play.add_argument("--typing", type=float, default=0.03, help="seconds per typed character (default 0.03)")
    args = parser.parse_args(argv)

    take = args.take.resolve()
    if args.command == "prepare":
        return prepare(take)
    if not (take / "vault" / "ontology.yaml").is_file():
        print(f"{take} is not a prepared folder: run `prepare` first", file=sys.stderr)
        return 2
    os.environ.pop("LASTRO_VAULT", None)
    for number, scene in SCENES.items():
        if args.scene and number != args.scene:
            continue
        input(f"\n--- scene {number}: {(scene.__doc__ or '').strip()} [Enter] ")
        scene(take, args.typing)
    return 0


if __name__ == "__main__":
    sys.exit(main())
