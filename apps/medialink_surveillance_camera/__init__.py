# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Watch and listen to a camera in another room.

Set each device up in Settings, on the Link page, then open it from the
launcher on both. The one with the camera is "The camera": it sends what it
sees and hears for as long as the other side watches. The other is
"Watching it": it finds the camera by name, shows the pictures on its left-hand side and plays the sound. Sound
goes out between a picture's packets, so a big picture doesn't hold it up.

The status line and the panel say what each side is doing: how many
pictures went or came, how fast, how late they were and, on the watching
side, how often the speaker ran dry. The same lines go to the console.

Needs: on the camera side, a camera that board_peripherals.camera() opens
(an ESP32-P4 with cameraio), or on a computer a camera that ffmpeg can open (hostcamera), or a folder of JPEG files named
on the Link page, and a microphone boarddev.pcm_in() reaches. On the watching
side, a display in board_config with jpegio (built into the firmware, or
Pillow on CPython) and a speaker. Both on one network: a board
already on Wi-Fi, or a computer.

On a computer the camera side's microphone and the watching side's speaker are
the sound input and output chosen in the picker, and move when you choose
another while the app runs.

What is missing is named on screen, and the rest of the app keeps running.
Change the setup in Settings and open the app again.
"""

from applibs.app import connections, linkapps
from applibs.ui import look as ui

APP = "medialink_surveillance_camera"
# This side's setup, as Settings keeps it on the Link page (`applibs.app.linkapps`):
# `_setup` reads it as the app opens.
CAMERA = CAMERA_NAME = CAMERA_ADDRESS = PORT = PICTURES = FPS = SIZE = QUALITY = None
RATE = 16000  # sound samples a second
STATS_MS = 5000  # how often the numbers are refreshed
LOOK_MS = 3000  # how often the watching side looks for the camera
PICTURE_SHARE = 2 / 3  # the part of the app's area the pictures take


def _setup():
    """Read this side's setup from Settings into the names above."""
    global CAMERA, CAMERA_NAME, CAMERA_ADDRESS, PORT, PICTURES, FPS, SIZE, QUALITY
    setup = linkapps.config(APP)
    CAMERA = setup["side"] == "camera"
    CAMERA_NAME = setup["camera"]
    CAMERA_ADDRESS = setup["peer_address"]
    PORT = setup["port"]
    PICTURES = setup["pictures"]
    FPS = setup["fps"]
    SIZE = setup["size"]
    QUALITY = setup["quality"]


def main(scope):
    _setup()
    if not ui.need_sockets(scope, "Surveillance camera"):
        return
    # The libraries come in here, not at import time, so a missing one is
    # shown on screen rather than failing the launcher.
    try:
        import medialink
        import multimer
        from audiodev import AudioFormat
    except ImportError as e:
        ui.missing(scope, "missing: medialink", "Surveillance camera needs medialink, boarddev, multimer and audiodev: %s." % (e,))
        return

    scr = scope.root
    status = ui.status(scope)
    rect = scope.rect or (0, 0, scope.size[0], scope.size[1])
    status.set_text("starting")

    # A camera side needs a camera; a watching side needs a display.
    camera = None
    if CAMERA:
        if PICTURES:
            camera = medialink.FileCamera(PICTURES)
        else:
            # A board can have cameraio and a board_peripherals with no camera
            # in it; that is "no camera" too.
            try:
                try:
                    import board_peripherals
                    import cameraio
                except ImportError:
                    # A computer: the camera chosen in the picker, moving when it changes.
                    camera = connections.HostCamera(scope, size=SIZE, quality=QUALITY, on_error=status.set_text)
                else:
                    # Have the chip scale each picture down and encode it, so it is
                    # quick to send and the other side decodes it in hardware.
                    camera = board_peripherals.camera()
                    camera.reconfigure(pixel_format=cameraio.PixelFormat.JPEG, frame_size=getattr(cameraio.FrameSize, SIZE))
                    camera.quality = QUALITY
            except Exception as e:
                print("surveillance camera: camera:", e)
                if camera is not None:
                    camera.deinit()
                ui.missing(scope, "no camera", "No camera here. The camera side needs an ESP32-P4 board with a camera, a computer with ffmpeg and a camera, or a folder of JPEG files named in Settings, on the Link page.")
                return
    else:
        try:
            from board_config import display_drv
        except ImportError as e:
            ui.missing(scope, "no display", "No display here: the watching side needs a display in board_config. %s" % (e,))
            return

    # Open the link, with sound on it one way and pictures the same way.
    link = None
    video = None
    try:
        link = medialink.Link(medialink.UDPTransport(PORT), retries=2)
        video = medialink.Video(link)
    except Exception as e:
        ui.missing(scope, "no network", "No network port here: %s. Connect to Wi-Fi, or use a computer with a free UDP port %d." % (e, PORT))
        if link is not None:
            link.close()
        return

    # Each thing that's missing is named in the notes; the rest still runs.
    notes_text = []

    # Find and be found by name. Without a search, the camera's address from Settings still works.
    finder = None
    try:
        finder = medialink.Network()
    except Exception as e:
        notes_text.append("no peer search: %s" % (e,))
        print("surveillance camera: peer search:", e)

    # The sound: the camera side's microphone, or the watching side's speaker.
    intercom = None
    try:
        audio = AudioFormat(RATE, 1, 16)
        sound = connections.Sound(scope, audio, mic=CAMERA, speaker=not CAMERA, on_error=status.set_text)
        if CAMERA:
            intercom = medialink.Intercom(link, sound.open_mic(), None)
        else:
            intercom = medialink.Intercom(link, None, sound.open_speaker())
        sound.attach(intercom)
    except Exception as e:
        notes_text.append("no sound: %s" % (e,))
        print("surveillance camera: sound:", e)

    # The pictures take the left part of the area and the status is on the
    # right, or on a small or round screen the pictures go across the top.
    small = ui.compact(scope)
    if small:
        picture_w, picture_h = rect[2], rect[3] - rect[3] * 2 // 5
    else:
        picture_w, picture_h = int(rect[2] * PICTURE_SHARE), rect[3]
    screen = None
    if not CAMERA:
        try:
            screen = medialink.Screen(display_drv, rect=(rect[0], rect[1], picture_w, picture_h))
        except Exception as e:
            notes_text.append("no picture decoder (jpegio): %s" % (e,))
            print("surveillance camera: screen:", e)

    # The status: the numbers, as the console gets them, and what's missing.
    if small:
        col = ui.column(scope, y=0 if CAMERA else picture_h)
        info = ui.line(col, "", ui.tiny, ui.WHITE)
        notes = ui.line(col, "\n".join(n.split(" (")[0] for n in notes_text), ui.tiny, ui.MUTED)
    else:
        left = picture_w + 16 if not CAMERA else 16
        info = ui.label(scr, "", ui.small, ui.WHITE)
        info.set_pos(left, 16)
        info.set_width(max(120, rect[2] - left - 16))
        notes = ui.label(scr, "\n".join(notes_text), ui.tiny, ui.MUTED)
        notes.set_pos(left, rect[3] - 80)
        notes.set_width(max(120, rect[2] - left - 16))

    def say(line):
        info.set_text(line)
        print("surveillance camera:", line)

    if CAMERA:
        if finder is not None:
            finder.advertise(CAMERA_NAME, PORT)
        status.set_text("waiting to be watched")
        say("This is %r, waiting to be watched" % CAMERA_NAME)
    else:
        status.set_text("looking for the camera")
        say("Looking for %r" % CAMERA_NAME)

    # The search runs on the worker, so the picture doesn't wait on it. The
    find_key = "surveillance-find"
    searching = {"on": False}

    def connect(peers):
        for _name, address in peers:
            try:
                link.connect(address)
                status.set_text("watching")
                say("Watching %r at %s" % (CAMERA_NAME, address))
            except medialink.PeerUnreachable:
                pass

    def found(value, error):
        searching["on"] = False
        if error is not None:
            print("surveillance camera: search:", error)
            return
        connect(value)

    def look_for_camera():
        """Find the camera by name and say hello to it."""
        if CAMERA_ADDRESS:
            connect([(CAMERA_NAME, CAMERA_ADDRESS)])
        elif finder is not None and not searching["on"]:
            searching["on"] = True
            scope.worker.submit(lambda: finder.find(CAMERA_NAME, timeout=1), found, key=find_key)

    def close():
        # Release what the app opened, in the order the example does.
        if intercom is not None:
            intercom.close()
        link.close()
        if camera is not None:
            camera.deinit()

    scope.on_close(close)
    if finder is not None:
        scope.on_close(finder.deinit)

    now = multimer.ticks_ms()
    st = {"looked": now, "taken": now, "reported": now, "counted": 0}

    def step():
        # One pass of the example's loop, run by the program's main loop.
        now = multimer.ticks_ms()
        if CAMERA:
            # Talk whenever someone watches, and take a picture whenever the
            # last one has gone and the next is due.
            if intercom is not None:
                if link.alive and not intercom.talking:
                    try:
                        intercom.press()
                    except medialink.PeerUnreachable:
                        pass
                elif intercom.talking and not link.alive:
                    intercom.release()
            if link.alive and video.ready and multimer.ticks_diff(now, st["taken"]) >= 1000 // FPS:
                st["taken"] = now
                jpeg = camera.take()
                if jpeg is not None:
                    video.send(bytes(jpeg), st["taken"])
            video.service()
        else:
            # Look for the camera while it isn't there, and show each picture.
            if not link.alive and multimer.ticks_diff(now, st["looked"]) > LOOK_MS:
                look_for_camera()
                st["looked"] = multimer.ticks_ms()
            frame = video.receive()
            if frame is not None and screen is not None:
                screen.show(frame.payload)
        if intercom is not None:
            intercom.service()

        # Every few seconds, say how it is going.
        if multimer.ticks_diff(now, st["reported"]) >= STATS_MS:
            total = video.stats["sent" if CAMERA else "received"]
            rate = (total - st["counted"]) * 1000 / multimer.ticks_diff(now, st["reported"])
            if CAMERA:
                say("%d pictures sent, %.1f a second" % (total, rate))
            else:
                latency = (intercom.stats["latency_ms"] or 0) if intercom is not None else 0
                underruns = intercom.stats["underruns"] if intercom is not None else 0
                say("%d pictures shown, %.1f a second, %s ms late at most; sound %s ms late, %d underruns"
                    % (total, rate, (video.stats["max_latency_ms"] or 0), latency, underruns))
                video.stats["max_latency_ms"] = None
            st["counted"], st["reported"] = total, now
        if intercom is None or not intercom.talking:
            multimer.sleep_ms(1)

    scope.foreground(step)
