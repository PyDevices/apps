# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A package from lib/ without its ``__init__``, for tests.

``applibs.app``'s ``__init__`` brings the launcher, the shell and multimer. A
test of one of its modules puts ``package("applibs.app")`` in ``sys.modules``:
the module then loads from its file, and the rest stays out. Keyword arguments
become the package's attributes, which ``from . import name`` takes first.
"""

import types
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "lib"


def package(name, **attrs):
    """Return a bare *name* whose submodules import from lib/."""
    module = types.ModuleType(name)
    module.__path__ = [str(LIB.joinpath(*name.split(".")))]
    vars(module).update(attrs)
    return module
