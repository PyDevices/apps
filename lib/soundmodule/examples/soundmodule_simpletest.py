# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play a note on the sound module and save it as a WAV file.

Feeds the module the MIDI a keyboard would send: a bank select and program
change that pick one of audioinstruments' synths, then a note on and off.
It renders the sound into a WAV file and prints the instrument's name and
the loudest sample. Success is a peak well above zero and a file you can
play.

Needs: CPython or MicroPython with audiodsp's audio modules and
audioinstruments.

Run it:

    python soundmodule_simpletest.py

Tested on: CPython 3.12 and the unix port of MicroPython on Linux.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

import array

import audiocore
from soundmodule import engine, run

# Change these to match your setup.
FILENAME = "soundmodule_note.wav"
INSTRUMENT = "poly106"  # any name in engine.INSTRUMENTS
NOTE = 57  # MIDI note, A3
BLOCKS = 94  # blocks to render while the note is held, about half a second

# Make a module with sixteen parts, and a WAV file for what it plays.
module = engine.Module(run.RATE, run.CHANNELS, instruments=True)
wav = run.Wav(FILENAME, run.RATE, run.CHANNELS)

# Pick the instrument on channel 1 with bank select, then play the note.
program = engine.INSTRUMENTS.index(INSTRUMENT)
module.feed(bytes((0xB0, 0, engine.BANK_INSTRUMENTS, 0xB0, 32, 0, 0xC0, program, 0x90, NOTE, 100)))

# Render the held note, let it go, and render its release. Keep the peak.
peak = 0
for block in range(2 * BLOCKS):
    if block == BLOCKS:
        module.feed(bytes((0x80, NOTE, 0)))
    module.fill()
    data = bytes(audiocore.get_buffer(module.output)[1])
    wav.write(data)
    for sample in array.array("h", data):
        peak = max(peak, abs(sample))
wav.close()
print("%s: peak %d, %.2f s in %s" % (module.name(0), peak, wav.bytes / (2 * run.CHANNELS * run.RATE), FILENAME))
module.close()
