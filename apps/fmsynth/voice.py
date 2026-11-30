# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The voice and the bank: six operators and the rest, as the classic bytes.

A `Voice` is 155 bytes in the single-voice parameter order, and every
parameter is read and written by name:

    voice = Voice()
    voice.set("algorithm", 4)            # stored 0 to 31, shown 1 to 32
    voice.ops[0].set("level", 99)        # ops[0] is operator 1
    voice.to_bytes()                     # the 155 bytes

A `Bank` is 32 voices. It reads and writes the 4104-byte bulk dump that the
format's instruments and editors exchange, checksum included.

This is plain Python with no imports, so it runs anywhere and never needs
the sound engine.
"""

VOICE_SIZE = 155
PACKED_SIZE = 128
VOICES = 32
BANK_SYSEX_SIZE = 4104
SINGLE_SYSEX_SIZE = 163
BANK_HEADER = b"\xf0\x43\x00\x09\x20\x00"
SINGLE_HEADER = b"\xf0\x43\x00\x00\x01\x1b"
OPERATORS = 6
OP_SIZE = 21
NAME_AT = 145
NAME_SIZE = 10

#: One operator's parameters: name, offset inside its 21 bytes, highest value.
OP_PARAMS = (
    ("rate1", 0, 99),
    ("rate2", 1, 99),
    ("rate3", 2, 99),
    ("rate4", 3, 99),
    ("level1", 4, 99),
    ("level2", 5, 99),
    ("level3", 6, 99),
    ("level4", 7, 99),
    ("break_point", 8, 99),
    ("left_depth", 9, 99),
    ("right_depth", 10, 99),
    ("left_curve", 11, 3),
    ("right_curve", 12, 3),
    ("rate_scale", 13, 7),
    ("amp_mod", 14, 3),
    ("velocity", 15, 7),
    ("level", 16, 99),
    ("fixed", 17, 1),
    ("coarse", 18, 31),
    ("fine", 19, 99),
    ("detune", 20, 14),
)

#: The voice's own parameters: name, offset in the 155 bytes, highest value.
VOICE_PARAMS = (
    ("pitch_rate1", 126, 99),
    ("pitch_rate2", 127, 99),
    ("pitch_rate3", 128, 99),
    ("pitch_rate4", 129, 99),
    ("pitch_level1", 130, 99),
    ("pitch_level2", 131, 99),
    ("pitch_level3", 132, 99),
    ("pitch_level4", 133, 99),
    ("algorithm", 134, 31),
    ("feedback", 135, 7),
    ("key_sync", 136, 1),
    ("lfo_speed", 137, 99),
    ("lfo_delay", 138, 99),
    ("lfo_pitch_depth", 139, 99),
    ("lfo_amp_depth", 140, 99),
    ("lfo_sync", 141, 1),
    ("lfo_wave", 142, 5),
    ("lfo_pitch_sens", 143, 7),
    ("transpose", 144, 48),
)

_OP = {name: (offset, top) for name, offset, top in OP_PARAMS}
_VOICE = {name: (offset, top) for name, offset, top in VOICE_PARAMS}

CURVES = ("-LIN", "-EXP", "+EXP", "+LIN")
LFO_WAVES = ("TRIANGLE", "SAW DOWN", "SAW UP", "SQUARE", "SINE", "S+HOLD")
NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def _init_bytes():
    data = bytearray(VOICE_SIZE)
    for number in range(1, OPERATORS + 1):
        base = op_offset(number)
        data[base:base + 8] = bytes((99, 99, 99, 99, 99, 99, 99, 0))
        data[base + 8] = 39  # the break point, C3
        data[base + 16] = 99 if number == 1 else 0
        data[base + 18] = 1  # coarse: the note's own frequency
        data[base + 20] = 7  # detune, centred
    data[126:134] = bytes((99, 99, 99, 99, 50, 50, 50, 50))
    data[136] = 1  # oscillators restart with each note
    data[137] = 35
    data[141] = 1
    data[143] = 3
    data[144] = 24  # transpose, centred
    data[NAME_AT:NAME_AT + NAME_SIZE] = b"INIT VOICE"
    return data


def param_max(name):
    """The highest value parameter *name* takes, for an operator's or the voice's own."""
    return (_OP[name] if name in _OP else _VOICE[name])[1]


def op_offset(number):
    """Where operator *number* (1 to 6) starts in the 155 bytes. Operator 6 comes first."""
    if not 1 <= number <= OPERATORS:
        raise ValueError("operator must be 1 to 6, not %r" % (number,))
    return (OPERATORS - number) * OP_SIZE


def checksum(data):
    """The format's checksum of *data*: what makes the low seven bits of the sum zero."""
    return (-sum(data)) & 0x7F


def _write(data, offset, top, name, value):
    value = int(value)
    if not 0 <= value <= top:
        raise ValueError("%s must be 0 to %d, not %d" % (name, top, value))
    data[offset] = value


class Operator:
    """One of a voice's six operators, read and written in the voice's own bytes."""

    def __init__(self, voice, number):
        self.voice = voice
        self.number = number
        self.base = op_offset(number)

    def offset(self, name):
        """Where parameter *name* of this operator is in the 155 bytes."""
        return self.base + _OP[name][0]

    def get(self, name):
        return self.voice.data[self.base + _OP[name][0]]

    def set(self, name, value):
        offset, top = _OP[name]
        _write(self.voice.data, self.base + offset, top, name, value)

    def rates(self):
        return list(self.voice.data[self.base:self.base + 4])

    def levels(self):
        return list(self.voice.data[self.base + 4:self.base + 8])

    def frequency_text(self):
        """The operator's pitch as a musician reads it: a ratio, or a fixed frequency in Hz."""
        coarse = self.get("coarse")
        fine = self.get("fine")
        if self.get("fixed"):
            hz = (10.0 ** (coarse & 3)) * (10.0 ** (fine / 100.0))
            return ("%.1fHz" if hz >= 100 else "%.2fHz" if hz >= 10 else "%.3fHz") % hz
        ratio = (0.5 if coarse == 0 else float(coarse)) * (1 + fine / 100.0)
        return "x%.2f" % ratio


class Voice:
    """One voice: 155 bytes, read and written by parameter name."""

    def __init__(self, data=None):
        self.data = _init_bytes()
        self.ops = tuple(Operator(self, number) for number in range(1, OPERATORS + 1))
        if data is not None:
            self.load_bytes(data)

    # ---- parameters ---------------------------------------------------------

    def op(self, number):
        """Operator *number*, 1 to 6."""
        if not 1 <= number <= OPERATORS:
            raise ValueError("operator must be 1 to 6, not %r" % (number,))
        return self.ops[number - 1]

    @staticmethod
    def offset(name):
        """Where the voice parameter *name* is in the 155 bytes."""
        return _VOICE[name][0]

    def get(self, name):
        return self.data[_VOICE[name][0]]

    def set(self, name, value):
        offset, top = _VOICE[name]
        _write(self.data, offset, top, name, value)

    def pitch_rates(self):
        return list(self.data[126:130])

    def pitch_levels(self):
        return list(self.data[130:134])

    @property
    def name(self):
        """Up to ten characters."""
        raw = self.data[NAME_AT:NAME_AT + NAME_SIZE]
        return "".join(chr(c) if 32 <= c < 127 else "?" for c in raw).rstrip()

    @name.setter
    def name(self, text):
        raw = [ord(c) for c in str(text)]
        if len(raw) > NAME_SIZE:
            raise ValueError("a name is at most 10 characters, not %d" % len(raw))
        for c in raw:
            if not 32 <= c < 127:
                raise ValueError("a name is plain ASCII")
        raw += [32] * (NAME_SIZE - len(raw))
        self.data[NAME_AT:NAME_AT + NAME_SIZE] = bytes(raw)

    # ---- bytes ----------------------------------------------------------------

    def to_bytes(self):
        """The voice as 155 bytes, in the single-voice parameter order."""
        return bytes(self.data)

    def load_bytes(self, data):
        """Take 155 bytes in place. A value past its parameter's range is brought down to it."""
        if len(data) != VOICE_SIZE:
            raise ValueError("a voice is 155 bytes, not %d" % len(data))
        fresh = bytearray(data)
        for number in range(1, OPERATORS + 1):
            base = op_offset(number)
            for _name, offset, top in OP_PARAMS:
                if fresh[base + offset] > top:
                    fresh[base + offset] = top
        for _name, offset, top in VOICE_PARAMS:
            if fresh[offset] > top:
                fresh[offset] = top
        for i in range(NAME_AT, NAME_AT + NAME_SIZE):
            fresh[i] &= 0x7F
        self.data[:] = fresh

    @classmethod
    def from_bytes(cls, data):
        """A voice from 155 bytes."""
        return cls(data)

    def copy(self):
        return Voice(self.data)

    def __eq__(self, other):
        return isinstance(other, Voice) and self.data == other.data

    def __ne__(self, other):
        return not self.__eq__(other)

    # ---- the single-voice message ---------------------------------------------

    def to_sysex(self):
        """The voice as a 163-byte single-voice system exclusive message."""
        body = bytes(self.data)
        return SINGLE_HEADER + body + bytes((checksum(body), 0xF7))

    @classmethod
    def from_sysex(cls, message):
        """A voice from a 163-byte single-voice message, checked against its checksum."""
        if len(message) != SINGLE_SYSEX_SIZE:
            raise ValueError("a single-voice message is 163 bytes, not %d" % len(message))
        if message[0] != 0xF0 or message[1] != 0x43 or bytes(message[3:6]) != SINGLE_HEADER[3:] \
                or message[-1] != 0xF7:
            raise ValueError("not a single-voice message")
        body = bytes(message[6:6 + VOICE_SIZE])
        if checksum(body) != message[-2]:
            raise ValueError("the voice's checksum does not match")
        return cls(body)

    # ---- the packed form a bank holds --------------------------------------------

    def pack(self):
        """The voice as the 128 bytes a bank stores."""
        data = self.data
        out = bytearray(PACKED_SIZE)
        for slot in range(OPERATORS):
            src = slot * OP_SIZE
            dst = slot * 17
            out[dst:dst + 11] = data[src:src + 11]
            out[dst + 11] = data[src + 11] | (data[src + 12] << 2)
            out[dst + 12] = data[src + 13] | (data[src + 20] << 3)
            out[dst + 13] = data[src + 14] | (data[src + 15] << 2)
            out[dst + 14] = data[src + 16]
            out[dst + 15] = data[src + 17] | (data[src + 18] << 1)
            out[dst + 16] = data[src + 19]
        out[102:110] = data[126:134]
        out[110] = data[134]
        out[111] = data[135] | (data[136] << 3)
        out[112:116] = data[137:141]
        out[116] = data[141] | (data[142] << 1) | (data[143] << 4)
        out[117] = data[144]
        out[118:128] = data[NAME_AT:NAME_AT + NAME_SIZE]
        return bytes(out)

    @classmethod
    def unpack(cls, packed):
        """A voice from the 128 bytes a bank stores."""
        if len(packed) != PACKED_SIZE:
            raise ValueError("a packed voice is 128 bytes, not %d" % len(packed))
        data = bytearray(VOICE_SIZE)
        for slot in range(OPERATORS):
            src = slot * 17
            dst = slot * OP_SIZE
            data[dst:dst + 11] = packed[src:src + 11]
            data[dst + 11] = packed[src + 11] & 3
            data[dst + 12] = (packed[src + 11] >> 2) & 3
            data[dst + 13] = packed[src + 12] & 7
            data[dst + 20] = (packed[src + 12] >> 3) & 15
            data[dst + 14] = packed[src + 13] & 3
            data[dst + 15] = (packed[src + 13] >> 2) & 7
            data[dst + 16] = packed[src + 14]
            data[dst + 17] = packed[src + 15] & 1
            data[dst + 18] = (packed[src + 15] >> 1) & 31
            data[dst + 19] = packed[src + 16]
        data[126:134] = packed[102:110]
        data[134] = packed[110] & 31
        data[135] = packed[111] & 7
        data[136] = (packed[111] >> 3) & 1
        data[137:141] = packed[112:116]
        data[141] = packed[116] & 1
        data[142] = (packed[116] >> 1) & 7
        data[143] = (packed[116] >> 4) & 7
        data[144] = packed[117]
        data[NAME_AT:NAME_AT + NAME_SIZE] = packed[118:128]
        return cls(data)


def note_name(value):
    """A break point (0 to 99) as a note: 0 is A-1 and 39 is C3."""
    note = value + 9
    return "%s%d" % (NOTES[note % 12], note // 12 - 1)


class Bank:
    """Thirty-two voices, and the 4104-byte bulk dump that carries them."""

    def __init__(self, voices=None):
        self.voices = [Voice() for _ in range(VOICES)]
        if voices is not None:
            voices = list(voices)
            if len(voices) > VOICES:
                raise ValueError("a bank holds 32 voices, not %d" % len(voices))
            for i, voice in enumerate(voices):
                self.voices[i] = voice.copy()

    def __len__(self):
        return VOICES

    def __getitem__(self, index):
        return self.voices[index]

    def __setitem__(self, index, voice):
        self.voices[index] = voice.copy()

    def names(self):
        return [voice.name for voice in self.voices]

    def to_sysex(self):
        """The bank as a 4104-byte bulk dump."""
        body = bytearray()
        for voice in self.voices:
            body += voice.pack()
        return BANK_HEADER + bytes(body) + bytes((checksum(body), 0xF7))

    @classmethod
    def from_sysex(cls, message):
        """A bank from a 4104-byte bulk dump, checked against its checksum."""
        if len(message) != BANK_SYSEX_SIZE:
            raise ValueError("a bank is 4104 bytes, not %d" % len(message))
        # The third byte carries the sender's MIDI channel, so it is not compared.
        if message[0] != 0xF0 or message[1] != 0x43 or bytes(message[3:6]) != BANK_HEADER[3:] \
                or message[-1] != 0xF7:
            raise ValueError("not a 32-voice bank")
        body = bytes(message[6:6 + VOICES * PACKED_SIZE])
        if checksum(body) != message[-2]:
            raise ValueError("the bank's checksum does not match")
        bank = cls()
        for i in range(VOICES):
            bank.voices[i] = Voice.unpack(body[i * PACKED_SIZE:(i + 1) * PACKED_SIZE])
        return bank

    @classmethod
    def load(cls, path):
        """The bank in the file at *path*."""
        with open(path, "rb") as f:
            return cls.from_sysex(f.read())

    def save(self, path):
        """Write the bank to *path* as a bulk dump."""
        with open(path, "wb") as f:
            f.write(self.to_sysex())
