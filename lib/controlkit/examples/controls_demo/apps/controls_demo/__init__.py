# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The panel as an appkit app: the instrument panel over the mock adapter.

appkit calls ``main(scope)``. It needs audioinstruments on the
path, which lays out the panel from the shared controls.

Needs: appkit, controlkit, audioinstruments and LVGL, as main.py in the
example's folder says.

Run it: main.py in the example's folder runs it.

Tested on: CPython 3.12 and the unix port of MicroPython 1.30 preview on
Linux, through main.py.
"""

from audioinstruments import panel_view
from controlkit.mock import MockAdapter


def main(scope):
    """Run the panel as an appkit app, against ``mock.MockAdapter``.

    On a desktop the mouse's two wheels split the work: the main wheel turns
    the control that has focus and the tilt (or thumb) wheel moves between
    the controls. The usual mapping comes back when the app closes.
    """
    import sys

    two_wheels = False
    if getattr(sys, "platform", "") in ("linux", "darwin", "win32"):
        # Only the display_driver that opened this window: importing it here
        # would open another.
        display_driver = sys.modules.get("display_driver")
        if display_driver is not None and hasattr(display_driver, "set_wheel_mapping"):
            # Scrolling turns the control with focus; tilting right moves to the next.
            display_driver.set_wheel_mapping(adjust_axis="v", adjust_sign=1, navigate=True, navigate_sign=1)
            scope.on_close(
                lambda: display_driver.set_wheel_mapping(adjust_axis="v", adjust_sign=1, navigate=False, navigate_sign=1)
            )
            two_wheels = True

    adapter = MockAdapter()
    panel = panel_view.build(adapter, screen=scope.root, two_wheels=two_wheels)
    scope.adopt(panel)
    return panel
