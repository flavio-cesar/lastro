---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: two-agent-tabs-per-browser
origin: human
original_pt: No máximo 2 abas do agente por navegador. Antes de abrir a terceira, fechar a mais antiga já concluída. Nunca fechar no meio de upload, agendamento ou geração.
severity: medium
status: active
title: At most two agent tabs per browser
ANCHORED_ON:
  - "[[Anchor/the-workstation-has-16-gb]]"
APPLIES_TO:
  - "[[Tool/browser]]"
BORN_FROM:
  - "[[Incident/the-machine-froze-while-it-paged-to-disk]]"
IN_FAMILY:
  - "[[Family/machine-memory]]"
---

Keep at most two tabs of your own open in each browser. Before opening a third, close the oldest one you have finished with. Never close a tab in the middle of an upload, a scheduling step or a generation.

## why

Forgotten work tabs and idle preview servers filled the memory, and the machine froze while it paged to disk.

## how_to_apply

Tabs the owner opened stay. Keep track of the tabs you opened and touch only those.
