# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Serve setup steps at /setup on the board's shared web server."""

import boarddev as _board
import json as _json
import os as _os
from binascii import hexlify as _hexlify

from applibs.app import host as _host
from applibs.app import settings as _settings
from multimer import after as _after, hold as _hold
from multimer import every as _every, ticks_diff as _ticks_diff, ticks_ms as _ticks_ms

from applibs import setup as _setup

__all__ = ("OPEN_S", "arm_open_window", "serve", "stop", "url")
OPEN_S = 15 * 60
_PATH = "/setup"
_HEADERS = {"Cache-Control": "no-store"}
_route = None
_token = None
_messages = {}
_open = None  # None before boot, then open or latched shut for this run.

_PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Setup</title><style>
body{font:1rem system-ui;max-width:38rem;margin:1rem auto;padding:0 1rem}
details{border-bottom:1px solid;padding:.75rem 0}summary{cursor:pointer}
label{display:block;margin:.5rem 0}input,button{font:inherit;max-width:100%}
</style><h1>Setup</h1>"""
_POLL = """<script>
setInterval(async () => {
  const reply = await fetch('/setup/state');
  if (!reply.ok) return;
  for (const step of await reply.json()) {
    const section = document.getElementById(step.id);
    if (!section) continue;
    section.querySelector('small').textContent = step.status;
    section.querySelector('p').textContent = step.message;
  }
}, 2000);
</script>"""


def _owned(server):
    return server is not None and _route in server.routes


def serve(port=None):
    """Start serving setup on the shared server, optionally on a given port."""
    import boardweb

    global _route, _token
    # Load the assistant store before any request can arrive. A MicroPython
    # board answers a request from the socket's callback, which can fire
    # while another task is part-way through importing the store, and the
    # page would see a module that has no `load` yet.
    try:
        from applibs.app import assistants  # noqa: F401
    except Exception:
        pass  # The Assistant step reports it on its own page; Wi-Fi setup must still serve.
    if _host() not in ("board", "circuitpython"):
        arm_open_window()  # An explicitly started desktop server has its own window.
    server = boardweb.start(port)
    if not _owned(server):
        if _token is None:
            _token = _hexlify(_os.urandom(16)).decode()
        _route = server.add(_PATH, _request, "Setup")


def stop():
    """Remove the route registered by `serve`."""
    global _route
    if _route is not None:
        _route.remove()
        _route = None


def url():
    """Return the setup page's URL, or None while it is stopped."""
    import boardweb

    if _owned(boardweb.server()):
        return _route.url
    return None


def _password():
    password = _board.env_get("OMNIPYTHON_REMOTE_PASSWORD")
    if password:
        return password
    try:
        import webrepl_cfg
    except ImportError as exc:
        missing = getattr(exc, "name", None)
        if missing == "webrepl_cfg" or str(exc) == "no module named 'webrepl_cfg'":
            return None
        raise
    return webrepl_cfg.PASS


def _close_open_window(_timer):
    global _open
    _open = False


def arm_open_window():
    """At boot, allow passwordless Setup for `OPEN_S` seconds, once per run."""
    global _open
    if _open is not None:
        return
    # Arming the timer stamps the start of the window. Requests only read the
    # latch, so even a complete tick cycle cannot make an expired window open.
    with _hold():
        _open = False
        _after(OPEN_S * 1000, _close_open_window)
        _open = not _password()


def _escape(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _field(field, step):
    name, label = _escape(field.id), _escape(field.label)
    if field.kind == "status":
        value = _escape(field.value or "")
        if value.startswith("https://"):
            return '<p><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></p>' % (value, label)
        return "<p>%s %s</p>" % (label, value)
    if field.kind == "saved":
        return "".join('<p><button name="_join" value="{0}">Join {0}</button> '
                       '<button name="_forget" value="{0}">Forget {0}</button></p>'.format(_escape(ssid))
                       for ssid in field.choices or ())
    if field.kind == "password":
        return '<label>%s <input type="password" name="%s">%s</label>' % (
            label, name, " Saved" if field.value else "")
    if field.kind == "checkbox":
        return '<label><input type="checkbox" name="%s" value="1"%s> %s</label>' % (
            name, " checked" if field.value else "", label)
    if not field.choices:
        return '<label>%s <input name="%s" value="%s"></label>' % (
            label, name, _escape(field.value or ""))
    list_id = _escape("choices-" + step + "-" + field.id)
    return ('<label>%s <input name="%s" value="%s" list="%s"></label><datalist id="%s">%s</datalist>'
            % (label, name, _escape(field.value or ""), list_id, list_id,
               "".join('<option value="%s">' % _escape(choice) for choice in field.choices)))


def _state(step):
    status = ("Working..." if step["busy"] else "Done" if step["done"] else
              "Skipped" if step["skipped"] else "")
    return {"id": step["id"], "status": status, "message": _messages.get(step["id"], "")}


def _section(step):
    state = _state(step)
    id = _escape(step["id"])
    fields = "".join(_field(field, step["id"]) for field in step["fields"] if field.kind != "saved")
    saved = "".join(_field(field, step["id"]) for field in step["fields"] if field.kind == "saved")
    actions = ('<button>Join</button> <button name="_scan" value="1">Rescan</button>'
               if id == "wifi" else "<button>Save</button>")
    return ('<details id="%s"%s><summary>%s <small>%s</small></summary><p role="status">%s</p>'
            '<form method="post" action="/setup/"><input type="hidden" name="_token" value="%s">'
            '<input type="hidden" name="_step" value="%s">%s%s '
            '<button name="_skip" value="1">Skip</button>%s</form></details>'
            % (id, "" if step["done"] or step["skipped"] else " open", _escape(step["title"]),
               state["status"], _escape(state["message"]), _token, id, fields, actions, saved))


def _dismiss_offer_if_finished():
    if not _settings.get("setup_offer_dismissed", False) and not _setup.pending():
        _settings.put("setup_offer_dismissed", True)


def _save_result(step, result):
    _messages[step] = result.message
    if result.ok and not result.wait:
        _dismiss_offer_if_finished()


def _reply_then(req, step, finish):
    from boardweb import response, TIMEOUT_MS

    conn = req.take()
    conn.send(response(303, type=None, headers={"Location": "/setup/", "Cache-Control": "no-store"}))
    started = _ticks_ms()

    def complete(timer):
        if conn.flush() and conn.out and _ticks_diff(_ticks_ms(), started) < TIMEOUT_MS:
            return
        timer.deinit()
        conn.close()
        _save_result(step, finish())

    _every(20, complete)


def _request(req):
    password = _password()
    if not req.authorize(password, allow_open=_open is True):
        return
    if req.method == "POST" and req.subpath == "/":
        values = req.form() if req.body else {}
        if values.pop("_token", None) != _token:
            req.reply("Open Setup again before submitting.", status=403, headers=_HEADERS)
            return
        id = values.pop("_step", "")
        found = [step for step in _setup.snapshot() if step["id"] == id]
        step = found[0] if found else None
        if step is None:
            req.reply("This step is unavailable.", status=404, headers=_HEADERS)
            return
        if values.pop("_skip", None):
            _setup.skip(id)
            _messages.pop(id, None)
            _dismiss_offer_if_finished()
        else:
            for field in step["fields"]:
                if field.kind == "checkbox":
                    values[field.id] = values.get(field.id) == "1"
            if id == "wifi":
                join = values.pop("_join", None)
                forget = values.pop("_forget", None)
                if forget is not None:
                    values.update(action="forget", ssid=forget)
                elif join is not None:
                    values.update(ssid=join, password="", hidden=False)
                elif values.pop("_scan", None):
                    values["action"] = "scan"
            result = _setup.submit(id, values)
            _save_result(id, result)
            if result.wait:
                _reply_then(req, id, result.then)
                return
        req.redirect(_PATH + "/")
    elif req.method == "GET":
        steps = _setup.snapshot()
        if req.subpath == "/state":
            req.reply(_json.dumps([_state(step) for step in steps]),
                      type="application/json", headers=_HEADERS)
            return
        if req.subpath != "/":
            steps = [step for step in steps if req.subpath.rstrip("/") == "/" + step["id"]]
            if not steps:
                req.reply("This step is unavailable.", status=404, headers=_HEADERS)
                return
        req.reply(_PAGE + "".join(_section(step) for step in steps) + _POLL, headers=_HEADERS)
    else:
        req.reply(status=405, headers=_HEADERS)
