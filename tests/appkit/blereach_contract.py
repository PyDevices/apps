# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The REPL and files over Bluetooth (``appkit.blerepl``) and Wi-Fi setup over
Bluetooth while offline (``touchkit.improv``), on a pretend board.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/blereach_contract.py
    micropython tests/appkit/blereach_contract.py
    python tests/appkit/blereach_contract.py --plant=repl-beside-hid   # must FAIL

Stand-ins for ``bluetooth``, ``bledev``, ``btdevice``, ``wifi_manager`` and
LVGL's timers play the board; both features are MicroPython only, so on
CPython the checks pretend to be MicroPython where they ask. It prints one
PASS/FAIL line per check and exits non-zero on any failure. ``--plant=NAME``
breaks one feature in a known way first (see ``PLANTS``), and the check that
guards against it must fail.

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

from appkit import data, services

import asyncio as _aio

_REAL_RUN = _aio.run
TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/blereach-data"


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


# -- the pretend board -----------------------------------------------------------


class Module:
    pass


class Repl:
    """Stands in for ``bledev.repl`` and ``bledev.filetransfer`` at once."""

    def __init__(self):
        self.server = None
        self.password = "secret"
        self.log = []

    def start(self, password=None, name=None, **options):
        if self.password is None:
            raise ValueError("bledev.repl needs a password (or webrepl_cfg.PASS)")
        self.server = "server"
        self.log.append("start")
        return self.server

    def stop(self):
        self.server = None
        self.log.append("stop")

    def is_running(self):
        return self.server is not None


class Connection:
    def is_connected(self):
        return False


class ImprovServer:
    made = []

    def __init__(self, ble, name=None, on_join=None, **options):
        self.ble = ble
        self.name = name or "test-board"
        self.on_join = on_join
        self.served = 0
        self.provisioned = False
        ImprovServer.made.append(self)

    async def serve(self, timeout_ms=None):
        import asyncio

        self.served += 1
        while not self.provisioned:
            await asyncio.sleep_ms(1) if hasattr(asyncio, "sleep_ms") else await asyncio.sleep(0.001)
        self.on_join("Attic", "pw", "10.0.0.9")
        return "http://10.0.0.9/"


class Timer:
    def __init__(self, cb, ms):
        self.cb = cb
        self.ms = ms
        self.deleted = False

    def delete(self):
        self.deleted = True


class Radio:
    """``bluetooth.BLE()``. It notes each start made from inside a timer's
    callback, where on a Pico W it would never return."""

    def __init__(self):
        self.on = False
        self.in_timer = False
        self.started_in_timer = 0

    def irq(self, handler):
        pass

    def active(self, on=None):
        if on is not None and on and not self.on:
            self.started_in_timer += self.in_timer
            self.on = True
        elif on is not None and not on:
            self.on = False
        return self.on


class Lvgl:
    def __init__(self):
        self.timers = []

    def timer_create(self, cb, ms, user):
        t = Timer(cb, ms)
        self.timers.append(t)
        return t


class WifiManager:
    def __init__(self):
        self.remembered = []

    def remember(self, ssid, password, hidden=False):
        self.remembered.append((ssid, password))
        return True


class BtDevice:
    def __init__(self):
        self.busy = False

    def ble_in_use(self):
        return self.busy


class Timers:
    def __init__(self, cb):
        self.cb = cb
        self.running = True

    def deinit(self):
        self.running = False


class App:
    def every(self, ms, cb):
        return Timers(cb)

    def after(self, ms, cb):
        return Timers(cb)


BOARD = {}


def board():
    """A fresh pretend board, and the services' state with nothing saved."""
    services._reset()
    try:
        os.remove(ROOT + "/" + services.FILE)
    except OSError:
        pass
    repl = Repl()
    bledev = Module()
    bledev.steps = 0

    def step():
        # What bledev.step does on a board: one pass of the ready tasks, unless
        # a loop is running. On CPython the checks' own loop runs them.
        bledev.steps += 1
        import asyncio

        if not hasattr(asyncio, "sleep_ms"):
            return

        async def _pass():
            await asyncio.sleep_ms(0)

        try:
            asyncio.current_task()
        except RuntimeError:
            _REAL_RUN(_pass())

    bledev.step = step
    for name, mod in (("repl", repl), ("filetransfer", repl)):
        setattr(bledev, name, mod)
    improv = Module()
    improv.Server = ImprovServer
    bledev.improv = improv
    auto = Module()
    auto.adapter = lambda: "radio"
    bledev.auto = auto
    sys.modules["bledev"] = bledev
    sys.modules["bledev.repl"] = repl
    sys.modules["bledev.filetransfer"] = repl
    sys.modules["bledev.improv"] = improv
    sys.modules["bledev.auto"] = auto
    radio = Radio()
    bluetooth = Module()
    bluetooth.BLE = lambda: radio
    sys.modules["bluetooth"] = bluetooth
    lv = Lvgl()
    sys.modules["lvgl"] = lv
    wm = WifiManager()
    sys.modules["wifi_manager"] = wm
    hid = BtDevice()
    import endpointkit.providers

    sys.modules["endpointkit.providers.btdevice"] = endpointkit.providers.btdevice = hid
    ImprovServer.made[:] = []
    from touchkit import improv as tk_improv

    tk_improv.stop()
    services.boot(App())
    BOARD.update(repl=repl, lv=lv, wm=wm, hid=hid, improv=tk_improv, radio=radio)
    return BOARD


def _as_micropython():
    """Pretend to be MicroPython where the code asks; returns what to put back."""
    real = sys.implementation
    if real.name == "micropython":
        return None
    # CPython's imports read the rest of it (cache_tag), so keep that.
    fake = type(real)(**vars(real))
    fake.name = "micropython"
    sys.implementation = fake
    return real


def _restore(real):
    if real is not None:
        sys.implementation = real


def _step(b, times=5):
    b["radio"].in_timer = True
    try:
        for _ in range(times):
            for t in list(b["lv"].timers):
                if not t.deleted:
                    t.cb(t)
    finally:
        b["radio"].in_timer = False


def _asyncio_steps():
    # On CPython the module's steps can't run the loop's tasks themselves
    # (asyncio.sleep_ms is MicroPython's), so run them here.
    if sys.implementation.name == "micropython":
        return None
    import asyncio

    return asyncio


# -- the REPL and files over Bluetooth -------------------------------------------


@check
def it_is_on_the_bluetooth_page_and_off_until_turned_on():
    real = _as_micropython()
    try:
        b = board()
        from appkit.blerepl import BleRepl

        expect(BleRepl.page == "Bluetooth", "on the %r page" % BleRepl.page)
        expect(services.available("blerepl"), "a board with Bluetooth LE doesn't offer it")
        expect(services.get("blerepl") is None and not services.enabled("blerepl"), "on by default")
        expect(b["repl"].log == [], "boot served the REPL")
    finally:
        _restore(real)


@check
def on_serves_files_and_the_repl_and_off_stops():
    real = _as_micropython()
    try:
        b = board()
        svc = services.enable("blerepl", True)
        expect(svc is not None and svc.running, "it isn't running")
        expect(b["repl"].log == ["start"], "the file service didn't start: %r" % b["repl"].log)
        services.enable("blerepl", False)
        expect(b["repl"].log == ["start", "stop"], "off didn't stop it: %r" % b["repl"].log)
    finally:
        _restore(real)


@check
def not_beside_a_bluetooth_keyboard():
    real = _as_micropython()
    try:
        b = board()
        b["hid"].busy = True
        try:
            services.enable("blerepl", True)
            raised = None
        except OSError as exc:
            raised = str(exc)
        expect(raised is not None and "keyboard" in raised, "it started while the board is a keyboard: %r" % raised)
        expect(b["repl"].log == [] and not services.enabled("blerepl"), "it didn't stay off")
    finally:
        _restore(real)


@check
def no_password_says_so():
    real = _as_micropython()
    try:
        b = board()
        b["repl"].password = None
        try:
            services.enable("blerepl", True)
            raised = None
        except OSError as exc:
            raised = str(exc)
        expect(raised is not None and "password" in raised, "said %r" % raised)
        expect(not services.enabled("blerepl"), "it didn't stay off")
    finally:
        _restore(real)


@check
def a_desktop_has_neither():
    if sys.implementation.name == "micropython":
        return
    services._reset()
    from appkit.blerepl import BleRepl
    from touchkit import improv

    expect(not BleRepl.available(), "a computer offers the REPL over Bluetooth")
    expect(not improv.possible(), "a computer offers Improv")


# -- Wi-Fi setup over Bluetooth while offline ------------------------------------


@check
def offline_offers_improv_and_joining_remembers_and_stops():
    aio = _asyncio_steps()
    real = _as_micropython()
    try:
        b = board()
        tk = b["improv"]
        if aio is not None:

            async def go():
                expect(tk.start(), "an offline board didn't offer Improv")
                await aio.sleep(0)
                expect(tk.start() and len(ImprovServer.made) == 1, "offering it twice made two servers")
                ImprovServer.made[0].provisioned = True
                for _ in range(5):
                    await aio.sleep(0.002)

            aio.run(go())
            _step(b, 1)
        else:
            expect(tk.start(), "an offline board didn't offer Improv")
            expect(tk.start() and len(ImprovServer.made) == 1, "offering it twice made two servers")
            _step(b, 2)
            ImprovServer.made[0].provisioned = True
            import time

            for _ in range(20):
                _step(b, 1)
                time.sleep_ms(2)
        expect(ImprovServer.made[0].served == 1, "it didn't advertise")
        expect(b["wm"].remembered == [("Attic", "pw")], "the network isn't remembered: %r" % b["wm"].remembered)
        expect(not tk.running(), "it's still offered once joined")
        expect(all(t.deleted for t in b["lv"].timers), "its timer runs on")
    finally:
        _restore(real)


@check
def improv_steps_through_bledev_and_never_starts_a_loop_of_its_own():
    import asyncio

    aio = _asyncio_steps()
    real = _as_micropython()
    real_run = asyncio.run
    try:
        b = board()
        tk = b["improv"]

        def timer_ticks():
            before = sys.modules["bledev"].steps
            asyncio.run = no_run
            try:
                _step(b, 3)
            finally:
                asyncio.run = real_run
            expect(sys.modules["bledev"].steps - before == 3, "the timer didn't step through bledev.step")

        def no_run(*args, **kw):
            raise AssertionError("improv ran a second asyncio loop from its timer")

        if aio is not None:

            async def go():
                expect(tk.start(), "an offline board didn't offer Improv")
                timer_ticks()
                tk.stop()
                await aio.sleep(0)

            aio.run(go())
        else:
            expect(tk.start(), "an offline board didn't offer Improv")
            timer_ticks()
            tk.stop()
    finally:
        asyncio.run = real_run
        _restore(real)


@check
def improv_turns_the_radio_on_before_its_timer_runs():
    aio = _asyncio_steps()
    real = _as_micropython()
    try:
        b = board()
        tk = b["improv"]

        def go_sync():
            expect(tk.start(), "an offline board didn't offer Improv")
            expect(b["radio"].on, "Improv started with the radio off")
            _step(b, 3)
            expect(b["radio"].started_in_timer == 0, "the radio was turned on from a timer's callback")
            tk.stop()

        if aio is not None:

            async def go():
                go_sync()
                await aio.sleep(0)

            aio.run(go())
        else:
            go_sync()
    finally:
        _restore(real)


@check
def improv_waits_while_the_repl_or_a_keyboard_holds_bluetooth():
    real = _as_micropython()
    try:
        b = board()
        tk = b["improv"]
        b["repl"].server = "running"
        expect(not tk.start(), "offered beside the REPL over Bluetooth")
        b["repl"].server = None
        b["hid"].busy = True
        expect(not tk.start(), "offered while the board is a keyboard")
        expect(ImprovServer.made == [], "a server was made")
    finally:
        _restore(real)


@check
def turning_the_repl_on_stops_improv():
    aio = _asyncio_steps()
    real = _as_micropython()
    try:
        b = board()
        tk = b["improv"]
        if aio is not None:

            async def go():
                tk.start()
                services.enable("blerepl", True)
                await aio.sleep(0)

            aio.run(go())
        else:
            tk.start()
            services.enable("blerepl", True)
        expect(not tk.running(), "Improv still holds Bluetooth beside the REPL")
        expect(b["repl"].log == ["start"], "the REPL didn't start")
        services.enable("blerepl", False)
    finally:
        _restore(real)


# -- plants ----------------------------------------------------------------------


def _plant_repl_beside_hid():
    import appkit.blerepl as m

    m._hid_in_use = lambda: False


def _plant_improv_lingers():
    from touchkit import improv

    improv.stop = lambda: None


def _plant_improv_nests_a_loop():
    import asyncio
    from touchkit import improv

    async def _yield():
        await asyncio.sleep(0)

    def _step(_timer=None):
        asyncio.run(_yield())

    improv._step = _step


def _plant_radio_on_in_the_timer():
    # Improv as it was: the radio is left off at the start, and its first
    # step turns it on, from inside the timer.
    from touchkit import improv

    start, step = improv.start, improv._step

    def _start():
        bluetooth = sys.modules["bluetooth"]
        radio = bluetooth.BLE
        bluetooth.BLE = lambda: Radio()
        try:
            return start()
        finally:
            bluetooth.BLE = radio

    def _step(_timer=None):
        sys.modules["bluetooth"].BLE().active(True)
        step(_timer)

    improv.start, improv._step = _start, _step


PLANTS = {
    "radio-on-in-the-timer": (_plant_radio_on_in_the_timer, "improv_turns_the_radio_on_before_its_timer_runs"),
    "improv-nests-a-loop": (_plant_improv_nests_a_loop, "improv_steps_through_bledev_and_never_starts_a_loop_of_its_own"),
    "repl-beside-hid": (_plant_repl_beside_hid, "not_beside_a_bluetooth_keyboard"),
    "improv-lingers": (_plant_improv_lingers, "turning_the_repl_on_stops_improv"),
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
            name = arg.split("=", 1)[1]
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
