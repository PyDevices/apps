# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Doorbell: ring a house over the network, then talk to whoever answers.

Set each side up in Settings, on the Link page: "The door" outside, "The
house" inside, and the house's name, which the door finds it by. Then open
Doorbell from the launcher on each side. A press of the door's button rings a chime
in the house. For a minute after that the door is hands-free: the visitor
just speaks, and the door sends while they do. Inside, hold the house's
button to answer, like a walkie-talkie. One side talks at a time.

The house can chime with any app open, too: turn on Doorbell chime on the
same card, and it listens while Doorbell is closed (`applibs.app.linklisten`).
While Doorbell is open the app listens in its place.

The ring travels as a medialink event, which the link sends again until the
house says it arrived, so a lost packet doesn't lose a visitor.

On a computer it uses the sound input and output chosen in the picker, and moves
to another when you choose one while it runs.

Needs: a microphone and a speaker that boarddev.pcm_in() and pcm_out()
reach, which an OmniPython board package or omnipython-desktop provides, and
a network: a board on Wi-Fi, or a computer on the same one. The door can do
without the speaker, and then doesn't hear the house's answer. On a
computer, hold any key or a mouse button in the window. Without a
microphone, speaker or network port, the screen says which one is missing
and the app stays open.
"""

from omnipython import events
import medialink
import multimer
from applibs.app import connections, linkapps, services
from applibs.app.linklisten import chime
from audiodev import AudioFormat
from applibs.ui import look as ui

APP = "medialink_doorbell"
RATE = 16000  # samples a second
TALK_S = 60  # how long the door stays hands-free after a ring


def _close(thing):
    """Close a device that may or may not be open, without raising."""
    if thing is None:
        return
    for name in ("close", "deinit"):
        method = getattr(thing, name, None)
        if method is not None:
            try:
                method()
            except Exception:
                pass
            return


def main(scope):
    if not ui.need_sockets(scope, "Doorbell"):
        return
    # This side's setup, from Settings' Link page.
    setup = linkapps.config(APP)
    role, house, house_address = setup["side"], setup["house"], setup["peer_address"]
    port, button_pin = setup["port"], setup["button_pin"]
    # Doorbell chime, if it's on, gives the app its port while it's open.
    listening = services.get("doorbell")
    if listening is not None:
        listening.use(APP)
        scope.on_close(lambda: listening.release(APP))
    # Open the microphone and the speaker at one format: mono, 16-bit.
    audio = AudioFormat(RATE, 1, 16)
    sound = connections.Sound(scope, audio)
    try:
        mic = sound.open_mic()
    except Exception as e:
        ui.missing(scope, "no microphone", "Doorbell needs a microphone: %s." % (e,))
        return
    # The door can do without a speaker: it still rings and the visitor
    # still talks, but the house's answer isn't heard there.
    no_speaker = None
    try:
        speaker = sound.open_speaker()
    except Exception as e:
        if role != "door":
            _close(mic)
            ui.missing(scope, "no speaker", "Doorbell needs a speaker: %s." % (e,))
            return
        speaker = None
        no_speaker = str(e)
        print("doorbell: no speaker at the door: %s" % (e,))

    try:
        link = medialink.Link(medialink.UDPTransport(port), retries=3)
    except Exception as e:
        _close(speaker)
        _close(mic)
        ui.missing(scope, "no network port", "Doorbell couldn't use port %d: %s." % (port, e))
        return

    # The button is a pin on a board, or a key or mouse button in a window.
    # The window's events arrive through the app's subscriptions.
    pad = {"held": False}
    if button_pin is not None:
        from machine import Pin

        pin = Pin(button_pin, Pin.IN, Pin.PULL_UP)

        def held():
            return not pin.value()

    else:
        def down(event):
            pad["held"] = True

        def up(event):
            pad["held"] = False

        scope.on((events.KEYDOWN, events.MOUSEBUTTONDOWN), down)
        scope.on((events.KEYUP, events.MOUSEBUTTONUP), up)

        def held():
            return pad["held"]

    # A button on the screen as well, which a finger, the mouse or a knob
    # holds: a board with a knob and no touch reaches it with a turn.
    on_screen = [False]
    by_pin_or_window = held

    def held():
        return on_screen[0] or by_pin_or_window()

    # MicroPython's list has no __setitem__ to call, so a def sets it.
    def on_press(on):
        on_screen[0] = on

    talk, _ = ui.hold_button(scope.root, "Ring" if role == "door" else "Hold to answer", on_press, color=ui.PANEL)

    try:
        finder = medialink.Network()
    except Exception as e:
        finder = None
        print("doorbell: no peer search: %s" % (e,))

    voice = medialink.VoiceActivity(RATE) if role == "door" else None
    intercom = medialink.Intercom(link, mic, speaker)
    sound.attach(intercom)
    ding_dong = None
    if role == "house":
        if finder is not None:
            finder.advertise(house, port)
        ding_dong = chime(RATE)

    # The screen: the link's state on the status line, and what just
    # happened in the middle.
    status = ui.status(scope)
    sound.on_error = status.set_text
    status.set_text("This is the %s" % role)
    # One column of text, in smaller fonts on a small or round screen.
    small = ui.compact(scope)
    # The button at the bottom, and the text above it.
    top = 0 if small else 40
    col = ui.column(scope, y=top, h=ui.at_bottom(scope, talk) - top - 4)
    ui.line(col, "Doorbell: %s" % role, ui.font if small else ui.big, ui.WHITE)
    if role == "door":
        hint = "Press the button to ring the house."
    else:
        hint = "A ring plays a chime. Hold the button to answer."
    if role == "door" and finder is None and house_address is None:
        hint = "No peer search here: give the house's address in Settings, on the Link page."
    elif no_speaker is not None:
        hint += " There's no speaker here, so the house's answer isn't heard."
    ui.line(col, hint, ui.small if small else ui.font, ui.MUTED)
    msg = ui.line(col, "", ui.font if small else ui.big, ui.ACCENT)

    def show(text):
        msg.set_text(text)

    # The search runs on the worker, so the screen doesn't wait on it. The
    find_key = "doorbell-find"
    searching = {"on": False}

    def connect(peers):
        for _name, address in peers:
            try:
                link.connect(address)
            except medialink.PeerUnreachable:
                pass

    def found(value, error):
        searching["on"] = False
        if error is not None:
            print("doorbell: search:", error)
            return
        connect(value)

    def look_for_house():
        """Find the house and say hello to it."""
        if house_address:
            connect([(house, house_address)])
        elif finder is not None and not searching["on"]:
            searching["on"] = True
            scope.worker.submit(lambda: finder.find(house, timeout=1), found, key=find_key)

    st = {
        "looked": multimer.ticks_add(multimer.ticks_ms(), -5000),
        "rang": None,
        "held": False,
        "alive": None,
        "heard": 0,
    }

    def close():
        intercom.close()
        link.close()

    scope.on_close(close)
    if finder is not None:
        scope.on_close(finder.deinit)

    def step():
        """One pass of the loop: the door's button, the house's chime and
        button, and the audio copy. The program's main loop calls it."""
        if scope.closed:
            return
        if role == "door" and not link.alive:
            if multimer.ticks_diff(multimer.ticks_ms(), st["looked"]) > 3000:
                look_for_house()
                st["looked"] = multimer.ticks_ms()
        if link.alive != st["alive"]:
            st["alive"] = link.alive
            status.set_text("Connected" if st["alive"] else "Not connected: waiting")
        pressed = held()

        # At the door, a press rings, and the door listens for a while.
        if role == "door":
            if pressed and not st["held"] and link.alive:
                try:
                    link.send_event("ring")
                    show("Ring! Speak when you are ready")
                    st["rang"] = multimer.ticks_ms()
                    intercom.voice = voice
                except medialink.PeerUnreachable:
                    show("The house didn't answer")
            if st["rang"] is not None and multimer.ticks_diff(multimer.ticks_ms(), st["rang"]) > TALK_S * 1000:
                st["rang"] = None
                intercom.voice = None
                voice.reset()

        # In the house, a ring plays the chime, and the button talks back.
        else:
            for event in link.events():
                if event == b"ring":
                    show("Ding dong: someone is at the door")
                    intercom.play(ding_dong)
            if pressed and not st["held"] and link.alive and not intercom.talking:
                try:
                    if intercom.press():
                        show("Talking to the door...")
                    else:
                        show("The door is talking")
                except medialink.PeerUnreachable:
                    show("No answer from the door")
            elif not pressed and intercom.talking:
                intercom.release()
        st["held"] = pressed
        intercom.service()

        # When the other side's turn ends, say so.
        if intercom.stats["spurts"] != st["heard"] and link.floor == medialink.IDLE:
            st["heard"] = intercom.stats["spurts"]
            show("Heard %s" % ("the visitor" if role == "house" else "the house"))
        if not intercom.talking:
            multimer.sleep_ms(2)

    scope.foreground(step)
