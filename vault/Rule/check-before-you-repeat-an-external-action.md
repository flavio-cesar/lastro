---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: check-before-you-repeat-an-external-action
origin: human
original_pt: Antes de refazer post, resposta, comentário, mensagem ou formulário, abrir o perfil, a conversa ou a pasta de enviados e procurar o texto exato. Só refazer se não estiver lá.
severity: high
status: active
title: Check before you repeat an external action
APPLIES_TO:
  - "[[TaskKind/post]]"
  - "[[TaskKind/reply]]"
  - "[[Tool/social-network]]"
BORN_FROM:
  - "[[Incident/a-post-went-out-twice]]"
IN_FAMILY:
  - "[[Family/external-actions]]"
---

Before redoing a post, a reply, a comment, a message or a form, open the profile, the thread or the sent folder and look for the exact text. Redo it only if it is not there.

## why

A post went out twice because the agent took an error message for a failure and posted again without looking.

## how_to_apply

After you click send, wait for the confirmation before leaving the page. Reload and wait about 30 seconds: a post can show up late. After redoing, check again that there is only one. Never report that something was posted once without having looked.
