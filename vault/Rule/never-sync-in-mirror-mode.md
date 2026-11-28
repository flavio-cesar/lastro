---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: deny robocopy /mir | robocopy /purge | rsync --delete
name: never-sync-in-mirror-mode
origin: human
original_pt: Nunca copiar pasta em modo que apaga o que falta na origem (robocopy /MIR ou /PURGE, rsync --delete, limpar o destino antes). Copiar por cima e remover à mão o que saiu da origem.
severity: high
status: active
title: Never sync in mirror mode
APPLIES_TO:
  - "[[TaskKind/sync]]"
  - "[[Tool/file-sync]]"
BORN_FROM:
  - "[[Incident/mirror-sync-erased-what-only-the-destination-had]]"
IN_FAMILY:
  - "[[Family/destructive-operations]]"
---

Never copy folders with a mode that removes what is missing from the source: robocopy /MIR or /PURGE, rsync --delete, or wiping the destination first. Copy over the top and remove by hand what left the source.

## why

A mirror sync erased generated files a build step had written straight to the destination. The source never had them, and there was no recycle bin.

## how_to_apply

Before any sync, list the destination and ask: is there anything here that exists only here? Count the files in the destination before and after. Tell the owner when you remove anything, even a generated file.
