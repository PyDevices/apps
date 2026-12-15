# AGENTS.md

- Run the tests from this folder: `python -m unittest discover -s tests -p 'test_*.py' -v`. They need LVGL, audiodsp (with `audiovoices`) and omnipython for CPython; applibs.ui.controls and applibs.app come from the repository's `lib/`. `FMSYNTH_REQUIRE=1` makes a missing LVGL a failure, as CI does.
- `tests/panel_check.py` drives the whole panel with no window, on CPython or unix MicroPython; `tests/screens.py OUT_DIR [W H]` saves every page as raw RGB565 and `tests/raw_to_png.py` turns them into PNGs. Below `SCREEN` (800 x 480) it checks the app refuses instead; `tests/test_screens.py` runs it at each size. `SCREEN` and `app.json`'s `"screen"` must agree.
- `import fmsynth` imports nothing else, and `main(scope)` loads the app's modules: keep it that way.
- Every control on screen comes from applibs.ui.controls (`lib/applibs/ui/controls`). When one is missing, add it there, generically, not here.
- The bank in `patches/` is built by `tools/make_bank.py` from readable definitions, and `tests/test_make_bank.py` checks the file matches. Change a voice there, then run it. Never add factory banks or anyone else's published patches.
- The voice and bank code follows the published 155-byte voice and 4104-byte bulk-dump formats. Write it from the format, not from another synthesizer's source.
- `package.json` is written by `tools/app_packages.py`; run it after adding a module.
