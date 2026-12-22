# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Input adapters. Each reports its rate, channel count and clock, and hands
the engine an audiocore source at the engine's rate and channel count.

LiveInput is a Windows capture device, or BoardInput the board's own
microphone or line input, read by the pump's own thread (audioif's `Input`), so
a guitar goes through the effect with no Python in the path. On a board,
UsbInput is the USB sound card chosen under the picker's sound input, which
the bus writes straight into a ring the pump plays. In a browser,
BrowserInput is the page's microphone, which the app's loop moves into the
graph. On a desktop Python without `_audioif`, HostInput is the computer's own
capture device, moved the same way.
"""

import os
import sys

from audiodev import pump

from . import CHANNELS, SAMPLE_RATE

#: The platforms that are a browser page.
BROWSERS = ("webassembly", "emscripten")


def in_browser():
    return sys.platform in BROWSERS


def _can_resample():
    return pump.available("Ring") and pump.available("DriftResampler")


def _require_resampler():
    if not _can_resample():
        raise RuntimeError("this live input needs a ring and a drift resampler")


def live_available():
    """True where there is an input to open: the page's microphone, Windows'
    capture devices, or a board whose microphone shares its speaker's I2S
    clocks."""
    if in_browser() or _usb_mic() is not None:
        return _can_resample()
    try:
        import _audioif
    except ImportError:
        return _host_backend() is not None and _can_resample()
    if not hasattr(_audioif, "Input"):
        return False
    if hasattr(_audioif, "same_clock"):
        return True
    try:
        import board_peripherals as bp
    except ImportError:
        return False
    wire = getattr(getattr(bp, "AUDIO_OUT", None), "wire", None)
    return getattr(wire, "sd_in", None) is not None


#: Host capture backends whose reads `HostInput` can make return at once:
#: SDL with timeout_ms=0, ALSA and Windows by asking `queued_size()` first.
#: pygame's read waits until samples arrive, so it is left out.
HOST_BACKENDS = ("sdl2_audio", "alsa_audio", "win_audio")


def _host_backend():
    """The name of the host capture backend `HostInput` can poll, or None: not
    CPython, no backend, or one whose read waits until samples arrive."""
    if sys.implementation.name != "cpython":
        return None
    try:
        from audiodev import auto

        name = auto.select_backend()
    except ImportError:
        return None
    return name if name in HOST_BACKENDS else None


class BoardInput:
    """The board's microphone or line input: the RX half of the speaker's own
    I2S channel, so the two share a clock and the graph reads it directly.
    The output has to be open first; App.make_output opens it, before go_live."""

    kind = "live"
    clock = "device"
    clocks = 1
    drift = None
    name_in = "the board's input"
    target = 0

    def __init__(self, frames=128):
        import _audioif

        import board_peripherals as bp

        power = getattr(bp, "audio_in_power", None)
        if power is not None:
            power(True)
        self._power = power
        self.sample_rate = SAMPLE_RATE
        self.channel_count = CHANNELS
        self._mic = _audioif.Input(sample_rate=SAMPLE_RATE,
                                   channel_count=CHANNELS, frames=frames)

    def source(self):
        return self._mic

    def name(self):
        return "live input"

    def close(self):
        if hasattr(self._mic, "deinit"):
            self._mic.deinit()
        if self._power is not None:
            self._power(False)


def open_live(device=None, speaker=None, clock="auto", target=None):
    if in_browser():
        return BrowserInput(target=target)
    usb = _usb_mic()
    if usb is not None:
        return UsbInput(*usb, target=target)
    try:
        import _audioif
    except ImportError:
        return HostInput(device, target=target)

    if hasattr(_audioif, "same_clock"):
        return LiveInput(device, speaker, clock, target=target)
    return BoardInput()


class LiveInput:
    """A Windows capture device, live. `device` is an endpoint ID, or None for
    the default.

    When the speaker is part of the same device, the two share a clock and
    the microphone feeds the graph directly: the pump reads it on its own
    thread and is paced by it. When they are different devices, their clocks
    drift apart by tens of parts per million, so the microphone writes into
    an `audiodev.pump.Ring` on a thread of its own and an
    `audiodev.pump.DriftResampler` reads it at the speaker's pace, holding the
    ring at `target` frames. `clock` is "auto" (ask Windows which case this
    is), "same" or "two".
    """

    kind = "live"
    clock = "device"

    # The microphone hands over 10 ms packets (480 frames) in shared mode and
    # the speaker takes 10 ms at a time, so the ring's fill swings by twice
    # that between the resampler's looks at it. 768 frames ran dry every
    # second or two on the bench; 1024 (21 ms) held with no underrun.
    RING_BLOCK = 128
    RING_BLOCKS = 64
    TARGET = 1024

    def __init__(self, device=None, speaker=None, clock="auto", frames=128,
                 target=None):
        import _audioif

        self.device = device
        self.sample_rate = SAMPLE_RATE
        self.channel_count = CHANNELS
        self.name_in = _endpoint_name(_audioif, device, True)
        if clock == "auto":
            clock = "same" if _same_clock(_audioif, speaker, device) else "two"
        self.clocks = 1 if clock == "same" else 2
        self.ring = None
        self.drift = None
        self.target = 0
        if self.clocks == 1:
            self._mic = _audioif.Input(sample_rate=SAMPLE_RATE,
                                       channel_count=CHANNELS, frames=frames,
                                       device=device)
            self._src = self._mic
        else:
            _require_resampler()
            self.ring = pump.Ring(sample_rate=SAMPLE_RATE,
                                  channel_count=CHANNELS,
                                  frames=self.RING_BLOCK,
                                  capacity=self.RING_BLOCKS)
            # The Ring first: the microphone's thread writes into it from
            # the moment the Input exists.
            self._mic = _audioif.Input(sample_rate=SAMPLE_RATE,
                                       channel_count=CHANNELS,
                                       frames=self.RING_BLOCK, device=device,
                                       ring=self.ring)
            self.target = target or self.TARGET
            self.drift = pump.DriftResampler(self.ring,
                                             target=self.target)
            self._src = self.drift

    def source(self):
        return self._src

    def name(self):
        return "live input"

    def held_frames(self):
        """Frames this side holds right now: what the microphone has waiting,
        plus the ring's fill between two clocks."""
        st = self._mic.stats()
        held = st[6]
        if self.drift is not None:
            held += self.drift.fill
        return held

    def period_frames(self):
        """The Windows engine's period for the microphone, 0 until it opens."""
        st = self._mic.stats()
        return st[8] if len(st) > 8 else 0

    def stats(self):
        return self._mic.stats()

    def close(self):
        self._mic.deinit()


def _usb_mic():
    """``(device, label)`` of the USB microphone chosen under the picker's
    sound input on a board, or None: nothing chosen there, something else
    chosen, or no USB host."""
    try:
        import endpointkit
        from usbdev.host import endpoints as usb_endpoints
    except ImportError:
        return None
    for ep in endpointkit.selected("audio.in"):
        if not ep.provider.name.startswith("usb-"):
            return None
        dev = usb_endpoints.device(ep)
        if dev is not None:
            return dev, ep.label
    return None


def _p4():
    return sys.platform == "esp32" and "ESP32-P4" in os.uname().machine


def _usb_stream(dev):
    """Choose the microphone and pedal chain width without starting the bus."""
    from usbdev.host.audio import Microphone

    # The 1620 sends the same mic on both channels. Otherwise let the host
    # choose the native stream, so a stereo interface keeps both inputs.
    p4 = _p4()
    dual_mono = p4 and (dev.idVendor, dev.idProduct) == (0x1620, 0x0B21)
    mic = Microphone(dev, rate=SAMPLE_RATE, bits=16, channels=1 if dual_mono else None)
    mono = p4 and mic.channels == 1 and not mic.converts
    return mic, 1 if mono else CHANNELS


def usb_channels():
    """Size the chain for the selected mic before timing the effect."""
    if _p4():
        usb = _usb_mic()
        if usb is not None:
            try:
                return _usb_stream(usb[0])[1]
            except (ImportError, OSError, ValueError) as e:
                # Live reports the error on screen.
                print("Can't check the USB microphone: %s" % e)
    return CHANNELS


class UsbInput:
    """A USB sound card's input on a board's USB host port.

    The bus writes the samples straight into an `audiodev.pump.Ring`, and an
    `audiodev.pump.DriftResampler` plays it at the output's pace, holding
    `target` frames, so no Python sits in the path. A mono input plays into
    both channels.
    """

    kind = "live"
    clock = "device"
    clocks = 2

    RING_BLOCK = 128
    RING_BLOCKS = 32
    TARGET = 512
    # The P4 delivers eight 1 ms packets together. Leave room for the
    # output to pull two blocks between deliveries, even at the batch edge.
    P4_TARGET = 1024

    def __init__(self, dev, label="USB input", target=None):
        _require_resampler()
        self.name_in = label
        self.sample_rate = SAMPLE_RATE
        self._mic, self.channel_count = _usb_stream(dev)
        self.ring = pump.Ring(sample_rate=SAMPLE_RATE,
                              channel_count=self._mic.channels,
                              frames=self.RING_BLOCK,
                              capacity=self.RING_BLOCKS)
        self.target = target or (self.P4_TARGET if self.channel_count == 1 else self.TARGET)
        self.drift = pump.DriftResampler(self.ring, target=self.target)
        self._mic.start(self.ring)

    def source(self):
        return self.drift

    def name(self):
        return "live input"

    def held_frames(self):
        return self.drift.fill

    def period_frames(self):
        return 48  # one USB frame, 1 ms

    def stats(self):
        return self._mic.stats()

    def close(self):
        self._mic.stop()


class BrowserInput:
    """The page's microphone, the one the browser lets the page record from.

    The browser hands the page its microphone in blocks of its own size, on
    its own clock, so `service` moves what has arrived into an
    `audiodev.pump.Ring` from the app's loop, and an `audiodev.pump.DriftResampler`
    plays the ring at the output's pace, holding `target` frames. Until the
    browser lets the page record, which it asks at the next tap or key,
    `listening` is False and the input is silent.
    """

    kind = "live"
    clock = "device"
    clocks = 2
    name_in = "the browser's microphone"

    # The browser delivers 1024 frames (21 ms) a block, and a busy computer
    # holds the page up for hundreds of ms at a time, so the ring is 1.4 s
    # deep and keeps 256 ms. The output loses the time a stall takes but the
    # microphone's blocks keep coming, so a stall that leaves more than twice
    # the target waiting drops what arrives until the ring is back at the
    # target: the skip lands in the gap the stall already made, and the
    # board's delay doesn't grow behind the guitar.
    RING_BLOCK = 128
    RING_BLOCKS = 512
    TARGET = 12288
    # A stall as Live starts can leave the ring hundreds of ms over target,
    # and at the resampler's usual 1000 ppm that takes minutes to play down.
    # 5000 ppm takes it back in under a minute, 9 cents sharp meanwhile.
    MAX_PPM = 5000

    #: Most bytes one `service` call moves, or None for as many as arrive.
    MAX_MOVE = None

    def __init__(self, target=None, device=None, **options):
        import boarddev
        from audiodev import AudioFormat

        self.sample_rate = SAMPLE_RATE
        self.channel_count = CHANNELS
        _require_resampler()
        if device is not None:
            options["device"] = device
        self._mic = boarddev.pcm_in(AudioFormat(SAMPLE_RATE, CHANNELS, 16),
                                    **options)
        self._mic.open()
        self.ring = pump.Ring(sample_rate=SAMPLE_RATE,
                              channel_count=CHANNELS,
                              frames=self.RING_BLOCK,
                              capacity=self.RING_BLOCKS)
        self.target = target or self.TARGET
        self.drift = pump.DriftResampler(self.ring, target=self.target,
                                         max_ppm=self.MAX_PPM)
        #: Bytes the ring holds when empty, how many it may hold before what
        #: arrives is dropped, and how few it holds again when it's taken
        #: back. The resampler's own fill is smoothed and stands still while
        #: it waits, so the ring is what's counted.
        self._room = self.ring.space()
        self.limit = 2 * self.target * CHANNELS * 2
        self.resume = self.target * CHANNELS * 2
        self._dropping = False
        self._buf = bytearray(4096)
        self.received = 0
        #: Bytes left out because too much was already waiting.
        self.dropped = 0

    @property
    def listening(self):
        """True once the browser has let the page record."""
        return self.received > 0

    def service(self):
        """Move what the microphone has delivered into the ring; how many
        bytes."""
        moved = 0
        buf = self._buf
        while self.MAX_MOVE is None or moved < self.MAX_MOVE:
            room = min(len(buf), self.ring.space())
            if room < 4:
                break
            n = self._read(memoryview(buf)[:room])
            if not n:
                break
            held = self._room - self.ring.space()
            if self._dropping:
                self._dropping = held > self.resume
            elif held >= self.limit:
                self._dropping = True
            if self._dropping:
                self.dropped += n
            else:
                self.ring.write(memoryview(buf)[:n])
            moved += n
        self.received += moved
        return moved

    def _read(self, view):
        return self._mic.readinto(view)

    def source(self):
        return self.drift

    def name(self):
        return "live input"

    def held_frames(self):
        return self.drift.fill

    def period_frames(self):
        return 1024

    def close(self):
        self._mic.close()


class HostInput(BrowserInput):
    """A desktop computer's capture device, through the host's audio backend.

    It is `BrowserInput`'s ring and drift resampler, filled from the app's
    loop, but `service` never waits for the device: it reads only what has
    already arrived and moves a bounded amount, so a quiet or busy device
    can't hold the loop up. `device` is the backend's own name for the
    capture device, or None for the default. `received` and `dropped` count
    the bytes moved and the bytes left out.
    """

    name_in = "the computer's input"

    # A desktop's loop runs every few ms and its capture queue is small, so
    # the ring keeps 85 ms: 20 ms of cushion for a late frame and the rest
    # for the device's own 512-frame chunks. The browser's 256 ms is for
    # pages that stall for hundreds of ms.
    RING_BLOCKS = 128
    TARGET = 4096
    # Two ring blocks' worth of capture queue per call, so a loop that fell
    # behind catches up over a few ticks.
    MAX_MOVE = 16384

    def __init__(self, device=None, target=None):
        backend = _host_backend()
        if backend is None:
            raise RuntimeError("no host audio backend can capture here")
        options = {"timeout_ms": 0} if backend == "sdl2_audio" else {}
        super().__init__(target=target, device=device, **options)
        # SDL answers 0 at once with timeout_ms=0; ALSA's and Windows' reads
        # wait for data, so ask them how much they have.
        self._polls = backend == "sdl2_audio"

    def _read(self, view):
        size = len(view)
        if not self._polls:
            size = min(size, self._mic.queued_size())
            size -= size % (CHANNELS * 2)
            if size <= 0:
                return 0
        return self._mic.readinto(view[:size])

    def period_frames(self):
        return 512


def _endpoint_name(audioif, device, capture):
    try:
        return audioif.endpoint(device, capture)[1]
    except (AttributeError, OSError):
        return device or ("default input" if capture else "default output")


def _same_clock(audioif, speaker, mic):
    try:
        return audioif.same_clock(speaker, mic)
    except (AttributeError, OSError):
        # A build that can't tell: two clocks is the safe guess, since the
        # resampler holds one clock as well as two.
        return False
