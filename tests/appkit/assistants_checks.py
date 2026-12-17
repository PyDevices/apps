# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""`applibs.app.assistants`: the device's list of assistant servers, the picker's view of it, and the move from the apps' own settings.

    python assistants_checks.py          # from tests/appkit, with the harness's paths

Each part works in its own folder under ``$APPKIT_TEST_DIR`` as the data
root (a fresh temporary folder, removed at the end, when that isn't set),
with a registry of its own. Exit status 0 when every check passes.
``ASSISTANTS_PLANT`` breaks it one known way first, and a check must then
fail; test_assistants.py runs each plant.
"""

import json
import os
import sys


def _up(path):
    return path.rsplit("/", 1)[0] if "/" in path else "."


def _join(*parts):
    return "/".join(parts)


_HERE = _up(__file__)
_TESTS = _up(_HERE)
_ROOT = _up(_TESTS)
sys.path.insert(0, _HERE)
import _omnilib  # noqa: E402

_LIB = _omnilib.find(_ROOT)
_OMNI = _up(_LIB)
# lib first: tests/appkit would hide the real applibs.app.
sys.path[:0] = [_join(_ROOT, "lib"), _join(_OMNI, "packages", "endpointkit"), _LIB]

import endpointkit  # noqa: E402
from applibs.app import assistants, connections, data  # noqa: E402

FAILS = []


def _rmtree(path):
    """Remove *path* and all under it: MicroPython has no shutil."""
    for entry in os.listdir(path):
        child = _join(path, entry)
        if os.stat(child)[0] & 0x4000:
            _rmtree(child)
        else:
            os.remove(child)
    os.rmdir(path)


def _scratch():
    """``($APPKIT_TEST_DIR, False)``, or a fresh temporary folder and True: the
    caller removes it. CPython has ``tempfile``; MicroPython makes its own in
    ``/tmp``."""
    explicit = os.getenv("APPKIT_TEST_DIR")
    if explicit:
        return explicit, False
    try:
        import tempfile
    except ImportError:
        import time

        path = "/tmp/assistants-checks-%d" % time.ticks_us()
        os.mkdir(path)
        return path, True
    return tempfile.mkdtemp(prefix="assistants-checks-"), True


TMP, _OWN_TMP = _scratch()


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL", what)


PLANT = os.getenv("ASSISTANTS_PLANT")
if PLANT == "no_check":
    assistants.check = lambda given, where: given["servers"]
elif PLANT == "first_when_none":
    _chosen = assistants.chosen

    def _first(needs=(), registry=None, root=None):
        try:
            return _chosen(needs, registry, root)
        except assistants.AssistantError:
            ep = registry.endpoints("assistant")[0]
            return dict(ep.caps, name=ep.label)

    assistants.chosen = _first
elif PLANT == "needs_ignored":
    _chosen = assistants.chosen
    assistants.chosen = lambda needs=(), registry=None, root=None: _chosen((), registry, root)
elif PLANT == "no_move":
    assistants.migrate = lambda root=None: []
elif PLANT == "move_every_time":
    assistants.load = lambda root=None: assistants.migrate(root)
elif PLANT == "choice_left_behind":
    assistants._move_choice = lambda root, servers, renamed: None
elif PLANT == "backline_model_lost":
    assistants._keep_model = lambda root, backline, model: None
elif PLANT == "not_on_boards":
    connections.BOARD_PROVIDERS = tuple(p for p in connections.BOARD_PROVIDERS if p[0] != "assistants")
elif PLANT == "not_in_browsers":
    connections.WEB_PROVIDERS = tuple(p for p in connections.WEB_PROVIDERS if p[0] != "assistants")
elif PLANT is not None:
    raise SystemExit("no such plant: %r" % PLANT)


def folder(name):
    """A fresh data root for one part of the checks."""
    root = _join(TMP, name)
    data.makedirs(root)
    return root


def put(root, rel, value):
    """Write *value* as JSON to *rel* under *root*, making its folder."""
    where = _join(root, rel)
    data.makedirs(_up(where))
    with open(where, "w") as f:
        f.write(value if isinstance(value, str) else json.dumps(value))


def got(root, rel):
    with open(_join(root, rel)) as f:
        return json.loads(f.read())


def refused(fn, *args, **kwargs):
    """The message *fn* raised `assistants.AssistantError` with, or None when it didn't."""
    try:
        fn(*args, **kwargs)
    except assistants.AssistantError as e:
        return str(e)
    return None


DESK = {"name": "Desk box", "base_url": "http://192.168.0.10:5000/v1", "key_file": "/lite-assistant.key",
        "chat_model": "gemma-4-E2B-it", "stt_model": "moonshine", "tts_model": "kokoro"}
CLOUD = {"name": "DeepInfra", "base_url": "https://api.deepinfra.com/v1/openai", "key_file": "/deepinfra.key",
         "chat_model": "big"}

# -- the file ----------------------------------------------------------------------------------

root = folder("file")
put(root, "assistants.json", {"servers": [DESK, CLOUD]})
check([s["name"] for s in assistants.load(root)] == ["Desk box", "DeepInfra"], "two servers load")
for bad, why in (
    ([DESK], "a list, not an object with servers"),
    ({"servers": [DESK], "colour": "red"}, "a setting the file doesn't have"),
    ({"servers": [{"base_url": "http://x/v1"}]}, "a server with no name"),
    ({"servers": [DESK, DESK]}, "two servers of one name"),
    ({"servers": [dict(DESK, colour="red")]}, "a setting servers don't have"),
    ({"servers": [dict(DESK, speech_rate="fast")]}, "a number given as text"),
    ({"servers": [dict(DESK, key="sk-secret")]}, "a key in the file itself"),
    ({"servers": [{"name": "Nowhere"}]}, "a server with no base_url"),
    ("{", "a file that isn't JSON"),
):
    put(root, "assistants.json", bad)
    said = refused(assistants.load, root)
    check(said is not None and "assistants.json" in said, "refused, naming the file: " + why)
put(root, "assistants.json", {"servers": [dict(DESK, key="sk-secret")]})
said = refused(assistants.load, root) or ""
check("key_file" in said and "sk-secret" not in said, "a key in the file says where keys go, and doesn't repeat it")

# What `write` makes, `load` reads back the same, one server to a line.
assistants.write([DESK, CLOUD], root)
check(assistants.load(root) == [DESK, CLOUD], "what is written reads back the same")
with open(assistants.path(root)) as f:
    lines = f.read().split("\n")
check(len([ln for ln in lines if '"name"' in ln]) == 2 and len(lines) == 7, "one server to a line: %r" % (lines,))

# -- the picker --------------------------------------------------------------------------------

reg = endpointkit.Registry()
assistants.register(reg, root)
check([(ep.id, ep.label) for ep in reg.endpoints("assistant")]
      == [("assistants:desk-box", "Desk box"), ("assistants:deepinfra", "DeepInfra")],
      "each server is an endpoint under assistant, by its name")
assistants.register(reg, root)
check(len(reg.providers("assistant")) == 1, "one provider however often it's registered")
for kind, providers in (("a computer", connections.HOST_PROVIDERS), ("a board", connections.BOARD_PROVIDERS),
                        ("a browser", connections.WEB_PROVIDERS)):
    check([n for n, _add in providers if n == "assistants"] == ["assistants"], "%s lists the servers" % kind)
data.set_root(root)
own = endpointkit.Registry()
connections._assistants(own)
check([ep.label for ep in own.endpoints("assistant")] == ["Desk box", "DeepInfra"],
      "registered with the device's providers, the servers in the data root are in the picker, with no app run")
data.set_root(None)

# -- the chosen server -------------------------------------------------------------------------

said = refused(assistants.chosen, ("chat_model",), reg, root)
check(said is not None and "chosen" in said and "Assistant" in said, "nothing chosen says where to choose: %r" % (said,))
reg.select("assistant", "assistants:deepinfra")
server = assistants.chosen(("chat_model",), reg, root)
check(server == dict(CLOUD), "the chosen server, as the file gives it: %r" % (server,))
said = refused(assistants.chosen, ("chat_model", "stt_model", "tts_model"), reg, root)
check(said is not None and "DeepInfra" in said and "stt_model" in said and "tts_model" in said
      and assistants.path(root) in said, "a server that lacks what's needed names it and the file: %r" % (said,))
put(root, "assistants.json", {"servers": [dict(CLOUD, stt_model="whisper", tts_model="voice")]})
check(assistants.chosen(("stt_model", "tts_model"), reg, root)["stt_model"] == "whisper",
      "an edit to the file counts at the next call")
put(root, "assistants.json", {"servers": [DESK]})
said = refused(assistants.chosen, (), reg, root)
check(said is not None and "assistants:deepinfra" in said and "isn't listed" in said,
      "a chosen server taken out of the file is said, not swapped: %r" % (said,))
put(root, "assistants.json", {"servers": [DESK, {"name": "Broken"}]})
said = refused(assistants.chosen, (), reg, root)
check(said is not None and "Broken" in said, "a file that went wrong is said when an app asks: %r" % (said,))
other = endpointkit.Provider("assistant", "other")
other.scan = lambda: [other.endpoint("x", "Other", caps={"base_url": "http://other/v1", "chat_model": "m"})]
put(root, "assistants.json", {"servers": [DESK]})
reg.register(other)
reg.select("assistant", "other:x")
check(assistants.chosen(("chat_model",), reg, root)["base_url"] == "http://other/v1",
      "a server another provider lists counts too")
empty = folder("empty")
put(empty, "assistants.json", {"servers": []})
said = refused(assistants.chosen, (), endpointkit.Registry(), empty)
check(said is not None and "add one" in said and assistants.path(empty) in said,
      "no servers at all says where to add one: %r" % (said,))

# -- moving the apps' old settings -------------------------------------------------------------

# Huey only: his server and his list come over as they were, and his choice moves with them.
root = folder("huey-only")
put(root, "huey/settings.json", {"base_url": "http://box:5000/v1", "voice": "am_echo", "volume": 40, "servers": [
    {"name": "DeepInfra", "base_url": "https://api.deepinfra.com/v1/openai", "key_file": "/deepinfra.key",
     "chat_model": "big"}]})
put(root, ".connections.json", {"assistant": ["huey:deepinfra"], "audio.out": ["audiodev:default"]})
reg = endpointkit.Registry()
assistants.register(reg, root)
servers = got(root, "assistants.json")["servers"]
check([s["name"] for s in servers] == ["box:5000", "DeepInfra"], "Huey's servers are written: %r" % (servers,))
check(servers and servers[0] == {"name": "box:5000", "base_url": "http://box:5000/v1", "key_file": "/lite-assistant.key",
                                 "chat_model": "gemma-4-E2B-it", "stt_model": "moonshine", "tts_model": "kokoro",
                                 "voice": "am_echo", "speech_rate": 24000},
      "his own server with what his settings meant when they didn't say: %r" % (servers[:1],))
check(len(servers) > 1 and servers[1]["chat_model"] == "big" and servers[1]["stt_model"] == "moonshine"
      and servers[1]["voice"] == "am_echo", "a listed server with his settings under its own")
check("volume" not in json.dumps(servers), "Huey's own settings stay his")
kept = got(root, ".connections.json")
check(kept.get("assistant") == ["assistants:deepinfra"] and kept.get("audio.out") == ["audiodev:default"],
      "the server Huey had chosen stays chosen, and the other choices are left alone: %r" % (kept,))
put(root, "huey/settings.json", {"base_url": "http://elsewhere/v1"})
assistants.load(root)
check([s["name"] for s in got(root, "assistants.json")["servers"]] == ["box:5000", "DeepInfra"],
      "it happens once: Huey's settings aren't read again")

# Backline only: its server comes over, and is chosen, since nothing was.
root = folder("backline-only")
put(root, "backline/settings.json", {"ble": "Backline", "base_url": "http://songs:8000/v1", "chat_model": "song"})
assistants.register(endpointkit.Registry(), root)
servers = got(root, "assistants.json")["servers"]
check(servers == [{"name": "songs:8000", "base_url": "http://songs:8000/v1", "key_file": "/lite-assistant.key",
                   "chat_model": "song"}], "Backline's server is written: %r" % (servers,))
kept = got(root, ".connections.json") if assistants._read_json(_join(root, ".connections.json")) else {}
check(kept.get("assistant") == ["assistants:songs-8000"], "with nothing chosen, the server moved is: %r" % (kept,))
check(got(root, "backline/settings.json") == {"ble": "Backline", "base_url": "http://songs:8000/v1",
                                              "chat_model": "song"}, "Backline's file is left as it was")

# Both, on one server with another model for Backline: one server, and Backline keeps its model.
root = folder("both")
put(root, "huey/settings.json", {"base_url": "http://box:5000/v1", "chat_model": "small"})
put(root, "backline/settings.json", {"base_url": "http://box:5000/v1", "chat_model": "bigger"})
assistants.register(endpointkit.Registry(), root)
servers = got(root, "assistants.json")["servers"]
check([s["name"] for s in servers] == ["box:5000"] and servers[0]["chat_model"] == "small",
      "the server both used is written once, as Huey had it: %r" % (servers,))
check(got(root, "backline/settings.json").get("model") == "bigger", "and Backline goes on asking for its own model")
# Both, on two servers: two servers, Huey's chosen.
root = folder("both-apart")
put(root, "huey/settings.json", {"base_url": "http://box:5000/v1"})
put(root, "backline/settings.json", {"base_url": "https://api.deepinfra.com/v1/openai", "key_file": "/deepinfra.key",
                                     "chat_model": "big"})
assistants.register(endpointkit.Registry(), root)
servers = got(root, "assistants.json")["servers"]
check([s["name"] for s in servers] == ["box:5000", "api.deepinfra.com"], "each app's server is written: %r" % (servers,))
check(got(root, ".connections.json").get("assistant") == ["assistants:box-5000"], "and the first is chosen")

# assistants.json already there: nothing moves, nothing is written.
root = folder("present")
put(root, "assistants.json", {"servers": [CLOUD]})
put(root, "huey/settings.json", {"base_url": "http://box:5000/v1"})
put(root, "backline/settings.json", {"base_url": "http://box:5000/v1", "chat_model": "bigger"})
assistants.register(endpointkit.Registry(), root)
check(got(root, "assistants.json") == {"servers": [CLOUD]}, "a file already there is left as it is")
check("model" not in got(root, "backline/settings.json"), "and the apps' files too")
check(assistants._read_json(_join(root, ".connections.json")) is None, "and no choice is made")

# Nothing to move: the file is made empty, so it happens once.
root = folder("nothing")
assistants.register(endpointkit.Registry(), root)
check(got(root, "assistants.json") == {"servers": []}, "with nothing to move, the file is made with no servers")

if _OWN_TMP:
    _rmtree(TMP)
print("assistants: %d failed on %s" % (len(FAILS), sys.implementation.name))
sys.exit(1 if FAILS else 0)
