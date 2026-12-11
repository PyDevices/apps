# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The alarms service (``applibs.time.alarms``), on a pretend board and clock.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/alarms_contract.py
    python tests/appkit/alarms_contract.py --plant=shed-drops   # must FAIL

The clock, the speaker, the chimes and the ringing card are stand-ins, so
the checks move the time and look at what rang. It prints one PASS/FAIL line
per check and exits non-zero on any failure. ``--plant=NAME`` breaks the
service in one known way first (see ``PLANTS``), and the check that guards
against it must fail.

It needs a folder to write in, from ``APPKIT_TEST_DIR``.
"""

import sys

try:
    _here = __file__
except NameError:  # pragma: no cover
    _here = sys.argv[0]
_sep = "\\" if "\\" in _here else "/"
_dir = _here.rsplit(_sep, 1)[0] if _sep in _here else "."
sys.path.insert(0, _dir)
sys.path.insert(0, _dir + _sep + ".." + _sep + ".." + _sep + "lib")

import os

from applibs.time import alarms
from applibs.app import clock, data, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/alarms-data"
CLOCK = [None]  # the pretend local time, as a stamp; None while unset
SOUND = []  # (kind, level) for every chime
OUTS = []  # every speaker opened
CARDS = []  # every card made


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend board -----------------------------------------------------------


class Timer:
    def __init__(self, cb):
        self.cb = cb
        self.running = True

    def deinit(self):
        self.running = False


class App:
    def __init__(self):
        self.timers = []

    def every(self, ms, cb):
        t = Timer(cb)
        self.timers.append(t)
        return t

    def after(self, ms, cb):
        return self.every(ms, cb)

    def tick(self, n=1):
        for _ in range(n):
            for t in list(self.timers):
                if t.running:
                    t.cb(t)


class Out:
    def __init__(self, rate):
        self.rate = rate
        self.playing = None
        self.closed = False

    def play(self, sample):
        self.playing = sample

    def stop(self):
        self.playing = None

    def close(self):
        self.closed = True


class FakeChimes:
    def __init__(self):
        self.mixed = False

    def mix(self, rate, music=None):
        self.mixed = True
        return "mixer"

    def play(self, kind, level=0.8):
        SOUND.append((kind, level))
        return True

    def close(self):
        self.mixed = False


class Card:
    def __init__(self):
        self.shown = None
        self.opened = 0

    def open(self, ring):
        self.shown = ring
        self.opened += 1

    def close(self):
        self.shown = None


def _speaker(rate):
    out = Out(rate)
    OUTS.append(out)
    return out


def _card(service):
    card = Card()
    CARDS.append(card)
    return card


alarms.local_now = lambda zone=None: CLOCK[0]
alarms._localtime = lambda: None
alarms._speaker = _speaker
alarms._card = _card
alarms.Chimes = FakeChimes
alarms.CHIME_MS = 0  # a chime every tick, so each tick shows its level

# 2026-12-07 was a Monday.
MONDAY = alarms.days_from_civil(2026, 12, 7)


def at(h, m, s=0, day=0):
    """A stamp: *day* days after Monday 2026-12-07, at h:m:s."""
    return (MONDAY + day) * 86400 + h * 3600 + m * 60 + s


def board(now=None):
    """A fresh pretend board, the clock at *now* (Monday 06:00 by default)."""
    services._reset()
    try:
        os.remove(ROOT + "/" + services.FILE)
    except OSError:
        pass
    CLOCK[0] = at(6, 0) if now is None else now
    SOUND[:] = []
    OUTS[:] = []
    CARDS[:] = []
    app = App()
    services.boot(app)
    return app


def restart(now):
    """The board restarts, or loses power, and is back at *now*: the services
    stop, and boot again from what was saved."""
    services._reset()
    CLOCK[0] = now
    app = App()
    services.boot(app)
    return app


def run_to(app, when, step=1):
    """Move the clock to *when*, a tick every *step* seconds."""
    while CLOCK[0] < when:
        CLOCK[0] = min(when, CLOCK[0] + step)
        app.tick()


def svc():
    return services.get("alarms")


def ring_id():
    ring = svc().ringing()
    return None if ring is None else ring["id"]


def armed(app):
    """Whether the service's tick runs on *app*."""
    s = svc()
    return s is not None and s._timer is not None and s._timer.running and s._timer in app.timers


# -- the checks ------------------------------------------------------------------


@check
def boot_runs_it_and_nothing_ticks_with_no_alarm():
    app = board()
    expect(svc() is not None, "the alarms service didn't start at boot")
    expect(not armed(app), "it ticks with no alarm set")


@check
def an_alarm_rings_at_its_time_with_card_and_sound():
    app = board(at(6, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0, "label": "Work"})
    expect(armed(app), "setting an alarm didn't start the tick")
    run_to(app, at(6, 59, 59))
    expect(ring_id() is None, "it rang early")
    run_to(app, at(7, 0))
    expect(ring_id() == a["id"], "it didn't ring at 07:00")
    expect(CARDS and CARDS[0].shown is not None and CARDS[0].shown["label"] == "Work", "no card, or not its label")
    expect(OUTS and OUTS[0].playing == "mixer", "the speaker didn't open on the chimes")
    expect(SOUND and SOUND[0][0] == "alarm", "no alarm chime: %r" % (SOUND,))


@check
def the_sound_starts_quiet_and_rises():
    app = board(at(6, 59, 59))
    alarms.save_alarm({"hour": 7, "minute": 0})
    run_to(app, at(7, 0))
    run_to(app, at(7, 2))
    levels = [lv for kind, lv in SOUND]
    expect(levels[0] <= alarms.QUIET + 1e-6, "it starts at %r, not quiet" % levels[0])
    expect(all(b >= a for a, b in zip(levels, levels[1:])), "it doesn't only rise: %r" % (levels[:8],))
    top = alarms.LOUDNESS["medium"]
    expect(abs(levels[-1] - top) < 1e-6, "it ends at %r, not the setting's %r" % (levels[-1], top))
    expect(max(levels) <= 0.5, "louder than -6 dBFS: %r" % max(levels))


@check
def snooze_rings_again_after_nine_minutes():
    app = board(at(6, 59, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0})
    run_to(app, at(7, 0, 5))
    svc().snooze()
    expect(ring_id() is None, "still ringing after Snooze")
    expect(OUTS[-1].closed, "the speaker stayed open through the snooze")
    expect(CARDS[0].shown is None, "the card stayed up through the snooze")
    expect(alarms.next_alarm()[1].get("snoozed"), "next_alarm doesn't show the snooze")
    run_to(app, at(7, 9, 4))
    expect(ring_id() is None, "the snooze rang before 9 minutes")
    run_to(app, at(7, 9, 5))
    expect(ring_id() == a["id"], "the snooze didn't ring at 9 minutes")


@check
def stop_ends_it_and_a_one_time_alarm_turns_off():
    app = board(at(6, 59, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0})
    run_to(app, at(7, 0))
    svc().dismiss()
    expect(ring_id() is None and svc().snoozed() is None, "Stop left it ringing or snoozed")
    expect(OUTS[-1].closed and CARDS[0].shown is None, "Stop left the sound or the card")
    expect(not alarms.listing()[0]["on"], "a one-time alarm stayed on after ringing")
    run_to(app, at(7, 0, 0, day=1), step=60)
    expect(ring_id() is None, "a one-time alarm rang a second day")
    expect(not armed(app), "it still ticks with nothing set")
    expect(a["id"] == alarms.listing()[0]["id"], "the alarm went from the list")


@check
def a_repeating_alarm_rearms_for_the_next_day():
    app = board(at(6, 59, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0, "days": [0, 1]})
    run_to(app, at(7, 0))
    expect(ring_id() == a["id"], "it didn't ring on Monday")
    svc().dismiss()
    expect(alarms.listing()[0]["on"], "a repeating alarm turned off")
    run_to(app, at(7, 0, 30))
    expect(ring_id() is None, "it rang twice on Monday")
    CLOCK[0] = at(6, 59, 59, day=1)
    run_to(app, at(7, 0, 0, day=1))
    expect(ring_id() == a["id"], "it didn't ring again on Tuesday")
    svc().dismiss()
    CLOCK[0] = at(6, 59, 59, day=2)
    run_to(app, at(7, 0, 30, day=2))
    expect(ring_id() is None, "it rang on Wednesday, a day it doesn't repeat")
    when, nxt = alarms.next_alarm()
    expect(when == at(7, 0, 0, day=7), "the next one isn't next Monday: %r" % (when,))


@check
def a_late_board_catches_up_under_a_minute():
    app = board(at(6, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0})
    app.tick()
    CLOCK[0] = at(7, 0, 45)  # busy, or restarting, through 07:00
    app.tick()
    expect(ring_id() == a["id"], "an alarm missed by 45 s didn't ring")


@check
def an_alarm_missed_by_more_is_skipped():
    app = board(at(6, 59))
    alarms.save_alarm({"hour": 7, "minute": 0})
    app.tick()
    CLOCK[0] = at(7, 1, 30)
    app.tick()
    expect(ring_id() is None, "an alarm missed by 90 s rang")
    expect(not alarms.listing()[0]["on"], "a skipped one-time alarm stayed on")


@check
def a_time_just_past_waits_for_its_next_turn():
    app = board(at(7, 0, 20))
    alarms.save_alarm({"hour": 7, "minute": 0, "days": [0, 1, 2, 3, 4, 5, 6]})
    app.tick(3)
    expect(ring_id() is None, "a new alarm rang at once for a time 20 s past")


@check
def an_armed_alarm_survives_a_restart():
    board(at(6, 50))
    a = alarms.save_alarm({"hour": 7, "minute": 0})
    app = restart(at(6, 59, 50))
    expect(armed(app), "nothing ticks after the restart")
    run_to(app, at(7, 0))
    expect(ring_id() == a["id"], "the alarm didn't ring after a restart")


@check
def a_ringing_alarm_rings_on_after_a_power_cut():
    app = board(at(6, 59, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0})
    run_to(app, at(7, 0, 5))
    app = restart(at(7, 0, 40))
    app.tick()
    expect(ring_id() == a["id"], "the ringing didn't come back")
    expect(CARDS and OUTS, "the card or the sound didn't come back")
    svc().snooze()
    app = restart(at(7, 9, 0))
    run_to(app, at(7, 9, 40))
    expect(ring_id() == a["id"], "the snooze didn't ring after a restart")


@check
def shed_never_drops_an_armed_alarm():
    app = board(at(6, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0, "days": [0]})
    services.shed()
    run_to(app, at(7, 0))
    expect(ring_id() == a["id"], "after an idle shed, the alarm didn't ring")
    expect(not services.shed(), "shed let the sound go while it rang")
    expect(not OUTS[-1].closed, "shed closed the speaker while it rang")


@check
def unanswered_it_stops_by_itself():
    app = board(at(6, 59, 59))
    alarms.save_alarm({"hour": 7, "minute": 0})
    run_to(app, at(7, 0))
    run_to(app, at(7, 0) + alarms.RING_S, step=10)
    expect(ring_id() is None, "it rang on past RING_S")
    expect(OUTS[-1].closed, "the speaker stayed open")


@check
def nothing_rings_while_the_clock_is_unset():
    app = board(None)
    CLOCK[0] = None
    a = alarms.save_alarm({"hour": 7, "minute": 0, "days": [0]})
    app.tick(5)
    expect(ring_id() is None, "it rang with no clock")
    expect(alarms.next_alarm() is None, "next_alarm with no clock")
    CLOCK[0] = at(6, 59, 59)
    run_to(app, at(7, 0))
    expect(ring_id() == a["id"], "it didn't ring once the clock was set")


@check
def off_in_settings_nothing_rings_and_deleting_drops_a_snooze():
    app = board(at(6, 59, 59))
    a = alarms.save_alarm({"hour": 7, "minute": 0})
    run_to(app, at(7, 0))
    svc().snooze()
    alarms.remove(a["id"])
    expect(svc().snoozed() is None, "deleting the alarm left its snooze")
    expect(alarms.listing() == [], "it's still listed")
    services.enable("alarms", False)
    expect(alarms.next_alarm() is None, "next_alarm while alarms are off")
    alarms.save_alarm({"hour": 7, "minute": 30})
    expect(svc() is None, "it runs while off")
    services.enable("alarms", True)
    expect(svc() is not None and armed(app), "turned on, it doesn't tick")


@check
def armed_says_the_next_alarm_for_the_bar():
    app = board(at(6, 0))
    expect(svc().armed() is None, "armed with no alarm set")
    late = alarms.save_alarm({"hour": 9, "minute": 0})
    early = alarms.save_alarm({"hour": 7, "minute": 0})
    nxt = svc().armed()
    expect(nxt is not None and nxt["id"] == early["id"], "armed isn't the next one: %r" % (nxt,))
    alarms.turn(early["id"], False)
    expect(svc().armed()["id"] == late["id"], "armed shows an alarm turned off")
    alarms.turn(late["id"], False)
    expect(svc().armed() is None, "armed with every alarm off")
    alarms.turn(late["id"], True)
    run_to(app, at(9, 0))
    svc().snooze()
    expect(svc().armed().get("snoozed"), "armed doesn't show the snooze")


@check
def bad_times_are_refused():
    board()
    for bad in ({"hour": 24, "minute": 0}, {"hour": 7, "minute": 60}, {"hour": 7, "minute": 0, "days": [7]}):
        try:
            alarms.save_alarm(bad)
        except ValueError:
            continue
        raise AssertionError("it took %r" % (bad,))


@check
def the_days_read_as_a_person_says_them():
    expect(alarms.days_text([]) == "Once")
    expect(alarms.days_text([0, 1, 2, 3, 4]) == "Weekdays")
    expect(alarms.days_text([5, 6]) == "Weekends")
    expect(alarms.days_text(range(7)) == "Every day")
    expect(alarms.days_text([0, 2, 4]) == "Mon Wed Fri")
    expect(alarms.weekday(MONDAY) == 0, "2026-12-07 isn't a Monday by its count")


@check
def an_alarm_reads_as_the_clock_does():
    try:
        clock._hour24 = False
        expect(alarms.clock_text(7, 0) == "7:00 AM", "12-hour, the default: %r" % (alarms.clock_text(7, 0),))
        expect(alarms.clock_text(19, 30) == "7:30 PM", "12-hour evening: %r" % (alarms.clock_text(19, 30),))
        clock._hour24 = True
        expect(alarms.clock_text(7, 0) == "07:00", "24-hour once it's on: %r" % (alarms.clock_text(7, 0),))
    finally:
        clock._hour24 = None


# -- planted faults ---------------------------------------------------------------


def _plant_shed_drops():
    def shed(self):
        if self._timer is not None:
            self._timer.deinit()
        return True

    alarms.Alarms.shed = shed


def _plant_late_rings():
    alarms.CATCH_UP_S = 10 ** 6


def _plant_once_stays_on():
    keep = alarms.Alarms._keep

    def _keep(self, key, value):
        if key == "alarms":
            value = [dict(a, on=True) for a in value]
        keep(self, key, value)

    alarms.Alarms._keep = _keep


def _plant_snooze_short():
    alarms.SNOOZE_S = 60


def _plant_no_rearm():
    last = alarms.last_time

    def last_time(alarm, now):
        when = last(alarm, now)
        # Only the first day's: the next day never comes due.
        return when if when is not None and when < at(12, 0) else None

    alarms.last_time = last_time


def _plant_loud_start():
    alarms.QUIET = 0.5


def _plant_forget_restart():
    def start(self):
        services.Service.start(self)

    alarms.Alarms.start = start


def _plant_own_hours():
    alarms.clock_text = lambda hour, minute: "%02d:%02d" % (hour, minute)


def _plant_armed_first():
    def armed(self):
        on = [a for a in self.settings.get("alarms") or () if a.get("on")]
        return on[0] if on else None

    alarms.Alarms.armed = armed


PLANTS = {
    "armed-first": (_plant_armed_first, "armed_says_the_next_alarm_for_the_bar"),
    "shed-drops": (_plant_shed_drops, "shed_never_drops_an_armed_alarm"),
    "late-rings": (_plant_late_rings, "an_alarm_missed_by_more_is_skipped"),
    "once-stays-on": (_plant_once_stays_on, "stop_ends_it_and_a_one_time_alarm_turns_off"),
    "snooze-short": (_plant_snooze_short, "snooze_rings_again_after_nine_minutes"),
    "no-rearm": (_plant_no_rearm, "a_repeating_alarm_rearms_for_the_next_day"),
    "loud-start": (_plant_loud_start, "the_sound_starts_quiet_and_rises"),
    "forget-restart": (_plant_forget_restart, "an_armed_alarm_survives_a_restart"),
    "own-hours": (_plant_own_hours, "an_alarm_reads_as_the_clock_does"),
}


def run(only=None):
    failed = 0
    for fn in TESTS:
        if only and fn.__name__ not in only:
            continue
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL", fn.__name__, "-", repr(exc))
        else:
            print("PASS", fn.__name__)
    total = len(only) if only else len(TESTS)
    print("{} checks, {} failed ({})".format(total, failed, sys.implementation.name))
    return failed


def main(argv):
    data.set_root(ROOT)
    data.makedirs(ROOT)
    only = []
    for arg in argv:
        if arg.startswith("--plant="):
            name = arg[len("--plant="):]
            plant, target = PLANTS[name]
            plant()
            only.append(target)
            print("PLANTED", name, "->", target)
        else:
            only.append(arg)
    code = 1 if run(only) else 0
    services._reset()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
