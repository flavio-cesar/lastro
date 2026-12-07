"""Measure a notebook vault load on a made-up notebook (B6a).

    python tools/measure_graphload.py [--claims 3000] [--sources 2000] [--keep]

Writes a synthetic round to a temporary folder (lastro.graphload.synthetic),
loads it, and prints as JSON: the time to load (and to load again, which
changes nothing), the time to open the vault read-only and run a first query
(the target is under 2 s), the time to open it for writing, the time of each
of the 13 named queries and of the graph export, and the size of the vault.
Nothing real is read. The temporary folder is removed unless --keep.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import relate  # noqa: E402

from lastro.graphload import export, load, queries, synthetic  # noqa: E402
from lastro.schema import RELATE_ENV_V2  # noqa: E402


def _timed(action):
    started = time.perf_counter()
    result = action()
    return round(time.perf_counter() - started, 3), result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--claims", type=int, default=3000)
    parser.add_argument("--sources", type=int, default=2000)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="lastro-measure-"))
    try:
        paths = synthetic.write_round(folder, args.claims, args.sources)
        run = lambda: load.run(paths["workspace"], paths["inventory"], paths["verified"], paths["out"],  # noqa: E731
                               paths["pairs"], paths["resolutions"], "2026-12-07")
        first_s, report = _timed(run)
        second_s, again = _timed(run)
        vault = paths["vault"]
        os.environ.update(RELATE_ENV_V2)
        opens = []
        for _ in range(3):
            started = time.perf_counter()
            conn = relate.connect(str(vault), read_only=True)
            count = conn.execute("MATCH (n) RETURN count(n) AS n").fetchall()[0]["n"]
            opens.append(round(time.perf_counter() - started, 3))
            conn.close()
        started = time.perf_counter()
        conn = relate.connect(str(vault))
        write_open = round(time.perf_counter() - started, 3)
        conn.close()
        timings = {}
        for name in queries.NAMES:
            params = {"claim": "x"} if name == "timeline" else {}
            seconds, rows = _timed(lambda name=name, params=params: queries.run(vault, name, params, today="2026-12-07"))
            timings[name] = {"seconds": seconds, "rows": len(rows)}
        export_s, summary = _timed(lambda: export.export(vault, folder / "graph", generated_at="2026-12-07T00:00:00Z"))
        files = [p for p in vault.rglob("*") if p.is_file()]
        notebook = report["vaults"][synthetic.NOTEBOOK]
        print(json.dumps({
            "claims_in": args.claims, "sources_in": args.sources,
            "load_ok": report["ok"] and again["ok"], "load_seconds": first_s, "write_seconds": notebook["seconds"],
            "reload_seconds": second_s, "nodes": notebook["nodes"], "links": notebook["links"], "nodes_total": count,
            "open_read_only_and_count_seconds": opens, "open_for_writing_seconds": write_open,
            "queries": timings, "export_seconds": export_s, "export": {k: summary[k] for k in ("nodes", "edges", "references", "queue")},
            "skeleton_bytes": (folder / "graph" / "skeleton.json").stat().st_size,
            "vault_files": len(files), "vault_bytes": sum(p.stat().st_size for p in files),
            "folder": str(folder) if args.keep else None,
        }, ensure_ascii=False, indent=1))
    finally:
        if not args.keep:
            shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
