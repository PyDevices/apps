# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The panel as an applibs.app app: the instrument panel over the mock adapter.

applibs.app calls ``main(scope)``. It needs audioinstruments on the
path, which lays out the panel from the shared controls.

Needs: applibs.app, applibs.ui.controls, audioinstruments and LVGL, as main.py in the
example's folder says.

Run it: main.py in the example's folder runs it.

Tested on: CPython 3.12 and the unix port of MicroPython 1.30 preview on
Linux, through main.py.
"""

from applibs.ui.controls import instrument_panel
from applibs.ui.controls.mock import MockAdapter


def main(scope):
    """Run the panel as an applibs.app app, against ``mock.MockAdapter``.

    On a desktop the mouse's two wheels split the work: the main wheel turns
    the control that has focus and the tilt (or thumb) wheel moves between
    the controls. The usual mapping comes back when the app closes.
    """
    import sys

    two_wheels = False
    if getattr(sys, "platform", "") in ("linux", "darwin", "win32"):
        # Only the appdev.lvgl that opened this window: starting it here
        # would open another.
        driver = sys.modules.get("appdev.lvgl")
        if driver is not None and hasattr(driver, "set_wheel_mapping"):
            # Scrolling turns the control with focus; tilting right moves to the next.
            driver.set_wheel_mapping(adjust_axis="v", adjust_sign=1, navigate=True, navigate_sign=1)
            scope.on_close(
                lambda: driver.set_wheel_mapping(adjust_axis="v", adjust_sign=1, navigate=False, navigate_sign=1)
            )
            two_wheels = True

    adapter = MockAdapter()
    panel = instrument_panel.build(adapter, screen=scope.root, two_wheels=two_wheels)
    scope.adopt(panel)
    return panel
