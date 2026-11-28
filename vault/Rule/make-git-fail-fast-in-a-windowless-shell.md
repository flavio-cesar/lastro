---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: make-git-fail-fast-in-a-windowless-shell
origin: human
original_pt: |-
  Em shell sem janela, rodar o git de modo que ele nunca espere por uma pessoa: desligar o prompt do terminal e o modo interativo do gerenciador de credenciais. Agente nunca pede token ao gerenciador.
severity: medium
status: active
title: Make git fail fast in a shell with no window
APPLIES_TO:
  - "[[Tool/git]]"
BORN_FROM:
  - "[[Incident/a-git-command-waited-for-a-login-nobody-saw]]"
IN_FAMILY:
  - "[[Family/tool-quirks]]"
---

In a shell with no window, run git so that it never waits for a person: turn off the terminal prompt and the credential helper's interactive mode. An agent never asks the credential helper for a token.

## why

A git command run by an agent opened a login window on the owner's screen and sat waiting for an answer until it timed out.

## how_to_apply

Set GIT_TERMINAL_PROMPT=0 and GCM_INTERACTIVE=never. Read a public repository with the credential helper switched off. When a token is needed, pass it in an environment variable for that one command and keep it out of URLs and arguments.
