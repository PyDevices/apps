# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Sound card: what the board is to a computer's sound, with the spectrum of
what it plays under the header.

The board can be the computer's speaker, its microphone, or a headset that
is both, over its USB port. That choice is the device's ``soundcard.out``
role, the same one Settings' USB page shows: choose it on either and the
other follows, and closing the app leaves it as it is. The app shows the
choices, what the computer is doing with the one chosen, and what the board
plays.

The role comes from ``usbdev.device.endpoints`` (omnipython's
``usbdev-device-endpoints``, with ``usbdev-device-audio``), which plays what the
computer sends through the board's own output, mixed with whatever else it
plays. The meter is the audio pump's own tap, so it shows all of it, and
gallery's spectrum analyzer draws it.
"""

import lvgl as lv

import spectrum
from applibs.ui import picker
from applibs.ui import look as ui

KIND = "soundcard.out"
#: What the board is to the computer, for each choice.
AS = {"speaker": "a speaker", "mic": "a microphone", "headset": "a headset"}
MS_BYTES = 48000 // 1000 * 2 * 2  # the sound card's 48 kHz stereo, 16-bit


def _registry():
    """The device's endpoint registry, with what this board can be over USB."""
    import endpointkit

    from applibs.app import connections

    connections.register()  # once per device; the Shell has usually done it
    return endpointkit.registry


def _name():
    """What the computer lists the board's sound card under."""
    try:
        import boarddev

        name = boarddev.name()
    except (ImportError, AttributeError):
        name = None
    return (name + " sound card") if name else "Sound card"


def describe(registry):
    """What's chosen and what the computer is doing with it, from the
    sound card's own state."""
    eps = registry.selected(KIND)
    if not eps or eps[0].local_id == "off":
        return "Off: this board isn't a sound card. Choose one above, or in Settings > USB."
    ep = eps[0]
    card = ep.provider
    way = AS.get(ep.local_id, ep.label)
    if ep.state != "connected":
        return 'As %s, "%s": waiting for the computer to set it up.' % (way, _name())
    itf = getattr(card, "itf", None)
    words = ['As %s, "%s", set up by the computer.' % (way, _name())]
    if getattr(card, "ring", None) is not None:
        words.append(
            "The computer is sending sound to it."
            if getattr(itf, "streaming", False)
            else "The computer isn't sending sound to it."
        )
    if getattr(card, "pcm", None) is not None:
        if getattr(itf, "recording", False):
            dropped = getattr(card, "dropped", 0) // MS_BYTES
            words.append("The computer is recording%s." % (", %d ms of sound dropped" % dropped if dropped else ""))
        else:
            words.append("The computer isn't recording.")
    return "\n".join(words)


def main(scope):
    status = ui.status(scope)
    try:
        reg = _registry()
    except ImportError as e:
        ui.missing(scope, "missing: %s" % e, "Sound card needs endpointkit: %s." % (e,))
        return
    if not reg.providers(KIND):
        ui.missing(
            scope,
            "no USB sound card",
            "Sound card needs a USB device port, and omnipython's usbdev-device-endpoints and "
            "usbdev-device-audio in /lib, on a board with a speaker or a microphone.",
        )
        return

    W, H = scope.size
    col = lv.obj(scope.root)
    ui.plain(col)
    col.set_size(W - 48, H - 24)
    col.set_pos(24, 12)
    col.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    col.set_style_pad_row(16, 0)
    ui.label(col, "This board, to a computer on its USB port:", ui.font, ui.WHITE)
    row = lv.obj(col)
    ui.plain(row)
    row.set_size(lv.pct(100), lv.SIZE_CONTENT)
    row.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
    row.set_style_pad_column(12, 0)
    row.set_style_pad_row(12, 0)
    said = ui.label(col, "", ui.font, ui.WHITE)
    said.set_width(lv.pct(100))
    said.set_long_mode(lv.label.LONG_MODE.WRAP)
    state = {"m": None, "buttons": {}}

    def choose(endpoint_id):
        import endpointkit

        try:
            picker.toggle(reg, KIND, endpoint_id)
        except endpointkit.Conflict:
            # The picker asks before it stops what shares the hardware.
            shell = getattr(getattr(scope, "launcher", None), "shell", None)
            if shell is not None:
                shell.open_picker(KIND)
            return
        except Exception as e:  # the sound card refused: say why
            said.set_text("Couldn't: %s" % (e,))
            return
        show()

    def show(event=None, kind=None):
        rows = picker.rows(reg, KIND)
        if [ep.id for ep, _, _ in rows] != list(state["buttons"]):
            # Only when the list itself changes: never inside a tap on a button.
            for b in state["buttons"].values():
                b.delete()
            state["buttons"] = {}
            for ep, _, _ in rows:
                b = lv.button(row)
                ui.label(b, ep.label, ui.font, ui.WHITE)
                b.add_event_cb(lambda e, i=ep.id: choose(i), lv.EVENT.CLICKED, None)
                state["buttons"][ep.id] = b
        for ep, chosen, _ in rows:
            state["buttons"][ep.id].set_style_bg_color(ui.ACCENT if chosen else ui.PANEL, 0)
        said.set_text(describe(reg))

    show()
    reg.subscribe(KIND, show)

    try:
        from spectrum.pump_levels import TapLevels

        state["m"] = spectrum.meter(scope, lambda bands: TapLevels(bands, rate=48000, channels=2), 0)
    except Exception as e:
        print("card: no meter:", e)

    def close():
        reg.unsubscribe(show)
        state["m"] = None

    scope.on_close(close)

    def begin(t):
        if state["m"] is not None:
            spectrum.start(state["m"], scope, (getattr(scope, "header", None) or scope.root,))

    scope.after(300, begin)
    status.set_text(_name())
    scope.every(1000, lambda t: said.set_text(describe(reg)))
