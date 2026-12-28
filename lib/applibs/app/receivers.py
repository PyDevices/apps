# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find the screens on the network that take a cast, for the second screen.

On an ESP32-P4 the second screen (`applibs.app.secondscreen`) sends to what's
chosen under Cast to, and this is how the board finds what to list there.
Settings runs a `Search` while its Second screen page is open, and the
second screen runs a short one when it starts, so the receiver chosen
before is listed again after a restart. Nothing is typed in: each receiver
is one that answered.

There are three ways in, quickest first, and each receiver is listed as it
comes:

* **Announced.** A receiver that announces itself on mDNS as
  ``_display._tcp`` (Rokus do, and most smart TVs); about two seconds.
* **Asked again.** The receivers already chosen under Cast to, asked at
  their address.
* **Listening.** A Windows PC with its Wireless Display app open announces
  itself only over Wi-Fi Direct, which a board can't hear, but it listens
  on Miracast's port, 7250. `Knock` knocks on that port at every address on
  the subnet that `ask` allows, a few at a time (the firmware has ten
  sockets), and `name` asks each one that answers for its name.

A Roku is listed by the name its owner gave it in its settings ("Bedroom
TV"), read from its control port (ECP's ``user-device-name``), not by the
model name it announces. A Windows PC is listed by its NetBIOS name.

A receiver is a dict: ``name``, ``host`` (its IPv4 address) and ``kind``,
``"roku"`` for a Roku (it answers Roku's control port, 8060, and wants
MICE's session request) and ``"windows"`` for anything else.
"""

import errno
import select
import socket
import struct

from multimer import ticks_diff, ticks_ms

from ._board import _has_role

MICE = 7250
BATCH = 8  # sockets at once: ten in the firmware, one or two held by WebREPL and the rest
WAIT_MS = 800  # an absent address costs this; a PC on Wi-Fi answers in 20 to 300 ms
#: How often a `Search` steps its knock, in milliseconds.
STEP_MS = 50

#: A function that says whether to look further at the receiver at a host:
#: ``ask(host)`` returns False to leave it out without asking it anything.
#: Every receiver is asked when None.
ask = None


def _asked(host):
    return ask is None or ask(host)


def roku_name(host):
    """The name the Roku at *host* was given in its settings, or None when
    *host* isn't a Roku. It waits on the network: call it from a worker."""
    from castdisplay import endpoints

    try:
        info = endpoints.device_info(host)
    except (OSError, ValueError):
        return None
    if not info.get("model"):
        return None  # something answered on 8060, but not with a Roku's device info
    return info.get("name") or host


def announced():
    """The receivers that answer an mDNS browse for ``_display._tcp``, named.
    It waits on the network for a few seconds: call it from a worker."""
    if not _has_role("wlan"):
        return []
    import mdns
    import network

    # One mdns.Server may be live at a time (CircuitPython's rule), so give
    # it back before the next browse.
    server = mdns.Server(network.WLAN(network.STA_IF))
    try:
        found = server.find(service_type="_display", protocol="_tcp", timeout=2)
    finally:
        server.deinit()
    out = []
    for s in found:
        if not s.ipv4_address:
            continue
        host = str(s.ipv4_address)
        if not _asked(host) or any(r["host"] == host for r in out):
            continue
        roku = roku_name(host)
        if roku is not None:
            out.append({"name": roku, "host": host, "kind": "roku"})
        else:
            out.append({"name": s.instance_name, "host": host, "kind": "windows"})
    return out


def netbios_name(host, ms=1200, tries=2):
    """A Windows PC's own name, from a NetBIOS node-status query sent to it
    (Windows answers one sent directly, not a broadcast), or None."""
    q = struct.pack(">HHHHHH", 0x4242, 0, 1, 0, 0, 0) + b"\x20CK" + b"A" * 30 + b"\x00" + struct.pack(">HH", 0x21, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(ms / 1000)
        d = None
        for _ in range(tries):  # UDP on Wi-Fi: one may go missing
            s.sendto(q, socket.getaddrinfo(host, 137)[0][-1])
            try:
                d = s.recv(1024)
                break
            except OSError:
                pass
        if d is None:
            return None
        at = 12 + 34 + 10  # header, the name asked about, its type, class, TTL and length
        for i in range(d[at]):
            e = d[at + 1 + i * 18 : at + 19 + i * 18]
            if e[15] == 0 and not e[16] & 0x80:  # the workstation name, not a group
                return bytes(e[:15]).decode().strip()
    except (OSError, IndexError, ValueError):
        pass
    finally:
        s.close()
    return None


def name(host):
    """The receiver at *host*, named, or None when it's one not to ask
    (`ask`). It waits on the network for up to a few seconds: call it from
    a worker."""
    if not _asked(host):
        return None
    roku = roku_name(host)
    if roku is not None:
        return {"name": roku, "host": host, "kind": "roku"}
    return {"name": netbios_name(host) or "Computer at " + host, "host": host, "kind": "windows"}


class Knock:
    """Knock on Miracast's port at each of *hosts*, a few at a time, without
    waiting: call `step` from a timer on the main thread until `done`. A host
    that `ask` leaves out is never knocked on.

    It never sleeps or blocks, so it belongs on the main thread. On an ESP32
    a background thread that waits (a sleep, or ``poll`` with a timeout) also
    runs WebREPL's socket callback, and two threads reading the WebREPL
    stream at once garble it: a long paste ends the session, and the board
    can crash.
    """

    def __init__(self, hosts):
        self.hosts = [h for h in hosts if _asked(h)]
        self.next = 0
        self.open = {}  # id(socket): (socket, host, when it was opened)
        self.poll = select.poll()

    @property
    def done(self):
        return self.next >= len(self.hosts) and not self.open

    def step(self):
        """Open sockets up to BATCH, and return the hosts that answered since."""
        now = ticks_ms()
        while len(self.open) < BATCH and self.next < len(self.hosts):
            h = self.hosts[self.next]
            try:
                s = socket.socket()
            except OSError:
                if not self.open:
                    self.next += 1  # every socket busy elsewhere: go on regardless
                break  # out of sockets: the rest wait for the next step
            self.next += 1
            s.setblocking(False)
            try:
                s.connect(socket.getaddrinfo(h, MICE)[0][-1])
            except OSError:
                pass  # EINPROGRESS: the answer comes through poll
            self.poll.register(s, select.POLLOUT)
            self.open[id(s)] = (s, h, now)
        found = []
        for obj, _ in self.poll.poll(0):
            s, h, _ = self.open.pop(id(obj), (None, None, None))
            if s is None:
                continue
            self.poll.unregister(s)
            # Refused shows as writable too; a live connection has
            # nothing to read yet, a refused one is reset.
            try:
                s.recv(1)
                found.append(h)
            except OSError as e:
                if e.args and e.args[0] == errno.EAGAIN:
                    found.append(h)
            s.close()
        for k, (s, h, t) in list(self.open.items()):
            if ticks_diff(now, t) >= WAIT_MS:
                del self.open[k]
                self.poll.unregister(s)
                s.close()
        return found

    def close(self):
        for s, _, _ in self.open.values():
            try:
                self.poll.unregister(s)
            except (KeyError, ValueError, OSError):
                pass
            s.close()
        self.open = {}
        self.next = len(self.hosts)


def subnet_hosts(skip=()):
    """Every other address on this board's /24, in order."""
    if not _has_role("wlan"):
        return []
    import network

    me = network.WLAN(network.STA_IF).ifconfig()[0]
    base = me.rsplit(".", 1)[0]
    return [h for h in ("%s.%d" % (base, i) for i in range(1, 255)) if h != me and h not in skip]


def chosen_hosts(registry=None, kind="cast.target"):
    """The addresses of the receivers chosen under Cast to, found or not."""
    import endpointkit

    registry = registry if registry is not None else endpointkit.registry
    out = []
    for endpoint_id in registry.selection(kind):
        provider, _, local = endpoint_id.partition(":")
        if provider == "castio" and local.count(".") == 3:
            out.append(local)
    return out


class Search:
    """Look for receivers, and hand each one found to *found*.

    The mDNS browse and the naming wait on the network, so they run on the
    shared worker (`applibs.app.worker`); the subnet knock runs a step at a time
    on a timer from *every*, on the main thread. `close` stops it, and a
    search that has finished calls *done*.

    Args:
        found (callable): ``found(receivers)``, a list of receiver dicts,
            on the main thread, each time one or more is found.
        every (callable): ``every(ms, callback)``, a timer on the App: an
            app's ``scope.every`` or a service's ``every``.
        hosts (list): addresses to ask at once, before the browse: the
            receivers chosen before.
        sweep (bool): knock on every address on the subnet too, for a
            Windows PC; slower, so only while someone is choosing.
        done (callable): ``done()`` when it has finished.
    """

    def __init__(self, found, every, hosts=(), sweep=True, done=None):
        from . import worker

        self._found = found
        self._every = every
        self._done = done
        self._sweep = sweep
        self._worker = worker.shared()
        self._knock = None
        self._timer = None
        self._naming = []  # hosts that answered the knock, waiting for a name
        self._busy = False
        self._browsing = True
        self.seen = []  # every host found or asked, so none is asked twice
        self._handed = []  # every host handed to *found*
        self.closed = False
        self.looking = True
        for host in hosts:
            self._ask(host)
        self._worker.submit(announced, self._heard, owner=self)

    def _deliver(self, receivers):
        # Each receiver once: the browse can hear one already asked.
        out = []
        for r in receivers:
            if r and r["host"] not in self._handed:
                self._handed.append(r["host"])
                out.append(r)
                if r["host"] not in self.seen:
                    self.seen.append(r["host"])
        if out and not self.closed:
            self._found(out)

    def _ask(self, host):
        if host in self.seen:
            return
        self.seen.append(host)
        self._naming.append(host)
        self._name_next()

    def _heard(self, value, error):
        self._browsing = False
        if error is not None:
            print("applibs.app.receivers: mDNS:", error)
        else:
            self._deliver(value)
        if self._sweep and not self.closed:
            self._knock = Knock(subnet_hosts(skip=self.seen))
            self._timer = self._every(STEP_MS, self._step)
        self._finish()

    def _step(self, t=None):
        k = self._knock
        if k is None:
            if t is not None:
                t.deinit()
            return
        for h in k.step():
            self._ask(h)
        if k.done:
            self._knock = None
            if self._timer is not None:
                self._timer.deinit()
                self._timer = None
            self._finish()

    def _name_next(self):
        # One name at a time on the worker.
        if self._busy or not self._naming or self.closed:
            return
        self._busy = True
        host = self._naming.pop(0)
        self._worker.submit(lambda: name(host), self._named, owner=self)

    def _named(self, value, error):
        self._busy = False
        if error is not None:
            print("applibs.app.receivers: naming:", error)
        elif value is not None:
            self._deliver([value])
        self._name_next()
        self._finish()

    def _finish(self):
        if self.looking and not self._browsing and not self._busy and not self._naming and self._knock is None:
            self.looking = False
            if self._done is not None and not self.closed:
                self._done()

    def close(self):
        """Stop looking; nothing more is handed on."""
        self.closed = True
        self.looking = False
        if self._knock is not None:
            self._knock.close()
            self._knock = None
        if self._timer is not None:
            self._timer.deinit()
            self._timer = None
        self._worker.cancel(self)


def add(found):
    """List the receivers *found* under Cast to, in castdisplay's list of
    what this board's encoder sends to (``castdisplay.endpoints.Receivers``).

    Raises:
        ImportError: there's no castio here (only an ESP32-P4 has it).
    """
    from castdisplay import endpoints

    endpoints.register_receivers().add(found)
