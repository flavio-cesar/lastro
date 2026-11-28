---
type: Rule
confirmed_on: "2026"
created_on: "2026"
enforce: none
name: preview-locally-publish-on-the-projects-server
origin: human
original_pt: Não publicar página como artefato hospedado em serviço de terceiros, nem como versão privada para revisão. Prévia é local; a entrega vai para o servidor do próprio projeto.
severity: medium
status: active
title: Preview locally, publish on the project's own server
APPLIES_TO:
  - "[[TaskKind/publish-page]]"
BORN_FROM:
  - "[[Incident/a-draft-page-stayed-on-a-public-host]]"
IN_FAMILY:
  - "[[Family/owner-conventions]]"
---

Do not publish a page as a hosted artifact on a third-party service, not even as a private version for review. A preview runs locally, and the delivery goes to the project's own server.

## why

A draft published on a third-party host stayed public after the review until someone remembered to take it down.

## how_to_apply

Skip the hosted option even when the tool suggests it. Ask where to publish only if the project has no server.
