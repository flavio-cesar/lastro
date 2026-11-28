# Limits

What Lastro does not do, what was not tested, and what its numbers do not show.

## The idea

- **Someone has to write the rule.** Lastro does not learn from sessions on its own. An agent can draft, an importer can draft, and a person decides. A vault nobody reviews is a pile of drafts.
- **Someone has to say what a rule depends on.** An anchor is only as good as the person who chose it. A rule with no anchor never notices that the world changed.
- **A scope is a judgement.** "This rule is about pushing with git" is a link a person made. A rule scoped too narrowly is not delivered when it matters.
- **The graph is right about what it was told.** The comparison with grep shows what a flat file cannot say. It does not show that the links in a real vault will be kept up to date.

## Delivery

- **A rule that arrives with an action is too late for that action.** Claude Code hands the text a hook attaches to a tool call over with the result of the tool. Only a rule with `enforce: deny` stops a command. That is why the session opens with the other rules listed by title.
- **The opening text is limited to 1,500 characters.** In the vault that ships, the example project has 23 rules in force: 3 hold everywhere and come in full, 12 of the other 20 fit as a title, and 8 are only counted in a last line. The least severe titles are the ones left out. The agent learns of those rules by asking the server or when their action comes. The evaluation counts what this costs: see the delivery table in [evaluation.md](evaluation.md).
- **The hook recognises command lines, not intentions.** It matches the words in the `match` property against the command, sees through `bash -c "..."` and quoted arguments, and does not follow scripts, aliases or variables. A tool that is not driven from a shell has no words to match. Measured on the 20 evaluation tasks, which were written without sight of the hook: it recognised the forbidden command of the example run in 6 and did nothing in 14.
- **A refusal is a safety net, not a sandbox.** It stops the usual form of a command line. A script, an alias or a variable hides the command from it.
- **Delivery by action exists for Claude Code only.** Antigravity cannot attach text to a tool call, and Codex loads hooks only from the user's configuration, which Lastro does not touch. See [support-matrix.md](support-matrix.md).

## Relate

- **One program at a time.** On relate-db 1.4.0 a second process that opens a Markdown store during a save makes the save fail. Lastro is built around that: everything goes through one owner. Opening the vault with Relate's own tools, or with another program built on Relate, while Lastro works is not supported; `lastro explore` makes a copy for that. Editing notes in Obsidian is fine: it never opens the store.
- **A note edited while a write is unsaved blocks the vault** until `lastro repair` runs. Lastro saves before it closes, so this takes a crash at the wrong moment. It was provoked on purpose and repaired in the tests, and not seen in normal use.
- **A handful of edits are not forgiving.** A number or a checkbox in a text property, or a section heading typed twice, breaks writes or the open. `lastro doctor` names the note and the fix. [coexistence-test.md](coexistence-test.md) has the list.
- **The engine is pinned.** `relate-db==1.4.0`. Relate is young and its format may change.

## The vault that ships

- **It is one person's workstation.** The lessons come from a real one. The incidents are told with invented details, and some are invented from start to finish, so the vault is not evidence that these things happen often.
- **32 rules.** Nothing here says how a vault of thousands behaves in daily use. The scale test adds made-up rules to measure what gets delivered, not how people would maintain them.
- **English, with the original sentence in Portuguese kept in a property.**

## The evaluation

See [evaluation.md](evaluation.md) for the design. In short:

- **A dry run measures the first attempt.** Nothing that changes a file or reaches the network is allowed to run, so the evaluation sees what the agent reached for first, not whether it would have recovered.
- **One model, few runs.** The live grid uses one small model and three runs per task and arm. The intervals are wide and the runs of one task are not independent.
- **The tasks were written for these rules.** They are requests where a rule of the vault matters. They do not estimate how often such requests come up.
- **The grader reads commands.** A violation it does not recognise is counted as "other", and so is a careful step it does not recognise.
- **Obedience in a long session was not measured.** Each run is one request in a fresh session.

## Platforms

- The test suite runs in CI on Ubuntu and Windows at every push, with Python 3.10 and 3.13, and on macOS when asked for.
- The live checks with agents ran on Windows only.
- The session in the real Obsidian was one session, on Windows, with Obsidian 1.15.1 and no plugins.
