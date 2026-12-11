# lastro scan: your own project in one minute

`lastro scan` reads the instruction files your coding agents load (CLAUDE.md, AGENTS.md, GEMINI.md, `.claude/` skills and commands, `.agents/`, `.gemini/`, `.cursor/rules`, `.cursorrules`, `.github/copilot-instructions.md`, `.windsurfrules`) across one or more project folders — and optionally your global agent folders in `~/` with `--global` — loads them into a temporary Relate store and asks it, in Cypher: what each agent reads and in which order, which copies of a file drifted apart, which rules one agent reads and another never does, and which rules look alike but say different things. No model, no key, no network.

```
lastro scan [PATH ...] [--global] [--home DIR] [--json] [--out DIR] [--app]
```

**Nothing is written in any scanned folder.** The store and every step's files go to a new temporary folder, or to `--out DIR` (refused when it is inside any scanned folder or global agent directory); tests hash every file before and after. With `--global`, Lastro inspects only the known global agent instruction paths (`~/.claude/CLAUDE.md`, `~/.claude/skills/`, `~/.codex/AGENTS.md`, `~/.codex/skills/`, `~/.gemini/GEMINI.md`, `~/.gemini/antigravity/`, `~/.gemini/config/skills/`, `~/.agents/skills/`, `~/.cursor/rules/`, `~/.windsurf/rules/`) — never the rest of your home folder or private memories — and displays them with `~/` so your system username never appears in reports. `--app` opens `lastro app --read-only` on the result: the map and the reader of your project. It exits 0 even when it finds problems. It never enters `.git`, `node_modules`, virtual envs, build output or folders your `.gitignore` names. On a large repository it reads the 120 instruction files nearest the top, follows 80 linked notes (`.md`, `.mdc`, `.txt`, `.rst`, `.org`, `.adoc`) and loads 500 rules, and says so in a note under the summary (a monorepo with 600 agent files takes about 17 s).

A rule is one list item or paragraph (a sentence wrapped over two lines stays one rule). The same words in several files are one rule in the store. Suspected conflicts come from the candidate finder of `lastro pairs`, never count a pair twice through an identical copy, skip index lines ("file-name: what it holds") and are never verdicts. Real output on the invented notebook (`lastro scan examples/notebook-demo`, cut short):

```
3 agents · 5 instruction files · 2 copies (1 drifted) · 22 rules one agent never reads · 1 suspected conflict

Copies of one file in different places
  work/.agents/skills/studio-orchestrator/SKILL.md  ~  work/.claude/skills/studio-orchestrator/SKILL.md  (identical)
  work/AGENTS.md  ~  work/CLAUDE.md  (drifted: 8 rules differ, 3 shared)

Rules one agent reads and another never does
  13 rules read by Claude Code, Codex, never by Antigravity  (work/AGENTS.md, work/CLAUDE.md, ...)
    - Commits carry only Ana's name, with no co-author line.

Suspected conflicts (similar rules with different words; found with no model, not judged)
  suspected: work/CLAUDE.md:18  vs  work/AGENTS.md:14

Ask it again:  lastro query --vault ".../lastro-scan-.../vault" boot-chain
```

The end of the report prints the query behind each section and a `lastro query --vault "<store>" boot-chain` line to ask the store again (any query in `queries/v2/` works the same way). Which agent reads which file is a fixed table in `src/lastro/scan/agents.py`.
