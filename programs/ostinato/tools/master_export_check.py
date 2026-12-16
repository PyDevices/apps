# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check the desktop master rack in exported WAVs without opening a window.

    .venv/bin/python tools/master_export_check.py [--all-effects]

The same hats as master_check, dry and through a LowPass. With --all-effects,
also export each effect in the menu at its default settings.
"""

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import soundfile

from master_check import LOWPASS, ROOT, hats, treble_db

sys.path[:0] = [str(ROOT / p) for p in ("desktop/ui", "app/ui", "app/engine")]
import catalog
import engines
import files
import page
from engine import Engine


def export(project: dict, path: Path) -> np.ndarray:
    """Run the drums engine in this thread and let the desktop write the WAV."""
    engine = Engine(files.SR, 0, print)
    engine.apply({"op": "replace", "value": project})
    engine.assign([project["tracks"][0]["id"]])

    def render(msg: dict) -> None:
        def send(seq: int, pcm: bytes) -> None:
            page._on_engine({"t": "pcm", "seq": seq, "pcm": pcm})

        engine.render_offline(msg["frames"], msg["chunk"], send)
        page._on_engine({"t": "rendered"})

    engines.runner = SimpleNamespace(broadcast=render)
    engines.Engines(1, project)
    frames = int((files.song_ticks(project) / files.ticks_per_second(project) + files.TAIL_SECONDS) * files.SR)
    page._export_wav(frames, str(path))
    while True:
        msg = page.inbox.get(timeout=30)
        if msg["kind"] == "failed":
            raise RuntimeError(msg["why"])
        if msg["kind"] == "exported":
            break
    wav, rate = soundfile.read(path)
    if rate != files.SR or wav.shape != (frames, 2):
        raise ValueError(f"{path} has {wav.shape} samples at {rate} Hz")
    return wav


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all-effects", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "runs" / "master"
    folder.mkdir(parents=True, exist_ok=True)
    cases = {"dry": (), "lowpass20": (LOWPASS,)}
    if args.all_effects:
        catalog.data.update(json.loads((ROOT / "assets" / "catalog.json").read_text()))
        for name in catalog.effects():
            cases[name] = ({"name": name, "bypass": False, "macros": {}},)
    treble = {}
    ok = True
    for name, rack in cases.items():
        wav = export(hats(rack), folder / f"{name}.wav")
        peak = np.max(np.abs(wav)) * 32768
        passed = np.isfinite(wav).all() and peak > 0
        print(f"{'ok  ' if passed else 'FAIL'}  {name} peak {peak:.0f}", flush=True)
        ok &= passed
        if passed and name in ("dry", "lowpass20"):
            treble[name] = treble_db(wav.mean(axis=1), files.SR)
    if len(treble) != 2:
        sys.exit(1)
    drop = treble["dry"] - treble["lowpass20"]
    print(f"export: the master LowPass takes {drop:.1f} dB off the treble (want 12 or more)")
    sys.exit(0 if ok and drop >= 12 else 1)


if __name__ == "__main__":
    main()
