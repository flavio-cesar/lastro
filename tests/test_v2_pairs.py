"""B6b: unified claims, candidate pairs, the judge (with a fake CLI) and the decision queue.

Every claim, file and name here is invented. The scenario holds two notebooks
(estudio, oficina), the global notebook and an agent memory, and reproduces:

    (a) a rule removed by a dated decision in the owner's words, still copied in two files read always
    (b) a rule replaced by a newer one, still cited in a skill
    (c) a revoked rule that keeps the rule seal on another line of the same file
    (d) two pairs that look like conflicts but have different scopes
    (e) an identical copy (global and local; and the same text in the other notebook)
    (f) two laws in conflict
    plus a newer memory in the owner's words against the law, and the routing cases.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

import hashlib

from lastro.cli import main
from lastro.guard import GuardError
from lastro.pairs import candidates as cand_mod
from lastro.pairs import judge as judge_mod
from lastro.pairs.candidates import content_words, find, jaccard, run_pairs
from lastro.pairs.claims import unify
from lastro.pairs.judge import JudgeCall, RunResult, needs_medium, parse_answers, run_judge
from lastro.pairs.queue import irreversible, precedence, priority_of, resolve_pair, run_resolve
from lastro.schema import contracts as c

OWNER = "Lia"


def source(root: str, relpath: str, notebook: str, file_kind: str, read_mode: str, layer: str = "T1", **extra: Any) -> dict[str, Any]:
    record = {
        "kind": "source", "id": c.source_id(root, relpath), "root": root, "notebook": notebook, "relpath": relpath,
        "path": f"invented/{root}/{relpath}", "sha256": "a" * 64, "bytes": 120, "tokens": 30, "words": 20,
        "layer": layer, "file_kind": file_kind, "read_mode": read_mode, "weight_class": "daily", "agent_origin": None,
        "mtime": "2026-12-01T10:00:00Z", "duplicate_of": None, "links": [], "excluded": None, "tokens_estimated": False,
    }
    record.update(extra)
    assert not c.validate(record, "source"), c.validate(record, "source")
    return record


LAW = source("estudio", "regras.md", "estudio", "law", "always")
GUIA = source("estudio", "guia-agentes.md", "estudio", "instructions", "always")
PAINEL = source("estudio", "painel.md", "estudio", "state", "always")
DECISOES = source("estudio", "decisoes/2026-11.md", "estudio", "agenda", "on_demand", layer="T2")
SKILL = source("estudio", "skills/revisor/SKILL.md", "estudio", "skill", "on_task")
NOTAS = source("estudio", "notas/edicao.md", "estudio", "other", "on_demand", layer="T2")
SEGREDO = source("estudio", "segredos/chaves.md", "estudio", "other", "unreached", layer="T2", excluded="secret")
GLOBAL_AG = source("global", "AGENTS.md", "global", "instructions", "always")
OFICINA = source("oficina", "regras.md", "oficina", "law", "always")
MEMORIA = source("memoria-agente", "nota-planilha.md", "ambiguous", "memory", "on_task", agent_origin="claude")
INVENTORY = [LAW, GUIA, PAINEL, DECISOES, SKILL, NOTAS, SEGREDO, GLOBAL_AG, OFICINA, MEMORIA]


def claim(src: dict[str, Any], line: int, quote: str, *, statement: str | None = None, category: str = "rule",
          authority: str = "agent_note", status: str = "in_force", notebook: str = "estudio", date: str | None = None,
          subject: str | None = None, scope: dict[str, list[str]] | None = None, confidence: str = "high",
          supersedes_hint: str | None = None, line_end: int | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {
        "kind": "claim", "pack": "P1", "source": src["id"], "line_start": line, "line_end": line_end or line, "quote": quote,
        "statement": statement or quote, "category": category, "authority": authority, "status": status,
        "notebook": notebook, "confidence": confidence, "date": date,
    }
    if subject:
        record["subject"] = subject
    if scope:
        record["scope"] = scope
    if supersedes_hint:
        record["supersedes_hint"] = supersedes_hint
    assert not c.validate(record, "claim"), c.validate(record, "claim")
    return record


Q_R = "Toda segunda o agente confere a planilha de horas antes de começar."
Q_COPY = "Relatórios de horas ficam na pasta compartilhada da equipe."
CLAIMS = {
    # (a) a dated decision in the owner's words removes a rule copied in two files read always
    "A_DEC": claim(DECISOES, 4, f'{OWNER}: "a partir de hoje a conferência da planilha de horas às segundas deixa de existir."',
                   statement="A conferência da planilha de horas às segundas acabou.", category="decision",
                   authority="owner_quote", date="2026-11-20", subject="planilha-de-horas"),
    "A_R1": claim(LAW, 7, Q_R, subject="planilha-de-horas"),
    "A_R2": claim(GUIA, 12, Q_R, subject="planilha-de-horas"),
    # a newer memory in the owner's words, routed by its reader to the notebook
    "MEM": claim(MEMORIA, 5, f'{OWNER} disse: "a planilha de horas agora é conferida só no fim do mês."', category="memory",
                 authority="owner_quote", date="2026-12-01", subject="planilha-de-horas"),
    # (b) a rule replaced by a newer one, still cited in a skill read on task
    "B_NEW": claim(LAW, 15, "Cada revisão de texto tem no máximo duas rodadas de ajuste.", authority="owner_approved",
                   date="2026-11-10", subject="rodadas-de-revisao"),
    "B_OLD": claim(SKILL, 30, "Cada revisão de texto tem no máximo uma rodada de ajuste.", date="2026-09-01",
                   subject="rodadas-de-revisao"),
    # (c) a revoked rule that keeps the rule seal on another line
    "C_SEAL": claim(PAINEL, 5, "✅ Regra: o agente responde às perguntas do grupo de leitura toda sexta.",
                    statement="O agente responde às perguntas do grupo de leitura toda sexta.", subject="grupo-de-leitura"),
    "C_REV": claim(PAINEL, 30, f"Grupo de leitura encerrado em 02/11 por decisão da {OWNER}; regra revogada.",
                   authority="owner_approved", status="revoked", date="2026-11-02", subject="grupo-de-leitura"),
    # (d) look like conflicts, different scope
    "D1_G": claim(GLOBAL_AG, 3, "Sempre usar aspas duplas nos textos do projeto Alfa.", notebook="global",
                  scope={"projects": ["alfa"]}),
    "D1_E": claim(LAW, 20, "Sempre usar aspas simples nos textos do projeto Beta.", scope={"projects": ["beta"]}),
    "D2_A": claim(NOTAS, 3, "No editor de vídeo, exportar sempre o arquivo final em alta qualidade.",
                  scope={"tools": ["editor-de-video"], "task_kinds": ["exportar"]}),
    "D2_B": claim(NOTAS, 8, "No editor de imagem, exportar sempre o arquivo final em baixa qualidade.",
                  scope={"tools": ["editor-de-imagem"], "task_kinds": ["exportar"]}),
    # (e) identical copies: global (routed from ambiguous by its source), local, and the other notebook
    "E_G": claim(GLOBAL_AG, 9, Q_COPY, notebook="ambiguous"),
    "E_P": claim(PAINEL, 12, Q_COPY),
    "E_O": claim(OFICINA, 4, Q_COPY, notebook="oficina"),
    # (f) two laws in conflict
    "F1": claim(LAW, 25, f'{OWNER}: "os rascunhos ficam na pasta de rascunhos até eu aprovar."', authority="owner_quote",
                subject="pasta-de-rascunhos"),
    "F2": claim(GUIA, 18, f'{OWNER}: "rascunho pronto vai direto para a pasta final, sem esperar aprovação."',
                authority="owner_quote", subject="pasta-de-rascunhos"),
    # isolation: the same rule as A_R1, in the other notebook
    "O_R": claim(OFICINA, 9, Q_R, notebook="oficina", subject="planilha-de-horas"),
    # held apart
    "MEM_AMB": claim(MEMORIA, 2, "O agente guarda as notas de cada sessão numa pasta só dele.", category="memory",
                     notebook="ambiguous"),
    "NO_NB": claim(LAW, 40, "As fotos da equipe ficam no álbum do mês corrente.", notebook="inexistente"),
    "SECRET": claim(SEGREDO, 2, "A chave do cofre fica guardada no arquivo de chaves."),
}
IDS = {name: c.claim_id(record["source"], record["quote"]) for name, record in CLAIMS.items()}
NAME = {cid: name for name, cid in IDS.items()}


def entry(name: str, platform: str = "claude") -> dict[str, Any]:
    return {"claim": CLAIMS[name], "claim_id": IDS[name], "line_fix": None, "markdown_relaxed": False,
            "platform": platform, "pack": "P1"}


def pair_names(record: dict[str, Any]) -> frozenset[str]:
    return frozenset((NAME[record["a"]["id"] if isinstance(record["a"], dict) else record["a"]],
                      NAME[record["b"]["id"] if isinstance(record["b"], dict) else record["b"]]))


def P(x: str, y: str) -> frozenset[str]:
    return frozenset((x, y))


EXPECTED_COPIES = {P("A_R1", "A_R2"), P("E_G", "E_P"), P("E_G", "E_O")}
EXPECTED_JUDGED = {
    P("A_DEC", "A_R1"), P("A_DEC", "A_R2"), P("A_DEC", "MEM"), P("A_R1", "MEM"), P("A_R2", "MEM"),
    P("B_NEW", "B_OLD"), P("C_SEAL", "C_REV"), P("D1_G", "D1_E"), P("D2_A", "D2_B"), P("F1", "F2"),
}
ESTUDIO_ONLY = {"A_DEC", "A_R1", "A_R2", "MEM", "B_NEW", "B_OLD", "C_SEAL", "C_REV", "D1_E", "D2_A", "D2_B", "E_P", "F1", "F2"}
OFICINA_ONLY = {"O_R", "E_O"}


@pytest.fixture
def scenario(tmp_path: Path) -> dict[str, Path]:
    for name in ("estudio", "oficina", "global"):
        (tmp_path / f"{name}.lastro.json").write_text(json.dumps({"lastro_profile": 1, "notebook": name, "root": f"notas/{name}"}), encoding="utf-8")
    workspace = tmp_path / "workspace.json"
    workspace.write_text(json.dumps({
        "lastro_workspace": 1,
        "notebooks": [{"name": "estudio", "profile": "estudio.lastro.json"}, {"name": "oficina", "profile": "oficina.lastro.json"}],
        "global": {"name": "global", "profile": "global.lastro.json"},
        "agent_memory": [{"agent": "claude", "kind": "claude-memory", "path": "memoria", "name": "memoria-agente"}],
    }), encoding="utf-8")
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in INVENTORY), encoding="utf-8")
    verified = tmp_path / "verified"
    (verified / "claude").mkdir(parents=True)
    (verified / "codex").mkdir(parents=True)
    (verified / "claude" / "verified-claims.jsonl").write_text(
        "".join(json.dumps(entry(name), ensure_ascii=False) + "\n" for name in CLAIMS), encoding="utf-8")
    broken = dict(entry("A_R1", "codex"))
    broken["claim"] = {k: v for k, v in CLAIMS["A_R1"].items() if k != "status"}
    (verified / "codex" / "verified-claims.jsonl").write_text(
        json.dumps(entry("A_R1", "codex"), ensure_ascii=False) + "\n" + json.dumps(broken, ensure_ascii=False) + "\nnot json\n",
        encoding="utf-8")
    return {"root": tmp_path, "workspace": workspace, "inventory": inventory, "verified": verified, "out": tmp_path / "out"}


def run_scenario_pairs(s: dict[str, Path]) -> dict[str, Any]:
    return run_pairs([s["verified"]], s["inventory"], s["workspace"], s["out"])


def read_lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# --- the fake judge ---------------------------------------------------------------------------

# (verdict, winner by name or None, confidence) per level
VERDICTS = {
    P("A_DEC", "A_R1"): {"cheap": ("supersedes", "A_DEC", "high"), "medium": ("supersedes", "A_DEC", "high")},
    P("A_DEC", "A_R2"): {"cheap": ("supersedes", "A_DEC", "high"), "medium": ("supersedes", "A_DEC", "high")},
    P("A_DEC", "MEM"): {"cheap": ("supersedes", "MEM", "high"), "medium": ("supersedes", "MEM", "high")},
    P("A_R1", "MEM"): {"cheap": ("conflicts", "MEM", "high"), "medium": ("conflicts", "MEM", "high")},
    P("A_R2", "MEM"): {"cheap": ("conflicts", "MEM", "high"), "medium": ("conflicts", "MEM", "high")},
    P("B_NEW", "B_OLD"): {"cheap": ("supersedes", "B_NEW", "high"), "medium": ("supersedes", "B_NEW", "high")},
    P("C_SEAL", "C_REV"): {"cheap": ("supersedes", "C_REV", "high"), "medium": ("supersedes", "C_REV", "high")},
    P("D1_G", "D1_E"): {"cheap": ("different_scope", None, "high"), "medium": ("different_scope", None, "high")},
    P("D2_A", "D2_B"): {"cheap": ("different_scope", None, "low"), "medium": ("different_scope", None, "high")},
    P("F1", "F2"): {"cheap": ("conflicts", None, "high"), "medium": ("conflicts", None, "high")},
}


class FakeJudge:
    """Reads the request like a model would (the answer lines), answers from VERDICTS."""

    def __init__(self, break_first: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.break_first = break_first

    def __call__(self, call: JudgeCall) -> RunResult:
        text = (call.workdir / call.request).read_text(encoding="utf-8")
        templates = [json.loads(line[len("answer: "):]) for line in text.splitlines() if line.startswith("answer: ")]
        self.calls.append({"level": call.level, "model": call.model, "prompt": call.prompt, "text": text,
                           "files": sorted(p.name for p in call.workdir.iterdir()),
                           "pairs": [frozenset((NAME[t["a"]], NAME[t["b"]])) for t in templates]})
        lines = []
        for index, template in enumerate(templates):
            names = frozenset((NAME[template["a"]], NAME[template["b"]]))
            verdict, winner, confidence = VERDICTS[names][call.level]
            answer = {**template, "verdict": verdict, "confidence": confidence, "why": "Decidido pela data e pela fala da dona.",
                      "winner": None if winner is None else ("a" if NAME[template["a"]] == winner else "b")}
            if self.break_first and len(self.calls) == 1:
                if index == 0:
                    lines.append('{"kind": "pair", "id": ' + json.dumps(template["id"]) + ', "verdict": ')  # cut short
                    continue
                if index == 1:
                    answer["verdict"] = "maybe"
                if index == 2:
                    continue  # forgotten
                if index == 3:
                    answer["a"], answer["b"] = answer["b"], answer["a"]
            lines.append(json.dumps(answer, ensure_ascii=False))
        if self.break_first and len(self.calls) == 1:
            lines.append(json.dumps({**templates[0], "id": "p-000000000000", "verdict": "copy", "confidence": "high", "why": "x"}))
        (call.workdir / call.answers).write_text("\n".join(lines) + "\n", encoding="utf-8")
        return RunResult(0, 2.0, [{"input": 4800, "cache_read": 0, "cache_write": 3000, "output": 200},
                                  {"input": 10, "cache_read": 7800, "cache_write": 900, "output": 1500}])


# --- 1. unified claims and routing ------------------------------------------------------------


def test_unified_claims_join_platforms_and_route_like_the_loader(scenario):
    summary = run_scenario_pairs(scenario)
    unified = {item["claim_id"]: item for item in read_lines(scenario["out"] / "claims.jsonl")}
    held = {item["claim_id"]: item for item in read_lines(scenario["out"] / "claims-held.jsonl")}

    # the same sentence read by two platforms is one claim, with both platforms
    assert unified[IDS["A_R1"]]["platforms"] == ["claude", "codex"]
    assert unified[IDS["A_R1"]]["readings"] == 2
    assert unified[IDS["A_R2"]]["platforms"] == ["claude"]
    assert summary["read"]["refused"] == 2 and summary["claims"]["found_by_more_than_one_platform"] == 1
    # routing
    assert unified[IDS["E_G"]]["route"] == "global"  # ambiguous, read in a file of the global notebook
    assert unified[IDS["MEM"]]["route"] == "estudio"  # an agent memory, routed by its reader
    assert unified[IDS["D1_G"]]["route"] == "global"
    assert held[IDS["MEM_AMB"]]["reason"] == "agent_memory"
    assert held[IDS["NO_NB"]]["reason"] == "no_notebook"
    assert held[IDS["SECRET"]]["reason"] == "source_excluded"
    assert set(unified) | set(held) == set(IDS.values())
    # the source and the hierarchy level travel with the claim
    assert unified[IDS["A_R1"]]["source"]["read_mode"] == "always" and unified[IDS["A_R1"]]["level"] == "law"
    assert unified[IDS["A_DEC"]]["level"] == "decision" and unified[IDS["MEM"]]["level"] == "memory"
    assert unified[IDS["D2_A"]]["level"] == "log" and unified[IDS["A_DEC"]]["source_date"] == "2026-12-01"


def test_read_mode_reaches_the_identical_copies_of_a_file(scenario, tmp_path):
    copy = source("estudio", "arquivo/regras-copia.md", "estudio", "law", "unreached", duplicate_of=NOTAS["id"])
    records = INVENTORY + [{**copy, "read_mode": "always"}]
    scenario["inventory"].write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    run_scenario_pairs(scenario)
    unified = {item["claim_id"]: item for item in read_lines(scenario["out"] / "claims.jsonl")}
    assert unified[IDS["D2_A"]]["source"]["read_mode"] == "on_demand"
    assert unified[IDS["D2_A"]]["read_mode"] == "always"  # an identical copy of the file is read always
    assert unified[IDS["D2_A"]]["copies"] == [copy["id"]]


# --- 2. candidates ----------------------------------------------------------------------------


def test_candidates_are_the_right_pairs_and_respect_notebooks(scenario):
    summary = run_scenario_pairs(scenario)
    found = read_lines(scenario["out"] / "candidates.jsonl")
    copies = {pair_names(r) for r in found if r["verdict"] == "copy"}
    judged = {pair_names(r) for r in found if r["verdict"] is None}
    assert copies == EXPECTED_COPIES
    assert judged == EXPECTED_JUDGED
    assert summary["candidates"]["candidates"] == len(found) == 13
    for record in found:
        names = pair_names(record)
        # never a local claim of one notebook against a local claim of another
        assert not (names & ESTUDIO_ONLY and names & OFICINA_ONLY), names
        assert record["pair_id"] == c.pair_id(record["a"]["id"], record["b"]["id"])
        assert record["a"]["id"] < record["b"]["id"]
        for side in ("a", "b"):
            for key in ("statement", "quote", "source", "path", "date", "authority", "status", "category", "read_mode"):
                assert key in record[side], key
    by_pair = {pair_names(r): r for r in found}
    assert by_pair[P("E_G", "E_O")]["notebook"] == "oficina" and by_pair[P("E_G", "E_P")]["notebook"] == "estudio"
    assert "status" in by_pair[P("C_SEAL", "C_REV")]["reasons"]
    assert "same_subject" in by_pair[P("F1", "F2")]["reasons"]
    assert by_pair[P("D1_G", "D1_E")]["reasons"] == ["lexical"]
    assert set(by_pair[P("D2_A", "D2_B")]["reasons"]) == {"lexical", "shared_scope"}
    assert P("O_R", "A_R1") not in by_pair and P("O_R", "A_DEC") not in by_pair


def test_content_words_drop_empty_words_and_polarity():
    assert content_words("Sempre usar aspas") == content_words("Nunca usar as aspas")
    assert jaccard(content_words("o agente confere a planilha"), content_words("a planilha é conferida")) > 0


def test_the_cap_keeps_the_best_partners(scenario, monkeypatch):
    monkeypatch.setattr(cand_mod, "TOP_K", 1)
    run_scenario_pairs(scenario)
    judged = {pair_names(r) for r in read_lines(scenario["out"] / "candidates.jsonl") if r["verdict"] is None}
    assert judged < EXPECTED_JUDGED and P("F1", "F2") in judged


def test_state_pairs_and_dead_pairs_are_not_candidates(scenario):
    extra = {
        "S1": claim(PAINEL, 50, "O lote de capas está pronto para a revisão final.", category="state", subject="lote-de-capas"),
        "S2": claim(PAINEL, 51, "O lote de capas ainda espera a revisão final.", category="state", subject="lote-de-capas"),
        "X1": claim(LAW, 60, "Os títulos usam no máximo seis palavras.", status="revoked", subject="titulos"),
        "X2": claim(LAW, 61, "Os títulos usam no máximo oito palavras.", status="superseded", subject="titulos"),
    }
    lines = [json.dumps({"claim": r, "claim_id": c.claim_id(r["source"], r["quote"]), "line_fix": None,
                         "platform": "claude", "pack": "P1"}, ensure_ascii=False) for r in extra.values()]
    with open(scenario["verified"] / "claude" / "verified-claims.jsonl", "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    run_scenario_pairs(scenario)
    found = read_lines(scenario["out"] / "candidates.jsonl")
    new_ids = {c.claim_id(r["source"], r["quote"]) for r in extra.values()}
    assert not [r for r in found if r["a"]["id"] in new_ids and r["b"]["id"] in new_ids]


def test_output_folder_inside_a_notebook_is_refused(scenario):
    with pytest.raises(GuardError):
        run_pairs([scenario["verified"]], scenario["inventory"], scenario["workspace"], scenario["root"] / "notas" / "estudio" / "out")


# --- 3. the judge -----------------------------------------------------------------------------


def test_judge_requests_escalation_and_final_pairs(scenario):
    run_scenario_pairs(scenario)
    fake = FakeJudge()
    out = scenario["root"] / "judged"
    summary = run_judge(scenario["out"] / "candidates.jsonl", "cheap", out, fake)

    cheap = [call for call in fake.calls if call["level"] == "cheap"]
    medium = [call for call in fake.calls if call["level"] == "medium"]
    assert len(cheap) == 1 and len(medium) == 1
    # the request: only one file in the folder, the instructions, every pair once with its answer line
    first = cheap[0]
    assert first["files"] == ["request.md"] and first["model"] == "claude-haiku-5-5"
    assert "request.md" in first["prompt"] and "answers.jsonl" in first["prompt"]
    for word in ("`copy`", "`supersedes`", "`conflicts`", "`different_scope`", "`unrelated`", "winner", "Dates matter",
                 "A different scope is not a conflict", "owner_quote"):
        assert word in first["text"], word
    assert set(first["pairs"]) == EXPECTED_JUDGED and len(first["pairs"]) == len(EXPECTED_JUDGED)
    assert all(pair not in EXPECTED_COPIES for pair in first["pairs"])  # copies never go to a model
    # what goes up: low confidence, and what would take a rule in force (read always or on task) out of force
    assert medium[0]["model"] == "claude-sonnet-5-5"
    assert set(medium[0]["pairs"]) == {
        P("A_DEC", "A_R1"), P("A_DEC", "A_R2"), P("A_R1", "MEM"), P("A_R2", "MEM"), P("B_NEW", "B_OLD"),
        P("C_SEAL", "C_REV"), P("D2_A", "D2_B"), P("F1", "F2"),
    }
    assert summary["escalated"] == {"low_confidence": 1, "takes_rule_out_of_force": 7}

    pairs = read_lines(out / "pairs.jsonl")
    assert all(not c.validate(p, "pair") for p in pairs)
    by = {frozenset((NAME[p["a"]], NAME[p["b"]])): p for p in pairs}
    assert set(by) == EXPECTED_COPIES | EXPECTED_JUDGED
    assert by[P("D2_A", "D2_B")]["level"] == "medium" and by[P("D2_A", "D2_B")]["confidence"] == "high"  # medium wins
    assert by[P("D1_G", "D1_E")]["level"] == "cheap" and by[P("A_DEC", "MEM")]["level"] == "cheap"
    assert all(by[p]["judge"] == "exact-quote" and by[p]["verdict"] == "copy" for p in EXPECTED_COPIES)
    consumption = read_lines(out / "consumption.jsonl")
    assert len(consumption) == 2 and all(not c.validate(r, "consumption") for r in consumption)
    assert consumption[0]["reader_model"] == "claude-haiku-5-5" and consumption[0]["input_tokens"] == 4800 + 3000 + 10 + 7800 + 900
    assert consumption[0]["peak_context_tokens"] == 8710 and consumption[0]["calls"] == 2

    # a second run asks nothing: every answer is already there
    def refuse(call: JudgeCall) -> RunResult:
        raise AssertionError("no CLI should run")

    again = run_judge(scenario["out"] / "candidates.jsonl", "cheap", out, refuse)
    assert again["levels"]["cheap"]["reused"] == len(EXPECTED_JUDGED) and again["levels"]["medium"]["reused"] == 8
    assert read_lines(out / "pairs.jsonl") == pairs


def test_invalid_answers_go_back_in_a_new_request(scenario):
    run_scenario_pairs(scenario)
    fake = FakeJudge(break_first=True)
    out = scenario["root"] / "judged"
    summary = run_judge(scenario["out"] / "candidates.jsonl", "cheap", out, fake, escalate=False)
    assert len(fake.calls) == 2
    asked_first = fake.calls[0]["pairs"]
    assert fake.calls[1]["pairs"] == asked_first[:4]  # cut short, bad verdict, forgotten, a and b swapped
    stats = summary["levels"]["cheap"]
    assert stats["attempts"] == 2 and stats["unanswered"] == 0 and stats["answered"] == len(EXPECTED_JUDGED)
    # lines: one not JSON, two invalid, one about a pair never asked; pairs with no line naming them:
    # the forgotten one and the one whose line was cut short
    assert stats["problems"] == {"invalid": 2, "missing": 2, "not_json": 1, "unknown_pair": 1}
    assert (out / "requests" / "cheap-002.md").is_file() and (out / "answers" / "cheap-001.jsonl").is_file()


def test_a_pair_never_answered_is_listed_and_goes_up():
    view = {"category": "rule", "status": "in_force", "read_mode": "on_demand"}
    candidate = {"pair_id": "p-1", "a": {**view, "id": "c-a"}, "b": {**view, "id": "c-b"}}
    assert needs_medium(candidate, None) == "no_valid_answer"
    answer = {"verdict": "conflicts", "winner": None, "confidence": "high"}
    assert needs_medium(candidate, answer) is None  # read on demand: nothing in force a session reads is at stake
    candidate["b"]["read_mode"] = "on_task"
    assert needs_medium(candidate, answer) == "takes_rule_out_of_force"
    candidate["b"]["status"] = "superseded"
    assert needs_medium(candidate, answer) is None
    assert needs_medium(candidate, {**answer, "verdict": "copy", "confidence": "low"}) == "low_confidence"


def test_parse_answers_takes_the_truth_for_judge_and_level():
    candidate = {"pair_id": "p-abc", "a": {"id": "c-1"}, "b": {"id": "c-2"}}
    line = json.dumps({"kind": "pair", "id": "p-abc", "a": "c-1", "b": "c-2", "verdict": "copy", "winner": None,
                       "confidence": "high", "why": "Mesmo texto.", "judge": "other", "level": "person"})
    valid, problems = parse_answers("```json\n" + line + "\n```", {"p-abc": candidate}, "claude-haiku-5-5", "cheap")
    assert not problems and valid["p-abc"]["judge"] == "claude-haiku-5-5" and valid["p-abc"]["level"] == "cheap"
    valid, problems = parse_answers("answer: " + line, {"p-abc": candidate}, "m", "cheap")
    assert not problems and "p-abc" in valid
    valid, problems = parse_answers(line.replace('"copy"', '"supersedes"'), {"p-abc": candidate}, "m", "cheap")
    assert not valid and problems[0]["reason"] == "invalid"  # a supersedes verdict must name the winner


def test_dry_run_calls_no_cli(scenario, monkeypatch):
    run_scenario_pairs(scenario)

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a dry run started a process")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(shutil, "which", boom)
    monkeypatch.setattr(judge_mod, "claude_runner", boom)
    out = scenario["root"] / "judged"
    code = main(["judge", "--candidates", str(scenario["out"] / "candidates.jsonl"), "--out", str(out), "--dry-run",
                 "--batch-size", "4", "--json"])
    assert code == 0
    plan = json.loads((out / "judge-plan.json").read_text(encoding="utf-8"))
    assert plan["dry_run"] and plan["runs"] == 3 and plan["pairs"] == len(EXPECTED_JUDGED) and plan["copies_without_model"] == 3
    assert plan["estimated_input_tokens"] > plan["request_tokens"] > 0
    assert sorted(p.name for p in (out / "requests" / "dry-run").iterdir()) == ["cheap-001.md", "cheap-002.md", "cheap-003.md"]
    assert not (out / "pairs.jsonl").exists() and not (out / "consumption.jsonl").exists()


# --- 4. precedence, priority and the queue -----------------------------------------------------


def view(name: str, **change: Any) -> dict[str, Any]:
    """A claim view as the queue gets it, from the scenario or invented on the spot."""
    base = {"id": f"c-{name}", "notebook": "estudio", "category": "rule", "status": "in_force", "authority": "agent_note",
            "date": None, "source_date": "2026-12-01", "read_mode": "on_demand", "level": "log", "file_kind": "other",
            "statement": f"Afirmação {name}.", "quote": f"Texto inventado da afirmação {name}.", "subject": None,
            "scope": {}, "supersedes_hint": None, "decided_by": None, "confidence": "high", "platforms": ["claude"],
            "source": "s-x", "path": f"estudio/{name}.md", "lines": [3, 3]}
    base.update(change)
    return base


def judged(verdict: str, winner: str | None = None) -> dict[str, Any]:
    return {"kind": "pair", "id": "p-0123456789ab", "a": "c-a", "b": "c-b", "verdict": verdict, "winner": winner,
            "confidence": "high", "why": "x", "judge": "m", "level": "medium"}


def test_each_precedence_rule():
    law = dict(level="law", file_kind="law", read_mode="always")
    memory = dict(level="memory", file_kind="memory", category="memory")
    # 1. a dated replacement in the owner's words wins, even over the owner's older words
    assert precedence(judged("supersedes", "a"), view("a", authority="owner_quote", date="2026-11-20"),
                      view("b", authority="owner_quote", date="2026-10-01")) == ("revoked_or_superseded_by_owner", "a")
    #    in a conflict, only through a supersedes_hint; an undated one does not qualify
    assert precedence(judged("conflicts"), view("a", authority="owner_approved", date="2026-11-20", supersedes_hint="a regra antiga"),
                      view("b", authority="owner_quote"))[0] == "revoked_or_superseded_by_owner"
    assert precedence(judged("supersedes", "a"), view("a", authority="owner_quote"), view("b"))[0] == "owner_over_agent"
    #    an old rule in the owner's words, already revoked, never wins back against the judge's winner in force
    assert precedence(judged("supersedes", "b"), view("a", authority="owner_approved", status="revoked", date="2026-11-22"),
                      view("b", date="2026-12-05")) == ("revoked_or_superseded_by_owner", "b")
    # 2. the owner's words over an agent's note, whatever the dates
    assert precedence(judged("conflicts"), view("a", date="2026-12-05"), view("b", authority="owner_quote")) == ("owner_over_agent", "b")
    # 3. law over memory; a newer memory in the owner's words wins and asks to update the law
    assert precedence(judged("conflicts"), view("a", **memory, date="2026-12-05"), view("b", **law)) == ("law_over_memory", "b")
    assert precedence(judged("conflicts"), view("a", **memory, authority="owner_quote", date="2026-12-05"),
                      view("b", **law, authority="owner_quote", date="2026-11-01")) == ("law_over_memory", "a")
    assert precedence(judged("conflicts"), view("a", **memory, authority="owner_quote", date="2026-10-05"),
                      view("b", **law, authority="owner_quote", date="2026-11-01")) == ("law_over_memory", "b")
    # 4. same level: the newer date
    assert precedence(judged("conflicts"), view("a", level="decision", date="2026-11-01"),
                      view("b", level="decision", date="2026-11-09")) == ("newer_same_level", "b")
    # 5. dated over undated
    assert precedence(judged("conflicts"), view("a", **memory), view("b", **memory, date="2026-11-09")) == ("dated_over_undated", "b")
    # 6. two laws (even dated), or a tie: the person decides
    assert precedence(judged("conflicts"), view("a", **law, date="2026-11-01"), view("b", **law, date="2026-11-09")) == ("owner_decides", None)
    assert precedence(judged("conflicts"), view("a"), view("b")) == ("owner_decides", None)
    assert precedence(judged("conflicts"), view("a", date="2026-11-01"), view("b", date="2026-11-01")) == ("owner_decides", None)
    # copy: never a winner, whatever the texts and dates (a duplicate, approved in batch)
    assert precedence(judged("copy"), view("a", quote="Mesmo texto aqui."), view("b", quote="mesmo texto aqui")) == ("copy", None)
    assert precedence(judged("copy", "b"), view("a", date="2026-11-01"), view("b", date="2026-11-09")) == ("copy", None)


def test_each_priority():
    always_law = dict(level="law", file_kind="law", read_mode="always")
    # blocking: two laws in force, read always, in conflict
    record = resolve_pair(judged("conflicts"), view("a", **always_law), view("b", **always_law))
    assert (record["priority"], record["rule_applied"], record["winner"]) == ("blocking", "owner_decides", None)
    # blocking: a live conflict about an irreversible action, even in files read on demand
    push = resolve_pair(judged("conflicts"), view("a", quote="Fazer push direto na main ao fim do dia."),
                        view("b", quote="Nunca fazer push sem a revisão da dona."))
    assert push["priority"] == "blocking"
    assert irreversible(view("a", quote="Apagar a pasta antiga de rascunhos.")) == ["delete"]
    assert irreversible(view("a", quote="Pagar a fatura do servidor no dia 5."), view("b", quote="Enviar mensagem ao cliente.")) == ["message", "money"]
    # the same words with nothing live (the loser is already out of force, read on demand): it can wait
    dead = resolve_pair(judged("supersedes", "b"), view("a", quote="Fazer push direto na main.", status="superseded"),
                        view("b", quote="Push só com a revisão da dona.", date="2026-11-09"))
    assert dead["priority"] == "can_wait" and dead["resolution_kind"] == "superseded_cited"
    # important: a stale copy (a replacement whose loser, in another file, says the same in an older version) read always
    stale = resolve_pair(judged("supersedes", "a"), view("a", date="2026-11-09", quote="Revisar duas vezes cada capa.", source="s-1"),
                         view("b", date="2026-10-01", quote="Revisar uma vez cada capa.", read_mode="always", source="s-2"))
    assert (stale["resolution_kind"], stale["priority"], stale["winner"]) == ("stale_copy", "important", "a")
    #   the same replacement inside one file, or by a claim of another category, is not a stale copy
    same_file = resolve_pair(judged("supersedes", "a"), view("a", date="2026-11-09", quote="Revisar duas vezes cada capa."),
                             view("b", date="2026-10-01", quote="Revisar uma vez cada capa.", read_mode="always"))
    assert same_file["resolution_kind"] == "superseded_cited" and same_file["priority"] == "important"
    other_kind = resolve_pair(judged("supersedes", "a"), view("a", category="decision", level="log", date="2026-11-09", source="s-1",
                                                              quote="A revisão dupla de cada capa acabou."),
                              view("b", quote="Revisar uma vez cada capa.", source="s-2"))
    assert other_kind["resolution_kind"] == "superseded_cited"
    # a copy is always a duplicate that can wait, even with different texts and one newer, read always
    copy = resolve_pair(judged("copy", "a"), view("a", date="2026-11-09", quote="Revisar duas vezes cada capa."),
                        view("b", date="2026-10-01", quote="Revisar uma vez cada capa.", read_mode="always"))
    assert (copy["resolution_kind"], copy["priority"], copy["winner"]) == ("duplicate", "can_wait", None)
    assert copy["proposal"].startswith("The same rule twice in one reading flow")  # both in one file: one is enough
    # important: a replaced rule still in force in a file read on task
    cited = resolve_pair(judged("supersedes", "a"), view("a", authority="owner_quote", date="2026-11-09"),
                         view("b", read_mode="on_task"))
    assert (cited["resolution_kind"], cited["priority"]) == ("superseded_cited", "important")
    # important: a newer memory in the owner's words over the law
    newer = resolve_pair(judged("conflicts"), view("a", level="memory", category="memory", authority="owner_quote", date="2026-12-01"),
                         view("b", level="law", authority="owner_quote", date="2026-11-01", read_mode="on_demand"))
    assert (newer["resolution_kind"], newer["priority"], newer["winner"]) == ("newer_memory", "important", "a")
    # can wait: an identical copy, an undated note, a conflict nobody reads often
    assert resolve_pair(judged("copy"), view("a", read_mode="always"), view("b", quote=view("a")["quote"]))["priority"] == "can_wait"
    undated = resolve_pair(judged("conflicts"), view("a", date="2026-11-01"), view("b"))
    assert (undated["resolution_kind"], undated["priority"], undated["rule_applied"]) == ("undated", "can_wait", "dated_over_undated")
    assert resolve_pair(judged("conflicts"), view("a", date="2026-11-01"), view("b", date="2026-11-05"))["priority"] == "can_wait"
    for record in (record, push, dead, stale, same_file, other_kind, copy, cited, newer, undated):
        assert not c.validate(record, "resolution"), c.validate(record, "resolution")
        assert len(record["proposal"]) <= c.MAX_STATEMENT_CHARS


def test_the_whole_queue_from_the_scenario(scenario):
    run_scenario_pairs(scenario)
    judged_out = scenario["root"] / "judged"
    run_judge(scenario["out"] / "candidates.jsonl", "cheap", judged_out, FakeJudge())
    queue_out = scenario["root"] / "queue"
    code = main(["resolve", "--pairs", str(judged_out / "pairs.jsonl"), "--claims", str(scenario["out"] / "claims.jsonl"),
                 "--out", str(queue_out)])
    assert code == 0
    items = read_lines(queue_out / "resolutions.jsonl")
    assert all(not c.validate(r, "resolution") for r in items)
    by = {frozenset((NAME[r["a"]], NAME[r["b"]])): r for r in items}
    # different scope makes no item
    assert P("D1_G", "D1_E") not in by and P("D2_A", "D2_B") not in by
    assert len(items) == 11

    def check(pair: frozenset[str], priority: str, rule: str, kind: str, winner: str | None) -> None:
        record = by[pair]
        got_winner = None if record["winner"] is None else NAME[record[record["winner"]]]
        assert (record["priority"], record["rule_applied"], record["resolution_kind"], got_winner) == (priority, rule, kind, winner), pair
        assert record["status"] == "open" and record["id"] == "r-" + record["pair"][2:]

    # (a) the dated decision in the owner's words takes the rule out of both files read always
    check(P("A_DEC", "A_R1"), "important", "revoked_or_superseded_by_owner", "superseded_cited", "A_DEC")
    check(P("A_DEC", "A_R2"), "important", "revoked_or_superseded_by_owner", "superseded_cited", "A_DEC")
    check(P("A_R1", "A_R2"), "can_wait", "copy", "duplicate", None)
    # the newer memory in the owner's words: update the law and the decision
    check(P("A_R1", "MEM"), "important", "owner_over_agent", "newer_memory", "MEM")
    check(P("A_DEC", "MEM"), "important", "revoked_or_superseded_by_owner", "newer_memory", "MEM")
    # (b) replaced, still cited in a skill read on task: the same rule in an older version, in another file
    check(P("B_NEW", "B_OLD"), "important", "revoked_or_superseded_by_owner", "stale_copy", "B_NEW")
    assert by[P("B_NEW", "B_OLD")]["proposal"].startswith("Update the older copy")
    # (c) revoked, still sealed as a rule on another line of a file read always
    check(P("C_SEAL", "C_REV"), "important", "revoked_or_superseded_by_owner", "superseded_cited", "C_REV")
    # (e) identical copies, in each notebook against the global one
    check(P("E_G", "E_P"), "can_wait", "copy", "duplicate", None)
    check(P("E_G", "E_O"), "can_wait", "copy", "duplicate", None)
    assert by[P("E_G", "E_O")]["notebook"] == "oficina" and by[P("E_G", "E_P")]["notebook"] == "estudio"
    # (f) two laws in conflict, both read always: blocking, the person decides
    check(P("F1", "F2"), "blocking", "owner_decides", "conflict", None)
    # queue order: blocking first
    assert items[0]["priority"] == "blocking" and [r["priority"] for r in items] == sorted(
        (r["priority"] for r in items), key=("blocking", "important", "can_wait").index)
    summary = json.loads((queue_out / "resolve-summary.json").read_text(encoding="utf-8"))
    assert summary["by_priority"] == {"blocking": 1, "important": 7, "can_wait": 3}
    assert summary["by_rule"] == {"copy": 3, "owner_decides": 1, "owner_over_agent": 2, "revoked_or_superseded_by_owner": 5}
    assert summary["not_queued"] == {"different_scope": 2}
    # the proposal says what to do and quotes both claims, short
    proposal = by[P("A_DEC", "A_R1")]["proposal"]
    assert proposal.startswith("Take") and "planilha de horas" in proposal and "regras.md:7" in proposal and "2026-11-20" in proposal
    assert by[P("F1", "F2")]["proposal"].startswith("Decide which holds") and "two laws" in by[P("F1", "F2")]["proposal"]
    assert by[P("A_R1", "MEM")]["proposal"].startswith("Update the law") and "2026-12-01" in by[P("A_R1", "MEM")]["proposal"]
    assert by[P("A_DEC", "MEM")]["proposal"].startswith("Update the decision")


def test_proposals_in_portuguese(scenario):
    run_scenario_pairs(scenario)
    judged_out = scenario["root"] / "judged"
    run_judge(scenario["out"] / "candidates.jsonl", "cheap", judged_out, FakeJudge())
    summary = run_resolve(judged_out / "pairs.jsonl", scenario["out"] / "claims.jsonl", scenario["root"] / "fila", lang="pt")
    assert summary["blocking"][0]["proposal"].startswith("Decidir qual vale") and "duas leis" in summary["blocking"][0]["proposal"]


def test_cli_pairs_prints_and_writes(scenario, capsys):
    code = main(["pairs", "--verified", str(scenario["verified"]), "--inventory", str(scenario["inventory"]),
                 "--workspace", str(scenario["workspace"]), "--out", str(scenario["out"])])
    assert code == 0
    printed = capsys.readouterr().out
    assert "13 (3 copies with no model, 10 to judge" in printed
    for name in ("claims.jsonl", "claims-held.jsonl", "candidates.jsonl", "seals.jsonl", "pairs-summary.json"):
        assert (scenario["out"] / name).is_file()


# --- 5. what the first real run asked to change -------------------------------------------------

PAUTA = source("estudio", "pauta.md", "estudio", "state", "always")
REVISAO = source("estudio", "guia-revisao.md", "estudio", "law", "on_task")


def reading(src: dict[str, Any], line: int, quote: str, platform: str = "claude", **fields: Any) -> dict[str, Any]:
    return {"claim": claim(src, line, quote, **fields), "claim_id": c.claim_id(src["id"], quote), "line_fix": None,
            "markdown_relaxed": False, "platform": platform, "pack": "P1"}


def test_readings_of_one_statement_become_one_claim():
    seal = "✅ Regra: o agente revisa cada roteiro duas vezes antes de entregar."
    entries = [
        reading(PAUTA, 12, seal, "claude", status="suspended", authority="owner_approved", date="2026-11-02"),
        reading(PAUTA, 12, "o agente revisa cada roteiro duas vezes antes de entregar", "codex", status="suspended"),
        reading(PAUTA, 12, "revisa cada roteiro duas vezes", "antigravity"),
        # not held by the others, but on overlapping lines and with the same words
        reading(PAUTA, 11, "Cada roteiro: duas revisões do agente antes de entregar", "antigravity", line_end=12, status="suspended"),
        # one long line, two statements one reader wrote apart: never joined
        reading(PAUTA, 20, "As capas novas saem em fundo escuro.", "claude"),
        reading(PAUTA, 20, "O lote de vinhetas fica para janeiro.", "claude"),
        # a tie on the status goes to the dated revocation; one quote holds the other, though the lines differ
        reading(REVISAO, 3, "Toda legenda passa pela revisora antes de subir.", "claude"),
        reading(REVISAO, 4, "Toda legenda passa pela revisora", "codex", status="revoked", date="2026-11-20"),
    ]
    unified, held, stats = unify(entries, [PAUTA, REVISAO], ["estudio"])
    assert not held
    assert (stats["claim_ids"], stats["statements"], stats["joined_ids"]) == (8, 4, 4)
    by_quote = {u["claim"]["quote"]: u for u in unified}
    joined = by_quote[seal]  # the longest quote stays, with its own verified id
    assert joined["claim_id"] == c.claim_id(PAUTA["id"], seal)
    assert joined["platforms"] == ["claude", "codex", "antigravity"] and joined["readings"] == 4
    assert len(joined["merged_ids"]) == 3 and joined["line_fix"] == [11, 12]
    assert joined["claim"]["status"] == "suspended"  # 3 of 4
    assert "status" in joined["disagree"]
    revisora = by_quote["Toda legenda passa pela revisora antes de subir."]
    assert revisora["claim"]["status"] == "revoked" and revisora["claim"]["date"] == "2026-11-20"
    assert {"As capas novas saem em fundo escuro.", "O lote de vinhetas fica para janeiro."} <= set(by_quote)
    for item in unified:
        assert not c.validate(item["claim"], "claim")
    found, _ = find(unified)
    assert not [r for r in found if r["verdict"] == "copy"]  # no copy pair between cuts of one sentence


def test_a_claim_that_names_what_it_replaces_is_paired_with_what_mentions_it():
    dec = source("estudio", "decisoes.md", "estudio", "agenda", "on_demand", layer="T2")
    guia = source("estudio", "guia-roteiro.md", "estudio", "law", "on_task")
    other = source("oficina", "guia.md", "oficina", "law", "always")
    entries = {
        "H_DEC": reading(dec, 4, '✅ Atualização 21/11: o tom agora é de clareza, não "texto enxuto" (decisão da Lia)',
                         category="decision", authority="owner_approved", date="2026-11-21", subject="tom-dos-textos"),
        "H_OLD": reading(guia, 9, "Antes de entregar um roteiro, reler o guia de texto enxuto e cortar tudo que sobra.",
                         subject="revisao-de-roteiro"),
        "H_NOPE": reading(guia, 15, "Os roteiros longos ficam na pasta de rascunhos.", subject="pasta-de-roteiros"),
        "H_HINT": reading(dec, 8, "As capas agora vão para a gráfica do centro.", category="decision", date="2026-11-12",
                          subject="grafica-nova", supersedes_hint="a regra de 05/11 que mandava as capas para a gráfica do bairro"),
        "H_CAPA": reading(guia, 20, "As capas seguem para a gráfica do bairro, toda segunda.", date="2026-11-05",
                          subject="grafica-das-capas"),
        "H_DATE": reading(guia, 30, "O cofre das fotos roda de madrugada.", date="2026-11-05"),  # only the date of H_HINT: not enough
        "H_SUBST": reading(dec, 12, "Isso substitui a regra antiga das vinhetas em vídeo curto.", category="decision", date="2026-11-14"),
        "H_VIN": reading(guia, 25, "Toda vinheta de vídeo curto tem no máximo três segundos.", subject="vinhetas"),
        "O_ENX": reading(other, 3, "O guia de texto enxuto vale para as legendas.", notebook="oficina"),
    }
    names = {e["claim_id"]: name for name, e in entries.items()}
    unified, _, _ = unify(list(entries.values()), [dec, guia, other], ["estudio", "oficina"])
    found, summary = find(unified)
    by = {frozenset((names[r["a"]["id"]], names[r["b"]["id"]])): r for r in found}
    for pair in (P("H_DEC", "H_OLD"), P("H_HINT", "H_CAPA"), P("H_SUBST", "H_VIN")):
        assert pair in by and "hint" in by[pair]["reasons"], pair
        assert by[pair]["jaccard"] < cand_mod.LEXICAL_MIN  # found by the hint, not by the words
    assert set(by) == {P("H_DEC", "H_OLD"), P("H_HINT", "H_CAPA"), P("H_SUBST", "H_VIN")}  # nothing else, never O_ENX
    assert summary["by_reason"]["hint"] == 3 and summary["claims_naming_what_they_replace"] == 3


def test_a_memory_index_line_is_a_truncated_mention_not_an_item(tmp_path):
    index = source("memoria-agente", "MEMORY.md", "ambiguous", "memory", "always")
    note = source("memoria-agente", "nota-capas.md", "ambiguous", "memory", "on_task")
    entries = {
        "IDX": reading(index, 4, "Capas: fundo escuro e título curto (ver a nota)", category="memory"),
        "NOTE": reading(note, 3, "As capas usam fundo escuro e título curto em todo vídeo.", category="memory"),
        "LAWC": reading(LAW, 50, "As capas usam fundo claro em todo vídeo."),
    }
    names = {e["claim_id"]: name for name, e in entries.items()}
    ids = {name: e["claim_id"] for name, e in entries.items()}
    unified, _, _ = unify(list(entries.values()), [index, note, LAW], ["estudio"])
    assert {names[u["claim_id"]]: u["memory_index"] for u in unified} == {"IDX": True, "NOTE": False, "LAWC": False}
    claims_file = tmp_path / "claims.jsonl"
    claims_file.write_text("".join(json.dumps(u, ensure_ascii=False) + "\n" for u in unified), encoding="utf-8")

    def pair(x: str, y: str, verdict: str, winner: str | None = None) -> dict[str, Any]:
        a, b = sorted((ids[x], ids[y]))
        side = None if winner is None else ("a" if ids[winner] == a else "b")
        return {"kind": "pair", "id": c.pair_id(a, b), "a": a, "b": b, "verdict": verdict, "winner": side,
                "confidence": "high", "why": "x", "judge": "m", "level": "cheap"}

    pairs_file = tmp_path / "pairs.jsonl"
    records = [pair("IDX", "NOTE", "copy"), pair("IDX", "LAWC", "conflicts"), pair("NOTE", "LAWC", "conflicts")]
    pairs_file.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    summary = run_resolve(pairs_file, claims_file, tmp_path / "fila")
    items = read_lines(tmp_path / "fila" / "resolutions.jsonl")
    assert [frozenset((names[r["a"]], names[r["b"]])) for r in items] == [P("NOTE", "LAWC")]
    truncated = read_lines(tmp_path / "fila" / "truncated.jsonl")
    assert len(truncated) == 1 and names[truncated[0]["index_claim"]] == "IDX" and names[truncated[0]["note_claim"]] == "NOTE"
    assert summary["memory_index_other_pairs"] == [records[1]["id"]]
    assert summary["not_queued"] == {"memory_index_mention": 1, "memory_index_other": 1}


def test_history_already_written_stays_visible_but_can_wait(tmp_path):
    entries = {
        "OLD": reading(REVISAO, 8, "A pesquisa longa vai primeiro para o outro agente.", status="revoked", authority="owner_approved",
                       date="2026-11-22"),
        "NEW": reading(REVISAO, 12, "O agente principal faz a pesquisa longa com os próprios ajudantes.", date="2026-12-05"),
        "OLD2": reading(LAW, 60, "A pesquisa curta vai primeiro para o outro agente.", status="superseded"),
        "NEW2": reading(LAW, 61, "O agente principal faz a pesquisa curta sozinho.", date="2026-12-05"),
    }
    names = {e["claim_id"]: n for n, e in entries.items()}
    ids = {n: e["claim_id"] for n, e in entries.items()}
    unified, _, _ = unify(list(entries.values()), [REVISAO, LAW], ["estudio"])
    claims_file = tmp_path / "claims.jsonl"
    claims_file.write_text("".join(json.dumps(u, ensure_ascii=False) + "\n" for u in unified), encoding="utf-8")
    records = []
    for old, new in (("OLD", "NEW"), ("OLD2", "NEW2")):
        a, b = sorted((ids[old], ids[new]))
        records.append({"kind": "pair", "id": c.pair_id(a, b), "a": a, "b": b, "verdict": "supersedes",
                        "winner": "a" if a == ids[new] else "b", "confidence": "high", "why": "x", "judge": "m", "level": "medium"})
    (tmp_path / "pairs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    summary = run_resolve(tmp_path / "pairs.jsonl", claims_file, tmp_path / "fila")
    by = {frozenset((names[r["a"]], names[r["b"]])): r for r in read_lines(tmp_path / "fila" / "resolutions.jsonl")}
    assert summary["already_settled"] == 1 and summary["not_queued"] == {}
    # the old rule in the owner's words, already revoked, does not win back over the new one (rule 2 would say so)
    for pair, new in ((P("OLD", "NEW"), "NEW"), (P("OLD2", "NEW2"), "NEW2")):
        assert names[by[pair][by[pair]["winner"]]] == new and by[pair]["rule_applied"] == "revoked_or_superseded_by_owner"
    # read on task and already revoked: history already written, visible, nothing to change
    assert by[P("OLD", "NEW")]["priority"] == "can_wait"
    assert by[P("OLD", "NEW")]["proposal"].startswith("Already written in the notes") and "marked revoked" in by[P("OLD", "NEW")]["proposal"]
    # read always: the old text still costs every session
    assert by[P("OLD2", "NEW2")]["priority"] == "important" and by[P("OLD2", "NEW2")]["proposal"].startswith("Take")


FORUM_TEXT = "\n".join([
    "# Fórum de leitores",  # 1
    "",  # 2
    "## 02/11: conta do fórum encerrada, regra do fórum suspensa",  # 3
    "- O agente não responde mais no fórum em nome da Lia.",  # 4
    "",  # 5
    "## ✅ Regra 01/11: o agente responde no fórum como a Lia",  # 6
    "",  # 7
    '- Autorização: "pode responder as dúvidas simples como se fosse eu".',  # 8
    "- Ritmo: no máximo três respostas por dia, sem link.",  # 9
    "",  # 10
    "## ✅ Regra 05/11: o resumo semanal sai na sexta",  # 11
    "- O resumo semanal sai toda sexta, com os números da semana.",  # 12
    "- REVOGADA em 20/11: o resumo também ia para a lista antiga.",  # 13
    "",  # 14
    "## Arquivo",  # 15
    "- ✅ Regra: o painel antigo de leitura fica aberto para consulta (REVOGADA em 10/11).",  # 16
    "",  # 17
    "## ✅ Regra 03/11: a planilha de capas fica na pasta da equipe",  # 18
    "- A planilha de capas fica na pasta da equipe, atualizada toda manhã.",  # 19
]) + "\n"


@pytest.fixture
def seal_world(tmp_path: Path) -> dict[str, Any]:
    marks = ["✅ Regra", "Regra", "Decisão", "REVOGADA", "SUSPENSA", "NUNCA"]
    (tmp_path / "estudio.lastro.json").write_text(json.dumps(
        {"lastro_profile": 1, "notebook": "estudio", "root": "notas/estudio", "decision_marks": marks}), encoding="utf-8")
    workspace = tmp_path / "workspace.json"
    workspace.write_text(json.dumps({"lastro_workspace": 1, "notebooks": [{"name": "estudio", "profile": "estudio.lastro.json"}]}),
                         encoding="utf-8")
    data = FORUM_TEXT.encode("utf-8")
    (tmp_path / "copia").mkdir()
    (tmp_path / "copia" / "forum.md").write_bytes(data)
    forum = source("estudio", "forum.md", "estudio", "law", "always", path=(tmp_path / "copia" / "forum.md").as_posix(),
                   sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    q8 = 'Autorização: "pode responder as dúvidas simples como se fosse eu".'
    entries = {
        "S8": reading(forum, 8, q8, "claude", status="suspended", authority="owner_quote", date="2026-11-01"),
        "S8b": reading(forum, 8, "pode responder as dúvidas simples como se fosse eu", "codex", status="suspended"),
        "S8c": reading(forum, 8, '"pode responder as dúvidas simples como se fosse eu"', "antigravity"),
        "S9": reading(forum, 9, "Ritmo: no máximo três respostas por dia, sem link.", status="superseded"),
        "S13": reading(forum, 13, "o resumo também ia para a lista antiga.", status="revoked", date="2026-11-20"),
        "S16": reading(forum, 16, "o painel antigo de leitura fica aberto para consulta", status="revoked"),
        "S19": reading(forum, 19, "A planilha de capas fica na pasta da equipe, atualizada toda manhã.", status="superseded"),
        "S4": reading(forum, 4, "O agente não responde mais no fórum em nome da Lia."),
    }
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text(json.dumps(forum, ensure_ascii=False) + "\n", encoding="utf-8")
    verified = tmp_path / "verified-claims.jsonl"
    verified.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries.values()), encoding="utf-8")
    return {"root": tmp_path, "workspace": workspace, "inventory": inventory, "verified": verified, "out": tmp_path / "out",
            "ids": {name: e["claim_id"] for name, e in entries.items()}, "forum": forum}


def test_a_revoked_rule_that_keeps_the_rule_seal_becomes_an_item(seal_world):
    w = seal_world
    summary = run_pairs([w["verified"]], w["inventory"], w["workspace"], w["out"])
    seals = read_lines(w["out"] / "seals.jsonl")
    names = {cid: name for name, cid in w["ids"].items()}
    assert {names[s["claim"]]: (s["seal_line"], s["mark"]) for s in seals} == {
        "S8": (6, "✅ Regra"), "S9": (6, "✅ Regra"), "S19": (18, "✅ Regra")}
    assert summary["seals"] == {"out_of_force": 5, "checked": 5, "marked_revoked": 2, "no_seal": 0, "unreadable": 0, "stale_seals": 3}
    assert summary["claims"]["joined_ids"] == 2  # the three cuts of line 8 are one claim
    (w["root"] / "pairs.jsonl").write_text("", encoding="utf-8")
    result = run_resolve(w["root"] / "pairs.jsonl", w["out"] / "claims.jsonl", w["root"] / "fila")
    items = read_lines(w["root"] / "fila" / "resolutions.jsonl")
    assert result["from_seals"] == 2 and len(items) == 2
    assert all(not c.validate(r, "resolution") for r in items)
    forum_item, sheet_item = items  # queue order: blocking first
    # the forum seal touches a public action: blocking; the sheet one: important
    assert (names[forum_item["a"]], forum_item["b"] == forum_item["a"], forum_item["priority"]) == ("S8", True, "blocking")
    assert (names[sheet_item["a"]], sheet_item["priority"]) == ("S19", "important")
    for item in items:
        assert (item["resolution_kind"], item["rule_applied"], item["winner"]) == ("superseded_cited", "revoked_or_superseded_by_owner", None)
    assert forum_item["proposal"].startswith("Mark the text at forum.md:6") and "2 claims under it are out of force" in forum_item["proposal"]
    assert sheet_item["proposal"].startswith("Mark the text at forum.md:18") and "superseded" in sheet_item["proposal"]


def test_a_changed_source_is_not_read_for_seals(seal_world):
    w = seal_world
    Path(w["forum"]["path"]).write_text(FORUM_TEXT + "- uma linha nova\n", encoding="utf-8")
    summary = run_pairs([w["verified"]], w["inventory"], w["workspace"], w["out"])
    assert summary["seals"]["stale_seals"] == 0 and summary["seals"]["unreadable"] == 5


def test_judge_reuses_earlier_verdicts_and_lists_what_is_new(scenario):
    run_scenario_pairs(scenario)
    first = scenario["root"] / "j1"
    run_judge(scenario["out"] / "candidates.jsonl", "cheap", first, FakeJudge())
    judged_before = [p for p in read_lines(first / "pairs.jsonl") if p["judge"] != "exact-quote"]
    kept = judged_before[:4]
    swapped = {**judged_before[4], "a": judged_before[4]["b"], "b": judged_before[4]["a"]}  # not the same pair any more
    old = scenario["root"] / "old-pairs.jsonl"
    old.write_text("".join(json.dumps(p) + "\n" for p in kept + [swapped]), encoding="utf-8")

    def refuse(call: JudgeCall) -> RunResult:
        raise AssertionError("no CLI should run")

    out = scenario["root"] / "j2"
    summary = run_judge(scenario["out"] / "candidates.jsonl", "cheap", out, refuse, dry_run=True, reuse=old)
    assert (summary["reused"], summary["pending"], summary["pairs"]) == (4, 6, 6)
    pairs = read_lines(out / "pairs.jsonl")
    assert len(pairs) == 3 + 4 and {p["id"] for p in kept} <= {p["id"] for p in pairs}
    pending = {r["pair_id"] for r in read_lines(out / "pending.jsonl")}
    assert len(pending) == 6 and not pending & {p["id"] for p in kept} and judged_before[4]["id"] in pending
