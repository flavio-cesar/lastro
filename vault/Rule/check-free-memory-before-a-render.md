---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: check-free-memory-before-a-render
origin: human
original_pt: Antes de render longo ou upload, conferir a memória livre. Um render por vez. Com menos de 2 GB livres, avisar o dono antes de começar.
severity: high
status: active
title: Check free memory before a heavy render
ANCHORED_ON:
  - "[[Anchor/the-workstation-has-16-gb]]"
APPLIES_TO:
  - "[[TaskKind/render]]"
  - "[[TaskKind/upload]]"
BORN_FROM:
  - "[[Incident/more-render-browsers-made-the-render-slower]]"
IN_FAMILY:
  - "[[Family/machine-memory]]"
---

Before a long render or an upload, check how much memory is free. Run one render at a time. With less than 2 GB free, tell the owner before you start.

## why

With memory almost full, more render browsers made the render slower, not faster: each frame took about twice as long because of paging.

## how_to_apply

Read the free physical memory first. Close idle tabs and servers of your own, then decide how many render workers fit.
