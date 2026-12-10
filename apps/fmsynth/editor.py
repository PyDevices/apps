# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What the panel edits: a bank, the slot chosen from it, and the voice being changed.

The `Editor` keeps the 32 voices of a bank and an edit copy of one of them.
Every change goes to the edit copy and on to the engine, and the bank keeps
what it had until ``store()``. ``compare(True)`` plays and shows the stored
voice until it is turned off again. Banks are read from and written to
``.syx`` files, and arrive over MIDI as system exclusive messages.

It draws nothing and imports no LVGL, so the panel, the MIDI input and a
test all drive the same object.
"""

from applibs.app import assets

from .voice import BANK_SYSEX_SIZE, SINGLE_SYSEX_SIZE, VOICES, Bank, Voice

#: The bank opened at the start, when a folder has it.
DEFAULT_BANK = "fmsynth-01.syx"
#: The name a bank is saved under when it came from nowhere.
UNTITLED = "user-01.syx"


def _join(folder, name):
    return name if not folder else (folder + name if folder.endswith("/") else folder + "/" + name)


class Editor:
    """The bank, the slot and the edit copy, over *engine*.

    *folders* are searched for ``.syx`` banks, in order. *save_folder* is
    where ``save()`` writes; it is searched first.
    """

    def __init__(self, engine, folders=(), save_folder=None):
        self.engine = engine
        self.save_folder = save_folder
        self.folders = ([save_folder] if save_folder else []) + [f for f in folders if f != save_folder]
        self.bank = Bank()
        self.slot = 0
        self.edit = self.bank[0].copy()
        self.comparing = False
        #: The bank's file name, and None until one is loaded or saved.
        self.file = None
        #: Called with "voice", "slot" or "bank" after a change the panel didn't make.
        self.on_change = None
        self._send()

    # ---- what is shown and played ----------------------------------------------------

    @property
    def voice(self):
        """The voice shown and played: the edit copy, or the stored one while comparing."""
        return self.bank[self.slot] if self.comparing else self.edit

    @property
    def stored(self):
        return self.bank[self.slot]

    @property
    def edited(self):
        """True when the edit copy is no longer what the bank holds."""
        return self.edit != self.bank[self.slot]

    def _send(self):
        self.engine.patch(self.voice.to_bytes())

    def _tell(self, what):
        if self.on_change is not None:
            self.on_change(what)

    # ---- edits --------------------------------------------------------------------------

    def set_op(self, number, name, value):
        """Give operator *number* (1 to 6) of the edit copy *value* for *name*."""
        if self.comparing:
            return False
        self.edit.op(number).set(name, value)
        self._send()
        return True

    def set_voice(self, name, value):
        """Give the edit copy *value* for its own parameter *name*."""
        if self.comparing:
            return False
        self.edit.set(name, value)
        self._send()
        return True

    def set_name(self, text):
        if self.comparing:
            return False
        self.edit.name = text
        return True

    def compare(self, on):
        """Show and play the stored voice (True) or the edit copy again (False)."""
        self.comparing = bool(on)
        self._send()

    def select(self, slot, tell=False):
        """Take slot *slot* (0 to 31) of the bank as the voice to play and edit."""
        if not 0 <= slot < VOICES:
            raise ValueError("a bank has slots 0 to 31, not %d" % slot)
        self.slot = slot
        self.edit = self.bank[slot].copy()
        self.comparing = False
        self._send()
        if tell:
            self._tell("slot")

    def store(self):
        """Put the edit copy into the bank at the slot. The file is not written."""
        self.bank[self.slot] = self.edit
        self.comparing = False
        self._send()

    def init_voice(self):
        """Make the edit copy the plain starting voice."""
        self.edit = Voice()
        self.comparing = False
        self._send()

    # ---- banks ----------------------------------------------------------------------------

    def use_bank(self, bank, file=None, tell=False):
        self.bank = bank
        if file is not None:
            self.file = file
        self.select(min(self.slot, VOICES - 1))
        if tell:
            self._tell("bank")

    def files(self):
        """The banks found, as (name, path), sorted by name. The save folder's copy wins."""
        found = {}
        # applibs.app.assets reads a folder on the filesystem, or the app's own
        # files where the app is frozen into the firmware.
        for folder in self.folders:
            try:
                names = assets.listdir(folder)
            except OSError:
                continue
            for name in names:
                if not name.lower().endswith(".syx") or name in found:
                    continue
                path = _join(folder, name)
                try:
                    size = len(assets.read(path, binary=True))
                except OSError:
                    continue
                if size == BANK_SYSEX_SIZE:
                    found[name] = path
        return sorted(found.items())

    def load(self, path):
        """Open the bank at *path*. Raises OSError or ValueError, and then nothing changes."""
        bank = Bank.from_sysex(assets.read(path, binary=True))
        name = path.replace("\\", "/").split("/")[-1]
        self.use_bank(bank, name)

    def open_default(self):
        """Open `DEFAULT_BANK`, or the first bank found. Without one the bank stays as it is."""
        files = self.files()
        for name, path in files:
            if name == DEFAULT_BANK:
                self.load(path)
                return name
        if files:
            self.load(files[0][1])
            return files[0][0]
        return None

    def save(self):
        """Write the bank to the save folder under its name; returns the path."""
        if not self.save_folder:
            raise OSError("no folder to save to")
        name = self.file or UNTITLED
        path = _join(self.save_folder, name)
        self.bank.save(path)
        self.file = name
        return path

    def load_sysex(self, message):
        """Take a system exclusive message: a 32-voice bank, or one voice for the edit copy.

        Returns "bank", "voice", or None for any other message. A bank or a
        voice whose checksum is wrong raises ValueError.
        """
        size = len(message)
        if size == BANK_SYSEX_SIZE and message[3] == 0x09:
            bank = Bank.from_sysex(message)
            # It came from no file: the display stops naming the one that
            # was open, and SAVE writes a new file, not over that one.
            self.file = None
            self.use_bank(bank, tell=True)
            return "bank"
        if size == SINGLE_SYSEX_SIZE and message[3] == 0x00:
            self.edit = Voice.from_sysex(message)
            self.comparing = False
            self._send()
            self._tell("voice")
            return "voice"
        return None
