# Example workstation

A small stand-in for a real workstation. Every file here is example data. Lastro uses the folder for three things.

**The anchors of the vault look in here.** Four small JSON files describe the workstation the rules in `vault/` were written for:

| File | What it says | Rules that depend on it |
|---|---|---|
| `machine.json` | 16 GB of memory, and an emulator that shares its clipboard | check free memory before a render, two agent tabs per browser, never use the emulator clipboard |
| `tool-servers.json` | the heavy tool servers run once, in a shared hub, and the video channel has a browser of its own | heavy tool servers run as one instance, one debug browser per project |
| `agents.json` | which agent has quota to spare | big research goes to the agent with spare quota |
| `cloud-backup.json` | the backup uploads what git ignores | work frames stay off the cloud drive |

Change `"memory_gb": 16` to `32` and `lastro check` sends the two rules written for a 16 GB machine to review. They stay in the vault, with the reason, until a person decides whether they still hold.

**`package.json` is the anchor of the starter vault** (`examples/starter-vault/`). The rule "install with pnpm" depends on this file declaring pnpm. `python -m lastro demo` shows it on a temporary copy: the `packageManager` line changes and the rule drops to review.

**`.claude/settings.json` wires a Claude Code hook that only exists inside this folder.** Start Claude Code here and the session opens with the rules in force for this project. The repository root has no hook on purpose.

The hook reads `.lastro/index.json` at the repository root. Run `python -m lastro sync` once to create it.
