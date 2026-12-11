# Security

Lastro is a local tool. It keeps rules in a folder of notes and hands them to coding agents running on the same machine. It has no account, no key and no network service beyond a server on the loopback address.

## What it guards against

- **An agent changing what is in force.** Over MCP an agent can read and can write a draft. No tool promotes, sends to review or archives. The read-only query tool refuses statements that write and runs in a transaction that is rolled back.
- **A rule that says one thing to a reviewer and another to a model.** Text with invisible characters (zero-width marks, direction overrides, variation selectors, the Unicode tag block) is refused before it reaches the vault.
- **A credential stored as a rule.** Text shaped like a private key or a common token format is refused. A rule says where a key lives, never its value.
- **A rule coming back as a new rule.** Text Lastro delivered carries a `[lastro:name]` tag, and text with that tag is refused as a draft.
- **Data that executes.** An anchor names a file, a program, a package or a date, and is never run. The hook reads a JSON file and runs nothing it finds there.
- **Losing a rule.** No code in the package holds a statement that removes a node, and a test checks that.

## What it does not guard against

- **Anything that can edit the files.** The vault is a folder. A person, an agent with file access or any other program can change a note, including `status`. "Only a person promotes" is a rule of process with a typed confirmation at the command line. It is not an access control.
- **The local server has no authentication.** `lastro serve` listens on `127.0.0.1` only. Any process of any user on the machine can call it. Do not bind it to another address.
- **A refusal is not a sandbox.** `enforce: deny ...` matches the usual form of a command line. A script, an alias or a variable can hide the command from it.
- **What a rule says.** Lastro does not judge whether a rule is true or safe. A person reads a draft before it becomes a rule. Text from a web page, a log or another tool should never be promoted unread.
- **The agent obeying.** Delivery is not obedience. See [docs/evaluation.md](docs/evaluation.md).

## The app's local server (`lastro app`)

`lastro app` serves the Decisions, Reader and Map screens from a server of its own, with the standard library only ([src/lastro/app/server.py](src/lastro/app/server.py)).

- **Loopback only.** It binds to `127.0.0.1` on a free port, and Ctrl+C closes it.
- **The Host is checked on every request.** It must be this server (`127.0.0.1` or `localhost` on its port), so a page that rebinds a name to `127.0.0.1` gets nothing.
- **A session token on every API call.** A random token is made at start and given only in the address the command prints and opens. Each `/api` call carries it in the `X-Lastro-Token` header, compared in constant time. The two logo routes (`/logos/`) take no token, because an `<img>` sends none: they check the Host and a same-site request, and serve only the files of the `logos/` folder beside the workspace.
- **Origin checked.** A cross-site `Sec-Fetch-Site` or a foreign `Origin` is refused, and a POST must come with this server's own `Origin` and a JSON body. Every answer says `no-referrer`.
- **What it writes.** Only notebook files, never an agent's own memory, only from the sha256 the screen read, after a copy of the old bytes. `--read-only` decides nothing and writes nothing.
- **What it does not guard against.** Another program of the same user that reads the printed address, or the browser's history, has the token. Close the server when you are done.

## Keeping private data out of a public vault

The vault in this repository is public. `tools/leakscan.py` scans what is about to be committed for credentials, personal paths and a private list of terms that lives outside the repository. The commit hooks in `tools/hooks/` run it on every commit and on every commit message. To use them in a clone: `git config core.hooksPath tools/hooks`.

## Reporting a problem

Please open a private security advisory on the GitHub repository ("Security", then "Report a vulnerability"). If that is not available, open an issue that says only that you have a security report, without the details.
