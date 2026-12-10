# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The camera apps use a USB webcam or a medialink camera chosen in Connections.

`applibs.media.cam.open_camera` opens the chosen camera, against a stand-in
medialink peer that sends a JPEG of four coloured quarters, and the picture
has to come out the right way round: scaled, turned a quarter, flipped and
mirrored, as a CSI camera's does. A peer that sends nothing, and a webcam
that was unplugged, say so in words that point at Connections.

Runs on CPython (``hostcamera.PanelCamera``) and on unix MicroPython
(`applibs.media.cam.JpegCamera`, with jpegio and the pixel accelerator); prints
``ALL PASSED``. ``test_chosen_camera.py`` runs it on both.
"""

import sys

sys.path.insert(0, "../lib")  # ahead of tests/, whose applibs.app folder would hide the real one

import jpegio  # noqa: E402

from applibs.media import cam  # noqa: E402

W, H = 64, 32
# Each quarter's colour, as (r, g, b) of 0..255.
RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
QUARTERS = ((RED, GREEN), (BLUE, WHITE))  # top-left, top-right; bottom-left, bottom-right
failures = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        failures.append(what)


def rgb565(c):
    r, g, b = c
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def picture():
    px = bytearray(W * H * 2)
    for y in range(H):
        for x in range(W):
            v = rgb565(QUARTERS[y * 2 // H][x * 2 // W])
            px[(y * W + x) * 2] = v & 0xFF
            px[(y * W + x) * 2 + 1] = v >> 8
    return bytes(jpegio.JpegEncoder(95).encode(px, W, H))


def colour(buf, pic_w, x, y):
    v = buf[(y * pic_w + x) * 2] | (buf[(y * pic_w + x) * 2 + 1] << 8)
    return ((v >> 8) & 0xF8, (v >> 3) & 0xFC, (v << 3) & 0xF8)


def near(got, want):
    return all(abs(a - b) < 64 for a, b in zip(got, want))


def corners(buf, w, h):
    """The colours a quarter in from each corner: top-left, top-right,
    bottom-left, bottom-right."""
    return [colour(buf, w, x, y) for y in (h // 4, 3 * h // 4) for x in (w // 4, 3 * w // 4)]


class Peer:
    """A medialink camera that sends *jpeg* every time it's asked, or nothing."""

    def __init__(self, jpeg):
        self.jpeg = jpeg
        self.closed = False

    def take(self):
        return None if self.closed else self.jpeg

    def close(self):
        self.closed = True


class Provider:
    def __init__(self, peer):
        self.peer = peer

    def open(self, ep):
        return self.peer


class Endpoint:
    def __init__(self, id, provider=None):
        self.id = id
        self.local_id = self.label = id.split(":", 1)[1]
        self.provider = provider


class Registry:
    def __init__(self, *eps):
        self.eps = eps

    def selected(self, kind):
        return list(self.eps) if kind == "camera" else []


def opened(peer, flip=False, mirror=False):
    reg = Registry(Endpoint("medialink-camera:kitchen", Provider(peer)))
    return cam.open_camera({"flip": flip, "mirror": mirror}, reg)


def shot(c, w, h, **kw):
    buf = bytearray(w * h * 2)
    got = c.capture_scaled(buf, w, h, **kw)
    return got, corners(buf, w, h)


def same(got, want):
    return all(near(a, b) for a, b in zip(got, want))


jpeg = picture()

# Which camera: only a USB webcam or a medialink camera is the apps' own to read.
csi = Endpoint("board-camera:csi")
peer_ep = Endpoint("medialink-camera:kitchen", Provider(Peer(jpeg)))
check(cam.chosen_camera(Registry(csi)) is None, "the board's own camera chosen: open_camera keeps the CSI path")
check(cam.chosen_camera(Registry(csi, peer_ep)) is peer_ep, "a medialink camera chosen: open_camera reads it")
check(cam.chosen_camera(Registry(Endpoint("usb-camera:046d"))).id == "usb-camera:046d", "a USB webcam chosen: open_camera reads it")

peer = Peer(jpeg)
c = opened(peer)
check(tuple(c.size()[:2]) == (W, H), "the camera's size is its picture's: %r" % (c.size(),))

got, cs = shot(c, 32, 16)
check(got == (32, 16), "capture_scaled says what it wrote: %r" % (got,))
check(same(cs, [RED, GREEN, BLUE, WHITE]), "scaled down, the right way up: %r" % (cs,))

got, cs = shot(c, 16, 32, rotate=90)
check(same(cs, [BLUE, RED, WHITE, GREEN]), "a quarter turn is clockwise, as cameraio's: %r" % (cs,))

got, cs = shot(c, 32, 16, mirror=True)
check(same(cs, [GREEN, RED, WHITE, BLUE]), "mirror on the call: %r" % (cs,))

got, cs = shot(c, 32, 16, src_rect=(0, 0, W // 2, H // 2))
check(same(cs, [RED, RED, RED, RED]), "src_rect takes one quarter of the picture: %r" % (cs,))
c.deinit()
check(peer.closed, "deinit lets go of the peer")

c = opened(Peer(jpeg), flip=True)
got, cs = shot(c, 32, 16)
check(same(cs, [BLUE, WHITE, RED, GREEN]), "opened upside down: %r" % (cs,))
got, cs = shot(c, 16, 32, rotate=90)
check(same(cs, [RED, BLUE, GREEN, WHITE]), "upside down, then a quarter turn: %r" % (cs,))
c.deinit()

c = opened(Peer(jpeg), mirror=True)
shotted = c.capture_jpeg(80)
d = jpegio.JpegDecoder()
d.open(shotted)
buf = bytearray(W * H * 2)
d.decode(buf)
check(same(corners(buf, W, H), [GREEN, RED, WHITE, BLUE]), "the shutter's JPEG is mirrored as the preview is")
c.deinit()

c = opened(Peer(jpeg))
check(c.capture_jpeg(80) == jpeg, "neither flipped nor mirrored, the shutter keeps the camera's own JPEG")
c.deinit()

# A camera that's gone says so, pointing at Connections.
cam.FIRST_MS = 50
try:
    opened(Peer(None))
    check(False, "a peer that sends nothing raises")
except cam.ChosenCameraError as e:
    text = cam.no_camera_text(e, "Video Camera")
    check("Connections" in text and "kitchen" in text, "a peer that sends nothing: %r" % (text,))
try:
    cam.open_camera({"flip": False, "mirror": False}, Registry(Endpoint("usb-camera:046d")))
    check(False, "a webcam that's gone raises")
except cam.ChosenCameraError as e:
    check("Connections" in cam.no_camera_text(e, "Camera"), "a webcam that's gone: %s" % (e,))

if sys.implementation.name != "cpython":
    # A board without the pixel accelerator says so, rather than look for
    # a computer's camera module.
    pixelops, cam.pixelops = cam.pixelops, None
    cam.FIRST_MS = 3000
    try:
        cam.open_camera({"flip": False, "mirror": False}, Registry(Endpoint("medialink-camera:kitchen", Provider(Peer(jpeg)))))
        check(False, "a board without pixelops raises")
    except cam.ChosenCameraError as e:
        check("pixelops" in str(e), "a board without pixelops says what it lacks: %s" % (e,))
    cam.pixelops = pixelops

if failures:
    print("%d FAILED on %s" % (len(failures), sys.implementation.name))
    sys.exit(1)
print("ALL PASSED on %s" % sys.implementation.name)
