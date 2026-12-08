# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Two players on one network: finding each other, and the moves between them.

Each Chess app on the network advertises itself as ``chess-<name>`` through
medialink's `Network` finder (SSDP, and mDNS where the device has it), on
a UDP port of its own (`PORT` on a board). `Match.find` lists the others; `Match.invite` says
hello to one and asks for a game. From then on the two talk over a
medialink `Link`, peer to peer: each message is acknowledged, and sent again
until it is.

The messages are short lines of text, the same over any link:

``chess1 invite NAME``
    NAME asks for a game. The one who asks plays White.
``chess1 accept NAME`` / ``chess1 decline NAME``
    The answer.
``chess1 move PLY UCI``
    A move, such as ``chess1 move 0 e2e4``. PLY counts from 0, so a move
    sent twice is played once.
``chess1 resign``, ``chess1 new``, ``chess1 bye``
    Resign, start again with the same colours, or leave.

`parse` and `line` read and write them, so another transport can carry the
same game.
"""

from .engine import ticks_diff, ticks_ms

PROTOCOL = "chess1"
PREFIX = "chess-"

#: How often an unacknowledged message is sent again, in ms.
RETRY_MS = 1000

#: The UDP port a board listens on. A computer takes any free port, so two
#: games can run on one machine; a board's sockets can't say which port they
#: were given, so a board takes this one.
PORT = 47811


def line(kind, *args):
    """The text of a message: ``line("move", 3, "e7e5")``."""
    return " ".join([PROTOCOL, kind] + [str(a) for a in args])


def parse(data):
    """``(kind, [args])`` from a message's bytes or text; None for anything
    that isn't this protocol's."""
    if isinstance(data, (bytes, bytearray, memoryview)):
        try:
            data = bytes(data).decode()
        except UnicodeError:
            return None
    words = data.split()
    if len(words) < 2 or words[0] != PROTOCOL:
        return None
    return words[1], words[2:]


class Match:
    """This device's side of two-player games on the local network.

    *name* is how it shows on the others' lists. *finder* is what finds
    them: medialink's `Network` unless another is given (its `MDNS` on a
    medialink too old to have `Network`). Raises OSError (or
    ImportError) when the device has no network or no way to find peers.
    """

    def __init__(self, name, finder=None):
        import medialink

        self._medialink = medialink
        self.name = name
        transport = medialink.UDPTransport(0).open()
        if not transport.port:
            transport.close()
            transport = medialink.UDPTransport(PORT)
        self.link = medialink.Link(transport, retries=1, dead_ms=8000)
        try:
            if finder is None:
                # medialink before 0.8.2 has mDNS alone.
                finder = medialink.Network() if hasattr(medialink, "Network") else medialink.MDNS()
            self.finder = finder
            self.finder.advertise(PREFIX + name, self.link.transport.port)
        except Exception:
            self.link.close()
            raise
        self._out = []
        self._tried = None
        # A send waits for its answer, and the screen's timers can run
        # meanwhile; one of them polling must not send the same line again.
        self._sending = False

    @property
    def alive(self):
        """True while the other player has been heard from lately."""
        return self.link.alive

    def find(self, timeout=2):
        """``[(name, address), ...]``: the other Chess apps on the network.
        Blocks for *timeout* seconds: call it off the screen's thread."""
        found = {}
        for peer, address in self.finder.find(None, timeout=timeout):
            if not peer.startswith(PREFIX) or peer == PREFIX + self.name:
                continue
            name = peer[len(PREFIX):]
            # A computer may answer with its loopback address as well, which
            # only reaches it from itself: keep the one the others can reach.
            if name not in found or found[name][0].startswith("127."):
                found[name] = address
        return sorted(found.items())

    def invite(self, address):
        """Say hello to the app at *address* and ask it for a game.
        Raises `medialink.PeerUnreachable` when it doesn't answer."""
        self._out = []
        self._sending = True
        try:
            self.link.connect(address, retries=2)
        finally:
            self._sending = False
        self.send("invite", self.name)

    def send(self, kind, *args):
        """Queue a message for the other player and send what's waiting."""
        self._out.append(line(kind, *args))
        self.flush()

    def flush(self):
        """Send the waiting messages, oldest first, until one isn't answered."""
        if self._sending:
            return False
        unreachable = self._medialink.PeerUnreachable
        self._sending = True
        try:
            while self._out and self.link.peer is not None:
                try:
                    self.link.send_event(self._out[0], retries=0)
                except unreachable:
                    self._tried = ticks_ms()
                    return False
                self._out.pop(0)
        finally:
            self._sending = False
        return True

    @property
    def waiting(self):
        """How many messages the other player hasn't acknowledged yet."""
        return len(self._out)

    def poll(self):
        """The messages that arrived, as ``(kind, args)``; retries what is
        waiting every `RETRY_MS`."""
        got = []
        if self._sending:
            return got
        for data in self.link.events():
            msg = parse(data)
            if msg is not None:
                got.append(msg)
        if self._out and (self._tried is None or ticks_diff(ticks_ms(), self._tried) >= RETRY_MS):
            self.flush()
        return got

    def forget_peer(self):
        """Stop talking to the current opponent, so another may say hello."""
        self._out = []
        self.link.peer = None
        self.link.peer_token = None

    def close(self):
        """Say goodbye, stop advertising and let the port go."""
        if self.link.peer is not None and self.link.alive:
            try:
                self.link.send_event(line("bye"), retries=0)
            except Exception:
                pass
        try:
            self.finder.deinit()
        finally:
            self.link.close()


class Matches:
    """Several ways to reach a friend at once, such as the network and
    Bluetooth, behind `Match`'s calls. The game is with whichever one an
    answer or a hello last came through; the others wait meanwhile."""

    def __init__(self, name, matches):
        self.name = name
        self.matches = list(matches)
        self.current = None

    def add(self, match):
        """Listen on *match* as well, such as Bluetooth once Friend is tapped."""
        self.matches.append(match)

    def _of(self, kind):
        for m in self.matches:
            if getattr(m, kind, None) is not None:
                return m
        return None

    @property
    def can_find(self):
        """True when one of them can list the others nearby."""
        return self._of("find") is not None

    @property
    def can_pick(self):
        """True when one of them asks the browser to pick a device."""
        return self._of("pick") is not None

    @property
    def alive(self):
        return self.current is not None and self.current.alive

    @property
    def waiting(self):
        return 0 if self.current is None else self.current.waiting

    def find(self, timeout=2):
        found = []
        for i, m in enumerate(self.matches):
            if getattr(m, "find", None) is not None:
                found += [(name, (i, address)) for name, address in m.find(timeout=timeout)]
        return found

    def invite(self, address):
        i, address = address
        self.current = self.matches[i]
        self.current.invite(address)

    def pick(self):
        self.current = self._of("pick")
        self.current.pick()

    def send(self, kind, *args):
        if self.current is not None:
            self.current.send(kind, *args)

    def poll(self):
        got = []
        for m in self.matches:
            for msg in m.poll():
                if self.current is None or (m is not self.current and not self.current.alive):
                    self.current = m
                if m is self.current:
                    got.append(msg)
        return got

    def forget_peer(self):
        if self.current is not None:
            self.current.forget_peer()
            self.current = None

    def close(self):
        for m in self.matches:
            try:
                m.close()
            except Exception as e:
                print("chess: closing: %r" % (e,))
