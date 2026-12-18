# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The master worker's wait for a slow engine: one engine falling behind must not
hold the whole output back.

The master waits up to LATE_MS for an engine that hasn't delivered a block, then
plays on without it. It used to start that wait afresh for every block after, so an
engine that was 300 ms late made the output run 40 ms for each 5 ms of audio, dry
for all the tracks, until the engine caught up. The master runs on a fake clock
here, with stand-ins for the browser's modules."""

import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCK = 256
BLOCK_BYTES = BLOCK * 4
SR = 48000
BLOCK_MS = BLOCK * 1000.0 / SR


class Clock:
    now = 0.0


class Port:
    def __init__(self):
        self.sent = []

    def postMessage(self, msg, *rest):
        self.sent.append(msg)


class Data:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Event:
    def __init__(self, data):
        self.data = data


class Pcm:
    def to_bytes(self):
        return bytes(BLOCK_BYTES)


def load_master():
    """engine/master.py with the browser's modules replaced; returns (module, its ports)."""
    ports = types.SimpleNamespace(audio=Port(), ui=Port(), **{"track%d" % i: Port() for i in range(8)})
    js = types.ModuleType("js")
    js.Int16Array = types.SimpleNamespace(
        new=lambda n: types.SimpleNamespace(n=n, assign=lambda m: None, buffer=None))
    js.Object = types.SimpleNamespace(fromEntries=None)
    js.ports = ports
    js.self = types.SimpleNamespace(onPageMessage=None)
    js.performance = types.SimpleNamespace(now=lambda: Clock.now)
    ffi = types.ModuleType("pyodide.ffi")
    ffi.create_proxy = lambda f: f
    ffi.to_js = lambda x, **kw: x
    eng = types.ModuleType("engine")
    eng.BLOCK, eng.BLOCK_BYTES = BLOCK, BLOCK_BYTES
    core = types.ModuleType("mastercore")
    core.MasterMix = lambda *a, **kw: types.SimpleNamespace(
        frame=0, delay=0, mix=lambda blocks: bytes(BLOCK_BYTES), apply=lambda op: None,
        apply_many=lambda ops: None, report=lambda: {})
    stubs = {"js": js, "pyodide": types.ModuleType("pyodide"), "pyodide.ffi": ffi, "engine": eng, "mastercore": core}
    sys.modules.update(stubs)          # master.py imports js again at run time
    mod = types.ModuleType("master_under_test")
    exec(compile((ROOT / "app" / "engine" / "master.py").read_text(), "master.py", "exec"), mod.__dict__)
    return mod, ports


def run(stall_ms, seconds=4.0, stall_at=1.0, engines=4, rate=2.0):
    """Four engines, one of which stops answering for ``stall_ms`` and then renders at
    ``rate`` times realtime until it has caught up. The worklet plays a block every 5.33 ms
    from a queue it starts with 16 of, and asks for one more each time. Returns (the blocks
    it found missing, the times the master gave up waiting, whether the stalled engine is
    still marked lagging at the end)."""
    Clock.now = 0.0
    mod, ports = load_master()
    master = mod.master
    master.lanes = master.lanes[:engines]
    master.offset = 0
    for lane in master.lanes:
        lane.started = True
    credit = [1.0] * engines
    owed = [0] * engines              # blocks an engine was asked for and hasn't sent
    queued, dry, next_play, t, step = 16, 0, BLOCK_MS, 0.0, 0.25
    while t < seconds * 1000:
        Clock.now = t
        for i, lane in enumerate(master.lanes):
            for msg in lane.port.sent:
                owed[i] += msg.get("need", 0)
            lane.port.sent.clear()
            if i == 2 and stall_at * 1000 <= t < stall_at * 1000 + stall_ms:
                continue
            credit[i] = min(credit[i] + step * rate / BLOCK_MS, 2.0)
            while owed[i] and credit[i] >= 1:
                credit[i] -= 1
                owed[i] -= 1
                lane.on_message(Event(Data(pcm=Pcm())))
        if t >= next_play:
            next_play += BLOCK_MS
            if queued:
                queued -= 1
            else:
                dry += 1
            master.on_audio(Event(Data(need=1, asked=0)))
        master.fill()
        for msg in ports.audio.sent:
            queued += msg["pcm"].n * 2 // BLOCK_BYTES
        ports.audio.sent.clear()
        t += step
    return dry, master.late, master.lanes[2].lagging


STUBS = ("js", "pyodide", "pyodide.ffi", "engine", "mastercore")


def tearDownModule():
    for k in STUBS:
        sys.modules.pop(k, None)


class MasterLagTest(unittest.TestCase):
    def test_no_stall_no_dropouts(self):
        self.assertEqual(run(0), (0, 0, False))

    def test_an_engine_300_ms_late_costs_the_output_nothing_but_that_engine(self):
        dry, late, lagging = run(300)
        self.assertEqual(dry, 0, "the output ran dry %d blocks" % dry)
        self.assertGreater(late, 0)          # the master did give up waiting for it
        self.assertFalse(lagging)

    def test_a_second_long_stall(self):
        dry, _, lagging = run(1000)
        self.assertEqual(dry, 0)
        self.assertFalse(lagging)

    def test_an_engine_that_comes_back_at_realtime_is_waited_for_again(self):
        # An engine that resumes at just over realtime never gets ahead of what the master
        # asks for, so it never holds a spare block. It is caught up once it owes nothing,
        # and from then on a short delay of its own is waited for, not played as silence.
        for stall in (100, 300, 1000):
            dry, _, lagging = run(stall, rate=1.03)
            self.assertEqual(dry, 0, "stall %d ms: the output ran dry %d blocks" % (stall, dry))
            self.assertFalse(lagging, "stall %d ms: the engine is still marked lagging" % stall)


if __name__ == "__main__":
    unittest.main()
