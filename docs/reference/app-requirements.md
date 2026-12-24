# What an applibs.app app must provide

Every `app.json` in `apps/` and `programs/` is validated against [`apps/app.schema.json`](../../apps/app.schema.json) (JSON Schema draft 2020-12, unknown keys refused) and its folder by [`tools/app_packages.py`](../../tools/app_packages.py) `--check`.

## The folder

| Requirement | Enforced by |
|---|---|
| A folder directly under `apps/`, with an `app.json` | [`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.scan()`, [`tools/app_packages.py`](../../tools/app_packages.py) |
| `app.json` is a JSON object matching [`apps/app.schema.json`](../../apps/app.schema.json), with no unknown keys | [`tools/app_packages.py`](../../tools/app_packages.py) `validate_app_json()`, [`index.py`](../../lib/applibs/app/index.py) `collect()` |
| `name` is the app's identifier, matching its folder's name | [`tools/app_packages.py`](../../tools/app_packages.py) `validate_app_json()`, [`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.scan()` |
| `title` is the non-empty text a home screen and the status bar show | [`tools/app_packages.py`](../../tools/app_packages.py) `validate_app_json()`, [`home.py`](../../lib/applibs/app/home.py), [`shell.py`](../../lib/applibs/app/shell.py) |
| `apps/` has an `__init__.py`. Every app's package installs it, the launcher writes one if it can, and where it can't it says so and carries on | [`launcher.py`](../../lib/applibs/app/launcher.py) `_ensure_init()` |
| `needs` lists what the app can't start without: modules (`"audiomp3"`), single-dot module attributes (`"svgio.Buffer"`), or `\|`-separated alternatives (`"framebuf\|pygraphics"`). Where an entry isn't met the launcher leaves the app out and says why, so no home screen offers it | [`launcher.py`](../../lib/applibs/app/launcher.py) `lacks()`, `_has()` and `Launcher.scan()`, [`tools/app_packages.py`](../../tools/app_packages.py) |
| `screen` is the smallest screen the app is made for, as `[width, height]` in pixels (`[800, 480]`). On a smaller display the launcher leaves the app out and says why, so no home screen offers it, and opening it by name raises `ValueError` with the same reason. With no display open, any size will do | [`launcher.py`](../../lib/applibs/app/launcher.py) `too_small()` and `Launcher.scan()` |
| A module app has `__init__.py`; a script app names an existing `<script>.py` | [`tools/app_packages.py`](../../tools/app_packages.py) `validate_app_json()`, [`index.py`](../../lib/applibs/app/index.py) `freeze_apps()` |

## A module app

| Requirement | Enforced by |
|---|---|
| `__init__.py` defines `main(scope)` | [`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.switch()` |
| Import has no effect beyond defining `main` | [`tools/import_every_app.py`](../../tools/import_every_app.py); the launcher imports the app as `apps.<folder>` ([`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.scan()`) |
| Timers made during `main` start when it returns | [`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.switch()` |
| Everything made goes through `scope`, and `scope.close()` returns `[]` | [`scope.py`](../../lib/applibs/app/scope.py) `AppScope.close()` |
| Background work uses `scope.worker`; results return through `done` on the main thread | [`worker.py`](../../lib/applibs/app/worker.py) `Worker.submit()` |

## A plain script

| Requirement | Enforced by |
|---|---|
| `app.json` has `"script": "<module>"`, naming `<module>.py` in the app's folder; the script builds its own `App` | [`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.scan()`, [`tools/app_packages.py`](../../tools/app_packages.py) `validate_app_json()` |
| Choosing a script restarts the program into it | [applibs.app README](../../lib/applibs/app/README.md#plain-scripts) |
| While a script runs the board has no WebREPL, unless `boot.py` started it (a board set up with `mcuctl wifi enable` does): the script starts before Wi-Fi and WebREPL come up, so connect again when the script quits | [`apps/home/main.py`](../../apps/home/main.py) |
| A program that builds its own launcher calls `applibs.app.run_pending_script()` first in `main.py` | [applibs.app README](../../lib/applibs/app/README.md#plain-scripts) |
| CircuitPython boards can't run scripts while CIRCUITPY is mounted read-only | [`launcher.py`](../../lib/applibs/app/launcher.py) `Launcher.scan()` |

## Fields a home screen reads

These place the app on a home screen, and `icon` is required unless `tile` is `false`; the rest are optional. [Home](../../apps/home/__init__.py) and Clock's app wheel ([`apps/clock/home.py`](../../apps/clock/home.py)) read them.

| Field | Meaning | Read by |
|---|---|---|
| `category` | The page the app's tile is on, and its tab. Pages are in alphabetical order. The board's own apps say `"System"`. No category: the app is on a `"More"` page, last. | [`apps/home/__init__.py`](../../apps/home/__init__.py) `_pages()`, [`apps/clock/home.py`](../../apps/clock/home.py) `in_order()` |
| `icon` | A Material Symbols name from the [icons](https://github.com/PyDevices/omnipython/tree/main/packages/icons) package (`icons.names()`), such as `"audio_file"`. Required on every app with a tile: package checks, the index build and Home refuse an app without one, or one the `icons` package doesn't have. | [`tools/app_packages.py`](../../tools/app_packages.py) `validate_app_json()`, [`lib/applibs/app/index.py`](../../lib/applibs/app/index.py) `check_icon()`, [`apps/home/__init__.py`](../../apps/home/__init__.py) `_tile()` |
| `color` | The tile's colour as `"#RRGGBB"`. Default `"#44505E"`. | [`apps/home/__init__.py`](../../apps/home/__init__.py) `_tile()` |
| `tile` | `false` keeps the app off Home's pages and Clock's app wheel. Default `true`. | [`apps/home/__init__.py`](../../apps/home/__init__.py) `_pages()`, [`apps/clock/home.py`](../../apps/clock/home.py) `in_order()` |

## Fields the shell reads

| Field | Meaning | Read by |
|---|---|---|
| `bar` | `"shell"` (the default) shows the status bar above the app; `"own"` gives the whole screen to an app that draws its own bar; `"none"` gives the whole screen with a corner Home button. | [`lib/applibs/app/shell.py`](../../lib/applibs/app/shell.py) `Shell.bar_mode()` |
| `second_screen` | `false` keeps the app on the board's own screen while Cast only or Split is active. Default `true`. | [`lib/applibs/app/shell.py`](../../lib/applibs/app/shell.py) `Shell.second_screen()` |
| `split` | Controller shown on the board's screen while the app runs on a second screen in Split mode: `"gamepad"`, `"midi"`, or `"own"` (calls `split(scope, surface)` in the app). Omitted apps get the trackpad, or `"midi"` when they follow MIDI in. | [`lib/applibs/app/shell.py`](../../lib/applibs/app/shell.py) `Shell.control()`, [`lib/applibs/ui/split.py`](../../lib/applibs/ui/split.py) |

## Fields Files reads

| Field | Meaning | Read by |
|---|---|---|
| `opens` | The file types the app opens, as endings starting with a dot, such as `[".mp3"]`. A file of one of these types gets Open in [Files](../../apps/files/__init__.py), which starts the app with `scope.at` set to the file's path. | [`lib/applibs/app/openwith.py`](../../lib/applibs/app/openwith.py) `handlers()` |

## Fields the install reads

| Field | Meaning | Read by |
|---|---|---|
| `downloads` | Files the app needs that this repository doesn't keep, as `{"<path in the app>": "<https URL>"}`. omip fetches them with the rest, and leaves a copy that matches the sha256 `tools/app_packages.py` writes for each alone. | [`tools/app_packages.py`](../../tools/app_packages.py) `render()` |
| `bundle` | `false` leaves the app out of the board bundles (`omip.install("apps")`, `omip.install("github:PyDevices/apps/apps")` and `apps-small`), for a large or single-board app installed by name. `pip install --pre omnipython-apps` still carries every app. Default `true`. | [`tools/app_packages.py`](../../tools/app_packages.py) `in_bundle()` |
