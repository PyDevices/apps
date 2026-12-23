# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run Setup's screen and Settings entry through the desktop launcher."""

import os
from pathlib import Path
import sys

from _harness import ContractCase, run


class SetupAppTest(ContractCase):
    def test_setup_screen(self):
        here = Path(__file__).resolve()
        self.assertPasses(run([sys.executable, here], cwd=here.parents[2], timeout=25))

    def test_phone_finishes_setup(self):
        here = Path(__file__).resolve()
        self.assertPasses(run([sys.executable, here, "phone"], cwd=here.parents[2], timeout=25))


def _screen(phone):
    from unittest.mock import patch

    sys.path[:0] = [os.getcwd(), str(Path(__file__).resolve().parents[1])]
    import _headless
    import lvgl as lv

    _headless.display(480, 320)
    from multimer import sleep_ms
    import boarddev
    import boardssdp
    import wifi_manager
    from applibs import app, setup
    from applibs.app import keys, settings
    from applibs.app.launcher import Launcher
    from applibs.app.shell import Shell
    from applibs.setup import portal, web

    launcher = Launcher(apps={"home": "apps.home", "settings": "apps.settings", "setup": "apps.setup"},
                        home="home")
    launcher.shell = Shell(launcher)

    def objects(obj):
        yield obj
        for i in range(obj.get_child_count()):
            yield from objects(obj.get_child(i))

    def label(text):
        return next((o for o in objects(launcher.scope.root)
                     if isinstance(o, lv.label) and o.get_text() == text), None)

    def wait_for(check):
        for _ in range(160):
            if check():
                return
            sleep_ms(20)
        assert check()

    def click(text):
        obj = label(text)
        assert obj is not None, text
        obj.get_parent().send_event(lv.EVENT.CLICKED, None)

    saved = []
    with patch.object(wifi_manager, "scan", return_value={"Test Wi-Fi": -48}), \
         patch.object(wifi_manager, "ip", return_value=None), \
         patch.object(wifi_manager, "networks", side_effect=lambda: saved), \
         patch.object(wifi_manager, "join", side_effect=[OSError("Try that password again"), "192.0.2.8"]) as join, \
         patch.object(wifi_manager, "hotspot", return_value={"name": "Test Setup", "password": "test-only"}), \
         patch.object(portal, "start", return_value="http://192.168.4.1/setup/") as start, \
         patch.object(portal, "stop") as stop, \
         patch.object(app, "host", return_value="board"), \
         patch.object(boardssdp, "own_address", return_value="192.0.2.8"), \
         patch.object(web, "serve"), patch.object(web, "url", return_value="http://192.0.2.8:8080/setup/"):
        wifi = setup.steps.wifi()
        wifi.available = lambda: True
        setup.register(wifi)
        offer = "Set up %s?" % boarddev.name()
        launcher.switch("home")
        assert label(offer), "Home offers Setup before it is finished"
        launcher.switch("settings", at="Setup")
        assert label("http://192.0.2.8:8080/setup/")
        assert any(isinstance(o, lv.qrcode) for o in objects(launcher.scope.root))
        click("Open Setup")
        wait_for(lambda: launcher.current == "setup" and label("Test Wi-Fi  -48 dBm"))
        assert label("Step 1 of 2")
        if os.getenv("SETUP_SCREENSHOT"):
            assert _headless.refresh()
            _headless.save_raw(os.environ["SETUP_SCREENSHOT"], 480, 320)

        click("Use my phone instead")
        start.assert_called_once_with()
        assert label("Then open http://192.168.4.1/setup/")
        if phone:
            setup.skip("assistant")
            sleep_ms(2100)
            assert label("Back to Setup"), "partial phone progress keeps the hotspot screen open"
            stop.assert_not_called()
            click("Back to Setup")
            assert label("Step 1 of 2")
            click("Use my phone instead")
            saved.append("Test Wi-Fi")
            wait_for(lambda: label("Setup finished"))
            assert stop.call_count == 2, "the hotspot closes when the phone completes the last step"
            launcher.stop()
            assert stop.call_count == 2, "closing Setup leaves the already closed hotspot alone"
            return

        assert not label(portal._HINT), "Setup on port 80 shows no hint"
        click("Back to Setup")
        stop.assert_called_once_with()

        # CircuitPython keeps port 80 for its web workflow, so Setup is on another port.
        with patch.object(portal, "_host", return_value="circuitpython"):
            start.return_value = "http://192.0.2.1:8080/setup/"
            click("Use my phone instead")
            assert label("Then open http://192.0.2.1:8080/setup/")
            assert label(portal._HINT), "the screen tells the phone's owner to keep the network"
            click("Back to Setup")
        start.return_value = "http://192.168.4.1/setup/"
        stop.reset_mock()

        click("Test Wi-Fi  -48 dBm")
        assert keys.is_shown()
        password = next(o for o in objects(launcher.scope.root) if isinstance(o, lv.textarea))
        assert password.get_password_mode()
        password.set_text("incorrect")
        click("Join")
        wait_for(lambda: label("Try that password again"))
        join.assert_called_once_with("Test Wi-Fi", "incorrect", False)
        saved.append("Test Wi-Fi")
        password.set_text("test-only")
        click("Join")
        wait_for(lambda: label("Step 2 of 2"))
        join.assert_called_with("Test Wi-Fi", "test-only", False)
        click("Skip")
        assert label("Setup finished")
        with patch.object(launcher, "request") as request:
            click("Done")
        request.assert_called_once_with("home")
        assert settings.get("setup_offer_dismissed"), "Done saves that Home should stop offering Setup"
        launcher.stop()
        setup.unregister("assistant")
        setup.register(setup.steps.assistant())
        assert setup.pending(), "reloading the step loses the session skip"
        launcher.switch("home")
        assert not label(offer), "Home stays clear after the session skip is lost"
        launcher.stop()


if __name__ == "__main__":
    _screen(sys.argv[1:] == ["phone"])
    print("Setup screen and Settings entry: 0 failed")
