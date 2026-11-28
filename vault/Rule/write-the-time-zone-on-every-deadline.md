---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: write-the-time-zone-on-every-deadline
origin: human
original_pt: |-
  Em todo prazo, cronograma ou registro com hora, escrever o fuso por extenso. Não tomar o relógio do sistema pela hora que o dono quer dizer: calcular a partir do UTC.
severity: medium
status: active
title: Write the time zone on every deadline
APPLIES_TO:
  - "[[TaskKind/schedule]]"
BORN_FROM:
  - "[[Incident/a-deadline-note-carried-the-wrong-hour]]"
IN_FAMILY:
  - "[[Family/owner-conventions]]"
---

On every deadline, schedule or log entry with a time, write the time zone out. Do not take the system clock for the time the owner means: work it out from UTC.

## why

The system clock and the owner's deadlines are in different time zones, and a note written from the system clock carried the wrong hour.

## how_to_apply

For a critical time, give it in the owner's zone, in UTC and on the system clock.
