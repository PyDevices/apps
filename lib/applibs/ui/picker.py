# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The picker: one screen to choose every connection the device has.

It opens over the running app, on ``lv.layer_top()``, so an app keeps
playing while you move its audio. It opens on Devices and the groups below
them. A device's page has a tick for each service you can use or be over
that connection. When you see Pair new device, tap it to find Bluetooth
devices, then open one to pair and choose its services. Open a kind to
choose among its enabled devices; tap
Add a device to return to the Devices list. A kind that takes one endpoint at
a time moves the choice to what you tap; one that takes many adds or drops
it. The Shell makes one::

    shell.open_picker()             # Devices and groups
    shell.open_picker("audio.out")  # straight to one kind
    shell.open_picker("keys.out", only=("usb-device-keys-out",))   # its USB endpoints

The kinds endpointkit puts in `SETTINGS <endpointkit.SETTINGS>`, such as
network, keyboards, storage and the assistant, stay outside the groups.
Settings opens their kind pages directly, or opens This board and USB port
for the board's Bluetooth and USB roles. Back closes the picker from those
pages. Pass *only* to limit a kind page to the named providers.

Choices are endpointkit's, for the whole device, so a script or another app
sees them at once. While the picker is open it polls endpointkit, so what you
plug in, pair or discover shows up as it's found. A choice that would stop
something sharing its hardware asks first. Pairing a device leaves its
service ticks off. You can still join a Wi-Fi network from its kind page.
The on-screen keyboard opens when a device or network asks for a PIN or password.
One the browser asks about itself (a page's "Allow MIDI", whose ``caps``
say ``grant``) pairs at the tap, so the browser's own question opens while
the tap still counts as the person's.
A kind an app has pinned says so: the device's choice is kept for when the
app lets go.

Everything is in an LVGL focus group too, and while the picker is open every
keypad and encoder works it (`applibs.app.keys.focus`), so an encoder or a gamepad
can. The functions above the class (`groups`, `kinds`, `summary`,
`rows`, `toggle`) are the picker without the screen, for a script.
"""

import endpointkit
import lvgl as lv
from multimer import ticks_diff, ticks_ms
from applibs.ui import symbols

from applibs.app import connections, keys, scope, shell
from . import devices as _devices

#: The icon a kind gets when icons hasn't the one endpointkit names.
OTHER_ICON = "cable"

#: Each of Connections' groups' icon, a Material Symbols name.
GROUP_ICONS = {"Sound": "volume_up", "MIDI": "piano", "Screens": "cast", "Links": "hub"}

#: Kinds listed first inside their group, in this order: what the device
#: sends before what it takes in. Every other kind follows in endpointkit's order.
GROUP_FIRST = {"MIDI": ("midi.out", "midi.in")}

#: What an empty list says.
NOTHING = "Nothing to connect to here."
#: What an empty Connections says when it can open Settings, where the
#: network, keyboards and storage are set.
IN_SETTINGS = "Nothing to connect to here. The network, keyboards and storage are set in Settings."

#: How often, in milliseconds, the open picker asks endpointkit for news.
POLL_MS = 250

# Give both the 10-second HID scans and Classic audio inquiry time to finish.
_SEARCH_MS = 12000
_BT = ("bt", "ble")
_HID = ("keys", "pointer", "gamepad")
_PAIR_HELP = "Put your device in pairing mode."

_STATES = {
    endpointkit.AVAILABLE: "",
    endpointkit.CONNECTED: "Connected",
    endpointkit.NEEDS_PAIRING: "Needs pairing",
    endpointkit.UNAVAILABLE: "Unavailable",
}


def _audio_pair_provider(registry):
    # Both profiles share the same inquiry. Prefer stereo output when present.
    providers = registry.providers("audio.out")
    for name in ("bt-out", "bt-headset-out"):
        for provider in providers:
            if provider.name == name and provider.transport == "bt":
                return provider


def _bluetooth_pair_provider(provider):
    return provider.pairs and provider.transport in _BT and provider.kind in _HID


def can_pair_bluetooth(registry):
    """Return whether *registry* can find Bluetooth input or audio devices."""
    return _audio_pair_provider(registry) is not None or any(
        _bluetooth_pair_provider(p) for p in registry.providers())


def title(kind):
    """What the picker calls *kind*: endpointkit's title, "Audio out" for ``audio.out``."""
    return endpointkit.title(kind)


def icon(kind):
    """The icon name of *kind*'s icon: endpointkit's, or `OTHER_ICON`
    when icons hasn't that one."""
    name = endpointkit.icon(kind)
    return name if symbols.has(name) else OTHER_ICON


def kinds(registry, group=None):
    """The kinds *registry* has providers for, in the order endpointkit knows
    them: every one, or those in *group* ("Sound"), with the group's
    `GROUP_FIRST` kinds leading."""
    have = [p.kind for p in registry.providers()]
    found = [k for k in endpointkit.kinds() if k in have and (group is None or endpointkit.group(k) == group)]
    if group is None:
        return found
    first = [k for k in GROUP_FIRST.get(group, ()) if k in found]
    return first + [k for k in found if k not in first]


def groups(registry):
    """Connections' groups *registry* has providers in, in their order: the
    first page's rows. A kind in Settings is in none of them."""
    have = [endpointkit.group(k) for k in kinds(registry)]
    return [g for g in endpointkit.GROUPS if g in have]


def group_icon(group):
    """The icon name of *group*'s row."""
    name = GROUP_ICONS.get(group, OTHER_ICON)
    return name if symbols.has(name) else OTHER_ICON


def group_summary(registry, group):
    """One line on what *group* uses now: what's chosen in each of its kinds,
    or the kinds' titles when nothing is."""
    found = kinds(registry, group)
    chosen = [summary(registry, k) for k in found if registry.selection(k)]
    if chosen:
        return ", ".join(chosen)
    return ", ".join(title(k) for k in found)


def _from(only, endpoint_id):
    """True when *endpoint_id* is from one of the providers named in *only*,
    or *only* is None."""
    return only is None or endpoint_id.split(":", 1)[0] in only


def summary(registry, kind, only=None):
    """One line on what *kind* uses now: a label, "2 chosen", "Nothing chosen",
    and whose pin it is when an app has pinned it. With *only*, a collection
    of provider names, it counts only what those providers found."""
    ids = [i for i in registry.selection(kind) if _from(only, i)]
    if not ids:
        text = "Nothing chosen"
    elif len(ids) == 1:
        ep = registry.find(ids[0])
        text = ep.label if ep is not None else "Waiting for it"
    else:
        text = "%d chosen" % len(ids)
    pin = registry.pinned(kind)
    if pin is not None:
        text = "%s (pinned by %s)" % (text, pin[0])
    return text


def rows(registry, kind, only=None, enabled_only=False):
    """The endpoints of *kind*, as ``(endpoint, chosen, detail)``: every
    provider's, or with *only* those of the providers it names. With
    *enabled_only*, a device's endpoints must be enabled to appear.

    *chosen* is True for the device's choice (not a pin's), and *detail* is
    the state worth saying ("Connected", "Needs pairing") with the provider's
    last error after it. An endpoint can say more through its ``caps``: an
    unavailable one's ``why`` replaces "Unavailable", as a ``grant`` one's
    (tapped to ask or to look) replaces "Needs pairing", and a connected
    one's ``url`` (a mirror's address) is shown as the place to open, or
    its ``detail`` (OSC's "Send to <address>, port 8000") as it is. A chosen
    endpoint that isn't found yet is left out: `summary` says "Waiting for it".
    """
    chosen = registry.chosen(kind)
    enabled = registry.enabled(kind) if enabled_only else None
    out = []
    for ep in registry.endpoints(kind):
        if not _from(only, ep.id):
            continue
        # Local endpoints have no device page, and a browser grant is a device
        # with nothing to tick: its tap asks the browser.
        if (enabled is not None and ep.device and ep.provider.transport and ep.id not in enabled
                and not ep.caps.get("grant")):
            continue
        out.append((ep, ep.id in chosen, _endpoint_detail(ep)))
    return out


def _endpoint_detail(ep):
    detail = _STATES.get(ep.state, ep.state)
    why = ep.caps.get("why")
    url = ep.caps.get("url")
    if why and (ep.state == endpointkit.UNAVAILABLE or ep.caps.get("grant")):
        detail = why
    elif ep.state == endpointkit.CONNECTED and url:
        detail = "Open %s%s" % (url, ", someone is viewing" if ep.caps.get("viewing") else "")
    elif ep.state == endpointkit.CONNECTED and ep.caps.get("detail"):
        detail = ep.caps["detail"]
    if ep.error:
        detail = ("%s: %s" % (detail, ep.error)) if detail else ep.error
    return detail


def toggle(registry, kind, endpoint_id, confirm=False):
    """What tapping *endpoint_id* does: the new choice for *kind*, made.

    A `ONE` kind moves its choice there (tapping the chosen one keeps it); a
    `MANY` kind adds it or drops it. Returns the ids now chosen.

    Raises:
        endpointkit.Conflict: as `Registry.select` does, with nothing changed.
    """
    ids = registry.chosen(kind)
    if endpointkit.KINDS[kind] == endpointkit.ONE:
        ids = [endpoint_id]
    elif endpoint_id in ids:
        ids = [i for i in ids if i != endpoint_id]
    else:
        ids = ids + [endpoint_id]
    registry.select(kind, ids, confirm=confirm)
    return registry.chosen(kind)


class Picker:
    """The picker overlay: made hidden, shown by `open`.

    Args:
        registry (endpointkit.Registry): whose choices it shows; the
            device's (endpointkit's own) when None.
        parent: the LVGL object it covers; the board's top layer
            (`applibs.app.shell.layer_top`) when None, so it opens on the
            board's screen while an app is on a second screen.
        poll_ms (int): how often the open picker polls the registry, or 0
            to leave polling to someone else.
        settings: a function that opens the Settings app. An empty
            Connections then says what is set there, with a button to it.
        opens: ``opens(kind, endpoint)``, called when a tap chooses
            *endpoint*, to open what shows it (a serial port's terminal, a
            phone's photos). When it returns True the picker closes, so
            what it opened is in view.
    """

    def __init__(self, registry=None, parent=None, poll_ms=POLL_MS, settings=None, opens=None):
        self.registry = registry if registry is not None else endpointkit.registry
        self._settings = settings
        self._opens = opens
        self.kind = None   # the kind on show, or None for a list
        self.only = None   # the provider names the kind on show is limited to, or None
        self.section = None   # the group whose kinds are listed, or None for the groups
        self.group = lv.group_create()
        self.asking = None   # the question (a conflict, pairing), while it's open
        self.typing = None   # the pairing question's password or PIN field
        self.said = None   # what an empty list says, while it's on show
        self._device = None
        self._direct_device = False
        self._pairing = False
        self._pair_from_settings = False
        self._pair_providers = ()
        self._search_at = None
        self._audio_provider = None
        self._audio_radio = None
        self._audio_started = False
        self._pair_error = ""
        self._batch = None
        self._dirty = False
        self._timer = None
        self._listening = None   # the callback subscribed, while open
        self._poll_ms = poll_ms

        root = lv.obj(parent if parent is not None else shell.layer_top())
        root.set_size(lv.pct(100), lv.pct(100))
        root.set_style_radius(0, 0)
        root.set_style_pad_all(0, 0)
        root.set_style_border_width(0, 0)
        root.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        root.add_flag(lv.obj.FLAG.HIDDEN)
        # It outlives the app running when it was first opened.
        scope.keep(root)
        self.root = root

        bar = lv.obj(root)
        bar.set_size(lv.pct(100), lv.SIZE_CONTENT)
        bar.set_style_pad_all(4, 0)
        bar.set_style_radius(0, 0)
        bar.set_style_border_width(0, 0)
        bar.remove_flag(lv.obj.FLAG.SCROLLABLE)
        # A row, so the heading has only the room between the buttons and
        # wraps there on a narrow screen instead of running under them.
        bar.set_flex_flow(lv.FLEX_FLOW.ROW)
        bar.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        bar.set_style_pad_column(4, 0)
        self.back = lv.button(bar)
        symbols.image(self.back, "arrow_back", 24).center()
        self.back.set_size(44, 40)
        self.back.add_event_cb(lambda e: self.go_back(), lv.EVENT.CLICKED, None)
        self.heading = lv.label(bar)
        self.heading.set_flex_grow(1)
        self.heading.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.heading.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        self.scan = lv.button(bar)
        symbols.image(self.scan, "refresh", 24).center()
        self.scan.set_size(44, 40)
        self.scan.add_event_cb(lambda e: self._rescan(), lv.EVENT.CLICKED, None)
        self.close_button = lv.button(bar)
        symbols.image(self.close_button, "close", 24).center()
        self.close_button.set_size(44, 40)
        self.close_button.add_event_cb(lambda e: self.close(), lv.EVENT.CLICKED, None)

        self.note = lv.label(root)
        self.note.set_width(lv.pct(100))
        self.note.set_style_pad_hor(8, 0)
        self.note.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.list = lv.list(root)
        self.list.set_width(lv.pct(100))
        self.list.set_flex_grow(1)
        self.list.set_style_radius(0, 0)
        self.list.set_style_border_width(0, 0)

    # -- opening and closing ----------------------------------------------------

    def is_open(self):
        return not self.root.has_flag(lv.obj.FLAG.HIDDEN)

    def open(self, kind=None, only=None, device=None):
        """Show Devices and groups, a kind's page, or the page for a device id.

        *only* limits a kind's list to the providers it names.
        """
        self._dismiss()
        if self._listening is None:
            # Kept: endpointkit unsubscribes by identity, and each
            # self._changed is a new bound method.
            self._listening = self.registry.subscribe(None, self._changed)
        if self._poll_ms and self._timer is None:
            self._timer = lv.timer_create(lambda t: self.tick(), self._poll_ms, None)
        if self.root.has_flag(lv.obj.FLAG.HIDDEN):
            # Every keypad and encoder works the picker while it's open.
            keys.focus(self.group)
        self.root.remove_flag(lv.obj.FLAG.HIDDEN)
        self.root.move_foreground()
        self.section = None
        self.only = only if kind is not None else None
        if device is not None:
            self.show_device(device)
            self._direct_device = True
        else:
            self.show(kind)

    def close(self):
        """Hide it; the choices made stay made."""
        self._dismiss()
        self._leave_pairing()
        self._leave_device()
        if self._listening is not None:
            self.registry.unsubscribe(self._listening)
            self._listening = None
        if self._timer is not None:
            self._timer.delete()
            self._timer = None
        if not self.root.has_flag(lv.obj.FLAG.HIDDEN):
            keys.release(self.group)
        self.root.add_flag(lv.obj.FLAG.HIDDEN)

    def tick(self):
        """Poll the registry and redraw what changed; the open picker's timer calls it.

        A provider with a ``look()`` is told its list is on show, so one whose
        searching makes the device wait (medialink's peers) searches only now.
        """
        if self.kind is not None:
            for provider in self.registry.providers(self.kind):
                if self.only is not None and provider.name not in self.only:
                    continue
                look = getattr(provider, "look", None)
                if look is not None:
                    look()
        self.registry.poll()
        if self._search_at is not None:
            self._advance_search()
        self._connection_note()
        if self._dirty and self.asking is None:
            self._draw()

    def _changed(self, event, kind):
        if self.kind is None or kind == self.kind:
            self._dirty = True

    # -- the pages --------------------------------------------------------------

    def show_group(self, group):
        """Draw *group*'s kinds ("Sound"), or the list of groups when None."""
        self.section = group
        self.only = None
        self.show(None)

    def go_back(self):
        """What the back button does: from a kind to its group's list (or the
        groups, when the group has only that kind), and from a group to the
        groups. Back closes the picker from a Settings kind or a device
        opened directly."""
        if self._direct_device or self._pair_from_settings:
            self.close()
            return
        if self.kind is None:
            self.show_group(None)
            return
        group = endpointkit.group(self.kind)
        if group not in endpointkit.GROUPS:
            self.close()
        elif len(kinds(self.registry, group)) > 1:
            self.show_group(group)
        else:
            self.show_group(None)

    def show_device(self, id):
        """Draw the service ticks for the device with this id."""
        self._leave_pairing()
        if self._device != id:
            self._leave_device()
            self._device = id
            device = self.registry.find_device(id)
            # CircuitPython applies USB at a reset, so ticks take effect as they are made.
            if (device is not None and device.transport == "usb"
                    and not (_devices._CIRCUITPYTHON and id == _devices._USB_PORT)):
                self._batch = self.registry.batch()
                self._batch.__enter__()
        self.kind = self.section = self.only = None
        self._draw()

    def _leave_device(self):
        if self._device is not None:
            self._dismiss()
        self._device = None
        self._direct_device = False
        if self._batch is not None:
            batch = self._batch
            self._batch = None
            batch.__exit__(None, None, None)

    def _tick_device(self, service, role, on, confirm=False):
        scroll = self.list.get_scroll_y()
        try:
            _devices._tick(self.registry, self._device, service, role, on=on, confirm=confirm)
        except endpointkit.Conflict as conflict:
            ep = _devices._service_endpoint(self.registry, self._device, service, role)
            if ep is not None:
                self._ask(conflict, ep.id, lambda: self._tick_device(service, role, on, confirm=True))
                return
        except ValueError:
            # A service can disappear between drawing it and tapping it.
            if _devices._service_endpoint(self.registry, self._device, service, role) is not None:
                raise
        self._draw()
        self.list.scroll_to_y(scroll, False)

    def show(self, kind):
        """Draw one kind's endpoints, or with *kind* None the list on show:
        the groups, or the kinds of the group `show_group` chose."""
        self._leave_pairing()
        self._leave_device()
        self.kind = kind
        self._draw()

    def open_pairing(self):
        """Open Bluetooth pairing from Settings. Back returns to Settings."""
        if not self.is_open():
            self.open()
        else:
            self._leave_pairing()
            self._leave_device()
            self.kind = self.section = self.only = None
        self._show_pairing(from_settings=True)

    def _show_pairing(self, from_settings=False):
        self._pairing = True
        self._pair_from_settings = from_settings
        self._start_search()

    def _start_search(self):
        self._pair_error = ""
        self._pair_providers = tuple(p for p in self.registry.providers()
                                     if p.pairs and (not self._pair_from_settings or _bluetooth_pair_provider(p)))
        self._audio_provider = _audio_pair_provider(self.registry)
        if self._audio_provider is not None:
            import btclassic

            self._audio_radio = btclassic.Bluetooth()
        self._audio_started = False
        if self._audio_radio is not None or any(_bluetooth_pair_provider(p) for p in self._pair_providers):
            self._search_at = ticks_ms()
        # Start discovery in the tap so a browser provider can open its chooser.
        self._discover(True)
        if self._search_at is not None:
            self._advance_search()
        self._draw()

    def _discover(self, on):
        for provider in self._pair_providers:
            try:
                provider.discover(on)
            except (OSError, ValueError) as error:
                action = "start" if on else "stop"
                detail = str(error) or type(error).__name__
                self._pair_error = "Can't %s searching: %s" % (action, detail)

    def _advance_search(self):
        now = ticks_ms()
        expired = ticks_diff(now, self._search_at) >= _SEARCH_MS
        radio = self._audio_radio
        if radio is not None and not self._audio_started:
            # Audio and Classic HID share one inquiry. Wait until HID is done.
            if not radio.active() or not radio.inquiring():
                self._audio_started = True
                self.registry.refresh(self._audio_provider.kind)
                self._search_at = now
                return
            if expired:
                self._pair_error = "Bluetooth is busy. Try searching again."
        if expired:
            self._stop_search()
            self._dirty = True

    def _stop_audio_scan(self):
        radio = self._audio_radio
        if self._audio_started and radio.active() and radio.inquiring():
            radio.inquiry(0)

    def _stop_search(self):
        if self._search_at is not None:
            self._stop_audio_scan()
        self._search_at = None
        self._discover(False)
        self._pair_providers = ()

    def _leave_pairing(self):
        if self._pairing:
            self._pairing = False
            self._pair_from_settings = False
            self._dismiss()
            self._stop_search()
            self._audio_provider = self._audio_radio = None
            self._audio_started = False

    def _draw_pairing(self):
        self.heading.set_text("Pair new device")
        self.back.remove_flag(lv.obj.FLAG.HIDDEN)
        self.scan.add_flag(lv.obj.FLAG.HIDDEN)
        transports = _devices._pairing_transports(self.registry)
        if self._pair_from_settings:
            transports &= set(_BT)
        peers = _devices._pairing_devices(self.registry, transports)
        if self._pair_from_settings:
            peers = [d for d in peers if any(item.kind in _HID for item in d.services)]
        searching = self._search_at is not None
        bluetooth = self._audio_provider is not None or any(
            _bluetooth_pair_provider(p) for p in self.registry.providers())
        if bluetooth:
            self._say(("Searching... " if searching else "") + _PAIR_HELP)
            if searching:
                self._row(None, "Stop searching", None, lambda e: self.go_back())
            else:
                self._row(None, "Search again", None, lambda e: self._start_search())
        elif not peers:
            self._say(_PAIR_HELP)
        if self._pair_error:
            self.list.add_text(self._pair_error)
        for device in peers:
            self._row(None, device.name, _devices._pairing_detail(self.registry, device),
                      lambda e, id=device.id: self._choose_peer(id))
        if self._audio_started and self._audio_radio.active():
            paired = {bytes(addr) for addr in self._audio_radio.paired()}
            seen = {bytes(addr) for addr, _, _, _ in self._audio_radio.found()} - paired
            for ep in self.registry.endpoints(self._audio_provider.kind):
                if (ep.provider is self._audio_provider and ep.state == endpointkit.AVAILABLE
                        and bytes.fromhex(ep.local_id) in seen):
                    label = ep.caps.get("device_name", ep.label)
                    self._row(None, label, "Bluetooth audio", lambda e, id=ep.id: self._connect_audio(id))

    def _connect_audio(self, endpoint_id, confirm=False):
        # The audio provider authenticates when it connects the chosen output.
        ep = self.registry.find(endpoint_id)
        self._stop_search()
        if ep is None:
            self._draw()
            return
        try:
            self.registry.select(ep.kind, ep.id, confirm=confirm)
        except endpointkit.Conflict as conflict:
            self._draw()
            self._ask(conflict, ep.id, lambda: self._connect_audio(ep.id, confirm=True))
            return
        if ep.error:
            self._pair_error = ep.error
            self._draw()
        else:
            direct = self._pair_from_settings
            self.show_device(ep.device)
            self._direct_device = direct

    def _draw(self):
        kind = self.kind
        self._dirty = False
        self.said = None
        self.list.clean()
        self.group.remove_all_objs()
        if self._pairing:
            self._draw_pairing()
        elif self._device is not None:
            _devices._page(self, self._device, _endpoint_detail)
        elif kind is None:
            self.scan.add_flag(lv.obj.FLAG.HIDDEN)
            if self.section is None:
                self.heading.set_text("Connections")
                self.back.add_flag(lv.obj.FLAG.HIDDEN)
                paired = _devices._device_rows(self.registry)
                bluetooth = can_pair_bluetooth(self.registry)
                can_pair = bluetooth or bool(_devices._pairing_transports(self.registry))
                if paired or can_pair:
                    self.list.add_text("Devices")
                if can_pair:
                    self._row("bluetooth" if bluetooth else None,
                              "Pair new device", None, lambda e: self._show_pairing())
                for device, detail in paired:
                    row = self._row(None, device.name, detail, lambda e, id=device.id: self.show_device(id))
                    if device.state == endpointkit.UNAVAILABLE:
                        row.set_style_opa(lv.OPA._60, 0)
                found = groups(self.registry)
                if (paired or can_pair) and found:
                    self.list.add_text("Where it goes")
                for g in found:
                    inside = kinds(self.registry, g)
                    if len(inside) == 1:
                        go = lambda e, k=inside[0]: self.show(k)
                    else:
                        go = lambda e, g=g: self.show_group(g)
                    self._row(group_icon(g), g, group_summary(self.registry, g), go)
                if not found:
                    if not (paired or can_pair):
                        self._say(IN_SETTINGS if self._settings is not None else NOTHING)
                    if self._settings is not None:
                        self._row("settings", "Settings", None, lambda e: self.open_settings())
            else:
                self.heading.set_text(self.section)
                self.back.remove_flag(lv.obj.FLAG.HIDDEN)
                found = kinds(self.registry, self.section)
                for k in found:
                    self._row(icon(k), title(k), summary(self.registry, k), lambda e, k=k: self.show(k))
                if not found:
                    self._say(NOTHING)
        else:
            self.heading.set_text(title(kind))
            self.back.remove_flag(lv.obj.FLAG.HIDDEN)
            self.scan.remove_flag(lv.obj.FLAG.HIDDEN)
            filtered = self.only is None and endpointkit.group(kind) in ("Sound", "MIDI", "Screens")
            transports = _devices._pairing_transports(self.registry)
            pairing = {device.id for device in _devices._pairing_devices(self.registry, transports)}
            found = rows(self.registry, kind, self.only, enabled_only=filtered)
            found = [(ep, chosen, detail) for ep, chosen, detail in found
                     if _devices._listed_with_kind(ep, pairing)]
            for ep, chosen, detail in found:
                self._row("check" if chosen else None, ep.label, detail,
                          lambda e, i=ep.id: self.choose(i))
            if not found:
                self._say("Nothing found yet.")
            if filtered or any(p.transport in transports and (self.only is None or p.name in self.only)
                               for p in self.registry.providers(kind)):
                self._row(None, "Add a device", None, lambda e: self.show_group(None))
        self._connection_note()
        self.group.add_obj(self.close_button)
        if kind is not None or self.section is not None or self._device is not None or self._pairing:
            self.group.add_obj(self.back)
        if kind is not None or self._device is not None:
            self.group.add_obj(self.scan)

    def _connection_note(self):
        """Show the line over the list: an app's own choice for this kind, or
        why USB host startup was refused."""
        status = ""
        pin = self.registry.pinned(self.kind) if self.kind is not None else None
        if pin is not None:
            status = "%s is using its own choice while it runs. Yours is kept for after." % pin[0]
        elif (not self._pairing and self._device is None and self.registry is endpointkit.registry
              and (self.kind is not None or self.section is None)):
            status = connections.usb_host_status(self.kind)
        if status:
            if self.note.get_text() != status:
                self.note.set_text(status)
            self.note.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.note.add_flag(lv.obj.FLAG.HIDDEN)

    def _say(self, text):
        self.said = text
        self.list.add_text(text)

    def open_settings(self):
        """Close the picker and open Settings, from an empty Connections."""
        self.close()
        self._settings()

    def _row(self, icon_name, text, detail, on_click):
        b = self.list.add_button(None, None)
        b.set_style_pad_ver(6, 0)
        b.set_flex_flow(lv.FLEX_FLOW.ROW)
        b.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        slot = lv.obj(b)
        slot.set_size(24, 24)
        slot.set_style_bg_opa(lv.OPA.TRANSP, 0)
        slot.set_style_border_width(0, 0)
        slot.set_style_pad_all(0, 0)
        slot.remove_flag(lv.obj.FLAG.CLICKABLE)
        if icon_name:
            # The row's own text colour: the white default vanishes on a light theme.
            symbols.image(slot, icon_name, 24, b.get_style_text_color(0)).center()
        words = lv.obj(b)
        words.set_flex_grow(1)
        words.set_height(lv.SIZE_CONTENT)
        words.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        words.set_style_bg_opa(lv.OPA.TRANSP, 0)
        words.set_style_border_width(0, 0)
        words.set_style_pad_all(0, 0)
        words.remove_flag(lv.obj.FLAG.CLICKABLE)
        words.remove_flag(lv.obj.FLAG.SCROLLABLE)
        words.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        # Each line wraps at the row's width: a long name ("baby-monitor
        # (camera over Wi-Fi)") is read whole on a narrow screen.
        name = lv.label(words)
        name.set_width(lv.pct(100))
        name.set_long_mode(lv.label.LONG_MODE.WRAP)
        name.set_text(text)
        if detail:
            small = lv.label(words)
            small.set_width(lv.pct(100))
            small.set_long_mode(lv.label.LONG_MODE.WRAP)
            small.set_text(detail)
            small.set_style_text_opa(lv.OPA._70, 0)
        b.add_event_cb(on_click, lv.EVENT.CLICKED, None)
        self.group.add_obj(b)
        return b

    # -- choosing ---------------------------------------------------------------

    def choose(self, endpoint_id, confirm=False):
        """Tap *endpoint_id* on the kind on show; a conflict, or one that
        needs pairing, opens a question first."""
        kind = self.kind
        ep = self.registry.find(endpoint_id)
        if ep is not None and ep.state == endpointkit.NEEDS_PAIRING:
            if ep.caps.get("grant") and not ep.asks:
                self._pair(endpoint_id, None)
            else:
                self._ask_pair(ep)
            return
        was = self.registry.chosen(kind)
        try:
            now = toggle(self.registry, kind, endpoint_id, confirm=confirm)
        except endpointkit.Conflict as c:
            self._ask(c, endpoint_id)
            return
        if self._opens is not None and endpoint_id in now and endpoint_id not in was:
            ep = self.registry.find(endpoint_id)
            if ep is not None and self._opens(kind, ep):
                self.close()
                return
        self.show(kind)

    def _ask(self, conflict, endpoint_id, accept=None):
        self._dismiss()
        box = lv.msgbox(self.root)
        box.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)   # over the page, not in its column
        box.center()
        ep = self.registry.find(endpoint_id)
        box.add_title("Stop %s?" % ", ".join(e.label for e in conflict.stops))
        box.add_text("%s uses the same hardware (%s)." % (
            ep.label if ep is not None else endpoint_id, ", ".join(conflict.resources)))
        go = box.add_footer_button("Stop it")
        no = box.add_footer_button("Cancel")
        if accept is None:
            accept = lambda: self.choose(endpoint_id, confirm=True)
        go.add_event_cb(lambda e: self._accept(accept), lv.EVENT.CLICKED, None)
        no.add_event_cb(lambda e: self._answer(endpoint_id, False), lv.EVENT.CLICKED, None)
        self.asking = box
        self.group.add_obj(go)
        self.group.add_obj(no)
        lv.group_focus_obj(no)

    def _choose_peer(self, device_id):
        ep = _devices._pairing_endpoint(self.registry, device_id)
        if ep is not None and ep.asks:
            self._ask_pair(ep, submit=lambda field: self._pair_peer(device_id, field))
        else:
            self._pair_peer(device_id, None)

    def _pair_peer(self, device_id, field):
        secret = field.get_text() if field is not None else None
        self._dismiss()
        if device_id.startswith("bt:"):
            self._stop_audio_scan()
        try:
            self.registry.pair_device(device_id, secret)
        except ValueError as error:
            ep = _devices._pairing_endpoint(self.registry, device_id)
            if ep is not None:
                self._ask_pair(ep, str(error), submit=lambda field: self._pair_peer(device_id, field))
            else:
                self._draw()
        else:
            device = self.registry.find_device(device_id)
            if device is None or device.state == endpointkit.NEEDS_PAIRING:
                # A grant leaves the list once given, and a chooser stays for
                # the next tap: either way the new devices are on the list.
                self.show(None)
            else:
                direct = self._pair_from_settings
                self.show_device(device_id)
                self._direct_device = direct

    def _ask_pair(self, ep, error=None, submit=None):
        """The pairing question: a password or PIN field when *ep* asks for
        one, and *error*, why the last try was refused, above it."""
        self._dismiss()
        if submit is None:
            submit = lambda field: self._pair(ep.id, field)
        box = lv.msgbox(self.root)
        box.add_flag(lv.obj.FLAG.IGNORE_LAYOUT)
        box.align(lv.ALIGN.TOP_MID, 0, 8)   # clear of the keyboard
        wifi = ep.kind == "net"
        box.add_title(("Join %s" if wifi else "Pair with %s") % ep.label)
        if error:
            box.add_text(error)
        field = None
        if ep.asks:
            field = lv.textarea(box.get_content())
            field.set_one_line(True)
            field.set_width(lv.pct(100))
            field.set_placeholder_text("Password" if ep.asks == endpointkit.PASSWORD else "PIN")
            if ep.asks == endpointkit.PASSWORD:
                field.set_password_mode(True)
            else:
                field.set_accepted_chars("0123456789")
            keys.attach(field)
            # Enter on any keyboard pairs.
            field.add_event_cb(lambda e: submit(field), lv.EVENT.READY, None)
        go = box.add_footer_button("Join" if wifi else "Pair")
        no = box.add_footer_button("Cancel")
        go.add_event_cb(lambda e: submit(field), lv.EVENT.CLICKED, None)
        no.add_event_cb(lambda e: self._answer(ep.id, False), lv.EVENT.CLICKED, None)
        self.asking = box
        self.typing = field
        if field is not None:
            self.group.add_obj(field)
        self.group.add_obj(go)
        self.group.add_obj(no)
        lv.group_focus_obj(field if field is not None else go)
        if field is not None:
            keys.show(field)

    def _pair(self, endpoint_id, field):
        secret = field.get_text() if field is not None else None
        self._dismiss()
        try:
            ep = self.registry.pair(endpoint_id, secret)
        except ValueError as e:
            again = self.registry.find(endpoint_id)
            if again is not None:
                self._ask_pair(again, str(e))
                return
            ep = None
        if ep is not None and ep.state != endpointkit.NEEDS_PAIRING:
            self.choose(endpoint_id)
        else:
            self.show(self.kind)

    def _accept(self, accept):
        self._dismiss()
        accept()

    def _answer(self, endpoint_id, go):
        self._dismiss()
        if go:
            self.choose(endpoint_id, confirm=True)
        else:
            self._draw()

    def _dismiss(self):
        if self.asking is not None:
            keys.hide()   # it may be typing into the question
            self.typing = None
            self.asking.delete()
            self.asking = None

    def _rescan(self):
        if self._device is not None:
            _devices._refresh(self.registry, self._device)
            self._draw()
            return
        if self.kind is not None:
            self.registry.refresh(self.kind)
        self.show(self.kind)
