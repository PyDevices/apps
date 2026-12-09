# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw a pointer over the screen and move it with a mouse.

`appkit.btinput` moves one with a Bluetooth mouse and `appkit.hostkeys` with
a USB mouse on the host port. It starts in the middle of the screen, stays
over every app, and a press of the left button taps what is under it::

    from appkit.pointer import Pointer

    pointer = Pointer()
    pointer.move(10, -4)
    pointer.button(True)
    pointer.button(False)
"""

import lvgl as lv

#: The pointer's size, in pixels.
POINTER_PX = 12


class Pointer:
    """An LVGL pointer input and the dot that shows where it is.

    Attributes:
        x (int): where it points across, in pixels.
        y (int): where it points down, in pixels.
        down (bool): the left button was held when LVGL last read it.
    """

    def __init__(self):
        disp = lv.display_get_default()
        self.width = disp.get_horizontal_resolution()
        self.height = disp.get_vertical_resolution()
        self.x, self.y = self.width // 2, self.height // 2
        self.down = False
        self._pending = []        # button changes LVGL hasn't read yet
        cursor = lv.obj(lv.layer_sys())
        cursor.set_size(POINTER_PX, POINTER_PX)
        cursor.set_style_radius(lv.RADIUS_CIRCLE, 0)
        cursor.set_style_bg_color(lv.color_white(), 0)
        cursor.set_style_border_color(lv.color_black(), 0)
        cursor.set_style_border_width(2, 0)
        cursor.remove_flag(lv.obj.FLAG.CLICKABLE)
        cursor.remove_flag(lv.obj.FLAG.SCROLLABLE)
        # It outlives the app running when the mouse first moved.
        from . import scope

        scope.keep(cursor)
        indev = lv.indev_create()
        indev.set_type(lv.INDEV_TYPE.POINTER)
        indev.set_read_cb(self._read)
        indev.set_cursor(cursor)
        self.cursor = cursor
        self.indev = indev

    def move(self, dx, dy):
        """Move by *dx*, *dy* pixels, stopping at the screen's edges."""
        self.x = max(0, min(self.width - 1, self.x + dx))
        self.y = max(0, min(self.height - 1, self.y + dy))

    def button(self, down):
        """The left button went down (True) or up (False)."""
        self._pending.append(down)

    def show(self, shown):
        """Show the dot, or hide it while no mouse is in use."""
        if shown:
            self.cursor.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.cursor.add_flag(lv.obj.FLAG.HIDDEN)

    def _read(self, indev, data):
        # One button change a read: a quick click's press and release can
        # come in one report, and LVGL has to see the press to click.
        if self._pending:
            self.down = self._pending.pop(0)
            data.continue_reading = bool(self._pending)
        data.point.x = self.x
        data.point.y = self.y
        data.state = lv.INDEV_STATE.PRESSED if self.down else lv.INDEV_STATE.RELEASED

    def close(self):
        """Take the pointer input and its dot away."""
        self.indev.delete()
        self.cursor.delete()
