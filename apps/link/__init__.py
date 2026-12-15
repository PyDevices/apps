# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Talk, listen and share pictures with another device."""

import sys

import lvgl as lv

from applibs.app import data, keys, linkapps
from applibs.app.shell import is_round
from applibs.ui import look as ui, symbols

MODES = (
    ("walkie_talkie", "record_voice_over"),
    ("hands_free", "phone_in_talk"),
    ("baby_monitor", "child_care"),
    ("doorbell", "doorbell"),
    ("video_doorbell", "videocam"),
    ("videophone", "video_call"),
    ("surveillance_camera", "camera_outdoor"),
)
MODE_NAMES = tuple(mode for mode, _ in MODES)


def _mode_path(scope):
    return data.join(scope.data_dir, "mode.txt")


def _last_mode(scope):
    try:
        with open(_mode_path(scope)) as file:
            return file.read().strip()
    except OSError:
        return None


def _remember(scope, mode):
    if mode != _last_mode(scope):
        try:
            with open(_mode_path(scope), "w") as file:
                file.write(mode)
        except OSError as exc:
            print("Link couldn't save the mode:", exc)


def _group(scope):
    group = lv.group_create()
    keys.focus(group)

    def close():
        keys.release(group)
        group.delete()

    scope.on_close(close)
    return group


def _picker(scope):
    w, h = scope.size
    round_screen = is_round()
    _, root_top = (scope.rect or (0, 0))[:2]
    outside_header = scope.bar is None and getattr(scope, "header", None) is None
    top = max(4, 76 - root_top) if round_screen else (48 if outside_header else 8)
    bottom = 42 if round_screen else 8
    width = min(w - (70 if round_screen else 16), 360)
    row = 36 if round_screen else 42
    count = min(len(MODES), (h - top - bottom + 4) // (row + 4))
    rows = ui.column(scope, y=top, h=count * (row + 4) - 4, scroll=True)
    rows.set_width(width)
    rows.set_x((w - width) // 2)
    rows.set_style_pad_all(0, 0)
    rows.set_style_pad_row(4, 0)
    rows.set_scroll_dir(lv.DIR.VER)
    rows.set_scrollbar_mode(lv.SCROLLBAR_MODE.ON if count < len(MODES) else lv.SCROLLBAR_MODE.OFF)
    rows.set_style_width(3, lv.PART.SCROLLBAR)
    rows.set_style_bg_color(ui.MUTED, lv.PART.SCROLLBAR)
    rows.set_style_bg_opa(lv.OPA.COVER, lv.PART.SCROLLBAR)
    group = _group(scope)

    def select(mode):
        _remember(scope, mode)
        scope.switch("link", at=mode)

    for mode, symbol in MODES:
        title = linkapps.title("medialink_" + mode)
        button, label = ui.button(rows, title, lambda m=mode: select(m),
                                  w=lv.pct(100), h=row,
                                  font=ui.tiny if w < 240 or round_screen else ui.small, color=ui.PANEL)
        label.set_width(width - 34)
        label.align(lv.ALIGN.LEFT_MID, 17, 0)
        icon = symbols.image(button, symbol, 16, ui.WHITE)
        icon.align(lv.ALIGN.LEFT_MID, -5, 0)
        group.add_obj(button)
    # The default focus group can scroll each new button into view before it joins ours.
    rows.scroll_to_y(0, False)


def main(scope):
    at = scope.at
    if at and at.startswith("medialink_"):
        at = at[len("medialink_"):]
    mode = at or _last_mode(scope)
    if mode not in MODE_NAMES:
        _picker(scope)
        return

    app = "medialink_" + mode
    title = linkapps.title(app)
    setup = linkapps.config(app)
    status = ui.status(scope)
    group = _group(scope)
    w, h = scope.size
    round_screen = is_round()
    has_header = getattr(scope, "header", None) is not None
    _, root_top = (scope.rect or (0, 0))[:2]
    top = max(4, 52 - root_top) if round_screen else (48 if scope.bar is None and not has_header else 8)
    if round_screen:
        video_receiver = mode == "videophone" or (
            mode in ("video_doorbell", "surveillance_camera")
            and setup["side"] in ("inside", "watcher"))
        bottom = 28 if video_receiver else 44
    else:
        bottom = 8
    if round_screen and not has_header:
        status.set_width(w // 2 - 16)
    elif scope.bar is None and not has_header:
        status.set_style_text_align(lv.TEXT_ALIGN.LEFT, 0)
        status.align(lv.ALIGN.TOP_LEFT, 12, 8)
    change, _ = ui.button(scope.root, "Change mode", lambda: scope.switch("link", at="modes"),
                          h=30, font=ui.tiny, color=ui.PANEL)
    change.align(lv.ALIGN.TOP_MID, -22 if round_screen and not has_header else 0, top)
    group.add_obj(change)
    top += 34
    area = (30 if round_screen else 8, top, w - (60 if round_screen else 16), h - top - bottom)
    _remember(scope, mode)
    if sys.platform in ui.BROWSERS:
        error = "This browser can't open network sockets."
    else:
        try:
            from .session import Session
        except ImportError as exc:
            error = "Link needs medialink and audio support. %s" % exc
        else:
            Session(scope, mode, title, setup, status, area, group, change).start()
            return
    status.set_text(title)
    col = ui.column(scope, y=top, h=area[3], scroll=True)
    ui.line(col, error, ui.small, ui.WARN)
