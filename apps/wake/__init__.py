# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Wake word: listens for "Hey Jarvis" and flashes on each detection.

It listens on whatever microphone the device is set to, the one chosen
under Audio in, or the board's own microphones when nothing is chosen. A
USB mic chosen there is heard as soon as it's plugged in. The input is
asked for the model's own 16 kHz, mono; one without 16 kHz is taken at 48,
32 or 24 kHz and filtered down (``feed.py``). It needs firmware built with
``tflite`` and audiodsp's ``audiofeatures``, and omnipython's
``medialink``; a USB mic also needs ``usbdev-host-audio``. On a computer's
CPython, ``tflite`` is omnipython-desktop's, over LiteRT
(``pip install "omnipython-apps[wake]"``), and the input is the computer's microphone.
The model, ``hey_jarvis.json``, loads from where `applibs.app.places` keeps
``models``: Documents/OmniPython/models on a computer; on a board a USB
flash drive's ``/usb/models``, the SD card's ``/sd/models``, then
``/models`` on flash, then ``/data/models``. The drive and card are mounted
read-only and unmounted again at once: the model is read in before that. ``hey_jarvis.json`` and
``hey_jarvis.tflite`` come from ESPHome's micro-wake-word-models: where none
of those folders has them, the app fetches them once into the first that
takes a file (``model.py``). The links are at
https://github.com/PyDevices/apps/blob/main/docs/reference/models.md
"""

import sys

import lvgl as lv
from multimer import ticks_diff, ticks_ms
from applibs.app import places
from applibs.ui import look as ui
from applibs.ui.level import Progress

from . import model

try:
    from . import feed
except ImportError as e:  # CPython without scipy: main() says so
    feed = None
    _feed_error = e

MODEL = "hey_jarvis.json"
MODELS = "models"  # the kind of file, for applibs.app.places
PHRASE = "Hey Jarvis"
FLASH_MS = 1500
TICK_MS = 20
READ_MS = 10  # audio per read
BUSY_MS = 12  # reading per tick, so a backlog can't hold the screen up

state = None  # for the console


def _load_model():
    """The detector. OSError when no ``models`` folder has the model."""
    from medialink.wakeword import MicroWakeWord

    mounted = places.mount()
    try:
        path = places.find(MODELS, MODEL)
        if path is None:
            raise OSError("%s is in none of %s" % (MODEL, places.where_text(MODELS)))
        return MicroWakeWord(path)
    finally:
        places.unmount(mounted)


def _input_name(chosen):
    """What the status line calls the input in use."""
    for ep in chosen:
        return ep.label
    return "the built-in microphones"


def main(scope):
    global state
    try:
        import audiofeatures  # noqa: F401
        import tflite  # noqa: F401
        from medialink.wakeword import MicroWakeWord  # noqa: F401

        if feed is None:
            raise _feed_error
    except ImportError as e:
        if sys.implementation.name == "cpython":
            text = ("%s.\n\nOn a computer, Wake word runs on LiteRT:\n"
                    'pip install "omnipython-apps[wake]", then open the app again.' % (e,))
        else:
            text = "Wake word needs firmware with tflite and audiofeatures, and the medialink package: %s." % (e,)
        ui.missing(scope, "missing: tflite, audiofeatures or medialink", text)
        return
    scr = scope.root
    status = ui.status(scope)  # first: on a narrow screen it takes a row from scope.size
    status.set_text("starting")
    W, H = scope.size

    # The ring beside a column of text on a wide screen, above it on a tall
    # or square one, both centred in the app's area.
    wide = W * 3 >= H * 4
    cramped = H < 110  # a 160x128 screen under the title row: a small ring, small type, fewer lines
    if cramped:
        d = max(36, min(H - 12, W // 4))
        col_w = W - d - 20
    elif wide:
        d = max(80, min(260, H - 48, W * 2 // 5))
        col_w = min(340, W - d - 64)
    else:
        col_w = W - 24
        d = max(80, min(260, W - 48, H * 2 // 5))
    big = ui.big if col_w >= 300 else ui.tiny if cramped else ui.font
    body = ui.plain(lv.obj(scr))
    body.set_size(W, H)
    body.set_flex_flow(lv.FLEX_FLOW.ROW if wide else lv.FLEX_FLOW.COLUMN)
    body.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    body.set_style_pad_column(8 if cramped else 40, 0)
    body.set_style_pad_row(16 if d >= 160 else 8, 0)

    ring = lv.obj(body)
    ring.set_size(d, d)
    ring.set_style_radius(d // 2, 0)
    ring.set_style_bg_color(ui.PANEL, 0)
    ring.set_style_border_color(ui.ACCENT, 0)
    ring.set_style_border_width(6 if d >= 160 else 2 if cramped else 4, 0)
    ring.remove_flag(lv.obj.FLAG.SCROLLABLE)
    icon = ui.label(ring, lv.SYMBOL.AUDIO, ui.huge if d >= 160 else ui.small if cramped else ui.big, ui.ACCENT)
    icon.center()

    col = ui.plain(lv.obj(body))
    col.set_size(col_w, lv.SIZE_CONTENT)
    col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    col.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.START if wide else lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.START)
    col.set_style_pad_row(12 if big is ui.big else 2 if cramped else 4, 0)
    align = lv.TEXT_ALIGN.LEFT if wide else lv.TEXT_ALIGN.CENTER

    def line(text, font, color):
        lbl = ui.label(col, text, font, color)
        lbl.set_width(col_w)
        lbl.set_style_text_align(align, 0)
        return lbl

    prompt = PHRASE if cramped else 'Say "%s"' % PHRASE  # no room for the word Say
    say = line(prompt, big, ui.WHITE)
    count = line("Detections: 0", big, ui.WHITE)
    last = line("", ui.font if big is ui.big else ui.tiny if cramped else ui.small, ui.MUTED)
    bar = Progress(col, col_w, 24 if big is ui.big else 8 if cramped else 12)
    bar.bar.set_style_bg_color(ui.ACCENT, lv.PART.MAIN)
    caption = line("model score", ui.small if big is ui.big else ui.tiny, ui.MUTED)
    if cramped:
        # No room for the caption, and the last line only when it has something to say.
        caption.add_flag(lv.obj.FLAG.HIDDEN)

    def tell(short, text, under=True):
        """The status line says *text*; on a cramped screen it says *short*,
        which fits beside the title, and *text* goes under the ring, cut
        to one line, unless *under* is False."""
        if not cramped:
            status.set_text(text)
            return
        status.set_text(short)
        if under:
            last.set_text(text)
            last.remove_flag(lv.obj.FLAG.HIDDEN)

    if cramped:
        last.add_flag(lv.obj.FLAG.HIDDEN)
        last.set_long_mode(lv.label.LONG_MODE.DOTS)
        last.set_height(last.get_style_text_font(0).line_height)

    st = state = {"mic": None, "feed": None, "ww": None, "buf": None, "hits": 0, "flash": None,
                  "t0": ticks_ms(), "best": 0.0, "chosen": [], "error": None}

    def close_mic():
        mic = st["mic"]
        st["mic"] = None
        if mic is not None:
            try:
                mic.close()
            except Exception as e:
                print("wake: mic close:", e)

    def close():
        close_mic()
        st["ww"] = None

    scope.on_close(close)

    def open_mic():
        # The input the device is set to: boarddev.pcm_in follows the
        # Audio in choice, and is the board's own microphones without one.
        import boarddev
        from audiodev import AudioFormat

        close_mic()
        name = _input_name(st["chosen"])
        try:
            mic, fd = feed.open_input(boarddev.pcm_in, lambda rate: AudioFormat(rate, 1, 16))
            mic.open()
        except Exception as e:  # noqa: BLE001 - say why on the screen, keep the app up
            tell("can't listen", "can't listen on %s: %s" % (name, e))
            print("wake: input:", repr(e))
            return
        st["mic"], st["feed"] = mic, fd
        st["buf"] = bytearray(fd.rate // 1000 * READ_MS * 2)
        st["t0"] = ticks_ms()
        st["ww"].reset()
        tell("listening", "listening on %s, %d kHz" % (name, fd.rate // 1000), under=False)
        print("wake: listening on %s, %d kHz" % (name, fd.rate // 1000))

    def moved(chosen):
        st["chosen"] = chosen
        if st["ww"] is not None:
            open_mic()

    def no_model(e):
        tell("no model", "no model: put %s in %s" % (MODEL, places.where_text(MODELS)))
        # Again under the ring, where it wraps: a narrow status line cuts it short.
        last.set_text("No model (%s): put %s in %s." % (e, MODEL, places.where_text(MODELS)))
        last.remove_flag(lv.obj.FLAG.HIDDEN)
        print("wake: model:", e)

    def fetched(path, error):
        if error is not None:
            no_model(error)
            return
        print("wake: fetched the model into", places.shown(path.rpartition("/")[0]))
        setup(None, fetch=False)

    def setup(t, fetch=True):
        # One step per tick, so the screen draws between them.
        if t is not None:
            t.deinit()
        status.set_text("loading the model")
        try:
            st["ww"] = _load_model()
        except Exception as e:
            if not fetch:
                no_model(e)
                return
            # The first start: fetch it once, off the main thread.
            tell("fetching", "fetching the model, once (%d KB)" % (model.BYTES // 1024))
            print("wake: model:", e)
            scope.worker.submit(lambda: model.fetch(places.write_folder(MODELS)), fetched, key="wake-model")
            return
        st["chosen"] = scope.follow("audio.in", moved)
        open_mic()
        scope.every(TICK_MS, listen)
        scope.every(250, show)

    def listen(t):
        mic, ww, fd, buf = st["mic"], st["ww"], st["feed"], st["buf"]
        if mic is None:
            return
        began = ticks_ms()
        while ticks_diff(ticks_ms(), began) < BUSY_MS:
            try:
                n = mic.readinto(buf)
            except OSError as e:  # a USB mic pulled out, a stalled codec
                tell("stopped", "%s stopped: %s" % (_input_name(st["chosen"]), e))
                print("wake: read:", e)
                close_mic()
                return
            if not n:
                return
            for pcm in fd.push(memoryview(buf)[:n]):
                if ww.feed(pcm, feed.MODEL_RATE, 1):
                    hit()
                if ww.probability > st["best"]:
                    st["best"] = ww.probability

    def hit():
        st["hits"] += 1
        st["flash"] = ticks_ms()
        secs = ticks_diff(ticks_ms(), st["t0"]) // 1000
        print("wake: %s (#%d at %d s)" % (PHRASE, st["hits"], secs))
        count.set_text("Detections: %d" % st["hits"])
        last.set_text(("last at %d:%02d" if cramped else "last at %d:%02d after it started listening") % (secs // 60, secs % 60))
        last.remove_flag(lv.obj.FLAG.HIDDEN)
        ring.set_style_bg_color(ui.GOOD, 0)
        ring.set_style_border_color(ui.WHITE, 0)
        icon.set_text(lv.SYMBOL.OK)
        icon.set_style_text_color(ui.WHITE, 0)
        say.set_text("%s!" % PHRASE)

    def show(t):
        bar.set(st["best"])
        st["best"] = 0.0
        f = st["flash"]
        if f is not None and ticks_diff(ticks_ms(), f) > FLASH_MS:
            st["flash"] = None
            ring.set_style_bg_color(ui.PANEL, 0)
            ring.set_style_border_color(ui.ACCENT, 0)
            icon.set_text(lv.SYMBOL.AUDIO)
            icon.set_style_text_color(ui.ACCENT, 0)
            say.set_text(prompt)

    scope.every(200, setup)
