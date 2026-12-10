# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Cast media: a TV or speaker that plays DLNA plays this device's videos, music and photos, and a Roku TV lists them.

Turn it on in Settings, on its Second screen page, choose the receiver under
Cast to, and choose Cast to on a file: Share in the Camera or the MP3
player, or a file in Files (`applibs.media.castto`, through `applibs.app.fileactions`).
The receiver fetches the file from the
device by URL and plays it, and from then on the playing belongs to the
device, not to an app or a browser page: going Home, opening another app or
closing the tab that shows the device leaves it playing.

It's the second screen of a board with no video encoder (``castio``), such
as an ESP32-S3 or ESP32-S31: it doesn't draw a screen for the TV, it hands
the TV what's already a file. The receivers are castdisplay's DLNA
renderers (``castdisplay.endpoints.Renderers``), such as a smart TV, Kodi,
VLC's or gmrender's renderer or a network speaker for music, and the Rokus
it finds (``castdisplay.endpoints.Rokus``).

A Roku isn't handed a file: while one is chosen under Cast to, the device is
a DLNA media server (``castdisplay.mediaserver``) with its videos, music and
photos, and Roku Media Player lists it under All. What plays is picked, and
controlled, with the TV's remote. Cast to on a file says where to find it
there (`steps`). The server announces itself the usual way, so every TV and
player on the network can list it while a Roku is chosen.

    from applibs.app import services

    media = services.get("castmedia")       # None while it's off
    media.play("/videos/holiday.mp4")
    media.now()                             # {"state": "PLAYING", "position": 12, ...}
    media.stop_playing()
"""

import os

import endpointkit

from applibs.app import places, services, worker

#: The kind it follows: what's chosen under Cast to.
KIND = "cast.target"
#: How often the file server sends, in milliseconds.
SERVE_MS = 20
#: How often it asks the receiver how far it's got, in milliseconds.
WATCH_MS = 2000
#: How often it looks for a chosen receiver it hasn't found yet, in milliseconds.
LOOK_MS = 10000
#: What it casts, by the kind `places` finds it as.
KINDS = (
    ("videos", (".mp4", ".m4v", ".mkv", ".webm", ".ts")),
    ("music", (".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg")),
    ("photos", (".jpg", ".jpeg", ".png")),
)
#: The receiver's states that mean it has stopped by itself.
DONE = ("STOPPED", "NO_MEDIA_PRESENT")
#: The ``state`` of a file offered to a Roku: it waits to be picked on the TV.
ON_TV = "ON_TV"
#: What the media server lists at its top, kind by kind.
SHELVES = (("videos", "Videos"), ("music", "Music"), ("photos", "Photos"))


def _isdir(path):
    try:
        return os.stat(path)[0] & 0x4000 != 0
    except OSError:
        return False


def _roku(ep):
    return ep is not None and ep.caps.get("type") == "roku"


def media():
    """Every file it can cast, kind by kind: ``[(kind, [path, ...]), ...]``."""
    return [(kind, places.files(kind, exts)) for kind, exts in KINDS]


def _offer(on):
    # "Cast to" among what an app holding a file can do with it, while this
    # runs. Where there's no LVGL there's no app to offer it in.
    try:
        from . import castto
        from applibs.app import fileactions
    except ImportError:
        return
    if on:
        fileactions.register(castto.LABEL, castto.castable, castto.run)
    else:
        fileactions.unregister(castto.LABEL)


def title_of(path):
    """What a receiver shows for *path*: the file's name without its folder or extension."""
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[0] if "." in name else name


class CastMedia(services.Service):
    """The cast media service. `services` makes and starts it; the Cast to
    card (`applibs.media.castto`) takes it with ``services.get("castmedia")``.

    What they read:

    - `target`: the ``cast.target`` endpoint it plays on, a DLNA renderer
      or a Roku, or None;
    - `steps`: where to find a file on a Roku, while one is chosen;
    - `status`: why nothing can play ("Choose a receiver under Cast to"),
      or what went wrong, or "";
    - `showing`: the title the receiver shows, while something plays;
    - `now`: what's playing and how far it's got.

    What it hears, through `listen`: ``("target", endpoint)`` when the
    receiver changes, ``("now", now())`` as playing starts, moves on and
    stops, and ``("status", text)``.
    """

    name = "castmedia"
    title = "Cast media"
    page = "Second screen"
    defaults = {"on": False}
    about = "A TV or speaker that plays DLNA plays this device's videos, music and photos, and keeps playing as you go Home or close the page; a Roku TV lists them in Roku Media Player. Choose it under Cast to."
    options = ()
    choices = ()

    @classmethod
    def available(cls):
        # A board with castio casts its own screen (the second screen); one
        # without hands a receiver its files. A browser page serves nothing.
        try:
            import castio  # noqa: F401
        except ImportError:
            pass
        else:
            return False
        if places.host() == "browser":
            return False
        try:
            from castdisplay import dlna, endpoints, fileserve  # noqa: F401
        except ImportError:
            return False
        return hasattr(endpoints, "register_renderers")

    def __init__(self, app, settings):
        services.Service.__init__(self, app, settings)
        self.target = None
        self.status = ""
        self.path = None
        self.url = None
        self.showing = ""
        self.state = ""
        self.position = 0
        self.duration = 0
        self.served = 0
        self._finders = []  # the renderer finder and the Roku finder
        self._ours = []  # those it registered itself
        self._sub = None
        self._files = None  # the FileServer, while there's a file to serve
        self._key = None
        self._serving = None
        self._watching = None
        self._renderers = {}  # location -> dlna.Renderer, read once
        self._library = None  # the MediaServer, while a Roku is chosen
        self._entry = None  # its SSDP announcement
        self._shelved = []  # the folders it lists
        self._played = False  # the receiver has said PLAYING this session
        self._session = 0  # ends a done() from a session that's over
        self._held = False
        self._closing = False  # worker.py drops a done() for a closing owner

    # -- the service ------------------------------------------------------------

    def start(self):
        services.Service.start(self)
        self._closing = False
        _offer(True)
        self._sub = endpointkit.registry.subscribe(KIND, self._moved)
        self._find()
        self.every(LOOK_MS, self._look)
        self._follow()

    def stop(self):
        if self.path is not None and self.target is not None and not _roku(self.target):
            # Off means off: the receiver stops too. Nobody waits for it.
            self._renderer_call(self.target, lambda r: r.stop(), None)
        self._end()
        self._close_library()
        worker.shared().cancel(self)
        self._closing = True
        reg = endpointkit.registry
        if self._sub is not None:
            reg.unsubscribe(self._sub)
            self._sub = None
        for finder in self._ours:
            if finder in reg.providers(KIND):
                reg.unregister(finder)
        self._finders = []
        self._ours = []
        self.target = None
        _offer(False)
        services.Service.stop(self)

    def shed(self):
        if self.path is None and self._files is not None:
            self._close_server()
            return True
        return False

    # -- the receiver -----------------------------------------------------------

    def _moved(self, event, kind):
        if event in (endpointkit.SELECTION, endpointkit.ENDPOINTS):
            self._follow()

    def _find(self):
        # The renderer and Roku finders list receivers under Cast to for as
        # long as the service runs. Settings' Second screen page takes its
        # renderer finder out as it closes, so one that has gone is put back.
        from castdisplay import endpoints

        reg = endpointkit.registry
        self._finders = []
        for register in (endpoints.register_renderers, endpoints.register):
            there = reg.providers(KIND)
            finder = register(reg)  # registers it, the first time
            if finder not in there:
                if finder not in reg.providers(KIND):
                    reg.register(finder)
                if finder not in self._ours:
                    self._ours.append(finder)
            self._finders.append(finder)

    def _look(self, _t=None):
        # A receiver chosen before a restart is only found by searching, and
        # only the picker searches while it's open: look while one is missing.
        self._find()
        reg = endpointkit.registry
        if reg.selection(KIND) and not reg.selected(KIND):
            reg.poll()

    def _follow(self):
        reg = endpointkit.registry
        if self.target is not None and self.target.id in reg.selection(KIND):
            return  # still chosen, even while the finder isn't listing it
        chosen = [ep for ep in reg.selected(KIND) if self.plays_on(ep)]
        ep = chosen[0] if chosen else None
        was, self.target = self.target, ep
        if was is not None and self.path is not None and not _roku(was):
            self._renderer_call(was, lambda r: r.stop(), None)
        if not _roku(ep):
            self._close_library()
        if ep is None:
            if self.path is not None:
                self._end()
            if not reg.selection(KIND):
                self._say("Choose a receiver under Cast to")
            elif not reg.selected(KIND):
                self._say("Looking for the receiver chosen under Cast to")
            else:
                self._say("Cast media plays on a Roku or a DLNA receiver: choose one under Cast to")
        else:
            self._say("")
            if self.path is not None:
                # What's playing moves to the new receiver, from the start.
                path, title = self.path, self.showing
                self._end()
                try:
                    self.play(path, title)
                except (ValueError, OSError) as exc:
                    self._say("%s can't have it: %s" % (ep.label, exc))
            elif _roku(ep):
                self._open_library()
        if ep is not was:
            self.tell("target", ep)

    @staticmethod
    def plays_on(ep):
        """Whether it plays files on the ``cast.target`` *ep*: a DLNA renderer or a Roku."""
        kind = ep.caps.get("type")
        if kind == "dlna":
            return bool(ep.caps.get("location"))
        return kind == "roku" and bool(ep.caps.get("host"))

    def _say(self, text):
        if text != self.status:
            self.status = text
            self.tell("status", text)

    # -- playing ----------------------------------------------------------------

    def play(self, path, title=None):
        """Play *path* on the chosen receiver: a file on this device, or an
        ``http://`` URL the receiver can reach. What was playing stops.

        Raises:
            ValueError: No receiver is chosen under Cast to.
            OSError: There's no such file, or no network to serve it on.
        """
        if self.target is None:
            raise ValueError(self.status or "Choose a receiver under Cast to")
        self._say("")
        if _roku(self.target):
            self._offer_on_tv(path, title)
            return
        if path.startswith("http://") or path.startswith("https://"):
            url = path
            self._unshare()
        else:
            url = self._share(path)
        self.path = path
        self.url = url
        self.showing = title or title_of(path)
        self._send()

    def _offer_on_tv(self, path, title):
        # A Roku is picked from: the file waits in the media server's list.
        if "://" in path:
            raise ValueError("A Roku plays files on this device, not links")
        os.stat(path)  # OSError: there's no such file
        self._end()
        self._open_library()
        if self._library is None:
            raise OSError(self.status)
        if not [f for f in self._shelved if path.startswith(f + "/")]:
            self._library.share_file(path, title or title_of(path))
        self.path = path
        self.showing = title or title_of(path)
        self.state = ON_TV
        self.tell("now", self.now())

    def steps(self, title=None):
        """Where to find *title* on the chosen Roku, or the device's files with
        no *title*: ``'Open Roku Media Player, choose All, then
        omnipython-a1b2c3, and pick holiday.'``; "" when no Roku is chosen."""
        if not _roku(self.target):
            return ""
        name = self._library.name if self._library is not None else "this device"
        pick = ", and pick %s" % title if title else ""
        return "Open Roku Media Player, choose All, then %s%s." % (name, pick)

    def _open_library(self):
        if self._library is not None:
            return
        places.hold(self._shelved)  # the card stays mounted while it's listed
        try:
            from castdisplay import mediaserver

            lib = mediaserver.MediaServer()
        except (OSError, ImportError) as exc:
            places.release(self._shelved)
            self._say("Couldn't offer the files to %s: %s" % (self.target.label if self.target else "the TV", exc))
            return
        for kind, title in SHELVES:
            found = [(label, folder) for label, folder in places.labelled(kind) if _isdir(folder)]
            for label, folder in found:
                # More than one place holds this kind: each is named by its place.
                lib.share_folder(folder, title if len(found) == 1 else "%s (%s)" % (title, label))
                self._shelved.append(folder)
        try:
            self._entry = lib.advertise()
        except OSError as exc:
            lib.close()
            places.release(self._shelved)
            del self._shelved[:]
            self._say("Couldn't offer the files to %s: %s" % (self.target.label if self.target else "the TV", exc))
            return
        self._library = lib
        if self._serving is None:
            self._serving = self.every(SERVE_MS, self._serve)

    def _close_library(self):
        if self._library is None:
            return
        if self._entry is not None:
            try:
                self._entry.withdraw()
            except OSError:
                pass
            self._entry = None
        self._library.close()
        self._library = None
        del self._shelved[:]
        places.release(self._shelved)
        if self._files is None and self._serving is not None:
            self._serving.deinit()
            self._serving = None

    def _share(self, path):
        from castdisplay import fileserve

        if not self._held and (path.startswith(places.SD + "/") or path.startswith(places.DRIVE + "/")):
            places.hold(self)  # the card stays mounted while it's read
            self._held = True
        if self._files is None:
            self._files = fileserve.FileServer()
        self._unshare()
        self._key = self._files.share(path)
        if self._serving is None:
            self._serving = self.every(SERVE_MS, self._serve)
        return self._files.url(self._key, fileserve.own_address())

    def _send(self):
        from castdisplay import dlna

        self._session += 1
        session = self._session
        self.state = "TRANSITIONING"
        self.position = self.duration = 0
        self._played = False
        url, title = self.url, self.showing
        mime = dlna.mime_for(url)
        if self._watching is None:
            self._watching = self.every(WATCH_MS, self._watch)
        self.tell("now", self.now())

        def sent(value, error):
            if error is not None and session == self._session:
                where = self.target.label if self.target is not None else "the receiver"
                self._end()
                self._say("%s didn't play it: %s" % (where, error))

        self._renderer_call(self.target, lambda r: r.play(url, title, mime), sent)

    def pause(self):
        """Pause what's playing. A Roku is paused with its remote."""
        if self.path is not None and self.target is not None and not _roku(self.target):
            self._renderer_call(self.target, lambda r: r.pause(), None)

    def resume(self):
        """Play on after `pause`."""
        if self.path is not None and self.target is not None and not _roku(self.target):
            self._renderer_call(self.target, lambda r: r.resume(), None)

    def stop_playing(self):
        """Stop what's playing, as Stop on the Cast to card does. The receiver stays
        chosen for the next file. On a Roku the files stay listed, and what the
        TV plays is stopped with its remote."""
        if self.path is not None and self.target is not None and not _roku(self.target):
            self._renderer_call(self.target, lambda r: r.stop(), None)
        self._end()

    def now(self):
        """What's playing: ``{"path", "title", "target", "state", "position",
        "duration", "served"}``, with times in seconds; ``path`` is None
        when nothing is."""
        return {
            "path": self.path,
            "title": self.showing,
            "target": self.target.label if self.target is not None else None,
            "state": self.state if self.path is not None else "",
            "position": self.position,
            "duration": self.duration,
            "served": self.served,
        }

    def stats(self):
        """The file server's counters: ``{"requests", "sent", "clients"}``,
        or {} while it isn't serving. While a Roku is chosen, the media
        server's."""
        server = self._files or self._library
        return server.stats() if server is not None else {}

    def _watch(self, _t=None):
        if self.path is None or self.target is None or _roku(self.target):
            return
        session = self._session

        def read(r):
            return r.state(), r.position()

        def heard(value, error):
            if session != self._session or self.path is None:
                return
            if error is not None:
                return  # a missed answer; the next one may come
            state = value[0]
            self.state = state
            self.position, self.duration = value[1]
            if state == "PLAYING":
                self._played = True
            self.tell("now", self.now())
            if self._played and state in DONE:
                self._end()

        self._renderer_call(self.target, read, heard, key="castmedia.watch")

    def _serve(self, _t=None):
        if self._files is not None:
            self._files.poll()
            self.served = self._files.sent
        if self._library is not None:
            self._library.poll()
            self.served = self._library.sent

    def _end(self):
        # Nothing is playing any more: stop serving the file.
        was = self.path
        self._session += 1
        self.path = self.url = None
        self.showing = ""
        self.state = ""
        self.position = self.duration = 0
        self._played = False
        if self._watching is not None:
            self._watching.deinit()
            self._watching = None
        self._close_server()
        if self._held:
            places.release(self)
            self._held = False
        if was is not None:
            self.tell("now", self.now())

    def _unshare(self):
        if self._files is not None and self._key is not None:
            self._files.unshare(self._key)
        self._key = None

    def _close_server(self):
        self._unshare()
        if self._serving is not None and self._library is None:
            self._serving.deinit()
            self._serving = None
        if self._files is not None:
            self._files.close()
            self._files = None

    # -- talking to the receiver -------------------------------------------------

    def _renderer_call(self, ep, call, done, key=None):
        # The receiver's answers block, for up to its timeout: they run on the
        # worker, and *done* hears back on the main thread.
        location = ep.caps.get("location")
        made = self._renderers

        def work():
            r = made.get(location)
            if r is None:
                from castdisplay import dlna

                r = dlna.Renderer(location)
                made[location] = r
            return call(r)

        worker.shared().submit(work, done, key=key, owner=self if done is not None else None)
