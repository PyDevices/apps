# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Ask before doing something, and say that something happened.

`confirm` puts a question over the running app with a button for yes and
one for Cancel, and calls back only on yes. Given *field*, it holds a text
field too, and passes its text on. `toast` shows a short line at the foot of
the screen for a couple of seconds, over whatever app is running::

    from applibs.ui import notice

    notice.confirm("Delete song.mp3?", "It can't be undone.", "Delete", delete, danger=True)
    notice.toast("Saved")
"""

import lvgl as lv
from applibs.app import keys, shell
from . import look as ui

TOAST_MS = 2500  # how long a toast stays


class Confirm:
    """The question over the app; `close` takes it away (answering closes it too)."""

    def __init__(self, title, text, yes, on_yes, field=None, danger=False, on_no=None):
        self.on_yes = on_yes
        self.on_no = on_no
        top = shell.layer_top()
        back = lv.obj(top)
        ui.plain(back)
        back.set_size(lv.pct(100), lv.pct(100))
        back.set_style_bg_color(lv.color_hex(0x000000), 0)
        back.set_style_bg_opa(160, 0)
        back.add_flag(lv.obj.FLAG.CLICKABLE)  # the app underneath takes no taps meanwhile
        back.add_event_cb(lambda e: self._gone(), lv.EVENT.DELETE, None)
        self.back = back
        w = top.get_width() or lv.screen_active().get_width()
        box = lv.obj(back)
        box.set_style_bg_color(ui.PANEL, 0)
        box.set_style_border_width(0, 0)
        box.set_style_radius(14, 0)
        box.set_width(min(w - 16, 420) if not shell.is_round() else w * 7 // 10)
        box.set_height(lv.SIZE_CONTENT)
        box.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        box.set_style_pad_row(10, 0)
        self.box = box
        title_label = ui.label(box, title, ui.font, ui.WHITE)
        title_label.set_width(lv.pct(100))
        title_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        if text:
            said = ui.label(box, text, ui.small, ui.MUTED)
            said.set_width(lv.pct(100))
            said.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.field = None
        group = lv.group_create()
        self.group = group
        if field is not None:
            f = lv.textarea(box)
            f.set_one_line(True)
            f.set_width(lv.pct(100))
            f.set_text(field)
            keys.attach(f)
            f.add_event_cb(lambda e: self._yes(), lv.EVENT.READY, None)
            group.add_obj(f)
            self.field = f
        buttons = lv.obj(box)
        ui.plain(buttons)
        buttons.set_size(lv.pct(100), lv.SIZE_CONTENT)
        buttons.set_flex_flow(lv.FLEX_FLOW.ROW)
        buttons.set_flex_align(lv.FLEX_ALIGN.END, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        buttons.set_style_pad_column(8, 0)
        self.no, _ = ui.button(buttons, "Cancel", self._no, color=ui.KEY)
        self.yes, _ = ui.button(buttons, yes, self._yes, color=ui.BAD if danger else ui.ACCENT)
        group.add_obj(self.no)
        group.add_obj(self.yes)
        keys.focus(group)
        if field is not None:
            # Up top, clear of the on-screen keyboard.
            box.align(lv.ALIGN.TOP_MID, 0, 8)
            keys.show(self.field)
        else:
            box.center()
            lv.group_focus_obj(self.no)  # a stray Enter cancels

    def _yes(self):
        text = self.field.get_text() if self.field is not None else None
        self.close()
        if self.field is not None:
            self.on_yes(text)
        else:
            self.on_yes()

    def _no(self):
        self.close()
        if self.on_no is not None:
            self.on_no()

    def close(self):
        if self.back is not None:
            if self.field is not None:
                keys.hide()
            self.back.delete()

    def _gone(self):
        self.back = None
        keys.release(self.group)
        self.group.delete()

    def is_open(self):
        return self.back is not None


def confirm(title, text, yes, on_yes, field=None, danger=False, on_no=None):
    """Ask *title* (with *text* under it, when given) with *yes* and Cancel.

    ``on_yes()`` is called on yes, or ``on_yes(text)`` with the field's text
    when *field* (its first text) is given; ``on_no()`` on Cancel. *danger*
    paints yes red, for what can't be undone. Returns the `Confirm`.
    """
    return Confirm(title, text, yes, on_yes, field, danger, on_no)


_toast = {"label": None, "timer": None}


def toast(text, ms=TOAST_MS):
    """Show *text* at the foot of the screen for *ms*; a new toast replaces the last."""
    lbl = _toast["label"]
    if lbl is None:
        from applibs.app import scope

        lbl = lv.label(shell.layer_top())
        lbl.set_style_bg_color(ui.KEY, 0)
        lbl.set_style_bg_opa(lv.OPA.COVER, 0)
        lbl.set_style_text_color(ui.WHITE, 0)
        lbl.set_style_text_font(ui.small, 0)
        lbl.set_style_radius(12, 0)
        lbl.set_style_pad_hor(14, 0)
        lbl.set_style_pad_ver(8, 0)
        lbl.align(lv.ALIGN.BOTTOM_MID, 0, -24 if shell.is_round() else -12)
        scope.keep(lbl)  # one toast for the whole program, across apps
        _toast["label"] = lbl
    lbl.set_text(text)
    lbl.remove_flag(lv.obj.FLAG.HIDDEN)
    lbl.move_foreground()
    t = _toast["timer"]
    if t is not None:
        t.delete()
    t = lv.timer_create(lambda t: _hide(), ms, None)
    t.set_repeat_count(1)
    _toast["timer"] = t


def _hide():
    _toast["timer"] = None
    if _toast["label"] is not None:
        _toast["label"].add_flag(lv.obj.FLAG.HIDDEN)


def toast_text():
    """The toast showing now, or None: for a check."""
    lbl = _toast["label"]
    if lbl is None or lbl.has_flag(lv.obj.FLAG.HIDDEN):
        return None
    return lbl.get_text()
