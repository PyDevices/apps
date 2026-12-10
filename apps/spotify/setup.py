# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Spotify's setup and sign-in, done on the screen.

Spotify only lets a program sign in as an app its user made. So the first
time, the screen walks through making one at developer.spotify.com (a code
for the page, on a small screen), takes the app's client ID and secret in
two fields, saves them in the data folder, and signs in:

* On a computer it opens the browser at Spotify's login page and catches
  the redirect itself, on ``http://127.0.0.1:8080``.
* On a board that redirect can't come back to the board, so the screen
  shows a code for the board's own page (``http://<board>:8080/start``).
  Open it on a phone: it links to Spotify's login, and after logging in
  the phone's address bar holds the address Spotify sent it to. Paste that
  address into the page and the board finishes the sign-in.

Either way ``sayso.local.json`` and ``tokens.json`` end up in the folder,
the same files say-so's own login writes.
"""

import lvgl as lv
from applibs.app import data as appdata
from applibs.app import keys
from applibs.app import wifi as net
from applibs.ui import look as ui

REDIRECT = "http://127.0.0.1:8080"
PORT = 8080
DIRECTIONS = "https://developer.spotify.com/dashboard"
CONFIG = "sayso.local.json"
TOKENS = "tokens.json"
STATE = "pydevices-spotify"

STEPS = (
    "1. Open developer.spotify.com/dashboard and create an app. Tick Web API.",
    "2. Give it the Redirect URI " + REDIRECT,
    "3. Copy its Client ID and Client secret below.",
)


# -- the files ----------------------------------------------------------------


def has_config(folder):
    from sayso import auth as sa

    return sa.config_available(folder + "/" + CONFIG)


def has_tokens(folder):
    from sayso import auth as sa

    return bool(sa.TokenCache(folder + "/" + TOKENS).load().get("refresh_token"))


def save_config(folder, client_id, client_secret):
    """Write the app's credentials as say-so reads them, keeping anything else
    already in the file. A new ID or secret drops the old tokens, which
    belonged to the old app."""
    from sayso import auth as sa

    path = folder + "/" + CONFIG
    client_id, client_secret = client_id.strip(), client_secret.strip()
    if not client_id or not client_secret:
        raise ValueError("Enter both the client ID and the client secret")
    try:
        conf = sa.load_config(path)
    except sa.SpotifyConfigError:
        conf = {}
    if conf.get("client_id") != client_id or conf.get("client_secret") != client_secret:
        try:
            import os

            os.remove(folder + "/" + TOKENS)
        except OSError:
            pass
    conf["client_id"] = client_id
    conf["client_secret"] = client_secret
    conf.setdefault("redirect_uri", REDIRECT)
    sa.save_config(conf, path)


def new_auth(folder):
    """say-so's authorization-code login (with PKCE) from the saved
    credentials, ready to hand Spotify's login page and take its answer."""
    from sayso import auth as sa

    conf = sa.load_config(folder + "/" + CONFIG)
    client_id, client_secret = sa.credentials_from_config(conf)
    return sa.AuthorizationCodeAuth(
        client_id,
        client_secret,
        sa.redirect_uri_from_config(conf),
        scope=sa.scopes_from_config(conf),
        code_verifier=sa.generate_code_verifier(),
        token_cache=sa.TokenCache(folder + "/" + TOKENS),
    )


def finish(auth, text):
    """Exchange what the browser came back with, *text*: the address Spotify
    redirected to, or the bare code. Saves the tokens."""
    text = text.strip()
    if "code=" in text or "error=" in text:
        return auth.exchange_callback_url(text, expected_state=STATE)
    if not text:
        raise ValueError("Paste the address the browser ended on")
    return auth.exchange_code(text)


# -- the page the board serves ------------------------------------------------

_PAGE = (
    "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
    "<title>Spotify sign-in</title><body style='font:18px sans-serif;margin:1em;max-width:30em'>"
)


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


def start_page(url):
    """The page a phone opens: the login link, then where to paste what it lands on."""
    return (
        _PAGE + "<h2>Sign in to Spotify</h2><p><b>1.</b> <a href=\"" + _escape(url) + "\">Log in to Spotify</a>"
        " and allow access.<p><b>2.</b> The next page won't load, and that's expected. Copy the address "
        "from your browser's address bar (it starts with http://127.0.0.1) and paste it here:"
        "<form method=post action=/paste><textarea name=url rows=5 style='width:100%'></textarea>"
        "<p><button style='font-size:18px'>Finish</button></form>"
    )


def done_page(ok, text=""):
    return _PAGE + ("<h2>Signed in</h2><p>You can close this page." if ok else "<h2>Not signed in</h2><p>" + _escape(text))


class Catcher:
    """A tiny web server polled from a timer: no thread, and it never
    blocks. Hands every sign-in answer it is given (the redirect, or an
    address pasted into its page) to ``on_answer(text)``."""

    def __init__(self, login_url, on_answer, port=PORT, host=None):
        import socket

        self.login_url = login_url
        self.on_answer = on_answer
        s = self.sock = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # A computer's redirect comes from its own browser; a board's page is for a phone.
        where = (host or ("127.0.0.1" if appdata.desktop() else "0.0.0.0"), port)
        for tries in range(3):
            try:
                s.bind(where)
                break
            except OSError as e:
                if e.errno == 4 and tries < 2:  # EINTR: a signal landed mid-call
                    continue
                s.close()
                raise OSError("the sign-in page can't open on port %d, maybe another program uses it (%s)" % (port, e))
        s.listen(2)
        s.setblocking(False)

    def close(self):
        s, self.sock = self.sock, None
        if s is not None:
            s.close()

    def poll(self):
        if self.sock is None:
            return
        try:
            conn = self.sock.accept()[0]
        except OSError:
            return  # nobody is calling
        try:
            conn.settimeout(2)
            self._serve(conn)
        except OSError as e:
            print("spotify: setup page:", e)
        finally:
            conn.close()

    def _serve(self, conn):
        raw = b""
        while b"\r\n\r\n" not in raw and len(raw) < 8192:
            chunk = conn.recv(1024)
            if not chunk:
                break
            raw += chunk
        head, _, body = raw.partition(b"\r\n\r\n")
        lines = head.decode().split("\r\n")
        method, _, rest = lines[0].partition(" ")
        path = rest.partition(" ")[0]
        size = 0
        for ln in lines[1:]:
            if ln.lower().startswith("content-length:"):
                size = min(int(ln.split(":")[1]), 8192)
        while len(body) < size:
            chunk = conn.recv(1024)
            if not chunk:
                break
            body += chunk
        status, page = "200 OK", None
        if method == "POST" and path == "/paste":
            from sayso import auth as sa

            text = sa.parse_callback_url(body.decode()).get("url", "")
            self.on_answer(text)
            page = done_page(True)
        elif "code=" in path or "error=" in path:
            self.on_answer(path)
            page = done_page(True)
        elif path.startswith("/start"):
            page = start_page(self.login_url)
        else:
            status, page = "404 Not Found", "Nothing here"
        data = page.encode()
        conn.send(("HTTP/1.0 %s\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\n"
                   "Connection: close\r\n\r\n" % (status, len(data))).encode() + data)


# -- the screen ---------------------------------------------------------------


def _qr(parent, text, side):
    """A code for *text* in *parent*, or None where LVGL has none."""
    if getattr(lv, "qrcode", None) is None:
        return None
    border = max(2, side // 16)
    qr = lv.qrcode(parent)
    qr.set_size(side - 2 * border)
    qr.set_dark_color(lv.color_hex(0x000000))
    qr.set_light_color(lv.color_hex(0xFFFFFF))
    qr.set_style_border_color(lv.color_hex(0xFFFFFF), 0)
    qr.set_style_border_width(border, 0)
    data = text.encode()
    qr.update(data, len(data))
    return qr


class Setup:
    """The setup screen over the app. *run(work, done)* runs *work* off the
    screen's thread and calls ``done(value, error)``; *on_done()* is called
    once the account is signed in."""

    def __init__(self, scope, folder, run, on_done):
        self.scope = scope
        self.folder = folder
        self.run = run
        self.on_done = on_done
        self.catcher = None
        self.auth = None
        self.col = None
        self.timer = None
        self.busy = False
        self.port = PORT
        self.kb_up = False
        scope.on_close(self.close)
        self.fitter = scope.every(150, self._fit)
        if has_config(folder):
            self.login()
        else:
            self.creds()

    # -- pieces

    def _fresh(self):
        keys.hide()
        if self.col is not None:
            self.col.delete()
        self.col = ui.column(self.scope, scroll=True)
        self.col.set_style_bg_color(ui.BG, 0)
        self.col.set_style_bg_opa(lv.OPA.COVER, 0)
        return self.col

    def _text(self, col, text, color=None):
        small = ui.compact(self.scope)
        return ui.line(col, text, ui.small if small else ui.font, color)

    # -- the credentials

    def creds(self, note=""):
        col = self._fresh()
        small = ui.compact(self.scope)
        ui.line(col, "Set up Spotify", ui.font if small else ui.big, ui.WHITE)
        for step in STEPS:
            self._text(col, step, ui.MUTED)
        if not appdata.desktop():
            _qr(col, DIRECTIONS, 120 if small else 150)
        fields = []
        for name in ("Client ID", "Client secret"):
            ui.line(col, name, ui.small, ui.MUTED)
            f = lv.textarea(col)
            f.set_one_line(True)
            f.set_width(lv.pct(100))
            f.set_max_length(128)
            keys.attach(f)
            fields.append(f)
        said = self._text(col, note, ui.BAD)

        def save():
            try:
                save_config(self.folder, fields[0].get_text(), fields[1].get_text())
            except (ValueError, OSError) as e:
                said.set_text(str(e))
                return
            self.login()

        ui.button(col, "Save and sign in", save, color=ui.ACCENT)
        fields[1].add_event_cb(lambda e: save(), lv.EVENT.READY, None)

    def _fit(self, t):
        # The on-screen keyboard covers the lower part of the screen: while it
        # is up the page shrinks to what is left above it, with the field
        # being typed in scrolled into view.
        col = self.col
        up = keys.is_shown()
        if col is None or up == self.kb_up:
            return
        self.kb_up = up
        if not up:
            col.set_height(self.scope.size[1])
            return
        area = lv.area_t()
        col.get_coords(area)
        shown = lv.display_get_default().get_vertical_resolution() * (100 - keys.KEYBOARD_PCT) // 100
        col.set_height(min(self.scope.size[1], shown - area.y1 - 4))
        col.update_layout()
        field = keys._kb.get("field")
        if field is not None:
            field.scroll_to_view(False)

    # -- the login

    def login(self, note=""):
        self.close_server()
        col = self._fresh()
        small = ui.compact(self.scope)
        ui.line(col, "Sign in to Spotify", ui.font if small else ui.big, ui.WHITE)
        try:
            self.auth = new_auth(self.folder)
            url = self.auth.authorize_url(state=STATE, show_dialog=True)
            from sayso import auth as sa

            self.port = sa.redirect_uri_host_port(self.auth.redirect_uri)[1]
            self.catcher = Catcher(url, self.answer, self.port)
        except Exception as e:
            self.creds("Can't start the sign-in: %s" % (e,))
            return
        if appdata.desktop():
            self._text(col, "Your browser opened on Spotify's login. Allow access there, and this screen carries on.", ui.MUTED)
            self._text(col, "If it didn't, open http://127.0.0.1:%d/start" % self.port, ui.MUTED)
            try:
                import webbrowser

                webbrowser.open(url)
            except Exception as e:
                print("spotify: browser:", e)
        else:
            page = "http://%s:%d/start" % (net.ip() or "?", self.port)
            self._text(col, "On your phone, scan this, log in to Spotify, then paste the address it ends on into the page.", ui.MUTED)
            _qr(col, page, 150 if small else 190)
            self._text(col, page, ui.MUTED)
        self.said = self._text(col, note, ui.BAD)
        ui.button(col, "Change the app's ID", self.creds, color=ui.KEY)
        self.timer = self.scope.every(200, lambda t: self.catcher.poll() if self.catcher else None)

    def answer(self, text):
        if self.busy or self.auth is None:
            return
        self.busy = True
        auth = self.auth
        self.said.set_text("Signing in...")
        self.said.set_style_text_color(ui.MUTED, 0)

        def done(value, error):
            self.busy = False
            if error is None:
                self.close_server()
                if self.col is not None:
                    keys.hide()
                    self.col.delete()
                    self.col = None
                self.on_done()
            else:
                self.said.set_text("Spotify said no: %s" % (str(error)[:120],))
                self.said.set_style_text_color(ui.BAD, 0)

        self.run(lambda: finish(auth, text), done)

    def close_server(self):
        c, self.catcher = self.catcher, None
        if c is not None:
            c.close()
        t, self.timer = self.timer, None
        if t is not None:
            t.deinit()

    def close(self):
        self.close_server()
        f, self.fitter = self.fitter, None
        if f is not None:
            f.deinit()
