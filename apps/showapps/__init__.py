# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show apps: every app on Home, under its tab, with a switch to show or hide it.

The apps are listed under Home's tabs, in Home's order: a card for each
category, its name at the top, then its apps. An app's switch is on while it has a tile on Home.
Flip as many as you like: each switch takes effect as you flip it, and Home
shows the result when you go back to it. The list is saved in the data root
for the whole device (`Launcher.hide <appkit.launcher.Launcher.hide>`).

An app hidden from its can't-run screen (``touchkit.ui.hide_button``) shows
the reason it gave under its name, and keeps it if you hide it again. Show
apps itself, Home and Settings are always shown, so there's always a way
back: their switches stay on and can't be flipped.
"""

import lvgl as lv

from touchkit import ui

CARD = 0x121826  # Home's card colour
#: The widest the list grows, so a big panel's rows stay readable.
MAX_W = 720
#: Apps always on Home besides this one and Home itself.
KEEP = ("settings",)
ALWAYS = "Always shown"


def groups(info):
    """The apps in *info* (each app's ``app.json``, by name) that have a tile
    on Home, under Home's tabs in Home's order.

    Categories go alphabetically, then the apps with none on a "More" tab;
    the apps in each go by name.

    Returns:
        list: ``[(category, [name, ...]), ...]``.
    """
    by_category = {}
    more = []
    for name in sorted(info):
        entry = info[name]
        if not entry.get("tile", True):
            continue
        category = entry.get("category")
        if category is None:
            more.append(name)
        else:
            by_category.setdefault(category, []).append(name)
    out = [(category, by_category[category]) for category in sorted(by_category)]
    if more:
        out.append(("More", more))
    return out


def kept(scope):
    """The names of the apps that can't be hidden: this one, Home, and `KEEP`."""
    out = set(KEEP)
    out.add(scope.name)
    home = getattr(scope.launcher, "home", None)
    if home:
        out.add(home)
    return out


def _card(parent, gap):
    c = ui.plain(lv.obj(parent))
    c.set_size(lv.pct(100), lv.SIZE_CONTENT)
    c.set_style_bg_color(lv.color_hex(CARD), 0)
    c.set_style_bg_opa(lv.OPA.COVER, 0)
    c.set_style_radius(12, 0)
    c.set_style_pad_all(gap, 0)
    c.set_style_pad_row(gap, 0)
    c.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    return c


def _wrapped(parent, text, font, color):
    lbl = ui.label(parent, text, font, color)
    lbl.set_width(lv.pct(100))
    lbl.set_long_mode(lv.label.LONG_MODE.WRAP)
    return lbl


def _row(card, gap, title, note):
    """A row in *card*: *title* with *note* (or nothing) under it, then a
    switch at the right. Returns the switch."""
    row = ui.plain(lv.obj(card))
    row.set_size(lv.pct(100), lv.SIZE_CONTENT)
    row.set_flex_flow(lv.FLEX_FLOW.ROW)
    row.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    row.set_style_pad_column(gap, 0)
    text = ui.plain(lv.obj(row))
    text.set_size(1, lv.SIZE_CONTENT)  # flex_grow gives it the width the switch leaves
    text.set_flex_grow(1)
    text.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    text.set_style_pad_row(2, 0)
    _wrapped(text, title, ui.font, ui.WHITE)
    if note:
        _wrapped(text, note, ui.small, ui.MUTED)
    sw = lv.switch(row)
    sw.set_ext_click_area(gap)
    return sw


def _below_home(scope, col, gap):
    """How far down the app's area the shell's Home button reaches, plus
    *gap*, where it floats over the top of *col*'s cards (a small screen
    with no status bar); else 0. The list starts below it, so the button
    never covers the first switch."""
    shell = getattr(scope.launcher, "shell", None)
    button = getattr(shell, "home_button", None)
    if button is None or button.has_flag(lv.obj.FLAG.HIDDEN):
        return 0
    button.update_layout()
    scope.root.update_layout()
    b = lv.area_t()
    button.get_coords(b)
    r = lv.area_t()
    scope.root.get_coords(r)
    if b.y1 - r.y1 > scope.size[1] // 4:
        return 0
    if b.x2 < r.x1 + col.get_style_pad_left(0) or b.x1 > r.x2 - col.get_style_pad_right(0):
        return 0  # beside the cards, as on a wide screen
    return max(0, b.y2 + 1 - r.y1 + gap)


def main(scope):
    launcher = scope.launcher
    W = scope.size[0]
    root = scope.root
    root.set_style_bg_color(ui.BG, 0)
    root.set_style_bg_opa(lv.OPA.COVER, 0)
    always = kept(scope)
    hidden = launcher.hidden()
    for name in always:
        if name in hidden:
            launcher.unhide(name)  # hidden before it was kept: there must be a way back
    reasons = {name: why for name, why in hidden.items() if why}

    gap = 8 if ui.compact(scope) else 12
    col = ui.column(scope, scroll=True)
    if W - 2 * col.get_style_pad_left(0) > MAX_W:
        side = (W - MAX_W) // 2
        col.set_style_pad_left(side, 0)
        col.set_style_pad_right(side, 0)
    col.set_style_pad_bottom(gap, 0)
    top = _below_home(scope, col, gap)
    if top > col.get_style_pad_top(0):
        col.set_style_pad_top(top, 0)

    for category, names in groups(launcher.info):
        card = _card(col, gap)
        _wrapped(card, category, ui.small, ui.ACCENT)
        for name in names:
            note = ALWAYS if name in always else reasons.get(name)
            sw = _row(card, gap, launcher.info[name].get("title", name), note)
            if name in always:
                sw.add_state(lv.STATE.CHECKED | lv.STATE.DISABLED)
                continue
            if name not in hidden:
                sw.add_state(lv.STATE.CHECKED)

            def flipped(e, name=name, sw=sw):
                on = sw.has_state(lv.STATE.CHECKED)
                try:
                    if on:
                        launcher.unhide(name)
                    else:
                        launcher.hide(name, reasons.get(name, ""))
                except OSError as exc:  # a full or read-only data root: the switch goes back
                    print("Show apps: %s can't be %s: %s" % (name, "shown" if on else "hidden", exc))
                    if on:
                        sw.remove_state(lv.STATE.CHECKED)
                    else:
                        sw.add_state(lv.STATE.CHECKED)

            sw.add_event_cb(flipped, lv.EVENT.VALUE_CHANGED, None)
