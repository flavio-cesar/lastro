# AI tools used

This project was built with AI coding agents, by one person who directed the work, read the results and made the decisions.

## First version (27 to 28 November 2026)

| Tool | What it did |
|---|---|
| Claude Code (Anthropic) | Wrote most of the code, the tests and the documentation, ran the experiments on relate-db that the design rests on, and rewrote the rules of the vault in English from the author's notes |
| Claude Code, separate sessions with no context of the project | Wrote the evaluation tasks without seeing any run, and read the vault three times looking for anything that could identify a person |
| Codex CLI (OpenAI) and Antigravity CLI (Google) | Test subjects: the agents the live checks in [support-matrix.md](support-matrix.md) were run against |
| Antigravity CLI (Google), read-only | A survey of the public pages of neighbouring projects, to keep [lineage.md](lineage.md) honest |
| Claude Code (Anthropic), model `haiku`, headless | The agent measured in the live evaluation: 288 dry runs plus three pilot rounds |

What the author did himself: chose the idea and the scope, reviewed and approved the rules and incidents of the vault before they entered the repository, decided that every incident would be told with invented details, edited the vault in a Markdown editor for the coexistence test, and approved everything that was made public.

What no model decides at run time in the first version: selection, the anchor check, the hook and the grader are plain code. The only place a model takes part is the live evaluation, where it is the thing being measured.

The evaluation's live runs use Claude Code with its own login. Provider: Anthropic. Model: the `haiku` alias of the Claude Code CLI. No API key is used, and the runner refuses to start when one is set.

## Second version (6 to 11 December 2026)

| Tool | What it did |
|---|---|
| Claude Code (Anthropic) | Wrote most of the code, the tests and the documentation, from a plan the author approved with its nine decisions and its floors for the readers, set before any pilot ran |
| Claude Opus 5.5 and GPT-6.2 Sol (through Claude Code and Codex CLI) | The two independent passes of the gold for the author's notes. The gold waits for the author's review of the pairs where the passes differ |
| Claude Haiku 5.5 and Claude Sonnet 5.5 (Claude Code), GPT-6 Luna (Codex CLI), Gemini 4 Hydrogen low and medium (Antigravity CLI) | The readers measured in the pilots ([v2-measurements.md](v2-measurements.md)) |
| Claude Haiku 5.5, then Claude Sonnet 5.5 | The judge of the suspect pairs, cheap level first and medium level for what is unsure or would take a rule out of force |

Every run used the author's own subscriptions, with no API key.

Where a model takes part at run time in the second version: a reader model reads the packs, and a judge model gives a verdict on the suspect pairs. The inventory, the quote checker, the ledger, the pairs, the precedence, the queue, the graph load, the consolidation proof and the graph page are plain code. `lastro judge` runs Claude Code's `claude -p` with the user's own login; `lastro judge --dry-run` writes the requests and calls nothing.

The invented notebook in `examples/notebook-demo/`, its gold and its recorded answers were written for this repository along with the code. The recorded answers were not produced by running a reader on the notebook, so the demo runs anywhere and its numbers say nothing about a model.
