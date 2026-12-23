# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open Setup on a phone through the board's password-protected hotspot."""

from applibs.app import host as _host

from . import web as _web

__all__ = ("hint", "start", "stop")

_started = False
_HINT = "If your phone says this network has no internet, keep it connected, then open the address."


def hint(url):
    """Say what to do when a phone finds no internet on the hotspot.

    CircuitPython's web workflow keeps port 80, so the Setup page is on
    another port and Android can't finish its internet check there. The phone
    may then refuse the page until the person keeps the network.

    Args:
        url (str): The address `start` returned.

    Returns:
        str | None: The advice, or None where the page is on port 80 or the
        board doesn't run CircuitPython.
    """
    if _host() == "circuitpython" and ":" in url.split("/")[2]:
        return _HINT
    return None


def start():
    """Start the Setup hotspot and print its Wi-Fi details at the REPL.

    On a board with a screen, call this when the user chooses
    "Use my phone instead". The shared server serves the Setup page.

    Returns:
        str: The Setup page's URL on the hotspot, including any fallback port.

    Raises:
        RuntimeError: An access point is already active.
    """
    import boardweb
    import wifi_manager

    global _started
    _web.serve()
    port = boardweb.server().port
    address = wifi_manager.start_hotspot(captive=True)
    _started = True
    try:
        info = wifi_manager.hotspot()
        url = "http://%s%s/setup/" % (address, "" if port == 80 else ":%d" % port)
        print("Join Wi-Fi %s with password %s, then open %s" % (info["name"], info["password"], url))
        advice = hint(url)
        if advice:
            print(advice)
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
