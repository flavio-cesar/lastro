# Lastro

> Work in progress for the Relate by Neo4j hackathon. This page is a placeholder and grows with the build.

Rule memory for coding agents. Every rule keeps the incident that created it, where it applies, and the file, tool or version it depends on. When that anchor changes, the rule drops to "under review" instead of quietly misleading the agent. Nothing is deleted, only superseded.

*Lastro* is Portuguese for ballast, the weight that keeps a ship steady, and for the backing behind a claim.

## Use case

Coding agents keep repeating mistakes you already corrected. Flat memory files get trimmed, go stale and contradict each other, and nothing tells the agent which rule still holds.

## How it uses Relate

- **Mode:** directory, Markdown snapshot format.
- **Why this mode:** the vault is the database. Every rule is a note you can read, edit and promote in Obsidian. The rule, its reason and how to apply it are the body of the note; status, dates and links are its properties.
- **What the graph models:** Incident, Rule, Anchor, Family, Project, Tool and TaskKind, connected by `BORN_FROM`, `APPLIES_TO`, `ANCHORED_ON`, `IN_FAMILY`, `SUPERSEDES` and `CONFLICTS_WITH`. `vault/ontology.yaml` declares the keys, the property types and the endpoints of each relationship.

Path queries with a name, in `queries/`:

| Query | Question it answers |
|---|---|
| `in-force` | What holds here and now, for this project AND this tool AND this kind of task? |
| `why` | Which incident is behind this rule? |
| `supersession-chain` | Which rule replaced which, back to the first one? |

Lastro is the only program that opens the vault, and it closes it after every operation. Relate allows one writer per store, and a second process that merely opens a Markdown vault during a checkpoint makes the writer fail. Agents never open the store: they talk to one local MCP server, and their hooks read a plain `index.json`.

## Setup and run

Python 3.10 or newer. No API key, no account.

Windows:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m lastro demo
```

Linux and macOS:

```
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m lastro demo
```

The demo runs on a temporary copy of the starter vault (five generic rules, in `examples/starter-vault/`) and checks every step it shows. Other commands: `rules-for`, `why`, `chain`, `check`, `draft`, `promote`, `sync`, `stats`, `query`, `serve`. Run `python -m lastro --help` for the list.

For the MCP server that agents connect to, install the extra: `pip install -e ".[mcp]"`, then `python -m lastro serve`.

## Where the data lives

`vault/` holds `ontology.yaml` and one folder of notes per label. That is the whole store, and it is what git tracks. Relate keeps its working files in `vault/.relate/` and regenerates `index.md` and `log.md` at every checkpoint; those are rebuilt on first open and stay out of git.

The vault ships with 32 rules, the 27 incidents behind them, 6 anchors and 10 families. The lessons come from a real workstation. The incidents are told with invented details (numbers, order of events, context), and some are invented from start to finish. Dates carry only the year. `tools/seed_corpus.py` rebuilds the same notes, byte for byte, from `tools/corpus.json`.

The anchors look at the files in `sandbox/workstation/`, which are example data. When `machine.json` stops saying 16 GB, `lastro check` sends the two rules written for a 16 GB machine to review.

`examples/starter-vault/` holds five generic rules written from scratch, produced by `tools/seed_example_vault.py`. The demo and most of the tests work on copies of it.

## License

MIT.
