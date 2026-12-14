# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Security cam's RTSP stream: the camera as H.264, the microphone beside it.

A network video recorder (Frigate, Home Assistant, Blue Iris) and VLC open
``rtsp://<board>:8554/`` and get the camera with sound, as from any network
camera. On an ESP32-P4 the camera's scaler writes each frame straight into
the frame the H.264 encoder reads next (``castio.Rtsp``), so no pixel passes
through Python. The sound is the microphone chosen under Microphone in
Connections, read on a thread of its own and sent as G.711, which every RTSP
viewer plays.

The encoder is the board's only one: Cast, Roku camera and a second screen
can't use it while this runs, and the other way round.
"""

from multimer import ticks_diff, ticks_ms

from applibs.app import connections
from applibs.app.clock import sleep_ms

try:
    import castio
except ImportError:  # only an ESP32-P4 has the encoder: `available` says so
    castio = None

try:
    import _thread
except ImportError:  # a build without threads can't read the microphone beside the stream
    _thread = None

PORT = 8554
#: The stream sizes tried, widest first: each side a multiple of 16, as the
#: encoder needs. The first the camera and the encoder's memory allow wins.
SIZES = ((1280, 720), (960, 544), (640, 352))
FPS = 25
BITRATE = {1280: 2_000_000, 960: 1_500_000, 640: 1_000_000}
#: The microphone's rate: castio sends 8 kHz, and takes any multiple of it.
RATE = 16000
CHUNK_MS = 20  # each piece of sound handed over, as castio packs it


def available():
    """Whether this device can serve RTSP: an ESP32-P4's firmware, with castio."""
    return castio is not None and hasattr(castio, "Rtsp") and _thread is not None


def encoder_room(width):
    """(largest free block of internal RAM, what the encoder needs), in bytes.

    The P4's H.264 encoder keeps its reference rows in one block of internal
    RAM, 1,152 bytes for each 16 pixels of width, and nothing else will do."""
    need = 3 * 16 * 24 * (width // 16) + 128
    try:
        import esp32

        heaps = esp32.idf_heap_info(esp32.HEAP_DATA)
    except (ImportError, AttributeError):
        return need, need
    return max((h[2] for h in heaps if h[0] < 1_000_000), default=0), need


def pick_size(cam_w, cam_h):
    """The widest of `SIZES` the camera fills and the encoder has room for."""
    fits = [s for s in SIZES if s[0] <= cam_w and s[1] <= cam_h] or [SIZES[-1]]
    for w, h in fits:
        room, need = encoder_room(w)
        if room >= need:
            return w, h
    return fits[-1]


def source(cam_w, cam_h, w, h):
    """The block of the camera's picture that becomes the stream.

    A camera at least as big as the stream gives its middle, copied 1:1,
    which keeps up with 25 fps. A smaller one gives its middle with the
    stream's shape, scaled up, so nothing is stretched."""
    if cam_w >= w and cam_h >= h:
        return ((cam_w - w) // 2) & ~1, ((cam_h - h) // 2) & ~1, w, h
    if cam_w * h > cam_h * w:
        cw, ch = cam_h * w // h, cam_h
    else:
        cw, ch = cam_w, cam_w * h // w
    cw &= ~1
    ch &= ~1
    return ((cam_w - cw) // 2) & ~1, ((cam_h - ch) // 2) & ~1, cw, ch


class Stream:
    """The camera served over RTSP, with sound when there's a microphone.

    Args:
        scope: the app's scope: the microphone follows its Connections choice.
        cam_size: the camera's ``(width, height)``.
        sound (bool): send the microphone too.
        on_error (callable): told in words why the microphone can't be used;
            the video goes on without it.

    Raises:
        OSError, MemoryError: the encoder is in use, or there's no room for it.
    """

    def __init__(self, scope, cam_size, sound=True, on_error=None):
        self.width, self.height = pick_size(*cam_size)
        self.src = source(cam_size[0], cam_size[1], self.width, self.height)
        self.on_error = on_error or (lambda text: None)
        self.mic = None  # what the thread reads, swapped when the choice moves
        self.sound = None
        self.mic_error = None
        self._reading = False
        self._readers = 0
        self.fed = 0  # frames this side handed the encoder
        rate = RATE if sound else 0
        self.rtsp = castio.Rtsp(self.width, self.height, fps=FPS, bitrate=BITRATE[self.width], port=PORT,
                                yuv420=True, audio_rate=rate)
        try:
            self.rtsp.start()
            if sound:
                self._open_mic(scope)
        except BaseException:
            self.close()
            raise

    def _open_mic(self, scope):
        try:
            from audiodev import AudioFormat

            self.sound = connections.Sound(scope, AudioFormat(RATE, 1, 16), speaker=False, on_error=self.on_error)
            self.mic = self.sound.open_mic()
            self.mic.open()
        except Exception as e:
            mic, self.mic = self.mic, None
            if mic is not None:
                try:
                    mic.close()
                except OSError:
                    pass
            self.mic_error = str(e)
            self.on_error("No sound: %s" % (e,))
            return
        self.sound.attach(self)  # a new choice of microphone lands in self.mic
        self._reading = True
        try:
            _thread.stack_size(8 * 1024)
        except ValueError:
            pass  # CPython: smaller than its least; its default does
        self._readers = 1
        try:
            _thread.start_new_thread(self._read, ())
        except BaseException:
            self._readers = 0
            raise
        finally:
            _thread.stack_size(0)

    def _read(self):
        # A read waits for its 20 ms of sound and lets the camera's loop run
        # meanwhile; castio stamps each piece by the samples, so a piece that
        # comes late behind a camera frame still plays in its place.
        try:
            buf = bytearray(RATE * CHUNK_MS // 1000 * 2)
            view = memoryview(buf)
            while self._reading:
                mic = self.mic
                try:
                    n = mic.readinto(buf)
                except OSError as e:
                    if self.mic is mic:  # not a microphone swapped mid-read
                        self.mic_error = str(e)
                        sleep_ms(100)
                    continue
                if n and self._reading:
                    self.rtsp.offer_audio(view[:n])
        finally:
            self._readers = 0

    def step(self, camera, timeout=100):
        """The camera's next frame into the encoder, when it wants one: True
        when a frame went. False while it encodes the last one, while no one
        watches, or when the camera had none within *timeout* ms."""
        buf = self.rtsp.buffer()
        if buf is None:
            return False
        if camera.capture_scaled(buf, self.width, self.height, src_rect=self.src, yuv420=True, timeout=timeout) is None:
            return False
        self.rtsp.offer()
        self.fed += 1
        return True

    def stats(self):
        """castio's counters (``viewers``, ``frames``, ``drops``,
        ``audio_packets``, ``audio_lost`` and the rest), with the
        microphone's own as ``mic_captured`` and ``mic_dropped`` where it
        counts them."""
        s = dict(self.rtsp.stats())
        mic = self.mic
        get = getattr(mic, "stats", None)
        if get is not None:
            try:
                m = get()
                s["mic_captured"] = m.get("captured", 0)
                s["mic_dropped"] = m.get("dropped", 0)
            except Exception:
                pass
        return s

    def close(self):
        """End every viewer's stream, then give back the encoder and the microphone."""
        self._reading = False
        if self.sound is not None:
            self.sound.attach(None)
            self.sound = None
        end = ticks_ms()
        while self._readers and ticks_diff(ticks_ms(), end) < 1000:
            sleep_ms(5)
        try:
            if self.rtsp is not None:
                self.rtsp.close()
        finally:
            self.rtsp = None
            if self.mic is not None:
                mic, self.mic = self.mic, None
                mic.close()
