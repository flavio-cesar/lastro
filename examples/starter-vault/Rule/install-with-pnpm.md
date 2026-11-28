---
type: Rule
confirmed_on: 2026-10-07
created_on: 2026-10-06
enforce: none
name: install-with-pnpm
origin: human
severity: medium
status: active
title: Install with pnpm
ANCHORED_ON:
  - "[[Anchor/workstation-package-manager]]"
APPLIES_TO:
  - "[[Project/workstation]]"
  - "[[TaskKind/install]]"
BORN_FROM:
  - "[[Incident/two-lockfiles-broke-the-build]]"
IN_FAMILY:
  - "[[Family/package-management]]"
SUPERSEDES:
  - "[[Rule/install-with-npm]]"
---

Install dependencies with pnpm, never with npm or yarn, so the project keeps a single lockfile.

## why

Two package managers produced two lockfiles that disagreed, and CI built something different from the workstation.

## how_to_apply

Run pnpm install. If a guide says npm, use the pnpm equivalent.
