# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Backline's drum sounds: one interface over two kinds of kit.

- The drum kit of a SoundFont bank (`SoundFontKit`), through
  audioinstruments' ``soundfont_drums``. The ``soundfont`` kit, the one
  Backline starts on, plays ``$SOUNDFONT`` when that is set, and otherwise
  Backline's own bank, `DEFAULT_BANK`: a small General MIDI drum kit made from
  the FreePats synthesizer percussion (CC0). A firmware can carry the bank
  frozen in as `FROZEN_MODULE`, and Backline then plays it from flash.
  Otherwise a copy in the app's ``soundfonts`` folder plays (an older omip
  install of Backline put it there), and with none Backline fetches it on
  its first start (`fetch_default`).
  Every other ``.sf2`` where `applibs.app.places` keeps ``soundfonts`` is a kit
  of its own: Documents/OmniPython/soundfonts on a computer, or the USB
  drive's, the card's, flash's or the data root's on a board.
- A drum machine from audioinstruments (`DrumMachineKit`): ``rhythm606``,
  ``rhythm78``, ``rhythm808``, ``rhythm909`` and ``electronic_drums5``.

Every kit has ``name``, ``output`` (what the output plays),
``note_on(pitch, velocity, delay=0)`` with the delay in frames, ``fill()``,
``timed`` (True when it honours the delay) and ``close()``. `Bus` is the
output the app plays, so a kit can be swapped while the song runs.
"""

import os
import sys

try:
    import hashlib
except ImportError:  # pragma: no cover - every port Backline runs on has it
    hashlib = None

RATE = 48000
CHANNELS = 2
BLOCK = 256
MACHINES = ("rhythm808", "rhythm909", "rhythm606", "rhythm78", "electronic_drums5")
NAMES = {"rhythm808": "Rhythm 808", "rhythm909": "Rhythm 909", "rhythm606": "Rhythm 606",
         "rhythm78": "Rhythm 78", "electronic_drums5": "Electronic Drums 5"}
SOUNDFONT = "soundfont"
#: The kit Backline plays when nothing names one.
DEFAULT = SOUNDFONT
#: Backline's own bank, which the ``soundfont`` kit plays unless ``$SOUNDFONT``
#: names another. ``tools/backline/make_drums.py`` makes it; it is published
#: at `DEFAULT_URL` and checked against `DEFAULT_SHA256` when fetched.
DEFAULT_BANK = "backline-drums.sf2"
DEFAULT_TITLE = "Backline Drums"
DEFAULT_URL = "https://github.com/PyDevices/lib/releases/download/backline-drums-1/" + DEFAULT_BANK
DEFAULT_SHA256 = "6f719656ecfa2b5ae8946402bb64c532086d682bad75816d7c6d58741b1ae095"
DEFAULT_BYTES = 1657008
#: The module a firmware freezes `DEFAULT_BANK` into, its ``BANK`` the bank's
#: bytes (audioinstruments' ``tools/freeze_soundfont.py`` makes it). When it is
#: there the ``soundfont`` kit plays the bank in place, from flash, and
#: nothing is fetched.
FROZEN_MODULE = "backline_drums"
#: Backline's data folder, which the app sets from its scope; a computer keeps
#: the fetched bank there. Leaving the import of applibs.app to the app keeps this
#: module, and the box, free of LVGL.
data_folder = None
#: `applibs.app.places`, which the app sets: where the other banks are. Without it
#: a computer (the kits used alone, as the checks do) has no other banks.
places = None
DESKTOP = sys.implementation.name == "cpython" or sys.platform in (
    "linux", "darwin", "win32", "cygwin", "freebsd", "openbsd", "netbsd")


def getenv(name):
    fn = getattr(os, "getenv", None)
    return fn(name) if fn is not None else None


def _here():
    """This app's folder, where omip puts the bank, or None in a frozen firmware."""
    path = globals().get("__file__", "").replace("\\", "/")
    return path.rsplit("/", 1)[0] if "/" in path else None


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _listdir(folder):
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def _places():
    if places is None and not DESKTOP:
        from applibs.app import places as board_places  # every board that runs Backline has applibs.app

        return board_places
    return places


def bank_folders():
    """Where other SoundFonts are found: every folder `applibs.app.places` keeps
    ``soundfonts`` in; none on a computer before the app has set `places`."""
    found = _places()
    return found.folders("soundfonts") if found is not None else []


def default_folders():
    """Where `DEFAULT_BANK` is looked for, in order: the app's own
    ``soundfonts`` folder (an older omip install's), then `data_folder` on a computer,
    or the board's ``soundfonts`` folders (`fetch_default`'s)."""
    here = _here()
    found = [here + "/soundfonts"] if here else []
    if DESKTOP:
        return found + ([data_folder] if data_folder else [])
    return found + bank_folders()


def default_bank():
    """Where Backline's own bank is, or None before it has been fetched."""
    for folder in default_folders():
        if _exists(folder + "/" + DEFAULT_BANK):
            return folder + "/" + DEFAULT_BANK
    return None


def reads_from_memory():
    """Whether this audioinstruments plays a bank held in memory, such as one
    frozen into the firmware; an older one opens banks from files only."""
    try:
        import audioinstruments._rack._sf2  # noqa: F401 - a full name, past _rack's lazy attributes
    except ImportError:
        return False
    return hasattr(sys.modules["audioinstruments._rack._sf2"].SoundFont, "sample_view")


def frozen_bank():
    """Backline's bank frozen into the firmware, as bytes, or None when there
    is none or this audioinstruments can't play it (`reads_from_memory`)."""
    try:
        module = __import__(FROZEN_MODULE)
    except ImportError:
        return None
    bank = getattr(module, "BANK", None)
    return bank if bank is not None and reads_from_memory() else None


def where():
    """Where to put `DEFAULT_BANK` by hand, for a message."""
    folders = default_folders()
    if not folders:
        return "a soundfonts folder"
    found = _places()
    return found.shown(folders[-1]) if found is not None else folders[-1]


def find_bank():
    """The bank the ``soundfont`` kit plays: ``$SOUNDFONT``, else the bank
    frozen into the firmware (`frozen_bank`, as bytes), else `default_bank`."""
    return getenv("SOUNDFONT") or frozen_bank() or default_bank()


def other_banks():
    """Every other ``.sf2`` in `bank_folders`, each a kit of its own."""
    found = []
    for folder in bank_folders():
        for name in _listdir(folder):
            if name.lower().endswith(".sf2") and name != DEFAULT_BANK:
                found.append(folder + "/" + name)
    return found


def _fetch_folder():
    if DESKTOP:
        if not data_folder:
            raise OSError("Backline has no data folder to fetch its bank into")
        return data_folder
    return _places().write_folder("soundfonts")


def _http_get(url, write):
    """Stream ``url`` into ``write``, following redirects; the HTTP status."""
    from applibs.app import net

    r = net.requests().get(url, timeout=30)
    try:
        if r.status_code == 200:
            if hasattr(r, "iter_content"):  # requests on a computer, adafruit_requests
                for chunk in r.iter_content(4096):
                    write(chunk)
            else:  # MicroPython's requests: the socket
                while True:
                    chunk = r.raw.read(1024)
                    if not chunk:
                        break
                    write(chunk)
        return r.status_code
    finally:
        r.close()


#: Where this runs, as ``sys.platform`` says.
PLATFORM = sys.platform


def _default_url():
    """Where the default bank is fetched from: the release file, or in a
    browser, which can't download from GitHub's release files (they send no CORS
    header), the page's own folder, where its build puts a copy."""
    if PLATFORM in ("webassembly", "emscripten"):
        import js

        return str(js.URL.new(DEFAULT_BANK, js.document.baseURI).href)
    return DEFAULT_URL


def _verify(got, sha256, url):
    if got != sha256:
        raise OSError("%s is not Backline's bank: its SHA-256 is %s" % (url, got))


def fetch_default(folder=None, url=None, sha256=None, get=None):
    """Download Backline's bank once, check it, and return where it is.

    It goes to ``folder``: by default `data_folder` on a computer, or
    the first ``soundfonts`` folder that takes a file on a board (the card's,
    when one is in). The file takes its name only once its SHA-256 matches, so
    a failed or tampered download leaves nothing behind.

    Args:
        folder (str): Where to put it.
        url (str): Where to fetch it from; `DEFAULT_URL` by default, or in a
            browser the file beside the page.
        sha256 (str): The hex digest it must have; `DEFAULT_SHA256` by default.
        get: ``get(url, write)`` streams the body into ``write`` and returns
            the HTTP status; by default urllib on CPython, requests on a board.

    Raises:
        OSError: no network, an HTTP error, or the wrong bytes.
    """
    folder = folder or _fetch_folder()
    url = url or _default_url()
    sha256 = sha256 or DEFAULT_SHA256
    path = folder + "/" + DEFAULT_BANK
    part = path + ".part"
    digest = hashlib.sha256()
    try:
        with open(part, "wb") as f:

            def write(chunk):
                digest.update(chunk)
                f.write(chunk)

            status = (get or _http_get)(url, write)
        if status != 200:
            raise OSError("HTTP %s from %s" % (status, url))
        _verify("".join("%02x" % b for b in digest.digest()), sha256, url)
        try:
            os.remove(path)
        except OSError:
            pass
        os.rename(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return path


#: General MIDI's drum notes, for a kit that doesn't name its own.
GM_DRUMS = (
    (35, "Kick 2"), (36, "Kick"), (37, "Side Stick"), (38, "Snare"), (39, "Clap"), (40, "Snare 2"),
    (41, "Low Floor Tom"), (42, "Closed Hat"), (43, "Floor Tom"), (44, "Pedal Hat"), (45, "Low Tom"),
    (46, "Open Hat"), (47, "Low Mid Tom"), (48, "High Mid Tom"), (49, "Crash"), (50, "High Tom"),
    (51, "Ride"), (52, "China"), (53, "Ride Bell"), (54, "Tambourine"), (55, "Splash"), (56, "Cowbell"),
    (57, "Crash 2"), (59, "Ride 2"), (60, "High Bongo"), (61, "Low Bongo"), (62, "Mute Conga"),
    (63, "Open Conga"), (64, "Low Conga"), (69, "Cabasa"), (70, "Maracas"), (75, "Claves"),
)
SOURCES = (("soundfont", "SoundFont"), ("machine", "Drum machines"))


def source(spec):
    """Which kind kit ``spec`` is: ``"soundfont"`` or ``"machine"``."""
    if spec == SOUNDFONT or spec.startswith(SOUNDFONT + ":"):
        return "soundfont"
    return "machine"


def title(spec):
    """What a screen calls kit ``spec``."""
    if spec in NAMES:
        return NAMES[spec]
    if spec == SOUNDFONT and not getenv("SOUNDFONT"):
        return DEFAULT_TITLE
    path = spec.split(":", 1)[1] if ":" in spec else (find_bank() or "")
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if name.lower().endswith(".sf2"):
        name = name[:-4]
    return name or spec


def describe(specs):
    """``[{"spec", "name", "source"}]`` for each kit spec, as panels list them."""
    return [{"spec": s, "name": title(s), "source": source(s)} for s in specs]


def available():
    """Every kit this device can play, as the specs `open_kit` takes: the
    ``soundfont`` kit first, then the drum machines, then the other banks."""
    return [SOUNDFONT] + list(MACHINES) + [SOUNDFONT + ":" + b for b in other_banks()]


def open_kit(spec, rate=RATE):
    """A kit from its spec: ``"soundfont"``, ``"soundfont:/path/bank.sf2"``
    or a drum machine's name."""
    if spec in MACHINES:
        return DrumMachineKit(spec, rate)
    if spec == SOUNDFONT:
        bank = find_bank()
        if not bank:
            raise OSError("%s isn't here yet: it is fetched from %s, or put it in %s" % (
                DEFAULT_BANK, DEFAULT_URL, where()))
        return SoundFontKit(bank, rate, spec)
    if spec.startswith(SOUNDFONT + ":"):
        return SoundFontKit(spec[len(SOUNDFONT) + 1:], rate, spec)
    raise ValueError("no kit %r" % (spec,))


class DrumMachineKit:
    """One of audioinstruments' drum machines."""

    timed = False

    def __init__(self, machine, rate=RATE):
        import audioinstruments

        self.spec = machine
        self.name = NAMES.get(machine, machine)
        self.inst = audioinstruments.create(machine, rate, CHANNELS)
        self.output = self.inst.output
        self._fill = getattr(self.inst, "fill", None)

    def voices(self):
        """``[(pitch, name)]``: the drum notes this kit plays."""
        import audioinstruments

        mod = getattr(audioinstruments, self.spec, None)
        if mod is None:
            try:
                mod = __import__("audioinstruments." + self.spec, None, None, ["NOTE_MAP"])
            except ImportError:
                mod = None
        table = getattr(mod, "NOTE_MAP", None)
        return [list(v) for v in table] if table else [list(v) for v in GM_DRUMS]

    def note_on(self, pitch, velocity, delay=0):
        self.inst.note_on(pitch, velocity)

    def fill(self):
        if self._fill is not None:
            self._fill()

    def close(self):
        if self.inst is not None:
            self.inst.deinit()
            self.inst = None


class SoundFontKit(DrumMachineKit):
    """The standard drum kit of a SoundFont bank: a path, or Backline's own
    bank's bytes when the firmware carries it frozen in."""

    def __init__(self, bank, rate=RATE, spec=None):
        import audioinstruments

        self.spec = spec or SOUNDFONT + ":" + bank
        self.bank = bank
        name = bank.replace("\\", "/").rsplit("/", 1)[-1] if isinstance(bank, str) else DEFAULT_BANK
        if name == DEFAULT_BANK:
            self.name = DEFAULT_TITLE
        else:
            self.name = name[:-4] if name.lower().endswith(".sf2") else name
        self.inst = audioinstruments.create("soundfont_drums", rate, CHANNELS, bank=bank)
        self.output = self.inst.output
        self._fill = getattr(self.inst, "fill", None)

    def voices(self):
        return [list(v) for v in GM_DRUMS]


class Bus:
    """What the output plays: one mixer voice, whatever kit is on it."""

    def __init__(self, rate=RATE, level=0.9):
        import audiomixer

        self.mixer = audiomixer.Mixer(voice_count=1, sample_rate=rate, channel_count=CHANNELS,
                                      bits_per_sample=16, samples_signed=True, buffer_size=BLOCK * 4)
        self.mixer.voice[0].level = level
        self.output = self.mixer
        self.kit = None

    def attach(self, kit):
        """Play ``kit`` from now on; the one before is closed."""
        old = self.kit
        self.kit = kit
        self.mixer.voice[0].play(kit.output, loop=True)
        if old is not None and old is not kit:
            old.close()

    def detach(self):
        """Play nothing, and close the kit that played."""
        old, self.kit = self.kit, None
        if old is not None:
            self.mixer.voice[0].stop()
            old.close()

    def fill(self):
        if self.kit is not None:
            self.kit.fill()

    def level(self, level):
        """The whole kit's level, 0 to 1."""
        self.mixer.voice[0].level = max(0.0, min(1.0, level))

    def close(self):
        self.mixer.voice[0].stop()
        if self.kit is not None:
            self.kit.close()
            self.kit = None
