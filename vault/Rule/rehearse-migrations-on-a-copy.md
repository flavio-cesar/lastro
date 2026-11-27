---
type: Rule
confirmed_on: 2026-10-22
created_on: 2026-10-21
enforce: none
name: rehearse-migrations-on-a-copy
origin: human
severity: high
status: active
title: Rehearse migrations on a copy
APPLIES_TO:
  - "[[TaskKind/migrate]]"
BORN_FROM:
  - "[[Incident/migration-dropped-a-live-column]]"
IN_FAMILY:
  - "[[Family/destructive-commands]]"
---

Run every schema migration against a fresh copy of the database before it touches the shared one.

## why

A migration that looked safe dropped a column that still held data.

## how_to_apply

Restore the latest backup into a scratch database, run the migration there, compare row counts, and only then run it for real.
