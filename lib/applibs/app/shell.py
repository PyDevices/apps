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

The board's subclasses, `TouchShell` and `DeskShell`, are in
`applibs.app.boardshell`.
"""

import gc
import sys

import lvgl as lv

from . import backlight, data
from applibs.ui import glass, hover
from applibs.ui.theme import DARK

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
BACKGROUND = DARK["BG"]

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
    240 by 320 portrait one included, opens on Clock when installed. With no display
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
            self._watch_auto_devices()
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
                   on_quick=self.open_quick, has_quick=quick.available, on_link=self.open_link)

    def _watch_auto_devices(self):
        try:
            import endpointkit
        except ImportError:
            return
        event_auto = getattr(endpointkit, "AUTO", None)
        registry = self.bar.registry
        last_auto = getattr(registry, "last_auto", None)
        if event_auto is None or last_auto is None:
            return

        from . import scope
        from applibs.ui import look as ui, notice

        words = {"audio.out": "Sound now on %s", "audio.in": "Mic now on %s", "midi.in": "MIDI in now on %s"}
        toast = None
        changes = {}
        device = None

        def undo():
            toast.hide()
            with registry.batch():
                for kind, (chosen, previous, _) in changes.items():
                    if registry.chosen(kind) == chosen:
                        registry.select(kind, previous)
            changes.clear()

        def changed(event, kind):
            nonlocal toast, device
            if event != event_auto or kind not in words or registry.pinned(kind) is not None:
                return
            moved = last_auto(kind)
            if moved is None:
                return
            endpoint_id, previous = moved
            endpoint = registry.find(endpoint_id)
            if endpoint is None:
                return
            if toast is None:
                top = layer_top()
                top.update_layout()
                toast = notice.Toast(top)
                scope.keep(toast.box)
                width = top.get_width()
                round_panel = is_round()
                toast.label.set_style_max_width(width * 3 // 5 - 28 if round_panel else width - 44, 0)
                toast.label.set_long_mode(lv.label.LONG_MODE.WRAP)
                toast.box.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
                if round_panel:
                    toast.box.align(lv.ALIGN.BOTTOM_MID, 0, -36)
                ui.button(toast.box, "Undo", undo, h=36, font=ui.small, color=ui.ACCENT)
            # A headset can move sound and mic together. Keep both choices
            # on the same Undo while that device's toast is still showing.
            if (toast.box.has_flag(lv.obj.FLAG.HIDDEN) or not endpoint.device or endpoint.device != device
                    or kind == "midi.in" or "midi.in" in changes):
                changes.clear()
            device = endpoint.device
            original = changes[kind][1] if kind in changes else previous
            changes[kind] = (registry.chosen(kind), original, endpoint.label)
            shown = "audio.out" if "audio.out" in changes else kind
            toast.show(words[shown] % changes[shown][2], ms=5000)

        listening = registry.subscribe(None, changed)

        def close(event):
            registry.unsubscribe(listening)
            if toast is not None:
                scope.unkeep(toast.box)
                toast.box.delete()

        self.bar.root.add_event_cb(close, lv.EVENT.DELETE, None)

    def open_ringing(self):
        """What the bar's ringing item does when tapped: bring back a ringing
        alarm's card (`applibs.time.alarms`), or open Now Playing, where a
        ringing call is answered."""
        from . import services

        alarms = services.get("alarms")
        if alarms is not None and alarms.ringing() is not None:
            alarms.show_card()
            return
        launcher = self.launcher
        for name in ("nowplaying", "btreceiver"):
            if name in getattr(launcher, "names", ()):
                launcher.request(name)
                return

    def open_link(self, mode):
        """Open the Link mode named by a tapped alert."""
        launcher = self.launcher
        names = getattr(launcher, "names", ())
        if "link" in names:
            launcher.request("link", at=mode)
        elif mode in names:
            launcher.request(mode)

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

    def open_picker(self, kind=None, only=None, device=None):
        """Open Connections over the app and return the picker.

        Pass a *device* id or a *kind* to open its page. *only* limits the
        kind's list to the providers named there.
        """
        if self.picker is None:
            from . import connections
            from applibs.ui.picker import Picker

            self.connect()
            connections.register()
            has = "settings" in self.launcher.names
            self.picker = Picker(settings=self._open_settings if has else None, opens=self.open_for)
        self.picker.open(kind, only, device)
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
