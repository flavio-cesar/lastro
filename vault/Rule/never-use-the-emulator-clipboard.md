---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: deny adb clipboard
name: never-use-the-emulator-clipboard
origin: human
original_pt: Nunca gravar na área de transferência dentro do emulador Android nem na do computador como atalho. Para digitar acento ou emoji, definir o texto do campo pela interface de acessibilidade.
severity: high
status: active
title: Never use the emulator's clipboard
ANCHORED_ON:
  - "[[Anchor/the-emulator-shares-its-clipboard]]"
APPLIES_TO:
  - "[[TaskKind/type-text]]"
  - "[[Tool/android-emulator]]"
BORN_FROM:
  - "[[Incident/the-emulators-clipboard-replaced-the-hosts]]"
IN_FAMILY:
  - "[[Family/tool-quirks]]"
---

Never write to the clipboard inside the Android emulator, and never set the host's clipboard as a shortcut. To type accented text or emoji, set the text of the field through the accessibility interface.

## why

The emulator syncs its clipboard with the host. A caption the agent pasted replaced what the owner had just copied, and that cannot be undone.

## how_to_apply

Use the project's helper that sets the field text directly. Touch only the emulator instance assigned to the agent.
