# Use the calculator

Calculator is a Windows-style calculator on Home's Desk tab. It has three modes,
Standard, Scientific and Programmer, and eight unit converters, and it keeps its
memory and history through a restart. You can work it by touch or from a
keyboard.

![Calculator in Standard mode on a 1024 x 600 screen, with the history beside the keys](../screenshots/calculator-standard.png)

## What the screen shows

What you get depends on the screen's size:

| Screen | What Calculator shows |
|---|---|
| Under 320 x 240 | A message that the screen is too small. |
| 320 x 240 up to under 480 x 320 | Standard only, with no mode menu. |
| 480 x 320 and up | Everything: Standard, Scientific, Programmer and the converters. |

On a screen at least 900 pixels wide the history sits beside the keys. On a
smaller one it opens over them: tap the history icon at the top, or press
Ctrl+H.

## Modes

On a big enough screen, tap the menu at the top left and pick one.

- **Standard** has the four operations, percent, 1/x, x squared, the square
  root, and a sign change. Typing replaces the display, `=` again repeats the
  last operation, **CE** clears what you're typing and **C** clears everything.
- **Scientific** adds sin, cos and tan (with a hyperbolic and an inverse
  form), log and ln, powers, factorial, pi and brackets, so you can type a whole
  expression and see it above the answer.
- **Programmer** shows the number in hexadecimal, decimal, octal and binary at
  once, with the logic keys (And, Or, Xor, Not, Nand, Nor and the shifts) and a
  word size from byte up to 64 bits, which the key at the top left changes.

![Calculator in Scientific mode](../screenshots/calculator-scientific.png)

## Converters

The same menu lists eight converters: Length, Weight and mass, Temperature,
Volume, Area, Speed, Time and Data. Type a value, then pick the unit it's in from
the first list and the unit you want from the second. The answer updates as you
type.

## Memory and history

**MC**, **MR**, **M+**, **M-** and **MS** clear, recall, add to, subtract from
and store to the memory. Each mode has its own memory and its own history, and
both are saved on the board, so they're there when you open Calculator again. If
the board can't write the file (a read-only card, say), the line above the
result says so once, and the arithmetic carries on.
Tap a line in the history to bring its result back to the display. **Clear**
empties the history.

## Keyboard

The keys work as they do on a computer.

| Key | What it does |
|---|---|
| Digits, `+ - * / . =`, Enter | Type and calculate. |
| Backspace | Deletes the last digit. |
| Esc, Delete | **C** and **CE**. |
| `%`, `R`, `Q`, `@` | Percent, 1/x, x squared, the square root. |
| F9 | Changes the sign. |
| Ctrl+L, Ctrl+R, Ctrl+P, Ctrl+Q, Ctrl+M | **MC**, **MR**, **M+**, **M-**, **MS**. |
| Ctrl+H | Opens the history on a screen with no side panel. |

Scientific adds `S`, `O` and `T` for sin, cos and tan, `L` and `N` for log and
ln, `P` for pi, and `!`, `^` and brackets. Programmer types `A` to `F`, uses
`& | ^ ~ < >` for the logic keys, and F5 to F8 for hexadecimal, decimal, octal
and binary.

Keys with Ctrl or F9 need a firmware or host that passes them to the app; on one
that doesn't, the digits, operators and letters still work.
