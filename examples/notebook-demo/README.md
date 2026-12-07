# An invented notebook

Everything in this folder is made up. Ana is a freelance developer with two projects: **harvest-board**, shift booking for a community orchard, and **kiln-site**, the website and small shop of a ceramics workshop. Three coding agents (Claude Code, Codex and Antigravity) work for her and write notes for each other: instruction files, a constitution, a guide, agendas, research, an orchestrator skill and Claude's own memory.

After a few months those notes show the problems a real notebook shows after a year: a removed rule still copied where agents read it, replaced rules still cited, look-alike rules that are not conflicts, files no agent reaches, and rules one agent keeps that the others never see. This folder reproduces them with other words and other subjects, so Lastro can be shown and measured with no private data.

## Run it

```
python -m lastro demo-v2
```

The whole v2 flow on a temporary copy of this folder, with recorded answers in place of a model: no network, no key, no login. It takes a few seconds, prints 30 numbered checks that pass or fail, each with what it proves, and ends with the path of the graph page (`--out DIR` puts the page elsewhere, `--keep` keeps the vaults and every step's files, `--lang pt` writes the proposals, the reasons behind each weight and the page in Portuguese).

```
python -m lastro bench --outputs <folder> [--pairs <pairs.jsonl>]
```

Measures a reader model of your choice against the frozen gold of this notebook (see [The bench](#the-bench)).

## What is here

| Path | What it is |
|---|---|
| `workspace.yaml`, `profiles/` | The workspace and the map of each notebook (`lastro.yaml`). Written as JSON, which is valid YAML, so they load without PyYAML |
| `work/` | Ana's work folder: `CLAUDE.md` and `AGENTS.md`, `shared-rules/` (the global notebook), the orchestrator skill in `.claude/skills/` and `.agents/skills/`, and `studio/`, the notebook of both projects |
| `home/ana/.gemini/GEMINI.md` | Antigravity's instruction file, the only file it reads at every start |
| `agent-memory/` | Claude's memory: `MEMORY.md` and notes with `name`, `description` and `type` |
| `packs/` | The reading packs `lastro audit --plan --platforms claude` made for this notebook. Each `.txt` holds its own instructions |
| `recorded/` | What the readers and the judge would have written: `outputs/claude/<pack>/out-NNN.jsonl`, `pairs.jsonl`, and `planted.json`, the mistakes planted on purpose |
| `bench/` | The gold: `gold-claims.jsonl`, `gold-pairs.jsonl` and `manifest.json`, which freezes both by sha256 |

## What it reproduces

| | The pattern | Where |
|---|---|---|
| a | A rule removed by a dated decision in Ana's words, still copied in two files read at every start and in a memory note | `studio/constitution.md` line 18 removes it; it is still at `CLAUDE.md` line 12, `AGENTS.md` line 8 and `agent-memory/feedback-read-whole-agenda.md` line 6 |
| b | A replaced rule that is still cited | `studio/constitution.md` line 17 (deploys only through CI, 2026-11-20) against `studio/guide/working-with-agents.md` line 10 (`./deploy.sh` from a laptop) |
| c | A revoked rule that keeps the rule seal on another line | `studio/constitution.md` line 16 revokes answering client e-mails in Ana's name; the guide, line 6, still says "✅ Rule: agents answer kiln-site client e-mails on Ana's behalf" |
| d | Pairs that look like conflicts and only have different scopes | Friday deploys, allowed for harvest-board and never for kiln-site (constitution, lines 10 and 11); pnpm for every project, npm for harvest-board (`shared-rules/lessons.md` line 5, guide line 12) |
| e | Identical copies | The orchestrator skill, byte for byte, in two agents' folders; house rules word for word in `CLAUDE.md` and `AGENTS.md`; the same rule in other words in the guide and in Claude's memory |
| f | Files no agent reaches | `studio/ideas/offline-mode-sketch.md`; `studio/archive/2026-09-kickoff.md`, which holds a rule in force no agent reads; `agent-memory/project-orchard-logo.md`, a note that fell out of `MEMORY.md` |
| g | A visibility gap | Antigravity starts with `GEMINI.md` alone and reaches the studio notebook through the skill it shares with Codex, but nothing leads it to Claude's memory, to `CLAUDE.md` or to the shared rules: 17 claims in force never reach it, 4 of them kept only by Claude Code |

Also there: a memory note with Ana's newer words (the weekly review moved to Tuesday) that never reached the constitution; two laws that disagree (constitution line 7, guide line 7), where Lastro proposes nothing and Ana decides; states that went stale as newer ones arrived; and a `secrets/` folder the profile excludes, so it is never opened.

## The recorded answers

`recorded/outputs/` is a careful reading of every pack, written for this example rather than produced by running a model, so the demo runs anywhere. A few mistakes are planted on purpose, listed in `recorded/planted.json`: one quote the reader made up (the quote checker throws it away), one claim missed, two list items joined into one claim, one category and one status that differ from the gold, and one claim the gold leaves out. `recorded/pairs.jsonl` holds the judge's answers for the candidate pairs; in one of them the cheap level calls two Friday-deploy rules a conflict with low confidence, and the medium level answers "different scope".

## The bench

The gold was written for this notebook: 80 claims (58 in the files that set the rules, layer T1, and 22 in agendas, plans and loose notes, layer T2) and 18 labelled pairs. `manifest.json` freezes the gold and the notebook by sha256, and `lastro bench` refuses to run when a hash does not match.

To measure your own model:

1. Give it each `packs/claude/*.txt`, one at a time, in an empty folder, with a request like: "Read the pack and follow the instructions at its top. Write one new file per batch (`out-001.jsonl`, `out-002.jsonl`, ...). Open no other file."
2. Put its batch files in `<folder>/claude/<pack id>/` (or `<folder>/<pack id>/`). The folder name is the plan's slot; any model can fill it.
3. Run `python -m lastro bench --outputs <folder>`.
4. To score the verdicts as well, run `lastro pairs` and `lastro judge` on that reading, then pass `--pairs <judge folder>/pairs.jsonl`.

The bench checks every quote with `lastro verify` and reports: coverage of the gold (strict, one gold claim per reader claim, and counting the claims a reader joined), invented quotes, category and status against the gold, the gold pairs that reached the judge and, with `--pairs`, the verdicts and the conflicts found. It then says whether the reading passes the floor of the plan: coverage 85%, invented quotes at most 2%, category and status 90%, conflicts found 85%.

On the recorded answers it measures: coverage 77 of 80 (96.2%), 78 counting joined claims; 1 invented quote in 79; category and status 76 of 77; 17 of the 18 gold pairs reach the judge; 9 of 9 conflicts found. The misses are the planted ones.
