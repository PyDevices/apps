# AGENTS.md

- Run the tests from this folder: `python -m unittest discover -s tests -p 'test_*.py' -v`. test_engine and test_game need nothing but Python; test_app needs LVGL and svgio for CPython, touchkit from the repository's `lib/` and medialink from omnipython's `lib/` (on `PYTHONPATH`). `CHESS_REQUIRE=1` makes a missing one a failure, as CI does.
- `engine.py` is a port of p4wn (public domain; see NOTICE). Keep its header and its structure, so a change can be checked against src/engine.js. Perft (`tests/test_engine.py`) is the check for any change to move generation: plant a fault and watch it fail before trusting a pass.
- MicroPython's sort isn't stable: any sort the search depends on breaks ties explicitly, or boards and desktops play different moves.
- `import chess` imports nothing else, and `main(scope)` loads the app's modules: keep it that way.
- The pieces and boards are drawn from SVG in `art.py`, once per square size. Keep to what svgio draws on a board (paths, circles, ellipses, rectangles, linear and radial gradients): no text, filters, clip paths or `<use>`. Draw new pieces yourself; never copy a chess site's or a set's.
- `tools/screens.py OUT_DIR [W H]` saves the board in every theme; `tools/run_desktop.py` opens it in a window.
- `package.json` is written by `tools/app_packages.py`; run it after adding a module.
- On a board, a search runs at a few hundred positions a second (about 100 times slower than a desktop): time levels on a board, not here. `LEVELS` caps each level from Casual up in milliseconds so the top one answers within about five seconds on an ESP32-S3.
- A board's sockets can't say which port they bound, so a board listens on `net.PORT`; a computer takes any free port. Firmware before OmniPython 0.8.2 has a frozen medialink without `Network`, and frozen modules come before `/lib` on `sys.path`.
- A king in check keeps a pulse tween in `App.tweens` for as long as the check lasts: wait on slides and fades only (`kind != "pulse"`), or a driver waits for ever.
- `ble.py` carries the same lines as `net.py` over a GATT service of its own. A board steps asyncio from `poll`, a computer runs it on a thread, and a browser page's event loop runs it. Test on MicroPython too: `bytearray` there can't `del` a slice. A browser can't list the computer it runs on, so testing a page against Windows needs another device's browser, such as Chrome on Android over adb; drive its chooser with `adb shell uiautomator dump` and taps, since the row must be tapped before Pair enables.
