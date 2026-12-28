# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.bt.improv -- Wi-Fi setup over Bluetooth while the board has no network.

While the board has no Wi-Fi it can join, it offers Improv Wi-Fi setup over
Bluetooth LE (``bledev.improv``), the standard ESPHome, WLED and Home
Assistant speak: a phone or a computer nearby sends a network name and
password, the board joins, and it remembers the network for the next boot
(``wifi_manager.remember``). Once the board is on a network it stops.
`applibs.app.wifi.boot` starts and stops it; nothing else needs to.

It turns Bluetooth LE on as it starts, on the main thread: on boards whose
Bluetooth runs from MicroPython's scheduler (a Pico W), turning it on from
inside a timer's callback can't finish. A start asked for from a timer waits
for applibs.app's loop (`start_soon`). If Bluetooth won't start, the board carries
on without Improv until it restarts.

A board with a screen and one without get the same: Improv needs no button,
so anyone nearby can set up a board that is offline. The network name and
password cross the air unencrypted, as Improv's standard says, which is why
it runs only while the board is offline.

It waits while the REPL and files are served over Bluetooth
(``bledev.repl``) or the board is a Bluetooth keyboard, mouse or gamepad
(``endpointkit.providers.btdevice``): those hold the board's Bluetooth LE services. It's
MicroPython only.
"""

import asyncio
import sys

from multimer import every

#: How often the setup's tasks run while it waits for a phone, in milliseconds.
STEP_MS = 50

_server = None
_task = None
_timer = None
_stepping = False
_queued = False  # a start waits for the loop's next turn
_failed = False  # Bluetooth LE wouldn't start: no more tries until a restart
#: The address the board joined through Improv, once it has.
joined_ip = None
_EBUSY = 16  # BLE().active(True) from inside a scheduled callback, where it can't finish


def possible():
    """True where the board can offer Improv: MicroPython, Bluetooth LE and ``bledev.improv``."""
    if sys.implementation.name != "micropython":
        return False
    from applibs.app._board import _has_role

    if not _has_role("ble"):
        return False
    try:
        import bluetooth  # noqa: F401
        import bledev.improv  # noqa: F401
    except ImportError:
        return False
    return True


def _radio_taken():
    repl = sys.modules.get("bledev.repl")
    if repl is not None and repl.is_running():
        return True
    btdevice = sys.modules.get("endpointkit.providers.btdevice")
    in_use = getattr(btdevice, "ble_in_use", None)  # a btdevice without it is Classic only
    return in_use is not None and in_use()


def running():
    """True while the board offers Improv."""
    return _task is not None


def start():
    """Offer Improv now, unless it already is or something else holds Bluetooth LE.

    Call it on the main thread, outside every timer callback: it turns
    Bluetooth LE on. From a timer, call `start_soon`.

    Returns:
        bool: whether it's offered.
    """
    global _server, _task, _timer, _failed
    if _task is not None:
        return True
    if _failed or not possible() or _radio_taken():
        return False
    import bledev.auto
    import bledev.improv
    import bluetooth

    try:
        radio = bluetooth.BLE()
        if not radio.active():
            _load_bonds()
            radio.active(True)
    except OSError as e:
        if e.args and e.args[0] == _EBUSY:
            # Called from a callback after all: try again from the loop.
            return start_soon()
        _failed = True
        print("applibs: improv: Bluetooth didn't start, so no Wi-Fi setup over it:", e)
        return False
    _server = bledev.improv.Server(bledev.auto.adapter(), on_join=_remember, redirect=_redirect())
    _task = asyncio.create_task(_serve(_server))
    _timer = every(STEP_MS, _step, name="applibs.bt.improv")
    print("applibs: Wi-Fi setup over Bluetooth (Improv) as", _server.name)
    return True


def _redirect():
    shell = sys.modules.get("applibs.app.boardshell")
    launcher = shell.launcher if shell is not None else None
    if launcher is None:
        from os import stat

        try:
            stat("/apps/setup/app.json")
        except OSError:
            return "http://{ip}/"
    elif "setup" not in launcher.names:
        return "http://{ip}/"
    try:
        from applibs import setup
        from applibs.setup import web

        if launcher is not None:
            setup.discover(launcher)
        web.serve()
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        print("applibs: could not start Setup for Improv:", exc)
        return "http://{ip}/"
    return "http://{ip}/setup/"


def _load_bonds():
    # What aioble does before it turns the radio on, so saved pairings
    # still count once it's on.
    try:
        from aioble.security import load_secrets
    except ImportError:
        return
    load_secrets()


def start_soon():
    """Offer Improv from applibs.app's loop at its next turn, for a caller in a timer.

    Returns:
        bool: whether it's offered or waiting for the loop; False when
        nothing runs the loop, when Bluetooth LE is held, or when it
        wouldn't start before.
    """
    global _queued
    if _task is not None or _queued:
        return True
    if _failed or not possible() or _radio_taken():
        return False
    from applibs.app import foreground

    if not foreground.next_turn(_start_turn, None):
        return False
    _queued = True
    return True


def _start_turn(_arg):
    global _queued
    if _queued:  # else stopped since
        _queued = False
        start()


async def _serve(server):
    try:
        await server.serve()
    except Exception as e:  # noqa: BLE001 - the next start tries again
        print("applibs: improv:", e)


def _remember(ssid, password, ip):
    global joined_ip
    import wifi_manager

    wifi_manager.remember(ssid, password)
    joined_ip = ip
    print("applibs: joined", ssid, "through Improv")


def _step(_timer=None):
    global _stepping
    if _stepping:
        return
    _stepping = True
    try:
        # Does nothing while a program's loop runs, which runs the tasks itself.
        import bledev

        bledev.step()
    finally:
        _stepping = False
    if _task is not None and _task.done():
        stop()


def stop():
    """Stop offering Improv, and give Bluetooth LE back."""
    global _server, _task, _timer, _queued
    _queued = False
    task, _task = _task, None
    timer, _timer = _timer, None
    _server = None
    if timer is not None:
        timer.deinit()
    if task is not None and not task.done():
        task.cancel()  # stops advertising
        if not _stepping:
            import bledev

            bledev.step()  # lets the cancel run
