# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""A source answers PAUSE, stops sending until PLAY, and enables input once.

Windows sends PAUSE when its Wireless Display window is minimized and PLAY
when it is restored. It refuses a second input-enable request with 400, so
that request goes out after the first PLAY only.
"""
import socket
import threading
import unittest

import _paths  # noqa: E402,F401  castdisplay and omnipython first on the path

from castdisplay import micecast  # noqa: E402

HIDC = "wfd_uibc_capability: input_category_list=HIDC;hidc_cap_list=Keyboard/USB, Mouse/USB;port=none\r\n"


class Streamer:
    def __init__(self):
        self.done = False
        self.closed = False

    def pump(self, budget_us):
        pass

    def close(self):
        self.closed = True


def free_port(kind):
    s = socket.socket(socket.AF_INET, kind)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Sink:
    """The sink's end of one RTSP connection, as far as these tests need."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.buf = b""
        self.cseq = 0

    def read(self):
        while b"\r\n\r\n" not in self.buf:
            d = self.sock.recv(2048)
            if not d:
                raise EOFError("source closed the RTSP connection")
            self.buf += d
        head, rest = self.buf.split(b"\r\n\r\n", 1)
        length = 0
        for line in head.decode().split("\r\n")[1:]:
            if line.lower().startswith("content-length:"):
                length = int(line.split(":")[1])
        while len(rest) < length:
            rest += self.sock.recv(2048)
        self.buf = rest[length:]
        return head.decode().split("\r\n"), rest[:length].decode()

    def reply(self, lines, body=""):
        cseq = [ln for ln in lines if ln.lower().startswith("cseq:")][0].split(":")[1].strip()
        msg = "RTSP/1.0 200 OK\r\nCSeq: %s\r\n" % cseq
        if body:
            msg += "Content-Length: %d\r\n" % len(body)
        self.sock.sendall((msg + "\r\n" + body).encode())

    def request(self, method, extra=""):
        self.cseq += 1
        self.sock.sendall(("%s rtsp://127.0.0.1/wfd1.0/streamid=0 RTSP/1.0\r\nCSeq: %d\r\n%s\r\n" % (method, self.cseq, extra)).encode())
        lines, _ = self.read()
        return lines

    def handshake(self):
        lines, _ = self.read()
        assert lines[0].startswith("OPTIONS"), lines
        self.reply(lines)
        self.sock.sendall(b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\nRequire: org.wfa.wfd1.0\r\n\r\n")
        self.cseq = 1
        got_options = False
        while True:
            lines, body = self.read()
            if lines[0].startswith("RTSP/1.0"):
                got_options = True      # the answer to our OPTIONS
            elif lines[0].startswith("GET_PARAMETER"):
                self.reply(lines, HIDC + "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 1028 0 mode=play\r\n")
            elif lines[0].startswith("SET_PARAMETER"):
                self.reply(lines)
                if "wfd_trigger_method" in body:
                    break
        assert got_options
        return self.request("SETUP", "Transport: RTP/AVP/UDP;unicast;client_port=1028-1029\r\n")

    def next_request(self, method):
        """Answer requests from the source until one is `method`, and return its body."""
        while True:
            lines, body = self.read()
            if lines[0].startswith(method):
                self.reply(lines)
                return body
            if not lines[0].startswith("RTSP/1.0"):
                self.reply(lines)


class PauseTest(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.streamers = []
        mice = socket.socket()
        mice.bind(("127.0.0.1", 0))
        mice.listen(1)
        mice.settimeout(5)
        self.addCleanup(mice.close)
        saved = micecast.MICE_PORT
        micecast.MICE_PORT = mice.getsockname()[1]
        self.addCleanup(setattr, micecast, "MICE_PORT", saved)
        self.rtsp_port = free_port(socket.SOCK_STREAM)
        self.session = micecast.Session("127.0.0.1", name="test", rtsp_port=self.rtsp_port,
                                        uibc_port=free_port(socket.SOCK_STREAM), log=lambda *a: self.lines.append(" ".join(str(x) for x in a)))
        self.result = []
        self.thread = threading.Thread(target=lambda: self.result.append(self.session.run(self.make_streamer, seconds=20)))
        self.thread.start()
        self.addCleanup(self.thread.join, 10)
        self.mice, _ = mice.accept()
        self.addCleanup(self.mice.close)
        self.mice.settimeout(5)
        self.sink = None

    def make_streamer(self, *args):
        self.streamers.append(Streamer())
        return self.streamers[-1]

    def start(self):
        for _ in range(100):
            try:
                self.sink = Sink(self.rtsp_port)
                break
            except OSError:
                threading.Event().wait(0.05)
        self.addCleanup(self.sink.sock.close)
        setup = self.sink.handshake()
        self.assertIn("200", setup[0])

    def enables(self):
        return [ln for ln in self.lines if "wfd_uibc_setting: enable" in ln]

    def test_pause_is_answered_and_the_session_goes_on(self):
        self.start()
        self.sink.request("PLAY", "Session: 424242\r\n")
        self.sink.next_request("SET_PARAMETER")                  # the first enable
        status = self.sink.request("PAUSE", "Session: 424242\r\n")
        self.assertIn("200", status[0])
        self.sink.request("TEARDOWN", "Session: 424242\r\n")
        self.thread.join(10)
        self.assertEqual(self.result, ["teardown"])

    def test_pause_stops_the_stream_and_play_starts_it_again(self):
        self.start()
        self.sink.request("PLAY", "Session: 424242\r\n")
        self.sink.next_request("SET_PARAMETER")
        self.sink.request("PAUSE", "Session: 424242\r\n")
        self.assertEqual(len(self.streamers), 1)
        self.assertTrue(self.streamers[0].closed)
        self.sink.request("PLAY", "Session: 424242\r\n")
        self.assertEqual(len(self.streamers), 2)
        self.assertFalse(self.streamers[1].closed)
        self.sink.request("TEARDOWN", "Session: 424242\r\n")

    def test_input_is_enabled_after_the_first_play_only(self):
        self.start()
        self.sink.request("PLAY", "Session: 424242\r\n")
        self.sink.next_request("SET_PARAMETER")
        self.sink.request("PAUSE", "Session: 424242\r\n")
        self.sink.request("PLAY", "Session: 424242\r\n")
        threading.Event().wait(0.5)
        self.sink.request("TEARDOWN", "Session: 424242\r\n")
        self.thread.join(10)
        self.assertEqual(len(self.enables()), 1)


if __name__ == "__main__":
    unittest.main()
