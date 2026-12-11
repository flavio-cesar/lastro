"""`lastro app`: a local server with the standard library only, bound to 127.0.0.1 on a free port.

    lastro app [--workspace FILE [--notebook N] | --vault DIR | --demo] [--lang en|pt] [--read-only]
               [--resolutions FILE ...] [--port N] [--no-browser]

Routes:

    GET  /                         the app (index.html), then /assets/... and /brand/... (no data in any)
    GET  /api/state | queue | tree | graph
    GET  /api/graph/data?nb=<notebook>              the skeleton and slice names, for mountGraph
    GET  /api/graph/detail?nb=<notebook>&group=<g>  the detail of one group, when the graph asks
    GET  /api/file?path=<notebook>/<path>
    GET  /api/node?nb=<notebook>&id=<node id>
    POST /api/decide   {"item", "effect", "text"?, "reason"?}
    POST /api/file     {"path", "text", "sha256"}
    POST /api/capture  {"notebook", "text", "near"?}   a new rule, written as a draft (refused with --read-only)
    GET  /graph/...                the graph's ES modules and graph.css (src/lastro/graphview/assets, no data)
    GET  /logos/                   {"logos": {agent slug: file}} of the folder logos/ beside the workspace.yaml
    GET  /logos/<file>             one of those logos (.svg, .png, .webp), read only, never a file outside the folder
                                   (an <img> sends no token: these two ask only the Host and a same-site fetch)

The guard, on every request: the Host must be this server (127.0.0.1 or
localhost on its port), so a page that rebinds a name to 127.0.0.1 gets
nothing. On every /api call: the session token (random, made at start and
given only in the opening URL) in the `X-Lastro-Token` header, compared in
constant time; a cross-site `Sec-Fetch-Site` or a foreign `Origin` is
refused; a POST must come with this server's own Origin and a JSON body.
The map's data comes through the API like the rest; its modules are code only.
Every answer says `no-referrer`.
"""

from __future__ import annotations

import json
import mimetypes
import secrets
import shutil
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from lastro.app.api import Api, ApiError, Context

ASSETS = Path(__file__).resolve().parent / "assets"
BRAND = Path(__file__).resolve().parent.parent / "brand"  # tokens, fonts, logo, icons: src/lastro/brand
GRAPH = Path(__file__).resolve().parent.parent / "graphview" / "assets"  # mountGraph and its modules
HOST = "127.0.0.1"
MAX_BODY = 4_000_000
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".json": "application/json", ".woff2": "font/woff2", ".png": "image/png"}
APP_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
           "connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")

class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, api: Api, port: int = 0, quiet: bool = True):
        self.api = api
        self.token = secrets.token_urlsafe(32)
        self.quiet = quiet
        super().__init__((HOST, port), Handler)
        self.port = self.server_address[1]
        self.hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.origins = {f"http://{h}" for h in self.hosts}

    def handle_error(self, request: Any, client_address: Any) -> None:
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return  # the browser closed the tab mid-answer: nothing to report
        super().handle_error(request, client_address)

    def url(self, route: str = "#/decisoes", theme: str | None = None) -> str:
        extra = f"&theme={theme}" if theme else ""
        return f"http://127.0.0.1:{self.port}/?t={self.token}{extra}{route}"


class Handler(BaseHTTPRequestHandler):
    server: AppServer
    server_version = "lastro-app"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - the base class names it so
        if not self.server.quiet:
            sys.stderr.write("lastro app: " + (format % args) + "\n")

    # --- answers ------------------------------------------------------------------------

    def _send(self, status: int, body: bytes, kind: str, csp: str = APP_CSP, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: Any) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _problem(self, status: int, title: str, detail: str) -> None:
        body = {"type": "about:blank", "title": title, "status": status, "detail": detail}
        self._send(status, json.dumps(body, ensure_ascii=False).encode("utf-8"), "application/problem+json; charset=utf-8")

    def _file(self, path: Path, csp: str = APP_CSP) -> None:
        kind = TYPES.get(path.suffix.casefold()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._send(200, path.read_bytes(), kind, csp)

    # --- the guard ----------------------------------------------------------------------

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "") in self.server.hosts

    def _api_ok(self, post: bool) -> str | None:
        """None when the call may go on, else why not."""
        given = self.headers.get("X-Lastro-Token") or ""
        if not secrets.compare_digest(given.encode(), self.server.token.encode()):
            return "missing or wrong session token"
        if (self.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
            return "cross-site request"
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self.server.origins:
            return f"foreign origin {origin}"
        if post and origin is None:
            return "a change must come from the app's own page (no Origin)"
        return None

    # --- routing ------------------------------------------------------------------------

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._problem(421, "wrong host", "this server answers only to 127.0.0.1 and localhost")
        parts = urlsplit(self.path)
        route = unquote(parts.path)
        if route in ("/", "/index.html"):
            return self._file(ASSETS / "index.html")
        if route.startswith("/assets/"):
            return self._asset(route[len("/assets/"):])
        if route.startswith("/brand/"):
            return self._asset(route[len("/brand/"):], BRAND)
        if route.startswith("/graph/"):
            return self._asset(route[len("/graph/"):], GRAPH)
        if route.startswith("/logos/"):
            return self._logo(route[len("/logos/"):])
        if route.startswith("/api/"):
            problem = self._api_ok(post=False)
            if problem:
                return self._problem(403, "refused", problem)
            return self._api_get(route[len("/api/"):], parse_qs(parts.query))
        if route == "/favicon.ico":
            return self._send(204, b"", "text/plain")
        return self._problem(404, "not found", route)

    def _logo(self, name: str) -> None:
        """The agents' logos of the person's workspace (QA-2026-12-10 F-13): the list, or one file by its checked name."""
        from lastro.app.graphs import LOGO_TYPES, list_logos, logo_file, logo_folder

        if (self.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
            return self._problem(403, "refused", "cross-site request")
        folder = logo_folder(self.server.api.ctx.where)
        if not name:
            return self._json(200, {"logos": list_logos(folder)})
        target = logo_file(folder, name)
        if target is None:
            return self._problem(404, "not found", "no such logo")
        # an SVG opened on its own runs nothing: no script, no style from outside, no frame
        self._send(200, target.read_bytes(), LOGO_TYPES[target.suffix.casefold()], "default-src 'none'; style-src 'unsafe-inline'; sandbox")

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._problem(421, "wrong host", "this server answers only to 127.0.0.1 and localhost")
        route = urlsplit(self.path).path
        if not route.startswith("/api/"):
            return self._problem(405, "method not allowed", "only the API takes a POST")
        problem = self._api_ok(post=True)
        if problem:
            return self._problem(403, "refused", problem)
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._problem(415, "not JSON", "send application/json")
        try:
            size = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            size = -1
        if size < 0 or size > MAX_BODY:
            return self._problem(413, "too large", f"the body must be at most {MAX_BODY:,} bytes")
        try:
            body = json.loads(self.rfile.read(size).decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            return self._problem(400, "bad JSON", "the body is not JSON")
        if not isinstance(body, dict):
            return self._problem(400, "bad JSON", "the body must be a JSON object")
        api = self.server.api
        try:
            if route == "/api/decide":
                return self._json(200, api.decide(body.get("item"), body.get("effect"), body.get("text"), body.get("reason")))
            if route == "/api/file":
                return self._json(200, api.save_file(body.get("path"), body.get("text"), body.get("sha256")))
            if route == "/api/capture":
                return self._json(200, api.capture(body.get("notebook"), body.get("text"), body.get("near")))
        except ApiError as exc:
            return self._problem(exc.status, exc.title, exc.detail)
        except Exception as exc:  # noqa: BLE001 - answered as a 500 with its cause, and logged
            return self._failed(exc)
        return self._problem(404, "not found", route)

    def _failed(self, exc: Exception) -> None:
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return None  # the browser left before the answer: nobody to tell
        sys.stderr.write(f"lastro app: {self.command} {urlsplit(self.path).path}: {type(exc).__name__}: {exc}\n")
        return self._problem(500, "server error", f"{type(exc).__name__}: {exc}")

    def do_PUT(self) -> None:
        self._problem(405, "method not allowed", "use GET or POST")

    do_DELETE = do_PATCH = do_PUT

    def _api_get(self, name: str, query: dict[str, list[str]]) -> None:
        api = self.server.api
        arg = lambda key: (query.get(key) or [None])[0]  # noqa: E731
        try:
            if name == "state":
                return self._json(200, api.state())
            if name == "queue":
                return self._json(200, api.queue())
            if name == "tree":
                return self._json(200, api.tree())
            if name == "graph":
                return self._json(200, api.graph())
            if name == "graph/data":
                return self._json(200, api.graph_data(arg("nb")))
            if name == "graph/detail":
                return self._json(200, api.graph_detail(arg("nb"), arg("group")))
            if name == "file":
                return self._json(200, api.read_file(arg("path")))
            if name == "node":
                return self._json(200, api.node(arg("nb"), arg("id")))
        except ApiError as exc:
            return self._problem(exc.status, exc.title, exc.detail)
        except Exception as exc:  # noqa: BLE001 - answered as a 500 with its cause, and logged
            return self._failed(exc)
        return self._problem(404, "not found", f"/api/{name}")

    def _asset(self, relpath: str, base: Path = ASSETS) -> None:
        root = base.resolve()
        target = (root / relpath).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return self._problem(404, "not found", relpath)
        if not target.is_file() or target.suffix.casefold() not in TYPES:
            return self._problem(404, "not found", relpath)
        return self._file(target)



# --- the command ----------------------------------------------------------------------------


def serve(ctx: Context, port: int = 0, open_browser: bool = True, quiet: bool = True) -> int:
    server = AppServer(Api(ctx), port, quiet)
    url = server.url("#/mapa" if ctx.source == "scan" else "#/decisoes")  # the scan judges nothing: open on its map

    def warm() -> None:  # read the vaults and list the notes while the browser opens
        try:
            server.api.knowledge.get()
            server.api.files.tree()
        except Exception:  # noqa: BLE001 - the first request reads again and reports the error itself
            pass

    threading.Thread(target=warm, daemon=True).start()
    words = {"pt": ("Lastro aberto em", "Só leitura: nada é gravado.", "Ctrl+C fecha."),
             "en": ("Lastro is open at", "Read only: nothing is written.", "Ctrl+C closes it.")}[ctx.lang]
    # flushed: with --no-browser and the output sent to a file, the URL and its token must be there at once
    print(f"{words[0]} {url}", flush=True)
    if ctx.read_only:
        print(words[1], flush=True)
    print(words[2], flush=True)
    if open_browser:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    return 0


def run(args: Any) -> int:
    """The `lastro app` command."""
    from lastro.app import start
    from lastro.decide import DecideError
    from lastro.example import ExampleMissing
    from lastro.schema.profile import ProfileError
    from lastro.schema.vaultmark import NotAVault

    try:
        if args.demo:
            if args.workspace or args.nb_vault:
                raise DecideError("--demo opens the invented notebook: give no --workspace or --vault with it")
            ctx = start.demo_context(args.lang, read_only=args.read_only)
        else:
            ctx = start.workspace_context(args)
    except (DecideError, NotAVault, ProfileError, ExampleMissing, OSError) as exc:
        print(f"lastro app: {exc}", file=sys.stderr)
        return 1
    return serve(ctx, args.port, open_browser=not args.no_browser, quiet=not args.verbose)


def register(add: Any) -> None:
    app = add("app", run, "open the decisions, the reader and the map in your browser (a local server on 127.0.0.1)")
    app.add_argument("--demo", action="store_true", help="open the invented notebook (no key, no network)")
    app.add_argument("--workspace", metavar="FILE", help="the workspace file (default: LASTRO_WORKSPACE)")
    app.add_argument("--notebook", metavar="NAME", help="only the vault of this notebook")
    app.add_argument("--vault", dest="nb_vault", metavar="DIR", help="one notebook vault, instead of the workspace's")
    app.add_argument("--lang", choices=("en", "pt"), help="the language of the screens (default: the notebook profile's)")
    app.add_argument("--read-only", action="store_true", help="decide nothing and write no file: only look")
    app.add_argument("--resolutions", nargs="*", metavar="FILE", help="resolutions.jsonl with the agent's own options for each item")
    app.add_argument("--port", type=int, default=0, help="the port (default: a free one)")
    app.add_argument("--no-browser", action="store_true", help="print the address and do not open a browser")
    app.add_argument("--verbose", action="store_true", help="log every request")
