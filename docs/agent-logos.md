# Agent logos on the map

The map draws each agent with its logo. Claude, Codex (OpenAI) and Antigravity come with Lastro. For any other agent, put its logo in a folder of your workspace:

1. **Where:** a `logos/` folder beside your `workspace.yaml`.
   ```
   my-workspace/
     workspace.yaml
     logos/
       cursor.svg
       gemini-cli.png
   ```
2. **File name:** the agent's name as the map shows it, in lowercase, without accents, with `-` for spaces and any other sign. "Cursor" becomes `cursor.svg`; "Gemini CLI" becomes `gemini-cli.png`. Only `a-z`, digits, `-` and `_`.
3. **Format:** `.svg` (best), `.png` or `.webp`. Square, transparent background, at most 512 KB. PNG or WebP at least 256 x 256 px. SVG with a `viewBox` and no script.
4. **To replace a logo that comes with Lastro:** use `claude.svg`, `openai.svg` or `antigravity.svg` in the same folder; the folder's file wins.
5. **Check:** reload the map in the app (`lastro app --workspace workspace.yaml`) and pick "What is always read?": the agent shows its logo. Without a valid file it shows a seal with its initial.

The logo is drawn as it is, cut to a circle. Download it from a source that allows the use (the company's press kit, or Simple Icons, https://simpleicons.org) and keep its licence with it. The marks belong to their companies.

The app serves the folder read only (`GET /logos/` lists it, `GET /logos/<file>` gives one file) and never a file outside it. The logos that come with Lastro, with their sources and licences: `src/lastro/graphview/logos/NOTICE.md`.
