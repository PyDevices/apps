# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""See the frequencies in the audio pump's output."""

import lvgl as lv

from applibs.ui import look as ui


def main(scope):
    from board_config import display_drv

    try:
        import spectrum
        from audiodev import pump
        from spectrum.pump_levels import TapLevels

        if not (pump.available("Tap") and pump.available("tap")):
            raise RuntimeError("This audio pump has no tap.")
        read_format = getattr(pump.owner(), "format", None)
        if read_format is None:
            raise RuntimeError("Update OmniPython for audio pump format support.")
        if not getattr(display_drv, "framebuffers", lambda: None)():
            raise RuntimeError("This display has no framebuffer.")
        meter = spectrum.meter(scope, spectrum.Quiet, 0, width=scope.rect[2])
    except (ImportError, RuntimeError) as exc:
        ui.missing(scope, "Spectrum unavailable", str(exc))
        return

    scope.on_close(lambda: spectrum.stop(meter))
    last = None
    owned_tap = None

    def follow(_=None):
        nonlocal last, owned_tap
        fmt = read_format()
        current = pump.tap()
        if fmt == last and (fmt is None or current is meter.source.tap):
            return
        meter.set_source(spectrum.Quiet)
        # Closing the previous source detaches the tap it installed.
        if current is owned_tap:
            current = None
        owned_tap = last = None
        if fmt is None or (current is not None and current.stats()[-1] != fmt[1] * 2):
            return
        source = TapLevels(meter.view.bands, rate=fmt[0], channels=fmt[1], tap=current)
        if current is None:
            owned_tap = source.tap
        meter.set_source(source)
        last = fmt

    def start(_):
        # Finish the LVGL redraw before the meter paints into the same panel.
        lv.refr_now(None)
        follow()
        spectrum.start(meter, scope)
        scope.every(100, follow)

    scope.after(100, start)
