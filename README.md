# Lastro

> Work in progress for the Relate by Neo4j hackathon. This page is a placeholder and grows with the build.

Rule memory for coding agents. Every rule keeps the incident that created it, where it applies, and the file, tool or version it depends on. When that anchor changes, the rule drops to "under review" instead of quietly misleading the agent. Nothing is deleted, only superseded.

*Lastro* is Portuguese for ballast, the weight that keeps a ship steady, and for the backing behind a claim.

## Use case

Coding agents keep repeating mistakes you already corrected. Flat memory files get trimmed, go stale and contradict each other, and nothing tells the agent which rule still holds.

## How it uses Relate

- **Mode:** directory, Markdown snapshot format.
- **Why this mode:** the vault is the database. Every rule is a note you can read, edit and promote in Obsidian.
- **What the graph models:** Incident, Rule, Anchor, Family, Project, Tool and TaskKind, connected by `BORN_FROM`, `APPLIES_TO`, `ANCHORED_ON`, `IN_FAMILY`, `SUPERSEDES` and `CONFLICTS_WITH`.

## Setup and run

Python 3.10 or newer.

```
python -m venv .venv
.venv/Scripts/python -m pip install -e .      # Windows
.venv/bin/python -m pip install -e .          # Linux and macOS
python -m lastro --version
```

## Where the data lives

`vault/` holds the notes and `ontology.yaml`. Relate keeps its own working files in `vault/.relate/`, which is rebuilt on first open and stays out of git.

## License

MIT.
