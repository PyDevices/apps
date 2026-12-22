# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Cast to: a file action that plays a video, song or photo on a TV.

While the Cast media service (`applibs.media.castmedia`) is on, "Cast to" is one of
the things an app holding a file can do with it (`applibs.app.fileactions`): the
Camera's last shot, the track playing in Media Player on a wide screen, or
a file in Files. Choosing it plays the file on the receiver chosen under
Cast to and opens a card over the app with what's playing, pause and stop,
and the Cast to picker to move it. With no receiver chosen yet, the picker
opens first and the file plays on the one you choose. Closing the card or
the app leaves it playing.

A Roku is played from with its own remote: the card says where Roku Media
Player lists the file.
"""

import lvgl as lv

from . import castmedia
from applibs.app import services

LABEL = "Cast to"
KIND = castmedia.KIND
#: What a receiver's transport states read as.
STATES = {castmedia.ON_TV: "On the TV", "PLAYING": "Playing", "PAUSED_PLAYBACK": "Paused", "TRANSITIONING": "Starting", "STOPPED": "Stopped", "NO_MEDIA_PRESENT": "Stopped"}


def castable(path):
    """Whether a receiver can play *path*: a video, song or photo."""
    p = path.lower()
    return any(p.endswith(ext) for _, exts in castmedia.KINDS for ext in exts)


def _clock(seconds):
    return "%d:%02d" % (seconds // 60, seconds % 60)


def _button(parent, text, cb, w=None):
    b = lv.button(parent)
    if w is not None:
        b.set_width(w)
    t = lv.label(b)
    t.set_text(text)
    t.center()
    b.add_event_cb(lambda e: cb(), lv.EVENT.CLICKED, None)
    return b, t


def run(scope, path):
    """Play *path* on the receiver chosen under Cast to, and show what's
    playing over *scope*'s screen. Returns the card's LVGL object, or None
    when the Cast media service is off."""
    media = services.get("castmedia")
    if media is None:
        return None
    user = "castto:" + scope.name
    st = {"pending": path}

    root = lv.obj(scope.root)
    root.set_size(lv.pct(100), lv.pct(100))
    root.set_style_bg_color(lv.color_hex(0x000000), 0)
    root.set_style_bg_opa(lv.OPA._60, 0)
    root.set_style_radius(0, 0)
    root.set_style_border_width(0, 0)
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)

    card = lv.obj(root)
    card.set_size(lv.pct(80), lv.SIZE_CONTENT)
    card.center()
    card.set_flex_flow(lv.FLEX_FLOW.COLUMN)
    card.set_style_pad_row(8, 0)

    where = lv.label(card)
    where.set_width(lv.pct(100))
    where.set_long_mode(lv.label.LONG_MODE.WRAP)
    playing = lv.label(card)
    playing.set_width(lv.pct(100))
    playing.set_long_mode(lv.label.LONG_MODE.WRAP)

    row = lv.obj(card)
    row.set_size(lv.pct(100), lv.SIZE_CONTENT)
    row.set_style_bg_opa(lv.OPA.TRANSP, 0)
    row.set_style_border_width(0, 0)
    row.set_style_pad_all(0, 0)
    row.set_flex_flow(lv.FLEX_FLOW.ROW)
    row.set_style_pad_column(8, 0)

    def pick():
        shell = scope.launcher.shell if scope.launcher is not None else None
        if shell is not None:
            shell.open_picker(KIND)

    def pause():
        if media.state == "PAUSED_PLAYBACK":
            media.resume()
        else:
            media.pause()

    _button(row, LABEL, pick)
    pause_b, pause_l = _button(row, lv.SYMBOL.PAUSE, pause)
    stop_b, _ = _button(row, lv.SYMBOL.STOP, media.stop_playing)
    _button(card, "Close", lambda: gone(), w=lv.pct(100))

    def play():
        p, st["pending"] = st["pending"], None
        try:
            media.play(p)
        except (ValueError, OSError) as exc:
            st["error"] = str(exc)

    def show(*_):
        if media.target is not None and st["pending"] is not None:
            play()
        if media.target is not None:
            where.set_text(("On %s" if media.steps() else "Plays on %s") % media.target.label)
        else:
            where.set_text(media.status or "Choose a receiver under Cast to")
        n = media.now()
        if n["path"] is None:
            if st.get("error"):
                playing.set_text(st["error"])
            elif st["pending"] is not None:
                playing.set_text("%s plays when you choose a receiver." % castmedia.title_of(st["pending"]))
            else:
                playing.set_text(media.status or media.steps() or "Nothing playing.")
            pause_b.add_state(lv.STATE.DISABLED)
            stop_b.add_state(lv.STATE.DISABLED)
            return
        if n["state"] == castmedia.ON_TV:
            # The TV's remote plays, pauses and stops it.
            playing.set_text(media.steps(n["title"]))
            pause_b.add_state(lv.STATE.DISABLED)
            stop_b.add_state(lv.STATE.DISABLED)
            return
        pause_b.remove_state(lv.STATE.DISABLED)
        stop_b.remove_state(lv.STATE.DISABLED)
        pause_l.set_text(lv.SYMBOL.PLAY if n["state"] == "PAUSED_PLAYBACK" else lv.SYMBOL.PAUSE)
        times = " %s / %s" % (_clock(n["position"]), _clock(n["duration"])) if n["duration"] else ""
        playing.set_text("%s: %s%s" % (STATES.get(n["state"], n["state"]), n["title"], times))

    def gone():
        if st.get("gone"):
            return
        st["gone"] = True
        media.release(user)
        root.delete()

    def closed():
        if not st.get("gone"):
            st["gone"] = True
            media.release(user)

    media.use(user)
    media.listen(user, show)
    scope.on_close(closed)
    root.add_event_cb(lambda e: gone() if e.get_target_obj() == root else None, lv.EVENT.CLICKED, None)
    show()
    if media.target is None:
        pick()
    return root
