#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 PyDevices
#
# SPDX-License-Identifier: MIT
"""Check that the Tests workflow's list of applibs subfolders is complete.

From the repository root:

    python tools/check_ci_scope.py          # check
    python tools/check_ci_scope.py --show   # print what each job imports

On a pull request, a job in `.github/workflows/tests.yml` that lists its
`uses_<job>` subfolders runs only when one of them, or one they declare in
`lib/applibs.json`, changed. This fails when that list has gone stale: a
subfolder of `lib/applibs/` that `lib/applibs.json` doesn't know, a name in a
list that isn't a subfolder, or an app or test file a job runs that imports a
subfolder its list leaves out.
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "tests.yml")
USES = re.compile(r'^\s*uses_(\w+)="([^"]*)"', re.M)
HAS = re.compile(r"""^\s*echo "(\w+)=\$\(has \w+ '([^']*)'\)""", re.M)
IMPORT = re.compile(r"\bapplibs\.(\w+)|\bfrom applibs import ([\w, ]+)")


def expand(pattern):
    """The literal paths an anchored alternation like ``^(a/|b\\.py$)`` names."""
    def seq(i):
        out, alts = [""], []
        while i < len(pattern):
            c = pattern[i]
            if c == "(":
                inner, i = seq(i + 1)
                out = [o + s for o in out for s in inner]
                continue
            if c in "|)":
                alts += out
                if c == ")":
                    return alts, i + 1
                out = [""]
            elif c == "\\":
                i += 1
                out = [o + pattern[i] for o in out]
            elif c not in "^$":
                out = [o + c for o in out]
            i += 1
        return alts + out, i
    return seq(0)[0]


def imports_of(path):
    """The applibs subfolders the .py files at or under ``path`` import."""
    full = os.path.join(ROOT, path)
    files = [full] if os.path.isfile(full) else [
        os.path.join(d, f) for d, _, fs in os.walk(full) for f in fs if f.endswith(".py")]
    found = set()
    for name in files:
        with open(name, encoding="utf-8") as f:
            for dotted, names in IMPORT.findall(f.read()):
                found.update([dotted] if dotted else re.findall(r"\w+", names))
    return found


def main(show):
    with open(WORKFLOW, encoding="utf-8") as f:
        text = f.read()
    with open(os.path.join(ROOT, "lib", "applibs.json"), encoding="utf-8") as f:
        known = {n.split(".", 1)[1] for n in json.load(f)["libraries"] if n.startswith("applibs.")}
    problems = []
    folders = {d for d in os.listdir(os.path.join(ROOT, "lib", "applibs"))
               if os.path.isdir(os.path.join(ROOT, "lib", "applibs", d)) and d != "__pycache__"}
    if folders != known:
        problems.append(f"lib/applibs has {sorted(folders ^ known)} that lib/applibs.json "
                        "doesn't list (or the reverse): run tools/app_packages.py")
    jobs = {job: pattern for job, pattern in HAS.findall(text)}
    for job, names in USES.findall(text):
        if job not in jobs:
            problems.append(f"uses_{job} is set, but the scope job has no `{job}` output")
        listed = set(names.split())
        for bad in sorted(listed - known):
            problems.append(f"uses_{job} lists {bad}, which isn't a subfolder of lib/applibs")
        imported = set()
        for path in expand(jobs.get(job, "")):
            if path.startswith("lib/") or path.startswith(".github/") or not os.path.exists(os.path.join(ROOT, path)):
                continue
            imported |= imports_of(path) & known
        if show:
            print(f"{job}: {' '.join(sorted(imported))}")
        for missing in sorted(imported - listed):
            problems.append(f"{job} runs files that import applibs.{missing}, "
                            f"but uses_{job} doesn't list it")
    for line in problems:
        print("error:", line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main("--show" in sys.argv))
