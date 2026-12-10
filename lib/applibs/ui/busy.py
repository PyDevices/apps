# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show that something is working: a spinning arc, with a line of text.

Start it when work begins and stop it when the work ends. Stopped, it's
hidden and takes no room, so it can sit in a column all the time::

    from applibs.ui.busy import Busy

    busy = Busy(col)
    busy.start("Checking for updates...")
    ...
    busy.stop()

The arc turns only while it's shown, so a stopped one costs nothing.
"""

import lvgl as lv
from . import look as ui

SPIN_MS = 1000  # one turn


class Busy:
    """A spinner on *parent*, *size* pixels across, with its text beside it."""

    def __init__(self, parent, size=None, font=None):
        font = ui.small if font is None else font
        size = size or max(24, font.line_height + 8)
        row = lv.obj(parent)
        ui.plain(row)
        row.set_size(lv.SIZE_CONTENT, lv.SIZE_CONTENT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        row.set_style_pad_column(10, 0)
        self.row = row
        self.size = size
        self.spinner = None
        self.text = ui.label(row, "", font, ui.MUTED)
        row.add_flag(lv.obj.FLAG.HIDDEN)

    def start(self, text=""):
        """Show it turning, with *text*."""
        if self.spinner is None:
            # Made on start and deleted on stop: a hidden spinner's animation keeps running.
            s = lv.spinner(self.row)
            s.set_anim_params(SPIN_MS, 270)
            s.set_size(self.size, self.size)
            w = max(3, self.size // 8)
            s.set_style_arc_width(w, lv.PART.MAIN)
            s.set_style_arc_width(w, lv.PART.INDICATOR)
            s.set_style_arc_color(ui.KEY, lv.PART.MAIN)
            s.set_style_arc_color(ui.ACCENT, lv.PART.INDICATOR)
            s.move_to_index(0)
            self.spinner = s
        self.text.set_text(text)
        if text:
            self.text.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.text.add_flag(lv.obj.FLAG.HIDDEN)
        self.row.remove_flag(lv.obj.FLAG.HIDDEN)

    def stop(self):
        """Hide it."""
        if self.spinner is not None:
            self.spinner.delete()
            self.spinner = None
        self.row.add_flag(lv.obj.FLAG.HIDDEN)

    def is_busy(self):
        return self.spinner is not None
