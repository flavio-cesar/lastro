---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: one-debug-browser-for-everything
origin: human
original_pt: Navegar sempre pelo navegador de depuração, onde as contas de trabalho estão logadas.
severity: medium
status: superseded
title: One debug browser for everything
APPLIES_TO:
  - "[[Tool/browser]]"
BORN_FROM:
  - "[[Incident/the-agent-opened-a-browser-with-no-sessions]]"
IN_FAMILY:
  - "[[Family/browser-profiles]]"
---

Browse only through the debug browser. The accounts used for work are signed in there.

## why

The agent had opened a fresh browser, where nothing was signed in.

## how_to_apply

If the debug browser is closed, open it with its script. If that fails, say so instead of switching browsers.
