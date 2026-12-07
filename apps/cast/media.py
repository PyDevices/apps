# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Cast's page on a board without the video encoder: pick a file, and a DLNA receiver plays it.

The receiver is the one chosen under Cast to. The playing belongs to the
Cast media service (``appkit.castmedia``), so closing Cast, going Home or
closing the browser page that shows the board leaves it playing; opening
Cast again shows what's on.
"""

import lvgl as lv

from appkit import services
from touchkit import ui

KIND = "cast.target"
#: A symbol for each kind of file, in the list.
SYMBOLS = {"videos": lv.SYMBOL.VIDEO, "music": lv.SYMBOL.AUDIO, "photos": lv.SYMBOL.IMAGE}
#: What a receiver's transport states read as.
STATES = {"PLAYING": "Playing", "PAUSED_PLAYBACK": "Paused", "TRANSITIONING": "Starting", "STOPPED": "Stopped", "NO_MEDIA_PRESENT": "Stopped"}


def _clock(seconds):
    return "%d:%02d" % (seconds // 60, seconds % 60)


def service(scope):
    """The Cast media service, turned on if it was off."""
    media = services.get("castmedia")
    if media is None:
        if not services.ready():
            services.boot(scope.launcher.app if scope.launcher is not None else scope)
        media = services.enable("castmedia")
    return media


def main(scope):
    from appkit import castmedia

    media = service(scope)
    W, H = scope.size
    small = ui.compact(scope)
    pad = 8 if small else 16
    root = scope.root

    top = ui.plain(lv.obj(root))
    top.set_pos(pad, pad)
    top.set_size(W - 2 * pad, lv.SIZE_CONTENT)
    top.set_flex_flow(lv.FLEX_FLOW.ROW)
    top.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    top.set_style_pad_column(pad, 0)
    where = ui.label(top, "", ui.font, ui.WHITE)
    where.set_flex_grow(1)
    where.set_long_mode(lv.label.LONG_MODE.DOTS)

    def pick():
        shell = scope.launcher.shell if scope.launcher is not None else None
        if shell is not None:
            shell.open_picker(KIND)

    ui.button(top, "Cast to", pick, h=48, color=ui.KEY)

    now = ui.plain(lv.obj(root))
    now.set_pos(pad, pad + 64)
    now.set_size(W - 2 * pad, lv.SIZE_CONTENT)
    now.set_flex_flow(lv.FLEX_FLOW.ROW)
    now.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    now.set_style_pad_column(pad, 0)
    playing = ui.label(now, "", ui.small, ui.MUTED)
    playing.set_flex_grow(1)
    playing.set_long_mode(lv.label.LONG_MODE.WRAP)

    def pause():
        if media.state == "PAUSED_PLAYBACK":
            media.resume()
        else:
            media.pause()

    pause_b, pause_l = ui.button(now, lv.SYMBOL.PAUSE, pause, w=64, h=48, color=ui.KEY)
    stop_b, _ = ui.button(now, lv.SYMBOL.STOP, media.stop_playing, w=64, h=48, color=ui.BAD)

    listing = lv.list(root)
    y = pad + 64 + 72
    listing.set_pos(pad, y)
    listing.set_size(W - 2 * pad, H - y - pad)
    listing.set_style_bg_color(ui.PANEL, 0)
    listing.set_style_border_width(0, 0)

    def play(path):
        try:
            media.play(path)
        except (ValueError, OSError) as exc:
            playing.set_text(str(exc))

    found = 0
    for kind, paths in castmedia.media():
        if not paths:
            continue
        listing.add_text(kind.capitalize())
        for path in paths:
            b = listing.add_button(SYMBOLS.get(kind, lv.SYMBOL.FILE), castmedia.title_of(path))
            b.add_event_cb(lambda e, p=path: play(p), lv.EVENT.CLICKED, None)
            found += 1
    if not found:
        from appkit import places

        listing.add_text("Nothing to cast yet. Put videos in %s, music in %s or photos in %s." % (places.where_text("videos"), places.where_text("music"), places.where_text("photos")))

    def show(*_):
        if media.target is not None:
            where.set_text("Plays on %s" % media.target.label)
        else:
            where.set_text(media.status or "Choose a receiver under Cast to")
        n = media.now()
        if n["path"] is None:
            playing.set_text(media.status if media.target is not None and media.status else "Pick a file to play it on the receiver.")
            pause_b.add_state(lv.STATE.DISABLED)
            stop_b.add_state(lv.STATE.DISABLED)
            return
        pause_b.remove_state(lv.STATE.DISABLED)
        stop_b.remove_state(lv.STATE.DISABLED)
        pause_l.set_text(lv.SYMBOL.PLAY if n["state"] == "PAUSED_PLAYBACK" else lv.SYMBOL.PAUSE)
        times = " %s / %s" % (_clock(n["position"]), _clock(n["duration"])) if n["duration"] else ""
        playing.set_text("%s: %s%s" % (STATES.get(n["state"], n["state"].capitalize()), n["title"], times))

    media.use(scope.name)
    media.listen(scope.name, show)
    scope.on_close(lambda: media.release(scope.name))
    show()
