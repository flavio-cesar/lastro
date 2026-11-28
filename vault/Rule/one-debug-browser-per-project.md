---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: one-debug-browser-per-project
origin: human
original_pt: Cada projeto tem o seu navegador de depuração, com perfil próprio. Usar o do projeto em que se está trabalhando e nunca logar conta de um projeto no navegador de outro.
severity: high
status: active
title: One debug browser per project
ANCHORED_ON:
  - "[[Anchor/the-channel-has-its-own-browser]]"
APPLIES_TO:
  - "[[Tool/browser]]"
BORN_FROM:
  - "[[Incident/two-projects-kept-dropping-each-others-session]]"
IN_FAMILY:
  - "[[Family/browser-profiles]]"
SUPERSEDES:
  - "[[Rule/one-debug-browser-for-everything]]"
---

Each project has a debug browser of its own, with its own profile. Use the one that belongs to the project you are working on, and never sign an account of one project into the browser of another.

## why

A site would not keep two accounts logged in under one profile, and each login for one project dropped the session another project's scheduled check depended on.

## how_to_apply

Look up the project's browser before you navigate. Several agents share these browsers: touch only the tabs you opened.
