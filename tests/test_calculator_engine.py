# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Calculator app's engine: key sequences in, display and expression out.

Runs on CPython and on MicroPython, which has no ``decimal`` module:

    python tests/test_calculator_engine.py
    micropython tests/test_calculator_engine.py

The engine is one file with no imports, so this puts its folder on the path
and leaves the app's screen (which needs LVGL) alone.
"""

import sys

_HERE = __file__.rpartition("/")[0] or "."
sys.path.insert(0, _HERE + "/../apps/calculator")

import engine  # noqa: E402

# One character a key, so a sequence reads as it is typed. Words in braces
# are the keys with no character: {NEG} {CE} {M+}.
_CHARS = {"c": "C", "e": "CE", "b": "BS", "n": "NEG", "%": "PCT", "r": "INV", "s": "SQR", "q": "SQRT"}


def keys(text):
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "{":
            j = text.index("}", i)
            out.append(text[i + 1:j])
            i = j + 1
            continue
        out.append(_CHARS.get(ch, ch))
        i += 1
    return out


def run(text, mode="standard"):
    calc = engine.new(mode)
    for key in keys(text):
        calc.press(key)
    return calc


# (keys, display, expression line or None to skip it)
CASES = (
    ("0.1+0.2=", "0.3", "0.1 + 0.2 ="),
    ("0.3-0.1=", "0.2", None),
    ("1/3*3=", "1", None),
    ("2/3=", "0.6666666666666667", "2 ÷ 3 ="),
    ("1/3=", "0.3333333333333333", None),
    ("1/8=", "0.125", None),
    ("1/0=", "Cannot divide by zero", None),
    ("0/0=", "Result is undefined", None),
    ("5+=", "10", None),
    ("5+==", "15", None),
    ("5+===", "20", None),
    ("5*==", "125", None),
    ("2-3==", "-4", None),
    ("5=", "5", "5 ="),
    ("7", "7", ""),
    ("12345.678", "12,345.678", ""),
    ("1234567=", "1,234,567", None),
    ("0.", "0.", ""),
    (".5", "0.5", ""),
    ("00", "0", ""),
    ("007", "7", ""),
    ("1.2.3", "1.23", ""),
    ("5+3", "3", "5 +"),
    ("5+3+", "8", "5 + 3 +"),
    ("5+3*2=", "16", None),
    ("5+*3=", "15", None),
    ("5+9-", "14", None),
    ("5+3=7", "7", ""),
    ("5+3=+2=", "10", "8 + 2 ="),
    ("5+3=*", "8", "8 ×"),
    # Entry: typing replaces the display after an operator, backspace trims.
    ("123b", "12", ""),
    ("1b", "0", ""),
    ("bbb", "0", ""),
    ("5+bb", "5", "5 +"),
    ("5+3=b", "8", None),
    ("1.5b", "1.", ""),
    # +/- on what is typed, and on a result.
    ("5n", "-5", ""),
    ("5nn", "5", ""),
    ("0n", "0", ""),
    ("5+n", "-5", "5 + negate(5)"),
    ("5+3n=", "2", None),
    ("5+3=n", "-8", "negate(8)"),
    ("5n+3=", "-2", None),
    # CE clears the operand, C clears everything.
    ("5+3e", "0", "5 +"),
    ("5+3e4=", "9", None),
    ("5+3e=", "5", None),
    ("5+3c", "0", ""),
    ("5+3=e", "0", ""),
    ("5+3c4=", "4", None),
    # Percent: of the left side for + and -, a fraction for * and /.
    ("200+10%=", "220", None),
    ("200-10%=", "180", None),
    ("200*10%=", "20", None),
    ("200/10%=", "2,000", None),
    ("2*3%", "0.03", "2 × 0.03"),
    ("2*3%=", "0.06", None),
    ("50%", "0", "0"),
    ("50%=", "0", None),
    # 1/x, x squared, square root.
    ("4r", "0.25", "1/(4)"),
    ("0r", "Cannot divide by zero", None),
    ("3s", "9", "sqr(3)"),
    ("3ss", "81", "sqr(sqr(3))"),
    ("9q", "3", "√(9)"),
    ("2q", "1.414213562373095", None),
    ("2qs=", "2", None),
    ("0q", "0", None),
    ("1nq", "Invalid input", None),
    ("5+3s=", "14", None),
    ("5+3s+", "14", "5 + sqr(3) +"),
    ("5+9q*2=", "16", None),
    ("3s+1=", "10", "sqr(3) + 1 ="),
    ("4r+1=", "1.25", None),
    ("5=r", "0.2", "1/(5)"),
    # Digits and ranges.
    ("1234567890123456", "1,234,567,890,123,456", ""),
    ("12345678901234567", "1,234,567,890,123,456", ""),
    ("0.1234567890123456", "0.1234567890123456", ""),
    ("0.12345678901234567", "0.1234567890123456", ""),
    ("9999999999999999+1=", "1.e+16", None),
    ("1000000000000000*10=", "1.e+16", None),
    ("1000000000000000*9=", "9,000,000,000,000,000", None),
    ("1/1000000000000000=", "0.000000000000001", None),
    ("1/1000000000000000/10=", "0.0000000000000001", None),
    ("1/1000000000000000/10/10=", "1.e-17", None),
    ("3/7=", "0.4285714285714286", None),
    ("100/3=", "33.33333333333333", None),
    ("100000/3=", "33,333.33333333333", None),
    ("0.1*3=", "0.3", None),
    ("1-0.9=", "0.1", None),
    ("0.1+0.7=", "0.8", None),
    ("1.1*1.1=", "1.21", None),
    ("123456789*987654321=", "1.219326311126353e+17", None),
    ("99999999999999999999*99999999999999999999=", "9.999999999999998e+31", None),
)

# Memory, with the display after each step.
MEMORY = (
    ("5{MS}", "5", True),
    ("5{MS}c", "0", True),
    ("5{MS}{MC}", "5", False),
    ("5{MS}0{MR}", "5", True),
    ("5{MS}3{M+}{MR}", "8", True),
    ("5{MS}3{M-}{MR}", "2", True),
    ("3{M+}{MR}", "3", True),
    ("3{M-}{MR}", "-3", True),
    ("{MR}", "0", False),
    ("5{MS}2+{MR}=", "7", True),
    ("5{MS}2*{MR}=", "10", True),
    ("5{MS}2+3{MR}=", "7", True),
)


def check(name, got, want, failures):
    if got != want:
        failures.append("%s: got %r, wanted %r" % (name, got, want))


def error_locks(failures):
    calc = run("1/0=")
    check("locked display", calc.display, "Cannot divide by zero", failures)
    for key in "123+-*/=.":
        calc.press(key)
    for key in ("CE", "BS", "NEG", "PCT", "INV", "SQR", "SQRT", "MR", "MS"):
        calc.press(key)
    check("locked until C", calc.display, "Cannot divide by zero", failures)
    calc.press("C")
    check("C unlocks", calc.display, "0", failures)
    calc.press("5")
    check("typing after C", calc.display, "5", failures)


def memory_survives_c(failures):
    calc = run("5{MS}c")
    check("C keeps memory", calc.has_memory, True, failures)
    calc.press("MR")
    check("C then MR", calc.display, "5", failures)


def arithmetic(failures):
    N = engine.Num
    check("0.1 + 0.2", (N.parse("0.1") + N.parse("0.2")).text(), "0.3", failures)
    check("parse -0", N.parse("-0").text(), "0", failures)
    check("trailing zeros", N.parse("1.500").text(), "1.5", failures)
    check("sqrt 4", N.parse("4").sqrt().text(), "2", failures)
    check("sqrt 0.25", N.parse("0.25").sqrt().text(), "0.5", failures)
    check("sqrt 1e-20", N.parse("0.00000000000000000001").sqrt().text(), "0.0000000001", failures)
    check("sqrt 150", N.parse("150").sqrt().text(), "12.24744871391589", failures)
    check("round half up", N.parse("0.00000000000000005").text(), "5.e-17", failures)
    check("digits round up", N.parse("9.9999999999999999").text(), "10", failures)
    check("equal", N.parse("2.50") == N.parse("2.5"), True, failures)
    check("overflow", _raises(lambda: N(1, 20000)), True, failures)


def _raises(fn):
    try:
        fn()
    except engine.CalcError:
        return True
    return False


def unknown_key(failures):
    try:
        engine.new().press("Q")
    except ValueError:
        return
    failures.append("an unknown key should raise ValueError")


def layout_keys_exist(failures):
    calc = engine.new()
    for row in calc.layout:
        for key in row:
            try:
                calc.press(key)
            except ValueError:
                failures.append("layout key %r isn't a key" % (key,))
            calc.press("C")
    for key in calc.memory_keys:
        calc.press(key)


def history_and_state(failures):
    calc = run("5+3=2*4=")
    check("history", calc.history, [("5 + 3 =", "8"), ("2 \u00d7 4 =", "8")], failures)
    check("history skips errors", run("1/0=").history, [], failures)
    check("C keeps history", run("5+3=c").history, [("5 + 3 =", "8")], failures)
    calc = run("1/3=")
    for _ in range(60):
        calc.press("C")
        calc.press("1")
        calc.press("=")
    check("history is capped", len(calc.history), engine.HISTORY_MAX, failures)
    calc = run("1/3={MS}2+2=")
    data = calc.snapshot()
    other = engine.new()
    other.restore(data)
    check("restored history", other.history, calc.history, failures)
    other.press("MR")
    check("restored memory", other.display, "0.3333333333333333", failures)
    other.restore({"memory": "junk", "history": 7})
    check("junk memory", other.has_memory, False, failures)
    check("junk history", other.history, [], failures)
    other.restore({})
    check("empty state", other.snapshot(), {"memory": None, "history": []}, failures)
    calc.clear_history()
    check("clear history", calc.history, [], failures)


def keyboard_and_tiers(failures):
    for name, key in (("7", "7"), ("enter", "="), ("backspace", "BS"), ("escape", "C"), ("delete", "CE"),
                      ("%", "PCT"), ("F9", "NEG"), ("r", "INV"), ("q", "SQR"), ("@", "SQRT"),
                      ("Ctrl+M", "MS"), ("ctrl+r", "MR"), ("ctrl+p", "M+"), ("ctrl+q", "M-"),
                      ("ctrl+l", "MC"), ("ctrl+h", "history")):
        check("keyboard " + name, engine.key_for(name), key, failures)
    check("keyboard unknown", engine.key_for("f1"), None, failures)
    calc = engine.new()
    for name in ("1", "2", "+", "3", "enter"):
        calc.press(engine.key_for(name))
    check("typed on a keyboard", calc.display, "15", failures)
    for size, want in (((319, 240), None), ((320, 239), None), ((160, 128), None), ((320, 240), "standard"),
                       ((479, 600), "standard"), ((480, 319), "standard"), ((480, 320), "full"),
                       ((1024, 600), "full")):
        check("tier %dx%d" % size, engine.tier(*size), want, failures)


def main():
    failures = []
    for text, display, expression in CASES:
        calc = run(text)
        check(text, calc.display, display, failures)
        if expression is not None:
            check(text + " (expression)", calc.expression, expression, failures)
    for text, display, held in MEMORY:
        calc = run(text)
        check(text, calc.display, display, failures)
        check(text + " (memory held)", calc.has_memory, held, failures)
    arithmetic(failures)
    error_locks(failures)
    memory_survives_c(failures)
    unknown_key(failures)
    layout_keys_exist(failures)
    history_and_state(failures)
    keyboard_and_tiers(failures)
    # A check that only passed proves nothing: a wrong expectation must fail.
    probe = []
    check("plant", run("0.1+0.2=").display, "0.30000000000000004", probe)
    if not probe:
        failures.append("the plant didn't fail")
    for line in failures:
        print("FAIL", line)
    total = len(CASES) + len(MEMORY)
    print("%d key sequences, %d failures" % (total, len(failures)))
    return 1 if failures else 0


try:
    import unittest
except ImportError:
    unittest = None
else:

    class EngineTest(unittest.TestCase):
        def test_engine(self):
            self.assertEqual(main(), 0)


if __name__ == "__main__":
    sys.exit(main())
