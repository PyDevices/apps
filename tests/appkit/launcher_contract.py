# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.launcher checks, the switch test and the restart run.

A plain script so it runs on CPython and MicroPython alike::

    python tests/launcher_contract.py                    # the checks
    micropython -X heapsize=640k tests/launcher_contract.py --switches=100
    micropython tests/launcher_contract.py --plant=global --switches=100

``--switches=N`` alternates N in-process switches between two sample apps
and requires free heap and the largest free block to stay flat. With
``--plant=global`` (an app that parks a callback in a shared global) or
``--plant=data`` (one that parks plain data) the run must end in a REAL
restart instead: the process exits (MicroPython, run it under
``python -m applibs.app.launcher``) or execs itself (CPython), boots into the
app the switch asked for, and prints ``LANDED <name>``.

On a board whose heap grows into PSRAM (an ESP32-S3), add
``--probe-limit=1048576``: the largest-block reading after every switch
otherwise searches megabytes and takes seconds.

``tests/test_launcher.py`` runs all of these.
"""

import gc
import os
import sys

try:
    _here = __file__
except NameError:  # pragma: no cover
    _here = sys.argv[0]
_sep = "\\" if "\\" in _here else "/"
_dir = _here.rsplit(_sep, 1)[0] if _sep in _here else "."
sys.path.insert(0, _dir)
sys.path.insert(0, _dir + _sep + ".." + _sep + "lib")

# The switch run's records (`switch_run`), made before anything is imported:
# under a tight heap, what the imports leave may hold no 8 KB in one piece.
_RECORDS = []
for _arg in sys.argv[1:]:
    if _arg.startswith("--switches="):
        _RECORDS = [[0] * int(_arg.split("=", 1)[1]), [0] * int(_arg.split("=", 1)[1])]

import multimer
from appdev import App
from applibs.app import foreground
from applibs.app import launcher as L
from applibs.app.scope import open_scopes
from sample_apps import shared

MICROPYTHON = sys.implementation.name == "micropython"

APPS = {
    "clock": "sample_apps.clock",
    "counter": "sample_apps.counter",
    "leaky": "sample_apps.leaky",
    "hoarder": "sample_apps.hoarder",
    "badclose": "sample_apps.badclose",
    "slowstart": "sample_apps.slowstart",
    "broken": "sample_apps.nonexistent",
    "huge": "sample_apps.huge",
}

#: The most free heap and the largest free block may move over a switch run.
TOLERANCE = 2048

TESTS = []
_OPTS = {"plant": None, "switches": 0, "lvgl": True, "verbose": False, "probe_limit": None}


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


def _now_ns():
    import time

    fn = getattr(time, "time_ns", None)
    return fn() if fn is not None else int(time.time() * 1e9)


class _Restarted(BaseException):
    pass


class _Stub:
    """Stands in for restart_into() in the in-process checks."""

    def __init__(self):
        self.calls = []

    def __call__(self, name, count=1):
        self.calls.append((name, count))
        raise _Restarted(name)

    def __enter__(self):
        self._orig = L.restart_into
        L.restart_into = self
        return self

    def __exit__(self, *exc):
        L.restart_into = self._orig
        return False


def _app():
    return App.current() or App()


def _launcher(**kw):
    return L.Launcher(_app(), APPS, **kw)


def _lvgl():
    if _OPTS["lvgl"]:
        try:
            shared.lvgl_display()
        except Exception:
            pass


def _exercise(app):
    for _ in range(3):
        app.poll()
        multimer.sleep_ms(4)
    lv = shared.lvgl_ready()
    if lv is not None:
        lv.timer_handler()


# -- checks ---------------------------------------------------------------------


@check
def boot_starts_home_and_switch_swaps():
    la = _launcher(home="clock")
    expect(la.boot() == "clock", "boot did not start home")
    expect(la.current == "clock" and la.scope is not None, "no current app")
    expect(shared.last_started == "clock", "clock's main did not run")
    first = la.scope
    _exercise(la.app)
    expect(la.switch("counter") == "switch", "switch was not in-process")
    expect(first.closed, "old scope left open")
    expect("sample_apps.clock" not in sys.modules, "old app still imported")
    expect(la.current == "counter" and shared.last_started == "counter", "counter not started")
    expect(la.switches == 1, "switch count %d" % la.switches)
    la.stop()
    expect(la.current is None and "sample_apps.counter" not in sys.modules, "stop() left the app")


@check
def request_defers_to_a_safe_point():
    la = _launcher()
    la.boot("clock")
    # held, so a pause on a busy machine can't deliver the timer before the check
    with multimer.hold():
        la.scope.switch("counter")
        expect(la.current == "clock", "request() switched at once")
    multimer.sleep_ms(10)
    expect(la.current == "counter", "request() never switched")
    la.stop()


@check
def a_request_opens_the_app_at_a_place():
    la = _launcher()
    la.boot("clock")
    expect(la.scope.at is None, "an app opened plainly has at %r" % (la.scope.at,))
    la.scope.switch("counter", at="Bluetooth")
    multimer.sleep_ms(10)
    expect(la.current == "counter" and la.scope.at == "Bluetooth", "at didn't reach the app: %r" % (la.scope.at,))
    la.request("clock")
    multimer.sleep_ms(10)
    expect(la.current == "clock" and la.scope.at is None, "at outlived its request: %r" % (la.scope.at,))
    la.stop()


class _SlowTimer(multimer.Timer):
    """A timer whose arming takes 3 ms, as on a machine that pauses the
    program there: the timer is due by the time ``init()`` returns."""

    def init(self, **kw):
        multimer.Timer.init(self, **kw)
        t0 = multimer.ticks_ms()
        while multimer.ticks_diff(multimer.ticks_ms(), t0) < kw.get("period", 1) + 2:
            pass


class _SlowTimers:
    def __getattr__(self, name):
        return _SlowTimer if name == "Timer" else getattr(multimer, name)


@check
def request_due_before_it_returns_still_defers():
    real, L.multimer = L.multimer, _SlowTimers()
    try:
        la = _launcher()  # its request timers are slow ones
        la.boot("clock")
        la.request("counter")
        expect(la.current == "clock", "request() switched before it returned")
    finally:
        L.multimer = real
    multimer.sleep_ms(10)
    expect(la.current == "counter", "request() never switched")
    expect(la._pending is None, "a fired request is still pending")
    la.stop()


def _until(ready, ms=2000):
    """Deliver timers until *ready()*, for at most *ms*: a busy machine is slow, not wrong."""
    t0 = multimer.ticks_ms()
    while not ready() and multimer.ticks_diff(multimer.ticks_ms(), t0) < ms:
        multimer.sleep_ms(5)


class _EagerTimer(multimer.Timer):
    """A timer on a host that delivers between bytecodes: armed due at once,
    it fires before ``init()`` has returned, unless a hold is on."""

    def init(self, **kw):
        multimer.Timer.init(self, **kw)
        multimer.sleep_ms(kw.get("period", 1) + 2)  # delivers what's due, except under a hold


class _EagerTimers:
    def __getattr__(self, name):
        return _EagerTimer if name == "Timer" else getattr(multimer, name)


@check
def request_that_fires_at_once_leaves_nothing_pending():
    real, L.multimer = L.multimer, _EagerTimers()
    try:
        la = _launcher()  # its request timers are eager ones
        la.boot("clock")
        la.request("counter")
    finally:
        L.multimer = real
    multimer.sleep_ms(10)
    expect(la.current == "counter", "request() never switched")
    expect(la._pending is None, "a fired request is still pending")
    la.stop()


@check
def request_from_a_requested_apps_main_still_switches():
    la = _launcher()
    la.add("redirect", "sample_apps.redirect")
    la.boot("clock")
    la.request("redirect")
    _until(lambda: la.current == "counter")
    expect(la.current == "counter", "a request made while a requested switch ran was lost: %r" % (la.current,))
    la.stop()


@check
def request_under_the_loop_starts_on_its_next_turn():
    # With the main loop running, a host that checks its heap closes the old
    # app from the request's timer and starts the next one from the loop.
    la = _launcher()
    la.boot("clock")
    foreground._serving = True
    try:
        la.request("counter")
        multimer.sleep_ms(20)
        if L._HEAP:
            expect(la.current is None, "the next app started inside the request's callback: %r" % (la.current,))
            foreground._run_turns()
        expect(la.current == "counter", "the request never switched: %r" % (la.current,))
    finally:
        foreground._serving = False
        del foreground._turns[:]
        la.stop()


@check
def unknown_app_is_refused():
    la = _launcher()
    for fn in (lambda: la.switch("nope"), lambda: la.request("nope")):
        try:
            fn()
        except ValueError:
            continue
        raise AssertionError("an unknown app was accepted")


@check
def failed_start_falls_back_to_home():
    la = _launcher(home="clock")
    la.boot()
    la.switch("broken")
    expect(la.current == "clock", "home not restarted after a failed start: %r" % (la.current,))
    la.stop()
    la = _launcher()
    la.boot("clock")
    try:
        la.switch("broken")
    except ImportError:
        pass
    else:
        raise AssertionError("a failed start without a home did not raise")
    expect(la.current is None, "a failed start left a current app")


@check
def baseline_probe_is_capped():
    # An uncapped probe on a heap that grows on demand (ESP32 with PSRAM)
    # takes nearly all of the PSRAM for a moment.
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    cap = getattr(L, "PROBE_LIMIT", 1 << 20)
    la = _launcher()
    la.boot("clock")
    expect(la.baseline[1] <= cap, "baseline probe found %d B, over the %d B cap" % (la.baseline[1], cap))
    expect(la.min_block <= cap // 4, "min_block %d B" % la.min_block)
    la.stop()


class _CountedGC:
    """The gc module, counting collections: each try of the block probe ends in one."""

    def __init__(self):
        self.collects = 0

    def collect(self):
        self.collects += 1
        gc.collect()

    def mem_free(self):
        return gc.mem_free()


@check
def baseline_probe_takes_few_tries():
    # On an ESP32's PSRAM each try takes a quarter second, and the search
    # runs before the first app shows. The threshold is a quarter of the
    # block, so the search needn't find it to the byte.
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    cap = L.PROBE_LIMIT
    counted = _CountedGC()
    L.gc, L.PROBE_LIMIT = counted, gc.mem_free() * 4  # more than this heap has, so it searches
    try:
        la = _launcher()
        la._measure_baseline()
    finally:
        L.gc, L.PROBE_LIMIT = gc, cap
    expect(counted.collects <= 10, "the baseline probe took %d tries" % counted.collects)


@check
def forced_low_heap_restarts_into_the_requested_app():
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    la = _launcher()
    la.boot("clock")
    la.min_free = gc.mem_free() + gc.mem_alloc()  # more than the whole heap
    with _Stub() as stub:
        try:
            la.switch("counter")
        except _Restarted:
            pass
    expect(stub.calls == [("counter", 1)], "restart calls: %r" % (stub.calls,))
    expect("free heap" in "".join(L._said[-1:]), "reason not given: %r" % (L._said[-1:],))


@check
def a_low_reading_with_room_to_allocate_does_not_restart():
    # A heap that grows on demand reads low with room to spare: the launcher
    # tries the allocation before it restarts.
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    la = _launcher()
    la.boot("clock")
    # A quarter of what's free, but no more than one block can hold: the
    # check allocates it in one piece, and a small heap may be fragmented.
    la.min_free = min(gc.mem_free() // 4, L.largest_free_block())
    la.min_block = None
    expect(la._low(la.min_free - 1) is None, "restarted with %d B there to allocate" % la.min_free)
    la.min_free = gc.mem_free() + gc.mem_alloc()  # more than the whole heap
    expect(la._low(la.min_free - 1) is not None, "no restart with the heap short")
    la.stop()


@check
def no_free_block_restarts():
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    la = _launcher()
    la.boot("clock")
    la.min_block = (gc.mem_free() + gc.mem_alloc()) * 2
    with _Stub() as stub:
        try:
            la.switch("counter")
        except _Restarted:
            pass
    expect(stub.calls == [("counter", 1)], "restart calls: %r" % (stub.calls,))


class _Holder:
    """A running service that holds part of the heap on purpose, as a second
    screen's stream does; `held` is what it owns up to."""

    name = "stream"

    def __init__(self, size, piece=512):
        self.pieces = [bytearray(piece) for _ in range(size // piece)]
        self.size = len(self.pieces) * piece
        self.held = 0

    def shed(self):
        return False


def _stream_after_home(owned, leak=0):
    # Home starts, then a stream takes three fifths of what was free: enough
    # to leave four fifths of min_free once the app has closed. Returns the
    # restarts the next switch asked for.
    from applibs.app import services

    la = _launcher()
    la.boot("clock")
    la.min_block = None
    hog = _Holder(la.baseline[0] - la.min_free * 4 // 5)
    hog.held = hog.size if owned else 0
    services._running[hog.name] = hog
    extra = _Holder(leak) if leak else None
    try:
        with _Stub() as stub:
            try:
                la.switch("counter")
            except _Restarted:
                pass
        return stub.calls
    finally:
        services._running.pop(hog.name, None)
        hog = extra = None
        la.stop()


@check
def what_a_service_holds_on_purpose_does_not_restart():
    # A stream started after Home takes more than half of what was free then.
    # Owned up to, it isn't an app's leak; the same memory not owned up to is,
    # and so is an app's leak beside it.
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    if gc.mem_free() + gc.mem_alloc() < 1 << 20:
        print("    (a heap under 1 MB is too broken up to hold the stream beside an app: skipped)")
        return
    from applibs.app import services

    calls = _stream_after_home(True)
    expect(calls == [], "restarted for memory a service holds on purpose: %r" % (L._said[-1:],))
    calls = _stream_after_home(False)
    expect(calls == [("counter", 1)], "memory no service owns up to didn't restart: %r" % (calls,))
    # Beside the stream the line is half of what it leaves: a fifth of the
    # baseline here, and a leak of a quarter goes under it.
    gc.collect()
    calls = _stream_after_home(True, (gc.mem_free() + gc.mem_alloc()) // 4)
    expect(calls == [("counter", 1)], "a leak beside the stream didn't restart: %r" % (calls,))

    # Measured with the stream running, then the stream stops: what it gave
    # back was never counted, so the heap reads as before.
    hog = _Holder(gc.mem_free() * 3 // 5)
    hog.held = hog.size
    services._running[hog.name] = hog
    la = _launcher()
    try:
        la.boot("clock")
        la.min_block = None
        expect(la.baseline_held == hog.size, "the baseline missed what was held: %r" % (la.baseline_held,))
        services._running.pop(hog.name, None)
        hog = None
        with _Stub() as stub:
            try:
                la.switch("counter")
            except _Restarted:
                pass
        expect(stub.calls == [], "restarted after a service gave memory back: %r" % (L._said[-1:],))
    finally:
        services._running.pop("stream", None)
        la.stop()


@check
def a_start_block_no_restart_can_bring_back_settles_at_the_first_switch():
    # On an ESP32 with PSRAM the block measured at the start counts PSRAM the
    # heap could still grow into, which the running program can take for
    # good. The first switch settles for what it can have rather than
    # restart into the same shortfall.
    if not MICROPYTHON:
        print("    (CPython has no heap to read: skipped)")
        return
    la = _launcher()
    la.boot("clock")
    whole = gc.mem_free() + gc.mem_alloc()
    la.min_block = la._start_block = whole * 2  # as if measured before the heap was taken
    with _Stub() as stub:
        la.switch("counter")
        expect(stub.calls == [], "restarted at the first switch: %r" % (stub.calls,))
        expect(la.min_block < whole, "threshold left at %d B" % la.min_block)
        la.min_block = whole * 2  # the next switch keeps the threshold it's given
        try:
            la.switch("clock")
        except _Restarted:
            pass
    expect(stub.calls == [("clock", 1)], "restart calls: %r" % (stub.calls,))


@check
def close_that_raises_restarts():
    la = _launcher()
    la.boot("clock")

    def boom():
        raise RuntimeError("close blew up")

    la.scope.close = boom
    with _Stub() as stub:
        try:
            la.switch("counter")
        except _Restarted:
            pass
    expect(stub.calls == [("counter", 1)], "restart calls: %r" % (stub.calls,))
    expect("raised" in la.problems[0], "problem not recorded: %r" % (la.problems,))


@check
def close_that_reports_restarts():
    la = _launcher()
    la.boot("badclose")
    with _Stub() as stub:
        try:
            la.switch("clock")
        except _Restarted:
            pass
    expect(stub.calls == [("clock", 1)], "restart calls: %r" % (stub.calls,))


@check
def restarts_in_a_row_are_bounded():
    la = _launcher(max_restarts=2)
    la.boot("badclose")
    la._streak = 2  # as if two restarts led here
    with _Stub() as stub:
        la.switch("clock")
    expect(stub.calls == [], "restarted past max_restarts")
    expect(la.current == "clock", "did not carry on in-process")
    la.stop()


@check
def an_app_too_big_for_a_fresh_heap_goes_home():
    # The first MemoryError restarts into the app, for a fresh heap.
    la = _launcher(home="clock")
    la.boot()
    with _Stub() as stub:
        try:
            la.switch("huge")
        except _Restarted:
            pass
    expect(stub.calls == [("huge", 1)], "restart calls: %r" % (stub.calls,))
    la.stop()
    # Started from that restart, it fails the same way: Home, not another.
    L.save_next("huge", 1)
    la = _launcher(home="clock")
    with _Stub() as stub:
        name = la.boot()
    expect(stub.calls == [], "restarted again on a fresh heap: %r" % (stub.calls,))
    expect(la.current == "clock", "Home did not start: %r" % (la.current,))
    expect("doesn't fit" in "".join(L._said[-2:]), "not said: %r" % (L._said[-2:],))
    la.stop()


@check
def run_keeps_a_scanned_home():
    import applibs.app

    la = L.Launcher(_app())
    la.scan(_dir + _sep + "sample_home" + _sep + "apps")
    applibs.app._use_home(la)
    expect(la.home == "home", "home is %r" % (la.home,))
    expect(la._apps["home"] == "apps.home", "the scanned home was replaced by %r" % (la._apps["home"],))
    la = L.Launcher(_app())
    la.scan(_dir + _sep + "sample_set" + _sep + "apps")
    applibs.app._use_home(la)
    expect(la._apps["home"] == "applibs.app.home", "a folder without home got %r" % (la._apps["home"],))


@check
def scan_leaves_out_an_app_this_python_lacks():
    expect(L.lacks(["sys", "os.getcwd"]) is None, "an app with what it needs was refused")
    expect(L.lacks(["os.no_such_function"]) == "os.no_such_function", "a missing attribute went unseen")
    expect(L.lacks(["no_such_module_anywhere"]) == "no_such_module_anywhere", "a missing module went unseen")
    expect(L.lacks(["os.no_such_function|sys"]) is None, "one of two that will do was refused")
    expect(L.lacks(["os.no_such_function|no_such_module_anywhere"]) == "os.no_such_function|no_such_module_anywhere",
           "neither of two went unseen")
    expect(L.too_small([800, 480], (800, 480)) is None, "a screen just big enough was refused")
    expect(L.too_small([800, 480], (1024, 600)) is None, "a bigger screen was refused")
    expect(L.too_small(None, (64, 64)) is None, "an app with no screen size was refused")
    tall = L.too_small([800, 480], (480, 800))
    expect(tall == "a screen of at least 800 x 480; this one is 480 x 800", "a portrait screen gave %r" % (tall,))
    _lvgl()
    lv = shared.lvgl_ready()
    disp = lv.display_get_default() if lv is not None else None
    la = L.Launcher(_app())
    found = la.scan(_dir + _sep + "sample_needs" + _sep + "apps")
    # With no display open, an app's screen size can't be judged, so it stays.
    want = ["here", "small"] if disp is not None else ["here", "small", "wide"]
    expect(sorted(found) == want, "scan found %r" % (sorted(found),))
    expect(sorted(la.names) == want, "the launcher offers %r" % (la.names,))
    gone = la.left_out.get("gone")
    expect(gone == "os.no_such_function, which %s doesn't have" % sys.implementation.name, "gone was left out for %r" % (gone,))
    if disp is not None:
        size = (disp.get_horizontal_resolution(), disp.get_vertical_resolution())
        why = "a screen of at least 800 x 480; this one is %d x %d" % size
        expect(la.left_out.get("wide") == why, "wide was left out for %r" % (la.left_out.get("wide"),))
        said = None
        try:
            la.switch("wide")
        except ValueError as exc:
            said = str(exc)
        expect(said == "wide can't open here: it needs " + why, "opening wide said %r" % (said,))


@check
def scan_of_a_folder_without_apps_says_so():
    # A relative "apps" started from a folder that holds an apps checkout
    # finds a folder, but no app in it: that must not be an empty Home.
    try:
        __import__("_appkit_apps")
        return  # frozen apps fill the launcher whatever the folder holds
    except ImportError:
        pass
    la = L.Launcher(_app())
    said = None
    try:
        la.scan(_dir + _sep + "sample_checkout" + _sep + "apps")
    except OSError as exc:
        said = str(exc)
    expect(said is not None and "no apps" in said, "a folder without apps gave %r and the launcher %r" % (said, la.names))


@check
def pending_app_round_trip():
    # On a board this is the real RTC memory (or /next_app), without the reset.
    expect(L.host() in ("desktop", "cpython", "board"), "host %r" % (L.host(),))
    L.save_next("counter", 2)
    expect(L.take_next() == ("counter", 2), "state did not round-trip")
    expect(L.take_next() is None, "state not cleared once read")
    L.save_next("counter", 1)
    la = _launcher(home="clock")
    expect(la.boot() == "counter" and la.restarts == 1, "boot ignored the pending app")
    la.stop()
    L.save_next("not-registered", 1)
    la = _launcher(home="clock")
    expect(la.boot() == "clock", "boot took an unknown pending app")
    la.stop()


@check
def an_old_name_finds_the_renamed_app():
    # REPL became Terminal: a name saved before that still opens it.
    expect(L.RENAMED.get("repl") == "terminal", "no rename from repl: %r" % (L.RENAMED,))
    apps = dict(APPS, terminal="sample_apps.counter")
    L.save_next("repl", 1)
    la = L.Launcher(_app(), apps, home="clock")
    expect("repl" in la.names and "repl" not in tuple(la.names), "repl finds Terminal without being listed")
    expect("hidden" not in la.names, "an old name without an installed replacement was accepted")
    expect(la.boot() == "terminal" and la.current == "terminal", "a pending repl started %r" % (la.current,))
    la.switch("clock")
    la.switch("repl")
    expect(la.current == "terminal", "switch('repl') started %r" % (la.current,))
    la.stop()
    la = L.Launcher(_app(), apps, home="clock")
    expect(la.boot("repl") == "terminal", "a main.py's default of repl didn't start Terminal")
    la.stop()
    camera_apps = dict(APPS, camera="sample_apps.counter")
    L.save_next("detect", 1)
    la = L.Launcher(_app(), camera_apps, home="clock")
    expect(la.boot() == "camera" and la.scope.at == "Detect", "a pending Detect lost its mode")
    la.switch("security")
    expect(la.current == "camera" and la.scope.at == "Security", "the Security name lost its mode")
    la.stop()
    L.save_next("medialink_doorbell", 1)
    la = L.Launcher(_app(), dict(APPS, link="sample_apps.counter"), home="clock")
    expect(la.boot() == "link" and la.scope.at == "doorbell", "a pending Doorbell lost its mode")
    la.switch("medialink_hands_free")
    expect(la.current == "link" and la.scope.at == "hands_free", "the Hands free name lost its mode")
    la.stop()
    # Where the old app is still installed and the new one isn't, it keeps its name.
    la = L.Launcher(_app(), dict(APPS, repl="sample_apps.counter"), home="clock")
    expect("repl" in la.names and "terminal" not in la.names, "an installed repl lost its own name")
    expect(la.boot("repl") == "repl", "an installed repl was sent to the missing terminal")
    la.stop()
    # Installing the new name leaves the old folder behind: Home lists only
    # the new one. A retired app's folder, left the same way, isn't listed.
    la = L.Launcher(_app())
    found = la.scan(_dir + _sep + "sample_renamed" + _sep + "apps")
    expect(sorted(found) == ["terminal"], "the old folders gave %r" % (sorted(found),))
    for name in ("shell", "mp3"):
        expect(name not in la.info and name not in la.left_out, "%s is still listed" % name)
    expect(la._known("repl") == "terminal", "repl then opens %r" % (la._known("repl"),))
    path = L._hidden_path()
    try:
        with open(path) as f:
            kept = f.read()
    except OSError:
        kept = None
    try:
        with open(path, "w") as f:
            f.write('{"repl": "no keyboard", "clock": ""}')
        hidden = L.Launcher(_app(), apps, home="clock").hidden()
        expect(hidden == {"terminal": "no keyboard", "clock": ""}, "hidden list naming repl read as %r" % (hidden,))
        # Detect and Watch are parts of a bigger app now: hiding one mustn't hide all of it.
        with open(path, "w") as f:
            f.write('{"detect": "No vision modules", "watch": "", "camera": "No camera"}')
        hidden = L.Launcher(_app(), apps, home="clock").hidden()
        expect(hidden == {"camera": "No camera"}, "hidden list naming detect and watch read as %r" % (hidden,))
    finally:
        if kept is None:
            os.remove(path)
        else:
            with open(path, "w") as f:
                f.write(kept)


@check
def largest_free_block_is_measured():
    gc.collect()
    free = gc.mem_free() if MICROPYTHON else None
    # Capped: on a board whose heap grows into PSRAM an uncapped probe finds
    # nearly all of it, and a stale reference to its last buffer leaves no
    # room for the allocation below.
    block = L.largest_free_block(1 << 20)
    if not MICROPYTHON:
        expect(block is None, "CPython reported a block")
        return
    # Free is read first: a conservative collector can keep the probe's last
    # buffer alive for a while through a stale stack word, so a reading taken
    # after the probe can be low by up to a block.
    expect(0 < block <= free, "block %r vs free %r" % (block, free))
    b = bytearray(block - 64)  # it really can be allocated
    b = None


class _FakeHost:
    """Pretend to be another host: a fake ``machine`` or ``js`` module."""

    def __init__(self, host, name, module):
        self.host, self.name, self.module = host, name, module

    def __enter__(self):
        self._host = L.host
        self._prev = sys.modules.get(self.name)
        L.host = lambda: self.host
        sys.modules[self.name] = self.module
        return self.module

    def __exit__(self, *exc):
        L.host = self._host
        if self._prev is None:
            del sys.modules[self.name]
        else:
            sys.modules[self.name] = self._prev
        return False


class _Namespace:
    pass


def _fake_machine():
    m = _Namespace()
    m.mem = b""
    m.resets = 0

    class RTC:
        def memory(self, data=None):
            if data is None:
                return m.mem
            m.mem = bytes(data)

    def soft_reset():
        m.resets += 1
        raise _Restarted("soft_reset")

    def reset():
        m.hard_resets += 1
        raise _Restarted("reset")

    m.hard_resets = 0
    m.RTC = RTC
    m.soft_reset = soft_reset
    m.reset = reset
    return m


def _drop_reset_timer():
    for t in multimer.timers():
        if getattr(t, "name", None) == "launcher.reset":
            t.deinit()


class _Params:
    def __init__(self, search):
        self.items = []
        for part in search.lstrip("?").split("&"):
            if part:
                k, _, v = part.partition("=")
                self.items.append([k, v])

    def get(self, k):
        for item in self.items:
            if item[0] == k:
                return item[1]
        return None

    def set(self, k, v):
        for item in self.items:
            if item[0] == k:
                item[1] = v
                return
        self.items.append([k, v])

    def delete(self, k):
        self.items = [i for i in self.items if i[0] != k]

    def toString(self):
        return "&".join("%s=%s" % (k, v) for k, v in self.items)


def _fake_js(search):
    js = _Namespace()
    js.URLSearchParams = _Namespace()
    js.URLSearchParams.new = _Params
    js.window = _Namespace()
    js.window.location = _Namespace()
    js.window.location.search = search
    js.window.location.pathname = "/page.html"
    js.window.location.hash = ""
    js.window.history = _Namespace()
    js.replaced = []
    js.window.history.replaceState = lambda state, title, url: js.replaced.append(url)
    return js


@check
def board_fallback_uses_rtc_memory():
    # The ESP32 path, against a stand-in machine module: proven on a board
    # only when one runs it.
    with _FakeHost("board", "machine", _fake_machine()) as m:
        try:
            L.restart_into("counter", 2)
        except _Restarted:
            pass
        _drop_reset_timer()
        expect(m.resets == 1, "no soft_reset")
        expect(m.mem == b"applibs.app:counter\n2", "RTC memory %r" % (m.mem,))
        expect(L.take_next() == ("counter", 2), "boot did not read RTC memory")
        expect(m.mem == b"", "RTC memory not cleared")
        expect(L.take_next() is None, "read twice")


@check
def low_heap_restart_opens_link_at_the_picker():
    machine = _fake_machine()
    del machine.RTC  # Boards without RTC memory use the same file as desktop.
    with _FakeHost("board", "machine", machine):
        la = _launcher(home="clock")
        la.add("link", "sample_apps.counter")
        la.boot()
        heap, shed = L._HEAP, L._shed_services
        try:
            L._HEAP = False
            L._shed_services = lambda: False
            la._low = lambda free: "low heap"
            with multimer.hold():
                la.scope.switch("link", at="modes")
                try:
                    la._on_request(la._request_timers[0])
                except _Restarted:
                    pass
        finally:
            L._HEAP, L._shed_services = heap, shed
            _drop_reset_timer()
        expect(machine.resets == 1, "the switch didn't ask for a restart")
        rebooted = _launcher(home="clock")
        rebooted.add("link", "sample_apps.counter")
        expect(rebooted.boot() == "link" and rebooted.scope.at == "modes",
               "the restart lost the mode picker")
        rebooted.switch("clock")
        expect(rebooted.scope.at is None, "the next app inherited the opening place")
        rebooted.stop()


@check
def memory_error_restart_opens_link_at_the_old_mode():
    with _FakeHost("board", "machine", _fake_machine()) as machine:
        la = _launcher(home="clock")
        la.add("link", "sample_apps.huge")
        la.boot()
        try:
            la.switch("medialink_hands_free")
        except _Restarted:
            pass
        _drop_reset_timer()
        expect(machine.resets == 1, "the app's MemoryError didn't ask for a restart")
        rebooted = _launcher(home="clock")
        rebooted.add("link", "sample_apps.counter")
        expect(rebooted.boot() == "link" and rebooted.scope.at == "hands_free",
               "the restart lost the old name's mode")
        rebooted.stop()


@check
def board_fallback_from_a_callback_resets_the_chip():
    # An app asks to switch from a callback, where the SystemExit that
    # soft_reset() raises is caught by the scheduler and goes nowhere.
    d = multimer._dispatch
    with _FakeHost("board", "machine", _fake_machine()) as m:
        was = d._in_deliver
        d._in_deliver = True
        try:
            L.restart_into("counter")
        except _Restarted:
            pass
        finally:
            d._in_deliver = was
        expect(m.hard_resets == 1 and m.resets == 0, "from a callback: %d resets, %d soft" % (m.hard_resets, m.resets))
        # From top-level code: a soft reset, with a timer to reset the chip
        # if that soft reset is swallowed after all.
        try:
            L.restart_into("counter")
        except _Restarted:
            pass
        armed = [t for t in multimer.timers() if getattr(t, "name", None) == "launcher.reset"]
        _drop_reset_timer()
        expect(m.resets == 1 and m.hard_resets == 1, "from top level: %d soft, %d resets" % (m.resets, m.hard_resets))
        expect(len(armed) == 1, "no reset timer behind the soft reset")
        L.take_next()


@check
def browser_fallback_uses_the_query_string():
    # The browser path, against a stand-in js module.
    with _FakeHost("browser", "js", _fake_js("?theme=dark")) as js:
        L.restart_into("counter", 1, at="modes")
        loc = js.window.location
        expect(loc.search == "theme=dark&app=counter&app_restarts=1&app_at=modes", "search %r" % (loc.search,))
        la = _launcher()
        expect(la.boot() == "counter" and la.scope.at == "modes", "boot did not read the query")
        la.stop()
        expect(js.replaced == ["/page.html?theme=dark"], "query not cleaned: %r" % (js.replaced,))


@check
def a_quit_while_an_app_starts_waits_for_it():
    # A window closed while an app starts is read from a timer. The start
    # finishes first, and the quit then closes a whole app; nothing starts
    # after it. Last of the checks, on an App of its own, which it quits.
    app = App()
    la = L.Launcher(app, APPS)
    quit_timer = multimer.Timer(-1, name="contract.quit")

    def arm():
        quit_timer.init(mode=multimer.Timer.ONE_SHOT, period=1, callback=lambda t: app.request_quit())

    shared.last_started = shared.started_open = None
    shared.at_import = arm
    try:
        how = la.switch("slowstart")
    finally:
        shared.at_import = None
        quit_timer.deinit()
    expect(how == "start", "the start returned %r" % (how,))
    expect(shared.started_open, "main() ran on a scope the quit had closed")
    expect(shared.last_started == "slowstart", "main() did not finish")
    expect(app.quit_requested, "the quit was lost")
    expect(la.scope is None or la.scope.closed, "the quit left the app open")
    expect("sample_apps.slowstart" not in sys.modules, "the quit left the app imported")
    shared.last_started = None
    expect(la.switch("clock") is None, "an app started after the quit")
    expect(shared.last_started is None, "clock started after the quit")


# -- the switch run ---------------------------------------------------------------


def _record(la, i, frees, blocks):
    if not MICROPYTHON:
        return
    frees[i] = la.last[2]  # free heap after the old app closed, before the new one started
    blocks[i] = L.largest_free_block(_OPTS["probe_limit"])  # with the new app running


def _worst_drop(trace, skip):
    # The two apps differ in size, so each sample is compared with the first
    # one of the same app: the drift, not the difference between the apps.
    return max(trace[skip + (i % 2)] - trace[i] for i in range(skip, len(trace)))


def switch_run(n):
    """N alternating switches. With a plant, this ends in a real restart."""
    plant = {"global": "leaky", "data": "hoarder"}.get(_OPTS["plant"])
    force = _OPTS["plant"] == "force"  # a threshold no heap can meet: times the restart
    pair = ("clock", plant or "counter")
    _lvgl()
    la = L.Launcher(_app(), APPS)
    orig = L.restart_into

    def timed_restart(name, count=1):
        print("REQUESTED", name, "after %d in-process switches" % la.switches)
        with open(_timing_path(), "w") as f:
            f.write(str(_now_ns()))
        orig(name, count)

    L.restart_into = timed_restart
    la.boot(pair[0])
    frees, blocks = _RECORDS if _RECORDS and len(_RECORDS[0]) == n else ([0] * n, [0] * n)
    us = 0
    for i in range(n):
        _exercise(la.app)
        if force and i == 1:
            la.min_free = 1 << 30
        t0 = multimer.ticks_us()
        la.switch(pair[(i + 1) % 2])
        us += multimer.ticks_diff(multimer.ticks_us(), t0)
        _record(la, i, frees, blocks)
    L.restart_into = orig
    print("    %d in-process switches, %.2f ms each (close + collect + heap check + start)" % (n, us / n / 1000))
    if plant or force:
        print("NO RESTART")
        raise AssertionError("the planted leak never tripped the fallback")
    if MICROPYTHON:
        print("    baseline free %d B, block %d B; thresholds %d / %d B" % (la.baseline + (la.min_free, la.min_block)))
        dfree = _worst_drop(frees, 2)
        dblock = _worst_drop(blocks, 2)
        print(
            "    free after close %d..%d B (worst drop %d B); largest block %d..%d B (worst drop %d B); tolerance %d B"
            % (min(frees), max(frees), dfree, min(blocks), max(blocks), dblock, TOLERANCE)
        )
        if _OPTS["verbose"]:
            print("    free:", frees)
            print("    block:", blocks)
        expect(dfree <= TOLERANCE, "free heap fell %d B" % dfree)
        expect(dblock <= TOLERANCE, "largest block fell %d B" % dblock)
    expect(la.switches == n, "switches %d of %d" % (la.switches, n))
    la.stop()


def _timing_path():
    import os

    getenv = getattr(os, "getenv", None)  # boards have none
    return ((getenv and getenv("OMNIPYTHON_NEXT_APP")) or "next_app") + ".t"


def landed(la, name):
    """The process a restart started: report where it landed and how long it took."""
    ms = None
    try:
        with open(_timing_path()) as f:
            ms = (_now_ns() - int(f.read())) // 1000000
        import os

        os.remove(_timing_path())
    except (OSError, ValueError):
        pass
    _exercise(la.app)
    ok = shared.last_started == name and la.current == name and la.scope is not None
    print("LANDED", name, "restarts=%d" % la.restarts, "restart_ms=%s" % ms, "ran=%s" % ok)
    la.stop()
    return 0 if ok else 1


# -- runner -----------------------------------------------------------------------


def run(only=None):
    failed = 0
    for fn in TESTS:
        if only and fn.__name__ not in only:
            continue
        try:
            fn()
        except Exception as exc:
            failed += 1
            print("FAIL", fn.__name__, "-", exc)
            if _OPTS["verbose"]:
                pe = getattr(sys, "print_exception", None)
                if pe:
                    pe(exc)
                else:
                    import traceback

                    traceback.print_exc()
        else:
            print("PASS", fn.__name__)
        la_scope_cleanup()
    total = len(only) if only else len(TESTS)
    print("{} checks, {} failed ({})".format(total, failed, sys.implementation.name))
    return failed


def la_scope_cleanup():
    app = App.current()
    if app is not None:
        for s in open_scopes(app):
            try:
                s.close()
            except Exception:
                pass


def _finish(code):
    app = App.current()
    if app is not None:
        app._perform_teardown()
    multimer.stop_all()
    multimer.keepalive(False)
    return code


def main(argv):
    only = []
    for arg in argv:
        if arg.startswith("--plant="):
            _OPTS["plant"] = arg.split("=", 1)[1]
        elif arg.startswith("--switches="):
            _OPTS["switches"] = int(arg.split("=", 1)[1])
        elif arg.startswith("--probe-limit="):
            # On a board whose heap grows into PSRAM an uncapped probe after
            # every switch takes seconds.
            _OPTS["probe_limit"] = int(arg.split("=", 1)[1])
        elif arg == "--no-lvgl":
            _OPTS["lvgl"] = False
        elif arg == "-v":
            _OPTS["verbose"] = True
        else:
            only.append(arg)
    # Capture what the launcher says, for the checks that read its reasons.
    L._said = []
    orig_say = L._say

    def say(msg):
        L._said.append(msg)
        orig_say(msg)

    L._say = say
    if _OPTS["switches"]:
        # A process a restart started lands here first.
        pending = L.take_next()
        if pending is not None:
            _lvgl()
            la = L.Launcher(_app(), APPS)
            L.save_next(*pending)
            name = la.boot()
            return _finish(landed(la, name))
        if MICROPYTHON:
            print("heap:", gc.mem_free() + gc.mem_alloc())
        if _OPTS["plant"]:
            print("PLANTED", _OPTS["plant"])
        try:
            switch_run(_OPTS["switches"])
        except AssertionError as exc:
            print("FAIL switch_run -", exc)
            return _finish(1)
        print("PASS switch_run")
        return _finish(0)
    return _finish(1 if run(only) else 0)


if __name__ == "__main__":
    # Tear down however main() ends: an uncaught error with timers still
    # armed would leave multimer's exit hook keeping the process alive.
    try:
        code = main(sys.argv[1:])
    finally:
        _finish(0)
    sys.exit(code)
