# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Open and drive the receiver on a display with only LVGL's built-in fonts."""

import sys

sys.path.insert(0, "..")
sys.path.insert(0, "../lib")

import _small_lvgl

_small_lvgl.install()

import lvgl as lv
import _headless
from applibs.ui import look as ui, symbols
from applibs.ui.controls import glyphs
from apps import btreceiver as app
from apps import home, settings
from apps.btreceiver import demo

STATES = ("pairing", "idle", "playing", "paused", "nocover", "incoming", "call")

w, h = (int(n) for n in sys.argv[1].split("x"))
frame = _headless.display(w, h)
ui.apply_theme()


class Scope:
    """Give the demo the app area under the status bar."""

    def __init__(self):
        self.size = (w, h - (52 if w == 320 else 32))
        self.rect = (0, h - self.size[1], w, self.size[1])
        self.root = ui.plain(lv.obj(lv.screen_active()))
        self.root.set_pos(0, self.rect[1])
        self.root.set_size(*self.size)
        self.timers = []
        self.closers = []
        self.header = self.status = None

    def every(self, ms, fn):
        self.timers.append(fn)
        return self

    def deinit(self):
        pass

    def on_close(self, fn):
        self.closers.append(fn)

    def run(self):
        for fn in self.timers:
            fn(None)
        _headless.advance(40)
        self.root.update_layout()

    def close(self):
        for fn in self.closers:
            fn()
        self.root.delete()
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


# The image renderer must paint the symbol in its text colour, including
# after replacing the source. Measure actual pixels in the RGB565 frame.
root = lv.screen_active()
root.set_style_bg_color(lv.color_black(), 0)
root.set_style_bg_opa(lv.OPA.COVER, 0)
mark = symbols.image(root, "play_arrow", 24, lv.color_hex(0xFF0000))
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

for state in STATES:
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

print("ALL PASSED")
