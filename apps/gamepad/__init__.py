# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Gamepad: be a USB game controller, or test one.

On a board with a USB device port (an ESP32-S2, S3 or P4), the screen is a
gamepad: a d-pad, a stick, A, B, X and Y, two shoulder buttons, Select and
Start. Plug the port into a computer or into another board's host port and
it's a game controller with sixteen buttons, a hat and four axes. Where the
screen reports every finger (a phone, a browser page, a computer's touch
screen), the stick, the d-pad and each button follow a finger of their own,
so a thumb can hold the stick while the other presses A; a board's touch
panel reads one finger, so there one control moves at a time. With a knob,
a turn moves between the controls and a press holds a button; on the stick
or the d-pad a press starts steering it, a turn points it round the compass,
and a press again lets go.

On a board with a USB host port, it shows the gamepad plugged into it as it
changes: each button lights while it's held, the sticks and the hat move,
and every axis has a bar. Any HID gamepad or joystick works, whatever its
layout, apart from the ones that need a start-up message first (a DualShock
4, a Switch Pro controller).

A Bluetooth gamepad chosen in Connections is shown the same way, on a
board that can pair one (an ESP32 or ESP32-S31 over Bluetooth Classic or
LE, other ESP32s over LE).

In a browser page, it shows the same for the gamepad chosen in
Connections, or the first the browser shows the page; a browser shows one
once a button is pressed on it. On a computer, it shows the first gamepad
plugged into the computer, read through SDL2 (``_sdl2``), and waits for
one when there's none.

A board that can do both asks which. The gamepad needs ``usb-hid`` and the
tester ``usbdev-host-hid``, which ``omip.install("usbdev-host-hid")`` puts in
``/lib``. Both fit a screen of 480 x 320 or larger.
"""

import sys

import lvgl as lv
from applibs.app import keys
from applibs.ui.controls.multitouch import MultiTouch
from multimer import ticks_diff, ticks_ms
from applibs.ui import look as ui
from applibs.ui.level import Progress

from .pad import A, B, L, R, SELECT, START, X, Y, Pad, Sender, hat_at, stick_at
from .watch import (AXIS_NAMES, BUTTON_NAMES, CENTRED, COMPUTER_WAITING, EXTRA_NAMES, EXTRA_ORDER, PRESSURE_OF,  # noqa: F401
                    BtWatch, PageWatch, SdlWatch, Watch)

#: How often the screen catches up with the pad or the tester, in ms.
TICK_MS = 20
#: The face buttons: number, label, colour and place in the diamond (column, row).
FACE = (
    (Y, "Y", 0xE0A030, (1, 0)),
    (X, "X", 0x3A7BD5, (0, 1)),
    (B, "B", 0xD9483B, (2, 1)),
    (A, "A", 0x3BA55C, (1, 2)),
)
#: The hat's eight directions as the d-pad arrows they light: up, right, down, left.
LIT = ((1, 0, 0, 0), (1, 1, 0, 0), (0, 1, 0, 0), (0, 1, 1, 0), (0, 0, 1, 0), (0, 0, 1, 1), (0, 0, 0, 1), (1, 0, 0, 1))
#: What the tester says while it has no gamepad.
WAITING = "Plug a gamepad into the USB host port.\nPlugged in? Press its Home button to wake it."
#: The smallest a stick's square is drawn before the axes go in two columns, in pixels.
SQUARE_MIN = 96
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
#: The stick at full reach toward each of `COMPASS`, as (dx, dy) with y down.
STICK_COMPASS = ((0, -1), (0.7071, -0.7071), (1, 0), (0.7071, 0.7071), (0, 1), (-0.7071, 0.7071), (-1, 0),
                 (-0.7071, -0.7071))


#: The platforms that are a browser page.
BROWSERS = ("webassembly", "emscripten")
#: What the tester says in a browser page while it has no gamepad.
PAGE_WAITING = "Press a button on a gamepad:\nthe browser shows one to the page then."


#: The platforms desktop MicroPython runs on. A board's MicroPython names its
#: chip instead (esp32, rp2...).
DESKTOPS = ("linux", "darwin", "win32")


def _computer():
    """Whether this is a computer, under CPython or desktop MicroPython, which
    reads gamepads through SDL2."""
    if sys.platform in BROWSERS:
        return False
    return sys.implementation.name == "cpython" or sys.platform in DESKTOPS


def _sdl():
    """``_sdl2`` when it can read a computer's gamepads, or why it can't."""
    try:
        import _sdl2
    except (ImportError, OSError) as e:  # OSError: no SDL2 library to load
        return None, str(e)
    if not hasattr(_sdl2, "SDL_JoystickGetButton"):
        return None, "this _sdl2 has no SDL_JoystickGetButton"
    return _sdl2, None


def sides():
    """What this board can be: ``"device"`` with a USB device port,
    ``"host"`` with a USB host port, in that order. A browser page is
    ``"page"`` alone: it tests the pads the browser shows it. A computer
    is ``"computer"`` alone, when SDL2 can read its gamepads."""
    import sys

    if sys.platform in BROWSERS:
        return ["page"]
    if _computer():
        # Desktop MicroPython can carry _usbhost with no host behind it: a
        # computer's gamepads come through SDL2.
        return ["computer"] if _sdl()[0] is not None else []
    out = []
    try:
        import machine

        if hasattr(machine, "USBDevice"):
            out.append("device")
    except ImportError:
        pass
    try:
        import _usbhost

        if hasattr(_usbhost, "host_start"):
            out.append("host")
    except ImportError:
        pass
    return out


def _one_port():
    """Whether the USB host and device share this board's one USB port, as
    on the ESP32-S2 and S3."""
    import sys

    m = getattr(sys.implementation, "_machine", "")
    return "ESP32S2" in m or "ESP32S3" in m


def _host_ours():
    """Whether the Shell lets a program start the USB host:
    `applibs.app.connections.usb_host_ours`. True where the host has a port of its
    own or runs already; False on an ESP32-S2 or S3 until it's chosen."""
    from applibs.app import connections

    return connections.usb_host_ours()


def _free_port():
    """Stop a USB host that holds the port the gamepad needs. Returns True
    if one was running."""
    if not _one_port():
        return False
    try:
        import usb.core
    except ImportError:
        return False
    if not usb.core.running():
        return False
    usb.core.stop()
    print("gamepad: stopped the USB host, which shares this board's USB port")
    return True


def _margin(W):
    return max(8, W // 60)


def _status_row(scope):
    """The status line on a row of its own across the top of the app, so
    nothing is drawn over it. Returns the label and the row's height."""
    W = scope.size[0]
    m = _margin(W)
    lbl = ui.label(scope.root, "", ui.small, ui.MUTED)
    lbl.set_long_mode(lv.label.LONG_MODE.DOTS)  # a long one ends in dots, inside the row
    lbl.set_size(W - 2 * m, ui.small.line_height)
    lbl.set_pos(m, 4)
    return lbl, ui.small.line_height + 8


def _missing(scope, short, text):
    """What this board lacks: *short* on the status line, *text* in the
    middle, and the board shell's Hide from Home button under it."""
    status, row = _status_row(scope)
    status.set_text(short)
    W, H = scope.size
    msg = ui.label(scope.root, text, ui.font, ui.WHITE)
    msg.set_width(W - 48)
    msg.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    msg.align(lv.ALIGN.CENTER, 0, row // 2)
    ui.hide_button(scope, short, msg)
    return msg


def _zone(parent, x, y, size, color=None):
    """A round, touchable area, in the knob's focus group."""
    o = ui.plain(lv.obj(parent))
    o.set_pos(x, y)
    o.set_size(size, size)
    o.set_style_radius(lv.RADIUS_CIRCLE, 0)
    o.set_style_bg_color(color or ui.PANEL, 0)
    o.set_style_bg_opa(lv.OPA.COVER, 0)
    keys.join(o)
    return o


def _offset(obj, x, y):
    """(*x*, *y*) on the screen, from *obj*'s centre."""
    a = lv.area_t()
    obj.get_coords(a)
    return x - (a.x1 + a.x2) // 2, y - (a.y1 + a.y2) // 2


def _steer(touch, obj, at, off, turn):
    """*obj* follows a finger of its own: ``at(dx, dy)`` from its centre as
    the finger lands and moves, even past its edge, and ``off()`` when it
    lifts. A knob steers it a notch at a time: ``turn(step)``."""

    def follow(x, y):
        at(*_offset(obj, x, y))

    touch.add(obj, follow, off, move=follow, lock=True)
    keys.turns(obj, turn, off)


def _pad_button(parent, text, x, y, w, h, color, radius, number, st, font=None):
    b, lbl = ui.button(parent, text, lambda: None, w=w, h=h, font=font or ui.big, color=lv.color_hex(color))
    b.set_pos(x, y)
    b.set_style_radius(radius, 0)
    b.remove_flag(lv.obj.FLAG.GESTURE_BUBBLE)
    # A ring while it's held, since the finger covers the button.
    b.set_style_outline_width(4, lv.STATE.PRESSED)
    b.set_style_outline_color(ui.WHITE, lv.STATE.PRESSED)
    b.set_style_outline_pad(3, lv.STATE.PRESSED)

    def held(down):
        if down:
            st["pad"].press(number)
        else:
            st["pad"].release(number)
        st["send"]()

    st["touch"].add(b, lambda x_, y_: held(True), lambda: held(False))
    st["buttons"][number] = b
    return b


def controls(scope, root, W, H, row, pad, send, st=None):
    """Draw the pad's controls on *root*, *W* by *H*, under a row *row*
    high: the shoulders, Select and Start, the d-pad, the stick and the face
    buttons. Each changes *pad* (a `Pad`) and calls ``send()``. Returns *st*
    (a new dict when None) with ``pad``, ``touch``, ``buttons`` (number ->
    button), ``dpad`` and ``stick`` in it."""
    st = {} if st is None else st
    # Each control follows a finger of its own, where the screen reports them.
    app = getattr(scope, "app", None)
    touch = MultiTouch(app.devices, scope.subscribe) if app is not None else MultiTouch(())
    st.update({"pad": pad, "buttons": {}, "touch": touch, "send": send})

    # Under the status row the shoulders, then the d-pad, the stick and the
    # face buttons.
    m = _margin(W)
    top = max(44, (H - row) // 7)
    s = min((W - 4 * m) // 3, H - row - top - 2 * m)
    y0 = row + top + m + (H - row - top - m - s) // 2
    side_w = max(80, W // 6)
    _pad_button(root, "L", m, row, side_w, top, 0x2A3550, 12, L, st)
    _pad_button(root, "R", W - m - side_w, row, side_w, top, 0x2A3550, 12, R, st)
    mid_w = max(80, W // 8)
    _pad_button(root, "Select", W // 2 - mid_w - m // 2, row, mid_w, top, 0x1A2030, top // 2, SELECT, st, ui.font)
    _pad_button(root, "Start", W // 2 + m // 2, row, mid_w, top, 0x1A2030, top // 2, START, st, ui.font)

    dpad = _zone(root, m, y0, s)
    arrows = []
    arrow_font = ui.huge if s >= 200 else ui.big  # four huge arrows meet in a small d-pad
    for sym, align, dx, dy in (
        (lv.SYMBOL.UP, lv.ALIGN.TOP_MID, 0, s // 10),
        (lv.SYMBOL.RIGHT, lv.ALIGN.RIGHT_MID, -s // 10, 0),
        (lv.SYMBOL.DOWN, lv.ALIGN.BOTTOM_MID, 0, -s // 10),
        (lv.SYMBOL.LEFT, lv.ALIGN.LEFT_MID, s // 10, 0),
    ):
        a = ui.label(dpad, sym, arrow_font, ui.MUTED)
        a.align(align, dx, dy)
        arrows.append(a)

    def hat(direction):
        pad.hat = direction
        lit = LIT[pad.hat] if pad.hat is not None else (0, 0, 0, 0)
        for a, on in zip(arrows, lit):
            a.set_style_text_color(ui.ACCENT if on else ui.MUTED, 0)
        send()

    def hat_turned(step):
        hat(0 if pad.hat is None else (pad.hat + step) % 8)

    _steer(touch, dpad, lambda dx, dy: hat(hat_at(dx, dy, s // 2)), lambda: hat(None), hat_turned)
    st["dpad"] = dpad

    stick = _zone(root, (W - s) // 2, y0, s)
    knob_d = s * 2 // 5
    knob = ui.plain(lv.obj(stick))
    knob.set_size(knob_d, knob_d)
    knob.set_style_radius(lv.RADIUS_CIRCLE, 0)
    knob.set_style_bg_color(ui.KEY, 0)
    knob.set_style_bg_opa(lv.OPA.COVER, 0)
    knob.remove_flag(lv.obj.FLAG.CLICKABLE)
    knob.center()
    reach = (s - knob_d) // 2

    def stick_to(x, y, held=True):
        pad.x, pad.y = x, y
        knob.align(lv.ALIGN.CENTER, pad.x * reach // 127, pad.y * reach // 127)
        knob.set_style_bg_color(ui.ACCENT if held else ui.KEY, 0)
        send()

    compass = [None]

    def stick_turned(step):
        # A knob points the stick all the way, round the compass from north.
        compass[0] = 0 if compass[0] is None else (compass[0] + step) % 8
        stick_to(*stick_at(*STICK_COMPASS[compass[0]], 1))

    def stick_off():
        compass[0] = None
        stick_to(0, 0, False)

    _steer(touch, stick, lambda dx, dy: stick_to(*stick_at(dx, dy, reach)), stick_off, stick_turned)
    st["stick"] = stick

    fx = W - m - s
    cell = s // 3
    for number, text, color, (col, line) in FACE:
        _pad_button(root, text, fx + col * cell + 4, y0 + line * cell + 4, cell - 8, cell - 8, color,
                    lv.RADIUS_CIRCLE, number, st)

    return st


def be_gamepad(scope):
    """The screen as a gamepad on the board's USB device port."""
    root = scope.root
    W, H = scope.size
    try:
        import usb_hid
        from usb.device.hid import HIDInterface  # noqa: F401  # what usb_hid runs over
    except ImportError as e:
        print("gamepad:", e)
        _missing(scope, "missing: usb-device-hid", 'The gamepad needs usb-device-hid:\nomip.install("usb-device-hid")')
        return None
    status, row = _status_row(scope)
    _free_port()
    usb_hid.enable((usb_hid.Device.GAMEPAD,))
    scope.on_close(usb_hid.disable)  # the port is the board's serial port alone again

    pad = Pad()
    sender = Sender(pad, usb_hid.Device.GAMEPAD)
    st = {"sender": sender, "shown": None}

    def send():
        sender.send()
        show()

    controls(scope, root, W, H, row, pad, send, st)

    def show():
        if sender.error is not None:
            text = "no host yet: plug the USB port into a computer"
        else:
            held = [str(n) for n in range(1, 17) if pad.buttons >> n - 1 & 1]
            text = "buttons %s   hat %s   stick %d, %d   %d sent" % (
                " ".join(held) or "-", COMPASS[pad.hat] if pad.hat is not None else "-", pad.x, pad.y, sender.count)
        if text != st["shown"]:
            st["shown"] = text
            status.set_text(text)

    def tick(_t=None):
        # A report the host didn't take goes again until it does.
        send()

    tick()
    scope.every(250, tick)
    return st


#: The height of the caption over each square.
CAPTION = ui.tiny.line_height + 2


def _caption(parent, x, y, text):
    """*text* over the square at *x*, *y*: above it, where the dot never goes."""
    ui.label(parent, text, ui.tiny, ui.MUTED).set_pos(x + 2, y - CAPTION)


def _square(parent, x, y, size, title):
    """A stick's square, with a dot that shows where it is. Returns the dot."""
    _caption(parent, x, y, title)
    box = ui.box(parent, x, y, size, size)
    box.set_style_pad_all(0, 0)
    for w, h in ((size - 16, 1), (1, size - 16)):
        line = ui.plain(lv.obj(box))
        line.set_size(w, h)
        line.set_style_bg_color(ui.KEY, 0)
        line.set_style_bg_opa(lv.OPA.COVER, 0)
        line.center()
    dot = ui.plain(lv.obj(box))
    dot.set_size(size // 7, size // 7)
    dot.set_style_radius(lv.RADIUS_CIRCLE, 0)
    dot.set_style_bg_color(ui.ACCENT, 0)
    dot.set_style_bg_opa(lv.OPA.COVER, 0)
    dot.center()
    return dot, (size - size // 7) // 2


def _pairs(axes):
    """The sticks to draw as squares: (X, Y), then (Rx, Ry) or (Z, Rz)."""
    out = []
    for a, b in ((0x010030, 0x010031), (0x010033, 0x010034), (0x010032, 0x010035)):
        if a in axes and b in axes and len(out) < 2:
            out.append((a, b))
    return out


def _text_width(text):
    size = lv.point_t()
    lv.text_get_size(size, text, ui.tiny, 0, 0, 32767, lv.TEXT_FLAG.NONE)
    return size.x


def _widths(items):
    """How wide each of a strip's columns must be: its name or its biggest
    value, whichever is wider, and room for the bar."""
    return [max(24, _text_width(text), _text_width(str(hi))) + 6 for text, lo, hi in items]


def _strip(parent, items, x, y, width, tall, numbers, centred=()):
    """Upright bars side by side from *x*, *y*: one for each (name, low, high)
    in *items*, its name below and, with *numbers*, its value above, spread
    over *width*. A column whose index has a (middle, span) in *centred*
    fills from the middle. Returns (bar, value label or None, name label,
    (middle, span) or None) for each."""
    widths = _widths(items)
    grow = max(0, min(54 - max(widths), (width - sum(widths)) // len(items)))
    out = []
    cx = x
    for i, ((text, lo, hi), cw) in enumerate(zip(items, widths)):
        cw += grow
        middle = centred[i] if i < len(centred) else None
        value = None
        by = y
        if numbers:
            value = ui.label(parent, "", ui.tiny, ui.WHITE)
            value.set_width(cw)
            value.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            value.set_pos(cx, y)
            by += CAPTION
        bar = Progress(parent, 12, tall, symmetric=middle is not None).bar
        bar.set_style_bg_color(ui.ACCENT, lv.PART.MAIN)
        if middle is None:
            bar.set_range(lo, hi)
            bar.set_value(lo, False)
        else:
            bar.set_range(-middle[1], middle[1])
        bar.set_pos(cx + cw // 2 - 6, by)
        name = ui.label(parent, text, ui.tiny, ui.MUTED)
        name.set_width(cw)
        name.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        name.set_pos(cx, by + tall + 2)
        out.append((bar, value, name, middle))
        cx += cw
    return out


def _strip_height(tall, numbers):
    """How tall a `_strip` of bars *tall* high stands, names and all."""
    return tall + (2 if numbers else 1) * CAPTION + 2


def _fit_strip(room):
    """The bars' height and whether their numbers fit, in *room* pixels."""
    numbers = room >= _strip_height(32, True)
    return max(10, min(48, room - _strip_height(0, numbers))), numbers


def _show(column, v, held):
    bar, value, name, middle = column
    if middle is None:
        bar.set_value(v, False)
    else:
        span = middle[1]
        bar.set_value(max(-span, min(span, v - middle[0])), False)
    if value is not None:
        value.set_text(str(v))
    name.set_style_text_color(ui.ACCENT if held else ui.MUTED, 0)


def test_page_gamepad(scope):
    """A gamepad the browser shows the page, live: the one chosen in
    Connections, or the first."""
    return test_gamepad(scope, PageWatch())


def test_gamepad(scope, watch=None):
    """The gamepad on the board's USB host port, live; or what *watch*
    reads, read like `Watch`."""
    root = scope.root
    W, H = scope.size
    waiting = WAITING if watch is None else getattr(watch, "waiting", PAGE_WAITING)
    if watch is None:
        try:
            import usb.core
            from usbdev.host import hid_generic
        except ImportError as e:
            print("gamepad:", e)
            _missing(scope, "missing: usbdev-host-hid", 'The tester needs usbdev-host-hid:\nomip.install("usbdev-host-hid")')
            return None
    if watch is None and not _host_ours():
        from applibs.app import connections

        status = connections.usb_host_status()
        if status:
            print("gamepad:", status)
            _missing(scope, "USB host is off", status + "\nUnplug it and restart the board to test a gamepad here.")
            return None
        # An ESP32-S2's or S3's one USB port is the computer's and the REPL's:
        # starting the host would take it, so wait until it's chosen in Connections.
        print("gamepad: left the USB port alone: the host isn't chosen in Connections")
        _missing(scope, "USB host not chosen", "This board's one USB port is the computer's and the REPL's, "
                 "so Gamepad leaves the USB host off.\nChoose a USB host in Connections to test a gamepad here.")
        return None
    status, row = _status_row(scope)
    if watch is None:
        # Take the host as it runs: a launcher that started it keeps its
        # speed, its devices and its audio. Only a host started here is this
        # tester's to stop.
        if usb.core.running():
            stop = None
        else:
            usb.core.start(classes=("hid",))
            stop = usb.core.stop
        watch = Watch(usb.core, hid_generic)
    else:
        stop = None
    st = {"watch": watch, "layout": None, "view": None, "shown": None}

    def close():
        watch.close()
        if stop is not None:
            stop()

    scope.on_close(close)

    # Everything else goes below the status row.
    H -= row
    body = ui.plain(lv.obj(root))
    body.set_pos(0, row)
    body.set_size(W, H)
    hint = ui.label(body, waiting, ui.font, ui.MUTED)
    hint.center()

    def build(layout):
        """Widgets for this pad's buttons, sticks, hats and axes."""
        body.clean()
        buttons, axes, hats, extras = layout
        m = _margin(W)
        view = {"lamps": {}, "keys": {}, "pressure": {}, "dots": [], "bars": {}, "values": {}, "hat": None,
                "extras": []}
        pairs = _pairs(axes)
        # Which vendor values are a button's pressure; the rest go in a strip.
        pressure = {}
        rest = []
        for i, (usage, lo, hi) in enumerate(extras):
            if PRESSURE_OF.get(usage) in buttons:
                pressure[PRESSURE_OF[usage]] = i
            else:
                rest.append(i)
        rest.sort(key=lambda i: EXTRA_ORDER.index(extras[i][0]) if extras[i][0] in EXTRA_ORDER else 99 + i)
        line = ui.small.line_height + 6  # an axis's row at its thinnest
        count = len(pairs) + (1 if hats else 0)
        if pressure:
            # A pad that says how hard its buttons are pressed: each button
            # is an upright bar, 0 to 255, in its number's order. The bars
            # and the strip of the other vendor values share their height.
            # A pad that names its pressures is in the PS3 layout, whose
            # buttons have known names; Home, too long for its column, is
            # the house.
            names = [BUTTON_NAMES[n - 1] if n <= len(BUTTON_NAMES) else str(n) for n in buttons]
            keys = [(lv.SYMBOL.HOME if t == "Home" else t, 0, 255) for t in names]
            others = [(EXTRA_NAMES.get(extras[i][0], str(i + 1)), extras[i][1], extras[i][2]) for i in rest]
            # Side by side in one row where they fit, the buttons first.
            key_w, other_w = sum(_widths(keys)), sum(_widths(others)) if others else 0
            one_row = bool(rest) and key_w + other_w <= W - 3 * m
            strips = 2 if rest and not one_row else 1
            need = len(axes) * line + (2 * m + CAPTION + 48 if count else 0)
            cols, rows = 1, len(axes)
            room = (H - m - need) // strips - m
            if room < _strip_height(16, False) and rows > 1:
                cols, rows = 2, (rows + 1) // 2
                room += (len(axes) - rows) * line // strips
            tall, numbers = _fit_strip(room)
            y = H - m - _strip_height(tall, numbers)
            width = (W - 3 * m) * key_w // (key_w + other_w) if one_row else W - 2 * m
            view["keys"] = dict(zip(buttons, _strip(body, keys, m, y, width, tall, numbers)))
            view["pressure"] = pressure
            if one_row:
                view["extras"] = list(zip(rest, _strip(body, others, 2 * m + width, y, W - 3 * m - width, tall,
                                                       numbers, [CENTRED.get(extras[i][0]) for i in rest])))
                rest = []
            top = y - m
        else:
            # The buttons along the bottom as lamps, in rows of up to sixteen.
            n_cols = min(16, len(buttons)) or 1
            bw = min(56, (W - m) // n_cols - 6)
            n_rows = (len(buttons) + n_cols - 1) // n_cols
            lamps_y = H - m - n_rows * (bw + 6) + 6
            lamp_font = ui.small if bw >= 32 else ui.tiny
            for i, n in enumerate(buttons):
                lamp = ui.box(body, m + (i % n_cols) * (bw + 6), lamps_y + (i // n_cols) * (bw + 6), bw, bw, ui.KEY)
                lamp.set_style_pad_all(0, 0)
                ui.label(lamp, str(n), lamp_font, ui.WHITE).center()
                view["lamps"][n] = lamp
            top = lamps_y - m
            cols, rows = 1, len(axes)
            if count and rows > 1 and top - rows * line - 2 * m - CAPTION < SQUARE_MIN:
                # Too many axes for the sticks to have room above them: two columns.
                cols, rows = 2, (rows + 1) // 2
            if rest:
                room = top - m - rows * line - (2 * m + CAPTION + 48 if count else 0)
                if room < _strip_height(16, False) and rows > 1:
                    cols, rows = 2, (rows + 1) // 2
                    room += (len(axes) - rows) * line
                tall, numbers = _fit_strip(room)
        # Above them a strip of upright bars for the other vendor values:
        # the d-pad's pressure and the motion sensors.
        if rest:
            y = top - _strip_height(tall, numbers)
            items = [(EXTRA_NAMES.get(extras[i][0], str(i + 1)), extras[i][1], extras[i][2]) for i in rest]
            view["extras"] = list(zip(rest, _strip(body, items, m, y, W - 2 * m, tall, numbers,
                                                   [CENTRED.get(extras[i][0]) for i in rest])))
            top = y - m
        # Above those the sticks and the hat as squares, then a bar for each axis.
        sq = max(0, min(top - rows * line - 2 * m - CAPTION, (W - m) // count - m)) if count else 0
        x = (W - count * (sq + m) + m) // 2
        sy = m + CAPTION
        for a, b in pairs:
            dot, reach = _square(body, x, sy, sq, "%s / %s" % (AXIS_NAMES[a], AXIS_NAMES[b]))
            view["dots"].append((dot, reach, a, b))
            x += sq + m
        if hats:
            _caption(body, x, sy, "Hat")
            hb = ui.box(body, x, sy, sq, sq)
            hb.set_style_pad_all(0, 0)
            # All eight points where they fit; in a small square, the four
            # that light in pairs for a diagonal, as the d-pad's arrows do.
            points = range(8) if sq >= 120 else range(0, 8, 2)
            mark_font = ui.small if sq >= 150 else ui.tiny
            marks = []
            for i in points:
                lbl = ui.label(hb, COMPASS[i], mark_font, ui.MUTED)
                dx, dy = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))[i]
                lbl.align(lv.ALIGN.CENTER, dx * sq * 3 // 10, dy * sq * 3 // 10)
                marks.append(lbl)
            view["hat"] = marks
            x += sq + m
        y0 = sy + sq + m if sq else m
        bar_h = max(line, min(36, (top - y0) // max(1, rows)))
        cw = (W - m) // cols
        for i, code in enumerate(axes):
            x, y = m + (i % cols) * cw, y0 + (i // cols) * bar_h
            name = ui.label(body, AXIS_NAMES.get(code, "%06x" % code), ui.small, ui.MUTED)
            name.set_pos(x, y + (bar_h - ui.small.line_height) // 2)
            bar = Progress(body, cw - m - 70 - 52, bar_h // 2, symmetric=True).bar
            bar.set_style_bg_color(ui.ACCENT, lv.PART.MAIN)
            bar.set_range(-100, 100)
            bar.set_pos(x + 70, y + bar_h // 4)
            value = ui.label(body, "", ui.small, ui.WHITE)
            value.set_pos(x + cw - m - 46, y + (bar_h - ui.small.line_height) // 2)
            view["bars"][code] = bar
            view["values"][code] = value
        return view

    def draw():
        view = st["view"]
        if view is None:
            return
        held = watch.buttons
        for n, lamp in view["lamps"].items():
            lamp.set_style_bg_color(ui.ACCENT if n in held else ui.KEY, 0)
        axes = watch.axes
        for dot, reach, a, b in view["dots"]:
            dot.align(lv.ALIGN.CENTER, int((axes.get(a) or 0) * reach), int((axes.get(b) or 0) * reach))
        for code, bar in view["bars"].items():
            v = axes.get(code)
            bar.set_value(int((v or 0) * 100), False)
            raw = watch.pad.axes.get(code) if watch.pad is not None else None
            view["values"][code].set_text("" if raw is None else str(raw))
        extras = watch.extras
        for n, column in view["keys"].items():
            i = view["pressure"].get(n)
            v = extras[i] if i is not None and i < len(extras) else None
            if v is None:
                v = 255 if n in held else 0
            _show(column, v, n in held)
        for i, column in view["extras"]:
            v = extras[i] if i < len(extras) else None
            if v is not None:
                _show(column, v, False)
        if view["hat"] is not None:
            d = watch.hats.get(0, -1)
            marks = view["hat"]
            if len(marks) == 8:
                lit = [i == d for i in range(8)]
            else:
                lit = LIT[d] if d >= 0 else (0, 0, 0, 0)
            for lbl, on in zip(marks, lit):
                lbl.set_style_text_color(ui.ACCENT if on else ui.MUTED, 0)

    def tick(_t=None):
        changed = watch.poll(ticks_ms(), ticks_diff)
        if watch.layout != st["layout"]:
            st["layout"] = watch.layout
            if watch.layout is None:
                body.clean()
                st["view"] = None
                ui.label(body, waiting, ui.font, ui.MUTED).center()
            else:
                st["view"] = build(watch.layout)
            changed = True
        if changed:
            draw()
        text = watch.status if watch.pad is None else "%s   %d events" % (watch.name, watch.events)
        if text != st["shown"]:
            st["shown"] = text
            status.set_text(text)

    tick()
    scope.every(TICK_MS, tick)
    return st


def test_computer_gamepad(scope):
    """A gamepad plugged into the computer, live, through SDL2."""
    sdl, why = _sdl()
    try:
        if sdl is None:
            raise OSError(why)
        watch = SdlWatch(sdl)
    except OSError as e:
        print("gamepad:", e)
        _missing(scope, "missing: SDL2", "Gamepad reads a computer's gamepads through SDL2, "
                 "which it couldn't start:\n%s" % (e,))
        return None
    return test_gamepad(scope, watch)


def _bluetooth():
    """``"chosen"`` when a Bluetooth gamepad is chosen in Connections,
    ``"pairable"`` when this board could pair one, or None."""
    try:
        from endpointkit.providers import bthid
    except ImportError:
        return None
    if not bthid.registered():
        return None
    for link in bthid.links():
        if link.chosen.get("gamepad"):
            return "chosen"
    return "pairable"


def test_bt_gamepad(scope):
    """The Bluetooth gamepad chosen in Connections, live."""
    return test_gamepad(scope, BtWatch())


def main(scope):
    bluetooth = _bluetooth()
    if bluetooth == "chosen":
        test_bt_gamepad(scope)
        return
    can = sides()
    if not can and bluetooth:
        test_bt_gamepad(scope)  # says how to pair one
        return
    if not can and _computer():
        test_computer_gamepad(scope)  # says why SDL2 can't read the pads
        return
    if not can:
        _missing(scope, "no USB port for this", "Gamepad needs a board with a USB device port (to be a gamepad) "
                 "or a USB host port (to test one), such as an ESP32-S3 or ESP32-P4.")
        return
    if can == ["page"]:
        test_page_gamepad(scope)
        return
    if can == ["computer"]:
        test_computer_gamepad(scope)
        return
    if len(can) == 1:
        (be_gamepad if can[0] == "device" else test_gamepad)(scope)
        return
    # Both: ask which, once.
    root = scope.root
    W, H = scope.size
    status, row = _status_row(scope)
    status.set_text("choose one")
    bw, bh = min(340, (W - 64) // 2), min(200, H - row - 48)
    title_font = ui.big if bw >= 280 else ui.font

    def pick(fn):
        # Not from inside the button's own click: cleaning the root deletes it.
        root.add_flag(lv.obj.FLAG.HIDDEN)

        def start(_t=None):
            root.clean()
            root.remove_flag(lv.obj.FLAG.HIDDEN)
            fn(scope)

        scope.after(10, start)

    for i, (title, text, fn) in enumerate((
        ("Be a gamepad", "for a computer or a host board on the USB device port", be_gamepad),
        ("Test a gamepad", "plugged into this board's USB host port", test_gamepad),
    )):
        b, lbl = ui.button(root, title, lambda fn=fn: pick(fn), w=bw, h=bh, font=title_font, color=ui.PANEL)
        b.align(lv.ALIGN.CENTER, (bw // 2 + 16) * (2 * i - 1), row // 2)
        lbl.align(lv.ALIGN.TOP_MID, 0, 20)
        sub = ui.label(b, text, ui.small, ui.MUTED)
        sub.set_width(bw - 32)
        sub.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        sub.align(lv.ALIGN.BOTTOM_MID, 0, -20)
