---
type: Incident
happened_on: "2026"
name: more-render-browsers-made-the-render-slower
title: More render browsers made the render slower
---

## what_happened

With memory almost full, starting more render browsers slowed the render down: each frame took about twice as long, because the system was paging. The busy disk came from paging, not from the render writing files.
