# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""List devices and draw the services you can turn on for each one."""

import sys

import endpointkit as _endpointkit
from endpointkit import device as _device_side
import lvgl as _lv


_ROLES = (_endpointkit.USE, _endpointkit.OFFER)
# MicroPython dictionaries do not preserve the device page's row order.
_SERVICE_ORDER = ("Audio", "Now Playing", "Keyboard", "Mouse", "Storage", "Gamepad",
                  "MIDI", "Network", "Camera", "Screen", "Serial")
if set(_SERVICE_ORDER) != set(_endpointkit.SERVICES):
    raise ValueError("Device service order must match endpointkit.SERVICES")
_BOARD = "bt:local"
_USB_PORT = "usb:local"
_KEEP_ON_START = "keep_on_start"
_CIRCUITPYTHON = sys.implementation.name == "circuitpython"
_HID_KINDS = ("keys.out", "pointer.out", "gamepad.out")
_TRANSPORTS = {"bt": "BT", "ble": "BLE", "usb": "USB", "midi": "MIDI", "cast": "cast"}


def _devices(registry):
    """List paired and plugged-in devices, including saved devices while away."""
    devices = [device for device in registry.devices(include_saved=True)
               if device.state != _endpointkit.NEEDS_PAIRING]
    board = _board_with_hid(registry)
    if board is not None:
        for i, device in enumerate(devices):
            if device.id == _BOARD:
                devices[i] = board
                break
        else:
            devices.insert(0, board)
    return devices


def _hid_choices(registry):
    # The Classic and BLE HID offers predate the device model. Keep their
    # endpoint ids and present them on the board's page.
    for kind in _HID_KINDS:
        providers = {_device_side.provider_name(t, kind): t for t in ("bt", "ble")}
        if not any(p.name in providers for p in registry.providers(kind)):
            continue
        endpoints = [ep for ep in registry.endpoints(kind) if ep.provider.name in providers]
        name = _endpointkit.service_of(kind)
        for ep in endpoints:
            transport = providers[ep.provider.name]
            label = "%s (%s)" % (name, _TRANSPORTS[transport]) if len(endpoints) > 1 else name
            yield label, ep


def _board_with_hid(registry):
    hid = list(_hid_choices(registry))
    if hid:
        board = registry.find_device(_BOARD)
        states = [ep.state for _, ep in hid]
        if board is not None:
            states.append(board.state)
        state = _endpointkit.CONNECTED if _endpointkit.CONNECTED in states else _endpointkit.AVAILABLE
        services = board.services if board is not None else []
        transport = board.transport if board is not None else hid[0][1].provider.name.split("-", 1)[0]
        return _endpointkit.Device(_BOARD, "This board", transport, state, services)


def _device_rows(registry):
    """Return each device with its transport and connection state."""
    return [(device, _detail(device)) for device in _devices(registry)]


def _pairing_transports(registry):
    return {p.transport for p in registry.providers() if p.pairs}


def _pairing_devices(registry, transports):
    if not transports:
        return []
    return [device for device in registry.devices()
            if device.transport in transports and device.state == _endpointkit.NEEDS_PAIRING]


def _pairing_detail(registry, device):
    # A grant says what a tap does; any other device says how it connects.
    ep = _pairing_endpoint(registry, device.id)
    if ep is not None and ep.caps.get("grant") and ep.caps.get("why"):
        return ep.caps["why"]
    return _detail(device)


def _listed_with_kind(ep, pairing):
    """Whether a kind's page lists *ep*, given the ids of the devices to pair.

    A device to pair belongs on the Pair list, except a browser grant: its tap
    asks the browser, so the kind page keeps it too.
    """
    return ep.state != _endpointkit.NEEDS_PAIRING or ep.device not in pairing or bool(ep.caps.get("grant"))


def _pairing_endpoint(registry, device_id):
    # Use the same first endpoint as Registry.pair_device.
    for provider in registry.providers():
        if provider.transport:
            for ep in registry.endpoints(provider.kind):
                if (ep.provider is provider and ep.device == device_id
                        and ep.state == _endpointkit.NEEDS_PAIRING):
                    return ep


def _detail(device):
    state = {_endpointkit.CONNECTED: "Connected", _endpointkit.UNAVAILABLE: "Unavailable"}.get(device.state)
    return ", ".join(word for word in (_TRANSPORTS.get(device.transport, device.transport), state) if word)


def _reset_note(ep, on):
    """Say what a row becomes at the next reset, for a service CircuitPython applies at boot."""
    if ep.caps.get("reset"):
        return "On after reset" if on else "Off after reset"


def _reset_now():
    import microcontroller  # type: ignore[import-not-found]

    microcontroller.reset()


def _port_notes(registry, device_id):
    """Return the port's reasons it can't change, and whether a reset would apply its choices."""
    whys = []
    needs_reset = False
    every = True
    for item in registry.services(device_id):
        why = item.endpoint.caps.get("why")
        if why and why not in whys:
            whys.append(why)
        if not why or item.endpoint.state != _endpointkit.UNAVAILABLE:
            every = False
        needs_reset = needs_reset or bool(item.endpoint.caps.get("reset"))
    return whys, needs_reset, every and bool(whys)


def _service_rows(registry, device_id, endpoint_detail):
    """Return each service name, its Use and Be ticks, and its endpoint details.

    A tick is None where that role isn't available.
    """
    ticks = {}
    details = {}
    for item in registry.services(device_id):
        if device_id == _USB_PORT and item.kind == "soundcard.out":
            continue
        key = (item.key, item.role)
        enabled = item.enabled
        off = _off_choice(registry, item.endpoint)
        if off is not None and registry.chosen(item.kind) in ([], [off]):
            enabled = False
        ticks[key] = ticks.get(key, True) and enabled
        detail = endpoint_detail(item.endpoint)
        note = _reset_note(item.endpoint, enabled)
        if note:
            detail = "%s, %s" % (detail, note) if detail else note
        if detail:
            parts = details.setdefault(key, [])
            if detail not in parts:
                parts.append(detail)
    choices = list(_direct_choices(registry, device_id))
    for label, ep in choices:
        key = (label, _endpointkit.OFFER)
        ticks[key] = ep.id in registry.chosen(ep.kind)
        detail = endpoint_detail(ep)
        if detail:
            details.setdefault(key, []).append(detail)
    rows = []
    order = list(_SERVICE_ORDER)
    for label, ep in choices:
        if label not in order:
            service = _endpointkit.service_of(ep.kind)
            order.insert(order.index(service), label)
    for word in order:
        use, offer = (ticks.get((word, role)) for role in _ROLES)
        if use is not None or offer is not None:
            lines = []
            for role, title in zip(_ROLES, ("Use", "Be")):
                parts = details.get((word, role))
                if parts:
                    text = ", ".join(parts)
                    lines.append("%s: %s" % (title, text) if use is not None and offer is not None else text)
            rows.append((word, use, offer, lines))
    return rows


def _direct_choices(registry, device_id):
    if device_id == _BOARD:
        yield from _hid_choices(registry)
    elif device_id == _USB_PORT:
        # The sound card's three modes are exclusive choices of one kind.
        for item in registry.services(device_id):
            if item.kind == "soundcard.out" and item.role == _endpointkit.OFFER:
                yield item.endpoint.label, item.endpoint


def _direct_choice(registry, device_id, service, role):
    if role == _endpointkit.OFFER:
        for label, ep in _direct_choices(registry, device_id):
            if label == service:
                return ep


def _service_endpoint(registry, device_id, service, role):
    ep = _direct_choice(registry, device_id, service, role)
    if ep is not None:
        return ep
    first = None
    for item in registry.services(device_id):
        if item.key == service and item.role == role:
            if item.endpoint.id in registry.chosen(item.kind):
                return item.endpoint
            if first is None:
                first = item.endpoint
    return first


def _off_choice(registry, ep):
    # USB providers with an explicit Off choice advertise it as a separate
    # endpoint outside the device page.
    if _endpointkit.KINDS[ep.kind] == _endpointkit.ONE:
        off = registry.find(ep.provider.name + ":off")
        if off is not None:
            return off.id


def _tick(registry, device_id, service, role, on=True, confirm=False):
    """Turn one service role on or off, asking about resource conflicts."""
    ep = _direct_choice(registry, device_id, service, role)
    if ep is None:
        ep = _service_endpoint(registry, device_id, service, role)
        off = _off_choice(registry, ep) if ep is not None else None
        if off is not None:
            chosen = registry.chosen(ep.kind)
            if on and chosen == [off]:
                # enable() keeps an existing ONE choice, even when it means Off.
                with registry.batch():
                    registry.select(ep.kind, ep.id, confirm=confirm)
                    return registry.enable(device_id, service, role, confirm=confirm)
            if not on and chosen == [ep.id]:
                with registry.batch():
                    registry.select(ep.kind, off, confirm=confirm)
                    return registry.enable(device_id, service, role, on=False, confirm=confirm)
        return registry.enable(device_id, service, role, on=on, confirm=confirm)
    ids = registry.chosen(ep.kind)
    if not on:
        if ep.id not in ids:
            return
        off = _off_choice(registry, ep)
        ids = [off] if off is not None else [i for i in ids if i != ep.id]
    elif _endpointkit.KINDS[ep.kind] == _endpointkit.ONE:
        ids = [ep.id]
    elif ep.id not in ids:
        ids.append(ep.id)
    return registry.select(ep.kind, ids, confirm=confirm)


def _refresh(registry, device_id):
    kinds = {item.kind for item in registry.services(device_id)}
    kinds.update(ep.kind for _, ep in _direct_choices(registry, device_id))
    for kind in kinds or (None,):
        registry.refresh(kind)


def _startup_switch(picker, device_id):
    registry = picker.registry
    box = _lv.checkbox(picker.list)
    box.set_text("Keep on at start")
    if registry.device_setting(device_id, _KEEP_ON_START) is True:
        box.add_state(_lv.STATE.CHECKED)
    box.add_event_cb(
        lambda e: registry.set_device_setting(device_id, _KEEP_ON_START, box.has_state(_lv.STATE.CHECKED)),
        _lv.EVENT.VALUE_CHANGED, None)
    picker.group.add_obj(box)


def _line(parent, text):
    line = _lv.obj(parent)
    line.set_size(_lv.pct(100), _lv.SIZE_CONTENT)
    line.set_style_pad_all(4, 0)
    line.set_style_border_width(0, 0)
    line.set_flex_flow(_lv.FLEX_FLOW.ROW)
    line.set_flex_align(_lv.FLEX_ALIGN.START, _lv.FLEX_ALIGN.CENTER, _lv.FLEX_ALIGN.CENTER)
    line.remove_flag(_lv.obj.FLAG.SCROLLABLE)
    name = _lv.label(line)
    name.set_flex_grow(1)
    name.set_long_mode(_lv.label.LONG_MODE.WRAP)
    name.set_text(text)
    return line


def _page(picker, device_id, endpoint_detail):
    registry = picker.registry
    board = _board_with_hid(registry) if device_id == _BOARD else None
    device = board or registry.find_device(device_id, include_saved=True)
    picker.heading.set_text(device.name if device is not None else "Devices")
    picker.back.remove_flag(_lv.obj.FLAG.HIDDEN)
    picker.scan.remove_flag(_lv.obj.FLAG.HIDDEN)
    if device is None:
        picker._say("Unavailable")
        return
    picker.list.add_text(_detail(device))
    whys, needs_reset, blocked = _port_notes(registry, device_id) if device_id == _USB_PORT else ([], False, False)
    for why in whys:
        _line(picker.list, why)
    if blocked:
        return
    services = _service_rows(registry, device_id, endpoint_detail)
    if not services:
        return
    header = _line(picker.list, "")
    for role in ("Use", "Be"):
        label = _lv.label(header)
        label.set_width(50)
        label.set_text(role)
    for name, use, offer, details in services:
        line = _line(picker.list, "\n".join([name] + details))
        for role, checked in zip(_ROLES, (use, offer)):
            if checked is None:
                dash = _lv.label(line)
                dash.set_width(50)
                dash.set_text("-")
                continue
            box = _lv.checkbox(line)
            box.set_width(50)
            box.set_text("")
            if checked:
                box.add_state(_lv.STATE.CHECKED)
            box.add_event_cb(lambda e, n=name, r=role, on=not checked: picker._tick_device(n, r, on),
                             _lv.EVENT.CLICKED, None)
            picker.group.add_obj(box)
    if board is not None and not _CIRCUITPYTHON:
        _startup_switch(picker, device_id)
    if device.transport == "usb" and any(offer is not None for _, _, offer, _ in services):
        if device_id == _USB_PORT and _CIRCUITPYTHON:
            # boot.py applies the ticks at each start, so there is nothing to keep.
            _line(picker.list, "Applies at each start")
            if needs_reset:
                _line(picker.list, "USB changes after a reset.")
                button = _lv.button(picker.list)
                label = _lv.label(button)
                label.set_text("Reset now")
                button.add_event_cb(lambda e: _reset_now(), _lv.EVENT.CLICKED, None)
                picker.group.add_obj(button)
            return
        if device_id == _USB_PORT:
            _startup_switch(picker, device_id)
        picker.list.add_text("USB reconnects when you leave this page")
