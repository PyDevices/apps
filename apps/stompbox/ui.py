# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The screen: one pedal, drawn large in the style of the kind of pedal it
models, over the engine, laid out to whatever size the app is given.

The pedal's knobs sit on its face and turn by dragging; the footswitch under
them puts the effect in or out of the signal path. Across the top, the
effect's name, its patches and the buttons for choosing another effect and
for the MIDI switch. Along the bottom, the level meter and Master.
"""

import lvgl as lv
from applibs.ui import look as kit

from . import effects, styles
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


def c(hex_):
    return lv.color_hex(hex_)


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
    """The colour the effect's name lights up in on the dark header: its body,
    unless the body is grey, or too dark or pale to read there, and then its
    LED."""
    body = style["body"]
    parts = ((body >> 16) & 255, (body >> 8) & 255, body & 255)
    coloured = max(parts) - min(parts) >= 60
    return body if coloured and 0.2 < _luma(body) < 0.8 else style["led"]


def label(parent, text, colour=TEXT, font=None):
    lb = lv.label(parent)
    lb.set_text(text)
    lb.set_style_text_color(c(colour), 0)
    lb.set_style_text_font(font or kit.small, 0)
    return lb


def line(parent, text, colour=TEXT):
    """A line of small print as wide as its row; a long one ends in dots."""
    lb = label(parent, text, colour)
    lb.set_width(lv.pct(100))
    lb.set_long_mode(lv.label.LONG_MODE.DOTS)
    lb.set_height(kit.small.line_height)  # dots, never a second line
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
    """A knob on the pedal's face, in the pedal's colours. Drag up or down to
    turn it; double-click puts it back to the patch's value. It turns on the
    0 to 127 scale and shows what the step stands for in the effect's own
    units."""

    def __init__(self, parent, desc, size, on_change, text, st):
        self.desc = desc
        self.on_change = on_change
        self.text = text
        self.root = lv.obj(parent)
        self.root.set_size(size + 20, size + 28)
        self.root.set_style_bg_opa(0, 0)
        self.root.set_style_border_width(0, 0)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.root.add_flag(lv.obj.FLAG.CLICKABLE)
        # A drag turns the knob; it doesn't scroll the face behind it.
        self.root.remove_flag(lv.obj.FLAG.SCROLL_CHAIN_VER)
        self.arc = lv.arc(self.root)
        self.arc.set_size(size, size)
        self.arc.align(lv.ALIGN.TOP_MID, 0, 0)
        self.arc.set_range(0, 127)
        self.arc.set_bg_angles(135, 45)
        if desc["mode"] == "BIPOLAR":
            self.arc.set_mode(lv.arc.MODE.SYMMETRICAL)
        self.arc.remove_flag(lv.obj.FLAG.CLICKABLE)
        # The cap is the arc's background; the pointer colour draws the
        # scale around its rim, and a dot of it rides the value.
        self.arc.set_style_bg_color(c(st["knob"]), 0)
        self.arc.set_style_bg_opa(255, 0)
        self.arc.set_style_radius(lv.RADIUS_CIRCLE, 0)
        self.arc.set_style_border_width(2, 0)
        self.arc.set_style_border_color(c(st["trim"]), 0)
        self.arc.set_style_arc_width(5, lv.PART.MAIN)
        self.arc.set_style_arc_width(5, lv.PART.INDICATOR)
        self.arc.set_style_arc_color(c(st["pointer"]), lv.PART.MAIN)
        self.arc.set_style_arc_opa(70, lv.PART.MAIN)
        self.arc.set_style_arc_color(c(st["pointer"]), lv.PART.INDICATOR)
        self.arc.set_style_bg_color(c(st["pointer"]), lv.PART.KNOB)
        self.arc.set_style_pad_all(2, lv.PART.KNOB)
        self.arc.set_style_pad_all(5, lv.PART.MAIN)
        self.value = label(self.arc, "", st["pointer"])
        self.value.center()
        self.name = label(self.root, desc["label"], st["text"])
        self.name.set_width(size + 20)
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
    """A knob that is on or off, as a button on the pedal's face."""

    def __init__(self, parent, desc, h, on_change, st):
        self.desc = desc
        self.on_change = on_change
        self.btn = lv.button(parent)
        self.btn.set_size(lv.SIZE_CONTENT, h)
        self.btn.set_style_bg_color(c(st["trim"]), 0)
        self.btn.set_style_bg_color(c(st["led"]), lv.STATE.CHECKED)
        self.btn.set_style_radius(8, 0)
        self.btn.set_style_shadow_width(0, 0)
        self.btn.add_flag(lv.obj.FLAG.CHECKABLE)
        lb = label(self.btn, desc["label"], st["text"])
        lb.center()
        self.btn.add_event_cb(lambda e: self._clicked(), lv.EVENT.CLICKED, None)

    def _clicked(self):
        self.on_change(self.desc["key"], 127 if self.btn.has_state(lv.STATE.CHECKED) else 0)

    def show(self, value):
        set_checked(self.btn, value >= 64)

    def turn(self, value):
        self.on_change(self.desc["key"], value)
        self.show(value)

    def reset(self):
        self.turn(self.desc["default"])


class Screen:
    def __init__(self, app, scope):
        self.app = app
        self.status_label = kit.status(scope)   # first: on a narrow screen its row takes room from scope.size
        W, H = scope.size
        self.W = W
        self.H = H
        narrow = W < NARROW
        self.knob_size = 56 if narrow else 84
        self.btn_h = 34 if narrow else 38
        self.list_h = H * 2 // 3
        self.knobs = {}
        self.style = styles.NEUTRAL
        scr = scope.root
        scr.set_style_bg_color(c(BG), 0)
        scr.set_style_bg_opa(255, 0)
        scr.set_style_pad_all(6, 0)
        scr.set_style_pad_row(6, 0)
        scr.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self.scr = scr
        self._header()
        self._face_area()
        self._picker_area()
        self._footer()
        if H < 300:
            self._compact()

    def _compact(self):
        """A short screen drops the lines of small print so the pedal keeps room."""
        for w in (self.ed_title, self.load_label, self.route_label, self.lat_label,
                  self.chain_label, self.out_label, self.master_label,
                  self.level_text, self.master_text):
            show(w, False)
        self.patch_dd.set_style_min_width(80, 0)
        self.level_bar.set_width(48)
        self.master.set_style_min_width(50, 0)

    # -- the header ------------------------------------------------------------

    def _header(self):
        p = panel(self.scr)
        p.set_style_pad_all(6, 0)
        flow(p)
        self.ed_title = label(p, "", TEXT, kit.font)
        self.patch_dd = dropdown(p, [""], self.app.set_patch, self.list_h)
        self.change_btn, _ = button(p, "Change", self.btn_h, self.app.open_picker)
        self.midi_btn, self.midi_text = button(
            p, "MIDI", self.btn_h,
            lambda: self.app.learn_switch(self.midi_btn.has_state(lv.STATE.CHECKED)),
            checkable=True)
        self.load_label = label(p, "", MUTED)

    def show_midi(self, names, learned, learning):
        """The MIDI button: lit while it learns, and what the controller is."""
        set_checked(self.midi_btn, learning)
        if learning:
            self.midi_text.set_text("Press switch")
        elif names:
            self.midi_text.set_text("MIDI")
        else:
            self.midi_text.set_text("No MIDI")

    # -- the pedal ---------------------------------------------------------------

    def _face_area(self):
        face = lv.obj(self.scr)
        face.set_width(lv.pct(100))
        face.set_height(0)
        face.set_flex_grow(1)
        face.remove_flag(lv.obj.FLAG.SCROLLABLE)
        face.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        face.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        face.set_style_pad_all(8, 0)
        face.set_style_pad_row(4, 0)
        self.face = face
        self.band = bare(face)
        self.band.set_width(lv.pct(100))
        self.band.set_height(lv.SIZE_CONTENT)
        self.band.set_style_radius(3, 0)
        self.band.set_style_pad_ver(3, 0)
        self.band_title = label(self.band, "", TEXT)
        grid = bare(face)
        grid.set_width(lv.pct(100))
        grid.set_height(0)
        grid.set_flex_grow(1)
        grid.add_flag(lv.obj.FLAG.SCROLLABLE)
        grid.set_style_pad_column(6, 0)
        grid.set_style_pad_row(4, 0)
        grid.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
        grid.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER)
        self.grid = grid
        self.face_title = label(face, "", TEXT)
        foot = bare(face)
        foot.set_size(lv.pct(100), lv.SIZE_CONTENT)
        foot.set_flex_flow(lv.FLEX_FLOW.ROW)
        foot.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        foot.set_style_pad_column(14, 0)
        self.led = dot(foot, 14, LED_OFF)
        size = max(46, min(76, self.H // 6))
        sw = lv.obj(foot)
        sw.set_size(size, size)
        sw.set_style_radius(lv.RADIUS_CIRCLE, 0)
        sw.set_style_bg_color(c(SWITCH), 0)
        sw.set_style_bg_grad_color(c(0x70767C), 0)
        sw.set_style_bg_grad_dir(lv.GRAD_DIR.VER, 0)
        sw.set_style_border_width(3, 0)
        sw.set_style_border_color(c(0x50565C), 0)
        sw.set_style_bg_color(c(0x90969C), lv.STATE.PRESSED)
        sw.remove_flag(lv.obj.FLAG.SCROLLABLE)
        sw.add_flag(lv.obj.FLAG.CLICKABLE)
        sw.add_event_cb(lambda e: self.app.toggle_bypass(), lv.EVENT.CLICKED, None)
        self.switch = sw
        self.state_label = label(foot, "", TEXT, kit.font)
        self.state_label.set_width(max(90, self.W // 6))

    def show_pedal(self, pedal):
        """Draw *pedal*: its enclosure, knobs and patches."""
        st = styles.style(pedal.name, effects.category(pedal.name))
        self.style = st
        shape = st["shape"]
        f = self.face
        f.set_style_bg_color(c(st["body"]), 0)
        f.set_style_bg_opa(255, 0)
        f.set_style_radius({"round": 40, "pedal": 14, "wide": 10, "sliders": 10,
                            "panel": 6, "rack": 3}.get(shape, 14), 0)
        f.set_style_border_width(3, 0)
        f.set_style_border_color(c(st["trim"]), 0)
        title = pedal.title.upper() if st["weight"] == "bold" else pedal.title
        # A front panel puts its name on a band across the top, a floor box
        # under the knobs.
        on_band = shape in ("panel", "rack")
        show(self.band, on_band)
        show(self.face_title, not on_band)
        self.band.set_style_bg_color(c(st["trim"]), 0)
        self.band.set_style_bg_opa(255, 0)
        for lb, colour in ((self.band_title, st["body"] if shape == "panel" else st["text"]),
                           (self.face_title, st["text"])):
            lb.set_text(title)
            lb.set_style_text_color(c(colour), 0)
            lb.set_style_text_font(kit.font if lb is self.face_title else kit.small, 0)
            lb.set_style_text_letter_space(2 if st["weight"] == "bold" else 0, 0)
        self.band_title.set_width(lv.pct(100))
        self.band_title.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.state_label.set_style_text_color(c(st["text"]), 0)
        self.ed_title.set_text(pedal.title)
        self.ed_title.set_style_text_color(c(accent_of(st)), 0)
        if pedal.patch_names:
            show(self.patch_dd, True)
            self.patch_dd.set_options("\n".join(pedal.patch_names))
            self.patch_dd.set_selected(pedal.patch or 0)
        else:
            show(self.patch_dd, False)
        self.grid.clean()
        self.grid.scroll_to_y(0, False)
        self.knobs = {}
        for d in pedal.parameters():
            if d["mode"] == "TOGGLE":
                k = Switch(self.grid, d, self.btn_h, self.app.turn, st)
            else:
                k = Knob(self.grid, d, self.knob_size, self.app.turn, pedal.text, st)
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

    def show_bypass(self, bypassed):
        """The light, the switch's words and the pedal's face: dimmed while the
        effect is out of the signal path."""
        led = self.style["led"]
        self.led.set_style_bg_color(c(LED_OFF if bypassed else led), 0)
        self.led.set_style_shadow_width(0 if bypassed else 14, 0)
        self.led.set_style_shadow_color(c(led), 0)
        self.state_label.set_text("BYPASSED" if bypassed else "ON")
        self.face.set_style_bg_opa(110 if bypassed else 255, 0)

    def show_load(self, pedal):
        if pedal.load is None:
            self.load_label.set_text("")
        else:
            self.load_label.set_text("%d%% of real time" % int(pedal.load * 100 + 0.5))

    # -- the picker --------------------------------------------------------------

    def _picker_area(self):
        p = panel(self.scr)
        p.set_height(0)
        p.set_flex_grow(1)
        p.set_style_pad_all(8, 0)
        p.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        p.set_style_pad_row(6, 0)
        self.picker = p
        head = bare(p)
        head.set_size(lv.pct(100), lv.SIZE_CONTENT)
        flow(head, wrap=False)
        label(head, "Choose an effect", TEXT, kit.font)
        self.all_btn, _ = button(
            head, "Show all", self.btn_h,
            lambda: self.app.set_show_all(self.all_btn.has_state(lv.STATE.CHECKED)),
            checkable=True)
        button(head, "Cancel", self.btn_h, self.app.close_picker)
        self.choices = bare(p)
        self.choices.set_width(lv.pct(100))
        self.choices.set_height(0)
        self.choices.set_flex_grow(1)
        self.choices.add_flag(lv.obj.FLAG.SCROLLABLE)
        self.choices.set_style_pad_column(8, 0)
        self.choices.set_style_pad_row(6, 0)
        self.choices.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
        show(p, False)

    def show_picker(self, groups, show_all):
        """The effects to choose from: *groups* is (group, [names]) pairs."""
        show(self.picker, True)
        show(self.face, False)
        set_checked(self.all_btn, show_all)
        self.choices.clean()
        self.choices.scroll_to_y(0, False)
        for group, names in groups:
            head = label(self.choices, group.upper(), MUTED, kit.tiny)
            head.set_width(lv.pct(100))
            for name in names:
                st = styles.style(name, effects.category(name))
                b = lv.button(self.choices)
                b.set_size(lv.SIZE_CONTENT, self.btn_h)
                b.set_style_bg_color(c(st["body"]), 0)
                b.set_style_border_width(1, 0)
                b.set_style_border_color(c(st["trim"]), 0)
                b.set_style_radius(6, 0)
                b.set_style_shadow_width(0, 0)
                lb = label(b, effects.display_name(name), st["text"])
                lb.center()
                b.add_event_cb(lambda e, n=name: self.app.pick(n), lv.EVENT.CLICKED, None)

    def hide_picker(self):
        show(self.picker, False)
        show(self.face, True)

    # -- master ----------------------------------------------------------------

    def _footer(self):
        p = panel(self.scr)
        p.set_style_pad_all(6, 0)
        flow(p)
        self._meter(p)
        self.master_text = label(p, "MASTER", MUTED)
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
        self.route_label = line(p, "", MUTED)
        self.lat_label = line(p, "", ACCENT)
        self.out_label = line(p, "", MUTED)

    def _meter(self, parent):
        """The level before the master, and a light for a clip."""
        self.level_text = label(parent, "LEVEL", MUTED)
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

    def show_route(self, route):
        """Where the input comes from and goes."""
        self.route_label.set_text(route)

    def show_latency(self, total, held, periods, extra=""):
        """The latency figure: the software hold plus the device periods.
        What the system's engine and the converters add beyond that isn't in
        it, and the note says so."""
        self.lat_label.set_text("%.0f ms: held %.0f + device periods %.0f; the system adds more%s"
                                % (total, held, periods, extra))

    def show_chain_load(self, load, behind=None):
        """What the effect takes, and, when the pump has measured it falling
        behind, how far."""
        if behind is not None:
            self.chain_label.set_text("Behind: %d%% of real time" % int(behind * 100))
            self.chain_label.set_style_text_color(c(CLIP), 0)
        else:
            self.chain_label.set_text("")

    def show_status(self, text, good=False):
        self.status_label.set_text(text)
        self.status_label.set_style_text_color(c(GOOD if good else MUTED), 0)
