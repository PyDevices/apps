![Stompbox playing a clip through the Lead board: a black distortion pedal, a cabinet with a tan title band, a white digital delay and a blue reverb, with the distortion's knobs in the editor below](docs/images/stompbox.png)

# Stompbox

Play a guitar or a WAV clip through a board of up to four pedals, each an
[audioeffects](https://github.com/PyDevices/audioeffects) effect drawn in a
style that evokes the kind of pedal it models. It runs like the other apps
here: from the launcher, on a board, on a desktop interpreter or in a browser.

## Run it

You need audioeffects, and a firmware or interpreter built with audiodsp.
Without them, the app says so and goes no further. Copy this folder to
`/apps/stompbox` on a board and open Stompbox from Home. On a computer, run the
launcher from this repository's root:

```python
import applibs.app

applibs.app.run("stompbox")
```

## The board

The row across the top is the board, played left to right. Tap **+ Add** to
put a pedal on it, and tap a pedal to edit it below: its knobs, its patches,
◀ ▶ to move it along the board, **Change** to swap it for another effect and ✕
to take it off. The footswitch on each pedal switches it on or off, and an off
pedal is out of the signal path altogether.

The picker opens on a guitar set, kept in [pedals.txt](pedals.txt). "Show all"
adds the rest of the 45 effects. Each pedal says how much of real time it takes
where you run it, and on a board the app won't add a pedal that would put the
whole board past what the chip keeps up with.

**Boards** loads a starter board (Clean, Crunch, Lead, Ambient, from
[boards.json](boards.json)) or one you saved. The save button keeps the board as
it is, knobs and patches included, under a name you type.

## Foot controller

A MIDI foot controller switches the first four pedals. Out of the box the
switches are program changes 0 to 3 on channel 1, which is what many
four-switch controllers send. For anything else, tap **MIDI** and press each
switch in turn, for pedals 1 to 4: a controller change (momentary or latching),
a note or a program change. The app keeps what it learned.

It listens on every MIDI input the computer has, the USB MIDI devices on a
board, or the browser's Web MIDI. `STOMPBOX_MIDI` names one instead:
`windows:NAME` or `linux:NAME` (a port whose name holds NAME) or `usb_host`.
On a board it hears the links chosen for MIDI in in Connections (a paired
device over Bluetooth, a connected USB host), and opens no Bluetooth or USB
device link of its own. On an ESP32-S2 or S3 the USB host is left alone unless
you choose it there.

## Clips

On a computer the clips are in the Music folder's `guitar-clips`
(`%USERPROFILE%\Music\guitar-clips` on Windows), or the folder
`STOMPBOX_CLIPS` names. On a board they're in `/usb/guitar-clips` on a USB
flash drive, `/sd/guitar-clips`, `/guitar-clips` and `/data/guitar-clips`, all
in one list, and the drive and card are mounted read-only while the app is
open. The rest of the platforms are in
[where files go](../../lib/applibs/app/README.md#where-files-go). Each clip is read into memory, so a board's RAM
sets how long one can be.

## Live

Live appears where there's an input to open, and plays it through the board. On
a board, choose the USB microphone and headphones in Connections before opening
Stompbox. Without a USB microphone selected, Live uses the board's own input,
such as the ES7210 microphones on an ESP32-P4 panel. Turn Master down before
using a microphone near a speaker to avoid feedback.

On an ESP32-P4, select a USB microphone with a mono 48 kHz, 16-bit stream
to run the Lead starter in mono through Distortion, Cabinet and Digital
Delay. The 1620:0B21 adapter also uses this path because its two channels
carry the same microphone. Distortion runs at twice the sample rate.
Reverb uses three taps per side in stereo, with the same patches and
controls. The input holds about 21 ms of audio to cover gaps between
packet batches. Other boards, stereo inputs, saved presets and stereo
clips keep the default oversampling.

On Windows two settings choose the devices.

- `STOMPBOX_INPUT` is the capture endpoint's ID. The default input if unset.
- `STOMPBOX_OUT` is the speaker's. The default output if unset.

`STOMPBOX_LIVE`, set to anything, opens the app on Live. When the input and
output are one device they share a clock and the audio passes straight through.
On two devices, a drift resampler holds a ring buffer between them, and the
screen shows the latency.

In a browser, Live is the only input: there are no clips. Tap the page once and
the browser asks whether Stompbox may use your microphone.

## Level

The bar beside Master shows how loud the board's output is, in 2 dB steps from
-48 dB up to full scale. CLIP lights for a second when the output comes within
half a decibel of full scale. Both show the level before Master, so turning
Master down doesn't hide a clip: turn down a pedal's own level or gain.

## Measure it

[`tools/stompbox`](../../tools/stompbox) holds the desktop tools. `drive.py` runs
the app from a script: it builds a board, turns knobs, presses footswitches,
records what it plays, prints the level meter and saves the screen.
`chain_depth.py` measures what the software path holds, `roundtrip.py` sends a
click around a cable from output to input, and `c_path.py` and `drift_path.py`
time the C path on one and two clocks.
