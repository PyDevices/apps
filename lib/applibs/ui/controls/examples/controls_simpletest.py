# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Show the control panel on the screen against a stand-in instrument.

Builds the panel over the mock adapter: 40 patches in three
banks and sixteen macros. Press a pad and every encoder moves to the patch;
drag an encoder up or down, or click it and use the wheel, and the display
shows the value. Each edit the panel makes is printed.

Needs: LVGL and a board_config with a display, which an OmniPython board
package or omnipython-desktop provides, and audioinstruments' panel_view.py
on the path (it lays out the panel from these controls).

Run it:

    micropython controls_simpletest.py

Tested on: the unix port of MicroPython and CPython 3.12 on Linux, each in
an SDL window.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

from appdev import lvgl
app = lvgl.start()  # (opens the display and LVGL)

from audioinstruments import panel_view
from applibs.ui.controls.mock import MockAdapter


# Print every edit the panel publishes, the way an engine would receive it.
class PrintingAdapter(MockAdapter):
    def set_macro(self, index, value):
        super().set_macro(index, value)
        print("macro", index, value)

    def set_patch(self, index):
        super().set_patch(index)
        print("patch", index, self.patches[index])


# Build the panel on the active screen. It runs until you close the window.
panel = panel_view.build(PrintingAdapter())
app.run()
