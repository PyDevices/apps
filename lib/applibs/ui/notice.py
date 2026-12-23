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

    def __init__(self, title, text, yes, on_yes, field=None, danger=False, on_no=None, cancel=True, parent=None):
        self.on_yes = on_yes
        self.on_no = on_no
        top = shell.layer_top() if parent is None else parent
        back = lv.obj(top)
        ui.plain(back)
        back.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        back.set_size(lv.pct(100), lv.pct(100))
        back.set_style_bg_color(lv.color_hex(0x000000), 0)
        back.set_style_bg_opa(160, 0)
        back.add_flag(lv.obj.FLAG.CLICKABLE)  # the app underneath takes no taps meanwhile
        back.add_event_cb(lambda e: self._gone(), lv.EVENT.DELETE, None)
        self.back = back
        if not cancel:
            back.add_event_cb(lambda e: self.close() if e.get_target_obj() == back else None, lv.EVENT.CLICKED, None)
        top.update_layout()
        w = top.get_width()
        compact = w <= 320
        round_panel = shell.is_round()
        box = lv.obj(back)
        box.set_style_bg_color(ui.PANEL, 0)
        box.set_style_border_width(0, 0)
        box.set_style_radius(14, 0)
        box.set_width(w * 7 // 10 if round_panel else min(w - 16, 420))
        box.set_height(lv.SIZE_CONTENT)
        box.set_style_pad_all(6 if compact else 12, 0)
        max_height = top.get_height() * 7 // 10 if round_panel else top.get_height() - 16
        box.set_style_max_height(max_height, 0)
        box.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        box.set_style_pad_row(4 if compact else 10, 0)
        self.box = box
        font = ui.small if compact else ui.font
        title_label = ui.label(box, title, font, ui.WHITE)
        title_label.set_width(lv.pct(100))
        title_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        if text:
            body = box
            if not cancel:
                body = ui.plain(lv.obj(box))
                body.set_size(lv.pct(100), lv.SIZE_CONTENT)
                body.set_style_max_height(max(24, max_height - 72), 0)
                body.add_flag(lv.obj.FLAG.SCROLLABLE)
                body.set_scroll_dir(lv.DIR.VER)
            said = ui.label(body, text, ui.small, ui.MUTED)
            said.set_width(lv.pct(100))
            said.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.field = None
        group = lv.group_create()
        self.group = group
        if field is not None:
            f = lv.textarea(box)
            f.set_one_line(True)
            f.set_width(lv.pct(100))
            f.set_style_text_font(font, 0)
            if compact:
                f.set_style_pad_ver(3, 0)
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
        height = 30 if compact else None
        self.no = None
        if cancel:
            self.no, _ = ui.button(buttons, "Cancel", self._no, h=height, font=font, color=ui.KEY)
            group.add_obj(self.no)
        self.yes, _ = ui.button(buttons, yes, self._yes, h=height, font=font, color=ui.BAD if danger else ui.ACCENT)
        if compact:
            self.yes.set_style_pad_hor(8, 0)
            if self.no is not None:
                self.no.set_style_pad_hor(8, 0)
        group.add_obj(self.yes)
        keys.focus(group)
        if field is not None:
            # Up top, clear of the on-screen keyboard.
            box.align(lv.ALIGN.TOP_MID, 0, top.get_height() // 8 if round_panel else 8)
            keys.show(self.field)
        else:
            box.center()
            lv.group_focus_obj(self.no if cancel else self.yes)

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


def confirm(title, text, yes, on_yes, field=None, danger=False, on_no=None, cancel=True, parent=None):
    """Ask *title* (with *text* under it, when given) with *yes* and Cancel.

    ``on_yes()`` is called on yes, or ``on_yes(text)`` with the field's text
    when *field* (its first text) is given; ``on_no()`` on Cancel. *danger*
    paints yes red. Use *cancel=False* for one button. *parent* confines the
    question to that app area. Returns the `Confirm`.
    """
    return Confirm(title, text, yes, on_yes, field, danger, on_no, cancel=cancel, parent=parent)


class Toast:
    """A toast in *parent*. *on_tap* takes the item passed to `show`."""

    def __init__(self, parent, on_tap=None):
        box = self.box = ui.plain(lv.obj(parent))
        box.add_flag(lv.obj.FLAG.IGNORE_LAYOUT | lv.obj.FLAG.HIDDEN)
        box.set_size(lv.SIZE_CONTENT, lv.SIZE_CONTENT)
        box.set_style_bg_color(ui.KEY, 0)
        box.set_style_bg_opa(lv.OPA.COVER, 0)
        box.set_style_radius(12, 0)
        box.set_style_pad_hor(14, 0)
        box.set_style_pad_ver(8, 0)
        box.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        box.align(lv.ALIGN.BOTTOM_MID, 0, -24 if shell.is_round() else -12)
        self.label = ui.label(box, "", ui.small, ui.WHITE)
        self.detail = ui.label(box, "", ui.small, ui.WHITE)
        self.detail.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.detail.add_flag(lv.obj.FLAG.HIDDEN)
        self._timer = None
        box.add_event_cb(lambda e: self._stop(), lv.EVENT.DELETE, None)
        if on_tap is not None:
            box.add_flag(lv.obj.FLAG.CLICKABLE)
            box.add_event_cb(lambda e: self._tapped(on_tap), lv.EVENT.CLICKED, None)

    def show(self, text, ms=TOAST_MS, detail=None, item=None):
        """Show *text* and a second line *detail* for *ms* milliseconds."""
        self.label.set_text(text)
        if detail is not None:
            self.detail.set_text(detail)
            self.detail.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.detail.add_flag(lv.obj.FLAG.HIDDEN)
        self._item = item
        self.box.remove_flag(lv.obj.FLAG.HIDDEN)
        self.box.move_foreground()
        self._stop()
        self._timer = lv.timer_create(lambda t: self.hide(), ms, None)

    def _stop(self):
        if self._timer is not None:
            self._timer.delete()
            self._timer = None

    def hide(self):
        """Dismiss the toast and cancel its timeout."""
        self._stop()
        self._item = None
        self.box.add_flag(lv.obj.FLAG.HIDDEN)

    def _tapped(self, on_tap):
        if not self.box.has_flag(lv.obj.FLAG.HIDDEN):
            item = self._item
            self.hide()
            on_tap(item)


_toast = None


def toast(text, ms=TOAST_MS):
    """Show *text* at the foot of the screen for *ms*; a new toast replaces the last."""
    global _toast
    if _toast is None:
        from applibs.app import scope

        _toast = Toast(shell.layer_top())
        scope.keep(_toast.box)  # one toast for the whole program, across apps
    _toast.show(text, ms)


def toast_text():
    """The toast showing now, or None: for a check."""
    if _toast is None or _toast.box.has_flag(lv.obj.FLAG.HIDDEN):
        return None
    return _toast.label.get_text()

# CI scope check, not for merge.
