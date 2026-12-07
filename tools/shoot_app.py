"""Screenshots of `lastro app` in a headless Chrome, and a check that the page itself never scrolls.

    python tools/shoot_app.py --out DIR [--demo | --workspace FILE] [--read-only] [--lang en|pt]
                              [--sizes 1440x900,390x844] [--themes light,dark] [--route NAME=HASH ...]

Starts the app in this process on a free port (no browser of its own), then for
every route, theme and size takes one PNG with `tools/app_shot.mjs` (Node, the
DevTools protocol, a real viewport even at phone width) and measures whether the
page is taller or wider than the window. Exits 1 if any shot scrolls.
Every Chrome gets a throwaway profile and is closed; the server stops at the end.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from lastro.app import start  # noqa: E402
from lastro.app.api import Api  # noqa: E402
from lastro.app.server import AppServer  # noqa: E402
from measure_graph import find_chrome  # noqa: E402

ROUTES = {
    "decisoes": "#/decisoes",
    "leitor": "#/leitor?f=studio/guide/working-with-agents.md&l=10",
    "mapa": "#/mapa?nb=studio&n=Decision/harvest-board-deploy-1a35bb",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--workspace")
    parser.add_argument("--read-only", action="store_true")
    parser.add_argument("--lang", choices=("en", "pt"))
    parser.add_argument("--sizes", default="1440x900,390x844")
    parser.add_argument("--themes", default="light,dark")
    parser.add_argument("--route", action="append", default=[], metavar="NAME=HASH", help="replace the routes shot (repeatable)")
    parser.add_argument("--prefix", default="")
    parser.add_argument("--wait", default="2600", help="milliseconds to wait after the page loads")
    args = parser.parse_args()

    node = shutil.which("node")
    if not node:
        sys.exit("shoot_app: Node is needed (tools/app_shot.mjs)")
    routes = dict(r.split("=", 1) for r in args.route) if args.route else ROUTES
    if args.demo:
        ctx = start.demo_context(args.lang, read_only=args.read_only)
    else:
        ns = argparse.Namespace(workspace=args.workspace, notebook=None, nb_vault=None, lang=args.lang,
                                read_only=args.read_only, resolutions=None)
        ctx = start.workspace_context(ns)
    api = Api(ctx)
    if not args.demo and not args.route:  # a real workspace: the reader opens where the first item points
        first = next((s for c in api.queue()["items"] for s in c["sides"] if s.get("path")), None)
        notebooks = api.graph()["notebooks"]
        routes = {"decisoes": "#/decisoes", "mapa": "#/mapa?nb=" + (notebooks[0] if notebooks else "")}
        if first:
            routes["leitor"] = f"#/leitor?f={first['path']}&l={first['line'] or 1}"
    server = AppServer(api)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    thread.start()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    chrome = find_chrome()
    scrolled = []
    try:
        for name, route in routes.items():
            for theme in args.themes.split(","):
                for size in args.sizes.split(","):
                    width, height = size.split("x")
                    shot = out / f"{args.prefix}{name}-{theme}-{size}.png"
                    done = subprocess.run([node, str(HERE / "app_shot.mjs"), chrome, server.url(route, theme=theme), width, height,
                                           str(shot), args.wait], capture_output=True, text=True, encoding="utf-8", timeout=180)
                    try:
                        probe = json.loads(done.stdout.strip().splitlines()[-1])
                    except (ValueError, IndexError):
                        probe = {"error": done.stderr[-400:]}
                    state = probe.get("pageScroll", "?")
                    print(f"{shot.name}: {'written' if shot.is_file() else 'MISSING'}, page scroll {state}"
                          + (f" ({probe['error']})" if "error" in probe else ""))
                    if state != 0:
                        scrolled.append(shot.name)
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    if scrolled:
        print("the page scrolls (or did not report) in: " + ", ".join(scrolled))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
