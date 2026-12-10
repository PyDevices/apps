# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Save the Spotify app's screen in each of its modes, from a test feed, as PNGs.

    python apps/spotify/tools/shots.py [OUT_DIR] [MODE ...] [--size WxH] [--round]

Run it from the repository's root with CPython, lvgl, svgio, jpegio and
Pillow. Nothing reaches Spotify: the Web API client, the cover's download
and the speaker (earful) are stand-ins that answer the way the real ones
do, and the spectrum moves to made-up music. The modes are:

``speaker``
    Playing on this board: the spectrum under a smaller cover.
``remote``
    Playing on another device, on a firmware without the speaker.
``elsewhere``
    Playing on another device, on a firmware with the speaker: "Play here".
``nothing``
    Nothing playing anywhere.

Each one opens the app under the status bar, the way a board shows it,
waits for it to settle and saves ``OUT_DIR/<mode>.png`` (``docs/images``
beside the app without one). No window opens. ``--round`` shows it as a
round panel does (a square size).
"""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import types

MODES = ("speaker", "remote", "elsewhere", "nothing")
WAIT_MS = 2500
DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images")
COVER_URL = "https://i.scdn.co/image/ab67616d00001e02test"
OTHER = "Living room"


def _cover():
    """A 300 px cover as Spotify's JPEG: a dusk sky over the sea."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (300, 300))
    d = ImageDraw.Draw(img)
    for y in range(300):
        t = y / 299
        d.line((0, y, 299, y), fill=(int(28 + 200 * t), int(40 + 60 * t), int(110 - 40 * t)))
    d.ellipse((90, 120, 210, 240), fill=(255, 196, 92))
    d.rectangle((0, 190, 299, 299), fill=(16, 52, 88))
    for y in range(200, 300, 14):
        d.line((30, y, 270, y), fill=(60, 120, 160), width=2)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _track():
    album = _Obj(name="Harbour Lights", images=[_Obj(url=COVER_URL, width=300, height=300)])
    return _Obj(name="Low Tide Radio", artists=[_Obj(name="The Quiet Coast")], album=album,
                duration_ms=231000, track_number=4)


class _Client:
    """say-so's `SpotifyClient`, answering from memory."""

    def __init__(self, device, playing=True):
        self.device = device
        self.playing = playing

    def current_playback(self):
        if self.device is None:
            return None
        return _Obj(device=self.device, is_playing=self.playing, progress_ms=83000, item=_track())

    def devices(self):
        return [self.device] if self.device is not None else []

    def pause(self, device_id=None):
        self.playing = False

    def play(self, device_id=None):
        self.playing = True


class _Response:
    def __init__(self, data):
        self.content = data

    def close(self):
        pass


class _Requests:
    def __init__(self, cover):
        self.cover = cover

    def get(self, url):
        return _Response(self.cover)


def _earful():
    """A stand-in for the earful module, playing the test track."""
    mod = types.ModuleType("earful")

    class Device:
        def __init__(self, name="", bitrate=160):
            self.name = name
            self.volume = 70
            self.track = "spotify:track:test"
            self.title = "Low Tide Radio"
            self.artist = "The Quiet Coast"
            self.album = "Harbour Lights"
            self.duration = 231000
            self.position = 83000
            self.playing = True
            self.art = None

        def start(self):
            pass

        def attach(self, pcm):
            pass

        def service(self):
            pass

        def stop(self):
            pass

    mod.Device = Device
    mod.available = lambda: True
    mod.set_credentials = lambda blob: None
    mod.has_credentials = lambda: False
    mod.credentials = lambda: None
    return mod


def one(out, mode, size, round_=False):
    """Open the app in *mode* in this process and save the screen."""
    root = os.getcwd()
    sys.path.insert(0, os.path.join(root, "lib"))
    sys.path.insert(0, root)
    w, h = size.split("x")
    data = tempfile.mkdtemp()
    os.environ.update({"OMNIPYTHON_WIDTH": w, "OMNIPYTHON_HEIGHT": h, "OMNIPYTHON_SCALE": "1",
                       "SDL_VIDEODRIVER": "dummy", "APPKIT_DATA": data})
    sys.modules["earful"] = _earful() if mode in ("speaker", "elsewhere") else None
    import lvgl as lv
    from PIL import Image

    import applibs.app
    from applibs.app import net as appnet
    from applibs.app.launcher import Launcher
    from applibs.app.shell import Shell
    from appdev import lvgl
    app = lvgl.start()

    if round_:
        import board_config

        board_config.display_drv.round = True
    from multimer import ticks_diff, ticks_ms

    import apps.spotify as spotify
    import spectrum
    from spectrum.fake_music import FakeMusic

    from applibs.media import spotify as speaker_service

    # The stand-ins: Spotify's answers, the cover's download, the pump and its tap.
    here = speaker_service.DEFAULT_NAME
    device = {"speaker": _Obj(id="board", name=here, volume_percent=60),
              "remote": _Obj(id="tv", name=OTHER, volume_percent=45),
              "elsewhere": _Obj(id="tv", name=OTHER, volume_percent=45),
              "nothing": None}[mode]
    spotify._client = lambda folder, dev: _Client(device)
    # Signed in already: the setup screen is a picture of its own.
    spotify.signin.has_config = spotify.signin.has_tokens = lambda folder: True
    cover = _cover()
    appnet.requests = lambda: _Requests(cover)

    class _Stream:
        ring = None

        def write(self, buf):
            return len(buf)

        def space(self):
            return 4096

        def level(self):
            return 0

        def deinit(self):
            pass

    if mode in ("speaker", "elsewhere"):
        # The speaker service, on as Settings leaves it, playing to a pretend pump.
        speaker_service._computer = lambda: False
        speaker_service._online = lambda: True
        speaker_service._clock_set = lambda: True
        speaker_service.open_output = lambda fmt, device=None: (None, _Stream(), _Obj(set_volume=lambda v: None))
        with open(os.path.join(data, ".services.json"), "w") as f:
            f.write('{"spotify": {"on": true}}')
    spectrum.pump_tap = lambda rate, channels: (lambda bands: FakeMusic(bands))

    launcher = Launcher(app)
    launcher.scan("apps")
    launcher.home = "home"
    launcher.shell = Shell(launcher, bar=True)
    launcher.boot("spotify")
    t0 = ticks_ms()

    def grab(obj):
        snap = lv.snapshot_take(obj, lv.COLOR_FORMAT.ARGB8888)
        sw, sh, stride = snap.header.w, snap.header.h, snap.header.stride
        px = bytes(snap.data.__dereference__(snap.data_size))
        snap.destroy() if hasattr(snap, "destroy") else None
        rows = b"".join(px[y * stride : y * stride + sw * 4] for y in range(sh))
        return Image.frombytes("RGBA", (sw, sh), rows, "raw", "BGRA")

    def poll(_):
        try:
            _poll()
        except BaseException:
            import traceback

            traceback.print_exc()
            os._exit(1)

    def _poll():
        if ticks_diff(ticks_ms(), t0) < WAIT_MS:
            return
        img = grab(lv.screen_active()).convert("RGB")
        # The status bar is on the top layer, over every app.
        top = grab(lv.layer_top())
        img.paste(top, (0, 0), top)
        b = launcher.shell.home_button
        if b is not None and not b.has_flag(lv.obj.FLAG.HIDDEN):
            area = lv.area_t()
            b.get_coords(area)
            img.paste(grab(b), (area.x1, area.y1), grab(b))
        if round_:
            from PIL import ImageDraw

            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).ellipse((0, 0, img.size[0] - 1, img.size[1] - 1), fill=255)
            img = Image.composite(img, Image.new("RGB", img.size, 0), mask)
        path = os.path.join(out, mode + ".png")
        img.save(path)
        print("saved", path, flush=True)
        shutil.rmtree(data, ignore_errors=True)
        os._exit(0)

    timer = lv.timer_create(poll, 50, None)  # kept: a dropped timer is deleted
    applibs.app.serve()
    return timer


def main():
    args = sys.argv[1:]
    size = "800x480"
    round_ = "--round" in args
    if round_:
        args.remove("--round")
    if "--size" in args:
        i = args.index("--size")
        size = args[i + 1]
        del args[i : i + 2]
    if "--one" in args:
        args.remove("--one")
        one(args[0], args[1], size, round_)
        return
    out = DOCS
    if args and args[0] not in MODES:
        out = args.pop(0)
    os.makedirs(out, exist_ok=True)
    for mode in args or MODES:
        # One process per mode: the display opens once per process.
        cmd = [sys.executable, __file__, "--one", out, mode, "--size", size] + (["--round"] if round_ else [])
        subprocess.run(cmd, timeout=120, check=True)


if __name__ == "__main__":
    main()
