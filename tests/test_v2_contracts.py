"""B0: the record formats of v2 accept what they should and refuse the rest."""

from __future__ import annotations

import copy
import json

import pytest

from lastro.schema import MODELS_TABLE, READER_HEADER
from lastro.schema import contracts as c

CLAIM = {
    "kind": "claim", "pack": "T1-claude-01", "source": "s-0123456789ab",
    "line_start": 12, "line_end": 13,
    "quote": "Commits só com o nome da Ana, sem trailer de IA.",
    "statement": "Commits saem só com o nome da Ana.",
    "category": "rule", "authority": "agent_note", "status": "in_force",
    "notebook": "global", "confidence": "high",
    "date": "2026-11-27", "date_raw": "27/11", "decided_by": "Ana", "subject": "commit-author",
    "scope": {"projects": [], "tools": ["git"], "task_kinds": ["commit"]},
    "supersedes_hint": None, "proposes_change": False,
}
CARD = {
    "kind": "card", "pack": "T3-agy-04", "source": "s-0123456789ab", "type": "research",
    "date": None, "summary": "Contagem de tokens do acervo.", "has_decision": False,
    "notebook": "personal", "claims": 0, "confidence": "high",
}
PAIR = {
    "kind": "pair", "id": "p-1", "a": "c-1", "b": "c-2", "verdict": "supersedes", "winner": "b",
    "confidence": "low", "why": "A decisão de 05/12 remove a regra.", "judge": "claude-haiku-5-5", "level": "cheap",
}
SOURCE = {
    "kind": "source", "id": "s-0123456789ab", "root": "personal", "notebook": "personal",
    "relpath": "constituicao.md", "path": "C:/x/constituicao.md", "sha256": "a" * 64,
    "bytes": 100, "tokens": 30, "words": 15, "layer": "T1", "file_kind": "law",
    "read_mode": "always", "weight_class": "daily", "agent_origin": None, "mtime": "2026-12-06T10:00:00",
    "duplicate_of": None, "links": ["s-1"], "excluded": None, "tokens_estimated": False,
}
CONSUMPTION = {
    "kind": "consumption", "platform": "codex", "plan": "plus", "reader_model": "gpt-6-luna",
    "pack": "PILOT-codex", "pack_tokens_o200k": 100000, "input_tokens": 2_100_000, "output_tokens": 30000,
    "duration_s": 812.5, "compacted": False, "started_at": "2026-12-07T02:00:00-04:00",
    "pct_5h_before": 3.0, "pct_5h_after": 11.0, "calls": 14,
}


RESOLUTION = {
    "kind": "resolution", "id": "q-1", "pair": "p-1", "a": "c-1", "b": "c-2", "notebook": "work",
    "resolution_kind": "stale_copy", "priority": "important", "proposal": "Update the old copy to the rule of 05/12.",
    "winner": "b", "rule_applied": "revoked_or_superseded_by_owner", "status": "open",
}


def test_resolution_contract() -> None:
    assert c.validate(RESOLUTION) == []
    assert any("priority must be one of" in p for p in c.validate({**RESOLUTION, "priority": "urgent"}))
    assert any("rule_applied must be one of" in p for p in c.validate({**RESOLUTION, "rule_applied": "vibes"}))


@pytest.mark.parametrize("record", [CLAIM, CARD, PAIR, SOURCE, CONSUMPTION, {"kind": "batch_done", "pack": "P", "sources": ["s-1"]}])
def test_valid_records_pass(record: dict) -> None:
    assert c.validate(record) == []


def _broken(record: dict, **changes: object) -> dict:
    out = copy.deepcopy(record)
    for key, value in changes.items():
        if value is KeyError:
            out.pop(key)
        else:
            out[key] = value
    return out


@pytest.mark.parametrize("record, expected", [
    (_broken(CLAIM, quote=KeyError), "quote is missing"),
    (_broken(CLAIM, quote="   "), "quote must not be empty"),
    (_broken(CLAIM, category="opinion"), "category must be one of"),
    (_broken(CLAIM, status="active"), "status must be one of"),
    (_broken(CLAIM, line_start=0), "line_start must be at least 1"),
    (_broken(CLAIM, line_start=20, line_end=13), "line_end is before line_start"),
    (_broken(CLAIM, line_start="12"), "line_start must be a whole number"),
    (_broken(CLAIM, line_start=True), "line_start must be a whole number"),
    (_broken(CLAIM, date="27/11/2026"), "date must be an ISO date"),
    (_broken(CLAIM, notebook="My Notes"), "notebook must be a notebook name"),
    (_broken(CLAIM, subject="Commit Author"), "subject must be a lowercase slug"),
    (_broken(CLAIM, statement="x" * 401), "statement must have at most 400"),
    (_broken(CLAIM, scope={"people": []}), "scope has an unknown key"),
    (_broken(CLAIM, invented_field=1), "invented_field is not a field of claim"),
    (_broken(CARD, has_decision="no"), "has_decision must be true or false"),
    (_broken(CARD, summary="y" * 301), "summary must have at most 300"),
    (_broken(CARD, type="essay"), "type must be one of"),
    (_broken(PAIR, b="c-1"), "a and b are the same claim"),
    (_broken(PAIR, winner=None), "a supersedes verdict names the winner"),
    (_broken(PAIR, verdict="maybe"), "verdict must be one of"),
    (_broken(SOURCE, sha256="ABC"), "sha256 must be a sha256"),
    (_broken(SOURCE, layer="T4"), "layer must be one of"),
    (_broken(CONSUMPTION, compacted=KeyError), "compacted is missing"),
    ({"kind": "essay"}, "unknown kind"),
    ([1, 2], "not a JSON object"),
])
def test_invalid_records_are_refused_with_a_reason(record: object, expected: str) -> None:
    problems = c.validate(record)
    assert any(expected in p for p in problems), problems


def test_ids_are_stable_across_whitespace_quote_style_and_path_separators() -> None:
    a = c.claim_id("s-1", "Nunca  criar\nArtifact do “claude.ai”")
    b = c.claim_id("s-1", "Nunca criar Artifact do \"claude.ai\"")
    assert a == b and a.startswith("c-") and len(a) == 14
    assert c.claim_id("s-1", "Nunca criar") != c.claim_id("s-2", "Nunca criar")
    assert c.source_id("personal", "guia\\producao.md") == c.source_id("personal", "guia/producao.md")
    assert c.source_id("personal", "x.md") != c.source_id("work", "x.md")
    assert c.pair_id("c-1", "c-2") == c.pair_id("c-2", "c-1")


def test_word_count_and_normalization() -> None:
    assert c.word_count("  um   dois\ttrês ") == 3
    assert c.word_count("") == 0
    assert c.normalize_text("a\u00a0b") == "a b"


def _skeleton() -> dict:
    node = {"id": "n1", "type": "Rule", "label": "Commits", "x": 0.0, "y": 1.5, "size": 4, "ring": 0,
            "sector": "git", "category": "rule", "flags": ["always_read"], "group": "law"}
    return {"version": 1, "notebook": "demo", "generated_at": "2026-12-06T23:00:00",
            "nodes": [node, {**node, "id": "n2"}],
            "edges": [{"id": "e1", "source": "n1", "target": "n2", "type": "CONFLICTS_WITH", "state": "conflict"}]}


def test_graph_skeleton_contract() -> None:
    assert c.validate_graph(_skeleton()) == []
    bad = _skeleton()
    bad["edges"][0]["target"] = "missing"
    bad["nodes"][1]["id"] = "n1"
    problems = c.validate_graph(bad)
    assert any("is not a node" in p for p in problems)
    assert any("repeats" in p for p in problems)
    assert any("version" in p for p in c.validate_graph({**_skeleton(), "version": 2}))


def test_model_table_has_a_window_and_a_source_for_every_model() -> None:
    table = json.loads(MODELS_TABLE.read_text(encoding="utf-8"))
    assert table["planning_max_output"] > 0
    for name, model in table["models"].items():
        assert model["platform"] in c.PLATFORMS, name
        assert isinstance(model["window"], int) and model["window"] > 0, name
        assert model["source"], name
    budget = table["budget"]
    assert budget["working_range"][1] < budget["hard_limit"] < 1_000_000
    for layer in c.LAYERS:
        target = budget["targets"][layer]
        assert target["chunk"] + target["output_reserve"] + budget["header_tokens"] <= target["total"] + target["output_reserve"]


def test_reader_header_names_every_field_of_claim_and_card() -> None:
    text = READER_HEADER.read_text(encoding="utf-8")
    for name in c.CLAIM_SPEC:
        assert f'"{name}"' in text, name
    for name in c.CARD_SPEC:
        assert f'"{name}"' in text, name
    for placeholder in ("{pack_id}", "{owner}", "{output_path}", "{batch_size}", "{min_quote_words}"):
        assert placeholder in text
