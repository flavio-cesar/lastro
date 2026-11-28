---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: close-what-you-opened
origin: human
original_pt: |-
  Terminou de usar um terminal, prévia, servidor, watcher ou script em segundo plano: fechar na hora, não no fim da sessão. Fechar só o que a própria sessão abriu.
severity: high
status: active
title: Close what you opened as soon as you are done
BORN_FROM:
  - "[[Incident/workstation-ran-out-of-memory-with-idle-sessions]]"
IN_FAMILY:
  - "[[Family/machine-memory]]"
---

Close every terminal, preview server, dev server, watcher and background script the moment you are done with it, not at the end of the session. Close only what this session opened.

## why

A workstation ran out of memory with idle processes from several agent sessions still alive.

## how_to_apply

When a check needed a server, stop the server before the next step. At the end, look for anything this session started that is still running. A process another session or app opened is not yours to close: find out what started it and ask the owner.
