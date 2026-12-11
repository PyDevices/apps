# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui.controls.instrument_panel loads without LVGL, and build() wraps an instrument.

LVGL and the Panel are stood in for, so nothing draws: the file is loaded by
path and outside its package, so its LVGL guard always fails here. The full
layout is checked by test_panel_contract.py. Wrapping a bare instrument needs
audioinstruments' panel module, from ``$AUDIOINSTRUMENTS_DIR`` or a checkout
beside this one; without it that test skips.

    python -m unittest tests.test_instrument_panel
"""

import importlib.util
import os
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PANEL = ROOT / "lib" / "applibs" / "ui" / "controls" / "instrument_panel.py"


def _audioinstruments():
    """audioinstruments' lib/audioinstruments folder, or None."""
    explicit = os.environ.get("AUDIOINSTRUMENTS_DIR")
    candidates = [pathlib.Path(explicit)] if explicit else []
    candidates += [parent / "audioinstruments" for parent in ROOT.parents]
    for checkout in candidates:
        folder = checkout / "lib" / "audioinstruments"
        if (folder / "panel.py").is_file():
            return folder
    return None


def _load():
    spec = importlib.util.spec_from_file_location("instrument_panel", PANEL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeInstrument:
    macro_labels = ("Cutoff", "Reso")
    patches = {0: ("Init",)}
    patch_index = 0

    def __init__(self):
        self.macros = [10, 20]

    def get_macro(self, index):
        return self.macros[index]

    def set_macro(self, index, value):
        self.macros[index] = value


class InstrumentPanelTest(unittest.TestCase):
    def test_it_loads_without_lvgl_and_build_says_so(self):
        view = _load()
        self.assertIsNone(view.lv)
        with self.assertRaises(ImportError):
            view.build(types.SimpleNamespace(macro_values=[0] * 16))

    def test_without_lvgl_the_panel_says_so(self):
        view = _load()
        with self.assertRaises(ImportError):
            view.Panel(types.SimpleNamespace(macro_values=[0] * 16))

    def test_an_adapter_is_passed_through_unchanged(self):
        view = _load()
        view.lv = object()  # stand in for LVGL: the guard passes
        built = []
        view.Panel = lambda adapter, **kw: built.append(adapter) or "panel"
        adapter = types.SimpleNamespace(macro_values=[0] * 16)
        view.build(adapter)
        self.assertIs(built[0], adapter)

    def test_build_wraps_an_instrument_and_passes_the_options_to_the_panel(self):
        folder = _audioinstruments()
        if folder is None:
            self.skipTest("no audioinstruments checkout: set AUDIOINSTRUMENTS_DIR")
        saved = sys.modules.get("audioinstruments")
        package = types.ModuleType("audioinstruments")
        package.__path__ = [str(folder)]  # its __init__ needs audiodsp; panel.py doesn't
        sys.modules["audioinstruments"] = package
        try:
            view = _load()
            view.lv = object()
            built = []
            view.Panel = lambda adapter, **kw: built.append((adapter, kw)) or "panel"
            view.build(FakeInstrument(), screen="scr", theme="silver")
        finally:
            for name in [n for n in sys.modules if n.startswith("audioinstruments.")]:
                del sys.modules[name]
            if saved is None:
                sys.modules.pop("audioinstruments", None)
            else:
                sys.modules["audioinstruments"] = saved
        adapter, kw = built[0]
        self.assertEqual(adapter.macro_labels, ["Cutoff", "Reso"])
        self.assertEqual(adapter.macro_values[:2], [10, 20])
        self.assertEqual(kw, {"screen": "scr", "group": None, "theme": "silver"})


if __name__ == "__main__":
    unittest.main()
