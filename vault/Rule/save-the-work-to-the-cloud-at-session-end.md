---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: save-the-work-to-the-cloud-at-session-end
origin: human
original_pt: |-
  No fim de toda sessão, e antes de pausa longa, salvar na nuvem cada pasta que mudou: código e texto no repositório privado, mídia e brutos no drive. Segredo não vai para nuvem nenhuma.
severity: high
status: active
title: Save the work to the cloud at the end of every session
APPLIES_TO:
  - "[[TaskKind/upload]]"
  - "[[Tool/cloud-backup]]"
BORN_FROM:
  - "[[Incident/a-failed-disk-took-what-only-it-held]]"
IN_FAMILY:
  - "[[Family/cloud-storage]]"
---

At the end of every session, and before any long pause, save every folder that changed to the cloud: code and text to a private repository, media and raw files to the cloud drive. Secrets are never uploaded.

## why

A disk failed, and what existed only there was gone.

## how_to_apply

Run the backup script on each folder that changed and check that the hashes match. A push is not a deploy. Removing anything from the cloud needs the owner's word.
