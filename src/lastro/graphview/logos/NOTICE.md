# Agent logos on the map

The map draws an agent with its logo. These three files are the record of the
logos the page carries (`src/lastro/graphview/assets/render/logos.js` holds the
same path data, so the page also opens from disk; `tests/test_qa10_f2.py`
checks that the two never drift apart).

The marks belong to their companies. Lastro uses them only to say which agent a
node of the map stands for: no endorsement by, or affiliation with, any of them
is meant. Each file keeps the original path data unchanged; only the wrapper
(`<svg viewBox="0 0 24 24">`, no size, no colour) was made the same for the three.

| File | Mark of | Source | Licence of the drawing |
|---|---|---|---|
| `claude.svg` | Claude, Anthropic | Simple Icons 16.40.0, `icons/claude.svg` (https://simpleicons.org, https://github.com/simple-icons/simple-icons) | CC0 1.0 |
| `openai.svg` | OpenAI (Codex, ChatGPT) | Simple Icons 15.0.0, `icons/openai.svg`; later releases of Simple Icons no longer carry it | CC0 1.0 |
| `antigravity.svg` | Google Antigravity | Lobe Icons 1.107.0 (`@lobehub/icons-static-svg`, `icons/antigravity.svg`, https://github.com/lobehub/lobe-icons), the one-colour version of the arch-shaped "A"; Simple Icons has no Antigravity logo | MIT, notice below |

Logos for other agents live with the person's own workspace, not here: see
`docs/logos-dos-agentes.md`.

## Lobe Icons licence (MIT)

    MIT License

    Copyright (c) 2023 LobeHub

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.
