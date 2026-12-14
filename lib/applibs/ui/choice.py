# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Choose one of a list: a page over the running app, one row per option.

It opens over everything, on the board's top layer, with the chosen option
marked. A tap on an option chooses it and closes the page; Cancel, or a tap
outside the list, closes it with nothing chosen. A keypad or an encoder walks
the rows::

    from applibs.ui import choice

    choice.choose("Units", ("Metric", "Imperial"), "Metric", units.set)

It takes the place of a dropdown or a roller: on a small screen the list
gets the whole screen, and a long list scrolls.
"""

import lvgl as lv
from applibs.app import keys, shell
from . import look as ui

ROW = 44  # an option's height: a finger's


class Choice:
    """The open page: *title*, the *options* (text), *chosen* marked.

    ``on_choose(option)`` is called with the option tapped. `close` takes the
    page away; it's called for you when an option is chosen or it's
    cancelled.
    """

    def __init__(self, title, options, chosen, on_choose, on_cancel=None, danger=(), parent=None):
        self.options = tuple(options)
        self.on_choose = on_choose
        self.on_cancel = on_cancel
        top = shell.layer_top() if parent is None else parent
        back = lv.obj(top)
        ui.plain(back)
        back.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        back.set_size(lv.pct(100), lv.pct(100))
        back.set_style_bg_color(lv.color_hex(0x000000), 0)
        back.set_style_bg_opa(160, 0)
        back.add_flag(lv.obj.FLAG.CLICKABLE)
        back.add_event_cb(lambda e: self._cancel() if e.get_target_obj() == back else None, lv.EVENT.CLICKED, None)
        # It goes with the app that opened it, giving the keys back.
        back.add_event_cb(lambda e: self._gone(), lv.EVENT.DELETE, None)
        self.back = back
        top.update_layout()
        w, h = top.get_width(), top.get_height()
        small = w < 480 or h < 320
        menu = parent is not None
        round_panel = menu and shell.is_round()
        box = lv.obj(back)
        box.set_style_bg_color(ui.PANEL, 0)
        box.set_style_border_width(0, 0)
        box.set_style_radius(0 if small and not menu else 14, 0)
        if round_panel:
            box.set_size(w * 7 // 10, h * 7 // 10)
        elif menu:
            box.set_size(min(w - 16, 420), min(h - 12, 88 + (ROW + 2) * len(self.options)))
        else:
            box.set_size(w if small else min(w - 48, 420), h if small else min(h - 32, 120 + ROW * len(self.options)))
        box.center()
        box.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        box.set_style_pad_row(4, 0)
        box.set_style_pad_all(6 if round_panel else 8 if small else 12, 0)
        self.box = box
        font = ui.small if round_panel else ui.font
        height = 32 if round_panel else ROW
        heading = ui.label(box, title, font, ui.WHITE)
        heading.set_width(lv.pct(100))
        heading.set_long_mode(lv.label.LONG_MODE.DOTS)
        rows = lv.obj(box)
        ui.plain(rows)
        rows.add_flag(lv.obj.FLAG.SCROLLABLE)
        rows.set_width(lv.pct(100))
        rows.set_flex_grow(1)
        rows.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        rows.set_style_pad_row(2, 0)
        self.rows = []
        group = lv.group_create()
        self.group = group
        mark = None
        for i, option in enumerate(self.options):
            r = lv.button(rows)
            r.set_size(lv.pct(100), height)
            on = chosen is not None and option == chosen
            color = ui.BAD if option in danger else ui.KEY if on or menu else ui.PANEL
            r.set_style_bg_color(color, 0)
            r.set_style_shadow_width(0, 0)
            r.set_style_radius(8, 0)
            ink = ui.ink(color) if option in danger else ui.ACCENT if on else ui.WHITE
            lbl = ui.label(r, str(option), font, ink)
            lbl.set_width(lv.pct(85 if on else 95))
            lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
            lbl.align(lv.ALIGN.LEFT_MID, 4, 0)
            if on:
                tick = ui.label(r, lv.SYMBOL.OK, ui.font, ui.ACCENT)
                tick.align(lv.ALIGN.RIGHT_MID, -4, 0)
                mark = r
            r.add_event_cb((lambda i: lambda e: self._chose(i))(i), lv.EVENT.CLICKED, None)
            group.add_obj(r)
            self.rows.append(r)
        cancel, _ = ui.button(box, "Cancel", self._cancel, w=lv.pct(100), h=height, font=font, color=ui.BG if menu else ui.KEY)
        group.add_obj(cancel)
        self.cancel = cancel
        keys.focus(group)
        if mark is not None:
            lv.group_focus_obj(mark)
            mark.scroll_to_view(False)

    def _chose(self, i):
        option = self.options[i]
        self.close()
        self.on_choose(option)

    def _cancel(self):
        self.close()
        if self.on_cancel is not None:
            self.on_cancel()

    def close(self):
        """Take the page away, if it's still open."""
        if self.back is None:
            return
        self.back.delete()

    def _gone(self):
        self.back = None
        keys.release(self.group)
        self.group.delete()

    def is_open(self):
        return self.back is not None


def choose(title, options, chosen, on_choose, on_cancel=None, danger=(), parent=None):
    """Open a `Choice` page; returns it.

    Use *chosen=None* for an action menu. *danger* contains options shown in
    red. *parent* confines the menu to that app area.
    """
    return Choice(title, options, chosen, on_choose, on_cancel, danger=danger, parent=parent)
