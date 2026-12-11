# Static demo

The app on the invented notebook, with no server: `python tools/build_static_demo.py site` writes it, `python -m http.server -d site` serves it, and `.github/workflows/pages.yml` publishes it to GitHub Pages on every push to `main`.

Decisions, saved notes and new rules stay in the open tab; a reload starts again. `tests/test_static_demo.py` checks the export and the three screens in Chrome.
