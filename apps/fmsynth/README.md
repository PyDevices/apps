![FM Synth's operator 2 page: the envelope, the operator's knobs and the algorithm with operator 2 lit](docs/images/op2-800x480.png)

# FM Synth

FM Synth is the PyDevices app that plays a six-operator FM synthesizer from a
MIDI keyboard, with a patch editor on the screen and 32-voice banks you can
load and save. It reads banks in the classic 32-voice bulk-dump format, so
the patch libraries you already have play here. The sound is audiodsp's
`audiovoices`.

It needs a screen of at least 800 x 480. On a smaller one Home leaves it
out, and opening it some other way shows what it needs instead of the panel.

Runs on: Windows with CPython, desktop MicroPython under Home, and the
Waveshare ESP32-P4-WIFI6-DEV-KIT (800 x 480) under Home, installed with
`omip.install("apps")` on a firmware that has `audiovoices` and played over
Bluetooth MIDI. There a 16-note chord uses about half the time the sound
has to render, with no underruns.

## Install

On a board:

```python
import omip
omip.install("github:PyDevices/apps/apps/fmsynth")
```

Home then lists it under Audio. On a computer, install the apps and run it
from a clone of this repository:

```text
pip install --pre omnipython-apps
python apps/fmsynth/tools/run_desktop.py
```

That opens the panel in a window, plays through the computer's speakers and
listens on every MIDI input the computer has. With an
`omnipython-audiodsp` that has no `audiovoices`, the panel still runs, silent,
and says so under its name.

## Play it

Play a keyboard. With none plugged in, let the computer play it: on Windows,
the first line makes a loopback MIDI port, once, and the second plays a
37-second phrase into it (notes, a chord, pitch bend, the mod wheel, the
sustain pedal, program changes and a bank as system exclusive):

```text
python -m midiports.loopback
python apps/fmsynth/tools/play_midi.py
```

`--channel 5` sends the phrase on channel 5.

## The pages

![The BANK page: 32 voice pads, with TOWER BELL lit, and the file buttons below](docs/images/bank-800x480.png)

BANK holds the 32 voices as pads; FILE - and FILE + pick a bank file, and
LOAD, SAVE, STORE and INIT do what they say. ALGO shows who modulates whom,
with the algorithm, the feedback and each operator's level. OP 1 to OP 6
each have the operator's envelope, level, frequency, detune and keyboard
scaling; tap an operator in a diagram to go to its page. GLOBAL has the
pitch envelope, the LFO, transpose, the voice's name and the volume.
COMPARE plays the stored voice while you edit.

A bank you save goes to the app's data folder, and FILE - and FILE + step
through the banks there and in a `patches` folder beside the app. The bank
that comes with it, `patches/fmsynth-01.syx`, is original:
`tools/make_bank.py` builds it from readable definitions.

## What the header tells you

Between the name and the display:

- a meter of the level going to the audio out;
- the MIDI button. Its lamp flashes for each note that arrives: red when the
  note is played, amber when it came on a channel FM Synth isn't listening
  to. Its cap names the channel. Press it and pick OMNI (every channel) or
  1 to 16; notes, controllers, pitch bend and program changes on other
  channels are then ignored, and a bank or voice sent as system exclusive
  still arrives;
- under the name, `LOAD 12% U0`: what rendering the sound costs as a share of
  the time it has, and how many times the audio out ran short.

The lamp with no meter is a note that wasn't sounded, and neither means
nothing arrived.

## How loud it plays

The GLOBAL page's VOL knob sets it, from OFF through -41 dB up to +18 dB, a
dB a step. It starts at +12 dB, and a double-click puts it back there. It
belongs to the instrument, not to the voice, so it isn't saved in a bank and
it turns while COMPARE is on.

Each note leaves the engine quiet enough that sixteen can't clip. VOL turns
everything up, and a limiter after it holds what that would push over the
top at 1 dB under full scale, so a big chord is turned down smoothly instead
of clipping, and one note or a small chord goes through untouched.
`python apps/fmsynth/tools/render_volume.py OUT_DIR` renders a note and the bank's
loudest chords before and after:

![A note and two chords before and after the volume and limiter](docs/images/volume-desktop.png)

## What it remembers

The MIDI channel, the VOL knob, and the bank file and
voice you last played are kept in `settings.json` in the app's data folder:
`/data/fmsynth` on a board, applibs.app's data folder on a computer
(`~/.local/share/appkit/fmsynth` on Linux, `%LOCALAPPDATA%\appkit\fmsynth` on
Windows). A change is written once it has stood for two seconds. Delete the
file to start from the defaults; a damaged one is ignored, with a line
printed to say so. A bank that arrived as system exclusive has no file, so
the default bank opens instead.

## MIDI on a board

On a board, FM Synth plays every MIDI keyboard plugged into the board's USB
host port, and the board's own MIDI links chosen for MIDI in in Connections:
"Connected USB host", "Paired device over Bluetooth", or a "MIDI socket" where
the board has one. Choose another there while it plays and it moves to it.
To play it from a phone or a controller over Bluetooth, choose "Paired device
over Bluetooth": the board advertises BLE-MIDI under its own name.

On an ESP32-S2 or S3 the USB host port is the board's one USB port, the one a
computer and the REPL use, so FM Synth starts no USB host there. It hears a
keyboard plugged into that port only while something you chose runs the
host. `apps/fmsynth/tools/ble_phrase.py` plays a phrase into a board from a
Windows computer with Bluetooth.

[Apps](../../docs/reference/apps.md) · [Roadmap](../../ROADMAP.md)

Made by [PyDevices](https://pydevices.com).
