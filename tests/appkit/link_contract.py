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
from applibs.app.worker import threads

W, H = (int(n) for n in (os.getenv("LINK_SIZE") or "800x480").split("x"))
SHOTS = os.getenv("LINK_SHOTS")
LEGACY = os.getenv("LINK_LEGACY")
WIRE = os.getenv("LINK_WIRE") == "1"
PLANT = os.getenv("LINK_PLANT")
CHECK = os.getenv("LINK_CHECK")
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

    def send(self, data, address):
        pass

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
    link = None

    def handoff(self, user):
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
    if sys.implementation.name == "cpython":
        glyphs(la.scope.root)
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
            if cycle == 0 and old is not None and old.peer and threads():
                pending = DeferredSearch()
                from _thread import allocate_lock

                old.worker = pending
                old.search_lock = allocate_lock()
                old.searching = True
                pending.submit(old._find, old._found, release=old._search_ended)
            if cycle == 0:
                if sys.implementation.name == "cpython":
                    glyphs(scope.root)
                    glyphs(scope.status)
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


def finder_handoff():
    import threading
    import time

    started = threading.Event()
    closing = threading.Event()
    finish_close = threading.Event()
    events = []

    class SlowFinder(Finder):
        def __init__(self, password=None):
            super().__init__(password)
            self.searched = False
            events.append("opened")

        def find(self, name, timeout=1):
            self.searched = True
            events.append("finding")
            started.set()
            time.sleep(1.1)
            events.append("found")
            return []

        def deinit(self):
            if self.searched:
                closing.set()
                finish_close.wait(2)
            events.append("closed")
            super().deinit()

    medialink.Hotspot = medialink.Network = SlowFinder
    setup("walkie_talkie", None, pin=True)
    la.request("link", at="walkie_talkie")
    multimer.sleep_ms(10)
    old = la.scope
    old.step()
    require(started.wait(2), "finder didn't start in the worker")
    before = time.monotonic()
    la.request("link", at="hands_free")
    multimer.sleep_ms(10)
    require(old.closed and la.scope is not old, "the mode didn't switch during the search")
    require(time.monotonic() - before < 0.5, "switch waited for peer search")
    require(not old.problems, "the old scope reported a leak")
    following = la.scope
    following.step()
    require(events == ["opened", "finding"], "a finder changed Wi-Fi during the search")
    require(closing.wait(3), "finder cleanup didn't begin after the search")
    following.step()
    require(events == ["opened", "finding", "found"], "a finder opened during old finder cleanup")
    finish_close.set()
    deadline = time.monotonic() + 3
    while linkapps._closing_finders and time.monotonic() < deadline:
        time.sleep(0.01)
    following.step()
    require(events[:5] == ["opened", "finding", "found", "closed", "opened"],
            "the next finder opened before the old one closed: %r" % events)
    la.stop()
    deadline = time.monotonic() + 3
    while linkapps._closing_finders and time.monotonic() < deadline:
        time.sleep(0.01)
    require(events.count("closed") == 2, "each finder must close once")
    print("PASS finder cleanup follows the find")

    events[:] = []
    la.request("link", at="walkie_talkie")
    multimer.sleep_ms(10)
    la.stop()
    require(events == ["opened", "closed"], "an idle finder wasn't closed once")
    print("PASS finder cleanup without a search")


def listener_handoff():
    import threading
    import time

    from applibs.app.linklisten import BabyListener, DoorbellChime

    started = threading.Event()
    listener_started = threading.Event()
    finish_listener = threading.Event()
    finish_mode = threading.Event()
    initial = None
    mode_open = False
    early_closes = []
    peer = ("192.0.2.1", 47800)

    class OneFinder(Finder):
        live = None

        def __init__(self, password=None):
            if OneFinder.live is not None:
                raise RuntimeError("mDNS already initialized")
            super().__init__(password)
            self.searches = []
            self.finding = False
            OneFinder.live = self

        def find(self, name, timeout=1):
            self.searches.append(name)
            self.finding = True
            try:
                if self is initial and listener_search:
                    listener_started.set()
                    finish_listener.wait(5)
                elif self is not initial and mode_open:
                    started.set()
                    finish_mode.wait(5)
                    return [(name, peer)]
            finally:
                self.finding = False
            return []

        def deinit(self):
            if self.finding:
                early_closes.append(self)
            super().deinit()
            if OneFinder.live is self:
                OneFinder.live = None

    mode = os.getenv("LINK_MODE")
    searching = os.getenv("LINK_SEARCH") == "1"
    listener_search = os.getenv("LINK_LISTENER_SEARCH") == "1"
    different = os.getenv("LINK_OTHER")
    hotspot = different == "hotspot"
    cls, side = {"baby_monitor": (BabyListener, "listener"),
                 "doorbell": (DoorbellChime, "door")}[mode]
    _, cfg = setup(mode, side)
    active_mode = "walkie_talkie" if different else mode
    if different:
        _, active_cfg = setup(active_mode, None, pin=hotspot)
    service = cls(app, {})
    services.get = lambda name: service if name == service.name else None
    medialink.Network = medialink.Hotspot = OneFinder

    try:
        service.start()
        initial = service.finder
        require(initial is not None, "the listener didn't start with a finder")
        background_link = service.link
        if listener_search:
            service._step()
            require(listener_started.wait(2), "the listener didn't start searching")
        before = time.monotonic()
        mode_open = True
        la.switch("link", at=active_mode)
        old = la.scope
        require(time.monotonic() - before < 0.5, "opening Link waited for the listener search")
        if listener_search:
            old.step()
            require(not initial.closed and OneFinder.live is initial,
                    "Link closed the listener finder during its search")
            finish_listener.set()
            deadline = time.monotonic() + 2
            while OneFinder.live in (initial, None) and time.monotonic() < deadline:
                old.step()
        mode_finder = OneFinder.live
        require(initial.closed and mode_finder is not None and mode_finder is not initial,
                "the mode didn't take over discovery from the listener")
        if different:
            require(service.listening() and service.link is background_link,
                    "the different mode stopped the background listener")
            require(mode_finder.password == active_cfg["hotspot_password"],
                    "the mode opened the wrong discovery method")
        else:
            require(not service.listening(), "the mode didn't take over the listener's port")
        if searching or different:
            connected = []
            if different:
                links[-1].connect = connected.append
            old.step()
            deadline = time.monotonic() + 2
            while not started.is_set() and time.monotonic() < deadline:
                old.step()
            require(started.is_set(), "the mode didn't start searching")
            if different:
                require(mode_finder.searches == [active_cfg["peer"]], "the mode searched for the wrong peer")
                if not hotspot:
                    finish_mode.set()
                    deadline = time.monotonic() + 2
                    while not connected and time.monotonic() < deadline:
                        old.step()
                    require(connected == [peer], "the mode didn't connect to the peer it found")

        la.switch("home")
        mode_open = False
        require(old.closed and not old.problems, "the mode didn't close cleanly")
        require(service.listening(), "the listener didn't get its port back")
        if searching or hotspot:
            require(mode_finder in linkapps._closing_finders, "the search ended before leaving the mode")
        else:
            require(mode_finder.closed, "the idle mode finder stayed open")
        finish_mode.set()

        deadline = time.monotonic() + 2
        while linkapps._closing_finders and time.monotonic() < deadline:
            multimer.sleep_ms(10)
            multimer.pump()
        require(mode_finder.closed and not linkapps._closing_finders, "the mode finder didn't close")

        deadline = time.monotonic() + 0.75
        while time.monotonic() < deadline:
            finder = service.finder
            if finder is not None and (mode == "doorbell" or finder.searches):
                break
            multimer.sleep_ms(10)
            multimer.pump()
        finder = service.finder
        require(finder is not None and finder is OneFinder.live and finder is not mode_finder,
                "the listener didn't open a live finder after the mode closed")
        if mode == "doorbell":
            require(finder.names == [(cfg["house"], cfg["port"])], "the chime didn't advertise once")
        else:
            require(finder.searches == [cfg["name"]], "the listener didn't search for the monitor")
    finally:
        finish_listener.set()
        finish_mode.set()
        la.stop()
        service.stop()
    require(not early_closes, "a finder was closed during its search")
    require(OneFinder.live is None, "the listener finder stayed open")
    print("PASS %s listener handoff to %s (%s)" % (mode, active_mode, different or "same mode"))


def alert_handoff():
    from medialink import packet
    from medialink.link import Frame

    # Use the real service switch, status item and launcher. Inject the
    # received state here; the UDP contract covers getting it over the wire.
    services.get = services._running.get
    medialink.SSDP = Finder
    services.boot(app, names=())
    la.switch("info")
    mode = os.getenv("LINK_MODE")
    side = {
        "doorbell": "house", "baby_monitor": "listener",
        "video_doorbell": "inside", "surveillance_camera": "camera",
    }.get(mode)
    key, cfg = setup(mode, side)
    cfg["peer_address"] = ("127.0.0.1", 47900)
    name = linkapps.LISTENERS[key]
    la.switch("settings", at="Link")
    title = find_label(la.scope.root, services.service_class(name).title)
    require(title is not None, "Settings omitted the mode's card")
    switch = title.get_parent().get_child(1).get_child(0)
    require(switch.check_type(lv.switch_class) and not switch.has_state(lv.STATE.CHECKED),
            "the card didn't offer a listener switch")
    switch.add_state(lv.STATE.CHECKED)
    switch.send_event(lv.EVENT.VALUE_CHANGED, None)
    svc = services.get(name)
    require(svc is not None and svc.listening(), "the switch didn't start the listener")
    la.switch("info")
    background = svc.link
    bar = la.shell.bar
    if mode == "video_doorbell":
        bar.hide()
    try:
        bar.tick()
        quiet = bar._shown["link"]
        require(quiet[3] == ("hearing", None), "alerted before receiving anything")
        quiet[0].send_event(lv.EVENT.CLICKED, None)
        require(la._pending is None, "quiet listener opened Link")
        background._heard = multimer.ticks_ms()
        background.peer_token = 1
        if mode == "doorbell":
            background._events.append(b"ring")
        elif mode in ("walkie_talkie", "hands_free", "baby_monitor"):
            background.floor = medialink.LISTENING
        elif mode == "video_doorbell":
            svc._step()
            require(svc.notice() is None, "Video doorbell alerted before a picture arrived")
            background._inbox[packet.VIDEO].append(Frame(packet.VIDEO, 0, 1, 0, 0, JPEG, None))
        svc._step()
        bar.tick()
        shown = bar._shown["link"]
        require(shown[3] == svc.notice() and shown[3][1], "incoming activity didn't reach the bar")
        if mode == "video_doorbell":
            require(not bar.is_shown() and shown[0].get_parent() == lv.layer_top(),
                    "hiding the bar hid the alert")
        shown[0].send_event(lv.EVENT.CLICKED, None)
        for _ in range(40):
            multimer.sleep_ms(2)
            multimer.pump()
            if la.current == "link":
                break
        require(la.current == "link" and la.scope.at == key, "alert opened the wrong mode")
        session = la.scope.step.__self__
        require(session.link is background and not svc.listening(), "Link didn't take over the live connection")
        la.switch("info")
        require(svc.listening() and svc.link is not background, "it didn't start listening again")
    finally:
        la.stop()
        services.enable(svc.name, False)
    print("PASS %s alert handed off to Link" % mode)


def keyboard_order():
    from appdev.devices import HostEvents
    from appdev.lvgl import create_devices
    import inputevents as events
    import keycodes as keys

    queue = []

    def read():
        batch = queue[:]
        del queue[:]
        return batch

    host = HostEvents(read)
    devices = create_devices([host], lv.display_get_default())
    from apps.link.session import Session

    sessions = []
    start = Session.start

    def capture(session):
        sessions.append(session)
        start(session)

    Session.start = capture
    setup("doorbell", "door")
    la.request("link", at="doorbell")
    multimer.sleep_ms(10)
    session = sessions[0]
    sent = []
    session.link.send_event = sent.append
    session.link._heard = multimer.ticks_ms()
    now = multimer.ticks_ms()

    def key(code, down, raw=True):
        event = events.Key(events.KEYDOWN if down else events.KEYUP, keys.keyname(code), code, 0, 0, None)
        if raw:
            # Raw subscribers can run before LVGL drains the window input.
            (session.down if down else session.up)(event)
        queue.append(event)
        _headless.advance(35)
        session.button(now)

    require(session.group.get_focused() == session.talk, "talk didn't have initial focus")
    key(keys.K_TAB, True)
    require(session.group.get_focused() == session.change, "Tab didn't move focus to Change mode")
    require(not sent, "Tab rang the door")
    key(keys.K_TAB, False)
    key(keys.K_SPACE, True)
    key(keys.K_SPACE, False)
    require(not sent, "Space on Change mode rang the door")
    key(keys.K_LSHIFT, True)
    key(keys.K_TAB, True)
    key(keys.K_TAB, False)
    key(keys.K_LSHIFT, False)
    require(not sent, "Shift-Tab rang the door")
    for code, raw in ((keys.K_RETURN, True), (keys.K_SPACE, True),
                      (keys.K_RETURN, False), (keys.K_SPACE, False)):
        n = len(sent)
        key(code, True, raw=raw)
        require(session.pressed and len(sent) == n + 1, "the focused talk button didn't ring")
        session.button(now)
        require(len(sent) == n + 1, "the focused talk button rang twice")
        key(code, False, raw=raw)
        require(not session.pressed, "the focused talk button stayed held")
    la.stop()
    for device in devices[0].devices:
        device.user_data.delete()
    print("PASS window and LVGL keyboard order")


def glyphs(obj):
    if obj.check_type(lv.label_class):
        font = obj.get_style_text_font(lv.PART.MAIN)
        dsc = lv.font_glyph_dsc_t()
        for char in obj.get_text():
            if char != "\n":
                require(font.get_glyph_dsc_fmt_txt(dsc, ord(char), 0),
                        "font has no glyph for %r in %r" % (char, obj.get_text()))
    for i in range(obj.get_child_count()):
        glyphs(obj.get_child(i))


def doorbell_release():
    mode = os.getenv("LINK_MODE")
    setup(mode, os.getenv("LINK_SIDE") or None)
    la.request("link", at=mode)
    multimer.sleep_ms(10)
    session = la.scope.step.__self__
    session.link._heard = multimer.ticks_ms()
    session.link.request_floor = lambda: True
    session.link.send_audio = lambda *args: None
    idle = session.info.get_text()
    session.talk.send_event(lv.EVENT.PRESSED, None)
    session.button(multimer.ticks_ms())
    require(session.info.get_text() == "Talking...", "press didn't show Talking...")
    session.talk.send_event(lv.EVENT.RELEASED, None)
    session.button(multimer.ticks_ms())
    require(session.info.get_text() == idle,
            "release left %r instead of %r" % (session.info.get_text(), idle))
    la.stop()
    print("PASS doorbell release")


def video_answer():
    setup("video_doorbell", "inside")
    la.request("link", at="video_doorbell")
    multimer.sleep_ms(10)
    session = la.scope.step.__self__
    session.link._heard = multimer.ticks_ms()
    session.link.request_floor = lambda: True
    session.link.send_audio = lambda *args: None
    pictures = session.video
    calls = []
    session.intercom.service = lambda: calls.append("audio")
    pictures.screen.show = lambda jpeg: calls.append("picture")

    class Frame:
        payload = JPEG

    pictures.video.receive = lambda: Frame()
    session.talk.send_event(lv.EVENT.PRESSED, None)
    session.move_media()
    require(calls == ["audio", "picture", "audio"], "the mic waited through the redraw")
    calls.clear()
    pictures.video.receive = lambda: None
    session.move_media()
    require(calls == ["audio"], "an empty inbox triggered an extra mic read")
    calls.clear()
    session.talk.send_event(lv.EVENT.RELEASED, None)
    pictures.video.receive = lambda: Frame()
    session.move_media()
    require(calls == ["audio", "picture"], "a picture triggered a mic read after release")
    la.stop()
    print("PASS video doorbell answer")


def mode_glyphs():
    setup("walkie_talkie", None)
    la.request("link", at="walkie_talkie")
    multimer.sleep_ms(10)
    scope = la.scope
    session = scope.step.__self__
    session.link._heard = multimer.ticks_ms()
    session.intercom.press = lambda: True
    session.push_to_talk(True)
    glyphs(scope.root)
    session.intercom.stats["spurts"] += 1
    session.show_sound(multimer.ticks_ms())
    glyphs(scope.root)
    la.stop()
    setup("videophone", None)
    la.request("link", at="videophone")
    multimer.sleep_ms(10)
    scope = la.scope
    scope.step.__self__.video.report(5000)
    glyphs(scope.root)
    la.stop()
    print("PASS talk and video label glyphs")


def picker_layout():
    # As on the board, new buttons join the default group before Link takes them.
    lv.group_create().set_default()
    la.switch("link")
    for _ in range(20):
        _headless.advance(20)  # let any scroll animation finish
    _headless.refresh()
    scope = la.scope
    title, home = lv.area_t(), lv.area_t()
    scope.header.get_coords(title)
    (la.shell.home_button or scope.bar.home).get_click_area(home)
    for name in ("Walkie-talkie", "Hands free"):
        button = find_label(scope.root, name).get_parent()
        rows = button.get_parent()
        row, view = lv.area_t(), lv.area_t()
        button.get_coords(row)
        rows.get_coords(view)
        print("%dx%d %s %d..%d, list %d..%d, title ends %d, Home ends %d, scroll %d" %
              (W, H, name, row.y1, row.y2, view.y1, view.y2, title.y2, home.y2, rows.get_scroll_y()))
        require(row.y1 > max(title.y2, home.y2), name + " must be below the title and Home")
        require(view.y1 <= row.y1 <= row.y2 <= view.y2, name + " is clipped on open")
    la.stop()
    print("PASS Link picker at %dx%d" % (W, H))


def visible_notice():
    from io import BytesIO

    from PIL import Image

    def no_device(*args, **kwargs):
        raise OSError("Device unavailable")

    boarddev.pcm_in = no_device
    medialink.FileCamera = no_device
    setup("videophone", None)
    la.request("link", at="videophone")
    multimer.sleep_ms(10)
    scope = la.scope
    session = scope.step.__self__
    scope.root.update_layout()
    notice = session.notice
    label = lv.area_t()
    parent = lv.area_t()
    notice.get_coords(label)
    notice.get_parent().get_coords(parent)
    require("No microphone" in notice.get_text() and "No camera" in notice.get_text(),
            "the device errors didn't reach the notice")
    require(parent.y1 <= label.y1 <= label.y2 <= parent.y2,
            "the notice is clipped without scrolling")
    if W == H:
        require(all((x - W // 2) ** 2 + (y - H // 2) ** 2 < (W // 2) ** 2
                    for x in (label.x1, label.x2) for y in (label.y1, label.y2)),
                "the notice runs off the round screen")
    shot("videophone-note")
    _headless.refresh()
    screen = session.video.screen
    if screen is not None:
        x, y, w, h = screen.rect
        require(y + h <= label.y1 or x + w <= label.x1 or x > label.x2,
                "direct video can draw over the notice")
        before = bytes(framebuffer[label.y1 * W * 2:(label.y2 + 1) * W * 2])
        picture = Image.open(BytesIO(JPEG))
        picture.thumbnail((w, h))
        jpeg = BytesIO()
        picture.save(jpeg, format="JPEG")
        require(screen.show(jpeg.getvalue()) is not None, "the direct display did not draw a picture")
        require(before == framebuffer[label.y1 * W * 2:(label.y2 + 1) * W * 2],
                "a picture overwrote the notice")
    la.stop()
    print("PASS device notice at %dx%d" % (W, H))


if CHECK:
    globals()[CHECK]()
elif WIRE:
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
