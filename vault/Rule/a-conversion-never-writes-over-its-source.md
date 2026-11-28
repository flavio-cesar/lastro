---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: a-conversion-never-writes-over-its-source
origin: human
original_pt: Script de conversão ou transformação escreve em pasta de saída separada. Nunca escreve em caminho vindo de argumento sem conferir.
severity: high
status: active
title: A conversion never writes over its source
APPLIES_TO:
  - "[[TaskKind/convert]]"
BORN_FROM:
  - "[[Incident/a-conversion-replaced-its-own-source-files]]"
IN_FAMILY:
  - "[[Family/destructive-operations]]"
---

A script that converts or transforms files writes to a separate output folder. It never writes to a path it received as an argument without checking it first.

## why

A conversion script wrote its results back to the paths it had read and replaced three source files. One of them had no backup.

## how_to_apply

Back up any source that is not under version control before a script touches it. Compare the hash of the source afterwards. If a file is lost, look in the history of earlier agent sessions before giving it up: what an agent wrote is still there.
