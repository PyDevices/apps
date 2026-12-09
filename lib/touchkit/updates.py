# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Which libraries and apps on this board have a newer release, kept with when it was asked.

`check` asks the package indexes, through ``omip.outdated``, and keeps the
answer in ``.updates.json`` in the data root. `cached` reads it back without
going online, so something drawn often, such as a badge on the Update tile,
can say whether updates are waiting and how old that news is. The Update app
calls `check` when it opens.

Whether pre-releases are offered is a setting, ``"updates_pre"`` in
``settings.json``, which the Updates card on Settings' Device page switches.
Off, the default, offers final releases only. On offers the newest release
of any kind: release candidates and development releases too.
"""

import json
import time

from appkit import data

from . import settings

#: The file in the data root that holds the last answer.
FILE = ".updates.json"


def pre():
    """Whether pre-releases are offered: Settings' ``"updates_pre"``."""
    return bool(settings.get("updates_pre", False))


def set_pre(on):
    """Offer pre-releases from now on, or stop."""
    settings.put("updates_pre", bool(on))


def check(pre_releases=None):
    """Ask the indexes which packages have a newer release, and keep the answer.

    Args:
        pre_releases (bool): Offer pre-releases too. By default, the setting.

    Returns:
        list: ``(package, have, newest, frozen)`` for each, as ``omip.outdated``
        gives them. frozen is True for a package the firmware carries, whose
        newer release comes with a firmware update, and a string saying why
        for a release that needs a newer copy of something the firmware
        carries.

    Raises:
        OSError: The board isn't online, or an index couldn't be read. The
            last answer is kept then.
    """
    # Here rather than at the top: Settings reads the switch through this
    # module, and omip is a large module to load for that.
    import omip

    if pre_releases is None:
        pre_releases = pre()
    rows = omip.outdated(pre_releases, prompt=False)
    _save({"time": time.time(), "pre": bool(pre_releases), "outdated": [list(r) for r in rows]})
    return rows


def cached():
    """The last answer `check` kept, without going online.

    Returns:
        dict: ``{"time": seconds, "pre": bool, "outdated": [[package, have,
        newest, frozen], ...]}``, time in ``time.time()``'s seconds. None
        when there is none.
    """
    try:
        with open(data.join(data.root(), FILE)) as f:
            found = json.load(f)
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def drop(names):
    """Take *names* off the kept answer, once they've been updated."""
    found = cached()
    if found is None:
        return
    found["outdated"] = [row for row in found.get("outdated", ()) if row[0] not in names]
    _save(found)


def _save(found):
    data.makedirs(data.root())
    with open(data.join(data.root(), FILE), "w") as f:
        json.dump(found, f)
