# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Bluetooth Receiver: the screen of the board's Bluetooth speaker.

Turn on the Bluetooth speaker (in Settings, or with the button this app shows
while it's off), pair a phone with the board's name and play anything:
music, a podcast, a video's sound. The speaker plays it through Home, Clock
and every other app; this app shows it. The screen shows the cover large,
then everything the sender says about the track (title, artist, album, track
number, genre, length and where it's up to) and about the link (the sender's
name, the codec and the rate). The buttons drive the sender's player (hold a
skip button to fast forward or rewind), and the volume slider is the one on
the phone. Shuffle and repeat show the player's modes and change them, when
the sender reports them. While the phone streams, a spectrum of what plays
runs under a smaller cover; before it does, the cover takes that room.

With the speaker's "Phone calls" setting on (it's off until you turn it on,
in Settings), the board is also the phone's hands-free unit, as a car kit
is: the phone's battery and signal show at the top right, and a call shows a
card over the player with the caller's name from the phone's contacts (or
their number, for someone who isn't in them), to answer or decline. An
answered call plays through the board's speaker and sends its microphones to
the phone, and the music comes back when the call ends. On a board whose
Bluetooth can't carry a call's audio (``HandsFree.call_audio`` is False), the
card answers and hangs up, and you talk on the phone. A ringing call chimes
every few seconds, whatever app is open.

The keypad button beside the phone's signal opens its keypad, which dials
a number or calls the last one again (Redial), and its texts.

A new text chimes once, over the music (but not over a call's audio on the
board), and shows its sender and its start in a card along the bottom, with
the speaker's "Texts" setting on, as it is until you turn it off. Tap the
card, or the text in the keypad button's Texts page, to read all of it and
answer: a tap on a short answer sends it, or write your own. The phone asks
its owner to allow this the first time, and sends the answers itself.

The speaker is `applibs.bt.btspeaker`; it needs a firmware with ``btclassic``.
On a computer with no Bluetooth module the app plays a demo: a pretend phone
that pairs, plays a few tracks and follows the buttons, with the calls
setting as a switch in the header, kept in the app's ``config.json``.
"""

import json
import sys

import lvgl as lv
from multimer import ticks_diff, ticks_ms

from applibs.app import data as appdata
from applibs.bt import btspeaker
from applibs.app import keys, services
from applibs.bt.btspeaker import MAP_BYTES, MAP_PENDING_MS, MAP_TRIES, MAP_WAIT_MS, RING_MS, UI_MS, Speaker, _microphone, _speaker
from applibs.app.boardshell import CAP_ROW
from applibs.app.shell import is_round
from applibs.ui.controls import glyphs
from applibs.app import settings
from applibs.ui import look as ui

from .phone import CARD_MS, Phone, TextCard
from .screen import BANDS, Screen, calls_switch, settings_link, switch_header

BARS_MS = 66  # how often the spectrum moves
COVER_PX = 200  # AVRCP covers are 200 x 200; a larger one is halved to fit
COVER_JPEG = 96 * 1024  # room for the cover's JPEG
USER = "btreceiver"  # what the app counts as, among the speaker's users
SERVICE = "btspeaker"
# The keys the open screen adds to the speaker's state, taken out when it closes.
VIEW_KEYS = ("screen", "levels", "levels_for", "answered", "switch", "config", "phone", "card", "pad")

state = None  # the speaker's state while the app is open, for the console
# What Android sends for a field it doesn't know, the title included when
# nothing is playing.
UNSAID = "Not Provided"
# A tap moves repeat on the way a phone's player does, and turns shuffle on
# or off. "group" (a sender's own mode) goes back to off.
NEXT_REPEAT = {"off": "all", "all": "single"}
#: The demo's settings, kept in ``config.json`` in its data folder. On a
#: board they're the speaker's, in Settings.
DEFAULTS = {"calls": False, "texts": True}
OFFER = ("The Bluetooth speaker is off. Turn it on and the board plays what a phone sends it, "
         "in this app and every other. It stays on until you turn it off in Settings.")


def _said(text):
    """*text*, or "" when the sender says it doesn't know."""
    return "" if text == UNSAID else text


# -- the demo's parts: a private speaker on a computer uses these -------------


def _open_sink():
    """The demo's ``(radio, sink, bits, radio_was_on)`` on a computer; None
    elsewhere."""
    if not appdata.desktop():
        return None
    from . import demo

    return demo.DemoRadio(), demo.DemoSink(), demo, True


def _close_sink(sink):
    sink.deinit()
    return True


def _open_handsfree(bt, sink, bits):
    """The demo's hands-free unit, for the calls setting."""
    demo_unit = getattr(bits, "DemoHandsFree", None)
    if demo_unit is not None:
        return demo_unit(sink)
    return btspeaker._open_handsfree(bt, sink, bits)


def _open_messages(bt, sink, bits):
    """The demo's message service, for the new-text chime."""
    demo_msgs = getattr(bits, "DemoMessages", None)
    if demo_msgs is not None:
        return demo_msgs(sink)
    return btspeaker._open_messages(bt, sink, bits)


def _open_book(bt, bits):
    """The demo's contacts, for a caller's name."""
    demo_book = getattr(bits, "DemoBook", None)
    if demo_book is not None:
        return demo_book()
    return btspeaker._open_book(bt, bits)


def _load_config(scope):
    """The demo's settings: DEFAULTS, overridden by its ``config.json``."""
    try:
        return settings.config(scope, DEFAULTS)
    except (ValueError, AttributeError):  # a scope with no data folder
        return dict(DEFAULTS)


def _save_config(scope, config):
    """Keep *config* in the app's ``config.json``: only what differs from
    DEFAULTS."""
    changed = {k: v for k, v in config.items() if DEFAULTS.get(k) != v}
    try:
        path = appdata.join(scope.data_dir, "config.json")
        with open(path, "w") as f:
            f.write(json.dumps(changed))
    except (OSError, ValueError, AttributeError) as e:
        print("btreceiver: couldn't save the settings:", e)


def _linked(unit):
    """Whether the phone's hands-free link or message service is open."""
    return unit is not None and bool(unit.connected)


def _streaming(sink):
    """Whether audio flows from the sender, whatever its player reports."""
    return sink.connected and bool(getattr(sink, "streaming", False))


def _levels(out, demo_mode):
    """A source of BANDS levels, 0 to 1, for what *out* plays, or None."""
    try:
        if demo_mode:
            from spectrum.fake_music import FakeMusic

            return FakeMusic(BANDS)
        from spectrum.analyzer import levels_for

        return levels_for(out)(BANDS)
    except (ImportError, ValueError, AttributeError, OSError) as e:
        print("btreceiver: no spectrum:", e)
        return None


def main(scope):
    if Speaker.available():
        _on_board(scope)
        return
    if not appdata.desktop():
        ui.missing(scope, "missing: btclassic",
                   "Bluetooth Receiver needs a firmware with btclassic, the Bluetooth Classic module.")
        return
    # A computer: a speaker of the app's own, on the demo's pretend phone,
    # whose timers end with the app.
    config = _load_config(scope)
    sp = Speaker(scope, dict(config, on=True), parts=sys.modules[__name__])
    try:
        sp.start()
    except OSError as e:
        sp.stop()
        ui.missing(scope, "missing: btclassic", str(e))
        return

    def set_calls(on):
        config["calls"] = on
        _save_config(scope, config)
        sp.settings["calls"] = on
        sp.changed("calls", on)

    close = _view(scope, sp, config, set_calls, None)

    def closed():
        close()
        sp.stop()

    scope.on_close(closed)


def _on_board(scope):
    # The board's speaker is a service: the app shows it while it runs, and
    # offers to turn it on while it's off.
    shown = {}

    def show():
        sp = services.get(SERVICE)
        if sp is None:
            shown["close"] = _offer(scope, turned_on)
        else:
            shown["close"] = _view(scope, sp, None, None, stopped)

    def swap():
        close = shown.pop("close", None)
        if close is not None:
            close()
        show()

    def turned_on():
        swap()

    def stopped():
        # Told from inside the speaker's stop: the screen changes after it.
        scope.after(1, lambda t=None: swap())

    def closed():
        close = shown.pop("close", None)
        if close is not None:
            close()

    show()
    scope.on_close(closed)


def _offer(scope, turned_on):
    """What shows while the speaker is off: what it does, and a button that
    turns it on. Returns what takes it away."""
    status = ui.status(scope)
    W, H = scope.size
    words = ui.label(scope.root, OFFER, ui.font, ui.WHITE)
    words.set_width(min(W - 48, 520))
    words.set_long_mode(lv.label.LONG_MODE.WRAP)
    words.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    words.align(lv.ALIGN.CENTER, 0, -36)

    def press():
        try:
            if not services.ready():
                launcher = getattr(scope, "launcher", None)
                services.boot(getattr(launcher, "app", None) or scope)
            services.enable(SERVICE, True)
        except Exception as exc:  # noqa: BLE001 - say why and stay off
            print("btreceiver: the speaker didn't start:", exc)
            status.set_text(str(exc)[:60])
            return
        turned_on()

    btn, _ = ui.button(scope.root, "Turn on", press, w=180, h=56)
    btn.align_to(words, lv.ALIGN.OUT_BOTTOM_MID, 0, 24)

    def close():
        status.set_text("")
        scope.root.clean()

    return close


def _view(scope, sp, config, set_calls, stopped):
    """Show the running speaker *sp* on *scope*. *config* and *set_calls*
    are the demo's calls switch; on a board the header has a link to
    Settings instead, and *stopped* is called when the speaker turns off.
    Returns what takes the screen away."""
    global state
    bt, sink, bits = sp.bt, sp.sink, sp.bits
    demo_mode = sp.demo
    name = bt.config("name")
    try:
        pin = bt.config("pin")
    except (ValueError, OSError):  # a firmware that doesn't read it back
        pin = None
    status = ui.status(scope)
    status.set_text("demo" if demo_mode else sp.status)

    def toggle():
        if sink.playing:
            sink.pause()
        else:
            sink.play()

    def volume(v):
        sink.volume = v

    def setting(name, value):
        # The sender answers with its new state, which the button then shows.
        try:
            sink.setting(name, value)
        except (OSError, ValueError) as e:
            print("btreceiver: %s:" % name, e)

    def repeat():
        setting("repeat", NEXT_REPEAT.get(getattr(sink, "repeat", None), "off"))

    def shuffle():
        setting("shuffle", "all" if getattr(sink, "shuffle", None) == "off" else "off")

    def answer():
        st["hf"].answer()

    def hangup():
        st["hf"].hangup()

    def mute():
        sp.mute()
        show_call()

    def route_audio():
        # The phone says when the audio has moved; the AUDIO bit follows.
        if st["hf"].audio:
            st["hf"].disconnect_audio()
        else:
            st["hf"].connect_audio()

    def open_phone():
        # The keypad with calls on; the texts when they're all there is.
        st["card"].hide()
        st["phone"].open("keypad" if _linked(st["hf"]) else "texts")

    on = {"play": toggle, "next": sink.next, "previous": sink.previous, "seek": sink.seek, "volume": volume,
          "repeat": repeat, "shuffle": shuffle, "answer": answer, "hangup": hangup, "mute": mute,
          "route": route_audio, "phone": open_phone}
    W, H = scope.size
    rect = getattr(scope, "rect", None) or (0, 0, W, H)
    round_ = W == H and tuple(rect[:2]) == (0, 0) and is_round()
    root = scope.root
    bar = getattr(scope, "bar", None)
    if bar is not None and bar.compact and not round_ and W < 320 and rect[1] < CAP_ROW:
        # The receiver's settings row already has 14 pixels above its controls.
        # Give the compact cap the same clearance as the shell's title row.
        top = max(0, CAP_ROW - rect[1] - 14)
        root = ui.plain(lv.obj(root))
        root.set_pos(0, top)
        H -= top
        root.set_size(W, H)
        root.move_background()
    scr = Screen(root, (W, H), on, switch=switch_header(scope) is None, round_=round_)
    st = state = sp.st
    st.update(screen=scr, levels=None, levels_for=None, answered=None, switch=None,
              config=config if config is not None else sp.settings, pad=None)
    texts_on = {"dial": sp.dial, "texts": lambda: sp.texts, "read": sp.read_text, "reply": sp.reply}
    st["phone"] = Phone(scope.root, scope.size, texts_on, scr.lay)
    st["card"] = TextCard(scope.root, scope.size, lambda text: st["phone"].open(text=text), scr.lay)
    jpeg = bytearray(COVER_JPEG)
    # Covers decode into two buffers made once, taking turns, so LVGL never
    # shows the one being written and a new cover makes no garbage.
    covers = [bytearray(COVER_PX * COVER_PX * 2) for _ in range(2)]

    def levels():
        # The spectrum follows the output: made again when it opens or closes.
        src = st["levels"]
        st["levels"] = None
        if src is not None and hasattr(src, "close"):
            src.close()
        if demo_mode:
            st["levels"] = _levels(None, True) if st["rate"] else None
        elif st["out"] is not None:
            st["levels"] = _levels(st["out"], False)

    def show_phone():
        hf = st["hf"]
        if hf is not None and hf.connected:
            scr.show_phone(hf.battery, hf.signal, hf.service)
        else:
            scr.show_phone(None, None, None)

    def show_call():
        hf = st["hf"]
        if hf is None:
            st["answered"] = None
            scr.show_call(None, "", "", False, False, False)
            return
        call = hf.call
        if call == "active":
            if st["answered"] is None:
                st["answered"] = ticks_ms()
        else:
            st["answered"] = None
        if call in ("incoming", "dialing", "alerting", "active", "held") and st["phone"].is_open:
            st["phone"].close()  # the call's card takes the screen
        scr.show_call(call, sp.name_of(hf.caller), sink.peer_name, hf.audio, st["muted"], demo_mode or st["mic"] is not None,
                      st["takes_audio"])
        show_time()

    def show_time():
        if st["answered"] is not None:
            scr.show_call_time(ticks_diff(ticks_ms(), st["answered"]))

    def show_cover():
        try:
            n = sink.cover_into(jpeg)
        except ValueError as e:  # larger than COVER_JPEG
            print("btreceiver: cover:", e)
            n = 0
        if not n:
            scr.show_cover(None, 0, 0)
            return
        try:
            import jpegio

            dec = jpegio.JpegDecoder()
            w, h = dec.open(memoryview(jpeg)[:n])
            scale = 0
            while (w >> scale) > COVER_PX or (h >> scale) > COVER_PX:
                scale += 1
                if scale > 3:  # the decoder scales down to an eighth at most
                    raise ValueError("a %d x %d cover is too large" % (w, h))
            w, h = w >> scale, h >> scale
            covers.reverse()
            px = memoryview(covers[0])[: w * h * 2]
            dec.decode(px, scale)
        except Exception as e:
            print("btreceiver: cover:", e)
            scr.show_cover(None, 0, 0)
            return
        scr.show_cover(px, w, h)

    def show_link():
        # The sender's name heads the idle screen already. Its battery shows
        # whenever it's connected; the stream's details once the rate is known.
        playing = sink.connected and _said(sink.title)
        link = sink.link() if sink.connected else None
        if link is not None and not sink.sample_rate:
            link["sample_rate"] = 0
        scr.show_source(sink.peer_name if playing else "", link)

    def show_modes():
        # A firmware whose btclassic can't read them back has neither.
        scr.show_modes(getattr(sink, "repeat", None), getattr(sink, "shuffle", None))

    def show_all():
        if not sink.connected:
            scr.show_pairing(name, pin)
            return
        title = _said(sink.title)
        if title:
            scr.show_track(title, _said(sink.artist), _said(sink.album), sink.track_number, sink.track_count,
                           _said(sink.genre))
            scr.show_status(sink.status)
        elif _streaming(sink):
            # Audio with no title, as a computer sends it: the playing view,
            # named for the sender, so the spectrum shows what plays.
            scr.show_track(sink.peer_name or "Unknown", "", "", None, None, "")
            scr.show_status("playing")
            scr.show_position(None, 0)
        else:
            scr.show_status(None)
            scr.show_idle(sink.peer_name)
        show_link()

    settings_bit = getattr(bits, "SETTINGS", 0)

    def heard(event, value):
        # What the speaker read: the screen follows it.
        if event == "sink":
            changed = value
            if changed & (bits.CONNECTION | bits.TRACK | bits.PLAYING | bits.STREAM):
                show_all()
            elif changed & (bits.PEER | bits.STREAM | bits.FORMAT):
                show_link()
            if changed & (bits.CONNECTION | bits.COVER):
                show_cover()
            if changed & bits.VOLUME:
                scr.show_volume(sink.volume)
            if changed & (bits.CONNECTION | settings_bit):
                show_modes()
        elif event == "phone":
            if value & (bits.CONNECTION | bits.PHONE):
                show_phone()
            if value & (bits.CONNECTION | bits.CALL | bits.AUDIO):
                show_call()
        elif event == "calls":
            # The link opened or went, and with it the card and the phone's
            # own battery and signal. The player's battery stays.
            show_phone()
            show_call()
            if not value:
                show_link()
        elif event == "caller":
            show_call()
        elif event == "text":
            phone = st["phone"]
            if phone.page == "texts":
                phone.list_texts()
            elif not phone.is_open:
                st["card"].show(value, ticks_ms())
        elif event == "out":
            levels()
        elif event == "status":
            if not demo_mode:
                status.set_text(value)
        elif event == "stopped" and stopped is not None:
            stopped()

    def follow(t):
        pad = _linked(st["hf"]) or _linked(st["msgs"])
        if pad != st["pad"]:
            st["pad"] = pad
            scr.show_pad(pad)
        card = st["card"]
        if card.text is not None and ticks_diff(ticks_ms(), card.since) >= CARD_MS:
            card.hide()
        st["phone"].tick(keys.is_shown())
        if st["hf"] is not None:
            if st["hf"].call not in ("active", "held"):
                st["muted"] = False
            show_time()
        if sink.connected and _said(sink.title):
            scr.show_position(sink.position, sink.duration)

    def bars(t):
        src = st["levels"]
        # The spectrum takes room from the cover only while there's a stream.
        scr.set_bars(src is not None)
        if scr.call_state is not None:
            return  # under the card
        if src is None or not (sink.playing or _streaming(sink)):
            scr.show_levels(_SILENT)
            return
        scr.show_levels(src.levels(ticks_diff(ticks_ms(), st["t0"]) / 1000))

    def open_settings():
        # At the Bluetooth page, where the speaker's card is.
        if getattr(scope, "launcher", None) is not None:
            scope.switch("settings", at="Bluetooth")

    st["t0"] = ticks_ms()
    sp.use(USER)
    sp.listen(USER, heard)
    show_all()
    show_cover()
    show_modes()
    scr.show_volume(sink.volume)
    levels()
    show_phone()
    show_call()
    if set_calls is not None:
        st["switch"] = calls_switch(scope, config["calls"], set_calls, scr.lay, root)
        control = ()  # the demo's switch goes with the app
    else:
        control = settings_link(scope, open_settings, scr.lay, root)
    timers = [scope.every(UI_MS, follow), scope.every(BARS_MS, bars)]
    if not sink.connected:
        print("btreceiver: pair with %s and play" % name)

    def close():
        for t in timers:
            if t is not None:
                t.deinit()
        sp.release(USER)
        src = st["levels"]
        if src is not None and hasattr(src, "close"):
            src.close()
        for k in VIEW_KEYS + ("t0",):
            st.pop(k, None)
        status.set_text("")
        for obj in control:
            obj.delete()
        scope.root.clean()
        glyphs.forget()

    return close


_SILENT = [0.0] * BANDS
