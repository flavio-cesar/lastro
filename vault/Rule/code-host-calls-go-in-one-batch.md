---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: deny git ls-remote
name: code-host-calls-go-in-one-batch
origin: human
original_pt: Commit local à vontade. Push uma vez por sessão, no fim ou quando o dono mandar. Nada de chamada avulsa ao repositório remoto só para conferir. Se precisar de várias, juntar num pedido só e dizer antes quantas são.
severity: medium
status: active
title: Calls to the code host go in one batch
APPLIES_TO:
  - "[[TaskKind/push]]"
  - "[[Tool/git]]"
BORN_FROM:
  - "[[Incident/a-dozen-small-calls-buried-the-owner-in-prompts]]"
IN_FAMILY:
  - "[[Family/owner-conventions]]"
---

Commit locally as often as you like. Push once per session, at the end or when the owner says so. No one-off calls to the code host just to check something. If the work needs several calls, put them in one request and say first how many there are.

## why

Every call opened an approval prompt, and the owner runs several sessions at once. A session that made a dozen small calls was more than the owner could keep up with.

## how_to_apply

A push already prints the range it sent, so no remote listing is needed to confirm it. Creating a repository waits for a moment when the owner is already there. Do not change the app's permissions yourself.
