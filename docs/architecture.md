# How Lastro is put together

```
WHO WRITES                          ONE OWNER                                WHO READS
you, in Obsidian ── edit a note ─▶ vault/   (a Relate store, Markdown format)
an agent, by MCP ── a draft ─────▶ ┌──────── lastro (Python + relate-db 1.4.0) ────────┐
the importer ────── drafts ──────▶ │ store.py: a lock across processes. Open, do one   │─▶ one MCP server over HTTP
the anchor check ── a demotion ──▶ │ thing, save, close. Names are checked first.      │─▶ the command line
                                   │ Nothing is removed: a rule only changes status.   │
                                   └───────────────────────┬───────────────────────────┘
                                                           │ after every operation
                                                     .lastro/index.json
                                                           │
                  the hook of each agent reads only index.json. It never opens Relate.
```

## The vault is the database

`vault/` is a Relate store in directory mode with the Markdown snapshot format. One folder per label, one note per node. The key of a node is the file name. Properties are the frontmatter of the note, and the long texts (`rule`, `why`, `how_to_apply`, `what_happened`) are its body, so a rule reads like a document in Obsidian.

Every relationship leaves the Rule note, as a plain list of wikilinks in its frontmatter:

| Relationship | From a rule to | What it says |
|---|---|---|
| `BORN_FROM` | Incident | what went wrong, once |
| `APPLIES_TO` | Project, Tool, TaskKind | where the rule holds. An axis with no link means any |
| `ANCHORED_ON` | Anchor | a fact the rule depends on |
| `IN_FAMILY` | Family | the kind of mistake |
| `SUPERSEDES` | Rule | the rule it replaced |
| `CONFLICTS_WITH` | Rule | a rule that says the opposite |

`vault/ontology.yaml` declares the keys, the property types and the ends of each relationship to Relate. `src/lastro/model.py` holds the same vocabulary for the Python side, and a test keeps the two in step.

## One owner, closed between operations

`src/lastro/store.py` is the only module that opens the store. Every operation does the same thing: take a lock that works across threads and processes, open, absorb what a person changed by hand, do one thing, save, write `index.json`, close, and copy the notes to `.lastro/last-good/`.

This shape comes from two things measured on relate-db 1.4.0, both written up in [coexistence-test.md](coexistence-test.md):

- A second process that merely opens a Markdown store while the writer is saving makes the save fail. So nothing else opens the vault: agents talk to one server, and hooks read a file.
- While the store is closed, a note edited in Obsidian is picked up at the next open. With a write still unsaved, an edit makes Relate refuse to open the vault. So every write is saved before the store closes, and the store is closed almost all the time.

When something does go wrong, `lastro doctor` says which notes and why, and `lastro repair` gets the vault open again, keeping every edit it cannot put back in a folder of its own.

A script that writes many notes in a row uses `Store.batch()`: one open, one save, and nothing lands if a step fails. That is how the seed scripts build a vault in two seconds.

## The life of a rule

```
draft ──(a person promotes)──────────────▶ active
active ──(an anchor broke, a date passed, or a person asks)──▶ under_review
under_review ──(a person confirms)───────▶ active
active | under_review ──(a newer rule replaces it)──▶ superseded
anything ──(a person retires it)─────────▶ archived
```

Agents and importers can only write drafts. What is in force changes in three ways: a person edits `status` in the note, a person runs `promote`, `review` or `archive` and types the name of the rule, or the vault itself demotes a rule whose anchor broke or whose `valid_until` passed. Nothing is ever removed, and no code in the package holds a statement that could remove a node. This is a rule of process, not a wall: anything that can edit the files can edit the vault.

## Anchors

An anchor names a fact a rule was written for, and `lastro check` looks at the machine:

| Kind | Target | Holds while |
|---|---|---|
| `file` | a path inside the workspace | the file exists, is absent, or contains a given text |
| `tool` | a program name | the program is, or is not, on PATH |
| `version` | an installed Python package | its version satisfies a comparison such as `>=2` |
| `date` | an ISO date | that date has not passed |

When an anchor breaks, every active rule tied to it drops to `under_review` with the reason in the note. When the anchor comes back, the rules stay under review. A person who looks at a demoted rule and puts it back in force while the anchor is still broken is not overruled: the next check leaves that rule alone, until what the check finds changes again. No anchor runs a command taken from a note: the vault accepts drafts from agents, so an anchor that executed its target would be code execution by data.

## What reaches an agent

After every operation the store writes `.lastro/index.json`: the rules in force and under review, each with its scope, a one-line reason, what to do instead and a ready-made line of text, plus the words that tell which command is which tool and which kind of task. Those words come from the `match` property of the Tool and TaskKind notes.

`src/lastro/hook.py` is one file with no imports outside the standard library. It reads the index and answers each agent in its own format:

- **When a session opens**: the rules that hold everywhere in full, then the other rules in force by title, most severe first, as far as 1,500 characters go. What does not fit is counted in a last line that points at the server.
- **Before a command**: if a rule in force has `enforce: deny ...` and the command matches, the command is refused, with the rule and what to do instead. Otherwise the full text of the rules about that action is attached once.

The same hook function builds the text in the library, in the demo and in the tests, so they cannot drift apart. A session never gets the same rule twice, until its context is compacted.

`src/lastro/mcp_server.py` is a small server over local HTTP with six tools. Five read (`rules_for`, `why`, `conflicts`, `to_review`, `cypher_readonly`) and one writes a draft (`draft_rule`). There is no tool that changes what is in force.

## Files

| Path | What it is |
|---|---|
| `vault/` | the store: `ontology.yaml` and the notes |
| `queries/` | the six named path queries, as plain `.cypher` files |
| `src/lastro/store.py` | the only opener of the store |
| `src/lastro/guard.py` | names, texts and read-only queries are checked here before they reach the store |
| `src/lastro/lifecycle.py`, `anchors.py` | what follows what, and what a rule depends on |
| `src/lastro/export.py`, `hook.py`, `select.py` | the index, the hook, and the same selection the `in-force` query makes |
| `src/lastro/mcp_server.py`, `install.py` | the server, and wiring an agent inside one project folder |
| `src/lastro/doctor.py`, `repair.py`, `vaultfiles.py` | finding out what is wrong with a vault and getting it open again |
| `src/lastro/compare.py`, `eval/` | grep against the graph, and the evaluation |
| `sandbox/workstation/` | an example project: the files the anchors look at, and the agents wired the way `install` wires them |
| `examples/starter-vault/` | five generic rules for the demo and the tests |
| `tools/` | seed scripts, the leak scanner, live checks |
