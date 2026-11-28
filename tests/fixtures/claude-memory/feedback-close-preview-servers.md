---
name: feedback-close-preview-servers
description: Close preview servers as soon as the check is done
metadata:
  type: feedback
---

Stop every preview server, watcher and background script the moment the check that needed it is done, not at the end of the session.

**Why:** Three idle preview servers from finished tasks left the machine without memory in the middle of a render.

**How to apply:** When a check needed a server, stop the server before the next step. At the end, list what this session started and make sure none of it is still running.
