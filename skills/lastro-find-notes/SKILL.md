---
name: lastro-find-notes
description: >
  Guide a coding agent to locate a user's scattered rules, decisions and notes
  across any text format, external exports and source-code comments, offload
  large reading to a smaller model, ingest verified findings into Lastro as
  drafts without touching the user's files, and surface contradictions for the
  user to decide.
---

# Lastro: Find My Notes

Use this skill when the user wants to organize scattered rules, decisions, or notes into Lastro and surface contradictions without restructuring their project or burning their main agent's token quota.

Copy this folder into your agent's skills directory (for example `.claude/skills/lastro-find-notes/`, `.agents/skills/lastro-find-notes/`, or `.gemini/config/skills/lastro-find-notes/`) and invoke it inside the user's project.

## Core principles

- **Never scan the whole disk.** Stay strictly inside the folders the user names.
- **Never touch the user's files.** Do not move, rename, or edit notes or source code during discovery. Keep Lastro's vault and run files outside the project's tracked source tree (or in an ignored `.lastro/` folder) so Lastro adds zero weight to the repository.
- **Every finding must carry an exact quote.** Lastro checks every quote word for word against the file on disk (`lastro ingest`) and refuses anything paraphrased or invented.
- **Nothing takes effect on its own.** Every ingested finding enters Lastro as a `draft`. Only the user decides which side of a contradiction wins.

## Step 1 — Run the deterministic agent scan first (no model, no writes)

Before spending tokens reading files yourself, run Lastro's deterministic scan across the project (and the user's global agent instruction files if they agree):

```bash
python -m lastro scan <project-path> --global
```

This finds `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, skills, `.cursor/rules`, `.github/copilot-instructions.md`, and `.windsurfrules` (both in the project and under `~/.claude`, `~/.codex`, `~/.gemini`, `~/.agents`, `~/.cursor`, `~/.windsurf`), reports drifted copies and visibility gaps, and writes nothing into any scanned folder.

## Step 2 — Ask the user where and how they keep notes

Ask once, briefly, and respect every boundary the user sets:

1. **Folders & formats:** Besides Markdown (`.md`), do you keep rules or notes in `.txt`, `.rst`, `.org`, `.adoc`, `README`s, `docs/`, or another folder outside this repo?
2. **Notes inside code:** Should I also look through source-code comments (`TODO`, `NOTE`, `IMPORTANT`, `NEVER`, `ALWAYS`, `DECISION`, module headers) in specific source directories?
3. **External note apps:** Do you keep project decisions in an external tool (Obsidian, Notion, Apple Notes, Google Docs)? If so, only read what you export or point to explicitly.
4. **Off-limits paths:** Which folders must never be opened (secrets, `.env`, private client data, credentials)?

Do not start searching until the user answers.

## Step 3 — Map note folders and non-Markdown files into Lastro

For any folder that holds text notes (`.md`, `.txt`, `.rst`, `.org`, `.adoc`, or custom extensions):

```bash
python -m lastro init <notes-folder>
# Include a custom text extension if needed:
python -m lastro init <notes-folder> --ext .notes
```

`lastro init` inspects the folder without writing anything and proposes a `lastro.yaml` with `include` patterns for every note format found. Show the proposal to the user; only add `--write` after they confirm.

For single files that live outside the main notes folder (for example a shared guide or an exported note), list them under `extra:` in `lastro.yaml` instead of copying them:

```yaml
extra:
  - { path: ../shared/deploy-rules.txt, layer: law }
```

## Step 4 — Search for hidden notes and code comments (guided, lightweight)

Only inside the folders the user approved, and always skipping `.git`, `node_modules`, `.venv`, `dist`, `build`, `target`, `vendor`, and any off-limits folder:

1. **Loose non-Markdown notes:** Check `.txt`, `.rst`, `.org`, `.adoc`, `NOTES*`, `DECISIONS*`, `ADR*`, `RUNBOOK*`, and commented config headers.
2. **Code comments with rules or decisions:** Search source files (`*.py`, `*.ts`, `*.tsx`, `*.js`, `*.go`, `*.rs`, `*.java`, `*.sh`, etc.) for comment markers that carry operational constraints or architectural decisions:
   - `NEVER`, `ALWAYS`, `DO NOT`, `MUST`, `WARNING`, `IMPORTANT`, `RULE`, `DECISION`, `NOTE:`, `TODO:`, `FIXME:`, `HACK:`, `DEPRECATED`
   - Ignore routine implementation comments (`# increment counter`) and keep only lines that tell an agent or developer what must or must not be done, or why a choice was made.

## Step 5 — Offload large reads to a smaller model

If the files you found total more than ~50,000 tokens (or dozens of files), **do not read them all in the main agent's context**:

- For full note folders, run the standard reading-pack flow (`lastro inventory` + `lastro audit --plan`) and hand the packs to a cheaper reader model (see the benchmarked reader table in Lastro's README, or test a model with `lastro bench`).
- For code-comment batches, split the matching files into small chunks and delegate extraction to a smaller/cheaper subagent model that outputs the JSONL format below.
- Let the user choose which smaller model to use.

## Step 6 — Emit verified JSONL and ingest into Lastro

Write one JSON object per line to a temporary file outside the repository (for example `<temp>/findings.jsonl`):

```json
{"path": "src/deploy.py", "line_start": 14, "line_end": 14, "quote": "# NEVER run deploy.sh from a laptop; deploys go through CI only.", "statement": "Deploys go only through CI, never from a laptop.", "category": "rule", "authority": "agent_note", "subject": "deploy", "agent": "claude-code"}
{"path": "notes/release.txt", "line_start": 7, "line_end": 8, "quote": "Release tags are created after CI passes on main, never before.", "statement": "Create release tags only after CI passes on main.", "category": "rule", "authority": "owner_approved", "subject": "release", "date": "2026-11-20", "agent": "claude-code"}
```

Rules for every line:
- `path`: path relative to `--root` (or absolute path for an external file).
- `line_start` / `line_end`: 1-based line numbers in that file.
- `quote`: **exact verbatim text** from those lines. At least 8 words, or the full sentence/comment line if shorter. Never paraphrase.
- `statement`: one clear sentence (at most 400 characters) in the same language as the source.
- `category`: `rule`, `decision`, `state`, or `memory`.
- `authority`: `owner_quote` (owner's own quoted words), `owner_approved`, or `agent_note`.
- Optional fields: `subject` (short lowercase slug), `date` (`YYYY-MM-DD`), `projects`, `tools`, `task_kinds`, `title`, `agent`.

First run a **dry run** to verify every quote against disk and preview potential contradictions:

```bash
python -m lastro ingest --workspace <workspace.yaml> --from <temp>/findings.jsonl --root <project-path> --dry-run
```

If any line is refused with `[invented]`, inspect the real file and fix the quote (or drop the finding if it was not really stated). Never guess.

Once clean, ingest as drafts:

```bash
python -m lastro ingest --workspace <workspace.yaml> --from <temp>/findings.jsonl --root <project-path>
```

## Step 7 — Surface contradictions for the user to decide

After ingesting:

1. Show the user every `related` match reported by `lastro ingest` — quote both sides with file and line so they can immediately see where a code comment or loose note disagrees with a rule already in Lastro.
2. Offer to run `lastro audit-review --workspace <workspace.yaml> --agent <your-agent>` to review newly surfaced suspect pairs, or open `lastro app --workspace <workspace.yaml>` so the user can decide visually card by card.
3. Remind the user that **nothing was changed in their project files and no draft is in force yet**. Only after they approve decisions in Lastro (`lastro decide` / `lastro app`) can `lastro apply` propose diffs to update stale files.
