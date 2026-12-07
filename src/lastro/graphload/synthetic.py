"""A made-up round of any size, to measure a load. Every name and sentence is invented.

`write_round(folder, claims=3000, sources=2000)` writes, under `folder`:

    workspace.json, profiles/      one notebook ("sintetico") with a vault, and a global notebook
    inventory/                     inventory.jsonl and boot-chain.json, as B1 writes them
    verified/                      verified-claims.jsonl and cards.jsonl, as B2a writes them
    pairs.jsonl, resolutions.jsonl as the pair step writes them

The mix follows the plan's notebook: a tenth of the files are T1, four tenths
T2 and half T3; claims are read in T1 and T2 only; one claim in ten is global;
one in ten is the same sentence in a second file; Claude reads every pack and
Codex a third of them. Same arguments, same bytes.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from lastro.schema.contracts import claim_id, pair_id, source_id

NOTEBOOK = "sintetico"
CATEGORIES = (("rule", 40), ("decision", 25), ("state", 20), ("memory", 15))
SUBJECTS = tuple(f"assunto-{i:02d}" for i in range(40))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")


def write_round(folder: str | Path, claims: int = 3000, sources: int = 2000, seed: int = 7) -> dict[str, Path]:
    """Write the round and return the paths a load needs."""
    rng = random.Random(seed)
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    notes = root / "notes"
    notes.mkdir(exist_ok=True)

    records = []
    for i in range(sources):
        if i < sources // 10:
            layer, kind, folder_name = "T1", "law" if i % 3 else "instructions", "lei"
        elif i < sources // 2:
            layer, kind, folder_name = "T2", ("agenda", "plan", "other")[i % 3], "agenda"
        else:
            layer, kind, folder_name = "T3", "research", "pesquisa"
        relpath = f"{folder_name}/nota-{i:05d}.md"
        records.append({
            "kind": "source", "id": source_id(NOTEBOOK, relpath), "root": NOTEBOOK, "notebook": NOTEBOOK,
            "relpath": relpath, "path": f"notes/{relpath}", "sha256": _sha(relpath), "bytes": 4000,
            "tokens": rng.randint(200, 6000), "words": 700, "layer": layer, "file_kind": kind,
            "read_mode": "unreached", "weight_class": "heavy", "agent_origin": None,
            "mtime": f"2026-{rng.randint(9, 11):02d}-{rng.randint(1, 28):02d}T10:00:00Z",
            "duplicate_of": None, "links": [], "excluded": None,
        })
    ids = [r["id"] for r in records]
    for i, record in enumerate(records):
        record["links"] = sorted({ids[rng.randrange(sources)] for _ in range(2)} - {record["id"]})
        if record["layer"] == "T1":
            record["read_mode"] = "always" if i < 30 else "on_task"
        else:
            record["read_mode"] = "on_demand" if i % 2 else "unreached"
        record["weight_class"] = "daily" if record["read_mode"] in ("always", "on_task") else "heavy"
    records.sort(key=lambda r: r["id"])
    by_layer = {layer: [r for r in records if r["layer"] == layer] for layer in ("T1", "T2", "T3")}

    chain_claude = [r for r in by_layer["T1"] if r["read_mode"] == "always"] + [r for r in by_layer["T1"] if r["read_mode"] == "on_task"][:150]
    chains = {
        "version": 1,
        "agents": {
            "claude": {"chain": [{"order": n, "source_id": r["id"], "relpath": r["relpath"], "root": NOTEBOOK,
                                  "mode": r["read_mode"], "tokens": r["tokens"]} for n, r in enumerate(chain_claude, 1)]},
            "codex": {"chain": [{"order": n, "source_id": r["id"], "relpath": r["relpath"], "root": NOTEBOOK,
                                 "mode": "always", "tokens": r["tokens"]}
                                for n, r in enumerate([r for r in by_layer["T1"] if r["read_mode"] == "always"][:20], 1)]},
            "antigravity": {"chain": []},
        },
    }

    readable = by_layer["T1"] + by_layer["T2"]
    weights = [w for _, w in CATEGORIES]
    verified, by_source = [], {}
    made: list[tuple[str, str, str]] = []  # claim id, source, category
    for n in range(claims):
        source = readable[rng.randrange(len(readable))]
        category = rng.choices([c for c, _ in CATEGORIES], weights)[0]
        repeat = n % 10 == 9 and made
        quote = f"Afirmação inventada número {n // 10 * 10 if repeat else n} sobre o {SUBJECTS[n % 40]}, com texto bastante."
        line = rng.randint(1, 200)
        status = rng.choices(("in_force", "superseded", "revoked", "proposed"), (85, 6, 4, 5))[0]
        date = f"2026-{rng.randint(6, 12):02d}-{rng.randint(1, 28):02d}" if rng.random() < 0.7 else None
        claim = {
            "kind": "claim", "pack": "T1-claude-01", "source": source["id"], "line_start": line, "line_end": line,
            "quote": quote, "statement": quote, "category": category,
            "authority": rng.choice(("owner_quote", "owner_approved", "agent_note")), "status": status,
            "notebook": "global" if n % 10 == 3 else NOTEBOOK, "confidence": "high" if rng.random() < 0.8 else "low",
            "date": date, "subject": SUBJECTS[n % 40],
        }
        cid = claim_id(source["id"], quote)
        platforms = ("claude", "codex") if n % 3 == 0 else ("claude",)
        for platform in platforms:
            verified.append({"claim": {**claim, "pack": f"T1-{platform}-01"}, "claim_id": cid, "line_fix": None,
                             "platform": platform, "pack": f"T1-{platform}-01"})
        made.append((cid, source["id"], category))
        by_source[source["id"]] = by_source.get(source["id"], 0) + 1
    cards = []
    for record in records:
        cards.append({"card": {"kind": "card", "pack": "T1-claude-01", "source": record["id"], "type": record["file_kind"],
                               "date": None, "summary": f"Ficha inventada de {record['relpath']}.",
                               "has_decision": record["file_kind"] == "agenda", "notebook": NOTEBOOK,
                               "claims": by_source.get(record["id"], 0)},
                      "platform": "claude", "pack": "T1-claude-01"})

    pairs, resolutions = [], []
    rules = [m for m in made if m[2] in ("rule", "decision", "memory")]
    for k in range(min(300, len(rules) // 2)):
        (a, _, _), (b, _, _) = rules[2 * k], rules[2 * k + 1]
        if a == b:
            continue
        verdict = ("copy", "supersedes", "conflicts")[k % 3] if k < 300 else "unrelated"
        winner = "a" if verdict != "conflicts" else None
        pid = pair_id(a, b)
        pairs.append({"kind": "pair", "id": pid, "a": a, "b": b, "verdict": verdict, "winner": winner,
                      "confidence": "high", "why": "Par inventado.", "judge": "claude-sonnet-5-5", "level": "medium"})
        if verdict != "copy" and len(resolutions) < 100:
            resolutions.append({"kind": "resolution", "id": f"r-{k:04d}", "pair": pid, "a": a, "b": b, "notebook": NOTEBOOK,
                                "resolution_kind": "conflict" if verdict == "conflicts" else "superseded_cited",
                                "priority": ("blocking", "important", "can_wait")[k % 3], "proposal": "Proposta inventada.",
                                "winner": winner, "rule_applied": "owner_decides" if winner is None else "newer_same_level",
                                "status": "open"})

    _jsonl(root / "inventory" / "inventory.jsonl", records)
    (root / "inventory" / "boot-chain.json").write_text(json.dumps(chains, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _jsonl(root / "verified" / "verified-claims.jsonl", verified)
    _jsonl(root / "verified" / "cards.jsonl", cards)
    _jsonl(root / "pairs.jsonl", pairs)
    _jsonl(root / "resolutions.jsonl", resolutions)
    profiles = root / "profiles"
    profiles.mkdir(exist_ok=True)
    (profiles / "sintetico.json").write_text(json.dumps({"lastro_profile": 1, "notebook": NOTEBOOK, "root": "../notes"}), encoding="utf-8")
    (profiles / "global.json").write_text(json.dumps({"lastro_profile": 1, "notebook": "global", "root": "../notes", "include": ["global/**"]}), encoding="utf-8")
    workspace = root / "workspace.json"
    workspace.write_text(json.dumps({
        "lastro_workspace": 1,
        "notebooks": [{"name": NOTEBOOK, "profile": "profiles/sintetico.json", "vault": "vault-sintetico"}],
        "global": {"name": "global", "profile": "profiles/global.json"},
    }), encoding="utf-8")
    return {"workspace": workspace, "inventory": root / "inventory", "verified": root / "verified",
            "pairs": root / "pairs.jsonl", "resolutions": root / "resolutions.jsonl", "vault": root / "vault-sintetico",
            "out": root / "load-out"}
