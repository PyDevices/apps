# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The status bar: Home and the running app's title and status line at the
top left; at the right, from the edge in, the quick settings chevron on a
device with something for it to set (`applibs.ui.quick`), the connections button, the
clock, the network, then Bluetooth, the audio output, casting, the battery,
a bell while an alarm rings or a phone while a call rings on the board's
Bluetooth speaker, an alarm clock while one is set, a file coming in over
Bluetooth, and an ear while Doorbell or Baby monitor listens. It is the app's title bar too: there's no second strip under it.

The Shell makes it when asked (``Shell(launcher, bar=True)``) and gives each
app the screen below it. An app says in its ``app.json`` whether it wants it::

    "bar": "shell"   the Shell's bar, the app gets the rest (the default)
    "bar": "own"     the whole screen; the app draws its own bar from `Bar.status`
    "bar": "none"    the whole screen and no bar

The bar is 32 px tall on a screen under 480 px tall and 40 px from there
up (`height_for`). An app under it gets ``scope.header``, the stretch of the
bar between Home and the clock that holds its title, and ``scope.status``,
its status line, at the header's right. The title gives way first: it ends
in dots, down to `TITLE_MIN`, before the status line does. On a screen
under `STATUS_ROW_UNDER` wide the status line has a row of its own under
the bar instead, which shows from the first time the app asks for
``scope.status``, and the app's area and ``scope.rect`` shrink right then:
ask for it before placing anything from ``scope.rect``. An app with no
status keeps that row for itself. The home screen's title is the Home icon
(`Shell.home_title`).

An app reaches the bar as ``scope.bar``: `hide` and `show` it for a while (a
video, a game), or `add` an item of its own, which goes when the app closes
and sits left of the built-in ones::

    scope.bar.add(bar.Item("cast", lambda: ("cast", "Living room")), scope)

On a round screen or one under 320x240 the bar is a compact cap at the top
middle: the clock, the network, the battery and a ringing alarm or call, and a tap
opens quick settings (`applibs.ui.quick`), or the picker on a device with
nothing for quick settings to set. The full bar opens quick settings from
the chevron at its right edge.

One timer polls endpointkit, so slow providers report, and once a second
redraws only the items whose icon or text changed: each redraw costs a
board's display time that audio may need. It asks a tenth of the providers
every tenth of a second rather than all of them at once, so no tick holds a
board for the whole poll.
"""

import sys

import lvgl as lv
from applibs.ui import symbols

from applibs.app import clock, scope

try:
    import endpointkit
except ImportError:
    endpointkit = None

#: The compact cap's height, and its icons' size, in pixels.
HEIGHT = 24
ICON = 20
#: The full bar's height: SHORT on a screen under TALL_FROM px tall, TALL from there.
SHORT = 32
TALL = 40
TALL_FROM = 480
#: The full bar's icons, in pixels.
FULL_ICON = 24
#: A long title ends in dots down to this width, in pixels, before the status line gives way.
TITLE_MIN = 72
#: Under this screen width the status line has its own row below the bar.
STATUS_ROW_UNDER = 480
#: How often the bar reads its items, in milliseconds.
TICK_MS = 1000
#: The bar's timer runs this many times a tick and polls this share of the providers each time.
SPREAD = 10
#: The bar's colours: its background, and its icons and text.
BACKGROUND = 0x202020
FOREGROUND = 0xFFFFFF
#: The title's colour, and the status line's.
TITLE = FOREGROUND
MUTED = 0x9E9E9E
#: Under this width or height the bar is the compact cap.
FULL_MIN = (320, 240)


class Item:
    """One thing the bar shows.

    Args:
        name (str): unique on the bar.
        read: a function returning ``(icon, text)`` (either may be None), or
            None to show nothing now. Called on the bar's tick; keep it quick.
        every (int): read it every this many ticks.
        on_click: called with no arguments when the item is tapped.
    """

    def __init__(self, name, read, every=1, on_click=None):
        self.name = name
        self.read = read
        self.every = every
        self.on_click = on_click


# -- the built-in items --------------------------------------------------------


def clock_item(ampm=True):
    """The local time from `applibs.app.clock.local_time` (the zone a library such
    as applibs.time.desk found, or ``time.localtime`` until one has), as
    `applibs.app.clock.clock_text` reads it: ``2:05 PM``, ``2:05`` without *ampm*,
    or ``14:05`` with the 24-hour clock on in Settings."""

    def read():
        t = clock.local_time()
        return None, clock.clock_text(t[3], t[4], ampm)

    return Item("clock", read)


def _uplink_icon(ep):
    res = ep.resources
    if "radio.wifi" in res:
        return "wifi"
    if "radio.bt" in res:
        return "bluetooth"
    for r in res:
        if r.startswith("eth"):
            return "lan"
        if r.startswith("usb"):
            return "usb"
    return "link"


def net_item(registry):
    """The network carrying traffic: Wi-Fi, Ethernet, USB or Bluetooth by its
    icon, or Wi-Fi off when the device has Wi-Fi and nothing is connected.
    Nothing on a device with no network of its own to show, such as a
    desktop, whose network is the computer's."""

    def read():
        nets = registry.endpoints("net")
        up = [ep for ep in nets if ep.state == endpointkit.CONNECTED]
        if not up:
            if any("radio.wifi" in ep.resources for ep in nets):
                return "wifi_off", None
            return None
        chosen = registry.selection("net")
        up.sort(key=lambda ep: ep.id not in chosen)   # the device's choice first
        return _uplink_icon(up[0]), None

    return Item("net", read)


def bluetooth_item(registry):
    """Bluetooth, shown while something on the radio is connected or chosen."""

    def read():
        chosen = False
        for kind in endpointkit.kinds():
            picked = registry.selection(kind)
            for ep in registry.endpoints(kind):
                if "radio.bt" not in ep.resources:
                    continue
                if ep.state == endpointkit.CONNECTED:
                    return "bluetooth_connected", None
                chosen = chosen or ep.id in picked
        return ("bluetooth", None) if chosen else None

    return Item("bluetooth", read)


def audio_item(registry, on_click=None):
    """Where sound goes: headphones or a speaker once an output is chosen,
    and a speaker with none chosen while the board has one of its own, since
    sound plays there then. Sound off while there are outputs but none is
    chosen and the board has no speaker (a Bluetooth speaker not picked yet,
    say), and nothing on a device with no output at all. A tap opens the
    picker at audio out."""

    def read():
        out = registry.selected("audio.out")
        if not out:
            providers = registry.providers("audio.out")
            if any(p.name == "board-out" for p in providers):
                return "volume_up", None
            return ("volume_off", None) if providers else None
        # Headphones for a jack or a headset, among them; "Phone calls over
        # Bluetooth", chosen beside a speaker, is no headphone.
        ears = any("headphone" in ep.label.lower() or "headset" in ep.label.lower() for ep in out)
        return ("headphones" if ears else "volume_up"), None

    return Item("audio", read, on_click=on_click)


def cast_item(registry, on_click=None):
    """The cast icon while the screen goes somewhere, a browser mirroring it
    for one, with "viewing" while someone watches. Nothing otherwise, so a
    mirror left on shows on every screen. A tap opens the picker at cast to,
    which says the address to open."""

    def read():
        out = registry.selected("cast.target")
        if not out or out[0].state != endpointkit.CONNECTED:
            return None
        return "cast", ("viewing" if out[0].caps.get("viewing") else None)

    return Item("cast", read, on_click=on_click)


def ringing_item(on_click=None, caller=True):
    """A bell, with the alarm's label or time when *caller*, while an alarm
    rings (`applibs.time.alarms`); else a phone, with who's calling, while a call
    rings on the board's Bluetooth speaker (`applibs.bt.btspeaker`). Either way
    whatever app is open, and nothing otherwise. *on_click* is called when
    it's tapped: the Shell's brings back the alarm's card, or opens
    Bluetooth Receiver, where the call is answered."""

    def read():
        # Only once a service is running: the bar never starts one.
        services = sys.modules.get("applibs.app.services")
        if services is None:
            return None
        alarms = services.get("alarms")
        ring = alarms.ringing() if alarms is not None else None
        if ring is not None:
            return "alarm", ((ring["label"] or ring["time"]) if caller else None)
        speaker = services.get("btspeaker")
        who = speaker.ringing() if speaker is not None else None
        if who is None:
            return None
        return "call", ((who or "Call") if caller else None)

    return Item("ringing", read, on_click=on_click)


def alarm_item():
    """An alarm clock while an alarm is set to ring (`applibs.time.alarms`, its
    ``armed``), a snoozed one included, whatever app is open. Nothing while
    one rings, when `ringing_item`'s bell shows, and nothing otherwise."""

    def read():
        # Only once the service is running: the bar never starts it.
        services = sys.modules.get("applibs.app.services")
        alarms = services.get("alarms") if services is not None else None
        if alarms is None or alarms.ringing() is not None or alarms.armed() is None:
            return None
        return "alarm_on", None

    return Item("alarm", read)


def received_item(text=True):
    """A file coming in over Bluetooth, then its name for a few seconds once
    it's saved (`applibs.bt.btfiles`, Receive files), whatever app is open, with
    the name when *text*. Nothing otherwise."""

    def read():
        # Only once Receive files is running: the bar never starts it.
        services = sys.modules.get("applibs.app.services")
        files = services.get("btfiles") if services is not None else None
        shown = files.notice() if files is not None else None
        if shown is None:
            return None
        return shown[0], (shown[1] if text else None)

    return Item("received", read)


def link_item(text=True, on_click=None):
    """A Link alert, or an ear while a listener is waiting."""

    selected = None

    def read():
        nonlocal selected
        selected = None
        listeners = sys.modules.get("applibs.app.linkapps")
        services = sys.modules.get("applibs.app.services")
        if listeners is None or services is None:
            return None
        listening = False
        for app, name in listeners.LISTENERS.items():
            listener = services.get(name)
            if listener is None:
                continue
            shown = listener.notice()
            if shown is not None:
                selected = app
                return shown[0], (shown[1] if text else None)
            listening = listening or listener.listening()
        return ("hearing", None) if listening else None

    def open_mode():
        if selected is not None:
            on_click(selected)

    return Item("link", read, on_click=open_mode if on_click is not None else None)


def _battery_percent(source):
    """A percentage from a fuel gauge's ``percent`` or, failing that, a
    single LiPo cell's ``voltage`` (3.3 V empty, 4.2 V full). None with no
    battery. The battery drivers give both as properties."""
    p = getattr(source, "percent", None)
    if p is not None:
        return max(0, min(100, int(p)))
    v = source.voltage
    if v is None:
        return None
    return max(0, min(100, int((v - 3.3) * 100 / 0.9)))


def battery_percent(source):
    """*source*'s charge in percent, as the bar shows it: from a fuel
    gauge's ``percent``, or a single LiPo cell's ``voltage``. None with no
    battery."""
    return _battery_percent(source)


def battery_item(source):
    """The battery from *source*, the board's ``battery()`` (a gauge with a
    ``percent`` property or an ADC with ``voltage``); hidden while it reads none."""

    def read():
        p = _battery_percent(source)
        if p is None:
            return None
        if getattr(source, "charging", False):
            return "battery_charging_full", "%d%%" % p
        icon = "battery_full" if p >= 95 else "battery_%d_bar" % (p * 7 // 100)
        return icon, "%d%%" % p

    return Item("battery", read, every=30)


def board_battery():
    """The battery the board config gives (``board_peripherals.battery()``),
    if one is imported and has the role; None otherwise."""
    board = sys.modules.get("board_peripherals")
    make = getattr(board, "battery", None)
    if make is None:
        return None
    return make()


# -- the bar -------------------------------------------------------------------


def height_for(w, h):
    """The full bar's height on a *w* x *h* screen."""
    return TALL if h >= TALL_FROM else SHORT


def _font_up_to(px):
    """The largest built-in Montserrat no taller than *px*, or the default."""
    for size in range(px, 9, -1):
        f = getattr(lv, "font_montserrat_%d" % size, None)
        if f is not None:
            return f
    return lv.font_get_default()


def _plain(obj):
    obj.set_style_bg_opa(lv.OPA.TRANSP, 0)
    obj.set_style_border_width(0, 0)
    obj.set_style_pad_all(0, 0)
    obj.set_style_radius(0, 0)
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return obj


class Bar:
    """The bar, on ``lv.layer_top()``.

    Args:
        registry (endpointkit.Registry): whose network, Bluetooth and audio
            it shows, and polls; the device's when None.
        on_home: called when Home is tapped; no Home button when None.
        on_picker: called with a kind or None when the connections button
            (or an item that opens the picker) is tapped.
        on_ringing: called when the ringing alarm or call is tapped.
        on_link: called with the mode's settings key when a Link alert is tapped.
        on_quick: called when the quick settings button (`applibs.ui.quick`)
            is tapped: the chevron at the full bar's right edge, or the
            compact cap, which then opens it in place of the picker.
        has_quick: whether quick settings has anything to set now; asked
            at each redraw, since the board's audio is routed after the bar
            is made. The chevron shows, and the cap opens quick settings,
            only while it says so. Always, when None and *on_quick* is given.
        compact (bool): the compact cap; None decides from the screen.
        items (list): the `Item` list to start with; None for the built-in
            ones this device has.
        tick_ms (int): the timer's period, or 0 to leave ticking to the caller.
    """

    def __init__(self, registry=None, on_home=None, on_picker=None, compact=None, items=None, tick_ms=TICK_MS,
                 on_ringing=None, on_quick=None, has_quick=None, on_link=None):
        if registry is None and endpointkit is not None:
            registry = endpointkit.registry
        self.registry = registry
        self.on_picker = on_picker
        self.on_ringing = on_ringing
        self.on_link = on_link
        self.on_quick = on_quick
        self.has_quick = has_quick
        disp = lv.display_get_default()
        w, h = disp.get_horizontal_resolution(), disp.get_vertical_resolution()
        if compact is None:
            from applibs.app.shell import is_round

            compact = is_round() or w < FULL_MIN[0] or h < FULL_MIN[1]
        self.compact = compact
        self.height = HEIGHT if compact else height_for(w, h)
        self.icon = ICON if compact else FULL_ICON
        self.status_below = not compact and w < STATUS_ROW_UNDER
        self.group = lv.group_create()
        self._ticks = 0
        self._shown = {}   # name -> [box, image or None, label or None, (icon, text) last drawn]
        self._listening = None
        self._on_change = None   # the Shell's, told when the bar hides or shows

        root = _plain(lv.obj(lv.layer_top()))
        root.set_style_bg_opa(lv.OPA.COVER, 0)
        root.set_style_bg_color(lv.color_hex(BACKGROUND), 0)
        root.set_flex_flow(lv.FLEX_FLOW.ROW)
        root.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        root.set_style_pad_column(6, 0)
        root.set_style_pad_hor(4, 0)
        if compact:
            root.set_size(lv.SIZE_CONTENT, HEIGHT)
            root.set_style_radius(HEIGHT // 2, 0)
            root.set_style_pad_hor(HEIGHT // 2, 0)
            root.align(lv.ALIGN.TOP_MID, 0, 2)
            root.add_flag(lv.obj.FLAG.CLICKABLE)
            root.add_event_cb(lambda e: self._cap_tapped(), lv.EVENT.CLICKED, None)
            self.group.add_obj(root)
        else:
            root.set_size(lv.pct(100), self.height)
            root.align(lv.ALIGN.TOP_MID, 0, 0)
        scope.keep(root)   # the program's, whichever app is running
        self.root = root

        self.home = None
        if on_home is not None and not compact:
            self.home = self._button("home", on_home)
            self.home.set_ext_click_area(4)   # a thumb's width, though the bar is short
        # The cap keeps the clock at its left; the full bar puts it at the right.
        self.left = None
        if compact:
            self.left = _plain(lv.obj(root))
            self.left.set_size(lv.SIZE_CONTENT, HEIGHT)
            self.left.set_flex_flow(lv.FLEX_FLOW.ROW)
            self.left.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
            self.left.remove_flag(lv.obj.FLAG.CLICKABLE)
            self.left.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        self.header = self.title = self.status_line = self.under = None
        if not compact:
            self._make_header(scope, w)
        self.right = _plain(lv.obj(root))
        self.right.set_size(lv.SIZE_CONTENT, self.height)
        self.right.set_flex_flow(lv.FLEX_FLOW.ROW)
        self.right.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        self.right.set_style_pad_column(6, 0)
        self.right.remove_flag(lv.obj.FLAG.CLICKABLE)
        self.right.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        self.connections = None
        if on_picker is not None and not compact:
            self.connections = self._button("tune", lambda: self._picker(None))

        self.items = []
        for item in (items if items is not None else self.default_items()):
            self.add(item)
        self.quick = None
        if on_quick is not None and not compact:
            self.quick = self._button("expand_more", on_quick)   # rightmost, after the items
            self.quick.add_flag(lv.obj.FLAG.HIDDEN)   # until there's something to set
        self._timer = None
        self._steps = 0
        if tick_ms:
            self._timer = lv.timer_create(lambda t: self._step(), max(1, tick_ms // SPREAD), None)
        if registry is not None:
            # Kept: endpointkit unsubscribes by identity.
            self._listening = registry.subscribe(None, self._changed)
        self.tick()

    def _make_header(self, scope, w):
        """The stretch between Home and the clock: the app's title, and its
        status line here or in a row of its own under the bar."""
        self.title_font = _font_up_to(self.height * 6 // 10)
        self.status_font = _font_up_to(self.height * 4 // 10 + 2)
        hdr = _plain(lv.obj(self.root))
        hdr.set_height(self.height)
        hdr.set_flex_grow(1)
        hdr.remove_flag(lv.obj.FLAG.CLICKABLE)
        hdr.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        self.header = hdr
        t = lv.label(hdr)
        t.set_style_text_font(self.title_font, 0)
        t.set_style_text_color(lv.color_hex(TITLE), 0)
        t.set_long_mode(lv.label.LONG_MODE.DOTS)
        t.set_height(self.title_font.line_height)
        t.set_text("")
        t.align(lv.ALIGN.LEFT_MID, 0, 0)
        self.title = t
        self._title_w = 0
        #: The icon before the title, such as Home's on the home screen, or None.
        self.title_icon = None
        self._title_icon_name = None
        if self.status_below:
            under = _plain(lv.obj(lv.layer_top()))
            under.set_style_bg_opa(lv.OPA.COVER, 0)
            under.set_style_bg_color(lv.color_hex(BACKGROUND), 0)
            under.set_size(w, self.status_font.line_height + 4)
            under.set_pos(0, self.height)
            under.add_flag(lv.obj.FLAG.HIDDEN)
            scope.keep(under)
            self.under = under
        hdr.add_event_cb(lambda e: self._fit_header(), lv.EVENT.SIZE_CHANGED, None)

    def _new_status(self):
        """A fresh status line for the app being opened: the last app may
        have moved or restyled its own."""
        if self.status_line is not None:
            self.status_line.delete()
        parent = self.under if self.status_below else self.header
        st = lv.label(parent)
        st.set_style_text_font(self.status_font, 0)
        st.set_style_text_color(lv.color_hex(MUTED), 0)
        st.set_long_mode(lv.label.LONG_MODE.DOTS)
        st.set_height(self.status_font.line_height)
        st.set_text("")
        if self.status_below:
            st.set_style_max_width(self.under.get_width() - 2 * self._title_x(), 0)
            st.align(lv.ALIGN.LEFT_MID, self._title_x(), 0)
        else:
            st.align(lv.ALIGN.RIGHT_MID, 0, 0)
            st.add_event_cb(lambda e: self._fit_header(), lv.EVENT.SIZE_CHANGED, None)
        self.status_line = st
        return st

    def status_row(self):
        """The running app's status line in the row under the bar, made the
        first time the app asks for it (``scope.status``): the row shows,
        and the app's area gives it room at once, before the app places
        anything from ``scope.rect``. It stays until the next app opens, so
        the area moves once at most, and an app that never asks keeps it."""
        st = self._new_status()
        if not self.is_shown():
            self._under_was = True   # `show` brings it back
        else:
            self.under.remove_flag(lv.obj.FLAG.HIDDEN)
            if self._on_change is not None:
                self._on_change(True)
        return st

    def _title_x(self):
        """Where the title starts on the screen: past Home and the gap."""
        self.root.update_layout()
        return self.header.get_x()

    def open(self, title, status=True, icon=None):
        """Set the bar up for the app being opened: *title* in the header,
        after *icon* (an icon's name) when given, and with *status* a fresh,
        empty status line (in its row under the bar on a narrow screen).
        What the last app put in the header goes. Returns ``(header, status
        line)``; both None on the compact cap, and the status line None
        without *status* or on a narrow screen, where `status_row` makes it
        when the app first asks."""
        if self.header is None:
            return None, None
        self._clear_header()
        self._set_title_icon(icon)
        self.title.set_text(title or "")
        self._title_w = self._text_width(title or "", self.title_font)
        st = None
        if status and not self.status_below:
            st = self._new_status()
        elif self.status_line is not None:
            self.status_line.delete()
            self.status_line = None
        if self.under is not None:
            # Out of sight until the app first asks for it (`status_row`).
            self.under.add_flag(lv.obj.FLAG.HIDDEN)
            self._under_was = False
        self._fit_header()
        return self.header, st

    @staticmethod
    def _text_width(text, font):
        """*text*'s width in *font*, from a label that's thrown away: LVGL's
        text measuring calls differ between its versions."""
        if not text:
            return 0
        m = lv.label(lv.layer_top())
        m.set_style_text_font(font, 0)
        m.set_text(text)
        m.update_layout()
        w = m.get_width()
        m.delete()
        return w

    def _set_title_icon(self, name):
        """Show the icon *name* before the title, or none for None. It is
        the header's second child, made only when the icon changes."""
        if name == self._title_icon_name:
            return
        if self.title_icon is not None:
            self.title_icon.delete()
            self.title_icon = None
        x = 0
        if name:
            img = symbols.image(self.header, name, self.icon, lv.color_hex(TITLE))
            img.move_to_index(1)
            img.align(lv.ALIGN.LEFT_MID, 0, 0)
            self.title_icon = img
            x = self.icon + 6
        self._title_icon_name = name
        self.title.align(lv.ALIGN.LEFT_MID, x, 0)

    def _clear_header(self):
        """Delete what the last app had in the header: its status line, and
        anything it put there. The title, the header's first child, stays,
        and so does the icon before it, the second. LVGL hands back a new
        wrapper for a child, so they're told apart by place, not identity."""
        keep = 1 if self.title_icon is None else 2
        for i in range(self.header.get_child_count() - 1, keep - 1, -1):
            self.header.get_child(i).delete()
        if not self.status_below:
            self.status_line = None   # deleted with the rest

    def _fit_header(self):
        """The title takes what the status line leaves it, ending in dots;
        the status line takes all but `TITLE_MIN` of it (less for a short
        title), and ends in dots past that."""
        hdr = self.header
        hw = hdr.get_width()
        if self.title_icon is not None:
            hw -= self.icon + 6
        if hw <= 0:
            return
        gap = 8
        st = self.status_line
        sw = 0
        if st is not None and st.get_parent() is hdr:
            keep = min(self._title_w, TITLE_MIN)
            st.set_style_max_width(max(0, hw - keep - gap), 0)
            st.update_layout()
            sw = st.get_width() + gap if st.get_text() else 0
        tw = max(0, min(self._title_w, hw - sw))
        if self.title.get_width() != tw:
            self.title.set_width(tw)

    def chrome_height(self):
        """How much of the screen's top the bar takes while it shows: the
        bar, and the status line's row under it when that's out."""
        if not self.is_shown() or self.compact:
            return 0
        if self.under is not None and not self.under.has_flag(lv.obj.FLAG.HIDDEN):
            return self.height + self.under.get_height()
        return self.height

    def default_items(self):
        """The built-in items this device has: the clock, and with endpointkit
        the network, Bluetooth, audio out and casting, the battery when the
        board has one, a ringing alarm or call, an armed alarm, a file
        coming in over Bluetooth, and Link alerts."""
        out = [clock_item(ampm=not self.compact)]
        if self.registry is not None:
            out.append(net_item(self.registry))
            if not self.compact:
                out.append(bluetooth_item(self.registry))
                out.append(audio_item(self.registry, lambda: self._picker("audio.out")))
                out.append(cast_item(self.registry, lambda: self._picker("cast.target")))
        source = board_battery()
        if source is not None:
            out.append(battery_item(source))
        out.append(ringing_item(self.on_ringing, caller=not self.compact))
        out.append(alarm_item())
        out.append(received_item(text=not self.compact))
        out.append(link_item(text=not self.compact, on_click=self.on_link))
        return out

    def _button(self, icon_name, on_click):
        b = _plain(lv.button(self.root))
        b.set_style_shadow_width(0, 0)
        b.set_size(self.height + 12 if not self.compact else HEIGHT + 8, self.height)
        symbols.image(b, icon_name, self.icon, lv.color_hex(FOREGROUND)).center()
        b.add_event_cb(lambda e: on_click(), lv.EVENT.CLICKED, None)
        self.group.add_obj(b)
        return b

    def quick_ready(self):
        """Whether the bar opens quick settings now."""
        if self.on_quick is None:
            return False
        return self.has_quick is None or bool(self.has_quick())

    def _cap_tapped(self):
        if self.quick_ready():
            self.on_quick()
        else:
            self._picker(None)

    def _picker(self, kind):
        if self.on_picker is not None:
            self.on_picker(kind)

    # -- items -----------------------------------------------------------------

    def add(self, item, owner=None):
        """Show *item*; with *owner*, an app's scope, it goes when the app closes.
        An item of the same name is replaced. Returns *item*."""
        self.remove(item.name)
        self.items.append(item)
        if owner is not None:
            owner.on_close(lambda: self.remove(item.name))
        self._draw(item, force=True)
        return item

    def remove(self, name):
        """Take the item called *name* off the bar, if it's there."""
        self.items = [i for i in self.items if i.name != name]
        shown = self._shown.pop(name, None)
        if shown is not None:
            if name == "link" and shown[0].get_parent() == lv.layer_top():
                scope.unkeep(shown[0])
            shown[0].delete()

    def status(self):
        """``[(name, icon, text)]`` for each item showing something, in the
        order they were added, which the full bar shows from its right edge
        in: what an app with its own bar draws."""
        out = []
        for item in self.items:
            shown = self._shown.get(item.name)
            if shown is not None and shown[3] is not None:
                out.append((item.name, shown[3][0], shown[3][1]))
        return out

    def tick(self):
        """Poll endpointkit and redraw each item that is due and changed.
        For a bar made with ``tick_ms=0``, whose caller ticks it."""
        if self.registry is not None:
            self.registry.poll()
        self._redraw()

    def _step(self):
        # The bar's own timer: a share of the providers each time, and the
        # items once a tick.
        if self.registry is not None:
            self.registry.poll(spread=SPREAD)
        self._steps += 1
        if self._steps >= SPREAD:
            self._steps = 0
            self._redraw()

    def _redraw(self):
        if self.quick is not None:
            hidden = self.quick.has_flag(lv.obj.FLAG.HIDDEN)
            if hidden == self.quick_ready():
                if hidden:
                    self.quick.remove_flag(lv.obj.FLAG.HIDDEN)
                else:
                    self.quick.add_flag(lv.obj.FLAG.HIDDEN)
        for item in self.items:
            if self._ticks % item.every == 0:
                self._draw(item)
        self._ticks += 1

    def _changed(self, event, kind):
        # A choice or a state moved: the network and radio items see it now.
        for item in self.items:
            if item.name in ("net", "bluetooth", "audio"):
                self._draw(item)

    def _draw(self, item, force=False):
        try:
            value = item.read()
        except Exception as exc:  # noqa: BLE001 - one item can't stop the bar
            if hasattr(sys, "print_exception"):
                sys.print_exception(exc)
            print("bar: item %r failed: %r" % (item.name, exc))
            value = None
        shown = self._shown.get(item.name)
        floating = (item.name == "link" and item.on_click is not None and value is not None
                    and value[0] != "hearing" and not self.is_shown())
        if shown is not None and shown[3] == value and not force:
            if item.name != "link" or (shown[0].get_parent() == lv.layer_top()) == floating:
                return
        if shown is not None:
            if item.name == "link" and shown[0].get_parent() == lv.layer_top():
                scope.unkeep(shown[0])
            shown[0].delete()
            del self._shown[item.name]
        if value is None:
            # A hidden stand-in keeps the item's place; flex leaves no gap for it.
            box = _plain(lv.obj(self.right))
            box.set_size(0, 0)
            box.add_flag(lv.obj.FLAG.HIDDEN)
            self._place(item, box, self.right)
            self._shown[item.name] = [box, None, None, None]
            return
        icon_name, text = value
        parent = self.left if item.name == "clock" and self.left is not None else self.right
        if floating:
            parent = lv.layer_top()
        box = _plain(lv.obj(parent))
        box.set_size(lv.SIZE_CONTENT, self.height)
        box.set_flex_flow(lv.FLEX_FLOW.ROW)
        box.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        box.set_style_pad_column(2, 0)
        img = label = None
        if icon_name:
            img = symbols.image(box, icon_name, self.icon, lv.color_hex(FOREGROUND))
        if text:
            label = lv.label(box)
            label.set_text(text)
            # On the label itself: the theme gives every plain object its own
            # text colour, so the bar's wouldn't reach it.
            label.set_style_text_color(lv.color_hex(FOREGROUND), 0)
        if item.on_click is not None and (not self.compact or item.name == "link"):
            box.add_flag(lv.obj.FLAG.CLICKABLE)
            box.add_event_cb(lambda e: item.on_click(), lv.EVENT.CLICKED, None)
            self.group.add_obj(box)
        else:
            box.remove_flag(lv.obj.FLAG.CLICKABLE)
            box.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        if floating:
            # Keep incoming Link alerts tappable over apps that hide the bar.
            box.set_style_bg_color(lv.color_hex(BACKGROUND), 0)
            box.set_style_bg_opa(lv.OPA.COVER, 0)
            box.set_style_pad_hor(8, 0)
            box.align(lv.ALIGN.TOP_MID, 0, 4)
            scope.keep(box)
        else:
            self._place(item, box, parent)
        self._shown[item.name] = [box, img, label, value]

    def _place(self, item, box, parent):
        """Keep the items in the order they were added: on the full bar from
        the right edge in, so the clock is nearest the connections button
        and an app's own item is furthest from it; on the cap from the left."""
        from_right = self.left is None
        index = 0
        after = False
        for other in self.items:
            if other is item:
                after = True
                continue
            shown = self._shown.get(other.name)
            if shown is not None and shown[0].get_parent() == parent and after == from_right:
                index += 1
        box.move_to_index(index)

    # -- showing ---------------------------------------------------------------

    def is_shown(self):
        return not self.root.has_flag(lv.obj.FLAG.HIDDEN)

    def hide(self):
        """Hide the bar until `show`: the app's area grows to the whole screen."""
        if self.is_shown():
            self.root.add_flag(lv.obj.FLAG.HIDDEN)
            if self.under is not None:
                self._under_was = not self.under.has_flag(lv.obj.FLAG.HIDDEN)
                self.under.add_flag(lv.obj.FLAG.HIDDEN)
            if self._on_change is not None:
                self._on_change(False)

    def show(self):
        """Show the bar again; the app's area gives it back its strip."""
        if not self.is_shown():
            self.root.remove_flag(lv.obj.FLAG.HIDDEN)
            if self.under is not None and getattr(self, "_under_was", False):
                self.under.remove_flag(lv.obj.FLAG.HIDDEN)
            if self._on_change is not None:
                self._on_change(True)

    def set_home(self, visible):
        """Show the Home button or not (the Shell hides it on the home screen)."""
        if self.home is not None:
            if visible:
                self.home.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                self.home.add_flag(lv.obj.FLAG.HIDDEN)

    def close(self):
        """Stop the timer and listening, and delete the bar."""
        if self._timer is not None:
            self._timer.delete()
            self._timer = None
        if self._listening is not None:
            self.registry.unsubscribe(self._listening)
            self._listening = None
        self.remove("link")
        scope.unkeep(self.root)
        self.root.delete()
        if self.under is not None:
            scope.unkeep(self.under)
            self.under.delete()
