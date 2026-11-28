---
type: Incident
happened_on: 2026-10-06
name: two-lockfiles-broke-the-build
title: Two package managers, two lockfiles, one broken build
---

## what_happened

One session installed with npm and another with pnpm. The two lockfiles disagreed, CI installed different versions than the workstation, and a day went into finding out why the tests only passed locally.
