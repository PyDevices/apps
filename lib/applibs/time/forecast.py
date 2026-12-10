# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.time.forecast: the place you've chosen and its weather, from Open-Meteo.

Open-Meteo needs no account or key, and is free for non-commercial use. Its
reply also carries the place's UTC offset, which is how the clock follows the
place's timezone and daylight saving.

Until you choose a place, the forecast is for the city the board's public IP
address is in, which ``applibs.time.localtime`` looks up when the board joins a
network. In a browser page it's the visitor's, looked up when Weather opens. That default is never saved: a place you choose wins, and is what's
kept.

The forecast lives here rather than in an app, so it stays while apps open and
close. It's kept in RAM: writing flash every half hour would wear it for
something a boot gets back in seconds. Only the place is saved.
"""

import json
import time

import wifi_manager
from applibs.app import data, net

from . import localtime

try:
    import network
except ImportError:  # a desktop
    network = None

MAX_AGE_S = 30 * 60
RETRY_S = 5 * 60

_GEO_URL = (
    "https://geocoding-api.open-meteo.com/v1/search"
    "?name=%s&count=1&language=en&format=json&countryCode=US"
)
_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
    "&current=temperature_2m,apparent_temperature,weather_code,is_day"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&temperature_unit=fahrenheit&timezone=auto&forecast_days=5"
)
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

latest = None  # what parse() made from the last good reply
last_error = None
_tried_at = None
_got_at = None
_place = None
ip_place = None  # where the board's IP address is, until a place is chosen


def _place_file():
    return data.join(data.app_dir("deskkit"), "place.json")


def place():
    """Return the saved place as a dict, or None before one is chosen."""
    global _place
    if _place is None:
        try:
            with open(_place_file()) as f:
                _place = json.load(f)
        except (OSError, ValueError):
            return None
        localtime.offset_s = _place.get("utc_offset")
        localtime.zone = None
    return _place


def current():
    """Return the place the forecast is for: the chosen one, else the one
    from the board's IP address (``from_ip`` is True), else None."""
    return place() or ip_place


def _save():
    with open(_place_file(), "w") as f:
        json.dump(_place, f)


def choose(zip_code):
    """Look up *zip_code* and make it the place. It blocks: call it from a worker.

    Args:
        zip_code (str): A US ZIP code.

    Returns:
        dict: The place.

    Raises:
        ValueError: Open-Meteo knows no place with that code.
    """
    global _place, latest, _got_at
    resp = net.requests().get(_GEO_URL % zip_code, timeout=15)
    try:
        results = resp.json().get("results")
    finally:
        resp.close()
    if not results:
        raise ValueError("no place for " + zip_code)
    found = results[0]
    here = current()
    units = here.get("units", "F") if here else "F"
    _place = {
        "zip": zip_code,
        "name": found["name"],
        "lat": found["latitude"],
        "lon": found["longitude"],
        "units": units,
    }
    _save()
    latest = None
    _got_at = None
    fetch()
    return _place


def set_units(units):
    """Show temperatures in *units*, ``"F"`` or ``"C"``, from now on.

    It's saved with a chosen place. The place from the IP keeps it until the
    board restarts."""
    here = current()
    if here is not None:
        here["units"] = units
        if here is _place:
            _save()


def degrees(fahrenheit):
    """Return a Fahrenheit reading as whole degrees in the chosen units."""
    here = current()
    if here is not None and here.get("units") == "C":
        return round((fahrenheit - 32) * 5 / 9)
    return round(fahrenheit)


def _weekday(date):
    y, m, d = date.split("-")
    return _DAYS[localtime.gmtime(time.mktime((int(y), int(m), int(d), 12, 0, 0, 0, 0, 0)))[6]]


def parse(reply):
    """Turn an Open-Meteo reply into the plain dict the apps show.

    Args:
        reply (dict): The decoded JSON.

    Returns:
        dict: ``temp``, ``feels``, ``code``, ``is_day``, ``hi``, ``lo``, ``as_of``
        (``"HH:MM"`` at the place), ``utc_offset`` and ``days``, a list of
        ``(weekday, code, hi, lo, chance_of_rain)``.
    """
    now = reply["current"]
    daily = reply["daily"]
    days = []
    for i, date in enumerate(daily["time"]):
        days.append(
            (
                _weekday(date),
                daily["weather_code"][i],
                daily["temperature_2m_max"][i],
                daily["temperature_2m_min"][i],
                daily["precipitation_probability_max"][i],
            )
        )
    return {
        "temp": now["temperature_2m"],
        "feels": now["apparent_temperature"],
        "code": now["weather_code"],
        "is_day": bool(now["is_day"]),
        "hi": daily["temperature_2m_max"][0],
        "lo": daily["temperature_2m_min"][0],
        "as_of": now["time"].split("T")[1],
        "utc_offset": reply["utc_offset_seconds"],
        "days": days,
    }


def _rejoin():
    if network is not None and not network.WLAN(network.STA_IF).isconnected():
        wifi_manager.connect(setup=False)


def fetch():
    """Get the forecast now, and keep the clock right. It blocks: call it from a worker.

    A failure keeps the last forecast, so the app can say how old it is.

    Returns:
        bool: True when the forecast is new.
    """
    global latest, last_error, _tried_at, _got_at
    _tried_at = time.time()
    try:
        _rejoin()
        localtime.resync_if_due()
        here = current()
        if here is None:
            raise ValueError("no place")
        resp = net.requests().get(_URL % (here["lat"], here["lon"]), timeout=15)
        try:
            latest = parse(resp.json())
        finally:
            resp.close()
    except Exception as exc:
        last_error = exc
        print("applibs.time.desk: no forecast: %r" % (exc,))
        return False
    last_error = None
    _got_at = time.time()
    localtime.offset_s = latest["utc_offset"]
    if here is not _place:
        return True  # the place from the IP isn't saved
    localtime.zone = None
    if _place.get("utc_offset") != latest["utc_offset"]:
        _place["utc_offset"] = latest["utc_offset"]
        _save()  # rare: the first time, and at each daylight saving change
    return True


def is_stale():
    """Return True when a fetch is due: the data is old and no try was recent."""
    if _got_at is not None and time.time() - _got_at < MAX_AGE_S:
        return False
    return _tried_at is None or time.time() - _tried_at >= RETRY_S


def network_moved():
    """Another network carries traffic now: make the next check fetch the
    forecast, set the clock and look up where the board is again, since a
    new network can be in another city or block what the last one let by."""
    global _tried_at, _got_at
    _tried_at = None
    _got_at = None
    localtime.network_moved()


def keep_fresh(scope, on_update=None):
    """Fetch whenever the forecast goes stale, for as long as *scope* is open.

    Args:
        scope (AppScope): The app that wants it.
        on_update (callable): Called with no arguments on the main thread after
            each fetch, good or bad, while the app is open.

    Before a place is chosen, it first lets the board find where it is from
    its IP address, if it hasn't tried yet. When another network is chosen
    for ``net`` and connects, it asks again at once (`network_moved`).
    """

    def done(_value, _error):
        if on_update is not None:
            on_update()

    def found(_value, _error):
        done(_value, _error)
        check()

    def check(_timer=None):
        if current() is None:
            if localtime.finding():
                scope.worker.submit(localtime.resync_if_due, found, key="forecast")
        elif is_stale():
            scope.worker.submit(fetch, done, key="forecast")

    def moved(endpoints):
        for ep in endpoints:
            if ep.state == "connected":
                network_moved()
                check()
                return

    scope.every(60_000, check)
    scope.follow("net", moved)
    check()
