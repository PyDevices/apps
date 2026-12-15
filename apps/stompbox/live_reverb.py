# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT

"""Stereo Reverb for the P4's live mono guitar chain."""

from audioeffects.reverb import Reverb

VENDOR = "PyDevices"


class LiveReverb(Reverb):
    """Keep the tank, patches and controls, with three taps per side."""

    def _cut(self, index, size):
        lines, taps = super()._cut(index, size)
        # This depends on audioeffects.reverb.Reverb._cut and the order
        # of the fourteen entries in DATTORRO_TAPS.
        if len(taps) != 56:
            raise ValueError("the live Lead plate needs 14 Reverb taps of four values each")
        # Keep the early and late reflections from both halves of the
        # tank. Each tap is (channel, delay line, offset, gain). Scale
        # by sqrt(7/3) to keep the diffuse tail at the same power.
        out = []
        for tap in (0, 3, 5, 7, 10, 12):
            i = tap * 4
            out.extend(taps[i:i + 3])
            out.append(taps[i + 3] * 1.527525)
        return lines, out
