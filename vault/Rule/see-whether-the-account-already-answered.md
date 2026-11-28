---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: see-whether-the-account-already-answered
origin: human
original_pt: Antes de responder a alguém por uma conta que mais de uma sessão opera, buscar o que a conta já mandou para essa pessoa, em respostas públicas e em mensagens diretas. Se houver algo, não responder nem mandar mensagem.
severity: medium
status: active
title: See whether the account already answered
APPLIES_TO:
  - "[[TaskKind/reply]]"
  - "[[Tool/social-network]]"
BORN_FROM:
  - "[[Incident/two-sessions-answered-the-same-comment]]"
IN_FAMILY:
  - "[[Family/external-actions]]"
---

Before replying to someone from an account that more than one session runs, search for what the account already sent to that person, in public replies and in direct messages. If there is anything, do not reply and do not message.

## why

Two sessions ran the same test account, and one replied to a comment the other had answered an hour before.

## how_to_apply

Search by sender and recipient, newest first, and open the list of conversations. The profile's reply tab is not enough: it loads only a few items. If a reply is already there, say so and at most suggest the next step.
