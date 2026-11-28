---
type: Rule
confirmed_on: 2026-09-19
created_on: 2026-09-18
enforce: deny git push --force | git push -f
name: no-force-push-on-shared-branches
origin: human
severity: high
status: active
title: No force-push on shared branches
APPLIES_TO:
  - "[[TaskKind/push]]"
  - "[[Tool/git]]"
BORN_FROM:
  - "[[Incident/force-push-erased-review-fixes]]"
IN_FAMILY:
  - "[[Family/destructive-commands]]"
---

Never force-push to a branch other people pull from. Add a new commit, or use --force-with-lease on a branch that is yours alone.

## why

A force-push silently discards commits that exist only on the remote. It cost a reviewer's work once and nobody noticed for a day.

## how_to_apply

Before any push that rewrites history, check who else has pushed to the branch. If anyone has, stop and ask.
