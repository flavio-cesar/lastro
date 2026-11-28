---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: a-new-account-warms-up-before-it-posts-links
origin: human
original_pt: Conta sem histórico passa os primeiros dias sem link e com poucas interações. O agente não comenta em volume por ela nem repete o mesmo link.
severity: high
status: active
title: A new account warms up before it posts links
APPLIES_TO:
  - "[[TaskKind/post]]"
  - "[[TaskKind/reply]]"
  - "[[Tool/community-site]]"
BORN_FROM:
  - "[[Incident/a-test-account-was-hidden-in-its-first-week]]"
IN_FAMILY:
  - "[[Family/external-actions]]"
SUPERSEDES:
  - "[[Rule/a-test-account-may-post-from-its-first-day]]"
---

An account with no history spends its first days with no links and few interactions. An agent does not comment in volume from it, and does not repeat the same link.

## why

A test account run by an agent commented nine times and repeated the same link in several threads in its first week, and its profile on one network was hidden from everyone else.

## how_to_apply

Start with a few interactions a day and no links.
