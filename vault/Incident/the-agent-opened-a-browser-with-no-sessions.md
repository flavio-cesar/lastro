---
type: Incident
happened_on: "2026"
name: the-agent-opened-a-browser-with-no-sessions
title: The agent opened a browser where nothing was signed in
---

## what_happened

The agent started a task in a fresh browser window. The accounts the task needed were logged in only in the debug browser, so every page asked for a login and the task stopped there.
