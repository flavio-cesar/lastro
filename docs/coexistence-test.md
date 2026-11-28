# Coexistence test

Lastro keeps its rules in a Relate Markdown vault, and a person opens the same folder in Obsidian. This page records what was done to find out whether the two can share it, what broke, and what Lastro does when it breaks.

The scripted part can be repeated with two commands. One session was done by hand in the real Obsidian. What still needs a full run on Linux and other agents is listed under "Not tested yet", and nothing on this page is a claim about those.

## Setup

| | |
|---|---|
| Date | 2026-11-27 |
| Machine | Windows 11, Python 3.10.11 |
| Relate | relate-db 1.4.0 (Python), Markdown snapshot format |
| MCP SDK | mcp 2.3.0 |
| Obsidian | 1.15.1 (installer 1.12.7), used for the session by hand |
| Vault | the starter vault of this repository (`examples/starter-vault/`): 17 notes, 5 of them rules |

How Lastro uses the vault: one process at a time opens it, does one thing, saves and closes (`src/lastro/store.py`). Between two operations the store is closed and the notes are ordinary files.

## What was run

### Twenty rounds of normal use: 20 of 20

```
python tests/coexistence/run_cycles.py
```

Each round:

1. an agent drafts a rule through the MCP server, which runs over HTTP in a process of its own;
2. the note is edited on disk and promoted (`status: draft` becomes `status: active`). Every second round the rule text is reworded, every third round the file is saved with CRLF line endings, and every fifth round a new property is added;
3. `lastro check` runs in another process while the server is up;
4. two MCP clients read at the same moment. Both must see the promoted rule, with the reworded text.

Rounds 4, 12 and 20 change the example project under an anchor. Rounds 5 and 13 change it back.

Result: 20 of 20 rounds in 28.6 s (1.1 to 1.8 s per round). The vault ended with 25 rules: 23 active, 1 superseded and 1 under review. That last one is the rule whose anchor broke in round 4. The anchor recovered in round 5 and the rule stayed under review, which is the intended behavior. `lastro doctor` had nothing to report afterwards, no note kept CRLF line endings, and no call failed or timed out.

Step 2 rewrites the file in place, the way an editor saves. That imitates Obsidian. It is not Obsidian.

### Three faults, provoked on purpose: 3 of 3

```
python tests/coexistence/run_faults.py
```

| Fault | How it is provoked | Without help | `lastro doctor` | `lastro repair` | Notes |
|---|---|---|---|---|---|
| A note is edited while a write is unsaved | A process writes and is stopped before it saves. Then a note is edited. | Relate refuses to open the vault: "the markdown vault changed on disk while uncheckpointed writes were pending" | error `blocked`, naming the note | puts back what Relate last saw, opens the vault (which replays the unsaved write), then puts the edit back | 17 expected, 17 found. The write and the edit are both there. |
| A second program opens the vault during a save | A reader with `read_only=True` opens the moment the checkpoint journal appears. | The writer's save fails with an I/O error. | warning `second-opener`, with the time | nothing to repair: Lastro had already saved again | 18 expected, 18 found |
| A note comes back with CRLF while a write is unsaved | Same as the first, but the change is only the line endings. | Same refusal. | error `blocked` and warning `crlf` | converts the line endings in place and opens the vault | 17 expected, 17 found |

### A session in the real Obsidian: 17 of 17 checks

```
python tests/coexistence/obsidian_session.py prepare
python tests/coexistence/obsidian_session.py verify FOLDER
```

`prepare` copies the starter vault to a throwaway folder and records its state. A person then opened that folder as a vault in Obsidian 1.15.1 and made five edits in the Properties panel: changed `severity` on one rule, changed `title` on another, changed `status` on a third, added `valid_until` as a date property to a fourth, and changed the `title` of the anchor note. Obsidian was closed and `verify` ran.

Result: 17 of 17. The vault opened, every relationship was still there and none appeared, the five edits were in the graph, the node counts were unchanged, and `lastro doctor` reported a healthy vault. Lastro then wrote into three of the notes Obsidian had touched (an anchor check, a rule sent to review, a rule superseded) and all three writes worked.

What Obsidian did to the files:

- It saved with LF line endings and no byte order mark.
- It left the relationship lists as they were: `- "[[Tool/git]]"` stayed exactly that.
- It kept the order of the existing properties and put the new one at the end of the frontmatter, after the relationships.
- It wrote the date without quotes (`valid_until: 2027-03-29`) and recorded the type in `.obsidian/types.json`. Relate read it as text.
- It rewrote one value that holds double quotes, from a double-quoted string with escapes to a single-quoted one. Relate read the same value.
- Its `.obsidian` folder (five files) did not become a note or a node.

When Lastro later writes to a note Obsidian edited, Relate saves the whole note in its own layout again: properties in alphabetical order, its own quoting. The three notes Lastro did not write to stayed byte for byte as Obsidian left them.

This was one session with five edits. It does not cover every property type (a checkbox and a list were not tried) or Obsidian left open while Lastro writes.

### Automated tests

`tests/test_doctor.py`, `tests/test_repair.py` and `tests/test_coexistence.py` hold 28 tests on the same ground, with more cases: a note changed by both sides, a note removed by hand, a note created by hand, no earlier copy to restore from, an edit that breaks the vault by itself, a dry run. The whole suite (119 tests) passed in CI on the same day: on Ubuntu and Windows with Python 3.10 and 3.13, and on macOS with Python 3.13. The macOS job is started by hand, because the author has no Mac and it runs on a hosted one.

### One live agent

`python tools/live_check_claude_code.py` ran on the same day against Claude Code 2.1.220 with the Haiku model. Claude Code called `rules_for` on the Lastro server and got the expected rule (14.4 s), and a session started inside `sandbox/workstation` received four rule tags from the SessionStart hook (8.8 s). The server and the hook were passed to that run only. Nothing was installed in the user's settings.

## What this showed about relate-db 1.4.0

Each line was measured on a throwaway copy of the starter vault.

- With no unsaved write, changes made by hand are absorbed at the next open: an edited property, a new note, CRLF line endings (the note is rewritten with LF).
- A `.obsidian` folder, a `.trash` folder, an image inside a label folder and a `.canvas` file in the vault root are ignored. An empty `Untitled.md` inside `Rule/` becomes a rule named `Untitled`.
- With an unsaved write in the log, any change to a note blocks the open: an edit, different line endings, a new note, a removed note. Removing `index.md` or `log.md` does not block it, and neither does a new `.obsidian` folder.
- Undoing the change is enough. The open then replays the write.
- An edit that a session absorbed before it crashed does not block the next open.
- `.relate/manifest.json` lists the length and the CRC-32 of every note at the last checkpoint. Lastro reads it to tell which notes changed. The layout is not documented, so `doctor` reports nothing about changed notes when the file is not shaped as expected.
- A second opener during a checkpoint makes the writer's `flush()` fail with an I/O error. Calling `flush()` again worked on the second attempt, 3 of 3 times. The write is in the log in between, so nothing is lost.
- A heading such as `## why` typed twice in one note stops the vault from opening, and the error names the note.
- A number or a checkbox in a property the ontology declares as text does not stop the open. Every later write to that note fails.
- A link to a note that does not exist creates that note on the next open, so a typo in a link becomes a new node.

## What Lastro does about it

- One opener at a time, behind a lock that works across processes. The agents talk to one MCP server instead of opening the vault themselves.
- A save that another opener interrupts is tried again, up to six times, and the event is recorded in `.lastro/events.jsonl`.
- After every operation that ends cleanly, the notes are copied to `.lastro/last-good/`. Only files that changed are copied.
- `lastro doctor` reads the notes and the engine's bookkeeping and says what is wrong and what to do. With `--no-open` it changes nothing on disk.
- `lastro repair` gets a blocked vault open again. Edits it cannot put back are kept under `.lastro/repair/<time>/your-edits/`. A note removed by hand comes back, because Lastro never removes a rule.

## Not tested yet

| What | Why it matters | How it will be checked |
|---|---|---|
| The 20 rounds and the three faults outside Windows | The test suite passed on Ubuntu and macOS in CI. It holds a five-round run and the fault tests, but the second-opener test skips itself when the race does not happen, and the CI logs were not read to see whether it did. The two full scripts above have only run on Windows. | `sh tools/linux_check.sh` in a clone |
| A checkbox or a list added in Obsidian's Properties panel | Scripted edits show that a checkbox in a property declared as text breaks later writes. The real panel was not tried with one. | another `obsidian_session.py` run with the optional sixth edit |
| Codex and Antigravity calling the MCP server | Claude Code is the only agent tested live so far. | one call to `rules_for` from each, with the server passed to that run only |
| Obsidian left open on the vault for hours, with sync plugins | File watchers and sync tools write on their own schedule. | not planned for the first version |

The session script was itself tested with edits made by a script: it accepts a vault that survived and it notices a relationship that went missing.

In the twenty rounds and the three faults, "a person edits the note" means a script edits the note the way an editor would. Only the session above used Obsidian itself.
