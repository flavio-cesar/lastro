---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: one-video-with-other-languages-as-audio-tracks
origin: human
original_pt: Nunca renderizar um segundo vídeo para outro idioma. Cada vídeo é renderizado uma vez e cada outro idioma entra como faixa de áudio extra, ajustada à duração do original.
severity: medium
status: active
title: One video, with other languages as extra audio tracks
APPLIES_TO:
  - "[[Project/video-channel]]"
  - "[[TaskKind/post]]"
  - "[[TaskKind/render]]"
BORN_FROM:
  - "[[Incident/second-language-videos-rendered-for-nothing]]"
IN_FAMILY:
  - "[[Family/video-production]]"
SUPERSEDES:
  - "[[Rule/every-short-video-also-goes-out-in-a-second-language]]"
---

Never render a second video for another language. Each video is rendered once, and every other language is an extra audio track fitted to the length of the original.

## why

Four second-language videos were rendered for nothing: the platform takes one video with extra audio tracks.

## how_to_apply

For the other language produce only the script, the voice and the mixed audio file. Keep one folder per video, with the extra track in it. Check that the track is there before scheduling.
