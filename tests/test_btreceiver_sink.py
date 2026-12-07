# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Bluetooth Receiver shares the board's one sink with Connections.

A board has one Bluetooth sink: a second ``btclassic.AudioSink`` takes over
the running one, and closing it stops the sink for everyone. With the sink
chosen in Connections, the app must use that one as a user, and leave it
running when it closes.
"""

from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parent.parent
for path in (str(ROOT / "lib"), str(ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

try:
    import endpointkit
except ImportError:  # the app then opens its own sink, as before
    endpointkit = None


class Sink:
    def __init__(self):
        self.stopped = False

    def deinit(self):
        self.stopped = True


class Radio:
    def __init__(self):
        self.on = True

    def active(self, on=None):
        if on is None:
            return self.on
        self.on = on
        return None


class FakeBtclassic(types.ModuleType):
    """Stands in for ``btclassic``: counts the sinks the app makes itself."""

    def __init__(self):
        types.ModuleType.__init__(self, "btclassic")
        self.radio = Radio()
        self.made = []

    def Bluetooth(self):
        return self.radio

    def AudioSink(self, bt, buffer_ms=0):
        sink = Sink()
        self.made.append(sink)
        return sink


@unittest.skipIf(endpointkit is None, "needs endpointkit")
class SharedSink(unittest.TestCase):
    def setUp(self):
        self.bc = FakeBtclassic()
        self.saved = sys.modules.get("btclassic")
        sys.modules["btclassic"] = self.bc
        self.registry = endpointkit.Registry()
        self.saved_registry = endpointkit.registry
        endpointkit.registry = self.registry
        import apps.btreceiver as app

        self.app = app

    def tearDown(self):
        endpointkit.registry = self.saved_registry
        if self.saved is None:
            del sys.modules["btclassic"]
        else:
            sys.modules["btclassic"] = self.saved

    def provider(self):
        """A ``bt-in`` provider shaped like audiodev's ``BluetoothIn``."""
        made = self.bc.made

        class BluetoothIn(endpointkit.Provider):
            def __init__(self):
                endpointkit.Provider.__init__(self, "audio.in", "bt-in", ("bt.a2dp",))
                self.sink = None
                self.users = []

            def scan(self):
                return [self.endpoint("sink", "Bluetooth")]

            def start(self, user):
                if self.sink is None:
                    self.sink = Sink()
                    made.append(self.sink)
                if user not in self.users:
                    self.users.append(user)
                return self.sink

            def release(self, user):
                self.users = [u for u in self.users if u != user]
                if not self.users and self.sink is not None:
                    self.sink.deinit()
                    self.sink = None

        provider = BluetoothIn()
        self.registry.register(provider)
        return provider

    def test_the_app_takes_the_chosen_sink(self):
        provider = self.provider()
        running = provider.start("audio.in")
        bt, sink, bits, was_on = self.app._open_sink()
        self.assertIs(sink, running)
        self.assertEqual(len(self.bc.made), 1, "the app made a second sink")
        self.assertIn(self.app.USER, provider.users)
        self.assertFalse(self.app._close_sink(sink))
        self.assertFalse(running.stopped, "closing the app stopped the chosen sink")
        self.assertEqual(provider.users, ["audio.in"])

    def test_alone_the_sink_stops_with_the_app(self):
        provider = self.provider()
        bt, sink, bits, was_on = self.app._open_sink()
        self.assertEqual(provider.users, [self.app.USER])
        self.assertTrue(self.app._close_sink(sink))
        self.assertTrue(sink.stopped)
        self.assertIsNone(provider.sink)

    def test_with_no_provider_the_app_opens_its_own(self):
        bt, sink, bits, was_on = self.app._open_sink()
        self.assertEqual(self.bc.made, [sink])
        self.assertTrue(self.app._close_sink(sink))
        self.assertTrue(sink.stopped)


if __name__ == "__main__":
    unittest.main()
