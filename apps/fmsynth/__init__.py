# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""fmsynth: a six-operator FM synthesizer app. applibs.app calls ``main(scope)``.

Importing this does nothing and imports nothing else: the app's modules
load when it opens.
"""

__all__ = ["main", "SCREEN"]

#: The smallest screen the panel is made for, as ``(width, height)``; the
#: ``"screen"`` in ``app.json`` says the same, so Home leaves the app out on a
#: smaller one.
SCREEN = (800, 480)


def main(scope):
    """Run fmsynth on *scope*; returns the running app.

    On a display smaller than `SCREEN` it opens no panel: it says what it
    needs in the middle of the screen, prints the same, and returns None.
    """
    import lvgl as lv

    disp = lv.display_get_default()
    if disp is not None:
        w, h = disp.get_horizontal_resolution(), disp.get_vertical_resolution()
        if w < SCREEN[0] or h < SCREEN[1]:
            text = "FM Synth needs a screen of at least %d x %d; this one is %d x %d." % (SCREEN + (w, h))
            print("fmsynth:", text)
            msg = lv.label(scope.root)
            msg.set_text(text)
            msg.set_long_mode(lv.label.LONG_MODE.WRAP)
            msg.set_width(max(1, w - 32))
            msg.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            msg.align(lv.ALIGN.CENTER, 0, 0)
            return None
    from .app import App

    return App(scope)
