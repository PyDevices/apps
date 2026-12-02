# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

import ast
import json
from pathlib import Path
import unittest

import icons

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "ui"

# Every icon the interface draws, Material Symbols names.
ICONS = (
    "play_arrow", "stop", "fiber_manual_record", "repeat", "add", "remove", "delete",
    "undo", "redo", "save", "folder_open", "download", "music_note", "piano",
    "tune", "graphic_eq", "volume_up", "volume_off", "headphones", "settings", "close",
    "more_vert", "content_copy", "grid_on", "queue_music", "timer", "speed", "keyboard",
    "equalizer", "mic", "edit", "expand_more", "chevron_left", "chevron_right", "usb",
    "memory", "check", "help", "drag_indicator", "skip_previous", "library_add",
    "power_settings_new", "sensors", "album", "speaker", "expand_less",
)


def _icon_keywords():
    """The names given as ``icon=`` to a call anywhere in app/ui."""
    names = set()
    for path in UI.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "icon" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        names.add(kw.value.value)
    return names


def _icon_sizes():
    line = next(s for s in (UI / "theme.py").read_text().splitlines() if s.startswith("ICON_SIZES"))
    return ast.literal_eval(line.split("=", 1)[1].split("#")[0].strip())


class IconTests(unittest.TestCase):
    def test_every_icon_draws_at_every_size(self):
        """Each icon is in the icons font and draws at each size the theme uses."""
        for name in ICONS:
            self.assertTrue(icons.has(name), "no icon named %r in the icons font" % name)
            for size in _icon_sizes():
                data, w, h = icons.mask(name, size)
                self.assertEqual((w, h, len(data)), (size, size, size * size))
                self.assertTrue(any(data), "%s at %d px is blank" % (name, size))

    def test_the_list_holds_every_icon_button(self):
        missing = _icon_keywords() - set(ICONS)
        self.assertFalse(missing, "add these to ICONS: %s" % sorted(missing))

    def test_page_loads_icons_and_pillow(self):
        cfg = json.loads((ROOT / "app" / "boot_config.js").read_text().split("export default", 1)[1].rstrip().rstrip(";"))
        packages = " ".join(cfg["ui"]["packages"])
        self.assertIn("omnipython_desktop-", packages)
        self.assertIn("pillow-", packages)

    def test_no_icon_modules_left(self):
        self.assertEqual(list((ROOT / "assets").glob("icons_*")), [])
        self.assertEqual(list(UI.glob("_icons_*.py")), [])


if __name__ == "__main__":
    unittest.main()
