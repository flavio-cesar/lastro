---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: work-frames-stay-off-the-cloud-drive
origin: human
original_pt: Quadros extraídos, recortes, máscaras e stills de revisão ficam só no disco local. Para a nuvem vão o projeto final, o bruto, o código e os documentos.
severity: medium
status: active
title: Work frames stay off the cloud drive
ANCHORED_ON:
  - "[[Anchor/the-backup-uploads-what-git-ignores]]"
APPLIES_TO:
  - "[[TaskKind/upload]]"
  - "[[Tool/cloud-backup]]"
BORN_FROM:
  - "[[Incident/work-images-flooded-the-cloud-drive]]"
CONFLICTS_WITH:
  - "[[Rule/save-the-work-to-the-cloud-at-session-end]]"
IN_FAMILY:
  - "[[Family/cloud-storage]]"
---

Extracted frames, cut-outs, masks and review stills stay on the local disk. Only the final project, the raw footage, the code and the documents go to the cloud drive.

## why

Tens of thousands of work images and whole virtual environments were uploaded because the backup script sends everything version control ignores.

## how_to_apply

Leave frame folders out of every upload. A project that is no longer active goes up as one compressed archive. Keep the raw footage before removing frames: frames are rebuilt from it.
