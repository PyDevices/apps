# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Battery: the charge, the battery's voltage, the charger and USB, and the
screen's brightness.

The battery is the board's ``battery`` role, as the status bar reads it. A
charger that can be switched (the AXP2101's) gets a switch; one that can't
is only shown. The brightness slider is Settings' own, saved the same way, and
is only there where the backlight can dim (``applibs.app.backlight``).
"""

import lvgl as lv
from applibs.app import backlight
from applibs.ui.bar import battery_percent, board_battery

from applibs.ui import look as ui
from applibs.ui.setting import SettingRow


def lines(battery):
    """What the screen says about *battery*, one line each."""
    out = []
    pct = battery_percent(battery)
    out.append("%d%%" % pct if pct is not None else "No battery")
    v = battery.voltage
    if v is not None:
        out.append("Battery %.2f V" % v)
    state = getattr(battery, "battery_status", None)
    if state is None:
        state = "charging" if getattr(battery, "charging", False) else None
    if state:
        out.append("State: %s" % state)
    vbus = getattr(battery, "vbus_voltage", None)
    if vbus:
        out.append("USB %.2f V" % vbus)
    return out


def main(scope):
    try:
        battery = board_battery()
    except Exception as e:
        ui.missing(scope, "No battery", "The battery didn't answer: %r" % (e,))
        return
    if battery is None:
        ui.missing(scope, "No battery", "This board has no battery reading.")
        return
    root = scope.root
    root.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    root.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    root.set_style_pad_row(8, 0)
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    text = ui.label(root, "", ui.font, ui.WHITE)
    text.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)

    if hasattr(battery, "charger"):
        try:
            on = battery.charger()
        except Exception:
            on = False
        charge = SettingRow(root, "Charge", "switch", on, on_change=battery.charger, font=ui.small)
        charge.row.set_size(128, lv.SIZE_CONTENT)
        charge.row.set_style_pad_column(10, 0)
        charge.name.set_style_text_color(ui.MUTED, 0)

    if backlight.can_dim():
        ui.label(root, "Brightness", ui.small, ui.MUTED)
        slider = SettingRow(root, "", "slider", backlight.level(), lo=backlight.LOW, hi=backlight.FULL,
                            on_change=lambda value: backlight.set_level(value, save=False),
                            on_release=backlight.set_level)
        slider.row.set_size(min(scope.size[0] * 2 // 3, 240), 24)

    def tick(_t=None):
        try:
            text.set_text("\n".join(lines(battery)))
        except OSError as e:
            text.set_text("read failed: %r" % (e,))

    scope.every(2000, tick)
    tick()
