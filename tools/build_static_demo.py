"""Build the static demo of `lastro app` (the invented notebook, no server) into a folder.

    python tools/build_static_demo.py <out folder> [--lang en|pt]

Serve the folder with any static server (python -m http.server, GitHub Pages) and open it.
The Pages workflow (.github/workflows/pages.yml) runs this. See docs/static-demo.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", help="the folder to write (emptied first)")
    parser.add_argument("--lang", choices=("en", "pt"), default="en")
    args = parser.parse_args(argv)
    from lastro.app.static_export import export_static

    report = export_static(Path(args.out), args.lang)
    print(f"static demo: {report['files']} files, {report['bytes'] / 1_000_000:.1f} MB, {report['notes']} notes, "
          f"{report['cards']} cards, maps: {', '.join(report['maps'])}")
    print(f"written to {report['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
