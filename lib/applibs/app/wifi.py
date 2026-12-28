# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.app.wifi -- Wi-Fi for the board's apps: when it's on is the set's call.

A desktop has no ``wifi`` or ``network`` module and is on its network
already: `up` is then True once the computer has an address, and
`ip` and `hostname` are the computer's own. CircuitPython has no
``network`` module either: there `ip`, `rssi` and `hostname` read
``wifi.radio``.

The board joins a known network at boot (`boot`) and stays joined
while apps come and go, like the display. An app that needs the network
calls `up` from a timer until it says True. The hostname comes from
``settings.json`` (see ``applibs.app.settings``).

Once the board is on a network its clock gets set (`keep_time`), and
again each day, so no app has to ask for it. That works on CircuitPython
too, through ``applibs.app.clock``.

While the board has no network it can join, it offers Wi-Fi setup over
Bluetooth (Improv, `applibs.bt.improv`), and stops once it's on a network.

The board also shows in computers' Network folder (Windows' File Explorer)
under its name, with OmniPython's ``ssdp`` module, where a double click
opens its WebREPL page (`network_folder`). Settings has the switch, saved
as ``"network_folder"`` in ``settings.json``. CircuitPython can't do that:
its sockets can't join the multicast group SSDP listens on.
"""

import struct
import sys
import time

import multimer

from applibs.bt import improv
from . import settings
from ._board import _has_role
from .launcher import Launcher, host

_CP = sys.implementation.name == "circuitpython"
_started = False
_webrepl_on = False
_folder_entry = None
_clock_timer = None
_clock_asked = False
_CLOCK_CHECK_MS = 60_000
_CLOCK_JOB = "applibs.app.clock"
_CP_JOIN_S = 5
_ETH_IP = "OMNIPYTHON_ETH_IP"
_ETH_NETMASK = "OMNIPYTHON_ETH_NETMASK"
_ETH_GATEWAY = "OMNIPYTHON_ETH_GATEWAY"
_ETH_DNS = "OMNIPYTHON_ETH_DNS"
# How long boot() may hold the launcher joining a known network.  A network
# that keeps refusing the board would otherwise hold it for minutes with
# nothing on screen; past this the join carries on in the background.
_BOOT_JOIN_S = 30
# A join on CircuitPython holds the screen for 5 to 10 s whether it finds the
# network or not, and whatever its timeout. After one fails, `up` waits this
# long before the next, doubling up to _CP_RETRY_MAX_MS, so an offline board
# stays usable while apps poll.
_CP_RETRY_MS = 30_000
_CP_RETRY_MAX_MS = 300_000
_retry_ms = 0
_retry_at = None  # the `_now_ms` before which `up` doesn't try to join again
# The wifi and network modules, once looked for: the module, or None where
# this interpreter has none. Apps poll `up`, `ip` and `rssi`, and on
# MicroPython and CircuitPython a failed import is tried afresh each time,
# searching the filesystem again.
_modules = {}
_wlan_failed = False


def _module(name, radio=True):
    # radio=False: the module for something other than Wi-Fi (Ethernet's
    # network.LAN), wanted on a board without a radio too.
    if radio and (_wlan_failed or not _has_role("wlan")):
        return None
    if name not in _modules:
        try:
            _modules[name] = __import__(name)
        except ImportError:
            _modules[name] = None
    return _modules[name]


def _host_ip():
    """This machine's IPv4 address on the route to the network, or None.
    For a host with no ``network`` module (a desktop), which is on its LAN
    already: a UDP socket "connected" to a documentation address (TEST-NET-1,
    RFC 5737) sends nothing and names the interface the OS would use. A
    browser page has no address of its own: Pyodide's ``socket`` would open
    a WebSocket to that address instead."""
    if sys.platform in ("webassembly", "emscripten"):
        return None
    try:
        import socket
    except ImportError:  # CircuitPython names it socketpool
        return None

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(socket.getaddrinfo("192.0.2.1", 9)[0][-1])
        name = getattr(s, "getsockname", None)
        # CPython answers a tuple, MicroPython the packed sockaddr (the IPv4 address is bytes 4 to 8).
        sa = name() if name is not None else _getsockname(s)
        ip = sa[0] if isinstance(sa, tuple) else ".".join(str(b) for b in sa[4:8])
        return None if ip.startswith("0.") else ip
    except OSError:  # no route to a network
        return None
    finally:
        s.close()


_libc_getsockname = None


def _getsockname(s):
    """The packed sockaddr of socket *s*, from the C library's getsockname().
    The unix port's sockets have no ``getsockname`` method, but the port has
    ``ffi``, and the socket's file descriptor. Raises NotImplementedError
    where neither can say, rather than leave the computer offline unsaid."""
    global _libc_getsockname
    if _libc_getsockname is None:
        try:
            import ffi
        except ImportError:
            raise NotImplementedError("this MicroPython's sockets have no getsockname, and it has no ffi to ask the C library") from None
        libc = None
        for lib in ("libc.so.6", "libc.so", "libc.dylib"):
            try:
                libc = ffi.open(lib)
                break
            except OSError:
                pass
        if libc is None:
            raise NotImplementedError("ffi found no C library to ask for getsockname")
        _libc_getsockname = libc.func("i", "getsockname", "ipp")
    addr = bytearray(16)  # a sockaddr_in
    size = bytearray(struct.pack("I", len(addr)))  # its length, a socklen_t
    if _libc_getsockname(s.fileno(), addr, size) != 0:
        raise OSError("getsockname() failed")
    return addr


def _radio():
    """CircuitPython's ``wifi.radio``, where there is no ``network`` module; else None."""
    return getattr(_module("wifi"), "radio", None)


def hostname():
    """The board's name on the network, without ``.local``: ``boarddev.name()``."""
    import boarddev

    return boarddev.name()


def _station(network):
    global _wlan_failed
    try:
        return network.WLAN(network.STA_IF)
    except RuntimeError:
        # Some firmware waits for a missing radio before raising.
        _wlan_failed = True
        raise


def _station_state():
    """``"connected"`` when ``boot.py`` already joined the station, else None.
    A board set up with ``mcuctl wifi enable`` joins in ``boot.py``, before
    any app starts, and stays reachable through it. CircuitPython has no
    ``network`` module, so it is always None there: its radio and web
    workflow are the runtime's."""
    if _CP:
        return None
    try:
        network = _module("network")
        if network is not None and _station(network).isconnected():
            return "connected"
    except Exception:
        pass  # no network module (a desktop), or a port that can't say
    return None


def up():
    """True when the station is connected. When it isn't, starts a join: in
    the background on MicroPython. On CircuitPython a join holds the screen
    for seconds, so one is tried now and the next only after a wait that
    grows from 30 s to 5 minutes; an app can still poll this often."""
    global _started
    wifi = _module("wifi")
    if wifi is None:
        # No wifi module: a desktop, which has joined its network already
        # (wifi.py is MicroPython's, and CPython can't import it), or a
        # board without Wi-Fi, which answers through Ethernet.
        return _wired_ip() is not None

    try:
        joined = wifi.radio.connected
    except Exception:
        joined = False
    if joined:
        _joined()
        start_webrepl()
        network_folder()
        keep_time()  # outside the try: a missing applibs.time.desk must be seen
        return True
    if _CP:
        # CircuitPython's join blocks while it tries; wifi_manager joins what
        # settings.toml holds.  A join scans every channel, which drags a
        # running hotspot off its channel: a phone can't finish joining it.
        # Wait until the hotspot ends.
        if wifi.radio.ap_active:
            return False
        if _join_due():
            try:
                import wifi_manager

                ip = wifi_manager.connect(setup=False, timeout=_CP_JOIN_S)
            except Exception as e:
                print("applibs: wifi:", e)
                ip = None
            if ip:
                _joined()
            else:
                _join_failed()
        return False
    if not _started:
        _started = True
        try:
            import wifi_manager

            wifi_manager.connect(setup=False, wait=False)
        except Exception as e:
            print("applibs: wifi:", e)
            _started = False
    return False


def _needs_polling():
    """True on CircuitPython, where a network that drops is rejoined only by a
    call to `up`: the radio gives up retrying a few seconds after the access
    point goes, and stays off when it comes back."""
    return _CP and hasattr(_module("wifi"), "radio")


def _joined():
    global _retry_ms, _retry_at
    _retry_ms = 0
    _retry_at = None


def _join_failed():
    global _retry_ms, _retry_at
    _retry_ms = min(max(2 * _retry_ms, _CP_RETRY_MS), _CP_RETRY_MAX_MS)
    _retry_at = _now_ms() + _retry_ms


def _join_due():
    return _retry_at is None or _now_ms() >= _retry_at


def _now_ms():
    # Only CircuitPython waits between joins, and it has time.monotonic.
    return int(time.monotonic() * 1000)


def start_webrepl():
    """WebREPL, once, when ``settings.json`` doesn't turn it off.

    Does nothing without a webrepl module (a desktop), when something already
    started it (``boot.py`` may have: starting it again would drop the listener
    it opened), and on CircuitPython, which has no WebREPL: its remote access is
    the web workflow that ``settings.toml`` turns on. A board without
    ``webrepl_cfg.py`` has no WebREPL password: it says so in one line and
    leaves WebREPL off, where ``webrepl.start`` would fail on the missing one."""
    global _webrepl_on
    if _webrepl_on or not settings.get("webrepl", True):
        return
    if sys.implementation.name == "circuitpython" or webrepl_on():
        return
    try:
        import webrepl

        try:
            import webrepl_cfg  # holds PASS, which ``webrepl_setup`` writes
        except ImportError:
            print("applibs: webrepl: off until a password is set; run 'import webrepl_setup'")
            return
        webrepl.start()
        _webrepl_on = True
    except ImportError:
        pass  # a desktop, or firmware without WebREPL: nothing to start
    except Exception as e:
        print("applibs: webrepl:", e)


def webrepl_on():
    """True when WebREPL is listening, whoever started it."""
    if _webrepl_on:
        return True
    w = sys.modules.get("webrepl")  # main.py may have started it before the apps
    return w is not None and getattr(w, "listen_s", None) is not None


def network_folder(on=None):
    """List the board in computers' Network folder, once, while ``settings.json`` allows it.

    With *on*, save that choice first and start or stop the entry to match.
    Returns True while the board is listed. Without ``ssdp`` (firmware older
    than the module) or on CircuitPython it stays off, with the reason
    printed once.
    """
    global _folder_entry
    if on is not None:
        settings.put("network_folder", bool(on))
    if not settings.get("network_folder", True):
        if _folder_entry:
            _folder_entry.withdraw()
            _folder_entry = None
        return False
    if _folder_entry is False:
        return False  # it couldn't start; said why already
    if _folder_entry is not None:
        return True
    try:
        import boardssdp

        model = getattr(sys.implementation, "_machine", None) or sys.platform
        # WebREPL's own page, on whatever address the board has then.
        url = ":8266/" if webrepl_on() else None
        _folder_entry = boardssdp.advertise(hostname(), url=url, kind="board", model=model)
    except (ImportError, OSError) as e:
        print("applibs: network folder:", e)
        _folder_entry = False
        return False
    return True


def _start_setup_portal():
    # The hotspot isn't offered on CircuitPython: its phone never gets an address.
    if host() != "board":
        return
    from appdev import App

    app = App.current()
    if app is not None and app.primary is not None:
        return
    catalog = Launcher(app)
    try:
        catalog.scan()
    except OSError:
        return  # no app catalog to offer Setup from
    if "setup" in catalog.names:
        setup = __import__("applibs.setup", None, None, ("discover",))
        portal = __import__("applibs.setup.portal", None, None, ("start",))
        setup.discover(catalog)
        try:
            portal.start()
        except OSError as e:
            print("applibs: setup portal:", e)
        except RuntimeError as e:
            if str(e) != "an access point is already active":
                raise
            print("applibs: setup portal:", e)
        else:
            return portal


def _wired_ip():
    """Ethernet's address on a board, or the route's address on a computer;
    None without one. A board's sockets can't name their own address, so
    there `network.LAN` answers."""
    try:
        ip = _module("network", radio=False).LAN().ifconfig()[0]
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        # AttributeError: no network module, or one without LAN.
        # TypeError: an ESP32's network.LAN() needs its PHY settings when
        # the board hasn't made one.
        ip = None
    if ip is not None and not ip.startswith("0."):
        return ip
    return None if host() == "board" else _host_ip()


def _eth_ipv4(key, value):
    parts = value.split(".")
    try:
        if len(parts) == 4 and all(0 < len(part) <= 3 for part in parts):
            octets = [int(part) for part in parts]
            if all(0 <= n <= 255 and str(n) == part for n, part in zip(octets, parts)):
                return octets
    except ValueError:
        pass
    raise ValueError(key + " must be a dotted IPv4 address")


def _eth_static_config():
    from boarddev import env_get

    ip = str(env_get(_ETH_IP, "")).strip()
    if not ip or ip.lower() == "dhcp":
        return None
    if _eth_ipv4(_ETH_IP, ip)[0] == 0:
        raise ValueError(_ETH_IP + " must name a usable IPv4 address")
    mask = str(env_get(_ETH_NETMASK, "255.255.255.0")).strip()
    host_bits = 0
    for octet in _eth_ipv4(_ETH_NETMASK, mask):
        host_bits = (host_bits << 8) | (255 - octet)
    if host_bits & (host_bits + 1):
        raise ValueError(_ETH_NETMASK + " must be a contiguous IPv4 netmask")
    gateway = str(env_get(_ETH_GATEWAY, "")).strip()
    if not gateway:
        raise ValueError(_ETH_GATEWAY + " is required for a static address")
    _eth_ipv4(_ETH_GATEWAY, gateway)
    dns = str(env_get(_ETH_DNS, gateway)).strip()
    _eth_ipv4(_ETH_DNS, dns)
    return ip, mask, gateway, dns


def _start_ethernet():
    try:
        from board_peripherals import ethernet

        lan = ethernet()
        lan.active(True)
        try:
            config = _eth_static_config()
        except ValueError as e:
            print("applibs: ethernet: using DHCP:", e)
            return
        if config is not None:
            try:
                lan.ifconfig(config)
            except Exception as e:
                print("applibs: ethernet: static address failed:", e)
                # The driver can stop DHCP before rejecting the static tuple.
                lan.ifconfig("dhcp")
    except Exception as e:
        print("applibs: ethernet:", e)


def _wired_boot():
    """`boot` on a board without Wi-Fi: WebREPL and the network folder once
    Ethernet has an address, which DHCP may give only after Home starts."""
    def poll(t=None):
        if _wired_ip() is None:
            return False
        if t is not None:
            t.deinit()
        start_webrepl()
        network_folder()
        return True

    if host() == "board" and not _has_role("wlan") and _has_role("ethernet"):
        if _wired_ip() is None:
            _start_ethernet()

    # Without Ethernet in the board config no address can come, so no timer.
    if not poll() and _has_role("ethernet"):
        multimer.every(5000, poll, name="applibs.app.wifi.poll")


def boot():
    """Join a known network quietly (``settings.toml``'s or one wifi_manager
    remembered), then start WebREPL. With none in range, carry on offline
    and keep trying in the background; System's Wi-Fi button joins one
    from the picker.
    Call it on the main thread. A headless MicroPython board with Setup
    installed starts its own password-protected network while offline.

    A station that ``boot.py`` already joined is left alone: no rejoin, no
    second WebREPL, so a board set up with
    ``mcuctl wifi enable`` keeps its connection."""
    # Setup is optional for app sets that do not install Home or Setup.
    if host() in ("board", "circuitpython"):
        try:
            web = __import__("applibs.setup.web", None, None, ("arm_open_window",))
        except ImportError as exc:
            if (getattr(exc, "name", None) or str(exc)) not in (
                "applibs.setup", "applibs.setup.web",
                "no module named 'applibs.setup'", "no module named 'applibs.setup.web'",
            ):
                raise
        else:
            web.arm_open_window()
    settings.move_hostname()
    portal = None
    state = _station_state()
    if _wlan_failed or not _has_role("wlan"):
        _wired_boot()
        return
    if state == "connected":
        joined = True
    else:
        try:
            import wifi_manager

            try:
                joined = wifi_manager.connect(setup=False, deadline_s=_BOOT_JOIN_S)
            except TypeError:  # a wifi_manager from before deadline_s
                joined = wifi_manager.connect(setup=False)
        except Exception as e:
            print("applibs: wifi:", e)
            joined = False
    if joined:
        start_webrepl()
        network_folder()
        keep_time()  # outside the try: a missing applibs.time.desk must be seen
        if not _needs_polling():
            return
    else:
        if _CP:
            _join_failed()  # where a join blocks, the next waits a while
        keep_time()
        if not up() and not ip():
            portal = _start_setup_portal()
            improv.start()

    def poll(t):
        nonlocal portal
        # On CircuitPython the timer outlives the first join: it is what
        # notices a dropped access point and tries again.
        if up():
            improv.stop()
            if portal is not None:
                portal.stop()
                portal = None
            if not _needs_polling():
                t.deinit()
        else:
            # Offered again once whatever held Bluetooth LE lets it go,
            # from the loop: this is a timer's callback.
            improv.start_soon()

    multimer.every(5000, poll, name="applibs.app.wifi.poll")


def _set_clock_if_due(_timer=None):
    global _clock_asked
    wifi = _module("wifi")
    if wifi is None:
        return  # a desktop keeps its own time
    from .worker import shared
    from applibs.time import localtime  # ImportError when applibs.time isn't installed

    try:
        joined = wifi.radio.connected
    except Exception:
        return
    worker = shared()
    if joined and localtime.due() and not worker.pending(_CLOCK_JOB):
        # NTP, or a web server's Date header where NTP is blocked: it blocks.
        _clock_asked = True
        worker.submit(localtime.resync_if_due, key=_CLOCK_JOB)


def keep_time():
    """Set the board's clock as soon as the station has joined, then check
    once a minute: a failed try is tried again, and the clock is set again
    each day. The setting runs on the shared worker (`applibs.app.worker`), so the
    screen keeps going. Call it on the main thread, as `boot` and `up` do;
    once it has asked, calling it again leaves the rest to the timer."""
    global _clock_timer
    if _clock_timer is None:
        _clock_timer = multimer.every(_CLOCK_CHECK_MS, _set_clock_if_due, name=_CLOCK_JOB)
    if not _clock_asked:
        _set_clock_if_due()


def setup_job():
    """The phone setup page until a network is joined: a job for the
    foreground loop (``scope.foreground(..., steps=False)``): it blocks."""
    try:
        import wifi_manager

        joined = wifi_manager.run()
    except Exception as e:
        print("applibs: wifi setup:", e)
        joined = False
    if joined:
        start_webrepl()
        network_folder()
        keep_time()  # outside the try: a missing applibs.time.desk must be seen


def rssi():
    """The signal from the access point in dBm, or None off the network."""
    network = _module("network")
    try:
        if network is None:
            r = _radio()
            info = r.ap_info if r is not None else None
            return info.rssi if info is not None else None
        return _station(network).status("rssi")
    except Exception:
        return None


def ip():
    """This board's IPv4 address, or None off the network."""
    network = _module("network")
    if network is None:
        r = _radio()
        if r is None:
            return _wired_ip()
        addr = r.ipv4_address
        return str(addr) if addr else None
    try:
        wl = _station(network)
        if wl.isconnected():
            return wl.ifconfig()[0]
    except Exception:
        pass
    return None

