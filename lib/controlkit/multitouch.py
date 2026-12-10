# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play several keys or pads at once, one finger on each.

LVGL gives a screen one pointer, so a key that plays a note hears one finger
at a time and a chord plays one note. Where the screen reports every finger
(a computer's window on a touch screen, a phone, a browser page, a board's
panel that reports several points), `MultiTouch` follows each finger itself:
it tells a target when a finger lands on it or slides onto it, where the
finger moves while it's there, and when that finger lifts or slides off. The
mouse is one more finger. Where the screen reports one point (a board's
single-touch panel), the targets fall back to LVGL's own press and release,
and play one at a time as before::

    touch = MultiTouch(scope.app.devices, scope.subscribe)
    touch.add(key, lambda x, y: note_on(60), lambda: note_off(60))
    touch.add(stick, stick_to, stick_centre, move=stick_to, lock=True)

A knob or a keypad's Enter presses a target that has focus, as LVGL presses
any control, so a board with no touch plays the same targets.

A finger is matched to the topmost clickable object under it, so a dialog
or a menu over the keys takes the touch as it should, and a key on a screen
that isn't showing is never played.
"""

import lvgl as lv

from ._safe import safe

try:
    from omnipython import events
    from appdev import HOST
except ImportError:  # no omnipython: every target takes LVGL's one pointer
    events = None
    HOST = None

#: How many parents up from the object under a finger a target is looked for:
#: a key's label is under the finger, and the key is its parent.
_DEPTH = 4
#: The mouse's source, beside the fingers' ids.
_MOUSE = "mouse"


def _point(obj):
    """Where LVGL's pointer is now, as (x, y); for a knob or a key, which
    has no place, the middle of *obj*. None with no input."""
    indev = lv.indev_active()
    if indev is None:
        return None
    if indev.get_type() != lv.INDEV_TYPE.POINTER:
        return _middle(obj)
    p = lv.point_t()
    indev.get_point(p)
    return p.x, p.y


def _middle(obj):
    a = lv.area_t()
    obj.get_coords(a)
    return (a.x1 + a.x2) // 2, (a.y1 + a.y2) // 2


def _by_knob():
    """True when LVGL is handling a knob, a wheel's click or a key now, not a pointer."""
    indev = lv.indev_active()
    return indev is not None and indev.get_type() != lv.INDEV_TYPE.POINTER


class MultiTouch:
    """Follow every finger over a set of targets, each played on its own.

    Args:
        devices: the app's input devices (``scope.app.devices``). The ones
            that are a computer's window, a page or a phone's screen report
            each finger, and so does a board's touch panel whose ``fingers``
            is above 1.
        subscribe: how to subscribe to a device, called as
            ``subscribe(device, callback, event_types)``. Pass an app scope's
            ``subscribe`` so the subscription ends with the app; without it,
            the device's own ``subscribe`` is used and `close` ends it.
    """

    def __init__(self, devices, subscribe=None):
        self._targets = []   # [obj, down, up, move, lock]
        self._held = {}      # source -> its target's entry, or None once it slid off
        self._hosts = []
        self._cb = safe(self._follow)  # a device's poll carries on past an error here
        if events is None:
            return
        kinds = (events.FINGERDOWN, events.FINGERUP, events.FINGERMOTION,
                 events.MOUSEBUTTONDOWN, events.MOUSEBUTTONUP, events.MOUSEMOTION)
        for dev in devices:
            if getattr(dev, "type", None) != HOST and getattr(dev, "fingers", 1) < 2:
                continue
            self._hosts.append(dev)
            if subscribe is not None:
                subscribe(dev, self._cb, kinds)
            else:
                dev.subscribe(self._cb, kinds)

    @property
    def active(self):
        """True when the screen reports every finger, so targets play together."""
        return bool(self._hosts)

    @property
    def held(self):
        """How many fingers (the mouse among them) are on a target now."""
        return sum(1 for entry in self._held.values() if entry is not None)

    def add(self, obj, down, up, move=None, lock=False):
        """Play *obj*: ``down(x, y)`` when a finger lands or slides onto it,
        ``up()`` when that finger lifts or slides off.

        With *move*, ``move(x, y)`` is called as the finger moves while it
        holds *obj*, as a stick needs. With *lock*, the finger keeps *obj*
        until it lifts, even off its edge, and sliding onto *obj* doesn't
        take it: only a finger that lands on it does.

        *obj* is made clickable, so LVGL finds it under a finger, and its
        swipes are its own: a finger sliding over the keys plays them rather
        than swiping the screen. While a finger holds it, it has
        ``lv.STATE.PRESSED``. A knob's or a key's press on it, once it has
        focus, calls ``down`` with its middle and ``up`` on release.
        """
        obj.add_flag(lv.obj.FLAG.CLICKABLE)
        obj.remove_flag(lv.obj.FLAG.GESTURE_BUBBLE)
        if lock:
            obj.add_flag(lv.obj.FLAG.PRESS_LOCK)
        if not self._hosts:
            self._lvgl_edges(obj, down, up, move)
            return
        entry = [obj, down, up, move, lock]
        self._targets.append(entry)
        obj.add_event_cb(safe(lambda e: self._deleted(entry)), lv.EVENT.DELETE, None)
        self._knob_edges(obj, down, up)

    def clear(self):
        """Forget every target, letting go of what's held first."""
        for source in list(self._held):
            self._let_go(source)
        self._targets = []

    def close(self):
        """Let go of everything and stop listening to the devices."""
        self.clear()
        for dev in self._hosts:
            dev.unsubscribe(self._cb)
        self._hosts = []

    # ---- one pointer, as LVGL gives it --------------------------------------------

    @staticmethod
    def _lvgl_edges(obj, down, up, move=None):
        def pressed(_e):
            p = _point(obj)
            if p is not None:
                down(p[0], p[1])

        obj.add_event_cb(safe(pressed), lv.EVENT.PRESSED, None)
        obj.add_event_cb(safe(lambda e: up()), lv.EVENT.RELEASED, None)
        obj.add_event_cb(safe(lambda e: up()), lv.EVENT.PRESS_LOST, None)
        if move is not None:
            def pressing(_e):
                if _by_knob():
                    return  # a held knob stays where it pressed
                p = _point(obj)
                if p is not None:
                    move(p[0], p[1])

            obj.add_event_cb(safe(pressing), lv.EVENT.PRESSING, None)

    @staticmethod
    def _knob_edges(obj, down, up):
        """LVGL's own press for a knob or a key, while the fingers are followed here."""
        held = [False]

        def pressed(_e):
            if _by_knob():
                held[0] = True
                x, y = _middle(obj)
                down(x, y)

        def released(_e):
            if held[0]:
                held[0] = False
                up()

        obj.add_event_cb(safe(pressed), lv.EVENT.PRESSED, None)
        obj.add_event_cb(safe(released), lv.EVENT.RELEASED, None)
        obj.add_event_cb(safe(released), lv.EVENT.PRESS_LOST, None)

    # ---- every finger ---------------------------------------------------------------

    def _follow(self, e, *_):
        t = e.type
        if t == events.FINGERDOWN or t == events.FINGERMOTION:
            self._at(e.finger_id, e.pos, t == events.FINGERDOWN)
        elif t == events.FINGERUP:
            self._let_go(e.finger_id)
        elif getattr(e, "touch", False):
            return  # the mouse a host makes of the first finger, which is followed already
        elif t == events.MOUSEBUTTONDOWN:
            if e.button == 1:
                self._at(_MOUSE, e.pos, True)
        elif t == events.MOUSEBUTTONUP:
            if e.button == 1:
                self._let_go(_MOUSE)
        elif t == events.MOUSEMOTION:
            if e.buttons and e.buttons[0]:
                self._at(_MOUSE, e.pos, False)

    def _at(self, source, pos, landing):
        """*source* is at *pos*: play what's under it, if that changed, or
        tell the target it holds where it moved."""
        if not landing and source not in self._held:
            return  # it landed off every target: sliding on doesn't play
        x, y = int(pos[0]), int(pos[1])
        held = self._held.get(source)
        if held is not None and held[4]:
            # Locked: the target keeps this finger wherever it goes.
            if held[3] is not None:
                held[3](x, y)
            return
        entry = self._under(x, y) if self._targets else None
        if source in self._held and held is entry:
            if entry is not None and entry[3] is not None:
                entry[3](x, y)
            return
        self._let_go(source)
        if entry is None and landing:
            return
        if entry is not None and entry[4] and not landing:
            entry = None  # a locked target is taken only by a finger landing on it
        self._held[source] = entry
        if entry is not None:
            entry[0].add_state(lv.STATE.PRESSED)
            entry[1](x, y)

    def _let_go(self, source):
        entry = self._held.pop(source, None)
        if entry is None:
            return
        if entry in self._targets and entry not in self._held.values():
            entry[0].remove_state(lv.STATE.PRESSED)  # unless another finger is on it too
        entry[2]()

    def _under(self, x, y):
        """The target topmost under (x, y) on the screen showing, or None."""
        p = lv.point_t()
        p.x = x
        p.y = y
        for layer in (lv.layer_sys(), lv.layer_top()):
            if lv.indev_search_obj(layer, p) is not None:
                return None  # a menu, a dialog or the bar is over it
        obj = lv.indev_search_obj(lv.screen_active(), p)
        for _ in range(_DEPTH):
            if obj is None:
                return None
            for entry in self._targets:
                if entry[0] == obj:
                    return entry
            obj = obj.get_parent()
        return None

    def _deleted(self, entry):
        if entry in self._targets:
            self._targets.remove(entry)
        for source, held in list(self._held.items()):
            if held is entry:
                del self._held[source]
                entry[2]()
