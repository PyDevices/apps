# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Two players over Bluetooth LE: a browser page and a board or computer.

A board, or a computer with Bluetooth, serves the Chess service while the
app runs (`Host`). A browser page can't find anything on the network, but
Chrome and Edge can open a Bluetooth chooser filtered on that service
(`Guest`): the person picks the board or computer, the page connects, and
asks for a game, so the page plays White.

The game's messages are `net`'s lines, each ended with a newline and cut
into pieces the link can carry. The central writes ``RX``; the peripheral
notifies ``TX``. GATT delivers in order and the link says when it drops, so
nothing here acknowledges or sends again.

bledev runs on asyncio and the app's screen runs no event loop. A browser
page runs asyncio's tasks on its own, on MicroPython or Pyodide; a board runs
them a step at a time from `poll`; a computer runs them on a thread of their
own.
"""

import asyncio
import sys

from .net import line, parse

try:
    import bledev
except ImportError:  # no Bluetooth here: the app plays over the network alone
    bledev = None

SERVICE = "8f1d0001-6c2e-4b8a-9a63-c4e55e1f3a70"
RX = "8f1d0002-6c2e-4b8a-9a63-c4e55e1f3a70"
TX = "8f1d0003-6c2e-4b8a-9a63-c4e55e1f3a70"

#: The ATT MTU asked for. A browser never says what it got, so the page
#: writes 20-byte pieces, which every link carries.
MTU = 185

#: How long a link may take to come up and subscribe, in ms.
CONNECT_MS = 15000

BROWSER = sys.platform in ("webassembly", "emscripten")

#: The radio and its user, as appkit's services count who has it on, so
#: closing Chess leaves on a radio a service still uses.
RADIO = "bluetooth"
USER = "chess"


def _services():
    try:
        from appkit import services
    except ImportError:
        return None
    return services


async def _yield():
    await asyncio.sleep_ms(0)


class _Steps:
    """asyncio on MicroPython, or in a browser page: on a board each `step`
    runs the ready tasks once; in a page the page's event loop runs them."""

    def __init__(self):
        self.asyncio = asyncio

    def start(self, coro):
        if sys.implementation.name != "micropython":
            # Pyodide's loop is the page's; it runs whether or not Python is.
            return self.asyncio.ensure_future(coro)
        return self.asyncio.create_task(coro)

    def cancel(self, task):
        task.cancel()

    def step(self):
        if not BROWSER:
            self.asyncio.run(_yield())

    def finish(self, coro):
        # Nothing steps a board's tasks once the app has gone, so its last
        # one runs to the end here.
        if BROWSER:
            self.start(coro)
        else:
            self.asyncio.run(coro)

    def stop(self):
        pass


class _Thread:
    """asyncio on CPython: an event loop on a thread of its own."""

    def __init__(self):
        import threading

        self.asyncio = asyncio
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="chess-ble", daemon=True)
        self.thread.start()

    def start(self, coro):
        return self.asyncio.run_coroutine_threadsafe(coro, self.loop)

    def cancel(self, task):
        task.cancel()

    def step(self):
        pass

    def finish(self, coro):
        try:
            self.start(coro).result(5)
        except Exception as e:
            print("chess: closing Bluetooth: %r" % (e,))

    def stop(self):
        self.loop.call_soon_threadsafe(self.loop.stop)


def _runner():
    # Pyodide is CPython, but a page can't start a thread.
    if sys.implementation.name == "micropython" or BROWSER:
        return _Steps()
    return _Thread()


async def _sleep(ms):
    await bledev.sleep_ms(ms)


class _Side:
    """What `Host` and `Guest` share: the messages in and out, and the
    same calls as `net.Match`, so the app plays a game over either."""

    #: Leaves room for a ``(kind, args)`` from the link itself.
    find = None

    def __init__(self, name, runner=None):
        self.name = name
        self.runner = runner or _runner()
        self.connection = None
        self.peer = None  # the other device's Bluetooth name, while connected
        self.error = None
        self._in = []  # whole lines, and ("unreachable", [why]) notes
        self._out = []
        self._drop = False
        self._closed = False
        self._task = None

    @property
    def alive(self):
        c = self.connection
        return c is not None and c.is_connected()

    @property
    def waiting(self):
        return len(self._out)

    def send(self, kind, *args):
        self._out.append(line(kind, *args))

    def poll(self):
        """The messages that arrived, as ``(kind, args)``."""
        self.runner.step()
        got = []
        while self._in:
            item = self._in.pop(0)
            msg = item if isinstance(item, tuple) else parse(item)
            if msg is not None:
                got.append(msg)
        return got

    def forget_peer(self):
        """Hang up once what's waiting (a ``bye``, say) has gone."""
        if self.connection is not None:
            self._drop = True
        else:
            self._out = []

    def close(self):
        self._closed = True
        self._drop = True
        task, self._task = self._task, None
        if task is not None:
            self.runner.finish(self._shut(task))
        self.runner.stop()

    async def _shut(self, task):
        # Let a last "bye" go, then hang up and let the radio go.
        if self.alive and self._out:
            try:
                await self._send_out(self.connection, 600)
            except Exception:
                pass
        self.runner.cancel(task)
        try:
            c = self.connection
            if c is not None and c.is_connected():
                await c.disconnect()
        except Exception:
            pass
        self._release()

    def _release(self):
        pass

    # --- the link, on the runner

    def _feed(self, buf, data):
        # The lines in buf + data go to the inbox; returns what's left.
        buf = buf + data
        while True:
            i = buf.find(b"\n")
            if i < 0:
                return buf
            text = buf[:i]
            buf = buf[i + 1 :]
            try:
                self._in.append(text.decode())
            except UnicodeError:
                pass

    async def _send_out(self, connection, budget_ms=None):
        while self._out and connection.is_connected():
            data = (self._out[0] + "\n").encode()
            size = self._piece(connection)
            for i in range(0, len(data), size):
                await self._chunk(connection, data[i : i + size])
            self._out.pop(0)

    def _piece(self, connection):
        return max(20, min(connection.mtu, MTU) - 3)

    async def _talk(self, connection, receive):
        """Carry messages both ways until the link drops or is let go."""
        self.connection = connection
        self._drop = False
        buf = b""
        ours = False
        try:
            while connection.is_connected() and not self._closed:
                try:
                    data = await receive(40)
                    if data:
                        buf = self._feed(buf, bytes(data))
                except bledev.BLETimeoutError:
                    pass
                await self._send_out(connection)
                if self._drop and not self._out:
                    ours = True
                    await connection.disconnect()
                    break
        except bledev.DisconnectedError:
            pass
        finally:
            self.connection = None
            self.peer = None
            self._drop = False
            self._out = []
            if not ours and not self._closed:
                # Gone from the other end: the game can't go on.
                self._in.append(("bye", []))


class Host(_Side):
    """A board or computer, serving the Chess service to one browser page at
    a time while the app runs. *ble* is a bledev adapter, made on the runner
    when not given (Windows wants its own thread's)."""

    def __init__(self, name, ble=None, runner=None):
        _Side.__init__(self, name, runner)
        self.ble = ble
        self._was_on = True
        self._task = self.runner.start(self._serve())

    def _adapter(self):
        if self.ble is not None:
            return self.ble
        from bledev import auto

        if sys.implementation.name == "micropython":
            import bluetooth

            self._was_on = bluetooth.BLE().active()
        self.ble = auto.adapter()
        services = _services()
        if services is not None:
            services.take_radio(RADIO, USER, self._was_on)
        return self.ble

    async def _serve(self):
        try:
            ble = self._adapter()
            try:
                ble.config(mtu=MTU)
            except bledev.UnsupportedError:
                pass
            service = bledev.Service(SERVICE)
            rx = bledev.Characteristic(service, RX, write=True, write_no_response=True, capture=True, max_len=bledev.MAX_MTU - 3)
            self._tx = bledev.Characteristic(service, TX, notify=True)
            ble.register_services(service)
            # The board's own name; Windows advertises the PC's.
            name = bledev.advertised_name(ble, None, lambda: self.name)
        except Exception as e:
            self.error = e
            print("chess: no Bluetooth game here: %r" % (e,))
            return
        while not self._closed:
            try:
                connection = await ble.advertise(100000, name=name, services=[SERVICE])
            except Exception as e:
                if self._closed:
                    return
                self.error = e
                print("chess: advertising: %r" % (e,))
                await _sleep(2000)
                continue
            self.peer = getattr(connection.device, "name", None)
            self._out = []

            async def receive(ms, rx=rx, connection=connection):
                got, data = await rx.written(timeout_ms=ms)
                return data if got == connection or got is connection else None

            try:
                await self._talk(connection, receive)
            except Exception as e:
                self.error = e
                print("chess: Bluetooth link: %r" % (e,))
                try:
                    await connection.disconnect()
                except Exception:
                    pass

    async def _chunk(self, connection, piece):
        while True:
            try:
                self._tx.notify(connection, piece)
                return
            except bledev.BusyError:
                if not connection.is_connected():
                    raise bledev.DisconnectedError("link closed while sending")
                await _sleep(2)

    def _release(self):
        if self.ble is None:
            return
        services = _services()
        off = services.give_radio(RADIO, USER, self._was_on) if services is not None else not self._was_on
        if off:
            try:
                self.ble.close()
            except Exception:
                pass


class Guest(_Side):
    """A browser page's side: `pick` opens the browser's Bluetooth chooser
    and asks whoever is picked for a game."""

    def __init__(self, name, ble=None, runner=None):
        _Side.__init__(self, name, runner)
        self.ble = ble
        self._picking = False

    def pick(self):
        """Open the chooser. Call it from a tap: the browser asks for one.
        The game's answer comes through `poll`, or ``("unreachable",
        [why])`` when nothing was picked or the link didn't come up."""
        if self._picking:
            return
        self._picking = True
        self._drop = False
        self._task = self.runner.start(self._visit())

    async def _visit(self):
        try:
            if self.ble is None:
                from bledev import webble

                self.ble = webble.WebBLE(services=[bledev.UUID(SERVICE)])
            try:
                device = await self.ble.find(service=SERVICE)
            except bledev.BLETimeoutError:
                self._in.append(("unreachable", ["nothing picked"]))
                return

            async def setup(connection):
                service = await connection.service(bledev.UUID(SERVICE))
                if service is None:
                    raise OSError("%s isn't playing Chess" % (device.name,))
                rx = await service.characteristic(bledev.UUID(RX))
                tx = await service.characteristic(bledev.UUID(TX))
                await tx.subscribe(notify=True)
                return rx, tx

            connection, (rx, tx) = await bledev.connect_and_set_up(
                self.ble, setup, device=device, timeout_ms=CONNECT_MS, setup_timeout_ms=CONNECT_MS
            )
        except Exception as e:
            self.error = e
            print("chess: Bluetooth: %r" % (e,))
            self._in.append(("unreachable", [str(e)]))
            return
        finally:
            self._picking = False
        self._rx = rx
        self.peer = device.name
        self._out = [line("invite", self.name)]

        async def receive(ms):
            return await tx.notified(timeout_ms=ms)

        try:
            await self._talk(connection, receive)
        except Exception as e:
            self.error = e
            print("chess: Bluetooth link: %r" % (e,))
            try:
                await connection.disconnect()
            except Exception:
                pass

    async def _chunk(self, connection, piece):
        await self._rx.write(piece)
