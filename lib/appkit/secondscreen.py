# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The second screen: a TV or other receiver that keeps showing, whatever app is open.

Turn it on in Settings, on its Second screen page, and choose the receiver
under Cast to. From then on the cast belongs to the device, not to an app:
going Home or opening another app leaves it running. It has two modes:

- **Mirror** (the default): the TV shows the board's screen as it is, scaled
  up to fill it.
- **Cast only**: each app opens on the TV, laid out at the TV's size, and the
  board's screen keeps a small card with what's casting, Stop and the TV's
  volume. Home, Settings and Cast stay on the board, as does any app whose
  ``app.json`` says ``"second_screen": false``; while the board is Home, the TV shows the
  board's name and the time.

It needs an ESP32-P4: its encoder makes the stream (``castif``). The
receivers are castdisplay's ``cast.target`` endpoints: a Roku, a Windows PC's
Wireless Display app, a DLNA TV, or the board's own HLS and RTSP streams for
VLC. Mirror to a browser is a ``cast.target`` of its own, and works on any
board with a frame in memory.

    from appkit import services

    screen = services.get("secondscreen")   # None while it's off
    if screen is not None and screen.display is not None:
        ...                                 # Cast only: the TV's LVGL display
"""

import sys

import endpointkit
import lvgl as lv

from . import services

#: The TV's picture in Cast only, in pixels.
WIDTH, HEIGHT = 1280, 720
#: Frames a second the stream carries at most.
FPS = 20
#: The stream's bits a second.
BITRATE = 2_000_000
#: The kind it follows: what's chosen under Cast to.
KIND = "cast.target"
#: The modes, as kept in its settings.
MIRROR, CAST = "mirror", "cast"
#: What Settings calls the modes.
MODES = ((MIRROR, "Mirror"), (CAST, "Cast only"))
#: How often the TV's home screen reads the clock, and a still picture is
#: sent again, in milliseconds.
CLOCK_MS = 1000
BACKGROUND = 0x0B0E14
#: How long a display stopped under an app outlives the app, in milliseconds.
LEFT_MS = 10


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


def _drop(d, area, px):
    d.flush_ready()


def _delete(disp):
    try:
        disp.delete()  # and its screens
    except Exception as exc:  # noqa: BLE001
        print("appkit.secondscreen: display delete:", exc)


class SecondScreen(services.Service):
    """The second screen service. `services` makes and starts it; the Shell
    and Cast take it with ``services.get("secondscreen")``.

    What they read:

    - `mode`: ``"mirror"`` or ``"cast"`` (Cast only);
    - `target`: the ``cast.target`` endpoint it sends to, or None;
    - `display`: in Cast only, the TV's LVGL display, else None;
    - `home`: the TV's own screen on that display, shown while no app is
      on it;
    - `status`: why nothing is showing ("Choose a receiver under Cast to"),
      or "".

    What it hears, through `listen`: ``("target", endpoint)`` when it starts
    or stops sending, and ``("status", text)``.
    """

    name = "secondscreen"
    title = "Second screen"
    page = "Second screen"
    defaults = {"on": False, "mode": MIRROR}
    about = "A TV or other receiver keeps showing as you go Home and open apps. Choose it under Cast to."
    options = ()
    choices = (("mode", "What the TV shows", MODES),)

    @classmethod
    def available(cls):
        try:
            import castif  # noqa: F401
        except ImportError:
            return False
        return True

    def __init__(self, app, settings):
        services.Service.__init__(self, app, settings)
        self.target = None
        self.sink = None  # what sends: a mirror, or the display of its own
        self.display = None
        self.home = None
        self.status = ""
        self._board = None
        self._clock = None
        self._date = None
        self._sub = None
        self._left = None  # a display stopped while an app was on it

    @property
    def mode(self):
        return CAST if self.settings.get("mode") == CAST else MIRROR

    # -- the service ------------------------------------------------------------

    def start(self):
        services.Service.start(self)
        self._board = lv.display_get_default()
        self._sub = endpointkit.registry.subscribe(KIND, self._moved)
        self.every(CLOCK_MS, self._tick)
        self._follow()

    def stop(self):
        if self._sub is not None:
            endpointkit.registry.unsubscribe(self._sub)
            self._sub = None
        self._close()
        services.Service.stop(self)

    def changed(self, key, value):
        if key == "mode":
            self._close()
            self._follow()

    def _moved(self, event, kind):
        if event in (endpointkit.SELECTION, endpointkit.ENDPOINTS):
            self._follow()

    def _follow(self):
        # Send to what's chosen under Cast to; one this can't send to (the
        # browser mirror, which runs itself) leaves the second screen idle.
        reg = endpointkit.registry
        if self.target is not None and self.target.id in reg.selection(KIND):
            # Still chosen, even if its finder has stopped listing it (Cast
            # looks for DLNA renderers only while it's open).
            return
        chosen = [ep for ep in reg.selected(KIND) if self.sends_to(ep)]
        ep = chosen[0] if chosen else None
        self._close()
        if ep is None:
            self._say("Choose a receiver under Cast to")
            return
        try:
            self._open(ep)
        except Exception as exc:  # noqa: BLE001 - say why; it stays idle
            self._close()
            self._say("Couldn't cast to %s: %s" % (ep.label, exc))
            return
        self.target = ep
        self._say("")
        self.tell("target", ep)

    @staticmethod
    def sends_to(ep):
        """Whether the second screen sends to the ``cast.target`` *ep*."""
        from castdisplay import endpoints

        return ep.caps.get("type") in endpoints.SENDS

    def _say(self, text):
        if text != self.status:
            self.status = text
            self.tell("status", text)

    # -- sending ----------------------------------------------------------------

    def _open(self, ep):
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
        disp, self.display = self.display, None
        if disp is not None:
            self.home = None
            self._clock = self._date = None
            if self._app_on(disp):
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
                print("appkit.secondscreen: close:", exc)
        if was is not None:
            self.tell("target", None)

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
                print("appkit.secondscreen: show:", exc)
        if self._clock is None:
            return
        from . import net

        t = net.local_time()
        self._clock.set_text("%02d:%02d" % (t[3], t[4]))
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
        if left is not None:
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
