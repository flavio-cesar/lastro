---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: big-research-goes-to-the-agent-with-spare-quota
origin: human
original_pt: Pesquisa grande, varredura e primeira versão vão primeiro para o agente com cota folgada. O agente principal planeja, decide e revisa.
severity: medium
status: active
title: Big research goes to the agent with spare quota
ANCHORED_ON:
  - "[[Anchor/the-second-agent-has-spare-quota]]"
APPLIES_TO:
  - "[[TaskKind/research]]"
BORN_FROM:
  - "[[Incident/research-used-up-the-main-agents-allowance]]"
IN_FAMILY:
  - "[[Family/agent-coordination]]"
---

Large research, surveys and first drafts go first to the agent with quota to spare. The main agent plans, decides and reviews.

## why

One research job used up most of the main agent's usage allowance and left planning and review waiting for the reset.

## how_to_apply

Ask for a source per fact and for an explicit 'not found' where there is none. For web research on a deadline, start a small sub-agent at the same time and use whichever answers first.
