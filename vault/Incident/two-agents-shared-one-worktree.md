---
type: Incident
happened_on: "2026"
name: two-agents-shared-one-worktree
title: Two agents committed in the same worktree
---

## what_happened

Two agents were fixing unrelated bugs in the same git worktree of a sample project. Both staged and committed within the same minute, and one commit carried the other's files under the wrong message. Nothing was lost, but the history says the wrong thing about that work.
