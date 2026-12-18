# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Calculator arithmetic and the Standard mode's key handling, with no screen.

`Num` is a decimal number held as an integer and a power of ten, so 0.1 + 0.2
is exactly 0.3 and nothing here needs the ``decimal`` module, which MicroPython
and CircuitPython lack. Results keep 32 significant digits and show 16, so
1 / 3 * 3 shows 1.

`Standard` takes keys by name (`Standard.press`) and says what to show
(`Standard.display`, `Standard.expression`). Every mode follows the same small
contract (`MODES`): a ``title``, a ``layout`` of key names in rows, ``press(key)``,
``display``, ``expression`` and ``memory``. A scientific, programmer, date or
converter mode adds a class and a row in `MODES`; the screen asks `MODES` for
the layout and keeps no arithmetic of its own.
"""

DIGITS = 16  # significant digits shown
KEEP = 32  # significant digits kept between operations
MAX_EXP = 10000  # a result past 1e10000 is an overflow

DIVIDE_BY_ZERO = "Cannot divide by zero"
UNDEFINED = "Result is undefined"
INVALID = "Invalid input"
OVERFLOW = "Overflow"

TIMES = "×"
DIVIDED = "÷"
SQRT = "√"


class CalcError(Exception):
    """An operation the calculator refuses; the message is what it shows."""


def _isqrt(n):
    if n < 2:
        return n
    x = 10 ** ((len(str(n)) + 1) // 2)  # at or above the root, where Newton's steps only fall
    while True:
        y = (x + n // x) // 2
        if y >= x:
            return x
        x = y


def _ndigits(m):
    return len(str(-m if m < 0 else m))


class Num:
    """A decimal number: ``m * 10 ** e`` with integers *m* and *e*.

    Numbers don't change after they are made. A result is rounded to `KEEP`
    significant digits, half away from zero.
    """

    __slots__ = ("m", "e")

    def __init__(self, m=0, e=0):
        if m == 0:
            e = 0
        else:
            while m % 10 == 0:
                m //= 10
                e += 1
            n = _ndigits(m)
            if n > KEEP:
                m, e = _round(m, e, n - KEEP)
        if e > MAX_EXP or e + _ndigits(m) > MAX_EXP:
            raise CalcError(OVERFLOW)
        self.m = m
        self.e = e

    @classmethod
    def parse(cls, text):
        """A number from typed text such as ``-12.50`` or ``7.``."""
        neg = text.startswith("-")
        if neg:
            text = text[1:]
        whole, _, frac = text.partition(".")
        m = int((whole or "0") + frac)
        return cls(-m if neg else m, -len(frac))

    def __eq__(self, other):
        return self.m == other.m and self.e == other.e

    def __hash__(self):
        return hash((self.m, self.e))

    def __neg__(self):
        return Num(-self.m, self.e)

    def is_zero(self):
        return self.m == 0

    def __add__(self, other):
        if self.m == 0:
            return other
        if other.m == 0:
            return self
        e = min(self.e, other.e)
        return Num(self.m * 10 ** (self.e - e) + other.m * 10 ** (other.e - e), e)

    def __sub__(self, other):
        return self + (-other)

    def __mul__(self, other):
        return Num(self.m * other.m, self.e + other.e)

    def __truediv__(self, other):
        if other.m == 0:
            raise CalcError(UNDEFINED if self.m == 0 else DIVIDE_BY_ZERO)
        # Scale the numerator until the quotient has KEEP + 2 digits, then
        # round the last of them away: a remainder never misleads the rounding.
        shift = KEEP + 2 + _ndigits(other.m) - _ndigits(self.m)
        if shift < 0:
            shift = 0
        q, r = divmod(abs(self.m) * 10 ** shift, abs(other.m))
        if r:
            q = q * 10 + 1  # a sticky digit: it keeps "exactly half" from looking exact
            shift += 1
        if (self.m < 0) != (other.m < 0):
            q = -q
        return Num(q, self.e - other.e - shift)

    def sqrt(self):
        if self.m < 0:
            raise CalcError(INVALID)
        if self.m == 0:
            return self
        # Make the exponent even and the mantissa long enough for KEEP + 2 digits.
        m, e = self.m, self.e
        extra = 2 * (KEEP + 2) - _ndigits(m)
        if extra < 0:
            extra = 0
        if (e - extra) % 2:
            extra += 1
        m *= 10 ** extra
        e -= extra
        r = _isqrt(m)
        if r * r != m:
            r = r * 10 + 1
            e -= 2
        return Num(r, e // 2)

    def reciprocal(self):
        return Num(1) / self

    def square(self):
        return self * self

    def percent(self):
        return Num(self.m, self.e - 2)

    def digits(self, count=DIGITS):
        """``(neg, digits, point)``: *count* significant digits as text, and
        where the decimal point falls (the value is ``0.<digits> * 10 ** point``)."""
        m, e = self.m, self.e
        neg = m < 0
        if neg:
            m = -m
        n = _ndigits(m)
        if n > count:
            m, e = _round(m, e, n - count)
            n = _ndigits(m)
            if n > count:  # 9.99... rounded up to 10.0...
                m //= 10
                e += 1
                n -= 1
        if m == 0:
            return False, "0", 1
        text = str(m)
        stripped = text.rstrip("0")
        e += len(text) - len(stripped)
        return neg, stripped, len(stripped) + e

    def text(self, count=DIGITS, group=False):
        """The number as shown: plain up to *count* digits, else ``1.5e+20``."""
        neg, ds, point = self.digits(count)
        if ds == "0":
            return "0"
        if point > count or point < -(count - 1):
            body = ds[0] + "." + ds[1:] + "e%+d" % (point - 1)
        elif point <= 0:
            body = "0." + "0" * -point + ds
        elif point >= len(ds):
            whole = ds + "0" * (point - len(ds))
            body = _commas(whole) if group else whole
        else:
            whole = ds[:point]
            body = (_commas(whole) if group else whole) + "." + ds[point:]
        return "-" + body if neg else body


def _round(m, e, drop):
    """*m* without its last *drop* digits, rounded half away from zero."""
    neg = m < 0
    if neg:
        m = -m
    unit = 10 ** drop
    q, r = divmod(m, unit)
    if r * 2 >= unit:
        q += 1
    return (-q if neg else q), e + drop


def _commas(whole):
    out = []
    while len(whole) > 3:
        out.append(whole[-3:])
        whole = whole[:-3]
    out.append(whole)
    return ",".join(reversed(out))


ZERO = Num(0)

HISTORY_MAX = 50  # entries kept, newest last


def tier(width, height):
    """What a display of *width* x *height* gets: ``None`` (too small, the app
    only says so), ``"standard"`` (Standard mode alone, no mode menu) or
    ``"full"`` (the mode menu too)."""
    if width < 320 or height < 240:
        return None
    if width < 480 or height < 320:
        return "standard"
    return "full"


#: A computer keyboard's keys, as the screen names them (lower case, ``ctrl+``
#: for a held Control), and the calculator key each one presses. ``"history"``
#: isn't a calculator key: the screen opens or closes its history list.
KEYBOARD = {
    "enter": "=", "=": "=", "backspace": "BS", "escape": "C", "delete": "CE",
    "%": "PCT", "f9": "NEG", "r": "INV", "q": "SQR", "@": "SQRT", ".": ".",
    "+": "+", "-": "-", "*": "*", "/": "/",
    "ctrl+m": "MS", "ctrl+r": "MR", "ctrl+p": "M+", "ctrl+q": "M-", "ctrl+l": "MC",
    "ctrl+h": "history",
}
for _d in "0123456789":
    KEYBOARD[_d] = _d


def key_for(name):
    """The calculator key (or ``"history"``) for keyboard key *name*, or None."""
    return KEYBOARD.get(name.lower())

_OPS = {"+": "+", "-": "-", "*": TIMES, "/": DIVIDED}
_UNARY = {"INV": "1/", "SQR": "sqr", "SQRT": SQRT, "NEG": "negate"}


def _apply(op, a, b):
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    return a / b


class Standard:
    """Windows-style Standard mode.

    Keys are names: ``"0"`` to ``"9"``, ``"."``, the operators ``"+" "-" "*"
    "/"``, ``"="``, ``"C"``, ``"CE"``, ``"BS"``, ``"NEG"`` (+/-), ``"PCT"``,
    ``"INV"`` (1/x), ``"SQR"`` (x squared), ``"SQRT"`` and the memory keys
    ``"MC" "MR" "M+" "M-" "MS"``. An error (``error`` is its message) locks
    the keys until ``"C"``.
    """

    title = "Standard"
    layout = (
        ("PCT", "CE", "C", "BS"),
        ("INV", "SQR", "SQRT", "/"),
        ("7", "8", "9", "*"),
        ("4", "5", "6", "-"),
        ("1", "2", "3", "+"),
        ("NEG", "0", ".", "="),
    )
    memory_keys = ("MC", "MR", "M+", "M-", "MS")
    max_entry = DIGITS

    def __init__(self):
        self.memory = None
        self.history = []  # (expression, result) pairs, newest last
        self.clear()

    def snapshot(self):
        """What survives a restart, as plain data for JSON: memory and history."""
        mem = None if self.memory is None else [self.memory.m, self.memory.e]
        return {"memory": mem, "history": [list(h) for h in self.history]}

    def restore(self, data):
        """Take back what `snapshot` gave. Anything unreadable is left out."""
        try:
            mem = data.get("memory")
            self.memory = Num(int(mem[0]), int(mem[1])) if mem else None
        except Exception:
            self.memory = None
        try:
            self.history = [(str(a), str(b)) for a, b in data.get("history", ())][-HISTORY_MAX:]
        except Exception:
            self.history = []

    def clear_history(self):
        self.history = []

    def clear(self):
        """All clear: the display, the pending operation and any error. Memory stays."""
        self.entry = "0"  # text being typed, or None when the display shows `value`
        self.value = ZERO
        self.acc = None  # the left side of the pending operation
        self.op = None
        self.awaiting = False  # an operator was just pressed: no right side yet
        self.done = False  # "=" was just pressed
        self.repeat = None  # (op, right side) that "=" repeats
        self.hist = []  # what is on the expression line before the right side
        self.tail = None  # the right side's own text, once a function changed it
        self.error = None
        self.closed = False  # the expression line ends in "="

    # -- what the screen shows ------------------------------------------------

    @property
    def display(self):
        """The big line."""
        if self.error:
            return self.error
        if self.entry is not None:
            return _show_entry(self.entry)
        return self.value.text(group=True)

    @property
    def expression(self):
        """The small line above the display."""
        parts = list(self.hist)
        if self.tail:
            parts.append(self.tail)
        text = " ".join(parts)
        if self.closed:
            text += " ="
        return text

    @property
    def has_memory(self):
        return self.memory is not None

    # -- keys ----------------------------------------------------------------

    def press(self, key):
        """Handle one key by name. Unknown names raise `ValueError`."""
        if key == "C":
            self.clear()
            return
        if self.error:
            return
        try:
            self._press(key)
        except CalcError as e:
            self.error = str(e)

    def _press(self, key):
        if key in "0123456789" and len(key) == 1:
            self._digit(key)
        elif key == ".":
            self._point()
        elif key in _OPS:
            self._operator(key)
        elif key == "=":
            self._equals()
        elif key == "CE":
            self._clear_entry()
        elif key == "BS":
            self._backspace()
        elif key == "NEG":
            self._negate()
        elif key == "PCT":
            self._percent()
        elif key in _UNARY:
            self._unary(key)
        elif key in self.memory_keys:
            self._memory(key)
        else:
            raise ValueError("no key named %r" % (key,))

    def _current(self):
        return Num.parse(self.entry) if self.entry is not None else self.value

    def _fresh_operand(self):
        """The first digit after an operator, a result or a function starts over."""
        if self.done:
            self.hist = []
            self.repeat = None
            self.done = False
            self.closed = False
            self.op = None
            self.acc = None
        self.tail = None
        self.awaiting = False

    def _digit(self, d):
        if self.entry is None or self.done:
            self._fresh_operand()
            self.entry = d
            return
        if self.entry in ("0", "-0"):
            self.entry = self.entry[:-1] + d
        elif _count(self.entry) < self.max_entry:
            self.entry += d

    def _point(self):
        if self.entry is None or self.done:
            self._fresh_operand()
            self.entry = "0."
        elif "." not in self.entry:
            self.entry += "."

    def _operator(self, key):
        sym = _OPS[key]
        if self.op and self.awaiting:
            self.op = key
            self.hist[-1] = sym
            return
        value = self._current()
        if self.done:
            self.hist = []
            self.done = False
            self.closed = False
            self.op = None
        if self.op:
            value = _apply(self.op, self.acc, value)
            self.hist.append(self.tail if self.tail else _short(self._current()))
        else:
            self.hist.append(self.tail if self.tail else _short(value))
        self.tail = None
        self.acc = value
        self.value = value
        self.entry = None
        self.op = key
        self.awaiting = True
        self.hist.append(sym)
        self.repeat = None

    def _equals(self):
        right = self._current()
        if self.op:
            left = self.acc
            if self.awaiting:
                right = left
                text = _short(right)
            else:
                text = self.tail if self.tail else _short(right)
            result = _apply(self.op, left, right)
            self.hist.append(text)
            self.repeat = (self.op, right)
        elif self.repeat and self.done:
            op, operand = self.repeat
            result = _apply(op, right, operand)
            self.hist = [_short(right), _OPS[op], _short(operand)]
            self.tail = None
        else:
            result = right
            if self.tail:
                self.hist = [self.tail]
            else:
                self.hist = [_short(right)]
        self.tail = None
        self.value = result
        self.entry = None
        self.acc = None
        self.op = None
        self.awaiting = False
        self.done = True
        self.closed = True
        self.history.append((self.expression, result.text()))
        del self.history[:-HISTORY_MAX]

    def _clear_entry(self):
        if self.done:
            self.clear()
            return
        self.entry = "0"
        self.tail = None
        self.awaiting = False

    def _backspace(self):
        if self.entry is None or self.done:
            return
        self.entry = self.entry[:-1]
        if self.entry in ("", "-"):
            self.entry = "0"

    def _negate(self):
        if self.entry is not None and not self.done:
            if self.entry == "0":
                return
            self.entry = self.entry[1:] if self.entry.startswith("-") else "-" + self.entry
            return
        self._unary("NEG")

    def _unary(self, key):
        value = self._current()
        base = self.tail if self.tail else _short(value)
        if key == "INV":
            result = value.reciprocal()
        elif key == "SQR":
            result = value.square()
        elif key == "SQRT":
            result = value.sqrt()
        else:
            result = -value
        if self.done:
            self.hist = []
            self.op = None
            self.acc = None
            self.repeat = None
            self.done = False
            self.closed = False
        self.tail = "%s(%s)" % (_UNARY[key], base)
        self.value = result
        self.entry = None
        self.awaiting = False

    def _percent(self):
        value = self._current()
        if self.done or self.op is None:
            result = ZERO
        elif self.op in "+-":
            result = (self.acc * value).percent()
        else:
            result = value.percent()
        if self.done:
            self.hist = []
            self.done = False
            self.closed = False
            self.repeat = None
        self.tail = _short(result)
        self.value = result
        self.entry = None
        self.awaiting = False

    def _memory(self, key):
        if key == "MC":
            self.memory = None
            return
        if key == "MR":
            if self.memory is None:
                return
            self._fresh_operand()
            self.value = self.memory
            self.entry = None
            return
        value = self._current()
        if key == "MS":
            self.memory = value
        elif key == "M+":
            self.memory = value if self.memory is None else self.memory + value
        else:
            self.memory = -value if self.memory is None else self.memory - value
        if self.entry is not None:
            self.value = value
            self.entry = None


def _count(entry):
    """The digits typed, not counting the 0 before a decimal point."""
    body = entry.lstrip("-")
    if body.startswith("0."):
        body = body[1:]
    return sum(1 for c in body if c in "0123456789")


def _short(num):
    return num.text()


def _show_entry(entry):
    neg = entry.startswith("-")
    body = entry[1:] if neg else entry
    whole, point, frac = body.partition(".")
    out = _commas(whole or "0") + point + frac
    return "-" + out if neg else out


MODES = {"standard": Standard}


def new(mode="standard"):
    """A fresh calculator in *mode*."""
    return MODES[mode]()
