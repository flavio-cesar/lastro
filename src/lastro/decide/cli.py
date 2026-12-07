"""The commands `decide` and `apply`. `lastro/cli.py` calls `register` once."""

from __future__ import annotations

import argparse
import json
import sys
from functools import wraps
from typing import Any, Callable

from lastro.decide import DecideError, where
from lastro.guard import GuardError
from lastro.schema.profile import ProfileError
from lastro.schema.vaultmark import NotAVault
from lastro.store import VaultError


def _print(args: argparse.Namespace, data: Any, text: str) -> None:
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    else:
        print(text)


def _explained(func: Callable[[argparse.Namespace], int]) -> Callable[[argparse.Namespace], int]:
    @wraps(func)
    def run(args: argparse.Namespace) -> int:
        try:
            return func(args)
        except (DecideError, NotAVault, ProfileError, VaultError, GuardError) as exc:
            print(f"lastro: {exc}", file=sys.stderr)
            return 1

    return run


ANSWER_FLAGS = (("approve", "approve"), ("invert", "invert"), ("keep_both", "keep_both"), ("defer", "defer"), ("refuse", "refuse"))


@_explained
def cmd_decide(args: argparse.Namespace) -> int:
    from lastro.decide import record

    target = where(args.workspace, args.notebook, args.nb_vault)
    if args.approve_duplicates:
        if args.item:
            raise DecideError("--approve-duplicates approves every open duplicate: give no item with it")
        result = record.approve_duplicates(target, yes=args.yes, reason=args.reason, by=args.by, today=args.today)
        _print(args, result, record.duplicates_text(result))
        return 0
    if not args.item:
        raise DecideError("say which item: lastro decide r-... --approve (the graph page and `lastro query decision-queue` list them)")
    if args.yes:
        raise DecideError("--yes goes with --approve-duplicates only: one item is decided by naming it")
    answer = "edit" if args.edit is not None else next(name for flag, name in ANSWER_FLAGS if getattr(args, flag))
    result = record.decide(target, args.item, answer, text=args.edit, reason=args.reason, by=args.by, today=args.today)
    _print(args, result, record.short_text(result))
    return 0


@_explained
def cmd_apply(args: argparse.Namespace) -> int:
    from lastro.decide import apply

    target = where(args.workspace, args.notebook, args.nb_vault, need_workspace=True)
    report = apply.run(target, args.resolutions, args.claims, args.inventory, item=args.item, write_files=args.write,
                       today=args.today)
    _print(args, report, apply.short_text(report))
    return 1 if args.write and report["counts"]["refused"] else 0


def _where(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--workspace", metavar="FILE", help="the workspace file (default: LASTRO_WORKSPACE)")
    sub.add_argument("--notebook", metavar="NAME", help="only the vault of this notebook (default: every vault of the workspace)")
    sub.add_argument("--vault", dest="nb_vault", metavar="DIR", help="one notebook vault, instead of the workspace's")
    sub.add_argument("--today", metavar="YYYY-MM-DD", help="the date to record (default: today)")


def register(add: Callable[..., argparse.ArgumentParser], with_json: Callable[[argparse.ArgumentParser], argparse.ArgumentParser]) -> None:
    """Add `decide` and `apply` to the main parser."""
    decide = with_json(add(
        "decide", cmd_decide,
        "record your answer on an item of the decision queue, in the vault and in the decisions log beside it "
        "(no notebook file changes; `lastro apply` shows the change and writes it)",
    ))
    decide.add_argument("item", nargs="?", help="the item: r-... or Resolution/r-... (as the graph page shows it)")
    answer = decide.add_mutually_exclusive_group(required=True)
    answer.add_argument("--approve", action="store_true", help="do what the proposal says")
    answer.add_argument("--invert", action="store_true", help="the other side wins")
    answer.add_argument("--keep-both", dest="keep_both", action="store_true", help="both hold (different scopes): nothing changes")
    answer.add_argument("--defer", action="store_true", help="decide later: the item stays in the queue")
    answer.add_argument("--edit", metavar="TEXT", help="write this text instead of the proposal")
    answer.add_argument("--refuse", action="store_true", help="the proposal is wrong: nothing changes")
    answer.add_argument("--approve-duplicates", action="store_true",
                        help="approve every open identical copy at once: lists them, and writes only with --yes")
    decide.add_argument("--yes", action="store_true", help="with --approve-duplicates: approve the list shown")
    decide.add_argument("--reason", metavar="TEXT", help="why (kept on the item)")
    decide.add_argument("--by", metavar="NAME", help="who decides (default: the workspace's owner, else the user logged in)")
    _where(decide)

    apply = with_json(add(
        "apply", cmd_apply,
        "show, as a diff, the change each decided item makes in its source file (dry run, the default); "
        "--write writes it, one git commit per item, and marks the item applied",
    ))
    mode = apply.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show the diffs and what would be refused; write nothing (the default)")
    mode.add_argument("--write", action="store_true", help="write each item that passes the checks, one commit per item")
    apply.add_argument("--item", metavar="ID", help="only this item (r-... or Resolution/r-...)")
    apply.add_argument("--resolutions", required=True, metavar="FILE", help="resolutions.jsonl from `lastro resolve`")
    apply.add_argument("--claims", required=True, metavar="FILE", help="claims.jsonl from `lastro pairs`")
    apply.add_argument("--inventory", required=True, metavar="FILE", help="inventory.jsonl from `lastro inventory`")
    _where(apply)
