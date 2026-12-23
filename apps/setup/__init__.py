# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Walk through the device's setup steps on its screen."""

import lvgl as lv

from applibs import setup
from applibs.app import host, keys, settings
from applibs.app.shell import is_round
from applibs.ui import look as ui
from applibs.ui.textfield import TextField


def main(scope):
    if scope.launcher is not None:
        setup.discover(scope.launcher)
    _Wizard(scope)


def _qr(parent, text):
    if hasattr(lv, "qrcode"):
        qr = lv.qrcode(parent)
        qr.set_size(128)
        qr.set_style_border_width(16, 0)
        qr.set_style_border_color(lv.color_hex(0xFFFFFF), 0)
        data = text.encode()
        qr.update(data, len(data))


def _wifi_escape(text):
    for char in '\\;,:"':
        text = text.replace(char, "\\" + char)
    return text


class _Wizard:
    def __init__(self, scope):
        self._scope = scope
        self._col = ui.column(scope, scroll=True)
        if not is_round():
            self._col.set_style_pad_top(12, 0)
        self._col.set_style_pad_row(8, 0)
        self._working = False
        self._phone_stop = None
        self._refresh()
        self._draw()
        if self._index < len(self._states) and self._states[self._index]["id"] == "wifi":
            self._submit({"action": "scan"}, scan=True)
        scope.every(2000, self._poll)
        scope.on_close(self._stop_phone)

    def _refresh(self):
        self._states = setup.snapshot()
        self._index = len(self._states)
        for i, step in enumerate(self._states):
            if not step["done"] and not step["skipped"]:
                self._index = i
                break

    def _poll(self, timer):
        if self._working:
            return
        old, index = self._states, self._index
        self._refresh()
        if self._phone_stop:
            if self._index == len(self._states) and not any(step["busy"] for step in self._states):
                self._stop_phone()
                self._draw()
            return
        if index != self._index or [s["id"] for s in old] != [s["id"] for s in self._states]:
            self._draw()
        elif index < len(self._states):
            before, now = old[index], self._states[index]
            if [(f.id, f.web_only) for f in before["fields"]] != [(f.id, f.web_only) for f in now["fields"]]:
                self._draw()

    def _skip(self):
        if not self._working:
            setup.skip(self._states[self._index]["id"])
            self._refresh()
            self._draw()

    def _done(self, home):
        if not settings.get("setup_offer_dismissed", False):
            settings.put("setup_offer_dismissed", True)
        self._scope.switch(home)

    def _clear(self):
        keys.hide()
        self._col.clean()
        self._col.scroll_to_y(0, False)

    def _draw(self, message=""):
        self._clear()
        if self._index >= len(self._states):
            ui.line(self._col, "Setup finished", ui.font, ui.TEXT)
            home = getattr(self._scope.launcher, "home", None)
            if home is not None:
                ui.button(self._col, "Done", lambda: self._done(home), font=ui.small)
            return
        step = self._states[self._index]
        ui.line(self._col, "Step %d of %d" % (self._index + 1, len(self._states)), ui.small, ui.MUTED)
        ui.line(self._col, step["title"], ui.font, ui.TEXT)
        self._message = ui.line(self._col, message, ui.small, ui.MUTED)
        actions = ui.plain(lv.obj(self._col))
        actions.set_size(lv.pct(100), lv.SIZE_CONTENT)
        actions.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
        actions.set_style_pad_gap(8, 0)
        ui.button(actions, "Skip", self._skip, font=ui.small, color=ui.KEY)
        if step["id"] == "wifi":
            ui.button(actions, "Use my phone instead", self._phone, font=ui.small)
            self._wifi(step)
        else:
            self._fields(step)

    def _wifi(self, step):
        networks = next(f.choices for f in step["fields"] if f.id == "ssid")
        if networks == {}:
            ui.line(self._col, "No networks found", ui.small, ui.MUTED)
        networks = networks or {}
        for ssid in sorted(networks, key=networks.get, reverse=True):
            ui.button(self._col, "%s  %d dBm" % (ssid, networks[ssid]),
                      lambda ssid=ssid: self._network(ssid), font=ui.small)
        ui.button(self._col, "Other network...", self._network, font=ui.small)
        ui.button(self._col, "Rescan", lambda: self._submit({"action": "scan"}, scan=True), font=ui.small)

    def _network(self, ssid=None):
        if self._working:
            return
        self._clear()
        ui.line(self._col, ssid or "Other network", ui.font, ui.TEXT)
        self._message = ui.line(self._col, "", ui.small, ui.MUTED)
        name = TextField(self._col, placeholder="Network name") if ssid is None else None

        hidden = None

        def join(password):
            self._submit({"ssid": name.text() if name else ssid, "password": password,
                          "hidden": hidden is not None and hidden.has_state(lv.STATE.CHECKED)})

        password = TextField(self._col, placeholder="Password", password=True, on_done=join)
        if name is not None:
            hidden = lv.checkbox(self._col)
            hidden.set_text("Hidden network")
        ui.button(self._col, "Join", lambda: join(password.text()), font=ui.small)
        def back():
            if not self._working:
                self._draw()

        ui.button(self._col, "Back", back, font=ui.small)
        (name or password).open()

    def _fields(self, step):
        if any(f.web_only for f in step["fields"]):
            ui.line(self._col, "Finish on your phone", ui.font, ui.TEXT)
            try:
                from applibs.setup import web

                if host() in ("board", "circuitpython"):
                    web.serve()
                url = web.url()
                if url and "://localhost" not in url:
                    address = url + step["id"] + "/"
                    _qr(self._col, address)
                    self._message.set_text(address)
                else:
                    self._message.set_text("Open the Setup page on a networked board.")
            except (ImportError, OSError, RuntimeError, ValueError) as exc:
                self._message.set_text(str(exc))
            return
        readers = {}
        for field in step["fields"]:
            if field.kind == "status":
                ui.line(self._col, str(field.value or ""), ui.small, ui.MUTED)
                continue
            ui.line(self._col, field.label, ui.small, ui.MUTED)
            if field.kind == "checkbox":
                control = lv.switch(self._col)
                if field.value:
                    control.add_state(lv.STATE.CHECKED)
                readers[field.id] = lambda control=control: control.has_state(lv.STATE.CHECKED)
            else:
                secret = field.kind == "password"
                control = TextField(self._col, text="" if secret else field.value or "", password=secret)
                readers[field.id] = control.text
        ui.button(self._col, "Save", lambda: self._submit({k: read() for k, read in readers.items()}))

    def _submit(self, values, scan=False):
        if self._working:
            return
        step = self._states[self._index]
        keys.hide()
        self._working = True
        self._message.set_text("Scanning..." if scan else "Working...")

        def work():
            result = setup.submit(step["id"], values)
            return result.then() if result.wait else result

        def done(result, error):
            self._working = False
            self._refresh()
            message = str(error) if error else result.message
            if self._index >= len(self._states) or self._states[self._index]["id"] != step["id"]:
                self._draw()
            elif scan:
                self._draw(message)
            elif error or not result.ok:
                self._message.set_text(message or "Try again.")
            else:
                self._draw(message)

        self._scope.worker.submit(work, done)

    def _phone(self):
        if self._working:
            return
        try:
            import wifi_manager
            from applibs.setup import portal

            url = portal.start()
            self._phone_stop = portal.stop
            info = wifi_manager.hotspot()
        except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
            self._stop_phone()
            self._message.set_text("Could not start phone setup. %s" % exc)
            return
        self._clear()
        ui.button(self._col, "Back to Setup", self._stop_phone_view, font=ui.small)
        ui.line(self._col, "Join Wi-Fi %s" % info["name"], ui.font, ui.TEXT)
        ui.line(self._col, "Password: %s" % info["password"], ui.small, ui.TEXT)
        _qr(self._col, "WIFI:T:WPA;S:%s;P:%s;;" % (_wifi_escape(info["name"]), _wifi_escape(info["password"])))
        ui.line(self._col, "Then open %s" % url, ui.small, ui.TEXT)
        advice = portal.hint(url)
        if advice:
            ui.line(self._col, advice, ui.small, ui.MUTED)
        _qr(self._col, url)

    def _stop_phone(self):
        if self._phone_stop:
            self._phone_stop()
            self._phone_stop = None

    def _stop_phone_view(self):
        self._stop_phone()
        self._refresh()
        self._draw()
