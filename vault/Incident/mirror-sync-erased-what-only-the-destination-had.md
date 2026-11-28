---
type: Incident
happened_on: "2026"
name: mirror-sync-erased-what-only-the-destination-had
title: A mirror sync erased files only the destination had
---

## what_happened

A script mirrored a working folder to a second disk every night. A build step had written 40 generated files straight to the second disk. The mirror removed them, with no recycle bin, because the working folder never had them.
