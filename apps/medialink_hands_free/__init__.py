# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Hands free: talk to another device without a button.

Each side listens to its own microphone. When someone starts to speak, that
side takes the turn and sends, from a moment before the first word so the
word isn't clipped. When they stop, the turn goes back. One side talks at a
time: while the other is talking, this one plays and doesn't listen, so it
doesn't send the other side's voice back.

The screen shows whose turn it is and the state of the link to the peer.
medialink.VoiceActivity decides what counts as speech: audiodsp's speech
detector where the firmware has it, and a level gate over the room's own
noise elsewhere. Name a microWakeWord model's manifest as the wake word, in
Settings on the Link page, and a turn starts only with the word, so the
room's talk stays home. That needs firmware with tflite and audiodsp. The model is looked for in a ``models``
folder, as the Wake app does, wherever `applibs.app.places` keeps ``models``:
Documents/OmniPython/models on a computer; on a board ``/usb/models`` on a
USB flash drive and ``/sd/models`` on the SD card (mounted just while it
loads), ``/models`` on flash, then ``/data/models``. The model files, and where to download them, are at
https://github.com/PyDevices/apps/blob/main/docs/reference/models.md

On a computer it uses the sound input and output chosen in the picker, and moves
to another when you choose one while it runs.

Needs: a microphone and a speaker that boarddev.pcm_in() and pcm_out()
reach, which an OmniPython board package or omnipython-desktop provides, and a
network: a board already on Wi-Fi, or a computer on the same one. Headphones
on a computer keep its speaker out of
its microphone. A piece that is missing is named on the screen, and the rest
of the app keeps running.

Give each side its own name and the other's in Settings, on the Link page,
then choose "Hands free" on the home screen of both.
"""

import medialink
import multimer
from applibs.app import connections, linkapps, places
from audiodev import AudioFormat
from applibs.ui import look as ui

APP = "medialink_hands_free"
# This side's setup, as Settings keeps it on the Link page (`applibs.app.linkapps`):
# `_setup` reads it as the app opens.
NAME = PEER = PEER_ADDRESS = PORT = WAKE_WORD = None
RATE = 16000  # samples a second
HOLD_MS = 800  # how long a turn lasts after the last word


def _setup():
    """Read this side's setup from Settings into the names above."""
    global NAME, PEER, PEER_ADDRESS, PORT, WAKE_WORD
    setup = linkapps.config(APP)
    NAME = setup["name"]
    PEER = setup["peer"]
    PEER_ADDRESS = setup["peer_address"]
    PORT = setup["port"]
    WAKE_WORD = setup["wake_word"]

TICK_MS = 100  # how often the screen and the link are checked
LOOK_EVERY_MS = 3000  # between searches for the peer while it's gone


def _wake_word(voice):
    """The wake word in front of *voice*, its model from a ``models`` folder."""
    mounted = places.mount()
    try:
        path = places.find("models", WAKE_WORD)
        if path is None:
            raise OSError("%s is in none of %s" % (WAKE_WORD, places.where_text("models")))
        return medialink.WakeWord(path, RATE, voice=voice)
    finally:
        places.unmount(mounted)


def main(scope):
    _setup()
    if not ui.need_sockets(scope, "Hands free"):
        return
    status = ui.status(scope)
    status.set_text("starting")

    # The audio and the network. Each piece that fails is named on the screen
    # and the app runs without it.
    intercom = link = finder = None
    try:
        audio = AudioFormat(RATE, 1, 16)
        sound = connections.Sound(scope, audio, on_error=status.set_text)
        voice = medialink.VoiceActivity(RATE, hold_ms=HOLD_MS)
        if WAKE_WORD:
            voice = _wake_word(voice)
        link = medialink.Link(medialink.UDPTransport(PORT), retries=2)
        intercom = medialink.Intercom(link, sound.open_mic(), sound.open_speaker(), voice=voice)
        sound.attach(intercom)
    except Exception as e:
        ui.missing(
            scope,
            "no microphone, speaker or network port",
            "Hands free needs a microphone and a speaker that boarddev reaches, "
            "and a UDP port %d: %s." % (PORT, e),
        )
        print("hands free: audio or network:", e)
        if link is not None:
            link.close()
        return

    # One column of text, in smaller fonts on a small or round screen.
    small = ui.compact(scope)
    col = ui.column(scope)
    ui.line(col, "Hands free", ui.font if small else ui.big, ui.WHITE)
    who = ui.line(col, "", ui.small if small else ui.font, ui.MUTED)
    turn = ui.line(col, "Quiet", ui.big if small else ui.huge, ui.ACCENT)
    peer = ui.line(col, "", ui.font if small else ui.big, ui.WHITE)
    note = ui.line(col, "", ui.tiny if small else ui.small, ui.MUTED)

    try:
        finder = medialink.Network()
        finder.advertise(NAME, PORT)
        finder_note = ""
    except Exception as e:
        if finder is not None:
            finder.deinit()
        finder = None
        finder_note = "No peer search here (%s), so the peer is found only at the address set in Settings." % (e,)
        print("hands free: peer search:", e)

    who.set_text("This is %r, deciding by %s" % (NAME, voice.detector))
    note.set_text(finder_note)
    print("This is %r, deciding by %s; looking for %r" % (NAME, voice.detector, PEER))

    # The search runs on the worker, so the link check doesn't wait on it. The
    find_key = "hands-free-find"
    searching = {"on": False}

    def close():
        try:
            intercom.close()
        except Exception as e:
            print("hands free: intercom close:", e)
        link.close()

    scope.on_close(close)
    if finder is not None:
        scope.on_close(finder.deinit)

    st = {"looked": multimer.ticks_add(multimer.ticks_ms(), -LOOK_EVERY_MS - 1),
          "was_alive": False, "was_floor": medialink.IDLE}

    def connect(peers):
        for _name, address in peers:
            try:
                link.connect(address)
            except medialink.PeerUnreachable:
                pass

    def found(value, error):
        searching["on"] = False
        if error is not None:
            print("hands free: search:", error)
            return
        connect(value)

    def look_for_peer():
        """Find the peer and say hello. Either side may find the other first."""
        if PEER_ADDRESS:
            connect([(PEER, PEER_ADDRESS)])
        elif finder is not None and not searching["on"]:
            searching["on"] = True
            scope.worker.submit(lambda: finder.find(PEER, timeout=1), found, key=find_key)

    def check(t):
        # The link and the floor, shown on the screen and printed as they change.
        if not link.alive and multimer.ticks_diff(multimer.ticks_ms(), st["looked"]) > LOOK_EVERY_MS:
            look_for_peer()
            st["looked"] = multimer.ticks_ms()
        if link.alive != st["was_alive"]:
            st["was_alive"] = link.alive
            print("Peer", "here" if link.alive else "gone: waiting for it")
        if link.alive:
            peer.set_text("Peer %s is here" % (PEER,))
            status.set_text("connected to %s" % (PEER,))
        else:
            peer.set_text("Waiting for %s" % (PEER,))
            status.set_text("waiting for %s" % (PEER,))

        if link.floor != st["was_floor"] and shown["mic"] is None:
            st["was_floor"] = link.floor
            if st["was_floor"] == medialink.TALKING:
                print("You're talking")
                turn.set_text("You're talking")
            elif st["was_floor"] == medialink.LISTENING:
                print("The other side is talking")
                turn.set_text("They're talking")
            else:
                print("Quiet")
                turn.set_text("Quiet")

    shown = {"mic": None}

    def no_mic(why):
        # The microphone wouldn't open (none here, or the browser was told no):
        # this side still hears the other, and says so.
        if shown["mic"] is None:
            shown["mic"] = why
            print("hands free: no microphone:", why)
            turn.set_text("No microphone")
            turn.set_style_text_color(ui.BAD, 0)
            note.set_text("The microphone wouldn't open (%s), so this side hears the other but can't talk." % (why,))

    def step():
        # The audio loop: move one step, then give the others a moment when
        # nobody is talking. The program's main loop calls it over and over.
        try:
            intercom.service()
        except OSError as e:
            # An Intercom without mic_error raises instead: stop it listening.
            intercom.voice = None
            no_mic(str(e))
        if getattr(intercom, "mic_error", None):
            no_mic(intercom.mic_error)
        if not intercom.talking:
            multimer.sleep_ms(2)

    scope.every(TICK_MS, check)
    scope.foreground(step)
