---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: parallel-agents-work-in-separate-worktrees
origin: human
original_pt: Agentes que escrevem código em paralelo ganham cada um a sua worktree do git. Nunca dois na mesma worktree ao mesmo tempo, mesmo em arquivos diferentes.
severity: medium
status: active
title: Parallel agents work in separate worktrees
APPLIES_TO:
  - "[[TaskKind/parallel-work]]"
  - "[[Tool/git]]"
BORN_FROM:
  - "[[Incident/two-agents-shared-one-worktree]]"
IN_FAMILY:
  - "[[Family/agent-coordination]]"
---

Agents that write code in parallel each get a git worktree of their own. Never run two of them in the same worktree at the same time, even on different files.

## why

Two agents committed at the same moment in one worktree and one commit absorbed the other's staged files under the wrong message.

## how_to_apply

Add one worktree per agent and merge afterwards, or run them one after the other. If they already collided, the files are in the last commit: do not rewrite history while another agent is still committing.
