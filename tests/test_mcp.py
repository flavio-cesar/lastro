"""The MCP server, exercised over real HTTP the way an agent's client does."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

pytest.importorskip("mcp")

from lastro.model import RuleDraft  # noqa: E402
from lastro.store import Store  # noqa: E402


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Client:
    """Just enough JSON-RPC over streamable HTTP to call tools."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.next_id = 0

    def post(self, method: str, params: dict | None = None, notification: bool = False):
        body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notification:
            self.next_id += 1
            body["id"] = self.next_id
        request = urllib.request.Request(
            self.url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else None

    def call(self, name: str, /, **arguments):
        return self.post("tools/call", {"name": name, "arguments": arguments})["result"]


@pytest.fixture
def server(workspace):
    vault = workspace / "vault"
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "lastro", "--vault", str(vault), "serve", "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    client = Client(f"http://127.0.0.1:{port}/mcp")
    try:
        deadline = time.monotonic() + 60
        while True:
            if process.poll() is not None:
                raise AssertionError("server exited early: " + process.stderr.read()[-2000:])
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                if time.monotonic() > deadline:
                    raise AssertionError("server did not start listening") from None
                time.sleep(0.2)
        hello = client.post(
            "initialize",
            {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "lastro-tests", "version": "0"}},
        )
        assert hello["result"]["serverInfo"]["name"] == "lastro"
        client.post("notifications/initialized", notification=True)
        yield client, Store(vault)
    finally:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()


def payload(result: dict) -> dict:
    assert not result.get("isError"), result
    if "structuredContent" in result:
        return result["structuredContent"]
    return json.loads(result["content"][0]["text"])


def test_the_server_offers_reading_and_drafting_and_nothing_that_promotes(server):
    client, _ = server
    tools = {tool["name"] for tool in client.post("tools/list")["result"]["tools"]}
    assert tools == {"rules_for", "why", "conflicts", "to_review", "cypher_readonly", "draft_rule"}
    assert not {name for name in tools if "promot" in name or "archiv" in name or "activ" in name}


def test_rules_for_returns_the_expected_rule(server):
    client, _ = server
    found = payload(client.call("rules_for", project="workstation", tool="Git", task_kind="push"))
    assert [rule["name"] for rule in found["in_force"]] == ["no-force-push-on-shared-branches"]
    rule = found["in_force"][0]
    assert rule["tag"] == "[lastro:no-force-push-on-shared-branches]"
    assert rule["why"].startswith("A force-push silently discards")
    assert found["under_review"] == []


def test_an_agent_can_draft_but_the_draft_is_not_in_force(server):
    client, store = server
    saved = payload(
        client.call(
            "draft_rule",
            title="Run the tests before pushing",
            rule="Run the test suite before every push.",
            why="A red main branch blocked the team.",
            tool="git",
            task_kind="push",
            incident_title="A red main branch blocked the team",
            incident_what_happened="An agent pushed without running the tests.",
        )
    )
    assert saved["name"] == "run-the-tests-before-pushing" and saved["status"] == "draft"
    assert "not in force" in saved["message"]

    rule = store.get_rule("run-the-tests-before-pushing")
    assert rule["status"] == "draft" and rule["origin"] == "agent"
    found = payload(client.call("rules_for", tool="git", task_kind="push"))
    assert [r["name"] for r in found["in_force"]] == ["no-force-push-on-shared-branches"]


def test_bad_drafts_come_back_as_tool_errors(server):
    client, store = server
    echoed = client.call("draft_rule", title="Echo", rule="- [lastro:install-with-pnpm] Install with pnpm.", why="x")
    assert echoed.get("isError") and "already delivered" in echoed["content"][0]["text"]
    duplicate = client.call("draft_rule", title="Install with pnpm", rule="Use yarn instead.", why="x")
    assert duplicate.get("isError") and "already exists" in duplicate["content"][0]["text"]
    assert "pnpm" in store.get_rule("install-with-pnpm")["rule"]


def test_why_takes_the_tag_an_agent_was_given(server):
    client, _ = server
    reason = payload(client.call("why", rule="[lastro:install-with-pnpm]"))
    assert reason["rule"] == "install-with-pnpm"
    assert [incident["name"] for incident in reason["incidents"]] == ["two-lockfiles-broke-the-build"]
    missing = client.call("why", rule="no-such-rule")
    assert missing.get("isError") and "no rule named" in missing["content"][0]["text"]


def test_conflicts_separates_what_is_open_from_what_scope_settles(server):
    client, store = server
    assert payload(client.call("conflicts")) == {"open": []}
    store.record_rule(
        RuleDraft(
            name="always-rebase-before-pushing",
            title="Always rebase before pushing",
            rule="Rebase on main before every push.",
            origin="human",
            tools=("git",),
            task_kinds=("push",),
            conflicts_with=("no-force-push-on-shared-branches",),
        ),
        status="active",
        confirmed_on="2026-11-01",
    )
    store.record_rule(
        RuleDraft(
            name="install-with-yarn-in-the-docs-site",
            title="Install with yarn in the docs site",
            rule="Use yarn in the docs site.",
            origin="human",
            projects=("docs-site",),
            task_kinds=("install",),
            conflicts_with=("install-with-pnpm",),
        ),
        status="active",
        confirmed_on="2026-11-01",
    )
    found = payload(client.call("conflicts", include_settled=True))
    assert [(row["rule"], row["other"]) for row in found["open"]] == [
        ("always-rebase-before-pushing", "no-force-push-on-shared-branches")
    ]
    assert [(row["rule"], row["kept_apart_by"]) for row in found["settled"]] == [("install-with-pnpm", "project")]


def test_to_review_lists_what_waits_for_a_person(server):
    client, store = server
    client.call("draft_rule", title="Tag every release", rule="Tag every release.", why="Nobody could find the build.")
    store.send_to_review("install-with-pnpm", "The team is trying bun.")
    queue = payload(client.call("to_review"))
    assert [(row["rule"], row["origin"]) for row in queue["drafts"]] == [("tag-every-release", "agent")]
    assert queue["under_review"][0]["review_reason"] == "The team is trying bun."


def test_cypher_readonly_reads_and_never_writes(server):
    client, store = server
    query = "MATCH (r:Rule)-[:BORN_FROM]->(i:Incident) RETURN r.name AS rule, i.name AS incident ORDER BY rule"
    found = payload(client.call("cypher_readonly", query=query))
    assert found["more"] is False and len(found["rows"]) == 3
    assert found["rows"][0] == {"rule": "install-with-pnpm", "incident": "two-lockfiles-broke-the-build"}

    for query in (
        "MATCH (r:Rule {name: 'install-with-pnpm'}) SET r.status = 'archived' RETURN r.name",
        "CREATE (r:Rule {name: 'planted'}) RETURN r.name",
        "MATCH (r:Rule) RETURN r.name; MATCH (i:Incident) RETURN i.name",
    ):
        refused = client.call("cypher_readonly", query=query)
        assert refused.get("isError"), query
    merged = client.call("cypher_readonly", query="MERGE (r:Rule {name: 'x'}) RETURN r")
    assert "only reads" in merged["content"][0]["text"]
    # A word that writes may appear inside a string: there it is data, not a statement.
    quoted = payload(client.call("cypher_readonly", query="MATCH (r:Rule) WHERE r.title CONTAINS 'create' RETURN count(r) AS n"))
    assert quoted["rows"] == [{"n": 0}]
    assert store.get_rule("install-with-pnpm")["status"] == "active" and store.stats()["nodes"]["Rule"] == 5
