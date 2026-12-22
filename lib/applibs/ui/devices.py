# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""List devices and draw the services you can turn on for each one."""

import endpointkit as _endpointkit
import lvgl as _lv


_ROLES = (_endpointkit.USE, _endpointkit.OFFER)
# MicroPython dictionaries do not preserve the device page's row order.
_SERVICE_ORDER = ("Audio", "Now Playing", "Keyboard", "Mouse", "Storage", "Gamepad",
                  "MIDI", "Network", "Camera", "Screen", "Serial")
if set(_SERVICE_ORDER) != set(_endpointkit.SERVICES):
    raise ValueError("Device service order must match endpointkit.SERVICES")
_TRANSPORTS = {"bt": "BT", "ble": "BLE", "usb": "USB", "midi": "MIDI", "cast": "cast"}


def _devices(registry):
    """List paired and plugged-in devices, including saved devices while away."""
    return [device for device in registry.devices(include_saved=True)
            if device.state != _endpointkit.NEEDS_PAIRING]


def _device_rows(registry):
    """Return each device with its transport and connection state."""
    return [(device, _detail(device)) for device in _devices(registry)]


def _detail(device):
    state = {_endpointkit.CONNECTED: "Connected", _endpointkit.UNAVAILABLE: "Unavailable"}.get(device.state)
    return ", ".join(word for word in (_TRANSPORTS.get(device.transport, device.transport), state) if word)


def _service_rows(registry, device_id):
    """Return each short service name and its Use and Be ticks.

    A tick is None where that role isn't available.
    """
    ticks = {}
    for service in registry.services(device_id):
        key = (service.key, service.role)
        ticks[key] = ticks.get(key, True) and service.enabled
    rows = []
    for word in _SERVICE_ORDER:
        use, offer = (ticks.get((word, role)) for role in _ROLES)
        if use is not None or offer is not None:
            rows.append((word, use, offer))
    return rows


def _tick(registry, device_id, service, role, on=True, confirm=False):
    """Turn one service role on or off, asking about resource conflicts."""
    return registry.enable(device_id, service, role, on=on, confirm=confirm)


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


def _page(picker, device_id):
    device = picker.registry.find_device(device_id, include_saved=True)
    picker.heading.set_text(device.name if device is not None else "Devices")
    picker.back.remove_flag(_lv.obj.FLAG.HIDDEN)
    picker.scan.add_flag(_lv.obj.FLAG.HIDDEN)
    if device is None:
        picker._say("Unavailable")
        return
    picker.list.add_text(_detail(device))
    services = _service_rows(picker.registry, device_id)
    if not services:
        return
    header = _line(picker.list, "")
    for role in ("Use", "Be"):
        label = _lv.label(header)
        label.set_width(50)
        label.set_text(role)
    for name, use, offer in services:
        line = _line(picker.list, name)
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
    if device.transport == "usb" and any(offer is not None for _, _, offer in services):
        picker.list.add_text("USB reconnects when you leave this page")
