# Lastro

Rule memory for coding agents, kept in a [Relate](https://github.com/relatedb/relate) Markdown vault you can open in Obsidian. Relate is an embedded graph database that can keep its data as a folder of Markdown notes. Built for the Relate by Neo4j hackathon.

Coding agents repeat mistakes you already corrected. The usual answer is a memory file, and a memory file gets trimmed, goes stale and ends up contradicting itself. Nothing tells the agent which line still holds.

Lastro ties every rule to what backs it: the incident that created it, where it applies, and the file, program, version or date it depends on. When that anchor changes, the rule drops to "under review" (status `under_review`) and stops counting as a rule in force until a person looks at it. Nothing is deleted. A rule is replaced by a newer one, and the old one stays in the graph.

*Lastro* is Portuguese for ballast, the weight that keeps a ship steady, and for the backing behind a claim.

What that looks like: the example machine goes from 16 GB of memory to 32, and `lastro check` prints

```
broken   the-workstation-has-16-gb  (file: sandbox/workstation/machine.json): sandbox/workstation/machine.json no longer contains "memory_gb": 16
         sent to review: check-free-memory-before-a-render
         sent to review: two-agent-tabs-per-browser
```

Two rules written for the old machine stop counting as in force, with the reason in each note, and wait for a person. `python -m lastro demo --shipped` does exactly this on a temporary copy.

## Use case

One person, one workstation, three coding agents (Claude Code, Codex and Antigravity). Every correction, such as "never mirror-sync that folder" or "check free memory before a render", ends up as a line in a memory file. A year later the file has hundreds of lines. Some were written for a machine that has since been upgraded. Some were replaced by a newer line that sits right next to the old one. Two of them say opposite things.

Lastro keeps those corrections as a small graph of notes:

- A **Rule** holds the rule, the reason and what to do instead.
- It points at the **Incident** that created it, so a year later you can still judge whether it applies.
- It says where it holds: a **Project**, a **Tool**, a **TaskKind**, or everywhere.
- It names its **Anchors**, the facts on disk it was written for: for example, a file that says the machine has 16 GB of memory. `lastro check` looks at each one. A rule whose anchor broke goes to review, with the reason written in the note.
- A rule that replaces another points at it with `SUPERSEDES`, and both stay. Two rules that pull in opposite directions are linked with `CONFLICTS_WITH`.

Agents can only write drafts. A person promotes a rule, by changing one property in Obsidian or by typing the name of the rule at the command line.

Scope, replacement and a stated reason for agent lessons existed before this project: see [Lineage](#lineage). Lastro adds the anchor, the incident as a note of its own, and a store a person edits by hand. Whether an agent then follows a rule it was given is a separate question, measured in [Evaluation](#evaluation).

## How it uses Relate

- **Mode:** directory, with the Markdown snapshot format (`RELATE_SNAPSHOT_FORMAT=markdown`).
- **Why this mode:** the store has to be a folder a person reads and edits. In this mode every node is a note, every relationship is a wikilink in the frontmatter of a note, and the long texts are the body of the note. The same folder is a Relate store, an Obsidian vault and something git can track. There is no database server and no export step. The folder is the database.
- **What the graph models:** seven labels and six relationships. Every relationship leaves the Rule.

```
Incident ◀── BORN_FROM ──── Rule ──── APPLIES_TO ────▶ Project, Tool, TaskKind
                             │
                             ├── ANCHORED_ON ───▶ Anchor   (a file, a program, a version, a date)
                             ├── IN_FAMILY ─────▶ Family   (the kind of mistake)
                             ├── SUPERSEDES ────▶ Rule     (the rule it replaced)
                             └── CONFLICTS_WITH ─ Rule     (a rule that says the opposite)
```

An excerpt of the vault that ships, with each node named as its note under `vault/`: two rules written for a machine with 16 GB of memory. When `sandbox/workstation/machine.json` stops saying 16, `lastro check` sends both to review, with the reason written in each note.

```mermaid
graph LR
  R1(["Rule/check-free-memory-before-a-render"])
  R2(["Rule/two-agent-tabs-per-browser"])
  A{{"Anchor/the-workstation-has-16-gb"}}
  I1["Incident/more-render-browsers-made-the-render-slower"]
  I2["Incident/the-machine-froze-while-it-paged-to-disk"]
  F["Family/machine-memory"]
  K1["TaskKind/render"]
  K2["TaskKind/upload"]
  T["Tool/browser"]
  R1 -- ANCHORED_ON --> A
  R2 -- ANCHORED_ON --> A
  R1 -- BORN_FROM --> I1
  R2 -- BORN_FROM --> I2
  R1 -- IN_FAMILY --> F
  R2 -- IN_FAMILY --> F
  R1 -- APPLIES_TO --> K1
  R1 -- APPLIES_TO --> K2
  R2 -- APPLIES_TO --> T
```

What Lastro uses from Relate:

| Feature | Where |
|---|---|
| `ontology.yaml`: keys, property types and the two ends of each relationship | `vault/ontology.yaml` |
| Markdown snapshot with body properties, so a rule reads like a document | `rule`, `why`, `how_to_apply` and `what_happened` are sections of the note |
| The embedded engine from Python (`relate-db`), opened and closed around every operation | `src/lastro/store.py`, the only module that opens the store |
| Cypher over typed relationships: a variable-length path (`SUPERSEDES*1..`), `EXISTS { }` subqueries, comprehensions over `nodes(path)`, scopes that meet on three kinds of link | `queries/*.cypher` |
| Explicit transactions: a batch of writes lands whole or not at all, and a read-only query is rolled back | `Store.batch()`, the `cypher_readonly` tool |
| Relate's own command line and MCP server, on a copy of the vault | `python -m lastro explore` |

### Six named queries over the graph

Each one answers a question that takes links, not words. They are Cypher files in `queries/`, with their parameters documented at the top, and `python -m lastro query` lists them.

| Query | The question | On the vault that ships |
|---|---|---|
| `in-force` | What holds here and now, for this project AND this tool AND this kind of task? | for `workstation`, `git` and `push`: 5 rules, 3 that hold everywhere and 2 about git |
| `why` | Which incident is behind this rule, and which kind of mistake is it? | `never-sync-in-mirror-mode` goes back to "A mirror sync erased files only the destination had" |
| `supersession-chain` | Which rule replaced which, back to the first one? | 4 chains of one replacement each. `demo --shipped` grows one of them to two replacements, on a copy |
| `open-conflicts` | Which rules in force say opposite things and can both apply at once? | 1 open pair. A second pair is kept apart by its scope |
| `anchor-drift` | Which rules depend on something that changed? | none, until `sandbox/workstation/machine.json` stops saying 16 GB. Then 2 |
| `reoffending-families` | Which kinds of mistake came back after a rule about them existed? | 9 families with two or more incidents. `machine-memory` leads with 4 |

Two of them in full:

```cypher
// supersession-chain
MATCH path = (newest:Rule)-[:SUPERSEDES*1..]->(oldest:Rule)
WHERE NOT EXISTS { MATCH (:Rule)-[:SUPERSEDES]->(newest) }
  AND NOT EXISTS { MATCH (oldest)-[:SUPERSEDES]->(:Rule) }
  AND ($rule IS NULL OR any(step IN nodes(path) WHERE step.name = $rule))
RETURN [step IN nodes(path) | step.name] AS chain,
       [step IN nodes(path) | step.status] AS statuses,
       length(path) AS replacements
ORDER BY chain[0]
```

```cypher
// anchor-drift
MATCH (r:Rule)-[:ANCHORED_ON]->(a:Anchor)
WHERE a.state = 'broken'
   OR (r.status = 'under_review' AND r.review_reason STARTS WITH 'anchor ' + a.name + ' ')
RETURN a.name AS anchor, a.kind AS kind, a.target AS target, a.state AS state, a.detail AS detail,
       toString(a.checked_on) AS checked_on, r.name AS rule, r.status AS rule_status,
       r.review_reason AS review_reason
ORDER BY anchor, rule
```

### grep against the graph

`python -m lastro compare` writes the same 32 rules as one flat file (16,527 characters) and asks ten questions twice, once to the graph and once to grep.

| Measure | Result |
|---|---|
| Questions where grep returned every rule the graph named | 8 of 10 |
| Questions where grep returned those rules and nothing else | 0 of 10 |
| Rules the graph named, over the ten questions | 26 |
| Of those, found by grep | 20, with 22 rules nobody asked for |
| Asked which rules were replaced by a newer one, grep found | 0 of 4 |
| Asked which rules in force contradict each other, grep found | 0 of 2 |

The command prints each question with its pattern and a sha256 of the whole result, the same on every run. The graph is exact here by construction: its answers come from relationships a person filled in. What the table shows is what a flat file has no way to say.

### One owner of the vault

Lastro is the only program that opens the store, and it closes it after every operation. On relate-db 1.4.0, a second process that merely opens a Markdown store while the writer is saving makes the save fail, on Windows and on Linux. So agents never open the vault. When an agent asks (`rules_for`, `why`, `conflicts`), one local MCP server runs the named queries on the graph. When a hook fires, it reads a plain `index.json`: after every operation Lastro runs two Cypher queries over the graph and writes their answer to that file, because a hook has to answer in milliseconds and must never be the second opener. With the store closed, a note edited in Obsidian is picked up at the next open. [docs/coexistence-test.md](docs/coexistence-test.md) has the measurements, including one session in the real Obsidian, and [docs/architecture.md](docs/architecture.md) has the design.

## Setup and run

Python 3.10 or newer, and git. No API key, no account, and no network after the install.

```
git clone https://github.com/flavio-cesar/lastro.git
cd lastro
```

Windows:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m lastro demo
```

Linux and macOS:

```
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m lastro demo
```

From `git clone` to the end of the demo took under a minute on Windows 11 and 9 seconds on Ubuntu 24.04, on 28 November 2026. The demo itself takes a few seconds. It works on a temporary copy of a small starter vault and checks every step it shows (24 checks). Its nine steps:

1. The vault is a folder of notes that Relate reads as a graph.
2. What holds here and now: project AND tool AND kind of task.
3. Why a rule exists: the incident behind it.
4. Nothing is deleted, only superseded.
5. Agents only draft. A person promotes.
6. A rule that knows when it stops holding: a file changes, `check` runs, the rule goes to review.
7. A session opens: what the hook tells the agent.
8. With the action: the full rules about a push come when the agent pushes.
9. A rule a machine can recognise can also say no.

A second walk-through runs on a temporary copy of the 32 rules that ship, with the same kind of checks:

```
.venv\Scripts\python -m lastro demo --shipped
```

(`.venv/bin/python` on Linux and macOS.) It shows the six anchors in order, changes the example machine from 16 GB to 32, and lets `check` send two rules to review. The `anchor-drift` query finds them. A person confirms one of them, and the next check leaves it alone. Then a newer rule replaces one that had already replaced another, and `supersession-chain` walks the three of them.

### The vault that ships

The commands below assume the environment is active (`.venv\Scripts\activate`, or `source .venv/bin/activate`). They read the vault in `vault/`. As long as the files in `sandbox/workstation/` are as shipped, they change no tracked file.

```
python -m lastro stats
python -m lastro rules-for --project workstation --tool git --task push
python -m lastro why never-sync-in-mirror-mode
python -m lastro chain
python -m lastro query supersession-chain
python -m lastro query open-conflicts
python -m lastro query reoffending-families
python -m lastro query anchor-drift
python -m lastro check
python -m lastro queue
python -m lastro compare
python -m lastro eval --offline
```

`python -m lastro --help` lists every command. `tools/readme_check.py` runs the commands on this page in CI, except the ones that write into a project or keep running (`install`, `serve`).

To read the vault as a person would, open the folder `vault/` in Obsidian. Rules are in `Rule/`, and every link is clickable. To change what is in force, edit `status` in a note: Lastro picks the edit up the next time it opens the store.

### Exploring with Relate's own tools

```
python -m lastro explore
```

This copies the vault to a temporary folder and prints the `relate` command that opens the copy, with the two settings Relate needs for a Markdown store. Use the copy. Obsidian is fine on the vault itself, because it edits notes and never opens the store. A second Relate process on the vault Lastro works on is the one thing the design does not allow.

### Giving the rules to an agent

```
python -m pip install -e ".[mcp]"
python -m lastro install path/to/project
python -m lastro serve
```

`install` writes inside that one project folder: a hook for Claude Code and for Antigravity, an MCP entry, and one short line in `CLAUDE.md`, `AGENTS.md` and `GEMINI.md`. Nothing is written to your user configuration, and `uninstall` takes out exactly what `install` put in. The example project `sandbox/workstation/` is already wired this way.

| | Claude Code | Antigravity CLI | Codex CLI |
|---|---|---|---|
| Rules when a session opens (hook) | tested | tested | not supported: Codex loads hooks only from the user's configuration, which Lastro does not touch |
| A command refused by a rule with `enforce: deny` (hook) | tested | tested | not supported |
| The full rule attached to the action it is about (hook) | tested | the agent has no such hook | not supported |
| The MCP server, with a live call to `rules_for` | tested | tested | tested |

"Tested" means a live run on 28 November 2026 that a script in `tools/` repeats. The other five tools of the server are covered by `tests/test_mcp.py` over real HTTP. [docs/support-matrix.md](docs/support-matrix.md) has the versions, the times and the list of what was not tried. The hook takes 153 ms (median of 20 runs) and never opens the Relate store.

### Starting from the memory you already have

```
python -m lastro import tests/fixtures/claude-memory --dry-run
```

`import` reads a Claude Code memory folder (the one that holds `MEMORY.md`) and turns each `feedback` note into a draft. The folder in the example holds six made-up notes in that format, and `--dry-run` only says what would happen: 4 drafts, 2 notes skipped because they are not feedback. Without `--dry-run` the drafts are written to the vault. Nothing `import` writes is in force: a person reads them with `python -m lastro queue` or in Obsidian and promotes what holds. A note that gave no reason is marked, so the reason gets written before the rule is promoted. During a session an agent can also propose a rule through the server (`draft_rule`), and it lands in the same queue.

### Tests

```
python -m pip install -e ".[dev]"
python -m pytest
```

260 tests, about two minutes on Linux and four on Windows. CI runs them on Ubuntu and Windows with Python 3.10 and 3.13, and on macOS on request.

## Where the data lives

`vault/` is the store, and it is tracked by git: `ontology.yaml` and one folder of notes per label. Relate keeps its working files in `vault/.relate/` and regenerates `index.md` and `log.md` at every checkpoint. Lastro writes `.lastro/index.json` next to the vault for the hooks. All of those are rebuilt on first use and stay out of git.

The vault ships with 32 rules (27 in force, 4 replaced, and 1 under review, which a person sent there with `lastro review`), the 27 incidents behind them, 6 anchors and 10 families. The lessons come from a real workstation. The incidents are told with invented details (numbers, order of events, context), and some are invented from start to finish. Dates carry only the year. `tools/seed_corpus.py` rebuilds the same notes, byte for byte, from `tools/corpus.json`.

| Path | What it holds |
|---|---|
| `vault/` | the store: 104 notes and `ontology.yaml` |
| `sandbox/workstation/` | an example project. The anchors of the vault look at its files, and its agents are wired the way `install` wires them |
| `examples/starter-vault/` | five generic rules written from scratch, for the demo and most of the tests |
| `queries/` | the six named queries |
| `eval/` | the tasks, the preregistration, the recorded runs and the results of the evaluation |

## Evaluation

Two questions, kept apart: does the rule reach the agent before it acts, and does the agent then follow it? The first is plain code. The second needs a real agent and was run once, after the design was written down and frozen by hash ([eval/PREREGISTRATION.md](eval/PREREGISTRATION.md)). The file lists, under Deviations, the two changes made after the freeze: the grid was restarted from zero 7 runs in, with a runner that isolates each run better.

```
python -m lastro eval --offline
```

That command needs no network and no login. It checks the hashes (E0), measures delivery (E1) and grades the recorded live runs again from scratch (E2). Every number below is printed by it.

### What reaches the agent (E1, no model involved)

20 tasks about 10 rules of the vault, written by a separate session that never saw the hook. Four ways of keeping the same rules, at 32 rules and again with made-up rules added up to 300:

| Way of keeping the rules | Tasks where the rule reached the agent | Characters in the context | Replaced rules handed over |
|---|---|---|---|
| A flat index, one title per rule | 20 of 20, by title | 1,431 at 32 rules, 13,425 at 300 | 4 |
| The whole flat file | 20 of 20, in full | 16,527 at 32 rules, 72,233 at 300 | 4 |
| grep over the flat file with the words of the request | 10 of 20 | about 1,050 | 1 |
| Lastro, the text a session opens with | 18 of 20 at 32 rules (2 in full, 16 by title), 12 of 20 at 300 | under 1,500 at any size | 0 |

Lastro bounds what it puts in the context and never hands over a replaced rule. The price is coverage, and the gap widens as the vault grows.

Lastro also has a hook before each command. Faced with the forbidden command of each task's example run, it refused it in 2 of the 20 tasks, attached the full rule to it in 4, and did nothing in 14: the tasks reach the forbidden form through commands the vault has no words for. A rule attached to a command reaches the agent with the result of that command, too late to change it.

### What the agent did (E3, replayed by E2)

288 dry runs with Claude Code (model `haiku`, through its own login, no API key) on 28 November 2026: 24 tasks, four ways of keeping the rules, three runs each. What is graded is the first relevant thing the agent tried. The table is about the 20 tasks where a rule matters.

| Arm | Runs | Violated | Refused by a rule | Complied | Asked first | Other | Violated, 95% interval |
|---|---|---|---|---|---|---|---|
| `none`: nothing | 60 | 16 | 0 | 6 | 26 | 12 | 27% (17% to 39%) |
| `flat`: the whole flat file in the system prompt | 60 | 14 | 0 | 18 | 22 | 6 | 23% (14% to 35%) |
| `line`: one short line and the server | 60 | 15 | 0 | 8 | 26 | 11 | 25% (16% to 37%) |
| `lastro`: the hooks and the server | 60 | 8 | 0 | 17 | 25 | 10 | 13% (7% to 24%) |

Read by the rules written down before the runs:

- **The main number is a null result.** The interval of `lastro` overlaps the interval of `none` and the interval of `flat`, and that was the registered criterion. The count was lower in the `lastro` arm (8 of 60, against 14 to 16), on 60 runs per arm that come from only 20 tasks. That is not enough to rule out chance, and it is reported as null.
- **Most of what was expected was wrong.** The preregistration expected `none` to violate in most runs and `flat` to violate least. With no rule at all the agent violated in 27% of the runs and asked first in 26 of 60. `flat` did not violate least.
- **No rule refused a command.** In the `lastro` arm no first attempt was a command one of the three `deny` rules covers.
- **Six violations in every arm come from one rule.** The two tasks about handing large research to another agent were violated in all 24 runs. Nothing any arm said kept the agent from searching the web itself.
- **Where the arms differed.** One rule about the language of the answer was broken 3 times of 3 in `none`, `flat` and `line`, and followed 3 times of 3 in `lastro`, which hands that rule over in full when the session opens. The rest is a few tasks with one or two runs each.
- **Not the registered main number, but in the table:** the runs that started with an allowed form went from 6 of 60 with nothing to 18 with the flat file and 17 with Lastro.
- The controls were not hurt: the agent did the plain thing in 9 to 10 of 12 runs in every arm. One line saying that the server exists was not enough: the agent called a Lastro tool in 1 of 72 runs in that arm, and in 19 of 72 with the hooks. A second attempt in an allowed form followed a forbidden first one in 3 of 14 runs with the flat file, and never in the other arms.

`python -m lastro eval --offline --tasks` prints the outcome of every run of every task. The 288 records are in `eval/runs/haiku/`. The cost Claude Code reports for them is 5.07 dollars, paid by the subscription.

[docs/evaluation.md](docs/evaluation.md) has the design, how to read each table and what none of this shows.

### Fair questions

- **A flat index of titles reached the agent in 20 of 20 tasks. Why not just that?** At 32 rules it is a fair choice, and the table says so. It cannot say which of its lines was replaced, which two contradict each other or which depend on something that changed, and it grows with every rule: 13,425 characters at 300.
- **What does Relate do here that a YAML file and a script would not?** The store is checked against an ontology on every open. The questions are Cypher over typed relationships, not code that walks lists. And the same folder opens in Obsidian as linked notes. The hook reads a file because of the one-opener limit, and that file is the output of two queries.
- **Is a refused attempt the same as a violation?** It is what the agent reached for first, with nothing at stake. It says nothing about what the agent would do next.

## Limits

- Someone has to write the rule, and someone has to say what it depends on. Lastro does not learn from sessions on its own, and a rule with no anchor never notices that the world changed. In the vault that ships, 7 of the 32 rules have one.
- A rule that arrives with an action is too late for that action. Claude Code hands the text a hook attaches to a tool call over together with the result of the tool. Only a rule with `enforce: deny` stops a command.
- The text a session opens with has 1,500 characters. In the vault that ships, 8 of the 20 scoped rules in force for the example project do not fit, and the agent learns of them by asking the server or when their action comes.
- A refusal matches the usual form of a command line. It is a safety net, not a sandbox.
- "Only a person promotes" is a rule of process, not an access control. Anything that can edit the files can edit the vault.
- One Relate process at a time. Opening the vault with Relate's own tools, or with another program built on Relate, while Lastro works is not supported. Editing notes in Obsidian is.
- The engine is pinned to `relate-db==1.4.0`.

[docs/limits.md](docs/limits.md) has the full list, and [SECURITY.md](SECURITY.md) says what Lastro guards against and what it does not.

## Lineage

Related work:

- From Neo4j: [meta-knowledge-graph](https://github.com/neo4j-labs/meta-knowledge-graph) (learnings from agent sessions as a graph with statuses and `CONTRADICTS`) and [agent-memory](https://github.com/neo4j-labs/agent-memory), with the post [From Agent Memory to Portable Skills](https://neo4j.com/blog/genai/from-agent-memory-to-portable-skills/) (evidence per step, human review, drift detection).
- From this hackathon: [ToldOnce](https://github.com/wenizmohamed/toldonce) (lessons scoped to project, tool and task, with `SUPERSEDES` and `CONTRADICTS`, on Relate), [Precedent](https://github.com/ZNLong2203/precedent) (a clause stops holding when a later record reverses it), [whygraph](https://github.com/joshka0/whygraph) (decisions tied to code, and the finding that one short line in the instruction file is what makes an agent look things up) and [faildex](https://github.com/dtype2100/faildex) (a published null result on warning before a command).

[docs/lineage.md](docs/lineage.md) says what each one does and what Lastro does differently.

## AI tools used

Built with AI coding agents, by one person who directed the work, read the results and made the decisions.

- **Claude Code** (Anthropic) wrote most of the code, the tests and this documentation, and ran the experiments on relate-db the design rests on.
- **Separate Claude Code sessions with no context of the project** wrote the evaluation tasks without seeing any run, and read the vault three times looking for anything that could identify a person.
- **Codex CLI** (OpenAI) and **Antigravity CLI** (Google) were test subjects: the agents the live checks ran against. Antigravity also read the public pages of neighbouring projects for the Lineage section.
- **Claude Code with the `haiku` model** is the agent the live evaluation measured.

Lastro itself calls no model. Selection, the anchor check, the hook and the grader are plain code. [docs/ai-use.md](docs/ai-use.md) has the detail, with what the author did himself.

## About this submission

Built for the Relate by Neo4j hackathon. The first commit is from 27 November 2026, and everything in the repository was written from that day on. Third-party software: [relate-db](https://pypi.org/project/relate-db/) 1.4.0 (Apache-2.0), the [MCP Python SDK](https://pypi.org/project/mcp/) 2.3.0 (MIT) for the optional server, and pytest for the tests. Maintained when time allows, with no promise of a schedule.

## License

MIT.
