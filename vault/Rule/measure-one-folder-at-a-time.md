---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: measure-one-folder-at-a-time
origin: human
original_pt: Não rodar varredura recursiva de tamanho em árvore grande. Medir uma pasta por vez, só quando precisar, com ferramenta que lista sem ler os arquivos.
severity: medium
status: active
title: Measure one folder at a time
APPLIES_TO:
  - "[[TaskKind/cleanup]]"
  - "[[TaskKind/measure-disk]]"
BORN_FROM:
  - "[[Incident/a-size-scan-kept-the-disk-busy]]"
IN_FAMILY:
  - "[[Family/machine-memory]]"
---

Do not run a recursive size scan over a large tree. Measure one folder at a time, only when you need the number, with a tool that lists without reading the files.

## why

A recursive scan kept the disk busy for most of an hour on a machine that was already short of memory, and was cancelled before it finished.

## how_to_apply

Start from the folders you already suspect. Skip dependency and cache folders, or measure them alone.
