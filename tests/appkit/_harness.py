# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Find the checkout and interpreters, and run contracts in a private state directory."""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
LIB = ROOT / "lib"


def _omnipython_lib():
    """``OMNIPYTHON_LIB``, or this repository's ``lib``: where appdev, events
    and multimer come from."""
    explicit = os.environ.get("OMNIPYTHON_LIB")
    if explicit:
        return Path(explicit)
    for parent in TESTS.parents:
        if (parent / "lib" / "appdev").is_dir():
            return parent / "lib"
    sibling = TESTS.parents[2] / "omnipython" / "lib"  # the omnipython checkout beside the apps repo
    return sibling if (sibling / "appdev").is_dir() else None


OMNIPYTHON_LIB = _omnipython_lib()


def _icons_lib():
    """``ICONS_LIB``, or ``packages/icons`` in the omnipython checkout that
    ``OMNIPYTHON_LIB`` belongs to: the folder the ``icons`` package is in. None
    when neither exists. CPython takes it from here; MicroPython uses the
    ``icons`` frozen into its build, which also has the ttfio it draws with."""
    explicit = os.environ.get("ICONS_LIB")
    if explicit:
        return Path(explicit)
    if OMNIPYTHON_LIB is not None:
        candidate = OMNIPYTHON_LIB.parent / "packages" / "icons"
        if (candidate / "icons").is_dir():
            return candidate
    return None


ICONS_LIB = _icons_lib()

# Import apps and applibs from this checkout even when their wheels are installed.
# The root is the parent of the apps package. Keep lib ahead of the test fixtures.
SOURCE_PATHS = [str(p) for p in (LIB, ROOT, TESTS, OMNIPYTHON_LIB, ICONS_LIB) if p]
sys.path[:0] = SOURCE_PATHS

#: About the T-Watch S3's MicroPython heap (its PSRAM).
WATCH_HEAP = "8M"
#: A tight heap, where leaks and fragmentation show first. These tests
#: always compile appdev, multimer and applibs.app from source (omnipython's lib
#: comes ahead of anything frozen), and MicroPython interns every identifier
#: it compiles on the heap, so the figure follows applibs.app's size: the planted
#: launcher runs pass on 384k with the second screen, 388k with Split's
#: surfaces, and 400k keeps a little margin over that.
TIGHT_HEAP = os.environ.get("OMNIPYTHON_TIGHT_HEAP", "400k")


def micropython():
    """``OMNIPYTHON_MICROPYTHON``, ``micropython`` on PATH, or a
    ``bin/micropython`` in a folder above this one; None when there is none."""
    explicit = os.environ.get("OMNIPYTHON_MICROPYTHON")
    if explicit:
        return explicit
    found = shutil.which("micropython")
    if found:
        return found
    for parent in TESTS.parents:
        candidate = parent / "bin" / "micropython"
        if candidate.is_file() and os.access(str(candidate), os.X_OK):
            return str(candidate)
    return None


def need_micropython(case):
    interpreter = micropython()
    if interpreter is None:
        message = "no micropython binary: the applibs.app checks did NOT run on MicroPython"
        if os.environ.get("OMNIPYTHON_REQUIRE_MICROPYTHON") == "1":
            case.fail(message)
        sys.stderr.write("\n*** " + message + " ***\n")
        case.skipTest(message)
    return interpreter


def run(cmd, *, state_dir=None, timeout=300, extra_env=None, cwd=None):
    """Run *cmd* in tests/ with a private pending-app file; return the result."""
    env = dict(os.environ)
    env.setdefault("SDL_VIDEODRIVER", "dummy")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    paths = [str(LIB)] + [str(p) for p in (OMNIPYTHON_LIB,) if p]
    pythonpath = [env["PYTHONPATH"]] if env.get("PYTHONPATH") else []
    env["PYTHONPATH"] = os.pathsep.join(SOURCE_PATHS + pythonpath)
    # MicroPython: this repository's lib and omnipython's source ahead of
    # anything frozen into the build, except icons, whose font stays in flash
    # only when it's frozen.
    env["MICROPYPATH"] = ":".join(paths + [".frozen"])
    env.pop("OMNIPYTHON_SUPERVISED", None)
    own = None
    if state_dir is None:
        own = tempfile.TemporaryDirectory()
        state_dir = own.name
    env["OMNIPYTHON_NEXT_APP"] = os.path.join(state_dir, "next_app")
    # A folder the checks may write in, and the data root for anything that
    # doesn't set its own: never the real one.
    env["APPKIT_TEST_DIR"] = state_dir
    env["APPKIT_DATA"] = os.path.join(state_dir, "data")
    env.update(extra_env or {})
    try:
        return _run_group([str(c) for c in cmd], str(cwd or TESTS), env, timeout)
    finally:
        if own is not None:
            own.cleanup()


def _run_group(cmd, cwd, env, timeout):
    """``subprocess.run``, except that a timeout kills everything *cmd*
    started too: the supervisor's child as well as the supervisor."""
    posix = os.name == "posix"
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=posix,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # What was still running, and in what state, says where it stuck.
        procs = _processes(proc.pid) if posix else ""
        if posix:
            import signal

            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        out, err = proc.communicate()
        # Keep what it printed before it stuck: the timeout's own copy may be empty.
        raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err + procs) from None
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def _processes(group):
    """The processes still in *group*, as ``ps`` lists them, or why not."""
    try:
        listing = subprocess.run(
            ["ps", "-o", "pid,ppid,stat,wchan:20,etime,args", "-g", str(group)],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        listing = "ps failed: %s\n" % exc
    return "\n--- processes at the timeout ---\n" + listing


class ContractCase(unittest.TestCase):
    def assertPasses(self, result, marker=" 0 failed"):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(marker, result.stdout, result.stdout + result.stderr)

    def assertFailsWith(self, result, text):
        self.assertNotEqual(result.returncode, 0, "a planted fault went unnoticed:\n" + result.stdout)
        self.assertIn(text, result.stdout, result.stdout + result.stderr)
