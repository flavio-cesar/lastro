# AI tools used

This project was built with AI coding agents, by one person who directed the work, read the results and made the decisions.

| Tool | What it did |
|---|---|
| Claude Code (Anthropic) | Wrote most of the code, the tests and the documentation, ran the experiments on relate-db that the design rests on, and rewrote the rules of the vault in English from the author's notes |
| Claude Code, separate sessions with no context of the project | Wrote the evaluation tasks without seeing any run, and read the vault three times looking for anything that could identify a person |
| Codex CLI (OpenAI) and Antigravity CLI (Google) | Test subjects: the agents the live checks in [support-matrix.md](support-matrix.md) were run against |
| Antigravity CLI (Google), read-only | A survey of the public pages of neighbouring projects, to keep [lineage.md](lineage.md) honest |
| Claude Code (Anthropic), model `haiku`, headless | The agent measured in the live evaluation: 288 dry runs plus three pilot rounds |

What the author did himself: chose the idea and the scope, reviewed and approved the rules and incidents of the vault before they entered the repository, decided that every incident would be told with invented details, edited the vault in the real Obsidian for the coexistence test, and approved everything that was made public.

What no model decides at run time: Lastro calls no model. Selection, the anchor check, the hook and the grader are plain code. The only place a model takes part is the live evaluation, where it is the thing being measured.

The evaluation's live runs use Claude Code with its own login. Provider: Anthropic. Model: the `haiku` alias of the Claude Code CLI. No API key is used, and the runner refuses to start when one is set.
