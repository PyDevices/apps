# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""castdisplay's cast.target providers, runnable on MicroPython and CPython.

    python endpoints_checks.py        # with castdisplay, endpointkit and omnipython on the path
    micropython endpoints_checks.py   # the same, through MICROPYPATH

The Roku and DLNA finders run against a stand-in network: SSDP answers, and a
renderer's description and actions over HTTP. test_endpoints.py sets the paths
and runs this under both interpreters.
"""

import sys

import endpointkit  # noqa: F401
from endpointkit import Registry

FAILS = []


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL", what)


def ids(eps):
    return [ep.id for ep in eps]


# -- cast ------------------------------------------------------------------------


class FakeUdp:
    def __init__(self):
        self.inbox = []
        self.sent = 0

    def sendto(self, data, dest):
        self.sent += 1

    def recvfrom(self, n):
        if not self.inbox:
            raise OSError(11)
        return self.inbox.pop(0), ("10.0.0.1", 1900)

    def close(self):
        pass


def answer(host, serial=None):
    usn = b"USN: uuid:roku:ecp:%s\r\n" % serial.encode() if serial else b""
    return b"HTTP/1.1 200 OK\r\nST: roku:ecp\r\n" + usn + b"LOCATION: http://%s:8060/\r\n\r\n" % host.encode()


def t_cast():
    from castdisplay import endpoints as ce

    infos = {"10.0.0.5": {"serial": "X1", "name": "Den TV", "model": "Roku Ultra"}}
    asked = []

    def info(host):
        asked.append(host)
        if host not in infos:
            raise OSError("no answer")
        return infos[host]

    sock = FakeUdp()
    r = Registry()
    roku = r.register(ce.Rokus(rescan_ms=0, info=info, sock=sock, ask=lambda h: h != "10.0.0.8"))
    check(r.endpoints("cast.target") == [] and sock.sent == 1, "the first scan asks the network")
    sock.inbox = [answer("10.0.0.5"), answer("10.0.0.5"), b"junk", answer("10.0.0.9", "S9"), answer("10.0.0.8", "S8")]
    r.poll()
    eps = r.endpoints("cast.target")
    check(ids(eps) == ["roku:X1", "roku:S9", "roku:S8"] and eps[0].label == "Roku: Den TV", "Rokus appear by serial, one with its name")
    check(eps[1].label == "Roku at 10.0.0.9", "a Roku that won't say its name is listed by address")
    check("10.0.0.8" not in asked, "a Roku ask refuses is never asked")
    for _ in range(ce.MISSES + 1):
        sock.inbox = [answer("10.0.0.5")]
        r.poll()
    eps = r.endpoints("cast.target")
    check(eps[0].caps == {"host": "10.0.0.5", "model": "Roku Ultra", "type": "roku", "device_name": "Den TV"}, "caps hold the host")
    device = r.find_device("cast:roku:X1")
    check(device is not None and device.name == "Den TV" and
          [(s.key, s.role) for s in device.services] == [("Screen", endpointkit.USE)],
          "a cast target is a device with a Use Screen tick")
    check(asked.count("10.0.0.5") == 1, "its name is asked once")
    r.select("cast.target", "roku:X1")
    # A round is judged by the next search, so MISSES quiet rounds take one poll more.
    for _ in range(ce.MISSES):
        r.poll()
    check(ids(r.endpoints("cast.target")) == ["roku:X1"], "a Roku survives a few quiet rounds")
    r.poll()
    check(ids(r.endpoints("cast.target")) == [] and r.selection("cast.target") == ["roku:X1"], "a Roku gone too long goes; the choice stays")
    infos["10.0.0.7"] = infos["10.0.0.5"]
    sock.inbox = [answer("10.0.0.7")]
    r.poll()
    check(r.selected("cast.target")[0].caps["host"] == "10.0.0.7", "a TV at a new address is still the chosen one")
    del roku


DESCRIPTION = b"""<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0"><device>
<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
<friendlyName>Den &amp; Kitchen TV</friendlyName><manufacturer>Acme</manufacturer><modelName>R1</modelName>
<UDN>uuid:abc-123</UDN><serviceList>
<service><serviceType>urn:schemas-upnp-org:service:RenderingControl:1</serviceType><controlURL>rc/control</controlURL></service>
<service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><controlURL>/upnp/avt</controlURL></service>
</serviceList></device></root>"""


def renderer_answer(location, udn):
    return b"HTTP/1.1 200 OK\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\nUSN: uuid:%s::urn:schemas-upnp-org:device:MediaRenderer:1\r\nLOCATION: %s\r\n\r\n" % (udn.encode(), location.encode())


class FakeRenderer:
    """What a renderer answers over HTTP, and what it was sent."""

    def __init__(self):
        self.sent = []
        self.fault = None
        self.playlists = []  # what a live screen's playlist reads, one GET at a time

    def __call__(self, method, url, body, headers):
        if method == "GET" and url.endswith(".m3u8"):
            self.sent.append((url, "GET", ""))
            return self.playlists.pop(0) if len(self.playlists) > 1 else self.playlists[0]
        if method == "GET":
            return 200, DESCRIPTION
        self.sent.append((url, headers.get("SOAPAction"), body.decode()))
        if self.fault:
            return 500, b"<s:Envelope><s:Body><s:Fault><detail><UPnPError><errorCode>%d</errorCode><errorDescription>Transition not available</errorDescription></UPnPError></detail></s:Fault></s:Body></s:Envelope>" % self.fault
        if b"GetVolume" in body:
            return 200, b'<s:Envelope><s:Body><u:GetVolumeResponse xmlns:u="x"><CurrentVolume>35</CurrentVolume></u:GetVolumeResponse></s:Body></s:Envelope>'
        if b"GetTransportInfo" in body:
            return 200, b'<s:Envelope><s:Body><u:GetTransportInfoResponse xmlns:u="x"><CurrentTransportState>PLAYING</CurrentTransportState><CurrentTransportStatus>OK</CurrentTransportStatus><CurrentSpeed/></u:GetTransportInfoResponse></s:Body></s:Envelope>'
        if b"GetMediaInfo" in body:
            return 200, b'<s:Envelope><s:Body><u:GetMediaInfoResponse xmlns:u="x"><NrTracks>1</NrTracks><CurrentURI>http://h/a?x=1&amp;y=2</CurrentURI></u:GetMediaInfoResponse></s:Body></s:Envelope>'
        return 200, b"<s:Envelope><s:Body><u:OkResponse/></s:Body></s:Envelope>"


def t_dlna():
    from castdisplay import dlna
    from castdisplay import endpoints as ce

    check(dlna.mime_for("http://h/a.MP3?t=1") == "audio/mpeg" and dlna.mime_for("http://h/s.m3u8") == dlna.HLS, "content types from the extension")
    meta = dlna.didl("http://h/a?x=1&y=2", "Tom & Jerry <live>", "video/mp4")
    check("Tom &amp; Jerry &lt;live&gt;" in meta and "http://h/a?x=1&amp;y=2</res>" in meta and "object.item.videoItem" in meta, "DIDL-Lite escapes the title and URL")
    check(dlna._dechunk(b"4\r\nabcd\r\n3;x\r\nefg\r\n0\r\n\r\n") == b"abcdefg", "a chunked reply is put back together")

    fake = FakeRenderer()
    tv = dlna.Renderer("http://10.0.0.20:49152/desc/root.xml", request=fake)
    check(tv.name == "Den & Kitchen TV" and tv.model == "Acme R1" and tv.udn == "abc-123" and tv.host == "10.0.0.20", "the description gives the name, model and id: %r" % ((tv.name, tv.model, tv.udn),))
    tv.play("http://10.0.0.2:8000/clip.mp4", title="Clip")
    url, action, body = fake.sent[0]
    check(url == "http://10.0.0.20:49152/upnp/avt" and action == '"urn:schemas-upnp-org:service:AVTransport:1#SetAVTransportURI"', "SetAVTransportURI goes to AVTransport's control URL")
    check("<CurrentURI>http://10.0.0.2:8000/clip.mp4</CurrentURI>" in body and "&lt;dc:title&gt;Clip&lt;/dc:title&gt;" in body, "the metadata travels escaped inside the action")
    check(fake.sent[1][1].endswith('#Play"') and "<Speed>1</Speed>" in fake.sent[1][2], "then Play")
    check(tv.volume() == 35 and fake.sent[-1][0] == "http://10.0.0.20:49152/desc/rc/control", "volume from a relative control URL")
    tv.set_volume(250)
    check("<DesiredVolume>100</DesiredVolume>" in fake.sent[-1][2], "volume is held to 0-100")
    check(tv.state() == "PLAYING" and tv.playing() == "http://h/a?x=1&y=2", "state and the loaded URL read back, unescaped")
    fake.fault = 701
    try:
        tv.stop()
        check(False, "a refused action raises")
    except OSError as exc:
        check("701" in str(exc) and "Transition not available" in str(exc), "a refusal names its UPnP error: %s" % exc)
    fake.fault = None

    class Screen:
        url = "http://10.0.0.2:8090/r1/stream.m3u8"

    fake.sent = []
    fake.playlists = [(404, b""), (200, b"#EXTM3U\n#EXT-X-TARGETDURATION:1\n"), (200, b"#EXTM3U\n#EXTINF:1.0,\nseg00000.ts\n")]
    tv.show(Screen, "Dashboard")
    asked = [s[1] for s in fake.sent]
    check(asked[:3] == ["GET"] * 3 and "GET" not in asked[3:], "a live screen goes to the renderer once its playlist lists a segment: %r" % (asked,))
    check(Screen.url in fake.sent[3][2], "then its URL is sent")
    fake.playlists = [(200, b"#EXTM3U\n")]
    try:
        tv.show(Screen, wait=0.5)
        check(False, "a stream with no segment raises")
    except OSError as exc:
        check("no segment" in str(exc), "a stream with no segment says so: %s" % exc)
    try:
        dlna.Renderer("http://10.0.0.21/d.xml", description=DESCRIPTION.replace(b"AVTransport", b"Other"))
        check(False, "a device with no AVTransport isn't a renderer")
    except OSError:
        pass

    infos = {"http://10.0.0.20:49152/desc/root.xml": {"serial": "abc-123", "name": "Den TV", "model": "Acme R1"}}
    asked = []

    def info(location):
        asked.append(location)
        if location not in infos:
            raise OSError("no answer")
        return infos[location]

    sock = FakeUdp()
    r = Registry()
    p = r.register(ce.Renderers(rescan_ms=0, info=info, sock=sock))
    check(r.endpoints("cast.target") == [] and sock.sent == 1, "the first scan asks for renderers")
    sock.inbox = [renderer_answer("http://10.0.0.20:49152/desc/root.xml", "abc-123"), renderer_answer("http://10.0.0.20:49152/desc/root.xml", "abc-123"), b"junk", renderer_answer("http://10.0.0.30:80/d.xml", "def-456")]
    r.poll()
    eps = r.endpoints("cast.target")
    check(ids(eps) == ["dlna:abc-123", "dlna:def-456"] and eps[0].label == "DLNA: Den TV", "renderers appear by UDN, with their names: %r" % [(ep.id, ep.label) for ep in eps])
    check(eps[1].label == "Renderer at 10.0.0.30", "one whose description won't load is listed by address")
    check(eps[0].caps == {"host": "10.0.0.20", "model": "Acme R1", "type": "dlna", "location": "http://10.0.0.20:49152/desc/root.xml", "device_name": "Den TV"}, "caps hold the description's URL: %r" % (eps[0].caps,))
    check(asked.count("http://10.0.0.20:49152/desc/root.xml") == 1, "each description is read once")
    r.select("cast.target", "dlna:abc-123")
    for _ in range(ce.MISSES + 1):
        r.poll()
    check(ids(r.endpoints("cast.target")) == [] and r.selection("cast.target") == ["dlna:abc-123"], "a renderer gone too long goes; the choice stays")
    infos["http://10.0.0.21:49152/desc/root.xml"] = infos["http://10.0.0.20:49152/desc/root.xml"]
    sock.inbox = [renderer_answer("http://10.0.0.21:49152/desc/root.xml", "abc-123")]
    r.poll()
    check(r.selected("cast.target")[0].caps["host"] == "10.0.0.21", "a renderer at a new address is still the chosen one")
    del p


def test_all():
    del FAILS[:]
    for name, fn in sorted(globals().items()):
        if name.startswith("t_"):
            fn()
    assert not FAILS, FAILS


if __name__ == "__main__":
    test_all()
    print("castdisplay endpoints: all checks passed on", sys.implementation.name)
