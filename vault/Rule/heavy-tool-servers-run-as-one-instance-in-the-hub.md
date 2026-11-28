---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: heavy-tool-servers-run-as-one-instance-in-the-hub
origin: human
original_pt: Os servidores de ferramenta pesados (navegadores e 3D) rodam uma vez só, num hub, e toda sessão se conecta por HTTP. Não subir cópia própria.
severity: medium
status: active
title: Heavy tool servers run as one shared instance, in the hub
ANCHORED_ON:
  - "[[Anchor/tool-servers-point-at-the-hub]]"
APPLIES_TO:
  - "[[Tool/tool-servers]]"
BORN_FROM:
  - "[[Incident/workstation-ran-out-of-memory-with-idle-sessions]]"
IN_FAMILY:
  - "[[Family/machine-memory]]"
SUPERSEDES:
  - "[[Rule/every-session-adds-its-own-set-of-tool-servers]]"
---

Each browser and 3D tool server runs as a single instance, in a shared hub, and every session connects to it over HTTP. Do not start a private copy of one of them.

## why

After the workstation ran out of memory, the heavy servers were moved to a single hub, so a new session no longer adds its own set.

## how_to_apply

If a hub tool is missing or refuses the connection, check the hub's status and start it. Do not fall back to launching the server yourself. A server that keeps state per session stays out of the hub.
