# lastro scan: your own project in one minute

`lastro scan` reads the instruction files your coding agents load (CLAUDE.md, AGENTS.md, GEMINI.md, `.claude/` skills and commands, `.agents/`, `.gemini/`, `.cursor/rules`, `.cursorrules`, `.github/copilot-instructions.md`, `.windsurfrules`), loads them into a temporary Relate store and asks it, in Cypher: what each agent reads and in which order, which copies of a file drifted apart, which rules one agent reads and another never does, and which rules look alike but say different things. No model, no key, no network.

```
lastro scan [PATH] [--json] [--out DIR] [--app]
```

**Nothing is written in PATH.** The store and every step's files go to a new temporary folder, or to `--out DIR` (refused when it is inside PATH); a test hashes every file of the project before and after. `--app` opens `lastro app --read-only` on the result: the map and the reader of your project. It exits 0 even when it finds problems. It never enters `.git`, `node_modules`, virtual envs, build output or folders your `.gitignore` names. On a large repository it reads the 120 instruction files nearest the top, follows 80 linked notes and loads 500 rule lines, and says so in a note under the summary (a monorepo with 600 agent files takes about 17 s).

A rule is one list item or sentence line. Identical lines in several files are one rule in the store. Suspected conflicts come from `lastro pairs` and are never verdicts. Real output on the invented notebook (`lastro scan examples/notebook-demo`, cut short):

```
3 agents · 5 instruction files · 2 copies (1 drifted) · 24 rules one agent never reads · 3 suspected conflicts

Copies of one file in different places
  work/.agents/skills/studio-orchestrator/SKILL.md  ~  work/.claude/skills/studio-orchestrator/SKILL.md  (identical)
  work/AGENTS.md  ~  work/CLAUDE.md  (drifted: 10 rules differ, 3 shared)

Rules one agent reads and another never does
  13 rules read by Claude Code, Codex, never by Antigravity  (work/AGENTS.md, work/CLAUDE.md, ...)
    - Commits carry only Ana's name, with no co-author line.

Suspected conflicts (similar rules with different words; found with no model, not judged)
  suspected: work/AGENTS.md:14  vs  work/CLAUDE.md:19

Store (Relate, directory mode): .../lastro-scan-.../vault
```

The end of the report prints the query behind each section and a `relate -d <store> "MATCH ..."` line to open the store yourself. Which agent reads which file is a fixed table in `src/lastro/scan/agents.py`.
