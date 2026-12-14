# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Switch Link modes and exercise their media over real loopback UDP."""

import os
import sys

HERE = __file__.rsplit("/", 1)[0]
ROOT = HERE + "/../.."
sys.path[:0] = [ROOT + "/lib", ROOT, HERE + "/.."]

import lvgl as lv
import medialink
import multimer
import boarddev
from appdev import App

import _headless
from applibs.app import AppScope, Launcher, connections, data, foreground, linkapps, services
from applibs.app.boardshell import TouchShell

W, H = (int(n) for n in (os.getenv("LINK_SIZE") or "800x480").split("x"))
SHOTS = os.getenv("LINK_SHOTS")
LEGACY = os.getenv("LINK_LEGACY")
WIRE = os.getenv("LINK_WIRE") == "1"
PLANT = os.getenv("LINK_PLANT")
SIDES = {
    "walkie_talkie": (None, None),
    "hands_free": (None, None),
    "baby_monitor": ("monitor", "listener"),
    "doorbell": ("door", "house"),
    "video_doorbell": ("door", "inside"),
    "videophone": (None, None),
    "surveillance_camera": ("camera", "watcher"),
}

framebuffer = _headless.display(W, H)
_headless.pointer()
connections.register = lambda registry=None: []
app = App.current() or App()
data.set_root(os.getenv("APPKIT_DATA"))
la = Launcher(app, home="home", min_free=0, min_block=0)
la.scan(ROOT + "/apps")
la.add("home", __name__)
JPEG = open(ROOT + "/apps/eyecam/hw/testcard.jpg", "rb").read()
sample = b"\x10\x34"
pcm = (sample + b"\x10\xc4") * 160
quiet = b"\x01\x00\x02\x00" * 160

resources = []
transports = []
links = []
intercoms = []
handover = []
config_for = {}
ports = []
config = linkapps.config
linkapps.config = lambda name: config_for.get(name) or config(name)


def main(scope):
    """Give Home a screen for the shell's Home button."""


def require(ok, message):
    if not ok:
        print("FAIL", message)
        raise AssertionError(message)


class Display:
    width = W
    height = H
    round = W == H

    def fill_rect(self, x, y, w, h, color):
        pass

    def blit_rect(self, pixels, x, y, w, h):
        # A real Screen decodes the image and sends RGB565 to this display.
        stride = w * 2
        for row in range(h):
            target = ((y + row) * W + x) * 2
            framebuffer[target:target + stride] = pixels[row * stride:(row + 1) * stride]

    def show(self):
        pass


class BoardConfig:
    display_drv = Display()


sys.modules["board_config"] = BoardConfig
la.shell = TouchShell(la)
def capture_step(scope, fn, steps=True):
    scope.step = fn
    scope.on_close(lambda: setattr(scope, "step", None))


AppScope.foreground = capture_step


class Resource:
    def __init__(self):
        self.closed = False
        resources.append(self)

    def deinit(self):
        self.closed = True


class Pin(Resource):
    IN = 0
    PULL_UP = 1

    def __init__(self, number, mode, pull):
        super().__init__()
        self.level = True

    def value(self):
        return self.level


class Machine:
    Pin = Pin


class Finder(Resource):
    def __init__(self, password=None):
        super().__init__()
        self.password = password
        self.names = []

    def advertise(self, name, port):
        self.names.append((name, port))

    def find(self, name, timeout=1):
        return []


class Camera(Resource):
    def take(self):
        return JPEG


class Sound:
    def __init__(self, fmt, reads=False):
        self.format = fmt
        self.is_open = False
        self.reads = reads
        self.data = bytearray()

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open = False

    def readinto(self, buf):
        chunk = (pcm if self.reads else quiet)[:len(buf)]
        buf[:len(chunk)] = chunk
        return len(chunk)

    def try_write(self, sound):
        self.is_open = True
        self.data.extend(sound)
        return len(sound)

    def queued_size(self):
        return 0


boarddev.pcm_in = lambda fmt, **kw: Sound(fmt)
boarddev.pcm_out = lambda fmt, **kw: Sound(fmt)
medialink.Network = medialink.Hotspot = Finder
medialink.FileCamera = lambda directory: Camera()
connections.HostCamera = lambda *args, **kwargs: Camera()
sys.modules["machine"] = Machine
UDP = medialink.UDPTransport
Intercom = medialink.Intercom
VoiceActivity = medialink.VoiceActivity
medialink.VoiceActivity = lambda *args, **kw: VoiceActivity(*args, detector="level", **kw)
Link = medialink.Link


class Transport(Resource):
    def __init__(self, port):
        super().__init__()
        self.port = port
        self.bandwidth = 2000000
        self.mtu = 1400

    def open(self):
        return self

    def recv_into(self, buf):
        return 0, None

    def close(self):
        self.deinit()


def transport(port):
    ports.append(port)
    device = UDP(0) if WIRE else Transport(port)
    transports.append(device)
    return device


def link(device, **kw):
    obj = Link(device, **kw)
    links.append(obj)
    return obj


def intercom(link, mic, speaker, **kw):
    obj = Intercom(link, mic, speaker, **kw)
    intercoms.append(obj)
    return obj


class Listener(Resource):
    def use(self, user):
        handover.append(("use", user))

    def release(self, user):
        handover.append(("release", user))


listener = Listener()
resources.remove(listener)
services.get = lambda name: listener if name in ("doorbell", "babymonitor") else None
medialink.UDPTransport = transport
medialink.Link = link
medialink.Intercom = intercom


class DeferredSearch:
    """Deliver a result already queued when the app closed."""

    def submit(self, work, done, key=None, release=None):
        self.done = done
        self.release = release

    def cancel(self):
        self.release()


def close_check(scope, since):
    require(scope.closed and not scope.problems, "scope remained open or reported %r" % scope.problems)
    require(not any((scope._subs, scope._timers, scope._follows, scope._devices, scope._adopted, scope._screens))
            and scope._worker is None, "scope kept its subscriptions, timers, devices, widgets or worker")
    require(all(item.closed for item in resources[since:]), "a transport, finder, camera or GPIO stayed open")
    require(foreground.current() is None, "old foreground step still installed")
    require(scope.step is None, "closed mode's step wasn't dropped")


def shot(name, screen=None, frame=None):
    if SHOTS:
        _headless.refresh()
        # The board's direct display sink draws after LVGL's refresh.
        if screen is not None:
            screen.show(frame)
        _headless.save_raw(data.join(SHOTS, name + ".raw"), W, H)


def find_label(obj, text):
    for i in range(obj.get_child_count()):
        child = obj.get_child(i)
        if child.check_type(lv.label_class) and child.get_text() == text:
            return child
        found = find_label(child, text)
        if found is not None:
            return found
    return None


def tap(label):
    require(label is not None, "missing button")
    button = label.get_parent()
    button.scroll_to_view(False)
    button.send_event(lv.EVENT.CLICKED, None)
    for _ in range(40):
        multimer.sleep_ms(2)
        multimer.pump()
        _headless.advance(2)
        if la._pending is None:
            return
    raise AssertionError("launcher didn't handle the click")


def setup(mode, side, pin=False):
    key = "medialink_" + mode
    cfg = config(key)
    if side is not None:
        cfg["side"] = side
    if "pictures" in cfg:
        cfg["pictures"] = "fake-camera"
    if pin and "button_pin" in cfg:
        cfg["button_pin"] = 9
    if mode == "walkie_talkie" and pin:
        cfg["hotspot_password"] = "test-only"
    config_for[key] = cfg
    return key, cfg


def switch_modes():
    la.switch("link")
    require(not any(name.startswith("apps.link.video") for name in sys.modules), "picker imported video")
    require(find_label(la.scope.root, "Walkie-talkie") is not None, "first launch didn't offer modes")
    shot("picker")
    for cycle in range(2):
        for mode, sides in SIDES.items():
            key, cfg = setup(mode, sides[cycle], pin=bool(cycle))
            before = len(resources)
            picker = la.scope
            tap(find_label(picker.root, linkapps.title(key)))
            scope = la.scope
            require(scope is not picker and picker.closed, "the picker didn't close")
            require(scope.at == mode and ports[-1] == cfg["port"], "opened the wrong mode or port")
            finder = next(item for item in resources[before:] if isinstance(item, Finder))
            name_field = {None: "name", "monitor": "name", "house": "house", "camera": "camera"}.get(sides[cycle])
            if mode == "video_doorbell" and sides[cycle] == "door":
                name_field = "door"
            expected = [(cfg[name_field], cfg["port"])] if name_field else []
            require(finder.names == expected, "the mode advertised the wrong names or port")
            require(finder.password == cfg.get("hotspot_password"), "the wrong discovery method was opened")
            require(find_label(scope.root, "Change mode") is not None, "mode has no way back")
            require(mode in ("video_doorbell", "videophone", "surveillance_camera")
                    or "apps.link.video" not in sys.modules, "a voice mode loaded Link's video code")
            pending = None
            old = getattr(scope.step, "__self__", None)
            if cycle == 0 and old is not None and old.peer:
                pending = DeferredSearch()
                old.worker = pending
                old.searching = True
                pending.submit(old._find, old._found, release=old._search_ended)
            if cycle == 0:
                shot(mode)
            if mode in ("doorbell", "baby_monitor"):
                require(handover[-1] == ("use", key), "the listener didn't hand over")
            if PLANT == "keep-finder":
                finder.deinit = lambda: None
            tap(find_label(scope.root, "Change mode"))
            close_check(scope, before)
            if pending:
                pending.done([("late", ("127.0.0.1", 1))], None)
                require(old.found is None and not old.searching, "a late peer search reached a closed mode")
            if mode in ("doorbell", "baby_monitor"):
                require(handover[-1] == ("release", key), "the listener didn't get its port back")
            require(find_label(la.scope.root, linkapps.title(key)) is not None, "picker didn't reopen")
            print("PASS %s %s cycle %d resources released" % (mode, (W, H), cycle + 1))
    la.stop()
    la.switch("link")
    require(find_label(la.scope.root, "Change mode") is not None, "the last mode wasn't restored")
    la.stop()
    from apps.settings import link as settings_link

    require(settings_link._installed() == list(linkapps.APPS), "Settings dropped Link mode cards")


def make_peer(mode, side, legacy=False, visible=False):
    key, cfg = setup(mode, side)
    scope = AppScope(app, key if legacy else "link")
    if visible:
        la.shell.prepare(scope)
    else:
        scope.root = scope.screen()
        scope.size = W, H
        scope.rect = 0, 0, W, H
    scope.at = mode
    if legacy:
        __import__(key).main(scope)
    else:
        from apps import link as link_app

        link_app.main(scope)
    return scope, links[-1], intercoms[-1], cfg


def exchange(a, b):
    """Let each peer answer control packets while the other waits for an ACK."""
    polling = [False]

    def recv(read, remote):
        def receive(buf):
            if not polling[0] and remote.transport._sock is not None:
                polling[0] = True
                try:
                    remote.poll()
                finally:
                    polling[0] = False
            return read(buf)

        return receive

    for local, remote in ((a, b), (b, a)):
        local.transport.recv_into = recv(local.transport.recv_into, remote)


def wire_mode(mode, sides, legacy=False):
    a, alink, aic, aset = make_peer(mode, sides[0], legacy)
    b, blink, bic, bset = make_peer(mode, sides[1], visible=True)
    exchange(alink, blink)
    try:
        if mode == "doorbell" or sides[1] is None:
            aset["peer_address"] = ("127.0.0.1", blink.transport.port)
            if legacy:
                alink.connect(aset["peer_address"])
        else:
            bset["peer_address"] = ("127.0.0.1", alink.transport.port)
        for _ in range(4):
            a.step()
            b.step()
        require(alink.alive and blink.alive, "%s did not connect both peers" % mode)
        frames = []
        if "pictures" in bset and SHOTS:
            dest = b.step.__self__.video
            receive = dest.video.receive

            def received():
                frame = receive()
                if frame is not None:
                    frames[:] = [frame.payload]
                return frame

            dest.video.receive = received
        if mode == "doorbell":
            b.step()
            if PLANT == "no-ring":
                alink.send_event = lambda event: None
        if mode in ("walkie_talkie", "doorbell", "video_doorbell", "videophone"):
            if legacy:
                title = "Ring" if mode in ("doorbell", "video_doorbell") else "Hold to talk"
                talk = find_label(a.root, title).get_parent()
            else:
                talk = a.step.__self__.talk
            talk.send_event(lv.EVENT.PRESSED, None)
        for _ in range(18):
            a.step()
            b.step()
        aic.mic.reads = True
        for _ in range(120):
            a.step()
            b.step()
            multimer.sleep_ms(3)
        if mode == "doorbell":
            require(bic.speaker.data.startswith(b.step.__self__.chime[:16]),
                    "the door's ring didn't play the house chime")
            if not legacy:
                session = a.step.__self__
                session.rang = multimer.ticks_add(multimer.ticks_ms(), -61000)
                a.step()
                require(aic.voice is None, "the door stayed in hands-free talk after a minute")
        require(bic.stats["played"] > 0 and sample in bic.speaker.data, "%s delivered no microphone audio" % mode)
        if mode in ("video_doorbell", "videophone", "surveillance_camera"):
            dest = b.step.__self__.video
            require(dest.video.stats["received"] > 0 and dest.shown > 0,
                    "%s delivered no displayed picture" % mode)
            if mode == "videophone" and not legacy:
                require(a.step.__self__.video.shown > 0, "videophone reverse pictures didn't arrive")
            if not legacy and SHOTS:
                require(frames and frames[0] == JPEG, "the received picture changed in transit")
                screen = dest.screen if mode != "video_doorbell" else None
                shot("live-" + mode, screen, frames[0])
        print("PASS %s %s %d audio frames%s" % (
            mode, "legacy/new" if legacy else "new/new", bic.stats["played"],
            " and pictures" if "pictures" in aset else (" and ring" if mode == "doorbell" else "")))
    finally:
        # Do not let a closing peer's BYE poll a socket already closed.
        b.close()
        a.close()
        for device in (aic.mic, aic.speaker, bic.mic, bic.speaker):
            require(not getattr(device, "is_open", False), "the loopback audio device stayed open")
        require(alink.transport._sock is None and blink.transport._sock is None, "a loopback socket stayed open")


if WIRE:
    if LEGACY:
        sys.path.insert(0, LEGACY)
        for name in SIDES:
            wire_mode(name, SIDES[name], legacy=True)
    else:
        for name in SIDES:
            if not PLANT or name == "doorbell":
                wire_mode(name, SIDES[name])
elif LEGACY:
    sys.path.insert(0, LEGACY)
    for name, sides in SIDES.items():
        key, cfg = setup(name, sides[0])
        la.add(key, key)
        la.info[key] = {"title": linkapps.title(key)}
        la.switch(key)
        shot("old-" + name)
    la.stop()
elif os.getenv("LINK_RESUME"):
    la.switch("link")
    require(find_label(la.scope.root, "Surveillance camera") is not None, "the saved mode didn't survive a restart")
    require(find_label(la.scope.root, "Change mode") is not None, "the app restarted at the picker")
    la.stop()
else:
    switch_modes()
