# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Spotify's setup: the files it writes, the page it serves and what a
pasted address does."""

import importlib.util
import json
import os
import shutil
import socket
import sys
import tempfile
import types
import unittest
import urllib.parse
import urllib.request
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))


def _load():
    stubs = {}
    for name in ("lvgl", "applibs.app", "applibs.app.data", "applibs.app.keys", "applibs.app.wifi", "applibs.ui", "applibs.ui.look"):
        stubs[name] = types.ModuleType(name)
    stubs["applibs.app.data"].desktop = lambda: True
    stubs["applibs.app"].data = stubs["applibs.app.data"]
    stubs["applibs.app"].keys = stubs["applibs.app.keys"]
    stubs["applibs.app"].wifi = stubs["applibs.app.wifi"]
    stubs["applibs.ui"].look = stubs["applibs.ui.look"]
    stubs["applibs.ui.textfield"] = types.ModuleType("applibs.ui.textfield")
    stubs["applibs.ui.textfield"].TextField = object
    saved = {k: sys.modules.get(k) for k in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location("spotify_setup", os.path.join(ROOT, "apps", "spotify", "setup.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return mod


setup = _load()


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_saves_what_say_so_reads(self):
        setup.save_config(self.dir, " id1 ", "secret1\n")
        with open(self.dir + "/sayso.local.json") as f:
            conf = json.load(f)
        self.assertEqual(conf["client_id"], "id1")
        self.assertEqual(conf["client_secret"], "secret1")
        self.assertEqual(conf["redirect_uri"], "http://127.0.0.1:8080")
        self.assertTrue(setup.has_config(self.dir))
        self.assertFalse(setup.has_tokens(self.dir))

    def test_an_empty_file_counts_as_no_config(self):
        open(self.dir + "/sayso.local.json", "w").close()
        self.assertFalse(setup.has_config(self.dir))

    def test_both_fields_are_needed(self):
        with self.assertRaises(ValueError):
            setup.save_config(self.dir, "id1", "")
        self.assertFalse(setup.has_config(self.dir))

    def test_a_new_app_drops_the_old_tokens(self):
        setup.save_config(self.dir, "id1", "s1")
        with open(self.dir + "/tokens.json", "w") as f:
            json.dump({"refresh_token": "r"}, f)
        setup.save_config(self.dir, "id1", "s1")
        self.assertTrue(setup.has_tokens(self.dir))
        setup.save_config(self.dir, "id2", "s2")
        self.assertFalse(setup.has_tokens(self.dir))

    def test_a_login_link_uses_pkce_and_the_saved_redirect(self):
        setup.save_config(self.dir, "id1", "s1")
        url = setup.new_auth(self.dir).authorize_url(state=setup.STATE)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["client_id"], ["id1"])
        self.assertEqual(q["redirect_uri"], ["http://127.0.0.1:8080"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["state"], [setup.STATE])

    def test_finish_takes_an_address_or_a_code(self):
        calls = []

        class Auth:
            def exchange_callback_url(self, url, expected_state=None):
                calls.append(("url", url, expected_state))

            def exchange_code(self, code):
                calls.append(("code", code))

        setup.finish(Auth(), " http://127.0.0.1:8080/?code=abc&state=x ")
        setup.finish(Auth(), "abc")
        self.assertEqual(calls[0], ("url", "http://127.0.0.1:8080/?code=abc&state=x", setup.STATE))
        self.assertEqual(calls[1], ("code", "abc"))
        with self.assertRaises(ValueError):
            setup.finish(Auth(), "  ")


class StepTest(unittest.TestCase):
    def test_setup_discovers_spotify_and_finishes_using_the_saved_credentials(self):
        from applibs import setup as model
        from applibs.app import data
        from applibs.setup import web
        from sayso import auth as sa

        catalog = types.SimpleNamespace(names=["spotify"], is_script=lambda name: False,
                                        module=lambda name: "apps.spotify")
        with tempfile.TemporaryDirectory() as root, patch.object(data, "root", return_value=root):
            self.addCleanup(model.unregister, "spotify")
            model.discover(catalog)
            def spotify():
                return next(s for s in model.snapshot() if s["id"] == "spotify")

            fields = spotify()["fields"]
            self.assertEqual(next(f for f in fields if f.id == "client_secret").kind, "password")
            self.assertFalse(model.submit("spotify", {"client_id": "id"}).ok)
            self.assertTrue(model.submit("spotify", {"client_id": "id", "client_secret": "fake-secret"}).ok)
            fields = spotify()["fields"]
            address = next(f for f in fields if f.web_only)
            link = next(f for f in fields if f.id == "login")
            self.assertIn('href="https://accounts.spotify.com/authorize?', web._field(link, "spotify"))
            req = types.SimpleNamespace(method="GET", subpath="/spotify/", authorize=Mock(return_value=True),
                                        reply=Mock())
            web._request(req)
            page = req.reply.call_args.args[0]
            self.assertIn('<details id="spotify"', page)
            self.assertNotIn("fake-secret", page)
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(link.value).query)
            model.discover(catalog)  # Opening the wizard again keeps the login link usable.
            url = "http://127.0.0.1:8080/?code=abc&state="
            with patch.object(sa, "post_oauth_token",
                              return_value={"access_token": "a", "refresh_token": "r"}) as post:
                self.assertFalse(model.submit("spotify", {address.id: url + "wrong"}).then().ok)
                post.assert_not_called()
                result = model.submit("spotify", {address.id: url + query["state"][0]})
                self.assertFalse(spotify()["done"])
                self.assertTrue(result.then().ok)
                payload = post.call_args.args[2]
                self.assertEqual(sa.code_challenge_s256(payload["code_verifier"]), query["code_challenge"][0])
            self.assertTrue(spotify()["done"])
            self.assertEqual(spotify()["fields"], [])


class CatcherTest(unittest.TestCase):
    def setUp(self):
        self.got = []
        self.port = _free_port()
        self.c = setup.Catcher("https://accounts.spotify.com/authorize?a=1&b=2", self.got.append, self.port)
        self.addCleanup(self.c.close)

    def ask(self, path, body=None):
        import threading

        out = []

        def go():
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d%s" % (self.port, path), body, timeout=5) as r:
                    out.append((r.status, r.read().decode()))
            except urllib.error.HTTPError as e:
                out.append((e.code, e.read().decode()))

        t = threading.Thread(target=go)
        t.start()
        for _ in range(250):
            self.c.poll()
            if not t.is_alive():
                break
            t.join(0.02)
        t.join(5)
        return out[0]

    def test_the_start_page_links_to_spotify_and_takes_a_paste(self):
        status, page = self.ask("/start")
        self.assertEqual(status, 200)
        self.assertIn('href="https://accounts.spotify.com/authorize?a=1&amp;b=2"', page)
        self.assertIn("action=paste", page)

    def test_the_redirect_is_handed_on(self):
        status, _page = self.ask("/?code=abc&state=s")
        self.assertEqual(status, 200)
        self.assertEqual(self.got, ["/?code=abc&state=s"])

    def test_a_pasted_address_is_handed_on_whole(self):
        pasted = "http://127.0.0.1:8080/?code=abc%2Fd&state=s"
        status, _page = self.ask("/paste", urllib.parse.urlencode({"url": pasted}).encode())
        self.assertEqual(status, 200)
        self.assertEqual(self.got, [pasted])

    def test_anything_else_is_not_found(self):
        self.assertEqual(self.ask("/elsewhere")[0], 404)
        self.assertEqual(self.got, [])

    def test_a_busy_port_says_so(self):
        with self.assertRaises(OSError) as e:
            setup.Catcher("x", None, self.port)
        self.assertIn(str(self.port), str(e.exception))


if __name__ == "__main__":
    unittest.main()
