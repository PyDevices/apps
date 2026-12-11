# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Shell: what's around an app, and what it hands each app's scope.

This one is the plainest: an app gets the whole screen, and a Home button
sits in the corner when there's a home screen to go back to. With
``bar=True`` (what ``applibs.app.run`` makes) the Shell shows the status bar
(`applibs.ui.bar`) instead, with Home and the app's title on it, and each app
gets the screen below it unless its ``app.json`` says ``"bar": "own"`` or ``"none"``. Those apps,
and every app under the compact cap, keep the corner Home button. On a round
screen (`is_round`) the button is a circle with the Home icon, set in
from the top right along the diagonal so all of it is inside the circle;
elsewhere it's a square. Either way it's glass (`applibs.ui.glass`), so the
app shows through it. A board that
wants a header, its own look or its own buttons subclasses it: override
`Shell.make_root` to give apps a smaller area (with the bar on, inside
`Shell.bar_area`), `Shell.make_home_button` for its own Home button, or
`Shell.prepare` to hand them other services.

On a board, a Shell with the bar draws Home's first frame before the
board's slower connections are registered and its services started: they
take seconds there. `Shell.connect` sets them up at the loop's next turn,
in the order they've always come in, or at once when an app other than
Home starts or the picker opens first.

Every Shell puts the board's look on the display first (`apply_theme`):
LVGL's theme in the device's accent, dark or light as Settings chose
(`applibs.ui.theme`). The apps draw from `applibs.ui.look`'s palette, which follows
it, so they read the same on a desktop as on a board.

Two subclasses come with it. `TouchShell` is the board's: the status bar
with the app's title and status line on it (``scope.header`` and
``scope.status``; under the compact cap, a row of their own below it), and
the board's BOOT button going home through a pin interrupt. `TouchLauncher`
keeps a short history of switches for Info. `DeskShell` is a desk clock's:
each app gets the whole screen, a swipe moves between them, the first comes
back when nobody touches it, and the screen sleeps outside its hours.
"""

import gc
import sys

import lvgl as lv
import multimer
from icons import lvgl as lvicons
from multimer import ticks_diff, ticks_ms

from . import backlight, data, foreground
from .launcher import Launcher
from applibs.ui import glass, hover

#: How far a round screen's Home button keeps in from the circle's edge, in pixels.
ROUND_MARGIN = 4
#: A screen whose longer side is shorter than this, in pixels, is small (`is_small`).
SMALL = 320
#: How long Stop on the second screen's card waits for Home, in milliseconds.
STOP_MS = 300
#: The longest an app started at boot waits for the second screen to be
#: reached before it opens on the board (`Shell.wait_for`), in milliseconds.
TV_WAIT_MS = 20000
#: Whether a Shell with the bar draws its first frame before it registers
#: the device's connections and starts its services (`Shell.connect`): on a
#: board, where they take seconds. A browser page runs no loop for them to
#: wait for, and a desktop has them in a moment.
DEFER = sys.platform not in ("linux", "win32", "darwin", "webassembly", "emscripten")
#: The screen's colour under every app (`apply_theme`).
BACKGROUND = 0x0B0E14

_themed = []  # [True] once the theme is on, so a second Shell keeps hover's layer over it
_board = []  # the board's own display, once themed


def _theme_font():
    for size in (20, 18, 16):
        f = getattr(lv, "font_montserrat_%d" % size, None)
        if f is not None:
            return f
    return lv.font_get_default()


def apply_theme():
    """Put the board's look on the default display, once: LVGL's dark theme
    in the device's accent (`applibs.ui.theme`), and its screen colour behind
    every app.

    `Shell` calls it before it makes anything, so a program that builds its
    own Shell needs nothing more. A later call does nothing: setting the
    theme again would drop the hover style `Shell` layers over it.
    """
    disp = lv.display_get_default()
    if _themed or disp is None:
        return
    theme(disp)
    _board.append(disp)
    _themed.append(True)
    from applibs.ui import theme as looks

    looks.on_change(_retheme)


def _retheme():
    # Settings changed the accent or the mode: the next thing drawn has it.
    for disp in _board[:1]:
        theme(disp)
    ui = sys.modules.get("applibs.ui.look")
    if ui is not None:
        ui.refresh()


def theme(disp):
    """Put the board's look on *disp*, such as a second screen's display,
    and the screen colour on its active screen: the device's accent, dark
    or light (`applibs.ui.theme`). `apply_theme` does this once for the board's
    own display, and again for it when Settings changes the look."""
    from applibs.ui import theme as looks

    try:
        disp.set_theme(lv.theme_default_init(disp, lv.color_hex(looks.accent_rgb()), lv.palette_main(lv.PALETTE.AMBER),
                                             not looks.light(), _theme_font()))
    except AttributeError:
        pass
    disp.get_screen_active().set_style_bg_color(lv.color_hex(looks.screen()), 0)
    # A pointer moves on a second screen too (Split's trackpad, a mouse).
    hover.apply(disp)


def same_display(a, b):
    """Whether *a* and *b* are the same LVGL display. Two wrappers of one
    display aren't equal on every port; its system layer is."""
    if a is None or b is None:
        return a is b
    return a.get_layer_sys() == b.get_layer_sys()


def board_display():
    """The board's own LVGL display: the one `apply_theme` themed. While an
    app builds on a second screen, that one is the default instead."""
    return _board[0] if _board else lv.display_get_default()


def layer_top():
    """The board's own top layer, for what's always on the board's screen
    (the keyboard, the picker), wherever the running app is."""
    return board_display().get_layer_top()


def is_round():
    """Whether the default display is a round panel.

    The board's display driver says so with a ``round`` attribute; without
    one, a GC9A01 is taken to be round, since the controller is made for
    round panels. A screen that isn't square never is. It only looks at a
    ``board_config`` something has already imported, so it imports nothing.
    """
    disp = lv.display_get_default()
    if disp is None or disp.get_horizontal_resolution() != disp.get_vertical_resolution():
        return False
    board = sys.modules.get("board_config")
    drv = getattr(board, "display_drv", None)
    if drv is None:
        return False
    r = getattr(drv, "round", None)
    if r is None:
        r = type(drv).__name__.upper().startswith("GC9A01")
    return bool(r)


def is_small():
    """Whether the default display is too small for a grid of app tiles: its
    longer side is under `SMALL` pixels, as on a 240 by 240 watch. A 320 by
    170 strip is not small; one with no display isn't either."""
    disp = lv.display_get_default()
    if disp is None:
        return False
    return max(disp.get_horizontal_resolution(), disp.get_vertical_resolution()) < SMALL


def fits_home():
    """Whether Home's grid of tiles suits the default display: at least 320
    pixels wide and 240 tall, and not round. A narrower or shorter screen, a
    240 by 320 portrait one included, is for Watch instead. With no display
    it does."""
    disp = lv.display_get_default()
    if disp is None:
        return True
    w, h = disp.get_horizontal_resolution(), disp.get_vertical_resolution()
    return w >= 320 and h >= 240 and not is_round()


def round_corner(size, d, margin=ROUND_MARGIN):
    """Where a *d*-pixel circle goes at the top right of a round screen
    *size* pixels across: ``(x, y)`` of its top left, on the diagonal, as
    far out as it can go and stay *margin* pixels inside the edge."""
    r = size // 2
    off = int((r - margin - d / 2) * 0.7071)  # along the diagonal, cos 45
    return r + off - d // 2, r - off - d // 2


def _allocated():
    """Bytes allocated on the GC heap after a collection, or 0 where it can't be read."""
    fn = getattr(gc, "mem_alloc", None)
    if fn is None:
        return 0
    gc.collect()
    return fn()


def _connect(shell):
    shell.connect()


class Shell:
    """*data_root* moves every app's ``data_dir``, and the launcher's
    restart file, for the whole program (see ``applibs.app.data``)."""

    def __init__(self, launcher, *, data_root=None, bar=False):
        self.launcher = launcher
        self.home_button = None
        self.picker = None
        self.quick = None   # quick settings, made when the bar first opens them
        #: The status bar (`applibs.ui.bar.Bar`), or None without one.
        self.bar = None
        self._scope = None   # the app the bar's room was last given to
        self._area = None    # the area below the bar that app was given
        if data_root is not None:
            data.set_root(data_root)
        apply_theme()
        hover.apply()
        backlight.apply()  # the level Settings saved, where the board can dim
        # Made before any app starts, so no app's close() deletes them.
        if bar:
            self.bar = self.make_bar()
            self.bar._on_change = self._bar_moved
        elif launcher.home is not None:
            self.home_button = self.make_home_button()
        #: True once keyboards and mice on the board's USB host port or over
        #: Bluetooth can type and point (`make_inputs`).
        self.inputs = False
        app = getattr(launcher, "app", None)
        if app is not None and hasattr(app, "on_device"):
            app.on_device(self._device_changed)
        #: The services that were on when the shell started
        #: (`applibs.app.services`): the names `start_services` started.
        self.services = []
        self._connected = False
        self._after = []  # what waits for `connect` to finish; None once it has
        from . import connections

        if self.bar is not None and connections.pending():
            # Made after the launcher's own timers, so it runs ahead of the
            # display's refresh: the frame is drawn here, not after `connect`.
            lv.timer_create(self._first_frame, 0, None)
        else:
            self.connect()

    def make_bar(self):
        """The status bar, made once when the shell is, with Home on it when
        there's a home screen. Override it for items or a look of your own."""
        from . import connections, services
        from applibs.ui.bar import Bar

        # First, so a board lists its own synth ahead of its links under MIDI out.
        app = getattr(self.launcher, "app", None)
        if app is not None:
            services.boot(app, names=("synth",))
        if DEFER:
            connections.start()  # the rest at the first frame (`connect`)
        else:
            connections.register()
        connections.name_page(self.page_name)
        launcher = self.launcher
        on_home = None
        if launcher.home is not None:
            on_home = lambda: launcher.request(launcher.home)  # noqa: E731
        from applibs.ui import quick

        return Bar(on_home=on_home, on_picker=self.open_picker, on_ringing=self.open_ringing,
                   on_quick=self.open_quick, has_quick=quick.available)

    def open_ringing(self):
        """What the bar's ringing item does when tapped: bring back a ringing
        alarm's card (`applibs.time.alarms`), or open Bluetooth Receiver, where a
        ringing call is answered."""
        from . import services

        alarms = services.get("alarms")
        if alarms is not None and alarms.ringing() is not None:
            alarms.show_card()
            return
        launcher = self.launcher
        if "btreceiver" in getattr(launcher, "names", ()):
            launcher.request("btreceiver")

    def page_name(self):
        """What the page's other tabs call this one: the running app's title,
        or "Home"."""
        launcher = self.launcher
        name = getattr(launcher, "current", None)
        if name is None or name == launcher.home:
            return "Home"
        return getattr(launcher, "info", {}).get(name, {}).get("title", name)

    def start_services(self):
        """Start what the device keeps running for every app, such as the
        Bluetooth speaker, where its setting is on (`applibs.app.services`), on
        the launcher's App, and offer Send over Bluetooth on every file
        where the board can (`applibs.bt.btsend`). Returns the names started."""
        from applibs.bt import btsend
        from . import services

        app = getattr(self.launcher, "app", None)
        if app is None:
            return []
        started = services.boot(app)
        btsend.offer()
        return started

    def connect(self):
        """Set up what the shell's first frame didn't wait for, once: the
        rest of the device's connections and the choices kept for them
        (`applibs.app.connections.register`), then `make_inputs` and
        `start_services`, in that order. Called by the
        shell itself: at the loop's turn after the first frame on a board
        with the bar, before an app other than Home or the picker opens, and
        at once everywhere else. Once the first app has started, the
        launcher's heap baseline then counts what this took
        (`applibs.app.launcher.Launcher.rebase`)."""
        if self._connected:
            return
        self._connected = True
        from . import connections

        rebase = None
        if getattr(self.launcher, "baseline", None) is not None:
            rebase = getattr(self.launcher, "rebase", None)
        before = _allocated() if rebase is not None else None
        if connections.pending():
            connections.register()
        self.inputs = self.make_inputs()
        self.services = self.start_services()
        if before is not None:
            rebase(_allocated() - before)
        after, self._after = self._after, None
        for fn in after:
            fn()

    def when_connected(self, fn):
        """Call *fn* once `connect` has finished: now, if it has. Home looks
        for the second screen this way, since on a board the services start
        after its first frame."""
        if self._after is None:
            fn()
        else:
            self._after.append(fn)

    def _first_frame(self, timer):
        from . import foreground

        if self._connected:
            timer.delete()
            return
        if not foreground.serving():
            return  # still booting: the loop runs `connect`, so wait for it
        lv.refr_now(None)
        timer.delete()
        if not foreground.next_turn(_connect, self):
            self.connect()

    def make_inputs(self):
        """Let keyboards and mice type and point: register the board's USB
        host port (`applibs.app.connections.usb_host`) and the Bluetooth ones
        (`applibs.app.connections.bluetooth_hid`). The ``appdev.App`` reads the
        ones in use, chosen in the picker or, with none chosen, every one
        plugged in; a keyboard types into the focused field and a mouse moves
        a pointer whose left button taps. Returns True when either is there."""
        from . import connections

        usb = connections.usb_host()
        bt = connections.bluetooth_hid()
        return bool(usb or bt)

    def _device_changed(self, device, added):
        # A mouse's pointer outlives the app it was plugged in under, and a
        # keyboard plugged in while an overlay is open types into it.
        if not added:
            return
        if getattr(device, "user_data", None) is None:
            # Its LVGL input isn't made yet: look once it is.
            import multimer

            multimer.after(1, lambda t: self._adopt(device))
            return
        self._adopt(device)

    def _adopt(self, device):
        indev = getattr(device, "user_data", None)
        if indev is None:
            return
        from . import keys, scope

        # Only appdev.lvgl makes these inputs, so it's started by now.
        driver = sys.modules.get("appdev.lvgl")
        pointer = driver.cursor(device) if driver is not None else None
        if pointer is not None and not scope._is_kept(pointer):
            scope.keep(pointer)
        if indev.get_type() in (lv.INDEV_TYPE.KEYPAD, lv.INDEV_TYPE.ENCODER):
            keys.adopt(indev)

    def bar_mode(self, scope):
        """What the app's ``app.json`` asks for: ``"shell"`` (the default),
        ``"own"`` or ``"none"``."""
        info = getattr(self.launcher, "info", {}).get(scope.name) or {}
        mode = info.get("bar", "shell")
        if mode not in ("shell", "own", "none"):
            raise ValueError('app %r: "bar" is %r; use "shell", "own" or "none"' % (scope.name, mode))
        return mode

    def make_home_button(self):
        """The Home button, made once when the shell is: an LVGL object that
        switches to the home screen when clicked, or None for no button.

        Override it for a button of your own look. Put it on
        ``lv.layer_top()`` or ``lv.layer_sys()``, so it shows over every
        app's screen; `prepare` hides it on the home screen itself.
        """
        launcher = self.launcher
        disp = lv.display_get_default()
        w, h = disp.get_horizontal_resolution(), disp.get_vertical_resolution()
        if is_round():
            # The corner is outside the circle: a round button on the diagonal.
            d = max(36, w // 6)
            b = glass.button(lv.layer_top(), "home", d, lv.RADIUS_CIRCLE)
            b.set_pos(*round_corner(w, d))
        else:
            # A square of glass over the app, which shows through it.
            b = glass.button(lv.layer_top(), "home", glass.side(w, h))
            b.align(lv.ALIGN.TOP_RIGHT, -8, 8)
        b.add_event_cb(lambda e: launcher.request(launcher.home), lv.EVENT.CLICKED, None)
        return b

    def open_picker(self, kind=None, only=None):
        """Open the picker over the running app: the list of groups, or
        *kind*'s page (``"audio.out"``), listing only the providers named in
        *only* when it isn't None. It's made the first time; returns it."""
        if self.picker is None:
            from . import connections
            from applibs.ui.picker import Picker

            self.connect()
            connections.register()
            has = "settings" in self.launcher.names
            self.picker = Picker(settings=self._open_settings if has else None, opens=self.open_for)
        self.picker.open(kind, only)
        return self.picker

    def open_quick(self):
        """Drop quick settings down from the bar (`applibs.ui.quick`), or put
        them away when they're open. They're made the first time; returns
        them."""
        if self.quick is None:
            from applibs.ui.quick import QuickSettings

            has = "settings" in self.launcher.names
            top = self.bar.height if self.bar is not None and not self.bar.compact else 0
            self.quick = QuickSettings(top=top, on_connections=self.open_picker,
                                       on_settings=self._open_settings if has else None)
        self.quick.toggle()
        return self.quick

    def open_for(self, kind, endpoint):
        """Open the app that shows *endpoint*, just chosen under *kind* in
        the picker (`connections.opens`), unless an open app already uses
        what's chosen there. True when an app was asked to open."""
        from . import connections
        from . import scope as scopes

        name = connections.opens(endpoint)
        if name is None or name not in self.launcher.names or scopes.following(kind):
            return False
        self.launcher.request(name)
        return True

    def _open_settings(self):
        self.launcher.request("settings")

    def prepare(self, scope):
        """Fill *scope* before the app's ``main`` runs: its ``root``, ``size``
        and ``rect``. ``worker``, ``data_dir`` and ``store()`` have defaults
        on every scope; a subclass may set others here."""
        if scope.name != self.launcher.home:
            self.connect()  # an app finds its connections and services as Home would
        if self.bar is not None:
            self._scope = None   # no app is told while the bar is set up for this one
            if self.bar_mode(scope) == "shell":
                self.bar.show()
            else:
                self.bar.hide()
            self.bar.set_home(scope.name != self.launcher.home)
            scope.bar = self.bar
            self._title(scope)
        self._area = None
        scope.root = self.make_root(scope)
        tv = self.second_screen(scope)
        room = None
        if tv is not None:
            if tv.mode == "split":
                room = self.split_room(scope, tv, scope.root)
            else:
                self.cast_card(scope, tv, scope.root)
        # Home stays on the board: the button is made, the first time an
        # app has no Home on the bar, before a second screen is the default.
        corner = self._corner_home(scope)
        if corner and self.home_button is None:
            from . import scope as scopes

            self.home_button = self.make_home_button()
            if self.home_button is not None:
                scopes.keep(self.home_button)
        if self.home_button is not None:
            if corner:
                self.home_button.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                self.home_button.add_flag(lv.obj.FLAG.HIDDEN)
        if tv is not None:
            scope.root = self._tv_root(scope, tv)
            if room is not None:
                self.control(scope, tv, room)
        self.measure(scope)
        self._scope = scope

    def built(self, scope):
        """*scope*'s app has built (or failed to): the board's display is
        the default again, if the app built on a second screen, and in Split
        the board's screen shows the app's surface."""
        board = board_display()
        if board is not None and not same_display(lv.display_get_default(), board):
            board.set_default()
        control = getattr(scope, "control", None)
        if control is not None and not scope.closed:
            control.ready()

    # -- the second screen ---------------------------------------------------

    def second_screen(self, scope):
        """The second screen service (`applibs.app.secondscreen`) when *scope*'s
        app opens on it, else None: Cast only is sending, and the app isn't
        Home or one that stays on the board (``"second_screen": false`` in
        its ``app.json``, as Settings has)."""
        if scope.name == self.launcher.home:
            return None
        info = getattr(self.launcher, "info", {}).get(scope.name) or {}
        if info.get("second_screen", True) is False:
            return None
        from . import services

        tv = services.get("secondscreen")
        if tv is None or tv.display is None:
            return None
        return tv

    def wait_for(self, name, go):
        """At boot, hold app *name* back until the second screen it opens on
        is sending, then call *go* to start it. A board that restarts into
        an app comes back before its Wi-Fi does, and the app would otherwise
        build on the board. *go* is called once: when the TV is reached,
        when it can't be (`applibs.app.secondscreen`'s ``status`` says why), or
        after `TV_WAIT_MS`. The board's screen says what it's waiting for.
        Returns False, and calls nothing, when there's nothing to wait for."""
        if name == self.launcher.home:
            return False
        self.connect()  # the second screen is a service
        info = getattr(self.launcher, "info", {}).get(name) or {}
        if info.get("second_screen", True) is False:
            return False
        from . import services

        tv = services.get("secondscreen")
        if tv is None or not tv.coming:
            return False
        import multimer

        user = "boot:" + name
        note = lv.label(lv.screen_active())
        note.set_text("Opening %s on the TV" % (info.get("title") or name,))
        note.center()
        waiting = [None]  # the timer, until it's over

        def start(timer=None):
            if waiting[0] is None:
                return
            if timer is None:
                waiting[0].deinit()
            waiting[0] = None
            tv.release(user)
            note.delete()
            go()

        def heard(event, value):
            if not tv.coming:
                start()

        tv.listen(user, heard)
        waiting[0] = multimer.after(TV_WAIT_MS, start)
        return True

    def cast_card(self, scope, tv, root):
        """What the board's screen shows while *scope*'s app is on the
        second screen *tv*, built on *root*: its card, with Stop and the
        TV's volume. Override it for a card of your own."""
        launcher = self.launcher
        title = getattr(launcher, "info", {}).get(scope.name, {}).get("title", scope.name)

        def stop():
            if launcher.home is None:
                tv.stop_casting()
                return
            # Home first, so the app has left the TV when the cast stops.
            launcher.request(launcher.home)
            tv.after(STOP_MS, lambda t: tv.stop_casting())

        return tv.card(root, title, stop)

    def split_room(self, scope, tv, root):
        """In Split, the room on *root* that *scope*'s controller fills
        (`applibs.ui.split`): all of it. Override it to keep a part of the
        board's screen for something of your own."""
        room = lv.obj(root)
        room.remove_style_all()
        room.remove_flag(lv.obj.FLAG.SCROLLABLE)
        room.set_size(lv.pct(100), lv.pct(100))
        room.update_layout()
        return room

    def control(self, scope, tv, room):
        """Make *scope*'s controller in Split: ``scope.control``, on *room*,
        for the app on *tv*'s display, showing the surface the app's
        ``app.json`` names under ``split`` once the app is built. It closes
        with the app."""
        from applibs.ui import split

        where = tv.target.label if tv.target is not None else ""
        info = getattr(self.launcher, "info", {}).get(scope.name) or {}
        scope.control = split.Control(scope, room, tv.display, where=where, name=info.get("split"), later=True)
        scope.on_close(scope.control.close)
        return scope.control

    def _tv_root(self, scope, tv):
        # The second screen is the default display while the app builds,
        # and `built` gives the board's back. The app's screen on it goes
        # when the app closes, after the TV's own screen is back on.
        tv.display.set_default()
        scope.watch_display(tv.display)
        screen = scope.screen()
        scope.on_close(tv.show_home)
        launcher = self.launcher

        def heard(event, value):
            # The cast stopped under the app: it can't stay on a screen
            # that's gone, so it goes, and Home comes back on the board.
            if event == "target" and value is None and launcher.home is not None:
                launcher.request(launcher.home)

        tv.listen(scope, heard)
        scope.on_close(lambda: tv.release(scope))
        return screen

    def _title(self, scope):
        """Put *scope*'s title on the bar, and give an app under it the
        bar's header and a fresh status line (``scope.header``,
        ``scope.status``; on a narrow screen that one is made, with its row,
        when the app first asks). The home screen gets `home_title` and the header,
        but no status line; an app with its own bar
        or none gets an empty title."""
        bar = self.bar
        if bar.header is None:   # the compact cap has no room for one
            return
        if scope.name == self.launcher.home:
            title = self.home_title()
            scope.header, _ = bar.open(title or "", status=False, icon=None if title else "home")
        elif self.bar_mode(scope) == "shell":
            title = getattr(self.launcher, "info", {}).get(scope.name, {}).get("title", scope.name)
            scope.header, scope.status = bar.open(title)
            if bar.status_below:
                scope.status_later(bar.status_row)
        else:
            bar.open("", status=False)

    def home_title(self):
        """What the bar says on the home screen: None for the Home icon,
        the one on the Home button everywhere else. Override it to return
        text instead, such as the board's name on a bench of boards."""
        return None

    def _corner_home(self, scope):
        """Whether *scope*'s app gets the corner Home button: away from the
        home screen, when the bar isn't there to carry Home (no bar, an app
        with ``"bar": "none"`` or ``"own"``, or the compact cap)."""
        if self.launcher.home is None or scope.name == self.launcher.home:
            return False
        return self.bar is None or not self.bar.is_shown() or self.bar.home is None

    def make_root(self, scope):
        """The LVGL object the app builds on: a screen of its own, or with
        the bar showing, an area of it below the bar."""
        screen = scope.screen()
        if self.bar is None or self.bar_mode(scope) != "shell":
            return screen
        return self.bar_area(screen)

    def bar_area(self, screen):
        """A plain area of *screen* below the bar, which grows to the whole
        screen while the app hides the bar. A subclass's `make_root` builds
        in it when the bar is on."""
        area = lv.obj(screen)
        area.set_style_radius(0, 0)
        area.set_style_border_width(0, 0)
        area.set_style_pad_all(0, 0)
        area.set_style_bg_opa(lv.OPA.TRANSP, 0)
        self._fit(area, self.bar.chrome_height())
        self._area = area
        return area

    @staticmethod
    def _fit(area, top):
        h = lv.display_get_default().get_vertical_resolution()
        area.set_size(lv.pct(100), h - top)
        area.set_pos(0, top)

    def _bar_moved(self, shown):
        """The running app hid or showed the bar: its area follows."""
        scope = self._scope
        if scope is None or self.bar_mode(scope) != "shell" or self.bar.compact:
            return
        area = self._area
        if area is not None and area.get_parent() is not None:
            self._fit(area, self.bar.chrome_height())
            self.measure(scope)

    def measure(self, scope):
        """Set ``scope.size`` and ``scope.rect`` from ``scope.root``."""
        root = scope.root
        root.update_layout()
        area = lv.area_t()
        root.get_coords(area)
        w = area.x2 - area.x1 + 1
        h = area.y2 - area.y1 + 1
        scope.size = (w, h)
        scope.rect = (area.x1, area.y1, w, h)


# -- the board's shell ----------------------------------------------------------

#: How often LVGL reads the touch panel, in ms, unless an app asks otherwise.
TOUCH_MS = 33
#: Under the compact cap: the cap's row (the cap and the Home button beside
#: it) and the Home button's width, in pixels.
CAP_ROW = 30
CAP_HOME_W = 44
#: Under the compact cap a long title ends in dots down to this width, in pixels, before the status line does.
TITLE_MIN = 40

launcher = None  # the running launcher, once a TouchShell has been made for it
ui = None  # applibs.ui.look, once a TouchShell has been made: look reads applibs.ui.theme as it loads, and theme imports applibs.app
boot_presses = 0


# -- the launcher -------------------------------------------------------------


class TouchLauncher(Launcher):
    """applibs.app's launcher, keeping the last switches."""

    def __init__(self, *args, **kw):
        Launcher.__init__(self, *args, **kw)
        #: ``(app, how, ms, free bytes after the old app closed)``, newest last.
        self.history = []

    def switch(self, name):
        how = Launcher.switch(self, name)
        last = self.last or (how, None, None)
        self.history.append((name, how, last[1], last[2]))
        if len(self.history) > 50:
            del self.history[0]
        return how




def _set_launcher(running):
    global launcher
    launcher = running


def _cap_title_row():
    """The height of the title row under the compact cap."""
    return ui.small.line_height + 6


def round_row(size, y, margin=None):
    """``(x0, x1)``: where a row *y* pixels down a round screen *size*
    pixels across starts and ends, *margin* pixels inside the circle
    (applibs.app's ``ROUND_MARGIN`` by default)."""
    if margin is None:
        margin = ROUND_MARGIN
    r = size // 2
    dy = r - y
    half = int(max(0, (r - margin) * (r - margin) - dy * dy) ** 0.5)
    return r - half, r + half


def _under_cap(shell):
    """Whether the status bar is the compact cap: then the Home button is
    just its icon, clear of the cap."""
    bar = getattr(shell, "bar", None)
    return bar is not None and bar.compact


class TouchShell(Shell):
    """The board's look: the status bar with the app's title and status
    line on it, and BOOT going home. *bar* False leaves the bar off and
    puts a Home button in the header."""

    def __init__(self, launcher, *, data_root=None, bar=True):
        global ui
        from applibs.ui import look as ui

        _set_launcher(launcher)
        Shell.__init__(self, launcher, data_root=data_root, bar=bar)
        self.boot_pin = None
        if launcher.home is not None:
            self._boot_button()

    def make_home_button(self):
        if getattr(self, "bar", None) is None:
            # In the header, at its left, beside the title.
            b = lv.button(lv.layer_sys())
            b.set_size(ui.HOME_W, ui.HEADER - 12)
            b.set_pos(6, 6)
            b.set_style_bg_color(ui.KEY, 0)
            b.set_style_radius(12, 0)
            # The Home icon, as on the bar's Home button.
            lvicons.image(b, "home", 24, ui.WHITE).center()
        elif _under_cap(self):
            # In the cap's row: glass, so an app with the whole screen shows
            # through it, the icon alone.
            b = glass.button(lv.layer_sys(), "home", CAP_HOME_W, 12)
            b.set_ext_click_area(4)
            if is_round():
                # The corners are outside the circle: at the left of the
                # title row, inside it.
                x0, _ = round_row(lv.display_get_default().get_horizontal_resolution(), CAP_ROW)
                b.set_size(CAP_HOME_W, _cap_title_row() - 2)
                b.set_pos(x0, CAP_ROW + 1)
            else:
                # Beside the cap.
                b.set_size(CAP_HOME_W, CAP_ROW - 4)
                b.set_pos(4, 2)
        else:
            # Over an app that takes the whole screen: a square of glass,
            # which the app shows through, as Huey's Perch's controls do.
            disp = lv.display_get_default()
            side = glass.side(disp.get_horizontal_resolution(), disp.get_vertical_resolution())
            b = glass.button(lv.layer_sys(), "home", side)
            b.set_pos(8, 8)
        launcher = self.launcher
        b.add_event_cb(lambda e: go(launcher.home), lv.EVENT.CLICKED, None)
        return b

    def _boot_button(self):
        try:
            import board_config as board

            pin = board.boot_button  # a lazy role: reading it may hand back a factory
            from machine import Pin

            if not hasattr(pin, "irq"):
                pin = pin()
            pin.irq(trigger=Pin.IRQ_FALLING, handler=_boot_irq)
            self.boot_pin = pin
        except AttributeError:  # no boot_button role: Home is on the screen
            self.boot_pin = None
        except Exception as e:  # the role is there but didn't come up
            print("applibs: no BOOT button: %r" % (e,))
            self.boot_pin = None

    def lend_boot(self):
        """Hand the BOOT button to the app that's running, which reads it as
        a button of its own (Backline's footswitch). BOOT stops going home
        until the function this returns is called; Home on the screen still
        works.

        Returns:
            A function that gives BOOT back to the shell. It does nothing
            on a board with no BOOT role.
        """
        pin = self.boot_pin
        if pin is None:
            return lambda: None
        pin.irq(handler=None)

        def give_back():
            from machine import Pin

            pin.irq(trigger=Pin.IRQ_FALLING, handler=_boot_irq)
        return give_back

    def make_root(self, scope):
        scr = scope.screen()
        scr.set_style_bg_color(ui.BG, 0)
        scr.set_style_text_font(ui.font, 0)
        scr.set_style_text_color(ui.WHITE, 0)
        scr.remove_flag(lv.obj.FLAG.SCROLLABLE)
        bar = getattr(self, "bar", None) is not None
        if bar and self.bar_mode(scope) != "shell":
            return scr  # the whole screen, as the app asked
        if scope.name == self.launcher.home:
            # Home draws its own top bar, below the status bar when there is one.
            return self.bar_area(scr) if bar else scr
        w, h = scr.get_width(), scr.get_height()
        if bar and not self.bar.compact:
            # The title and the status line are on the bar (applibs.app's Shell
            # put them there): the app has everything below it, as a plain
            # area that doesn't scroll.
            body = ui.plain(lv.obj(self.bar_area(scr)))
            body.set_size(lv.pct(100), lv.pct(100))
            return body
        if bar:
            # The cap floats at the top middle with Home beside it; the
            # title and status line get a row of their own below.
            parent = self.bar_area(scr)
            parent.set_flex_flow(lv.FLEX_FLOW.COLUMN)
            parent.set_style_pad_row(0, 0)
            hdr_h = CAP_ROW + _cap_title_row()
            top, f = CAP_ROW, ui.small
            if is_round():
                # Inside the circle where the row starts: Home, then the
                # title, then the status line, the whole row centred.
                x0, x1 = round_row(w, CAP_ROW)
                left, right = x0 + CAP_HOME_W + 6, w - x1
            else:
                left, right = 8, 8
        else:
            parent = scr
            hdr_h = ui.HEADER
            top, left, right = 0, ui.HOME_W + 24, 16
            f = ui.big if w >= 480 else ui.font
        hdr = ui.plain(lv.obj(parent))
        hdr.set_size(w, hdr_h)
        hdr.set_style_bg_color(ui.PANEL, 0)
        hdr.set_style_bg_opa(lv.OPA.COVER, 0)
        title = self.launcher.info.get(scope.name, {}).get("title", scope.name)
        # A narrow screen gets the smaller font, and a title that still
        # doesn't fit ends in dots rather than running off the edge.
        t = ui.label(hdr, title, f, ui.WHITE)
        t.set_long_mode(lv.label.LONG_MODE.DOTS)
        t.set_size(w - left - right, f.line_height)
        t.align(lv.ALIGN.LEFT_MID, left, top // 2)
        status = ui.label(hdr, "", ui.tiny if bar else ui.small, ui.MUTED)
        status.set_long_mode(lv.label.LONG_MODE.DOTS)
        # The title keeps TITLE_MIN of the row; the status line ends in dots past the rest.
        status.set_style_max_width(max(0, min(w // 2, w - left - right - TITLE_MIN - 8)), 0)
        status.set_height(status.get_style_text_font(0).line_height)  # dots, never a second line
        status.align(lv.ALIGN.RIGHT_MID, -right, top // 2)

        def fit(e=None):
            # The title gives way first: it takes what the status line leaves.
            sw = status.get_width() + 8 if status.get_text() else 0
            t.set_width(max(TITLE_MIN, w - left - right - sw))

        status.add_event_cb(fit, lv.EVENT.SIZE_CHANGED, None)
        scope.header = hdr
        scope.status = status
        body = ui.plain(lv.obj(parent))
        if bar:
            body.set_width(w)
            body.set_flex_grow(1)
        else:
            body.set_pos(0, ui.HEADER)
            body.set_size(w, h - ui.HEADER)
        return body


def go(name):
    """Switch to app *name* after the current callback."""
    if launcher is not None and launcher.current != name:
        launcher.request(name)


_boot_at = 0


def _boot_go(_):
    if launcher is not None:
        go(launcher.home)


def _boot_irq(pin):
    # A pin IRQ runs between bytecodes; switching from it would close an app
    # in the middle of whatever it was doing, so the switch is scheduled.
    global _boot_at, boot_presses
    now = ticks_ms()
    if ticks_diff(now, _boot_at) < 400:
        return  # contact bounce, or a second press mid-switch
    _boot_at = now
    boot_presses += 1
    try:
        multimer.schedule(_boot_go, None)
    except RuntimeError:
        pass  # the schedule queue is full: the press is lost, press again


def redraw_home_button():
    """Have LVGL redraw the Home button: for an app that draws straight into
    the framebuffer under it."""
    s = launcher.shell if launcher is not None else None
    b = getattr(s, "home_button", None)
    if b is not None:
        b.invalidate()


_area = None


def covered(x, y, w, h):
    """Whether something on LVGL's top layer shows over the panel rectangle
    *x*, *y*, *w*, *h*: the connections picker, a message box, the
    on-screen keyboard. An app that draws straight into the framebuffer
    holds off while one does, or it paints over it. The Home button isn't
    counted: it stays for good, and `redraw_home_button` puts it back."""
    global _area
    if _area is None:
        _area = lv.area_t()
    a = _area
    top = lv.layer_top()
    hidden = lv.obj.FLAG.HIDDEN
    home = getattr(launcher.shell if launcher is not None else None, "home_button", None)
    for i in range(top.get_child_count()):
        child = top.get_child(i)
        if child.has_flag(hidden) or (home is not None and child == home):
            continue
        child.get_coords(a)
        if a.x1 < x + w and a.x2 >= x and a.y1 < y + h and a.y2 >= y:
            return True
    return False


def quiet_app_timers(app):
    """Stop the App's own service and refresh timers: appdev.lvgl hands
    presentation and input to LVGL, after which they fire and return at
    once, 130 times a second, costing the foreground loop."""
    for t in tuple(app.timers):
        if t.name == "app.service" or str(t.name).startswith("refresh:"):
            t.deinit()


# -- touch -----------------------------------------------------------------------------


def _pointer_indev():
    from appdev import lvgl
    app = lvgl.start()

    for dev in app.devices:
        ind = getattr(dev, "user_data", None)
        if ind is not None and ind.get_type() == lv.INDEV_TYPE.POINTER:
            return ind
    return None


def touch_period(scope, ms):
    """Have LVGL read the touch panel every *ms* while app *scope* is open.

    A read costs about 0.8 ms and some garbage. An app whose audio stalls on
    every collection that garbage forces can slow it, to 100 ms say.
    """
    ind = _pointer_indev()
    if ind is None:
        return
    ind.get_read_timer().set_period(ms)
    scope.on_close(lambda: ind.get_read_timer().set_period(TOUCH_MS))


# -- what's still running (System, and the switch tests) -------------------------------------


def heap_text():
    n = launcher.switches if launcher is not None else 0
    if not hasattr(gc, "mem_free"):  # CPython counts no heap of its own
        return "heap: this interpreter doesn't count it, %d switches" % (n,)
    free = gc.mem_free()
    return "heap free %.1f MB, in use %d KB, %d switches" % (free / 1e6, gc.mem_alloc() // 1024, n)


def audit():
    """What the apps share and must leave as they found it: the audio pumps,
    I2S, the USB host and its streams, the SD card, the foreground loop."""
    out = {}
    try:
        import audiopump

        out["audiopump"] = bool(audiopump.running())
    except Exception as e:
        out["audiopump"] = repr(e)
    try:
        import _audioif

        out["i2s"] = _audioif.i2s_state()
    except (ImportError, AttributeError):
        out["i2s"] = None  # no I2S port here: a desktop
    except Exception as e:
        out["i2s"] = repr(e)
    try:
        from audiodev import pump

        h = pump.health() or {}
        out["pump_clients"] = h.get("clients")
        out["pump_running"] = h.get("running")
    except Exception as e:
        out["pump"] = repr(e)
    try:
        import usb.core

        # find() would start the host, which an audit must not do: count only
        # when something already has. usb.core has no public "is it running".
        running = getattr(usb.core, "_started", None) is not None
        out["host_devices"] = len(list(usb.core.find(find_all=True))) if running else None
    except Exception as e:
        out["usb"] = repr(e)
    try:
        import os

        os.stat("/sd")
        out["sd"] = "mounted"
    except OSError:
        out["sd"] = None
    out["foreground"] = foreground.current() is not None
    scope = launcher.scope if launcher is not None else None
    out["timers"] = len(scope.timers) if scope is not None else None
    out["free"] = gc.mem_free() if hasattr(gc, "mem_free") else None
    return out


# -- the desk's shell -----------------------------------------------------------

_DESK_CHECK_MS = 1000
_DESK_SWIPE_PX = 60
_DESK_HOLD_MS = 1000  # long enough that resting a finger isn't a hold


def is_awake(hour, weekday, awake, weekends):
    """Return True when the screen belongs on at this time.

    Args:
        hour (int): The local hour.
        weekday (int): 0 for Monday through 6 for Sunday.
        awake (tuple): ``(from, until)`` hours, or None for always.
        weekends (bool): True to keep those hours on Saturday and Sunday.
    """
    if awake is None:
        return True
    if weekday >= 5 and not weekends:
        return False
    return awake[0] <= hour < awake[1]


def tune_touch(indev):
    """Make a one-finger swipe easy on *indev*.

    `appdev.lvgl` asks for 255 px, so that a two-finger swipe can't steal a
    pinch, and these apps have no pinch. A touch chip also repeats a position
    between reads, which LVGL takes for a stopped finger and restarts its count,
    so the minimum speed goes too. Otherwise a swipe has to cross over half of a
    480 px screen with no repeat at all.
    """
    indev.set_gesture_min_distance(_DESK_SWIPE_PX)
    indev.set_gesture_min_velocity(0)
    indev.set_long_press_time(_DESK_HOLD_MS)


class DeskShell(Shell):
    """Give each app the whole screen, with no buttons around it.

    Args:
        launcher (Launcher): The launcher it serves.
        apps (tuple): The apps to swipe between; the first is the home screen.
        awake (tuple): The hours the screen is lit, or None for always.
        weekends (bool): True to keep those hours on Saturday and Sunday.
        idle_ms (int): How long a touch keeps the screen awake, and how long
            an app other than the first stays up without one.
    """

    def __init__(self, launcher, apps, *, awake, weekends, idle_ms):
        super().__init__(launcher)
        import board_config
        from applibs.time import localtime

        self._clock = localtime  # imported here: applibs.time needs applibs.app
        self.apps = apps
        self.awake = awake
        self.weekends = weekends
        self.idle_ms = idle_ms
        self._lit = True
        device = getattr(getattr(board_config, "display_drv", None), "touch_device", None)
        if device is not None:
            tune_touch(device.user_data)
        self._timer = lv.timer_create(self._check, _DESK_CHECK_MS, None)

    def make_root(self, scope):
        root = super().make_root(scope)
        root.add_event_cb(self._gesture, lv.EVENT.GESTURE, None)
        return root

    def _gesture(self, _event):
        direction = lv.indev_active().get_gesture_dir()
        if direction == lv.DIR.LEFT:
            step = 1
        elif direction == lv.DIR.RIGHT:
            step = -1
        else:
            return  # up and down are the app's
        lv.indev_active().wait_release()
        if self._clock.offset_s is None:
            return  # still asking where it is: the clock has no timezone yet
        apps = self.apps
        current = self.launcher.current
        if current in apps:
            self.launcher.request(apps[(apps.index(current) + step) % len(apps)])

    def _set_lit(self, lit):
        if lit == self._lit:
            return
        self._lit = lit
        backlight.lit(lit)  # back on at the level Settings saved, not full

    def _check(self, _timer):
        idle = lv.display_get_default().get_inactive_time()
        current = self.launcher.current
        if idle >= self.idle_ms and self._clock.offset_s is not None:
            if current != self.apps[0] and current in self.apps:
                self.launcher.request(self.apps[0])
        # Without the real time and place, a dark screen could be dark for no reason.
        if not self._clock.is_set() or self._clock.offset_s is None:
            self._set_lit(True)
            return
        t = self._clock.now()
        self._set_lit(is_awake(t[3], t[6], self.awake, self.weekends) or idle < self.idle_ms)
