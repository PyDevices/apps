# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Alarms: the device's alarm clock, ringing over whatever app is open.

It's on until someone turns it off in Settings, and it costs nothing with no
alarm set. The Alarms app adds, edits and deletes them; code can too:

    from applibs.app import alarms

    alarms.save_alarm({"hour": 7, "minute": 0, "days": [0, 1, 2, 3, 4], "label": "Work"})
    alarms.next_alarm()   # (when, alarm) for the next one to ring, or None

Each alarm has a time, the days it repeats on (Monday is 0; none rings
once), a label and on or off. They're kept with the service's settings in
``.services.json``, so a restart or a power cut keeps them, and an alarm that
rang, or was snoozed, picks up where it was.

When one rings, a full-screen card shows over the running app with Snooze
(`SNOOZE_S`, 9 minutes) and Stop, and the status bar shows a bell whose tap
brings the card back. The sound is a two-note chime (`applibs.time.chimes`) through
the chosen audio output, starting quiet and rising to the Loudness setting
over `RISE_S`. With nothing pressed it stops after `RING_S`.

The time is the one Clock shows (`applibs.time.localtime`): the board's clock,
set from the network, in the zone found from its address or the place
chosen in Weather. The zone is remembered, so after a power cut a board
whose clock chip kept the time rings on time before it's back on the
network. An alarm missed by under `CATCH_UP_S` (the board was busy, or just
restarting) rings as it catches up; one missed by more is skipped, and a
one-time alarm skipped is turned off.
"""

import sys
import time

from multimer import ticks_diff, ticks_ms

from applibs.app import clock, services
from .chimes import Chimes

#: How long Snooze waits before ringing again, in seconds.
SNOOZE_S = 9 * 60
#: An alarm missed by less than this rings as the service catches up.
CATCH_UP_S = 60
#: A ringing alarm nobody answers stops after this long, in seconds.
RING_S = 10 * 60
#: The chime goes from quiet to the Loudness setting over this long, in seconds.
RISE_S = 60
#: How often a ringing alarm chimes, in milliseconds.
CHIME_MS = 2500
#: How often the service looks at the clock while an alarm is set.
TICK_MS = 1000
#: After a start with no zone known yet, how long to wait for the network to
#: find it before going by the clock as it is.
ZONE_WAIT_MS = 120000
#: The first chime's level: about -24 dBFS.
QUIET = 0.06
#: The Loudness setting's levels, each a sine's peak (0.5 is -6 dBFS).
LOUDNESS = {"soft": 0.18, "medium": 0.32, "loud": 0.5}
#: The audio output's rate.
RATE = 44100
#: The codec's volume while an alarm rings, where the board has one.
CODEC_VOLUME = 85
#: The days, as the Alarms app shows them, Monday first.
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
#: The first year the clock counts as set.
FIRST_YEAR = 2025

_gmtime = getattr(time, "gmtime", time.localtime)


#: What `services` calls it.
NAME = "alarms"


# -- the clock --------------------------------------------------------------------


def days_from_civil(y, m, d):
    """Days from 1970-01-01 to the date *y*-*m*-*d*, on any port: MicroPython's
    epoch differs by port, so the service counts its own."""
    if m <= 2:
        y -= 1
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def stamp(t):
    """A ``time.localtime``-style tuple as seconds of local wall-clock time
    since 1970: what the alarms count in."""
    return days_from_civil(t[0], t[1], t[2]) * 86400 + t[3] * 3600 + t[4] * 60 + t[5]


def weekday(day):
    """The weekday of *day* (days since 1970), Monday 0: 1970-01-01 was a Thursday."""
    return (day + 3) % 7


def clock_text(hour, minute):
    """An alarm's time as the status bar shows the time: ``7:30 AM``, or
    ``07:30`` with the 24-hour clock on (`applibs.app.clock.hour24`)."""
    return clock.clock_text(hour, minute)


def days_text(days):
    """What an alarm's repeat days read as: "Once", "Every day", "Weekdays",
    "Weekends", or the days ("Mon Wed Fri")."""
    days = sorted(set(days or ()))
    if not days:
        return "Once"
    if len(days) == 7:
        return "Every day"
    if days == [0, 1, 2, 3, 4]:
        return "Weekdays"
    if days == [5, 6]:
        return "Weekends"
    return " ".join(DAYS[d] for d in days)


def _localtime():
    try:
        from . import localtime
    except ImportError:
        return None
    return localtime


def local_now(zone=None):
    """The local time as a stamp, or None while the clock isn't set.

    It's Clock's time (`applibs.time.localtime`) once that knows the zone. Before
    then, a board goes by *zone*, the offset the service remembered, and a
    desktop by its own zone.
    """
    lt = _localtime()
    if lt is None:
        from applibs.app import clock

        t = clock.local_time()
        return stamp(t) if t[0] >= FIRST_YEAR else None
    if not lt.is_set():
        return None
    if lt.offset_s is None and not lt.keeps_zone() and zone is not None:
        return stamp(_gmtime(time.time() + zone))
    return stamp(lt.now())


def last_time(alarm, now):
    """When *alarm* last came due at or before *now*, or None."""
    at = alarm["hour"] * 3600 + alarm["minute"] * 60
    days = alarm.get("days") or ()
    today = now // 86400
    for back in range(8):
        day = today - back
        when = day * 86400 + at
        if when <= now and (not days or weekday(day) in days):
            return when
    return None


def next_time(alarm, now):
    """When *alarm* next comes due after *now*."""
    at = alarm["hour"] * 3600 + alarm["minute"] * 60
    days = alarm.get("days") or ()
    today = now // 86400
    for ahead in range(8):
        day = today + ahead
        when = day * 86400 + at
        if when > now and (not days or weekday(day) in days):
            return when
    return None


# -- the alarms, for an app ------------------------------------------------------------


def listing():
    """Every alarm, earliest time of day first: copies, to read."""
    found = [dict(a) for a in services.settings(NAME).get("alarms") or ()]
    found.sort(key=lambda a: (a["hour"], a["minute"], a["id"]))
    return found


def save_alarm(alarm):
    """Add *alarm*, or change the one with its ``id``: ``hour``, ``minute``,
    ``days`` (Monday 0; empty rings once), ``label`` and ``on`` (True when
    left out). It's set to ring from now, so a time just past waits for its
    next turn. Returns the alarm as kept, with its ``id``."""
    kept = [dict(a) for a in services.settings(NAME).get("alarms") or ()]
    alarm = dict(alarm)
    hour, minute = int(alarm["hour"]), int(alarm["minute"])
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError("an alarm's time is 00:00 to 23:59, not %d:%02d" % (hour, minute))
    days = sorted(set(int(d) for d in alarm.get("days") or ()))
    if days and not (0 <= days[0] and days[-1] < 7):
        raise ValueError("an alarm's days are 0 (Monday) to 6 (Sunday), not %r" % (days,))
    # It rings from now on: "done" is when it last rang or was passed by.
    # Unknown while the clock isn't set; the service fills it in then.
    alarm.update(hour=hour, minute=minute, days=days, label=str(alarm.get("label") or ""),
                 on=bool(alarm.get("on", True)), done=local_now(services.settings(NAME).get("zone")))
    if alarm.get("id") is None:
        alarm["id"] = max([a["id"] for a in kept] + [0]) + 1
        kept.append(alarm)
    else:
        kept = [alarm if a["id"] == alarm["id"] else a for a in kept]
        if alarm not in kept:
            raise KeyError("no alarm %r" % (alarm["id"],))
    services.set_setting(NAME, "alarms", kept)
    return alarm


def turn(alarm_id, on):
    """Turn the alarm *alarm_id* on or off."""
    for a in listing():
        if a["id"] == alarm_id:
            a["on"] = bool(on)
            return save_alarm(a)
    raise KeyError("no alarm %r" % (alarm_id,))


def remove(alarm_id):
    """Delete the alarm *alarm_id*; a snooze of it goes too."""
    kept = [a for a in services.settings(NAME).get("alarms") or () if a["id"] != alarm_id]
    services.set_setting(NAME, "alarms", kept)
    svc = services.get(NAME)
    if svc is not None:
        svc.forget(alarm_id)


def next_alarm(now=None):
    """``(when, alarm)`` for the next alarm to ring, a snoozed one included,
    or None with none set, the service off, or the clock not set. *when* is a
    stamp; ``alarm["hour"]`` and ``alarm["minute"]`` say when to show."""
    saved = services.settings(NAME)
    if not saved.get("on"):
        return None
    if now is None:
        now = local_now(saved.get("zone"))
        if now is None:
            return None
    return _next(saved, now)


def _next(saved, now):
    # next_alarm's search, over the service's settings *saved*.
    best = None
    for a in saved.get("alarms") or ():
        if a.get("on"):
            when = next_time(a, now)
            if when is not None and (best is None or when < best[0]):
                best = (when, a)
    snooze = saved.get("snooze")
    if snooze is not None and (best is None or snooze["until"] < best[0]):
        secs = snooze["until"] % 86400  # the time of day it rings again
        best = (snooze["until"], {"id": snooze["id"], "hour": secs // 3600, "minute": secs % 3600 // 60,
                                  "days": [], "label": snooze.get("label", ""), "on": True, "snoozed": True})
    return best


# -- the sound --------------------------------------------------------------------


def _speaker(rate):
    """The board's ``audio_out`` at *rate*, routed by Connections, or None
    where there's none."""
    try:
        import board_peripherals as bp
        from audiodev import AudioFormat
    except ImportError:
        return None
    make = getattr(bp, "audio_out", None)
    if make is None:
        return None
    power = getattr(bp, "audio_power", None)
    if power is not None:
        power(True, volume=CODEC_VOLUME)
    return make(AudioFormat(rate, 2, 16))


def _card(service):
    """The ringing card over the running app (`applibs.time.alarmcard`), or None
    with no display."""
    # Not ``"lvgl" in sys.modules``: MicroPython leaves built-in modules out of it.
    try:
        import lvgl as lv
    except ImportError:
        return None
    if not lv.is_initialized() or lv.display_get_default() is None:
        return None
    from .alarmcard import Card

    return Card(service)


class Alarms(services.Service):
    """The alarm clock. `services` makes and starts it; the Alarms app and
    the bar take it with ``services.get("alarms")``.

    What it hears, through `listen`: ``("ringing", ring)`` when an alarm
    starts ringing, ``("snoozed", snooze)``, ``("stopped", None)`` when the
    ringing ends, and ``("alarms", None)`` when the alarms change.

    Args:
        app: what its timers run on (``launcher.app``).
        settings (dict): ``on``, ``alarms``, ``loudness``, and what it keeps
            of its own: ``ringing``, ``snooze`` and ``zone``.
        parts: the module whose ``_speaker``, ``_card`` and `local_now` it
            uses; this one when None.
    """

    name = NAME
    title = "Alarms"
    page = "Sound"
    defaults = {"on": True, "alarms": [], "loudness": "medium", "ringing": None, "snooze": None, "zone": None}
    about = "Alarms ring over whatever app is open. Set them in the Alarms app."
    choices = (("loudness", "How loud an alarm gets", (("soft", "Soft"), ("medium", "Medium"), ("loud", "Loud"))),)

    def __init__(self, app, settings, parts=None):
        services.Service.__init__(self, app, settings)
        self.parts = parts if parts is not None else sys.modules[__name__]
        self.chimes = Chimes()
        #: The output while it rings on its own, else None.
        self.out = None
        #: The ringing card, once made.
        self.card = None
        self._timer = None
        self._began = ticks_ms()
        self._chimed = None  # ticks_ms of the last chime
        self._sounding = False

    # -- on and off ----------------------------------------------------------

    def start(self):
        services.Service.start(self)
        self._began = ticks_ms()
        self._arm()

    def stop(self):
        self._quiet()
        if self.card is not None:
            self.card.close()
        self._timer = None
        services.Service.stop(self)

    def changed(self, key, value):
        if key == "alarms":
            self._arm()
            self.tell("alarms")

    def shed(self):
        """Close the audio output while nothing rings. The timer stays: an
        armed alarm is never dropped."""
        if self.out is None or self.settings.get("ringing") is not None:
            return False
        self._quiet()
        return True

    # -- what a screen reads ---------------------------------------------------

    def ringing(self):
        """The ringing alarm: ``{"id", "since", "label", "time"}``, or None."""
        return self.settings.get("ringing")

    def snoozed(self):
        """The snoozed alarm: ``{"id", "until", "label", "time"}``, or None."""
        return self.settings.get("snooze")

    def armed(self):
        """The next alarm set to ring, a snoozed one included: ``{"id",
        "hour", "minute", "label"}`` (and ``"snoozed": True`` for a snooze),
        or None with none on. Before the clock is set it's the first one on,
        since the clock can't say which comes next yet."""
        s = self.settings
        if not s.get("on"):
            return None
        now = self.now()
        if now is not None:
            nxt = _next(s, now)
            return nxt[1] if nxt is not None else None
        for a in s.get("alarms") or ():
            if a.get("on"):
                return a
        return None

    def now(self):
        """The local time as a stamp, or None while it isn't known.

        Just after a start, with no zone yet and none remembered, it waits
        up to `ZONE_WAIT_MS` for the network to find one, so an alarm isn't
        rung in the wrong zone."""
        lt = _localtime()
        if lt is not None and lt.offset_s is not None and lt.offset_s != self.settings.get("zone"):
            self._keep("zone", lt.offset_s)
        if (lt is not None and lt.offset_s is None and not lt.keeps_zone() and self.settings.get("zone") is None
                and lt.finding() and ticks_diff(ticks_ms(), self._began) < ZONE_WAIT_MS):
            return None
        return self.parts.local_now(self.settings.get("zone"))

    # -- what a person does ------------------------------------------------------

    def snooze(self):
        """Stop the ringing, and ring again in `SNOOZE_S`."""
        ring = self.ringing()
        if ring is None:
            return
        now = self.now()
        until = (now if now is not None else ring["since"]) + SNOOZE_S
        snooze = {"id": ring["id"], "until": until, "label": ring["label"], "time": ring["time"]}
        self._end()
        self._keep("snooze", snooze)
        print("alarms: %s snoozed for %d min" % (ring["time"], SNOOZE_S // 60))
        self.tell("snoozed", snooze)
        self._arm()

    def dismiss(self):
        """Stop: the ringing ends, and a snooze of it with it."""
        ring = self.ringing()
        if ring is None:
            return
        self._end()
        snooze = self.snoozed()
        if snooze is not None and snooze["id"] == ring["id"]:
            self._keep("snooze", None)
        print("alarms: %s stopped" % ring["time"])
        self._arm()

    def forget(self, alarm_id):
        """The alarm *alarm_id* was deleted: its snooze goes."""
        snooze = self.snoozed()
        if snooze is not None and snooze["id"] == alarm_id:
            self._keep("snooze", None)
        self._arm()

    def show_card(self):
        """Show the ringing card over the running app; the bar's bell calls it."""
        if self.ringing() is None:
            return None
        if self.card is None:
            self.card = self.parts._card(self)
        if self.card is not None:
            self.card.open(self.ringing())
        return self.card

    # -- the tick ------------------------------------------------------------------

    def _armed(self):
        s = self.settings
        return (s.get("ringing") is not None or s.get("snooze") is not None
                or any(a.get("on") for a in s.get("alarms") or ()))

    def _arm(self):
        """Look at the clock every `TICK_MS` while anything is set, and not
        otherwise."""
        if self._armed():
            if self._timer is None or not self._timer.running:
                self._timer = self.every(TICK_MS, self._tick)
        elif self._timer is not None:
            self._timer.deinit()
            self._timer = None

    def _tick(self, t=None):
        if not self.running:
            return
        now = self.now()
        if now is None:
            return
        ring = self.ringing()
        if ring is not None:
            age = now - ring["since"]
            if age >= RING_S or age < -CATCH_UP_S:
                print("alarms: %s rang for %d min unanswered; stopped" % (ring["time"], RING_S // 60))
                self._end()
                self._arm()
            else:
                self._sound(age)
        snooze = self.snoozed()
        if snooze is not None and now >= snooze["until"]:
            self._keep("snooze", None)
            late = now - snooze["until"]
            if late < CATCH_UP_S:
                self._ring(snooze["id"], snooze["label"], snooze["time"], now)
            else:
                print("alarms: the snooze of %s was missed by %d s; skipped" % (snooze["time"], late))
        kept = []
        due = []
        changed = False
        for a in self.settings.get("alarms") or ():
            a = dict(a)
            if a.get("on"):
                if a.get("done") is None:
                    # Set while the clock wasn't: it rings from the second before this one.
                    a["done"] = now - 1
                    changed = True
                when = last_time(a, now)
                if when is not None and when > a["done"]:
                    a["done"] = now
                    changed = True
                    if now - when < CATCH_UP_S:
                        due.append(a)
                    else:
                        print("alarms: %s was missed by %d s; skipped" % (
                            clock_text(a["hour"], a["minute"]), now - when))
                    if not a.get("days"):
                        a["on"] = False
            kept.append(a)
        if changed:
            self._keep("alarms", kept)
        for a in due:
            self._ring(a["id"], a.get("label", ""), clock_text(a["hour"], a["minute"]), now)
        if changed and not due:
            self._arm()

    def _ring(self, alarm_id, label, text, now):
        ring = {"id": alarm_id, "since": now, "label": label, "time": text}
        self._keep("ringing", ring)
        self._chimed = None
        print("alarms: %s ringing%s" % (text, (" (%s)" % label) if label else ""))
        self.tell("ringing", ring)
        self._sound(0)
        self.show_card()
        self._arm()

    def _end(self):
        """The ringing ends: the sound and the card go."""
        self._quiet()
        self._keep("ringing", None)
        if self.card is not None:
            self.card.close()
        self.tell("stopped")

    def _keep(self, key, value):
        """Save one of its own settings."""
        services.set_setting(self.name, key, value)

    # -- the sound -------------------------------------------------------------

    def level(self, age):
        """The chime's level *age* seconds into ringing: from `QUIET` up to
        the Loudness setting over `RISE_S`."""
        top = LOUDNESS.get(self.settings.get("loudness"), LOUDNESS["medium"])
        if age >= RISE_S:
            return top
        return QUIET + (top - QUIET) * max(0, age) / RISE_S

    def _sound(self, age):
        if self._chimed is not None and ticks_diff(ticks_ms(), self._chimed) < CHIME_MS:
            return
        self._chimed = ticks_ms()
        chimes = self._chimes()
        if chimes is not None:
            chimes.play("alarm", self.level(age))

    def _chimes(self):
        """The chimes to play on: the Bluetooth speaker's while it has its
        output open, which a second output would fight, else its own."""
        speaker = services.get("btspeaker")
        if speaker is not None and speaker.st.get("out") is not None:
            return speaker.st["chimes"]
        if self.out is None and not self._sounding:
            self._sounding = True  # one try per ringing: a board without audio rings silently
            try:
                out = self.parts._speaker(RATE)
                if out is None:
                    print("alarms: no audio out; ringing silently")
                    return None
                attach = getattr(out, "attach", None)
                if attach is not None:
                    attach(self.app)
                out.play(self.chimes.mix(RATE))
                self.out = out
            except Exception as e:  # noqa: BLE001 - the card still shows
                print("alarms: no audio out:", e)
                return None
        return self.chimes if self.out is not None else None

    def _quiet(self):
        """Close its own output."""
        self._sounding = False
        self._chimed = None
        out = self.out
        self.out = None
        if out is not None:
            try:
                out.stop()
            except Exception:  # noqa: BLE001 - closing it matters more
                pass
            detach = getattr(out, "detach", None)
            if detach is not None:
                detach()
            out.close()
        self.chimes.close()
