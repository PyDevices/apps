# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Listen to a room from another one, like a baby monitor.

Open it on two devices. On the monitor beside the cot it listens all the
time but sends only while the room makes a sound, a cry, a voice, a thud
or a bump, and goes quiet again a moment after it stops. On the listener, where you
are, it plays what comes and shows "Sound" while it plays and "Quiet" when
it stops, so you can see at a glance which it is.

The monitor decides when the room makes a sound with
medialink.VoiceActivity: audiodsp's speech detector where the firmware has
it, and a level gate over the room's own noise elsewhere. It sends every
sound, not just voices, since a thud from the cot matters as much as a cry.

On a computer it uses the sound input (the monitor) or output (the listener)
chosen in the picker, and moves to another when you choose one while it runs.

Needs: on the monitor, a microphone that boarddev.pcm_in() reaches; on the
listener, a speaker that boarddev.pcm_out() reaches. An OmniPython board
package or omnipython-desktop provides both. Both need a network: a board
already on Wi-Fi, or a computer on the same one.
A device that lacks any of these says so on screen and the app stays open.

Set each device up in Settings, on the Link page, since the same app runs on
both: "The monitor" in the room to hear, "The listener" where you are, and
the monitor's name, which the listener finds it by. An address there on the
listener skips the search. Then pick "Baby monitor" on the home screen.

The listener can play the room with any app open, too: turn on Baby monitor
listener on the same card, and it listens while the app is closed
(`applibs.app.linklisten`). While the app is open it listens in its place.
"""

from applibs.app import connections, linkapps, services
from applibs.ui import look as ui

APP = "medialink_baby_monitor"
RATE = 16000  # samples a second
HOLD_MS = 1500  # how long the monitor keeps sending after the last sound


def room_voice(medialink):
    """Return the monitor's VoiceActivity, which starts a turn on every sound.

    Hands-free calls start a turn only on a voice; here a thud or a bump is
    worth hearing too. A medialink from before ``speech_only`` sends every
    sound already.
    """
    try:
        return medialink.VoiceActivity(RATE, hold_ms=HOLD_MS, speech_only=False)
    except TypeError:
        return medialink.VoiceActivity(RATE, hold_ms=HOLD_MS)


def main(scope):
    if not ui.need_sockets(scope, "The baby monitor"):
        return
    try:
        import medialink
        import multimer
        from audiodev import AudioFormat
    except ImportError as e:
        ui.missing(
            scope,
            "missing: medialink",
            "The baby monitor needs medialink, multimer and audiodev: %s." % (e,),
        )
        return

    # This side's setup, from Settings' Link page.
    setup = linkapps.config(APP)
    side, name, peer_address, port = setup["side"], setup["name"], setup["peer_address"], setup["port"]
    # Baby monitor listener, if it's on, gives the app its port while it's open.
    listening = services.get("babymonitor")
    if listening is not None:
        listening.use(APP)
        scope.on_close(lambda: listening.release(APP))

    status = ui.status(scope)
    status.set_text("starting")

    # The screen: what this device is doing, the link, and the sound.
    if side == "monitor":
        role_text = "Monitor %r in the room" % name
    else:
        role_text = "Listening for %r" % name
    # One column of text, in smaller fonts on a small or round screen.
    small = ui.compact(scope)
    col = ui.column(scope)
    role = ui.line(col, role_text, ui.font if small else ui.big, ui.WHITE)
    link_line = ui.line(col, "Not connected: waiting", ui.small if small else ui.font, ui.MUTED)
    sound_line = ui.line(col, "Quiet", ui.big if small else ui.huge, ui.ACCENT)
    note = ui.line(col, "", ui.small if small else ui.font, ui.WARN)

    # The link and the search for the other side. Each may be missing here.
    try:
        link = medialink.Link(medialink.UDPTransport(port), retries=2)
    except Exception as e:
        note.set_text("No network port here: %s" % (e,))
        return

    finder = None
    try:
        finder = medialink.Network()
        if side == "monitor":
            finder.advertise(name, port)
    except Exception as e:
        finder = None
        note.set_text("No name search here, so give the monitor's address in Settings: %s" % (e,))

    # The sound: a microphone on the monitor, a speaker on the listener.
    # Without one, the screen says so and nothing else runs.
    audio = AudioFormat(RATE, 1, 16)
    sound = connections.Sound(scope, audio, mic=side == "monitor", speaker=side != "monitor", on_error=status.set_text)
    intercom = None
    try:
        if side == "monitor":
            voice = room_voice(medialink)
            intercom = medialink.Intercom(link, sound.open_mic(), None, voice=voice)
            role.set_text("Monitor %r, deciding by %s" % (name, voice.detector))
        else:
            intercom = medialink.Intercom(link, None, sound.open_speaker())
        sound.attach(intercom)
    except Exception as e:
        what = "microphone" if side == "monitor" else "speaker"
        sound_line.set_text("No " + what)
        note.set_text("No %s here: %s" % (what, e))
        sound_line.set_style_text_color(ui.BAD, 0)

    def close():
        if intercom is not None:
            intercom.close()
        link.close()

    scope.on_close(close)
    if finder is not None:
        scope.on_close(finder.deinit)

    if intercom is None:
        status.set_text("no %s" % ("microphone" if side == "monitor" else "speaker"))
        return

    # The search runs on the worker, so the sound doesn't wait on it. The
    find_key = "baby-monitor-find"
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
            print("baby monitor: search:", error)
            return
        connect(value)

    def look_for_monitor():
        """Find the monitor and say hello to it."""
        if peer_address:
            connect([(name, peer_address)])
        elif finder is not None and not searching["on"]:
            searching["on"] = True
            scope.worker.submit(lambda: finder.find(name, timeout=1), found, key=find_key)

    # The link runs in the main loop, one pass at a time, so the screen
    # stays responsive while audio moves.
    st = {
        "looked": multimer.ticks_add(multimer.ticks_ms(), -5000),
        "alive": None,
        "sound": False,
        "started": multimer.ticks_ms(),
        "mic": None,
    }

    def no_mic(why):
        # The microphone wouldn't open (none here, or the browser was told no).
        if st["mic"] is None:
            st["mic"] = why
            print("baby monitor: no microphone:", why)
            sound_line.set_text("No microphone")
            sound_line.set_style_text_color(ui.BAD, 0)
            note.set_text("The microphone wouldn't open: %s" % (why,))

    def step():
        if side != "monitor" and not link.alive:
            if multimer.ticks_diff(multimer.ticks_ms(), st["looked"]) > 3000:
                look_for_monitor()
                st["looked"] = multimer.ticks_ms()
        if link.alive != st["alive"]:
            st["alive"] = link.alive
            status.set_text("connected" if st["alive"] else "not connected: waiting")
            link_line.set_text("Connected" if st["alive"] else "Not connected: waiting")
        try:
            intercom.service()
        except OSError as e:
            # An Intercom without mic_error raises instead: stop it listening.
            intercom.voice = None
            no_mic(str(e))
        if getattr(intercom, "mic_error", None):
            no_mic(intercom.mic_error)
        if st["mic"] is not None:
            multimer.sleep_ms(2)
            return

        # On the monitor a turn is its own sending; on the listener, the
        # monitor's.
        if side == "monitor":
            sound = intercom.talking
        else:
            sound = link.floor == medialink.LISTENING
        if sound != st["sound"]:
            st["sound"] = sound
            if sound:
                st["started"] = multimer.ticks_ms()
                sound_line.set_text("Sound")
                sound_line.set_style_text_color(ui.GOOD, 0)
            else:
                heard = multimer.ticks_diff(multimer.ticks_ms(), st["started"])
                sound_line.set_text("Quiet")
                sound_line.set_style_text_color(ui.ACCENT, 0)
                note.set_text("Last sound lasted %d ms" % heard)
        if not intercom.talking:
            multimer.sleep_ms(2)

    scope.foreground(step)
