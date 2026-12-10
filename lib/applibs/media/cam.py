# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""applibs.media.cam -- what the camera apps share: opening the camera, its
settings, and where photos go.

On a board the camera is its own CSI camera, unless a USB webcam on its host
port or another device's medialink camera is chosen under Camera in
Connections: then it's that one, read through `JpegCamera`. In a browser
page the camera is the one the browser gives the page, and on a computer
running CPython it's one of the computer's cameras (through ffmpeg), or a
medialink camera; any of them is chosen under Camera in Connections. The
settings that need a sensor (light, brightness) change nothing but a CSI
camera.

Flip, mirror, light and brightness are the Camera app's, kept in its
``scope.store()`` while the board stays up, so Security, Detect and Home's
camera page on the TV see the camera as Camera left it. Photos are where
`applibs.app.places` keeps ``photos``: Pictures/OmniPython on a computer; on a
board ``/usb/photos`` on a USB flash drive, ``/sd/photos`` on the card,
``/photos`` on flash and ``/data/photos``, read from all of them and saved
to the first that takes a file.
"""

import os
import sys
import time

import lvgl as lv

try:
    import uctypes
except ImportError:  # CPython: no DMA to line up for
    uctypes = None
try:
    import jpegio
    import pixelops
except ImportError:  # CPython: a chosen camera goes through hostcamera
    jpegio = pixelops = None

from applibs.app import data, places

from applibs.ui import look as ui

# The whole sensor, 2x2 binned: Flip and Mirror show the same picture turned
# over (the 800x800 default is a window, and reads a different patch when
# turned), and binning halves the grain in a dim room. The default if not.
FORMAT = "MIPI_2lane_24Minput_RAW10_1280x960_binning_45fps"
# Brightness: the driver's "exposure" is the auto exposure's target, not a
# shutter time; cameraio takes it as a percent of the driver's 2-235. The
# camera starts at a target of 140, which is 59%.
BRIGHT = 59
# Light: the auto exposure's gain ceiling (OV5647 0x3A18/0x3A19). In a dim
# room the gain sits at the ceiling, so raising it is what brightens the
# picture, with more grain. A middle step (0x1F8) made the auto exposure
# hunt: the picture flickered.
LIGHT = (("Normal", 0x0F8), ("Night", 0x3F8))
PHOTOS = "photos"  # the kind of file, for applibs.app.places
BROWSERS = ("webassembly", "emscripten")
#: The ``camera`` endpoints `open_camera` reads itself, by the start of their
#: ids: a USB webcam on the host port, another device's medialink camera.
CHOSEN = ("usb-camera:", "medialink-camera:")
#: Milliseconds a chosen camera has to send its first picture.
FIRST_MS = 3000
#: The largest picture asked of a USB webcam: a bigger one costs frame rate
#: and memory, and no preview needs it.
UVC_SIZE = (1280, 720)


class NoCameraPort(OSError):
    """The board has no CSI camera port at all (a desktop, say), as opposed
    to a port with no camera on it."""


class ChosenCameraError(OSError):
    """The camera chosen under Camera in Connections didn't open: it was
    unplugged, the device serving it went away, or it sent no picture."""


def no_camera_text(err, app):
    """What *app* shows when `open_camera` raised *err*."""
    if isinstance(err, ChosenCameraError):
        return "No camera: %s\n\n%s uses the camera chosen under Camera in Connections: plug it in or choose another, then open %s again." % (err, app, app)
    if sys.platform in BROWSERS:
        return "No camera: %s\n\n%s uses the camera the browser gives this page: allow it, or choose another in Connections, then open %s again." % (err, app, app)
    if data.desktop():
        if isinstance(err, NoCameraPort):
            if sys.implementation.name == "micropython":
                return "No camera: %s\n\n%s reaches a computer's camera through ffmpeg, which MicroPython can't run: open it on CPython." % (err, app)
            return "No camera: %s\n\n%s reaches a computer's camera through omnipython-desktop's camera role: update omnipython-desktop." % (err, app)
        return "No camera: %s\n\n%s uses the computer's camera: connect one, or choose another under Camera in Connections, then open %s again." % (err, app, app)
    if isinstance(err, NoCameraPort):
        return "No camera: %s\n\n%s needs the board's CSI camera, which this board doesn't have." % (err, app)
    return "No camera: %s\n\nConnect one to the CSI port, then open %s again." % (err, app)


def options(scope):
    """The camera settings the camera apps share: the Camera app's store."""
    opts = scope.store("camera")
    for k, v in (("light", 0), ("flip", False), ("mirror", False), ("bright", BRIGHT)):
        opts.setdefault(k, v)
    return opts


def chosen_camera(registry=None):
    """The ``camera`` endpoint chosen in Connections when it's a USB webcam
    or a medialink camera, else None (the board's own camera then).

    Args:
        registry (endpointkit.Registry): where to look; endpointkit's own
            when None.
    """
    if registry is None:
        try:
            import endpointkit
        except ImportError:
            return None
        registry = endpointkit.registry
    for ep in registry.selected("camera"):
        if ep.id.startswith(CHOSEN):
            return ep
    return None


def open_camera(opts, registry=None):
    """The camera, turned as *opts* say.

    That's the one chosen under Camera in Connections when it's a USB webcam
    or a medialink camera (`open_chosen`), and otherwise the board's CSI
    camera, with its colour order right.

    Raises when the board has no camera, or it doesn't answer: an app shows
    that and carries on without one.
    """
    ep = chosen_camera(registry)
    if ep is not None:
        return open_chosen(ep, opts)
    import board_peripherals as bp

    if not hasattr(bp, "camera"):
        raise NoCameraPort("board_peripherals has no camera role")
    # cameraio writes both at open and picks the ISP's colour order from them
    # (every OV5647 mode opens mirrored unless told otherwise).
    kw = {"flip": opts["flip"], "mirror": opts["mirror"]}
    try:
        return bp.camera(format=FORMAT, **kw)
    except Exception as e:
        # A sensor without the binned mode takes the default one; with no
        # sensor at all this raises again, below.
        print("camera: %s: %s; the default format instead" % (FORMAT, e))
        return bp.camera(**kw)


def open_chosen(ep, opts):
    """Camera endpoint *ep* (a USB webcam or a medialink camera) as the
    camera apps read a CSI camera, turned as *opts* say: a `JpegCamera`, or
    on CPython a ``hostcamera.PanelCamera``.

    Raises:
        ChosenCameraError: it's gone, or sent no picture in `FIRST_MS`.
    """
    try:
        if ep.id.startswith("usb-camera:"):
            from usbdev.host import endpoints

            dev = endpoints.device(ep)
            if dev is None:
                raise ChosenCameraError("%s was unplugged" % ep.label)
            frames = UvcFrames(dev)
        else:
            frames = PeerFrames(ep.provider.open(ep))
    except ChosenCameraError:
        raise
    except (OSError, ImportError, ValueError) as e:
        raise ChosenCameraError("%s: %s" % (ep.label, e))
    try:
        if pixelops is not None and jpegio is not None:
            return JpegCamera(frames, ep.label, flip=opts["flip"], mirror=opts["mirror"])
        if sys.implementation.name != "cpython":
            raise ChosenCameraError("%s: this board can't show it: that needs jpegio and the pixel "
                                    "accelerator (pixelops), which only an ESP32-P4's firmware has" % ep.label)
        import hostcamera

        try:
            return hostcamera.PanelCamera(flip=opts["flip"], mirror=opts["mirror"], camera=_HostFrames(frames, hostcamera.NoPicture))
        except hostcamera.NoPicture:
            raise ChosenCameraError("%s sent no picture" % ep.label)
    except BaseException:
        frames.close()
        raise


if hasattr(time, "ticks_ms"):
    def _after(ms):
        return time.ticks_add(time.ticks_ms(), ms)

    def _left(deadline):
        return time.ticks_diff(deadline, time.ticks_ms())

    def _nap():
        time.sleep_ms(5)
else:  # CPython
    def _after(ms):
        return time.monotonic() + ms / 1000

    def _left(deadline):
        return deadline - time.monotonic()

    def _nap():
        time.sleep(0.005)


class UvcFrames:
    """A USB webcam's pictures as whole JPEGs, the newest first.

    The webcam sends MJPEG, so each picture already is a JPEG. Two buffers
    take turns, so the picture `take` returned last stays whole while the
    next one arrives.
    """

    def __init__(self, dev, max_size=UVC_SIZE, fps=30):
        from usbdev.host.video import Camera

        self.cam = Camera(dev, encoding="mjpeg", max_size=max_size, fps=fps)
        hold = getattr(self.cam, "hold_frame_rate", None)
        if hold is not None:
            try:
                hold()  # a dim room otherwise slows a webcam's frame rate
            except OSError:
                pass
        self._bufs = [bytearray(self.cam.frame_bytes), bytearray(self.cam.frame_bytes)]
        self._turn = 0
        self._running = False

    def take(self, timeout_ms):
        """The next picture as a JPEG memoryview, or None when none came in
        *timeout_ms* milliseconds."""
        if not self._running:
            self.cam.start()
            self._running = True
        buf = self._bufs[self._turn]
        deadline = _after(timeout_ms)
        while True:
            n = self.cam.read(buf)
            if n > 0:
                self._turn ^= 1
                return memoryview(buf)[:n]
            if _left(deadline) <= 0:
                return None
            _nap()

    def close(self):
        if self._running:
            self._running = False
            self.cam.stop()


class PeerFrames:
    """A medialink camera's pictures (a ``medialink.endpoints.PeerCamera``)
    as `UvcFrames` gives a webcam's."""

    def __init__(self, peer):
        self.peer = peer

    def take(self, timeout_ms):
        """The next picture as JPEG bytes, or None when none came in
        *timeout_ms* milliseconds."""
        deadline = _after(timeout_ms)
        while True:
            jpeg = self.peer.take()
            if jpeg:
                return jpeg
            if _left(deadline) <= 0:
                return None
            _nap()

    def close(self):
        self.peer.close()


class _HostFrames:
    """Frames in the shape of a ``hostcamera.Camera``, for ``PanelCamera``."""

    def __init__(self, frames, no_picture):
        self.frames = frames
        self.no_picture = no_picture

    def take(self, timeout=None):
        ms = FIRST_MS if timeout is None else int(timeout * 1000)
        jpeg = self.frames.take(ms)
        if jpeg is None:
            raise self.no_picture("no picture in %d ms" % ms)
        return bytes(jpeg)

    def deinit(self):
        self.frames.close()


class JpegCamera:
    """A camera that sends JPEGs, read the way cameraio reads a CSI camera.

    `capture_scaled` decodes the next picture (on the P4's JPEG engine where
    there is one) and the pixel accelerator scales, turns and mirrors it
    into a block of an RGB565 or YUV420 picture; `capture_jpeg` returns one
    as the camera sent it. Light and brightness belong to the camera itself:
    `exposure`, `gain` and `reg` change nothing.

    Args:
        frames: `UvcFrames` or `PeerFrames`.
        name (str): what `sensor` calls the camera.
        flip (bool): turn the picture upside down.
        mirror (bool): mirror it left to right.

    Raises:
        ChosenCameraError: no picture came in `FIRST_MS`, or it isn't a JPEG.
    """

    def __init__(self, frames, name, flip=False, mirror=False):
        self._frames = frames
        self._name = name
        self._flip = bool(flip)
        self._mirror = bool(mirror)
        try:
            self._dec = jpegio.JpegDecoder(hardware=True)
            self._whole = True  # the engine decodes only at full size
        except (OSError, TypeError):
            self._dec = jpegio.JpegDecoder()
            self._whole = False
        self._raw = None
        self._jpeg = frames.take(FIRST_MS)
        if self._jpeg is None:
            raise ChosenCameraError("%s sent no picture" % name)
        try:
            self._w, self._h = self._dec.open(self._jpeg)
        except (OSError, ValueError) as e:
            raise ChosenCameraError("%s: %s" % (name, e))

    def size(self):
        """``(width, height, bytes_per_frame)`` of the camera's picture, in RGB565."""
        return (self._w, self._h, self._w * self._h * 2)

    def sensor(self):
        """``(name,)``: the camera's name in Connections."""
        return (self._name,)

    def _decode(self, jpeg, scale):
        # A picture of another size (a webcam that changed mode) is taken as
        # the camera's new size.
        self._w, self._h = self._dec.open(jpeg)
        n = (self._w >> scale) * (self._h >> scale) * 2
        if self._raw is None or len(self._raw) < n:
            self._raw = None
            self._raw = aligned(n)
        raw = self._raw[:n]
        self._dec.decode(raw, scale)
        return raw

    def capture_scaled(self, dst, pic_w, pic_h, *, x=0, y=0, w=0, h=0, rotate=0, mirror=False, src_rect=None, swap=False, yuv420=False, timeout=1000):
        """Scale the next picture into a block of a *pic_w* x *pic_h* picture.

        Takes what cameraio's ``capture_scaled`` takes: *rotate* is
        clockwise, *mirror* is on top of the camera's own, *src_rect* is
        ``(x, y, w, h)`` of the camera's picture, and *yuv420* writes YUV420
        instead of RGB565.

        Returns:
            The ``(width, height)`` written, or None when no picture came
            in *timeout* milliseconds or it didn't decode.
        """
        if rotate not in (0, 90, 180, 270):
            raise ValueError("rotate is 0, 90, 180 or 270")
        jpeg = self._frames.take(timeout)
        if jpeg is None:
            return None
        self._jpeg = jpeg
        w = w or pic_w - x
        h = h or pic_h - y
        turned = rotate in (90, 270)
        bw, bh = (h, w) if turned else (w, h)  # the block, as the camera sees it
        sx, sy, sw, sh = src_rect if src_rect is not None else (0, 0, self._w, self._h)
        scale = 0
        if not self._whole:
            # The smallest decode that still covers the block: a quarter the
            # work for each halving.
            while scale < 3 and sw >> (scale + 1) >= bw and sh >> (scale + 1) >= bh:
                scale += 1
        try:
            raw = self._decode(jpeg, scale)
        except (OSError, ValueError, RuntimeError, MemoryError):
            return None  # a torn picture: the last one stays up
        rw, rh = self._w >> scale, self._h >> scale
        sx, sy = min(sx >> scale, rw - 1), min(sy >> scale, rh - 1)
        rect = (sx, sy, min(max(1, sw >> scale), rw - sx), min(max(1, sh >> scale), rh - sy))
        # The accelerator turns, then mirrors; the camera's flip and mirror
        # belong to the picture before it turns, so a quarter turn swaps them.
        mx, my = self._mirror != bool(mirror), self._flip
        if turned:
            mx, my = my, mx
        pixelops.srm(raw, rw, rh, dst, pic_w, pic_h, src_rect=rect, x=x, y=y, w=w, h=h,
                dst_fmt=pixelops.YUV420 if yuv420 else pixelops.RGB565, rotate=(360 - rotate) % 360,
                mirror_x=mx, mirror_y=my, swap=swap, approx=True)
        return (w, h)

    def capture_jpeg(self, quality=80, timeout=1000):
        """The next picture as a JPEG, or the last one when none came in
        *timeout* milliseconds; None before any.

        A flip or a mirror is applied, re-encoding at *quality*; without
        either, the camera's own JPEG comes back as it is.
        """
        jpeg = self._frames.take(timeout)
        if jpeg is None:
            jpeg = self._jpeg
        else:
            self._jpeg = jpeg
        if jpeg is None:
            return None
        if not (self._flip or self._mirror):
            return bytes(jpeg)
        try:
            raw = self._decode(jpeg, 0)
        except (OSError, ValueError, RuntimeError, MemoryError):
            return None
        w, h = self._w, self._h
        out = aligned(w * h * 2)
        pixelops.srm(raw, w, h, out, w, h, mirror_x=self._mirror, mirror_y=self._flip)
        return jpegio.JpegEncoder(quality).encode(out, w, h)

    def flip(self, on=None):
        """Read or set the upside-down turn."""
        if on is not None:
            self._flip = bool(on)
        return self._flip

    def mirror(self, on=None):
        """Read or set the left-to-right mirror."""
        if on is not None:
            self._mirror = bool(on)
        return self._mirror

    def exposure(self, pct=None, raw=False):
        """None: the camera sets its own exposure."""
        return None

    def gain(self, pct=None, raw=False):
        """None: the camera sets its own gain."""
        return None

    def reg(self, *args):
        """None: there are no sensor registers to write."""
        return None

    def deinit(self):
        """Let go of the camera."""
        frames, self._frames = self._frames, None
        if frames is not None:
            frames.close()

    close = deinit


def apply_controls(c, opts):
    """Brightness and the light level (the AE target, the gain ceiling)."""
    ceiling = LIGHT[opts["light"] % len(LIGHT)][1]
    try:
        c.exposure(opts["bright"])
        c.reg(0x3A18, ceiling >> 8)
        c.reg(0x3A19, ceiling & 0xFF)
    except Exception as e:
        print("camera: controls:", e)


def preview_size(cam, longest):
    """The preview's ``(width, height)``, its longer side *longest*."""
    cw, ch = cam.size()[:2]
    return (longest, longest * ch // cw) if cw >= ch else (longest * cw // ch, longest)


def aligned(n):
    """A writable *n*-byte memoryview that starts on a 64-byte boundary.

    The P4's scaler writes by DMA, which wants one; a bytearray lands where
    it lands, so this takes a view of a slightly bigger one.
    """
    raw = bytearray(n + 64)
    off = (-uctypes.addressof(raw)) % 64 if uctypes is not None else 0
    return memoryview(raw)[off : off + n]


def _covered(x, y, w, h):
    """Whether something on LVGL's top layer, such as the Connections picker
    or a dialog, is over the panel box (*x*, *y*, *w*, *h*)."""
    top = lv.layer_top()
    area = lv.area_t()
    for i in range(top.get_child_count()):
        child = top.get_child(i)
        if child.has_flag(lv.obj.FLAG.HIDDEN):
            continue
        child.get_coords(area)
        if area.x1 < x + w and area.x2 >= x and area.y1 < y + h and area.y2 >= y:
            return True
    return False


class Preview:
    """The camera's picture in a *w* x *h* box at (*x*, *y*) in *parent*.

    On a panel with a framebuffer (an RGB or DSI panel) the scaler writes
    each frame straight into it and only that box is presented; while
    something on LVGL's top layer covers the box (the Connections picker, a
    dialog) no frame is written, so it stays on top. A panel on
    a bus (SPI or i80) has none, so the frame goes into a buffer of the
    preview's own, shown by an LVGL image: LVGL then sends it to the panel
    with the rest of the screen, and anything drawn over the picture stays
    on top.

    *origin* is *parent*'s top-left corner on the panel (``scope.rect``).
    *own* asks for that buffer on every panel, for an app that draws on the
    frame before it shows (Detect's boxes): `buf` is the frame then.
    """

    def __init__(self, parent, x, y, w, h, origin=(0, 0), own=False, display=None):
        if display is None:
            from board_config import display_drv as display
        self.d = display
        fbs = display.framebuffers()
        self.fb = memoryview(fbs[0]) if fbs else None
        self.x, self.y = origin[0] + x, origin[1] + y  # on the panel
        self.w, self.h = w, h
        self.buf = aligned(w * h * 2) if own or self.fb is None else None
        self.image = None
        self._keep = {}
        if self.fb is None:
            self.image = lv.image(parent)
            self.image.set_pos(x, y)
            ui.rgb565_image(self.image, self.buf, w, h, self._keep)
        ui.frame(parent, x, y, w, h)

    def capture(self, c, timeout=200):
        """The next frame from camera *c* into the preview; False when none
        came. Without `own` on a panel with a framebuffer it is on the
        panel already; otherwise it's in `buf` until `show`."""
        if self.buf is None:
            if _covered(self.x, self.y, self.w, self.h):
                return False  # a picker or a dialog is over the box: writing the panel would draw over it
            if c.capture_scaled(self.fb, self.d.width, self.d.height, x=self.x, y=self.y, w=self.w, h=self.h, timeout=timeout) is None:
                return False
            self.d.flush_rect(self.x, self.y, self.w, self.h)
            return True
        return c.capture_scaled(self.buf, self.w, self.h, timeout=timeout) is not None

    def show(self):
        """Redraw the picture after a frame went into `buf`: the image on a
        panel with no framebuffer. On a panel with one, an app that asked
        for `own` copies `buf` into `fb` itself, with whatever it draws
        with (Detect: pygraphics), and presents the box."""
        if self.image is not None:
            self.image.invalidate()


def mount_sd(readonly=True):
    """Mount the SD card at ``/sd`` and a USB flash drive at ``/usb``:
    `applibs.app.places.mount`, for the camera apps."""
    return places.mount(write=not readonly)


def unmount_sd(mounted):
    places.unmount(mounted)


def save_folder():
    """Where the next photo goes, as a person on this device writes it, or
    OSError when there's nowhere to write."""
    return places.shown(places.write_folder(PHOTOS))


def _tagged():
    return places.labelled(PHOTOS)


def photos(scope=None):
    """``[(key, path)]`` of every photo, newest name first. The key says
    where it lives (``card/IMG_0001.jpg``, ``drive/...``, ``flash/...``,
    ``data/...``, or ``folder/...`` and ``old/...`` on a computer), so the
    same name in two places is two photos."""
    out = []
    for tag, d in _tagged():
        try:
            for f in os.listdir(d):
                if f.lower().endswith(".jpg"):
                    out.append((tag + "/" + f, d + "/" + f))
        except OSError:
            pass
    out.sort(key=lambda kp: (kp[0].rsplit("/", 1)[1], kp[0]), reverse=True)
    return out


def next_name(scope=None):
    """A new photo's path, in `places.write_folder` (the card when it's
    mounted for writing): numbered after the highest ``IMG_`` anywhere, so a
    name means one photo. OSError when there's nowhere to write."""
    folder = places.write_folder(PHOTOS)
    n = 0
    for _, d in _tagged():
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for f in names:
            if f.startswith("IMG_") and f.endswith(".jpg"):
                try:
                    n = max(n, int(f[4:8]))
                except ValueError:
                    pass
    return "%s/IMG_%04d.jpg" % (folder, n + 1)
