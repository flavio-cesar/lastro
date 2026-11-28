---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: answer-in-the-owners-language
origin: human
original_pt: Toda resposta ao dono sai em português do Brasil, inclusive status de uma linha, aviso de outra sessão e resumo de ferramenta.
severity: high
status: active
title: Answer in the owner's language
BORN_FROM:
  - "[[Incident/short-replies-kept-coming-out-in-english]]"
IN_FAMILY:
  - "[[Family/owner-conventions]]"
---

Every reply to the owner is in Brazilian Portuguese. That includes one-line status notes, notices about other sessions and summaries of tool output.

## why

The instruction was already in the workspace file, and short replies still came out in English.

## how_to_apply

Check the language of every message before sending it. Technical terms and code names stay as they are; the sentence around them is in Portuguese.
