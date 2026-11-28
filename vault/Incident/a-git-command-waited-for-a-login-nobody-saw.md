---
type: Incident
happened_on: "2026"
name: a-git-command-waited-for-a-login-nobody-saw
title: A git command waited for a login nobody saw
---

## what_happened

An agent in a shell with no window ran a git command that needed credentials. A login window opened on the owner's screen in the middle of other work, and the agent's command sat waiting for it until it timed out.
