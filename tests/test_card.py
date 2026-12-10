# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Sound card: a view of the board's ``soundcard.out`` role.

The app runs on a 320 x 240 display with no window, against an endpointkit
registry with a stand-in USB sound card. It lists the card's choices as
buttons; a tap makes the device's choice, the same one Settings > USB makes;
a choice made anywhere else lights its button and changes what the app says;
what it says follows the computer (set up, sending sound, recording, sound
dropped); and closing the app leaves the choice as it was. Needs LVGL for
CPython and omnipython's endpointkit; without them the tests skip, loudly,
and ``CARD_REQUIRE=1`` makes that a failure.

    python -m unittest tests.test_card
"""

import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")

try:
    import endpointkit
    import lvgl as lv
except ImportError as e:
    lv = None
    MISSING = str(e)
else:
    MISSING = ""

W, H = 320, 240
KIND = "soundcard.out"
SKIP = lv is None and not os.environ.get("CARD_REQUIRE")


class Itf:
    """The USB audio interface: whether the computer has opened each stream."""

    streaming = False
    recording = False


class Card:
    """usbdev.device.endpoints' sound card, without the USB port: each choice
    sets up what the real one would, and the computer comes when `plug` says."""

    LABELS = {"speaker": "Speaker", "mic": "Microphone", "headset": "Headset"}

    def __init__(self, endpointkit):
        ek = endpointkit

        class Provider(ek.Provider):
            def scan(p):
                found = []
                for way, label in self.LABELS.items():
                    state = ek.CONNECTED if self.plugged and p.mode == way else ek.AVAILABLE
                    found.append(p.endpoint(way, label, state))
                found.append(p.endpoint("off", "Off"))
                return found

            def poll(p):
                return p.scan()

            def apply(p, ep, chosen):
                if not chosen:
                    return
                way = None if ep.local_id == "off" else ep.local_id
                p.mode = way
                p.itf = Itf() if way else None
                p.ring = object() if way in ("speaker", "headset") else None
                p.pcm = object() if way in ("mic", "headset") else None
                p.dropped = 0

        self.plugged = False
        self.provider = Provider(KIND, "usb")
        self.provider.mode = None
        self.provider.itf = self.provider.ring = self.provider.pcm = None
        self.provider.dropped = 0


class Scope:
    name = "card"
    header = None
    launcher = None

    def __init__(self, root):
        self.root = root
        self.size = (W, H)
        self.rect = (0, 0, W, H)
        self.status = lv.label(root)
        self.closers = []
        self.ticks = []

    def on_close(self, fn):
        self.closers.append(fn)

    def every(self, ms, fn):
        self.ticks.append(fn)

    def after(self, ms, fn):
        pass

    def tick(self):
        for fn in self.ticks:
            fn(None)

    def close(self):
        for fn in self.closers:
            fn()


@unittest.skipIf(SKIP, "LVGL missing: %s" % MISSING)
class CardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in (TESTS, ROOT, os.path.join(ROOT, "lib")):
            sys.path.insert(0, p)  # lib/ first: tests/appkit would hide the real one
        import _headless

        if not lv.is_initialized() or lv.display_get_default() is None:
            _headless.display(W, H)
        if KIND not in endpointkit.KINDS:  # an omnipython older than the role
            endpointkit.add_kind(KIND, endpointkit.ONE, "Sound card to", "headset_mic")
        cls.ek = endpointkit
        from applibs.ui import look as ui

        cls.ui = ui
        cls.card_app = __import__("apps.card", None, None, ["main"])

    def open_app(self, card=True):
        """Open Sound card over a fresh registry; (registry, card, scope)."""
        reg = self.ek.Registry()
        subs = self.subs = []
        subscribe, unsubscribe = reg.subscribe, reg.unsubscribe

        def counted_subscribe(kind, cb):
            subs.append(cb)
            return subscribe(kind, cb)

        def counted_unsubscribe(cb):
            subs.remove(cb)
            return unsubscribe(cb)

        reg.subscribe, reg.unsubscribe = counted_subscribe, counted_unsubscribe
        fake = Card(self.ek) if card else None
        if fake is not None:
            reg.register(fake.provider)
        saved = self.card_app._registry
        self.card_app._registry = lambda: reg
        self.addCleanup(setattr, self.card_app, "_registry", saved)
        screen = lv.obj(None)
        lv.screen_load(screen)
        scope = Scope(screen)
        self.card_app.main(scope)
        return reg, fake, scope

    def texts(self, obj):
        found = []
        for i in range(obj.get_child_count()):
            child = obj.get_child(i)
            try:
                found.append(lv.label.get_text(child))
            except Exception:
                pass
            found.extend(self.texts(child))
        return found

    def said(self, scope):
        return "\n".join(self.texts(scope.root))

    def button(self, scope, label):
        def walk(obj):
            for i in range(obj.get_child_count()):
                child = obj.get_child(i)
                try:
                    if lv.label.get_text(child) == label:
                        return obj
                except Exception:
                    pass
                hit = walk(child)
                if hit is not None:
                    return hit
            return None

        b = walk(scope.root)
        self.assertIsNotNone(b, "no %s button" % label)
        return b

    def lit(self, scope, label):
        c = self.button(scope, label).get_style_bg_color(0)
        a = self.ui.ACCENT
        return (c.red, c.green, c.blue) == (a.red, a.green, a.blue)

    def test_each_choice_is_a_button_and_off_says_so(self):
        reg, card, scope = self.open_app()
        for label in ("Speaker", "Microphone", "Headset", "Off"):
            self.assertFalse(self.lit(scope, label), label + " lit with nothing chosen")
        self.assertIn("this board isn't a sound card", self.said(scope))
        self.assertIn("Settings > USB", self.said(scope))

    def test_a_tap_makes_the_devices_choice_and_follows_the_computer(self):
        reg, card, scope = self.open_app()
        self.button(scope, "Speaker").send_event(lv.EVENT.CLICKED, None)
        self.assertEqual(reg.chosen(KIND), ["usb:speaker"])
        self.assertEqual(card.provider.mode, "speaker")
        self.assertTrue(self.lit(scope, "Speaker"))
        self.assertFalse(self.lit(scope, "Off"))
        self.assertIn('As a speaker, "', self.said(scope))
        self.assertIn("waiting for the computer", self.said(scope))

        card.plugged = True
        reg.poll()  # the computer sets it up: a state event
        self.assertIn("set up by the computer", self.said(scope))
        self.assertIn("The computer isn't sending sound to it.", self.said(scope))
        self.assertNotIn("recording", self.said(scope), "a speaker has no microphone")

        card.provider.itf.streaming = True
        scope.tick()
        self.assertIn("The computer is sending sound to it.", self.said(scope))

    def test_a_choice_made_elsewhere_lights_its_button(self):
        reg, card, scope = self.open_app()
        card.plugged = True
        reg.select(KIND, ["usb:headset"])  # as Settings > USB's picker does
        reg.poll()
        self.assertTrue(self.lit(scope, "Headset"))
        self.assertFalse(self.lit(scope, "Speaker"))
        self.assertIn('As a headset, "', self.said(scope))
        self.assertIn("The computer isn't recording.", self.said(scope))

        card.provider.itf.recording = True
        card.provider.dropped = 192 * 12
        scope.tick()
        self.assertIn("The computer is recording, 12 ms of sound dropped.", self.said(scope))

        reg.select(KIND, ["usb:off"])
        self.assertTrue(self.lit(scope, "Off"))
        self.assertFalse(self.lit(scope, "Headset"))
        self.assertIn("this board isn't a sound card", self.said(scope))

    def test_closing_leaves_the_choice(self):
        reg, card, scope = self.open_app()
        self.button(scope, "Microphone").send_event(lv.EVENT.CLICKED, None)
        self.assertEqual(len(self.subs), 1)
        scope.close()
        self.assertEqual(self.subs, [], "the app still listens after closing")
        self.assertEqual(reg.chosen(KIND), ["usb:mic"])
        self.assertEqual(card.provider.mode, "mic", "closing the app stopped the sound card")

    def test_no_sound_card_says_what_it_needs(self):
        reg, card, scope = self.open_app(card=False)
        self.assertIn("needs a USB device port", self.said(scope))
        self.assertEqual(scope.status.get_text(), "no USB sound card")
        self.assertEqual(self.subs, [])


if __name__ == "__main__":
    unittest.main()
