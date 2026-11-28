---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: music-stays-audible-in-short-videos
origin: human
original_pt: |-
  No vídeo curto a trilha tem de ser ouvida no celular: cerca de 13 dB abaixo da voz. Não abaixar mais que isso.
severity: low
status: active
title: Music stays audible in short videos
APPLIES_TO:
  - "[[Project/video-channel]]"
  - "[[TaskKind/mix-short]]"
BORN_FROM:
  - "[[Incident/a-short-video-sounded-as-if-it-had-no-music]]"
CONFLICTS_WITH:
  - "[[Rule/music-sits-lower-in-long-videos]]"
IN_FAMILY:
  - "[[Family/video-production]]"
---

In a short video the music bed has to be heard on a phone: keep it about 13 dB under the voice. Do not push it further down.

## why

With the bed mixed too far under the voice, the video sounded as if it had no music.

## how_to_apply

Pick the track for the mood of each part of the story, from the tracks the owner approved. Let the strong moment land on the turn of the story, after a short silence.
