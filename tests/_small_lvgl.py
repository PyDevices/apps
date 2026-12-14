# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Expose the modules and fonts available on a small LVGL build."""

import builtins

import lvgl


class _SmallLVGL:
    def __getattr__(self, name):
        if name.startswith("font_montserrat_") and name not in ("font_montserrat_14", "font_montserrat_16"):
            raise AttributeError(name)
        return getattr(lvgl, name)

    def font_get_default(self):
        return lvgl.font_montserrat_14


def install():
    """Hide optional renderers even if they are frozen into the interpreter."""
    original = builtins.__import__
    small = _SmallLVGL()

    def restricted(name, *args, **kwargs):
        if name.split(".")[0] in ("ttfio", "icons", "svgio") or name.split(".")[-1].startswith("latin1_"):
            raise ImportError("small LVGL build has no " + name)
        if name == "lvgl":
            return small
        return original(name, *args, **kwargs)

    builtins.__import__ = restricted
