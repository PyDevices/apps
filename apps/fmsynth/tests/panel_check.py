# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Drive the whole panel with no window: every knob, button, pad and MIDI message.

    python panel_check.py SAVE_DIR [SHOT_DIR]
    micropython panel_check.py SAVE_DIR [SHOT_DIR]

Run it from outside the folder, with fmsynth's folder and controlkit on the
path. SAVE_DIR is an empty folder the SAVE button writes into. It turns
every encoder on every page and checks the voice's bytes changed at that
parameter's offset and nowhere else, presses every button, taps pads and
operator boxes with a pointer, and plays MIDI at the parser. It then picks
MIDI channels with the header's button, checks each kind of message is
played or ignored by channel, and watches the MIDI light, the meter and the
load readout, turns the VOLUME, plays over Bluetooth MIDI through a stand-in for
the radio, turned on with its pad, and last reopens the app after a pretend
reboot to check the settings file brought everything back. With SHOT_DIR it saves a picture of the
pads a board with Bluetooth shows. Prints
``RESULT OK``, or ``FAIL`` lines and exit status 1.
"""

import sys

import _headless
import lvgl as lv

save_dir = sys.argv[1]
WIDTH, HEIGHT = 800, 480
_headless.display(WIDTH, HEIGHT)
_headless.pointer()

import fmsynth  # noqa: E402
from fmsynth import algorithms  # noqa: E402
from fmsynth.panel_view import PAGES, _to_enc  # noqa: E402
from fmsynth.voice import Bank, Voice  # noqa: E402

failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL", what)


scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
panel = app.panel
editor = app.editor
engine = app.engine
check(engine.name in ("audiofm", "silent"), "engine name")
print("engine:", engine.name, "bank:", editor.file)


def diff(before, after):
    return [i for i in range(155) if before[i] != after[i]]


def sent():
    """The voice the engine was last handed."""
    return engine.synth.patch_bytes if engine.silent else engine.synth.patch.pack()


# ---- every page opens from its button, with a real tap ----------------------
for i, page in enumerate(PAGES):
    _headless.tap(*_headless.centre(panel.tabs[i].cap))
    check(panel.page == page, "the %s button opens its page (got %s)" % (page, panel.page))

# ---- every encoder edits its own byte ----------------------------------------
turned = 0
for page in PAGES[1:]:
    panel.show(page)
    key = panel._page_key()
    for knob in panel._page_knobs[key]:
        if knob.where in ("name", "app"):
            continue
        if knob.where == "voice":
            offset = Voice.offset(knob.name)
        else:
            number = panel.op if knob.where == "op" else knob.where
            offset = editor.voice.op(number).offset(knob.name)
        for target in (knob.top, 0, knob.top // 2 + 1):
            before = editor.voice.to_bytes()
            knob.enc._change(_to_enc(target, knob.top))
            after = editor.voice.to_bytes()
            what = "%s %s -> %d" % (page, knob.name, target)
            check(after[offset] == target, "%s: byte %d is %d" % (what, offset, after[offset]))
            check(diff(before, after) in ([], [offset]), "%s changed bytes %r" % (what, diff(before, after)))
            check(sent() == after, "%s reached the engine" % what)
            check(knob.enc.value == _to_enc(target, knob.top), "%s: the ring shows it" % what)
            turned += 1
print("turned", turned, "encoder values")
# 8 on the algorithm page, 20 for each of six operators, 15 on the global page
# (its name and volume knobs aside).
check(turned == 3 * (8 + 6 * 20 + 15), "every encoder was turned (%d)" % turned)

# ---- the envelope views follow their encoders ---------------------------------
panel.show("op3")
knobs = panel._page_knobs["op"]
knobs[0].enc._change(_to_enc(45, 99))
knobs[5].enc._change(_to_enc(61, 99))
view = panel._built["op_view"]
check(view.rates[0] == 45 and view.levels[1] == 61, "the envelope view took the rate and the level")
check(view.selected == 1, "the stage being edited is lit")
check(editor.voice.op(3).get("rate1") == 45 and editor.voice.op(3).get("level2") == 61, "operator 3 was edited")
panel.show("global")
panel._page_knobs["global"][4].enc._change(_to_enc(80, 99))
check(panel._built["pitch_view"].levels[0] == 80, "the pitch envelope view took the level")

# ---- a real drag turns an encoder ------------------------------------------------
panel.show("algo")
feedback = panel._page_knobs["algo"][1]
feedback.enc._change(0)
x, y = _headless.centre(feedback.enc.obj)
_headless.touch(x, y, True)
for step in range(1, 11):
    _headless.touch(x, y - step * 20, True)
_headless.touch(x, y - 200, True, ms=80)
_headless.touch(x, y - 200, False)
check(editor.voice.get("feedback") == 7, "dragging FEEDBACK up 200 pixels reaches 7 (got %d)"
      % editor.voice.get("feedback"))

# ---- the algorithm encoder redraws the diagram, and a box opens its operator ----
algorithm = panel._page_knobs["algo"][0]
for number in (1, 16, 32):
    algorithm.enc._change(_to_enc(number - 1, 31))
    diagram = panel._built["algo_diagram"]
    check(editor.voice.get("algorithm") == number - 1, "algorithm %d set" % number)
    check(tuple(diagram.carriers) == tuple(algorithms.carriers(number)), "the diagram shows algorithm %d" % number)
algorithm.enc._change(_to_enc(4, 31))
scope.run(2)
_headless.tap(*_headless.centre(panel._built["algo_diagram"].node(4)))
check(panel.page == "op4", "tapping operator 4's box opens its page (got %s)" % panel.page)
check(panel._built["op_diagram"].selected == 4, "the operator page's diagram lights operator 4")

# ---- the toggles -----------------------------------------------------------------
before = editor.voice.to_bytes()
_headless.tap(*_headless.centre(panel._built["fixed"].cap))
after = editor.voice.to_bytes()
check(diff(before, after) == [editor.voice.op(4).offset("fixed")], "FIXED HZ flips operator 4's mode")
panel.show("global")
for name in ("lfo_sync", "key_sync"):
    before = editor.voice.to_bytes()
    _headless.tap(*_headless.centre(panel._built[name].cap))
    check(diff(before, editor.voice.to_bytes()) == [Voice.offset(name)], "%s flips its byte" % name)

# ---- the name ----------------------------------------------------------------------
pos, letter = panel._page_knobs["global"][-3], panel._page_knobs["global"][-2]
for i, char in enumerate("PANEL TEST"):
    pos.enc._change(_to_enc(i, 9))
    letter.enc._change(_to_enc(ord(char) - 32, 94))
check(editor.voice.name == "PANEL TEST", "the name was typed (got %r)" % editor.voice.name)
check(editor.voice.to_bytes()[145:155] == b"PANEL TEST", "the name is at bytes 145 to 154")

# ---- the volume ---------------------------------------------------------------------
# The last knob on the global page: it isn't part of the voice, it reaches the
# engine in dB, and it is kept like the channel.
from fmsynth.app import VOLUME_STEP, VOLUME_STEPS, volume_db, volume_text  # noqa: E402
from fmsynth.engine import VOLUME_DEFAULT, VOLUME_MAX, VOLUME_MIN  # noqa: E402

volume = panel._page_knobs["global"][-1]
check(volume.where == "app" and volume.name == "volume" and volume.top == VOLUME_STEPS, "the last global knob is VOLUME")
check((volume_db(0), volume_db(1), volume_db(VOLUME_STEP), volume_db(VOLUME_STEPS))
      == (None, VOLUME_MIN, VOLUME_DEFAULT, VOLUME_MAX), "its steps are off, then a dB each up to the top")
check((volume_text(0), volume_text(VOLUME_STEP), volume_text(VOLUME_STEP - 12), volume_text(VOLUME_STEP - 14))
      == ("OFF", "+12dB", "0dB", "-2dB"), "and read in dB")
check(app.volume == VOLUME_STEP and engine.volume == VOLUME_DEFAULT == 12, "the volume starts at +12 dB (%r)" % engine.volume)
check(volume.enc.legend.get_text() == "VOL +12DB", "its legend says so (%r)" % volume.enc.legend.get_text())
check(volume.enc.value == _to_enc(VOLUME_STEP, VOLUME_STEPS), "and its ring shows it")
if not engine.silent:
    check(engine.output is not engine.synth and engine.output is engine._limiter, "the limiter stands after the synth")
for step, db, legend in ((VOLUME_STEPS, 18, "VOL +18DB"), (0, None, "VOL OFF"), (30, -12, "VOL -12DB")):
    before = editor.voice.to_bytes()
    volume.enc._change(_to_enc(step, VOLUME_STEPS))
    what = "volume step %d" % step
    check(app.volume == step and engine.volume == db, "%s reaches the engine as %r dB (%r)" % (what, db, engine.volume))
    check(volume.enc.legend.get_text() == legend, "%s: the legend reads %s (%r)" % (what, legend, volume.enc.legend.get_text()))
    check(volume.enc.value == _to_enc(step, VOLUME_STEPS), "%s: the ring shows it" % what)
    check(editor.voice.to_bytes() == before, "%s leaves the voice alone" % what)
    check(scope.store().get("volume") == step, "%s is kept" % what)
check(panel.display.text(1).split() == ["VOLUME", "-12DB"], "the display names it (%r)" % panel.display.text(1))
check(panel.default_value(volume.enc.index) == _to_enc(VOLUME_STEP, VOLUME_STEPS), "a double-click goes back to +12 dB")
for bad in (-1, VOLUME_STEPS + 1):
    try:
        app.set_volume(bad)
        check(False, "volume step %d is refused" % bad)
    except ValueError:
        pass
app.set_volume(VOLUME_STEP)
check(volume.enc.legend.get_text() == "VOL +12DB" and engine.volume == 12, "set from outside, the knob follows")

# ---- compare, store, pads ----------------------------------------------------------
check(editor.edited, "the voice reads as edited")
_headless.tap(*_headless.centre(panel.compare.cap))
check(editor.comparing and sent() == editor.stored.to_bytes(), "COMPARE plays the stored voice")
panel.show("algo")
held = editor.edit.to_bytes()
panel._page_knobs["algo"][1].enc._change(0)
panel._page_knobs["algo"][3].enc._change(5)
check(editor.edit.to_bytes() == held, "an encoder edits nothing while comparing")
panel.show("global")
volume.enc._change(_to_enc(VOLUME_STEP + 2, VOLUME_STEPS))
check(engine.volume == 14 and editor.edit.to_bytes() == held, "but the volume still turns")
app.set_volume(VOLUME_STEP)
panel.show("algo")
_headless.tap(*_headless.centre(panel.compare.cap))
check(not editor.comparing and sent() == editor.edit.to_bytes(), "COMPARE again plays the edit")

panel.show("bank")
edited = editor.edit.to_bytes()
slot = editor.slot
buttons = dict(zip(("prev", "next", "load", "save", "store", "init"), panel._built["bank_buttons"]))
_headless.tap(*_headless.centre(buttons["store"].cap))
check(editor.bank[slot].to_bytes() == edited and not editor.edited, "STORE puts the edit in the bank")
_headless.tap(*_headless.centre(panel._built["pads"].pad(20)))
check(editor.slot == 20 and sent() == editor.bank[20].to_bytes(), "tapping pad 21 chooses voice 21")
check(panel._built["pads"].colors[20] is not None and panel._built["pads"].colors[slot] is None, "pad 21 is lit")

# ---- save, change, load back ---------------------------------------------------------
_headless.tap(*_headless.centre(buttons["save"].cap))
saved = editor.bank.to_sysex()
files = editor.files()
check(any(path.startswith(save_dir) for _name, path in files), "SAVE wrote a bank into the save folder")
_headless.tap(*_headless.centre(buttons["init"].cap))
_headless.tap(*_headless.centre(buttons["store"].cap))
check(editor.bank.to_sysex() != saved, "the bank in memory changed")
_headless.tap(*_headless.centre(buttons["next"].cap))
_headless.tap(*_headless.centre(buttons["prev"].cap))
_headless.tap(*_headless.centre(buttons["load"].cap))
check(editor.bank.to_sysex() == saved, "LOAD brought the saved bank back")
check(editor.bank[slot].to_bytes() == edited, "the stored edit survived the file")

# ---- MIDI ----------------------------------------------------------------------------
def play(data):
    data = bytes(data)
    for i in range(0, len(data), 64):
        part = data[i:i + 64]
        app.parser.feed(part, len(part))


play([0xC0, 5])
check(editor.slot == 5 and panel._built["pads"].colors[5] is not None, "a program change chooses voice 6")
play([0x90, 60, 100, 0xE0, 0, 96, 0xB0, 1, 127, 0xB0, 64, 127, 0x80, 60, 0, 0xB0, 64, 0])
if engine.silent:
    log = engine.synth.log
    check(("press", 60, 100) in log and ("release", 60) in log, "the note reached the engine")
    check(engine.synth.pitch_bend == 0.5, "pitch bend reached the engine (%r)" % engine.synth.pitch_bend)
    check(engine.synth.mod_wheel == 1.0 and engine.synth.sustain is False, "mod wheel and sustain reached the engine")
other = Bank()
other[5].name = "MIDI BANK"
other[5].set("algorithm", 31)
play(other.to_sysex())
check(editor.voice.name == "MIDI BANK" and sent()[134] == 31, "a bank sent as SysEx loads and plays")
check(panel.display.text(0).startswith("06 MIDI BANK"), "the display shows it (%r)" % panel.display.text(0))
single = Voice()
single.name = "ONE VOICE"
play(single.to_sysex())
check(editor.voice.name == "ONE VOICE", "a single voice sent as SysEx becomes the edit")
bad = bytearray(other.to_sysex())
bad[99] ^= 1
play(bad)
check(editor.voice.name == "ONE VOICE", "a bank with a bad checksum changes nothing")

# ---- the MIDI channel ---------------------------------------------------------------------
calls = []


def spy(name):
    real = getattr(engine, name)

    def call(*args):
        calls.append((name,) + args)
        return real(*args)

    setattr(engine, name, call)


for name in ("press", "release", "release_all", "pitch_bend", "mod_wheel", "sustain"):
    spy(name)


def everything(channel):
    """A note, the mod wheel, a bend and a program change on *channel*, 1 to 16."""
    c = channel - 1
    del calls[:]
    editor.select(0)
    play([0x90 | c, 62, 90, 0xB0 | c, 1, 64, 0xB0 | c, 64, 127, 0xE0 | c, 0, 96, 0xC0 | c, 9, 0x80 | c, 62, 0,
          0xB0 | c, 64, 0])
    heard = set(call[0] for call in calls)
    return heard, editor.slot


ALL = {"press", "release", "pitch_bend", "mod_wheel", "sustain"}
check(app.channel == 0 and panel.channel == 0, "the app starts on every channel")
check(panel.meter is not None and panel.midi_button is not None, "the meter and the MIDI button fit the header")
check(panel._channel_text.get_text() == "OMNI", "the MIDI button says OMNI")
for channel in (1, 5, 10, 16):
    heard, slot = everything(channel)
    check(heard == ALL and slot == 9, "on OMNI channel %d plays (%r, slot %d)" % (channel, sorted(heard), slot))

# Chosen with real taps: the MIDI button opens the pads, a pad picks the channel.
panel.show("algo")
_headless.tap(*_headless.centre(panel.midi_button.cap))
scope.run(2)
check(panel.channels_open, "the MIDI button opens the channel pads")
check(panel._built["channel_pads"].colors[0] is not None, "the OMNI pad is lit")
_headless.tap(*_headless.centre(panel._built["channel_pads"].pad(5)))
check(app.channel == 5 and panel.channel == 5, "tapping pad 5 listens on channel 5 (got %r)" % (app.channel,))
check(not panel.channels_open and panel.page == "algo", "and the page comes back")
check(panel._channel_text.get_text() == "CH 5", "the MIDI button says CH 5")
check(panel.display.text(1).startswith("MIDI CH 5"), "the display says so (%r)" % panel.display.text(1))
check(scope.store().get("channel") == 5, "the choice is kept for the next time the app opens")
for channel in range(1, 17):
    heard, slot = everything(channel)
    if channel == 5:
        check(heard == ALL and slot == 9, "channel 5 plays on channel 5 (%r, slot %d)" % (sorted(heard), slot))
    else:
        check(not heard and slot == 0, "channel %d is ignored on channel 5 (%r, slot %d)"
              % (channel, sorted(heard), slot))
# System exclusive has no channel: a voice still arrives.
single.name = "ANY CHANNL"
play(single.to_sysex())
check(editor.voice.name == "ANY CHANNL", "a voice sent as SysEx arrives whatever the channel")
# A note held when the channel changes is let go.
play([0x94, 64, 100])
del calls[:]
_headless.tap(*_headless.centre(panel.midi_button.cap))
scope.run(2)
check(panel._built["channel_pads"].colors[5] is not None, "pad 5 is lit")
_headless.tap(*_headless.centre(panel._built["channel_pads"].pad(16)))
check(app.channel == 16 and ("release_all",) in calls, "changing channel releases what sounds")
heard, slot = everything(5)
check(not heard and slot == 0, "channel 5 is ignored on channel 16")
heard, slot = everything(16)
check(heard == ALL and slot == 9, "channel 16 plays on channel 16")
# BACK and a page button both close the pads and change nothing.
_headless.tap(*_headless.centre(panel.midi_button.cap))
scope.run(2)
_headless.tap(*_headless.centre(panel._built["channel_pads"].pad(17)))
check(not panel.channels_open and app.channel == 16, "BACK closes the pads")
_headless.tap(*_headless.centre(panel.midi_button.cap))
scope.run(2)
_headless.tap(*_headless.centre(panel.tabs[0].cap))
check(not panel.channels_open and panel.page == "bank" and app.channel == 16, "a page button closes the pads")
try:
    app.set_channel(17)
    check(False, "channel 17 is refused")
except ValueError:
    pass

# ---- the MIDI light --------------------------------------------------------------------------
theme = panel.theme
scope.run(40)
check(panel.midi_button.lamp.rgb is None, "the MIDI light is out with nothing arriving")
play([0x9F, 60, 100])
scope.run(11)
check(panel.midi_button.lamp.rgb == theme["led_on"], "a note on the channel lights the MIDI light (%r)"
      % (panel.midi_button.lamp.rgb,))
play([0x8F, 60, 0])
scope.run(40)
check(panel.midi_button.lamp.rgb is None, "and it goes out again")
play([0x90, 60, 100])
scope.run(11)
check(panel.midi_button.lamp.rgb == theme["amber"], "a note on another channel lights it amber (%r)"
      % (panel.midi_button.lamp.rgb,))
scope.run(40)
check(panel.midi_button.lamp.rgb is None, "and that goes out too")
play([0xBF, 1, 10])
scope.run(11)
check(panel.midi_button.lamp.rgb is None, "a controller alone doesn't light it")

# ---- the meter and the load readout, from the engine's seam ------------------------------------
app.set_channel(0)


class FakeMonitor:
    """Stands where the engine's monitor does: the peak and load it is told."""

    def __init__(self):
        self.peak = 0.0
        self.readout = (None, None, 0)

    def levels(self):
        return self.peak, self.peak

    def load(self):
        return self.readout

    def detach(self):
        pass


if engine.monitor is not None:
    # Real sound on a real audio out: a note moves the meter and the load is read.
    # The audio runs on the wall clock, so each step waits until the meter
    # gets there, up to a deadline: a voice's release tail, or a busy
    # machine, can take longer than any fixed wait.
    import time

    def wait_for(ready, seconds, hold=0):
        """Run the scope until *ready()* has held for *hold* seconds, at most
        *seconds*; return when it last became true, from the start."""
        start = since = time.time()
        while time.time() - start < seconds:
            now = time.time()
            if not ready():
                since = now
            elif now - since >= hold:
                break
            scope.run(1)
            time.sleep(0.01)
        return since - start

    # The notes the MIDI checks played can still be sounding: what's
    # silence here is a meter that stays empty for half a second.
    quiet = wait_for(lambda: panel.meter.level == 0.0, 5, hold=0.5)
    check(panel.meter.level == 0.0, "the meter is empty in silence (%r)" % panel.meter.level)
    play([0x90, 60, 110])
    rise = wait_for(lambda: panel.meter.level >= 0.5, 3)
    up = panel.meter.level
    check(up >= 0.5, "a note moves the meter with real sound (%r)" % up)
    wait_for(lambda: engine.load()[0] is not None, 3)
    wait_for(lambda: panel.subtitle.get_text() != "LOAD --", 3)
    load = engine.load()
    check(load[0] is not None and 0 <= load[0] < 100, "the load is measured (%r)" % (load,))
    check(panel.subtitle.get_text().startswith("LOAD ") and panel.subtitle.get_text() != "LOAD --",
          "the readout shows it (%r)" % panel.subtitle.get_text())
    play([0x80, 60, 0, 0xB0, 120, 0])
    fall = wait_for(lambda: panel.meter.level == 0.0, 5, hold=0.5)
    check(panel.meter.level == 0.0, "the meter falls back to empty (%r)" % panel.meter.level)
    print("real sound: meter %.2f, load %r, readout %r; quiet in %.2f s, up in %.2f s, empty in %.2f s"
          % (up, load, panel.subtitle.get_text(), quiet, rise, fall))
    engine.monitor.detach()
real_monitor = engine.monitor
fake = engine.monitor = FakeMonitor()
why, engine.why = engine.why, None


def meter_ticks(count):
    """Run the scope until the meter's timer has fired *count* more times.

    The waits above run on the wall clock, which leaves the timer's phase
    anywhere: a fixed number of rounds can hold one tick or two.
    """
    timer = app._meter_timer
    for _ in range(count):
        while scope.now + 10 < timer.due:
            scope.run(1)
        scope.run(1)


scope.run(60)
check(panel.meter.level == 0.0, "the meter is empty with no sound")
check(panel.subtitle.get_text() == "LOAD --", "the readout waits for a measure (%r)" % panel.subtitle.get_text())
fake.peak = 0.5
meter_ticks(1)
check(panel.meter.level == 17 / 20, "a -6 dB peak shows 17 of 20 steps (%r)" % panel.meter.level)
fake.peak = 0.0
meter_ticks(1)
check(panel.meter.level == 15 / 20, "it falls two steps a tick (%r)" % panel.meter.level)
meter_ticks(1)
check(panel.meter.level == 13 / 20, "and two more the next (%r)" % panel.meter.level)
meter_ticks(10)
check(panel.meter.level == 0.0, "and reaches empty")
fake.readout = (37, 52, 4)
scope.run(51)
check(panel.subtitle.get_text() == "LOAD 37% U4", "the readout shows the load and the underruns (%r)"
      % panel.subtitle.get_text())
engine.why = why

# ---- the channel is still chosen when the app opens again --------------------------------------
app.set_channel(11)
scope.close()
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
check(app.channel == 11 and app.panel._channel_text.get_text() == "CH 11",
      "the app opens on the channel it was left on")
check(not app.hears(0) and app.hears(10), "and listens only there")
check(app.panel._pads == 18, "with no Bluetooth there are 18 pads")

# ---- Bluetooth MIDI, on a board that has it: a stand-in for the radio -----------------------------
import _fake_ble  # noqa: E402
from fmsynth import midi as midi_module  # noqa: E402

fake_ble = _fake_ble.install()
midi_module.ble_available = lambda: True
scope.close()
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
panel = app.panel
editor = app.editor
engine = app.engine
check(app.ble_ok and app.inputs.ble is None and not fake_ble.made, "Bluetooth is off until it's turned on")
_headless.tap(*_headless.centre(panel.midi_button.cap))
grid = panel._built["channel_pads"]
check(len(grid.colors) == 21, "with Bluetooth there are 21 pads (%d)" % len(grid.colors))
check(grid._labels[19].get_text() == "BT NEW" and grid._labels[20].get_text() == "BACK", "BT NEW, then BACK")
check(grid.colors[11] is not None and grid.colors[17] is not None and grid.colors[18] is None,
      "pad 11 and BT OFF are lit")
if len(sys.argv) > 2:
    _headless.save_raw("%s/channels-bluetooth-%dx%d.raw" % (sys.argv[2], WIDTH, HEIGHT))
_headless.tap(*_headless.centre(grid.pad(18)))
check(not panel.channels_open, "BT ON closes the pads")
check(len(fake_ble.made) == 1 and app.inputs.ble is fake_ble.made[0], "and turns Bluetooth MIDI on")
link = fake_ble.made[0]
check(link.name == "fmsynth", "advertised as fmsynth (%r)" % (link.name,))
check(panel.display.text(1).strip() == "BLUETOOTH ON", "the display says so (%r)" % panel.display.text(1))
check(app.channel == 11, "the channel is left alone")
engine.load = lambda: (12, 20, 0)
engine.why = None  # the readout is the engine's reason while it has one
scope.run(51)
check(panel.subtitle.get_text() == "BT? 12% U0", "the readout shows it waiting (%r)"
      % panel.subtitle.get_text())
check(not link.connect(None), "a device whose address the radio didn't give is refused, "
      "even before one is remembered")
check(scope.store().get("ble_peer") is None, "and isn't remembered")
check(link.connect("aa:bb:cc:00:00:01"), "the first device to connect is let in")
scope.run(51)
check(panel.subtitle.get_text() == "BT 12% U0", "and connected (%r)" % panel.subtitle.get_text())
check(scope.store().get("ble_peer") == "aa:bb:cc:00:00:01", "and remembered (%r)" % scope.store().get("ble_peer"))


def over_ble(*messages):
    """Send *messages* over the stand-in link; return what reached the engine."""
    calls = []
    saved = engine.press, engine.release, engine.mod_wheel, engine.pitch_bend
    engine.press = lambda note, velocity=100: calls.append(("press", note, velocity))
    engine.release = lambda note: calls.append(("release", note))
    engine.mod_wheel = lambda value: calls.append(("mod_wheel",))
    engine.pitch_bend = lambda value: calls.append(("pitch_bend",))
    for message in messages:
        link.send(message)
    scope.run(11)
    engine.press, engine.release, engine.mod_wheel, engine.pitch_bend = saved
    return calls


theme = panel.theme
got = over_ble((0x9A, 60, 100), (0xBA, 1, 64), (0xEA, 0, 96), (0x8A, 60, 0))
check(got == [("press", 60, 100), ("mod_wheel",), ("pitch_bend",), ("release", 60)],
      "channel 11 over Bluetooth plays on channel 11 (%r)" % (got,))
check(panel.midi_button.lamp.rgb == theme["led_on"], "and lights the MIDI light (%r)" % (panel.midi_button.lamp.rgb,))
scope.run(40)
check(panel.midi_button.lamp.rgb is None, "which goes out")
slot = editor.slot
got = over_ble((0x90, 60, 100), (0xB0, 1, 64), (0xE0, 0, 96), (0xC0, (slot + 3) % 32), (0x80, 60, 0))
check(not got and editor.slot == slot, "channel 1 over Bluetooth is ignored on channel 11 (%r)" % (got,))
check(panel.midi_button.lamp.rgb == theme["amber"], "and lights the MIDI light amber (%r)"
      % (panel.midi_button.lamp.rgb,))
other = Bank()
other[editor.slot].name = "BLUE BANK"
link.send(other.to_sysex())
scope.run(4)
check(editor.voice.name == "BLUE BANK", "a bank sent as SysEx over Bluetooth loads whatever the channel (%r)"
      % (editor.voice.name,))
app.set_channel(0)
got = over_ble((0x93, 62, 90))
check(got == [("press", 62, 90)], "on OMNI every channel plays")

# A note held when the link drops, and one held when Bluetooth is turned off, are let go.
released = []
release = engine.release
engine.release = released.append
link.drop()
scope.run(2)
check(released == [62], "a dropped link releases what it held (%r)" % (released,))
# A controller that connects by itself to any BLE-MIDI device is turned away,
# and so is one whose address the radio didn't give; the one remembered isn't.
check(not link.connect("9a:3a:d0:f4:1c:03"), "another device is refused")
check(not link.connect(None), "so is one with no address")
check(link.state == "advertising" and link.refused == 3, "and the board keeps advertising (%r)" % (link.state,))
scope.run(51)
check(panel.display.text(1).strip() == "BT REFUSED", "the display says so (%r)" % panel.display.text(1))
check(link.connect("aa:bb:cc:00:00:01"), "the remembered one is let back in")
link.send((0x90, 65, 90))
scope.run(2)
_headless.tap(*_headless.centre(panel.midi_button.cap))
check(grid.colors[18] is not None and grid.colors[17] is None, "BT ON is lit while it's on")
_headless.tap(*_headless.centre(grid.pad(17)))
check(link.closed and app.inputs.ble is None, "BT OFF turns Bluetooth MIDI off")
check(released == [62, 65], "and releases what it held (%r)" % (released,))
engine.release = release
scope.run(51)
check(panel.subtitle.get_text() == "LOAD 12% U0", "the readout drops BT (%r)" % panel.subtitle.get_text())

# BT NEW drops the device connected, forgets it and turns it away, and the
# next device to connect is the one remembered.
app.set_ble(True)
link = fake_ble.made[-1]
check(link.connect("aa:bb:cc:00:00:01"), "the remembered device connects")
_headless.tap(*_headless.centre(panel.midi_button.cap))
_headless.tap(*_headless.centre(grid.pad(19)))
check(link.closed and app.inputs.ble is fake_ble.made[-1] and not app.inputs.ble.closed,
      "BT NEW drops the link and advertises again")
link = fake_ble.made[-1]
check(scope.store().get("ble_peer") is None, "it forgets the device")
check(panel.display.text(1).strip() == "BT NEW DEVICE", "the display says so (%r)" % panel.display.text(1))
check(not link.connect("aa:bb:cc:00:00:01"), "the device dropped is turned away")
check(link.connect("aa:bb:cc:00:00:02"), "a new one is let in")
check(scope.store().get("ble_peer") == "aa:bb:cc:00:00:02", "and remembered")
link.drop()
check(link.connect("aa:bb:cc:00:00:01") is False, "and only it plays from then on")
app.set_ble(False)

# Left on, it comes back on when the app opens again; a radio that won't start is said.
app.set_ble(True)
check(scope.store().get("ble") is True, "the choice is kept")
app.set_volume(VOLUME_STEP - 9)
made = len(fake_ble.made)
scope.close()
check(fake_ble.made[-1].closed, "closing the app turns the radio off")
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
check(len(fake_ble.made) == made + 1 and app.inputs.ble is fake_ble.made[-1], "the app opens with Bluetooth MIDI on again")
check(app.panel.bluetooth is True, "and its pad lit")
check(app.volume == VOLUME_STEP - 9 and app.engine.volume == 3, "and at the volume it was left at (%r)" % app.engine.volume)
app.panel.show("global")
check(app.panel._page_knobs["global"][-1].enc.legend.get_text() == "VOL +3DB", "which its knob shows")
app.set_ble(False)
fake_ble.refuse.append(MemoryError("no room"))
app.set_ble(True)
check(app.inputs.ble is None and scope.store().get("ble") is False and app.panel.bluetooth is False,
      "a radio that won't start leaves Bluetooth off")
check(app.panel.display.text(1).strip() == "NO BLUETOOTH", "and the display says so (%r)"
      % app.panel.display.text(1))

# ---- a reboot: nothing in RAM, only settings.json is left -------------------------------
fake_ble.refuse.clear()
app.set_channel(5)
app.set_ble(True)
app.set_volume(VOLUME_STEP - 6)
app.editor.select(3)
bank_file = app.editor.file
scope.close()
_headless._stores.clear()
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
check(app.channel == 5 and app.panel.channel == 5, "after a reboot the channel is back (%r)" % app.channel)
check(app.inputs.ble is not None and app.panel.bluetooth is True, "and Bluetooth MIDI is on again")
check(app.volume == VOLUME_STEP - 6 and app.engine.volume == 6, "and the volume (%r)" % app.engine.volume)
check(app.editor.file == bank_file and app.editor.slot == 3, "and the bank and slot (%r, %r)"
      % (app.editor.file, app.editor.slot))
check(app.prefs.get("ble_peer") == "aa:bb:cc:00:00:02", "and the device remembered (%r)" % app.prefs.get("ble_peer"))
check(not app.inputs.ble.connect("9a:3a:d0:f4:1c:03"), "which alone may connect")
app.set_ble(False)
scope.close()
_headless._stores.clear()
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
check(app.inputs.ble is None and app.panel.bluetooth is False, "left off, Bluetooth stays off after a reboot")
scope.close()

# A broken file: the defaults, and nothing turned on.
with open(save_dir.rstrip("/") + "/settings.json", "w") as f:
    f.write('{"channel": 5, "ble": tr')
_headless._stores.clear()
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
check(app.channel == 0 and app.volume == VOLUME_STEP and app.inputs.ble is None and app.editor.slot == 0,
      "a broken settings file gives the defaults (%r %r %r)" % (app.channel, app.volume, app.editor.slot))

scope.close()

# ---- two wheels on a computer: the main one moves focus, the tilt wheel turns -------------
calls = []


class _Wheels:
    def set_wheel_mapping(self, **kw):
        calls.append(kw)


_had_driver = sys.modules.get("display_driver")
sys.modules["display_driver"] = _Wheels()
if lv.group_get_default() is None:
    lv.group_create().set_default()
scope = _headless.Scope(WIDTH, HEIGHT, data_dir=save_dir)
app = fmsynth.main(scope)
scope.run(10)
group = app.panel.group
check(calls[:1] == [dict(adjust_axis="v", adjust_sign=1, navigate=True, navigate_sign=1)],
      "on a computer the main wheel turns and the tilt wheel moves focus (%r)" % calls)
check(group.get_editing(), "the group starts in edit mode, so the turning wheel turns")
group.focus_next()
group.focus_next()
check(group.get_editing(), "and stays in it after focus moves on")
app.panel.show("algo")
x, y = _headless.centre(app.panel._page_knobs["algo"][1].enc.obj)
_headless.touch(x, y, True)
_headless.touch(x, y, False)
group.set_editing(False)  # as a tap on a control that doesn't edit leaves it
lv.group_focus_obj(app.panel._page_knobs["algo"][2].enc.obj)
check(group.get_editing(), "and goes back into it when focus lands on an encoder")
scope.close()
check(calls[-1]["navigate"] is False and calls[-1]["adjust_axis"] == "v", "closing puts the one wheel back (%r)" % calls)
if _had_driver is None:
    del sys.modules["display_driver"]
else:
    sys.modules["display_driver"] = _had_driver
if failures:
    print("RESULT FAIL", len(failures))
    sys.exit(1)
print("RESULT OK")
