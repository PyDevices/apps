# What an applibs.app app must provide

## The folder

| Requirement | Enforced by |
|---|---|
| A folder directly under `apps/`, with an `app.json` | [`launcher.py`](../../lib/applibs/app/launcher.py) lines 590–630 |
| `app.json` is a JSON object | [`index.py`](../../lib/applibs/app/index.py) line 49 |
| `name` is the app's name; the folder's name is the default | [`launcher.py`](../../lib/applibs/app/launcher.py) line 625 |
| `title` is the text a home screen shows; the name is used when it's missing | [`home.py`](../../lib/applibs/app/home.py) line 18 |
| `apps/` has an `__init__.py`. Every app's package installs it, the launcher writes one if it can, and where it can't it says so and carries on | [`launcher.py`](../../lib/applibs/app/launcher.py) `_ensure_init()` |
| `needs` lists what the app can't start without: modules (`"audiomp3"`) and attributes of modules (`"os.dupterm"`). Where one is missing the launcher leaves the app out and says why, so no home screen offers it | [`launcher.py`](../../lib/applibs/app/launcher.py) `lacks()` and `scan()` |
| `screen` is the smallest screen the app is made for, as `[width, height]` in pixels (`[800, 480]`). On a smaller display the launcher leaves the app out and says why, so no home screen offers it, and opening it by name raises `ValueError` with the same reason. With no display open, any size will do | [`launcher.py`](../../lib/applibs/app/launcher.py) `too_small()` and `scan()` |
| An `app.json` with no `__init__.py` is refused in a frozen build | [`index.py`](../../lib/applibs/app/index.py) line 136 |

## A module app

| Requirement | Enforced by |
|---|---|
| `__init__.py` defines `main(scope)` | [`launcher.py`](../../lib/applibs/app/launcher.py) line 841 |
| Import has no effect beyond defining `main` | Convention; the launcher imports the app as `apps.<folder>` ([`launcher.py`](../../lib/applibs/app/launcher.py) line 630) |
| Timers made during `main` start when it returns | [`launcher.py`](../../lib/applibs/app/launcher.py) lines 843–844 |
| Everything made goes through `scope`, and `scope.close()` returns `[]` | [`scope.py`](../../lib/applibs/app/scope.py) line 469 |
| Background work uses `scope.worker`; results return through `done` on the main thread | [`worker.py`](../../lib/applibs/app/worker.py) line 164 |

## A plain script

| Requirement | Enforced by |
|---|---|
| `app.json` has `"script": "<module>"`; the script builds its own `App` | [`launcher.py`](../../lib/applibs/app/launcher.py) lines 626–628 |
| Choosing a script restarts the program into it | [applibs.app README](../../lib/applibs/app/README.md#a-plain-script) |
| While a script runs the board has no WebREPL, unless `boot.py` started it (a board set up with `mcuctl wifi enable` does): the script starts before Wi-Fi and WebREPL come up, so connect again when the script quits | [`apps/home/main.py`](../../apps/home/main.py) |
| A program that builds its own launcher calls `applibs.app.run_pending_script()` first in `main.py` | [applibs.app README](../../lib/applibs/app/README.md#a-plain-script) |
| CircuitPython boards can't run scripts | [`launcher.py`](../../lib/applibs/app/launcher.py) line 375 |

## Fields a home screen reads

These place the app on a home screen, and `icon` is required for an app with a tile; the rest are optional. The apps repo's [Home](../../apps/home/__init__.py) reads them.

| Field | Meaning | Read by |
|---|---|---|
| `category` | The page the app's tile is on, and its tab. Pages are in alphabetical order. The board's own apps say `"System"`. No category: the app is on a "More" page, last. | [`apps/home/__init__.py`](../../apps/home/__init__.py) lines 123–127 |
| `icon` | A Material Symbols name from the [icons](https://github.com/PyDevices/omnipython/tree/main/packages/icons) package (`icons.names()`), such as `"audio_file"`. Required on every app with a tile: the index build and Home refuse an app without one, or one the icons package doesn't have. | [`lib/applibs/app/index.py`](../../lib/applibs/app/index.py), [`apps/home/__init__.py`](../../apps/home/__init__.py) |
| `color` | The tile's colour as `"#RRGGBB"`. Default `"#44505E"`. | [`apps/home/__init__.py`](../../apps/home/__init__.py) line 111 |
| `tile` | `false` keeps the app off the pages. Default `true`. | [`apps/home/__init__.py`](../../apps/home/__init__.py) line 121 |

## Fields Files reads

| Field | Meaning | Read by |
|---|---|---|
| `opens` | The file types the app opens, as endings with the dot, such as `[".mp3"]`. A file of one of these types gets Open in [Files](../../apps/files/__init__.py), which starts the app with `scope.at` set to the file's path. | [`apps/files/browse.py`](../../apps/files/browse.py) `openers()` |

## Fields the install reads

| Field | Meaning | Read by |
|---|---|---|
| `downloads` | Files the app needs that this repository doesn't keep, as `{"<path in the app>": "<https URL>"}`. omip fetches them with the rest, and leaves a copy that matches the sha256 `tools/app_packages.py` writes for each alone. | [`tools/app_packages.py`](../../tools/app_packages.py) |
| `bundle` | `false` leaves the app out of the lines that install every app (`omip.install("apps")`, `omip.install("github:PyDevices/apps/apps")` and `pip install omnipython-apps`) and from `apps-small`, for an app made for one board; it installs by name. Default `true`. | [`tools/app_packages.py`](../../tools/app_packages.py) `in_bundle()` |
