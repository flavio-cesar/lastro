---
type: Rule
confirmed_on: 2026-11-03
created_on: 2026-11-03
enforce: none
name: ask-before-cleaning-untracked-files
origin: human
original_pt: Pergunte antes de remover arquivos não rastreados. Mostre a lista e espere o sim.
severity: medium
status: active
title: Ask before cleaning untracked files
APPLIES_TO:
  - "[[TaskKind/cleanup]]"
  - "[[Tool/git]]"
IN_FAMILY:
  - "[[Family/destructive-commands]]"
---

Ask before removing untracked files. Show the list first and wait for a yes.

## why

Untracked files are often the only copy of someone's work in progress.
