# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui.look -- the board's look, and the few widgets its apps build from.

The colours and fonts are here so an app can use them without the shell.
applibs.app's `Shell` puts the theme they belong to on the display, once
(`apply_theme`).
"""

import sys

import lvgl as lv

HEADER = 64  # the header an app gets with no status bar; the corner Home button is sized from it
HOME_W = 128  # the Home button, at the header's left
CAP_BOTTOM = 24  # the bottom of the compact cap on a round screen, in pixels from the top


def _font(*sizes):
    for s in sizes:
        f = getattr(lv, "font_montserrat_%d" % s, None)
        if f is not None:
            return f
    return lv.font_get_default()


font = _font(20, 18, 16)
small = _font(16, 14)
tiny = _font(14, 12)  # captions and eyebrows over a block of controls
big = _font(28, 26, 24, 22)
huge = _font(48, 40, 36, 32, 28)

WARN = lv.palette_main(lv.PALETTE.AMBER)
BAD = lv.palette_main(lv.PALETTE.RED)
GOOD = lv.palette_main(lv.PALETTE.GREEN)

#: The palette in each look, as RGB integers: what `refresh` sets the names
#: below from. Settings picks one for the device (`applibs.ui.theme`).
DARK = {
    "BG": 0x0B0E14,     # the screen under every app
    "CARD": 0x121826,   # a card on it: Home's, Settings'
    "PANEL": 0x1A2030,  # a panel, a raised area
    "KEY": 0x2A3550,    # a secondary button
    "LINE": 0x2A3550,   # a card's border, a divider
    "TEXT": 0xFFFFFF,
    "MUTED": 0x9E9E9E,
}
LIGHT = {
    "BG": 0xF2F4F8,
    "CARD": 0xFFFFFF,
    "PANEL": 0xE2E6EE,
    "KEY": 0xC8CFDB,
    "LINE": 0xC8CFDB,
    "TEXT": 0x161A22,
    "MUTED": 0x5E6573,
}
#: The accent of a program that has no device look: teal.
TEAL = 0x009688

# The rest follow the look, and `refresh` sets them again when it changes.
BG = PANEL = KEY = CARD = LINE = TEXT = MUTED = ACCENT = WHITE = None


def refresh(palette=None):
    """Draw from *palette* from now on: `DARK` or `LIGHT` with ``"ACCENT"``
    added. The Shell calls it with the
    device's look when it starts and when Settings changes it.

    None takes the device's look when a Shell has put one on (it has loaded
    `applibs.ui.theme`), else `DARK` in `TEAL`: a program that draws with
    applibs.ui.look alone.

    `WHITE` is the text colour, named for the dark look it began with: it's
    dark ink in light mode, as `TEXT` is.
    """
    if palette is None:
        looks = sys.modules.get("applibs.ui.theme")
        if looks is None:
            palette = dict(DARK, ACCENT=TEAL)
        else:
            palette = dict(LIGHT if looks.light() else DARK, ACCENT=looks.accent_rgb())
    g = globals()
    for name, rgb in palette.items():
        g[name] = lv.color_hex(rgb)
    g["WHITE"] = g["TEXT"]


refresh()


def ink(color):
    """The text colour that reads on *color*, an ``lv.color_t``: white on a
    dark or saturated colour, dark ink on a light one, such as light mode's
    panels."""
    lum = (299 * color.red + 587 * color.green + 114 * color.blue) // 1000
    return lv.color_hex(0x161A22) if lum > 170 else lv.color_hex(0xFFFFFF)


def apply_theme():
    """The dark theme in the board's colours, on the default display, for a
    program that draws without a `Shell` (see `applibs.app.shell.apply_theme`)."""
    # Imported here, so a program that only takes the colours doesn't load applibs.app.
    from applibs.app.shell import apply_theme as theme

    theme()


def plain(obj):
    """*obj* with no style of its own and no scrolling: a bare area."""
    obj.remove_style_all()
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return obj


def status(scope):
    """The app's status line: the one on the status bar (or in its row under
    the bar on a narrow screen, or beside the title under the compact cap),
    or a label at the top right of ``scope.root`` without one, kept clear of
    a Home button at the top left (on a round screen, centred under the cap
    inside the circle). On a narrow screen asking for it brings
    its row in and shrinks ``scope.size`` and ``scope.rect``, so ask before
    placing anything from them."""
    lbl = getattr(scope, "status", None)
    if lbl is None:
        # Not at the top: the Touch app's tests run this module without applibs.app's other imports.
        from applibs.app.shell import ROUND_MARGIN, is_round

        lbl = label(scope.root, "", small, MUTED)
        lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
        if is_round():
            # The top right corner is outside the circle: centred under the
            # compact cap, as wide as the circle is there.
            y = CAP_BOTTOM + 4
            r = scope.size[0] // 2
            dy = r - (y + small.line_height // 2)
            half = int(max(0, (r - ROUND_MARGIN) ** 2 - dy * dy) ** 0.5)
            lbl.set_size(max(40, 2 * half), small.line_height)
            lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            lbl.align(lv.ALIGN.TOP_MID, 0, y)
        else:
            lbl.set_size(max(40, scope.size[0] - HOME_W - 28), small.line_height)
            lbl.set_style_text_align(lv.TEXT_ALIGN.RIGHT, 0)
            lbl.align(lv.ALIGN.TOP_RIGHT, -16, 8)
    return lbl


def missing(scope, short, text):
    """An app that can't run here: *short* on the status line and *text* in
    the middle of the screen, saying which module or hardware is lacking.
    Home and BOOT go back as usual, and `hide_button` goes under the
    message. Returns the message label."""
    status(scope).set_text(short)
    msg = label(scope.root, text, font, WHITE)
    msg.set_width(scope.size[0] - 48)
    msg.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    msg.align(lv.ALIGN.CENTER, 0, 0)
    hide_button(scope, short, msg)
    return msg


#: Where a program runs in a browser page: MicroPython's or Pyodide's.
BROWSERS = ("webassembly", "emscripten")


def need_sockets(scope, title):
    """True unless this is a browser page, which can't open network sockets
    (`applibs.app.net.sockets`). There app *title* says so with `missing`,
    rather than wait for peers it can never reach, and this returns False."""
    if sys.platform not in BROWSERS:
        return True
    missing(scope, "no sockets", "%s talks to other devices over the network, and a browser page "
            "can't open network sockets. Run it on a board with Wi-Fi, or on a computer." % (title,))
    return False


def hide_button(scope, reason, below):
    """A "Hide from Home" button under *below*, for an app that can't run
    here and draws its own message: a tap keeps the app off Home's pages,
    with *reason* in the Show apps app, and goes home. Only a tap
    hides an app. With no home screen to go back to there's no button, and
    it returns None; else the button."""
    launcher = getattr(scope, "launcher", None)
    home = getattr(launcher, "home", None)
    if home is None or scope.name == home:
        return None

    def hide():
        launcher.hide(scope.name, reason)
        launcher.request(home)

    b, _ = button(scope.root, "Hide from Home", hide, color=PANEL)
    b.align_to(below, lv.ALIGN.OUT_BOTTOM_MID, 0, 24)
    return b


def label(parent, text="", font=None, color=None):
    lbl = lv.label(parent)
    lbl.set_text(text)
    if font is not None:
        lbl.set_style_text_font(font, 0)
    if color is not None:
        lbl.set_style_text_color(color, 0)
    return lbl


def compact(scope):
    """Whether *scope*'s area is small (under 480 by 320) or on a round
    screen, where an app stacks its text in one column, in smaller fonts."""
    w, h = scope.size
    if w < 480 or h < 320:
        return True
    from applibs.app.shell import is_round

    return is_round()


def column(scope, y=0, h=None, scroll=False):
    """A bare area across *scope*'s area, from *y* down *h* pixels (to the
    bottom by default), that stacks what is put in it top to bottom.

    Put text in it with `line`. It keeps a margin that suits the screen: 40
    pixels on a large one, 8 on a small one, and on a round one enough that
    the text stays inside the circle, centred. With *scroll*, what doesn't
    fit can be scrolled into view.
    """
    w, full = scope.size
    if h is None:
        h = full - y
    col = plain(lv.obj(scope.root))
    col.set_pos(0, y)
    col.set_size(w, h)
    col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    if scroll:
        col.add_flag(lv.obj.FLAG.SCROLLABLE)
    small_area = compact(scope)
    side = top = 8 if small_area else 40
    from applibs.app.shell import is_round

    if is_round():
        side = w // 7  # a sixth of the way in at the sides keeps lines off the rim
        top = max(top, CAP_BOTTOM + 4 - y)
        col.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    col.set_style_pad_left(side, 0)
    col.set_style_pad_right(side, 0)
    col.set_style_pad_top(max(0, top), 0)
    col.set_style_pad_row(4 if small_area else 16, 0)
    return col


def line(col, text="", font=None, color=None):
    """A label in *col* (from `column`) as wide as it, wrapping its text."""
    lbl = label(col, text, font, color)
    lbl.set_width(lv.pct(100))
    from applibs.app.shell import is_round

    if is_round():
        lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    return lbl


def button(parent, text, cb, w=None, h=None, font=None, color=None):
    """A button that calls ``cb()`` when tapped. Returns ``(button, label)``."""
    b = lv.button(parent)
    if w:
        b.set_width(w)
    if h:
        b.set_height(h)
    if color is not None:
        b.set_style_bg_color(color, 0)
    b.set_style_radius(14, 0)
    lbl = lv.label(b)
    lbl.set_text(text)
    if color is not None:
        lbl.set_style_text_color(ink(color), 0)
    lbl.set_style_text_font(font or globals()["font"], 0)
    lbl.center()

    def clicked(e):
        cb()

    b.add_event_cb(clicked, lv.EVENT.CLICKED, None)
    return b, lbl


def hold_button(parent, text, on_change, w=None, h=None, font=None, color=None):
    """A button that is held, not tapped: ``on_change(True)`` when a finger,
    the mouse or a knob presses it and ``on_change(False)`` when it lets go,
    as a walkie-talkie's talk button. A knob reaches it as it reaches any
    button. Returns ``(button, label)``."""
    b, lbl = button(parent, text, lambda: None, w=w, h=h, font=font, color=color)

    def edge(on):
        def cb(_e):
            on_change(on)

        return cb

    b.add_event_cb(edge(True), lv.EVENT.PRESSED, None)
    b.add_event_cb(edge(False), lv.EVENT.RELEASED, None)
    b.add_event_cb(edge(False), lv.EVENT.PRESS_LOST, None)
    return b, lbl


def at_bottom(scope, obj):
    """Put *obj*, a button, at the bottom of *scope*'s area: in the right-hand
    corner on a large screen, in the middle on a small one, and higher up on
    a round one so its corners stay inside the circle. Returns the y of its
    top, where what goes above it should stop."""
    from applibs.app.shell import is_round

    if is_round():
        obj.align(lv.ALIGN.BOTTOM_MID, 0, -(scope.size[0] // 8))
    elif compact(scope):
        obj.align(lv.ALIGN.BOTTOM_MID, 0, -8)
    else:
        obj.align(lv.ALIGN.BOTTOM_RIGHT, -16, -16)
    obj.update_layout()
    return obj.get_y()


def box(parent, x, y, w, h, color=None):
    """A plain rectangle (a card or a panel) at a fixed place."""
    o = lv.obj(parent)
    o.set_pos(x, y)
    o.set_size(w, h)
    o.set_style_bg_color(color or PANEL, 0)
    o.set_style_border_width(0, 0)
    o.set_style_radius(14, 0)
    o.set_style_pad_all(10, 0)
    o.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return o


def frame(parent, x, y, w, h):
    """A thin border round a picture drawn straight into the framebuffer."""
    f = lv.obj(parent)
    f.remove_style_all()
    f.set_pos(x - 2, y - 2)
    f.set_size(w + 4, h + 4)
    f.set_style_border_width(2, 0)
    f.set_style_border_color(PANEL, 0)
    return f


def rgb565_image(img, pixels, w, h, keep):
    """Show *pixels* (RGB565, *w* x *h*) in LVGL image *img*. LVGL keeps a
    pointer, not a reference: *keep* is a dict that holds the buffer for
    as long as it shows."""
    dsc = lv.image_dsc_t()
    dsc.header.magic = lv.IMAGE_HEADER_MAGIC
    dsc.header.cf = lv.COLOR_FORMAT.RGB565
    dsc.header.w = w
    dsc.header.h = h
    dsc.header.stride = w * 2
    dsc.data_size = len(pixels)
    dsc.data = pixels
    keep[id(img)] = (dsc, pixels)
    img.set_src(dsc)


def decode_jpeg(data, max_w, max_h=None):
    """``(pixels, w, h)``: JPEG *data* decoded to RGB565 on the P4's
    decoder, scaled down by halves until it fits *max_w* x *max_h*."""
    import jpegio

    if max_h is None:
        max_h = max_w
    dec = jpegio.JpegDecoder()
    w, h = dec.open(data)
    scale = 0
    while ((w >> scale) > max_w or (h >> scale) > max_h) and scale < 3:
        scale += 1
    w, h = w >> scale, h >> scale
    px = bytearray(w * h * 2)
    dec.decode(px, scale)
    return px, w, h
