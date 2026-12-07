# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Second screen page: the receiver a cast goes to.

The second screen's own card (its switch and its mode) is the service's,
from `services`; this adds Cast to under it, which opens the picker at the
receivers: a TV, a Windows PC, the board's streams, or a browser.
"""

from . import pages

pages.connections("Second screen", "Cast to", ("cast.target",))
