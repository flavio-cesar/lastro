"""`lastro app`: the decision queue, the notes and the map, in the browser, on one local server.

Three screens that link to each other (`#/decisoes`, `#/leitor?f=<file>&l=<line>`,
`#/mapa?n=<node>`): decide the items your agents left for you, read and edit the
notes they came from, and see where each note sits on the map.

    server.py      HTTP with the standard library, the guard (host, token, origin) and the command
    api.py         the JSON API, with no HTTP in it
    start.py       the context: a workspace, or the invented notebook (--demo)
    knowledge.py   what the vaults know (claims, mentions, readers, queue), read once per change
    cards.py       a queue item as a decision card: summary, sides A and B, options
    files.py       the boundary for reading and writing notes
    graphs.py      the map's data (skeleton, slice names, details), exported on demand from the vault
    assets/        the front: ES modules, no build step, no network

Depends on `lastro.decide` (where, the decisions log, decide), `lastro.graphload`
(the vault, the export) and `lastro.graphview` (mountGraph, served under /graph/). Nothing depends on it
except the command line.
"""
