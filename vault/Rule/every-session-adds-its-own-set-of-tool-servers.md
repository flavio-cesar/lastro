---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: every-session-adds-its-own-set-of-tool-servers
origin: human
original_pt: Cada sessão de agente sobe a própria cópia de todos os servidores de ferramenta (algumas centenas de megabytes) e não há como dividir. Somar isso à memória em uso antes de abrir outra sessão.
severity: medium
status: superseded
title: Every agent session adds its own set of tool servers
APPLIES_TO:
  - "[[Tool/tool-servers]]"
BORN_FROM:
  - "[[Incident/workstation-ran-out-of-memory-with-idle-sessions]]"
IN_FAMILY:
  - "[[Family/machine-memory]]"
---

Every agent session starts its own copy of every tool server, several hundred megabytes in all, and there is no way to share them. Add that to the memory in use before opening another session.

## why

The slowdown was traced to several sessions each running the same browser and 3D tool servers.

## how_to_apply

Before opening a new session, add that amount to the memory in use. Archive idle sessions first.
