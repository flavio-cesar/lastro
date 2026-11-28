# Where Lastro comes from

Lastro did not start from nothing. This page names the work it stands next to, what each one does, and what Lastro does differently. Everything about other projects is what their public pages said on 27 November 2026.

## From Neo4j

- **meta-knowledge-graph** ([neo4j-labs/meta-knowledge-graph](https://github.com/neo4j-labs/meta-knowledge-graph)). Learnings are extracted from agent sessions by a model, pass an automatic gate that judges safety and consistency, and are linked with `CONTRADICTS`. It needs a Neo4j server and a model. It is the closest ancestor of the idea that agent memory is a graph with statuses.
- **Agent memory to skills** ([From Agent Memory to Portable Skills](https://neo4j.com/blog/genai/from-agent-memory-to-portable-skills/), by William Lyon, and [neo4j-labs/agent-memory](https://github.com/neo4j-labs/agent-memory)). A slice of memory is distilled into a skill with evidence for each step, a mandatory human review and drift detection: a step that used to work and now fails is marked. Lastro's anchors are the same thought applied to rules and to facts on disk.

## From this hackathon

- **ToldOnce** ([wenizmohamed/toldonce](https://github.com/wenizmohamed/toldonce)). A correction becomes a lesson tied to a project, a tool and a task, with `SUPERSEDES` and `CONTRADICTS`, in a single `.rl` file, delivered when the user types a prompt. Scope, replacement and contradiction for agent lessons on Relate were there first.
- **faildex** ([dtype2100/faildex](https://github.com/dtype2100/faildex)). Failures that keep coming back are read out of agent logs. Its authors measured a warning before the command against no warning and published that it changed nothing on the first attempt. That result is why Lastro refuses a command when a rule can be checked by a machine, instead of only warning.
- **whygraph** ([joshka0/whygraph](https://github.com/joshka0/whygraph)). Design decisions tied to code and history. Its authors found that an installed skill was not consulted and that one short rule in the instruction file is what triggers the lookup. Lastro's one line for `CLAUDE.md`, `AGENTS.md` and `GEMINI.md` follows that finding. Its evaluation with a real agent, a control and published ablations set the bar for honesty here.
- **Precedent** ([ZNLong2203/precedent](https://github.com/ZNLong2203/precedent)). A citation graph of Relate's own design records, where a clause stops holding when a later record reverses it.

## What Lastro adds

None of the following is new on its own. The combination is what this project is about.

- **A rule knows what it depends on.** An anchor is a file, a program, a version or a date. When it changes, the rule drops to review with the reason. In the projects above a rule stops holding when a person or a model says so.
- **The incident is a note.** A rule points at what went wrong, in enough detail to judge a year later whether it still applies, and a family counts how often that kind of mistake came back.
- **The store is a folder a person edits.** The vault is a Relate Markdown store and an Obsidian vault at once. Promoting a rule is changing one property in a note.
- **Only a person changes what is in force.** Agents draft. There is no tool that promotes.
- **The evaluation publishes what did not work**, next to what did.

## What Lastro does not do

It does not learn rules from sessions on its own, it has no embeddings, and it does not rewrite or merge rules. A person writes a rule or accepts a draft.
