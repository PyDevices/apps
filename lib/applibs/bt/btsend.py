# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Send over Bluetooth: a file an app holds goes to a paired phone or computer.

On a board whose firmware has btclassic's Object Push, the Shell offers it
as a file action (`applibs.app.fileactions`) on every file, so an app's Share
button lists "Send over Bluetooth". A tap there lists the phones and
computers the board is paired with; choose one and the file goes, as from
another phone. A phone usually asks its owner to accept it first. A card
over the app says how it went::

    from applibs.app import btsend

    btsend.offer()                      # the Shell does this once
    send = btsend.Send("/sd/photo.jpg", addr, on_done=print)
    send.start()                        # then it runs on the App's timers

It shares the board's one radio with the Bluetooth speaker and Receive
files (`services.take_radio`), and with Receive files on it sends through
that service's Object Push. The file is read into memory to send, so one
larger than `MAX_BYTES`, or than a third of the free heap, isn't sent.
"""

import gc
import os
from errno import ETIMEDOUT

from multimer import ticks_diff, ticks_ms

from applibs.app import services

#: What the file action is called.
LABEL = "Send over Bluetooth"
#: The radio, as `services.take_radio` counts its users.
RADIO = "bluetooth"
USER = "btsend"
TICK_MS = 200  # how often a send is looked at
#: How long a send may take, the phone's question to its owner included, in
#: milliseconds.
WAIT_MS = 120000
#: The largest file it sends, in bytes.
MAX_BYTES = 4 * 1024 * 1024
#: What a phone is told a file is, by its extension.
TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "bmp": "image/bmp", "gif": "image/gif",
         "mp3": "audio/mpeg", "wav": "audio/wav", "txt": "text/plain", "vcf": "text/x-vcard",
         "pdf": "application/pdf", "mp4": "video/mp4"}

_bits = None  # stands in for btclassic, in tests


def _btclassic():
    if _bits is not None:
        return _bits
    try:
        import btclassic
    except ImportError:
        return None
    return btclassic


def available():
    """Whether this board can send: btclassic with Object Push."""
    bits = _btclassic()
    return bits is not None and hasattr(bits, "ObjectPush")


def offer(bits=None):
    """Offer "Send over Bluetooth" on every file, where the board can send.
    *bits* stands in for btclassic. Returns whether it's offered."""
    global _bits
    if bits is not None:
        _bits = bits
    if not available():
        return False
    from applibs.app import fileactions

    fileactions.register(LABEL, takes, run)
    return True


def takes(path):
    """Whether *path* is a file that can go: not a folder, not empty."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return st[0] & 0o170000 == 0o100000 and st[6] > 0


def address(addr):
    """*addr*, 6 bytes, as ``"9C:5F:B0:56:67:1B"``."""
    return ":".join("%02X" % b for b in addr)


def devices():
    """``[(addr, name), ...]``: the Bluetooth Classic devices the board is
    paired with. A device is named when the Bluetooth speaker knows it (the
    phone playing), else shown by its address."""
    bits = _btclassic()
    if bits is None:
        return []
    names = {}
    speaker = services.get("btspeaker")
    sink = speaker.sink if speaker is not None else None
    if sink is not None and sink.peer is not None and sink.peer_name:
        names[bytes(sink.peer)] = sink.peer_name
    out = []
    for addr in bits.Bluetooth().paired():
        addr = bytes(addr)
        out.append((addr, names.get(addr) or address(addr)))
    return out


def _limit():
    try:
        free = gc.mem_free()
    except AttributeError:  # CPython
        return MAX_BYTES
    return min(MAX_BYTES, free // 3)


def _type(name):
    dot = name.rfind(".")
    return TYPES.get(name[dot + 1:].lower()) if dot > 0 else None


class Send:
    """One file going to one device.

    `start` reads *path* and hands it to the radio, then a timer on the App
    follows it; *on_done* is called once with None when it went, or a few
    words saying why it didn't.

    Args:
        path (str): the file.
        addr (bytes): the paired device, 6 bytes.
        on_done: called with None or why.
        app: what its timer runs on; the current App when None.
    """

    def __init__(self, path, addr, on_done, app=None):
        self.path = path
        self.name = path.rsplit("/", 1)[-1]
        self.addr = addr
        self.on_done = on_done
        self.app = app
        self.size = 0
        self.bt = None
        self.push = None
        self.own = False  # it made the Object Push, so it ends it
        self.was_on = True
        self.timer = None
        self.began = None
        self.why = None
        self.done = False

    def start(self):
        """Read the file and begin sending it. On failure *on_done* is
        called before it returns."""
        try:
            size = os.stat(self.path)[6]
        except OSError:
            self._finish("the file is gone")
            return
        if size > _limit():
            self._finish("too big to send (%d KB)" % (size // 1024))
            return
        try:
            with open(self.path, "rb") as f:
                data = f.read()
        except (OSError, MemoryError) as e:
            self._finish("couldn't read it (%s)" % e)
            return
        self.size = len(data)
        bits = _btclassic()
        if bits is None:
            self._finish("this board has no Bluetooth Classic")
            return
        self.bt = bits.Bluetooth()
        self.was_on = self.bt.active()
        services.take_radio(RADIO, USER, self.was_on)
        try:
            from .btfiles import _object_push

            self.push, self.own = _object_push(bits, self.bt)
            # The radio takes a copy; timeout 0 returns while it goes.
            self.push.send(self.name, data, addr=self.addr, type=_type(self.name), timeout=0)
        except OSError as e:
            if e.errno != ETIMEDOUT:  # what timeout 0 raises while the file goes
                self._finish(_why(e))
                return
        data = None
        self.began = ticks_ms()
        app = self.app
        if app is None:
            from appdev import App

            app = App.current() or App()
        self.timer = app.every(TICK_MS, self._tick)

    def _tick(self, t=None):
        push = self.push
        if push is None or self.done:
            return
        if push.busy:
            if ticks_diff(ticks_ms(), self.began) >= WAIT_MS:
                self._finish("no answer from the device")
            return
        if push.sent >= self.size:
            self._finish(None)
        else:
            self._finish("the device turned it down, or went away")

    def _finish(self, why):
        if self.done:
            return
        self.done = True
        self.why = why
        if self.timer is not None:
            self.timer.deinit()
            self.timer = None
        push = self.push
        self.push = None
        receiver = services.get("btfiles")
        if push is not None and self.own and (receiver is None or receiver.push is None):
            push.deinit()
        if self.bt is not None and services.give_radio(RADIO, USER, self.was_on):
            self.bt.active(False)
        if why is None:
            print("btsend: sent %s, %d bytes" % (self.name, self.size))
        else:
            print("btsend: didn't send %s: %s" % (self.name, why))
        self.on_done(why)


def _why(e):
    text = str(e)
    if text.startswith("btclassic: "):
        text = text[len("btclassic: "):]
    return text or "it couldn't be sent"


# -- on the screen ----------------------------------------------------------------


def run(scope, path):
    """The file action: over the app, the paired devices to send *path* to,
    then a card that says how it went."""
    return _choose(scope, "Send %s to" % path.rsplit("/", 1)[-1],
                   lambda root, addr, who: _send(scope, root, path, addr, who))


def get_card(scope):
    """Choose a device to ask for its owner's contact card."""
    import lvgl as lv
    from .btfiles import pull_card

    def pull(root, addr, who):
        root.delete()
        root, card = _card(lv, scope)
        words = _note(lv, card, "Asking %s for a card..." % who)

        def fetch(timer):
            # Draw the note before Bluetooth can hold the screen.
            lv.refr_now(None)
            try:
                path = pull_card(addr)
                message = "Saved %s" % path
            except (OSError, MemoryError) as e:
                message = "Couldn't get a card from %s. %s" % (who, e)
            words.set_text(message)
            _button(lv, card, "OK", root.delete)

        scope.after(1, fetch)

    return _choose(scope, "Get contact card from", pull)


def _choose(scope, prompt, action):
    import lvgl as lv

    root, card = _card(lv, scope)
    title = lv.label(card)
    title.set_width(lv.pct(100))
    title.set_long_mode(lv.label.LONG_MODE.DOTS)
    title.set_text(prompt)
    found = devices()
    if not found:
        _note(lv, card, "Nothing is paired yet. Pair a phone or computer in Settings, on the Bluetooth page.")
    for addr, who in found:
        _button(lv, card, who, lambda addr=addr, who=who: action(root, addr, who))
    _button(lv, card, "Cancel", root.delete)
    return root


def _send(scope, root, path, addr, who):
    import lvgl as lv

    root.delete()
    name = path.rsplit("/", 1)[-1]
    root, card = _card(lv, scope)
    words = _note(lv, card, "Sending %s to %s. A phone asks to accept it." % (name, who))
    shown = [True]
    root.add_event_cb(lambda e: shown.__setitem__(0, False), lv.EVENT.DELETE, None)
    _button(lv, card, "OK", root.delete)

    def done(why):
        if shown[0]:
            words.set_text("Sent %s to %s." % (name, who) if why is None else "Not sent: %s." % why)

    Send(path, addr, done).start()


def _card(lv, scope):
    root = lv.obj(scope.root)
    root.set_size(lv.pct(100), lv.pct(100))
    root.set_style_bg_color(lv.color_hex(0x000000), 0)
    root.set_style_bg_opa(lv.OPA._60, 0)
    root.set_style_radius(0, 0)
    root.set_style_border_width(0, 0)
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    card = lv.obj(root)
    card.set_size(lv.pct(80), lv.SIZE_CONTENT)
    card.set_style_max_height(lv.pct(90), 0)
    card.center()
    card.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    card.set_style_pad_row(8, 0)
    return root, card


def _note(lv, card, text):
    note = lv.label(card)
    note.set_width(lv.pct(100))
    note.set_long_mode(lv.label.LONG_MODE.WRAP)
    note.set_text(text)
    return note


def _button(lv, card, text, fn):
    b = lv.button(card)
    b.set_width(lv.pct(100))
    t = lv.label(b)
    t.set_width(lv.pct(100))
    t.set_long_mode(lv.label.LONG_MODE.DOTS)
    t.set_text(text)
    t.center()
    b.add_event_cb(lambda e: fn(), lv.EVENT.CLICKED, None)
    return b
