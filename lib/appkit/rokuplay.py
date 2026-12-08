# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""A Roku's own media player, driven over ECP, for the Cast media service.

A Roku TV isn't a DLNA renderer, but its media player plays a URL it's
handed: Cast media (`appkit.castmedia`) opens it with the file's address on
this device's file server, and reads back what it's doing. `Player` speaks
the same few calls as castdisplay's ``dlna.Renderer``, so the service plays
on either without asking which it has.

    p = Player("192.168.1.20")
    p.play("http://192.168.1.31:8091/1/song.mp3", "Song", "audio/mpeg")
    p.state()        # "PLAYING"
    p.position()     # (12, 214)

Every call blocks on the network: run it on a worker. The TV must have
"Control by mobile apps" on (it is by default). Pause and play are one key
on a Roku, so `pause` and `resume` read what it's doing first. Stop goes
Home: the player has no key of its own for it.
"""

from . import net

PORT = 8060
#: The channel id of the Roku's media player, which ECP hands a URL to.
PLAYER = "15985"
#: How long one request waits, in seconds. A TV in standby takes about 5 s.
TIMEOUT = 8
#: What the player's states read as, in the DLNA renderer's words.
STATES = {
    "play": "PLAYING",
    "pause": "PAUSED_PLAYBACK",
    "buffer": "TRANSITIONING",
    "startup": "TRANSITIONING",
    "open": "TRANSITIONING",
    "stop": "STOPPED",
    "close": "STOPPED",
    "none": "NO_MEDIA_PRESENT",
}
_SAFE = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"


def quote(text):
    """*text* escaped for a URL's query: every byte but letters, digits and ``-_.~``."""
    return "".join(chr(b) if b in _SAFE else "%%%02X" % b for b in text.encode())


def _tag(xml, tag):
    a = xml.find("<" + tag)
    if a < 0:
        return None
    a = xml.find(">", a) + 1
    b = xml.find("</" + tag + ">", a)
    return xml[a:b] if b >= a else None


def _attr(xml, tag, name):
    a = xml.find("<" + tag)
    if a < 0:
        return None
    end = xml.find(">", a)
    key = ' %s="' % name
    b = xml.find(key, a, end)
    if b < 0:
        return None
    b += len(key)
    return xml[b : xml.find('"', b)]


def _seconds(text):
    # "12345 ms" -> 12
    try:
        return int(text.split()[0]) // 1000 if text else 0
    except ValueError:
        return 0


def request(host, method, path, timeout=TIMEOUT):
    """``(status, body)`` of one ECP request to the Roku at *host*.

    Raises:
        OSError: It didn't answer.
    """
    pool = net.sockets()
    s = pool.socket(pool.AF_INET, pool.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        s.connect(pool.getaddrinfo(host, PORT)[0][-1])
        head = "%s %s HTTP/1.1\r\nHost: %s:%d\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        s.send((head % (method, path, host, PORT)).encode())
        data = b""
        while len(data) < 16384:
            chunk = net.recv(s, 2048)
            if not chunk:
                break
            data += chunk
    finally:
        s.close()
    head, _, body = data.partition(b"\r\n\r\n")
    line = head.split(b"\r\n", 1)[0].split()
    return (int(line[1]) if len(line) > 1 else 0), body.decode()


class Player:
    """The media player of the Roku at *host*.

    Args:
        host (str): The Roku's address.
        request (callable): ``request(host, method, path)`` returning
            ``(status, body)``, to stand in for the network in a test.
    """

    def __init__(self, host, request=None):
        self.host = host
        self._request = request

    def __repr__(self):
        return "<Roku player at %s>" % self.host

    def _send(self, method, path):
        code, body = (self._request or request)(self.host, method, path)
        if not 200 <= code < 300:  # 202 from a TV in standby
            raise OSError("the Roku answered %d to %s" % (code, path.split("?", 1)[0]))
        return body

    def _key(self, key):
        self._send("POST", "/keypress/" + key)

    def play(self, url, title="", mime=None):
        """Open the player on *url*. *mime* says whether it's a video, a song or a photo."""
        mime = mime or "video/mp4"
        ext = url.split("?", 1)[0].rsplit(".", 1)[-1].lower()
        if mime.startswith("audio/"):
            args = (("t", "a"), ("u", url), ("songName", title), ("songFormat", ext))
        elif mime.startswith("image/"):
            args = (("t", "p"), ("u", url))
        else:
            args = (("t", "v"), ("u", url), ("videoName", title), ("videoFormat", ext))
        query = "&".join("%s=%s" % (k, quote(v)) for k, v in args)
        code, _ = (self._request or request)(self.host, "POST", "/input/%s?%s" % (PLAYER, query))
        if code == 404:
            raise OSError("it needs Roku's Play on Roku channel")
        if not 200 <= code < 300:
            raise OSError("the Roku answered %d" % code)

    def _raw(self):
        return self._send("GET", "/query/media-player")

    def state(self):
        """What it's doing, in a DLNA renderer's words: ``"PLAYING"``,
        ``"PAUSED_PLAYBACK"``, ``"TRANSITIONING"``, ``"STOPPED"`` or
        ``"NO_MEDIA_PRESENT"``."""
        return STATES.get(_attr(self._raw(), "player", "state") or "none", "TRANSITIONING")

    def position(self):
        """``(seconds in, seconds long)`` of what it plays; 0 where it doesn't say."""
        xml = self._raw()
        return _seconds(_tag(xml, "position")), _seconds(_tag(xml, "duration"))

    def pause(self):
        """Pause, when it's playing."""
        if self.state() == "PLAYING":
            self._key("Play")

    def resume(self):
        """Play on, when it's paused."""
        if self.state() == "PAUSED_PLAYBACK":
            self._key("Play")

    def stop(self):
        """Close the player: the TV goes back to the Roku's home screen."""
        self._key("Home")
