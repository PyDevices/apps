# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Assistants page: the assistant servers in ``assistants.json``,
and which one the apps that talk to one use.
"""

from . import pages

pages.connections("Assistants", "Assistant server", ("assistant",))
