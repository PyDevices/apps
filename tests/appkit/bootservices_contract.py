# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What `services.boot` does with a service it can't start: one that isn't
installed, one that needs a module the board lacks, and one that fails.

A plain script so it runs on CPython and MicroPython alike::

    python tests/appkit/bootservices_contract.py
    python tests/appkit/bootservices_contract.py --plant=says-each-missing   # must FAIL

It prints one PASS/FAIL line per check and exits non-zero on any failure.
``--plant=NAME`` breaks the code in one known way first (see ``PLANTS``), and
the check that guards against it must fail.

It needs a folder to write in, from ``APPKIT_TEST_DIR``.
"""

import sys

try:
    _here = __file__
except NameError:  # pragma: no cover
    _here = sys.argv[0]
_sep = "\\" if "\\" in _here else "/"
_dir = _here.rsplit(_sep, 1)[0] if _sep in _here else "."
sys.path.insert(0, _dir)
sys.path.insert(0, _dir + _sep + ".." + _sep + ".." + _sep + "lib")

import json
import os

from applibs.app import data, services

TESTS = []
ROOT = (os.getenv("APPKIT_TEST_DIR") or ".") + "/bootservices-data"
SAID = []


def check(fn):
    TESTS.append(fn)
    return fn


def expect(cond, message="expectation failed"):
    if not cond:
        raise AssertionError(message)


class App:
    def every(self, ms, callback):
        raise AssertionError("no service here runs a timer")


class Fine(services.Service):
    name = "fine"


class Fails(services.Service):
    name = "fails"

    def start(self):
        raise OSError("no speaker")


class _FineModule:
    Fine = Fine
    Fails = Fails


def _install():
    sys.modules["bootcheck_fine"] = _FineModule
    # Installed, but it needs a module no board has.
    with open(ROOT + "/bootcheck_needy.py", "w") as f:
        f.write("import bootcheck_nothere\n")
    if ROOT not in sys.path:
        sys.path.append(ROOT)
    services.register("fine", "bootcheck_fine", "Fine", on=True)
    services.register("fails", "bootcheck_fine", "Fails", on=True)
    services.register("ghost", "bootcheck_ghost", "Ghost", on=True)
    services.register("needy", "bootcheck_needy", "Needy", on=True)


def board():
    """A fresh start: nothing running, nothing said, the board's own off."""
    services._reset()
    SAID[:] = []
    services._say = SAID.append
    # The board's synth and alarms stay off: they aren't what's checked here.
    with open(ROOT + "/" + services.FILE, "w") as f:
        f.write(json.dumps({"synth": {"on": False}, "alarms": {"on": False}}))
    return App()


def said(name):
    return [line for line in SAID if line.startswith(name + " ")]


# -- the checks ------------------------------------------------------------------


@check
def one_that_isnt_installed_is_left_out_without_a_word():
    started = services.boot(board(), names=("fine", "ghost"))
    expect(started == ["fine"], "started %r" % (started,))
    expect(said("ghost") == [], "it said %r" % (said("ghost"),))
    expect(services.left_out.get("ghost") == "it isn't installed", "left_out %r" % (services.left_out,))


@check
def one_that_needs_a_missing_module_says_so_once():
    app = board()
    services.boot(app, names=("needy",))  # the Shell's first call, for the synth
    services.boot(app)  # and its second, for the rest
    lines = said("needy")
    expect(lines == ["needy is left out: it needs bootcheck_nothere"], "it said %r" % (lines,))
    expect(services.get("needy") is None and services.get("fine") is not None, "running %r" % (services._running,))


@check
def one_that_fails_to_start_still_says_why():
    started = services.boot(board())
    expect("fails" not in started and services.get("fails") is None, "started %r" % (started,))
    lines = said("fails")
    expect(len(lines) == 1 and "didn't start" in lines[0] and "no speaker" in lines[0], "it said %r" % (lines,))
    expect("fails" not in services.left_out, "a failure isn't a missing module: %r" % (services.left_out,))


# -- planted faults: each must make its check fail ---------------------------------


def _plant_says_each_missing():
    services._leave_out = lambda name, exc: services._say("%s didn't start: %s" % (name, exc))


def _plant_tries_again():
    first = services._leave_out

    def _leave_out(name, exc):
        first(name, exc)
        services.left_out.pop(name, None)

    services._leave_out = _leave_out


PLANTS = {
    "says-each-missing": (_plant_says_each_missing, "one_that_isnt_installed_is_left_out_without_a_word"),
    "tries-again": (_plant_tries_again, "one_that_needs_a_missing_module_says_so_once"),
}


def run(only=None):
    failed = 0
    for fn in TESTS:
        if only and fn.__name__ not in only:
            continue
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print("FAIL", fn.__name__, "-", repr(exc))
        else:
            print("PASS", fn.__name__)
    total = len(only) if only else len(TESTS)
    print("{} checks, {} failed ({})".format(total, failed, sys.implementation.name))
    return failed


def main(argv):
    data.set_root(ROOT)
    data.makedirs(ROOT)
    _install()
    only = []
    for arg in argv:
        if arg.startswith("--plant="):
            name = arg.split("=", 1)[1]
            plant, target = PLANTS[name]
            plant()
            only.append(target)
            print("PLANTED", name, "->", target)
        else:
            only.append(arg)
    code = 1 if run(only) else 0
    services._reset()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
