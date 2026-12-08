# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""An app for the surfaces' checks that draws its own surface (``"split": "own"``)."""

import lvgl as lv

from . import seen


class Drawn:
    """What `split` draws; the checks read `state`, which keeps no hold on the app."""

    def __init__(self, surface):
        self.state = {"closed": False, "button": lv.button(surface.room)}
        lv.label(self.state["button"]).set_text("Mine")

    def close(self):
        self.state["closed"] = True


def main(scope):
    seen["drawn"] = scope
    seen["order"] = ["main"]


def split(scope, surface):
    seen["order"].append("split")
    drawn = Drawn(surface)
    seen["mine"] = drawn.state
    return drawn
