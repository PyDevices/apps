# Play the sound module from a DAW

The sound module plays whatever MIDI reaches it, the way a hardware tone
module does. You set nothing up on it: each part's Bank Select and Program
Change pick the sound, so a DAW's own instrument-selection UI is enough. The
[reference](../reference/sound-module-midi.md) lists the banks.

You need the [apps repo installed](../get-started/install.md), a SoundFont, and a
virtual MIDI port your DAW can send to, such as a loopback port on Windows.

## Run it on a port

With `lib/`, audioinstruments' and audioeffects' `lib/` and omnipython's `midiports` on the path,
name the port by any part of its name:

```bash
python -m soundmodule.run --port "Sound module device side" --play
```

`--play` sends the sound to your sound card through `audiodev`, where the
interpreter has it. To record instead of play, write a WAV:

```bash
python -m soundmodule.run --port "Sound module device side" --wav take.wav --idle 3
```

`--idle 3` stops three seconds after the last MIDI byte. The run also stops
after `--seconds` (600 by default), or after `--wait` seconds if no MIDI ever
arrives, and then renders `--tail` seconds more so the reverb dies away in
the file. When it stops it prints what each channel played, and it exits
non-zero if no MIDI arrived.

Point your DAW's output at the other end of the port and press play.

## From MicroPython or CircuitPython under WSL

The unix interpreters under WSL cannot open a Windows MIDI port. Run
[`tools/bridge.py`](../../tools/bridge.py) on the Windows side to carry the
port through two files, and read them with `--pipe`:

```bash
python.exe tools/bridge.py --port "Sound module device side" --pipe \\wsl.localhost\Ubuntu\tmp\sm
micropython -m soundmodule.run --pipe /tmp/sm --wav song.wav --idle 4
```

The bridge stops when a file named `stop` appears in the folder, or after
`--seconds`.

## On a board

On MicroPython or CircuitPython on a microcontroller, the board is the USB
MIDI device: plug it into the computer, run the module on the board, and
send to the port the board shows up as ("CircuitPython Audio", on
CircuitPython). `--port` is ignored there, and `--play` uses the board's
`audio_out`:

```python
from soundmodule import run

run.main(["--play", "--idle", "4"])
```

A board plays General MIDI from the first SoundFont in `/usb/soundfonts` (a
USB flash drive, while one is mounted), `/sd/soundfonts`, `/soundfonts` or
`/data/soundfonts`, the folders the apps keep SoundFonts in. CircuitPython
on an ESP32-S3 needs USB MIDI turned on first, in `boot.py`, and a reset
after:

```python
import usb_hid
import usb_midi

usb_hid.disable()
usb_midi.enable()
```

If the notes arrive but a SoundFont part stays silent, and the run's last
error is "pystack exhausted", the board's CircuitPython has too small a
Python call stack for the SoundFont code: CircuitPython's own default is
2 KB, and making a drum kit takes about 1.7 KB of it. Give it 8 KB in
`settings.toml`, and reset the board:

```toml
CIRCUITPY_PYSTACK_SIZE=8192
```

## In a browser page

In Pyodide or MicroPython's WebAssembly port, await `main_async` from the
page instead of running the module. It reads every MIDI input the browser
lists (`--port` narrows that), and the browser asks for MIDI the first
time:

```python
from soundmodule import run

await run.main_async(["--play"])
```

A page has no SoundFont unless you put one in its file system, so the
General MIDI banks are silent there. Pick the module's own instruments with
Bank Select MSB 80 and a Program Change, as the
[reference](../reference/sound-module-midi.md) lists. The browser plays
sound only after a click or key press on the page.

## Ask the module what it is

Send MIDI's Identity Request (`F0 7E <id> 06 01 F7`) and the module answers
with an Identity Reply, so a DAW can find it. The reply's fields are in the
[reference](../reference/sound-module-midi.md#system-exclusive).

## Show the patch names in your DAW

A DAW can list every instrument's patches by name, and its macros on CC102 to
CC117, once it has a name file for the module. Write them:

```sh
python -m soundmodule.names --out names/
```

That writes `PyDevices Sound Module.midnam`, for DAWs that read MIDNAM files
(Ardour and Mixbus among them), and `PyDevices Sound Module.ins`, a Cakewalk
instrument definition (Cakewalk, SONAR). It also writes
`PyDevices Sound Module.reabank` for REAPER, which reads this format and not the
other two: in a MIDI editor's Bank/Program Select, or in Preferences under
MIDI Editor, pick it as the bank file, and a Program Change shows as the patch's
name ("Clavichord: Funk"). In the other DAWs, put the file where the DAW looks
for them, choose "PyDevices Sound Module" as the port's instrument, and each
patch's entry sends the Bank Select and Program Change that play it.

The names come from the `catalog.json` that audioinstruments and audioeffects
carry, so they match the versions you have installed. To write them from
another catalog, pass its file with `--instruments` or `--effects`. Each
instrument with macros also has a mode of its own (a device mode in the
MIDNAM, an instrument definition in the `.ins`) that names CC102 to CC117
after its macros; the default names them Macro 0 to Macro 15.
