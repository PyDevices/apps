# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""How each pedal looks on the board: its enclosure, lettering and knobs.

Each style is plain data the screen draws from:

    body     the enclosure's colour
    trim     a second colour: a faceplate band, a grille, a slider bank
    text     the lettering
    knob     the knobs' cap colour, and ``pointer`` the line on them
    led      the colour the light shows when the pedal is on
    shape    "pedal" (a compact box), "wide" (a bigger box), "round" (a
             rounded face), "panel" (a flat front panel with a trim band),
             "rack" (a rack unit), "sliders" (a box with a slider bank)
    weight   "bold" for heavy lettering

An effect with no entry of its own takes its category's.
"""

STYLES = {
    # Drive and fuzz
    "Overdrive": {"body": 0x3E8E4A, "trim": 0x2F6E39, "text": 0xF3EBD2,
                  "knob": 0x161616, "pointer": 0xF3EBD2, "led": 0xFF3030,
                  "shape": "pedal", "weight": "bold"},
    "Distortion": {"body": 0x161616, "trim": 0x2A2A2A, "text": 0xF4F4F4,
                   "knob": 0x0C0C0C, "pointer": 0xF4F4F4, "led": 0xFF2A2A,
                   "shape": "pedal", "weight": "bold"},
    "Fuzz": {"body": 0xB0242E, "trim": 0xD9D9D9, "text": 0xF7F2E8,
             "knob": 0xD9D9D9, "pointer": 0x202020, "led": 0xFF5040,
             "shape": "round", "weight": "bold"},
    "Saturation": {"body": 0xD3B98A, "trim": 0x5A3A22, "text": 0x3A2614,
                   "knob": 0x2A1A0E, "pointer": 0xF0E2C2, "led": 0xFFB040,
                   "shape": "panel", "weight": "bold"},
    # Dynamics
    "Compressor": {"body": 0x2A5DB0, "trim": 0x1E4686, "text": 0xFFFFFF,
                   "knob": 0x101010, "pointer": 0xFFFFFF, "led": 0xFF3030,
                   "shape": "pedal", "weight": "bold"},
    "NoiseGate": {"body": 0x3A3D42, "trim": 0x25272B, "text": 0xD8DCE0,
                  "knob": 0x9AA0A6, "pointer": 0x16181A, "led": 0x40E070,
                  "shape": "rack", "weight": ""},
    # Amp and cabinet
    "CabinetSim": {"body": 0x1B1B1B, "trim": 0xB8A67C, "text": 0xE8E0C8,
                   "knob": 0x2A2A2A, "pointer": 0xE8E0C8, "led": 0xFFB040,
                   "shape": "panel", "weight": "bold"},
    # EQ and filter
    "GraphicEQ": {"body": 0x141414, "trim": 0x2C2C2C, "text": 0xF0F0F0,
                  "knob": 0xE6E6E6, "pointer": 0x141414, "led": 0xFF3030,
                  "shape": "sliders", "weight": "bold"},
    "ParametricEQ": {"body": 0x8FA3B0, "trim": 0x6E8290, "text": 0x101820,
                     "knob": 0x121212, "pointer": 0xF0F0F0, "led": 0xFFD040,
                     "shape": "rack", "weight": ""},
    "LadderFilter": {"body": 0x161616, "trim": 0x6B4426, "text": 0xEDE6D6,
                     "knob": 0x0C0C0C, "pointer": 0xEDE6D6, "led": 0xFF3030,
                     "shape": "panel", "weight": ""},
    # Pitch
    "Octaver": {"body": 0x2D4C8C, "trim": 0x1D3566, "text": 0xFFFFFF,
                "knob": 0x101010, "pointer": 0xFFFFFF, "led": 0xFF3030,
                "shape": "pedal", "weight": "bold"},
    "PitchShifter": {"body": 0xB8263A, "trim": 0x8A1C2B, "text": 0xFFFFFF,
                     "knob": 0x101010, "pointer": 0xFFFFFF, "led": 0x40A0FF,
                     "shape": "wide", "weight": "bold"},
    "Harmonizer": {"body": 0x5C1E2E, "trim": 0x3E1420, "text": 0xF5E6C8,
                   "knob": 0xD8D8D8, "pointer": 0x202020, "led": 0x40A0FF,
                   "shape": "wide", "weight": ""},
    # Modulation
    "Chorus": {"body": 0x8CC4E0, "trim": 0x6AA6C4, "text": 0x0E2030,
               "knob": 0x101010, "pointer": 0xFFFFFF, "led": 0xFF3030,
               "shape": "pedal", "weight": "bold"},
    "Phaser": {"body": 0xF26B1D, "trim": 0xC9550F, "text": 0x161616,
               "knob": 0x161616, "pointer": 0xFFFFFF, "led": 0xFF3030,
               "shape": "pedal", "weight": "bold"},
    "Flanger": {"body": 0x6B4C9A, "trim": 0x523878, "text": 0xFFFFFF,
                "knob": 0x101010, "pointer": 0xFFFFFF, "led": 0xFF3030,
                "shape": "pedal", "weight": "bold"},
    "Tremolo": {"body": 0x2B2B2B, "trim": 0xC8CCD0, "text": 0xF2F2F2,
                "knob": 0xF2F0E8, "pointer": 0x161616, "led": 0xE02020,
                "shape": "panel", "weight": ""},
    "Vibrato": {"body": 0x1F6F6A, "trim": 0x15524E, "text": 0xFFFFFF,
                "knob": 0x101010, "pointer": 0xFFFFFF, "led": 0xFF3030,
                "shape": "pedal", "weight": "bold"},
    # Delay
    "DigitalDelay": {"body": 0xF2F2F0, "trim": 0xD8D8D4, "text": 0x1E4FA0,
                     "knob": 0x161616, "pointer": 0xFFFFFF, "led": 0xFF3030,
                     "shape": "pedal", "weight": "bold"},
    "AnalogDelay": {"body": 0xB8BCC0, "trim": 0x8C2A2A, "text": 0x1A1A1A,
                    "knob": 0x161616, "pointer": 0xFFFFFF, "led": 0xFF3030,
                    "shape": "wide", "weight": "bold"},
    "TapeDelay": {"body": 0x2A2A2A, "trim": 0xC9CDD1, "text": 0xEDE6D6,
                  "knob": 0x111111, "pointer": 0xEDE6D6, "led": 0x40E070,
                  "shape": "panel", "weight": ""},
    "SlapbackDelay": {"body": 0xD7C29A, "trim": 0x8E7550, "text": 0x2A1E10,
                      "knob": 0x2A1E10, "pointer": 0xF2E8D0, "led": 0xFFB040,
                      "shape": "panel", "weight": "bold"},
    # Reverb
    "Reverb": {"body": 0x1C2A44, "trim": 0xB8C0CC, "text": 0xDDE4EE,
               "knob": 0xB8C0CC, "pointer": 0x1C2A44, "led": 0x40A0FF,
               "shape": "pedal", "weight": ""},
    "ShimmerHall": {"body": 0xDCD4F0, "trim": 0xB8ACDC, "text": 0x34285A,
                    "knob": 0xF8F8FF, "pointer": 0x34285A, "led": 0x8060FF,
                    "shape": "wide", "weight": ""},
    "AirSpace": {"body": 0x7C5F40, "trim": 0xD8C8A8, "text": 0xF2E8D0,
                 "knob": 0x1A120A, "pointer": 0xF2E8D0, "led": 0x40E070,
                 "shape": "wide", "weight": ""},
}

#: By category, for an effect with no style of its own.
BY_CATEGORY = {
    "Distortion": STYLES["Distortion"],
    "Drive": STYLES["Saturation"],
    "Dynamics": {"body": 0x4A4F57, "trim": 0x353940, "text": 0xEEF0F2,
                 "knob": 0x9AA0A6, "pointer": 0x16181A, "led": 0x40E070,
                 "shape": "rack", "weight": ""},
    "EQ": {"body": 0x505A64, "trim": 0x3C444C, "text": 0xEEF0F2,
           "knob": 0x101010, "pointer": 0xF0F0F0, "led": 0xFFD040,
           "shape": "rack", "weight": ""},
    "Filter": STYLES["LadderFilter"],
    "Modulation": STYLES["Vibrato"],
    "Pitch Shift": STYLES["PitchShifter"],
    "Delay": STYLES["DigitalDelay"],
    "Reverb": STYLES["Reverb"],
    "Spatial": {"body": 0x2E3440, "trim": 0x4C566A, "text": 0xE5E9F0,
                "knob": 0x101010, "pointer": 0xE5E9F0, "led": 0x88C0D0,
                "shape": "pedal", "weight": ""},
}

NEUTRAL = {"body": 0x3A3F46, "trim": 0x2A2E33, "text": 0xE8E6E1,
           "knob": 0x101010, "pointer": 0xE8E6E1, "led": 0xF2A33A,
           "shape": "pedal", "weight": ""}


def style(name, category=""):
    """The style for effect *name*, whose category is *category*."""
    return STYLES.get(name) or BY_CATEGORY.get(category) or NEUTRAL
