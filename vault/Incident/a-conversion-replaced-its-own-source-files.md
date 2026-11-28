---
type: Incident
happened_on: "2026"
name: a-conversion-replaced-its-own-source-files
title: A conversion script replaced its own source files
---

## what_happened

A helper script that converted files took its targets from the command line and wrote each result back to the path it had read. It was pointed at the source folder by mistake, and three source files were replaced by their converted versions. Two came back from a backup. The third had no backup and was pieced together from the history of an earlier agent session.
