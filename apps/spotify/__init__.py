# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Spotify: the screen and remote of the board's Spotify speaker, and of
whatever device Spotify plays on (say-so, Spotify's Web API).

Where the firmware has earful, the board can be a Spotify Connect receiver:
the Spotify speaker service (`applibs.media.spotify`), turned on in Settings under
Sound or with "Play here". The service keeps playing whatever app is open;
this app is its screen while it's open, and closing it leaves the speaker
playing. Without earful, the app is the remote alone, for whatever device
Spotify is playing on. On the Pyodide page it's the remote, reaching Spotify
through the browser.

The screen looks like Now Playing's: the cover on the left, beside
it the device Spotify plays on and the track, a progress line, round
transport buttons and a volume slider. While the board is the speaker, a
spectrum of what it plays sits under the cover; while Spotify plays
somewhere else, the cover takes that space. "Play here" moves playback to
the board, and turns the speaker on first when it's off. Every Web API call
runs on ``scope.worker``, so a slow answer never freezes the screen.

Its data folder (``/data/spotify`` on the board) holds:

``sayso.local.json`` and ``tokens.json``
    say-so's Spotify app credentials and the account's tokens. With neither,
    open Setup on a board or follow this app's sign-in on a computer. Files
    made with say-so's own login on a computer work too. The tokens are read
    and refreshed here, whatever path ``sayso.local.json`` names.
``earful.credentials`` and ``config.json``
    The speaker's pairing, and its name and volume: the speaker service's,
    described in `applibs.media.spotify`.

On close it lets go of the speaker, which plays on, and closes say-so's
sockets; the worker drops what it had queued. Wi-Fi stays joined: it's
shared, like the display.
"""

import sys

from applibs.app import host, services
from multimer import ticks_diff, ticks_ms

from applibs.app.clock import sleep_ms

from . import setup as signin

CONFIG = "sayso.local.json"
TOKENS = "tokens.json"
#: The speaker service, and what this app counts as when it uses it.
SERVICE = USER = "spotify"
POLL_MS = 5000
# While the board plays, the screen follows earful itself and Spotify is asked
# far less often: the worker's request and JSON parse share the interpreter
# with the screen and the spectrum, and stalled them on every poll.
POLL_HERE_MS = 20000
# Once a track should have ended, how often to ask until Spotify names the next.
END_POLL_MS = 1000
BARS_MS = 66  # how often the spectrum moves
ART = 150  # the least a cover is decoded to: half Spotify's 300 px one

state = None  # the open app's state, for the console


def _client(folder, dev):
    """say-so's Web API client from the data folder's files. Never starts a
    browser login: with no usable token it raises.

    Joined with this board's speaker when there is one (say-so's local
    device): a command with no device_id goes straight to it instead of
    through Spotify, so pass the other device's id when playback is
    elsewhere."""
    from sayso import auth as sa
    from sayso.client import SpotifyClient

    config = sa.load_config(folder + "/" + CONFIG)
    client_id, client_secret = sa.credentials_from_config(config)
    cache = sa.TokenCache(folder + "/" + TOKENS)
    cached = cache.load()
    refresh = cached.get("refresh_token")
    if not refresh:
        raise sa.SpotifyConfigError("no refresh token in %s/%s: log in with say-so on a computer first" % (folder, TOKENS))
    auth = sa.AuthorizationCodeAuth(
        client_id,
        client_secret,
        sa.redirect_uri_from_config(config, cached),
        scope=sa.scopes_from_config(config, cached),
        refresh_token=refresh,
        token_cache=cache,
    )
    if dev is None:
        return SpotifyClient(auth=auth)
    return SpotifyClient(auth=auth, local_device=dev)


def _service_available():
    return services.available(SERVICE)


def main(scope):
    global state
    import spectrum
    from applibs.app import net as appnet
    from applibs.app import wifi as net
    from applibs.app.shell import is_round
    from applibs.ui.controls import glyphs
    from applibs.ui import look as ui
    from .screen import BANDS, Screen

    try:
        if not appnet.BROWSER:
            appnet.sockets()
        elif sys.platform == "emscripten":
            # Pyodide's requests asks the browser, which is all the remote needs.
            appnet.requests()
        else:
            # MicroPython's page has a requests module, but no sockets under it.
            raise ImportError("MicroPython's browser page has no HTTP client")
    except ImportError as e:
        ui.missing(scope, "no network", "Spotify reaches Spotify's servers over HTTP, and this Python can't: %s. "
                   "Run it on a board with Wi-Fi, on a computer or on the Pyodide page." % (e,))
        return
    from applibs.media import spotify as speaker_service

    conf = speaker_service.config()
    NAME = conf["name"]
    folder = scope.data_dir
    root = scope.root
    status = ui.status(scope)
    W, H = scope.size
    # Whether this device can be a speaker at all: "Play here" shows then,
    # and turns the speaker on when it's off.
    speaker = _service_available()
    st = state = {
        "phase": "wifi", "svc": None, "dev": None, "client": None, "pb": None, "my_id": None, "err": None,
        "vol": conf["volume"], "active": False, "want_here": False,
        # what Spotify last said: playing, and (progress_ms, ticks_ms) to count on from
        "playing": False, "base": None, "art_url": None, "speaker": speaker,
        "levels": None, "t0": ticks_ms(),
    }  # fmt: skip
    w = scope.worker
    on = {"play": lambda: toggle(), "next": lambda: skip(True), "previous": lambda: skip(False),
          "volume": lambda v: volume(v), "here": lambda: play_here()}  # fmt: skip
    rect = getattr(scope, "rect", None) or (0, 0, W, H)
    round_ = W == H and tuple(rect[:2]) == (0, 0) and is_round()
    scr = st["screen"] = Screen(root, (W, H), on, speaker=speaker, round_=round_)
    scr.show_volume(st["vol"])
    # A cover is decoded at the size it shows, or to the next half of it.
    art_px = max(ART, scr.lay.cover[2] * 3 // 2)

    # -- the speaker (the service) ----------------------------------------------------

    def take(svc):
        # Show the running speaker: this app is one of its users until it closes.
        st["svc"] = svc
        svc.use(USER)
        svc.listen(USER, heard)
        if svc.dev is not None:
            ready(svc.dev)
        elif svc.status:
            status.set_text(svc.status)

    def ready(dev):
        st["dev"] = dev
        join_client()
        st["active"] = bool(getattr(st["svc"], "active", False))
        if st["levels"] is None and not st["svc"].out.host:
            # The spectrum reads what the pump plays; a computer's own audio
            # out has no tap, and so no spectrum.
            try:
                st["levels"] = spectrum.pump_tap(44100, 2)(BANDS)
            except (ImportError, ValueError, AttributeError, OSError) as e:
                print("spotify: no spectrum:", e)
        if st["want_here"]:
            st["want_here"] = False
            play_here()
        show()

    def heard(event, value):
        if event == "events":
            follow(value)
        elif event == "ready":
            status.set_text("speaker %s up" % NAME)
            ready(value)
        elif event == "status":
            status.set_text(value)
        elif event == "stopped":
            # Turned off in Settings: Spotify no longer lists this board.
            st["svc"] = st["dev"] = None
            st["here"] = st["active"] = st["want_here"] = False
            join_client()
            drop_levels()
            status.set_text("speaker off")
            show()

    def drop_levels():
        src = st["levels"]
        st["levels"] = None
        if src is not None:
            src.close()

    def turn_on():
        # "Play here" with the speaker off: it stays on until it's turned off
        # in Settings, playing whatever app is open.
        if not services.ready():
            launcher = getattr(scope, "launcher", None)
            services.boot(getattr(launcher, "app", None) or scope)
        svc = services.enable(SERVICE, True)
        take(svc)

    def join_client():
        # say-so sends a command with no device straight to the board's
        # speaker while there is one, instead of through Spotify.
        c = st["client"]
        if c is None:
            return
        if st["dev"] is None:
            c.local = None
        else:
            from sayso.local import EarfulAdapter

            c.local = EarfulAdapter(st["dev"])

    # -- the remote (say-so) ---------------------------------------------------------

    def api(work, done=None, key=None):
        def finished(value, error):
            if error is not None:
                st["err"] = error
                status.set_text("Web API: %s" % (str(error)[:60],))
            if done is not None:
                done(value, error)

        w.submit(work, finished, key=key)

    def follow(batch):
        # What earful told Spotify, at once: no poll needed to see a pause or a skip.
        for kind, value in batch:
            if kind == "active":
                st["here"] = st["active"] = bool(value)
                if not value:
                    poll()  # moved elsewhere: ask Spotify where
        show()

    def poll(t=None):
        if st["client"] is None or w.pending("poll"):
            return
        if t is not None and st["active"]:
            return  # this board is Spotify's active device and earful tells us what changes
        if t is not None and playing_here():
            now = ticks_ms()
            if ticks_diff(now, st.get("polled", 0)) < POLL_HERE_MS:
                return
        st["polled"] = ticks_ms()
        c = st["client"]
        look_for_me = speaker and st["my_id"] is None

        def work():
            pb = c.current_playback()
            if not look_for_me:
                return pb, None  # each call is 1-2 s from the board: skip what we know
            my = None
            try:
                for d in c.devices():
                    if d.name == NAME and d.id:  # say-so lists the joined speaker too, without an id
                        my = d.id
            except Exception:
                pass
            return pb, my

        def done(value, error):
            if error is None:
                pb, my = value
                st["pb"] = pb
                d = getattr(pb, "device", None)
                if d is not None and d.name != NAME and st.get("here"):
                    st["here"] = False  # moved elsewhere (a phone, say)
                    status.set_text("")
                st["playing"] = bool(pb is not None and pb.is_playing)
                v = getattr(d, "volume_percent", None)
                if v is not None and not playing_here() and ("vol_at" not in st or ticks_diff(ticks_ms(), st["vol_at"]) > POLL_MS):
                    st["vol"] = v  # the other device's own volume
                    scr.show_volume(v)
                st["base"] = ((pb.progress_ms or 0) if pb is not None else 0, ticks_ms())
                if my:
                    st["my_id"] = my
                show()

        api(work, done, key="poll")

    def shown_ms(dur):
        # Between polls the clock counts on by itself.
        base = st["base"]
        if base is None:
            return 0
        pos, at = base
        if st["playing"]:
            pos += ticks_diff(ticks_ms(), at)
        return min(pos, dur) if dur else pos

    def target():
        # None reaches this board's speaker directly; elsewhere, name the device.
        if playing_here():
            return None
        d = getattr(st["pb"], "device", None)
        return d.id if d is not None else None

    # -- the cover ------------------------------------------------------------------

    def art_url():
        dev = st["dev"]
        item = getattr(st["pb"], "item", None)
        if playing_here():
            if dev.art:
                # earful has the 640 px cover; the 300 px one is the same image
                return dev.art.replace("ab67616d0000b273", "ab67616d00001e02")
            if dev.title and getattr(item, "name", None) != dev.title:
                return None  # Spotify's last answer is the track before
        album = getattr(item, "album", None)
        best = None
        for im in getattr(album, "images", None) or ():
            if best is None or abs((im.width or 0) - 300) < abs((best.width or 0) - 300):
                best = im
        return getattr(best, "url", None)

    def want_art():
        # Fetched afresh for every track, on the worker; nothing is cached.
        # The old cover goes at once, so it never sits beside the next track
        # while that one's cover downloads.
        url = art_url()
        if url == st["art_url"]:
            return
        st["art_url"] = url
        scr.show_cover(None, 0, 0)
        if not url:
            return

        def work():
            r = appnet.requests().get(url)
            try:
                data = r.content
            finally:
                r.close()
            return (url,) + ui.decode_jpeg(data, art_px, art_px)

        def done(value, error):
            if error is not None:
                print("spotify: cover:", error)
                return
            u, pixels, aw, ah = value
            if u != st["art_url"]:
                return  # a later track's cover is on its way
            scr.show_cover(pixels, aw, ah)

        w.submit(work, done, key="art")

    def show():
        # Spotify's word on what plays where, also when it plays here: the
        # speaker's own playing and position don't follow audio the pump plays.
        pb = st["pb"]
        dev = st["dev"]
        playing = st["playing"]
        here = playing_here()
        album = meta = ""
        if here and dev.title:
            # earful knows the track, the position and whether it plays the
            # moment they change; Spotify's answer comes a poll later.
            title, artist = dev.title, dev.artist
            album = getattr(dev, "album", "") or ""
            dur = dev.duration or 0
            pos = min(dev.position or 0, dur) if dur else (dev.position or 0)
            playing = st["playing"] = bool(dev.playing)
            where = NAME + " (this board)"
        elif pb is not None and getattr(pb, "item", None) is not None:
            item = pb.item
            title = item.name
            artist = ", ".join(a.name for a in (getattr(item, "artists", None) or ()))
            album = getattr(getattr(item, "album", None), "name", None) or ""
            number = getattr(item, "track_number", None)
            meta = "TRACK %d" % number if number else ""
            dur = getattr(item, "duration_ms", 0) or 0
            pos = shown_ms(dur)
            d = getattr(pb, "device", None)
            where = (d.name or "?") if d is not None else "?"
            if speaker and where == NAME:
                where += " (this board)"
        elif dev is not None and dev.track:
            title, artist = dev.title, dev.artist
            dur = dev.duration or 0
            pos = shown_ms(dur)
            where = NAME + " (this board)"
        else:
            title = None
            where = None
        # The spectrum shows while this board plays and has a tap on its audio.
        scr.set_bars(here and st["levels"] is not None)
        if title is None:
            scr.show_nothing("Play something in Spotify." + ("" if st["dev"] is None else " Or tap Play here."))
        else:
            scr.show_track(title, artist, album, meta, playing)
            scr.show_position(pos, dur)
        scr.show_device(where or ("" if st["client"] is None else "No device playing"), speaker and not here)
        want_art()

    def playing_here():
        dev = st["dev"]
        if dev is None or not dev.track:
            return False
        if st.get("here"):  # moved here, Spotify's next answer not in yet
            return True
        return st["pb"] is not None and getattr(getattr(st["pb"], "device", None), "name", None) == NAME

    def toggle():
        c = st["client"]
        if c is None:
            return
        playing = st["playing"]
        dur = getattr(getattr(st["pb"], "item", None), "duration_ms", 0) or 0
        st["base"] = (shown_ms(dur), ticks_ms())
        st["playing"] = not playing  # at once; the next poll corrects it
        show()
        dev_id = target()
        api((lambda: c.pause(dev_id)) if playing else (lambda: c.play(dev_id)), lambda v, e: poll(), key="toggle")

    def skip(forward):
        c = st["client"]
        if c is not None:
            dev_id = target()
            api(
                (lambda: c.next_track(dev_id)) if forward else (lambda: c.previous_track(dev_id)),
                lambda v, e: poll(),
                key="skip",
            )

    def volume(v):
        # The slider, 0 to 100. While it moves, a newer value replaces one
        # still waiting for the worker.
        st["vol"] = v
        st["vol_at"] = ticks_ms()
        c = st["client"]
        dev = st["dev"]
        if dev is not None and playing_here():
            dev.volume = st["vol"]  # the board's own: no round trip
        elif c is not None:
            v = st["vol"]
            dev_id = target()
            api(lambda: c.volume(v, dev_id), key="volume")

    def play_here():
        c = st["client"]
        if c is None or not speaker:
            return
        if st["svc"] is None:
            try:
                turn_on()
            except Exception as e:  # noqa: BLE001 - say why; it stays off
                status.set_text("speaker: %s" % (str(e)[:50],))
                return
            status.set_text("speaker on until you turn it off in Settings")
        if st["dev"] is None:
            st["want_here"] = True  # once it's up
            return
        status.set_text("moving playback here...")

        def work():
            my = st["my_id"]
            if my is None:
                for d in c.devices():
                    if d.name == NAME and d.id:  # say-so lists the joined speaker too, without an id
                        my = d.id
            if my is None:
                raise OSError("Spotify doesn't list %s yet: pick it once on your phone" % NAME)
            # Just after the speaker comes up the Web API answers 404 for a
            # few seconds, though Spotify already has it.
            for attempt in range(3):
                try:
                    c.transfer_playback([my], play=True)
                    break
                except Exception as e:
                    if attempt == 2 or "404" not in str(e):
                        raise
                    sleep_ms(1500)
            return my

        def done(value, error):
            if error is None:
                st["my_id"] = value
                st["here"] = True
                status.set_text("playing on %s" % NAME)
                if st["dev"] is not None:
                    st["dev"].volume = st["vol"]  # a transfer brings the phone's volume
                poll()

        api(work, done, key="here")

    # -- start up, one step per tick --------------------------------------------------

    def connect_client():
        st["phase"] = "client"
        dev = st["dev"]
        if not (signin.has_config(folder) and signin.has_tokens(folder)):
            if host() in ("cpython", "desktop") and sys.platform != "android":
                st["phase"] = "ready"
                status.set_text("Set up Spotify")
                st["setup"] = signin.Setup(scope, folder, lambda work, done: api(work, done, key="setup"), connect_client)
            elif host() in ("board", "circuitpython"):
                st["phase"] = "signin"
                try:
                    from applibs import setup as model
                    from applibs.setup import web

                    from .setupstep import step

                    model.register(step())
                    web.serve()
                    status.set_text("Set up Spotify at " + web.url() + "spotify/")
                except (ImportError, OSError, RuntimeError, ValueError) as e:
                    status.set_text("Open Setup to sign in. %s" % e)
            else:
                st["phase"] = "ready"
                status.set_text("Sign in to Spotify on a computer")
            return

        def done(value, error):
            st["phase"] = "ready"
            if error is None:
                st["client"] = value
                join_client()  # the speaker may have come or gone meanwhile
                poll()
            else:
                status.set_text("no remote: %s" % (str(error)[:40],))

        api(lambda: _client(folder, dev), done, key="client")

    def setup(t):
        phase = st["phase"]
        if phase == "wifi":
            if appnet.BROWSER:
                # The page is online through the browser, and has no speaker.
                status.set_text("remote only: a browser page has no speaker")
                connect_client()
            elif net.up():
                rssi = net.rssi()
                status.set_text("Wi-Fi %s dBm" % rssi if rssi else "Wi-Fi up")
                if not speaker:
                    status.set_text("remote only: this device is not a Spotify Connect receiver")
                connect_client()
            else:
                status.set_text("joining Wi-Fi...")
            return
        if phase == "signin" and signin.has_config(folder) and signin.has_tokens(folder):
            connect_client()
        if phase == "ready":
            t.deinit()
        # "client" waits for the worker

    def close():
        drop_levels()
        svc = st["svc"]
        st["svc"] = st["dev"] = None
        if svc is not None:
            svc.release(USER)  # it plays on, whatever app is open next
        st["client"] = None
        w.cancel()
        try:
            from sayso import transport

            # say-so's kept-alive TLS sockets, unless the worker is mid-request
            # (a request in flight finishes on its own and is dropped)
            if not w.busy:
                transport.close_connections()
        except Exception as e:
            print("spotify: sockets:", e)
        glyphs.forget()

    scope.on_close(close)
    if speaker:
        svc = services.get(SERVICE)
        if svc is not None:
            take(svc)
    show()
    scope.every(300, setup)
    scope.every(POLL_MS, poll)

    def clock(t):
        dev = st["dev"]
        if dev is not None and dev.track != st.get("track"):
            st["track"] = dev.track
            if playing_here():
                st["base"] = (0, ticks_ms())  # a new track starts from 0:00
            show()
        elif st["playing"] or playing_here():
            show()
            end_poll()

    def end_poll():
        # Spotify moves on to the next track by itself: ask once the track
        # should have ended, rather than up to a poll later, so the next
        # title and cover follow at once.
        if playing_here():
            return
        dur = getattr(getattr(st["pb"], "item", None), "duration_ms", 0) or 0
        if dur and st["playing"] and shown_ms(dur) >= dur and ticks_diff(ticks_ms(), st.get("polled", 0)) >= END_POLL_MS:
            poll()

    scope.every(500, clock)

    def bars(t):
        src = st["levels"]
        if src is not None and scr.bars_on:
            scr.show_levels(src.levels(ticks_diff(ticks_ms(), st["t0"]) / 1000))

    scope.every(BARS_MS, bars)
