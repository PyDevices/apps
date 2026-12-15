# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open and drive the receiver with the shell's bar on a headless display.

Pass a display size, then `symbols` or `icons`. An optional directory receives
RGB565 frames of playback, ringing and the answered call.
"""

import sys

sys.path.insert(0, "..")
sys.path.insert(0, "../lib")

import _small_lvgl

mode = sys.argv[2] if len(sys.argv) > 2 else "symbols"
capture = sys.argv[3] if len(sys.argv) > 3 else None
if mode == "symbols":
    _small_lvgl.install()
else:
    import icons
    import ttfio

import lvgl as lv
import _headless
from applibs.app import shell as shellmod
from applibs.app.scope import AppScope
from applibs.ui import look as ui, symbols
from applibs.ui.bar import Bar, Item
from applibs.ui.controls import glyphs
from apps import btreceiver as app
from apps import home, settings
from apps.btreceiver import demo

STATES = ("pairing", "idle", "playing", "paused", "nocover", "incoming", "call")

w, h = (int(n) for n in sys.argv[1].split("x"))
frame = _headless.display(w, h)
ui.apply_theme()
small = (w, h) in ((170, 320), (240, 320), (320, 240))
app.is_round = shellmod.is_round = lambda: w == h
ringing = False
bar = Bar(items=[Item("clock", lambda: (None, "7:10")),
                 Item("ringing", lambda: ("call", None) if ringing else None)], tick_ms=0)
failures = []


class Launcher:
    home = "home"
    info = {"btreceiver": {"title": "Bluetooth Receiver"}}


class TestShell(shellmod.Shell):
    def __init__(self):
        self.launcher = Launcher()
        self.bar = bar
        bar._on_change = self._bar_moved


shell = TestShell()


class Scope(AppScope):
    """Give a demo phone the same app area and bar as a board."""

    def __init__(self):
        super().__init__(None, "btreceiver")
        self.bar = bar
        self.scr = ui.plain(lv.obj(lv.screen_active()))
        self.scr.set_size(w, h)
        shell._title(self)
        self.root = shell.make_root(self)
        shell._scope = self
        shell.measure(self)
        self.callbacks = []
        self.closers = []

    def screen(self):
        return self.scr

    def every(self, ms, fn):
        self.callbacks.append(fn)
        return self

    def deinit(self):
        pass

    def on_close(self, fn):
        self.closers.append(fn)

    def run(self):
        for fn in self.callbacks:
            fn(None)
        bar.tick()
        _headless.advance(40)
        self.root.update_layout()

    def close(self):
        for fn in self.closers:
            fn()
        self.scr.delete()
        _headless.advance(40)


def image(img):
    assert img.get_src() is not None, "an image has no source"
    assert img.get_width() and img.get_height(), "an image has no size"


def letters(font, words):
    glyph = lv.font_glyph_dsc_t()
    for c in words:
        if c not in "\n\r":
            assert font.get_glyph_dsc_internal(glyph, ord(c), 0) and not glyph.is_placeholder, repr((words, c))


def shown(obj):
    return not obj.has_flag(lv.obj.FLAG.HIDDEN)


def visible_ink(obj):
    for i in range(obj.get_child_count()):
        child = obj.get_child(i)
        if not shown(child):
            continue
        if isinstance(child, lv.image):
            image(child)
        if isinstance(child, lv.label):
            letters(child.get_style_text_font(0), child.get_text())
        visible_ink(child)


if mode == "symbols":
    # The image renderer must paint the symbol in its text colour, including
    # after replacing the source. Measure actual pixels in the RGB565 frame.
    root = lv.screen_active()
    root.set_style_bg_color(lv.color_black(), 0)
    root.set_style_bg_opa(lv.OPA.COVER, 0)
    mark = symbols.image(root, "play_arrow", 24, lv.color_hex(0xFF0000))
    mark.set_pos(4, 80)
    mark.update_layout()
    assert mark.get_style_text_font(0).line_height == lv.font_montserrat_16.line_height
    letters(mark.get_style_text_font(0), symbols.dsc("play_arrow"))
    _headless.refresh()
    assert b"\x00\xf8" in bytes(frame), "the image must render a red LVGL symbol"
    mark.set_src(symbols.dsc("pause"))
    symbols.tint(mark, lv.color_hex(0x00FF00))
    _headless.refresh()
    assert b"\xe0\x07" in bytes(frame), "replacing and tinting the symbol must render it in green"
    mark.delete()

    # A tile with a material icon outside LVGL's set still has a drawable source.
    unknown = "custom_tile"
    assert home._tile("custom", {"icon": unknown})[1] == unknown
    assert settings._icon(unknown) == unknown
    assert symbols.dsc(unknown) == lv.SYMBOL.FILE
    call_icons = [glyphs.image(name, 24) for name in ("handset", "hangup", "mic", "mic_off", "phone")]
    for i, src in enumerate(call_icons):
        assert all(src is not other for other in call_icons[:i]), "call controls must have distinct sources"

app._load_config = lambda scope: {"calls": True}
app._speaker = lambda rate: None
if capture:
    app.ticks_ms = lambda: 0  # Freeze the pretend spectrum at the same point in every capture.
    demo._now = lambda: 0  # Hold the progress slider at the same elapsed time.

# Use the board's Settings link with the demo's phone and audio stand-ins.
demo_view = app._view


def board_view(scope, sp, config, set_calls, stopped):
    return demo_view(scope, sp, config, None, stopped)


app._view = board_view


def coords(obj):
    area = lv.area_t()
    obj.get_coords(area)
    return area.x1, area.y1, area.x2, area.y2


def check(ok, name):
    if not ok:
        print("FAIL %dx%d %s %s" % (w, h, mode, name))
        failures.append(name)


def clear(a, b):
    return a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]


def fits(label):
    text = label.get_text()
    ink = lv.point_t()
    width = label.get_content_width()
    wrap = label.get_long_mode() == lv.label.LONG_MODE.WRAP
    lv.text_get_size(ink, text, label.get_style_text_font(0), label.get_style_text_letter_space(0),
                     label.get_style_text_line_space(0), width if wrap else 32767, lv.TEXT_FLAG.NONE)
    _, y1, _, y2 = coords(label)
    _, top, _, bottom = coords(label.get_parent())
    return (not text.endswith("...") and ink.x <= width and ink.y <= label.get_content_height()
            and top <= y1 <= y2 <= bottom)


def settings_labels(parent):
    for i in range(parent.get_child_count()):
        obj = parent.get_child(i)
        if isinstance(obj, lv.label) and obj.get_text().replace("\n", " ") in ("Calls and texts", "Settings"):
            yield obj
        yield from settings_labels(obj)


def call_labels(scr, state):
    scr.card.update_layout()
    check(fits(scr.call_note), state + " status fits")
    if state == "call":
        timer_box = coords(scr.call_time)
        check(fits(scr.call_time) and clear(timer_box, coords(scr.call_note))
              and clear(timer_box, coords(scr.call_word)), "timer fits clear of the other text")
        if scr.lay.narrow_call:
            # Below 240 pixels the call buttons show their icons alone.
            check(all(label.has_flag(lv.obj.FLAG.HIDDEN) for label in scr.call_labels), "captions hidden")
        else:
            check(all(fits(label) for label in scr.call_labels), "captions fit")
            a, b, c = [coords(label) for label in scr.call_labels]
            check(clear(a, b) and clear(b, c), "captions have space between them")


for state in STATES:
    ringing = state == "incoming"
    sink = demo.DemoSink(state)
    app._open_sink = lambda: (demo.DemoRadio("kitchen-speaker"), sink, demo, True)
    app._open_handsfree = lambda *args: demo.DemoHandsFree(sink)
    scope = Scope()
    app.main(scope)
    scope.run()
    scr = app.state["screen"]
    for img in (scr.prev.icon, scr.play.icon, scr.next.icon, scr.vol_mark, scr.note, scr.pair_mark,
                scr.pad_icon, scr.battery, scr.shuffle_icon, scr.repeat_icon, scr.call_mark,
                scr.answer.icon, scr.decline.icon, scr.mute.icon, scr.route.icon, scr.hang.icon):
        image(img)
    assert scr.vol is not None
    visible_ink(scope.root)
    if state == "call":
        scr.show_call_time(15000)
        scope.root.update_layout()
        before = coords(scr.call_time)
        _headless.refresh()
        scr.show_call_time(16000)
        scope.root.update_layout()
        if small:
            call_labels(scr, state)
            scr.show_call_time(3600000)
            scope.root.update_layout()
            check(coords(scr.call_time) == before and fits(scr.call_time), "timer keeps its full box as digits change")
            scr.show_call_time(16000)
    if small and ringing:
        call_labels(scr, state)
    if small and state in ("playing", "incoming", "call"):
        labels = list(settings_labels(scope.root))
        check(len(labels) == 2 and clear(coords(labels[0]), coords(labels[1]))
              and all(fits(label) and clear(coords(label), coords(bar.root)) for label in labels),
              state + " Settings row fits clear of the bar")
        for label in labels:
            if label.get_text() == "Settings":
                hit = lv.area_t()
                label.get_parent().get_click_area(hit)
                check(clear((hit.x1, hit.y1, hit.x2, hit.y2), coords(bar.root)),
                      state + " Settings tap area clears the bar")
    if capture and state in ("playing", "incoming", "call"):
        _headless.refresh()
        _headless.save_raw("%s/%dx%d-%s-%s.raw" % (capture, w, h, mode, state), w, h)
    if state == "call" and small:
        for here, muted, mic, takes in ((False, False, True, True), (True, True, True, True),
                                        (True, False, False, True), (False, False, False, False)):
            scr.show_call("active", "5550100", "Galaxy S21", here, muted, mic, takes)
            scope.root.update_layout()
            check(fits(scr.call_note), "active status fits after an audio change")
            if takes:
                call_labels(scr, state)
    if state == "pairing":
        assert shown(scr.pair) and shown(scr.pair_mark)
    elif state == "idle":
        assert shown(scr.hint)
    elif state == "nocover":
        assert shown(scr.note)
    elif state == "call":
        assert scr.call_word.get_text() == "ON A CALL"
        assert shown(scr.card) and shown(scr.hang.obj)
    if state in ("paused", "playing", "nocover"):
        before = sink.playing
        scr.play.obj.send_event(lv.EVENT.CLICKED, None)
        scope.run()
        assert sink.playing != before
        image(scr.play.icon)
    if state == "incoming":
        assert shown(scr.answer.obj)
        scr.answer.obj.send_event(lv.EVENT.CLICKED, None)
        scope.run()
        assert scr.call_word.get_text() == "ON A CALL"
        for ring in (scr.mute, scr.route, scr.hang):
            assert shown(ring.obj)
            image(ring.icon)
        scr.mute.obj.send_event(lv.EVENT.CLICKED, None)
        scope.run()
        assert scr.call_labels[0].get_text() == "Unmute"
        image(scr.mute.icon)
        visible_ink(scope.root)
    scope.close()
    print("PASS %dx%d %s" % (w, h, state))

bar.close()
print("FAILED: %d" % len(failures) if failures else "ALL PASSED")
sys.exit(1 if failures else 0)
