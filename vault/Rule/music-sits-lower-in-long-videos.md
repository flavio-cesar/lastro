---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: music-sits-lower-in-long-videos
origin: human
original_pt: No vídeo longo a trilha fica 4 dB mais baixa que no curto e o ambiente 3 dB mais baixo. Antes do render, a voz precisa estar pelo menos 6 dB acima de todo o resto nos 10% piores trechos de fala.
severity: medium
status: active
title: Music sits lower in long videos
APPLIES_TO:
  - "[[Project/video-channel]]"
  - "[[TaskKind/mix-long]]"
BORN_FROM:
  - "[[Incident/the-voice-of-a-long-video-got-lost-on-a-tv]]"
IN_FAMILY:
  - "[[Family/video-production]]"
---

In a long video the music sits 4 dB lower than in a short video and ambience 3 dB lower. Before rendering, the voice must be at least 6 dB over everything else in the worst 10% of speech.

## why

On a TV the voice of a long video was hard to follow: music, ambience and effects together ran over it in the hardest passages.

## how_to_apply

Measure the voice against music, ambience and effects together, second by second, and go on only if the 10th percentile is at least +6 dB. Long videos are often watched on a TV, and a desk monitor is not what that audience hears.
