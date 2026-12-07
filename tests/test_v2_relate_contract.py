"""B0: what Lastro v2 needs from relate-db 1.4.0, proved on a real vault.

- the v2 ontology opens (new labels, relationships declared with properties);
- a relationship carries properties (lines, quote, copy state) and they come
  back the same after the vault is closed and opened again;
- integer properties stay integers;
- Relate refuses a relationship whose endpoints the ontology does not allow,
  and a value of the wrong type;
- a notebook vault is created with its marker, and Lastro refuses folders
  without one.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
import relate

from lastro.schema import LABELS_V2, ONTOLOGY_V2, RELATE_ENV_V2, LinkRefused, check_link, relationship_endpoints
from lastro.schema.vaultmark import MARKER, NotAVault, init_vault, require_vault


def _connect(vault: Path) -> "relate.Connection":
    os.environ.update(RELATE_ENV_V2)
    return relate.connect(str(vault))


def _seed(conn: "relate.Connection") -> None:
    conn.execute(
        "MERGE (s:Source {name: 's-abc'}) SET s.path = 'mega/constituicao.md', s.sha256 = $sha, "
        "s.layer = 'T1', s.tokens = 1200, s.read_mode = 'always', s.weight_class = 'daily', s.notebook = 'demo'",
        {"sha": "0" * 64},
    ).fetchall()
    conn.execute(
        "MERGE (r:Rule {name: 'commits-carry-the-owner-name'}) SET r.title = 'Commits carry the owner name', "
        "r.status = 'active', r.rule = 'Commits carry only the owner name.', r.weight = 7, "
        "r.weight_why = 'law, always read', r.authority = 'owner_quote', r.notebook = 'global'"
    ).fetchall()
    conn.execute(
        "MERGE (d:Decision {name: 'quota-rule-removed'}) SET d.title = 'Quota rule removed', d.status = 'active', "
        "d.decided_on = '2026-12-05', d.decided_by = 'owner', d.statement = 'The quota rule is gone.'"
    ).fetchall()
    conn.execute("MERGE (m:Memory {name: 'prefers-short-replies'}) SET m.status = 'active', m.statement = 'Short.'").fetchall()
    conn.execute("MERGE (t:State {name: 'deadline-friday'}) SET t.status = 'active', t.stale = 'no', t.as_of = '2026-12-06'").fetchall()
    conn.execute("MERGE (q:Resolution {name: 'q-1'}) SET q.kind = 'conflict', q.priority = 'blocking', q.status = 'open', q.proposal = 'Keep the newer.'").fetchall()
    conn.execute("MERGE (a:Agent {name: 'claude-code'}) SET a.entry_points = 'CLAUDE.md'").fetchall()
    conn.execute("MERGE (f:Reference {name: 'tokens-study'}) SET f.tokens = 5000, f.has_decision = 'no', f.summary = 'Tokens.'").fetchall()
    conn.execute(
        "MATCH (r:Rule {name: 'commits-carry-the-owner-name'}), (s:Source {name: 's-abc'}) "
        "MERGE (r)-[m:MENTIONED_IN]->(s) SET m.line_start = 3, m.line_end = 4, "
        "m.quote = 'Commits carry only the owner name', m.copy_state = 'current'"
    ).fetchall()
    conn.execute(
        "MATCH (a:Agent {name: 'claude-code'}), (s:Source {name: 's-abc'}) "
        "MERGE (a)-[l:LOADS]->(s) SET l.order = 1, l.mode = 'always'"
    ).fetchall()
    conn.execute(
        "MATCH (d:Decision {name: 'quota-rule-removed'}), (r:Rule {name: 'commits-carry-the-owner-name'}) "
        "MERGE (q:Resolution {name: 'q-1'}) MERGE (q)-[:ABOUT]->(d) MERGE (q)-[:ABOUT]->(r)"
    ).fetchall()


@pytest.fixture()
def vault(tmp_path: Path) -> Path:
    return init_vault(tmp_path / "vault", "demo")


def test_the_v2_ontology_opens_and_relationship_properties_survive_a_reopen(vault: Path) -> None:
    conn = _connect(vault)
    _seed(conn)
    conn.flush()
    conn.close()

    note = (vault / "Rule" / "commits-carry-the-owner-name.md").read_text(encoding="utf-8")
    assert "MENTIONED_IN" in note and "Source/s-abc" in note

    conn = _connect(vault)
    try:
        rows = conn.execute(
            "MATCH (r:Rule)-[m:MENTIONED_IN]->(s:Source) RETURN r.name AS rule, m.line_start AS a, "
            "m.line_end AS b, m.quote AS quote, m.copy_state AS state, s.tokens AS tokens, r.weight AS weight"
        ).fetchall()
        assert [dict(r) for r in rows] == [{
            "rule": "commits-carry-the-owner-name", "a": 3, "b": 4,
            "quote": "Commits carry only the owner name", "state": "current", "tokens": 1200, "weight": 7,
        }]
        loads = conn.execute("MATCH (:Agent)-[l:LOADS]->(s:Source) RETURN l.order AS o, l.mode AS m").fetchall()
        assert [dict(r) for r in loads] == [{"o": 1, "m": "always"}]
        about = conn.execute("MATCH (:Resolution {name: 'q-1'})-[:ABOUT]->(x) RETURN labels(x)[0] AS l ORDER BY l").fetchall()
        assert [r["l"] for r in about] == ["Decision", "Rule"]
        labels = {r["l"] for r in conn.execute("MATCH (n) RETURN DISTINCT labels(n)[0] AS l").fetchall()}
        assert labels <= set(LABELS_V2)
    finally:
        conn.close()


def test_relate_does_not_check_endpoints_so_lastro_does(vault: Path) -> None:
    """Found in B0: relate-db 1.4.0 writes a link the ontology does not declare,
    even one of an undeclared type, and reopens it without a word. If this test
    starts failing, Relate began to check endpoints: keep Lastro's check anyway."""
    conn = _connect(vault)
    try:
        _seed(conn)
        conn.execute(
            "MATCH (r:Rule {name: 'commits-carry-the-owner-name'}), (a:Agent {name: 'claude-code'}) "
            "MERGE (r)-[:MENTIONED_IN]->(a)"
        ).fetchall()
        rows = conn.execute("MATCH (:Rule)-[x:MENTIONED_IN]->(a:Agent) RETURN count(x) AS n").fetchall()
        assert rows[0]["n"] == 1
    finally:
        conn.close()
    with pytest.raises(LinkRefused):
        check_link("MENTIONED_IN", "Rule", "Agent")
    with pytest.raises(LinkRefused):
        check_link("NOT_DECLARED", "Rule", "Source")
    check_link("MENTIONED_IN", "Rule", "Source")
    check_link("LOADS", "Agent", "Source")
    check_link("ABOUT", "Resolution", "State")


def test_the_endpoint_table_reads_every_relationship_of_the_ontology() -> None:
    text = ONTOLOGY_V2.read_text(encoding="utf-8")
    section = text.split("\nrelationships:\n", 1)[1]
    declared = len(re.findall(r"(?m)^  [A-Z][A-Z0-9_]*:", section))
    assert len(relationship_endpoints()) == declared
    types = {t for t, _, _ in relationship_endpoints()}
    assert {"MENTIONED_IN", "SUPERSEDES", "CONFLICTS_WITH", "ABOUT", "APPLIES_TO", "DERIVES_FROM",
            "CITES", "LOADS", "NEXT_READ", "SUMMARIZED_IN", "BORN_FROM", "ANCHORED_ON", "IN_FAMILY"} <= types


def test_relate_refuses_a_value_of_the_wrong_type(vault: Path) -> None:
    conn = _connect(vault)
    try:
        _seed(conn)
        with pytest.raises(relate.Error):
            conn.execute("MATCH (r:Rule {name: 'commits-carry-the-owner-name'}) SET r.weight = 'seven'").fetchall()
    finally:
        conn.close()


def test_a_new_vault_has_its_marker_and_passes_the_check(vault: Path) -> None:
    assert (vault / MARKER).is_file()
    assert (vault / "ontology.yaml").is_file()
    assert require_vault(vault)["notebook"] == "demo"


def test_a_folder_without_marker_is_refused(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "ontology.yaml").write_text("id: lastro\n", encoding="utf-8")
    with pytest.raises(NotAVault, match="no .lastro-vault"):
        require_vault(notes)


def test_a_notebook_is_refused_even_with_a_marker(tmp_path: Path) -> None:
    vault = init_vault(tmp_path / "v", "demo")
    (vault / "CLAUDE.md").write_text("# rules\n", encoding="utf-8")
    with pytest.raises(NotAVault, match="looks like a notebook"):
        require_vault(vault)


def test_foreign_notes_inside_a_vault_are_refused(tmp_path: Path) -> None:
    vault = init_vault(tmp_path / "v", "demo")
    (vault / "agenda").mkdir()
    with pytest.raises(NotAVault, match="not part of a vault"):
        require_vault(vault)


def test_init_refuses_a_folder_with_notes_in_it(tmp_path: Path) -> None:
    notes = tmp_path / "notebook"
    notes.mkdir()
    (notes / "constituicao.md").write_text("lei\n", encoding="utf-8")
    with pytest.raises(NotAVault, match="not empty"):
        init_vault(notes, "demo")


def test_init_refuses_the_vault_of_another_notebook(tmp_path: Path) -> None:
    init_vault(tmp_path / "v", "demo")
    with pytest.raises(NotAVault, match="not 'other'"):
        init_vault(tmp_path / "v", "other")
