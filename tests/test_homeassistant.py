# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Home Assistant's API module: what it asks for, the order it shows, what a
tap calls, and that a refused token or a failing server says so."""

import importlib.util
import json
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Response:
    def __init__(self, code, body):
        self.status_code = code
        self.content = body
        self.closed = False

    def close(self):
        self.closed = True


class _Requests:
    """``requests.post`` that records each call and answers from *answers* in turn."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []
        self.responses = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append((url, json.loads(data), headers, timeout))
        r = _Response(*self.answers.pop(0))
        self.responses.append(r)
        return r


def _load(fake):
    # api.py needs only applibs.app.net.requests(); the real applibs.app package wants a display.
    applibs.app = types.ModuleType("applibs.app")
    applibs.app.net = types.SimpleNamespace(requests=lambda: fake)
    saved = sys.modules.get("applibs.app")
    sys.modules["applibs.app"] = applibs.app
    try:
        spec = importlib.util.spec_from_file_location(
            "ha_api", os.path.join(ROOT, "apps", "homeassistant", "api.py")
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        if saved is None:
            del sys.modules["applibs.app"]
        else:
            sys.modules["applibs.app"] = saved
    return mod


CONF = {"url": "http://ha.local:8123/", "token": "t0k"}
ROWS = [
    ["switch.coffee", "coffee maker", "off", ""],
    ["light.kitchen", "Kitchen", "on", ""],
    ["sensor.temp", "Outdoor temperature", "41.2", "°F"],
]


class States(unittest.TestCase):
    def test_every_entity_comes_back_by_name(self):
        fake = _Requests((200, json.dumps(ROWS).encode()))
        api = _load(fake)
        rows = api.states(CONF)
        self.assertEqual(
            [r[0] for r in rows], ["switch.coffee", "light.kitchen", "sensor.temp"]
        )
        url, body, headers, timeout = fake.calls[0]
        self.assertEqual(url, "http://ha.local:8123/api/template")
        self.assertEqual(headers["Authorization"], "Bearer t0k")
        self.assertTrue(timeout)
        # Without a list, the template asks for every domain a tap acts on and sensors with a unit.
        for domain in api.ACTIONS:
            self.assertIn("'%s'" % domain, body["template"].replace('"', "'"))
        self.assertIn("unit_of_measurement is defined", body["template"])
        self.assertTrue(fake.responses[0].closed)

    def test_a_list_is_shown_in_its_own_order(self):
        fake = _Requests((200, json.dumps(ROWS).encode()))
        api = _load(fake)
        want = ["sensor.temp", "light.kitchen", "switch.coffee"]
        rows = api.states(dict(CONF, entities=want))
        self.assertEqual([r[0] for r in rows], want)
        self.assertIn(
            's.entity_id in ["sensor.temp", "light.kitchen", "switch.coffee"]',
            fake.calls[0][1]["template"],
        )

    def test_a_refused_token_says_so(self):
        fake = _Requests((401, b"401: Unauthorized"))
        api = _load(fake)
        with self.assertRaises(OSError) as e:
            api.states(CONF)
        self.assertIn("refused the token", str(e.exception))
        self.assertTrue(fake.responses[0].closed)

    def test_a_server_error_names_its_code(self):
        fake = _Requests((500, b""))
        api = _load(fake)
        with self.assertRaises(OSError) as e:
            api.states(CONF)
        self.assertIn("500", str(e.exception))


class Tap(unittest.TestCase):
    def test_each_domain_calls_its_service(self):
        for entity_id, path in (
            ("light.kitchen", "/api/services/light/toggle"),
            ("media_player.tv", "/api/services/media_player/media_play_pause"),
            ("scene.movie", "/api/services/scene/turn_on"),
            ("button.doorbell", "/api/services/button/press"),
        ):
            fake = _Requests((200, b"[]"))
            api = _load(fake)
            api.tap(CONF, entity_id)
            url, body, _, _ = fake.calls[0]
            self.assertEqual(url, "http://ha.local:8123" + path)
            self.assertEqual(body, {"entity_id": entity_id})

    def test_a_sensor_tap_calls_nothing(self):
        fake = _Requests()
        api = _load(fake)
        self.assertIsNone(api.tap(CONF, "sensor.temp"))
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
