# How the second version is put together

The first version kept one person's corrections as rules ([architecture.md](architecture.md)). The second reads everything the agents already wrote, in the notebooks and in their own memories, and turns it into one graph per notebook. Most of the work is plain code. A model does two jobs: it reads the packs and it judges the suspect pairs.

```
THE NOTES (never written by Lastro)            LASTRO                                          WHO READS
notebooks, global rules, agent memories ──▶ inventory ──▶ packs ──▶ reader model (the person's)
                                             (no model)               │ claims with file, lines, quote
                                                                      ▼
                                             verify: quotes, ledger, decision marks (no model)
                                                                      ▼
                                             pairs (no model) ──▶ judge: cheap, then medium
                                                                      ▼
                                             resolve: priority + precedence ──▶ the queue (proposals only)
                                                                      ▼
                                             load-graph: one Relate vault per notebook ──▶ BRIEF.md ─────▶ agents
                                                                      │                    MCP server ───▶ agents
                                                                      ▼                    check-action ─▶ agents
                                             export-graph ──▶ graph page (a folder) ───────────────────▶ the person
```

## Words

| Word | What it is |
|---|---|
| notebook | the folder of notes of one project, which the agents read and write |
| global notebook | the rules that hold for every project on the machine: the instruction files and shared lessons |
| agent memory | what each agent writes down on its own, outside the notebook |
| profile | `lastro.yaml`: which folder of a notebook is law, state, log, plan or research, the reading order, the decision marks and the date formats |
| workspace | `workspace.yaml`: the notebooks, the global one, the agent memories and where each vault goes |
| vault | the Relate store of one notebook, in its own folder |
| ledger | a table that proves what became of every file and every memory note |
| claim | a rule, decision, state or memory read from a file, with its exact quote |

## 1. Inventory, with no model

`lastro inventory` walks every root of the workspace and writes one line per file: path, sha256, tokens (`o200k` when tiktoken is installed, an estimate otherwise), layer, kind, links and the copies it has. Files a profile excludes (a secrets folder, third-party data, binaries) get a line with the reason and are never opened.

Layers decide how a file is read. **T1** holds the files that set rules (constitutions, guides, instruction files, orchestrator skills, memory notes): read claim by claim. **T2** holds agendas, plans and loose notes. **T3** holds research and reports, which only get a file card.

The reading chain of each agent comes from its own instruction file, the "read in this order" lists, the memory index and the skills it loads. Every file gets a `read_mode`:

| `read_mode` | Meaning |
|---|---|
| `always` | in the chain an agent loads at the start of every session |
| `on_task` | a skill or an instruction sends the agent there for a task |
| `on_demand` | only a link leads there |
| `unreached` | no instruction, skill, index or link leads there |

Identical copies are read once and counted as mentions.

## 2. Packs

`lastro audit --plan` cuts the files into packs, one text file each, with the instructions at the top and every line numbered. No model is called. The budget of a pack is

```
pack = target - base of the reader - instructions - output reserve
```

all in the platform's own tokens. The base is measured: a fresh reader process with the smallest setup the CLI allows. The hard limit is 600 thousand tokens or 90% of the model's window, whichever is smaller, far from the point where an agent compacts its context. The pilots then moved the working size down to about 50 thousand tokens for claim extraction ([v2-measurements.md](v2-measurements.md)).

Rules that keep a reading honest:

- A file is never cut, unless it is larger than a pack. Then it is split at section headings, with the heading path repeated and the part marked.
- Packs group what belongs together: same notebook, same layer, same folder, agendas in date order.
- Reading is local, comparing is global. A reader never needs to see the whole corpus: conflicts between packs are found later, by code.
- Output goes to a new file per batch of five source files (`out-001.jsonl`, `out-002.jsonl`...). A reader that dies starts again from the last batch, and no single reply comes near the model's output limit.
- After each run the log is checked. A context above the hard limit, or any sign of compaction, discards that pack's output and splits it.
- One external agent process at a time, because the machine has 16 GB.

## 3. The quote checker, with no model

`lastro verify` checks every line a reader wrote:

- **Format.** Every record follows the contract in `src/lastro/schema/contracts.py`. A broken line is counted and listed, never repaired by guessing.
- **Quotes.** A claim carries an exact quote of 8 words or more, or the whole sentence when it is shorter. The checker looks for it, word for word, in the lines it names, ignoring only spaces and the kind of quote marks. When that fails it tries once more without Markdown marks (`**`, `__`, backticks, `*italics*`) on both sides; a claim that passes this way is marked `markdown_relaxed` and the summary shows the strict rate next to it. A changed word, accent, capital or a missing word is refused. A refused quote throws the claim away and counts as invented.
- **The ledger.** Every file of every pack has to come back with a card. A missing card puts the file in a retry pack.
- **Decision marks.** The owner's own marks ("Decision", "REVOKED", "✅ Rule", a dated line, the profile's list) are found by code across the whole corpus. A mark with no claim in its section goes to the retry list.

## 4. Pairs and the judge

`lastro pairs` first joins the readings: the same line read by two platforms becomes one claim, and the claim id ignores Markdown marks so two readers land on the same node. Then it looks for pairs worth judging, inside each notebook and between each notebook and the global one, never between two notebooks:

| Why a pair becomes a candidate | |
|---|---|
| same quote in two files | a copy right away, never sent to a judge |
| same subject | both claims name the same subject |
| shared scope | same project, tool or kind of task, and a quarter of their content words in common |
| words | half of their content words in common |
| status | one is out of force and the other in force, on the same subject |
| hint | one says it replaces or revokes something, and the other mentions what it names, however few words they share |

Two states are never a pair: a newer state wins alone. A line of an agent's memory index only sums up a note, so it becomes a truncated mention of that note, not a claim of its own.

`lastro judge` sends the candidates in batches to a cheap model, which answers one verdict per pair: `copy`, `supersedes`, `conflicts`, `different_scope` or `unrelated`, with its confidence and a reason. A pair goes up to a medium model when the cheap answer has low confidence, when no valid answer came back, or when the verdict would take a rule out of force. `--dry-run` writes the requests and calls nothing. Inside a session, `audit_review` hands an agent a few new pairs at a time instead.

## 5. The queue

`lastro resolve` turns every judged pair into an item, or into nothing: `different_scope` and `unrelated` are not decisions. Each item gets a priority and a proposal. Nothing is decided here: every item starts open, and only a person changes that.

| Priority | What lands there |
|---|---|
| blocking | a live disagreement about a public or irreversible action (publishing, git, a message to a client, money, deleting); or two claims in force, both law or decision, both read always, that contradict each other |
| important | a replaced claim still read always, or still read as in force for a task; a newer memory in the owner's words over a law; a live conflict in a file agents read |
| can wait | copies (approved in batch, with the list in view), undated notes, what no agent reads often |

The proposal comes from precedence, never from weight. The first rule that applies wins:

1. A dated revocation or replacement in the owner's words wins.
2. The owner's words win over an agent's note.
3. Law wins over decision, state and memory. But when the lower claim is newer and has the owner's words, the proposal is to update the law.
4. Two laws: no proposal. The person decides.
5. Same level: the newer date wins.
6. Dated wins over undated, marked for checking.
7. Anything left is a tie, and the person decides.

A replacement the notebook already writes down stays visible as an item that can wait, with a proposal that says there is nothing to change. A "✅ Rule" seal left on a line whose rule was revoked becomes an item of its own.

## 6. The graph

`lastro load-graph` writes each notebook into its own vault, in one transaction per vault: a notebook lands whole or not at all. The ontology is [src/lastro/schema/ontology-v2.yaml](../src/lastro/schema/ontology-v2.yaml), copied into every new vault. The first version's `vault/` and its ontology stay as they were, frozen for their evaluation.

| Label | What it is |
|---|---|
| `Rule`, `Decision`, `State`, `Memory` | claims, with `authority` (owner_quote, owner_approved, agent_note), `status`, `weight` and `weight_why` |
| `Source` | a file: path, sha256, layer, tokens, `read_mode`, daily or heavy |
| `Reference` | a research note or report, with its card |
| `Resolution` | a queue item: kind, priority, proposal, precedence rule, status, who decided, when and why |
| `Agent` | Claude Code, Codex, Antigravity |
| `Project`, `Tool`, `TaskKind` | scope |
| `Incident`, `Anchor`, `Family` | from the first version |

| Relationship | From → to | What it carries |
|---|---|---|
| `MENTIONED_IN` | claim → Source | lines, quote, `copy_state` (current, stale, divergent, truncated) |
| `LOADS` | Agent → Source | order and mode: the reading chain |
| `SUPERSEDES` | claim → claim | the claim it replaced |
| `CONFLICTS_WITH` | claim → claim | a disagreement; its state lives in the Resolution |
| `ABOUT` | Resolution → claims | the two sides of an item |
| `APPLIES_TO` | claim → Project, Tool, TaskKind | the scope that keeps look-alikes apart |
| `DERIVES_FROM` | Decision → Source | where a decision was made |
| `CITES`, `NEXT_READ` | Source → Source | links, and the "read in this order" chain |
| `SUMMARIZED_IN`, `FROM_SOURCE` | Reference → Source | the skill that already sums up a research note, and its file |
| `BORN_FROM`, `ANCHORED_ON`, `IN_FAMILY` | Rule → Incident, Anchor, Family | from the first version |

**Weight** is a small sum, always shown with its reason: law 5, decision 4, state 3, memory 2, a rule only mentioned in a log or plan 1, reference 0; read always +2, read for a task +1; up to +2 for the number of mentions (logarithmic); +1 when a person said it or approved it in the last 90 days. It orders what an agent sees first. It never decides a conflict.

The rules that hold everywhere live in the global notebook and are copied into each vault, marked as global, from one source by hash. A conflict between a notebook rule and a global one shows up in the notebook's vault.

Relate 1.4.0 checks property types but not the two ends of a relationship, nor whether its type was declared. So `lastro.schema.check_link` checks every link against the ontology before a write, and a test warns if Relate's behaviour changes. YAML anchors are not accepted in the ontology, so the four `MENTIONED_IN` declarations are written out in full. Relate also reads any Markdown file inside the vault folder as a node: `BRIEF.md` is written with the header Relate expects.

One program owns each vault and closes it after every operation, because a second process that opens a Markdown store while the first is saving makes the save fail ([coexistence-test.md](coexistence-test.md)). Agents never open a vault: they read `BRIEF.md`, call the command line or talk to the MCP server.

## 7. The graph page

`lastro export-graph` writes the `graph-data` contract, version 1: a skeleton (id, type, position, size, weight, flags, group) and one detail file per group (quote, file and line, history, queue entries). `lastro graph` writes the page around it. The page never talks to Relate; it reads the contract. Changing a query does not touch the page, and changing the page does not touch a query.

- **A folder that opens from disk.** `index.html`, one script, one stylesheet and the data as `.js` files loaded by `<script>`. No server, no build step, no CDN and no modules, because a browser blocks those on a page opened from disk. Opened from disk the page never asks the network: the script's one `fetch` asks the Lastro app for the person's own agent logos ([agent-logos.md](agent-logos.md)), and runs only when the app serves the map over http.
- **Canvas 2D, drawn by its own code.** No SVG, which slows down past a thousand or two elements, and no library to keep up to date.
- **A layout with meaning, without physics.** The notebook is an orb in the centre and each subject is one community around it; inside a community the heaviest note sits in the middle and the others follow by weight, with the subject's files on the outside (`src/lastro/graphview/layout.py`). The same input draws the same map, so today's page can be compared with last week's.
- **Small at the start.** The files that set rules, grouped by kind. Research shows as one block that opens on demand. Details load on click.
- **Reading it.** Each colour is one subject. Rules are drawn as seals; bigger and brighter means it weighs more; an outline means always read; a red ring blocks you and an amber ring is important, and both wait for a decision; faded means it no longer holds. When a question shows the links, a red line means two notes disagree and a dashed one means replaced. Files and agents stay hidden until a question or a click needs them.
- **The queue is read-only on the page.** Answers are given in `lastro app` (below) or with `lastro decide`.

The page writes its own timings on the `<html>` element, and `tools/measure_graph.py` reads them in a headless Chrome with a throwaway profile.

## 8. The agents' memories

`lastro consolidate` takes every note of every agent memory into the notebooks without losing a sentence:

1. **A frozen copy** of every memory folder, checked by hash. The original is never written.
2. **A ledger**, one line per note: path, hash, kind, destination notebook, destination node, and what became of it (mapped, copy of another, replaced, stale state, archived).
3. **Routing**: by name and frontmatter first, then a reader; what stays ambiguous goes to the person.
4. **Classification**: a feedback note becomes a Rule, a project note a State or Decision, a reference a Reference, a note about the user a Memory.
5. **Reconciliation**: the same as the notebook becomes a mention; newer than the notebook and in the owner's words becomes a proposal to update the notebook; a contradiction goes to the queue.
6. **The full text kept**: every node carries the text of its source. The memory index the agent loads becomes a Source read always, and each of its lines a truncated mention of its note, so the graph shows how close the index is to the cut its agent applies.

Three counts have to close: notes at the source equal lines in the ledger; every line has a node, or is archived with its text; and every sentence of every note appears, word for word, in the text kept at its destination.

## 9. How agents read and write

- **`BRIEF.md`** in each vault: what holds, by weight, and what blocks. Rewritten at every write. Any agent can read it, with or without MCP.
- **A managed block** of five lines at most in `CLAUDE.md`, `AGENTS.md` and `GEMINI.md`, between `<!-- lastro:begin -->` and `<!-- lastro:end -->`: the path of `BRIEF.md` and the protocol. `install-block` shows the diff and writes only with `--write`; `uninstall-block` gives back the exact bytes the file had.
- **`check-action`** before a step that is hard to undo: the claims in force about it and any blocking item it touches. Exit code 3 means stop and ask.
- **`capture`**: an agent proposes a note, which lands as a draft linked to what exists and never holds on its own.
- **`timeline`**: the history of one claim.
- **`sweep`**: an incremental pass by hash at the start of a session, which says how many files changed and how many touch a claim in force.
- **The MCP server** (`lastro agent-serve`) offers `brief`, `check`, `capture`, `audit_review` and `timeline` to the three agents, and the v2 hook runs `brief` when a session starts and `check-action` before a shell command.

## 10. The app

`lastro app` serves three screens from `src/lastro/app/` on 127.0.0.1, with the standard library only: Decisions (the queue as cards),
Reader (the notes, rendered, with what Lastro knows about each line) and Map (the graph above, mounted with `mountGraph(..., {embedded: true})` and fed by the API). They link to each other
by address: `#/decisoes?i=<item>`, `#/leitor?f=<notebook>/<path>&l=<line>`, `#/mapa?nb=<notebook>&n=<node>`.

- **Nobody loses their place.** A file under a sentence opens the note in a drawer beside the decision (the same drawer the Map uses: read, edit with a diff, save from the sha256 read). Each screen is mounted once and kept, so going to another tab and back finds the same scroll, filter, open note and focused node. The trail shows only when there is depth (a tab, a context, the thing open), and each step goes back to its level.
- **One log.** An answer goes through `lastro.decide.record.decide`, the code of `lastro decide`: the `Resolution` node and the decisions log beside the vault. There is no second format.
- **Options.** A queue item may carry `options` (`resolution.options` in the contract): a label per answer, written for the case, each mapped to one answer of `decide`. Without them, each kind of item has its own defaults. An answer `decide` would refuse is never offered.
- **The boundary.** A file is named as the graph names it (`<notebook>/<path>`). No `..`, no absolute path, nothing a link takes out of its notebook, nothing a profile excludes. Only notebook files are written (never an agent's own memory), only from the sha256 the screen read, after a copy of the old bytes beside the vaults.
- **The guard.** The host must be 127.0.0.1 or localhost; every API call carries a session token that only the opening address holds; a foreign `Origin` or a cross-site request is refused. `--read-only` decides nothing and writes nothing.
- **The front.** ES modules with no build and no network; Markdown is rendered by a small parser that only creates nodes, so a `<script>` in a note shows as text. Colours, fonts and icons come from `src/lastro/brand/`.

## What this version does not do

- It does not write a decision by itself. The queue proposes; the person answers in `lastro app` or with `lastro decide`, and `lastro apply` shows the change as a diff and writes it only with `--write`, one git commit per item.
- The map shows one notebook at a time.
- It never compares one notebook with another. Only the global rules cross.
- It reads Markdown. The binary summaries some agents keep are listed as a limit, not read.
