"""Command line for Lastro."""

from __future__ import annotations

import argparse

from lastro import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lastro",
        description="Rule memory for coding agents, stored in a Relate Markdown vault.",
    )
    parser.add_argument("--version", action="version", version=f"lastro {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
