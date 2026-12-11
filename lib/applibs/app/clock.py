# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.clock: the board's clock, read and set the same way on every Python.

A board keeps its clock in UTC: MicroPython's is ``machine.RTC()`` and
CircuitPython's ``rtc.RTC()``, and `ntp` sets either from the network. A
desktop keeps its own time, so `sets_clock` is False there and the setting
calls raise. `local_time` reads the local time from whatever found the zone
(``applibs.time.localtime``, where it's installed), and `clock_text` writes
an hour and minute the way Settings' 24-hour switch says. `sleep_ms` sleeps
on every interpreter: ``time.sleep_ms`` is MicroPython's alone.
"""

import json
import struct
import sys
import time

CIRCUITPYTHON = sys.implementation.name == "circuitpython"

try:
    import machine
    import ntptime

    if not hasattr(machine, "RTC"):
        # MicroPython on a computer has a machine module, but the computer keeps the time.
        raise ImportError("no machine.RTC")
except ImportError:  # a desktop keeps its own time; CircuitPython has neither
    machine = None
    ntptime = None

try:
    sleep_ms = time.sleep_ms
except AttributeError:

    def sleep_ms(ms):
        """Sleep for *ms* milliseconds."""
        time.sleep(ms / 1000)


#: Where `ntp` asks on CircuitPython. MicroPython's ``ntptime`` has its own.
NTP_HOST = "pool.ntp.org"
# Seconds from NTP's epoch (1900) to the Unix one (1970).
_NTP_DELTA = 2208988800

_local_time = time.localtime


def sets_clock():
    """Return True where this program keeps the clock (a board), False where
    the computer does (a desktop)."""
    return CIRCUITPYTHON or machine is not None


def local_time():
    """Return the local time as a ``time.localtime``-style tuple.

    It comes from the source a library set with `set_local_time`, so the
    status bar and the apps read the same zone. With none set, it's
    ``time.localtime()``: on a board that's UTC, and on a desktop the
    computer's zone.
    """
    return _local_time()


def set_local_time(source):
    """Have `local_time` read from ``source``.

    A board keeps its clock in UTC and doesn't know its zone. A library that
    finds the zone (applibs.time.desk looks it up from the board's IP address, or the
    place chosen in Weather) sets itself here, and the status bar's clock
    follows it without depending on that library.

    Args:
        source: a function taking no arguments and returning a
            ``time.localtime``-style tuple.
    """
    global _local_time
    _local_time = source


#: The key in the data root's ``settings.json`` (`applibs.app.settings`' file)
#: that says the clock reads 24-hour; 12-hour when it's left out.
HOUR24_KEY = "clock_24h"
_hour24 = None


def _settings_path():
    # Here, not at the top: it runs once a start, and net loads without its package in tests.
    from . import data

    return data.join(data.root(), "settings.json")


def _read_settings():
    try:
        with open(_settings_path(), "rb") as f:
            saved = json.loads(f.read().decode("utf-8"))
    except OSError:  # no settings.json yet: every setting is its default
        return {}
    if not isinstance(saved, dict):
        raise ValueError("%s isn't a JSON object" % (_settings_path(),))
    return saved


def hour24():
    """Whether the clock reads 24-hour (``14:05``) rather than 12-hour
    (``2:05 PM``), the default. Settings' Device page switches it."""
    global _hour24
    if _hour24 is None:
        _hour24 = bool(_read_settings().get(HOUR24_KEY, False))
    return _hour24


def set_hour24(on):
    """Have the clock read 24-hour when *on*, 12-hour otherwise, kept in the
    data root's ``settings.json`` for every start after."""
    global _hour24
    from . import data

    saved = _read_settings()
    if on:
        saved[HOUR24_KEY] = True
    else:
        saved.pop(HOUR24_KEY, None)
    data.makedirs(data.root())
    with open(_settings_path(), "wb") as f:
        f.write(json.dumps(saved).encode("utf-8"))
    _hour24 = bool(on)


def clock_text(hour, minute, ampm=True, second=None):
    """*hour* and *minute* as the clock reads them: ``2:05 PM``, or ``2:05``
    without *ampm*, by default, and ``14:05`` once `hour24` is on. With a
    *second* it's ``2:05:09 PM`` or ``14:05:09``."""
    rest = "%02d" % minute if second is None else "%02d:%02d" % (minute, second)
    if hour24():
        return "%02d:%s" % (hour, rest)
    text = "%d:%s" % ((hour + 11) % 12 + 1, rest)
    return (text + (" PM" if hour >= 12 else " AM")) if ampm else text


def set_clock(year, month, day, hour, minute, second):
    """Set the board's clock to a UTC time.

    Raises:
        OSError: This is a desktop, whose clock is the computer's.
    """
    weekday = time.localtime(time.mktime((year, month, day, 12, 0, 0, 0, 0, 0)))[6]
    if CIRCUITPYTHON:
        import rtc

        rtc.RTC().datetime = time.struct_time((year, month, day, hour, minute, second, weekday, -1, -1))
    elif machine is not None:
        machine.RTC().datetime((year, month, day, weekday, hour, minute, second, 0))
    else:
        raise OSError("a desktop keeps its own clock")


def ntp(timeout=3):
    """Set the board's clock from NTP. It blocks: call it from a worker.

    MicroPython asks through its ``ntptime``; CircuitPython sends one SNTP
    query to `NTP_HOST` over ``applibs.app.net.sockets``.

    Raises:
        OSError: No answer within *timeout* seconds, or this is a desktop.
    """
    if not CIRCUITPYTHON:
        if ntptime is None:
            raise OSError("a desktop keeps its own clock")
        ntptime.timeout = timeout
        ntptime.settime()
        return
    from applibs.app import net

    pool = net.sockets()
    addr = pool.getaddrinfo(NTP_HOST, 123)[0][-1]
    s = pool.socket(pool.AF_INET, pool.SOCK_DGRAM)
    try:
        s.settimeout(timeout)
        query = bytearray(48)
        query[0] = 0x1B  # version 3, client
        s.sendto(query, addr)
        reply = bytearray(48)
        n = s.recvfrom_into(reply)[0]
    finally:
        s.close()
    if n < 48:
        raise OSError("a short NTP reply (%d bytes)" % n)
    seconds = struct.unpack("!I", reply[40:44])[0] - _NTP_DELTA
    set_clock(*time.localtime(seconds)[:6])
