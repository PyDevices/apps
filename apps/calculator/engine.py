# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Calculator arithmetic and the Standard mode's key handling, with no screen.

`Num` is a decimal number held as an integer and a power of ten, so 0.1 + 0.2
is exactly 0.3 and nothing here needs the ``decimal`` module, which MicroPython
and CircuitPython lack. Results keep 32 significant digits and show 16, so
1 / 3 * 3 shows 1.

Every mode takes keys by name (``press``) and says what to show (``display``,
``expression``). `Standard` works left to right; `Scientific` and `Programmer`
honour operator precedence and parentheses; the eight converters (`Converter`)
turn one unit into another as you type. They share one small contract
(`MODES`, `MENU`): a ``title``, a ``layout`` of key names in rows, ``label(key)``
for what a key shows, ``enabled(key)``, ``press(key)``, ``display``,
``expression``, ``memory`` and ``history``. The screen asks `MODES` for these
and keeps no arithmetic of its own.

Sine, logarithms and the like use ``float`` and show 15 significant digits;
``+ - * /`` and whole-number powers stay exact decimals.
"""

import math

INF = float("inf")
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
        """A number from typed text such as ``-12.50``, ``7.`` or ``1.5e+3``."""
        text, _, power = text.partition("e")
        neg = text.startswith("-")
        if neg:
            text = text[1:]
        whole, _, frac = text.partition(".")
        m = int((whole or "0") + frac)
        e = -len(frac)
        if power not in ("", "+", "-"):
            e += int(power)
        return cls(-m if neg else m, e)

    @classmethod
    def from_float(cls, f):
        """A number from a ``float``, kept to 15 significant digits so that
        0.49999999999999994 is 0.5."""
        if f != f:
            raise CalcError(INVALID)
        if f == INF or f == -INF:
            raise CalcError(OVERFLOW)
        return cls.parse("%.15g" % f)

    def to_float(self):
        f = float("%de%d" % (self.m, self.e))
        if f == INF or f == -INF:
            raise CalcError(OVERFLOW)
        return f

    def is_int(self):
        return self.e >= 0

    def to_int(self):
        return self.m * 10 ** self.e if self.e >= 0 else self.m // 10 ** -self.e

    def trunc(self):
        """The whole part, toward zero."""
        if self.e >= 0:
            return self
        q = abs(self.m) // 10 ** -self.e
        return Num(-q if self.m < 0 else q)

    def sign(self):
        return (self.m > 0) - (self.m < 0)

    def __abs__(self):
        return Num(abs(self.m), self.e)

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

    def sci_text(self, count=DIGITS):
        """The number in scientific form, ``1.5e+3``, for the F-E key."""
        neg, ds, point = self.digits(count)
        if ds == "0":
            return "0.e+0"
        body = ds[0] + "." + ds[1:] + "e%+d" % (point - 1)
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


def key_for(name, calc=None):
    """The calculator key (or ``"history"``) for keyboard key *name*, or None.

    With *calc*, the mode's own keys count first (hex digits in Programmer)
    and a key the mode doesn't have gives None.
    """
    name = name.lower()
    if calc is not None and name in calc.keyboard:
        return calc.keyboard[name]
    key = KEYBOARD.get(name)
    if key is not None and key != "history" and calc is not None and not calc.accepts(key):
        return None
    return key


#: What a key shows, as markup the screen draws itself (the fonts on a desktop
#: lack × ÷ √ ²): ``^{..}`` is raised, ``_{..}`` lowered, and ``{times}``
#: ``{div}`` ``{rad}`` ``{cbrt}`` ``{pi}`` are drawn glyphs. A key not listed
#: shows its own name.
LABELS = {
    "*": "{times}", "/": "{div}", "NEG": "+/-", "PCT": "%", "INV": "1/x", "SQR": "x^{2}", "SQRT": "{rad}x",
    "CUBE": "x^{3}", "CBRT": "{cbrt}x", "POW": "x^{y}", "YROOT": "^{y}{rad}x", "TEN": "10^{x}", "TWO": "2^{x}",
    "EXPX": "e^{x}", "LOG": "log", "LOGY": "log_{y}x", "LN": "ln", "FACT": "n!", "ABS": "|x|", "EXP": "exp",
    "MOD": "mod", "PI": "{pi}", "E": "e", "2ND": "2nd", "HYP": "hyp", "FE": "F-E",
    "ASIN": "sin^{-1}", "ACOS": "cos^{-1}", "ATAN": "tan^{-1}",
    "AND": "And", "OR": "Or", "XOR": "Xor", "NOT": "Not", "NAND": "Nand", "NOR": "Nor", "LSH": "Lsh", "RSH": "Rsh",
}


class Mode:
    """What every mode has in common; a mode fills in its own keys."""

    title = ""
    layout = ()
    memory_keys = ()
    lines = ()  # (name, text, active) rows the screen shows under the display
    fields = ()  # a converter's (text, unit, active) fields, which the screen shows in place of the display
    keyboard = {}  # keyboard keys this mode adds or changes: name -> key
    extra_keys = ()  # keys that work but aren't in the layout
    error = None
    memory = None
    history = ()
    has_history = True

    def label(self, key):
        """The markup a key shows (see `LABELS`)."""
        return LABELS.get(key, key)

    def short_label(self, key):
        """A shorter face for *key*, for a key too narrow for `label`'s."""
        return self.label(key)

    def enabled(self, key):
        """False for a key that does nothing now (everything but C, in an error)."""
        return not self.error or key == "C"

    def toggled(self, key):
        """True for a toggle key (2nd, hyp, F-E) that is on."""
        return False

    def accepts(self, key):
        return key in self.memory_keys or key in self.extra_keys or any(key in row for row in self.layout)

    @property
    def has_memory(self):
        return self.memory is not None

    def clear_history(self):
        self.history = []

    def recall(self, text):
        """Put a history entry's result on the display."""

    def snapshot(self):
        """What survives a restart, as plain data for JSON: memory and history."""
        mem = None if self.memory is None else self._pack(self.memory)
        return {"memory": mem, "history": [list(h) for h in self.history]}

    def restore(self, data):
        """Take back what `snapshot` gave. Anything unreadable is left out."""
        try:
            mem = data.get("memory")
            self.memory = self._unpack(mem) if mem else None
        except (ValueError, TypeError, KeyError, IndexError):
            self.memory = None
        try:
            self.history = [(str(a), str(b)) for a, b in data.get("history", ())][-HISTORY_MAX:]
        except (ValueError, TypeError):
            self.history = []

    def _pack(self, mem):
        return [mem.m, mem.e]

    def _unpack(self, data):
        return Num(int(data[0]), int(data[1]))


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


class Standard(Mode):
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

    # -- keys ----------------------------------------------------------------

    def recall(self, text):
        """Put a history entry's result on the display, as MR does."""
        if not self.error:
            self._fresh_operand()
            self.value = Num.parse(text)
            self.entry = None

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


def _join(parts):
    """Expression pieces on one line, with no space after an open bracket."""
    out = ""
    for part in parts:
        if out and not out.endswith("("):
            out += " "
        out += part
    return out


class Infix(Mode):
    """What Scientific and Programmer share: operator precedence and brackets.

    A subclass sets ``zero``, ``symbols`` (what an operator shows), ``prec``
    (binary operators, and how tightly each binds), ``functions`` (keys that
    change the number on the display) and the hooks below the line. ``entry``
    is the text being typed (None once the display shows ``value``); ``items``
    is the expression so far: ``("n", value, text)``, ``("o", op)`` and
    ``("(",)``. ``=`` closes any open brackets.
    """

    zero = ZERO
    symbols = {}
    prec = {}
    right = ()  # operators that group right to left
    functions = ()
    memory_keys = ("MC", "MR", "M+", "M-", "MS")
    max_depth = 25

    def __init__(self):
        self.memory = None
        self.history = []
        self.clear()

    def clear(self):
        """All clear: the display, the expression and any error. Memory stays."""
        self.entry = "0"
        self.value = self.zero
        self.items = []
        self.depth = 0
        self.tail = None  # how the number on the display was made, such as sin(30)
        self.awaiting = False  # an operator or bracket was just pressed
        self.done = False  # "=" was just pressed
        self.closed = False
        self.line = ""
        self.repeat = None
        self.error = None

    # -- what the screen shows ------------------------------------------------

    @property
    def display(self):
        if self.error:
            return self.error
        if self.entry is not None:
            return self._show_entry(self.entry)
        return self._show_value(self.value)

    @property
    def expression(self):
        if self.closed:
            return self.line + " ="
        parts = [self._item_text(it) for it in self.items]
        if self.tail:
            parts.append(self.tail)
        return _join(parts)

    def _item_text(self, item):
        if item[0] == "n":
            return item[2]
        if item[0] == "o":
            return self.symbols.get(item[1], item[1])
        return "("

    # -- keys ------------------------------------------------------------------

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
        key = self._resolve(key)
        if len(key) == 1 and key in "0123456789abcdef" and self._is_digit(key):
            self._digit(key)
        elif key == ".":
            self._point()
        elif key in self.prec:
            self._operator(key)
        elif key == "=":
            self._equals()
        elif key == "(":
            self._open()
        elif key == ")":
            self._close()
        elif key == "CE":
            self._clear_entry()
        elif key == "BS":
            self._backspace()
        elif key == "NEG":
            self._negate()
        elif key in self.memory_keys:
            self._memory(key)
        elif key in self.functions:
            self._func(key)
        elif not self._extra(key):
            raise ValueError("no key named %r" % (key,))

    def recall(self, text):
        if not self.error:
            self._fresh()
            self.value = self._from_text(text)
            self.entry = None

    # -- the expression ----------------------------------------------------------

    def _current(self):
        """The number on the display and how the expression writes it."""
        if self.entry is not None:
            val = self._parse(self.entry)
            return val, self._short(val)
        return self.value, (self.tail or self._short(self.value))

    def _restart(self):
        self.items = []
        self.depth = 0
        self.tail = None
        self.awaiting = False
        self.done = False
        self.closed = False
        self.line = ""
        self.repeat = None

    def _fresh(self):
        """The first digit after an operator, a result or a function starts over."""
        if self.done:
            self._restart()
        self.tail = None
        self.awaiting = False

    def _push(self):
        val, text = self._current()
        self.items.append(("n", val, text))
        self.value = val
        self.entry = None
        self.tail = None

    def _digit(self, d):
        if self.entry is None or self.done:
            self._fresh()
            cand = d
        else:
            cand = self._extend(self.entry, d)
        if self._accept(cand):
            self.entry = cand
            self.awaiting = False

    def _point(self):
        pass

    def _operator(self, op):
        if self.done:
            self._restart()
        elif self.awaiting:
            if self.items and self.items[-1][0] == "o":
                self.items[-1] = ("o", op)
            return  # just after a bracket there is nothing to operate on
        self._push()
        self.items.append(("o", op))
        self.awaiting = True

    def _open(self):
        if self.done:
            self._restart()
            self.entry = "0"
        if self.depth >= self.max_depth:
            return
        if not (self.awaiting or (self.entry == "0" and not self.items and not self.tail)):
            return
        self.items.append(("(",))
        self.depth += 1
        self.entry = "0"
        self.value = self.zero
        self.tail = None
        self.awaiting = True

    def _close(self):
        if self.depth == 0 or self.done:
            return
        self._push()
        self._collapse()

    def _collapse(self):
        """Fold the innermost open bracket into one number on the display."""
        i = len(self.items) - 1
        while self.items[i][0] != "(":
            i -= 1
        sub = self.items[i + 1:]
        del self.items[i:]
        self.value = self._eval(sub)
        self.tail = "(" + _join([self._item_text(it) for it in sub]) + ")"
        self.entry = None
        self.awaiting = False
        self.depth -= 1

    def _eval(self, toks):
        """The value of numbers and operators in turn, by precedence."""
        vals = [toks[0][1]]
        ops = []
        for i in range(1, len(toks), 2):
            op = toks[i][1]
            while ops and (self.prec[ops[-1]] > self.prec[op]
                           or (self.prec[ops[-1]] == self.prec[op] and op not in self.right)):
                b = vals.pop()
                vals.append(self._binary(ops.pop(), vals.pop(), b))
            ops.append(op)
            vals.append(toks[i + 1][1])
        while ops:
            b = vals.pop()
            vals.append(self._binary(ops.pop(), vals.pop(), b))
        return vals[0]

    def _equals(self):
        if self.done:
            if self.repeat:
                op, right = self.repeat
                left = self.value
                self.value = self._binary(op, left, right)
                self.line = _join([self._short(left), self.symbols.get(op, op), self._short(right)])
                self._record()
            return
        self._push()
        while self.depth:
            self._collapse()
            self._push()
        items = self.items
        self.repeat = (items[1][1], items[2][1]) if len(items) == 3 else None
        self.line = _join([self._item_text(it) for it in items])
        self.value = self._eval(items)
        self.items = []
        self.tail = None
        self.entry = None
        self.awaiting = False
        self.done = True
        self.closed = True
        self._record()

    def _record(self):
        self.history.append((self.line + " =", self._hist(self.value)))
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
        self.entry = self._trim(self.entry)

    def _negate(self):
        if self.entry is not None and not self.done:
            if self.entry != "0":
                self.entry = self._flip(self.entry)
            return
        self._func("NEG")

    def _func(self, key):
        val, text = self._current()
        result, name = self._apply(key, val)
        if self.done:
            self._restart()
        self.tail = "%s(%s)" % (name, text)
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
            self._fresh()
            self.value = self.memory
            self.entry = None
            return
        value = self._current()[0]
        if key == "MS":
            self.memory = value
        elif key == "M+":
            self.memory = value if self.memory is None else self._binary("+", self.memory, value)
        else:
            self.memory = self._binary("-", self.zero, value) if self.memory is None else self._binary("-", self.memory, value)
        if self.entry is not None:
            self.value = value
            self.entry = None

    # -- what a mode fills in -----------------------------------------------------

    def _resolve(self, key):
        return key

    def _is_digit(self, key):
        return key in "0123456789"

    def _extra(self, key):
        return False

    def _extend(self, entry, d):
        return entry[:-1] + d if entry in ("0", "-0") else entry + d

    def _trim(self, entry):
        entry = entry[:-1]
        return "0" if entry in ("", "-") else entry

    def _flip(self, entry):
        return entry[1:] if entry.startswith("-") else "-" + entry


PI = Num.parse("3.1415926535897932384626433832795")
E = Num.parse("2.7182818284590452353602874713527")
MAX_FACTORIAL = 1000


def _ipow(base, n):
    """*base* to the whole power *n* (not negative), exactly until it passes `KEEP` digits."""
    result = Num(1)
    while n:
        if n & 1:
            result = result * base
        n >>= 1
        if n:
            base = base * base
            if base.e + _ndigits(base.m) < -MAX_EXP:
                return ZERO
    return result


def _power(a, b):
    if b.is_int():
        n = b.to_int()
        if a.is_zero():
            if n == 0:
                raise CalcError(UNDEFINED)
            if n < 0:
                raise CalcError(DIVIDE_BY_ZERO)
            return ZERO
        if a == Num(1) or n == 0:
            return Num(1)
        r = _ipow(a, abs(n))
        return Num(1) / r if n < 0 else r
    if a.m < 0:
        raise CalcError(INVALID)
    if a.is_zero():
        if b.m < 0:
            raise CalcError(DIVIDE_BY_ZERO)
        return ZERO
    if b == Num.parse("0.5"):
        return a.sqrt()
    return Num.from_float(_float(math.pow, a.to_float(), b.to_float()))


def _root(a, n):
    """The *n*th root of *a*: exact when *a* is a perfect power."""
    if n.is_zero():
        raise CalcError(INVALID)
    odd = n.is_int() and n.to_int() % 2 == 1
    if a.m < 0 and not odd:
        raise CalcError(INVALID)
    if a.is_zero():
        if n.m < 0:
            raise CalcError(DIVIDE_BY_ZERO)
        return ZERO
    if n == Num(2):
        return a.sqrt()
    mag = abs(a)
    r = Num.from_float(_float(math.pow, mag.to_float(), 1.0 / n.to_float()))
    if n.is_int() and 2 <= n.to_int() <= 64 and r.m != 0:
        q = Num.from_float(float(round(r.to_float())))
        if _ipow(q, n.to_int()) == mag:
            r = q
    return -r if a.m < 0 else r


def _float(fn, *args):
    try:
        return fn(*args)
    except ValueError:
        raise CalcError(INVALID)
    except OverflowError:
        raise CalcError(OVERFLOW)
    except ZeroDivisionError:
        raise CalcError(DIVIDE_BY_ZERO)


def _ln(x):
    if x.m <= 0:
        raise CalcError(INVALID)
    if x == Num(1):
        return ZERO
    return Num.from_float(_float(math.log, x.to_float()))


def _factorial(x):
    if not x.is_int() or x.m < 0:
        raise CalcError(INVALID)
    n = x.to_int()
    if n > MAX_FACTORIAL:
        raise CalcError(OVERFLOW)
    r = 1
    for i in range(2, n + 1):
        r *= i
    return Num(r)


_TRIG = {"SIN": math.sin, "COS": math.cos, "TAN": math.tan}
_ARC = {"ASIN": math.asin, "ACOS": math.acos, "ATAN": math.atan}
_HYP = {"SINH": math.sinh, "COSH": math.cosh, "TANH": math.tanh,
        "ASINH": math.asinh, "ACOSH": math.acosh, "ATANH": math.atanh}
_SECOND = {"SIN": "ASIN", "COS": "ACOS", "TAN": "ATAN", "SQR": "CUBE", "SQRT": "CBRT",
           "POW": "YROOT", "TEN": "TWO", "LOG": "LOGY", "LN": "EXPX"}
_SECOND_LABELS = {"SQR": "x^{3}", "SQRT": "{cbrt}x", "POW": "^{y}{rad}x", "TEN": "2^{x}",
                  "LOG": "log_{y}x", "LN": "e^{x}"}
_ANGLES = ("DEG", "RAD", "GRAD")
_SCI_PREC = {"+": 1, "-": 1, "*": 2, "/": 2, "MOD": 2, "POW": 3, "YROOT": 3, "LOGY": 3}
_SCI_FUNCTIONS = frozenset(
    ("SIN", "COS", "TAN", "ASIN", "ACOS", "ATAN", "SQR", "CUBE", "SQRT", "CBRT", "INV", "ABS", "FACT",
     "LN", "LOG", "EXPX", "TEN", "TWO", "NEG") + tuple(_HYP))


class Scientific(Infix):
    """Windows-style Scientific mode: precedence, brackets, trigonometry.

    Keys are those of `Standard` less ``PCT``, plus ``"("`` ``")"``, the
    operators ``"POW"`` (x to the y), ``"YROOT"``, ``"MOD"`` and ``"LOGY"``,
    the functions ``"SIN" "COS" "TAN" "ASIN" "ACOS" "ATAN"`` (and the
    hyperbolic ``"SINH"``...), ``"SQR" "CUBE" "SQRT" "CBRT" "INV" "ABS"
    "FACT" "LN" "LOG" "EXPX" "TEN" "TWO"``, the constants ``"PI"`` and
    ``"E"``, ``"EXP"`` (type a power of ten) and the toggles ``"2ND"``
    ``"HYP"`` ``"FE"`` and ``"DEG"`` (degrees, radians, gradians in turn).
    With 2nd on, ``SIN`` is arcsine, ``SQR`` is cube, and so on; with hyp on,
    ``SIN`` is ``SINH``. Powers of whole numbers stay exact; sine and its
    kin go through ``float`` and show 15 digits.
    """

    title = "Scientific"
    layout = (
        ("2ND", "DEG", "HYP", "FE", "BS"),
        ("SIN", "COS", "TAN", "C", "CE"),
        ("PI", "E", "ABS", "EXP", "MOD"),
        ("SQR", "INV", "(", ")", "FACT"),
        ("SQRT", "7", "8", "9", "/"),
        ("POW", "4", "5", "6", "*"),
        ("TEN", "1", "2", "3", "-"),
        ("LOG", "NEG", "0", ".", "+"),
        ("LN", "=", "=", "=", "="),
    )
    keyboard = {
        "(": "(", ")": ")", "!": "FACT", "^": "POW", "p": "PI", "n": "LN", "l": "LOG", "s": "SIN", "o": "COS",
        "t": "TAN", "v": "FE", "x": "EXP", "d": "MOD", "y": "YROOT", "#": "CUBE", "%": "MOD",
    }
    extra_keys = ("CUBE", "CBRT", "YROOT", "LOGY", "EXPX", "TWO", "ASIN", "ACOS", "ATAN") + tuple(_HYP)
    symbols = {"*": TIMES, "/": DIVIDED, "POW": "^", "YROOT": "yroot", "MOD": "mod", "LOGY": "logy"}
    prec = _SCI_PREC
    right = ("POW",)
    functions = _SCI_FUNCTIONS
    max_entry = DIGITS

    def __init__(self):
        self.angle = "DEG"
        self.second = False
        self.hyp = False
        self.fe = False
        Infix.__init__(self)

    def label(self, key):
        if key == "DEG":
            return self.angle
        if key in _TRIG:
            name = key.lower() + ("h" if self.hyp else "")
            return name + "^{-1}" if self.second else name
        if self.second and key in _SECOND_LABELS:
            return _SECOND_LABELS[key]
        if key == "(" and self.depth:
            return "(%d" % self.depth
        return LABELS.get(key, key)

    def toggled(self, key):
        return (key == "2ND" and self.second) or (key == "HYP" and self.hyp) or (key == "FE" and self.fe)

    # -- the number on the display ---------------------------------------------------

    def _short(self, num):
        return num.text()

    def _hist(self, num):
        return num.text()

    def _from_text(self, text):
        return Num.parse(text)

    def _parse(self, entry):
        return Num.parse(entry)

    def _show_value(self, num):
        return num.sci_text() if self.fe else num.text(group=True)

    def _show_entry(self, entry):
        mant, e, power = entry.partition("e")
        return _show_entry(mant) + e + power

    def _accept(self, entry):
        mant, e, power = entry.partition("e")
        if e:
            return len(power) - 1 <= 4
        return _count(entry) <= self.max_entry

    def _extend(self, entry, d):
        if "e" in entry:
            return entry[:-1] + d if entry[-1] == "0" and entry[-2] in "+-" else entry + d
        return Infix._extend(self, entry, d)

    def _point(self):
        if self.entry is None or self.done:
            self._fresh()
            self.entry = "0."
        elif "." not in self.entry and "e" not in self.entry:
            self.entry += "."
        self.awaiting = False

    def _trim(self, entry):
        entry = entry[:-1]
        if entry.endswith(("e+", "e-")):
            entry = entry[:-2]
        return "0" if entry in ("", "-") else entry

    def _flip(self, entry):
        mant, e, power = entry.partition("e")
        if e:
            return mant + e + ("-" if power[0] == "+" else "+") + power[1:]
        return Infix._flip(self, entry)

    # -- keys ------------------------------------------------------------------------

    def _resolve(self, key):
        if key in _TRIG:
            if self.second:
                key = "A" + key
            if self.hyp:
                key += "H"
            return key
        if self.second and key in _SECOND:
            return _SECOND[key]
        return key

    def _extra(self, key):
        if key == "2ND":
            self.second = not self.second
        elif key == "HYP":
            self.hyp = not self.hyp
        elif key == "FE":
            self.fe = not self.fe
        elif key == "DEG":
            self.angle = _ANGLES[(_ANGLES.index(self.angle) + 1) % 3]
        elif key == "PI" or key == "E":
            self._fresh()
            self.value = PI if key == "PI" else E
            self.tail = "pi" if key == "PI" else "e"
            self.entry = None
        elif key == "EXP":
            if self.entry is None or self.done:
                self._fresh()
                self.entry = "0"
            if "e" not in self.entry:
                self.entry += "e+0"
            self.awaiting = False
        else:
            return False
        return True

    # -- the arithmetic ---------------------------------------------------------------

    def _binary(self, op, a, b):
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b
        if op == "MOD":
            if b.is_zero():
                raise CalcError(DIVIDE_BY_ZERO)
            return a - b * (a / b).trunc()
        if op == "POW":
            return _power(a, b)
        if op == "YROOT":
            return _root(a, b)
        # LOGY: the log of a to the base b
        if b.m <= 0 or b == Num(1):
            raise CalcError(INVALID)
        return Num.from_float(_float(math.log, a.to_float()) / math.log(b.to_float()))

    def _apply(self, key, x):
        """``(result, name)`` of function *key* on *x*; *name* is how the expression writes it."""
        if key == "NEG":
            return -x, "negate"
        if key == "SQR":
            return x * x, "sqr"
        if key == "CUBE":
            return x * x * x, "cube"
        if key == "SQRT":
            return x.sqrt(), SQRT
        if key == "CBRT":
            return _root(x, Num(3)), "cbrt"
        if key == "INV":
            return x.reciprocal(), "1/"
        if key == "ABS":
            return abs(x), "abs"
        if key == "FACT":
            return _factorial(x), "fact"
        if key == "LN":
            return _ln(x), "ln"
        if key == "LOG":
            if x.m <= 0:
                raise CalcError(INVALID)
            if x.m == 1:
                return Num(x.e), "log"
            return Num.from_float(_float(math.log10, x.to_float())), "log"
        if key == "EXPX":
            if x == Num(1):
                return E, "e^"
            return Num.from_float(_float(math.exp, x.to_float())), "e^"
        if key == "TEN":
            return (Num(1, x.to_int()) if x.is_int() else _power(Num(10), x)), "10^"
        if key == "TWO":
            return _power(Num(2), x), "2^"
        if key in _TRIG:
            return self._trig(key, x), key.lower()
        if key in _ARC:
            r = _float(_ARC[key], x.to_float())
            return Num.from_float(self._from_radians(r)), key.lower()
        return Num.from_float(_float(_HYP[key], x.to_float())), key.lower()

    def _trig(self, name, x):
        if self.angle != "RAD":
            k = x / Num(90 if self.angle == "DEG" else 100)
            if k.is_int():
                n = k.to_int() % 4
                if name == "SIN":
                    return Num((0, 1, 0, -1)[n])
                if name == "COS":
                    return Num((1, 0, -1, 0)[n])
                if n % 2:
                    raise CalcError(DIVIDE_BY_ZERO)
                return ZERO
        f = self._to_radians(x)
        r = _TRIG[name](f)
        if name == "TAN" and abs(math.cos(f)) < 1e-15:
            raise CalcError(DIVIDE_BY_ZERO)
        if abs(r) < 1e-15 and abs(f) > 1e-3:
            r = 0.0  # sin of pi is not 1.2e-16
        return Num.from_float(r)

    def _to_radians(self, x):
        if self.angle == "RAD":
            return x.to_float()
        turn = Num(360 if self.angle == "DEG" else 400)
        x = x - turn * (x / turn).trunc()
        return (x * PI / (turn / Num(2))).to_float()

    def _from_radians(self, r):
        if self.angle == "RAD":
            return r
        return r * (180.0 if self.angle == "DEG" else 200.0) / math.pi

    def snapshot(self):
        data = Mode.snapshot(self)
        data["angle"] = self.angle
        return data

    def restore(self, data):
        Mode.restore(self, data)
        angle = data.get("angle") if hasattr(data, "get") else None
        self.angle = angle if angle in _ANGLES else "DEG"


WORDS = (("QWORD", 64), ("DWORD", 32), ("WORD", 16), ("BYTE", 8))
BASES = (("HEX", 16), ("DEC", 10), ("OCT", 8), ("BIN", 2))
_PROG_PREC = {"OR": 1, "NOR": 1, "XOR": 2, "AND": 3, "NAND": 3, "LSH": 4, "RSH": 4,
              "+": 5, "-": 5, "*": 6, "/": 6, "MOD": 6}
_HEXDIGITS = "0123456789abcdef"


class Programmer(Infix):
    """Windows-style Programmer mode: whole numbers in hex, decimal, octal or binary.

    Keys: the digits ``"0"`` to ``"9"`` and ``"a"`` to ``"f"`` (a key that
    doesn't fit the base does nothing, and `enabled` says so), ``"+" "-" "*"
    "/"`` (whole-number division, toward zero), ``"MOD"``, ``"AND" "OR" "XOR"
    "NAND" "NOR"``, ``"LSH"`` and ``"RSH"`` (arithmetic), ``"NOT"``, ``"NEG"``,
    brackets, ``"="``, ``"CE" "C" "BS"``, the memory keys, the bases ``"HEX"
    "DEC" "OCT" "BIN"`` and the word sizes ``"QWORD" "DWORD" "WORD" "BYTE"``
    (``"WORD"`` alone steps to the next smaller size, then wraps round).
    Every result wraps to the word size in two's complement, so 127 + 1 in a
    BYTE is -128. ``lines`` is the value in all four bases.
    """

    title = "Programmer"
    layout = (
        ("SIZE", "LSH", "RSH", "CE", "C", "BS"),
        ("AND", "OR", "XOR", "NOT", "NAND", "NOR"),
        ("a", "b", "7", "8", "9", "/"),
        ("c", "d", "4", "5", "6", "*"),
        ("e", "f", "1", "2", "3", "-"),
        ("(", ")", "NEG", "0", "MOD", "+"),
        ("=", "=", "=", "=", "=", "="),
    )
    keyboard = {
        "a": "a", "b": "b", "c": "c", "d": "d", "e": "e", "f": "f", "(": "(", ")": ")", "%": "MOD",
        "&": "AND", "|": "OR", "^": "XOR", "~": "NOT", "<": "LSH", ">": "RSH",
        "f5": "HEX", "f6": "DEC", "f7": "OCT", "f8": "BIN", "f12": "QWORD", "f2": "DWORD", "f3": "WORD", "f4": "BYTE",
    }
    extra_keys = ("HEX", "DEC", "OCT", "BIN", "QWORD", "DWORD", "WORD", "BYTE")
    symbols = {"*": TIMES, "/": DIVIDED, "MOD": "Mod", "LSH": "<<", "RSH": ">>"}
    prec = _PROG_PREC
    functions = ("NOT", "NEG")
    zero = 0

    def __init__(self):
        self.base = 10
        self.bits = 64
        Infix.__init__(self)

    @property
    def word(self):
        return [n for n, b in WORDS if b == self.bits][0]

    def short_label(self, key):
        if key == "SIZE":
            return {"QWORD": "QW", "DWORD": "DW", "WORD": "W", "BYTE": "B"}[self.word]
        return self.label(key)

    def label(self, key):
        if key == "SIZE":
            return self.word
        if len(key) == 1 and key in "abcdef":
            return key.upper()
        return LABELS.get(key, key)

    def enabled(self, key):
        if self.error:
            return key == "C"
        if len(key) == 1 and key in _HEXDIGITS:
            return int(key, 16) < self.base
        return True

    def toggled(self, key):
        return key in ("HEX", "DEC", "OCT", "BIN") and BASES[[n for n, _ in BASES].index(key)][1] == self.base

    @property
    def lines(self):
        if self.error:
            return tuple((n, "", b == self.base) for n, b in BASES)
        val = self._current()[0]
        return tuple((n, self._text(val, b, True), b == self.base) for n, b in BASES)

    # -- numbers ---------------------------------------------------------------------

    def _wrap(self, n):
        n &= (1 << self.bits) - 1
        return n - (1 << self.bits) if n >> (self.bits - 1) else n

    def _text(self, n, base=None, group=False):
        base = base or self.base
        if base == 10:
            body = str(abs(n))
            if group:
                body = _commas(body)
            return "-" + body if n < 0 else body
        n &= (1 << self.bits) - 1
        body = bin(n)[2:] if base == 2 else ("%X" % n if base == 16 else "%o" % n)
        if group:
            size = 3 if base == 8 else 4
            parts = []
            while len(body) > size:
                parts.append(body[-size:])
                body = body[:-size]
            parts.append(body)
            body = " ".join(reversed(parts))
        return body

    def _short(self, n):
        return self._text(n)

    def _hist(self, n):
        return str(n) if self.base == 10 else {16: "0x", 8: "0o", 2: "0b"}[self.base] + self._text(n)

    def _from_text(self, text):
        if text[:2] in ("0x", "0o", "0b"):
            return self._wrap(int(text[2:], {"x": 16, "o": 8, "b": 2}[text[1]]))
        return self._wrap(int(text))

    def _parse(self, entry):
        n = int(entry, self.base)
        return n if self.base == 10 else self._wrap(n)

    def _show_value(self, n):
        return self._text(n, group=True)

    def _show_entry(self, entry):
        neg = entry.startswith("-")
        body = entry[1:] if neg else entry
        if self.base == 10:
            return ("-" if neg else "") + _commas(body)
        return self._text(int(body, self.base), group=True)

    def _is_digit(self, key):
        return True

    def _accept(self, entry):
        try:
            n = int(entry, self.base)
        except ValueError:
            return False  # a digit this base doesn't have
        if self.base == 10:
            return -(1 << (self.bits - 1)) <= n < (1 << (self.bits - 1))
        return 0 <= n < (1 << self.bits)

    def _binary(self, op, a, b):
        if op == "+":
            r = a + b
        elif op == "-":
            r = a - b
        elif op == "*":
            r = a * b
        elif op == "/" or op == "MOD":
            if b == 0:
                raise CalcError(DIVIDE_BY_ZERO)
            q = abs(a) // abs(b)
            if (a < 0) != (b < 0):
                q = -q
            r = q if op == "/" else a - b * q
        elif op == "AND":
            r = a & b
        elif op == "OR":
            r = a | b
        elif op == "XOR":
            r = a ^ b
        elif op == "NAND":
            r = ~(a & b)
        elif op == "NOR":
            r = ~(a | b)
        else:
            if b < 0:
                raise CalcError(INVALID)
            r = a << min(b, self.bits) if op == "LSH" else a >> min(b, self.bits)
        return self._wrap(r)

    def _negate(self):
        self._func("NEG")

    def _apply(self, key, n):
        if key == "NOT":
            return self._wrap(~n), "not"
        return self._wrap(-n), "negate"

    def _extra(self, key):
        if key in ("HEX", "DEC", "OCT", "BIN"):
            if self.entry is not None:
                self.value = self._parse(self.entry)
                self.entry = None
            self.base = dict(BASES)[key]
        elif key == "SIZE":
            self._set_bits({64: 32, 32: 16, 16: 8, 8: 64}[self.bits])
        elif key in ("QWORD", "DWORD", "WORD", "BYTE"):
            self._set_bits(dict(WORDS)[key])
        else:
            return False
        return True

    def _set_bits(self, bits):
        if self.entry is not None:
            self.value = self._parse(self.entry)
            self.entry = None
        self.bits = bits
        self.value = self._wrap(self.value)

    def _pack(self, mem):
        return [mem]

    def _unpack(self, data):
        return self._wrap(int(data[0]))

    def snapshot(self):
        data = Mode.snapshot(self)
        data["base"] = self.base
        data["word"] = self.bits
        return data

    def restore(self, data):
        bits = data.get("word") if hasattr(data, "get") else None
        self.bits = bits if bits in (64, 32, 16, 8) else 64
        base = data.get("base") if hasattr(data, "get") else None
        self.base = base if base in (16, 10, 8, 2) else 10
        Mode.restore(self, data)


_BINARY = {"Kilo": "Kibi", "Mega": "Mebi", "Giga": "Gibi", "Tera": "Tebi"}


def _data_units():
    units = [("Bits", "1"), ("Nibbles", "4"), ("Bytes", "8")]
    for pre, power in (("Kilo", 1), ("Mega", 2), ("Giga", 3), ("Tera", 4)):
        units.append((pre + "bits", str(1000 ** power)))
        units.append((_BINARY[pre] + "bits", str(1024 ** power)))
        units.append((pre + "bytes", str(8 * 1000 ** power)))
        units.append((_BINARY[pre] + "bytes", str(8 * 1024 ** power)))
    units.append(("Petabytes", str(8 * 1000 ** 5)))
    units.append(("Pebibytes", str(8 * 1024 ** 5)))
    return units


#: The converters: ``(title, base unit, defaults, units)``. A unit is its name
#: and its size in the base unit as an exact decimal or fraction, so 1 in is
#: exactly 0.0254 m and 1 km/h is exactly 5/18 m/s. Temperature is the one
#: that isn't a size (see `_TEMPERATURES`).
CONVERTER_NAMES = ("length", "weight", "temperature", "volume", "area", "speed", "time", "data")
CONVERTERS = {
    "length": ("Length", ("Meters", "Feet"), (
        ("Nanometers", "0.000000001"), ("Micrometers", "0.000001"), ("Millimeters", "0.001"),
        ("Centimeters", "0.01"), ("Meters", "1"), ("Kilometers", "1000"), ("Inches", "0.0254"),
        ("Feet", "0.3048"), ("Yards", "0.9144"), ("Miles", "1609.344"), ("Nautical miles", "1852"))),
    "weight": ("Weight and mass", ("Kilograms", "Pounds"), (
        ("Micrograms", "0.000000001"), ("Milligrams", "0.000001"), ("Grams", "0.001"), ("Kilograms", "1"),
        ("Metric tons", "1000"), ("Carats", "0.0002"), ("Ounces", "0.028349523125"), ("Pounds", "0.45359237"),
        ("Stone", "6.35029318"), ("Short tons (US)", "907.18474"), ("Long tons (UK)", "1016.0469088"))),
    "temperature": ("Temperature", ("Celsius", "Fahrenheit"), (("Celsius", "C"), ("Fahrenheit", "F"), ("Kelvin", "K"))),
    "volume": ("Volume", ("Liters", "Gallons (US)"), (
        ("Milliliters", "0.001"), ("Liters", "1"), ("Cubic centimeters", "0.001"), ("Cubic meters", "1000"),
        ("Teaspoons (US)", "0.00492892159375"), ("Tablespoons (US)", "0.01478676478125"),
        ("Fluid ounces (US)", "0.0295735295625"), ("Cups (US)", "0.2365882365"), ("Pints (US)", "0.473176473"),
        ("Quarts (US)", "0.946352946"), ("Gallons (US)", "3.785411784"), ("Gallons (UK)", "4.54609"),
        ("Cubic inches", "0.016387064"), ("Cubic feet", "28.316846592"), ("Cubic yards", "764.554857984"))),
    "area": ("Area", ("Square meters", "Square feet"), (
        ("Square centimeters", "0.0001"), ("Square meters", "1"), ("Hectares", "10000"),
        ("Square kilometers", "1000000"), ("Square inches", "0.00064516"), ("Square feet", "0.09290304"),
        ("Square yards", "0.83612736"), ("Acres", "4046.8564224"), ("Square miles", "2589988.110336"))),
    "speed": ("Speed", ("Kilometers per hour", "Miles per hour"), (
        ("Centimeters per second", "0.01"), ("Meters per second", "1"), ("Kilometers per hour", "5/18"),
        ("Feet per second", "0.3048"), ("Miles per hour", "0.44704"), ("Knots", "463/900"), ("Mach", "340.3"))),
    "time": ("Time", ("Hours", "Minutes"), (
        ("Microseconds", "0.000001"), ("Milliseconds", "0.001"), ("Seconds", "1"), ("Minutes", "60"),
        ("Hours", "3600"), ("Days", "86400"), ("Weeks", "604800"), ("Years", "31536000"))),
    "data": ("Data", ("Megabytes", "Mebibytes"), tuple(_data_units())),
}


def _factor(text):
    """``(numerator, denominator)`` as numbers, from ``"0.3048"`` or ``"5/18"``."""
    top, _, bottom = text.partition("/")
    return Num.parse(top), Num.parse(bottom or "1")


def _to_celsius(v, unit):
    if unit == "F":
        return (v - Num(32)) * Num(5) / Num(9)
    if unit == "K":
        return v - Num.parse("273.15")
    return v


def _from_celsius(c, unit):
    if unit == "F":
        return c * Num(9) / Num(5) + Num(32)
    if unit == "K":
        return c + Num.parse("273.15")
    return c


class Converter(Mode):
    """One kind of unit converter: two fields, each with a unit, and a keypad.

    Type in one field and the other follows. ``"FIELD0"`` and ``"FIELD1"``
    (and ``"FIELD"``, to swap) choose which you type in; `set_unit` chooses a
    unit. Factors are exact decimals and fractions, and results show 16
    digits, so 1 ft is 0.3048 m and 100 C is 212 F. Subclasses (see
    `MODES`) set ``kind``, a key of `CONVERTERS`.
    """

    layout = (
        ("C", "CE", "BS"),
        ("7", "8", "9"),
        ("4", "5", "6"),
        ("1", "2", "3"),
        ("NEG", "0", "."),
    )
    keyboard = {"tab": "FIELD"}
    extra_keys = ("FIELD", "FIELD0", "FIELD1")
    kind = "length"
    max_entry = DIGITS
    has_history = False

    def __init__(self):
        title, defaults, units = CONVERTERS[self.kind]
        self.title = title
        self.units = tuple(u[0] for u in units)
        self._table = units
        self.unit = [self.units.index(defaults[0]), self.units.index(defaults[1])]
        self.clear()

    def clear(self):
        """All clear: both fields back to 0. The units stay."""
        self.entry = "0"
        self.value = ZERO
        self.active = 0
        self.error = None

    def set_unit(self, field, unit):
        """Choose *unit* (a name or a position in ``units``) for *field* (0 or 1).

        The active field keeps its number and the other follows."""
        i = self.units.index(unit) if unit in self.units else int(unit)
        if not 0 <= i < len(self.units):
            raise ValueError("no unit %r" % (unit,))
        self.unit[field] = i

    def focus(self, field):
        """Type in *field* from now on; it starts from the number it shows."""
        if field != self.active:
            self.value = self._number(field)
            self.entry = None
            self.active = field

    def _number(self, field):
        if field == self.active:
            return Num.parse(self.entry) if self.entry is not None else self.value
        return self._convert(self._number(self.active), self.unit[self.active], self.unit[field])

    def _convert(self, v, a, b):
        if a == b:
            return v
        if self.kind == "temperature":
            return _from_celsius(_to_celsius(v, self._table[a][1]), self._table[b][1])
        na, da = _factor(self._table[a][1])
        nb, db = _factor(self._table[b][1])
        return (v * na * db) / (da * nb)

    # -- what the screen shows -------------------------------------------------------

    def text(self, field):
        """What *field* shows."""
        if field == self.active and self.entry is not None:
            return _show_entry(self.entry)
        return self._number(field).text(group=True)

    @property
    def fields(self):
        """``(text, unit name, active)`` for each of the two fields."""
        return tuple((self.text(i), self.units[self.unit[i]], i == self.active) for i in (0, 1))

    @property
    def display(self):
        return self.text(self.active)

    @property
    def expression(self):
        return ""

    def enabled(self, key):
        return True

    # -- keys ------------------------------------------------------------------------

    def press(self, key):
        """Handle one key by name. Unknown names raise `ValueError`."""
        if key == "C" or key == "CE":
            self.entry = "0"
            self.value = ZERO
        elif len(key) == 1 and key in "0123456789":
            if self.entry is None:
                cand = key
            elif self.entry in ("0", "-0"):
                cand = self.entry[:-1] + key
            else:
                cand = self.entry + key
            if _count(cand) <= self.max_entry:
                self.entry = cand
        elif key == ".":
            if self.entry is None:
                self.entry = "0."
            elif "." not in self.entry:
                self.entry += "."
        elif key == "BS":
            if self.entry is not None:
                self.entry = self.entry[:-1]
                if self.entry in ("", "-"):
                    self.entry = "0"
        elif key == "NEG":
            if self.entry is None:
                self.value = -self.value
            elif self.entry != "0":
                self.entry = self.entry[1:] if self.entry.startswith("-") else "-" + self.entry
        elif key == "FIELD":
            self.focus(1 - self.active)
        elif key in ("FIELD0", "FIELD1"):
            self.focus(int(key[5]))
        else:
            raise ValueError("no key named %r" % (key,))

    def snapshot(self):
        return {"units": [self.units[i] for i in self.unit]}

    def restore(self, data):
        try:
            for field, name in enumerate(data.get("units", ())[:2]):
                self.set_unit(field, name)
        except (ValueError, TypeError, KeyError, IndexError):
            pass


def _converter(name):
    title = CONVERTERS[name][0]
    return type(title.replace(" ", ""), (Converter,), {"kind": name, "title": title})


MODES = {"standard": Standard, "scientific": Scientific, "programmer": Programmer}
for _name in CONVERTER_NAMES:
    MODES[_name] = _converter(_name)

#: What the mode menu lists: a heading (or None) and its modes, in order.
MENU = (
    (None, ("standard", "scientific", "programmer")),
    ("Converter", CONVERTER_NAMES),
)


def new(mode="standard"):
    """A fresh calculator in *mode*."""
    return MODES[mode]()
