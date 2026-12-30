# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open Setup on a phone through the board's password-protected hotspot."""

from . import web as _web

__all__ = ("start", "stop")

_started = False


def start():
    """Start the Setup hotspot and print its Wi-Fi details at the REPL.

    On a board with a screen, call this when the user chooses
    "Use my phone instead". The shared server serves the Setup page. A board
    running CircuitPython doesn't offer this path: don't call it there.

    Returns:
        str: The Setup page's URL on the hotspot, including any fallback port.

    Raises:
        RuntimeError: An access point is already active.
    """
    import httpserver
    import wifi_manager

    global _started
    _web.serve()
    port = httpserver.server().port
    address = wifi_manager.start_hotspot(captive=True)
    _started = True
    try:
        info = wifi_manager.hotspot()
        url = "http://%s%s/setup/" % (address, "" if port == 80 else ":%d" % port)
        print("Join Wi-Fi %s with password %s, then open %s" % (info["name"], info["password"], url))
    except BaseException:
        stop()
        raise
    return url


def stop():
    """Close the Setup hotspot. Use `web.stop` to remove the Setup route."""
    global _started
    if _started:
        import wifi_manager

        wifi_manager.stop_hotspot()
        _started = False
