# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Setup code never calls ``next()`` with a default.

CircuitPython's ``next()`` takes only the iterator: ``next(it, None)`` raises
``TypeError: function takes 1 positional arguments but 2 were given``, which
answered every Setup button with HTTP 500. The Unix CircuitPython build accepts
the default, so no desktop run catches it; this reads the source instead.

    python -m unittest discover -s tests/setup -p test_circuitpython_next.py
"""

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
FOLDERS = (ROOT / "lib" / "applibs" / "setup", ROOT / "apps" / "setup")


def default_calls(source):
    """The line of each ``next(iterator, default)`` call in *source*."""
    tree = ast.parse(source)
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "next"
        and (len(node.args) + len(node.keywords)) > 1
    ]


class NextDefaultTest(unittest.TestCase):
    def test_no_two_argument_next(self):
        found = []
        for folder in FOLDERS:
            for path in sorted(folder.rglob("*.py")):
                found += ["%s:%d" % (path.relative_to(ROOT), n) for n in default_calls(path.read_text(encoding="utf-8"))]
        self.assertEqual(found, [], "CircuitPython's next() takes no default")

    def test_the_check_sees_a_default(self):
        self.assertEqual(default_calls("a = 1\nb = next(it, None)\nc = next(it)\n"), [2])
