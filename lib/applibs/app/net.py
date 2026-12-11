# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.net: sockets and HTTP, with the same calls on every Python.

CircuitPython reaches the network differently from MicroPython and a desktop.
It has no ``socket`` module: sockets come from a ``socketpool.SocketPool`` on
``wifi.radio``, which has the same ``socket()``, ``getaddrinfo()`` and
constants. Its core has no HTTP client: Adafruit's ``adafruit_requests``, from
the CircuitPython library bundle, gives a ``Session`` with the calls of
``requests``. And its clock is ``rtc.RTC()``, where MicroPython's is
``machine.RTC()`` and a desktop keeps its own.

An app or library that goes through these runs on all three::

    from applibs.app import net

    resp = net.requests().get("https://example.com/", timeout=10)
    sock = net.sockets().socket()

A missing piece raises ``ImportError`` saying what to install; nothing here
falls back quietly to something else.
"""

import sys

CIRCUITPYTHON = sys.implementation.name == "circuitpython"
#: A browser page, as ``applibs.app.host()`` says "browser": MicroPython's page or Pyodide.
BROWSER = sys.platform in ("webassembly", "emscripten")

_pool = None
_session = None


def sockets():
    """Return what makes sockets: the ``socket`` module, or on CircuitPython a
    ``socketpool.SocketPool`` on ``wifi.radio``.

    Both have ``socket(family, type)``, ``getaddrinfo(host, port)`` and the
    ``AF_INET``, ``SOCK_STREAM`` and ``SOCK_DGRAM`` constants. Read with `recv`,
    since CircuitPython's sockets have ``recv_into`` but no ``recv``.

    Raises ``ImportError`` in a browser page. MicroPython's page has no
    ``socket`` module, and Pyodide's opens a WebSocket where a socket was
    asked for, so neither reaches a device on the network.
    """
    global _pool
    if BROWSER:
        raise ImportError("a browser page can't open network sockets")
    if not CIRCUITPYTHON:
        import socket

        return socket
    if _pool is None:
        import socketpool
        import wifi

        _pool = socketpool.SocketPool(wifi.radio)
    return _pool


def recv(sock, size):
    """Return up to *size* bytes from *sock*, ``b""`` when the other end has closed.

    Args:
        sock: A socket made through `sockets`, stream or datagram.
        size (int): The most to read.
    """
    if not CIRCUITPYTHON:
        return sock.recv(size)
    buf = bytearray(size)
    n = sock.recv_into(buf)
    return bytes(buf[:n])


def requests():
    """Return an HTTP client with the calls of ``requests``.

    That's the ``requests`` module on MicroPython and a desktop, and on
    CircuitPython one ``adafruit_requests.Session`` on `sockets` with TLS,
    kept for the program's life. Responses have ``json()``, ``content``,
    ``headers`` and ``close()`` everywhere.

    Raises:
        ImportError: The client isn't installed; the message says how to get it.
    """
    global _session
    if not CIRCUITPYTHON:
        try:
            import requests as client
        except ImportError:
            raise ImportError('HTTP needs requests: mip.install("requests"), or pip install requests on a computer')
        return client
    if _session is None:
        try:
            import adafruit_requests
        except ImportError:
            raise ImportError(
                'HTTP on CircuitPython needs adafruit_requests: omip.install("adafruit_requests") on the board, '
                "or circup install adafruit_requests from a computer"
            )
        import ssl

        _session = adafruit_requests.Session(sockets(), ssl.create_default_context())
    return _session
