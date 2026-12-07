"""B2a: the quote checker, the output validator, the reading ledger and the uncovered marks.

Every file here is invented and lives in tmp_path.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from lastro.cli import main
from lastro.schema import contracts as c
from lastro.verify import VerifyError
from lastro.verify.ledger import load_manifests
from lastro.verify.marks import MarkSet, load_profiles, uncovered
from lastro.verify.outputs import batch_files, read_output
from lastro.verify.quotes import SourceText, check_quote

# --- a notebook file, numbered by hand -------------------------------------------

LINES_A = [
    "# Regras do caderno",  # 1
    "",  # 2
    "## Publicação",  # 3
    "- ✅ Regra 01/11: o agente pede o ok da dona antes de publicar qualquer texto no blog.",  # 4
    "- NUNCA publicar sem revisão.",  # 5
    "- O relatório semanal sai toda sexta às dez horas, com os números da semana.",  # 6
    "",  # 7
    "## Decisões",  # 8
    "Decisão 05/12: a dona trocou o servidor de testes pelo servidor novo da equipe.",  # 9
    "A conta antiga do fórum foi encerrada em 02/11 e não deve mais receber respostas.",  # 10
    '"Quero tudo revisado por duas pessoas", disse a dona na reunião de outubro.',  # 11
    "",  # 12
    "## Ferramentas",  # 13
    "O backup roda toda noite e guarda as cópias por trinta dias no disco externo.",  # 14
    "Commits saem só com o nome da dona, sem trailer de ferramenta.",  # 15
    "",  # 16
    "## Texto corrido",  # 17
    "O agente nunca apaga",  # 18
    "a pasta compartilhada.",  # 19
    "| Regra | Motivo |",  # 20
    "|---|---|",  # 21
    "| Sempre testar antes | evita retrabalho |",  # 22
    "- 🔴 [NUNCA apagar o backup](nota-backup.md)",  # 23
    "A dona disse: “o servidor velho sai do ar na sexta que vem”.",  # 24
    "O backup roda toda noite e guarda as cópias por trinta dias no disco externo.",  # 25
]
TEXT_A = "\n".join(LINES_A) + "\n"
TEXT_B = "# Agenda\n\nA reserva da sala foi confirmada para o dia 14 de março, com café e água para todos.\n"


def claim(source: str, quote: str, line_start: int = 1, line_end: int | None = None, pack: str = "P1", **extra: Any) -> dict[str, Any]:
    record = {
        "kind": "claim", "pack": pack, "source": source, "line_start": line_start,
        "line_end": line_end or line_start, "quote": quote, "statement": "Uma afirmação do caderno.",
        "category": "rule", "authority": "agent_note", "status": "in_force", "notebook": "notas",
        "confidence": "high",
    }
    record.update(extra)
    return record


def card(source: str, pack: str = "P1", **extra: Any) -> dict[str, Any]:
    record = {
        "kind": "card", "pack": pack, "source": source, "type": "law", "date": None,
        "summary": "Regras do caderno de testes.", "has_decision": True, "notebook": "notas", "claims": 1,
    }
    record.update(extra)
    return record


SOURCES = {"s-a": SourceText(TEXT_A), "s-b": SourceText(TEXT_B)}


def check(quote: str, source: str = "s-a", line_start: int = 1, line_end: int | None = None):
    record = claim(source, quote, line_start, line_end)
    assert c.validate(record) == []  # the checker only ever sees valid claims
    return check_quote(record, SOURCES[source])


# --- quotes: 20 planted fakes, all caught ------------------------------------------

FAKES = [
    ("paraphrase", "o agente pede autorização da dona antes de publicar qualquer texto no blog", "s-a"),
    ("paraphrase", "o relatório da semana sai todas as sextas às dez horas com os números", "s-a"),
    ("word swapped", "o agente pede o ok da dona antes de publicar qualquer texto no site", "s-a"),
    ("word swapped", "O backup roda toda noite e guarda as cópias por vinte dias no disco externo.", "s-a"),
    ("word swapped", "a dona trocou o servidor de testes pelo servidor antigo da equipe", "s-a"),
    ("case changed", "o Agente pede o ok da dona antes de publicar qualquer texto no blog", "s-a"),
    ("word added", "o agente sempre pede o ok da dona antes de publicar qualquer texto no blog", "s-a"),
    ("word added", "A conta antiga do fórum foi encerrada em 02/11 e não deve mais receber novas respostas.", "s-a"),
    ("comma added", "O backup roda toda noite, e guarda as cópias por trinta dias no disco externo.", "s-a"),
    ("word dropped", "O relatório semanal sai toda sexta às horas, com os números da semana.", "s-a"),
    ("accent dropped", "Decisao 05/12: a dona trocou o servidor de testes pelo servidor novo da equipe.", "s-a"),
    ("accent dropped", "A conta antiga do forum foi encerrada em 02/11 e não deve mais receber respostas.", "s-a"),
    ("accent dropped", "O relatório semanal sai toda sexta as dez horas, com os números da semana.", "s-a"),
    ("two lines that are not next to each other", "o agente pede o ok da dona antes de publicar qualquer texto no blog. O backup roda toda noite", "s-a"),
    ("two lines that are not next to each other", "NUNCA publicar sem revisão. Commits saem só com o nome da dona", "s-a"),
    ("two lines that are not next to each other", 'pelo servidor novo da equipe. "Quero tudo revisado por duas pessoas", disse a dona', "s-a"),
    ("quote from another file", "A reserva da sala foi confirmada para o dia 14 de março", "s-a"),
    ("quote from another file", "confirmada para o dia 14 de março, com café e água para todos", "s-a"),
    ("starts inside a word", "gente pede o ok da dona antes de publicar qualquer texto", "s-a"),
    ("ends inside a word", "o agente pede o ok da dona antes de publicar qualquer tex", "s-a"),
]


def test_twenty_planted_fakes_are_twenty_caught() -> None:
    assert len(FAKES) == 20
    caught = [quote for _, quote, source in FAKES if not check(quote, source).ok]
    assert len(caught) == 20, [q for _, q, _ in FAKES if q not in caught]


@pytest.mark.parametrize("kind,quote,source", FAKES, ids=[f"{i:02d}-{f[0]}" for i, f in enumerate(FAKES, 1)])
def test_each_fake_is_invented_with_a_reason(kind: str, quote: str, source: str) -> None:
    result = check(quote, source)
    assert result.status == "invented"
    assert result.reason and result.lines is None and result.line_fix is None


@pytest.mark.parametrize("quote,source,lines", [
    # the true text behind the fakes, so a fake fails for its change and not by accident
    ("o agente pede o ok da dona antes de publicar qualquer texto no blog", "s-a", (4, 4)),
    ("A conta antiga do fórum foi encerrada em 02/11 e não deve mais receber respostas.", "s-a", (10, 10)),
    ("A reserva da sala foi confirmada para o dia 14 de março", "s-b", (3, 3)),
    ("confirmada para o dia 14 de março, com café e água para todos", "s-b", (3, 3)),
    ("Decisão 05/12: a dona trocou o servidor de testes pelo servidor novo da equipe.", "s-a", (9, 9)),
])
def test_the_true_quotes_behind_the_fakes_pass(quote: str, source: str, lines: tuple[int, int]) -> None:
    result = check(quote, source, *lines)
    assert result.ok and result.lines == lines and result.line_fix is None


# --- quotes: short rules ------------------------------------------------------------

@pytest.mark.parametrize("quote,lines", [
    ("NUNCA publicar sem revisão.", (5, 5)),
    ("NUNCA publicar sem revisão", (5, 5)),
    ("- NUNCA publicar sem revisão.", (5, 5)),
    ("**NUNCA publicar sem revisão.**", (5, 5)),
    ("NUNCA apagar o backup", (23, 23)),  # the text of a link in a list item
    ("Sempre testar antes", (22, 22)),  # a table cell
    ("O agente nunca apaga a pasta compartilhada.", (18, 19)),  # one sentence wrapped over two lines
    ("✅ Regra 01/11", (4, 4)),  # closed by ": ", and the emoji is decoration
])
def test_a_true_short_rule_passes(quote: str, lines: tuple[int, int]) -> None:
    result = check(quote, "s-a", *lines)
    assert result.ok, result.reason
    assert result.lines == lines


@pytest.mark.parametrize("quote", ["NUNCA publicar", "pede o ok da dona", "trocou o servidor de testes", "publicar sem revisão"])
def test_a_short_quote_that_is_only_part_of_a_sentence_falls(quote: str) -> None:
    result = check(quote)
    assert not result.ok
    assert "whole sentence" in (result.reason or "")


def test_a_short_quote_that_is_nowhere_is_not_in_the_source() -> None:
    result = check("NUNCA usar a impressora")
    assert not result.ok and "not in the source" in (result.reason or "")


# --- quotes: what is ignored, and only that ---------------------------------------------

@pytest.mark.parametrize("quote,lines", [
    ("o agente pede  o ok da dona\n antes de publicar   qualquer texto no blog", (4, 4)),
    ("\to agente pede o ok da dona antes de publicar qualquer texto no blog ", (4, 4)),
    ("pelo servidor novo da equipe. A conta antiga do fórum foi encerrada", (9, 10)),
    ("pelo servidor novo da equipe.\nA conta antiga do fórum foi encerrada", (9, 10)),
    ("“Quero tudo revisado por duas pessoas”, disse a dona na reunião", (11, 11)),
    ("A dona disse: \"o servidor velho sai do ar na sexta que vem\".", (24, 24)),  # curly in the file, straight here
])
def test_spaces_line_breaks_and_quotation_marks_do_not_count(quote: str, lines: tuple[int, int]) -> None:
    result = check(quote, "s-a", *lines)
    assert result.ok, result.reason
    assert result.lines == lines and result.line_fix is None


@pytest.mark.parametrize("quote,lines", [
    ('0011| "Quero tudo revisado por duas pessoas", disse a dona na reunião de outubro.', (11, 11)),
    ("0009| pelo servidor novo da equipe.\n0010| A conta antiga do fórum foi encerrada em 02/11", (9, 10)),
    ("pelo servidor novo da equipe. 0010| A conta antiga do fórum foi encerrada em 02/11", (9, 10)),
    ("0005| - NUNCA publicar sem revisão.", (5, 5)),
])
def test_a_line_number_copied_from_the_pack_is_tolerated(quote: str, lines: tuple[int, int]) -> None:
    result = check(quote, "s-a", *lines)
    assert result.ok, result.reason
    assert result.lines == lines


def test_a_quote_away_from_its_lines_passes_with_the_right_lines() -> None:
    result = check("Commits saem só com o nome da dona, sem trailer de ferramenta.", "s-a", 2, 2)
    assert result.ok and result.lines == (15, 15) and result.line_fix == (15, 15)


def test_two_lines_off_is_inside_the_margin_and_three_is_not() -> None:
    assert check("Commits saem só com o nome da dona, sem trailer de ferramenta.", "s-a", 13, 13).line_fix is None
    assert check("Commits saem só com o nome da dona, sem trailer de ferramenta.", "s-a", 17, 17).line_fix is None
    assert check("Commits saem só com o nome da dona, sem trailer de ferramenta.", "s-a", 12, 12).line_fix == (15, 15)


def test_a_quote_found_twice_takes_the_nearest_occurrence() -> None:
    quote = "O backup roda toda noite e guarda as cópias por trinta dias no disco externo."
    assert check(quote, "s-a", 24, 24).lines == (25, 25)
    assert check(quote, "s-a", 13, 14).lines == (14, 14)
    far = check(quote, "s-a", 1, 1)
    assert far.lines == (14, 14) and far.line_fix == (14, 14)


# --- the output validator ---------------------------------------------------------------

def write_jsonl(path: Path, lines: list[Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(line if isinstance(line, str) else json.dumps(line, ensure_ascii=False) for line in lines) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_the_output_validator_sorts_lines_and_says_why(tmp_path: Path) -> None:
    pair = {"kind": "pair", "id": "p-1", "a": "c-1", "b": "c-2", "verdict": "copy", "winner": None,
            "confidence": "high", "why": "Mesma frase.", "judge": "j", "level": "cheap"}
    no_summary = card("s-a")
    no_summary.pop("summary")
    path = write_jsonl(tmp_path / "P1.jsonl", [
        claim("s-a", "NUNCA publicar sem revisão.", 5),  # 1
        '{"kind": "claim", "pack": "P1", "source": ',  # 2 cut in the middle
        card("s-a", mood="calmo"),  # 3 a field the format does not have
        claim("s-a", "NUNCA publicar sem revisão.", 5, pack="P2"),  # 4 another pack
        "",  # 5 blank: skipped
        pair,  # 6 not a reader record
        {"kind": "batch_done", "pack": "P1", "sources": ["s-a"]},  # 7
        "[1, 2]",  # 8
        no_summary,  # 9
    ])
    out = read_output(path, "P1")
    assert out.lines == 8 and out.valid == 2
    assert [n for _, n, _ in out.claims] == [1] and [n for _, n, _ in out.batches] == [7] and out.cards == []
    assert {name for name, _, _ in out.claims} == {"P1.jsonl"} and {i["file"] for i in out.invalid} == {"P1.jsonl"}
    reasons = {item["line"]: (item["reason"], item["detail"]) for item in out.invalid}
    assert set(reasons) == {2, 3, 4, 6, 8, 9}
    assert reasons[2][0] == "not_json"
    assert reasons[3] == ("invalid_record", "mood is not a field of card")
    assert reasons[4][0] == "wrong_pack" and "'P2'" in reasons[4][1]
    assert reasons[6][0] == "not_reader_record"
    assert reasons[8] == ("invalid_record", "the record is not a JSON object")
    assert reasons[9] == ("invalid_record", "summary is missing")
    by_line = {item["line"]: item for item in out.invalid}
    assert by_line[9]["kind"] == "card" and by_line[9]["source"] == "s-a"
    assert "text" in by_line[2] and "record" in by_line[3]


def test_a_line_that_is_not_utf8_is_invalid(tmp_path: Path) -> None:
    path = tmp_path / "P1.jsonl"
    path.write_bytes(json.dumps(card("s-a")).encode() + b"\n" + b'{"kind": "card", "summary": "\xe9"}\n')
    out = read_output(path, "P1")
    assert len(out.cards) == 1 and [i["reason"] for i in out.invalid] == ["not_utf8"]


# --- a whole round on disk ----------------------------------------------------------------

def source_record(root: Path, sid: str, name: str, text: str | None, **extra: Any) -> dict[str, Any]:
    path = root / "acervo" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if text is not None:
        path.write_text(text, encoding="utf-8", newline="\n")
    data = path.read_bytes() if path.exists() else b""
    record = {
        "kind": "source", "id": sid, "root": "notas", "notebook": "notas", "relpath": name,
        "path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "tokens": 10,
        "words": 10, "layer": "T1", "file_kind": "law", "read_mode": "always", "weight_class": "daily",
        "mtime": "2026-12-06T10:00:00", "duplicate_of": None, "excluded": None,
    }
    record.update(extra)
    assert c.validate(record) == []
    return record


def write_round(root: Path, inventory: list[dict[str, Any]], manifests: list[dict[str, Any]], outputs: dict[tuple[str, str], list[Any]]) -> dict[str, Path]:
    write_jsonl(root / "inventory.jsonl", inventory)
    (root / "packs").mkdir(parents=True, exist_ok=True)
    for manifest in manifests:
        (root / "packs" / f"{manifest['id']}.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "outputs").mkdir(parents=True, exist_ok=True)
    for (platform, pack), lines in outputs.items():
        write_jsonl(root / "outputs" / platform / f"{pack}.jsonl", lines)
    return {"inventory": root / "inventory.jsonl", "packs": root / "packs", "outputs": root / "outputs", "out": root / "out"}


def run_cli(paths: dict[str, Path], *extra: str) -> int:
    return main([
        "verify", "--inventory", str(paths["inventory"]), "--packs", str(paths["packs"]),
        "--outputs", str(paths["outputs"]), "--out", str(paths["out"]), *extra,
    ])


def read_ledger(out: Path) -> dict[tuple[str, str], dict[str, str]]:
    with open(out / "ledger.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert tuple(rows[0].keys()) == c.LEDGER_COLUMNS
    return {(row["source_id"], row["platform"]): row for row in rows}


@pytest.fixture
def round_files(tmp_path: Path) -> dict[str, Path]:
    inventory = [
        source_record(tmp_path, "s-a", "regras.md", TEXT_A),
        source_record(tmp_path, "s-b", "agenda.md", TEXT_B),
        source_record(tmp_path, "s-c", "plano.md", "# Plano\n\nNada decidido ainda.\n"),
        source_record(tmp_path, "s-d", "segredos.md", "senha fictícia\n", excluded="secret"),
        source_record(tmp_path, "s-e", "copia-regras.md", TEXT_A, duplicate_of="s-a"),
        source_record(tmp_path, "s-f", "estado.md", "# Estado\n\nO site novo entra no ar em janeiro, depois dos testes.\n"),
        source_record(tmp_path, "s-g", "solta.md", "# Solta\n\nUma nota que nenhum pacote leva.\n"),
        source_record(tmp_path, "s-h", "pesquisa.md", "# Pesquisa\n\nComparação de três ferramentas de busca.\n", layer="T3"),
    ]
    manifests = [
        {"id": "T1-claude-01", "platform": "claude", "layer": "T1", "sources": ["s-a", "s-b", "s-f"]},
        {"id": "T1-codex-01", "platform": "codex", "layer": "T1", "sources": ["s-c", "s-f"]},
        {"id": "T3-claude-01", "platform": "claude", "layer": "T3", "sources": ["s-h"]},
    ]
    long_summary = card("s-c", pack="T1-codex-01", summary="x" * 400)
    outputs = {
        ("claude", "T1-claude-01"): [
            claim("s-a", "NUNCA publicar sem revisão.", 5, pack="T1-claude-01"),
            claim("s-a", "Commits saem só com o nome da dona, sem trailer de ferramenta.", 2, pack="T1-claude-01"),
            claim("s-a", "o agente sempre pede o ok da dona antes de publicar qualquer texto no blog", 4, pack="T1-claude-01"),
            card("s-a", pack="T1-claude-01", claims=3),
            card("s-f", pack="T1-claude-01", claims=0),
            {"kind": "batch_done", "pack": "T1-claude-01", "sources": ["s-a", "s-b", "s-f"]},
        ],
        ("codex", "T1-codex-01"): [
            card("s-f", pack="T1-codex-01", claims=0),
            long_summary,
            '{"kind": "card", "pack": "T1-codex-01"',
        ],
    }
    return write_round(tmp_path, inventory, manifests, outputs)


def test_the_ledger_has_every_source_and_the_retry_list_the_missing_and_invalid(round_files: dict[str, Path]) -> None:
    assert run_cli(round_files) == 0
    out = round_files["out"]
    ledger = read_ledger(out)
    assert {key: row["status"] for key, row in ledger.items()} == {
        ("s-a", "claude"): "carded",
        ("s-b", "claude"): "missing",
        ("s-c", "codex"): "invalid",
        ("s-d", ""): "excluded",
        ("s-e", ""): "duplicate",
        ("s-f", "claude"): "carded",
        ("s-f", "codex"): "carded",
        ("s-g", ""): "pending",
        ("s-h", "claude"): "pending",
    }
    assert ledger[("s-a", "claude")]["claims"] == "2" and ledger[("s-a", "claude")]["pack"] == "T1-claude-01"
    assert all(row["status"] in c.LEDGER_STATUSES for row in ledger.values())
    assert json.loads((out / "retry.json").read_text(encoding="utf-8")) == {"claude": ["s-b"], "codex": ["s-c"]}


MD_SOURCE = (
    "- **Revisão manual da dona** no lugar do crítico automático hoje (economia de tokens e de render).\n"
    "- Nunca usar curinga `*.exemplo.test` com `tls internal` no servidor.\n"
    "- A *única* exceção vale para o painel interno de testes.\n"
)


def test_a_quote_that_only_dropped_emphasis_passes_marked_relaxed() -> None:
    source = SourceText(MD_SOURCE)
    claim = {"quote": "Revisão manual da dona no lugar do crítico automático hoje (economia de tokens e de render).",
             "line_start": 1, "line_end": 1}
    result = check_quote(claim, source)
    assert result.ok and result.markdown_relaxed and result.lines == (1, 1)
    short = check_quote({"quote": "Nunca usar curinga *.exemplo.test com tls internal no servidor.", "line_start": 2, "line_end": 2}, source)
    assert short.ok and short.markdown_relaxed
    italic = check_quote({"quote": "A única exceção vale para o painel interno de testes.", "line_start": 3, "line_end": 3}, source)
    assert italic.ok and italic.markdown_relaxed
    strict = check_quote({"quote": "**Revisão manual da dona** no lugar do crítico automático hoje", "line_start": 1, "line_end": 1}, source)
    assert strict.ok and not strict.markdown_relaxed
    assert c.claim_id("s-a", claim["quote"]) == c.claim_id("s-a", "**Revisão manual da dona** no lugar do crítico automático hoje (economia de tokens e de render).")


@pytest.mark.parametrize("quote", [
    "O agente usa sempre o navegador de depuração (perfil separado, aberto por `scripts/abrir.ps1`).",  # bold out, backticks kept
    "O agente usa sempre o navegador de depuração (perfil separado, aberto por scripts/abrir.ps1).",  # both out
    "**O agente usa sempre o navegador de depuração** (perfil separado, aberto por scripts/abrir.ps1).",  # backticks out
])
def test_every_mix_of_dropped_bold_and_backticks_passes(quote: str) -> None:
    source = SourceText("- **O agente usa sempre o navegador de depuração** (perfil separado, aberto por `scripts/abrir.ps1`).\n")
    result = check_quote({"quote": quote, "line_start": 1, "line_end": 1}, source)
    assert result.ok and result.markdown_relaxed


def test_a_long_quote_that_kept_only_the_link_text_passes_relaxed() -> None:
    source = SourceText("- [Revisão semanal na terça com a lista inteira](notas/revisao.md) e o resumo no [[painel|painel da equipe]] depois.\n")
    claim = {"quote": "Revisão semanal na terça com a lista inteira e o resumo no painel da equipe depois.",
             "line_start": 1, "line_end": 1}
    result = check_quote(claim, source)
    assert result.ok and result.markdown_relaxed
    wrong = {"quote": "Revisão semanal na quarta com a lista inteira e o resumo no painel da equipe depois.",
             "line_start": 1, "line_end": 1}
    assert not check_quote(wrong, source).ok


@pytest.mark.parametrize("quote", [
    "Revisão manual da dona no lugar do crítico humano hoje (economia de tokens e de render).",  # word swapped
    "Revisao manual da dona no lugar do crítico automático hoje (economia de tokens e de render).",  # accent dropped
    "Revisão manual da dona no lugar do crítico automático hoje (economia de tokens).",  # words left out
    "revisão manual da dona no lugar do crítico automático hoje (economia de tokens e de render).",  # case
])
def test_without_emphasis_a_changed_word_is_still_invented(quote: str) -> None:
    result = check_quote({"quote": quote, "line_start": 1, "line_end": 1}, SourceText(MD_SOURCE))
    assert not result.ok


def test_the_round_writes_verified_rejected_cards_and_a_summary(round_files: dict[str, Path]) -> None:
    assert run_cli(round_files) == 0
    out = round_files["out"]
    verified = [json.loads(line) for line in (out / "verified-claims.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [set(v) for v in verified] == [{"claim", "claim_id", "line_fix", "markdown_relaxed", "platform", "pack"}] * 2
    assert all(c.validate(v["claim"]) == [] for v in verified)  # the claim record stays as the reader wrote it
    commit = next(v for v in verified if v["claim"]["quote"].startswith("Commits"))
    assert commit["line_fix"] == [15, 15] and commit["claim_id"] == c.claim_id("s-a", commit["claim"]["quote"])
    assert next(v for v in verified if v is not commit)["line_fix"] is None
    rejected = [json.loads(line) for line in (out / "rejected.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sorted(r["reason"] for r in rejected) == ["invalid_record", "invented", "not_json"]
    cards = [json.loads(line) for line in (out / "cards.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sorted((x["platform"], x["card"]["source"]) for x in cards) == [("claude", "s-a"), ("claude", "s-f"), ("codex", "s-f")]
    summary = json.loads((out / "verify-summary.json").read_text(encoding="utf-8"))
    claude = summary["by_pack"]["T1-claude-01"]
    assert (claude["lines"], claude["valid"], claude["invalid"]) == (6, 6, 0)
    assert (claude["claims"], claude["invented"], claude["invented_pct"], claude["line_mismatch"], claude["cards_missing"]) == (3, 1, 33.33, 1, 1)
    codex = summary["by_pack"]["T1-codex-01"]
    assert (codex["lines"], codex["valid"], codex["invalid"], codex["cards_missing"]) == (3, 1, 2, 1)
    assert summary["by_pack"]["T3-claude-01"]["output"] is None
    assert summary["platforms"]["claude"]["packs_pending"] == 1
    assert summary["ledger"]["missing"] == 1 and summary["retry"] == {"claude": 1, "codex": 1}
    assert "skipped" in summary["marks"] and not (out / "marks-uncovered.json").exists()


def test_a_retry_pack_takes_over_a_missing_source(round_files: dict[str, Path]) -> None:
    retry = {"id": "R1-claude-01", "platform": "claude", "layer": "T1", "sources": ["s-b"], "retry": True}
    (round_files["packs"] / "R1-claude-01.json").write_text(json.dumps(retry), encoding="utf-8")
    assert run_cli(round_files) == 0
    row = read_ledger(round_files["out"])[("s-b", "claude")]
    assert (row["status"], row["pack"], row["retry_pack"]) == ("retry", "T1-claude-01", "R1-claude-01")
    assert json.loads((round_files["out"] / "retry.json").read_text(encoding="utf-8"))["claude"] == []
    write_jsonl(round_files["outputs"] / "claude" / "R1-claude-01.jsonl", [card("s-b", pack="R1-claude-01", claims=0)])
    assert run_cli(round_files) == 0
    assert read_ledger(round_files["out"])[("s-b", "claude")]["status"] == "carded"


def test_a_changed_or_missing_source_rejects_its_claims_and_the_run_goes_on(round_files: dict[str, Path], tmp_path: Path) -> None:
    (tmp_path / "acervo" / "regras.md").write_text(TEXT_A + "Uma linha nova.\n", encoding="utf-8", newline="\n")
    lines = (round_files["outputs"] / "claude" / "T1-claude-01.jsonl").read_text(encoding="utf-8").splitlines()
    lines.insert(0, json.dumps(claim("s-f", "O site novo entra no ar em janeiro, depois dos testes.", 3, pack="T1-claude-01")))
    (round_files["outputs"] / "claude" / "T1-claude-01.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "acervo" / "estado.md").unlink()
    assert run_cli(round_files) == 0
    out = round_files["out"]
    rejected = [json.loads(line) for line in (out / "rejected.jsonl").read_text(encoding="utf-8").splitlines()]
    reasons = sorted(r["reason"] for r in rejected if r["pack"] == "T1-claude-01")
    assert reasons == ["source_changed"] * 3 + ["source_missing"]
    summary = json.loads((out / "verify-summary.json").read_text(encoding="utf-8"))
    assert summary["source_problems"] == {"source_changed": ["s-a"], "source_missing": ["s-f"]}
    assert summary["by_pack"]["T1-claude-01"]["invented"] == 0  # not the reader's fault


def test_a_record_about_a_file_outside_the_pack_is_refused(round_files: dict[str, Path]) -> None:
    write_jsonl(round_files["outputs"] / "claude" / "T1-claude-01.jsonl", [
        claim("s-c", "Nada decidido ainda.", 3, pack="T1-claude-01"),
        card("s-c", pack="T1-claude-01"),
    ])
    assert run_cli(round_files) == 0
    rejected = [json.loads(line) for line in (round_files["out"] / "rejected.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["reason"] for r in rejected if r["pack"] == "T1-claude-01"] == ["source_not_in_pack"] * 2


def test_a_wrong_manifest_stops_the_run_with_its_name(round_files: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    (round_files["packs"] / "bad.json").write_text(json.dumps({"id": "x y", "platform": "other", "layer": "T9", "sources": []}), encoding="utf-8")
    with pytest.raises(VerifyError, match="bad.json"):
        load_manifests(round_files["packs"])
    assert run_cli(round_files) == 1
    assert "bad.json" in capsys.readouterr().err


# --- one file per batch ---------------------------------------------------------------------

def to_batches(paths: dict[str, Path], platform: str, pack: str, files: dict[str, list[Any]]) -> Path:
    """Replace a pack's single output file with a folder of batch files."""
    (paths["outputs"] / platform / f"{pack}.jsonl").unlink()
    folder = paths["outputs"] / platform / pack
    for name, lines in files.items():
        write_jsonl(folder / name, lines)
    return folder


def claude_lines(paths: dict[str, Path]) -> list[str]:
    return (paths["outputs"] / "claude" / "T1-claude-01.jsonl").read_text(encoding="utf-8").splitlines()


def load(out: Path, name: str) -> Any:
    text = (out / name).read_text(encoding="utf-8")
    return json.loads(text) if name.endswith(".json") else [json.loads(line) for line in text.splitlines()]


def test_a_folder_of_three_batches_reads_as_the_single_file_did(round_files: dict[str, Path]) -> None:
    assert run_cli(round_files) == 0
    out = round_files["out"]
    before = (read_ledger(out), [v["claim_id"] for v in load(out, "verified-claims.jsonl")], load(out, "retry.json"))
    lines = claude_lines(round_files)  # 3 claims, 2 cards, 1 batch_done
    folder = to_batches(round_files, "claude", "T1-claude-01", {
        "out-001.jsonl": lines[0:2], "out-002.jsonl": lines[2:4], "out-003.jsonl": lines[4:6],
    })
    assert run_cli(round_files) == 0
    after = (read_ledger(out), [v["claim_id"] for v in load(out, "verified-claims.jsonl")], load(out, "retry.json"))
    assert after == before
    pack = load(out, "verify-summary.json")["by_pack"]["T1-claude-01"]
    assert (pack["output"], pack["output_files"], pack["missing_batch_files"], pack["batch_done"]) == (str(folder), 3, [], 1)
    invented = next(r for r in load(out, "rejected.jsonl") if r["reason"] == "invented")
    assert (invented["file"], invented["line"]) == ("out-002.jsonl", 1)


def test_a_batch_file_missing_in_the_middle_is_reported_and_the_rest_is_read(round_files: dict[str, Path]) -> None:
    lines = claude_lines(round_files)
    to_batches(round_files, "claude", "T1-claude-01", {"out-001.jsonl": lines[0:3], "out-003.jsonl": lines[3:6]})
    assert run_cli(round_files) == 0
    summary = load(round_files["out"], "verify-summary.json")
    pack = summary["by_pack"]["T1-claude-01"]
    assert pack["missing_batch_files"] == ["out-002.jsonl"] and pack["output_files"] == 2
    assert summary["platforms"]["claude"]["missing_batch_files"] == 1
    assert any("out-002.jsonl" in w for w in summary["warnings"])
    ledger = read_ledger(round_files["out"])
    assert ledger[("s-a", "claude")]["status"] == "carded" and ledger[("s-f", "claude")]["status"] == "carded"  # out-003 was read


def test_a_file_in_the_folder_that_is_not_a_batch_file_is_ignored_with_a_warning(round_files: dict[str, Path]) -> None:
    lines = claude_lines(round_files)
    folder = to_batches(round_files, "claude", "T1-claude-01", {"out-001.jsonl": lines})
    stray = [card("s-b", pack="T1-claude-01")]  # if it were read, s-b would come back carded
    write_jsonl(folder / "out-2.jsonl", stray)
    write_jsonl(folder / "notas.jsonl", stray)
    assert run_cli(round_files) == 0
    summary = load(round_files["out"], "verify-summary.json")
    assert read_ledger(round_files["out"])[("s-b", "claude")]["status"] == "missing"
    assert summary["by_pack"]["T1-claude-01"]["output_files"] == 1
    ignored = [w for w in summary["warnings"] if "not an out-NNN.jsonl batch file" in w]
    assert len(ignored) == 2 and any("out-2.jsonl" in w for w in ignored) and any("notas.jsonl" in w for w in ignored)
    assert not any("belongs to no pack manifest" in w for w in summary["warnings"])


def test_a_record_repeated_in_two_batches_counts_once(round_files: dict[str, Path]) -> None:
    rule = claim("s-a", "NUNCA publicar sem revisão.", 5, pack="T1-claude-01")
    done = {"kind": "batch_done", "pack": "T1-claude-01", "sources": ["s-a"]}
    to_batches(round_files, "claude", "T1-claude-01", {
        "out-001.jsonl": [rule, card("s-a", pack="T1-claude-01"), done],
        "out-002.jsonl": [rule, card("s-a", pack="T1-claude-01", summary="Regras do caderno, relidas."), done],
    })
    assert run_cli(round_files) == 0
    out = round_files["out"]
    verified = [v for v in load(out, "verified-claims.jsonl") if v["pack"] == "T1-claude-01"]
    cards = [x for x in load(out, "cards.jsonl") if x["pack"] == "T1-claude-01"]
    assert len(verified) == 1 and len(cards) == 1 and cards[0]["card"]["summary"] == "Regras do caderno, relidas."
    pack = load(out, "verify-summary.json")["by_pack"]["T1-claude-01"]
    assert (pack["duplicates"], pack["batch_done"], pack["output_files"]) == (2, 2, 2)
    assert read_ledger(out)[("s-a", "claude")]["claims"] == "1"


def test_batch_files_are_read_in_numeric_order_and_the_gaps_named(tmp_path: Path) -> None:
    for name in ("out-010.jsonl", "out-002.jsonl", "out-001.jsonl"):
        (tmp_path / name).write_text("", encoding="utf-8")
    found = batch_files(tmp_path)
    assert [p.name for p in found.files] == ["out-001.jsonl", "out-002.jsonl", "out-010.jsonl"]
    assert found.missing_batch_files == [f"out-{n:03d}.jsonl" for n in range(3, 10)]


# --- uncovered marks ------------------------------------------------------------------------

MARKED = [
    "# Notas",  # 1
    "",  # 2
    "## Seção A",  # 3
    "- NUNCA enviar sem revisão da dona.",  # 4
    "",  # 5
    "## Seção B",  # 6
    "- NUNCA apagar a pasta de testes.",  # 7
    "### Detalhe",  # 8
    "Texto qualquer sobre a pasta de testes.",  # 9
    "## Seção C",  # 10
    "```",  # 11
    "NUNCA dentro de código",  # 12
    "```",  # 13
    "Decisão 03/12: trocar a fonte do site.",  # 14
    "Uma palavra NUNCAMAIS colada não é marca.",  # 15
]
MARKS = MarkSet.build(["NUNCA", "Decisão"], ["DD/MM/YYYY", "DD/MM"])
MARKED_SOURCE = {"id": "s-m", "path": "notas/marcas.md"}


def test_a_mark_in_a_section_without_a_claim_is_listed_and_one_with_a_claim_is_not() -> None:
    found = uncovered(MARKED_SOURCE, MARKED, MARKS, [(4, 4)])
    assert [(m["line"], m["mark"], m["kind"], m["section"]) for m in found] == [
        (7, "NUNCA", "mark", [6, 9]),
        (14, "Decisão", "mark", [10, 15]),
        (14, "03/12", "date", [10, 15]),
    ]
    assert found[0]["snippet"] == "- NUNCA apagar a pasta de testes." and found[0]["source"] == "s-m"


def test_a_claim_in_a_subsection_covers_the_section_above_it_but_not_a_sibling() -> None:
    found = uncovered(MARKED_SOURCE, MARKED, MARKS, [(9, 9)])
    assert [m["line"] for m in found] == [4, 14, 14]


def test_a_long_line_gives_a_snippet_of_at_most_160_characters() -> None:
    line = "x" * 300 + " NUNCA fazer isto " + "y" * 300
    found = uncovered(MARKED_SOURCE, [line], MARKS, [])
    assert len(found[0]["snippet"]) <= 160 and "NUNCA" in found[0]["snippet"]


def test_marks_through_the_command_with_a_profile(round_files: dict[str, Path], tmp_path: Path) -> None:
    profile = {
        "lastro_profile": 1, "notebook": "notas", "root": "acervo",
        "decision_marks": ["NUNCA", "Decisão"], "date_formats": ["DD/MM"], "catalog_only": ["agenda.md"],
    }
    (tmp_path / "notas.lastro.json").write_text(json.dumps(profile), encoding="utf-8")
    assert run_cli(round_files, "--profiles", str(tmp_path / "notas.lastro.json")) == 0
    marks = json.loads((round_files["out"] / "marks-uncovered.json").read_text(encoding="utf-8"))
    # regras.md: the claim on line 5 covers its section (3-7, where line 4 holds a date) and the one
    # on line 15 covers 13-16. Lines 9 and 10 (Decisões) and 23 (Texto corrido) hold marks with no claim.
    assert sorted({(m["source"], m["line"]) for m in marks}) == [("s-a", 9), ("s-a", 10), ("s-a", 23)]
    assert {m["mark"] for m in marks if m["line"] == 9} == {"Decisão", "05/12"}
    summary = json.loads((round_files["out"] / "verify-summary.json").read_text(encoding="utf-8"))
    # s-b is catalog-only, s-g and s-h were not read, s-d is excluded, s-e is a copy: s-a, s-c and s-f are scanned
    assert summary["marks"]["files_scanned"] == 3 and summary["marks"]["files_not_read_yet"] == 2


def test_profiles_come_from_a_workspace_file_and_anything_else_is_refused(tmp_path: Path) -> None:
    profile = {"lastro_profile": 1, "notebook": "notas", "root": "acervo", "decision_marks": ["NUNCA"]}
    (tmp_path / "notas.lastro.json").write_text(json.dumps(profile), encoding="utf-8")
    workspace = {"lastro_workspace": 1, "notebooks": [{"name": "notas", "profile": "notas.lastro.json"}]}
    (tmp_path / "workspace.json").write_text(json.dumps(workspace), encoding="utf-8")
    assert load_profiles([tmp_path / "workspace.json"])["notas"].decision_marks == ("NUNCA",)
    (tmp_path / "other.json").write_text("{}", encoding="utf-8")
    with pytest.raises(VerifyError, match="neither a profile"):
        load_profiles([tmp_path / "other.json"])


def test_without_profiles_an_older_marks_file_does_not_stay(round_files: dict[str, Path]) -> None:
    round_files["out"].mkdir()
    (round_files["out"] / "marks-uncovered.json").write_text("[]", encoding="utf-8")
    assert run_cli(round_files) == 0
    assert not (round_files["out"] / "marks-uncovered.json").exists()
