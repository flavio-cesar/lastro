---
type: Incident
happened_on: 2026-10-21
name: migration-dropped-a-live-column
title: A migration dropped a column that still held data
---

## what_happened

A schema migration ran straight against the shared database. It dropped a column that still held data, and the most recent backup was a day old.
