"""B2b: the planner, the cut of a big file, the retry packs and the ledger with parts.

Every notebook here is invented and lives in a temporary folder. The budget
checks recount each pack from disk with o200k and compare it with models.json
directly, so they do not trust the planner's own numbers.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import random
import re
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

from lastro.cli import main
from lastro.inventory.scan import load_encoding
from lastro.pack import plan as planner
from lastro.pack.render import fill_header, header_values, sources_in
from lastro.pack.split import Unsplittable, cut, outline
from lastro.schema import MODELS_TABLE
from lastro.schema.contracts import PLATFORMS, source_id, validate
from lastro.verify import VerifyError
from lastro.verify.ledger import PackResult, build_ledger, load_manifests, retry_list, retry_parts

ENCODING = load_encoding()
needs_tokens = pytest.mark.skipif(ENCODING is None, reason="o200k_base is not available (tiktoken missing or offline)")

TABLE = json.loads(MODELS_TABLE.read_text(encoding="utf-8"))
BASE = {"claude": 4796, "codex": 17718, "antigravity": 18607}
MODEL = {"claude": "claude-haiku-5-5", "codex": "gpt-6-luna", "antigravity": "gemini-4-hydrogen-low"}
CONTEXT = {"owner": "Ana", "owner_aliases": "Ana, a dona", "agents": "Claude Code, Codex, Antigravity", "notebooks": "alfa, beta, gama, global"}
WORDS = ("regra", "agenda", "pedido", "cliente", "entrega", "prazo", "revisão", "nota", "decisão", "equipe",
         "teste", "servidor", "arquivo", "pasta", "dona", "agente", "semana", "relatório", "cópia", "página")
BIG = ("alfa", "regras/manual.md")


def table_budget(model: str, layer: str) -> tuple[int, int, int]:
    """(piece, call limit, output reserve) straight from models.json."""
    budget = TABLE["budget"]
    chunk = budget["overrides"].get(model, {}).get("chunks", {}).get(layer, budget["targets"][layer]["chunk"])
    limit = min(budget["hard_limit"], int(budget["hard_limit_window_share"] * TABLE["models"][model]["window"] + 1e-6))
    return chunk, limit, budget["targets"][layer]["output_reserve"]


def count(text: str) -> int:
    return len(ENCODING.encode_ordinary(text))


# --- an invented workspace ------------------------------------------------------------


def prose(rng: random.Random, words: int = 12) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(words)) + "."


def note(rng: random.Random, title: str, paragraphs: int, lines: int = 12) -> str:
    out = [f"# {title}", ""]
    for _ in range(paragraphs):
        out += [prose(rng) for _ in range(lines)] + [""]
    return "\n".join(out) + "\n"


def manual(rng: random.Random, sections: int = 50, parts: int = 3, paragraphs: int = 5) -> str:
    """About 165 thousand rendered tokens: larger than every T1 piece. Each section holds a code fence with a '# ' line."""
    out = ["# Manual do caderno alfa", "", prose(rng), ""]
    for s in range(1, sections + 1):
        out += [f"## Seção {s}", ""]
        for k in range(1, parts + 1):
            out += [f"### Parte {s}.{k}", "", "```bash", "# não é título, é comentário", "echo ok", "```", ""]
            for _ in range(paragraphs):
                out += [prose(rng) for _ in range(12)] + [""]
    return "\n".join(out) + "\n"


def corpus_specs() -> list[tuple[str, str, str, str, str, str | None, dict[str, Any]]]:
    """(root, notebook, relpath, layer, file_kind, text, extra fields)."""
    rng = random.Random(7)
    specs: list[tuple[str, str, str, str, str, str | None, dict[str, Any]]] = []
    specs.append(("alfa", "alfa", BIG[1], "T1", "law", manual(rng), {}))
    for n in range(1, 9):
        specs.append(("alfa", "alfa", f"regras/regra-{n:02d}.md", "T1", "law", note(rng, f"Regra {n}", 30), {}))
    for n in range(1, 7):
        specs.append(("beta", "beta", f"regras/regra-{n:02d}.md", "T1", "law", note(rng, f"Regra beta {n}", 30), {}))
    for n in range(1, 11):
        specs.append(("agente-um", "ambiguous", f"memoria-{n:02d}.md", "T1", "memory", note(rng, f"Memória {n}", 4), {"agent_origin": "claude"}))
    specs.append(("global", "global", "CLAUDE.md", "T1", "instructions", note(rng, "Instruções", 3), {}))
    # agendas: the name order is not the date order
    for n, prefix in zip(range(1, 13), "zyxwvutsrqpo"):
        specs.append(("alfa", "alfa", f"agenda/{prefix}-reuniao-2026-11-{n:02d}.md", "T2", "agenda", note(rng, f"Agenda {n}", 15), {}))
    for notebook, folders in (("alfa", ("planos", "notas")), ("beta", ("planos", "notas", "estado")), ("gama", ("planos", "notas", "ideias"))):
        for folder in folders:
            for n in range(1, 6):
                specs.append((notebook, notebook, f"{folder}/{folder}-{n:02d}.md", "T2", "plan", note(rng, f"{folder} {notebook} {n}", 19), {}))
    specs.append(("gama", "gama", "notas/vazia.md", "T2", "other", "", {}))
    for notebook in ("alfa", "beta", "gama"):
        for folder in ("pesquisa", "relatorios", "estudos", "dados", "comparacoes", "revisoes"):
            for n in range(1, 4):
                specs.append((notebook, notebook, f"{folder}/estudo-{n:02d}.md", "T3", "research", note(rng, f"Estudo {notebook} {n}", 30), {}))
    # never packed
    specs.append(("alfa", "alfa", "segredos/chave.md", "T1", "law", None, {"excluded": "secret"}))
    specs.append(("beta", "beta", "vendor/biblioteca.md", "T3", "research", note(rng, "Biblioteca de terceiros", 3), {"excluded": "third_party"}))
    copy_of = specs[1]
    specs.append(("alfa", "alfa", "regras/copia-regra-01.md", "T1", "law", copy_of[5], {"duplicate_of": source_id("alfa", copy_of[2])}))
    return specs


def build_corpus(root: Path) -> dict[str, Any]:
    records = []
    texts = {}
    for src_root, notebook, relpath, layer, kind, text, extra in corpus_specs():
        path = root / "notas" / src_root / relpath
        data = b"" if text is None else text.encode("utf-8")
        if text is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        sid = source_id(src_root, relpath)
        record = {
            "kind": "source", "id": sid, "root": src_root, "notebook": notebook, "relpath": relpath,
            "path": path.as_posix(), "sha256": "0" * 64 if text is None else hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "tokens": 0 if text is None else count(text), "words": len((text or "").split()),
            "layer": layer, "file_kind": kind, "read_mode": "on_demand", "weight_class": "heavy", "agent_origin": None,
            "mtime": "2026-12-01T10:00:00Z", "duplicate_of": None, "links": [], "excluded": None, "tokens_estimated": False,
        }
        record.update(extra)
        assert validate(record, "source") == []
        records.append(record)
        if text is not None:
            texts[sid] = text
    records.sort(key=lambda r: r["id"])
    inventory = root / "inventario" / "inventory.jsonl"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    workspace = root / "workspace.json"
    workspace.write_text(json.dumps({"lastro_workspace": 1, "notebooks": [{"name": "alfa", "profile": "perfis/alfa.yaml"}], "reader": CONTEXT}), encoding="utf-8")
    return {"root": root, "inventory": inventory, "workspace": workspace, "records": records, "texts": texts}


def run_plan(corpus: dict[str, Any], out: Path, *extra: str) -> int:
    return main([
        "audit", "--plan", "--inventory", str(corpus["inventory"]), "--workspace", str(corpus["workspace"]),
        "--out", str(out), "--base", ",".join(f"{p}={n}" for p, n in BASE.items()), *extra,
    ])


def manifests_of(out: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("*/*.json"))]


@pytest.fixture(scope="module")
def planned(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    if ENCODING is None:
        pytest.skip("o200k_base is not available")
    corpus = build_corpus(tmp_path_factory.mktemp("acervo"))
    out = corpus["root"] / "pacotes"
    assert run_plan(corpus, out) == 0
    corpus["out"] = out
    corpus["manifests"] = manifests_of(out)
    return corpus


def eligible(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in records if not r["excluded"] and not r["duplicate_of"]]


# --- the budget ----------------------------------------------------------------------


@needs_tokens
def test_no_pack_passes_its_piece_or_the_call_limit_recounted_from_disk(planned: dict[str, Any]) -> None:
    assert planned["manifests"], "the plan wrote no pack"
    for manifest in planned["manifests"]:
        platform, layer = manifest["platform"], manifest["layer"]
        chunk, limit, reserve = table_budget(MODEL[platform], layer)
        assert manifest["model"] == MODEL[platform] and manifest["retry"] is False
        assert re.fullmatch(rf"{layer}-{platform}-\d{{2}}", manifest["id"])
        text = (planned["out"] / platform / f"{manifest['id']}.txt").read_text(encoding="utf-8")
        header = fill_header(header_values(manifest["id"], layer, CONTEXT))
        assert text.startswith(header.rstrip("\n") + "\n\n")
        content = text[len(header.rstrip("\n")) + 2:]
        content_tokens, header_tokens = count(content), count(header)
        assert content_tokens <= chunk, f"{manifest['id']}: content {content_tokens} over the piece {chunk}"
        assert BASE[platform] + header_tokens + content_tokens + reserve <= limit, manifest["id"]
        assert BASE[platform] + count(text) + reserve <= limit, manifest["id"]
        assert (manifest["content_tokens"], manifest["header_tokens"]) == (content_tokens, header_tokens)
        assert manifest["limit"] == limit and manifest["chunk"] == chunk and manifest["total_tokens"] <= limit
        assert manifest["sources"] == sources_in(text)  # the manifest says what the text holds


@needs_tokens
def test_the_luna_override_and_its_window_shape_the_codex_packs(planned: dict[str, Any]) -> None:
    codex = [m for m in planned["manifests"] if m["platform"] == "codex"]
    assert {m["layer"]: m["chunk"] for m in codex} == {"T1": 110000, "T2": 200000, "T3": 200000}
    assert {m["limit"] for m in codex} == {244800}  # 0.9 x 272 thousand, below the hard limit of 600 thousand
    luna = planner.make_budget(TABLE, "codex", "T2", "gpt-6-luna", BASE["codex"], 1600)
    assert luna.cap == 244800 - BASE["codex"] - 1600 - 40000 < luna.chunk  # the window, not the piece, sets the fill
    t1 = {p: sum(1 for m in planned["manifests"] if m["platform"] == p and m["layer"] == "T1") for p in PLATFORMS}
    assert t1["codex"] > t1["claude"] == t1["antigravity"]  # a smaller piece makes more packs


@needs_tokens
def test_a_pack_over_budget_hands_its_last_files_on_until_every_pack_fits() -> None:
    rng = random.Random(3)
    items = [planner.Item(planner.PackFile(f"s-{n:012d}", "alfa", f"nota-{n}.md", "unknown", note(rng, f"Nota {n}", 4)), 1, 1, 50)
             for n in range(12)]
    budget = dataclasses.replace(planner.make_budget(TABLE, "claude", "T1", "claude-haiku-5-5", BASE["claude"], 1700), chunk=3000)
    packs = planner.build_packs([items], budget, CONTEXT, planner.Tokens(ENCODING))  # the estimate (1 token a file) says one pack
    assert len(packs) > 2 and all(p.content_tokens <= 3000 and p.fits() for p in packs)
    assert [p.id for p in packs] == [f"T1-claude-{n:02d}" for n in range(1, len(packs) + 1)]
    assert [i.sid for p in packs for i in p.items] == [i.sid for i in items]  # same order, nothing lost


def test_a_budget_with_no_room_is_refused() -> None:
    with pytest.raises(planner.PlanError, match="leave"):
        planner.make_budget(TABLE, "codex", "T1", "gpt-6-luna", 240000, 1600)


# --- who reads what --------------------------------------------------------------------


@needs_tokens
def test_every_eligible_file_is_in_exactly_one_pack_per_platform_that_reads_it(planned: dict[str, Any]) -> None:
    seen: dict[tuple[str, str], list[tuple[int, int] | None]] = defaultdict(list)
    for manifest in planned["manifests"]:
        for sid in manifest["sources"]:
            seen[(sid, manifest["platform"])].append(tuple(manifest["parts"][sid]) if sid in manifest["parts"] else None)
    doubled = defaultdict(int)
    for record in eligible(planned["records"]):
        readers = {p for p in PLATFORMS if (record["id"], p) in seen}
        if record["layer"] == "T1":
            assert readers == set(PLATFORMS), record["relpath"]
        else:
            assert len(readers) in (1, 2), record["relpath"]
            doubled[record["layer"]] += len(readers) == 2
        for platform in readers:
            got = seen[(record["id"], platform)]
            if got != [None]:
                total = got[0][1]
                assert total >= 2 and sorted(got) == [(n, total) for n in range(1, total + 1)], (record["relpath"], platform, got)
    for layer in ("T2", "T3"):
        files = sum(1 for r in eligible(planned["records"]) if r["layer"] == layer)
        assert doubled[layer] == max(1, round(0.05 * files)), layer
    cross = [sid for m in planned["manifests"] for sid in m["cross_check"]]
    assert len(cross) == len(set(cross)) == doubled["T2"] + doubled["T3"]


@needs_tokens
def test_excluded_files_and_copies_never_enter_a_pack(planned: dict[str, Any]) -> None:
    left_out = {r["id"] for r in planned["records"] if r["excluded"] or r["duplicate_of"]}
    assert len(left_out) == 3
    packed = {sid for m in planned["manifests"] for sid in m["sources"]}
    texts = "".join(p.read_text(encoding="utf-8") for p in planned["out"].glob("*/*.txt"))
    assert not left_out & packed
    assert not any(sid in texts for sid in left_out)
    summary = json.loads((planned["out"] / "plan-summary.json").read_text(encoding="utf-8"))
    assert (summary["inventory"]["excluded"], summary["inventory"]["duplicates"]) == (2, 1)


@needs_tokens
def test_every_platform_gets_a_mix_of_notebooks_and_agendas_keep_date_order(planned: dict[str, Any]) -> None:
    for layer in ("T2", "T3"):
        for platform in PLATFORMS:
            notebooks = {f["notebook"] for m in planned["manifests"] if m["platform"] == platform and m["layer"] == layer for f in m["files"]}
            assert len(notebooks) >= 2, (layer, platform, notebooks)
    for manifest in planned["manifests"]:
        dates = [f["date"] for f in manifest["files"] if "/agenda/" in "/" + f["relpath"]]
        assert dates == sorted(dates), manifest["id"]
        assert all(re.fullmatch(r"2026-11-\d\d", d) for d in dates)


def doc(sid: str, notebook: str, folder: str, layer: str, tokens: int) -> planner.Doc:
    record = {"id": sid, "root": notebook, "notebook": notebook, "relpath": f"{folder}/{sid}.md", "layer": layer,
              "tokens": tokens, "file_kind": "research", "mtime": "2026-12-01T00:00:00Z"}
    return planner.Doc(record, "", [], "2026-12-01")


def test_t2_goes_in_thirds_and_t3_by_the_configured_shares() -> None:
    docs = [doc(f"s-{layer}{n:04d}", f"nb{n % 3}", f"pasta{n // 50}", layer, 1000) for layer in ("T2", "T3") for n in range(300)]
    docs.sort(key=planner.Doc.affinity)
    readers, cross = planner.assign(docs, planner.Settings(), {(p, layer): 3000 for p in PLATFORMS for layer in ("T1", "T2", "T3")})
    for layer, expected in (("T2", {"claude": 1 / 3, "codex": 1 / 3, "antigravity": 1 / 3}),
                            ("T3", {"antigravity": 0.5, "codex": 0.3, "claude": 0.2})):
        mine = [d for d in docs if d.layer == layer]
        for platform, share in expected.items():
            got = sum(1 for d in mine if readers[d.id][0] == platform) / len(mine)
            assert abs(got - share) < 0.02, (layer, platform, got)
            assert len({d.record["notebook"] for d in mine if readers[d.id][0] == platform}) == 3
        doubled = [d.id for d in mine if len(readers[d.id]) == 2]
        assert len(doubled) == 15 and all(readers[s][0] != readers[s][1] for s in doubled)
    assert set(cross) == {d.id for d in docs if len(readers[d.id]) == 2}
    again, _ = planner.assign(docs, planner.Settings(), {(p, layer): 3000 for p in PLATFORMS for layer in ("T1", "T2", "T3")})
    assert again == readers


# --- the cut of a big file ---------------------------------------------------------------


@needs_tokens
def test_a_big_file_is_cut_at_headings_into_contiguous_parts_that_hold_every_line_once(planned: dict[str, Any]) -> None:
    sid = source_id(*BIG)
    original = planned["texts"][sid].splitlines()
    for platform in PLATFORMS:
        entries = sorted(
            ((f, m) for m in planned["manifests"] if m["platform"] == platform for f in m["files"] if f["source"] == sid),
            key=lambda e: e[0]["part"][0],
        )
        total = entries[0][0]["part"][1]
        assert total >= 2 and [e[0]["part"] for e in entries] == [[n, total] for n in range(1, total + 1)]
        assert len({m["id"] for _, m in entries}) == total  # never two parts of one file in a pack
        rebuilt: list[tuple[int, str]] = []
        expected_first = 1
        for entry, manifest in entries:
            first, last = entry["lines"]
            assert first == expected_first
            expected_first = last + 1
            if first > 1:
                assert original[first - 1].startswith(("## ", "### ")), original[first - 1]  # a heading, not the '# ' in a fence
                assert entry["context"][0] == "# Manual do caderno alfa"
                if original[first - 1].startswith("### "):
                    above = next(line for line in reversed(original[: first - 1]) if line.startswith("## "))
                    assert entry["context"] == ["# Manual do caderno alfa", above]
            text = (planned["out"] / platform / f"{manifest['id']}.txt").read_text(encoding="utf-8").splitlines()
            start = text.index(next(t for t in text if t.startswith(f"=== FILE {sid} ") and f"part {entry['part'][0]} of {total}" in t))
            assert text[start].endswith(f"| lines {first}-{last} ===")
            body = text[start + 1: text.index(f"=== END FILE {sid} ===", start)]
            if entry["context"]:
                assert body[0] == "(headings above this part, not numbered: " + " > ".join(entry["context"]) + ")"
                body = body[1:]
            for line in body:
                number, rest = line.split("| ", 1) if "| " in line else (line.rstrip("|"), "")
                rebuilt.append((int(number), rest))
        assert expected_first == len(original) + 1
        assert rebuilt == list(enumerate(original, 1))


@needs_tokens
def test_a_file_smaller_than_its_piece_is_never_cut(planned: dict[str, Any]) -> None:
    lines = {sid: len(text.splitlines()) for sid, text in planned["texts"].items()}
    for manifest in planned["manifests"]:
        for entry in manifest["files"]:
            if entry["source"] == source_id(*BIG):
                continue
            assert "part" not in entry and entry["source"] not in manifest["parts"]
            assert entry["lines"] == ([1, lines[entry["source"]]] if lines[entry["source"]] else [0, 0])


def test_the_cut_prefers_headings_then_paragraphs_and_ignores_fenced_hashes() -> None:
    lines = [
        "# Título",  # 0
        "intro",  # 1
        "## A",  # 2
        "a1", "a2", "", "a3", "a4", "", "a5",  # 3-9: section A, three paragraphs
        "```", "# comentário no código", "```",  # 10-12
        "## B",  # 13
        "b1", "b2",  # 14-15
    ]
    parts = cut(lines, 50, [10] * len(lines), lambda start, context: 0)
    assert [(s, e) for s, e, _ in parts] == [(0, 2), (2, 6), (6, 9), (9, 13), (13, 16)]
    assert [c for _, _, c in parts] == [(), ("# Título",), ("# Título", "## A"), ("# Título", "## A"), ("# Título",)]
    assert cut(lines, 1000, [10] * len(lines), lambda s, c: 0) == [(0, 16, ())]
    assert 11 not in [at for at, _ in outline(lines).headings]
    with pytest.raises(Unsplittable):
        cut(lines, 50, [10] * 5 + [60] + [10] * 10, lambda s, c: 0)


def test_packs_are_even_and_never_hold_two_parts_of_one_file() -> None:
    def item(sid: str, tokens: int, part: tuple[int, int] | None = None) -> planner.Item:
        return planner.Item(planner.PackFile(sid, "alfa", f"{sid}.md", "unknown", "x", part=part), tokens, 1, 1)

    items = [item("s-a", 300), item("s-b", 300, (1, 2)), item("s-b", 300, (2, 2)), item("s-c", 300), item("s-d", 300)]
    groups = planner.group(items, 1000)
    assert [[(i.sid, i.file.part) for i in g] for g in groups] == [
        [("s-a", None), ("s-b", (1, 2))], [("s-b", (2, 2)), ("s-c", None), ("s-d", None)],
    ]
    even = planner.group([item(f"s-{n}", 100) for n in range(10)], 900)
    assert [len(g) for g in even] == [5, 5]  # two packs of five, not nine and one


# --- determinism, dry run, guard, consumption ---------------------------------------------


@needs_tokens
def test_two_runs_write_the_same_bytes(planned: dict[str, Any]) -> None:
    again = planned["root"] / "pacotes-2"
    assert run_plan(planned, again) == 0

    def files(folder: Path) -> dict[str, bytes]:
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}

    first, second = files(planned["out"]), files(again)
    assert first.keys() == second.keys() and len(first) > 10
    assert first == second


@needs_tokens
def test_a_dry_run_writes_nothing_and_packs_never_go_inside_a_notebook(planned: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    target = planned["root"] / "nada"
    assert run_plan(planned, target, "--dry-run") == 0
    assert not target.exists()
    assert "largest / cap" in capsys.readouterr().out
    assert run_plan(planned, planned["root"] / "notas" / "alfa" / "pacotes") == 1
    assert "inside" in capsys.readouterr().err


def consumption(platform: str, pack: str, pack_tokens: int, input_tokens: int, notes: str | None) -> dict[str, Any]:
    return {
        "kind": "consumption", "platform": platform, "plan": "subscription", "reader_model": MODEL[platform], "pack": pack,
        "pack_tokens_o200k": pack_tokens, "input_tokens": input_tokens, "output_tokens": pack_tokens // 10,
        "duration_s": 1.0, "compacted": False, "started_at": "2026-12-06T23:00:00-03:00", "notes": notes,
    }


@needs_tokens
def test_bases_come_from_the_consumption_log_and_only_a_complete_run_projects(planned: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "consumo.jsonl"
    rows = [
        consumption("claude", "BASE", 0, 5000, None),
        consumption("codex", "BASE", 0, 30000, None),
        consumption("codex", "BASE", 0, 19000, None),
        consumption("claude", "PILOT-01", 100000, 900000, "leitura parcial, parou no arquivo 6"),
        consumption("claude", "PILOT-02", 100000, 2000000, "leitura completa"),
    ]
    assert all(validate(r) == [] for r in rows)
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    bases, runs, notes = planner.read_consumption(log)
    assert bases == {"claude": 5000, "codex": 19000} and list(runs) == ["claude"] and runs["claude"]["pack"] == "PILOT-02" and not notes
    code = main(["audit", "--plan", "--dry-run", "--json", "--inventory", str(planned["inventory"]),
                 "--workspace", str(planned["workspace"]), "--consumption", str(log), "--layers", "T1"])
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["settings"]["base"] == {"claude": 5000, "codex": 19000, "antigravity": BASE["antigravity"]}
    projection = summary["projection"]
    assert projection["claude"]["input_per_pack_token"] == 20.0
    assert projection["claude"]["projected_input_tokens"] == 20 * projection["claude"]["pack_tokens"] > 0
    assert projection["codex"]["run"] is None and projection["antigravity"]["run"] is None
    assert set(summary["by_platform"]["claude"]) == {"T1"}


# --- retry packs and the ledger with parts ---------------------------------------------------


def card(pack: str, sid: str, notebook: str) -> dict[str, Any]:
    return {"kind": "card", "pack": pack, "source": sid, "type": "law", "date": None, "summary": "Ficha de teste.",
            "has_decision": False, "notebook": notebook, "claims": 0}


def write_outputs(outputs: Path, manifest: dict[str, Any], notebooks: dict[str, str], skip: set[str] = frozenset()) -> None:
    folder = outputs / manifest["platform"] / manifest["id"]
    folder.mkdir(parents=True, exist_ok=True)
    lines = [card(manifest["id"], sid, notebooks[sid]) for sid in manifest["sources"] if sid not in skip]
    lines.append({"kind": "batch_done", "pack": manifest["id"], "sources": manifest["sources"]})
    (folder / "out-001.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")


def ledger_rows(verified: Path) -> dict[tuple[str, str], dict[str, str]]:
    import csv

    with open(verified / "ledger.csv", encoding="utf-8", newline="") as handle:
        return {(r["source_id"], r["platform"]): r for r in csv.DictReader(handle)}


@needs_tokens
def test_a_retry_pack_holds_only_what_came_back_missing_and_closes_the_ledger(planned: dict[str, Any], tmp_path: Path) -> None:
    packs = tmp_path / "pacotes"
    shutil.copytree(planned["out"], packs)
    outputs, verified = tmp_path / "saidas", tmp_path / "conferido"
    notebooks = {r["id"]: r["notebook"] for r in planned["records"]}
    big = source_id(*BIG)
    claude_t1 = [m for m in manifests_of(packs) if m["platform"] == "claude" and m["layer"] == "T1"]
    last_part = next(m for m in claude_t1 if big in m["parts"] and m["parts"][big][0] == m["parts"][big][1])
    total = last_part["parts"][big][1]
    lost = next(sid for m in claude_t1 for sid in m["sources"] if sid != big)
    for manifest in claude_t1:
        skip = {lost} & set(manifest["sources"])
        if manifest is last_part:
            skip.add(big)
        write_outputs(outputs, manifest, notebooks, skip)
    verify = ["verify", "--inventory", str(planned["inventory"]), "--packs", str(packs), "--outputs", str(outputs), "--out", str(verified)]
    assert main(verify) == 0  # plan-summary.json sits in the packs folder and is not read as a manifest
    rows = ledger_rows(verified)
    assert rows[(big, "claude")]["status"] == "missing" and rows[(lost, "claude")]["status"] == "missing"
    assert json.loads((verified / "retry.json").read_text(encoding="utf-8"))["claude"] == sorted([big, lost])
    assert json.loads((verified / "retry-parts.json").read_text(encoding="utf-8")) == {"claude": {big: [total]}}
    assert rows[(big, "codex")]["status"] == "pending"

    retry = ["audit", "--retry", "--verified", str(verified), "--packs", str(packs),
             "--inventory", str(planned["inventory"]), "--workspace", str(planned["workspace"])]
    assert main(retry) == 0
    made = [m for m in manifests_of(packs) if m["retry"]]
    assert made and all(re.fullmatch(r"R-T1-claude-\d{2}", m["id"]) for m in made)
    assert sorted(sid for m in made for sid in m["sources"]) == sorted([big, lost])
    assert [m["parts"] for m in made if big in m["sources"]] == [{big: [total, total]}]
    first_lines = next(f["lines"] for f in last_part["files"] if f["source"] == big)
    assert [f["lines"] for m in made for f in m["files"] if f["source"] == big] == [first_lines]
    for manifest in made:
        _, limit, reserve = table_budget(MODEL["claude"], "T1")
        assert manifest["total_tokens"] <= limit and manifest["content_tokens"] <= manifest["chunk"]

    assert main(verify) == 0
    rows = ledger_rows(verified)
    assert rows[(big, "claude")]["status"] == "retry" and rows[(lost, "claude")]["status"] == "retry"
    for manifest in made:
        write_outputs(outputs, manifest, notebooks)
    assert main(verify) == 0
    rows = ledger_rows(verified)
    assert rows[(big, "claude")]["status"] == "carded" and rows[(lost, "claude")]["status"] == "carded"
    assert json.loads((verified / "retry.json").read_text(encoding="utf-8"))["claude"] == []


def manifest(pack: str, sources: list[str], parts: dict[str, list[int]] | None = None, retry: bool = False) -> dict[str, Any]:
    return {"id": pack, "platform": "claude", "layer": "T3", "sources": sources, "retry": retry, "parts": parts or {}}


INVENTORY = [{"id": "s-big", "path": "big.md", "sha256": "0" * 64, "layer": "T3"}, {"id": "s-one", "path": "one.md", "sha256": "0" * 64, "layer": "T3"}]


def statuses(manifests: list[dict[str, Any]], results: dict[str, PackResult | None]) -> dict[str, tuple[str, list[int]]]:
    rows = build_ledger(INVENTORY, manifests, results, {})
    return {r["source_id"]: (r["status"], r.get("parts_missing", [])) for r in rows}


def test_the_ledger_counts_a_split_file_by_its_parts() -> None:
    packs = [
        manifest("T3-claude-01", ["s-one", "s-big"], {"s-big": [1, 3]}),
        manifest("T3-claude-02", ["s-big"], {"s-big": [2, 3]}),
        manifest("T3-claude-03", ["s-big"], {"s-big": [3, 3]}),
    ]
    every = {"T3-claude-01": PackResult({"s-one", "s-big"}), "T3-claude-02": PackResult({"s-big"}), "T3-claude-03": PackResult({"s-big"})}
    assert statuses(packs, every) == {"s-one": ("carded", []), "s-big": ("carded", [])}
    two_lost = {**every, "T3-claude-02": PackResult(), "T3-claude-03": PackResult(invalid_cards={"s-big"})}
    assert statuses(packs, two_lost)["s-big"] == ("invalid", [2, 3])
    one_lost = {**every, "T3-claude-02": PackResult()}
    assert statuses(packs, one_lost)["s-big"] == ("missing", [2])
    assert statuses(packs, {**every, "T3-claude-03": None})["s-big"] == ("pending", [])
    assert statuses(packs[:2], every)["s-big"] == ("pending", [])  # part 3 is in no pack yet: never carded
    rows = build_ledger(INVENTORY, packs, one_lost, {})
    assert retry_list(rows, packs) == {"claude": ["s-big"]} and retry_parts(rows) == {"claude": {"s-big": [2]}}
    again = packs + [manifest("R-T3-claude-01", ["s-big"], {"s-big": [2, 3]}, retry=True)]
    assert statuses(again, {**one_lost, "R-T3-claude-01": None})["s-big"] == ("retry", [])
    assert statuses(again, {**one_lost, "R-T3-claude-01": PackResult({"s-big"})})["s-big"] == ("carded", [])
    assert statuses(again, {**one_lost, "R-T3-claude-01": PackResult()})["s-big"] == ("missing", [2])


def test_parts_in_a_manifest_are_checked_and_summaries_are_not_manifests(tmp_path: Path) -> None:
    folder = tmp_path / "pacotes"
    (folder / "claude").mkdir(parents=True)
    (folder / "plan-summary.json").write_text(json.dumps({"version": 1}), encoding="utf-8")
    good = manifest("T3-claude-01", ["s-big"], {"s-big": [1, 2]})
    (folder / "claude" / "T3-claude-01.json").write_text(json.dumps(good), encoding="utf-8")
    assert [m["id"] for m in load_manifests(folder)] == ["T3-claude-01"]
    for parts in ({"s-big": [3, 2]}, {"s-big": [1, 1]}, {"s-other": [1, 2]}, {"s-big": "1/2"}):
        (folder / "claude" / "T3-claude-01.json").write_text(json.dumps({**good, "parts": parts}), encoding="utf-8")
        with pytest.raises(VerifyError, match="parts"):
            load_manifests(folder)
