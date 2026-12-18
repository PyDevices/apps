# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The screen: a pedal board over the engine, laid out to whatever size the
app is given.

Across the top, the source and the boards. Under it, up to four pedals, each
drawn from its style (`styles`) with its first knobs, a light and a
footswitch. Tap a pedal to edit it below: every knob, built from the pedal's
own descriptions, and its patches. Tap an empty slot to add a pedal.
"""

import lvgl as lv
from applibs.ui import look as kit

from . import effects, styles
from .engine import MAX_PEDALS
from .meter import STEPS

BG = 0x15171A
PANEL = 0x1F2226
LINE = 0x33373D
TEXT = 0xE8E6E1
MUTED = 0x8C9096
ACCENT = 0xF2A33A      # amber, like a pedal's LED
GOOD = 0x63C27A
CLIP = 0xE5484D        # the clip light

NARROW = 600           # below this width, the smaller knobs and buttons
SWITCH = 0xC8CCD0      # a footswitch's chrome
LED_OFF = 0x2A1A1A


def bare(parent):
    """An object with no look of its own that doesn't scroll."""
    o = lv.obj(parent)
    o.set_style_bg_opa(0, 0)
    o.set_style_border_width(0, 0)
    o.set_style_pad_all(0, 0)
    o.set_style_radius(0, 0)
    o.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return o


def dot(parent, size, colour):
    d = lv.obj(parent)
    d.set_size(size, size)
    d.set_style_radius(lv.RADIUS_CIRCLE, 0)
    d.set_style_bg_color(c(colour), 0)
    d.set_style_bg_opa(255, 0)
    d.set_style_border_width(0, 0)
    d.set_style_pad_all(0, 0)
    d.remove_flag(lv.obj.FLAG.SCROLLABLE)
    d.remove_flag(lv.obj.FLAG.CLICKABLE)
    return d


def _luma(rgb):
    return (((rgb >> 16) & 255) * 3 + ((rgb >> 8) & 255) * 6 + (rgb & 255)) / 2550


def accent_of(style):
    """The colour a pedal's knobs and name light up in the editor: its body,
    unless the body is grey, or too dark or pale to read against the panel,
    and then its LED."""
    body = style["body"]
    parts = ((body >> 16) & 255, (body >> 8) & 255, body & 255)
    coloured = max(parts) - min(parts) >= 60
    return body if coloured and 0.2 < _luma(body) < 0.8 else style["led"]


def c(hex_):
    return lv.color_hex(hex_)


def label(parent, text, colour=TEXT, font=None):
    lb = lv.label(parent)
    lb.set_text(text)
    lb.set_style_text_color(c(colour), 0)
    lb.set_style_text_font(font or kit.small, 0)
    return lb


def flow(parent, wrap=True):
    """A row that wraps, its children centred on the line."""
    parent.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP if wrap else lv.FLEX_FLOW.ROW)
    parent.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    parent.set_style_pad_column(10, 0)
    parent.set_style_pad_row(8, 0)


def panel(parent):
    p = lv.obj(parent)
    p.set_width(lv.pct(100))
    p.set_height(lv.SIZE_CONTENT)
    p.set_style_bg_color(c(PANEL), 0)
    p.set_style_border_width(0, 0)
    p.set_style_radius(10, 0)
    p.set_style_pad_all(10, 0)
    p.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return p


def button(parent, text, h, on_click, checkable=False):
    """A button of the strip's look; *on_click* takes no arguments."""
    b = lv.button(parent)
    b.set_size(lv.SIZE_CONTENT, h)
    b.set_style_bg_color(c(LINE), 0)
    b.set_style_bg_color(c(ACCENT), lv.STATE.CHECKED)
    b.set_style_radius(8, 0)
    b.set_style_shadow_width(0, 0)
    if checkable:
        b.add_flag(lv.obj.FLAG.CHECKABLE)
    lb = label(b, text)
    lb.center()
    b.add_event_cb(lambda e: on_click(), lv.EVENT.CLICKED, None)
    return b, lb


def dropdown(parent, options, on_pick, list_height):
    dd = lv.dropdown(parent)
    dd.set_flex_grow(1)
    dd.set_style_min_width(140, 0)
    dd.set_options("\n".join(options))
    dd.set_style_bg_color(c(BG), 0)
    dd.set_style_text_color(c(TEXT), 0)
    dd.set_style_text_font(kit.small, 0)
    dd.set_style_border_color(c(LINE), 0)
    lst = dd.get_list()
    lst.set_style_bg_color(c(BG), 0)
    lst.set_style_text_color(c(TEXT), 0)
    lst.set_style_text_font(kit.small, 0)
    lst.set_style_max_height(list_height, 0)
    dd.add_event_cb(lambda e: on_pick(dd.get_selected()),
                    lv.EVENT.VALUE_CHANGED, None)
    return dd


def set_checked(obj, on):
    if on:
        obj.add_state(lv.STATE.CHECKED)
    else:
        obj.remove_state(lv.STATE.CHECKED)


def show(obj, on):
    if on:
        obj.remove_flag(lv.obj.FLAG.HIDDEN)
    else:
        obj.add_flag(lv.obj.FLAG.HIDDEN)


class Knob:
    """Drag up or down to turn it; double-click puts it back to the patch's
    value. It turns on the 0 to 127 scale and shows what the step stands for
    in the effect's own units."""

    def __init__(self, parent, desc, size, on_change, text, colour=ACCENT):
        self.desc = desc
        self.on_change = on_change
        self.text = text
        self.root = lv.obj(parent)
        self.root.set_size(size + 24, size + 26)
        self.root.set_style_bg_opa(0, 0)
        self.root.set_style_border_width(0, 0)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.root.add_flag(lv.obj.FLAG.CLICKABLE)
        # A drag turns the knob; it doesn't scroll the grid behind it.
        self.root.remove_flag(lv.obj.FLAG.SCROLL_CHAIN_VER)
        self.arc = lv.arc(self.root)
        self.arc.set_size(size, size)
        self.arc.align(lv.ALIGN.TOP_MID, 0, 0)
        self.arc.set_range(0, 127)
        self.arc.set_bg_angles(135, 45)
        if desc["mode"] == "BIPOLAR":
            self.arc.set_mode(lv.arc.MODE.SYMMETRICAL)
        self.arc.remove_flag(lv.obj.FLAG.CLICKABLE)
        self.arc.set_style_arc_width(7, lv.PART.MAIN)
        self.arc.set_style_arc_width(7, lv.PART.INDICATOR)
        self.arc.set_style_arc_color(c(LINE), lv.PART.MAIN)
        self.arc.set_style_arc_color(c(colour), lv.PART.INDICATOR)
        self.arc.set_style_bg_color(c(TEXT), lv.PART.KNOB)
        self.arc.set_style_pad_all(3, lv.PART.KNOB)
        self.arc.set_style_pad_all(5, lv.PART.MAIN)
        self.value = label(self.arc, "", TEXT)
        self.value.center()
        self.name = label(self.root, desc["label"], MUTED)
        self.name.set_width(size + 24)
        self.name.set_long_mode(lv.label.LONG_MODE.DOTS)
        self.name.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.name.align(lv.ALIGN.BOTTOM_MID, 0, 0)
        self._drag = None
        self.root.add_event_cb(lambda e: self._pressed(), lv.EVENT.PRESSED, None)
        self.root.add_event_cb(lambda e: self._pressing(), lv.EVENT.PRESSING, None)
        self.root.add_event_cb(lambda e: self._released(), lv.EVENT.RELEASED, None)
        self.root.add_event_cb(lambda e: self.reset(), lv.EVENT.DOUBLE_CLICKED, None)

    def _y(self):
        pt = lv.point_t()
        lv.indev_active().get_point(pt)
        return pt.y

    def _pressed(self):
        self._drag = (self._y(), self.arc.get_value())

    def _pressing(self):
        if self._drag is None:
            return
        y0, v0 = self._drag
        v = max(0, min(127, v0 + (y0 - self._y()) // 2))
        if v != self.arc.get_value():
            self.turn(v)

    def _released(self):
        self._drag = None

    def show(self, value):
        self.arc.set_value(int(round(value)))
        self.value.set_text(self.text(self.desc["key"]))

    def turn(self, value):
        """Turn it as a hand would: the effect and the screen both follow."""
        self.on_change(self.desc["key"], value)
        self.show(value)

    def reset(self):
        self.turn(self.desc["default"])


class Switch:
    """A knob that is on or off, as a button."""

    def __init__(self, parent, desc, h, on_change, colour):
        self.desc = desc
        self.on_change = on_change
        self.btn, _ = button(parent, desc["label"], h, self._clicked, checkable=True)
        self.btn.set_style_bg_color(c(colour), lv.STATE.CHECKED)

    def _clicked(self):
        self.on_change(self.desc["key"], 127 if self.btn.has_state(lv.STATE.CHECKED) else 0)

    def show(self, value):
        set_checked(self.btn, value >= 64)

    def turn(self, value):
        self.on_change(self.desc["key"], value)
        self.show(value)

    def reset(self):
        self.turn(self.desc["default"])


class PedalView:
    """One slot on the board: a pedal drawn in its style, or an empty space
    to add one. Tap it to select it; tap its footswitch to switch it."""

    def __init__(self, parent, index, on_select, on_switch):
        self.index = index
        self.on_select = on_select
        self.on_switch = on_switch
        self.root = lv.obj(parent)
        self.root.set_height(lv.pct(100))
        self.root.set_width(0)
        self.root.set_flex_grow(1)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.root.add_flag(lv.obj.FLAG.CLICKABLE)
        self.root.add_event_cb(lambda e: self.on_select(self.index), lv.EVENT.CLICKED, None)
        self.pedal = None
        self.minis = []
        self.selected = False

    def _clear(self):
        self.root.clean()
        self.minis = []
        self.led = None

    def show_empty(self, live):
        """An empty slot: *live* when it's the one a new pedal goes in."""
        self._clear()
        self.pedal = None
        r = self.root
        r.set_style_bg_color(c(PANEL), 0)
        r.set_style_bg_opa(255, 0)
        r.set_style_radius(10, 0)
        r.set_style_border_width(2, 0)
        r.set_style_border_color(c(ACCENT if self.selected else LINE), 0)
        lb = label(r, (lv.SYMBOL.PLUS + "  Add") if live else "", MUTED)
        lb.center()
        r.set_style_opa(255 if live else 120, 0)

    def show_pedal(self, pedal, size):
        """Draw *pedal* in its style; *size* is the screen's knob size."""
        self._clear()
        self.pedal = pedal
        st = styles.style(pedal.name, effects.category(pedal.name))
        self.style = st
        r = self.root
        r.set_style_opa(255, 0)
        shape = st["shape"]
        r.set_style_bg_color(c(st["body"]), 0)
        r.set_style_bg_opa(255, 0)
        r.set_style_radius({"round": 40, "pedal": 10, "wide": 8, "sliders": 8,
                            "panel": 4, "rack": 2}.get(shape, 10), 0)
        r.set_style_border_width(3 if self.selected else 1, 0)
        r.set_style_border_color(c(ACCENT if self.selected else st["trim"]), 0)
        r.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        r.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        r.set_style_pad_ver(6, 0)
        r.set_style_pad_hor(4, 0)
        r.set_style_pad_row(2, 0)
        mini = max(16, min(28, size // 3))

        # The knobs come first on a pedal, as on most floor boxes; a front
        # panel puts its name on a band across the top instead.
        title_on_band = shape in ("panel", "rack")
        if title_on_band:
            band = bare(r)
            band.set_width(lv.pct(100))
            band.set_height(lv.SIZE_CONTENT)
            band.set_style_bg_color(c(st["trim"]), 0)
            band.set_style_bg_opa(255, 0)
            band.set_style_radius(3, 0)
            band.set_style_pad_ver(2, 0)
            if shape == "rack":
                band.set_style_border_width(0, 0)
            self._title(band, st, pedal, c_text=st["body"] if shape == "panel" else st["text"])

        knobs = bare(r)
        knobs.set_size(lv.pct(100), lv.SIZE_CONTENT)
        knobs.set_flex_flow(lv.FLEX_FLOW.ROW)
        knobs.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        if shape == "sliders":
            knobs.set_style_bg_color(c(st["trim"]), 0)
            knobs.set_style_bg_opa(255, 0)
            knobs.set_style_pad_ver(3, 0)
            knobs.set_style_radius(3, 0)
            for d in pedal.parameters()[:7]:
                b = lv.bar(knobs)
                b.set_size(4, mini + 8)
                b.set_range(0, 127)
                b.set_style_bg_color(c(LINE), lv.PART.MAIN)
                b.set_style_bg_color(c(st["knob"]), lv.PART.INDICATOR)
                b.remove_flag(lv.obj.FLAG.CLICKABLE)
                self.minis.append((b, d["key"], True))
        else:
            heads = [d for d in pedal.parameters() if d["mode"] != "TOGGLE"][:3]
            for d in heads:
                a = lv.arc(knobs)
                a.set_size(mini, mini)
                a.set_range(0, 127)
                a.set_bg_angles(135, 45)
                a.remove_flag(lv.obj.FLAG.CLICKABLE)
                a.set_style_bg_color(c(st["knob"]), 0)
                a.set_style_bg_opa(255, 0)
                a.set_style_radius(lv.RADIUS_CIRCLE, 0)
                # The cap is the arc's background; its pointer is the arc's
                # knob, a dot of the pointer colour riding the rim.
                a.set_style_arc_width(3, lv.PART.MAIN)
                a.set_style_arc_width(3, lv.PART.INDICATOR)
                a.set_style_arc_opa(0, lv.PART.MAIN)
                a.set_style_arc_opa(0, lv.PART.INDICATOR)
                a.set_style_pad_all(2, lv.PART.MAIN)
                a.set_style_bg_color(c(st["pointer"]), lv.PART.KNOB)
                a.set_style_bg_opa(255, lv.PART.KNOB)
                a.set_style_pad_all(1, lv.PART.KNOB)
                a.set_style_border_width(1, 0)
                a.set_style_border_color(c(st["trim"]), 0)
                self.minis.append((a, d["key"], False))

        if not title_on_band:
            self._title(r, st, pedal)

        foot = bare(r)
        foot.set_size(lv.pct(100), lv.SIZE_CONTENT)
        foot.set_flex_flow(lv.FLEX_FLOW.ROW)
        foot.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        foot.set_style_pad_column(8, 0)
        self.led = dot(foot, 9, LED_OFF)
        sw = lv.obj(foot)
        sz = max(22, min(34, size // 2 - 6))
        sw.set_size(sz, sz)
        sw.set_style_radius(lv.RADIUS_CIRCLE, 0)
        sw.set_style_bg_color(c(SWITCH), 0)
        sw.set_style_bg_grad_color(c(0x70767C), 0)
        sw.set_style_bg_grad_dir(lv.GRAD_DIR.VER, 0)
        sw.set_style_border_width(2, 0)
        sw.set_style_border_color(c(0x50565C), 0)
        sw.set_style_bg_color(c(0x90969C), lv.STATE.PRESSED)
        sw.remove_flag(lv.obj.FLAG.SCROLLABLE)
        sw.add_flag(lv.obj.FLAG.CLICKABLE)
        sw.add_event_cb(lambda e: self.on_switch(self.index), lv.EVENT.CLICKED, None)
        self.switch = sw
        self.refresh()

    def _title(self, parent, st, pedal, c_text=None):
        t = label(parent, pedal.title.upper() if st["weight"] == "bold" else pedal.title,
                  c_text if c_text is not None else st["text"],
                  kit.small)
        t.set_width(lv.pct(100))
        t.set_long_mode(lv.label.LONG_MODE.DOTS)
        t.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        if st["weight"] == "bold":
            t.set_style_text_letter_space(1, 0)
        return t

    def refresh(self):
        """Show the pedal's knobs and whether it's on."""
        p = self.pedal
        if p is None:
            return
        for w, key, is_bar in self.minis:
            v = int(round(p.get(key)))
            if is_bar:
                w.set_value(v, False)
            else:
                w.set_value(v)
        if self.led is not None:
            self.led.set_style_bg_color(c(self.style["led"] if p.on else LED_OFF), 0)
            self.led.set_style_shadow_width(10 if p.on else 0, 0)
            self.led.set_style_shadow_color(c(self.style["led"]), 0)

    def select(self, on):
        self.selected = on
        if self.pedal is not None:
            self.root.set_style_border_width(3 if on else 1, 0)
            self.root.set_style_border_color(c(ACCENT if on else self.style["trim"]), 0)
        else:
            self.root.set_style_border_color(c(ACCENT if on else LINE), 0)


class Screen:
    def __init__(self, app, scope):
        self.app = app
        self.status_label = kit.status(scope)   # first: on a narrow screen its row takes room from scope.size
        W, H = scope.size
        self.W = W
        narrow = W < NARROW
        self.knob_size = 56 if narrow else 72
        self.btn_h = 34 if narrow else 38
        self.list_h = H * 2 // 3
        self.knobs = {}
        scr = scope.root
        scr.set_style_bg_color(c(BG), 0)
        scr.set_style_bg_opa(255, 0)
        scr.set_style_pad_all(6, 0)
        scr.set_style_pad_row(6, 0)
        scr.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self.scr = scr
        self._source()
        self._board(max(100, min(170, H * 27 // 100)))
        self._editor()
        self._footer()

    # -- the clip or the live input, and the boards ----------------------------

    def _source(self):
        p = panel(self.scr)
        p.set_style_pad_all(6, 0)
        flow(p)
        self.live_btn, _ = button(
            p, "Live", self.btn_h,
            lambda: self.app.set_live(self.live_btn.has_state(lv.STATE.CHECKED)),
            checkable=True)
        # In a browser Live is the only input, so there's nothing to switch.
        show(self.live_btn, self.app.can_go_live and not self.app.browser)
        names = self.app.clip_names() or ["(no clips found)"]
        self.clip_dd = dropdown(p, names, self.app.pick_clip, self.list_h)
        # It takes what the row has left over, so a long clip name doesn't push
        # the buttons after it onto a second row.
        self.clip_dd.set_width(100)
        self.clip_dd.set_style_min_width(100, 0)
        self.play_btn, self.play_text = button(p, lv.SYMBOL.PLAY + "  Play", self.btn_h,
                                               self.app.toggle_play)
        self.loop_btn, _ = button(p, lv.SYMBOL.LOOP, self.btn_h,
                                  lambda: self.app.set_loop(self.loop_btn.has_state(lv.STATE.CHECKED)),
                                  checkable=True)
        self.pos_label = label(p, "", MUTED)
        self.pos_label.set_width(84)  # the same width playing or stopped
        self.live_box = lv.obj(p)
        self.live_box.set_flex_grow(1)
        # Never narrower than a line of text: on a small screen it wraps to
        # a row of its own instead.
        self.live_box.set_style_min_width(min(220, self.W - 24), 0)
        self.live_box.set_height(lv.SIZE_CONTENT)
        self.live_box.set_style_bg_opa(0, 0)
        self.live_box.set_style_border_width(0, 0)
        self.live_box.set_style_pad_all(0, 0)
        self.live_box.set_style_pad_row(0, 0)
        self.live_box.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self.live_box.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.live_route = label(self.live_box, "", TEXT)
        self.live_clock = label(self.live_box, "", MUTED)
        self.lat_value = label(self.live_box, "", ACCENT)
        for lb in (self.live_route, self.live_clock, self.lat_value):
            lb.set_width(lv.pct(100))
            # One line each, ending in dots, so the pedals keep their room.
            lb.set_height(lb.get_style_text_font(0).line_height)
            lb.set_long_mode(lv.label.LONG_MODE.DOTS)
        show(self.live_box, False)
        self.board_dd = dropdown(p, ["Boards"], self._board_picked, self.list_h)
        self.board_dd.set_flex_grow(0)
        self.board_dd.set_width(116)
        self.board_dd.set_style_min_width(116, 0)
        self.save_btn, _ = button(p, lv.SYMBOL.SAVE, self.btn_h, self._ask_name)
        self.midi_btn, self.midi_text = button(
            p, "MIDI", self.btn_h,
            lambda: self.app.learn_switches(self.midi_btn.has_state(lv.STATE.CHECKED)),
            checkable=True)
        # The name a board is saved under, typed on any keyboard.
        self.name_row = panel(self.scr)
        self.name_row.set_style_pad_all(6, 0)
        flow(self.name_row, wrap=False)
        label(self.name_row, "Save as", MUTED)
        self.name_field = lv.textarea(self.name_row)
        self.name_field.set_one_line(True)
        self.name_field.set_flex_grow(1)
        self.name_field.set_style_text_font(kit.small, 0)
        self.name_field.add_event_cb(lambda e: self._save_named(), lv.EVENT.READY, None)
        try:
            from applibs.app import keys

            keys.attach(self.name_field)
        except ImportError:
            pass
        button(self.name_row, "Save", self.btn_h, self._save_named)
        button(self.name_row, "Cancel", self.btn_h, lambda: show(self.name_row, False))
        show(self.name_row, False)

    def show_midi(self, names, learned, learning):
        """The MIDI button: lit while it learns, and what the controller is."""
        set_checked(self.midi_btn, learning)
        if learning:
            self.midi_text.set_text("Learning")
        elif names:
            self.midi_text.set_text("MIDI %d/4" % learned)
        else:
            self.midi_text.set_text("No MIDI")

    def show_boards(self, names):
        """The boards menu: its title, then *names*."""
        self._board_names = names
        self.board_dd.set_options("\n".join(["Boards"] + names))
        self.board_dd.set_selected(0)

    def _board_picked(self, index):
        self.board_dd.set_selected(0)
        if index > 0:
            self.app.load_board(index - 1)

    def _ask_name(self):
        self.name_field.set_text(self.app.board_name or "")
        show(self.name_row, True)

    def _save_named(self):
        name = self.name_field.get_text().strip()
        if not name:
            return
        show(self.name_row, False)
        try:
            from applibs.app import keys

            keys.hide()
        except ImportError:
            pass
        self.app.save_board(name)

    def _clip_controls(self, on):
        for o in (self.clip_dd, self.play_btn, self.loop_btn, self.pos_label):
            show(o, on)
        show(self.live_box, not on)

    def show_live_button(self, on):
        set_checked(self.live_btn, on)

    def show_live(self, route, clock):
        """Where a live input comes from and goes, and whether the two ends
        share a clock."""
        self._clip_controls(False)
        self.show_live_button(True)
        self.live_route.set_text(route)
        self.live_clock.set_text(clock)
        self._clock_text = clock
        self.lat_value.set_text("")

    def show_clips(self):
        self._clip_controls(True)
        self.show_live_button(False)

    def show_latency(self, total, held, periods, extra=""):
        """The latency figure: the software hold plus the device periods.
        What the system's engine and the converters add beyond that isn't in
        it, and the note says so."""
        self.lat_value.set_text("%.0f ms: held %.0f + device periods %.0f; the system adds more"
                                % (total, held, periods))
        if extra:
            self.live_clock.set_text(self._clock_text + extra)

    def show_playing(self, on):
        txt = (lv.SYMBOL.STOP + "  Stop") if on else (lv.SYMBOL.PLAY + "  Play")
        self.play_text.set_text(txt)
        set_checked(self.play_btn, on)

    def show_loop(self, on):
        set_checked(self.loop_btn, on)

    def show_position(self, text):
        self.pos_label.set_text(text)

    # -- the board -------------------------------------------------------------

    def _board(self, h):
        row = bare(self.scr)
        row.set_size(lv.pct(100), h)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_style_pad_column(8, 0)
        self.slots = [PedalView(row, i, self.app.select, self.app.toggle)
                      for i in range(MAX_PEDALS)]

    def show_board(self, pedals, selected):
        """Draw the board: *pedals* in their slots, the rest empty, and
        *selected* outlined."""
        for i, v in enumerate(self.slots):
            v.selected = i == selected
            if i < len(pedals):
                v.show_pedal(pedals[i], self.knob_size)
            else:
                v.show_empty(i == len(pedals))

    def show_pedal_state(self, index):
        """The pedal at *index* switched or turned: its light and knobs."""
        if 0 <= index < len(self.slots):
            self.slots[index].refresh()

    # -- the editor ------------------------------------------------------------

    def _editor(self):
        p = panel(self.scr)
        p.set_height(0)
        p.set_flex_grow(1)
        p.set_style_pad_all(8, 0)
        p.set_style_min_height(self.btn_h + self.knob_size + 50, 0)
        p.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        p.set_style_pad_row(6, 0)
        self.editor = p
        head = bare(p)
        head.set_size(lv.pct(100), lv.SIZE_CONTENT)
        flow(head, wrap=False)
        self.ed_title = label(head, "", TEXT, kit.font)
        self.patch_dd = dropdown(head, [""], self.app.set_patch, self.list_h)
        self.left_btn, _ = button(head, lv.SYMBOL.LEFT, self.btn_h, lambda: self.app.move_selected(-1))
        self.right_btn, _ = button(head, lv.SYMBOL.RIGHT, self.btn_h, lambda: self.app.move_selected(1))
        self.change_btn, _ = button(head, "Change", self.btn_h, self.app.change_selected)
        self.remove_btn, _ = button(head, lv.SYMBOL.CLOSE, self.btn_h, self.app.remove_selected)
        self.all_btn, _ = button(
            head, "Show all", self.btn_h,
            lambda: self.app.set_show_all(self.all_btn.has_state(lv.STATE.CHECKED)),
            checkable=True)
        self.load_label = label(head, "", MUTED)
        self.ed_head = head
        grid = bare(p)
        grid.set_width(lv.pct(100))
        grid.set_height(0)
        grid.set_flex_grow(1)
        grid.add_flag(lv.obj.FLAG.SCROLLABLE)
        grid.set_style_pad_column(8, 0)
        grid.set_style_pad_row(6, 0)
        grid.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
        self.grid = grid

    def _pedal_controls(self, on):
        for o in (self.patch_dd, self.left_btn, self.right_btn, self.change_btn,
                  self.remove_btn, self.load_label):
            show(o, on)
        show(self.all_btn, not on)

    def show_editor(self, pedal):
        """Every knob of *pedal*, and its patches."""
        st = styles.style(pedal.name, effects.category(pedal.name))
        colour = accent_of(st)
        self._pedal_controls(True)
        self.ed_title.set_text(pedal.title)
        self.ed_title.set_style_text_color(c(colour), 0)
        if pedal.patch_names:
            show(self.patch_dd, True)
            self.patch_dd.set_options("\n".join(pedal.patch_names))
            self.patch_dd.set_selected(pedal.patch or 0)
        else:
            show(self.patch_dd, False)
        self.grid.clean()
        self.grid.scroll_to_y(0, False)
        self.grid.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.START)
        self.knobs = {}
        for d in pedal.parameters():
            if d["mode"] == "TOGGLE":
                k = Switch(self.grid, d, self.btn_h, self.app.turn, colour)
            else:
                k = Knob(self.grid, d, self.knob_size, self.app.turn, pedal.text, colour)
            k.show(pedal.get(d["key"]))
            self.knobs[d["label"]] = k
        self.show_load(pedal)

    def show_knobs(self, pedal):
        """Every knob of *pedal* where it now stands: after a patch."""
        for d in pedal.parameters():
            k = self.knobs.get(d["label"])
            if k is not None:
                k.show(pedal.get(d["key"]))
        if pedal.patch is not None and pedal.patch_names:
            self.patch_dd.set_selected(pedal.patch)

    def show_load(self, pedal):
        if pedal.load is None:
            self.load_label.set_text("")
        else:
            self.load_label.set_text("%d%% of real time" % int(pedal.load * 100 + 0.5))

    def show_picker(self, groups, show_all, replacing):
        """The pedals to choose from: *groups* is (group, [names]) pairs."""
        self._pedal_controls(False)
        self.ed_title.set_text("Change the pedal" if replacing else "Add a pedal")
        self.ed_title.set_style_text_color(c(TEXT), 0)
        set_checked(self.all_btn, show_all)
        self.grid.clean()
        self.grid.scroll_to_y(0, False)
        self.grid.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.START)
        self.knobs = {}
        for group, names in groups:
            head = label(self.grid, group.upper(), MUTED, kit.tiny)
            head.set_width(lv.pct(100))
            for name in names:
                st = styles.style(name, effects.category(name))
                b = lv.button(self.grid)
                b.set_size(lv.SIZE_CONTENT, self.btn_h)
                b.set_style_bg_color(c(st["body"]), 0)
                b.set_style_border_width(1, 0)
                b.set_style_border_color(c(st["trim"]), 0)
                b.set_style_radius(6, 0)
                b.set_style_shadow_width(0, 0)
                lb = label(b, effects.display_name(name), st["text"])
                lb.center()
                b.add_event_cb(lambda e, n=name: self.app.add_pedal(n), lv.EVENT.CLICKED, None)

    # -- master ----------------------------------------------------------------

    def _footer(self):
        p = panel(self.scr)
        p.set_style_pad_all(6, 0)
        flow(p)
        self._meter(p)
        label(p, "MASTER", MUTED)
        s = lv.slider(p)
        s.set_flex_grow(1)
        s.set_style_min_width(100, 0)
        s.set_range(0, 100)
        s.set_style_bg_color(c(LINE), lv.PART.MAIN)
        s.set_style_bg_color(c(ACCENT), lv.PART.INDICATOR)
        s.set_style_bg_color(c(TEXT), lv.PART.KNOB)
        self.master = s
        self.master_label = label(p, "", TEXT)
        s.add_event_cb(lambda e: self.app.set_master(s.get_value() / 100),
                       lv.EVENT.VALUE_CHANGED, None)
        self.chain_label = label(p, "", MUTED)
        self.out_label = label(p, "", MUTED)

    def _meter(self, parent):
        """The level before the master, and a light for a clip."""
        label(parent, "LEVEL", MUTED)
        bar = lv.bar(parent)
        bar.set_size(self.knob_size + 36, 10)
        bar.set_range(0, STEPS)
        bar.set_style_radius(3, lv.PART.MAIN)
        bar.set_style_radius(3, lv.PART.INDICATOR)
        bar.set_style_bg_color(c(LINE), lv.PART.MAIN)
        bar.set_style_bg_opa(255, lv.PART.MAIN)
        bar.set_style_bg_color(c(GOOD), lv.PART.INDICATOR)
        self.level_bar = bar
        light = lv.obj(parent)
        light.set_size(lv.SIZE_CONTENT, lv.SIZE_CONTENT)
        light.set_style_bg_color(c(LINE), 0)
        light.set_style_bg_color(c(CLIP), lv.STATE.CHECKED)
        light.set_style_border_width(0, 0)
        light.set_style_radius(4, 0)
        light.set_style_pad_hor(6, 0)
        light.set_style_pad_ver(2, 0)
        light.remove_flag(lv.obj.FLAG.SCROLLABLE)
        light.remove_flag(lv.obj.FLAG.CLICKABLE)
        self.clip_text = label(light, "CLIP", MUTED)
        self.clip_light = light

    def show_level(self, steps, clip):
        """The bar's lit steps, 0 to ``meter.STEPS``, and the clip light."""
        self.level_bar.set_value(steps, False)
        set_checked(self.clip_light, clip)
        self.clip_text.set_style_text_color(c(TEXT if clip else MUTED), 0)

    def show_master(self, level):
        self.master.set_value(int(round(level * 100)), False)
        self.master_label.set_text("%d%%" % int(round(level * 100)))

    def show_chain_load(self, load, behind=None):
        """What the pedals that are on take together, and, when the pump has
        measured it falling behind, how far."""
        if behind is not None:
            self.chain_label.set_text("Behind: %d%% of real time" % int(behind * 100))
            self.chain_label.set_style_text_color(c(CLIP), 0)
        elif load is None:
            self.chain_label.set_text("")
        else:
            self.chain_label.set_text("Pedals %d%%" % int(load * 100 + 0.5))
            self.chain_label.set_style_text_color(c(CLIP if load > 0.9 else MUTED), 0)

    def show_status(self, text, good=False):
        self.status_label.set_text(text)
        self.status_label.set_style_text_color(c(GOOD if good else MUTED), 0)
