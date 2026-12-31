# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Exercise Setup on a shared loopback server with real httpserver requests."""

import socket
import sys

import boarddev
import httpserver
from multimer import sleep_ms
from applibs import setup
from applibs.app import settings, wifi
from applibs.setup import web

for id in ("wifi", "name", "assistant"):
    setup.unregister(id)

applied = []
submitted = []
submit = setup.submit


def record(id, values):
    submitted.append((id, values))
    return submit(id, values)


def apply(values):
    return setup.Result(wait=True, then=lambda: finish(values))


def finish(values):
    applied.append(values["name"])
    return setup.Result(message="Saved")


setup.submit = record
setup.register(setup.Step("name", "Board <name>",
                          fields=lambda: [setup.Field("name", "Name"),
                                          setup.Field("key", "Key", "password", "stored-key")],
                          apply=apply, done=lambda: bool(applied)))
auth = "Authorization: Basic dTp0ZXN0LXBhc3M=\r\n"
fallback = "Authorization: Basic dTpmYWxsYmFjaw==\r\n"

port = 8080
server = httpserver.start(port, "127.0.0.1")
other = server.add("/display", lambda req: req.reply("Display"))
server.captive(lambda req: req.redirect("/setup/"))


def request(path, authorization="", body=None):
    method = "GET" if body is None else "POST"
    body = body or ""
    data = ("%s %s HTTP/1.1\r\nHost: localhost\r\n%sContent-Length: %d\r\n\r\n%s"
            % (method, path, authorization, len(body), body)).encode()
    client = socket.socket()
    try:
        client.connect(socket.getaddrinfo("127.0.0.1", port)[0][-1])
        client.sendall(data)
        server.poll()
        client.settimeout(2)
        reply = b""
        while True:
            chunk = client.recv(4096)
            if not chunk:
                return reply
            reply += chunk
    finally:
        client.close()


assert web.url() is None
try:
    # Keep the board offline until the boot hook runs; serving alone opens nothing.
    web._host = wifi.host = lambda: "board"
    boarddev.env_set("OMNIPYTHON_REMOTE_PASSWORD", "")
    web.serve()
    assert request("/setup/").startswith(b"HTTP/1.1 401"), "board requires a password"

    expiry = []
    tick = [100]
    web._ticks_ms = lambda: tick[0]
    web._after = lambda ms, callback: expiry.append((ms, callback))
    wifi.settings.move_hostname = lambda: None
    wifi._station_state = lambda: "connected"
    wifi.start_webrepl = wifi.network_folder = wifi.keep_time = lambda: None
    wifi.boot()
    assert request("/setup/").startswith(b"HTTP/1.1 200"), "boot opens the passwordless window"
    assert len(expiry) == 1 and expiry[0][0] == web.OPEN_S * 1000, "one deadline from boot"
    tick[0] += expiry[0][0]
    expiry[0][1](None)
    assert request("/setup/").startswith(b"HTTP/1.1 401"), "one-shot closes the window"
    tick[0] = 100  # The counter wrapped all the way back to its boot value.
    web.stop()
    web.serve()
    wifi.boot()
    assert len(expiry) == 1 and request("/setup/").startswith(b"HTTP/1.1 401"), "wrap cannot reopen Setup"

    boarddev.env_set("OMNIPYTHON_REMOTE_PASSWORD", "test-pass")
    sys.modules["webrepl_cfg"] = type("Config", (), {"PASS": "fallback"})()
    web.serve(port)
    assert httpserver.server() is server and request("/display/").endswith(b"Display"), "shared server"
    assert request("/generate_204").startswith(b"HTTP/1.1 303")
    assert request("/setup").startswith(b"HTTP/1.1 301")
    page = request("/setup/name/", auth)
    assert b"Board &lt;name&gt;" in page and b"stored-key" not in page, page
    assert b"stored-key" not in request("/setup/state", auth)
    token = page.split(b'name="_token" value="')[1].split(b'"')[0].decode()
    body = "_step=name&name=A%26B&_token=" + token
    assert not settings.get("setup_offer_dismissed", False)
    assert request("/setup/", body=body).startswith(b"HTTP/1.1 401") and not submitted, "password guard"
    assert request("/setup/", auth, "_step=name").startswith(b"HTTP/1.1 403") and not submitted, "form token"
    assert request("/setup/", auth, body).startswith(b"HTTP/1.1 303"), "form reply"
    sleep_ms(40)
    assert submitted == [("name", {"name": "A&B"})] and applied == ["A&B"], "submit step"
    assert b'"status": "Done"' in request("/setup/state", auth)
    assert settings.get("setup_offer_dismissed"), "the last deferred save clears the Home offer"

    setup.register(setup.steps.assistant())
    settings.put("setup_offer_dismissed", False)
    assert request("/setup/", auth, "_step=assistant&_skip=1&_token=" + token).startswith(b"HTTP/1.1 303")
    assert settings.get("setup_offer_dismissed"), "the last skip clears the Home offer"
    setup.unregister("assistant")
    setup.register(setup.steps.assistant())
    assert setup.pending() and settings.get("setup_offer_dismissed"), "the setting outlasts session skips"
    settings.put("setup_offer_dismissed", False)
    assistant_body = "_step=assistant&_token=" + token
    assert request("/setup/", auth, assistant_body + "&name=Desk").startswith(b"HTTP/1.1 303")
    assert not settings.get("setup_offer_dismissed") and setup.pending(), "a failed save leaves Setup pending"
    assert request("/setup/", auth, assistant_body + "&name=Desk&base_url=http%3A%2F%2Fdesk.local%2Fv1").startswith(b"HTTP/1.1 303")
    assert settings.get("setup_offer_dismissed"), "the last immediate save clears the Home offer"
    assistant_page = request("/setup/assistant/", auth)
    assert b'<option value="Desk">' in assistant_page, "assistant name choice"
    assert b'<option value="http://desk.local/v1">' in assistant_page, "assistant address choice"

    boarddev.env_set("OMNIPYTHON_REMOTE_PASSWORD", "")
    assert request("/setup/", fallback).startswith(b"HTTP/1.1 200"), "WebREPL fallback"
    del sys.modules["webrepl_cfg"]
    assert request("/setup/").startswith(b"HTTP/1.1 401"), "removing the password after expiry leaves Setup closed"

    server.port = 80
    assert web.url() == server.url("/setup/") and ":80/" not in web.url(), "port 80 URL"
    server.port = 8080
    assert web.url().endswith(":8080/setup/"), "port 8080 URL"

    web.stop()
    web.stop()
    assert server.routes == [other] and web.url() is None, "remove only Setup"
    assert request("/display/").endswith(b"Display")
    external = server.add("/setup", lambda req: req.reply("External"))
    web.stop()
    assert external in server.routes
finally:
    web.stop()
    server.close()

print("Setup web contract: 0 failed")
