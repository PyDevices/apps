# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Take photos, stream the camera, or identify objects in the preview."""

import json

import lvgl as lv
from multimer import hold

from applibs.app import data, settings, shell
from applibs.media import cam
from applibs.ui import choice, look as ui, symbols
from applibs.ui.setting import SettingRow

MODES = ("Photo", "Security", "Detect")
MODE_ENTRY = {mode.lower(): mode for mode in MODES}
DEFAULTS = {"mode": "Photo"}
state = None


def _panel(parent, x, y, w, h):
    box = ui.plain(lv.obj(parent))
    box.set_pos(x, y)
    box.set_size(w, h)
    return box


def _mode(name):
    # The streaming encoder and inference runtimes only enter on demand.
    if name == "Security":
        from .security import Security

        return Security
    if name == "Detect":
        from .detect import Detect

        return Detect
    from .photo import Photo

    return Photo


class Camera:
    """Keep the camera and capture loop while the active mode changes."""

    def __init__(self, scope):
        self.scope = scope
        self.opts = cam.options(scope)
        self.camera = self.preview = self.active = self.body = None
        self.controls = self.picker = None
        self.requested = None
        self.reopen = True
        self.last = None
        self.round = shell.is_round()
        w, h = scope.size
        self.width = w
        self.narrow = w < 240 and w < h
        self.bottom = h - (40 if self.round else ui.small.line_height + 10)
        self.left = 31 if self.round else 8
        self.span = w - 2 * self.left
        self.side = w >= 320 and w >= h
        x, y = (31, 50) if self.round else (8, 8)
        self.top = y + 34 + 6 if self.narrow else (87 if self.round else 69)
        mode_w = 96 if self.round else 116
        b, self.mode_label = ui.button(scope.root, "", self.choose, w=mode_w, h=34,
                                       font=ui.tiny if self.round else ui.small, color=ui.ACCENT)
        b.set_pos(x, y)
        self.mode_label.align(lv.ALIGN.LEFT_MID, -2, 0)
        symbols.image(b, "expand_more", 13, ui.WHITE).align(lv.ALIGN.RIGHT_MID, 4, 0)
        tune, _ = ui.button(scope.root, "", self.tune, w=34 if self.round else 42, h=34)
        tune.set_pos(x + mode_w + 4, y)
        symbols.image(tune, "tune", 20, ui.WHITE).center()
        self.note = ui.label(scope.root, "", ui.tiny if self.round else ui.small, ui.MUTED)
        self.note.set_long_mode(lv.label.LONG_MODE.DOTS)
        note_w = 136 if self.round else self.span
        self.note.set_size(note_w, ui.small.line_height + 1)
        self.note.set_pos((w - note_w) // 2, self.bottom + 2)
        self.note.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)

        self.toolbar = (b, tune, self.note)

        self.config = settings.config(scope, DEFAULTS)
        saved = self.config["mode"]
        at = getattr(scope, "at", None)
        at = MODE_ENTRY.get(at.lower()) if isinstance(at, str) else None
        scope.on_close(self.close)
        scope.follow("camera", lambda endpoints: self._reopen())
        self.requested = at or (saved if saved in MODES else DEFAULTS["mode"])
        self._change()
        scope.foreground(self.step)

    def choose(self):
        if self.picker is not None and self.picker.is_open():
            return
        p = self.picker = choice.choose("Camera mode", MODES, self.name, self.select)
        if self.round:
            p.box.set_size(156, 172)
            for row in p.rows:
                row.set_height(32)
            p.cancel.set_height(32)

    def select(self, name):
        """Queue a mode switch for the capture loop's next turn."""
        if name in MODES:
            self.requested = name

    def _reopen(self):
        self.reopen = True

    def _open(self):
        if self.camera is not None:
            self.camera.deinit()
            self.camera = None
        try:
            self.camera = cam.open_camera(self.opts)
        except Exception as e:
            if self.round and self.width < 360 and isinstance(e, cam.NoCameraPort) and not data.desktop():
                self.error = "No camera: this board has no CSI camera."
            else:
                self.error = cam.no_camera_text(e, "Camera")
            if self.picker is not None:
                self.picker.close()
            self._close_controls()
            for obj in self.toolbar:
                obj.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            cam.apply_controls(self.camera, self.opts)
            self.error = None
            if self.controls is None:
                for obj in self.toolbar:
                    obj.remove_flag(lv.obj.FLAG.HIDDEN)
        self.reopen = False

    def _unbuild(self):
        try:
            if self.active is not None:
                self.active.close()
        finally:
            if self.body is not None:
                self.body.delete()
                self.body = None
            # Image descriptors and their pixels live until LVGL drops the widgets.
            self.active = self.preview = None

    def _change(self):
        with hold():
            if self.camera is None and self.requested is None:
                old_error = self.error
                self._open()
                if self.camera is None and old_error == self.error:
                    return
            name, self.requested = self.requested or self.name, None
            self._unbuild()
            if self.controls is not None and name != self.name:
                self._close_controls()
            self.name = name
            self.mode_label.set_text(name)
            if self.reopen:
                self._open()
            self.note.set_text("")
            self._make_body()
            if self.camera is None:
                self.message(self.error + "\n\nTap here to try again.", hide=True, on_tap=self._reopen)
                self._keep(name)
                return
            try:
                self.active = _mode(name)(self)
                self.active.open()
            except Exception as e:
                # The picker stays, so another mode can still be chosen.
                print("camera: %s didn't open:" % name, repr(e))
                try:
                    self._unbuild()
                except Exception as e2:  # it may have opened only in part
                    print("camera: %s didn't close:" % name, repr(e2))
                self._make_body()
                self.message("%s didn't open: %s\n\nTap here to try again." % (name, str(e) or type(e).__name__), on_tap=self._reopen)
            else:
                self._keep(name)

    def _make_body(self):
        self.body = _panel(self.scope.root, 0, self.top, self.width, self.bottom - self.top)
        if self.controls is not None:
            self.body.add_flag(lv.obj.FLAG.HIDDEN)

    def _keep(self, name):
        """Save the mode to open in next time."""
        if self.config["mode"] == name:
            return
        self.config["mode"] = name
        try:
            with open(data.join(self.scope.data_dir, "config.json"), "w") as f:
                json.dump(self.config, f)
        except OSError as e:
            print("camera: couldn't keep the mode:", e)

    def message(self, text, hide=False, on_tap=None):
        """Show why the camera or a mode is unavailable and how to retry."""
        no_camera_round = self.round and hide
        if no_camera_round:
            # Leave the floating Home button clear even without a header.
            x, y, span, height = ui.round_area(self.scope, top=ui.HEADER)
            box = self.body
            box.set_pos(x, y)
            box.set_size(span, height)
        else:
            span = self.span
            box = _panel(self.body, self.left, 0, span, self.bottom - self.top)
        compact = self.narrow or (no_camera_round and self.width < 360)
        box.add_flag(lv.obj.FLAG.SCROLLABLE)
        if compact:
            box.set_scroll_dir(lv.DIR.VER)
        msg = ui.label(box, text, ui.tiny if compact else ui.small, ui.WHITE)
        msg.set_width(span - 8)
        msg.set_pos(4, 0)
        if no_camera_round:
            msg.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
        if on_tap is not None:
            for obj in (box, msg):
                obj.add_flag(lv.obj.FLAG.CLICKABLE)
                obj.add_event_cb(lambda e: on_tap(), lv.EVENT.CLICKED, None)
        if hide:
            button = ui.hide_button(self.scope, "No camera", msg)
            if button is not None:
                button.set_parent(box)
                if compact:
                    button.set_height(28)
                    button.get_child(0).set_style_text_font(ui.small, 0)
                if no_camera_round:
                    box.update_layout()
                    msg.set_y(max(0, (height - msg.get_height() - button.get_height() - 8) // 2))
                button.align_to(msg, lv.ALIGN.OUT_BOTTOM_MID, 0, 8)

    def layout(self, longest=400, details=40, own=False):
        """Make the preview and return the panel beside or below it."""
        w = self.span
        h = self.bottom - self.top
        if self.side:
            dw = max(145, w * 3 // 8)
            max_w, max_h = w - dw - 12, h
        else:
            max_w, max_h = w, h - details - 6
        cw, ch = self.camera.size()[:2]
        pw = min(longest, max_w, max_h * cw // ch) & ~1
        ph = min(longest, max_h, pw * ch // cw) & ~1
        pw = min(pw, (ph * cw // ch) & ~1)
        x = self.left + (max_w - pw) // 2
        y = (max_h - ph) // 2 if self.side else 0
        rx, ry = (self.left + max_w + 12, 0) if self.side else (self.left, ph + 6)
        rw = dw if self.side else w
        self.preview = cam.Preview(self.body, x, y, pw, ph, (self.scope.rect[0], self.scope.rect[1] + self.top), own=own)
        return _panel(self.body, rx, ry, rw, h - ry), rw, h - ry

    def show(self):
        if self.preview.capture(self.camera):
            self.preview.show()

    def step(self):
        if self.requested == self.name and (self.active is not None or self.camera is None):
            self.requested = None
        if self.requested is not None or self.reopen:
            self._change()
        if self.active is not None:
            self.active.step(self.controls is None)

    def tune(self):
        if self.controls is not None:
            self._close_controls()
            self.body.remove_flag(lv.obj.FLAG.HIDDEN)
            return
        self.body.add_flag(lv.obj.FLAG.HIDDEN)
        w = min(340, self.span)
        self.note.add_flag(lv.obj.FLAG.HIDDEN)
        root = self.controls = _panel(self.scope.root, (self.width - w) // 2, self.top, w, self.bottom - self.top)
        if self.round:
            root.add_flag(lv.obj.FLAG.SCROLLABLE)

        def apply():
            if self.camera is not None:
                cam.apply_controls(self.camera, self.opts)

        def light_text():
            level = cam.LIGHT[self.opts["light"] % len(cam.LIGHT)][0]
            return ("Light\n%s" if self.round else "Light: %s") % level

        def light():
            self.opts["light"] = (self.opts["light"] + 1) % len(cam.LIGHT)
            light_label.set_text(light_text())
            apply()

        room = (w - 12) // 3
        b, light_label = ui.button(root, light_text(), light, w=room, h=38, font=ui.tiny if self.round else ui.small)
        b.set_pos(0, 0)
        light_label.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)

        def toggle(key):
            self.opts[key] = not self.opts[key]
            buttons[key].set_style_bg_color(ui.ACCENT if self.opts[key] else ui.PANEL, 0)
            self._reopen()

        buttons = {}
        for i, (key, title) in enumerate((("flip", "Flip"), ("mirror", "Mirror"))):
            b, _ = ui.button(root, title, lambda key=key: toggle(key), w=room, h=38,
                             font=ui.small, color=ui.ACCENT if self.opts[key] else ui.PANEL)
            b.set_pos((i + 1) * (room + 6), 0)
            buttons[key] = b
        bright = ui.label(root, "Brightness %d%%" % self.opts["bright"], ui.small, ui.WHITE)
        bright.set_pos(8, 43)
        def released(level):
            self.opts["bright"] = level
            apply()

        slider = SettingRow(root, "", "slider", self.opts["bright"], on_release=released,
                            on_change=lambda level: bright.set_text("Brightness %d%%" % level))
        slider.row.set_size(w - 28, 22)
        slider.row.set_pos(14, 63)
        slider.control.set_height(10)

    def _close_controls(self):
        if self.controls is not None:
            self.controls.delete()
            self.controls = None
            self.note.remove_flag(lv.obj.FLAG.HIDDEN)

    def close(self):
        if self.picker is not None:
            self.picker.close()
        self._close_controls()
        try:
            self._unbuild()
        finally:
            if self.camera is not None:
                self.camera.deinit()
                self.camera = None


def main(scope):
    global state
    state = Camera(scope)
