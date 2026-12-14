# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Render notes before and after fmsynth's volume and limiter, offline.

    python render_volume.py OUT_DIR

Plays one note and the bank's loudest sixteen-note chords through
`fmsynth.engine.Engine` with no audio device, at +12 and +18 dB, and pulls
the sound twice: from a bare ``audiovoices.Synth`` (before) and from
``Engine.output`` (after). Prints each one's peak, how many samples sit on
the rail and how far the limiter's gain moved while the chord was held.
Writes ``volume-<case>-before.wav`` and ``-after.wav`` for the +12 dB cases
and ``volume-desktop.png``, which plots them. Needs ``audiovoices`` (audiodsp),
numpy, soundfile and matplotlib.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import audiocore  # noqa: E402
import audiovoices  # noqa: E402
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from fmsynth.engine import CEILING_DB, Engine  # noqa: E402

BANK = os.path.join(os.path.dirname(HERE), "patches", "fmsynth-01.syx")
RATE = 48000
HOLD = 4.0
TAIL = 1.0
#: The limiter looks this many frames ahead, so its sound is this late.
LATE = 48
CLUSTER = list(range(30, 46))
THIRDS = [36 + 3 * i for i in range(16)]
#: (file stem, title, bank slot, notes, velocity)
CASES = (
    ("tine-c4-v100", "TINE DAWN, C4, velocity 100", 0, [60], 100),
    ("brass-c4-v100", "BRASS SWEL, C4, velocity 100", 12, [60], 100),
    ("brass-chord-v100", "BRASS SWEL, 16 notes in minor thirds, velocity 100", 12, THIRDS, 100),
    ("drawbar-thirds-v127", "DRAWBAR 6, 16 notes in minor thirds, velocity 127", 21, THIRDS, 127),
    ("drawbar-cluster-v127", "DRAWBAR 6, 16-note chromatic cluster, velocity 127 (the bank's loudest)", 21, CLUSTER, 127),
)


def pull(node, synth, notes, velocity):
    for note in notes:
        synth.press(note, velocity)
    out = []
    hold = int(HOLD * RATE / 256)
    for block in range(hold + int(TAIL * RATE / 256)):
        if block == hold:
            synth.release_all()
        out.append(np.frombuffer(bytes(audiocore.get_buffer(node)[1]), dtype="<i2").copy())
    return np.concatenate(out)


def render(patch, notes, velocity, volume):
    bare = audiovoices.Synth(voices=16, sample_rate=RATE, channel_count=1)
    bare.patch = patch
    before = pull(bare, bare, notes, velocity)
    engine = Engine(sample_rate=RATE)
    engine.synth.patch = patch
    engine.set_volume(volume)
    after = pull(engine.output, engine.synth, notes, velocity)
    return before, after


def dbfs(samples):
    return 20 * np.log10(max(np.abs(samples.astype(float)).max(), 1e-9) / 32768)


def gain(before, after, window=480):
    """The gain applied, in dB, for every 10 ms where there is sound."""
    a = before.astype(float)[:len(before) - LATE]
    b = after.astype(float)[LATE:]
    n = len(a) // window
    ra = np.sqrt((a[:n * window].reshape(n, window) ** 2).mean(1))
    rb = np.sqrt((b[:n * window].reshape(n, window) ** 2).mean(1))
    return np.where(ra > 30, 20 * np.log10(np.maximum(rb, 1e-9) / np.maximum(ra, 1e-9)), np.nan)


def main():
    out_dir = sys.argv[1]
    with open(BANK, "rb") as f:
        patches = audiovoices.Patch.bank(f.read())
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(len(CASES), 3, figsize=(17, 3.1 * len(CASES)))
    for row, (stem, title, slot, notes, velocity) in enumerate(CASES):
        for volume in (12, 18):
            before, after = render(patches[slot], notes, velocity, volume)
            g = gain(before, after)
            held = g[100:int(HOLD * 100) - 5]
            railed = int((np.abs(after.astype(int)) >= 32767).sum())
            print("%-70s +%d dB: before %6.1f dBFS, after %6.2f dBFS, on the rail %d, gain while held %.1f to %.1f dB, "
                  "biggest move in 10 ms %.2f dB"
                  % (title, volume, dbfs(before), dbfs(after), railed, np.nanmin(held), np.nanmax(held),
                     np.nanmax(np.abs(np.diff(held)))))
            if volume != 12:
                axes[row, 2].plot(np.arange(len(g)) / 100, g, color="tab:orange", lw=0.9, label="at +18 dB")
                continue
            sf.write(os.path.join(out_dir, "volume-%s-before.wav" % stem), before, RATE)
            sf.write(os.path.join(out_dir, "volume-%s-after.wav" % stem), after, RATE)
            t = np.arange(len(before)) / RATE
            for column, (samples, name) in enumerate(((before, "before"), (after, "after, +12 dB"))):
                ax = axes[row, column]
                ax.plot(t, samples / 32768, lw=0.3, color="tab:blue")
                ax.axhline(10 ** (CEILING_DB / 20), color="tab:red", lw=0.6, ls=":")
                ax.axhline(-10 ** (CEILING_DB / 20), color="tab:red", lw=0.6, ls=":")
                ax.set_ylim(-1.05, 1.05)
                ax.set_title("%s\n%s: peak %.1f dBFS" % (title, name, dbfs(samples)), fontsize=9)
            axes[row, 2].plot(np.arange(len(g)) / 100, g, color="tab:blue", lw=0.9, label="at +12 dB")
        axes[row, 2].set_ylim(-1, 19)
        axes[row, 2].set_title("gain applied, dB (flat is no pumping)", fontsize=9)
        axes[row, 2].legend(fontsize=7, loc="lower right")
    for ax in axes[-1]:
        ax.set_xlabel("s")
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "volume-desktop.png"), dpi=75)
    print("wrote", os.path.join(out_dir, "volume-desktop.png"))


if __name__ == "__main__":
    main()
