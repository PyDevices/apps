# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.ui's shared widgets on real LVGL with no window.

The setting row, the choice page, the text field, the question and the
toast, the progress bar and level meter, the waveform and the busy spinner,
each built and driven by taps and keys, and checked by what its host was
told and what the screen holds.

    python tests/appkit/widgets_contract.py
    micropython tests/appkit/widgets_contract.py

``WIDGETS_PLANT=<name>`` breaks one widget one way from `PLANTS`, and the
checks must then fail. Exits 1 if a check fails, 2 if something it needs
isn't there.
"""

import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
# lib first: tests/appkit would hide the real applibs.app.
sys.path[:0] = [_join(_ROOT, "lib"), _TESTS]

try:
    import lvgl as lv
except ImportError as e:
    print("can't run the widget checks:", e)
    sys.exit(2)

import _headless

SIZE = (320, 240)
_headless.display(*SIZE)

from applibs.app import keys  # noqa: E402
from applibs.media import nowplaying as M  # noqa: E402
from applibs.ui import busy as B  # noqa: E402
from applibs.ui import choice as C  # noqa: E402
from applibs.ui import level as L  # noqa: E402
from applibs.ui import notice as N  # noqa: E402
from applibs.ui import setting as S  # noqa: E402
from applibs.ui import textfield as T  # noqa: E402
from applibs.ui import wave as V  # noqa: E402
from applibs.ui import look as ui  # noqa: E402

failures = []
checks = [0]


def check(ok, what):
    checks[0] += 1
    if not ok:
        failures.append(what)
        print("FAIL", what)


# -- plants: each must make a check fail -------------------------------------


def _plant_silent_switch():
    # A switch row flips but never tells its host.
    S.SettingRow._changed = lambda self, value: setattr(self, "value", value)


def _plant_choice_keeps_open():
    # Choosing an option tells the host and leaves the page up.
    C.Choice._chose = lambda self, i: self.on_choose(self.options[i])


def _plant_cancel_says_yes():
    # Cancel answers yes.
    N.Confirm._no = N.Confirm._yes


def _plant_level_drops():
    # The meter drops at once instead of falling back.
    def set_(self, level):
        self.level = self.peak = level
        self._draw()

    L.Level.set = set_


def _plant_wave_tops_only():
    # Each column draws only its highest sample.
    real = V.Waveform.set

    def set_(self, samples):
        real(self, [abs(s) for s in samples])

    V.Waveform.set = set_


def _plant_spins_forever():
    # Stop hides nothing.
    B.Busy.stop = lambda self: None


def _omit(init, name):
    def broken(self, *args, **kwargs):
        kwargs.pop(name, None)
        init(self, *args, **kwargs)

    return broken


def _plant_no_release():
    S.SettingRow.__init__ = _omit(S.SettingRow.__init__, "on_release")


def _plant_no_subtitle():
    S.SettingRow.__init__ = _omit(S.SettingRow.__init__, "subtitle")


def _plant_text_takes_the_tap():
    real = S.SettingRow.__init__

    def covered(self, *args, **kwargs):
        real(self, *args, **kwargs)
        if self.subtitle is not None and self.name is not None:
            self.name.get_parent().add_flag(lv.obj.FLAG.CLICKABLE)

    S.SettingRow.__init__ = covered


def _plant_ignores_disabled():
    S.SettingRow.__init__ = _omit(S.SettingRow.__init__, "disabled")


def _plant_no_icon():
    S.SettingRow.__init__ = _omit(S.SettingRow.__init__, "icon")


def _plant_stale_dropdown():
    real = S.SettingRow.set_options

    def initial_only(self, options, value=None):
        if self.control.get_option_count() <= 1:
            real(self, options, value)

    S.SettingRow.set_options = initial_only


def _plant_menu_marks_first():
    real = C.Choice.__init__

    def broken(self, title, options, chosen, *args, **kwargs):
        real(self, title, options, options[0] if chosen is None else chosen, *args, **kwargs)

    C.Choice.__init__ = broken


def _plant_no_red_item():
    C.Choice.__init__ = _omit(C.Choice.__init__, "danger")


def _plant_menu_ignores_parent():
    C.Choice.__init__ = _omit(C.Choice.__init__, "parent")


def _plant_notice_ignores_parent():
    N.Confirm.__init__ = _omit(N.Confirm.__init__, "parent")


def _plant_always_cancel():
    N.Confirm.__init__ = _omit(N.Confirm.__init__, "cancel")


def _plant_no_toast_detail():
    N.Toast.show = _omit(N.Toast.show, "detail")


def _plant_toast_tap_does_nothing():
    N.Toast._tapped = lambda self, callback: None


def _plant_ignores_height():
    T.TextField.__init__ = _omit(T.TextField.__init__, "height")


def _plant_unipolar():
    L.Progress.__init__ = _omit(L.Progress.__init__, "symmetric")


PLANTS = {
    "silent_switch": _plant_silent_switch,
    "choice_keeps_open": _plant_choice_keeps_open,
    "cancel_says_yes": _plant_cancel_says_yes,
    "level_drops": _plant_level_drops,
    "wave_tops_only": _plant_wave_tops_only,
    "spins_forever": _plant_spins_forever,
    "no_release": _plant_no_release,
    "no_subtitle": _plant_no_subtitle,
    "text_takes_the_tap": _plant_text_takes_the_tap,
    "ignores_disabled": _plant_ignores_disabled,
    "no_icon": _plant_no_icon,
    "stale_dropdown": _plant_stale_dropdown,
    "menu_marks_first": _plant_menu_marks_first,
    "no_red_item": _plant_no_red_item,
    "menu_ignores_parent": _plant_menu_ignores_parent,
    "notice_ignores_parent": _plant_notice_ignores_parent,
    "always_cancel": _plant_always_cancel,
    "no_toast_detail": _plant_no_toast_detail,
    "toast_tap_does_nothing": _plant_toast_tap_does_nothing,
    "ignores_height": _plant_ignores_height,
    "unipolar": _plant_unipolar,
    "unstyled_media_label": lambda: setattr(M, "style_label", lambda *args: None),
}
plant = os.getenv("WIDGETS_PLANT")
if plant:
    PLANTS[plant]()

keys.indev()  # the keypad `keys.push` types with, before any page takes the keys
scr = lv.screen_active()
col = lv.obj(scr)
col.set_size(*SIZE)
col.set_flex_flow(lv.FLEX_FLOW.COLUMN)


def settle(ms=200):
    for _ in range(ms // 20):
        _headless.advance(20)


def click(obj):
    obj.send_event(lv.EVENT.CLICKED, None)
    settle(40)


def texts(obj):
    out = []

    def walk(o):
        if o.check_type(lv.label_class):
            out.append(o.get_text())
        for i in range(o.get_child_count()):
            walk(o.get_child(i))

    walk(obj)
    return out


def top_texts():
    return texts(lv.layer_top())


label = lv.label(col)
label.set_text("José")
M.style_label(label, ui.small, 0xFFFFFF, 3)
check(label.get_text() == "José" and label.get_style_text_letter_space(0) == 3,
      "the media label style keeps existing text and sets letter spacing")


# -- the setting row ---------------------------------------------------------

told = []
sw = S.SettingRow(col, "Wi-Fi", "switch", False, on_change=lambda v: told.append(("wifi", v)))
sw.control.add_state(lv.STATE.CHECKED)
sw.control.send_event(lv.EVENT.VALUE_CHANGED, None)
check(told == [("wifi", True)], "a switch row tells its host it's on: %r" % (told,))
sw.set(False)
check(not sw.control.has_state(lv.STATE.CHECKED) and len(told) == 1, "set moves the switch without telling the host")

sl = S.SettingRow(col, "Brightness", "slider", 40, on_change=lambda v: told.append(("bright", v)), lo=5, hi=100)
check(sl.control.get_value() == 40, "a slider row starts at its value: %r" % (sl.control.get_value(),))
sl.control.set_value(70, False)
sl.control.send_event(lv.EVENT.VALUE_CHANGED, None)
check(told[-1:] == [("bright", 70)], "and tells its host where it moved: %r" % (told,))

ch = S.SettingRow(col, "Units", "choice", "Metric", on_change=lambda v: told.append(("units", v)),
                  options=("Metric", "Imperial"))
check(ch.control.get_text() == "Metric", "a choice row shows what's chosen: %r" % (ch.control.get_text(),))
click(ch.row)
check("Imperial" in top_texts() and "Units" in top_texts(), "a tap opens the choice page: %r" % (top_texts(),))

# Walk to Imperial with the keys and choose it.
keys.push(lv.KEY.NEXT)
settle()
keys.push(lv.KEY.ENTER)
settle()
check(told[-1:] == [("units", "Imperial")], "a key-chosen option reaches the host: %r" % (told,))
check(ch.control.get_text() == "Imperial", "and the row shows it: %r" % (ch.control.get_text(),))
check("Metric" not in top_texts(), "and the page closes: %r" % (top_texts(),))

v = S.SettingRow(col, "Version", "value", "1.2.0")
check(v.control.get_text() == "1.2.0", "a value row shows its value")
try:
    S.SettingRow(col, "Bad", "knob")
    check(False, "an unknown kind is refused")
except ValueError:
    pass

release = []
sl = S.SettingRow(col, "", "slider", 25, icon="brightness_6", on_change=told.append, on_release=release.append)
sl.control.set_value(50, False)
sl.control.send_event(lv.EVENT.VALUE_CHANGED, None)
check(told[-1] == 50 and not release, "a drag previews without saving")
sl.control.send_event(lv.EVENT.RELEASED, None)
check(release == [50], "release reports the final value once")
check(sl.row.get_child_count() == 2 and sl.row.get_child(0).check_type(lv.image_class),
      "an icon sits to the left of a nameless slider")

hint = "This setting stays on for every new connection."
locked = S.SettingRow(col, "Wi-Fi", "switch", True, on_change=told.append, subtitle=hint, disabled=True)
locked.row.set_width(180)
locked.row.update_layout()
check(locked.subtitle is not None and locked.subtitle.get_text() == hint
      and locked.subtitle.get_height() > ui.small.get_line_height(), "the full subtitle wraps under its name")
locked.control.send_event(lv.EVENT.VALUE_CHANGED, None)
check(locked.control.has_state(lv.STATE.DISABLED) and told[-1] == 50, "a locked switch cannot change its setting")

# A finger on the name or the subtitle, not an event sent to the row: the text
# mustn't sit over the row and keep the tap.
front = lv.obj(scr)
front.set_size(*SIZE)
opens = S.SettingRow(front, "Alarm", "switch", True, subtitle="Every day")
opens.row.add_flag(lv.obj.FLAG.CLICKABLE)
opened = []
opens.row.add_event_cb(lambda e: opened.append(1), lv.EVENT.CLICKED, None)
picked = []
picks = S.SettingRow(front, "Sound", "value", "Bell", on_change=picked.append, subtitle="Plays once")
picks.row.set_y(90)
settle()
_headless.pointer()


def tap(obj):
    area = lv.area_t()
    obj.get_coords(area)
    x, y = area.x1 + 8, (area.y1 + area.y2) // 2
    for down in (True, False):
        _headless.touch(x, y, down)
        settle(60)


tap(opens.name)
tap(opens.subtitle)
check(len(opened) == 2, "tapping a row's name or its subtitle taps the row")
tap(picks.subtitle)
check(len(picked) == 1, "tapping a value row's subtitle changes it")
front.delete()

dd = S.SettingRow(col, "Mode", "dropdown", 2, options=((1, "Quiet"), (2, "Loud")), on_change=told.append)
check(dd.control.get_selected() == 1, "a dropdown shows the label of its selected key")
dd.control.set_selected(0)
dd.control.send_event(lv.EVENT.VALUE_CHANGED, None)
check(told[-1] == 1 and dd.value == 1, "a dropdown reports the key")
dd.set_options(((None, "Default"), ("ask", "Ask"), ("skip", "Skip")), "skip")
check(dd.control.get_options() == "Default\nAsk\nSkip" and dd.control.get_selected() == 2 and told[-1] == 1,
      "replacing dropdown choices selects a key without notifying")

# -- the choice page on its own ----------------------------------------------

picked = []
page = C.choose("Speed", ("Slow", "Fast"), "Fast", picked.append, lambda: picked.append(None))
check(page.is_open() and "Speed" in top_texts(), "choose opens a page")
click(page.rows[0])
check(picked == ["Slow"] and not page.is_open(), "a tap chooses and closes: %r" % (picked,))
page = C.choose("Speed", ("Slow", "Fast"), "Fast", picked.append, lambda: picked.append(None))
click(page.cancel)
check(picked[-1] is None and not page.is_open(), "Cancel closes with nothing chosen: %r" % (picked,))

menu = C.choose("Actions", ("Open", "Delete"), None, picked.append, danger=("Delete",), parent=scr)
check(menu.back.get_parent() == scr, "the action menu stays in its parent")
check(lv.SYMBOL.OK not in texts(menu.box), "an action menu marks no choice")
check(menu.rows[1].get_style_bg_color(0).to_int() == ui.BAD.to_int(), "the destructive action is red")
click(menu.rows[0])
check(picked[-1] == "Open" and not menu.is_open(), "an action menu returns the selected action")

# -- the text field ----------------------------------------------------------

done = []
tf = T.TextField(col, placeholder="Zip code", accept="0123456789", max_length=5, on_done=done.append)
tf.field.add_state(lv.STATE.FOCUSED)
lv.group_get_default() and lv.group_get_default().add_obj(tf.field)
for c in "12a345678":
    tf.field.add_char(ord(c))
check(tf.text() == "12345", "a field takes only what it accepts, up to its length: %r" % (tf.text(),))
tf.field.send_event(lv.EVENT.READY, None)
check(done == ["12345"], "Enter hands its host the text: %r" % (done,))
check(tf.row.get_height() < SIZE[1] // 3, "one line stays one line high: %d" % tf.row.get_height())
pw = T.TextField(col, text="secret", password=True)
check(pw.field.get_password_mode() and pw.shown is not None, "a password field hides its text, with Show")
pw.toggle_shown()
check(not pw.field.get_password_mode() and pw.shown.get_text() == "Hide", "Show shows it")

compact = T.TextField(col, placeholder="Reply", height=28)
compact.field.update_layout()
check(compact.field.get_height() == 28, "a compact field fits its requested height")

# -- the question and the toast ----------------------------------------------

said = []
q = N.confirm("Delete song.mp3?", "It can't be undone.", "Delete", lambda: said.append("yes"), danger=True,
              on_no=lambda: said.append("no"))
check("Delete song.mp3?" in top_texts() and "Cancel" in top_texts(), "a question shows with yes and Cancel")
check(q.yes.get_style_bg_color(0).to_int() == ui.BAD.to_int(),
      "a dangerous yes is red")
click(q.no)
check(said == ["no"] and not q.is_open(), "Cancel answers no and closes: %r" % (said,))
q = N.confirm("Rename", None, "Rename", lambda text: said.append(text), field="old.txt")
check(q.field is not None and q.field.get_text() == "old.txt", "a question can hold a field")
q.field.set_text("new.txt")
click(q.yes)
check(said[-1] == "new.txt" and not q.is_open(), "yes passes the field's text: %r" % (said,))

q = N.confirm("Details", "One file", "OK", lambda: said.append("ok"), cancel=False, parent=scr)
check(q.back.get_parent() == scr and q.no is None and "Cancel" not in texts(q.box),
      "an app-local notice has just its OK button")
keys.push(lv.KEY.ENTER)
settle()
check(said[-1] == "ok" and not q.is_open(), "Enter answers an OK-only notice")

banner = N.Toast(scr, said.append)
banner.show("Sender", 500, detail="First line of the message", item=42)
check(texts(banner.box) == ["Sender", "First line of the message"] and not banner.detail.has_flag(lv.obj.FLAG.HIDDEN),
      "a toast can show title and preview")
click(banner.box)
check(banner.box.has_flag(lv.obj.FLAG.HIDDEN) and said[-1] == 42, "tapping a toast opens its item once")
banner.show("Next")
check(banner.detail.has_flag(lv.obj.FLAG.HIDDEN), "a one-line toast hides the previous preview")
banner.hide()

N.toast("Saved", 500)
check(N.toast_text() == "Saved", "a toast shows")
settle(300)
N.toast("Saved again", 500)
settle(300)
check(N.toast_text() == "Saved again", "a new toast replaces the last and starts again")
settle(400)
check(N.toast_text() is None, "and it goes after its time")

# -- progress and level ------------------------------------------------------

p = L.Progress(col, 200, 10)
p.set(1.7, "done")
check(p.value == 1.0 and p.bar.get_value() == 1000, "progress stops at full")
check(p.label is not None and p.label.get_text() == "done", "and shows its text")

axis = L.Progress(col, 200, symmetric=True)
check(axis.bar.get_mode() == lv.bar.MODE.SYMMETRICAL and axis.bar.get_value() == 0, "an axis starts empty at zero")
axis.set(-0.5)
check(axis.bar.get_value() == -500, "negative values fill left from zero")
axis.set(4)
check(axis.bar.get_value() == 1000, "a positive axis value clamps to full")

lvl = L.Level(col, 100, 10)
lvl.set(0.95)
check(lvl.lit() == 95, "a level shows at once: %r" % (lvl.lit(),))
check(lvl.fill.get_style_bg_color(0).to_int() == ui.BAD.to_int(),
      "near the top it's red")
lvl.set(0.0)
check(0 < lvl.lit() < 95, "and falls back gently, not at once: %r" % (lvl.lit(),))
check(lvl.peak == 0.95, "the peak holds: %r" % (lvl.peak,))
settle(L.HOLD_MS + 100)
lvl.set(0.0)
check(lvl.peak < 0.95, "then falls: %r" % (lvl.peak,))
for _ in range(60):
    lvl.set(0.0)
check(lvl.lit() == 0, "silence empties it in the end: %r" % (lvl.lit(),))
lvl.set_db(-6)
check(80 <= lvl.lit() <= 90, "-6 dB on a 48 dB scale is near the top: %r" % (lvl.lit(),))
check(L.zone_color(0.5).to_int() == ui.GOOD.to_int(), "a quiet level is green")

seg = L.Segments(col, 30, 200, count=16, legend="Out")
seg.set(0.5)
check(seg.lit() == 8, "half a level lights half the segments: %r" % (seg.lit(),))
seg.set(1.0)
check(seg.lit() == 16, "full scale lights every segment: %r" % (seg.lit(),))
check(seg._segments[15][1].to_int() == ui.BAD.to_int(), "the top segment is red")
check(seg._segments[0][1].to_int() == ui.GOOD.to_int(), "the bottom segment is green")
check(seg._segments[15][0].get_style_bg_color(0).to_int() == ui.BAD.to_int(), "and lit, shows it")
seg.set(-1)
check(seg.lit() == 0 and seg.level == 0.0, "a level below zero is zero")
check(seg._segments[15][0].get_style_bg_color(0).to_int() == ui.KEY.to_int(), "and every segment goes dark")

# -- the waveform ------------------------------------------------------------

wf = V.Waveform(col, 64, 41)
check(len(wf.columns) == 64 and all(c == (20, 20) for c in wf.columns), "silence is a flat line through the middle")
wf.set([32767, -32768] * 200)
check(all(c == (0, 40) for c in wf.columns), "a full-scale block spans the height: %r" % (wf.columns[:3],))
wf.set([16384] * 10)
check(len(wf.columns) == 64 and wf.columns[0][0] == wf.columns[0][1] < 20, "a short block still fills the width")

# -- busy --------------------------------------------------------------------

b = B.Busy(col)
check(b.row.has_flag(lv.obj.FLAG.HIDDEN) and not b.is_busy(), "busy starts hidden")
b.start("Checking...")
check(not b.row.has_flag(lv.obj.FLAG.HIDDEN) and b.spinner is not None, "start shows it turning")
check(b.text.get_text() == "Checking...", "with its text")
b.stop()
check(b.row.has_flag(lv.obj.FLAG.HIDDEN), "stop hides it")
check(b.spinner is None, "and ends its spinning")

if failures:
    print("%d of %d checks failed" % (len(failures), checks[0]))
    sys.exit(1)
print("ALL PASSED (%d checks)" % checks[0])
