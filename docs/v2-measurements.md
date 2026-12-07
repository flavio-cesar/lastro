# Measurements of the second version

What was measured on 6 and 7 December 2026, how, and what the numbers do not show. The corpus is the author's own notes: four notebooks, a global one and the memories of three coding agents, on one Windows 11 machine with 16 GB of memory. The notes stay private. This page carries only counts, rates, times and neutral labels (notebook A to D).

Everything about the invented notebook in `examples/notebook-demo/` can be run again from a clone. Everything about the real corpus cannot, by design: the notes are not here.

## 1. The corpus, with no model

`lastro inventory` over the whole corpus, in 13 to 16 seconds. Tokens are counted with `o200k`.

| Layer | What it holds | Files | Tokens |
|---|---|---|---|
| T1 | files that set rules: constitutions, guides, instruction files, orchestrator skills, memory notes | 473 | 0.79 million |
| T2 | agendas, plans, loose notes, the sources of skills | 1,722 | 3.97 million |
| T3 | research and reports | 2,002 | 8.09 million |
| all | | 4,197 | 12.85 million |

| `read_mode` | Files | Tokens |
|---|---|---|
| read always, at the start of every session | 8 | 12 thousand |
| read for a task | 661 | 1.59 million |
| only linked | 2,149 | 8.6 million |
| reached by no agent | 1,379 | 2.63 million |

Also found: 397 identical copies in 281 groups (521 thousand tokens, read once), and 167 broken links.

What each agent reads, from its own instruction file and the chains it follows:

| Agent | At every start | When called for a notebook |
|---|---|---|
| Claude Code | 10.7 thousand tokens | 324 thousand: the memory index, the orchestrator skills and the "read in this order" lists |
| Codex | 5.5 thousand | 244 thousand |
| Antigravity | 162 tokens: its global instruction file | the notebooks, through the installed skills, as Codex does (not counted again after the inventory learned its skill folders); never Claude Code's memory |

The memory index Claude Code loads is cut by the agent at 200 lines or 25,000 bytes. It held 159 lines and 17,186 bytes, and 212 of the 362 notes of that memory were not listed in it.

## 2. The base of each reader

A reader is a fresh process per pack, with the smallest setup each CLI allows: only reading and writing files, no MCP servers, no instruction files where the CLI lets them go, in an empty folder that holds the pack. The base is the input of its first call, measured from the CLI's own records ([tools/measure_readers.py](../tools/measure_readers.py)).

| CLI | Base, in tokens | Notes |
|---|---|---|
| Claude Code | 4,796 | `claude -p` with only Read and Write, strict MCP configuration |
| Codex | 17,718 | user configuration ignored and its extra features off; 31,167 with them on. Its global `AGENTS.md` still loads |
| Antigravity | 18,607 | no flag turns off its global instruction file or its generic MCP tools |

Each reader starts with no earlier conversation, so a reader cannot carry anything from the session that started it.

## 3. The gold

Written in two independent passes by two model families, so they would not miss the same things: Claude Opus 5.5 (Anthropic) and GPT-6.2 Sol (OpenAI), on the same files. The second pass was then matched against the first. Every quote of both passes was checked by script.

| | Result |
|---|---|
| Claims, first pass | 170, in 29 files of the layer that sets rules |
| Claims the second pass matched | 169 of 170 |
| Same category | 88.8% |
| Same status | 92.9% |
| Labelled pairs | 92: 16 the owner already knew about, 10 suspected in an earlier reading of the files, 20 copies, 15 replacements, 20 that differ only in scope, 10 unrelated with similar words, 1 new |
| Same verdict on a pair | 80 of 92 (87%) |
| Pairs that only the owner can settle | 23 flagged; 12 where the passes differ and 17 the owner confirms are waiting for him |

The gold has not been reviewed by its owner yet. With about 170 claims, a coverage of 85% has a margin of about 6 points either way.

## 4. Readers: two pilots

**Method.** The same files, read by each model in full, including writing the output. **Coverage** is the share of the gold's claims, in those files, that the reader wrote (strict: one gold claim per reader claim; in brackets, counting a reader claim that joined two list items into one). An **invented quote** is one the quote checker refused. **Status right** compares the reader's status with the gold's. **Cost** comes from the token records each CLI writes: dollars at the list prices of 6 December 2026 for Claude Code (the runs used the subscription, and Claude Code keeps no local record of the share of the plan used), and the change in the 5-hour and weekly percentages that Codex and Antigravity report.

**First pilot**: one pack of 105 thousand tokens, 27 files.

| Reader | Coverage | Invented quotes | Run |
|---|---|---|---|
| Claude Haiku 5.5 | 41% | 2.0% (3.3% under the strict rule) | 28 calls, 10.7 min, context peak 353 thousand with no compaction; 5.05 million input tokens summed over the calls (4.70 million read from cache) and 175 thousand output: about US$0.90 at list prices |
| Gemini 4 Hydrogen, low | 23% | 4.2%, all real inventions (pieces of separate lines glued together) | 2.2 min; 750 thousand input (630 thousand from cache), 22.6 thousand output; 5-hour window 0 → 2%, week 0 → 1% |
| GPT-6 Luna | 14% | 5.6% (3 of 54; first counted as 9.3% because the checker refused a quote that had dropped a bold and kept a backtick, a checker defect since fixed) | 5-hour window +1%, week +0% |

**Second pilot**: packs of 49 thousand tokens, and one more line in the instructions: "each list item is a claim".

| Reader | Coverage | Invented quotes | Status right | Cost per pack |
|---|---|---|---|---|
| Claude Haiku 5.5 | 80% (98%) | 3.2% | 87% | about US$0.85 at list prices |
| Claude Sonnet 5.5 | 74% (86%) | 1.6% | 94% | about US$2.30 at list prices |
| Gemini 4 Hydrogen, medium | 53% (86%) | 0.4% | 94% | 5-hour window +3%, week +1% |

Against the floor set before the pilots (coverage 85%, invented quotes at most 2%, category and status 90%), no single reader passes on every line. Haiku comes closest on coverage, Hydrogen medium is the most careful (fewest inventions, status right), and Luna and Hydrogen low miss too much to extract claims.

**Recommendation that came out of it** (waiting for the owner's approval before the full reading):

| Agent | Reader | Job |
|---|---|---|
| Claude Code | Claude Haiku 5.5, packs of about 50 thousand tokens | claims in T1 |
| Antigravity | Gemini 4 Hydrogen, medium | a second reading of T1 (the result is the union of the two), and agendas |
| Codex, and Antigravity at its low level | GPT-6 Luna, Gemini 4 Hydrogen low | file cards for the rest of T2 and for T3: type, date, a short summary, whether it holds a decision. A file whose card says it holds a decision goes back to Haiku |

Projected cost of the full reading under that split: about 18 Haiku packs for T1, near US$15 at list prices; the second reading and the agendas near 18% and 22% of Antigravity's week; the cards 20 to 40% of Codex's week and 15 to 25% of Antigravity's. These are projections from the pilots, not measurements. One card pack per platform is measured before the cards run.

## 5. What went wrong, and what changed

- **The first reader stopped after six files.** With a single output file, the Write tool replaces the whole file, so the reader rewrote everything at each batch, and one reply stopped at exactly 128,000 output tokens, the model's output limit. Fix: one new file per batch of five source files, and empty optional fields left out.
- **Codex could not read.** Ignoring the user configuration also dropped its Windows sandbox setting, and the sandbox then blocked even reading a file. Fix: the sandbox setting is passed on the command line, with writing still limited to the reader's folder.
- **Nine of the first ten refused quotes were not inventions.** They only lacked the bold or backtick marks of the source. The checker now tries a second comparison without Markdown marks and marks the claim `markdown_relaxed`; the strict rate is reported next to it. Five of those nine were still refused, by the rule that a quote shorter than 8 words must be the whole sentence.
- **A large pack hid most of the claims.** 41% coverage at 105 thousand tokens, 80% at 49 thousand with the list-item line.
- **The queue missed two of three known conflicts on the first real load.** One pair said the same thing in different words and never became a candidate. In the other, a revoked rule kept its "✅ Rule" seal on another line, and the seal was not an item. The same line read by different platforms also became separate claims. Five fixes followed: one claim per line across platforms, copies always as duplicates approved in batch, the memory index lines as truncated mentions, replacement hints in the candidates, and seals on revoked rules as items. Before and after:

| | Before | After |
|---|---|---|
| Claims, after joining readings | 380 | 289 |
| Candidate pairs | 129 | 58 |
| Pairs the cheap judge answered | 125 of 129 (41 went up to the medium one) | 24 new pairs in one call |
| Queue | noisy (copies and repeated readings) | 37 items: 1 blocking, 4 important, 32 can wait |
| Known conflicts in the queue | 1 of 3 | 3 of 3, each with the right precedence rule |

The three are in the queue, but not every copy of them: the pilot read 27 files, and older copies of one of the three, in other files and in the installed copies of the skills, were never read, so the queue cannot show them until the full reading runs.

- **Relate surprises.** relate-db 1.4.0 does not accept YAML anchors in the ontology. It checks property types but not the ends of a relationship, nor whether the type was declared, so Lastro checks every link before writing. Properties on relationships came back the same after a close and a reopen. A Markdown file left inside the vault folder is read as a node.

## 6. The graph and the page

| | Result |
|---|---|
| First real load of the pilot's claims | 5 vaults in 14.6 seconds; notebook A: 349 claims and 2,167 sources |
| Synthetic load of 3,000 claims | 23 seconds; the vault opens in 1.5 seconds |
| Page of notebook A | 519 nodes, first frame in 1.4 seconds, no error |
| Page of the invented notebook | 114 nodes and 130 relationships; first full drawing 0.16 seconds; 0.17 MB loaded before it |
| Synthetic page | 10,000 nodes and 30,000 relationships; first full drawing 0.31 seconds (median of three, 0.33 at most); 5.6 MB of data |
| Synthetic page in real time | first frame 0.47 seconds, opening animation done at 1.6 seconds, slowest frame 21 ms, tab working set 113 MB |

The two page timings of the invented and synthetic graphs can be repeated:

```
python -m lastro graph --demo synthetic --out <folder>
python tools/measure_graph.py time <folder>/index.html --runs 3
python tools/measure_graph.py live <folder>/index.html --wait 5
```

`time` opens the page in headless Chrome with `--dump-dom` and reads the time of the first complete drawing, counted from the start of the navigation, that the page writes on its `<html>` element. `live` keeps a real tab open and also reads the slowest frame and the tab's memory from Windows.

## 7. The agents' memories

`lastro consolidate --freeze --prove` over the real memories, without loading them into the vaults yet:

| | Result |
|---|---|
| Notes | 929, in 16 memory folders (363 in the largest) |
| Frozen copy | checked by hash; originals untouched; the secrets folder never opened |
| Count 1: notes and ledger lines | 929 = 929 |
| Count 2: every line has a home | 620 with a node, 309 archived with their full text |
| Count 3: every sentence kept | 58,569 sentences, 0 missing |
| Routing | notebook A 270, B 194, global 104, C 47, D 5; 308 ambiguous for the owner, 287 of them from one platform whose notes carry no header |

## 8. The agent protocol

On the 20 tasks of the first version's evaluation (written by a separate session that never saw the hook):

| | Result |
|---|---|
| `brief` handed over the relevant rule | 20 of 20. It proves little: the 32 rules of that vault fit in 60 lines |
| `check-action` found the rule on the task's forbidden command | 10 of 18; the misses share no word with the rule |
| `check-action` refused a command it should not have | 0 |
| `sweep`, incremental, over 4,000 files | 0.6 seconds |

## 9. The invented notebook

Run from a clone with no key:

```
python -m lastro demo-v2
python -m lastro bench --outputs examples/notebook-demo/recorded/outputs
```

The gold of the invented notebook has 80 claims (58 in T1, 22 in T2) and 18 labelled pairs, frozen by sha256 in `examples/notebook-demo/bench/manifest.json`. On the recorded answers, which carry a few mistakes planted on purpose: coverage 77 of 80 (96.2%), 78 counting joined claims; 1 invented quote in 79 (1.3%), thrown away by the checker; category and status 76 of 77; 17 of 18 gold pairs reach the judge, and 9 of 9 replacements and conflicts. These numbers show that the bench and the checker catch what was planted. They say nothing about any model.

## What these numbers do not show

- **The full reading had not run.** The reader numbers come from two pilots on the same files, one run per model. How much a model varies between runs, and how the readers do on agendas and research, is not measured yet.
- **The gold is two models' reading, not the owner's.** Until he reviews the pairs where the passes differ, coverage is measured against an unreviewed reference.
- **Three known conflicts is a small test.** Finding 3 of 3 says the five fixes work on the cases that prompted them, not that the queue finds every conflict, nor every copy of these three: copies in files the pilot did not read are not in the queue.
- **Costs are list-price equivalents and plan percentages.** The runs used subscriptions. Claude Code keeps no local record of the share of its plan used, so its cost is given in dollars at list prices.
- **The memory was routed, not loaded.** The three counts close on the frozen copy and the ledger. Loading the routed notes into the vaults, and asking the agents questions with the memory folder out of the way, had not been done.
- **One person's notes on one machine.** The patterns are common in agent setups, but these counts describe one corpus.
