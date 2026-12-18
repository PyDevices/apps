# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""One app session for the checks: a server, a page, the app booted once.

    from checkkit import Session
    with Session(cdp) as s:          # boots the app
        s.load(project)               # a new project, returns once it's built
        s.app.click_rect(s.app.geom()["play"])

Each check has a ``run(s)`` that takes a session and returns its results,
and a ``main()`` that makes its own; tools/check_all.py runs them all in one.
A check starts from ``s.load()`` (or ``s.reset()``), not from a page reload:
a reload starts six Python workers again, about 15 s.

The desktop app has a session with the same calls (tools/desktopkit.py,
through its control socket): ``--desktop processes|threads|threads-ft``
instead of ``--cdp`` runs a check against ``python -m ostinato``. A check
that keeps to the session's and the app's calls (not ``s.page``) runs
against either: ``s.mouse`` and ``s.keyboard`` are Playwright's on the
browser and stand-ins with the same calls on the desktop, and ``s.pixel``,
``s.screenshot``, ``s.resize`` and ``s.picker_calls`` work on both.
"""

import base64
from contextlib import ExitStack
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT.parent.parent / "lib"))

from songmodel import model  # noqa: E402
from groovebox_check import App  # noqa: E402

PORT = 8770


# The Windows Chrome shares the PC with whatever else it is doing (here, builds in WSL), and
# its audio thread loses the race now and then. Measured on a PC at load 7 to 10 on 12 cores:
# the dense-roll edit counted 1 to 3 dropouts a run, and with Chrome's processes at High, three
# runs counted 0.
_RAISE_CHROME = r"""
$main = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -match '--remote-debugging-port=PORT( |$)' } | Select-Object -First 1
if (-not $main) { Write-Output 0; exit }
$dir = [regex]::Match($main.CommandLine, '--user-data-dir=("[^"]+"|\S+)').Groups[1].Value
$n = 0
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object { $_.CommandLine.Contains($dir) } |
    ForEach-Object { $p = Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue
                     if ($p) { $p.PriorityClass = 'High'; $n++ } }
Write-Output $n
"""


# A thread of its own that does nothing but wake every 5 ms and note when it was late by 20 ms
# or more. The audio drops when the host starves the whole browser of the CPU, and it can do
# that in many short bites that no app can answer for: on a PC at load 8 to 24 on 12 cores,
# 20 rounds of the switch check dropped audio in step with the summed lateness here
# (correlation 0.97), as much in rounds that changed nothing as in rounds that changed
# instruments, while the load average told nothing (-0.21). ``starved`` sums that lateness and
# ``stalls`` lists the waits of 100 ms or more, so a check that failed then can be run again.
_HEARTBEAT = """
(() => {
  const src = "let last = performance.now(); setInterval(() => { const n = performance.now(); " +
              "if (n - last >= 25) postMessage([performance.timeOrigin + n, n - last - 5]); last = n; }, 5);";
  window.__stalls = [];
  const w = new Worker(URL.createObjectURL(new Blob([src])));
  w.onmessage = e => window.__stalls.push(e.data);
  window.__heartbeat = w;
})()
"""

def raise_chrome_priority(cdp):
    """Put the Chrome at ``cdp`` and its helper processes at High priority, when it is a Windows
    one (reached through WSL). Returns how many processes, or None when there is no such Chrome."""
    import re
    import shutil
    port = re.search(r":(\d+)", cdp)
    if not (port and shutil.which("powershell.exe")):
        return None
    out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", _RAISE_CHROME.replace("PORT", port.group(1))],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    return int(out) if out.isdigit() and int(out) else None


class Session:
    def __init__(self, cdp="", port=PORT, size=None, dpr=None, warm=0, priority=True):
        self.cdp = cdp
        self.priority = priority   # raise a Windows Chrome's priority after boot
        self.warm = warm       # seconds a page must have been up before boot() returns, 0 for no wait
        self.port = port
        self.size = size       # "WxH": the headless browser's window, instead of 1920x1080
        self.dpr = dpr         # device pixels to a CSS pixel (a phone's is 2 or 3), instead of 1
        self.log = []          # the page's console lines with errors in them
        self.navigations = 0   # page loads, the checks' own and any other (a window resize reloads)
        self.expected = 0      # of those, the ones a check asked for

    def __enter__(self):
        # If boot raises, Python won't call this session's __exit__.
        with ExitStack() as stack:
            self._start(stack)
            self.boot()
            self._cleanup = stack.pop_all()
        return self

    def _start(self, stack: ExitStack) -> None:
        from playwright.sync_api import sync_playwright

        cmd = [sys.executable, str(ROOT / "tools" / "serve.py"), "--port", str(self.port)]
        self.server = stack.enter_context(subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        stack.callback(self.server.terminate)  # before Popen waits for it
        time.sleep(1)
        self.pw = stack.enter_context(sync_playwright())
        # A page size of our own, not the window's: a real Chrome's window is wherever its
        # owner left it, on a screen with its own scaling (1610x831 at 1, later 1283x643 at
        # 1.5), and the checks click by coordinates. A real Chrome gets the size its window
        # has had when they were last proved; the layouts at other sizes (1920x1080) move rows
        # and lists the checks look for.
        width, height = (int(n) for n in (self.size or ("1610x831" if self.cdp else "1920x1080")).split("x"))
        if self.cdp:
            self.browser = self.pw.chromium.connect_over_cdp(self.cdp)
        else:
            self.browser = self.pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
            stack.callback(self.browser.close)
        self.ctx = self.browser.new_context(viewport={"width": width, "height": height},
                                            device_scale_factor=self.dpr or 1)
        stack.callback(self.ctx.close)
        for script in ("fake_webmidi.js", "fake_pickers.js"):
            self.ctx.add_init_script(path=str(ROOT / "tools" / script))
        self.page = self.ctx.new_page()
        pg = self.page
        self.mouse, self.keyboard = pg.mouse, pg.keyboard      # the desktop session has the same
        keep = lambda text: ("rror" in text or "Traceback" in text) and self.log.append(text[:300])
        pg.on("console", lambda m: keep(m.text))
        pg.on("pageerror", lambda e: self.log.append("page error: %s" % e))
        pg.on("framenavigated", lambda f: f == pg.main_frame and self._navigated(f.url))

    def __exit__(self, *exc):
        self._cleanup.close()

    def _navigated(self, url):
        self.navigations += 1

    def url(self, query="fresh=1"):
        return "http://127.0.0.1:%d/index.html?%s" % (self.port, query)

    def boot(self, query="fresh=1"):
        """Load the page and start the sound (the click a browser needs)."""
        pg = self.page
        self.expected += 1
        pg.goto(self.url(query))
        pg.wait_for_function("window.__appReady || window.__appError", timeout=120_000)
        err = pg.evaluate("window.__appError || null")
        if err:
            raise RuntimeError("the app didn't start: %s" % err)
        # The click that starts the sound is for the page's gate. Chrome started with
        # --autoplay-policy=no-user-gesture-required has no gate, and then the same
        # click lands on the app: on a restored project it adds a note.
        if pg.evaluate("!document.getElementById('gate').hidden"):
            vw, vh = pg.evaluate("[innerWidth, innerHeight]")
            pg.mouse.click(vw // 2, vh // 2)
        self.app = App(pg)
        self.settle()
        pg.evaluate(_HEARTBEAT)
        if self.cdp and self.priority:
            n = raise_chrome_priority(self.cdp)
            print("chrome: %s" % ("%d processes at High priority" % n if n else "not a Windows Chrome, priority left alone"), flush=True)
        # The first minute or two of a page is rough: Chrome is still compiling the wasm
        # modules, and a dense piano roll edited in that time drops audio (1 to 8 dropouts in
        # 12 s, none from 150 s on, with the same load). The checks that count dropouts or
        # compare a live take's level wait it out: --warm.
        wait = self.warm - pg.evaluate("performance.now() / 1000")
        if wait > 0:
            time.sleep(wait)
        return self.app

    # -- the app ------------------------------------------------------------------

    def stalls(self, since):
        """The host stalls (ms late, 100 or more) since ``clock`` read ``since``. A page that
        reloaded without ``boot`` has no heartbeat, and so no stalls to report."""
        return [round(g) for t, g in self.page.evaluate("window.__stalls || []") if t >= since and g >= 100]

    def starved(self, since):
        """How long the host kept the browser waiting since ``clock`` read ``since``: the ms the
        heartbeat woke late, summed over every wake 20 ms late or more."""
        return round(sum(g for t, g in self.page.evaluate("window.__stalls || []") if t >= since))

    def clock(self):
        """Wall-clock ms, as the heartbeat stamps its stalls: it holds across a reload, where
        ``performance.now()`` starts again from 0 (and a worker's starts from its own birth)."""
        return self.page.evaluate("performance.timeOrigin + performance.now()")

    def send(self, msg):
        self.page.evaluate("m => window.__ostinato.ui.send(m)", msg)

    def settle(self, timeout=60.0):
        """Wait until every engine has built its tracks since the last load."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            self.page.evaluate("window.__settled = null; window.__ostinato.ui.send({kind: 'settled'})")
            try:
                self.page.wait_for_function("window.__settled !== null", timeout=2000)
            except Exception:
                continue        # an engine building an instrument holds up the reply
            if self.page.evaluate("window.__settled"):
                time.sleep(0.3)  # the worklet's queue fills again after a rebuild
                return time.monotonic() - t0
            time.sleep(0.1)
        raise TimeoutError("the engines never settled")

    def load(self, project):
        """Open ``project`` as File > Open would, and wait until it's built."""
        self.send({"kind": "loaded", "json": json.dumps(project)})
        time.sleep(0.2)
        self.settle()

    def reset(self, project=None):
        """As if the app had just opened, on ``project`` (a new one by default)."""
        self.send({"kind": "reset", "json": json.dumps(project or model.new_project())})
        time.sleep(0.2)
        self.settle()

    def op(self, op):
        self.send({"kind": "op", "op": op})

    def stats(self):
        return self.page.evaluate("window.__ostinato.audio.stats()")

    # -- a long take of what plays (tools/timing_check.py) ---------------------------

    def tap_on(self):
        from groovebox_check import TAKE

        self._take = TAKE
        self.page.evaluate("window.__ostinato.audio.tapChunks.length = 0; window.__ostinato.audio.tap(true)")
        self.page.wait_for_function("window.__ostinato.audio.tapChunks.length > 0", timeout=10_000)
        self._held = self.page.evaluate(TAKE)

    def tap_poll(self):
        """Collect what's arrived (the page holds the chunks until then)."""
        self._held += self.page.evaluate(self._take)

    def tap_off(self):
        """Stop the take: (mono float32, the context frame of its first sample)."""
        self.page.evaluate("window.__ostinato.audio.tap(false)")
        time.sleep(0.3)
        self.tap_poll()
        return assemble(self._held)

    def now_frame(self):
        """The output's context frame playing now."""
        return self.page.evaluate("Math.round(window.__ostinato.audio.context.currentTime * 48000)")

    def restart(self):
        """Start the app again, not fresh: the autosave comes back."""
        return self.boot(query="")

    # -- files: tools/fake_pickers.js stands in for the pickers --------------------

    def clear_files(self):
        self.page.evaluate("window.__files = {}")

    def file(self, ext):
        """The bytes of the file last saved with a name ending ``ext``, or None."""
        b64 = self.page.evaluate("""ext => {
            const hit = Object.entries(window.__files).find(([k]) => k.endsWith(ext));
            if (!hit) return null;
            const bufs = hit[1].map((p) => typeof p === "string" ? new TextEncoder().encode(p)
                                    : p instanceof ArrayBuffer ? new Uint8Array(p)
                                    : new Uint8Array(p.buffer, p.byteOffset, p.byteLength));
            let s = "";
            for (const u8 of bufs)
                for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
            return btoa(s);
        }""", ext)
        return None if b64 is None else base64.b64decode(b64)

    def wait_file(self, ext, timeout=10.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            data = self.file(ext)
            if data is not None:
                return data
            time.sleep(0.2)
        raise TimeoutError("nothing saved ending %s" % ext)

    def set_open(self, text):
        """What File > Open opens next."""
        self.page.evaluate("s => { window.__openPayload = s; }", text)

    def last_export(self):
        return self.page.evaluate("window.__lastExport || null")

    def export_progress(self):
        return self.page.evaluate("window.__exportProgress()")

    def picker_calls(self):
        """How many times the app asked where to save or what to open."""
        return self.page.evaluate("window.__pickerCalls")

    def reset_pickers(self):
        self.page.evaluate("window.__pickerCalls = 0")

    def screenshot(self, path):
        self.page.screenshot(path=path)

    def pixel(self, x, y):
        """The colour on screen at canvas pixel (x, y), from a one-pixel screenshot
        (decoded here: a 1x1 PNG is one filter byte and one pixel)."""
        import struct
        import zlib

        dpr = self.app.dpr
        png = self.page.screenshot(clip={"x": x / dpr, "y": y / dpr, "width": 1, "height": 1})
        at, data = 8, b""
        while at < len(png):
            n, kind = struct.unpack(">I4s", png[at:at + 8])
            if kind == b"IDAT":
                data += png[at + 8: at + 8 + n]
            at += 12 + n
        return tuple(zlib.decompress(data)[1:4])

    # -- the window: the browser's resize (the canvas stays its size, nothing reloads)

    def resize(self, frac):
        pg = self.page
        w, h = pg.evaluate("[innerWidth, innerHeight]")
        self._size = (w, h)
        self._cdp = self.ctx.new_cdp_session(pg)
        self._cdp.send("Emulation.setDeviceMetricsOverride", {"width": int(w * frac), "height": int(h * frac),
                                                              "deviceScaleFactor": self.app.dpr, "mobile": False})
        time.sleep(1.5)

    def unresize(self):
        # Not clearDeviceMetricsOverride: that also clears the page size the session set (the
        # browser falls back to its real window, whatever size and scaling that has).
        w, h = self._size
        self._cdp.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": h,
                                                              "deviceScaleFactor": self.app.dpr, "mobile": False})
        time.sleep(1.0)

    def window(self):
        w, h = self.page.evaluate("[innerWidth, innerHeight]")
        return {"client": [w, h]}


def assemble(chunks):
    """The tap's [start frame, channels, base64 float32] chunks as one mono take, and its first frame."""
    import numpy as np

    chunks = sorted(chunks)
    first = chunks[0][0]
    frames = chunks[-1][0] - first + len(base64.b64decode(chunks[-1][2])) // 4 // chunks[-1][1]
    x = np.zeros(frames, dtype=np.float32)
    for st_, ch, b64 in chunks:
        d = np.frombuffer(base64.b64decode(b64), dtype=np.float32).reshape(-1, ch).mean(axis=1)
        x[st_ - first: st_ - first + len(d)] = d
    return x, first


def add_session_args(ap, warm=0):
    ap.add_argument("--cdp", default="", help="drive this Chrome (tools/win_chrome.sh) instead of headless Chromium")
    ap.add_argument("--desktop", default="", choices=("", "processes", "threads", "threads-ft", "split"),
                    help="run against the desktop app (python -m ostinato) with this runner instead of a browser")
    ap.add_argument("--size", default=None,
                    help="a WxH window: on the desktop instead of maximised, in the headless browser instead of 1920x1080")
    ap.add_argument("--warm", type=float, default=warm,
                    help="the browser: seconds a page has been up before the checks start (default %g)" % warm)
    ap.add_argument("--normal-priority", action="store_true",
                    help="the browser: leave a Windows Chrome at its own priority (the default raises it to High)")
    ap.add_argument("--dpr", type=float, default=None,
                    help="the headless browser's device pixels to a CSS pixel (a phone's is 2 or 3), instead of 1")


def session(a):
    """The session ``--cdp`` / ``--desktop`` ask for."""
    if getattr(a, "desktop", ""):
        from desktopkit import DesktopSession

        return DesktopSession(a.desktop, size=getattr(a, "size", None))
    return Session(a.cdp, size=getattr(a, "size", None), dpr=getattr(a, "dpr", None), warm=getattr(a, "warm", 0),
                   priority=not getattr(a, "normal_priority", False))


def report(name, results):
    """Print a check's results in the house format and return whether all passed.
    ``results``: name -> dict with "pass", or a list of (ok, line)."""
    ok_all = True
    if isinstance(results, list):
        for ok, line in results:
            print("%s  %s" % ("ok  " if ok else "FAIL", line), flush=True)
            ok_all &= bool(ok)
    else:
        for k, r in results.items():
            ok = r.get("pass", False)
            ok_all &= bool(ok)
            print("%-9s %s  %s" % (k, "PASS" if ok else "FAIL", {a: b for a, b in r.items() if a != "pass"}), flush=True)
    return ok_all
