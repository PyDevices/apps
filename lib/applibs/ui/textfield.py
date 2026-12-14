# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A text field that takes any keyboard: the one on the screen, or a real one.

A tap (or a knob's focus) opens the on-screen keyboard on it, and a real
keyboard typing closes that and types in. Enter calls *on_done* with the
text. It sizes itself for one line of its font, so a short field stays
short::

    from applibs.ui.textfield import TextField

    zip_code = TextField(col, placeholder="Zip code", accept="0123456789", max_length=5, on_done=look_up)
    password = TextField(col, placeholder="Password", password=True, on_done=join)

A password field gets a Show button beside it.
"""

import lvgl as lv
from applibs.app import keys
from . import look as ui


class TextField:
    """A one-line field on *parent*, *width* wide (the whole row when None).

    Args:
        text: what it holds to begin with.
        placeholder: the grey hint shown while it's empty.
        password: hide what's typed, with a Show button beside it.
        accept: the only characters it takes, or None for any.
        max_length: the most characters it takes, or 0 for no limit.
        on_done: ``on_done(text)`` on Enter, from either keyboard.
        on_change: ``on_change(text)`` on every key.
        height: the field height in pixels, or None to size to its font.
    """

    def __init__(self, parent, width=None, text="", placeholder="", password=False, accept=None, max_length=0,
                 on_done=None, on_change=None, font=None, height=None):
        self.on_done = on_done
        self.on_change = on_change
        font = ui.font if font is None else font
        row = lv.obj(parent)
        ui.plain(row)
        row.set_size(lv.pct(100) if width is None else width, lv.SIZE_CONTENT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        row.set_style_pad_column(8, 0)
        self.row = row
        f = lv.textarea(row)
        f.set_one_line(True)
        f.set_style_text_font(font, 0)
        f.set_flex_grow(1)
        f.set_height(lv.SIZE_CONTENT if height is None else height)
        if placeholder:
            f.set_placeholder_text(placeholder)
        if accept is not None:
            f.set_accepted_chars(accept)
        if max_length:
            f.set_max_length(max_length)
        f.set_text(text)
        f.set_style_border_color(ui.ACCENT, lv.PART.MAIN | lv.STATE.FOCUSED)
        keys.attach(f)
        f.add_event_cb(lambda e: self._done(), lv.EVENT.READY, None)
        if on_change is not None:
            f.add_event_cb(lambda e: self._changed(), lv.EVENT.VALUE_CHANGED, None)
        self.field = f
        self.shown = None
        if password:
            f.set_password_mode(True)
            _, self.shown = ui.button(row, "Show", self.toggle_shown, font=ui.small, color=ui.KEY)

    def text(self):
        return self.field.get_text()

    def set_text(self, text):
        self.field.set_text(text)

    def toggle_shown(self):
        """Show a password field's text, or hide it again."""
        hidden = not self.field.get_password_mode()
        self.field.set_password_mode(hidden)
        if self.shown is not None:
            self.shown.set_text("Show" if hidden else "Hide")

    def open(self):
        """Open the on-screen keyboard on it, as a tap does."""
        keys.show(self.field)

    def _done(self):
        keys.hide()
        if self.on_done is not None:
            self.on_done(self.field.get_text())

    def _changed(self):
        if self.on_change is not None:
            self.on_change(self.field.get_text())
