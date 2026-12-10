# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Update: take the newest release of the libraries and apps on this board.

When it opens, it joins Wi-Fi if it has to and asks the package indexes
which packages have a newer release. Each one it can install has a box,
ticked to start with: untick any to leave and tap Update. Every file
downloads before any is put in place, so a dropped connection leaves the
board as it was. Then it says what changed, and restarts into Home when the
running program had already loaded one of them.

The list comes in up to three groups, each under a heading that says once
what its rows have in common. A package the firmware carries is listed
without a box: its newer release comes with a firmware update, since a copy
beside it would never run. So is a release that needs a newer copy of
something the firmware carries, such as an app library that calls what only
a newer endpointkit has: installing it would stop Home, so it waits under a
line saying what it needs.

It offers final releases unless pre-releases are switched on, on Settings'
Device page. The firmware itself isn't updated here. On a computer, pip
keeps OmniPython and the apps up to date, and the app says so.
"""

import lvgl as lv
import omip

from applibs.app import launcher
from applibs.ui.busy import Busy
from applibs.app import wifi as net, updates
from applibs.ui import look as ui

#: How long what changed shows before the app restarts into Home, in milliseconds.
RESTART_MS = 4000

#: What a computer runs instead.
PIP = "pip install -U omnipython-apps"

#: Where omip can install: a board, and MicroPython on a computer.
HOSTS = ("board", "circuitpython", "desktop")


#: Between the version a board has and the newer one, in the fonts' own symbols.
ARROW = lv.SYMBOL.RIGHT

#: The heading over each group of rows, by `group`.
HEADINGS = {
    "update": "Ready to update",
    "firmware": "Come with a firmware update",
    "waits": "Need a newer firmware first",
}


def group(row):
    """Which group a row of ``omip.outdated`` goes in: "update", "firmware" or "waits".

    Its last field is False for one omip can install, True for one the
    firmware carries, and a string saying why for one that needs a newer copy
    of something the firmware carries.
    """
    held = row[3]
    if not held:
        return "update"
    return "waits" if isinstance(held, str) else "firmware"


def row_text(row):
    """One line for a row of ``omip.outdated``: the package, its version, and the newer one."""
    name, have, newest, _ = row
    return "%s %s %s %s" % (name, have, ARROW, newest)


def changed_text(changed):
    """What ``omip.update`` changed, a line a package."""
    lines = []
    for name, was, now, _ in changed:
        lines.append("%s %s, now %s" % (name, was, now) if was else "%s %s, added" % (name, now))
    return "\n".join(lines)


def channel_text(pre):
    """Which releases are offered, and where that changes."""
    if pre:
        return "Pre-releases are on: the newest release of every kind. Settings, Device, switches them off."
    return "Final releases only. Settings, Device, offers pre-releases too."


def can_update():
    """None when this interpreter can update its packages, else why not."""
    h = launcher.host()
    if h == "cpython":
        return "On a computer, pip keeps OmniPython and the apps up to date:\n%s" % PIP
    if h not in HOSTS:
        return "In a browser, the page loads the newest release each time it opens."
    if not hasattr(omip, "outdated"):
        return "This firmware's omip can't check for updates: flash a newer firmware first."
    return None


class Screen:
    """The app's screen: what's happening, the list, and one button."""

    def __init__(self, scope, pre):
        self.scope = scope
        scope.root.set_style_bg_color(ui.BG, 0)
        scope.root.set_style_bg_opa(lv.OPA.COVER, 0)
        small = ui.compact(scope)
        self.status = ui.status(scope)
        self.button, self.button_label = ui.button(scope.root, "Update", self._tapped, font=ui.small if small else ui.font)
        self.action = None
        top = 0 if small else 40
        bottom = ui.at_bottom(scope, self.button)
        self.col = ui.column(scope, y=top, h=bottom - top - 4, scroll=True)
        self.col.set_scroll_dir(lv.DIR.VER)
        self.head = ui.line(self.col, "", ui.font if small else ui.big, ui.WHITE)
        self.spin = Busy(self.col, font=ui.tiny if small else ui.small)
        self.note = ui.line(self.col, channel_text(pre), ui.tiny if small else ui.small, ui.MUTED)
        self.list = ui.plain(lv.obj(self.col))
        self.list.set_width(lv.pct(100))
        self.list.set_height(lv.SIZE_CONTENT)
        self.list.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        self.list.set_style_pad_row(4 if small else 10, 0)
        self.list.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        self.font = ui.small if small else ui.font
        self.small = ui.tiny if small else ui.small
        self.boxes = []
        self.offer(None)

    def say(self, head, status=None, busy=False):
        """Say *head*, with *status* on the status line; *busy* turns the spinner under it."""
        self.head.set_text(head)
        if busy:
            self.spin.start()
        else:
            self.spin.stop()
        self.status.set_text(status if status is not None else "")

    def offer(self, text, action=None):
        """Show the button with *text*, tapped to call ``action()``; hide it with None."""
        self.action = action
        if text is None:
            self.button.add_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.button_label.set_text(text)
            self.button.remove_flag(lv.obj.FLAG.HIDDEN)

    def _tapped(self):
        if self.action is not None:
            self.action()

    def show(self, rows, apply, again):
        """List *rows* in their groups; Update calls ``apply(names)`` with the ticked ones."""
        self.spin.stop()
        self.list.clean()
        self.boxes = []
        for kind in ("update", "firmware", "waits"):
            mine = [row for row in rows if group(row) == kind]
            if not mine:
                continue
            ui.line(self.list, HEADINGS[kind], self.font, ui.ACCENT)
            if kind == "update":
                for row in mine:
                    self._box(row)
            elif kind == "firmware":
                for row in mine:
                    ui.line(self.list, row_text(row), self.font, ui.MUTED)
            else:
                # What they wait for, said once over the rows that wait for it.
                reasons = []
                for row in mine:
                    if row[3] not in reasons:
                        reasons.append(row[3])
                for why in reasons:
                    ui.line(self.list, why, self.small, ui.WARN)
                    for row in mine:
                        if row[3] == why:
                            ui.line(self.list, row_text(row), self.font, ui.MUTED)
        if not rows:
            self.say("Everything is up to date.", "up to date")
            self.offer("Check again", again)
            return
        if not self.boxes:
            self.say("Newer releases wait for a firmware update.", "firmware first")
            self.offer("Check again", again)
            return
        self.say("Newer releases are out.", "%d to update" % len(self.boxes))
        self._count(apply)

    def _box(self, row):
        line = ui.plain(lv.obj(self.list))
        line.set_width(lv.pct(100))
        line.set_height(lv.SIZE_CONTENT)
        line.set_flex_flow(lv.FLEX_FLOW.ROW)
        line.set_flex_align(lv.FLEX_ALIGN.START, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        line.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        box = lv.checkbox(line)
        box.set_text("")
        box.add_state(lv.STATE.CHECKED)
        box.set_ext_click_area(8)
        text = ui.label(line, row_text(row), self.font, ui.WHITE)
        text.set_flex_grow(1)
        text.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.boxes.append((box, row[0]))

        def changed(e):
            self._count(self._apply)

        box.add_event_cb(changed, lv.EVENT.VALUE_CHANGED, None)

    def _count(self, apply):
        self._apply = apply
        names = self.ticked()
        if names:
            self.offer("Update %d" % len(names), lambda: apply(names))
        else:
            self.offer(None)

    def ticked(self):
        return [name for box, name in self.boxes if box.has_state(lv.STATE.CHECKED)]

    def busy(self, head, status):
        self.say(head, status, busy=True)
        self.offer(None)
        for box, _ in self.boxes:
            box.add_state(lv.STATE.DISABLED)

    def done(self, changed, restart, again):
        """Say what *changed*; with *restart*, that Home is next."""
        self.list.clean()
        self.boxes = []
        ui.line(self.list, changed_text(changed) or "Nothing changed.", self.font, ui.WHITE)
        if restart:
            self.say("Updated. Restarting into Home to load the new copies.", "restarting")
        else:
            self.say("Updated.", "updated")
            self.offer("Check again", again)

    def failed(self, head, error, again):
        """Say what failed and why; Check again starts over."""
        self.list.clean()
        self.boxes = []
        self.say(head, "failed")
        ui.line(self.list, str(error), self.font, ui.WARN)
        self.offer("Check again", again)


def main(scope):
    why = can_update()
    if why is not None:
        ui.missing(scope, "not here", why)
        return

    pre = updates.pre()
    screen = Screen(scope, pre)
    st = {"phase": "wifi"}

    def check():
        st["phase"] = "checking"
        screen.list.clean()
        screen.boxes = []
        screen.busy("Asking for newer releases...", "checking")
        scope.worker.submit(lambda: updates.check(pre), checked, key="update-check")

    def checked(rows, error):
        if error is not None:
            screen.failed("Couldn't check for updates.", error, check)
        else:
            screen.show(rows, apply, check)

    def apply(names):
        st["phase"] = "updating"
        screen.busy("Updating %s..." % ", ".join(names), "updating")
        scope.worker.submit(lambda: omip.update(*names, pre=pre, prompt=False), applied, key="update-apply")

    def applied(changed, error):
        if error is not None:
            screen.failed("Not updated.", error, check)
            return
        updates.drop([row[0] for row in changed])
        restart = any(row[3] for row in changed)
        screen.done(changed, restart, check)
        if restart:
            scope.after(RESTART_MS, lambda t: launcher.restart_into(None))

    def wifi(t):
        if st["phase"] != "wifi":
            t.deinit()
            return
        if net.up():
            t.deinit()
            check()
        else:
            screen.say("Joining Wi-Fi...", "no Wi-Fi yet", busy=True)

    screen.say("Joining Wi-Fi...", "", busy=True)
    scope.every(500, wifi)
