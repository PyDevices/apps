# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The app on a display with no window: taps, the engine's reply, promotion,
the check glow, themes and flipping, and two players' messages over UDP."""

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APPS = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(APPS), "lib"))
sys.path.insert(0, APPS)
sys.path.insert(0, HERE)

try:
    import lvgl  # noqa: F401
except ImportError:
    lvgl = None

REQUIRE = os.environ.get("CHESS_REQUIRE") == "1"


def _skip_or_fail(why):
    if REQUIRE:
        raise RuntimeError(why)
    raise unittest.SkipTest(why)


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if lvgl is None:
            _skip_or_fail("no lvgl here")
        import _headless

        cls.hl = _headless
        _headless.display(800, 480)
        _headless.pointer()

    def make(self, moves=(), **prefs):
        from chess import app as chess_app
        from applibs.ui import look as ui  # noqa: F401 - the screen's fonts and colours

        # A screen of its own for each app: a new object where a deleted one
        # was can inherit the old one's callbacks in the bindings.
        lv = self.hl.lv
        screen = lv.obj(None)
        lv.screen_load(screen)
        scope = self.hl.Scope(800, 480)
        store = dict(prefs)
        store["moves"] = list(moves)
        scope.store = lambda name=None: store
        a = chess_app.App(scope)
        self.addCleanup(scope.close)
        # A tap finds objects where the last layout put them, as on a
        # screen that has been drawn once.
        screen.update_layout()
        return a

    def centre(self, a, name):
        from chess.engine import square_of

        x, y = a.xy(square_of(name))
        return x + a.sq // 2, y + a.sq // 2

    def settle(self, a):
        time.sleep((max(_slide(), _fade()) + 40) / 1000)
        a._tick()

    def test_tap_to_move_and_the_engine_answers(self):
        a = self.make(level=1)
        self.hl.tap(*self.centre(a, "e2"))
        self.assertEqual(len(a.dots), 2)
        self.hl.tap(*self.centre(a, "e4"))
        # The worker here answers at once: the engine has moved too.
        self.assertEqual(len(a.game.moves), 2)
        self.assertEqual(a.game.moves[0].uci, "e2e4")
        self.settle(a)
        for square, img in a.pieces.items():
            img.update_layout()  # get_x() reads the last layout, not set_pos()
            self.assertEqual((img.get_x(), img.get_y()), a.xy(square))

    def test_illegal_tap_does_nothing(self):
        a = self.make()
        self.hl.tap(*self.centre(a, "e2"))
        self.hl.tap(*self.centre(a, "e5"))
        self.assertEqual(a.game.moves, [])
        self.assertIsNone(a.selected)

    def test_promotion_asks(self):
        from chess import engine

        a = self.make(level=0)
        a.game = __import__("chess.game", None, None, ["Game"]).Game("4k3/P7/8/8/8/8/7P/4K3 w - - 0 1")
        a.sync()
        a.tap(engine.square_of("a7"))
        a.tap(engine.square_of("a8"))
        self.assertIsNotNone(a._overlay)
        knight = a._overlay.get_child(3)
        self.hl.tap(*self.hl.centre(knight))
        self.assertEqual(a.game.moves[0].uci, "a7a8n")
        self.settle(a)
        self.assertIsNone(a._overlay)

    def test_check_glows(self):
        # Fool's mate, with you as Black: no engine move follows a mate.
        a = self.make(moves=["f2f3", "e7e5", "g2g4"], side=1)
        from chess import engine

        a.tap(engine.square_of("d8"))
        a.tap(engine.square_of("h4"))
        self.assertEqual(a.game.result, ("checkmate", engine.BLACK))
        self.assertEqual(a.turn_label.get_text(), "Checkmate: Black wins")
        self.assertFalse(a.glow.has_flag(self.hl.lv.obj.FLAG.HIDDEN))

    def test_flip_and_themes(self):
        from chess import art, engine

        a = self.make()
        x, y = a.xy(engine.square_of("a1"))
        self.assertEqual(a.square_at(x + 1, y + 1), engine.square_of("a1"))
        a.flip()  # now Black, at the bottom, and the engine plays White
        self.assertEqual(len(a.game.moves), 1)
        x, y = a.xy(engine.square_of("h1"))
        self.assertEqual((x, y), (a.bx, a.by))
        for _ in art.THEMES:
            a.next_theme()
            self.assertEqual(len(a.pieces), 32)

    def test_undo_goes_back_to_your_move(self):
        a = self.make(level=1)
        a.tap(55 - 20)  # e2
        a.tap(55)  # e4
        self.assertEqual(len(a.game.moves), 2)
        a.undo()
        self.assertEqual(len(a.game.moves), 0)
        self.assertEqual(len(a.pieces), 32)

    def test_an_invite_sent_again_doesnt_stop_the_game(self):
        a = self.make()
        match = _FakeMatch()
        a.match = match
        match.inbox = [("invite", ["pc"]), ("invite", ["pc"])]
        a._network()
        self.assertIsNotNone(a._overlay)
        self.assertEqual(len(a._trash), 0, "asked once, not twice")
        self.hl.tap(*self.hl.centre(a._overlay.get_child(1)))  # Play
        self.assertEqual(a.mode, "friend")
        self.assertIn(("accept", ("me",)), match.sent)
        # The invite comes again, its answer having been lost: the game goes on.
        match.inbox = [("invite", ["pc"]), ("move", ["0", "e2e4"])]
        a._network()
        self.assertIsNone(a._overlay)
        self.assertEqual([m.uci for m in a.game.moves], ["e2e4"])
        a.tap(85)  # e7
        a.tap(65)  # e5
        self.assertEqual(match.sent[-1], ("move", (1, "e7e5")))

    def test_a_browser_page_opens_its_chooser(self):
        a = self.make()
        match = _FakeMatch()
        match.can_find = False
        match.can_pick = True
        match.alive = False
        a.match = match
        a.friend_button()
        self.assertEqual(match.picked, 1)
        self.assertIn("browser's list", a._list_label.get_text())
        # The chooser closed without a pick: say so, and don't search a
        # network the page can't reach.
        match.inbox = [("unreachable", ["nothing picked"])]
        a._tick()
        self.assertEqual(a._list_label.get_text(), "No game: nothing picked")
        a._search_t -= 10 ** 6
        a._tick()
        self.assertEqual(match.searched, 0)
        self.assertEqual(a._list_label.get_text(), "No game: nothing picked")
        # Picked the second time: the board answers and the game starts.
        a.friend_button()
        a.friend_button()
        match.alive = True
        match.inbox = [("accept", ["board"])]
        a._tick()
        self.assertEqual((a.mode, a.friend, a.my_colour), ("friend", "board", 0))

    def test_bluetooth_comes_on_with_friend_only(self):
        from chess import app as chess_app

        asked = []
        host = _FakeMatch()

        def fake_host(name):
            asked.append(name)
            return host, None

        def fake_ways(name):
            return [_FakeMatch()], None

        self._patch(chess_app, "_host", fake_host)
        self._patch(chess_app, "_ways", fake_ways)
        a = self.make()
        # Opening listens on the network alone: the radio stays off.
        self.assertTrue(a._open_match(quiet=True))
        self.assertEqual(asked, [])
        self.assertEqual(len(a.match.matches), 1)
        # Friend turns Bluetooth on, once.
        a.friend_button()
        a._close_overlay()
        a.friend_button()
        self.assertEqual(len(asked), 1)
        self.assertIs(a.match.matches[-1], host)
        a.match = None

    def test_bluetooth_stays_off_while_casting(self):
        from chess import app as chess_app

        self._patch(chess_app, "_casting", lambda: True)
        self._patch(chess_app, "_ways", lambda name: ([_FakeMatch()], None))
        a = self.make()
        a.friend_button()
        self.assertEqual(len(a.match.matches), 1)
        self.assertEqual(a.status.get_text(), "Bluetooth stays off while this board casts")
        a.match = None

    def _patch(self, module, name, value):
        was = getattr(module, name)
        setattr(module, name, value)
        self.addCleanup(setattr, module, name, was)


class _FakeMatch:
    picked = 0
    searched = 0

    def find(self, timeout=2):
        self.searched += 1
        return []

    def pick(self):
        self.picked += 1
    name = "me"
    alive = True

    def __init__(self):
        self.inbox = []
        self.sent = []
        self.added = []

    def poll(self):
        got, self.inbox = self.inbox, []
        return got

    def send(self, kind, *args):
        self.sent.append((kind, args))

    def add(self, match):
        self.added.append(match)

    def forget_peer(self):
        pass

    def close(self):
        pass


def _slide():
    from chess import app as chess_app

    return chess_app.SLIDE_MS


def _fade():
    from chess import app as chess_app

    return chess_app.FADE_MS


class _Finder:
    answers = ()

    def advertise(self, name, port):
        self.port = port

    def find(self, name=None, timeout=2):
        return list(self.answers)

    def deinit(self):
        pass


class NetTests(unittest.TestCase):
    def test_lines(self):
        from chess import net

        self.assertEqual(net.line("move", 3, "e7e5"), "chess1 move 3 e7e5")
        self.assertEqual(net.parse(b"chess1 move 3 e7e5"), ("move", ["3", "e7e5"]))
        self.assertIsNone(net.parse(b"walkie hello"))

    def test_find_keeps_the_address_others_reach(self):
        try:
            import medialink  # noqa: F401
        except ImportError:
            _skip_or_fail("no medialink here")
        from chess import net

        finder = _Finder()
        finder.answers = [
            ("chess-pc", ("127.0.0.1", 5000)),
            ("chess-pc", ("192.168.1.9", 5000)),
            ("chess-me", ("192.168.1.8", 5001)),
            ("walkie-x", ("192.168.1.7", 47800)),
        ]
        m = net.Match("me", finder)
        self.addCleanup(m.close)
        self.assertEqual(m.find(), [("pc", ("192.168.1.9", 5000))])

    def test_two_players_over_udp(self):
        try:
            import medialink  # noqa: F401
        except ImportError:
            _skip_or_fail("no medialink here")
        import subprocess

        from chess import net

        peer = subprocess.Popen([sys.executable, os.path.join(HERE, "_peer.py"), "6"],
                                stdout=subprocess.PIPE, text=True, env=dict(os.environ))
        self.addCleanup(peer.wait)
        self.addCleanup(peer.kill)
        port = int(peer.stdout.readline().split()[1])
        a = net.Match("a", _Finder())
        self.addCleanup(a.close)
        a.invite(("127.0.0.1", port))
        heard = []
        a_sent = False
        for _ in range(400):
            heard += a.poll()
            if heard and not a_sent:
                a.send("move", 0, "e2e4")
                a_sent = True
            if len(heard) >= 2:
                break
            time.sleep(0.01)
        self.assertEqual(heard, [("accept", ["b"]), ("move", ["1", "e7e5"])])
        self.assertEqual(a.waiting, 0)
        peer.kill()
        said = peer.stdout.read().split("\n")
        self.assertEqual(said[:2], ["invite a", "move 0 e2e4"])


if __name__ == "__main__":
    unittest.main()
