<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="src/lastro/brand/logo/lastro-logo-dark.svg">
    <img src="src/lastro/brand/logo/lastro-logo.svg" alt="Lastro" width="280">
  </picture>
</p>

<p align="center">
  <b>Finds where your coding agents' notes contradict each other,<br>and stops the command before an agent follows the wrong one.</b>
</p>

<p align="center">
  <a href="https://flavio-cesar.github.io/lastro/"><b>Live demo</b></a>
  &nbsp;·&nbsp;
  <a href="https://youtu.be/i1fyJjSrKI8">Video (1:41)</a>
  &nbsp;·&nbsp;
  <a href="#try-it-on-your-own-project">Try it on your project</a>
  &nbsp;·&nbsp;
  <a href="#how-it-uses-relate">How it uses Relate</a>
</p>

<p align="center">
  <a href="https://github.com/flavio-cesar/lastro/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/flavio-cesar/lastro/ci.yml?branch=main&label=ci&style=flat-square"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-555?style=flat-square"></a>
  <a href="https://pypi.org/project/relate-db/1.4.0/"><img alt="Relate: relate-db 1.4.0" src="https://img.shields.io/badge/relate--db-1.4.0-2E4BB8?style=flat-square"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-555?style=flat-square">
</p>

![The Decisions screen of the Lastro app, recorded on the invented notebook: the card "A replaced rule is still written" shows A, the newer rule from constitution.md line 17 (deploys only through CI), and B, the old line still in guide/working-with-agents.md line 10 (run ./deploy.sh from a laptop). The pointer clicks "The new one wins", undoes it, and opens the drawer on the old line](docs/images/lastro-demo.gif)

## You moved deploys to CI. Your agent's guide still says `./deploy.sh`.

Two files, two answers, and the agent reads both:

| | The line | Where |
|---|---|---|
| **A** · your newer rule | harvest-board deploys go only through the CI pipeline, never from a laptop. | `studio/constitution.md:17`, 2026-11-20 |
| **B** · still in the guide | To deploy harvest-board, run ./deploy.sh from your laptop after the tests pass. | `studio/guide/working-with-agents.md:10`, read on every task |

Lastro finds the pair, quotes both sides with file and line, puts it first in your queue as blocking, and answers an agent that asks before running the command:

```
$ lastro check-action --vault <studio vault> --command "./deploy.sh"
BLOCKED: open blocking item `r-2a398ee42475` (superseded_cited) touches this action. Ask the owner first.
  - `harvest-board-deploy-ab707f` (superseded): To deploy harvest-board, run ./deploy.sh from a laptop after the tests pass. (studio/guide/working-with-agents.md:10)
  - `harvest-board-deploy-1a35bb` (active): harvest-board deploys go only through the CI pipeline, never from a laptop. (studio/constitution.md:17)
```

Exit code 3 until you pick a side. Nothing in your files changes until you approve it, item by item.

That case comes from the invented notebook shipped in this repository. The same patterns, counted on my own notes:

<table>
  <tr>
    <td align="center" width="33%"><h3>1,379</h3>of 4,197 files are reached by no agent: no instruction, skill, index or link leads there</td>
    <td align="center" width="33%"><h3>162 tokens</h3>is all one of three agents reads at every start, and it leads to no notebook</td>
    <td align="center" width="33%"><h3>212 of 362</h3>memory notes are missing from the index their agent actually loads</td>
  </tr>
</table>

<sub>Measured on my notes (4,197 files, 12.85 million tokens). The numbers are public; the notes are not, and nothing from them is in this repository.</sub>

### Four fair questions

| | |
|---|---|
| **Another agent memory?** | No. Lastro adds no memory. It audits the notes and private memories your agent already keeps (Claude Code, Codex or Antigravity; one is enough, several work too) and says which lines disagree, which copy is stale and which agent never sees a rule. |
| **Is the graph decorative?** | The answers are multi-hop Cypher over a Relate store: which agent loads which file, which line in it states a replaced rule, which side wins and by which precedence rule. 13 named queries, [shown below](#what-relate-does-here-that-a-flat-file-would-not). |
| **Will it run for me?** | One `pip install -e .` on Python 3.10+. CI runs every command of this page on Ubuntu and Windows. `demo-v2` prints 30 checks in seconds. |
| **Does it need a key or a model?** | Not for anything on this page. The inventory, the quote checker, the pairs, the queue, the graph, the app and `scan` run with no model. A model only reads packs and judges pairs when you audit your own notes, through the agent CLI you already have. |

*Lastro* is Portuguese for ballast, the weight that keeps a ship steady, and for the backing behind a claim.

## For judges in 5 minutes

No API key, no account, no model and no network after the install. Everything below runs on an invented notebook shipped in the repository.

| Time | Path |
|---|---|
| 30 seconds | **[Open the live demo](https://flavio-cesar.github.io/lastro/)**: the app in your browser, nothing to install (a static copy; your answers stay in the tab, see [docs/static-demo.md](docs/static-demo.md)) |
| 1:41 | **[Watch the video](https://youtu.be/i1fyJjSrKI8)**: the deploy case above, from the pair to the blocked command |
| 4 minutes | Steps 1 to 4 below: install, run the whole flow, open the app, ask the store |
| 1 minute | [Step 5](#try-it-on-your-own-project): point it at a project of yours |

1. **Install (1 minute).** Python 3.10 or newer. The Relate engine is pinned to `relate-db==1.4.0`.

   ```
   git clone https://github.com/flavio-cesar/lastro.git
   cd lastro
   python -m venv .venv
   .venv/bin/python -m pip install -e .
   ```

   On Windows, use `.venv\Scripts\python` in place of `.venv/bin/python`.

2. **Run the whole flow (10 seconds).** It reads the notebook and the agents' memories, checks every quote, builds the queue and one Relate vault per notebook, runs the queries and writes the graph page, then prints 30 numbered checks, each with what it proves.

   ```
   .venv/bin/python -m lastro demo-v2
   ```

3. **Open the app (2 minutes).** `.venv/bin/python -m lastro app --demo` opens your browser on a local server. Look at **Decisions** (14 cards for the queue's 24 items, the replaced deploy rule first: answer it, then undo), **Reader** (a card's file, with the line it points at lit up) and **Map** (ask "Where notes disagree", click a note to read it beside the map).

   | Decisions | Map | Reader, beside the card |
   |---|---|---|
   | ![The Decisions screen: the replaced deploy rule as the first blocking card, with your new rule (A) and the old line still in the guide (B), each with its file and line, and the answers](docs/images/app-decisions.png) | ![The Map screen asked "Where notes disagree": the notebook as a lit orb in the centre, one coloured community per subject around it, and red and amber lines between the notes that contradict each other](docs/images/app-map.png) | ![The note drawer beside the Decisions card: the guide working-with-agents.md open at line 10, the old deploy line lit, while the card beside it still waits for an answer](docs/images/app-reader.png) |

4. **Ask the committed store (30 seconds).** The vaults the demo builds are in [examples/notebook-demo/store/](examples/notebook-demo/store/). Which rules in force does one agent read and another never see (claim, file, agent: three hops)?

   ```
   .venv/bin/python -m lastro query --vault examples/notebook-demo/store/studio visibility-gap
   ```

   19 rows: 17 claims in force (13 rules, a decision and 3 memories) never reach Antigravity, and 4 only Claude Code reads. [Open the store](#open-the-store) runs a four-hop query through Relate itself.

### Try it on your own project

5. **Your own repository (1 minute).** No model, no key, and nothing is written in the project. It finds the instruction files of Claude Code, Codex, Antigravity/Gemini, Cursor, Copilot and Windsurf (across one or several folders, and optionally your global agent folders `~/.claude`, `~/.codex`, `~/.gemini` with `--global`), loads their rules into a Relate store and asks it which files each agent reads, which copies drifted, which rules reach one agent and not another, and which pairs look like conflicts (marked "suspected"); `--app` opens the result in the app, read only. A monorepo with 600 agent files takes about 17 s. Details in [docs/scan.md](docs/scan.md).

   ```
   .venv/bin/python -m lastro scan <path to your project>
   .venv/bin/python -m lastro scan <path to your project> --global --app
   ```

## Use case

You already work with a coding agent: Claude Code, Codex or Antigravity. One is enough. Over a few months your notes pile up: rules, decisions, plans, research, the memory the agent keeps for itself. Nobody writes them the same way. Some are tidy Markdown, some are a loose `.txt`, and they end up in several folders. At some point the agent can no longer read all of them, and they stop agreeing:

- **Old notes get lost.** Long sessions are compacted, and a memory index only loads so many lines. A note that never made it into the index is never read again.
- **A new rule does not replace the old one.** You change your mind and write it down. The old line is still in the file the agent reads every day.
- **They are spread out.** A rule in one folder, its replacement in another, a third version in the agent's private memory.
- **With more than one agent, one does not see what another wrote.** Each starts from its own instruction file and never opens what the others point to.

You point Lastro at your notes. It reads every file, checks every quote against the file it came from, and shows you which lines disagree, which copy is stale and which file no agent ever reaches. Reading thousands of files is what costs tokens, so that part goes to a smaller model you choose, not to your main agent's quota: the [recommended readers](#measured-results) come from my pilots, and `lastro bench` tells you whether another model is good enough.

| Your notes look like... | What Lastro does |
|---|---|
| One folder | ✓ `lastro init <folder>` proposes its map (`lastro.yaml`) for Markdown and other text note formats, and writes nothing until you add `--write` |
| Several folders (and global agent folders) | ✓ `lastro scan <path1> <path2> --global` compares agent files across folders and global home folders (`~/.claude`, `~/.codex`, `~/.gemini`) with no writes. For full audits, `workspace.yaml` lists one notebook per folder and `extra` adds single files |
| No structure at all | ✓ Notes with no structure are still read, in full. Folder and file names like `rules`, `guide` or `constitution` just give a rule more weight in a conflict |
| Plain text and other note formats | ✓ `lastro init` detects `.md`, `.markdown`, `.txt`, `.rst`, `.org` and `.adoc` (plus custom extensions with `--ext`) and adds only the formats found to `include` |
| Comments and TODOs inside your code (or external exports) | ✓ Guided by your own agent with [skills/lastro-find-notes/SKILL.md](skills/lastro-find-notes/SKILL.md) and `lastro ingest --from <findings.jsonl>`: your agent locates rules in source comments or other formats, and Lastro checks every quote word for word on disk before saving drafts and surfacing contradictions |
| One agent | ✓ `lastro audit --plan --platforms claude` (or `codex`, or `antigravity`) builds the reading packs for that agent alone |
| Several agents | ✓ Claude Code, Codex and Antigravity, each with its own reading chain; `lastro scan` also finds the files of Cursor, Copilot and Windsurf |

### My case, measured

I run three agents (Claude Code, Codex and Antigravity) over a few projects. Each project has a notebook: a folder of Markdown files the agents read and write for each other, with a constitution, a guide, agendas, plans, research and the instruction files each agent loads. Each agent also keeps a memory of its own, outside the notebook. After a few months my notes stopped agreeing with each other:

- **They were spread out.** Notebooks on one side, three private memories on the other, each written by one agent and never synced. My newer words sat in one agent's memory while the constitution kept the old ones.
- **One agent did not read what another wrote.** Whatever a notebook said, an agent whose instructions never pointed there did not see it.
- **A changed rule kept getting copied.** The constitution recorded that a rule was removed. Two instruction files read at every startup still stated it, word for word.

Measured on my own notes. The numbers are public; the notes are not, and nothing from them is in this repository.

| What was counted | Result |
|---|---|
| Files in four notebooks, a global one and the agents' memories | 4,197 files, 12.85 million tokens |
| Read by some agent at the start of every session | 8 files |
| Reached by no agent: no instruction, skill, index or link leads there | 1,379 files, 2.63 million tokens |
| Identical copies of a file | 397, in 281 groups |
| What one of the three agents reads at every start | 162 tokens: its global instruction file, which leads to no notebook |
| Notes the agents keep in their own memories | 929, in 16 folders |
| Notes of the largest memory missing from the index its agent actually loads | 212 of 362 |

The repository ships an invented notebook, in [examples/notebook-demo/](examples/notebook-demo/README.md), that reproduces the same seven patterns with other words and other subjects: a freelance developer called Ana, two projects, the same three agents. Every example on this page comes from it.

### How it works

```mermaid
flowchart LR
  subgraph read ["1 · Read what is written"]
    direction TB
    N["Notebooks + each agent's memory"] --> I["Inventory<br/>hash, tokens, copies, reading chains<br/><b>no model</b>"]
    I --> P["Reading packs<br/>a cheap reader writes one claim per rule"]
    P --> Q["Quote checker<br/>every quote word for word in its file<br/><b>no model</b>"]
  end
  subgraph decide ["2 · Find what disagrees"]
    direction TB
    S["Suspect pairs <b>no model</b><br/>then a judge on those pairs only"] --> R["Queue by precedence<br/>blocking · important · can wait"]
  end
  subgraph use ["3 · Store, check, decide"]
    direction TB
    V[("One Relate vault<br/>per notebook")] --> A["lastro app<br/>you answer each card"]
    V --> C["check-action<br/>exit 3 = blocked"]
    A --> D["lastro apply<br/>shows the diff, then writes"]
  end
  read --> decide --> use
```

1. **Inventory, with no model.** Every file of every notebook and memory: hash, tokens, layer (files that set rules, logs and plans, research), identical copies, links, and each agent's reading chain from its instruction file. This is where `read_mode` comes from: read always, read for a task, only linked, or never reached.
2. **Reading packs, read by a smaller model you choose.** Reading is what costs tokens, so it goes to a cheap reader, not to your main agent's quota. `lastro audit --plan` cuts the files into packs that fit the model's window with room to spare, with numbered lines and the instructions at the top. A reader writes one claim per rule, decision, state or memory, each with the file, the lines and an exact quote.
3. **A quote checker, with no model.** `lastro verify` looks for every quote, word for word, in the file and lines it names. A quote that is not there is thrown away and counted as invented. A ledger proves every file came back with a card; anything missing goes to a retry pack.
4. **Suspect pairs, then a judge.** `lastro pairs` joins the readings of every platform and finds pairs of claims that may be copies, replacements or conflicts, with no model. Only those pairs go to `lastro judge`: a cheap model first, a medium one for what is unsure or would take a rule out of force.
5. **A queue by severity.** `lastro resolve` gives every pair a priority (blocking, important, can wait) and a proposal from a fixed precedence: a dated revocation in your own words wins, your words beat an agent's note, a law beats a memory unless the memory holds newer words of yours, and two laws that disagree get no proposal at all. You decide.
6. **One Relate vault per notebook.** `lastro load-graph` writes each notebook into its own vault, one transaction each. Rules that hold for every project live in a global notebook and are copied into each vault, marked as global. Notebooks are never compared with each other.
7. **A light graph page.** `lastro export-graph` and `lastro graph` write a small folder that opens from disk, with no server and no network.

The agents' own memories go through `lastro consolidate`: a frozen copy checked by hash, a ledger with one line per note, routing to a notebook, and a proof with three counts that every sentence of every note survives somewhere in the graph.

Agents then read what holds through `lastro brief` (or a short `BRIEF.md` in each vault), ask `lastro check-action` before a step that is hard to undo, and propose new notes with `lastro capture`, which only ever writes a draft. Those three, with `audit_review` (a few new suspect pairs per session) and `timeline`, are the five tools of a local MCP server (`lastro agent-serve`).

The queue proposes and never writes by itself. You answer each item in `lastro app` (or with `lastro decide`), and `lastro apply` shows the change in the file as a diff before it writes anything.

## How it uses Relate

- **Mode:** directory, with the Markdown snapshot format (`RELATE_SNAPSHOT_FORMAT=markdown`).
- **Why this mode:** each notebook gets a vault that is a folder of Markdown notes. You can read it in any Markdown editor, git can track it, and there is no server to run. One vault per notebook keeps projects apart: notebooks are never compared with each other. A query runs on one store, so the rules that hold everywhere are copied into each vault rather than looked up in a second one.
- **What the graph models:** 14 labels and 14 relationship types, declared in [src/lastro/schema/ontology-v2.yaml](src/lastro/schema/ontology-v2.yaml) and copied into every new vault.

```
Agent ── LOADS {order, mode} ──▶ Source ◀── MENTIONED_IN {lines, quote, copy_state} ── Rule, Decision, State, Memory
                                   │                                                     │
                                   ├── CITES ──▶ Source                                  ├── SUPERSEDES ──▶ (the claim it replaced)
                                   └── NEXT_READ ──▶ Source                              ├── CONFLICTS_WITH ── (a claim that disagrees)
                                                                                         └── APPLIES_TO ──▶ Project, Tool, TaskKind
Resolution ── ABOUT ──▶ the claims of one queue item          Decision ── DERIVES_FROM ──▶ Source
Reference ── SUMMARIZED_IN ──▶ Source                         Rule ── BORN_FROM, ANCHORED_ON, IN_FAMILY ──▶ Incident, Anchor, Family
```

A `Source` is a file, with its path, hash, tokens, layer and `read_mode`. A claim is a `Rule`, `Decision`, `State` or `Memory`, with its authority (your own quoted words, your approval, or an agent's note), its status and a weight shown with its reason ("law · always read · 3 mentions · confirmed on 30/09"). One claim can be mentioned in many files: each mention is a `MENTIONED_IN` relationship that carries the lines, the quote and whether that copy is current, stale, divergent or cut short. A `Resolution` is a queue item: priority, proposal, the precedence rule applied, and later who decided and why.

### What Relate does here that a flat file would not

A flat file can hold the same sentences. It cannot say which copy is stale, which agent reads which line, or which of two lines wins and by which rule. Those answers take several hops. Here is one of them, taken from the committed store of the invented notebook: a rule revoked by a dated decision, still written in the two files that Claude Code and Codex load at every start.

```mermaid
flowchart LR
  CC(["Agent<br/>claude-code"]) -- "LOADS {mode: always}" --> S1["Source<br/>global/CLAUDE.md"]
  CX(["Agent<br/>codex"]) -- "LOADS {mode: always}" --> S2["Source<br/>global/AGENTS.md"]
  OLD["Rule · revoked<br/>read the whole agenda folder<br/>at the start of every session"] -- "MENTIONED_IN {line 12}" --> S1
  OLD -- "MENTIONED_IN {line 8}" --> S2
  NEW["Decision · 2026-12-02<br/>read only the latest agenda"] -- SUPERSEDES --> OLD
```

[Open the store](#open-the-store) asks exactly this path through Relate, in four hops, and prints those two rows. The other questions are named Cypher files in [queries/v2/](queries/v2/). On the invented notebook:

| Query | The question | Hops | On the invented notebook |
|---|---|---|---|
| `boot-chain` | What does each agent read when it starts, in what order, at what cost? | Agent → Source, ordered | Claude Code: 4 files at start and 11 more for a task. Codex: 3 and 5. Antigravity: its own instruction file (26 tokens) and, for a task, the same 5 as Codex, through the skill they share |
| `visibility-gap` | Which claims in force does one agent read and another never see? | claim → Source ← Agent | 19 claims; 17 never reach Antigravity, and 4 of those only Claude Code reads (its memory and `CLAUDE.md`) |
| `superseded-still-cited` | Which replaced or revoked claim is still stated in a file agents read every day? | claim → Source, plus SUPERSEDES | 6 lines, the files read at every start first |
| `conflicts-by-precedence` | Which conflicts are open, who wins, by which rule? | Resolution → claims → SUPERSEDES | 13 open items, the 3 blocking ones first |
| `timeline` | What happened to this claim: who replaced it, where it is still copied, what the queue says? | variable length, both ways | the laptop deploy rule: replaced on 2026-11-20, still at line 10 of the guide, one open item |

Eight more answer the rest: `in-force` (by weight, with the reason), `stale-copies`, `unreached` (a rule in force that sits in a file no agent opens), `coverage` (one row with the number of files and claims, and how many files lack a card and how many claims lack the file and line they came from: on a sound load both are 0), `decision-queue`, `brief`, `heavy-vs-daily` and `research-for`.

Each one runs on any notebook vault, the committed store of the invented notebook included (`lastro query --vault <vault>` with no name lists them):

```
python -m lastro query --vault examples/notebook-demo/store/studio conflicts-by-precedence
```

<details>
<summary><code>visibility-gap</code>, in full</summary>

```cypher
MATCH (everyone_agent:Agent)
WITH collect(everyone_agent.name) AS everyone
MATCH (c)-[:MENTIONED_IN]->(:Source)<-[l:LOADS]-(a:Agent)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] AND c.status = 'active'
  AND ($mode IS NULL OR l.mode = $mode)
WITH everyone, c, collect(DISTINCT a.name) AS readers
WHERE size(readers) < size(everyone)
RETURN c.name AS claim, toLower(labels(c)[0]) AS category, c.title AS title, c.weight AS weight,
       readers AS read_by, [x IN everyone WHERE NOT x IN readers] AS not_read_by
ORDER BY weight DESC, claim
```

</details>

What Lastro uses from Relate:

| Feature | Where |
|---|---|
| An ontology with keys, property types and the two ends of each relationship | `src/lastro/schema/ontology-v2.yaml` |
| Properties on relationships (`MENTIONED_IN`, `LOADS`), read back the same after a close and a reopen | the mentions and the reading chains |
| The Markdown snapshot, so every node is a note you can read | every vault |
| The embedded engine from Python (`relate-db`), opened and closed around every operation | `src/lastro/store.py` |
| Explicit transactions: a notebook lands whole or not at all | `lastro load-graph`, one per vault |
| Cypher: variable-length paths, `EXISTS { }` and `CALL { }` subqueries, `UNION ALL`, list comprehensions | `queries/v2/*.cypher` |

[docs/v2-architecture.md](docs/v2-architecture.md) has the design.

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
.venv\Scripts\python -m lastro demo-v2
.venv\Scripts\python -m lastro bench --outputs examples/notebook-demo/recorded/outputs
.venv\Scripts\python -m lastro app --demo
```

Linux and macOS:

```
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m lastro demo-v2
.venv/bin/python -m lastro bench --outputs examples/notebook-demo/recorded/outputs
.venv/bin/python -m lastro app --demo
```

1. **`demo-v2`** runs the whole flow on a temporary copy of the invented notebook, with recorded answers in place of a model. It takes a few seconds and prints 30 numbered checks, each with what it proves: the rules only Claude Code ever reads (its memory and `CLAUDE.md`), the files nobody reaches, the invented quote the checker throws away, the queue with the replaced deploy rule and the revoked rule as blocking, and the answers of the queries above. `--keep` keeps the vaults and every step's files, and `--lang pt` writes the queue, the reasons behind each weight and the page in Portuguese.
2. **Open the graph page.** The demo ends with the path of an `index.html`. Open it in a browser. The notebook is the orb in the centre and each subject is one community around it, in its own colour, with its heaviest note in the middle. Rules are drawn as seals, bigger and brighter means it weighs more, an outline means always read, a red ring blocks you and an amber ring is important (both wait for a decision), and faded means it no longer holds. When a question shows the links, a red line means two notes disagree and a dashed one means replaced. Click a node for its quote, file, line, weight and history, or open the queue.
3. **`bench`** measures a reader against the frozen gold of the invented notebook: 80 claims and 18 labelled pairs, locked by sha256. On the recorded answers it reports coverage 77 of 80, 1 invented quote in 79, and passes the floor. To measure your own model, give it the packs in `examples/notebook-demo/packs/` and point `--outputs` at what it wrote ([how](examples/notebook-demo/README.md#the-bench)).
4. **`app --demo`** opens the invented notebook in your browser, on a local server bound to 127.0.0.1 (Ctrl+C closes it). Three screens that link to each other: **Decisions**, one card per item with the two sentences, the file and line of each and the answers ("the new one wins", "different scope"...), a field for your view and a few seconds to undo; **Reader**, the notes rendered, the line an item points at lit up, an edit checked as a diff before it is written, and beside it what Lastro knows about each line and which agent reads the file; and **Map**, the graph page, where a click opens the note beside the map. An answer goes to the same decisions log `lastro decide` writes, so `lastro apply` and your agents see it on their next round. Decisions counts cards, not items: queue items about the same places with the same title are twins and share one card, so the demo's 24 items (3 blocking) show as 14 cards (2 blocking), and the head of the screen says both numbers. On your own notes: `lastro app --workspace <workspace.yaml>`, with `--read-only` to only look and `--lang pt` for Portuguese.

### On your own notebooks

Reading your own notebooks needs the `audit` extra (PyYAML for the profiles, tiktoken for the token counts):

```
python -m pip install -e ".[audit]"
```

<details>
<summary>The full audit, step by step (ten commands)</summary>

```
python -m lastro init <notebook folder>
python -m lastro inventory --workspace <workspace.yaml> --out <run>/inventory
python -m lastro audit --plan --inventory <run>/inventory/inventory.jsonl --workspace <workspace.yaml> --out <run>/packs
python -m lastro verify --inventory <run>/inventory/inventory.jsonl --packs <run>/packs --outputs <reader outputs> --out <run>/verified
python -m lastro pairs --verified <run>/verified --inventory <run>/inventory/inventory.jsonl --workspace <workspace.yaml> --out <run>/pairs
python -m lastro judge --candidates <run>/pairs/candidates.jsonl --out <run>/judge
python -m lastro resolve --pairs <run>/judge/pairs.jsonl --claims <run>/pairs/claims.jsonl --out <run>/queue
python -m lastro load-graph --workspace <workspace.yaml> --inventory <run>/inventory --verified <run>/verified --pairs <run>/judge/pairs.jsonl --resolutions <run>/queue/resolutions.jsonl --out <run>/load
python -m lastro export-graph --vault <vault> --out <run>/graph-data
python -m lastro graph --data <run>/graph-data/skeleton.json --details <run>/graph-data/details --out <page folder>
```

</details>

`init` proposes a `lastro.yaml` for a notebook that exists (which folder is law, state, log, plan or research; the reading order; the decision marks) and writes nothing unless you add `--write`. It maps; it never moves or renames a file. The packs are plain text files with their instructions at the top: give each one to the reader model of the agent you use, in an empty folder. `judge --dry-run` writes the requests without calling anything; without it, `judge` runs Claude Code's `claude -p` with the login you already have, one process at a time.

### Use it from your coding agent (MCP and hooks)

Agents never open a vault. A managed block in their instruction files tells them to read the vault's `BRIEF.md`, to run `check-action` before a step that is hard to undo and to `capture` what they learn as a draft; a local MCP server serves the same as five tools (`brief`, `check`, `capture`, `audit_review`, `timeline`):

```
python -m lastro install-block <project folder> --vault <notebook vault>
python -m lastro agent-serve --vault <notebook vault> --transport stdio
python -m lastro install-hook-v2 <project folder> --vault <notebook vault>
```

`install-block` shows the lines (five at most) it would add to `CLAUDE.md`, `AGENTS.md` and `GEMINI.md` and writes them only with `--write`; `uninstall-block` takes them out byte for byte. `install-hook-v2` adds a Claude Code hook that hands over the brief at session start and asks `check-action` before a shell command (also only with `--write`). `check-action` exits with code 3 when an open blocking item touches the command, and `capture` only ever writes a draft.

To have your own agent locate scattered notes in other formats or rules buried in source-code comments without touching your repository files, install the bundled skill [skills/lastro-find-notes/SKILL.md](skills/lastro-find-notes/SKILL.md) and feed its JSONL findings through `lastro ingest`:

```
python -m lastro ingest --workspace <workspace.yaml> --from <findings.jsonl> --root <project folder> --dry-run
```

`ingest` checks every quote word for word against its real file on disk (refusing anything invented), saves valid findings as drafts linked to their source file and line, and immediately reports existing rules that may contradict them.

`python -m lastro --help` lists every command. [tools/readme_check.py](tools/readme_check.py) runs the commands of this page and fails if one fails or if the clone changes.

### Tests

```
python -m pip install -e ".[dev]"
python -m pytest
```

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) installs the `dev` extra, runs `lastro demo`, the tests, every command of this page and the leak scan, on Ubuntu and Windows with Python 3.10 and 3.13; macOS runs only on a manual trigger.

## Where the data lives

| Path | What it holds |
|---|---|
| a vault per notebook | where `workspace.yaml` says (`init --new` puts it in `<notebook>/.lastro/vault`): `ontology.yaml`, one folder of notes per label, and `BRIEF.md` for the agents. Relate keeps its working files in `.relate/` |
| `examples/notebook-demo/store/` | the Relate store of the invented notebook, as `lastro demo-v2` builds it: two vaults, `studio` (138 notes) and `global` (43), each a folder of Markdown notes with its `ontology.yaml` and Relate's `.relate/` |
| `examples/notebook-demo/` | the invented notebook: the work folder, Claude's memory, the profiles, the reading packs, the recorded answers and the bench gold |
| `queries/v2/` | the 13 named queries of a notebook vault |
| `src/lastro/schema/` | the v2 ontology, the data contracts and the reader header |
| `skills/lastro-find-notes/` | agent skill instructions to locate scattered notes (any text format or code comments), offload big reads to smaller models and ingest verified drafts via `lastro ingest` |
| the graph page | a folder written by `lastro graph`: `index.html`, one script, one stylesheet and the data as `.js` files |
| `vault/` | v1 baseline, frozen: the store of the first version (32 rules about one workstation), locked by hash for its evaluation |
| `eval/` | v1 baseline, frozen: the tasks, the preregistration, the recorded runs and the results of the first version's evaluation |

My real notes never go in the repository. The measurements below were taken on a private copy outside it.

### Open the store

Every note of the store is a Markdown file you can read in any editor: `examples/notebook-demo/store/studio/Rule/` holds the rules, `Source/` the files, `Resolution/` the queue. To ask it, run a named query on it:

```
python -m lastro query --vault examples/notebook-demo/store/studio superseded-still-cited
```

Or open it with Relate itself, read only, from Python (the `relate-db` package Lastro installs). This asks, in four hops, which replaced rule is still written in a file an agent reads at every start:

```python
import os, relate

os.environ["RELATE_SNAPSHOT_FORMAT"] = "markdown"
db = relate.connect("examples/notebook-demo/store/studio", read_only=True)
query = """
MATCH (a:Agent)-[:LOADS {mode: 'always'}]->(s:Source)<-[m:MENTIONED_IN]-(old:Rule)<-[:SUPERSEDES]-(new)
RETURN a.name AS agent, s.path AS file, m.line_start AS line, old.name AS still_says, new.name AS replaced_by
ORDER BY agent"""
for row in db.execute(query).fetchall():
    print(dict(row))
db.close()
```

```
{'agent': 'claude-code', 'file': 'global/CLAUDE.md', 'line': 12, 'still_says': 'agenda-at-session-start-12bdcc', 'replaced_by': 'agenda-at-session-start-602dbc'}
{'agent': 'codex', 'file': 'global/AGENTS.md', 'line': 8, 'still_says': 'agenda-at-session-start-12bdcc', 'replaced_by': 'agenda-at-session-start-602dbc'}
```

The rule to read the whole agenda at every start was revoked by a dated decision, and the instruction files of two agents still say it. Opening the store read only changes nothing in it. `python tools/demo_store.py` writes it again from the demo, and a test fails when the copy in the repository falls behind.

## Measured results

I took them from 6 to 7 December 2026 on my notes, with private names replaced by neutral labels. [docs/v2-measurements.md](docs/v2-measurements.md) has the method, every table and what the numbers do not show.

> [!NOTE]
> In short: the best cheap reader found 80% of the claims, with 3.2% of its quotes thrown away by the checker. After five fixes, the queue of the first real load held the 3 conflicts I already knew about (not every copy of them). A synthetic graph of 10,000 nodes draws in 0.3 seconds. 929 memory notes were consolidated: 58,569 sentences, 0 missing.

<details>
<summary>Every measurement, and what went wrong on the way</summary>

**Reading chains.** A fresh reader process starts with 4,796 tokens in Claude Code, 17,718 in Codex (31,167 before its extra features are turned off) and 18,607 in Antigravity. The inventory of 4,197 files takes 13 to 16 seconds. Claude Code reads 10.7 thousand tokens at every start and 324 thousand when called for a notebook; Codex 5.5 thousand and 244 thousand. Antigravity starts with its 162-token instruction file and, when called, reaches the notebooks through the installed skills, as Codex does (I did not take that count again after the inventory learned its skill folders). What it never reaches is Claude Code's memory.

**Readers.** Two pilots measured cheap reader models on the same files against a gold checked word for word: the best found 80% of the claims, with 3.2% of its quotes thrown away by the checker. Every reader, pack size and cost is in [docs/v2-measurements.md](docs/v2-measurements.md).

**What went wrong on the way, and what changed.**

- With 105 thousand tokens in one pack, the best reader found 41% of the claims. Halving the pack and adding one line to the instructions ("each list item is a claim") took it to 80%.
- The first reader wrote everything to one output file, so each batch rewrote the whole file, and one reply hit the model's 128 thousand-token output limit after six files. Readers now write one new file per batch of five source files.
- Of the first ten quotes the checker refused, nine only lacked the bold or backtick marks of the source. The checker now tries a second comparison without Markdown marks on both sides, reports the strict rate next to it, and still refuses a changed word, accent, capital or missing word.
- On the first real load, the queue found 1 of the 3 conflicts I already knew about. Two pairs never reached the judge (same meaning, different words; a revoked rule whose "✅ Rule" seal stayed on the line), and readings of one line by different platforms became separate claims. Five fixes later: 289 claims instead of 380, 58 pairs instead of 129, a queue of 37 items (1 blocking, 4 important, 32 can wait), and the 3 known conflicts in it, each with the right precedence rule. Not every copy of them, though: the pilot read 27 files, and older copies of one of the three, in other files and in the installed copies of the skills, were never read, so the queue cannot show them yet.
- Two readers do not pass: GPT-6 Luna and Gemini 4 Hydrogen low miss too much to extract claims, and Luna's invented quotes (5.6%, 3 of 54) are well above the 2% floor. The recommendation keeps them to file cards (type, date, summary, whether the file holds a decision), and a file whose card says it holds a decision goes back to a stronger reader.

**The graph.** One real load of the pilot's claims: five vaults in 14.6 seconds. A synthetic test of 3,000 claims loads in 23 seconds and the vault opens in 1.5 seconds. On the page, the real notebook of 519 nodes draws its first frame in 1.4 seconds. A synthetic graph of 10,000 nodes and 30,000 relationships draws in 0.3 seconds (median of three, headless Chrome), with 5.6 MB of data; in a visible tab the opening ends at 1.6 seconds, the slowest frame takes 21 ms and the tab holds 113 MB. The invented notebook (114 nodes) draws in 0.16 seconds.

**Memory consolidation.** 929 notes in 16 memory folders, frozen by hash first, with the originals untouched and the secrets folder never opened. The three counts close: 929 notes and 929 ledger lines; 620 with a node and 309 archived with their full text; 58,569 sentences, 0 missing. Routing: notebook A 270, B 194, global 104, C 47, D 5, and 308 I still have to place (287 of them from one platform whose notes carry no header). The largest memory's index uses 159 of the 200 lines and 17,186 of the 25,000 bytes its agent loads, and 212 of its 362 notes are not in it.

**The agent protocol.** On the 20 tasks of the first version's evaluation, `brief` handed over the relevant rule in 20 of 20, which proves little: all 32 rules fit in its 60 lines. `check-action` found the rule on the forbidden command in 10 of 18 and refused nothing it should not have. An incremental `sweep` over 4,000 files takes 0.6 seconds.

</details>

<details>
<summary>Which reader model to use</summary>

From the pilots:

| Agent you have | Reader | For |
|---|---|---|
| Claude Code | Claude Haiku 5.5, packs of about 50 thousand tokens | claims, one by one, in the files that set rules |
| Antigravity | Gemini 4 Hydrogen, medium | a second reading of those files (it rarely invents and gets the status right), and agendas |
| Codex | GPT-6 Luna | file cards only |

For any other model: `lastro bench` runs the invented notebook's gold on it and says whether it passes the floor (coverage 85%, invented quotes at most 2%, category and status 90%, conflicts found 85%). A reader needs a window larger than the pack plus its base, and room for its output in files of its own.

</details>

## Limits

> [!IMPORTANT]
> The reader numbers come from two pilots on 27 files, not from the whole corpus. The gold still waits for my review. The best reader found 80% of the claims, below the 85% floor. The full list is below.

<details>
<summary>Every limit of this version</summary>

- **The full reading had not run when this was written.** The reader numbers come from two pilots on the same 27 files, not from the whole corpus.
- **I have not reviewed the gold yet.** The second of two passes, by another model family, matched 169 of the first pass's 170 claims and gave the same verdict on 80 of 92 pairs; the 12 pairs where they differ and 17 that only I can settle are waiting for me.
- **Coverage below 85%.** The best reader found 80% of the gold's claims. A second reader and the retry packs close part of the gap; a claim no reader writes is not in the graph.
- **Answers are written by `apply`, one item at a time.** `lastro app` records the answer and can edit a note (only from the bytes you read, with a copy kept first); turning an approved item into a text change stays with `lastro apply`.
- **Notes inside source code and external apps rely on your agent, not a static parser.** `lastro scan` deterministically checks agent instruction files across folders and global home directories (`--global`), and `lastro init` detects `.md`, `.txt`, `.rst`, `.org`, `.adoc` and custom `--ext` formats; comments inside source code and external note exports are located by your own agent via `skills/lastro-find-notes/SKILL.md` and verified quote-for-quote by `lastro ingest` before entering a vault as drafts.
- **Nothing searches your whole disk.** `scan --global` only inspects known global agent folders (`~/.claude`, `~/.codex`, `~/.gemini`, `~/.agents`, `~/.cursor`, `~/.windsurf`), and `init` maps only the folder you name.
- **One notebook per map.** The map shows one vault at a time; `lastro app` switches between them.
- **Platform barriers.** Antigravity has no flag to start without its global instruction file and MCP tools, so its base is the largest. Codex needs its Windows sandbox setting passed by hand when the user configuration is ignored.
- **One Relate process per vault, and the engine is pinned** to `relate-db==1.4.0`. Three things measured on that version shaped the code. It does not accept YAML anchors in the ontology. It checks property types but not the two ends of a relationship, nor whether the relationship type was declared, so Lastro checks every link against the ontology before it writes. And a second process that opens a Markdown store while the first is saving makes the save fail, so one program owns each vault and agents never open it.

[docs/limits.md](docs/limits.md) has the limits of the first version.

</details>

## Where it started

The first version (27 to 28 November 2026) kept 32 hand-written rules about one workstation in `vault/`, tied to the incident behind each one. Its preregistered evaluation found no clear difference from a flat file (the intervals overlap), which is what led to this version. It still runs, and [docs/evaluation.md](docs/evaluation.md), [docs/architecture.md](docs/architecture.md) and [docs/lineage.md](docs/lineage.md) have the detail:

```
python -m lastro demo
python -m lastro eval --offline
```

## AI tools used

I built Lastro with AI coding assistants, mainly Claude Code (Anthropic). I chose the problem and the scope, set the rules the work follows and the points where it stops for my decision, and I decide what becomes public. Claude Code wrote most of the code, the tests and this documentation.

Models also appear as things being measured, and as tools of the measurement:

- **Readers measured:** Claude Haiku 5.5 and Claude Sonnet 5.5 (through Claude Code), GPT-6 Luna (through Codex CLI, OpenAI) and Gemini 4 Hydrogen at two levels (through Antigravity CLI, Google), all with my own subscriptions and no API key.
- **Judges of the suspect pairs:** Claude Haiku 5.5, then Claude Sonnet 5.5 for what was unsure.
- **The gold:** written in two independent passes, by Claude Opus 5.5 and by GPT-6.2 Sol, so the two would not make the same mistakes. It still waits for my review.
- **The invented notebook, its gold and its recorded answers** were written for this repository along with the code. The recorded answers were not produced by running a reader on the notebook.

Lastro itself needs no model for the inventory, the quote checker, the pairs, the precedence, the graph or the page. A model reads the packs and judges the pairs. [docs/ai-use.md](docs/ai-use.md) has the detail of both versions.

## About this submission

I built it for the Relate by Neo4j hackathon. The first commit is from 27 November 2026, and everything in the repository was written from that day on. What existed before: my own notes. The first version's rules were rewritten from them, and the second version was measured on them; they are not in the repository. Third-party software: [relate-db](https://pypi.org/project/relate-db/) 1.4.0 (Apache-2.0), the [MCP Python SDK](https://pypi.org/project/mcp/) 2.3.0 (MIT) for the optional servers, PyYAML and tiktoken for the optional audit extra, and pytest for the tests. I maintain it when time allows, with no promise of a schedule.

## License

MIT.
