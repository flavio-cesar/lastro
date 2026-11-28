---
type: Incident
happened_on: "2026"
name: a-preview-certificate-was-served-to-a-second-site
title: A preview certificate was served to a second site
---

## what_happened

On a test server that hosts two sample sites, a wildcard entry with an internal certificate was added to the reverse proxy to serve previews. The proxy began to serve that certificate for the second site as well, and browsers showed a certificate error there until the entry was removed. A plain status check did not show the cause.
