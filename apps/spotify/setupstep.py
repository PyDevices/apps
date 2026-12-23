# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Set up Spotify through the device's screen and Setup page."""

from applibs import setup as _setup
from applibs.app import data as _data, host as _host
from sayso import auth as _auth

from . import setup as _signin

# Discovery can replace the Step while a user is signing in. Keep the verifier
# and state for the link they opened for as long as its credentials match.
_login = {}


def step():
    """Describe Spotify's credential and phone sign-in stages."""
    def folder():
        return _data.join(_data.root(), "spotify")

    def done():
        path = folder()
        return _signin.has_config(path) and _signin.has_tokens(path)

    def login(path):
        config = _auth.load_config(path + "/" + _signin.CONFIG)
        attempt = _login.get(path)
        if attempt is None or attempt[0] != config:
            auth = _signin.new_auth(path)
            state = _auth.generate_code_verifier()
            attempt = _login[path] = (config, auth, state, auth.authorize_url(state=state, show_dialog=True))
        return attempt

    def fields():
        path = folder()
        if not _signin.has_config(path):
            _login.pop(path, None)
            return [
                _setup.Field("dashboard", "Create a Spotify app", "status", _signin.DIRECTIONS),
                _setup.Field("redirect", "", "status",
                             "Choose Web API and set the Redirect URI to " + _signin.REDIRECT),
                _setup.Field("client_id", "Client ID"),
                _setup.Field("client_secret", "Client secret", "password"),
            ]
        if _signin.has_tokens(path):
            _login.pop(path, None)
            return []
        return [
            _setup.Field("login", "Log in to Spotify", "status", login(path)[3]),
            _setup.Field("address", "Paste the address from your browser after Spotify redirects you", web_only=True),
        ]

    def apply(values):
        path = folder()
        if not _signin.has_config(path):
            _signin.save_config(_data.app_dir("spotify"), values.get("client_id", ""), values.get("client_secret", ""))
            _login.pop(path, None)
            return _setup.Result(message="Spotify app credentials saved")
        if _signin.has_tokens(path):
            return _setup.Result(message="Signed in to Spotify")
        address = values.get("address", "").strip()
        if not address:
            return _setup.Result(False, "Paste the address Spotify sent you to")
        _, auth, state, _ = login(path)

        def finish():
            try:
                auth.exchange_callback_url(address, expected_state=state)
            except _auth.SpotifyAuthError:
                return _setup.Result(False, "Spotify sign-in failed. Open the login link and try again.")
            if not done():
                return _setup.Result(False, "Spotify did not save a sign-in. Try again.")
            _login.pop(path, None)
            return _setup.Result(message="Signed in to Spotify")

        return _setup.Result(message="Signing in to Spotify...", wait=True, then=finish)

    return _setup.Step("spotify", "Spotify", fields=fields, apply=apply, done=done,
                       available=lambda: _host() != "browser")
