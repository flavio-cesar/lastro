---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: no-wildcard-internal-certificate-on-the-proxy
origin: human
original_pt: Nunca adicionar ao proxy reverso um site curinga com certificado interno. Prévias ficam num endereço fixo, e site que entra no ar ganha entrada exata.
review_reason: The server layout this rule was written for has changed. A person has to confirm that it still applies.
severity: high
status: under_review
title: No wildcard internal certificate on the reverse proxy
APPLIES_TO:
  - "[[TaskKind/deploy]]"
  - "[[Tool/reverse-proxy]]"
BORN_FROM:
  - "[[Incident/a-preview-certificate-was-served-to-a-second-site]]"
IN_FAMILY:
  - "[[Family/infrastructure]]"
---

Never add a wildcard site with an internal certificate to the reverse proxy. Previews live under one fixed address, and a site that goes live gets an exact entry of its own.

## why

A wildcard certificate policy covers every name that matches it. It was served to a second site on the same test server until the entry was removed.

## how_to_apply

After every reload of the proxy, read the issuer of the live site's certificate and undo the change if it is not the public authority.
