# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Home Assistant: a wall panel for the lights, switches and sensors in it.

Each entity is a tile with its name and state. A tap toggles a light,
switch, fan, cover or input boolean, plays or pauses a media player,
and runs a scene, script or button; a sensor's tile shows its value. Lit
tiles are teal, ones that are off are grey, and ones Home Assistant
can't reach say so. The tiles refresh every few seconds, and right
after a tap.

Every request runs on ``scope.worker``, so a slow answer never holds the
screen up.

Two files in its data folder (``/data/homeassistant`` on the board) say
where Home Assistant is and how to sign in:

``config.json``
    ``{"url": "http://homeassistant.local:8123"}``. Two more keys are
    optional: ``"entities"``, a list of entity ids to show in that order
    (without it, every entity a tap can act on and every sensor with a
    unit, by name), and ``"every"``, the seconds between refreshes (5).
``token``
    A long-lived access token and nothing else, made in Home Assistant
    under your profile, Security. It has a file of its own so it can be
    copied on as it is, and so ``config.json`` can be shared without it.
"""

import sys

import lvgl as lv

from applibs.app import data
from applibs.app import net as appnet
from applibs.app import wifi as net, settings
from applibs.ui import look as ui

from . import api

DEFAULTS = {"url": None, "entities": None, "every": 5}

GAP = 12  # between tiles, and round the grid
TILE_W = 220  # the narrowest a tile gets before the grid drops a column
TILE_H = 104

ON = ("on", "open", "opening", "playing", "home")
GONE = ("unavailable", "unknown")

state = None  # the open panel's state, for the console


def _shown(entity_id, value, unit):
    """What a tile says under the name."""
    if value in GONE:
        return value
    if api.action(entity_id) in ("turn_on", "press"):
        return "Tap to run"
    if unit:
        dot = value.find(".")
        if dot >= 0 and len(value) - dot > 2:
            # A rate or a reading with every digit the sensor sent: one decimal is plenty on a tile.
            try:
                value = "%.1f" % float(value)
            except ValueError:
                pass
        return "%s %s" % (value, unit)
    return value[:1].upper() + value[1:].replace("_", " ")


def _token(folder):
    """The token in *folder*'s ``token`` file, or None when there's none."""
    try:
        with open(data.join(folder, "token")) as f:
            return f.read().strip() or None
    except OSError:
        return None


def main(scope):
    global state
    if appnet.BROWSER and sys.platform != "emscripten":
        # MicroPython's page has a requests module, but no sockets under it.
        ui.missing(scope, "no network", "Home Assistant is reached over HTTP, and MicroPython's browser page has no "
                   "HTTP client. Run it on a board with Wi-Fi, on a computer or on the Pyodide page.")  # fmt: skip
        return
    conf = settings.config(scope, DEFAULTS)
    conf["token"] = _token(scope.data_dir)
    root = scope.root
    status = ui.status(scope)
    W, H = scope.size
    st = state = {
        "phase": "wifi",
        "rows": [],
        "tiles": {},
        "taps": 0,
        "errors": 0,
        "error": None,
    }
    w = scope.worker

    if not conf["url"] or not conf["token"]:
        # Nothing to do here until it's set up, on a screen or with a knob:
        # say how, with the Hide from Home button under it.
        ui.missing(scope, "Not set up", "Put Home Assistant's address in config.json in %s:\n\n"
                   '{"url": "http://homeassistant.local:8123"}\n\n'
                   "and an access token in a file named token beside it. Make the token in "
                   "Home Assistant under your profile, Security." % scope.data_dir)  # fmt: skip
        st["phase"] = "setup"
        return

    cols = max(1, (W - GAP) // (TILE_W + GAP))
    tile_w = (W - GAP * (cols + 1)) // cols

    grid = lv.obj(root)
    grid.remove_style_all()
    grid.set_size(W, H)
    grid.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
    grid.set_style_pad_all(GAP, 0)
    grid.set_style_pad_row(GAP, 0)
    grid.set_style_pad_column(GAP, 0)
    grid.set_scroll_dir(lv.DIR.VER)

    msg = ui.label(root, "joining Wi-Fi...", ui.font, ui.MUTED)
    msg.align(lv.ALIGN.CENTER, 0, 0)

    def tile(entity_id):
        b = lv.button(grid)
        b.set_size(tile_w, TILE_H)
        b.set_style_radius(14, 0)
        b.set_style_pad_all(12, 0)
        name = ui.label(b, "", ui.small, ui.WHITE)
        name.set_size(tile_w - 24, ui.small.line_height)
        name.set_long_mode(lv.label.LONG_MODE.DOTS)
        name.align(lv.ALIGN.TOP_LEFT, 0, 0)
        value = ui.label(b, "", ui.big, ui.WHITE)
        value.set_size(tile_w - 24, ui.big.line_height)
        value.set_long_mode(lv.label.LONG_MODE.DOTS)
        value.align(lv.ALIGN.BOTTOM_LEFT, 0, 0)
        b.add_event_cb(lambda e: tap(entity_id), lv.EVENT.CLICKED, None)
        return b, name, value

    def paint(row):
        entity_id, name, value, unit = row
        b, name_l, value_l = st["tiles"][entity_id]
        name_l.set_text(name)
        value_l.set_text(_shown(entity_id, value, unit))
        if value in GONE:
            color, text = ui.PANEL, ui.MUTED
        elif api.action(entity_id) is None:
            color, text = ui.PANEL, ui.WHITE
        elif value in ON:
            color, text = ui.ACCENT, ui.WHITE
        else:
            color, text = ui.KEY, ui.WHITE
        b.set_style_bg_color(color, 0)
        value_l.set_style_text_color(text, 0)

    def show(rows):
        ids = [r[0] for r in rows]
        if ids != [r[0] for r in st["rows"]]:
            # The set of entities changed: build the tiles again, in order.
            grid.clean()
            st["tiles"] = {}
            for entity_id in ids:
                st["tiles"][entity_id] = tile(entity_id)
        st["rows"] = rows
        for row in rows:
            paint(row)
        if rows:
            msg.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            msg.set_text("Home Assistant has nothing to show yet")
            msg.remove_flag(lv.obj.FLAG.HIDDEN)

    def refresh():
        if w.pending("states"):
            return

        def done(rows, error):
            if error is not None:
                st["errors"] += 1
                st["error"] = str(error)
                status.set_text("Can't reach Home Assistant: %s" % (error,))
                if not st["rows"]:
                    msg.set_text("Can't reach Home Assistant:\n%s" % (error,))
                return
            st["error"] = None
            status.set_text("%d in Home Assistant" % len(rows))
            show(rows)

        w.submit(lambda: api.states(conf), done, key="states")

    def tap(entity_id):
        tiles = st["tiles"]
        if api.action(entity_id) is None or entity_id not in tiles:
            refresh()
            return
        tiles[entity_id][2].set_text("...")

        def done(service, error):
            if error is not None:
                st["errors"] += 1
                status.set_text("%s: %s" % (entity_id, error))
            else:
                st["taps"] += 1
            refresh()

        w.submit(lambda: api.tap(conf, entity_id), done, key="tap:" + entity_id)

    def tick(t):
        if st["phase"] == "wifi":
            if not net.up():
                return
            st["phase"] = "ready"
            msg.set_text("asking Home Assistant...")
        refresh()

    scope.every(max(1, int(conf["every"])) * 1000, tick)
    tick(None)
