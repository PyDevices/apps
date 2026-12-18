# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The second screen: a TV or other receiver that keeps showing, whatever app is open.

Turn it on in Settings, on its Second screen page, and choose the receiver
under Cast to. From then on the cast belongs to the device, not to an app:
going Home or opening another app leaves it running. It has three modes:

- **Mirror** (the default): the TV shows the board's screen as it is, scaled
  up to fill it.
- **Cast only**: each app opens on the TV, laid out at the TV's size, and the
  board's screen keeps a small card with what's casting, Stop and the TV's
  volume. Home and Settings stay on the board, as does any app whose
  ``app.json`` says ``"second_screen": false``. While the board is Home,
  the TV shows the page chosen under "At Home, the TV shows": the clock,
  the photos the Camera app took, the camera live (on a board with one) or
  what the board is. With another app on the board, it shows the clock.
- **Split**: each app opens on the TV as in Cast only, and the board's screen
  becomes its controller (`applibs.ui.split`): a trackpad for a pointer on the
  TV, and the keyboard when a text field there has the focus.

Sending to a TV needs an ESP32-P4: its encoder makes the stream
(``castio``). The receivers are castdisplay's ``cast.target`` endpoints: a
Roku, a Windows PC's Wireless Display app, a DLNA TV, or the board's own HLS
and RTSP streams for VLC. The board finds them itself (`applibs.app.receivers`):
Settings looks while its Second screen page is open, and the service looks
again for the one chosen when it starts. Mirror to a browser is a
``cast.target`` of its own, and works on any board with a frame in memory.

A display wired to the device is a ``cast.target`` too, listed while the
service is on: on a computer, a second window ("A window on this
computer"), and on a board, the panel its ``board_config`` names as
``second_display``. Cast only and Split work on it with no stream; Mirror
doesn't, since there's nothing to send.

    from applibs.app import services

    screen = services.get("secondscreen")   # None while it's off
    if screen is not None and screen.display is not None:
        ...                                 # Cast only or Split: the TV's LVGL display
"""

import sys

import endpointkit
import lvgl as lv
from endpointkit import Provider

from . import services
from .scope import mem_free
from applibs.ui.theme import DARK

#: The TV's picture in Cast only, in pixels.
WIDTH, HEIGHT = 1280, 720
#: Frames a second the stream carries at most.
FPS = 20
#: The stream's bits a second.
BITRATE = 2_000_000
#: The kind it follows: what's chosen under Cast to.
KIND = "cast.target"
#: The modes, as kept in its settings.
MIRROR, CAST, SPLIT = "mirror", "cast", "split"
#: What Settings calls the modes.
MODES = ((MIRROR, "Mirror"), (CAST, "Cast only"), (SPLIT, "Split"))
#: The ``type`` in the caps of a display wired to the device.
WIRED = "display"
#: How often the TV's home screen reads the clock, and a still picture is
#: sent again, in milliseconds.
CLOCK_MS = 1000
BACKGROUND = DARK["BG"]
#: How long a display stopped under an app outlives the app, in milliseconds.
LEFT_MS = 10
#: What the TV can show while the board is Home, as kept in its settings.
CLOCK, PHOTOS, CAMERA, ABOUT = "clock", "photos", "camera", "about"


def _name():
    try:
        import boarddev

        return boarddev.name()
    except (ImportError, AttributeError, OSError):
        return "PyDevices"


def _panel():
    """The board's own display (``board_config.display_drv``), or None."""
    bc = sys.modules.get("board_config")
    if bc is None:
        try:
            import board_config as bc
        except ImportError:
            return None
    return getattr(bc, "display_drv", None)


def _font(*sizes):
    for size in sizes:
        f = getattr(lv, "font_montserrat_%d" % size, None)
        if f is not None:
            return f
    return lv.font_get_default()


def _has_camera():
    try:
        import cameraio  # noqa: F401
    except ImportError:
        return False
    return True


def home_pages():
    """What the TV can show while the board is Home, here: ``(value,
    label)`` pairs, the camera only where there's a camera interface."""
    pages = [(CLOCK, "Clock"), (PHOTOS, "Photos")]
    if _has_camera():
        pages.append((CAMERA, "Camera"))
    pages.append((ABOUT, "About"))
    return tuple(pages)


def _can_stream():
    try:
        import castio  # noqa: F401
    except ImportError:
        return False
    return True


def _desktop():
    if sys.platform not in ("linux", "win32", "darwin"):
        return False
    try:
        from displaydev.auto import host_kind
    except ImportError:
        return False
    return host_kind() == "desktop"


def _second_panel():
    """The panel ``board_config.second_display`` names, or None."""
    bc = sys.modules.get("board_config")
    if bc is None:
        try:
            import board_config as bc
        except ImportError:
            return None
    return getattr(bc, "second_display", None)


class Wired(Provider):
    """The displays wired to the device, as ``cast.target`` endpoints: a
    second window on a computer, the board's ``second_display`` on a board.
    The second screen service registers it while it runs."""

    def __init__(self):
        Provider.__init__(self, KIND, "wired")

    def scan(self):
        if _second_panel() is not None:
            return [self.endpoint("panel", "The second display", caps={"type": WIRED})]
        if _desktop():
            return [self.endpoint("window", "A window on this computer", caps={"type": WIRED})]
        return []


_wired = {}  # local id -> {"disp", "home", "idle", "clock", "date"}: a wired display lives as long as the program


def _wired_display(local_id):
    """The LVGL display for the wired endpoint *local_id*, made the first time."""
    if local_id in _wired:
        return _wired[local_id]
    from appdev import lvgl
    lvgl.start()

    panel = _second_panel()
    if panel is None:
        from displaydev.auto import AutoDisplay

        panel = AutoDisplay(width=WIDTH, height=HEIGHT, scale=1.0, title="Second screen", quiet=True)
    drv = lvgl.attach(panel)
    entry = {"disp": drv.lv_display, "home": None, "idle": None, "clock": None, "date": None}
    _wired[local_id] = entry
    return entry


def _bind_input(disp, sink):
    """Give the cast's LVGL display the laptop's pointer and keys, where the
    sink hears them (a Miracast `CastDisplay`): a touch where the cursor or a
    finger is, and a keyboard for the app on the TV. Returns what to hand to
    `_unbind` when the cast closes."""
    if not hasattr(sink, "touch_read"):
        return ()
    from appdev import Keyboard, Touch, lvgl

    devices = [Touch(sink.touch_read, display=sink), Keyboard(read=sink.uibc.key_events)]
    lvgl.create_devices(devices, disp)
    sink.uibc.draw_on(disp)
    return devices


def _unbind(dev):
    indev = getattr(dev, "user_data", None)
    if indev is not None:
        indev.delete()
        dev.user_data = None


def _drop(d, area, px):
    d.flush_ready()


def _delete(disp):
    try:
        disp.delete()  # and its screens
    except Exception as exc:  # noqa: BLE001
        print("applibs.app.secondscreen: display delete:", exc)


class SecondScreen(services.Service):
    """The second screen service. `services` makes and starts it; the Shell,
    Home and Settings take it with ``services.get("secondscreen")``.

    What they read:

    - `mode`: ``"mirror"``, ``"cast"`` (Cast only) or ``"split"``;
    - `target`: the ``cast.target`` endpoint it sends to, or None;
    - `display`: in Cast only and Split, the TV's LVGL display, else None;
    - `home`: the TV's own screen on that display, shown while no app is
      on it;
    - `status`: why nothing is showing ("Choose a receiver under Cast to"),
      or "";
    - `held`: the heap the stream it sends took as it opened, in bytes.
    - `coming`: whether a receiver is chosen that nothing has found yet.

    What it hears, through `listen`: ``("target", endpoint)`` when it starts
    or stops sending, and ``("status", text)``.
    """

    name = "secondscreen"
    title = "Second screen"
    page = "Second screen"
    defaults = {"on": False, "mode": MIRROR, "home": CLOCK}
    about = "A TV, receiver or second display keeps showing as you go Home and open apps. Choose it under Cast to."
    options = ()
    choices = (("mode", "What the TV shows", MODES), ("home", "At Home, the TV shows", home_pages()))

    @classmethod
    def available(cls):
        return _can_stream() or _second_panel() is not None or _desktop()

    def __init__(self, app, settings):
        services.Service.__init__(self, app, settings)
        self.target = None
        self.sink = None  # what sends: a mirror, or the display of its own
        self.display = None
        self._inputs = ()  # the laptop's pointer and keys on the cast display
        self.home = None
        self.status = ""
        self._board = None
        self._clock = None
        self._date = None
        self._sub = None
        self._left = None  # a display stopped while an app was on it
        self._provider = None
        self._wired = None  # the wired display's entry while it's the target
        self._search = None

    @property
    def mode(self):
        mode = self.settings.get("mode")
        return mode if mode in (CAST, SPLIT) else MIRROR

    @property
    def coming(self):
        """Whether the TV is chosen but not reached yet: in Cast only or
        Split, a receiver is chosen under Cast to and nothing has found it
        so far, as at boot while Wi-Fi comes up. False once it's sending,
        once what's chosen is found and couldn't be opened (`status` says
        why) or isn't one it sends to, and where there's no encoder: a
        wired display is listed as soon as the service starts."""
        if self.mode == MIRROR or self.display is not None or not _can_stream():
            return False
        reg = endpointkit.registry
        chosen = reg.selection(KIND)
        if not chosen:
            return False
        found = [ep.id for ep in reg.endpoints(KIND)]
        return not [i for i in chosen if i in found]

    @property
    def home_page(self):
        """What the TV shows while the board is Home: ``"clock"``,
        ``"photos"``, ``"camera"`` or ``"about"``."""
        page = self.settings.get("home")
        return page if page in [p[0] for p in home_pages()] else CLOCK

    # -- the service ------------------------------------------------------------

    def start(self):
        services.Service.start(self)
        self._board = lv.display_get_default()
        self._sub = endpointkit.registry.subscribe(KIND, self._moved)
        if self._provider is None and Wired().scan():
            self._provider = endpointkit.registry.register(Wired())
        self.every(CLOCK_MS, self._tick)
        self._follow()
        self._look()

    def stop(self):
        if self._search is not None:
            self._search.close()
            self._search = None
        if self._sub is not None:
            endpointkit.registry.unsubscribe(self._sub)
            self._sub = None
        self._close()
        if self._provider is not None:
            endpointkit.registry.unregister(self._provider)
            self._provider = None
        services.Service.stop(self)

    def changed(self, key, value):
        if key == "mode":
            self._close()
            self._follow()
        elif key == "home":
            self.tell("home", self.home_page)

    def _look(self):
        # The receiver chosen before is listed only once it's found again:
        # ask it at its address, and browse for the rest. No subnet sweep
        # here: Settings runs that while someone is choosing.
        if not _can_stream():
            return
        from . import receivers

        hosts = receivers.chosen_hosts(endpointkit.registry, KIND)

        def done():
            self._search = None

        self._search = receivers.Search(receivers.add, self.every, hosts=hosts, sweep=False, done=done)

    def _moved(self, event, kind):
        if event in (endpointkit.SELECTION, endpointkit.ENDPOINTS):
            self._follow()

    def _follow(self):
        # Send to what's chosen under Cast to; one this can't send to (the
        # browser mirror, which runs itself) leaves the second screen idle.
        reg = endpointkit.registry
        if self.target is not None and self.target.id in reg.selection(KIND):
            # Still chosen, even if its finder has stopped listing it
            # (Settings looks for DLNA renderers only while its Second
            # screen page is open).
            return
        chosen = [ep for ep in reg.selected(KIND) if self.sends_to(ep)]
        ep = chosen[0] if chosen else None
        self._close()
        if ep is None:
            self._say("Choose a receiver under Cast to")
            return
        # A stream takes its frames and its encoder as it opens, megabytes
        # it keeps until it stops: say so, for the launcher's heap check. A
        # wired display lasts as long as the program, so it isn't counted.
        before = None if ep.caps.get("type") == WIRED else mem_free()
        try:
            self._open(ep)
        except Exception as exc:  # noqa: BLE001 - say why; it stays idle
            self._close()
            self._say("Couldn't cast to %s: %s" % (ep.label, exc))
            return
        if before is not None:
            self.held = max(0, before - mem_free())
        self.target = ep
        self._say("")
        self.tell("target", ep)

    @staticmethod
    def sends_to(ep):
        """Whether the second screen shows on the ``cast.target`` *ep*: a
        wired display, or a receiver castdisplay streams to where there's
        an encoder."""
        kind = ep.caps.get("type")
        if kind == WIRED:
            return True
        if not _can_stream():
            return False
        from castdisplay import endpoints

        return kind in endpoints.SENDS

    def _say(self, text):
        if text != self.status:
            self.status = text
            self.tell("status", text)

    # -- sending ----------------------------------------------------------------

    def _open(self, ep):
        if ep.caps.get("type") == WIRED:
            if self.mode == MIRROR:
                raise ValueError("Mirror needs a receiver that takes a stream; choose Cast only or Split")
            self._open_wired(_wired_display(ep.local_id))
            return
        from castdisplay import endpoints

        if self.mode == MIRROR:
            panel = _panel()
            if panel is None or not hasattr(panel, "framebuffers"):
                raise ValueError("this board's screen keeps no frame to mirror")
            self.sink = endpoints.open_mirror(ep.caps, panel, name=_name())
            return
        self.sink = endpoints.open_cast(ep.caps, WIDTH, HEIGHT, name=_name(), fps=FPS, bitrate=BITRATE)
        self._make_display(self.sink)

    def _close(self):
        was = self.target
        self.target = None
        self.held = 0
        disp, self.display = self.display, None
        inputs, self._inputs = self._inputs, ()
        for dev in inputs:
            _unbind(dev)
        if inputs and self.sink is not None:
            self.sink.uibc.detach()
        wired, self._wired = self._wired, None
        if wired is not None:
            self.home = None
            self._clock = self._date = None
            if self._app_on_wired(wired):
                self._left = wired
            else:
                self._idle(wired)
            disp = None
        if disp is not None:
            # Asked before home is forgotten: with no home, any screen counts
            # as an app's, and a display parked for a close that never comes
            # keeps its frame for good.
            app_on = self._app_on(disp)
            self.home = None
            self._clock = self._date = None
            if app_on:
                # An app's screens are on it until the Shell closes the app,
                # which `show_home` hears: it goes then, not under the app.
                disp.set_flush_cb(_drop)
                self._left = disp
            else:
                _delete(disp)
        sink, self.sink = self.sink, None
        if sink is not None:
            try:
                sink.close()
            except Exception as exc:  # noqa: BLE001
                print("applibs.app.secondscreen: close:", exc)
        if was is not None:
            self.tell("target", None)

    def _app_on_wired(self, wired):
        try:
            active = wired["disp"].get_screen_active()
        except Exception:  # noqa: BLE001
            return False
        return active is not None and active != wired["home"] and active != wired["idle"]

    @staticmethod
    def _idle(wired):
        # A wired display stays: nothing's on it but a dark screen.
        lv.screen_load(wired["idle"])

    def _app_on(self, disp):
        home = self.home
        try:
            active = disp.get_screen_active()
        except Exception:  # noqa: BLE001 - nothing on it
            return False
        return active is not None and (home is None or active != home)

    def stop_casting(self):
        """Stop sending, as Stop on the board's card does: nothing is chosen
        under Cast to any more. The service stays on, for the next choice."""
        endpointkit.registry.select(KIND, None)

    def stats(self):
        """The stream's counters, or {} while nothing is sending."""
        try:
            return self.sink.stats() if self.sink is not None else {}
        except Exception:  # noqa: BLE001 - it closed under us
            return {}

    # -- Cast only: the TV's display -------------------------------------------

    def _make_display(self, sink):
        disp = lv.display_create(WIDTH, HEIGHT)
        disp.set_color_format(lv.COLOR_FORMAT.RGB565)
        buf = sink._buf
        disp.set_buffers(buf, None, len(buf), lv.DISPLAY_RENDER_MODE.DIRECT)

        def flush(d, area, px):
            if d.flush_is_last():
                sink.show()
            d.flush_ready()

        disp.set_flush_cb(flush)
        self.display = disp
        self._inputs = _bind_input(disp, sink)
        from . import shell

        board = lv.display_get_default()
        disp.set_default()
        try:
            shell.theme(disp)
            self.home = self._make_home()
            lv.screen_load(self.home)
        finally:
            board.set_default()
        self._tick()

    def _open_wired(self, wired):
        disp = wired["disp"]
        if wired["home"] is None:
            from . import shell

            board = lv.display_get_default()
            disp.set_default()
            try:
                shell.theme(disp)
                wired["idle"] = lv.screen_active()
                wired["idle"].set_style_bg_color(lv.color_hex(0), 0)
                wired["home"] = self._make_home()
                wired["clock"], wired["date"] = self._clock, self._date
            finally:
                board.set_default()
        self.home = wired["home"]
        self._clock, self._date = wired["clock"], wired["date"]
        self._wired = wired
        self.display = disp
        lv.screen_load(self.home)
        self._tick()

    def _make_home(self):
        # What the TV shows while no app is on it: the board's name and the time.
        scr = lv.obj(None)
        scr.set_style_bg_color(lv.color_hex(BACKGROUND), 0)
        scr.remove_flag(lv.obj.FLAG.SCROLLABLE)
        big = _font(48, 40, 36, 32, 28)
        title = lv.label(scr)
        title.set_text(_name())
        title.set_style_text_font(big, 0)
        title.set_style_text_color(lv.color_hex(0x26A69A), 0)
        title.align(lv.ALIGN.TOP_LEFT, 80, 60)
        self._clock = lv.label(scr)
        self._clock.set_style_text_font(big, 0)
        self._clock.set_style_text_color(lv.color_hex(0xFFFFFF), 0)
        self._clock.set_style_transform_scale(640, 0)
        self._clock.align(lv.ALIGN.CENTER, 0, -20)
        self._date = lv.label(scr)
        self._date.set_style_text_font(_font(28, 26, 24, 22), 0)
        self._date.set_style_text_color(lv.color_hex(0xB0B8C8), 0)
        self._date.align(lv.ALIGN.BOTTOM_MID, 0, -90)
        return scr

    def _tick(self, _t=None):
        if self.display is not None and self.sink is not None:
            # A frame goes out only when LVGL redraws, and a still screen
            # doesn't: send it again, so a receiver that joins late, or
            # missed a frame, has the picture within a second.
            try:
                self.sink.show()
            except Exception as exc:  # noqa: BLE001 - the stream closed under us
                print("applibs.app.secondscreen: show:", exc)
        if self._clock is None:
            return
        from . import clock

        t = clock.local_time()
        self._clock.set_text(clock.clock_text(t[3], t[4]))
        days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        months = ("January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December")  # fmt: skip
        self._date.set_text("%s, %s %d" % (days[t[6]], months[t[1] - 1], t[2]))

    def show_home(self):
        """Show the TV's own screen, before an app's screens on the TV go.
        The Shell calls it as that app closes."""
        if self.home is not None:
            lv.screen_load(self.home)
        left, self._left = self._left, None
        if isinstance(left, dict):
            # A wired display stays, with nothing on it.
            self._idle(left)
        elif left is not None:
            # After the app's scope has deleted its screens.
            self.after(LEFT_MS, lambda t: _delete(left))

    def board(self):
        """The board's own LVGL display."""
        return self._board

    # -- the board's card -------------------------------------------------------

    def card(self, parent, title, on_stop):
        """The board's card in Cast only, on *parent*: what's casting, Stop,
        and a Roku's volume. *on_stop* is called on Stop."""
        box = lv.obj(parent)
        box.set_size(lv.pct(100), lv.SIZE_CONTENT)
        box.center()  # clear of a Home button in the corner
        box.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        box.set_style_pad_all(16, 0)
        box.set_style_pad_row(12, 0)
        box.set_style_bg_color(lv.color_hex(0x121826), 0)
        what = lv.label(box)
        what.set_width(lv.pct(100))
        what.set_long_mode(lv.label.LONG_MODE.WRAP)
        where = self.target.label if self.target is not None else "the second screen"
        what.set_text("%s is on %s" % (title, where))
        row = lv.obj(box)
        row.remove_style_all()
        row.set_size(lv.pct(100), lv.SIZE_CONTENT)
        row.set_flex_flow(lv.FLEX_FLOW.ROW)
        row.set_style_pad_column(12, 0)

        def button(text, cb, color=None):
            b = lv.button(row)
            b.set_height(64)
            if color is not None:
                b.set_style_bg_color(color, 0)
            lbl = lv.label(b)
            lbl.set_text(text)
            lbl.center()
            b.add_event_cb(lambda e: cb(), lv.EVENT.CLICKED, None)
            return b

        button(lv.SYMBOL.STOP + "  Stop", on_stop, lv.palette_main(lv.PALETTE.RED))
        if self.target is not None and self.target.caps.get("type") == "roku":
            button(lv.SYMBOL.VOLUME_MID + " -", lambda: self.volume(-1))
            button(lv.SYMBOL.VOLUME_MAX + " +", lambda: self.volume(1))
        return box

    def volume(self, step):
        """Turn the receiver's volume up (*step* 1) or down (-1): a Roku's own."""
        ep = self.target
        if ep is None or ep.caps.get("type") != "roku":
            return
        from castdisplay.roku_cast import RokuScreen

        tv = RokuScreen(ep.caps["host"], log=lambda *a: None)
        try:
            tv.volume_up() if step > 0 else tv.volume_down()
        except OSError as exc:
            self._say("The TV didn't answer: %s" % exc)
