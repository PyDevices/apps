# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Alarms: set, change and delete the device's alarms.

The list shows each alarm with its time, the days it repeats and its label,
and a switch to turn it on or off. Tap an alarm to change it, or Add for a
new one: the time on two wheels, the days it repeats (none rings once), and
a label. The alarms ring whatever app is open (`applibs.time.alarms`), so this app
needn't be.
"""

import lvgl as lv
from applibs.time import alarms
from applibs.app import keys, services
from applibs.app.shell import is_round
from applibs.ui import look as ui

LETTERS = ("M", "T", "W", "T", "F", "S", "S")


def _plain(obj):
    obj.set_style_bg_opa(lv.OPA.TRANSP, 0)
    obj.set_style_border_width(0, 0)
    obj.set_style_pad_all(0, 0)
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return obj


def _when(alarm):
    """"Weekdays, Work": the line under an alarm's time."""
    said = alarms.days_text(alarm.get("days"))
    if alarm.get("label"):
        said += ", " + alarm["label"]
    return said


def _next_line():
    """"Next: Tue 07:00", or "" with none set."""
    found = alarms.next_alarm()
    if found is None:
        return ""
    when, a = found
    day = alarms.DAYS[alarms.weekday(when // 86400)]
    return "Next: %s %s%s" % (day, alarms.clock_text(a["hour"], a["minute"]), " (snoozed)" if a.get("snoozed") else "")


class AlarmsApp:
    def __init__(self, scope):
        self.scope = scope
        self.small = ui.compact(scope)
        self.round = is_round()
        self.col = None
        self.editing = None  # the alarm being changed, a dict, or None in the list
        self._heard = services.subscribe(self._changed)
        scope.on_close(lambda: services.unsubscribe(self._heard))
        scope.root.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.show_list()

    def _changed(self, name):
        if name == alarms.NAME and self.editing is None and not self.scope.closed:
            self.show_list()

    def _fresh(self):
        if self.col is not None:
            keys.hide()
            self.col.delete()
        self.col = ui.column(self.scope, scroll=True)
        return self.col

    # -- the list ------------------------------------------------------------------

    def show_list(self):
        self.editing = None
        col = self._fresh()
        if not services.enabled(alarms.NAME):
            ui.line(col, "Alarms are off, so none will ring.", ui.small, ui.WARN)
            ui.button(col, "Turn alarms on", lambda: services.enable(alarms.NAME, True), color=ui.PANEL)
        if alarms.local_now(services.settings(alarms.NAME).get("zone")) is None:
            ui.line(col, "The clock isn't set yet, so no alarm can ring. Join a Wi-Fi network in Settings.",
                    ui.small, ui.WARN)
        listed = alarms.listing()
        nxt = _next_line()
        if nxt:
            ui.line(col, nxt, ui.small, ui.ACCENT)
        if not listed:
            ui.line(col, "No alarms yet.", ui.font, ui.MUTED)
        for a in listed:
            self._row(col, a)
        add, _ = ui.button(col, "Add alarm", self.add, color=ui.ACCENT, font=ui.font)
        if self.round:
            add.set_width(lv.pct(100))
        # Room under the last row: a round screen's bottom curves in.
        if self.round:
            lv.obj(col).set_size(1, self.scope.size[1] // 6)

    def _row(self, col, a):
        row = _plain(lv.obj(col))
        row.set_size(lv.pct(100), lv.SIZE_CONTENT)
        row.add_flag(lv.obj.FLAG.CLICKABLE)
        row.set_style_bg_color(ui.PANEL, 0)
        row.set_style_bg_opa(lv.OPA.COVER, 0)
        row.set_style_radius(12, 0)
        row.set_style_pad_all(6 if self.small else 12, 0)
        on = a.get("on")
        tint = ui.WHITE if on else ui.MUTED
        time = ui.label(row, alarms.clock_text(a["hour"], a["minute"]), ui.big if self.small else ui.huge, tint)
        time.align(lv.ALIGN.TOP_LEFT, 0, 0)
        said = ui.label(row, _when(a), ui.tiny if self.small else ui.small, ui.MUTED)
        said.set_long_mode(lv.label.LONG_MODE.DOTS)
        said.set_width(lv.pct(70))
        time.update_layout()
        said.set_pos(0, time.get_height())
        switch = lv.switch(row)
        switch.align(lv.ALIGN.RIGHT_MID, 0, 0)
        if self.small:
            switch.set_size(44, 24)
        if on:
            switch.add_state(lv.STATE.CHECKED)
        alarm_id = a["id"]

        def flipped(e):
            alarms.turn(alarm_id, switch.has_state(lv.STATE.CHECKED))

        switch.add_event_cb(flipped, lv.EVENT.VALUE_CHANGED, None)
        row.add_event_cb(lambda e: self.edit(alarm_id), lv.EVENT.CLICKED, None)
        keys.join(row)
        return row

    # -- adding and changing ----------------------------------------------------------

    def add(self):
        self.show_edit({"hour": 7, "minute": 0, "days": [], "label": "", "on": True})

    def edit(self, alarm_id):
        for a in alarms.listing():
            if a["id"] == alarm_id:
                self.show_edit(a)
                return

    def show_edit(self, alarm):
        self.editing = dict(alarm)
        col = self._fresh()
        ui.line(col, "Change alarm" if alarm.get("id") else "New alarm", ui.small, ui.MUTED)

        wheels = _plain(lv.obj(col))
        wheels.set_size(lv.pct(100), lv.SIZE_CONTENT)
        wheels.set_flex_flow(lv.FLEX_FLOW.ROW)
        wheels.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        wheels.set_style_pad_column(8, 0)
        rows = 3 if self.small else 5
        font = ui.big if self.small else ui.huge
        hour = self._wheel(wheels, 24, alarm["hour"], rows, font)
        ui.label(wheels, ":", font, ui.WHITE)
        minute = self._wheel(wheels, 60, alarm["minute"], rows, font)

        ui.line(col, "Repeat", ui.tiny, ui.MUTED)
        days = _plain(lv.obj(col))
        days.set_size(lv.pct(100), lv.SIZE_CONTENT)
        days.set_flex_flow(lv.FLEX_FLOW.ROW)
        days.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        side = 26 if self.small else 48
        chosen = alarm.get("days") or []
        toggles = []
        for i, letter in enumerate(LETTERS):
            b = lv.button(days)
            b.set_size(side, side)
            b.set_style_pad_all(0, 0)
            b.set_style_radius(lv.RADIUS_CIRCLE, 0)
            b.set_style_bg_color(ui.KEY, 0)
            b.set_style_bg_color(ui.ACCENT, lv.STATE.CHECKED)
            b.add_flag(lv.obj.FLAG.CHECKABLE)
            if i in chosen:
                b.add_state(lv.STATE.CHECKED)
            lbl = ui.label(b, letter, ui.tiny if self.small else ui.font, ui.WHITE)
            lbl.center()
            toggles.append(b)
        said = ui.line(col, alarms.days_text(chosen), ui.tiny, ui.MUTED)

        def picked_days():
            return [i for i, b in enumerate(toggles) if b.has_state(lv.STATE.CHECKED)]

        for b in toggles:
            b.add_event_cb(lambda e: said.set_text(alarms.days_text(picked_days())), lv.EVENT.VALUE_CHANGED, None)

        field = lv.textarea(col)
        field.set_one_line(True)
        field.set_max_length(24)
        field.set_width(lv.pct(100))
        field.set_placeholder_text("Label")
        field.set_text(alarm.get("label") or "")
        keys.attach(field)

        def save():
            kept = dict(self.editing)
            kept.update(hour=hour.get_selected(), minute=minute.get_selected(), days=picked_days(),
                        label=field.get_text().strip(), on=True)
            alarms.save_alarm(kept)
            self.show_list()

        def delete():
            alarms.remove(self.editing["id"])
            self.show_list()

        buttons = _plain(lv.obj(col))
        buttons.set_size(lv.pct(100), lv.SIZE_CONTENT)
        buttons.set_flex_flow(lv.FLEX_FLOW.ROW_WRAP)
        buttons.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        buttons.set_style_pad_column(8, 0)
        buttons.set_style_pad_row(8, 0)
        font = ui.small if self.small else ui.font
        ui.button(buttons, "Save", save, color=ui.ACCENT, font=font)
        ui.button(buttons, "Cancel", self.show_list, color=ui.KEY, font=font)
        if alarm.get("id"):
            ui.button(buttons, "Delete", delete, color=ui.BAD, font=font)
        if self.round:
            lv.obj(col).set_size(1, self.scope.size[1] // 5)
        field.add_event_cb(lambda e: keys.hide(), lv.EVENT.READY, None)

    def _wheel(self, parent, count, value, rows, font):
        r = lv.roller(parent)
        r.set_options("\n".join("%02d" % i for i in range(count)), lv.roller.MODE.NORMAL)
        r.set_visible_row_count(rows)
        r.set_style_text_font(font, 0)
        r.set_selected(value, False)
        return r


def main(scope):
    AlarmsApp(scope)
