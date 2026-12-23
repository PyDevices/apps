# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Exercise the captive Setup lifecycle with a simulated radio and DNS socket."""

import socket
import sys
from errno import EAGAIN

import boardweb
import netsockets
import wifi_manager
from appdev import App
from multimer import stop_all
from applibs.app import launcher, wifi
from applibs.setup import portal, web

ADDRESS = "192.0.2.1"
PORT = 18080


class Radio:
    def __init__(self):
        self.on = False
        self.password = None
        self.stops = 0

    def ap_on(self):
        return self.on

    def start_ap(self, name, password):
        server = boardweb.server()
        assert server and any(route.path == "/setup" for route in server.routes), "register Setup before the AP opens"
        assert not self.on, "do not start over an active AP"
        self.on = True
        self.password = password
        return ADDRESS

    def stop_ap(self):
        self.on = False
        self.stops += 1


class DNS:
    def __init__(self):
        self.bound = False
        self.closed = True
        self.fail = False

    def bind(self, address):
        self.bound = True
        if self.fail:
            raise OSError("DNS port busy")

    def setblocking(self, blocking):
        assert not blocking

    def recvfrom(self, size):
        raise OSError(EAGAIN)

    def close(self):
        self.closed = True


class Pool:
    def __getattr__(self, name):
        return getattr(socket, name)

    def socket(self, family, kind):
        if kind == socket.SOCK_DGRAM:
            dns.closed = False
            return dns
        return socket.socket(family, kind)


def probe():
    client = socket.socket()
    try:
        client.settimeout(2)
        client.connect(socket.getaddrinfo("127.0.0.1", PORT)[0][-1])
        client.sendall(b"GET /generate_204 HTTP/1.1\r\nHost: localhost\r\n\r\n")
        boardweb.server().poll()
        reply = b""
        while b"\r\n\r\n" not in reply:
            chunk = client.recv(1024)
            if not chunk:
                break
            reply += chunk
        return reply
    finally:
        client.close()


def save_record(data):
    record[0] = data


def expect_start_error(kind, message):
    try:
        portal.start()
    except kind as exc:
        assert message in str(exc), exc
    else:
        raise AssertionError(message)


radio = Radio()
dns = DNS()
record = [None]
printed = []

# Keep the real credential generation and captive lifecycle, with private storage.
wifi_manager._radio = lambda: radio
wifi_manager._store_read = lambda: record[0]
wifi_manager._store_write = save_record
wifi_manager.AP_NAME = "Setup test"
portal.print = printed.append
pool = Pool()
netsockets.pool = lambda: pool
start_server = boardweb.start
boardweb.start = lambda port=None: start_server(PORT, "127.0.0.1")

assert not radio.ap_on() and boardweb.server() is None, "import leaves Setup off"
try:
    url = portal.start()
    assert radio.on and dns.bound and not dns.closed, "start opens the captive AP and DNS"
    assert url == "http://192.0.2.1:18080/setup/", "Setup URL uses the AP address and server port"
    reply = probe()
    assert reply.startswith(b"HTTP/1.1 302") and ("Location: " + url).encode() in reply, "captive probe reaches Setup"
    password = radio.password
    assert password and 8 <= len(password) <= 63, "screenless hotspot gets a password"
    assert printed == ["Join Wi-Fi Setup test with password %s, then open %s" % (password, url)], "REPL prints the join details"
    expect_start_error(RuntimeError, "access point is already active")

    server = boardweb.server()
    display = server.add("/display", lambda req: req.reply("Display"))
    portal.stop()
    assert not radio.on and dns.closed and radio.stops == 1, "stop closes the AP and DNS it opened"
    assert probe().startswith(b"HTTP/1.1 404"), "stop removes the captive redirect"
    assert boardweb.server() is server and display in server.routes, "stop leaves the shared server running"
    assert any(route.path == "/setup" for route in server.routes), "stop leaves the Setup route for web.stop"
    portal.stop()
    assert radio.stops == 1, "repeated stop leaves the radio alone"
    radio.on = True
    expect_start_error(RuntimeError, "access point is already active")
    portal.stop()
    assert radio.on and radio.stops == 1, "stop leaves a pre-existing AP alone"
    radio.on = False

    dns.fail = True
    expect_start_error(OSError, "DNS port busy")
    assert not radio.on and dns.closed, "failed startup cleans up the AP and DNS"
    portal.stop()
    assert radio.stops == 2 and len(printed) == 1, "failed startup does not claim ownership"

    dns.fail = False
    assert portal.start() == url and radio.password == password, "restart keeps the saved password"
    portal.stop()

    # CircuitPython's web workflow keeps port 80, so Setup is on another port.
    real_host = portal._host
    assert portal.hint(url) is None, "a board that isn't running CircuitPython needs no hint"
    portal._host = lambda: "circuitpython"
    assert portal.hint(url) and "no internet" in portal.hint(url), "CircuitPython off port 80 gets the hint"
    assert portal.hint("http://192.0.2.1/setup/") is None, "Setup on port 80 needs no hint"
    del printed[:]
    assert portal.start() == url
    assert printed[1:] == [portal.hint(url)], "REPL prints the hint after the join details"
    portal.stop()
    portal._host = real_host

    wifi.host = web._host = lambda: "board"
    wifi._station_state = lambda: None
    wifi_manager.connect = lambda **kwargs: None
    wifi.up = lambda: False
    wifi.ip = lambda: None
    wifi.keep_time = lambda: None
    improv = []
    wifi.improv.start = lambda: improv.append("started")
    # Use the test catalog even when a desktop environment has apps installed.
    launcher._installed = lambda package: ()
    index = type("Index", (), {"PACKAGE": "frozen_apps", "APPS": ()})
    sys.modules["_appkit_apps"] = index
    wifi.boot()
    assert not radio.on and improv == ["started"], "Improv runs without Setup installed"
    index.APPS = (("setup", {"name": "setup"}),)
    current = App.current
    App.current = lambda: type("ScreenApp", (), {"primary": True})()
    wifi.boot()
    App.current = current
    assert not radio.on and improv == ["started", "started"], "a screen board leaves the hotspot off"
    wifi.boot()
    assert radio.on and len(improv) == 3 and printed[-1].endswith(url), "headless boot offers Setup beside Improv"
finally:
    portal.stop()
    web.stop()
    if boardweb.server() is not None:
        boardweb.server().close()
    stop_all()
print("Setup portal: 0 failed")
