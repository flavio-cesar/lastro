---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: see-which-process-uses-a-folder-before-removing-it
origin: human
original_pt: Antes de apagar pasta de dados de aplicativo ou de perfil, conferir se algum processo em execução usa a pasta. Se usa, não apagar.
severity: high
status: active
title: See which process uses a folder before removing it
APPLIES_TO:
  - "[[TaskKind/cleanup]]"
BORN_FROM:
  - "[[Incident/a-cleanup-removed-the-profile-of-a-running-app]]"
IN_FAMILY:
  - "[[Family/destructive-operations]]"
---

Before removing a folder under the application-data or profile directories, check whether a running process uses it. If one does, do not remove it.

## why

A disk cleanup removed a folder that looked like a leftover cache and was the profile of a running application.

## how_to_apply

List the processes whose command line mentions the folder. A folder's name does not say what it is. To close a browser whose profile matters, ask it to close cleanly instead of ending the process.
