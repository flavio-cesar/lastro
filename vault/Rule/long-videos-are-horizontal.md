---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: long-videos-are-horizontal
origin: human
original_pt: Vídeo longo é horizontal, 16:9, 1920x1080. Vertical só para vídeo curto.
severity: medium
status: active
title: Long videos are horizontal
APPLIES_TO:
  - "[[Project/video-channel]]"
  - "[[TaskKind/render]]"
BORN_FROM:
  - "[[Incident/a-long-video-kept-the-vertical-preset]]"
IN_FAMILY:
  - "[[Family/video-production]]"
---

A long video is rendered horizontal, 16:9, 1920x1080. Vertical is for short videos only.

## why

A long video was rendered with the vertical preset of the short video made just before it, and the mistake was only caught in review.

## how_to_apply

If a request for a long video says vertical, confirm before producing. Titles, captions and the thumbnail are laid out for a wide screen.
