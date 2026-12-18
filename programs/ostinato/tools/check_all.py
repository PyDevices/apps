# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Every check, in one app session: boot once, run them all, time each.

    .venv/bin/python tools/check_all.py --cdp http://127.0.0.1:9222 [--long] [--only master,demo]
    .venv/bin/python tools/check_all.py --desktop processes|threads|threads-ft [--only groovebox,files]

Runs groovebox, files, switch, master, demo, workflow, workflow2 and workflow3 (tools/*_check.py) one after
another in the same page; against the desktop app, input and offline too
(its keyboard, and a start with no network: tools/desktop_*_check.py). Each starts from a fresh project rather than a
reload, so the app boots once. --long exports the whole demo song (about
two minutes more). Results are printed as each part finishes, then a
summary with how long each check took. A part that failed on every attempt
while the host starved the browser is STARVED, not FAIL: the run can't say
whether the app is at fault. The exit status is 0 if everything passed, 1 if
something failed, and 2 if nothing failed but something was starved. Each boot waits until the page has been up --warm seconds (120):
a page drops audio while Chrome is still compiling it, and the checks count dropouts.
"""

import argparse
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from checkkit import add_session_args, report, session  # noqa: E402
import demo_check  # noqa: E402
import desktop_input_check  # noqa: E402
import desktop_offline_check  # noqa: E402
import files_check  # noqa: E402
import groovebox_check  # noqa: E402
import master_check  # noqa: E402
import switch_check  # noqa: E402
import workflow2_check  # noqa: E402
import workflow3_check  # noqa: E402
import workflow_check  # noqa: E402

CHECKS = [
    ("groovebox", lambda s, a: groovebox_check.run(s)),
    ("files", lambda s, a: files_check.run(s)),
    ("switch", lambda s, a: switch_check.run(s)),
    ("master", lambda s, a: master_check.run(s)),
    ("demo", lambda s, a: demo_check.run(s, long=a.long)),
    ("workflow", lambda s, a: workflow_check.run(s)),
    ("workflow2", lambda s, a: workflow2_check.run(s)),
    ("workflow3", lambda s, a: workflow3_check.run(s)),
    ("input", lambda s, a: desktop_input_check.run(s)),        # the desktop app only
    ("offline", lambda s, a: desktop_offline_check.run(s)),    # the desktop app only (the browser's: offline_check.py)
]
DESKTOP_ONLY = ("input", "offline")

# A part that failed while the host kept the browser waiting this long in all (checkkit's
# heartbeat, wakes 20 ms late or more) is run again, up to ATTEMPTS times in all. At load 8 to
# 24 on 12 cores, 2.5 s of playing saw 0 to 1600 ms of it, and 26 of the 33 spans that saw none
# dropped no audio.
STARVED_MS = 100
ATTEMPTS = 3


def main():
    ap = argparse.ArgumentParser()
    add_session_args(ap, warm=120)
    ap.add_argument("--long", action="store_true", help="export the whole demo song")
    ap.add_argument("--only", default="", help="comma-separated checks to run")
    a = ap.parse_args()
    only = set(filter(None, a.only.split(",")))
    summary = []
    t_all = time.monotonic()
    with session(a) as s:
        boot_s = time.monotonic() - t_all
        print("booted in %.0f s" % boot_s, flush=True)
        for name, fn in CHECKS:
            if only and name not in only:
                continue
            if name in DESKTOP_ONLY and not a.desktop:
                continue
            print("== %s" % name, flush=True)
            t0 = time.monotonic()
            for attempt in range(1, ATTEMPTS + 1):
                since = s.clock() if hasattr(s, "page") else 0
                try:
                    ok = report(name, fn(s, a))
                except Exception as e:                  # one broken check doesn't stop the rest
                    import traceback
                    traceback.print_exc()
                    print("FAIL  %s raised %s: %s" % (name, type(e).__name__, e), flush=True)
                    ok = False
                starved = s.starved(since) if hasattr(s, "page") else 0
                stalls = s.stalls(since) if hasattr(s, "page") else []
                if starved:
                    print("NOTE  %s: the host kept the browser waiting %d ms (%d stalls of 100 ms or more%s)"
                          % (name, starved, len(stalls), ": %s" % ", ".join(map(str, stalls[:8])) if stalls else ""),
                          flush=True)
                if ok or starved < STARVED_MS:
                    break
                # The dropouts may be the host's, not the app's. A fault of the app's own fails
                # every attempt, so a pass after a rerun can't hide one.
                if attempt == ATTEMPTS:
                    print("STARVED  %s failed on all %d attempts while the browser was starved (%d ms on the last, "
                          "stalls %s): inconclusive" % (name, ATTEMPTS, starved, stalls[:8] or "none of 100 ms"),
                          flush=True)
                    break
                print("NOTE  %s failed while the browser was starved; running it again" % name, flush=True)
            if s.navigations > s.expected:
                print("NOTE  the page reloaded on its own during %s (a window resize?): its results may not count"
                      % name, flush=True)
                s.expected = s.navigations
            outcome = "PASS" if ok else "STARVED" if starved >= STARVED_MS else "FAIL"
            summary.append((name, outcome, time.monotonic() - t0, starved))
        if s.log:
            print("page errors:", s.log[:6])
    total = time.monotonic() - t_all
    print("\n%-10s %-7s %-8s %s" % ("check", "", "seconds", "starved ms"))
    for name, outcome, secs, starved in summary:
        print("%-10s %-7s %-8.0f %d" % (name, outcome, secs, starved))
    outcomes = {outcome for _, outcome, _, _ in summary}
    overall = "FAIL" if "FAIL" in outcomes or not summary else "STARVED" if "STARVED" in outcomes else "PASS"
    print("%-10s %-7s %.0f (boot %.0f)" % ("all", overall, total, boot_s))
    sys.exit({"PASS": 0, "FAIL": 1, "STARVED": 2}[overall])


if __name__ == "__main__":
    main()
