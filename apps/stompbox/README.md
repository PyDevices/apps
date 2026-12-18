![Stompbox playing live through Overdrive: a green pedal with seven knobs and a large chrome footswitch, a patch picker above it, and the level meter, master and audio route below](docs/images/stompbox.png)

# Stompbox

Play a live input through one [audioeffects](https://github.com/PyDevices/audioeffects)
effect, drawn large as a pedal, with a big footswitch that takes the effect out
of the signal path. It runs like the other apps here: from the launcher, on a
board, on a desktop interpreter or in a browser. For a board of up to four
pedals, and clips to play through them, see MultiFX.

## Run it

You need audioeffects, and a firmware or interpreter built with audiodsp.
Without them, the app says so and goes no further. Copy this folder to
`/apps/stompbox` on a board and open Stompbox from Home. On a computer, run the
launcher from this repository's root:

```python
import applibs.app

applibs.app.run("stompbox")
```

The screen shows the pedal. Drag a knob to turn it, double-click to put it back.
Pick a patch from the list at the top. **Change** opens the picker: a guitar set
kept in [pedals.txt](pedals.txt), and "Show all" for every effect audioeffects
has. The pedal says how much of real time it takes where you run it, and on a
board the app won't pick an effect that goes past what the chip keeps up with.

## Bypass

The footswitch switches the effect off. A bypassed effect is out of the signal
path altogether, so what you hear is the input, as it came in. The face dims and
the light goes out. Bypass is off again the next time you open the app.

## Foot controller

A MIDI foot controller's first switch toggles bypass. Out of the box that is
program change 0 on channel 1. For any other switch, tap **MIDI** and press it:
a controller change (momentary or latching), a note or a program change. The
app keeps what it learned.

It listens on every MIDI input the computer has, the USB MIDI devices on a
board, or the browser's Web MIDI. `STOMPBOX_MIDI` names one instead:
`windows:NAME` or `linux:NAME` (a port whose name holds NAME) or `usb_host`. On a
board it hears the links chosen for MIDI in in Connections, and opens no
Bluetooth or USB device link of its own.

## Live

Stompbox plays the input to the output, and has no clips. On a board, choose
the USB microphone and headphones in Connections before opening it. Without a
USB microphone selected it uses the board's own input, such as the ES7210
microphones on an ESP32-P4 panel. A board with no audio input says so on
screen. Turn Master down before using a microphone near a speaker to avoid
feedback.

On Windows two settings choose the devices.

- `STOMPBOX_INPUT` is the capture endpoint's ID. The default input if unset.
- `STOMPBOX_OUT` is the speaker's. The default output if unset.

When the input and output are one device they share a clock and the audio
passes straight through. On two devices, a drift resampler holds a ring buffer
between them, and the screen shows the latency. In a browser, tap the page once
and the browser asks whether Stompbox may use your microphone.

## Level

The bar beside Master shows how loud the output is, in 2 dB steps from -48 dB up
to full scale. CLIP lights for a second when the output comes within half a
decibel of full scale. Both show the level before Master, so turning Master down
doesn't hide a clip: turn down the effect's own level or gain.

## What it keeps

The chosen effect, its knobs and patch, and the MIDI switch are kept between
runs, in the app's data folder (see
[where files go](../../lib/applibs/app/README.md#where-files-go)) as
`effect.json` and `switch.json`. Delete those to start over. Master isn't kept.

## Measure it

[`tools/stompbox`](../../tools/stompbox) holds `drive.py`, which runs the app
from a script on a desktop interpreter: it picks the effect, turns knobs,
presses the footswitch, records what it plays, prints the level meter and saves
the screen.

Made by [PyDevices](https://pydevices.com).
