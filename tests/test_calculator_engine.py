# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Calculator app's engine: key sequences in, display and expression out,
for Standard, Scientific, Programmer and the eight converters.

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


_PLAIN = {"c": "C", "e": "CE", "b": "BS", "n": "NEG"}  # Scientific and the converters
_CHARS_BY_MODE = {"scientific": _PLAIN, "programmer": {"n": "NEG"}}


def keys(text, chars=_CHARS):
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "{":
            j = text.index("}", i)
            out.append(text[i + 1:j])
            i = j + 1
            continue
        out.append(chars.get(ch, ch))
        i += 1
    return out


def run(text, mode="standard", setup=None):
    calc = engine.new(mode)
    if setup:
        setup(calc)
    chars = _CHARS_BY_MODE.get(mode, _PLAIN if mode in engine.CONVERTERS else _CHARS)
    for key in keys(text, chars):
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



# Scientific: (keys, display, expression or None). Braces name a key. Angles
# are degrees until {DEG} is pressed; {2ND} and {HYP} change what sin, cos and
# tan, x2, the root, x^y, 10^x, log and ln mean.
SCIENTIFIC = (
    # Precedence, brackets, repeating "=".
    ("2+3*4=", "14", "2 + 3 × 4 ="),
    ("2*3+4=", "10", None),
    ("10-4-3=", "3", None),
    ("2*3*4=", "24", None),
    ("12/4/3=", "1", None),
    ("2+3*4-5=", "9", None),
    ("(2+3)*4=", "20", "(2 + 3) × 4 ="),
    ("((1+2)*(3+4))=", "21", None),
    ("(1+2=", "3", "(1 + 2) ="),
    ("1+(2*(3+4))=", "15", None),
    ("2*(3+4)*5=", "70", None),
    ("7-(2-1)=", "6", None),
    ("100/(2+3)=", "20", None),
    ("(0.1+0.2)=", "0.3", None),
    ("0.1+0.2=", "0.3", None),
    ("1/3*3=", "1", None),
    ("5=", "5", "5 ="),
    ("5+=", "10", None),
    ("5+==", "15", None),
    ("2*3==", "18", None),
    ("2+3=*4=", "20", None),
    ("2+3=7", "7", ""),
    ("(", "0", "("),
    ("(5", "5", "("),
    ("2+(", "0", "2 + ("),
    ("2+(3", "3", "2 + ("),
    ("(2+3)", "5", "(2 + 3)"),
    ("2(", "2", ""),
    (")", "0", ""),
    ("5+3e4=", "9", None),
    ("5+3c", "0", ""),
    ("1/0=", "Cannot divide by zero", None),
    ("0/0=", "Result is undefined", None),
    ("1+{CE}", "0", "1 +"),
    # Entry: backspace, +/-, exponent, point.
    ("123b", "12", ""),
    ("1b", "0", ""),
    ("5n", "-5", ""),
    ("5nn", "5", ""),
    ("1.2.3", "1.23", ""),
    ("1{EXP}3", "1e+3", ""),
    ("1{EXP}3=", "1,000", None),
    ("1.5{EXP}2=", "150", None),
    ("5{EXP}n3=", "0.005", None),
    ("2{EXP}2*3=", "600", None),
    ("1{EXP}b", "1", ""),
    ("1{EXP}{EXP}2", "1e+2", ""),
    ("1{EXP}12345", "1e+1234", ""),
    ("1234567890123456789", "1,234,567,890,123,456", ""),
    ("5{NEG}", "-5", None),
    # Powers and roots: exact for whole exponents.
    ("2{POW}10=", "1,024", "2 ^ 10 ="),
    ("2{POW}3{POW}2=", "512", None),
    ("2*3{POW}2=", "18", None),
    ("2{POW}3n=", "0.125", None),
    ("1.1{POW}10=", "2.5937424601", None),
    ("2{POW}100=", "1.267650600228229e+30", None),
    ("2{POW}1000=", "1.071508607186267e+301", None),
    ("10{POW}2n=", "0.01", None),
    ("0{POW}0=", "Result is undefined", None),
    ("0{POW}1n=", "Cannot divide by zero", None),
    ("0{POW}5=", "0", None),
    ("2{POW}0.5=", "1.414213562373095", None),
    ("3n{POW}2=", "9", None),
    ("3n{POW}3=", "-27", None),
    ("3n{POW}0.5=", "Invalid input", None),
    ("27{YROOT}3=", "3", None),
    ("16{YROOT}4=", "2", None),
    ("2{YROOT}2=", "1.414213562373095", None),
    ("8n{YROOT}3=", "-2", None),
    ("4n{YROOT}2=", "Invalid input", None),
    ("2{YROOT}3=", "1.25992104989487", None),
    ("5{YROOT}0=", "Invalid input", None),
    ("12{SQR}", "144", "sqr(12)"),
    ("3{2ND}{SQR}", "27", "cube(3)"),
    ("3{CUBE}", "27", None),
    ("144{SQRT}", "12", "√(144)"),
    ("2{SQRT}", "1.414213562373095", None),
    ("64{2ND}{SQRT}", "4", "cbrt(64)"),
    ("2{CBRT}", "1.25992104989487", None),
    ("4{INV}", "0.25", "1/(4)"),
    ("0{INV}", "Cannot divide by zero", None),
    ("5n{ABS}", "5", "abs(-5)"),
    ("{PI}*2=", "6.283185307179586", None),
    ("{E}*{E}=", "7.38905609893065", None),
    ("{PI}", "3.141592653589793", "pi"),
    ("{E}", "2.718281828459045", "e"),
    # Logs and exponentials.
    ("{E}{LN}", "1", "ln(e)"),
    ("1{LN}", "0", None),
    ("10{LN}", "2.30258509299405", None),
    ("0{LN}", "Invalid input", None),
    ("1n{LN}", "Invalid input", None),
    ("1000{LOG}", "3", "log(1000)"),
    ("0.001{LOG}", "-3", None),
    ("2{LOG}", "0.301029995663981", None),
    ("0{LOG}", "Invalid input", None),
    ("0{2ND}{LN}", "1", "e^(0)"),
    ("1{2ND}{LN}", "2.718281828459045", None),
    ("2{2ND}{LN}", "7.38905609893065", None),
    ("2{TEN}", "100", "10^(2)"),
    ("2n{TEN}", "0.01", None),
    ("0.5{TEN}", "3.162277660168379", None),
    ("10{2ND}{TEN}", "1,024", "2^(10)"),
    ("8{2ND}{LOG}", "8", None),
    ("8{LOGY}2=", "3", None),
    ("100{LOGY}10=", "2", None),
    ("8{2ND}{LOG}2=", "3", None),
    ("8{LOGY}1=", "Invalid input", None),
    # Factorial, mod.
    ("0{FACT}", "1", "fact(0)"),
    ("5{FACT}", "120", None),
    ("10{FACT}", "3,628,800", None),
    ("20{FACT}", "2.43290200817664e+18", None),
    ("170{FACT}", "7.257415615307999e+306", None),
    ("1000{FACT}", "4.023872600770938e+2567", None),
    ("1001{FACT}", "Overflow", None),
    ("3.5{FACT}", "Invalid input", None),
    ("1n{FACT}", "Invalid input", None),
    ("10{MOD}3=", "1", "10 mod 3 ="),
    ("10n{MOD}3=", "-1", None),
    ("5.5{MOD}2=", "1.5", None),
    ("5{MOD}0=", "Cannot divide by zero", None),
    ("2+7{MOD}4=", "5", None),
    # Trigonometry in degrees (the default).
    ("0{SIN}", "0", "sin(0)"),
    ("30{SIN}", "0.5", "sin(30)"),
    ("90{SIN}", "1", None),
    ("180{SIN}", "0", None),
    ("270{SIN}", "-1", None),
    ("45{SIN}", "0.707106781186547", None),
    ("30n{SIN}", "-0.5", None),
    ("390{SIN}", "0.5", None),
    ("1000000000030{SIN}", "-0.766044443118978", None),
    ("0{COS}", "1", None),
    ("60{COS}", "0.5", None),
    ("90{COS}", "0", "cos(90)"),
    ("180{COS}", "-1", None),
    ("270{COS}", "0", None),
    ("45{TAN}", "1", "tan(45)"),
    ("0{TAN}", "0", None),
    ("180{TAN}", "0", None),
    ("60{TAN}", "1.73205080756888", None),
    ("90{TAN}", "Cannot divide by zero", None),
    ("270{TAN}", "Cannot divide by zero", None),
    ("30{SIN}*2=", "1", None),
    ("0.5{2ND}{SIN}", "30", "asin(0.5)"),
    ("0.5{2ND}{COS}", "60", None),
    ("1{2ND}{TAN}", "45", None),
    ("1{2ND}{COS}", "0", None),
    ("2{2ND}{SIN}", "Invalid input", None),
    ("2{ACOS}", "Invalid input", None),
    ("0.5{ASIN}", "30", None),
    ("1n{2ND}{SIN}", "-90", None),
    ("1{ATAN}", "45", None),
    # Radians, then gradians.
    ("{DEG}0{SIN}", "0", None),
    ("{DEG}{PI}{SIN}", "0", None),
    ("{DEG}{PI}{COS}", "-1", None),
    ("{DEG}{PI}/2={COS}", "0", None),
    ("{DEG}{PI}/2={TAN}", "Cannot divide by zero", None),
    ("{DEG}1{SIN}", "0.841470984807897", None),
    ("{DEG}1{COS}", "0.54030230586814", None),
    ("{DEG}1{2ND}{TAN}", "0.785398163397448", None),
    ("{DEG}1{2ND}{SIN}", "1.5707963267949", None),
    ("{DEG}{DEG}100{SIN}", "1", None),
    ("{DEG}{DEG}50{SIN}", "0.707106781186547", None),
    ("{DEG}{DEG}200{COS}", "-1", None),
    ("{DEG}{DEG}1{2ND}{SIN}", "100", None),
    ("{DEG}{DEG}{DEG}30{SIN}", "0.5", None),
    # Hyperbolic.
    ("{HYP}0{SIN}", "0", None),
    ("{HYP}1{SIN}", "1.1752011936438", None),
    ("{HYP}0{COS}", "1", None),
    ("{HYP}0{TAN}", "0", None),
    ("{HYP}{2ND}1{SIN}", "0.881373587019543", None),
    ("{HYP}{2ND}1{COS}", "0", None),
    ("{HYP}{2ND}0{TAN}", "0", None),
    ("{HYP}{2ND}1{TAN}", "Invalid input", None),
    ("{SINH}1", "1", ""),
    ("{HYP}{HYP}30{SIN}", "0.5", None),
    # F-E, and the toggles' effect on what is shown.
    ("{FE}1234.5=", "1.2345e+3", None),
    ("{FE}0=", "0.e+0", None),
    ("{FE}{FE}1234.5=", "1,234.5", None),
    ("{FE}0.00012=", "1.2e-4", None),
    ("{FE}1234.5", "1,234.5", ""),
    # Memory.
    ("5{MS}c{MR}", "5", None),
    ("5{MS}3{M+}{MR}", "8", None),
    ("5{MS}3{M-}{MR}", "2", None),
    ("5{MS}2*{MR}=", "10", None),
    ("5{MS}{MC}{MR}", "5", None),
    # Errors lock the keys until C.
    ("1/0=5", "Cannot divide by zero", None),
    ("1/0={SIN}", "Cannot divide by zero", None),
    ("1/0=c5", "5", None),
)

# Programmer: (keys, display, expression or None). Hex digits are plain letters.
PROGRAMMER = (
    # Typing in each base; digits the base lacks do nothing.
    ("255", "255", ""),
    ("255{HEX}", "FF", ""),
    ("{HEX}ff", "FF", ""),
    ("{HEX}ffff", "FFFF", ""),
    ("{HEX}ff{BIN}", "1111 1111", ""),
    ("{HEX}ff{OCT}", "377", ""),
    ("{HEX}ff{DEC}", "255", ""),
    ("{BIN}101", "101", ""),
    ("{BIN}1012", "101", ""),
    ("{BIN}101{DEC}", "5", ""),
    ("{OCT}777", "777", ""),
    ("{OCT}78", "7", ""),
    ("{DEC}a", "0", ""),
    ("{DEC}12a", "12", ""),
    ("{HEX}7{DEC}", "7", ""),
    ("10{HEX}", "A", ""),
    ("{HEX}abcdef", "AB CDEF", ""),
    ("{HEX}0", "0", ""),
    ("{HEX}00ff", "FF", ""),
    ("123{BS}", "12", ""),
    ("1{BS}", "0", ""),
    ("1234567", "1,234,567", ""),
    # Word sizes: typing stops at the range, results wrap in two's complement.
    ("{BYTE}127+1=", "-128", "127 + 1 ="),
    ("{BYTE}25", "25", ""),
    ("{BYTE}255", "25", ""),
    ("{BYTE}{HEX}ff", "FF", ""),
    ("{BYTE}{HEX}ff{DEC}", "-1", ""),
    ("{BYTE}{HEX}fff", "FF", ""),
    ("{BYTE}{HEX}80{DEC}", "-128", ""),
    ("{BYTE}{HEX}7f+1={DEC}", "-128", None),
    ("{BYTE}{HEX}ff+1=", "0", None),
    ("{BYTE}0-1={HEX}", "FF", None),
    ("{BYTE}100*3=", "44", None),
    ("{BYTE}{DEC}100*3=", "44", None),
    ("{WORD}32767+1=", "-32,768", None),
    ("{WORD}65535", "6,553", ""),
    ("{WORD}{HEX}ffff{DEC}", "-1", None),
    ("{DWORD}2147483647+1=", "-2,147,483,648", None),
    ("{DWORD}{HEX}ffffffff{DEC}", "-1", None),
    ("{DWORD}{HEX}100000000", "1000 0000", ""),
    ("9223372036854775807+1=", "-9,223,372,036,854,775,808", None),
    ("9223372036854775808", "922,337,203,685,477,580", ""),
    ("{HEX}ffffffffffffffff{DEC}", "-1", None),
    ("{HEX}ffffffffffffffff+1=", "0", None),
    ("{SIZE}{HEX}ffffffff{DEC}", "-1", None),
    ("{SIZE}{SIZE}{SIZE}127+1=", "-128", None),
    ("{SIZE}{SIZE}{SIZE}{SIZE}127+1=", "128", None),
    ("300{BYTE}", "44", ""),
    ("200{BYTE}", "-56", ""),
    ("{HEX}ff{BYTE}{DEC}", "-1", ""),
    ("{HEX}1ff{BYTE}", "FF", ""),
    ("{BYTE}{HEX}ff{QWORD}{DEC}", "-1", ""),
    # Arithmetic, truncating toward zero.
    ("7/2=", "3", "7 ÷ 2 ="),
    ("7n/2=", "-3", None),
    ("7/2n=", "-3", None),
    ("7n/2n=", "3", None),
    ("7{MOD}3=", "1", "7 Mod 3 ="),
    ("7n{MOD}3=", "-1", None),
    ("7{MOD}3n=", "1", None),
    ("5/0=", "Cannot divide by zero", None),
    ("5{MOD}0=", "Cannot divide by zero", None),
    ("0/0=", "Cannot divide by zero", None),
    ("{BYTE}128n", "-12", None),
    ("{BYTE}128n/1n=", "12", None),
    ("{BYTE}127n-1-1=", "127", None),
    ("{BYTE}{HEX}80/{HEX}ff=", "80", None),
    ("6*7=", "42", None),
    ("100-1=", "99", None),
    ("5n", "-5", "negate(5)"),
    ("5nn", "5", None),
    ("0n", "0", None),
    ("{HEX}5n{DEC}", "-5", None),
    ("{HEX}5n", "FFFF FFFF FFFF FFFB", None),
    ("{BYTE}{HEX}5n", "FB", None),
    # Precedence: * / Mod, then + -, then shifts, And, Xor, Or.
    ("2+3*4=", "14", None),
    ("(2+3)*4=", "20", "(2 + 3) × 4 ="),
    ("2*(3+4)=", "14", None),
    ("1{LSH}2+1=", "8", None),
    ("6{AND}3{OR}8=", "10", None),
    ("1{OR}6{AND}3=", "3", None),
    ("6{XOR}3{AND}1=", "7", None),
    ("1{OR}2{XOR}3=", "1", None),
    ("100-10-10=", "80", None),
    ("100/10/5=", "2", None),
    ("5+=", "10", None),
    ("5+==", "15", None),
    ("7{AND}=", "7", None),
    # Bitwise.
    ("{HEX}ff{AND}f0=", "F0", "FF AND F0 ="),
    ("{HEX}f0{OR}f=", "FF", None),
    ("{HEX}ff{XOR}f=", "F0", None),
    ("{HEX}ff{XOR}ff=", "0", None),
    ("{BYTE}{HEX}f{NOT}", "F0", "not(F)"),
    ("{BYTE}{HEX}0{NOT}", "FF", None),
    ("{BYTE}{HEX}ff{NOT}", "0", None),
    ("0{NOT}", "-1", None),
    ("5{NOT}", "-6", None),
    ("{HEX}0{NOT}", "FFFF FFFF FFFF FFFF", None),
    ("{BYTE}{HEX}ff{NAND}f=", "F0", "FF NAND F ="),
    ("{BYTE}{HEX}ff{NAND}ff=", "0", None),
    ("{BYTE}{HEX}f0{NOR}f=", "0", "F0 NOR F ="),
    ("{BYTE}{HEX}0{NOR}0=", "FF", None),
    ("{HEX}ff{NAND}f=", "FFFF FFFF FFFF FFF0", None),
    ("{BIN}1100{AND}1010=", "1000", None),
    ("{BIN}1100{OR}1010=", "1110", None),
    ("{BIN}1100{XOR}1010=", "110", None),
    # Shifts: Lsh fills with zeros, Rsh keeps the sign.
    ("1{LSH}4=", "16", "1 << 4 ="),
    ("1{LSH}0=", "1", None),
    ("256{RSH}4=", "16", "256 >> 4 ="),
    ("{BYTE}1{LSH}7=", "-128", None),
    ("{BYTE}1{LSH}8=", "0", None),
    ("{BYTE}{HEX}80{RSH}1={DEC}", "-64", None),
    ("{BYTE}{HEX}80{RSH}7={DEC}", "-1", None),
    ("{BYTE}{HEX}80{RSH}9={DEC}", "-1", None),
    ("{BYTE}{HEX}40{RSH}9={DEC}", "0", None),
    ("5n{RSH}1=", "-3", None),
    ("1{LSH}63=", "-9,223,372,036,854,775,808", None),
    ("1{LSH}64=", "0", None),
    ("1{LSH}1n=", "Invalid input", None),
    ("{HEX}f{LSH}4=", "F0", None),
    # Memory and clearing.
    ("5{MS}c{MR}", "5", None),
    ("{HEX}ff{MS}{DEC}{C}{MR}", "255", None),
    ("5{MS}3{M+}{MR}", "8", None),
    ("5{MS}3{M-}{MR}", "2", None),
    ("{BYTE}127{MS}1{M+}{MR}", "-128", None),
    ("5+3{CE}4=", "9", None),
    ("5+3{C}", "0", ""),
    ("1/0=5", "Cannot divide by zero", None),
    ("1/0={C}5", "5", None),
)

# Converters: (kind, from unit, to unit, keys typed in the first field, what
# the second shows). Factors are exact, so most of these are whole numbers
# or the decimal in the standard.
CONVERSIONS = (
    ("length", "Feet", "Meters", "1", "0.3048"),
    ("length", "Meters", "Feet", "1", "3.280839895013123"),
    ("length", "Inches", "Meters", "1", "0.0254"),
    ("length", "Inches", "Feet", "12", "1"),
    ("length", "Yards", "Feet", "1", "3"),
    ("length", "Miles", "Kilometers", "1", "1.609344"),
    ("length", "Miles", "Feet", "1", "5,280"),
    ("length", "Nautical miles", "Meters", "1", "1,852"),
    ("length", "Centimeters", "Millimeters", "1", "10"),
    ("length", "Kilometers", "Meters", "1.5", "1,500"),
    ("length", "Meters", "Nanometers", "1", "1,000,000,000"),
    ("length", "Meters", "Meters", "7", "7"),
    ("length", "Feet", "Meters", "0", "0"),
    ("length", "Feet", "Meters", "3n", "-0.9144"),
    ("length", "Feet", "Meters", "0.5", "0.1524"),
    ("weight", "Pounds", "Kilograms", "1", "0.45359237"),
    ("weight", "Kilograms", "Pounds", "1", "2.204622621848776"),
    ("weight", "Ounces", "Pounds", "16", "1"),
    ("weight", "Stone", "Pounds", "1", "14"),
    ("weight", "Short tons (US)", "Pounds", "1", "2,000"),
    ("weight", "Long tons (UK)", "Pounds", "1", "2,240"),
    ("weight", "Grams", "Kilograms", "1000", "1"),
    ("weight", "Metric tons", "Kilograms", "1", "1,000"),
    ("weight", "Carats", "Milligrams", "1", "200"),
    ("temperature", "Celsius", "Fahrenheit", "100", "212"),
    ("temperature", "Celsius", "Fahrenheit", "0", "32"),
    ("temperature", "Celsius", "Fahrenheit", "37", "98.6"),
    ("temperature", "Celsius", "Fahrenheit", "40n", "-40"),
    ("temperature", "Fahrenheit", "Celsius", "32", "0"),
    ("temperature", "Fahrenheit", "Celsius", "212", "100"),
    ("temperature", "Fahrenheit", "Celsius", "40n", "-40"),
    ("temperature", "Celsius", "Kelvin", "0", "273.15"),
    ("temperature", "Kelvin", "Celsius", "0", "-273.15"),
    ("temperature", "Kelvin", "Celsius", "273.15", "0"),
    ("temperature", "Fahrenheit", "Kelvin", "212", "373.15"),
    ("temperature", "Kelvin", "Fahrenheit", "0", "-459.67"),
    ("temperature", "Celsius", "Celsius", "21.5", "21.5"),
    ("volume", "Gallons (US)", "Liters", "1", "3.785411784"),
    ("volume", "Gallons (US)", "Quarts (US)", "1", "4"),
    ("volume", "Gallons (US)", "Pints (US)", "1", "8"),
    ("volume", "Gallons (US)", "Cups (US)", "1", "16"),
    ("volume", "Gallons (US)", "Fluid ounces (US)", "1", "128"),
    ("volume", "Gallons (US)", "Tablespoons (US)", "1", "256"),
    ("volume", "Gallons (US)", "Teaspoons (US)", "1", "768"),
    ("volume", "Liters", "Milliliters", "1", "1,000"),
    ("volume", "Cubic meters", "Liters", "1", "1,000"),
    ("volume", "Cubic feet", "Liters", "1", "28.316846592"),
    ("volume", "Cubic feet", "Cubic inches", "1", "1,728"),
    ("volume", "Cubic yards", "Cubic feet", "1", "27"),
    ("volume", "Gallons (UK)", "Liters", "1", "4.54609"),
    ("area", "Acres", "Square meters", "1", "4,046.8564224"),
    ("area", "Hectares", "Square meters", "1", "10,000"),
    ("area", "Square miles", "Acres", "1", "640"),
    ("area", "Square feet", "Square inches", "1", "144"),
    ("area", "Square yards", "Square feet", "1", "9"),
    ("area", "Square kilometers", "Hectares", "1", "100"),
    ("speed", "Kilometers per hour", "Meters per second", "36", "10"),
    ("speed", "Miles per hour", "Kilometers per hour", "1", "1.609344"),
    ("speed", "Knots", "Kilometers per hour", "1", "1.852"),
    ("speed", "Meters per second", "Kilometers per hour", "1", "3.6"),
    ("speed", "Mach", "Meters per second", "1", "340.3"),
    ("speed", "Feet per second", "Miles per hour", "88", "60"),
    ("time", "Hours", "Minutes", "1", "60"),
    ("time", "Days", "Hours", "1", "24"),
    ("time", "Weeks", "Days", "1", "7"),
    ("time", "Years", "Days", "1", "365"),
    ("time", "Minutes", "Seconds", "1", "60"),
    ("time", "Milliseconds", "Seconds", "1500", "1.5"),
    ("time", "Seconds", "Microseconds", "1", "1,000,000"),
    ("data", "Bytes", "Bits", "1", "8"),
    ("data", "Nibbles", "Bits", "1", "4"),
    ("data", "Kilobytes", "Bytes", "1", "1,000"),
    ("data", "Kibibytes", "Bytes", "1", "1,024"),
    ("data", "Megabytes", "Kilobytes", "1", "1,000"),
    ("data", "Mebibytes", "Kibibytes", "1", "1,024"),
    ("data", "Gigabytes", "Megabytes", "1", "1,000"),
    ("data", "Gibibytes", "Mebibytes", "1", "1,024"),
    ("data", "Terabytes", "Gigabytes", "1", "1,000"),
    ("data", "Tebibytes", "Gibibytes", "1", "1,024"),
    ("data", "Pebibytes", "Tebibytes", "1", "1,024"),
    ("data", "Petabytes", "Terabytes", "1", "1,000"),
    ("data", "Kilobits", "Bits", "1", "1,000"),
    ("data", "Kibibits", "Bits", "1", "1,024"),
    ("data", "Mebibits", "Kibibits", "1", "1,024"),
    ("data", "Kilobytes", "Kilobits", "1", "8"),
    ("data", "Megabytes", "Mebibytes", "1", "0.95367431640625"),
)

# Typing in a converter's active field: (kind, keys, first field, second field).
CONVERTER_KEYS = (
    ("length", "", "0", "0"),
    ("length", "1", "1", "3.280839895013123"),
    ("length", "12", "12", "39.37007874015748"),
    ("length", "1.5", "1.5", "4.921259842519685"),
    ("length", "1.", "1.", "3.280839895013123"),
    ("length", "0.5", "0.5", "1.640419947506562"),
    ("length", "1b", "0", "0"),
    ("length", "12b", "1", "3.280839895013123"),
    ("length", "123e", "0", "0"),
    ("length", "123c", "0", "0"),
    ("length", "5n", "-5", "-16.40419947506562"),
    ("length", "5nn", "5", "16.40419947506562"),
    ("length", "0n", "0", "0"),
    ("length", "1234567890123456", "1,234,567,890,123,456", "4,050,419,587,019,213"),
    ("length", "12345678901234567", "1,234,567,890,123,456", None),
    ("length", "1.2.3", "1.23", None),
    ("length", "007", "7", None),
)


def _typed(text):
    """What the first field shows for the keys *text*: the digits, with commas."""
    neg = "n" in text
    body = text.replace("n", "")
    whole, point, frac = body.partition(".")
    out = ""
    while len(whole) > 3:
        out = "," + whole[-3:] + out
        whole = whole[:-3]
    return ("-" if neg else "") + whole + out + point + frac


def convert(kind, a, b, text):
    """The two fields after typing *text* with *a* in the first and *b* in the second."""
    calc = engine.new(kind)
    calc.set_unit(0, a)
    calc.set_unit(1, b)
    for key in keys(text, _PLAIN):
        calc.press(key)
    return calc.text(0), calc.text(1)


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




def registry(failures):
    check("modes", sorted(engine.MODES), sorted(
        ["standard", "scientific", "programmer", "length", "weight", "temperature", "volume", "area", "speed", "time", "data"]),
        failures)
    check("menu", [(h, list(m)) for h, m in engine.MENU], [
        (None, ["standard", "scientific", "programmer"]),
        ("Converter", ["length", "weight", "temperature", "volume", "area", "speed", "time", "data"])], failures)
    check("converter titles", [engine.MODES[m].title for m in engine.MENU[1][1]],
          ["Length", "Weight and mass", "Temperature", "Volume", "Area", "Speed", "Time", "Data"], failures)
    check("titles", [engine.new(m).title for m in ("standard", "scientific", "programmer")],
          ["Standard", "Scientific", "Programmer"], failures)


def layouts(failures):
    """Every key a layout shows works, and its label is something to draw."""
    for name in engine.MODES:
        calc = engine.new(name)
        rows = calc.layout
        check(name + " rows are as wide as the first", [len(r) for r in rows], [len(rows[0])] * len(rows), failures)
        for row in rows:
            for key in row:
                try:
                    calc.press(key)
                except ValueError:
                    failures.append("%s: layout key %r isn't a key" % (name, key))
                calc.press("C")
                if not calc.label(key):
                    failures.append("%s: key %r has no label" % (name, key))
                if not calc.accepts(key):
                    failures.append("%s: accepts() refuses layout key %r" % (name, key))
        for key in calc.memory_keys:
            calc.press(key)
        for bad in ("Q", "nope", ""):
            try:
                calc.press(bad)
            except ValueError:
                continue
            failures.append("%s: press(%r) should raise ValueError" % (name, bad))
    check("scientific is 5 wide", len(engine.new("scientific").layout[0]), 5, failures)
    check("programmer is 6 wide", len(engine.new("programmer").layout[0]), 6, failures)
    check("converter is 3 wide", len(engine.new("length").layout[0]), 3, failures)


def scientific_toggles(failures):
    calc = engine.new("scientific")
    check("label sin", calc.label("SIN"), "sin", failures)
    check("label sin 2nd", (calc.press("2ND"), calc.label("SIN"))[1], "sin^{-1}", failures)
    check("2nd is on", calc.toggled("2ND"), True, failures)
    check("label sqr 2nd", calc.label("SQR"), "x^{3}", failures)
    check("label log 2nd", calc.label("LOG"), "log_{y}x", failures)
    calc.press("HYP")
    check("label sinh 2nd", calc.label("SIN"), "sinh^{-1}", failures)
    calc.press("2ND")
    calc.press("HYP")
    check("both off", (calc.toggled("2ND"), calc.toggled("HYP"), calc.label("SIN")), (False, False, "sin"), failures)
    check("angle label", [calc.label("DEG")] + [(calc.press("DEG"), calc.label("DEG"))[1] for _ in range(3)],
          ["DEG", "RAD", "GRAD", "DEG"], failures)
    calc.press("(")
    calc.press("(")
    check("bracket depth label", calc.label("("), "(2", failures)
    check("depth", calc.depth, 2, failures)
    calc.press("C")
    check("C closes brackets", (calc.depth, calc.label("(")), (0, "("), failures)
    calc.press("FE")
    check("F-E toggled", calc.toggled("FE"), True, failures)
    calc.press("C")
    check("C keeps F-E", calc.toggled("FE"), True, failures)
    calc.press("2ND")
    calc.press("C")
    check("C keeps 2nd", calc.toggled("2ND"), True, failures)
    # Layout shows the same keys with and without 2nd: only labels change.
    for key in ("SIN", "SQR", "SQRT", "POW", "TEN", "LOG", "LN"):
        calc.press("C")
        calc.press("2")
        calc.press(key)
        if calc.error is not None and calc.error != engine.INVALID:
            failures.append("2nd %s: %s" % (key, calc.error))
    # Angle mode survives a restart.
    calc = engine.new("scientific")
    calc.press("DEG")
    other = engine.new("scientific")
    other.restore(calc.snapshot())
    check("angle restored", other.angle, "RAD", failures)
    other.restore({"angle": "junk"})
    check("junk angle", other.angle, "DEG", failures)


def programmer_state(failures):
    calc = engine.new("programmer")
    check("labels", [calc.label("a"), calc.label("SIZE"), calc.label("LSH"), calc.label("NAND")],
          ["A", "QWORD", "Lsh", "Nand"], failures)
    check("sizes cycle", [(calc.press("SIZE"), calc.label("SIZE"))[1] for _ in range(4)],
          ["DWORD", "WORD", "BYTE", "QWORD"], failures)
    for key in "0123456789abcdef":
        check("DEC enables " + key, calc.enabled(key), key in "0123456789", failures)
    calc.press("HEX")
    check("HEX enables f", calc.enabled("f"), True, failures)
    calc.press("OCT")
    check("OCT enables 7, not 8", (calc.enabled("7"), calc.enabled("8"), calc.enabled("a")), (True, False, False), failures)
    calc.press("BIN")
    check("BIN enables 1, not 2", (calc.enabled("1"), calc.enabled("2")), (True, False), failures)
    check("toggled base", [calc.toggled(k) for k in ("HEX", "DEC", "OCT", "BIN")], [False, False, False, True], failures)
    calc = run("255", "programmer")
    check("lines", calc.lines, (("HEX", "FF", False), ("DEC", "255", True), ("OCT", "377", False),
                                ("BIN", "1111 1111", False)), failures)
    calc = run("{BYTE}{HEX}ff", "programmer")
    check("lines signed", [t for _, t, _ in calc.lines], ["FF", "-1", "377", "1111 1111"], failures)
    check("lines in an error", [t for _, t, _ in run("1/0=", "programmer").lines], ["", "", "", ""], failures)
    check("lines while typing", [t for _, t, _ in run("{HEX}ff", "programmer").lines], ["FF", "255", "377", "1111 1111"], failures)
    check("error disables", run("1/0=", "programmer").enabled("5"), False, failures)
    check("error leaves C", run("1/0=", "programmer").enabled("C"), True, failures)
    check("word name", run("{WORD}", "programmer").word, "WORD", failures)
    check("history in hex", run("{HEX}ff+1=", "programmer").history, [("FF + 1 =", "0x100")], failures)
    check("history in dec", run("2+3=", "programmer").history, [("2 + 3 =", "5")], failures)
    check("history in bin", run("{BIN}11+1=", "programmer").history, [("11 + 1 =", "0b100")], failures)
    check("history in oct", run("{OCT}7+1=", "programmer").history, [("7 + 1 =", "0o10")], failures)
    calc = run("{HEX}ff+1={DEC}{BYTE}", "programmer")
    other = engine.new("programmer")
    other.restore(run("{BYTE}{HEX}ff{MS}{DEC}", "programmer").snapshot())
    check("restored word", other.bits, 8, failures)
    check("restored base", other.base, 10, failures)
    other.press("MR")
    check("restored memory", other.display, "-1", failures)


def recalling(failures):
    calc = run("2+3=")
    calc.press("C")
    calc.recall("5")
    check("standard recall", calc.display, "5", failures)
    calc.press("+")
    calc.press("1")
    calc.press("=")
    check("standard recall then add", calc.display, "6", failures)
    calc = run("9999999999999999+1=")
    calc.recall("1.e+16")
    check("recall of an exponent", calc.display, "1.e+16", failures)
    calc = run("2+3=", "scientific")
    calc.recall(calc.history[-1][1])
    check("scientific recall", (calc.display, calc.expression), ("5", ""), failures)
    calc.press("*")
    calc.press("2")
    calc.press("=")
    check("scientific recall then times", calc.display, "10", failures)
    calc = run("1{EXP}20=", "scientific")
    calc.recall(calc.history[-1][1])
    check("scientific recall of an exponent", calc.display, "1.e+20", failures)
    calc = run("{HEX}ff+1=", "programmer")
    calc.recall(calc.history[-1][1])
    check("programmer recall hex", calc.display, "100", failures)
    calc.press("DEC")
    check("programmer recall value", calc.display, "256", failures)
    calc.recall("-5")
    check("programmer recall negative", calc.display, "-5", failures)
    calc.press("BYTE")
    calc.recall("300")
    check("programmer recall wraps", calc.display, "44", failures)
    calc = run("1/0=", "scientific")
    calc.recall("7")
    check("no recall in an error", calc.display, "Cannot divide by zero", failures)
    calc = engine.new("length")
    calc.recall("7")
    check("converter ignores recall", calc.display, "0", failures)


def memory_and_history(failures):
    for mode, text in (("scientific", "2+3=2*4={MS}"), ("programmer", "{HEX}f+1=2*4={MS}")):
        calc = run(text, mode)
        other = engine.new(mode)
        other.restore(calc.snapshot())
        check(mode + " history restored", other.history, calc.history, failures)
        check(mode + " memory restored", other.memory, calc.memory, failures)
        other.restore({"memory": "junk", "history": 7})
        check(mode + " junk", (other.has_memory, other.history), (False, []), failures)
        calc.clear_history()
        check(mode + " clear history", calc.history, [], failures)
        check(mode + " keeps memory", calc.has_memory, True, failures)
    calc = engine.new("scientific")
    for _ in range(60):
        for key in "C1+1=":
            calc.press(key)
    check("scientific history capped", len(calc.history), engine.HISTORY_MAX, failures)
    check("scientific history", run("2+3*4=", "scientific").history, [("2 + 3 × 4 =", "14")], failures)
    check("history skips errors", run("1/0=", "scientific").history, [], failures)
    check("history of a repeat", run("2+3==", "scientific").history, [("2 + 3 =", "5"), ("5 + 3 =", "8")], failures)


def converter_state(failures):
    calc = engine.new("length")
    check("converter defaults", calc.fields, (("0", "Meters", True), ("0", "Feet", False)), failures)
    check("converter display", (calc.display, calc.expression, calc.has_memory, calc.memory_keys), ("0", "", False, ()), failures)
    for key in "12":
        calc.press(key)
    check("typed", calc.fields[1][0], "39.37007874015748", failures)
    calc.focus(1)
    check("focus 1", (calc.display, calc.fields[1][2]), ("39.37007874015748", True), failures)
    check("other follows", calc.fields[0][0], "12", failures)
    calc.press("5")
    check("typing replaces after focus", (calc.fields[1][0], calc.fields[0][0]), ("5", "1.524"), failures)
    calc.press("FIELD")
    check("FIELD swaps", (calc.active, calc.display), (0, "1.524"), failures)
    calc.press("FIELD1")
    calc.press("FIELD0")
    check("FIELD0", calc.active, 0, failures)
    calc.press("1")
    calc.set_unit(1, "Inches")
    check("changing a unit converts the other", calc.fields[1], ("39.37007874015748", "Inches", False), failures)
    calc.set_unit(0, "Feet")
    check("changing the active unit keeps its number", calc.fields, (("1", "Feet", True), ("12", "Inches", False)), failures)
    calc.set_unit(1, 0)
    check("unit by position", calc.fields[1][1], "Nanometers", failures)
    try:
        calc.set_unit(0, 99)
    except ValueError:
        pass
    else:
        failures.append("an unknown unit should raise ValueError")
    other = engine.new("length")
    other.restore(calc.snapshot())
    check("units restored", [u for _, u, _ in other.fields], ["Feet", "Nanometers"], failures)
    other.restore({"units": ["Nope", "Miles"]})
    check("junk units", [u for _, u, _ in other.fields][0], "Feet", failures)
    calc = engine.new("temperature")
    calc.press("C")
    check("temperature units", calc.units, ("Celsius", "Fahrenheit", "Kelvin"), failures)
    for key in ("1", "0", "0", "NEG"):
        calc.press(key)
    check("negative temperature", calc.fields[1][0], "-148", failures)
    calc = engine.new("data")
    check("data has bits and bytes with SI and binary prefixes",
          all(u in calc.units for u in ("Bits", "Bytes", "Kilobytes", "Kibibytes", "Gigabytes", "Gibibytes", "Petabytes")),
          True, failures)
    check("data starts at megabytes", [u for _, u, _ in calc.fields], ["Megabytes", "Mebibytes"], failures)
    calc.press("1")
    calc.press("5")
    for _ in range(20):
        calc.press("0")
    check("entry stops at 16 digits", calc.display, "1,500,000,000,000,000", failures)
    calc.press("BS")
    check("backspace", calc.display, "150,000,000,000,000", failures)


def unit_tables(failures):
    """Every unit converts to every other and back to what it was."""
    N = engine.Num
    for kind in engine.CONVERTERS:
        calc = engine.new(kind)
        units = calc.units
        check(kind + " names are distinct", len(set(units)), len(units), failures)
        check(kind + " defaults exist", [u in units for u in engine.CONVERTERS[kind][1]], [True, True], failures)
        for a in range(len(units)):
            for b in range(len(units)):
                there = calc._convert(N.parse("1"), a, b)
                back = calc._convert(there, b, a)
                if back.text() != "1":
                    failures.append("%s: 1 %s to %s and back is %s" % (kind, units[a], units[b], back.text()))
                if kind != "temperature" and (there.m <= 0):
                    failures.append("%s: 1 %s in %s isn't positive" % (kind, units[a], units[b]))
        for a in range(len(units)):
            check(kind + " same unit " + units[a], calc._convert(N.parse("7.25"), a, a), N.parse("7.25"), failures)


def modifier_free_keyboard(failures):
    """Keyboard names per mode: the same keys do different things."""
    sci = engine.new("scientific")
    prog = engine.new("programmer")
    conv = engine.new("length")
    for name, calc, want in (
        ("7", sci, "7"), ("enter", sci, "="), ("(", sci, "("), (")", sci, ")"), ("!", sci, "FACT"), ("^", sci, "POW"),
        ("p", sci, "PI"), ("n", sci, "LN"), ("l", sci, "LOG"), ("s", sci, "SIN"), ("o", sci, "COS"), ("t", sci, "TAN"),
        ("v", sci, "FE"), ("x", sci, "EXP"), ("d", sci, "MOD"), ("%", sci, "MOD"), ("r", sci, "INV"), ("q", sci, "SQR"),
        ("@", sci, "SQRT"), ("#", sci, "CUBE"), ("escape", sci, "C"), ("ctrl+l", sci, "MC"), ("ctrl+h", sci, "history"),
        ("a", prog, "a"), ("f", prog, "f"), ("c", prog, "c"), ("escape", prog, "C"), ("%", prog, "MOD"), ("&", prog, "AND"),
        ("|", prog, "OR"), ("^", prog, "XOR"), ("~", prog, "NOT"), ("<", prog, "LSH"), (">", prog, "RSH"),
        ("F5", prog, "HEX"), ("f6", prog, "DEC"), ("f7", prog, "OCT"), ("f8", prog, "BIN"), ("f12", prog, "QWORD"),
        ("f2", prog, "DWORD"), ("f3", prog, "WORD"), ("f4", prog, "BYTE"), ("r", prog, None), ("@", prog, None),
        ("5", conv, "5"), (".", conv, "."), ("backspace", conv, "BS"), ("delete", conv, "CE"), ("tab", conv, "FIELD"),
        ("+", conv, None), ("r", conv, None), ("f9", conv, "NEG"),
    ):
        check("keyboard %s in %s" % (name, calc.title), engine.key_for(name, calc), want, failures)
    # Whatever a mode's keyboard gives, the mode takes.
    for calc in (sci, prog, conv, engine.new()):
        names = list(engine.KEYBOARD) + list(calc.keyboard)
        for name in names:
            key = engine.key_for(name, calc)
            if key is None or key == "history":
                continue
            try:
                calc.press(key)
            except ValueError:
                failures.append("%s: keyboard %r gives %r, which isn't a key" % (calc.title, name, key))
            calc.press("C")
    calc = engine.new("programmer")
    calc.press("HEX")
    for name in ("f", "f", "enter"):
        key = engine.key_for(name, calc)
        calc.press(key)
    check("typed on a keyboard", calc.display, "FF", failures)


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
    for text, display, expression in SCIENTIFIC:
        calc = run(text, "scientific")
        check("scientific " + text, calc.display, display, failures)
        if expression is not None:
            check("scientific %s (expression)" % text, calc.expression, expression, failures)
    for text, display, expression in PROGRAMMER:
        calc = run(text, "programmer")
        check("programmer " + text, calc.display, display, failures)
        if expression is not None:
            check("programmer %s (expression)" % text, calc.expression, expression, failures)
    for kind, a, b, text, want in CONVERSIONS:
        check("%s: %s %s to %s" % (kind, text, a, b), convert(kind, a, b, text)[1], want, failures)
        check("%s: %s %s typed" % (kind, text, a), convert(kind, a, b, text)[0], _typed(text), failures)
    for kind, text, first, second in CONVERTER_KEYS:
        got = convert(kind, "Meters", "Feet", text)
        check("converter keys %r" % text, got[0], first, failures)
        if second is not None:
            check("converter keys %r (second)" % text, got[1], second, failures)
    registry(failures)
    layouts(failures)
    scientific_toggles(failures)
    programmer_state(failures)
    recalling(failures)
    memory_and_history(failures)
    converter_state(failures)
    unit_tables(failures)
    modifier_free_keyboard(failures)
    # A check that only passed proves nothing: a wrong expectation must fail.
    for name, got, want in (
        ("standard", run("0.1+0.2=").display, "0.30000000000000004"),
        ("scientific", run("30{SIN}", "scientific").display, "0.49999999999999994"),
        ("programmer", run("{BYTE}127+1=", "programmer").display, "128"),
        ("converter", convert("length", "Feet", "Meters", "1")[1], "0.30479999999999996"),
    ):
        probe = []
        check("plant", got, want, probe)
        if not probe:
            failures.append("the %s plant didn't fail" % name)
    for line in failures:
        print("FAIL", line)
    total = len(CASES) + len(MEMORY) + len(SCIENTIFIC) + len(PROGRAMMER) + len(CONVERSIONS) + len(CONVERTER_KEYS)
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
