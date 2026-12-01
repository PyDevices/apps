# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Edit a song with ops and keep two copies of it in step.

Makes a new project, then changes its tempo and writes a bass line with
ops, applying each op to two copies as a device and its front panel would.
It prints the bass line, what plays in the first bar, and whether the two
copies still match. Success is "copies match: True".

Needs: CPython or MicroPython.

Run it:

    python songmodel_simpletest.py

Tested on: CPython 3.12 and the unix port of MicroPython on Linux.

Also on OmniPython 0.8.2.dev9: micropython and circuitpython on Linux,
micropython.exe and circuitpython.exe on Windows 11, and its MicroPython
firmware on a Waveshare ESP32-P4-WIFI6-DEV-KIT.
"""

from songmodel import model

# Change these to match your setup.
TEMPO = 96.0  # beats per minute
BASS_NOTES = (36, 36, 43, 41)  # MIDI notes, one a beat

# Make the device's project, and a copy of it for the panel.
device = model.new_project()
panel = model.apply(model.new_project(), {"op": "replace", "value": device})
bass = device["tracks"][1]

# Each change is an op: set the tempo, then add a note on each beat.
ops = [{"op": "set", "path": ["tempo"], "value": TEMPO}]
for beat, pitch in enumerate(BASS_NOTES):
    note = [beat * model.PPQ, model.STEP * 2, pitch, 100]  # start, length, pitch, velocity
    ops.append({"op": "insert", "path": model.track_path(bass["id"], "patterns", 0, "notes", -1), "value": note})

# Both sides apply the same ops, as they would after sending them.
for op in ops:
    model.apply(device, op)
    model.apply(panel, op)

# Show the bass line and what each track plays in the first bar.
print("tempo:", device["tempo"], "bass:", bass["patterns"][0]["notes"])
for start, end, base, patterns in model.segments(device, 0, model.BAR):
    for track in device["tracks"]:
        print("ticks %d to %d: %s plays pattern %d" % (start, end, track["name"], patterns[track["id"]][0]))
print("copies match:", device == panel)
