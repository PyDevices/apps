# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""See the frequencies in the audio pump's output."""

import lvgl as lv

from applibs.ui import look as ui
import spectrum


def main(scope):
    from board_config import display_drv

    try:
        from audiodev import pump
        from spectrum.pump_levels import TapLevels

        if not (pump.available("Tap") and pump.available("tap")):
            raise RuntimeError("This audio pump has no tap.")
        if not getattr(display_drv, "framebuffers", lambda: None)():
            raise RuntimeError("This display has no framebuffer.")
        meter = spectrum.meter(scope, spectrum.Quiet, 0, width=scope.rect[2])
    except (ImportError, RuntimeError) as exc:
        ui.missing(scope, "Spectrum unavailable", str(exc))
        return

    scope.on_close(lambda: spectrum.stop(meter))
    last = None
    owner = pump.owner()

    def follow(_=None):
        nonlocal last
        # The pump mixes its clients at the first client's format. Its tap
        # carries the bytes of that mix without a sample-rate header.
        clients = owner._clients
        sample = clients[0].sample if clients else None
        current = pump.tap()
        fmt = (sample.sample_rate, sample.channel_count) if sample is not None else None
        source = meter.source
        if fmt == last and (fmt is None or current is source.tap):
            return
        meter.set_source(spectrum.Quiet)
        if fmt is not None:
            # Share a recorder's tap only when it matches the live mix.
            current = pump.tap()
            if current is None or current.stats()[-1] == fmt[1] * 2:
                meter.set_source(TapLevels(meter.view.bands, rate=fmt[0], channels=fmt[1], tap=current))
            else:
                fmt = None
        last = fmt

    def start(_):
        # Finish the LVGL redraw before the meter paints into the same panel.
        lv.refr_now(None)
        follow()
        spectrum.start(meter, scope)
        scope.every(100, follow)

    scope.after(100, start)
