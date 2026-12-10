# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The assistant servers this device knows, one list for every app that talks to one.

The servers are in ``assistants.json`` in the data root (``/data`` on a
board), and each one shows in the picker under Assistant, whether or not
an app that uses one has ever run. Choose one there, and every app that
asks for an assistant talks to it::

    {
      "servers": [
        {"name": "Desk box", "base_url": "http://192.168.1.20:5000/v1",
         "key_file": "/lite-assistant.key", "chat_model": "gemma-4-E2B-it",
         "stt_model": "moonshine", "tts_model": "kokoro", "voice": "am_puck"}
      ]
    }

Each server has a ``name`` and a ``base_url``, the address an
OpenAI-compatible server's ``/chat/completions`` is under, and any of
``key_file``, ``chat_model``, ``stt_model``, ``tts_model``, ``voice`` and
``speech_rate``. The API key stays in the file ``key_file`` names, never in
this one. An app asks for the chosen server with `chosen`, naming what it
needs::

    from applibs.app import assistants

    server = assistants.chosen(needs=("chat_model",))

The first time the file is missing, the server settings Huey and Backline
kept in their own ``settings.json`` are written into it, with a line
saying so. After that, those apps read their server from here.
"""

import json

from . import connections, data

try:
    import endpointkit
except ImportError:
    endpointkit = None

#: The file in the data root that holds the servers.
FILE = "assistants.json"
#: The provider's name: the first half of each server's endpoint id.
NAME = "assistants"
#: What a server may give besides its ``name``, in the order the file is written, and of what type.
FIELDS = (
    ("base_url", str), ("key_file", str), ("chat_model", str), ("stt_model", str),
    ("tts_model", str), ("voice", str), ("speech_rate", int),
)  # fmt: skip
_TYPES = dict(FIELDS)


class AssistantError(ValueError):
    """No assistant server is chosen, the chosen one lacks what's needed, or the file is wrong; says which."""


def path(root=None):
    """Where the servers are kept: ``assistants.json`` in *root*, the data root when None."""
    return data.join(root if root is not None else data.root(), FILE)


def _read_json(where):
    """The JSON in the file at *where*, or None when there's no such file.

    Raises:
        ValueError: The file is there but isn't JSON.
    """
    try:
        with open(where) as f:
            text = f.read()
    except OSError:
        return None
    try:
        return json.loads(text)
    except ValueError:
        raise ValueError("%s isn't JSON" % where)


def check(given, where):
    """The servers in *given*, the file's JSON, held to the shape the module docstring shows.

    Raises:
        AssistantError: Something in it isn't a server, naming what and where.
    """
    if not isinstance(given, dict) or not isinstance(given.get("servers"), list):
        raise AssistantError('%s should be a JSON object with a "servers" list' % where)
    for name in given:
        if name != "servers":
            raise AssistantError("%s has no setting %r" % (where, name))
    names = []
    for server in given["servers"]:
        if not isinstance(server, dict) or not isinstance(server.get("name"), str) or not server["name"]:
            raise AssistantError("%s: each server should be an object with a name" % where)
        label = server["name"]
        if label in names:
            raise AssistantError("%s: two servers are named %r" % (where, label))
        names.append(label)
        for field in server:
            if field == "name":
                continue
            if field in ("key", "api_key"):
                raise AssistantError("%s: server %r gives its key; put the key in a file of its own, named by key_file"
                                     % (where, label))
            if field not in _TYPES:
                raise AssistantError("%s: server %r has no setting %r" % (where, label, field))
            if not isinstance(server[field], _TYPES[field]):
                raise AssistantError("%s: server %r: %r should be %s"
                                     % (where, label, field, "a number" if _TYPES[field] is int else "text"))
        if not server.get("base_url"):
            raise AssistantError("%s: server %r needs a base_url" % (where, label))
    return given["servers"]


def load(root=None):
    """The servers in ``assistants.json``, as a list of dicts.

    When the file is missing it is made first, from Huey's and Backline's
    old server settings (`migrate`).

    Raises:
        AssistantError: The file isn't JSON, or isn't the shape the module docstring shows.
    """
    where = path(root)
    try:
        given = _read_json(where)
    except ValueError as e:
        raise AssistantError(str(e))
    if given is None:
        return migrate(root)
    return check(given, where)


def write(servers, root=None):
    """Write *servers* to ``assistants.json``, one server to a line so a person can edit it."""
    lines = []
    for server in servers:
        parts = ['"name": ' + json.dumps(server["name"])]
        for field, _kind in FIELDS:
            if field in server:
                parts.append(json.dumps(field) + ": " + json.dumps(server[field]))
        lines.append("    {" + ", ".join(parts) + "}")
    text = '{\n  "servers": [\n' + ",\n".join(lines) + ("\n" if lines else "") + "  ]\n}\n"
    with open(path(root), "w") as f:
        f.write(text)


# -- the endpoints ---------------------------------------------------------------------------


def _slug(name):
    out = ""
    for ch in name.lower():
        out += ch if ("a" <= ch <= "z" or "0" <= ch <= "9") else "-"
    return out.strip("-") or "server"


def _locals(names, taken=None):
    """A local id for each of *names*, made from it, and never one in *taken* or given before."""
    taken = list(taken or ())
    out = []
    for name in names:
        local = _slug(name)
        n = 2
        while local in taken:
            local = "%s-%d" % (_slug(name), n)
            n += 1
        taken.append(local)
        out.append(local)
    return out


def entries(servers):
    """``(local_id, label, caps)`` for each of *servers*: the endpoints the provider lists."""
    out = []
    ids = _locals([s["name"] for s in servers])
    for local, server in zip(ids, servers):
        caps = {}
        for field, _kind in FIELDS:
            if field in server:
                caps[field] = server[field]
        out.append((local, server["name"], caps))
    return out


if endpointkit is not None:

    class Servers(endpointkit.Provider):
        """The servers in ``assistants.json``, as endpoints of ``assistant``; scanning reads the file again.

        Args:
            root (str or None): The data root the file is in; the device's when None.
        """

        kind = "assistant"
        name = NAME

        def __init__(self, root=None):
            endpointkit.Provider.__init__(self)
            self.root = root
            #: Why the file couldn't be read at the last scan, or None.
            self.trouble = None

        def scan(self):
            try:
                servers = load(self.root)
                self.trouble = None
            except AssistantError as e:
                self.trouble = str(e)
            except OSError as e:  # a data root that can't be written: the file can't be made
                self.trouble = "%s can't be made: %s" % (path(self.root), e)
            else:
                return [self.endpoint(i, label, caps=caps) for i, label, caps in entries(servers)]
            print("applibs.app.assistants:", self.trouble)
            return []


def _ours(registry):
    for p in registry.providers("assistant"):
        if p.name == NAME:
            return p
    return None


def register(registry=None, root=None):
    """List the servers in *registry* (endpointkit's own when None) under ``assistant``; once.

    Returns:
        The provider, or None without endpointkit.
    """
    if endpointkit is None:
        return None
    reg = registry if registry is not None else endpointkit.registry
    mine = _ours(reg)
    if mine is not None:
        return mine
    if "assistant" not in endpointkit.KINDS:
        # an endpointkit from before the kind was built in
        endpointkit.add_kind("assistant", endpointkit.ONE)
    return reg.register(Servers(root))


def chosen(needs=(), registry=None, root=None):
    """The assistant server chosen in the picker, as a dict: its ``name``, ``base_url`` and whatever else it gives.

    The servers are read again first, so an edit to the file counts. A
    server another provider lists under ``assistant`` counts as well.

    Args:
        needs (tuple): What the app can't work without besides ``base_url``:
            ``("chat_model",)``, or ``("stt_model", "chat_model", "tts_model")``.
        registry: The endpointkit registry; the device's when None.
        root (str or None): The data root ``assistants.json`` is in, when
            this call is the first to list the servers; the device's when None.

    Raises:
        AssistantError: endpointkit isn't installed, the file is wrong, no
            server is chosen, the chosen one isn't listed, or it lacks one of
            *needs*; the message says which and where to fix it.
    """
    if endpointkit is None:
        raise AssistantError("choosing an assistant server needs endpointkit, which isn't installed here")
    reg = registry if registry is not None else endpointkit.registry
    mine = register(reg, root)
    reg.refresh("assistant")
    where = path(mine.root)
    if mine.trouble:
        raise AssistantError(mine.trouble)
    found = reg.selected("assistant")
    if not found:
        ids = reg.selection("assistant")
        if ids:
            raise AssistantError("the chosen assistant server (%s) isn't listed any more: choose another under "
                                 "Assistant in Connections, or add it to %s" % (ids[0], where))
        if not reg.endpoints("assistant"):
            raise AssistantError("no assistant servers: add one to %s, then choose it under Assistant in Connections"
                                 % where)
        raise AssistantError("no assistant server is chosen: choose one under Assistant in Connections")
    ep = found[0]
    server = dict(ep.caps)
    server["name"] = ep.label
    missing = [n for n in ("base_url",) + tuple(needs) if not server.get(n)]
    if missing:
        raise AssistantError("the assistant server %r has no %s: add it in %s"
                             % (ep.label, " or ".join(missing), where if ep.provider is mine else ep.provider.name))
    return server


# -- moving the apps' old settings ----------------------------------------------------------

#: What Huey's settings meant when they didn't say, before the servers moved here.
HUEY_WAS = {
    "base_url": "", "key_file": "/lite-assistant.key", "stt_model": "moonshine", "chat_model": "gemma-4-E2B-it",
    "tts_model": "kokoro", "voice": "am_puck", "speech_rate": 24000,
}
#: What Backline's settings meant when they didn't say.
BACKLINE_WAS = {"base_url": "", "key_file": "/lite-assistant.key", "chat_model": "gemma-4-E2B-it"}


def _host(base_url):
    """The host of *base_url*: "api.deepinfra.com", "192.168.1.20:5000"."""
    return base_url.split("://", 1)[-1].split("/", 1)[0]


def _old(root, app):
    """The JSON object in *app*'s ``settings.json`` under *root*, or None when there's none to read."""
    where = data.join(root, app, "settings.json")
    try:
        given = _read_json(where)
    except ValueError:
        print("applibs.app.assistants: %s isn't JSON; no server is taken from it" % where)
        return None
    return given if isinstance(given, dict) else None


def _server(name, was, given, fields):
    """A server called *name*: each of *fields* from *given*, else from *was*."""
    out = {"name": name}
    for k in fields:
        v = given.get(k, was.get(k))
        if v is not None and isinstance(v, _TYPES[k]):
            out[k] = v
    return out


def _named(servers, name):
    """*name*, or "name (2)" and on when one of *servers* has it."""
    taken = [s["name"] for s in servers]
    out, n = name, 2
    while out in taken:
        out = "%s (%d)" % (name, n)
        n += 1
    return out


def migrate(root=None):
    """Make ``assistants.json`` from Huey's and Backline's old server settings, once; returns the servers.

    Huey's server and each in his ``servers`` list come over as they were,
    and Backline's when it isn't one of those already. When Backline used
    another model on the same server, that model becomes Backline's own
    ``model``. A choice of one of Huey's servers in the picker moves to the
    same server here, and with no choice made the first server moved is
    chosen. Each step prints a line. The file is written even when there was
    nothing to move, so it happens once.
    """
    root = root if root is not None else data.root()
    every = [f for f, _k in FIELDS]
    servers = []
    renamed = {}  # an id Huey's own provider gave -> the name its server has here
    huey = _old(root, "huey")
    if huey and huey.get("base_url"):
        top = _server(_host(huey["base_url"]), HUEY_WAS, huey, every)
        servers.append(top)
        renamed["huey:settings"] = top["name"]
    if huey and isinstance(huey.get("servers"), list):
        listed = [s for s in huey["servers"] if isinstance(s, dict) and isinstance(s.get("name"), str) and s["name"]]
        merged = dict(HUEY_WAS)
        merged.update({k: v for k, v in huey.items() if k in _TYPES})
        for local, given in zip(_locals([s["name"] for s in listed], ["settings"]), listed):
            server = _server(_named(servers, given["name"]), merged, given, every)
            if server.get("base_url"):
                servers.append(server)
                renamed["huey:" + local] = server["name"]
    moved = ["Huey's " + s["name"] for s in servers]
    backline = _old(root, "backline")
    if backline and backline.get("base_url"):
        server = _server(_host(backline["base_url"]), BACKLINE_WAS, backline, ("base_url", "key_file", "chat_model"))
        same = None
        for s in servers:
            if s["base_url"] == server["base_url"] and s.get("key_file", "") == server.get("key_file", ""):
                same = s
                break
        if same is None:
            server["name"] = _named(servers, server["name"])
            servers.append(server)
            moved.append("Backline's " + server["name"])
        elif same.get("chat_model") != server.get("chat_model"):
            _keep_model(root, backline, server["chat_model"])
    data.makedirs(root)
    write(servers, root)
    if moved:
        print("applibs.app.assistants: moved %s into %s; the apps' own server settings are no longer read"
              % (", ".join(moved), path(root)))
    else:
        print("applibs.app.assistants: made %s with no servers; add yours there" % path(root))
    _move_choice(root, servers, renamed)
    return servers


def _keep_model(root, backline, model):
    """Backline asked the same server for another model: keep it as Backline's own ``model``."""
    if backline.get("model"):
        return  # one is set already
    backline = dict(backline)
    backline["model"] = model
    where = data.join(root, "backline", "settings.json")
    try:
        with open(where, "w") as f:
            json.dump(backline, f)
    except OSError as e:
        print("applibs.app.assistants: Backline's model %s can't be kept in %s: %s" % (model, where, e))
        return
    print("applibs.app.assistants: Backline keeps asking for %s, as model in %s" % (model, where))


def _move_choice(root, servers, renamed):
    """Point the device's kept choice of assistant (`applibs.app.connections.remember_in_data`) at the moved servers."""
    if not servers:
        return
    where = data.join(root, connections.DATA_FILE)
    try:
        kept = _read_json(where)
    except ValueError:
        return  # connections says so when it reads it
    if not isinstance(kept, dict):
        kept = {}
    ids = {}
    for local, label, _caps in entries(servers):
        ids[label] = NAME + ":" + local
    was = kept.get("assistant") or []
    now = [ids[renamed[i]] for i in was if i in renamed]
    if not now and [i for i in was if not i.startswith("huey:")]:
        return  # a server another provider lists stays chosen
    if not now:
        now = [ids[servers[0]["name"]]]
    kept["assistant"] = now
    try:
        with open(where, "w") as f:
            json.dump(kept, f)
    except OSError as e:
        print("applibs.app.assistants: the choice of assistant can't be kept: %s" % e)
        return
    for label in ids:
        if ids[label] == now[0]:
            print("applibs.app.assistants: %s is the chosen assistant" % label)
