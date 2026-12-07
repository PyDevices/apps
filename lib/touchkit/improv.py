# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""touchkit.improv -- Wi-Fi setup over Bluetooth while the board has no network.

While the board has no Wi-Fi it can join, it offers Improv Wi-Fi setup over
Bluetooth LE (``bledev.improv``), the standard ESPHome, WLED and Home
Assistant speak: a phone or a computer nearby sends a network name and
password, the board joins, and it remembers the network for the next boot
(``wifi_manager.remember``). Once the board is on a network it stops.
`touchkit.net.boot` starts and stops it; nothing else needs to.

A board with a screen and one without get the same: Improv needs no button,
so anyone nearby can set up a board that is offline. The network name and
password cross the air unencrypted, as Improv's standard says, which is why
it runs only while the board is offline.

It waits while the REPL and files are served over Bluetooth
(``bledev.repl``) or the board is a Bluetooth keyboard, mouse or gamepad
(``btdevice``): those hold the board's Bluetooth LE services. It's
MicroPython only.
"""

import asyncio
import sys

#: How often the setup's tasks run while it waits for a phone, in milliseconds.
STEP_MS = 50

_server = None
_task = None
_timer = None
_stepping = False
#: The address the board joined through Improv, once it has.
joined_ip = None


def possible():
    """True where the board can offer Improv: MicroPython, Bluetooth LE and ``bledev.improv``."""
    if sys.implementation.name != "micropython":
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
    btdevice = sys.modules.get("btdevice")
    in_use = getattr(btdevice, "ble_in_use", None)  # a btdevice without it is Classic only
    return in_use is not None and in_use()


def running():
    """True while the board offers Improv."""
    return _task is not None


def start():
    """Offer Improv now, unless it already is or something else holds Bluetooth LE.

    Returns:
        bool: whether it's offered.
    """
    global _server, _task, _timer
    if _task is not None:
        return True
    if not possible() or _radio_taken():
        return False
    import bledev.auto
    import bledev.improv
    import lvgl as lv

    _server = bledev.improv.Server(bledev.auto.adapter(), on_join=_remember)
    _task = asyncio.create_task(_serve(_server))
    _timer = lv.timer_create(_step, STEP_MS, None)
    print("touchkit: Wi-Fi setup over Bluetooth (Improv) as", _server.name)
    return True


async def _serve(server):
    try:
        await server.serve()
    except Exception as e:  # noqa: BLE001 - the next start tries again
        print("touchkit: improv:", e)


def _remember(ssid, password, ip):
    global joined_ip
    import wifi_manager

    wifi_manager.remember(ssid, password)
    joined_ip = ip
    print("touchkit: joined", ssid, "through Improv")


def _step(_timer=None):
    global _stepping
    if _stepping:
        return
    _stepping = True
    try:
        asyncio.run(_yield())
    except RuntimeError:
        pass  # inside a running loop: that loop runs the tasks
    finally:
        _stepping = False
    if _task is not None and _task.done():
        stop()


async def _yield():
    await (asyncio.sleep_ms(0) if hasattr(asyncio, "sleep_ms") else asyncio.sleep(0))


def stop():
    """Stop offering Improv, and give Bluetooth LE back."""
    global _server, _task, _timer
    task, _task = _task, None
    timer, _timer = _timer, None
    _server = None
    if timer is not None:
        timer.delete()
    if task is not None and not task.done():
        task.cancel()  # stops advertising
        if not _stepping:
            try:
                asyncio.run(_yield())  # lets the cancel run
            except RuntimeError:
                pass
