"""B6a: the notebook vaults, loaded from a made-up round, weighed, queried and exported.

The workspace is invented: a notebook "norte", a global notebook with the three
agents' instruction files, a home folder for Codex and one Claude memory. The
inventory and the boot chains are built by the real B1 code; the verified
claims, cards, pairs and resolutions are written here as B2a and the pair step
would write them. It reproduces the three kinds of conflict of the real case:

(a) a rule removed by a dated decision but still copied in two files read always;
(b) a rule replaced by a newer one and still cited in a file read on task;
(c) a rule marked revoked in one line while another line still carries the rule seal.

The revocation line of (c) sits in a memory note read on task, next to the seal:
it records the revocation, so it must not count as a citation of the old rule.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from lastro import inventory
from lastro.cli import main
from lastro.graphload import export as export_mod
from lastro.graphload import load as load_mod
from lastro.graphload import plan as plan_mod
from lastro.graphload import queries as gq
from lastro.graphload import weights
from lastro.graphload.inputs import Inputs
from lastro.graphload.vault import VaultWriter, node_properties, relationship_properties
from lastro.schema import LinkRefused
from lastro.schema.contracts import claim_id, pair_id, validate, validate_graph
from lastro.schema.vaultmark import init_vault

TODAY = "2026-12-07"

FILES = {
    "casa/.codex/AGENTS.md": "Responda curto.\n",
    "area/CLAUDE.md": "# Regras gerais\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `regras/licoes.md` — lições\n",
    "area/AGENTS.md": "# Regras gerais\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `regras/licoes.md` — lições\n",
    "area/GEMINI.md": "# Regras gerais\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `regras/licoes.md` — lições\n",
    "area/regras/licoes.md": "# Lições\n\n✅ Regra: datas sempre no formato ISO nas notas.\n",
    "area/.claude/skills/orq-norte/SKILL.md": (
        "# Orquestrador do caderno norte\n\nAntes de qualquer decisão, ler nesta ordem:\n\n"
        "1. `caderno-norte/00-index.md`\n2. [[constituicao]]\n\n"
        "Regra antiga: o relatório semanal sai na sexta-feira.\n"
    ),
    "area/caderno-norte/CLAUDE.md": (
        "# Norte\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `constituicao.md`\n2. `foco.md`\n\n"
        "Toda revisão de texto passa primeiro pelo agente reserva.\n"
    ),
    "area/caderno-norte/AGENTS.md": (
        "# Norte\n\n## Leia SEMPRE antes de qualquer tarefa\n1. `constituicao.md`\n\n"
        "Toda revisão de texto passa primeiro pelo agente reserva.\n"
    ),
    "area/caderno-norte/00-index.md": "# Índice\n\n- [[constituicao]]\n- [[foco]]\n- [[2026-11-05]]\n",
    "area/caderno-norte/constituicao.md": (
        "# Constituição\n\n✅ Regra: o relatório semanal sai na segunda-feira, a partir de 20/11/2026.\n\n"
        "Notas em português simples.\n\nDatas nas notas: formato ISO.\n"
    ),
    "area/caderno-norte/foco.md": "# Foco\n\nEstado em 01/11/2026: lançamento previsto para dezembro.\n",
    "area/caderno-norte/agenda/2026-11-05.md": (
        "# 05/11\n\nDecisão: a regra do agente reserva foi removida em 05/11/2026.\n\n"
        "Estado em 20/11/2026: lançamento adiado para janeiro.\n"
    ),
    "area/caderno-norte/documentos/estudo-cache.md": "# Estudo sobre cache\n\nComparação de três jeitos de guardar cache local.\n",
    "area/caderno-norte/arquivo/antiga.md": "# Antiga\n\nPlanilhas ficam na pasta velha.\n",
    "memoria/MEMORY.md": "# Memória\n\n- [Fórum](nota-forum.md) — regra do fórum\n- [Estilo](nota-estilo.md) — estilo\n",
    "memoria/nota-forum.md": (
        "---\nname: forum\n---\nREVOGADA em 02/11/2026: responder no fórum público em nome do dono.\n\n"
        "✅ Regra: responder no fórum público em nome do dono, sempre com assinatura.\n"
    ),
    "memoria/nota-estilo.md": "O dono prefere respostas curtas.\n\nNo caderno norte, o dono quer resumos em tópicos.\n",
}

PROFILES = {
    "norte": {
        "lastro_profile": 1, "notebook": "norte", "root": "../area/caderno-norte",
        "extra": [{"path": "../area/.claude/skills/orq-norte/SKILL.md", "layer": "law"}],
        "layers": {
            "law": ["constituicao.md", "00-index.md", "CLAUDE.md", "AGENTS.md"], "state": ["foco.md"],
            "log": ["agenda/**"], "research": ["documentos/**"],
        },
        "read_order": ["constituicao.md"],
    },
    "global": {
        "lastro_profile": 1, "notebook": "global", "root": "../area",
        "include": ["CLAUDE.md", "AGENTS.md", "GEMINI.md", "regras/**/*.md"],
        "extra": [{"path": "../casa/.codex/AGENTS.md", "layer": "law"}],
        "layers": {"law": ["CLAUDE.md", "AGENTS.md", "GEMINI.md", "regras/*.md"]},
    },
}

WORKSPACE = {
    "lastro_workspace": 1,
    "notebooks": [{"name": "norte", "profile": "perfis/norte.json", "vault": "cofres/norte"}],
    "global": {"name": "global", "profile": "perfis/global.json", "vault": "cofres/global"},
    "agent_memory": [{"name": "mem-claude", "agent": "claude", "kind": "claude-memory", "path": "memoria"}],
}


# --- the made-up round ----------------------------------------------------------------


class Round:
    """The files of a round on disk, and the ids of what the tests look at."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.inv = root / "rodada" / "inventario"
        self.ver = root / "rodada" / "conferido"
        self.out = root / "rodada" / "carga"
        self.pairs = root / "rodada" / "pairs.jsonl"
        self.resolutions = root / "rodada" / "resolutions.jsonl"
        self.workspace = root / "workspace.json"
        self.records: dict[str, dict[str, Any]] = {}
        self.chains: dict[str, Any] = {}
        self.ids: dict[str, str] = {}  # short name -> claim id
        self.claims: list[dict[str, Any]] = []
        self.cards: list[dict[str, Any]] = []

    def sid(self, suffix: str) -> str:
        hits = [r["id"] for r in self.records.values() if r["path"].endswith(suffix)]
        assert len(hits) == 1, (suffix, hits)
        return hits[0]

    def path_of(self, suffix: str) -> str:
        record = self.records[self.sid(suffix)]
        return f"{record['root']}/{record['relpath']}"

    def claim(self, short: str, suffix: str, quote: str, category: str, status: str, authority: str, notebook: str,
              platforms: tuple[str, ...] = ("claude",), **extra: Any) -> None:
        sid = self.sid(suffix)
        text = Path(self.records[sid]["path"]).read_text(encoding="utf-8")
        line = next(i for i, ln in enumerate(text.splitlines(), 1) if quote in ln)
        record = {
            "kind": "claim", "pack": "T1-claude-01", "source": sid, "line_start": line, "line_end": line,
            "quote": quote, "statement": extra.pop("statement", quote), "category": category,
            "authority": authority, "status": status, "notebook": notebook, "confidence": "high", **extra,
        }
        assert validate(record, "claim") == [], validate(record, "claim")
        cid = claim_id(sid, quote)
        self.ids[short] = cid
        for platform in platforms:
            self.claims.append({"claim": {**record, "pack": f"T1-{platform}-01"}, "claim_id": cid, "line_fix": None,
                                "platform": platform, "pack": f"T1-{platform}-01"})

    def card(self, suffix: str, card_type: str, claims: int, summary: str, date: str | None = None) -> None:
        record = {"kind": "card", "pack": "T1-claude-01", "source": self.sid(suffix), "type": card_type, "date": date,
                  "summary": summary, "has_decision": card_type in ("agenda", "decision_log"),
                  "notebook": self.records[self.sid(suffix)]["notebook"], "claims": claims}
        assert validate(record, "card") == []
        self.cards.append({"card": record, "platform": "claude", "pack": "T1-claude-01"})


def _pair(a: str, b: str, verdict: str, winner: str | None, ids: dict[str, str]) -> dict[str, Any]:
    record = {"kind": "pair", "id": pair_id(ids[a], ids[b]), "a": ids[a], "b": ids[b], "verdict": verdict,
              "winner": winner, "confidence": "high", "why": f"{a} e {b}", "judge": "claude-sonnet-5-5", "level": "medium"}
    assert validate(record, "pair") == [], validate(record, "pair")
    return record


def _resolution(ident: str, a: str, b: str, kind: str, priority: str, winner: str | None, rule: str,
                ids: dict[str, str]) -> dict[str, Any]:
    record = {"kind": "resolution", "id": ident, "pair": pair_id(ids[a], ids[b]), "a": ids[a], "b": ids[b],
              "notebook": "norte", "resolution_kind": kind, "priority": priority, "proposal": f"Proposta sobre {a} e {b}.",
              "winner": winner, "rule_applied": rule, "status": "open"}
    assert validate(record, "resolution") == [], validate(record, "resolution")
    return record


def _jsonl(path: Path, items: list[dict[str, Any]], extra_lines: tuple[str, ...] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(i, ensure_ascii=False) for i in items] + list(extra_lines)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_round(root: Path, broken_lines: bool = False, extra_files: dict[str, str] | None = None) -> Round:
    for relpath, text in {**FILES, **(extra_files or {})}.items():
        path = root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    for name, data in PROFILES.items():
        path = root / "perfis" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    (root / "workspace.json").write_text(json.dumps(WORKSPACE), encoding="utf-8")
    r = Round(root)
    ws, profiles = inventory.load(r.workspace)
    records, chains, summary = inventory.build(ws, profiles)
    inventory.write(r.inv, records, chains, summary)
    r.records = {rec["id"]: rec for rec in records}
    r.chains = chains

    r.claim("G", "area/regras/licoes.md", "datas sempre no formato ISO nas notas.", "rule", "in_force", "owner_quote",
            "global", platforms=("claude", "codex"), date="2026-11-30", subject="datas-iso")
    r.claim("G2", "caderno-norte/constituicao.md", "Datas nas notas: formato ISO.", "rule", "in_force", "owner_quote",
            "norte", date="2026-10-01", subject="datas-iso")
    r.claim("A1", "caderno-norte/CLAUDE.md", "Toda revisão de texto passa primeiro pelo agente reserva.", "rule",
            "in_force", "agent_note", "norte", subject="agente-reserva")
    r.claim("A2", "caderno-norte/AGENTS.md", "Toda revisão de texto passa primeiro pelo agente reserva.", "rule",
            "in_force", "agent_note", "norte", subject="agente-reserva")
    r.claim("D", "agenda/2026-11-05.md", "Decisão: a regra do agente reserva foi removida em 05/11/2026.", "decision",
            "in_force", "owner_quote", "norte", date="2026-11-05", decided_by="dono", subject="agente-reserva")
    r.claim("B1", "orq-norte/SKILL.md", "Regra antiga: o relatório semanal sai na sexta-feira.", "rule", "in_force",
            "agent_note", "norte", subject="relatorio-semanal")
    r.claim("B2", "caderno-norte/constituicao.md", "o relatório semanal sai na segunda-feira, a partir de 20/11/2026.",
            "rule", "in_force", "owner_quote", "norte", date="2026-11-20", subject="relatorio-semanal",
            scope={"projects": ["boletim"]})
    r.claim("C_rev", "memoria/nota-forum.md", "REVOGADA em 02/11/2026: responder no fórum público em nome do dono.",
            "rule", "revoked", "owner_quote", "norte", date="2026-11-02", subject="forum-publico")
    r.claim("C_seal", "memoria/nota-forum.md",
            "✅ Regra: responder no fórum público em nome do dono, sempre com assinatura.", "rule", "in_force",
            "agent_note", "norte", subject="forum-publico")
    r.claim("S1", "caderno-norte/foco.md", "Estado em 01/11/2026: lançamento previsto para dezembro.", "state",
            "in_force", "agent_note", "norte", date="2026-11-01", subject="lancamento")
    r.claim("S2", "agenda/2026-11-05.md", "Estado em 20/11/2026: lançamento adiado para janeiro.", "state", "in_force",
            "owner_quote", "norte", date="2026-11-20", subject="lancamento")
    r.claim("U", "arquivo/antiga.md", "Planilhas ficam na pasta velha.", "rule", "in_force", "agent_note", "norte")
    r.claim("Mq", "memoria/nota-estilo.md", "O dono prefere respostas curtas.", "memory", "in_force", "owner_quote",
            "ambiguous")
    r.claim("Mn", "memoria/nota-estilo.md", "No caderno norte, o dono quer resumos em tópicos.", "memory", "in_force",
            "owner_approved", "norte", date="2026-12-01")
    r.claim("L", "caderno-norte/constituicao.md", "Notas em português simples.", "rule", "in_force", "owner_quote", "norte")

    for suffix, card_type, n in (
        ("caderno-norte/CLAUDE.md", "instructions", 1), ("caderno-norte/AGENTS.md", "instructions", 1),
        ("caderno-norte/00-index.md", "index", 0), ("caderno-norte/constituicao.md", "law", 3),
        ("caderno-norte/foco.md", "state", 1), ("agenda/2026-11-05.md", "agenda", 2),
        ("documentos/estudo-cache.md", "research", 0), ("arquivo/antiga.md", "other", 1),
        ("orq-norte/SKILL.md", "skill", 1), ("area/CLAUDE.md", "instructions", 0), ("area/AGENTS.md", "instructions", 0),
        ("area/GEMINI.md", "instructions", 0), ("regras/licoes.md", "law", 1), ("casa/.codex/AGENTS.md", "instructions", 0),
        ("memoria/MEMORY.md", "index", 0), ("memoria/nota-forum.md", "memory", 2), ("memoria/nota-estilo.md", "memory", 2),
    ):
        r.card(suffix, card_type, n, f"Ficha de {suffix.rsplit('/', 1)[-1]}: cache e notas do caderno.",
               "2026-11-05" if card_type == "agenda" else None)

    extra = ('{"claim": "quebrado"', json.dumps({**r.claims[0], "claim": {**r.claims[0]["claim"], "source": "s-000000000000"}})) if broken_lines else ()
    _jsonl(r.ver / "verified-claims.jsonl", r.claims, extra)
    _jsonl(r.ver / "cards.jsonl", r.cards)
    _jsonl(r.pairs, [
        _pair("G", "G2", "copy", "a", r.ids),
        _pair("D", "A1", "supersedes", "a", r.ids),
        _pair("B2", "B1", "supersedes", "a", r.ids),
        _pair("C_rev", "C_seal", "conflicts", "a", r.ids),
        _pair("L", "U", "unrelated", None, r.ids),
    ])
    _jsonl(r.resolutions, [
        _resolution("r-a", "D", "A1", "superseded_cited", "important", "a", "revoked_or_superseded_by_owner", r.ids),
        _resolution("r-b", "B2", "B1", "superseded_cited", "important", "a", "newer_same_level", r.ids),
        _resolution("r-c", "C_rev", "C_seal", "conflict", "blocking", "a", "revoked_or_superseded_by_owner", r.ids),
    ])
    return r


def load_round(r: Round) -> dict[str, Any]:
    return load_mod.run(r.workspace, r.inv, r.ver, r.out, r.pairs, r.resolutions, TODAY, lang="pt")


def note_hashes(vault: Path) -> dict[str, str]:
    out = {}
    for path in sorted(vault.rglob("*")):
        rel = path.relative_to(vault)
        if path.is_file() and not any(p.startswith(".") for p in rel.parts) and path.name not in ("index.md", "log.md"):
            out[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> tuple[Round, dict[str, Any]]:
    r = build_round(tmp_path_factory.mktemp("graphload"))
    return r, load_round(r)


def norte(r: Round) -> Path:
    return r.root / "cofres" / "norte"


def q(r: Round, name: str, vault: str = "norte", **params: Any) -> list[dict[str, Any]]:
    return gq.run(r.root / "cofres" / vault, name, params, today=TODAY)


def node_of(r: Round, short: str, vault: str = "norte") -> str:
    """The node a claim landed in, found by the quote of its mention."""
    from lastro.graphload.vault import open_read

    with open_read(r.root / "cofres" / vault) as s:
        found = s.read(
            "MATCH (c)-[m:MENTIONED_IN]->(:Source) WHERE m.quote = $quote RETURN DISTINCT c.name AS name",
            {"quote": next(e["claim"]["quote"] for e in r.claims if e["claim_id"] == r.ids[short])},
        )
    assert len(found) == 1, (short, found)
    return found[0]["name"]


# --- the load itself ---------------------------------------------------------------------


def test_the_load_writes_both_vaults_and_queues_the_agent_memory_claim(loaded):
    r, report = loaded
    assert report["ok"], report
    assert set(report["vaults"]) == {"global", "norte"}
    assert report["inputs"]["skipped_total"] == 0
    queue = [json.loads(line) for line in (r.out / "routing-queue.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(item["claim_id"], item["reason"]) for item in queue] == [(r.ids["Mq"], "agent_memory")]
    nodes = report["vaults"]["norte"]["nodes"]
    # G and its local paraphrase are one node; A1 and A2 (same quote) are one node
    assert nodes["Rule"] == 8 and nodes["Decision"] == 1 and nodes["State"] == 2 and nodes["Memory"] == 1
    assert nodes["Resolution"] == 3 and nodes["Agent"] == 3 and nodes["Reference"] == 2 and nodes["Project"] == 1
    glob = report["vaults"]["global"]["nodes"]
    assert glob["Rule"] == 1 and glob["Reference"] == 4 and "Resolution" not in glob


def test_same_quote_is_one_node_with_a_mention_per_source_and_who_read_it(loaded):
    r, _ = loaded
    from lastro.graphload.vault import open_read

    a = node_of(r, "A1")
    assert a == node_of(r, "A2")
    assert a == "agente-reserva-" + min(r.ids["A1"], r.ids["A2"])[2:8]
    with open_read(norte(r)) as s:
        paths = s.read("MATCH (c:Rule {name: $n})-[m:MENTIONED_IN]->(s:Source) RETURN s.path AS p, m.copy_state AS st ORDER BY p", {"n": a})
        g = s.read("MATCH (c:Rule) WHERE c.subject = 'datas-iso' RETURN c.name AS n, c.extracted_by AS by, c.notebook AS nb")
    assert [p["p"] for p in paths] == ["norte/AGENTS.md", "norte/CLAUDE.md"]
    assert g == [{"n": g[0]["n"], "by": "claude:claude-haiku-5-5,codex:gpt-6-luna", "nb": "global"}]


def test_status_mapping_dates_and_the_state_that_wins_alone(loaded):
    r, _ = loaded
    from lastro.graphload.vault import open_read

    with open_read(norte(r)) as s:
        rows = {row["n"]: row for row in s.read(
            "MATCH (c) WHERE labels(c)[0] IN ['Rule','Decision','State','Memory'] "
            "RETURN c.name AS n, labels(c)[0] AS l, c.status AS st, c.review_reason AS why, c.stale AS stale, "
            "c.decided_on AS decided, c.as_of AS as_of, c.date_on AS date_on, c.decided_by AS by")}
        sup = s.read("MATCH (a:State)-[:SUPERSEDES]->(b:State) RETURN a.name AS a, b.name AS b")
    c_rev, s1, s2, d = (node_of(r, k) for k in ("C_rev", "S1", "S2", "D"))
    assert rows[c_rev]["st"] == "archived" and rows[c_rev]["why"] == "revoked" and rows[c_rev]["date_on"] == "2026-11-02"
    assert rows[s1]["st"] == "superseded" and rows[s1]["stale"] == "yes" and rows[s1]["as_of"] == "2026-11-01"
    assert rows[s2]["st"] == "active" and rows[s2]["stale"] == "no"
    assert sup == [{"a": s2, "b": s1}]
    assert rows[d]["l"] == "Decision" and rows[d]["decided"] == "2026-11-05" and rows[d]["by"] == "dono"
    assert rows[node_of(r, "A1")]["st"] == "superseded" and rows[node_of(r, "B1")]["st"] == "superseded"


def test_weight_matches_the_sum(loaded):
    r, _ = loaded
    from lastro.graphload.vault import open_read

    with open_read(norte(r)) as s:
        w = {row["n"]: (row["w"], row["why"]) for row in s.read(
            "MATCH (c) WHERE labels(c)[0] IN ['Rule','Decision','State','Memory'] RETURN c.name AS n, c.weight AS w, c.weight_why AS why")}
    assert w[node_of(r, "G")] == (9, "lei · sempre lida · 2 menções · confirmada em 30/11")
    assert w[node_of(r, "A1")] == (8, "lei · sempre lida · 2 menções")
    assert w[node_of(r, "B2")] == (8, "lei · sempre lida · confirmada em 20/11")
    assert w[node_of(r, "L")] == (7, "lei · sempre lida")
    assert w[node_of(r, "D")] == (5, "decisão · confirmada em 05/11")
    assert w[node_of(r, "C_seal")] == (3, "memória · lida por tarefa")
    assert w[node_of(r, "Mn")] == (4, "memória · lida por tarefa · confirmada em 01/12")
    assert w[node_of(r, "U")] == (1, "registro")
    glob = {row["name"]: row for row in q(r, "in-force", "global")}
    assert [(row["weight"], row["weight_why"]) for row in glob.values()] == [(8, "lei · sempre lida · confirmada em 30/11")]


# --- the 13 queries -----------------------------------------------------------------------


def test_in_force_lists_what_holds_by_category_then_weight(loaded):
    r, _ = loaded
    rows = q(r, "in-force")
    names = [(row["category"], row["name"]) for row in rows]
    expected = [("rule", node_of(r, k)) for k in ("G", "B2", "L", "C_seal", "U")]
    expected += [("decision", node_of(r, "D")), ("state", node_of(r, "S2")), ("memory", node_of(r, "Mn"))]
    assert names == expected
    assert [row["name"] for row in q(r, "in-force", category="rule", min_weight=7)] == [node_of(r, k) for k in ("G", "B2", "L")]


def test_stale_copies_show_the_file_and_line_of_each_copy_behind(loaded):
    r, _ = loaded
    rows = q(r, "stale-copies")
    got = [(row["claim"], row["path"], row["line_start"], row["read_mode"]) for row in rows]
    a, g, b1 = node_of(r, "A1"), node_of(r, "G"), node_of(r, "B1")
    assert got == [
        (a, "norte/AGENTS.md", 6, "always"), (a, "norte/CLAUDE.md", 7, "always"),
        (g, "norte/constituicao.md", 7, "always"),
        (b1, r.path_of("orq-norte/SKILL.md"), 8, "on_task"),
    ]
    assert rows[2]["copy_text"] == "Datas nas notas: formato ISO." and rows[2]["current_text"] == "datas sempre no formato ISO nas notas."


def test_superseded_still_cited_finds_cases_a_and_b_but_not_the_revocation_line(loaded):
    r, _ = loaded
    rows = q(r, "superseded-still-cited")
    a, b1, d, b2 = node_of(r, "A1"), node_of(r, "B1"), node_of(r, "D"), node_of(r, "B2")
    assert [(row["claim"], row["path"], row["read_mode"], row["superseded_by"]) for row in rows] == [
        (a, "norte/AGENTS.md", "always", [d]), (a, "norte/CLAUDE.md", "always", [d]),
        (b1, r.path_of("orq-norte/SKILL.md"), "on_task", [b2]),
    ]


def test_conflicts_by_precedence_shows_the_three_cases_with_winner_and_rule(loaded):
    r, _ = loaded
    rows = q(r, "conflicts-by-precedence")
    assert [(row["item"], row["priority"], row["kind"], row["winner"], row["loser"], row["rule_applied"]) for row in rows] == [
        ("r-c", "blocking", "conflict", node_of(r, "C_rev"), node_of(r, "C_seal"), "revoked_or_superseded_by_owner"),
        ("r-a", "important", "superseded_cited", node_of(r, "D"), node_of(r, "A1"), "revoked_or_superseded_by_owner"),
        ("r-b", "important", "superseded_cited", node_of(r, "B2"), node_of(r, "B1"), "newer_same_level"),
    ]
    assert rows[0]["winner_text"].startswith("REVOGADA em 02/11/2026") and "assinatura" in rows[0]["loser_text"]


def test_timeline_tells_the_story_of_the_removed_rule(loaded):
    r, _ = loaded
    rows = q(r, "timeline", claim=node_of(r, "A1"))
    events = [(row["event"], row["other"]) for row in rows]
    assert ("superseded_by", node_of(r, "D")) in events and ("queue", "r-a") in events
    assert sorted(o for e, o in events if e == "mentioned") == ["norte/AGENTS.md", "norte/CLAUDE.md"]
    assert next(row for row in rows if row["event"] == "superseded_by")["date"] == "2026-11-05"
    assert {e for e, _ in events} == {"stated", "mentioned", "superseded_by", "queue"}


def test_brief_gives_what_an_agent_reads_plus_the_blocking_items(loaded):
    r, _ = loaded
    rows = q(r, "brief", agent="claude-code")
    assert rows[0]["section"] == "blocking" and rows[0]["name"] == "r-c"
    holds = [row["name"] for row in rows if row["section"] == "holds"]
    assert holds == [node_of(r, k) for k in ("G", "B2", "L", "Mn", "C_seal")]
    codex = [row["name"] for row in q(r, "brief", agent="codex") if row["section"] == "holds"]
    assert codex == [node_of(r, k) for k in ("G", "B2", "L")]
    other = [row["name"] for row in q(r, "brief", agent="codex", project="outro") if row["section"] == "holds"]
    assert node_of(r, "B2") not in other and node_of(r, "G") in other
    forum = q(r, "brief", subject="forum-publico")
    assert [(row["section"], row["name"]) for row in forum] == [("blocking", "r-c"), ("holds", node_of(r, "C_seal"))]


def test_boot_chain_matches_the_made_up_chain(loaded):
    r, _ = loaded
    rows = q(r, "boot-chain")
    by_agent: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        by_agent.setdefault(row["agent"], []).append((row["mode"], row["path"]))
    expected = {}
    for agent, node in (("claude", "claude-code"), ("codex", "codex"), ("antigravity", "antigravity")):
        expected[node] = [(e["mode"], f"{e['root']}/{e['relpath']}") for e in r.chains["agents"][agent]["chain"]]
    assert by_agent == expected
    assert by_agent["antigravity"] == [("always", "global/GEMINI.md"), ("always", "global/regras/licoes.md")]
    assert ("on_task", r.path_of("orq-norte/SKILL.md")) in by_agent["claude-code"]
    assert not any("SKILL" in p for _, p in by_agent["codex"])
    assert [row["order"] for row in rows if row["agent"] == "codex"] == sorted(row["order"] for row in rows if row["agent"] == "codex")


def test_unreached_lists_the_files_and_claims_nobody_reads(loaded):
    r, _ = loaded
    rows = q(r, "unreached")
    expected_sources = sorted(f"{rec['root']}/{rec['relpath']}" for rec in r.records.values()
                              if rec["read_mode"] == "unreached" and rec["notebook"] == "norte")
    assert sorted(row["path"] for row in rows if row["kind"] == "source") == expected_sources
    assert "norte/arquivo/antiga.md" in expected_sources and "norte/documentos/estudo-cache.md" in expected_sources
    assert [(row["kind"], row["name"]) for row in rows if row["kind"] != "source"] == [("rule", node_of(r, "U"))]


def test_visibility_gap_shows_what_one_agent_reads_and_another_does_not(loaded):
    r, _ = loaded
    rows = {row["claim"]: (set(row["read_by"]), set(row["not_read_by"])) for row in q(r, "visibility-gap")}
    both = ({"claude-code", "codex"}, {"antigravity"})
    claude_only = ({"claude-code"}, {"codex", "antigravity"})
    assert rows == {node_of(r, "B2"): both, node_of(r, "L"): both, node_of(r, "C_seal"): claude_only, node_of(r, "Mn"): claude_only}
    assert q(r, "visibility-gap", "global") == []  # the global rule reaches all three agents
    always = {row["claim"] for row in q(r, "visibility-gap", mode="always")}
    assert node_of(r, "C_seal") not in always and node_of(r, "B2") in always


def test_heavy_vs_daily_sums_the_tokens_of_each_read_mode(loaded):
    r, _ = loaded
    rows = {row["read_mode"]: row for row in q(r, "heavy-vs-daily")}
    inputs = Inputs(sources=r.records, chains={a: c["chain"] for a, c in r.chains["agents"].items()})
    loaded_ids = plan_mod.loaded_sources("norte", [], inputs.sources, inputs.chains)
    loaded_ids |= {e["claim"]["source"] for e in r.claims if e["claim"]["notebook"] in ("norte", "global")}
    for mode in ("always", "on_task", "on_demand", "unreached"):
        mine = [r.records[s] for s in loaded_ids if r.records[s]["read_mode"] == mode]
        if mine:
            assert rows[mode]["files"] == len(mine) and rows[mode]["tokens"] == sum(m["tokens"] for m in mine)
            assert rows[mode]["weight_class"] == ("daily" if mode in ("always", "on_task") else "heavy")


def test_coverage_is_zero_and_counts_the_notebook_files(loaded):
    r, _ = loaded
    own = [rec for rec in r.records.values() if rec["notebook"] == "norte"]
    [row] = q(r, "coverage")
    assert (row["sources"], row["missing_cards"], row["missing_mentions"]) == (len(own), 0, 0)
    assert row["claims"] == 12
    [glob] = q(r, "coverage", "global")
    assert (glob["missing_cards"], glob["missing_mentions"]) == (0, 0)


def test_decision_queue_puts_blocking_first_with_the_command(loaded):
    r, _ = loaded
    rows = q(r, "decision-queue")
    assert [(row["item"], row["priority"]) for row in rows] == [("r-c", "blocking"), ("r-a", "important"), ("r-b", "important")]
    assert rows[0]["command"] == "lastro decide r-c --approve"
    assert set(rows[0]["about"]) == {node_of(r, "C_rev"), node_of(r, "C_seal")}


def test_research_for_finds_the_research_card(loaded):
    r, _ = loaded
    rows = q(r, "research-for", subject="estudo")
    assert [(row["path"], row["layer"]) for row in rows] == [("norte/documentos/estudo-cache.md", "T3")]
    assert len(q(r, "research-for")) == 2  # the research, and the index whose card has no claim


def test_every_query_has_a_file_and_a_header(loaded):
    assert gq.names() == sorted(gq.NAMES)
    for name in gq.NAMES:
        text = gq.load(name)
        assert text.startswith(f"// {name}:"), name
        assert "Parameters" in text


# --- what must hold of the writer --------------------------------------------------------------


def test_loading_twice_changes_nothing(loaded, tmp_path):
    r, first = loaded
    before = {name: note_hashes(r.root / "cofres" / name) for name in ("norte", "global")}
    second = load_round(r)
    assert second["ok"]
    for name in ("norte", "global"):
        assert second["vaults"][name]["nodes"] == first["vaults"][name]["nodes"]
        assert second["vaults"][name]["links"] == first["vaults"][name]["links"]
        assert note_hashes(r.root / "cofres" / name) == before[name]
    assert second["vaults"]["norte"]["notes"]["names_kept"] == 12


def test_a_link_the_ontology_refuses_raises_and_nothing_is_written(tmp_path):
    vault = init_vault(tmp_path / "v", "demo")
    writer = VaultWriter(vault)
    with writer.session() as s:
        s.merge_nodes("Agent", [("codex", {"title": "Codex"})])
    before = note_hashes(vault)
    with pytest.raises(LinkRefused):
        with writer.session() as s:
            s.merge_nodes("Rule", [("uma-regra", {"title": "Uma regra", "status": "active"})])
            s.link("MENTIONED_IN", "Rule", "Agent", [("uma-regra", "codex", {"line_start": 1})], key=("line_start",))
    assert note_hashes(vault) == before
    assert not (vault / "Rule").exists()


def test_the_writer_checks_properties_and_endpoints(tmp_path):
    vault = init_vault(tmp_path / "v", "demo")
    writer = VaultWriter(vault)
    from lastro.store import VaultError

    with pytest.raises(VaultError, match="no property"):
        with writer.session() as s:
            s.merge_nodes("Rule", [("r-1", {"invented": "x"})])
    with pytest.raises(VaultError, match="whole number"):
        with writer.session() as s:
            s.merge_nodes("Rule", [("r-1", {"weight": "7"})])
    with pytest.raises(VaultError, match="one of"):
        with writer.session() as s:
            s.merge_nodes("Rule", [("r-1", {"status": "maybe"})])
    with pytest.raises(VaultError, match="not in the vault"):
        with writer.session() as s:
            s.merge_nodes("Rule", [("r-1", {"status": "active"})])
            s.link("SUPERSEDES", "Rule", "Rule", [("r-1", "r-nowhere", {})])
    assert not (vault / "Rule").exists()
    assert node_properties()["Source"]["read_mode"][1] == ("always", "on_task", "on_demand", "unreached")
    assert relationship_properties()["LOADS"] == {"order": ("INTEGER", None), "mode": ("STRING", ("always", "on_task", "on_demand"))}


def test_a_vault_that_fails_is_left_untouched_and_the_others_load(loaded, monkeypatch):
    r, _ = loaded
    before = note_hashes(norte(r))
    real = plan_mod.plan_vault

    def broken(notebook, *args, **kwargs):
        planned = real(notebook, *args, **kwargs)
        if notebook == "norte":
            planned.links[("MENTIONED_IN", "Rule", "Agent", ())][("x", "y")] = {}  # bypasses Plan.link on purpose
        return planned

    monkeypatch.setattr(plan_mod, "plan_vault", broken)
    report = load_round(r)
    assert not report["ok"]
    assert report["vaults"]["norte"]["ok"] is False and "MENTIONED_IN from Rule to Agent" in report["vaults"]["norte"]["error"]
    assert report["vaults"]["global"]["ok"] is True
    assert note_hashes(norte(r)) == before


def test_bad_input_lines_are_skipped_counted_and_explained(tmp_path):
    r = build_round(tmp_path, broken_lines=True)
    report = load_round(r)
    assert report["ok"]
    counts = report["inputs"]["counts"]["verified-claims.jsonl"]
    assert counts["skipped"] == 2 and counts["skipped:not_json"] == 1 and counts["skipped:source_unknown"] == 1
    assert {s["reason"] for s in report["inputs"]["skipped"]} == {"not_json", "source_unknown"}


def test_a_decision_taken_in_the_vault_is_not_reset_by_a_new_load(tmp_path):
    r = build_round(tmp_path)
    assert load_round(r)["ok"]
    writer = VaultWriter(norte(r))
    with writer.session() as s:
        s.merge_nodes("Resolution", [("r-c", {"status": "approved", "decided_by": "dono", "decided_on": "2026-12-06"})])
    report = load_round(r)
    assert report["vaults"]["norte"]["notes"]["decisions_kept"] == 1
    [row] = [row for row in q(r, "decision-queue", include_decided=True) if row["item"] == "r-c"]
    assert (row["status"], row["decided_by"]) == ("approved", "dono")
    assert "r-c" not in [row["item"] for row in q(r, "decision-queue")]


# --- the export ------------------------------------------------------------------------------------


def test_the_export_validates_and_opens_small(loaded, tmp_path):
    r, _ = loaded
    summary = export_mod.export(norte(r), tmp_path / "grafo", generated_at="2026-12-07T00:00:00Z")
    skeleton = json.loads((tmp_path / "grafo" / "skeleton.json").read_text(encoding="utf-8"))
    assert validate_graph(skeleton) == []
    groups = [n for n in skeleton["nodes"] if n["type"] == "Group"]
    assert [(g["label"], g["category"]) for g in groups] == [("2 research notes", "reference")]
    assert not any(n["type"] == "Reference" for n in skeleton["nodes"])
    details = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "grafo" / "details").glob("*.json")}
    for node in skeleton["nodes"]:
        assert node["id"] in details[node["group"]]["nodes"], node["id"]
    a = f"Rule/{node_of(r, 'A1')}"
    node = next(n for n in skeleton["nodes"] if n["id"] == a)
    assert {"always_read", "stale", "out_of_force", "pending"} <= set(node["flags"])
    detail = details[node["group"]]["nodes"][a]
    assert detail["weight_why"] == "lei · sempre lida · 2 menções" and detail["source"] and detail["line"] >= 1
    events = [e["event"] for e in detail["timeline"]]
    assert f"replaced by {node_of(r, 'D')}" in events and any(e.startswith("in the queue:") for e in events)
    assert sum(e.startswith("cited in") for e in events) == 2
    assert [item["id"] for item in details["queue"]["queue"]] == ["Resolution/r-c", "Resolution/r-a", "Resolution/r-b"]
    assert all(item["command"].startswith("lastro decide ") for item in details["queue"]["queue"])
    assert len(details["references"]["members"]["nodes"]) == 2
    # the closed group counts as its notes on the page (its bar said one number and its side another)
    assert groups[0]["weight"] == 2
    # the graph page accepts every detail file as it is
    from lastro.graphview.export import check_detail, check_skeleton
    check_skeleton(skeleton)
    for group, detail_file in details.items():
        check_detail(group, detail_file, skeleton)
    conflict = [e for e in skeleton["edges"] if e["type"] == "CONFLICTS_WITH"]
    assert [e["state"] for e in conflict] == ["conflict"]
    again = export_mod.export(norte(r), tmp_path / "grafo2", generated_at="2026-12-07T00:00:00Z")
    assert again == {**summary, "out": (tmp_path / "grafo2").as_posix()}
    assert (tmp_path / "grafo" / "skeleton.json").read_bytes() == (tmp_path / "grafo2" / "skeleton.json").read_bytes()
    export_mod.export(norte(r), tmp_path / "grafo-pt", generated_at="2026-12-07T00:00:00Z", lang="pt")
    pt = json.loads((tmp_path / "grafo-pt" / "skeleton.json").read_text(encoding="utf-8"))
    assert [n["label"] for n in pt["nodes"] if n["type"] == "Group"] == ["2 pesquisas"]


# --- the command line --------------------------------------------------------------------------------


def test_the_command_line_loads_queries_and_exports(tmp_path, capsys):
    r = build_round(tmp_path)
    code = main(["load-graph", "--workspace", str(r.workspace), "--inventory", str(r.inv), "--verified", str(r.ver),
                 "--pairs", str(r.pairs), "--resolutions", str(r.resolutions), "--out", str(r.out), "--today", TODAY])
    assert code == 0
    assert "routing queue: 1 claim" in capsys.readouterr().out
    assert main(["query", "--vault", str(norte(r)), "coverage", "--json"]) == 0
    [row] = json.loads(capsys.readouterr().out)
    assert row["missing_cards"] == 0 and row["missing_mentions"] == 0
    assert main(["query", "--vault", str(norte(r)), "timeline", "--param", f"claim={node_of(r, 'B1')}"]) == 0
    assert "superseded_by" in capsys.readouterr().out
    assert main(["query", "--vault", str(norte(r))]) == 0
    assert capsys.readouterr().out.split() == sorted(gq.NAMES)
    assert main(["query", "--vault", str(norte(r)), "coverage", "--param", "nada=1"]) == 1
    assert main(["export-graph", "--vault", str(norte(r)), "--out", str(tmp_path / "g")]) == 0
    assert (tmp_path / "g" / "skeleton.json").is_file()


def test_the_output_folder_cannot_be_inside_a_notebook(tmp_path, capsys):
    r = build_round(tmp_path)
    code = main(["load-graph", "--workspace", str(r.workspace), "--inventory", str(r.inv), "--verified", str(r.ver),
                 "--out", str(tmp_path / "area" / "caderno-norte" / "saida")])
    assert code == 1
    assert "inside norte" in capsys.readouterr().err


def test_the_made_up_notebook_for_the_measurement_loads_whole(tmp_path):
    from lastro.graphload import synthetic

    paths = synthetic.write_round(tmp_path, claims=120, sources=80)
    assert synthetic.write_round(tmp_path / "again", claims=120, sources=80)["inventory"].joinpath("inventory.jsonl").read_bytes() \
        == paths["inventory"].joinpath("inventory.jsonl").read_bytes()
    report = load_mod.run(paths["workspace"], paths["inventory"], paths["verified"], paths["out"], paths["pairs"],
                          paths["resolutions"], TODAY)
    assert report["ok"] and report["inputs"]["skipped_total"] == 0
    vault = report["vaults"][synthetic.NOTEBOOK]
    assert vault["nodes"]["Source"] == 80 and vault["links"]["MENTIONED_IN"] == 120
    [row] = gq.run(paths["vault"], "coverage", today=TODAY)
    assert (row["sources"], row["missing_cards"], row["missing_mentions"]) == (80, 0, 0)


# --- the unified claims of `lastro pairs` (load-graph --claims, --truncated) -------------------------

LONGA = "# Longa\n\nToda entrega de relatório passa pela revisão do dono\nantes de sair, sem exceção.\n"


def _reading(r: Round, short: str, suffix: str, quote: str, lines: tuple[int, int], platform: str) -> None:
    sid = r.sid(suffix)
    claim = {"kind": "claim", "pack": f"T1-{platform}-01", "source": sid, "line_start": lines[0], "line_end": lines[1],
             "quote": quote, "statement": quote, "category": "rule", "authority": "agent_note", "status": "in_force",
             "notebook": "norte", "confidence": "high"}
    assert validate(claim, "claim") == []
    r.ids[short] = claim_id(sid, quote)
    r.claims.append({"claim": claim, "claim_id": r.ids[short], "line_fix": None, "platform": platform, "pack": claim["pack"]})


def build_unified_round(root: Path) -> Round:
    """The round above, plus one sentence read by three platforms in three cuts and one memory-index line,
    unified by the real `lastro pairs` code, with a pair and an item on absorbed ids and a seal item."""
    from lastro.pairs.claims import unify, write_jsonl

    r = build_round(root, extra_files={"area/caderno-norte/longa.md": LONGA})
    _reading(r, "U1", "caderno-norte/longa.md", "Toda entrega de relatório passa pela revisão do dono antes de sair, sem exceção.", (3, 4), "claude")
    _reading(r, "U2", "caderno-norte/longa.md", "Toda entrega de relatório passa pela revisão do dono", (3, 3), "codex")
    _reading(r, "U3", "caderno-norte/longa.md", "antes de sair, sem exceção.", (4, 4), "antigravity")
    _reading(r, "IDX", "memoria/MEMORY.md", "regra do fórum", (3, 3), "claude")
    r.card("caderno-norte/longa.md", "law", 1, "Ficha de longa.md: uma regra de entrega.")
    _jsonl(r.ver / "verified-claims.jsonl", r.claims)
    _jsonl(r.ver / "cards.jsonl", r.cards)
    unified, held, stats = unify(r.claims, list(r.records.values()), ["norte", "global"])
    assert stats["joined_ids"] == 2  # U2 and U3 joined U1
    r.unified = r.root / "rodada" / "fila" / "claims.jsonl"
    r.unified.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(r.unified, unified)
    with open(r.unified, "a", encoding="utf-8") as handle:
        handle.write('{"claim_id": "c-quebrado"\n')
    pairs = [json.loads(line) for line in r.pairs.read_text(encoding="utf-8").splitlines()]
    pairs += [_pair("U3", "B2", "conflicts", None, r.ids)]  # no copy pair for IDX: truncated.jsonl alone joins it
    _jsonl(r.pairs, pairs)
    seal_source = r.sid("memoria/nota-forum.md")
    seal = {"kind": "resolution", "id": "r-selo", "pair": f"seal:{seal_source}:4", "a": r.ids["C_rev"], "b": r.ids["C_rev"],
            "notebook": "norte", "resolution_kind": "superseded_cited", "priority": "important",
            "proposal": "Marque o texto como revogado.", "winner": None, "rule_applied": "revoked_or_superseded_by_owner",
            "status": "open"}
    absorbed = _resolution("r-u", "U2", "B2", "conflict", "important", None, "owner_decides", r.ids)
    assert validate(seal, "resolution") == [] and validate(absorbed, "resolution") == []
    resolutions = [json.loads(line) for line in r.resolutions.read_text(encoding="utf-8").splitlines()]
    _jsonl(r.resolutions, resolutions + [absorbed, seal])
    r.truncated = r.root / "rodada" / "fila" / "truncated.jsonl"
    _jsonl(r.truncated, [{"kind": "truncated_mention", "pair": pair_id(r.ids["IDX"], r.ids["C_seal"]),
                          "index_claim": r.ids["IDX"], "note_claim": r.ids["C_seal"], "index_path": "mem-claude/MEMORY.md",
                          "index_lines": [3, 3], "note_path": "mem-claude/nota-forum.md", "note_lines": [6, 6]}])
    return r


def load_unified(r: Round) -> dict[str, Any]:
    return load_mod.run(r.workspace, r.inv, r.ver, r.out, r.pairs, r.resolutions, TODAY, claims=r.unified, truncated=r.truncated)


@pytest.fixture(scope="module")
def unified(tmp_path_factory: pytest.TempPathFactory) -> tuple[Round, dict[str, Any]]:
    r = build_unified_round(tmp_path_factory.mktemp("unified"))
    return r, load_unified(r)


def _read(r: Round, query: str, **params: Any) -> list[dict[str, Any]]:
    from lastro.graphload.vault import open_read

    with open_read(norte(r)) as s:
        return s.read(query, params)


def test_a_unified_claim_is_one_node_with_a_mention_for_every_reading_it_absorbed(unified):
    r, report = unified
    assert report["ok"] and report["claims_from"] == "unified" and report["absorbed_ids"] == 2
    assert report["inputs"]["counts"]["claims.jsonl"]["skipped:not_json"] == 1
    node = node_of(r, "U1")
    assert node == node_of(r, "U3")  # U2 starts on U1's line: one spot, kept with the longer quote (r-u checks U2)
    rows = _read(r, "MATCH (c:Rule {name: $n})-[m:MENTIONED_IN]->(s:Source) RETURN s.path AS p, m.line_start AS a, "
                    "m.line_end AS b, m.copy_state AS st, c.extracted_by AS by ORDER BY a", n=node)
    assert [(x["p"], x["a"], x["b"], x["st"]) for x in rows] == [("norte/longa.md", 3, 4, "current"), ("norte/longa.md", 4, 4, "current")]
    assert rows[0]["by"] == "antigravity:gemini-4-hydrogen-low,claude:claude-haiku-5-5,codex:gpt-6-luna"
    assert report["vaults"]["norte"]["nodes"]["Rule"] == 9  # the eight of the raw round, plus the new sentence
    [row] = q(r, "coverage")
    assert (row["missing_cards"], row["missing_mentions"], row["claims"]) == (0, 0, 13)


def test_absorbed_ids_resolve_to_the_node_in_pairs_and_in_the_queue(unified):
    r, _ = unified
    node, b2 = node_of(r, "U1"), node_of(r, "B2")
    conflicts = _read(r, "MATCH (a)-[:CONFLICTS_WITH]->(b) RETURN a.name AS a, b.name AS b")
    assert {"a": node, "b": b2} in conflicts or {"a": b2, "b": node} in conflicts
    about = _read(r, "MATCH (q:Resolution {name: 'r-u'})-[:ABOUT]->(x) RETURN x.name AS n ORDER BY n")
    assert sorted(x["n"] for x in about) == sorted([node, b2])
    assert [row["item"] for row in q(r, "decision-queue") if row["item"] == "r-u"] == ["r-u"]


def test_a_memory_index_line_is_a_truncated_mention_of_its_note(unified):
    r, _ = unified
    seal = node_of(r, "C_seal")
    assert node_of(r, "IDX") == seal  # no node of its own: it joins the note it sums up
    rows = _read(r, "MATCH (c:Rule {name: $n})-[m:MENTIONED_IN]->(s:Source) RETURN s.path AS p, m.copy_state AS st, "
                    "s.read_mode AS mode ORDER BY p", n=seal)
    assert [(x["p"], x["st"], x["mode"]) for x in rows] == [
        ("mem-claude/MEMORY.md", "truncated", "always"), ("mem-claude/nota-forum.md", "current", "on_task"),
    ]
    props = _read(r, "MATCH (c:Rule {name: $n}) RETURN c.quote AS q", n=seal)
    assert props[0]["q"].startswith("✅ Regra")  # the note's text, not the summary line


def test_a_seal_item_has_one_about(unified):
    r, _ = unified
    about = _read(r, "MATCH (q:Resolution {name: 'r-selo'})-[:ABOUT]->(x) RETURN x.name AS n, q.title AS t")
    assert [x["n"] for x in about] == [node_of(r, "C_rev")] and about[0]["t"] == node_of(r, "C_rev")
    [row] = [row for row in q(r, "decision-queue") if row["item"] == "r-selo"]
    assert row["about"] == [node_of(r, "C_rev")] and row["winner"] is None


def test_loading_the_unified_claims_twice_changes_nothing(unified):
    r, first = unified
    before = note_hashes(norte(r))
    second = load_unified(r)
    assert second["ok"]
    assert second["vaults"]["norte"]["nodes"] == first["vaults"]["norte"]["nodes"]
    assert second["vaults"]["norte"]["links"] == first["vaults"]["norte"]["links"]
    assert second["vaults"]["norte"]["notes"]["names_kept"] == 13
    assert note_hashes(norte(r)) == before


def test_the_command_line_takes_claims_and_truncated(tmp_path, capsys):
    r = build_unified_round(tmp_path)
    code = main(["load-graph", "--workspace", str(r.workspace), "--inventory", str(r.inv), "--verified", str(r.ver),
                 "--claims", str(r.unified), "--truncated", str(r.truncated), "--pairs", str(r.pairs),
                 "--resolutions", str(r.resolutions), "--out", str(r.out), "--today", TODAY, "--json"])
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["claims_from"] == "unified" and report["vaults"]["norte"]["notes"]["truncated_mentions"] == 1


# --- pure parts --------------------------------------------------------------------------------------


def test_weight_reasons_come_in_the_language_asked_for():
    english = weights.compute("rule", ["law"], ["always"], 4, "owner_quote", "2026-12-05", TODAY)
    assert (english.value, english.why) == (10, "law · always read · 4 mentions · confirmed on 2026-12-05")
    assert weights.compute("decision", ["agenda"], ["on_task"], 1, None, None, TODAY).why == "decision · read on task"
    assert weights.compute("rule", ["agenda"], [], 1, None, None, TODAY, lang="pt").why == "registro"
    with pytest.raises(ValueError):
        weights.compute("rule", ["law"], [], 1, None, None, TODAY, lang="fr")


@pytest.mark.parametrize("category, kinds, modes, mentions, authority, when, value, why", [
    ("rule", ["law"], ["always"], 4, "owner_quote", "2026-12-05", 10, "lei · sempre lida · 4 menções · confirmada em 05/12"),
    ("rule", ["instructions", "memory"], ["on_task"], 1, "agent_note", None, 6, "lei · lida por tarefa"),
    ("rule", ["memory"], ["on_demand"], 3, "owner_approved", "2026-09-07", 3, "memória · 3 menções"),  # 91 days
    ("rule", ["memory"], ["on_demand"], 3, "owner_approved", "2026-09-08", 4, "memória · 3 menções · confirmada em 08/09"),
    ("rule", ["agenda"], ["unreached"], 1, "owner_quote", "2026-09-09", 2, "registro · confirmada em 09/09"),
    ("rule", ["state"], ["always"], 2, "agent_note", "2026-12-06", 6, "estado · sempre lida · 2 menções"),
    ("decision", ["agenda"], ["on_demand"], 9, "owner_quote", "2026-12-08", 6, "decisão · 9 menções"),
    ("state", ["state"], ["always"], 1, "owner_quote", "bad date", 5, "estado · sempre lida"),
    ("memory", ["memory"], [], 0, None, None, 2, "memória"),
    ("reference", [], [], 1, None, None, 0, "referência"),
])
def test_weight_terms(category, kinds, modes, mentions, authority, when, value, why):
    result = weights.compute(category, kinds, modes, mentions, authority, when, TODAY, lang="pt")
    assert (result.value, result.why) == (value, why)
    assert result.value == sum(points for _, points in result.parts)


def test_citations_follow_the_log_scale():
    assert [weights.citations(n)[0] for n in (0, 1, 2, 3, 4, 7, 8, 100)] == [0, 0, 1, 1, 2, 2, 2, 2]


def _entry(sid: str, quote: str, status: str, authority: str, date: str | None, platform: str = "claude",
           line: int = 1) -> dict[str, Any]:
    claim = {"kind": "claim", "pack": "p", "source": sid, "line_start": line, "line_end": line, "quote": quote,
             "statement": quote, "category": "rule", "authority": authority, "status": status, "notebook": "demo",
             "confidence": "high", "date": date}
    return {"claim": claim, "claim_id": claim_id(sid, quote), "line_fix": None, "platform": platform, "pack": "p"}


def _source(sid: str, read_mode: str, kind: str = "law") -> dict[str, Any]:
    return {"kind": "source", "id": sid, "root": "demo", "notebook": "demo", "relpath": f"{sid}.md", "path": f"/x/{sid}.md",
            "sha256": "0" * 64, "bytes": 1, "tokens": 10, "words": 2, "layer": "T1", "file_kind": kind,
            "read_mode": read_mode, "weight_class": "daily", "agent_origin": None, "mtime": "2026-12-01T00:00:00Z",
            "duplicate_of": None, "links": [], "excluded": None}


def test_a_dated_revocation_wins_over_a_copy_still_in_force_and_that_copy_turns_stale():
    sources = {"s-000000000001": _source("s-000000000001", "on_demand", "agenda"),
               "s-000000000002": _source("s-000000000002", "always")}
    revoked = _entry("s-000000000001", "Publicar sem revisão.", "revoked", "owner_quote", "2026-11-02")
    alive = _entry("s-000000000002", "Publicar sem revisão.", "in_force", "agent_note", None)
    data = Inputs(sources=sources, claims=[revoked, alive])
    planned = plan_mod.plan_vault("demo", [plan_mod.Routed(e, "demo") for e in data.claims], data, TODAY, {})
    [(name, props)] = planned.nodes["Rule"].items()
    assert (props["status"], props["review_reason"], props["date_on"]) == ("archived", "revoked", "2026-11-02")
    states = {key[1]: value["copy_state"] for key, value in planned.links[("MENTIONED_IN", "Rule", "Source", ("line_start",))].items()}
    assert states == {"s-000000000001": "current", "s-000000000002": "stale"}


def test_a_file_mention_reaches_its_identical_copies():
    sources = {"s-00000000000a": _source("s-00000000000a", "always"), "s-00000000000b": _source("s-00000000000b", "on_task")}
    sources["s-00000000000b"]["duplicate_of"] = "s-00000000000a"
    entry = _entry("s-00000000000a", "Uma regra copiada em dois lugares iguais.", "in_force", "owner_quote", None)
    data = Inputs(sources=sources, claims=[entry])
    planned = plan_mod.plan_vault("demo", [plan_mod.Routed(entry, "demo")], data, TODAY, {}, lang="pt")
    rows = planned.links[("MENTIONED_IN", "Rule", "Source", ("line_start",))]
    assert sorted(key[1] for key in rows) == ["s-00000000000a", "s-00000000000b"]
    [props] = planned.nodes["Rule"].values()
    assert props["weight_why"] == "lei · sempre lida · 2 menções"


def test_names_are_short_slugs_with_the_claim_id():
    name = plan_mod.node_name("Ação: tudo em PORTUGUÊS, sempre e com muito cuidado mesmo", "c-abcdef123456", "rule")
    assert name == "acao-tudo-em-portugues-sempre-e-abcdef"
    assert plan_mod.node_name("!!", "c-abcdef123456", "rule") == "rule-abcdef"
    long = plan_mod.node_name("x" * 300, "c-abcdef123456", "rule")
    assert len(long) <= 80 and long.endswith("-abcdef")
