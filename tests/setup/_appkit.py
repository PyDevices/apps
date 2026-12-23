# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find the shared AppKit harness during standalone Setup discovery."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appkit"))

from _harness import ContractCase, need_micropython, run  # noqa: E402, F401
