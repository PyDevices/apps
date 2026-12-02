# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Run the sound module headless: MIDI in from a port, sound out to a WAV
file, or to the sound card.

    python -m soundmodule.run --port "Sound module device side" --wav song.wav
    micropython -m soundmodule.run --pipe /tmp/sm --wav song.wav --idle 4

``--port NAME`` opens the first MIDI input and output whose names contain
NAME, through ``midiports`` (Windows' own ports, ALSA raw MIDI on Linux, or
Web MIDI in a browser page). On a board, MicroPython or CircuitPython on a
microcontroller, the MIDI comes from the computer the board is plugged into,
over USB, and ``--port`` is ignored. CircuitPython on an ESP32-S3 starts
with USB MIDI off: turn it on in ``boot.py`` with ``usb_midi.enable()``,
after ``usb_hid.disable()`` to free its USB endpoints, and
give a SoundFont room with ``CIRCUITPY_PYSTACK_SIZE=8192`` in
``settings.toml``. ``--pipe FOLDER`` reads and writes the two files
``tools/bridge.py`` keeps in step with a Windows port, for an interpreter
under WSL (``soundmodule.pipes``). Nothing is set up on the module: what
plays is whatever the MIDI asks for.

The sound is rendered as it is due, by the clock, so what reaches the WAV
is what a sound card would have played. ``--play`` plays it on the sound
card instead, through ``boarddev.audio_out``. It stops after ``--seconds`` (default
600), or ``--idle`` seconds after the last MIDI byte once some has come,
or ``--wait`` seconds after starting if none ever does; then it renders
``--tail`` seconds more, so the reverb dies away in the file.

At the end it prints what each part played and how far the renderer ever
fell behind the clock, and exits non-zero if no MIDI arrived.

In a browser page, MIDI only arrives while Python gives the page its turn,
so the page awaits `main_async` instead, in Pyodide or MicroPython's
WebAssembly port. ``--port`` then defaults to ``""``, every input the
browser lists, and the browser asks the person for MIDI the first time::

    from soundmodule import run

    await run.main_async(["--play"])
"""

import sys
import time

from . import engine

try:
    import asyncio
except ImportError:  # pragma: no cover
    asyncio = None

RATE = 48000
CHANNELS = 2
#: A browser page: MicroPython's WebAssembly port or Pyodide.
BROWSER = sys.platform in ("webassembly", "emscripten")
#: How long `serve_async` waits when nothing is due. Pyodide runs a shorter
#: sleep without giving the page a turn: with 1 ms sleeps a 10 ms timer ran
#: 6 times in a second, and MIDI waited as long.
PAGE_WAIT_MS = 5

if hasattr(time, "ticks_ms"):
    ticks_ms, ticks_diff = time.ticks_ms, time.ticks_diff
else:
    def ticks_ms():
        return int(time.monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b


def _sleep_ms(ms):
    fn = getattr(time, "sleep_ms", None)
    if fn is not None:
        fn(ms)
    else:
        time.sleep(ms / 1000.0)


def _interpreter():
    impl = sys.implementation.name
    return "%s %s (%s)" % (impl, ".".join(str(v) for v in sys.implementation.version[:3]), sys.platform)


class Wav:
    """A 16-bit PCM WAV file written as it goes; ``close`` fixes the sizes."""

    def __init__(self, path, rate=RATE, channels=CHANNELS):
        self.f = open(path, "wb")
        self.rate = rate
        self.channels = channels
        self.bytes = 0
        self.f.write(self._header())

    def _header(self):
        import struct

        block = self.channels * 2
        return (b"RIFF" + struct.pack("<I", 36 + self.bytes) + b"WAVEfmt " +
                struct.pack("<IHHIIHH", 16, 1, self.channels, self.rate, self.rate * block, block, 16) +
                b"data" + struct.pack("<I", self.bytes))

    def write(self, data):
        self.f.write(data)
        self.bytes += len(data)

    def close(self):
        self.f.seek(0)
        self.f.write(self._header())
        self.f.close()


async def _asleep_ms(ms):
    fn = getattr(asyncio, "sleep_ms", None)
    if fn is not None:
        await fn(ms)
    else:
        await asyncio.sleep(ms / 1000.0)


def _open_ports(port, pipe):
    if pipe:
        from . import pipes

        return pipes.ports(pipe)
    if BROWSER:
        # Polled ports: the page keeps what arrives until the loop reads it.
        from midiports import webmidi

        return webmidi.page_in(port), webmidi.page_out(port)
    if engine.BOARD:
        # A board is the USB MIDI device the computer plays: it has one port,
        # so there is no name to match.
        from midiports import usb_device

        return usb_device.ports()
    if sys.platform.startswith("win"):
        from midiports import windows as backend
    else:
        from midiports import linux as backend
    return backend.ports(port)


def _audio_out(module):
    """The host's or board's sound out (``boarddev.audio_out``) playing the
    module. Raises ``SystemExit`` saying why if it can't open one."""
    try:
        from audiodev import AudioFormat
        from boarddev import audio_out
    except ImportError as e:
        raise SystemExit("run.py: --play needs omnipython's audiodev and boarddev: %s" % (e,))
    out = audio_out(AudioFormat(RATE, CHANNELS, 16), latency="low")
    out.play(module.output)
    return out


def _frames(data):
    """Frames in a block of 16-bit samples, from its bytes: CircuitPython's
    buffer counts samples, not bytes, so count ``bytes(buffer)``."""
    return len(data) // (2 * CHANNELS)


class _Server:
    """The loop `serve` and `serve_async` share: each `step` reads the port,
    renders what's due, and says whether to wait a millisecond first."""

    def __init__(self, module, midi_in, wav, seconds, idle, wait, tail, out):
        if wav is not None:
            # Only reading the sound back into a file needs it, and a
            # CircuitPython board's audiocore has no get_buffer.
            import audiocore

            self.get_buffer = audiocore.get_buffer
        self.module = module
        self.midi_in = midi_in
        self.wav = wav
        self.seconds = seconds
        self.idle = idle
        self.wait = wait
        self.tail = tail
        self.out = out
        self.buf = bytearray(256)
        self.start = ticks_ms()
        self.last = None  # when MIDI last arrived
        self.total = 0
        self.frames = 0
        self.worst = [0, 0]  # behind the clock most, before the first note and after it
        self.playing = 0
        self.ending = None  # frames to stop at, once a stop is due

    def step(self):
        """None once the run is over; else True to wait 1 ms, False to go on."""
        module = self.module
        n = self.midi_in.readinto(self.buf) if self.midi_in is not None else None
        now = ticks_ms()
        if n:
            with engine.deferred(module):
                module.feed(self.buf, n)
            self.total += n
            self.last = now
        elapsed = ticks_diff(now, self.start)
        if self.ending is None:
            if elapsed >= self.seconds * 1000 or (
                    self.last is not None and self.idle is not None and ticks_diff(now, self.last) >= self.idle * 1000) or (
                    self.last is None and self.wait is not None and elapsed >= self.wait * 1000):
                self.ending = self.frames + int(self.tail * RATE)
        due = elapsed * RATE // 1000
        if self.ending is not None and self.frames >= self.ending:
            return None
        if self.wav is not None and self.frames < due:
            module.fill()
            data = bytes(self.get_buffer(module.output)[1])
            self.wav.write(data)
            self.frames += _frames(data)
            behind = (due - self.frames) * 1000 // RATE
            if not self.playing:
                for part in module.parts:
                    if part.notes:
                        self.playing = 1
                        break
            if behind > self.worst[self.playing]:
                self.worst[self.playing] = behind
            return False  # the port again before the next block
        if self.wav is None:
            self.frames = due
        if self.out is not None:
            module.fill()
            service = getattr(self.out, "service", None)
            if service is not None:
                service()
        return True


def serve(module, midi_in, wav=None, seconds=600, idle=None, wait=None, tail=2.0, out=None, log=print):
    """Feed ``midi_in`` to ``module`` and render its output by the clock
    into ``wav`` until one of the stops in the module's docstring. Returns
    ``(bytes of MIDI, [the most the render fell behind in ms before the
    first note, and after it])``."""
    server = _Server(module, midi_in, wav, seconds, idle, wait, tail, out)
    while True:
        pause = server.step()
        if pause is None:
            return server.total, server.worst
        if pause:
            _sleep_ms(1)


async def serve_async(module, midi_in, wav=None, seconds=600, idle=None, wait=None, tail=2.0, out=None, log=print):
    """`serve` for a browser page: it awaits between blocks, so the page
    hands over the MIDI that came in meanwhile."""
    server = _Server(module, midi_in, wav, seconds, idle, wait, tail, out)
    while True:
        pause = server.step()
        if pause is None:
            return server.total, server.worst
        if pause:
            await _asleep_ms(PAGE_WAIT_MS)


def report(module, total, worst, log=print):
    """What came in and what played. ``worst`` is how far the render fell
    behind the clock at most, before the first note and after it: behind
    while notes play is what a listener would hear as a gap."""
    log("soundmodule: %s: %d bytes of MIDI, %d Identity Requests answered, render behind by at most %d ms"
        " while playing (%d ms before the first note)"
        % (_interpreter(), total, module.identities, worst[1], worst[0]))
    for part in module.parts:
        for key in sorted(part.played):
            notes, name = part.played[key]
            log("  channel %2d: %4d notes, bank %d:%d program %d, %s"
                % (part.channel + 1, notes, key[0], key[1], key[2], name))
    if module.error is not None:
        log("  last error: %s" % (module.error,))


def _args(argv):
    opts = {"port": "" if BROWSER else "Sound module device side", "pipe": None, "wav": None, "seconds": 600.0, "idle": None,
            "wait": None, "tail": 2.0, "play": False, "bank": None}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--play":
            opts["play"] = True
            i += 1
            continue
        if not a.startswith("--") or a[2:] not in opts or i + 1 >= len(argv):
            raise SystemExit("usage: run.py [--port NAME | --pipe FOLDER] [--wav PATH] [--seconds S] "
                             "[--idle S] [--wait S] [--tail S] [--bank SF2] [--play]")
        key, value = a[2:], argv[i + 1]
        opts[key] = float(value) if key in ("seconds", "idle", "wait", "tail") else value
        i += 2
    return opts


def _start(argv):
    """The parsed options, the module, its ports, and where its sound goes."""
    opts = _args(sys.argv[1:] if argv is None else argv)
    if opts["play"] and opts["wav"]:
        raise SystemExit("run.py: --play or --wav, not both: each would take every other block of sound")
    midi_in, midi_out = _open_ports(opts["port"], opts["pipe"])
    replies = [0, 0]  # sent, refused by the port

    def send(data):
        if midi_out is None:
            return
        try:
            midi_out.write(data)
            replies[0] += 1
        except NotImplementedError:  # a port that can't send SysEx
            replies[1] += 1

    module = engine.Module(RATE, CHANNELS, bank=opts["bank"], send=send)
    module.prepare()  # the SoundFont, if there is one, opened before anything plays
    wav = Wav(opts["wav"]) if opts["wav"] else None
    out = _audio_out(module) if opts["play"] else None
    print("soundmodule: listening on %s, %s" % (opts["pipe"] or opts["port"] or "every MIDI input", _interpreter()))
    return opts, module, midi_in, midi_out, wav, out, replies


def _stop_sound(wav, out):
    if wav is not None:
        wav.close()
    if out is not None:
        # A board's audio_out on CircuitPython is audiobusio.I2SOut itself,
        # which has deinit and no close.
        close = getattr(out, "close", None)
        if close is None:
            close = out.deinit
        close()


def _finish(module, midi_in, midi_out, total, worst, replies):
    """Report, close everything, and return the exit status: 1 if no MIDI came."""
    report(module, total, worst)
    if replies[0] or replies[1]:
        print("  replies sent: %d, refused by the port: %d" % (replies[0], replies[1]))
    why = getattr(midi_in, "why", None)
    module.close()
    for p in (midi_in, midi_out):
        if p is not None:
            p.close()
    if not total:
        print("soundmodule: no MIDI arrived" + (": %s" % (why,) if why else ""))
        return 1
    return 0


def main(argv=None):
    opts, module, midi_in, midi_out, wav, out, replies = _start(argv)
    try:
        total, worst = serve(module, midi_in, wav, opts["seconds"], opts["idle"], opts["wait"], opts["tail"], out)
    finally:
        _stop_sound(wav, out)
    if _finish(module, midi_in, midi_out, total, worst, replies):
        sys.exit(1)


async def main_async(argv=None):
    """`main` for a browser page, awaited; returns the exit status instead
    of exiting, since a page has no process to end."""
    opts, module, midi_in, midi_out, wav, out, replies = _start(argv)
    try:
        total, worst = await serve_async(module, midi_in, wav, opts["seconds"], opts["idle"], opts["wait"],
                                         opts["tail"], out)
    finally:
        _stop_sound(wav, out)
    return _finish(module, midi_in, midi_out, total, worst, replies)


if __name__ == "__main__":
    main()
