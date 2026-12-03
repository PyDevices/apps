# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The front panel: a header with the display, a row of page buttons, and the pages.

``build(editor, screen=...)`` puts the panel on a screen for an
``editor.Editor``. Every control is one of controlkit's:

- **BANK**: 32 pads, one per voice, and the buttons that load and save a
  bank file, store the voice and start a new one;
- **ALGO**: the diagram of who modulates whom, the algorithm and feedback
  encoders, and the six operators' output levels. Tap an operator's box to
  open its page;
- **OP 1** to **OP 6**: an operator's envelope with its four rates and four
  levels, its output level, pitch, keyboard scaling and sensitivities;
- **GLOBAL**: the pitch envelope, the LFO, transpose, the voice's name, and
  the VOLUME, which belongs to the instrument and not to the voice.

The header also has what shows on every page: a meter of the level going to
the audio out, a MIDI button whose lamp flashes for each note that arrives
and whose cap names the channel listened to, and under the name the render
load and the underruns. The MIDI button opens 18 pads to choose the channel,
and on a board with Bluetooth three more: BT OFF and BT ON turn Bluetooth MIDI
off and on, and BT NEW lets a different controller in.

A page is built the first time it is opened. The six operators share one
page, which shows whichever operator is chosen.

controlkit and LVGL are imported inside a guard: without them this module
still loads, and ``build()`` raises ImportError.
"""

try:
    import lvgl as lv
    from controlkit import encoder as _encoder
    from controlkit import sprites
    from controlkit._draw import Lamp as _Lamp
    from controlkit._draw import box as _box
    from controlkit._draw import fill as _fill
    from controlkit._draw import finish as _finish
    from controlkit._draw import label as _label
    from controlkit._safe import safe
    from controlkit.dotmatrix import DotMatrix
    from controlkit.envelope_view import EnvelopeView
    from controlkit.lamp_button import LampButton
    from controlkit.meter import LedMeter
    from controlkit.pad_grid import PadGrid
    from controlkit.routing_diagram import RoutingDiagram
    from controlkit.theme import resolve
except ImportError:  # the controls, or LVGL, aren't here: this file still loads
    lv = None

from . import algorithms
from .voice import CURVES, LFO_WAVES, NAME_SIZE, VOICES, note_name, param_max


def _require():
    if lv is None:
        raise ImportError("this panel needs LVGL and controlkit (PyDevices/apps, lib/controlkit)")


PAGES = ("bank", "algo", "op1", "op2", "op3", "op4", "op5", "op6", "global")
TAB_LEGENDS = ("Bank", "Algo", "Op 1", "Op 2", "Op 3", "Op 4", "Op 5", "Op 6", "Global")
DISPLAY_COLUMNS = 16
#: How long the display shows a value after the last turn, in milliseconds.
SHOW_MS = 1800
_TICK_MS = 100
#: The stage of a four-stage envelope whose level holds while a key is down.
SUSTAIN_STAGE = 2
ENC_MAX = 127
#: The meter's segments, and the pads that choose a MIDI channel: all of them,
#: 1 to 16, and one that goes back.
METER_SEGMENTS = 10
CHANNELS = 16
CHANNEL_PADS = CHANNELS + 2
#: With Bluetooth there are three more pads, BT OFF, BT ON and BT NEW, before
#: the one that goes back, in rows of this many.
BLUETOOTH_PADS = 21
BLUETOOTH_COLS = 7
#: The Bluetooth pads, by where they are in the grid.
BT_OFF = CHANNELS + 1
BT_ON = CHANNELS + 2
BT_NEW = CHANNELS + 3

# What the encoders edit. Each row is (parameter, legend, name on the display,
# ring mode, how the value reads). The legend carries the value too, so it is
# kept short.
_EG = (
    ("rate1", "R1", "EG RATE 1", "fill", None),
    ("rate2", "R2", "EG RATE 2", "fill", None),
    ("rate3", "R3", "EG RATE 3", "fill", None),
    ("rate4", "R4", "EG RATE 4", "fill", None),
    ("level1", "L1", "EG LEVL 1", "fill", None),
    ("level2", "L2", "EG LEVL 2", "fill", None),
    ("level3", "L3", "EG LEVL 3", "fill", None),
    ("level4", "L4", "EG LEVL 4", "fill", None),
)
_PITCH_EG = (
    ("pitch_rate1", "R1", "PITCH RATE 1", "fill", None),
    ("pitch_rate2", "R2", "PITCH RATE 2", "fill", None),
    ("pitch_rate3", "R3", "PITCH RATE 3", "fill", None),
    ("pitch_rate4", "R4", "PITCH RATE 4", "fill", None),
    ("pitch_level1", "L1", "PITCH LEVEL 1", "bipolar", None),
    ("pitch_level2", "L2", "PITCH LEVEL 2", "bipolar", None),
    ("pitch_level3", "L3", "PITCH LEVEL 3", "bipolar", None),
    ("pitch_level4", "L4", "PITCH LEVEL 4", "bipolar", None),
)
# The operator page's right side, three rows of five cells. None is a cell
# something else takes: the routing diagram, or the FIXED button.
_OP_ROWS = (
    (
        ("level", "Level", "OUT LEVEL", "fill", None),
        ("velocity", "Veloc", "VEL SENS", "dot", None),
        ("amp_mod", "A Mod", "AMP MOD", "dot", None),
        None,
        None,
    ),
    (
        ("coarse", "Coarse", "COARSE", "dot", "coarse"),
        ("fine", "Fine", "FINE", "fill", None),
        ("detune", "Detune", "DETUNE", "bipolar", "detune"),
        None,
        ("rate_scale", "R Scale", "RATE SCAL", "dot", None),
    ),
    (
        ("break_point", "Break", "BREAK PT", "dot", "note"),
        ("left_depth", "L Dep", "L DEPTH", "fill", None),
        ("left_curve", "L", "L CURVE", "dot", "curve"),
        ("right_depth", "R Dep", "R DEPTH", "fill", None),
        ("right_curve", "R", "R CURVE", "dot", "curve"),
    ),
)
_GLOBAL_ROWS = (
    (
        ("lfo_speed", "Speed", "LFO SPEED", "fill", None),
        ("lfo_delay", "Delay", "LFO DELAY", "fill", None),
        ("lfo_pitch_depth", "P Dep", "LFO PITCH DEP", "fill", None),
        ("lfo_amp_depth", "A Dep", "LFO AMP DEPTH", "fill", None),
        ("lfo_wave", "", "WAVE", "dot", "wave"),
    ),
    (
        ("lfo_pitch_sens", "P Sens", "PITCH MOD SENS", "dot", None),
        None,
        None,
        ("transpose", "Trans", "TRANSPOSE", "bipolar", "transpose"),
        None,
    ),
    (
        ("name_pos", "Char", "NAME POSITION", "dot", "pos"),
        ("name_char", "Letter", "NAME LETTER", "fill", "char"),
        None,
        None,
        ("volume", "Vol", "VOLUME", "fill", "volume"),
    ),
)


def _to_enc(value, top):
    return (value * ENC_MAX + top // 2) // top


def _from_enc(value, top):
    return (value * top + ENC_MAX // 2) // ENC_MAX


def _signed(value):
    return "+%d" % value if value > 0 else "%d" % value


class _Knob:
    """One encoder and what it edits."""

    def __init__(self, enc, where, name, legend, long_name, top, reads):
        self.enc = enc
        #: "op" (the page's operator), an operator number, "voice", "name", or
        #: "app" for what isn't part of the voice.
        self.where = where
        self.name = name
        self.legend = legend
        self.long_name = long_name
        self.top = top
        self.reads = reads
        #: The envelope view and stage this one moves, as (view, "rate" or "level", stage).
        self.stage = None


class Panel:
    """The built panel, and the few things that update it.

    *editor* is what it edits. *screen* is the object to build on (the
    active screen by default) and *group* the input group the encoders join
    (the default group). *theme* is a controlkit theme name or dict.
    *engine_text* is the small print under the name. *channel* is the MIDI
    channel listened to, 1 to 16 or 0 for all, and ``on_channel(channel)`` is
    called when another is chosen on the panel. *bluetooth* is None on a
    board with no Bluetooth MIDI, or whether it's on; ``on_bluetooth(on)`` is
    called when its pads turn it on or off, and ``on_bluetooth_new()`` when
    BT NEW is pressed. *volume* is the VOLUME knob's
    step, 0 to *volume_steps*, or None for a panel with no such knob;
    *volume_default* is where a double-click sends it, ``volume_text(step)``
    what it reads, and ``on_volume(step)`` is called when it is turned.
    *two_wheels* is for a mouse with a second wheel that moves focus between
    the encoders (see ``display_driver.set_wheel_mapping``): the group stays
    in edit mode, so the main wheel always turns the encoder that has focus.
    Without it, one knob or wheel does both: its press switches between
    moving focus and turning the encoder, and the ring round the encoder
    changes colour to say which.
    """

    def __init__(self, editor, screen=None, group=None, theme=None, engine_text="", engine_ok=True, channel=0,
                 on_channel=None, bluetooth=None, on_bluetooth=None, on_bluetooth_new=None, volume=None, volume_steps=1,
                 volume_default=0, volume_text=None, on_volume=None, two_wheels=False):
        self.editor = editor
        self.screen = screen if screen is not None else lv.screen_active()
        self.group = group if group is not None else lv.group_get_default()
        self.theme = resolve(theme)
        self.fine = False
        self.page = None
        self.op = 1
        self.knobs = []
        self.pages = {}
        self.tabs = []
        self.name_pos = 0
        self._page_knobs = {}
        self._show_until = 0
        self._timer = None
        self._built = {}
        self.channel = channel
        self.on_channel = on_channel
        self.bluetooth = bluetooth
        self.on_bluetooth = on_bluetooth
        self.on_bluetooth_new = on_bluetooth_new
        self.volume = volume
        self.volume_steps = volume_steps
        self.volume_default = volume_default
        self._volume_text = volume_text
        self.on_volume = on_volume
        self._pads = CHANNEL_PADS if bluetooth is None else BLUETOOTH_PADS
        #: The level meter and the MIDI button, or None on a display with no
        #: room for them in the header.
        self.meter = None
        self.midi_button = None
        self._midi_lamp = None
        self._channels = None
        self._members = {}  # a page's (or the channel pads') controls in the focus group
        self._two_wheels = two_wheels
        self._build(engine_text, engine_ok)
        if two_wheels and self.group is not None:
            self.group.set_editing(True)
        editor.on_change = self._changed_outside

    # ---- sizes --------------------------------------------------------------------

    def _s(self, value):
        return max(1, int(value * self.scale + 0.5))

    # ---- what an encoder asks of its panel ------------------------------------------

    def default_value(self, index):
        """Where a double-click sends encoder *index*: the stored voice's value."""
        knob = self.knobs[index]
        if knob.where == "app":
            return _to_enc(self.volume_default, knob.top)
        return _to_enc(self._read(knob, self.editor.stored), knob.top)

    def _focused(self, enc):
        if self._two_wheels and self.group is not None:
            self.group.set_editing(True)  # the turning wheel turns whichever encoder focus lands on
        knob = self.knobs[enc.index]
        self._light_stage(knob)
        self._show_value(knob)

    def _turned(self, enc, value):
        knob = self.knobs[enc.index]
        old = self._read(knob, self.editor.voice)
        new = _from_enc(value, knob.top)
        if new == old and self._stepped():
            # One notch of a wheel or an arrow key is less than one step of a
            # parameter with few values: it still moves it by one.
            new = old + (1 if value > _to_enc(old, knob.top) else -1)
            new = 0 if new < 0 else (knob.top if new > knob.top else new)
        if new != old and not self._write(knob, new):
            new = old
            self.flash("COMPARE: NO EDIT")
        enc.set_value(_to_enc(new, knob.top))
        if new == old:
            return
        self._after_edit(knob)

    def _stepped(self):
        """True when the turn came from a wheel or a key, not from a drag."""
        indev = lv.indev_active()
        return indev is not None and indev.get_type() != lv.INDEV_TYPE.POINTER

    # ---- reading and writing the voice ------------------------------------------------

    def _read(self, knob, voice):
        where = knob.where
        if where == "app":
            return self.volume
        if where == "voice":
            return voice.get(knob.name)
        if where == "name":
            if knob.name == "name_pos":
                return self.name_pos
            code = voice.data[145 + self.name_pos]
            return min(max(code - 32, 0), knob.top)
        return voice.op(self.op if where == "op" else where).get(knob.name)

    def _write(self, knob, value):
        editor = self.editor
        where = knob.where
        if where == "app":
            # Not part of the voice: it turns while comparing, too.
            self.volume = value
            if self.on_volume is not None:
                self.on_volume(value)
            return True
        if where == "voice":
            return editor.set_voice(knob.name, value)
        if where == "name":
            if knob.name == "name_pos":
                self.name_pos = value
                return True
            name = list(editor.voice.name + " " * NAME_SIZE)[:NAME_SIZE]
            name[self.name_pos] = chr(32 + value)
            return editor.set_name("".join(name).rstrip())
        return editor.set_op(self.op if where == "op" else where, knob.name, value)

    def _text(self, knob, value):
        reads = knob.reads
        if reads is None:
            return "%d" % value
        if reads == "volume":
            return self._volume_text(value) if self._volume_text is not None else "%d" % value
        if reads == "detune":
            return _signed(value - 7)
        if reads == "transpose":
            return _signed(value - 24)
        if reads == "curve":
            return CURVES[value]
        if reads == "wave":
            return LFO_WAVES[value]
        if reads == "note":
            return note_name(value)
        if reads == "alg":
            return "%d" % (value + 1)
        if reads == "pos":
            return "%d" % (value + 1)
        if reads == "char":
            return "[%s]" % chr(32 + value)
        if reads == "coarse":
            if self.editor.voice.op(self.op).get("fixed"):
                return ("1Hz", "10Hz", "100Hz", "1kHz")[value & 3]
            return "0.5" if value == 0 else "%d" % value
        return "%d" % value

    # ---- showing ------------------------------------------------------------------------

    def _show_knob(self, knob):
        """Move one encoder and its legend to the voice's value."""
        value = self._read(knob, self.editor.voice)
        knob.enc.set_value(_to_enc(value, knob.top))
        text = self._text(knob, value)
        legend = knob.legend
        if knob.reads == "coarse" and self.editor.voice.op(self.op).get("fixed"):
            legend = "Fix"
        knob.enc.legend.set_text(("%s %s" % (legend, text)).strip().upper())

    def _light_stage(self, knob):
        if knob.stage is not None:
            knob.stage[0].set_selected(knob.stage[2])

    def _show_value(self, knob):
        value = self._read(knob, self.editor.voice)
        text = self._text(knob, value).upper()
        name = knob.long_name
        if knob.where == "op":
            name = "OP%d %s" % (self.op, name)
        elif knob.where not in ("voice", "name", "app"):
            name = "OP%d %s" % (knob.where, name)
        room = DISPLAY_COLUMNS - len(text) - 1
        self.display.set_line(1, "%s %s" % (name[:room] + " " * (room - len(name[:room])), text))
        self._show_until = lv.tick_get() + SHOW_MS
        if knob.where == "name":
            self._show_until = 0
            self.display.set_line(1, " " * (3 + self.name_pos) + "^")

    def _after_edit(self, knob):
        """A knob changed the voice: repaint what depends on it."""
        self._show_knob(knob)
        stage = knob.stage
        if stage is not None:
            view, kind, index = stage
            value = self._read(knob, self.editor.voice)
            if kind == "rate":
                view.set_rate(index, value)
            else:
                view.set_level(index, value)
            view.set_selected(index)
        name = knob.name
        if name == "algorithm":
            self._draw_graph(self._built.get("algo_diagram"))
        elif name == "name_pos":
            self._show_knob(self._named("name_char"))
        self._show_title()
        self._show_value(knob)

    def _named(self, name):
        for knob in self._page_knobs.get(self._page_key(), ()):
            if knob.name == name:
                return knob
        return None

    def _show_title(self):
        """The display's first line: the slot, the voice's name and whether it is edited."""
        editor = self.editor
        mark = "=" if editor.comparing else ("*" if editor.edited else " ")
        name = editor.voice.name
        self.display.set_line(0, "%02d %s%s%s" % (editor.slot + 1, name, " " * (11 - len(name)), mark))
        self.compare.set_lamp(self.theme["amber"] if editor.edited else None)

    def _idle_text(self):
        """The display's second line while nothing is being turned."""
        editor = self.editor
        voice = editor.voice
        page = self.page
        if page == "bank":
            name = editor.file or "NO BANK FILE"
            return name[:-4] if name.lower().endswith(".syx") else name
        if page == "algo":
            return "ALGO %02d  FBACK %d" % (voice.get("algorithm") + 1, voice.get("feedback"))
        if page == "global":
            return "LFO %s" % LFO_WAVES[voice.get("lfo_wave")]
        op = voice.op(self.op)
        heard = self.op in algorithms.carriers(voice.get("algorithm") + 1)
        return "OP%d %s %s" % (self.op, "CAR" if heard else "MOD", op.frequency_text())

    def _show_idle(self):
        self._show_until = 0
        self.display.set_line(1, self._idle_text().upper())

    def flash(self, text):
        """Show *text* on the display's second line for a moment."""
        self.display.set_line(1, text.upper())
        self._show_until = lv.tick_get() + SHOW_MS

    def _tick(self, _timer):
        if self._show_until and lv.tick_get() >= self._show_until:
            self._show_idle()

    # ---- construction -------------------------------------------------------------------

    def _build(self, engine_text, engine_ok):
        theme = self.theme
        screen = self.screen
        screen.update_layout()
        width = screen.get_width()
        height = screen.get_height()
        self.width = width
        self.height = height
        self.scale = min(width / 800, height / 480)
        s = self._s
        self.travel = s(200)

        root = _box(screen, 0, 0, width, height)
        _fill(root, theme["face"])
        _finish(root, theme["face"], theme["face_finish"])
        root.add_event_cb(safe(self._on_delete), lv.EVENT.DELETE, None)
        self.root = root

        header_h = s(70)
        self._build_header(header_h, engine_text, engine_ok)
        tabs_y = header_h + s(5)
        tabs_h = self._build_tabs(tabs_y)
        self.top = tabs_y + tabs_h + s(5)
        _fill(_box(root, s(16), self.top - s(3), width - 2 * s(16), 1), theme["rule"])

        self._show_title()
        self.show("bank")
        if self.group is not None:
            # A knob starts on the voice that's playing.
            slot = self.editor.slot if isinstance(self.editor.slot, int) and 0 <= self.editor.slot < VOICES else 0
            lv.group_focus_obj(self._built["pads"].pad(slot))
        self._timer = lv.timer_create(safe(self._tick), _TICK_MS, None)

    def _build_header(self, h, engine_text, engine_ok):
        theme = self.theme
        s = self._s
        width = self.width
        header = _box(self.root, 0, 0, width, h)
        _fill(header, theme["header"])
        _finish(header, theme["header"], theme["header_finish"])
        _fill(_box(self.root, 0, h, width, 1), theme["bevel_dark"])
        _fill(_box(self.root, 0, h + 1, width, 1), theme["bevel_light"])
        self.header = header

        # FINE and COMPARE on the right.
        button_w = max(s(78), 78)
        gap = s(8)
        cap_h = max(s(26), 22)
        x = width - s(24) - 2 * button_w - gap
        right_start = x
        y = max(0, (h - cap_h - 16) // 2)
        self.fine_button = LampButton(header, x, y, button_w, cap_h, theme, legend="Fine", toggle=True,
                                      on_press=self._on_fine, group=self.group)
        self.compare = LampButton(header, x + button_w + gap, y, button_w, cap_h, theme, legend="Compare",
                                  on_press=self._on_compare, group=self.group)

        # The display, left of the buttons.
        pitch = 2 if self.scale < 0.9 else (3 if self.scale < 1.3 else 4)
        columns = DISPLAY_COLUMNS
        matrix_w = columns * 6 * pitch - pitch
        matrix_h = 2 * 8 * pitch + pitch
        bezel_w = matrix_w + 2 * s(8)
        bezel_h = min(h - s(8), matrix_h + 2 * s(5))
        bezel_x = right_start - s(20) - bezel_w
        bezel_y = (h - bezel_h) // 2
        bezel = _box(header, bezel_x, bezel_y, bezel_w, bezel_h)
        _fill(bezel, theme["display_bezel"])
        bezel.set_style_radius(s(4), 0)
        bezel.set_style_border_width(1, 0)
        bezel.set_style_border_color(lv.color_hex(theme["bevel_light"]), 0)
        bezel.set_style_border_side(lv.BORDER_SIDE.BOTTOM, 0)
        window = _box(bezel, s(4), s(3), bezel_w - 2 * s(4), bezel_h - 2 * s(3) - 1)
        _fill(window, theme["display_bg"])
        window.set_style_radius(s(2), 0)
        self.display = DotMatrix(window, columns, 2, pitch, theme)
        self.display.obj.set_pos(
            (bezel_w - 2 * s(4) - matrix_w) // 2,
            (bezel_h - 2 * s(3) - 1 - self.display.height) // 2,
        )

        # The name plate on the left, with the engine's lamp and a line of small print.
        left = s(28)
        plate_w = max(1, bezel_x - left - s(12))
        big = self.scale >= 0.9
        brand = _label(header, "FMSYNTH", theme["brand"], lv.font_montserrat_24 if big else lv.font_montserrat_16, 3)
        brand.set_pos(left, s(11) if big else s(14))
        lens = max(2.0, s(5) * 0.8)
        self.engine_lamp = _Lamp(header, left + lens + 1, s(51), lens, theme)
        self.engine_lamp.set(theme["status_ok"] if engine_ok else theme["status_wait"])
        sub = _label(header, engine_text.upper(), theme["header_legend_dim"], None, 1)
        sub.set_long_mode(lv.label.LONG_MODE.DOTS)
        sub_x = left + int(2 * lens) + s(10)
        sub.set_pos(sub_x, s(43))
        self.subtitle = sub

        # Between the name and the display, if they fit: the level meter and
        # the MIDI button. The small print stops short of them.
        brand.update_layout()
        meter_w = s(12)
        midi_w = max(s(72), 64)
        strip_w = meter_w + s(8) + midi_w
        strip_x = bezel_x - s(14) - strip_w
        if strip_x >= left + brand.get_width() + s(8):
            pad = s(6)
            self.meter = LedMeter(header, strip_x, pad, meter_w, h - 2 * pad, theme, segments=METER_SEGMENTS)
            self.midi_button = LampButton(header, strip_x + meter_w + s(8), y, midi_w, cap_h, theme, legend="MIDI",
                                          on_press=self._on_midi_button, group=self.group)
            self.midi_button.set_lamp(None)
            # The cap says which channel is listened to, left of its lamp.
            text = _label(self.midi_button.cap, "", theme["button_text"], None, 0)
            text.set_width(midi_w - 14)
            text.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            text.set_pos(0, (cap_h - 16) // 2)
            self._channel_text = text
            self._show_channel()
            plate_w = strip_x - s(8) - left
        sub.set_size(max(1, left + plate_w - sub_x), 16)

    def _build_tabs(self, y):
        theme = self.theme
        s = self._s
        inset = s(16)
        gap = s(6)
        count = len(PAGES)
        tab_w = (self.width - 2 * inset - (count - 1) * gap) // count
        cap_h = max(s(22), 18)
        for i, legend in enumerate(TAB_LEGENDS):
            button = LampButton(self.root, inset + i * (tab_w + gap), y, tab_w, cap_h, theme, legend=legend,
                                on_press=lambda b, on, page=PAGES[i]: self.show(page), group=self.group)
            self.tabs.append(button)
        return cap_h + 16

    def _page_box(self):
        page = _box(self.root, 0, self.top, self.width, self.height - self.top)
        return page

    # ---- encoders -------------------------------------------------------------------------

    def _knob(self, parent, page_key, where, spec, top, x, y, w, h):
        name, legend, long_name, mode, reads = spec
        index = len(self.knobs)
        geom = _encoder.geometry(w, h, self.scale)
        enc = _encoder.Encoder(self, parent, index, legend, x, y, w, h, geom, self.theme, True, mode)
        knob = _Knob(enc, where, name, legend, long_name, top, reads)
        self.knobs.append(knob)
        self._page_knobs.setdefault(page_key, []).append(knob)
        # Joining the group can focus the encoder at once, which asks the panel about it.
        if self.group is not None:
            self.group.add_obj(enc.obj)
        return knob

    def _envelope_block(self, parent, page_key, where, specs, legend, x, y, w, h):
        """An envelope view over two rows of four encoders: the rates, then the levels."""
        s = self._s
        view_h = h - 2 * s(110) - s(4)
        view = EnvelopeView(parent, x, y, w, view_h, self.theme, stages=4, sustain=SUSTAIN_STAGE, maximum=99,
                            legend=legend)
        cell_w = w // 4
        cell_h = s(110)
        for i, spec in enumerate(specs):
            row, column = divmod(i, 4)
            knob = self._knob(parent, page_key, where, spec, 99, x + column * cell_w,
                              y + view_h + s(4) + row * cell_h, cell_w, cell_h)
            knob.stage = (view, "rate" if row == 0 else "level", column)
        return view

    def _grid(self, parent, page_key, where, rows, x, y, w, h):
        """Rows of five encoder cells; returns the cells left empty as (row, column, x, y, w, h)."""
        cell_w = w // 5
        cell_h = h // len(rows)
        empty = []
        for r, row in enumerate(rows):
            for c, spec in enumerate(row):
                cx = x + c * cell_w
                cy = y + r * cell_h
                if spec is None:
                    empty.append((r, c, cx, cy, cell_w, cell_h))
                    continue
                if spec[0] == "volume":
                    if self.volume is None:
                        empty.append((r, c, cx, cy, cell_w, cell_h))
                    else:
                        self._knob(parent, page_key, "app", spec, self.volume_steps, cx, cy, cell_w, cell_h)
                elif spec[0].startswith("name_"):
                    top = NAME_SIZE - 1 if spec[0] == "name_pos" else 94
                    self._knob(parent, page_key, "name", spec, top, cx, cy, cell_w, cell_h)
                else:
                    self._knob(parent, page_key, where, spec, param_max(spec[0]), cx, cy, cell_w, cell_h)
        return empty

    def _cell_button(self, parent, cell, legend, on_press, toggle=True):
        """A lamp button in the middle of an encoder cell."""
        s = self._s
        _r, _c, x, y, w, h = cell
        button_w = w - s(8)
        cap_h = max(s(30), 22)
        return LampButton(parent, x + (w - button_w) // 2, y + (h - cap_h - 16) // 2, button_w, cap_h, self.theme,
                          legend=legend, toggle=toggle, on_press=on_press, group=self.group)

    # ---- the pages ------------------------------------------------------------------------

    def _build_bank(self):
        s = self._s
        theme = self.theme
        page = self._page_box()
        inset = s(16)
        w = self.width - 2 * inset
        h = self.height - self.top
        buttons_h = s(30) + 16 + s(14)
        grid_h = h - buttons_h - s(14)
        grid = PadGrid(page, inset, s(6), w, grid_h, theme, cols=4, rows=VOICES // 4, gap=s(6),
                       on_press=self._on_pad, group=self.group)
        self._built["pads"] = grid
        self._pad_lit = None

        names = ("File -", "File +", "Load", "Save", "Store", "Init")
        handlers = (self._on_file_prev, self._on_file_next, self._on_load, self._on_save, self._on_store,
                    self._on_init)
        gap = s(10)
        button_w = (w - 5 * gap - s(24)) // 6
        y = s(6) + grid_h + s(10)
        _fill(_box(page, inset, y - s(5), w, 1), theme["rule"])
        self._built["bank_buttons"] = []
        for i, name in enumerate(names):
            x = inset + i * (button_w + gap) + (s(24) if i >= 4 else 0)
            button = LampButton(page, x, y, button_w, s(30), theme, legend=name, lamp=None,
                                on_press=lambda b, on, fn=handlers[i]: fn(), group=self.group)
            button.set_lamp(None)
            self._built["bank_buttons"].append(button)
        self._file_index = None
        return page

    def _build_algo(self):
        s = self._s
        theme = self.theme
        page = self._page_box()
        inset = s(16)
        w = self.width - 2 * inset
        h = self.height - self.top
        levels_h = s(118)
        top_h = h - levels_h - s(8)
        side_w = s(300)
        diagram = RoutingDiagram(page, inset, s(6), w - side_w - s(12), top_h - s(6), theme,
                                 on_press=self._on_node)
        self._built["algo_diagram"] = diagram
        x = inset + w - side_w
        cell_w = side_w // 2
        self._knob(page, "algo", "voice", ("algorithm", "Algorithm", "ALGORITHM", "dot", "alg"), 31, x, s(6),
                   cell_w, top_h - s(6))
        self._knob(page, "algo", "voice", ("feedback", "Feedback", "FEEDBACK", "dot", None), 7, x + cell_w, s(6),
                   cell_w, top_h - s(6))
        _fill(_box(page, inset, top_h + s(4), w, 1), theme["rule"])
        cell_w = w // 6
        for number in range(1, 7):
            self._knob(page, "algo", number, ("level", "Op%d" % number, "OUT LEVEL", "fill", None), 99,
                       inset + (number - 1) * cell_w, top_h + s(8), cell_w, levels_h)
        return page

    def _build_op(self):
        s = self._s
        page = self._page_box()
        inset = s(16)
        w = self.width - 2 * inset
        h = self.height - self.top - s(4)
        left_w = s(300)
        view = self._envelope_block(page, "op", "op", _EG, "Envelope", inset, s(4), left_w, h)
        self._built["op_view"] = view
        x = inset + left_w + s(16)
        empty = self._grid(page, "op", "op", _OP_ROWS, x, s(4), w - left_w - s(16), h)
        # The two cells at the end of the first row hold a small diagram of the algorithm.
        first, second, fixed = empty[0], empty[1], empty[2]
        diagram = RoutingDiagram(page, first[2] + s(4), first[3] + s(4), first[4] + second[4] - s(4),
                                 first[5] - s(10), self.theme, on_press=self._on_node)
        self._built["op_diagram"] = diagram
        self._built["fixed"] = self._cell_button(page, fixed, "Fixed Hz", self._on_fixed)
        return page

    def _build_global(self):
        s = self._s
        page = self._page_box()
        inset = s(16)
        w = self.width - 2 * inset
        h = self.height - self.top - s(4)
        left_w = s(300)
        view = self._envelope_block(page, "global", "voice", _PITCH_EG, "Pitch envelope", inset, s(4), left_w, h)
        self._built["pitch_view"] = view
        x = inset + left_w + s(16)
        empty = self._grid(page, "global", "voice", _GLOBAL_ROWS, x, s(4), w - left_w - s(16), h)
        self._built["lfo_sync"] = self._cell_button(page, empty[0], "LFO Sync", self._on_lfo_sync)
        self._built["key_sync"] = self._cell_button(page, empty[1], "Key Sync", self._on_key_sync)
        return page

    def _build_channels(self):
        """The pads the MIDI button opens, over whichever page is showing."""
        s = self._s
        page = self._page_box()
        inset = s(16)
        w = self.width - 2 * inset
        h = self.height - self.top
        title = _label(page, "MIDI CHANNEL", self.theme["legend"], None, 1)
        title.set_pos(inset, s(8))
        cols = CHANNEL_PADS // 3 if self.bluetooth is None else BLUETOOTH_COLS
        grid = PadGrid(page, inset, s(32), w, h - s(32) - s(14), self.theme, cols=cols, rows=self._pads // cols,
                       gap=s(6), on_press=self._on_channel_pad, group=self.group)
        self._built["channel_pads"] = grid
        return page

    def _show_channel_pads(self):
        grid = self._built["channel_pads"]
        theme = self.theme
        last = self._pads - 1
        for i in range(self._pads):
            if i == last:
                text = "BACK"
                chosen = False
            elif i == BT_NEW:
                text = "BT NEW"
                chosen = False
            elif i > CHANNELS:
                # Two pads, the lit one saying which it is now.
                on = i == BT_ON
                text = "BT ON" if on else "BT OFF"
                chosen = on == bool(self.bluetooth)
            else:
                text = "%d" % i if i else "OMNI"
                chosen = i == self.channel
            grid.set_color(i, theme["pad_lit"] if chosen else None)
            grid.set_label(i, text, theme["pad_lit_text"] if chosen else theme["pad_text"])

    # ---- the meter, the MIDI light and the channel -------------------------------------------

    def set_meter(self, level):
        """Show *level*, 0.0 to 1.0 of the meter's height."""
        if self.meter is not None:
            self.meter.set_level(level)

    def set_midi_light(self, lit, played=True):
        """Light the MIDI button's lamp or put it out. *played* is False for a
        note on a channel that isn't listened to, which shows amber."""
        rgb = None
        if lit:
            rgb = self.theme["led_on"] if played else self.theme["amber"]
        if self.midi_button is not None and rgb != self._midi_lamp:
            self._midi_lamp = rgb
            self.midi_button.set_lamp(rgb)

    def set_status(self, text):
        """The small print under the name: the render load and the underruns."""
        self.subtitle.set_text(text.upper())

    def _channel_name(self):
        return "CH %d" % self.channel if self.channel else "OMNI"

    def _show_channel(self):
        if self.midi_button is not None:
            self._channel_text.set_text(self._channel_name())

    def set_channel(self, channel):
        """Show that MIDI channel *channel*, 1 to 16 or 0 for all, is listened to."""
        self.channel = channel
        self._show_channel()
        if self.channels_open:
            self._show_channel_pads()
        self.flash("MIDI %s" % self._channel_name())

    def set_volume(self, step):
        """Show the VOLUME knob at *step*."""
        self.volume = step
        if self._page_key() == "global":
            knob = self._named("volume")
            if knob is not None:
                self._show_knob(knob)

    def set_bluetooth(self, on, text=None):
        """Show that Bluetooth MIDI is on or off; *text* is put on the display."""
        self.bluetooth = bool(on)
        if self.channels_open:
            self._show_channel_pads()
        if text:
            self.flash(text)

    @property
    def channels_open(self):
        """True while the channel pads are showing."""
        return self._channels is not None and not self._channels.has_flag(lv.obj.FLAG.HIDDEN)

    def open_channels(self):
        """Put the channel pads where the page is."""
        if self._channels is None:
            self._channels = self._build_channels()
            self._members["channels"] = _in_group(self._channels)
        for obj in self.pages.values():
            obj.add_flag(lv.obj.FLAG.HIDDEN)
        self._channels.remove_flag(lv.obj.FLAG.HIDDEN)
        self._focus_only("channels")
        self._show_channel_pads()
        self._show_until = 0
        self.display.set_line(1, "MIDI CHANNEL?")

    def close_channels(self):
        """Take the channel pads away and bring the page back."""
        if self.channels_open:
            self.show(self.page)

    def _on_midi_button(self, _button, _on):
        if self.channels_open:
            self.close_channels()
        else:
            self.open_channels()

    def _on_channel_pad(self, _grid, index):
        self.close_channels()
        last = self._pads - 1
        if index >= last or index == self.channel:
            return
        if index == BT_NEW:
            if self.on_bluetooth_new is not None:
                self.on_bluetooth_new()
            return
        if index > CHANNELS:
            on = index == BT_ON
            if on != bool(self.bluetooth):
                if self.on_bluetooth is not None:
                    self.on_bluetooth(on)
                else:
                    self.set_bluetooth(on)
            return
        if self.on_channel is not None:
            self.on_channel(index)
        else:
            self.set_channel(index)

    # ---- choosing a page ---------------------------------------------------------------------

    def _page_key(self):
        page = self.page
        return "op" if page is not None and page.startswith("op") else page

    def show(self, page):
        """Open *page*: one of `PAGES`."""
        if page not in PAGES:
            raise ValueError("no page called %r" % (page,))
        key = "op" if page.startswith("op") else page
        if page.startswith("op"):
            self.op = int(page[2:])
        if key not in self.pages:
            self.pages[key] = {"bank": self._build_bank, "algo": self._build_algo, "op": self._build_op,
                               "global": self._build_global}[key]()
            self._members[key] = _in_group(self.pages[key])
        if self._channels is not None:
            self._channels.add_flag(lv.obj.FLAG.HIDDEN)
        for name, obj in self.pages.items():
            if name == key:
                obj.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                obj.add_flag(lv.obj.FLAG.HIDDEN)
        self.page = page
        self._focus_only(key)
        for i, tab in enumerate(self.tabs):
            tab.set_lamp(self.theme["led_on"] if PAGES[i] == page else None)
        self.sync()

    def _focus_only(self, view):
        """A knob moves through the tabs, then *view*'s controls, then the
        header's buttons: a hidden page's controls leave the group."""
        group = self.group
        if group is None:
            return
        for name, members in self._members.items():
            if name != view:
                for obj in members:
                    lv.group_remove_obj(obj)
        header = [b.cap for b in (self.fine_button, self.compare, self.midi_button) if b is not None]
        for obj in self._members.get(view, []) + header:
            lv.group_remove_obj(obj)
            group.add_obj(obj)

    def sync(self):
        """Repaint the open page, and the display, from the editor."""
        editor = self.editor
        voice = editor.voice
        key = self._page_key()
        for knob in self._page_knobs.get(key, ()):
            self._show_knob(knob)
        if key == "bank":
            self._show_pads()
        elif key == "algo":
            self._draw_graph(self._built["algo_diagram"])
        elif key == "op":
            op = voice.op(self.op)
            view = self._built["op_view"]
            view.set_values(op.rates(), op.levels())
            view.set_selected(None)
            self._draw_graph(self._built["op_diagram"])
            self._built["fixed"].set_on(op.get("fixed"))
        elif key == "global":
            view = self._built["pitch_view"]
            view.set_values(voice.pitch_rates(), voice.pitch_levels())
            view.set_selected(None)
            self._built["lfo_sync"].set_on(voice.get("lfo_sync"))
            self._built["key_sync"].set_on(voice.get("key_sync"))
        self._show_title()
        self._show_idle()

    def _draw_graph(self, diagram):
        if diagram is None:
            return
        diagram.set_graph(*algorithms.graph(self.editor.voice.get("algorithm") + 1))
        if self._page_key() == "op":
            diagram.set_selected(self.op)

    def _show_pads(self):
        grid = self._built["pads"]
        theme = self.theme
        editor = self.editor
        for i, name in enumerate(editor.bank.names()):
            chosen = i == editor.slot
            grid.set_color(i, theme["pad_lit"] if chosen else None)
            grid.set_label(i, "%02d  %s" % (i + 1, name), theme["pad_lit_text"] if chosen else theme["pad_text"])

    def _changed_outside(self, what):
        """MIDI chose a slot, or sent a voice or a bank."""
        self.sync()
        if what == "bank":
            self.flash("BANK RECEIVED")
        elif what == "voice":
            self.flash("VOICE RECEIVED")

    # ---- buttons --------------------------------------------------------------------------------

    def _on_fine(self, _button, on):
        self.fine = on
        self.flash("FINE ON" if on else "FINE OFF")

    def _on_compare(self, _button, _on):
        editor = self.editor
        if not editor.comparing and not editor.edited:
            self.flash("NOTHING CHANGED")
            return
        editor.compare(not editor.comparing)
        self.sync()
        self.flash("STORED VOICE" if editor.comparing else "EDITED VOICE")

    def _on_pad(self, _grid, index):
        self.editor.select(index)
        self.sync()

    def _on_node(self, _diagram, number):
        self.show("op%d" % number)

    def _on_fixed(self, _button, on):
        if not self.editor.set_op(self.op, "fixed", 1 if on else 0):
            self._built["fixed"].set_on(not on)
            self.flash("COMPARE: NO EDIT")
            return
        self.sync()

    def _on_lfo_sync(self, _button, on):
        self._toggle("lfo_sync", on)

    def _on_key_sync(self, _button, on):
        self._toggle("key_sync", on)

    def _toggle(self, name, on):
        if not self.editor.set_voice(name, 1 if on else 0):
            self._built[name].set_on(not on)
            self.flash("COMPARE: NO EDIT")
            return
        self._show_title()
        self.flash("%s %s" % (name.replace("_", " "), "ON" if on else "OFF"))

    def _files(self):
        files = self.editor.files()
        if self._file_index is None:
            names = [name for name, _path in files]
            self._file_index = names.index(self.editor.file) if self.editor.file in names else 0
        return files

    def _step_file(self, step):
        files = self._files()
        if not files:
            self.flash("NO BANK FILES")
            return
        self._file_index = (self._file_index + step) % len(files)
        self.flash("? " + files[self._file_index][0][:-4])
        self._show_until = lv.tick_get() + 4 * SHOW_MS

    def _on_file_prev(self):
        self._step_file(-1)

    def _on_file_next(self):
        self._step_file(1)

    def _on_load(self):
        files = self._files()
        if not files:
            self.flash("NO BANK FILES")
            return
        name, path = files[self._file_index % len(files)]
        try:
            self.editor.load(path)
        except (OSError, ValueError) as e:
            print("fmsynth: %s: %s" % (path, e))
            self.flash("CAN'T LOAD")
            return
        self.sync()
        self.flash("LOADED")

    def _on_save(self):
        try:
            path = self.editor.save()
        except OSError as e:
            print("fmsynth: save: %s" % (e,))
            self.flash("CAN'T SAVE")
            return
        print("fmsynth: saved", path)
        self._file_index = None
        self.flash("BANK SAVED")

    def _on_store(self):
        self.editor.store()
        self.sync()
        self.flash("STORED IN %02d" % (self.editor.slot + 1))

    def _on_init(self):
        self.editor.init_voice()
        self.sync()
        self.flash("NEW VOICE")

    # ---- going away ---------------------------------------------------------------------------------

    def _on_delete(self, _event):
        self.root = None
        if self._timer is not None:
            self._timer.delete()
            self._timer = None

    def delete(self):
        """Take the panel off the screen and stop its timer."""
        if self.root is not None:
            self.root.delete()
            self.root = None


def _in_group(obj, depth=0):
    """*obj*'s children, theirs and so on, that are in a focus group."""
    out = []
    for i in range(obj.get_child_count()):
        child = obj.get_child(i)
        if child.get_group() is not None:
            out.append(child)
        if depth < 6:
            out += _in_group(child, depth + 1)
    return out


def build(editor, screen=None, group=None, **options):
    """Build the panel for *editor* and return it.

    *options* are the keywords `Panel` takes: ``theme``, ``engine_text``,
    ``engine_ok``, ``channel``, ``on_channel``, ``bluetooth``,
    ``on_bluetooth`` and the five for the volume.
    """
    _require()
    return Panel(editor, screen=screen, group=group, **options)
