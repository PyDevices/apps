# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Terminal pages back through vtterm's scrollback on Shift+Page Up.

The app runs here with LVGL, the display and ``os.dupterm`` replaced by
stand-ins, so what's checked is its key handling and vtterm's screen. vtterm
(with palettes, the omnipython ``lib/`` folder and pygraphics) comes from ``$VTTERM_PATH``, else an omnipython
checkout beside this one; without it the test is skipped, and fails when
``TERMINAL_REQUIRE=1`` is set.
"""

import importlib
import os
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PAGE_UP = 1073741899
SHIFT = 0x0003
KEYDOWN = 0x300
CTRL = 0x0040


def _find_vtterm():
    explicit = os.environ.get("VTTERM_PATH")
    candidates = [Path(explicit)] if explicit else [p / "omnipython" / "packages" for p in ROOT.parents]
    for c in candidates:
        if (c / "vtterm" / "vtterm" / "keys.py").is_file():
            return [str(c / "vtterm"), str(c / "palettes" / "lib"), str(c.parent / "lib")]
    return None


class _Display:
    width, height, color_depth = 640, 480, 16

    def __init__(self):
        self.blits = 0

    def blit_rect(self, buf, x, y, w, h):
        self.blits += 1

    def fill_rect(self, *a):
        pass

    def fill(self, c):
        pass

    def show(self):
        pass


class _Event:
    def __init__(self, key, mod):
        self.type, self.key, self.mod = KEYDOWN, key, mod


class _Keyboard:
    status = "fake"

    def __init__(self):
        self.pending = []

    def poll(self):
        out, self.pending = self.pending, []
        return out

    def close(self):
        pass


class _Scope:
    def __init__(self):
        self.root = mock.MagicMock()
        self.rect = (0, 0, 640, 480)
        self.timers = []
        self.closers = []
        self.chosen = []

    def after(self, ms, fn):
        self.timers.append(fn)

    def every(self, ms, fn):
        self.ticks = fn

    def on_close(self, fn):
        self.closers.append(fn)

    def stop_timers(self):
        self.ticks = None

    def follow(self, kind, fn):
        self.follows = (kind, fn)
        return self.chosen


class _Port:
    """A board's REPL on a serial port: what it sends, and what it was sent."""

    def __init__(self, name):
        self.name = name
        self.error = None
        self.inbox = b""
        self.sent = b""
        self.closed = False

    def is_open(self):
        return not self.closed

    def read(self):
        out, self.inbox = self.inbox, b""
        return out or None

    def write(self, buf):
        self.sent += bytes(buf)
        return len(buf)

    def close(self):
        self.closed = True


class _BoardPort:
    """A board's own serial port, as boardserial and usbdev.host.cdc give one:
    ``read(nbytes)``, and errors raised."""

    def __init__(self):
        self.inbox = b""
        self.sent = b""
        self.closed = False
        self.fail = None

    def is_open(self):
        return not self.closed

    def read(self, nbytes=None):
        if self.fail is not None:
            raise self.fail
        out, self.inbox = self.inbox[:nbytes], self.inbox[nbytes:]
        return out or None

    def write(self, buf):
        self.sent += bytes(buf)
        return len(buf)

    def close(self):
        self.closed = True


class _WebSerial:
    def __init__(self):
        self.ports = []

    def open(self, endpoint, baudrate):
        port = _Port(endpoint.label)
        port.baudrate = baudrate
        self.ports.append(port)
        return port


class TerminalScrollbackTest(unittest.TestCase):
    def setUp(self):
        paths = _find_vtterm()
        if paths is None:
            if os.environ.get("TERMINAL_REQUIRE"):
                self.fail("no vtterm: set VTTERM_PATH")
            self.skipTest("no vtterm checkout: Terminal's check did NOT run")
        for p in paths:
            sys.path.insert(0, p)
        self.addCleanup(lambda: [sys.path.remove(p) for p in paths])
        self.display = _Display()
        self.keyboard = _Keyboard()
        slots = {}

        def dupterm(stream, index=0):
            old = slots.get(index)
            slots[index] = stream
            return old

        patches = [
            mock.patch.dict(sys.modules, {
                "lvgl": mock.MagicMock(),
                "board_config": types.SimpleNamespace(display_drv=self.display),
            }),
            mock.patch.object(os, "dupterm", dupterm, create=True),
        ]
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for name in [n for n in sys.modules if n == "vtterm" or n.startswith("vtterm.")]:
            del sys.modules[name]
        sys.modules.pop("apps.terminal", None)
        self.terminal = importlib.import_module("apps.terminal")
        self.terminal.start_all = lambda: ([self.keyboard], [])
        self.terminal._display_keys = lambda: [self.keyboard]
        self.slots = slots

    def test_shift_page_up_pages_back_and_is_not_typed(self):
        scope = _Scope()
        self.terminal.main(scope)
        scope.timers[0]()                      # start: the terminal and the dupterm slot
        scope.timers[1]()                      # the other keyboards
        console = self.slots[0]
        console.write("".join("line %d\r\n" % i for i in range(100)).encode())
        screen = console.terminal.screen
        self.assertGreater(len(screen.history), 0)
        self.assertEqual(screen.view, 0)
        self.keyboard.pending = [_Event(PAGE_UP, SHIFT)]
        scope.ticks()
        self.assertEqual(screen.view, screen.rows - 1)
        self.assertEqual(bytes(console._rx), b"\r", "only the first prompt was typed; the key never reached the program")
        console._rx[:] = b""
        self.keyboard.pending = [_Event(PAGE_UP, 0)]
        scope.ticks()
        self.assertEqual(bytes(console._rx), b"\x1b[5~", "a plain Page Up still goes to the program")


    def test_a_panel_lvgl_turns_is_said_and_never_drawn_on(self):
        self.display.lvgl_rotation = 90
        scope = _Scope()
        self.terminal.main(scope)              # drew straight into the panel and raised before
        self.assertEqual(scope.timers, [], "nothing starts on a turned panel")
        self.assertEqual(self.slots, {}, "the REPL stays where it was")

    def test_the_first_open_says_it_is_starting_and_keeps_the_keys_typed_meanwhile(self):
        scope = _Scope()
        self.terminal.main(scope)
        scope.timers[0]()                      # start; the USB and BLE keyboards come later
        console = self.slots[0]
        screen = console.terminal.screen
        self.assertIn("Starting the REPL", screen.text(0), "the screen says so before the prompt is there")
        self.keyboard.pending = [_Event(ord("a"), 0)]
        scope.ticks()                          # before the REPL has printed anything
        self.assertTrue(bytes(console._rx).endswith(b"a"), "a key typed before the prompt is kept for the REPL")

    def test_a_chosen_serial_port_is_a_terminal_to_its_board(self):
        """In a browser page, choosing a serial port moves the REPL to the
        board on it, and letting it go brings the page's own back."""
        serial = _WebSerial()
        self.terminal._webserial = lambda: serial
        scope = _Scope()
        scope.chosen = [types.SimpleNamespace(label="Espressif (303a:1001)")]
        self.terminal.main(scope)
        self.assertEqual(scope.follows[0], "serial")
        scope.timers[0]()
        self.assertNotIn(0, self.slots, "the page's own REPL was taken while a board is chosen")
        port = serial.ports[0]
        self.assertEqual(port.baudrate, self.terminal.BAUDRATE)
        scope.ticks()
        self.assertEqual(port.sent, b"\r", "the board wasn't asked for a prompt")
        port.inbox = b"\r\n>>> "
        self.keyboard.pending = [_Event(ord("a"), 0)]
        scope.ticks()
        self.assertEqual(port.sent, b"\ra", "a key went to the board")
        term = scope.ticks.__self__.term
        shown = [term.screen.text(y) for y in range(term.screen.rows)]
        self.assertTrue(any(">>>" in row for row in shown), "the board's prompt isn't on the screen: %r" % shown[:3])
        scope.follows[1]([])
        self.assertTrue(port.closed, "letting the port go left it open")
        self.assertIn(0, self.slots, "the page's own REPL didn't come back")

    def said(self):
        return sys.modules["lvgl"].label.return_value.set_text.call_args[0][0]

    def board_port(self, endpoint, modules):
        """Open the app on a board with *endpoint* chosen and *modules* in
        place of boardserial or the USB host's; the scope, once started."""
        self.assertIsNone(self.terminal._webserial(), "this check is a board's, not a browser page's")
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        scope = _Scope()
        scope.chosen = [endpoint]
        self.terminal.main(scope)
        self.assertEqual(scope.follows[0], "serial", "on a board the app didn't follow Serial ports")
        scope.timers[0]()
        return scope

    def test_a_port_chosen_on_a_board_is_a_terminal_to_what_is_on_it(self):
        """On a board, a serial port chosen in Connections (here the Bluetooth
        LE port it serves) is a terminal too, opened at its own speed."""
        port = _BoardPort()
        opened = []

        def open_port(endpoint, baudrate=None):
            opened.append((endpoint.id, baudrate))
            return port

        ep = types.SimpleNamespace(id="ble-serial:nus", label="Bluetooth LE serial")
        boardserial = types.SimpleNamespace(open=open_port)
        scope = self.board_port(ep, {"endpointkit.providers": types.SimpleNamespace(boardserial=boardserial),
                                     "endpointkit.providers.boardserial": boardserial})
        self.assertNotIn(0, self.slots, "the board's own REPL was taken while a port is chosen")
        self.assertEqual(opened, [("ble-serial:nus", None)], "the port wasn't opened, or not at its own speed")
        scope.ticks()
        self.assertEqual(port.sent, b"\r", "what's on the port wasn't asked for a prompt")
        port.inbox = b"\r\n>>> "
        self.keyboard.pending = [_Event(ord("a"), 0)]
        scope.ticks()
        self.assertEqual(port.sent, b"\ra", "a key didn't go to the port")
        term = scope.ticks.__self__.term
        shown = [term.screen.text(y) for y in range(term.screen.rows)]
        self.assertTrue(any(">>>" in row for row in shown), "what came in isn't on the screen: %r" % shown[:3])
        port.fail = OSError("the phone went away")
        scope.ticks()
        scope.ticks()
        self.assertIn("the phone went away", self.said(), "a dropped link isn't said")
        scope.follows[1]([])
        self.assertTrue(port.closed, "letting the port go left it open")
        self.assertIn(0, self.slots, "the board's own REPL didn't come back")

    def test_a_usb_serial_adapter_is_opened_at_the_repl_speed(self):
        port = _BoardPort()
        made = []

        def serial(dev, baudrate=None):
            made.append((dev, baudrate))
            return port

        dev = object()
        ep = types.SimpleNamespace(id="usb-serial:1a86-7523", label="USB serial (1a86:7523)")
        cdc = types.SimpleNamespace(Serial=serial)
        endpoints = types.SimpleNamespace(device=lambda e: dev if e is ep else None)
        host = types.SimpleNamespace(cdc=cdc, endpoints=endpoints)
        mods = {"usbdev": types.SimpleNamespace(host=host), "usbdev.host": host, "usbdev.host.cdc": cdc, "usbdev.host.endpoints": endpoints}
        scope = self.board_port(ep, mods)
        self.assertEqual(made, [(dev, self.terminal.BAUDRATE)])
        scope.ticks()
        self.assertEqual(port.sent, b"\r")

    def test_an_unplugged_adapter_is_said(self):
        ep = types.SimpleNamespace(id="usb-serial:1a86-7523", label="USB serial (1a86:7523)")
        cdc = types.SimpleNamespace(Serial=None)
        endpoints = types.SimpleNamespace(device=lambda e: None)
        host = types.SimpleNamespace(cdc=cdc, endpoints=endpoints)
        mods = {"usbdev": types.SimpleNamespace(host=host), "usbdev.host": host, "usbdev.host.cdc": cdc, "usbdev.host.endpoints": endpoints}
        self.board_port(ep, mods)
        self.assertEqual(self.said(), "USB serial (1a86:7523) was unplugged")



class PromptTest(unittest.TestCase):
    """On CPython, which has no ``os.dupterm``, the app runs a prompt of its own."""

    def setUp(self):
        paths = _find_vtterm()
        if paths is None:
            if os.environ.get("TERMINAL_REQUIRE"):
                self.fail("no vtterm: set VTTERM_PATH")
            self.skipTest("no vtterm checkout: Terminal's prompt check did NOT run")
        for p in paths:
            sys.path.insert(0, p)
        self.addCleanup(lambda: [sys.path.remove(p) for p in paths])
        self.keyboard = _Keyboard()
        patch = mock.patch.dict(sys.modules, {
            "lvgl": mock.MagicMock(),
            "board_config": types.SimpleNamespace(display_drv=_Display()),
        })
        patch.start()
        self.addCleanup(patch.stop)
        self.assertFalse(hasattr(os, "dupterm"), "CPython grew os.dupterm: this check is moot")
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        for name in [n for n in sys.modules if n == "vtterm" or n.startswith("vtterm.")]:
            del sys.modules[name]
        for name in ("apps.terminal", "apps.terminal.prompt"):
            sys.modules.pop(name, None)
        self.terminal = importlib.import_module("apps.terminal")
        self.terminal._display_keys = lambda: [self.keyboard]
        self.as_a_page()
        self.scope = _Scope()
        self.terminal.main(self.scope)
        self.scope.timers[0]()
        self.mode = self.scope.ticks.__self__
        self.addCleanup(self.mode.stop)
        self.namespace = {}
        self.mode.prompt.interpreter.locals = self.namespace
        self.mode.prompt._completer.namespace = self.namespace
        self.scope.ticks()

    def as_a_page(self):
        """Nothing here; `PagePromptTest` makes the prompt a page's."""

    def type(self, text):
        """Press the keys that type *text*: Ctrl-C for ``\\x03``, Backspace for ``\\x7f``."""
        keys = {"\x03": (ord("c"), CTRL), "\x7f": (8, 0)}
        self.keyboard.pending = [_Event(*keys.get(c, (ord(c), 0))) for c in text]
        self.scope.ticks()

    def settle(self):
        """Ticks until what was entered has finished, as the app's timer would."""
        prompt = self.mode.prompt
        for _ in range(500):
            self.scope.ticks()
            if not prompt.running:
                return
            time.sleep(0.01)
        self.fail("what was entered is still running")

    def screen(self):
        s = self.mode.prompt.terminal.screen
        return [s.text(y).rstrip() for y in range(s.rows) if s.text(y).strip()]

    def test_it_is_a_python_prompt(self):
        self.assertIsInstance(self.mode, self.terminal._Prompt)
        self.assertEqual(self.screen()[-1], ">>>")
        self.type("x = 6\r")
        self.settle()
        self.type("x * 7\r")
        self.settle()
        self.assertIn("42", self.screen())
        self.assertEqual(self.screen()[-1], ">>>")

    def test_a_block_takes_more_lines_and_print_reaches_the_screen(self):
        self.type("for i in range(3):\r")
        self.assertEqual(self.screen()[-1], "...")
        self.type("    print('row', i)\r\r")
        self.settle()
        self.assertEqual([r for r in self.screen() if r.startswith("row")], ["row 0", "row 1", "row 2"])

    def test_a_traceback_and_the_prompt_after_it(self):
        self.type("1/0\r")
        self.settle()
        self.assertIn("ZeroDivisionError: division by zero", self.screen())
        self.type("def\r")
        self.settle()
        self.assertTrue(any("SyntaxError" in r for r in self.screen()))
        self.assertEqual(self.screen()[-1], ">>>")

    def test_ctrl_c_stops_a_running_loop(self):
        self.type("while True: pass\r\r")
        self.scope.ticks()
        self.assertTrue(self.mode.prompt.running)
        self.type("\x03")
        self.settle()
        self.assertIn("KeyboardInterrupt", self.screen())

    def test_input_takes_the_next_line(self):
        self.type("name = input('who? ')\r")
        for _ in range(100):
            self.scope.ticks()
            if any(r.startswith("who?") for r in self.screen()):
                break
            time.sleep(0.01)
        self.type("Huey\r")
        self.settle()
        self.assertEqual(self.namespace["name"], "Huey")

    def test_editing_history_and_completion(self):
        self.type("zebra = 1\r")
        self.settle()
        self.type("zeb\t")
        self.assertEqual(self.mode.prompt._line, "zebra")
        self.type("\x7f" * 5)
        self.assertEqual(self.mode.prompt._line, "")
        self.keyboard.pending = [_Event(1073741906, 0)]  # Up
        self.scope.ticks()
        self.assertEqual(self.mode.prompt._line, "zebra = 1")
        self.keyboard.pending = [_Event(1073741904, 0)]  # Left: before the 1
        self.scope.ticks()
        self.type("2\r")
        self.settle()
        self.assertEqual(self.namespace["zebra"], 21)

    def test_closing_gives_the_streams_back(self):
        out = sys.stdout
        self.mode.stop()
        self.assertIs(sys.stdout, getattr(out, "_real", out))


class PagePromptTest(PromptTest):
    """Pyodide's page can't start a thread: what's entered runs at once on
    the page's thread, and the prompt comes back after it."""

    def as_a_page(self):
        def no_thread(*args, **kwargs):
            raise RuntimeError("can't start new thread")

        patch = mock.patch.object(self.terminal.prompt, "THREADS", False)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(self.terminal.prompt.threading, "Thread", no_thread)
        patch.start()
        self.addCleanup(patch.stop)

    def test_ctrl_c_stops_a_running_loop(self):
        self.skipTest("a page's prompt runs on the page's thread: nothing can stop it")

    def test_input_takes_the_next_line(self):
        # Nothing can be typed while the page's thread waits, so input() ends.
        self.type("name = input('who? ')\r")
        self.settle()
        self.assertTrue(any("EOFError" in r for r in self.screen()), self.screen())
        self.assertEqual(self.screen()[-1], ">>>")


if __name__ == "__main__":
    unittest.main()
