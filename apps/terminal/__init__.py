# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Terminal: the board's own Python prompt on its screen, typed on a keyboard,
or whatever is on a serial port chosen in Connections.

A USB keyboard on the board's host port and a BLE keyboard both work; the
app finds each on its own, and finds it again after it's unplugged. The
terminal is vtterm, drawn straight into the panel's framebuffer under the
app's area, so colors, line editing and Ctrl-C into a running program all
work as they do over USB.

The REPL is MicroPython's, through ``os.dupterm``. Opening the app ends the
program's main loop, as Ctrl-C would, so the REPL can run; timers and the
other apps keep going. A board's one dupterm slot is shared with WebREPL:
while a WebREPL client is connected, the app waits for it to leave.

It needs vtterm (``mip.install("github:PyDevices/omnipython/packages/vtterm")``)
and firmware whose palettes has its ANSI palette. Shift+Page Up and Page Down
page back through what scrolled off the screen.

For file commands at the prompt, install micropython-lib's upysh once with
``mip.install("upysh")``. Then ``from upysh import *`` gives ``ls``, ``cd``,
``pwd``, ``cat``, ``mkdir``, ``rm`` and the rest.

On CPython, which has no ``os.dupterm``, the app runs a Python prompt of
its own (``prompt.py``) in the program's ``__main__``: what's entered runs on
a thread of its own, so the screen keeps drawing and Ctrl-C stops it. Pyodide's
page has the same prompt, without the thread.

When a serial port is chosen under Serial ports in Connections, the app is
a terminal to whatever is on that port instead, typed on the same keyboards.
Choosing one in Connections opens the app on it. On a board that's a USB
serial adapter or another board on its USB host port (at 115200 baud), one
of the UARTs its board config names (at the speed the config gives it), or
the Bluetooth or Bluetooth LE serial port it serves, which a phone or a
computer connects to. In a browser page it's a port the page was allowed
(Chrome or Edge), at 115200 baud. Choosing another port moves the terminal
there, and letting it go brings this Python's own REPL back.
"""

import os
import sys

import lvgl as lv
from board_config import display_drv
from palettes.ansi import AnsiPalette
from vtterm import Terminal
from vtterm.console import Console
from vtterm.keyboards import DisplayKeyboard, start_all
from vtterm.keys import key_bytes, scroll_key

if sys.implementation.name == "cpython":
    from . import prompt  # CPython has no os.dupterm: a prompt of the app's own, Pyodide's too
else:
    prompt = None  # never imported here: CircuitPython's "code" is the board's code.py

#: How often keys are read and output drawn, in ms.
TICK_MS = 20
#: Height of the keyboard status line under the terminal, in pixels.
STATUS_H = 20
#: events.KEYDOWN
KEYDOWN = 0x300
#: How long after the REPL takes over the USB and BLE keyboards are started, in ms.
KEYBOARDS_MS = 100
#: How often the app asks for the dupterm slot while WebREPL holds it, in ms.
WAIT_MS = 1000
#: The speed a board's serial REPL runs at: a browser page's port and a USB
#: serial adapter are opened at it.
BAUDRATE = 115200
#: What the status line says when there's no REPL of its own to show and no
#: port is chosen.
CHOOSE_TEXT = "Choose a board under Serial ports in Connections"
#: The most a terminal reads from a port in one go, in bytes.
READ_BYTES = 256


class _Area:
    """The part of the panel under the app's root, as a display vtterm draws on.

    Rows go straight into the framebuffer, and only the rows drawn are made
    visible: LVGL owns the rest of the panel and its buffer swaps.
    """

    color_depth = 16

    def __init__(self, display, x, y, w, h):
        self.display = display
        self.x = x
        self.y = y
        self.width = w
        self.height = h
        self._box = None

    def blit_rect(self, buf, x, y, w, h):
        self.display.blit_rect(buf, self.x + x, self.y + y, w, h)
        b = self._box
        self._box = (y, y + h) if b is None else (min(b[0], y), max(b[1], y + h))

    def fill(self, color):
        self.display.fill_rect(self.x, self.y, self.width, self.height, color)
        self._box = (0, self.height)

    def show(self):
        b, self._box = self._box, None
        if b is None:
            return
        flush = getattr(self.display, "flush_rect", None)
        if flush is None or not flush(self.x, self.y + b[0], self.width, b[1] - b[0]):
            self.display.show()


def main(scope):
    status, x, y, w, rows_h = _root(scope)
    status.set_text("Starting")
    shown = [None]

    def say(text):
        if text != shown[0]:
            shown[0] = text
            status.set_text(text)

    def area():
        return _Area(display_drv, x, y, w, rows_h)

    # The rows go straight into the framebuffer in the panel's own
    # orientation; a board whose panel LVGL turns lays the app out turned, so
    # its area isn't the panel's.
    turned = int(getattr(display_drv, "lvgl_rotation", 0) or 0) % 360
    if turned:
        say("Terminal can't draw on this panel: LVGL turns it %d degrees" % turned)
        return

    mode = [None]
    own = _own()
    if own is None and not _has_serial():
        say("This Python has no REPL to show")
        return

    def switch(endpoints):
        want = _Serial if endpoints or own is None else own
        now = mode[0]
        if now is not None and type(now) is want:
            now.use(endpoints)
            return
        if now is not None:
            now.stop()
            scope.stop_timers()
        mode[0] = want(scope, area, say)
        mode[0].start(endpoints)

    chosen = scope.follow("serial", switch)

    def close():
        if mode[0] is not None:
            mode[0].stop()

    scope.on_close(close)
    # After LVGL has painted the root, or it would paint over the terminal.
    scope.after(150, lambda _t=None: switch(chosen))


def _own():
    """What shows this Python's own REPL: `_Own` through ``os.dupterm``,
    `_Prompt` on CPython, or None."""
    if hasattr(os, "dupterm"):
        return _Own
    if prompt is not None:
        return _Prompt
    return None


def _has_serial():
    """Whether a serial port can be chosen here: a browser page with
    webserial, or a device that lists serial ports in Connections."""
    if _webserial() is not None:
        return True
    try:
        import endpointkit
    except ImportError:
        return False
    return "serial" in endpointkit.kinds()


def _open_port(endpoint):
    """Open the chosen serial *endpoint* as the terminal reads it: webserial's
    port in a browser page, else a `_Port` around a USB serial adapter or one
    of the board's own ports.

    Raises:
        OSError: it's gone, or won't open.
    """
    web = _webserial()
    if web is not None:
        return web.open(endpoint, BAUDRATE)
    if endpoint.id.startswith("usb-serial:"):
        from usbdev.host import cdc, endpoints

        dev = endpoints.device(endpoint)
        if dev is None:
            raise OSError("%s was unplugged" % endpoint.label)
        try:
            return _Port(cdc.Serial(dev, baudrate=BAUDRATE), endpoint.label)
        except ValueError as e:
            raise OSError("%s: %s" % (endpoint.label, e))
    from endpointkit.providers import boardserial

    return _Port(boardserial.open(endpoint), endpoint.label)


class _Port:
    """A board's serial port as `_Serial` reads a browser's: what goes wrong
    is kept in `error` for the status line, rather than raised."""

    def __init__(self, port, name):
        self.port = port
        self.name = name
        self.error = None

    def is_open(self):
        is_open = getattr(self.port, "is_open", None)
        return is_open() if is_open is not None else True

    def read(self):
        try:
            return self.port.read(READ_BYTES)
        except OSError as e:  # unplugged, or the link dropped
            self.error = e
            return None

    def write(self, data):
        try:
            return self.port.write(data)
        except OSError as e:
            self.error = e
            return None

    def close(self):
        try:
            self.port.close()
        except OSError as e:
            print("Terminal: closing", self.name, e)


def _webserial():
    """The `webserial` module in a browser page, or None elsewhere."""
    if sys.platform not in ("webassembly", "emscripten"):
        return None
    try:
        from endpointkit.providers import webserial
    except ImportError:
        return None
    return webserial


def _keys(sources, terminal):
    """The bytes the keys pressed since the last call type, or None."""
    out = None
    for src in sources:
        try:
            evs = src.poll()
        except Exception as e:  # noqa: BLE001 - shown; the source keeps trying
            evs = ()
            src.status = str(e)
        for e in evs:
            if e.type == KEYDOWN:
                if scroll_key(terminal.screen, e.key, e.mod):
                    continue
                b = key_bytes(e.key, e.mod, terminal.screen.app_cursor)
                if b:
                    out = b if out is None else out + b
    return out


def _display_keys():
    """The display's own keyboard as a list of sources: empty when it has none."""
    try:
        return [DisplayKeyboard()]
    except (ImportError, AttributeError):
        return []


def _close_all(sources):
    for src in sources:
        try:
            src.close()
        except Exception as e:  # noqa: BLE001 - closing the rest matters more
            print("Terminal: closing", src, e)


class _Own:
    """This Python's own REPL, through ``os.dupterm``."""

    def __init__(self, scope, area, say):
        self.scope = scope
        self.area = area
        self.say = say
        self.console = None
        self.sources = []
        self.missing = []

    def status(self, waiting=False):
        parts = [src.status for src in self.sources] + self.missing
        if waiting:
            parts.insert(0, "WebREPL is connected: the REPL comes here when it leaves")
        self.say("   ".join(parts))

    def start(self, endpoints):
        terminal = Terminal(self.area(), palette=AnsiPalette(length=256, color_depth=16))
        # The first open after a boot takes a few seconds before the REPL
        # prints its prompt: say so, and keep the keys typed meanwhile (the
        # display's first, which is quick; the USB and BLE keyboards
        # take longer to start, so they come after the REPL has begun).
        terminal.feed(b"Starting the REPL...\r\n")
        self.console = Console(terminal)
        self.sources = _display_keys()
        self.take()
        self.scope.after(KEYBOARDS_MS, self.more_keys)

    def more_keys(self, _t=None):
        """Start every keyboard source, the display's among them."""
        _close_all(self.sources)
        self.sources, self.missing = start_all()
        self.status()

    def use(self, endpoints):
        pass

    def take(self, _t=None):
        try:
            self.console.attach(0)
        except OSError:
            self.status(waiting=True)
            self.scope.after(WAIT_MS, self.take)
            return
        self.status()
        fg = sys.modules.get("applibs.app.foreground")
        if fg is not None and fg._serving:
            # The REPL runs once the main loop returns; timers keep going.
            fg.stop()
        else:
            self.console.push(b"\r")  # a fresh prompt drawn here
        self.scope.every(TICK_MS, self.tick)

    def tick(self, _t=None):
        console = self.console
        out = _keys(self.sources, console.terminal)
        if out:
            console.push(out)
        console.refresh()
        self.status()

    def stop(self):
        if self.console is not None:
            self.console.detach()
        _close_all(self.sources)
        self.sources = []


class _Prompt:
    """A Python prompt of the app's own, for CPython (`prompt.Prompt`)."""

    def __init__(self, scope, area, say):
        self.scope = scope
        self.area = area
        self.say = say
        self.prompt = None
        self.sources = []
        self.missing = []

    def status(self):
        self.say("   ".join([src.status for src in self.sources] + self.missing))

    def start(self, endpoints):
        terminal = Terminal(self.area(), palette=AnsiPalette(length=256, color_depth=16))
        self.prompt = prompt.Prompt(terminal)
        self.prompt.start()
        # A computer's USB and Bluetooth keyboards are its own keyboard.
        self.sources = _display_keys()
        self.missing = [] if self.sources else ["This display has no keyboard of its own"]
        self.status()
        self.scope.every(TICK_MS, self.tick)

    def use(self, endpoints):
        pass

    def tick(self, _t=None):
        p = self.prompt
        out = _keys(self.sources, p.terminal)
        if out:
            p.push(out)
        p.refresh()
        self.status()

    def stop(self):
        if self.prompt is not None:
            self.prompt.stop()
        _close_all(self.sources)
        self.sources = []


class _Serial:
    """A terminal to what's on the serial port chosen in Connections."""

    def __init__(self, scope, area, say):
        self.scope = scope
        self.say = say
        self.term = Terminal(area(), palette=AnsiPalette(length=256, color_depth=16))
        self.sources = start_all()[0]  # a page's own keyboard; a board's display, USB and BLE keyboards
        self.port = None
        self.ready = False

    def start(self, endpoints):
        self.use(endpoints)
        self.scope.every(TICK_MS, self.tick)

    def use(self, endpoints):
        self._let_go()
        if not endpoints:
            self.say(CHOOSE_TEXT)
            return
        try:
            self.port = _open_port(endpoints[0])
        except (OSError, ImportError) as e:
            self.say(str(e))
            return
        self.say("Opening %s" % self.port.name)

    def tick(self, _t=None):
        term = self.term
        out = _keys(self.sources, term)
        port = self.port
        if port is None:
            return
        if port.error:
            self.say("%s: %s" % (port.name, port.error))
            return
        if not port.is_open():
            return
        if not self.ready:
            self.ready = True
            self.say(port.name)
            port.write(b"\r")  # a fresh prompt from the board
        answers = term.answers()
        if answers:
            out = answers if out is None else out + answers
        if out:
            port.write(out)
        data = port.read()
        if data:
            term.write(data)

    def _let_go(self):
        port, self.port = self.port, None
        self.ready = False
        if port is not None:
            port.close()

    def stop(self):
        self._let_go()
        _close_all(self.sources)
        self.sources = []


def _root(scope):
    """Paint the app's root black and put the status line under it; ``(status, x, y, w, rows_h)``."""
    root = scope.root
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    root.set_style_bg_color(lv.color_hex(0), 0)
    root.set_style_bg_opa(lv.OPA.COVER, 0)
    x, y, w, h = scope.rect
    status = lv.label(root)
    status.set_style_text_color(lv.color_hex(0x5FAFAF), 0)
    status.set_style_text_font(lv.font_montserrat_14, 0)
    status.set_long_mode(lv.label.LONG_MODE.CLIP)
    status.set_width(w - 8)
    status.align(lv.ALIGN.BOTTOM_LEFT, 4, -2)
    return status, x, y, w, (h - STATUS_H) // 16 * 16
