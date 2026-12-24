![Chess in a window in the Walnut theme: White's bishop has just taken on f7 with check, Black's king glows red and its one move is dotted](docs/images/chess-walnut-800x480.png)

# Chess

Chess is the PyDevices app that plays chess on a touch screen, against its
own engine at five levels, or against a friend on the same network or from a
browser page over Bluetooth. The
pieces are carved and lit Staunton pieces drawn from SVG, on a wood or
marble board, and moves slide, captures fade and a king in check glows.

Runs on: a board with a touch screen of 320 x 240 or larger and a firmware
with `svgio`, desktop MicroPython under Home, and Windows or Linux with
CPython.

## Install

On a board:

```python
import omip
omip.install("github:PyDevices/apps/apps/chess")
```

Home then lists it under Games. On a computer, install the apps and run it
from a clone of this repository:

```text
pip install --pre omnipython-apps
python apps/chess/tools/run_desktop.py
```

That opens an 800 x 480 window; set `OMNIPYTHON_WIDTH` and
`OMNIPYTHON_HEIGHT` first for another size.

## Play

Tap a piece to see where it can go, then tap the square. A pawn that
reaches the last row asks what it becomes. Every rule is kept: castling, en
passant, check, checkmate, stalemate, and the draws by the fifty-move rule,
threefold repetition and too little material to mate.

New starts again. Undo takes back your last move and the engine's answer.
Flip turns the board round, and against the engine swaps sides with it.
Theme steps through Walnut, Rosewood and Marble. The level button names
the engine's level and steps to the next. The app remembers the game, the
level and the theme.

![The same position in the Marble theme](docs/images/chess-marble-800x480.png)

## The engine's levels

| Level | How it plays | Answers in, on an ESP32-S3 |
|---|---|---|
| Beginner | Its moves' first impressions, with plenty of noise: it leaves pieces hanging. | 0.1 s |
| Novice | Its own move and what it wins, with some noise. | 0.2 to 0.3 s |
| Casual | Its move and your best answer, with a little noise. | 1 to 3 s |
| Club | Three half-moves deep, within 4 seconds. | 3.5 to 4.3 s |
| Strong | As deep as 5 seconds allows. | 3.4 to 5.3 s |

![Chess on a 240 x 320 board in the Marble theme, against Casual, which answered in 1.4 seconds](docs/images/chess-marble-240x320.png)

The times are from a LILYGO T-HMI. A board looks at a few hundred positions
a second, so there Club and Strong see about as far; on a computer Strong
looks five or six half-moves deep in under three seconds. The engine thinks in
the background, so the screen keeps moving while it does.

The engine is a port of [p4wn](https://github.com/douglasbagnall/p4wn), which
its authors dedicated to the public domain. [NOTICE](NOTICE) has where it
came from and what changed.

## Play a friend

Tap Friend. Chess lists the other Chess apps on the network, a board or a
computer, and you tap one to ask it for a game. Whoever asks plays White;
the other screen asks whether to play. Then each move shows on both
screens. In a friend game Undo becomes Resign, and Leave goes back to the
engine.

Both have to be on the same network: Chess finds the others by SSDP and
mDNS, which a router doesn't pass between networks, and then plays over a
direct UDP link. A board takes UDP port 47811, a computer any free port. A
board needs a firmware with OmniPython 0.8.2 or later, whose medialink
finds peers by SSDP.

## Play from a browser page

In a browser page, Friend opens the browser's Bluetooth list, which shows the
boards and computers nearby with Chess open. Pick one: it asks whether to
play, and the page plays White. Once you tap Friend on a board or computer,
it waits for a page over Bluetooth LE as well as for friends on the network,
until you close Chess, and Windows shows in the list under the PC's Bluetooth
name. A board sending its picture to a TV keeps Bluetooth off, since the
stream and Bluetooth don't fit in its memory together: play it over the
network instead.

The page needs Chrome or Edge, on a computer or on Android, and an `https://`
or `localhost` address; Firefox and Safari have no Web Bluetooth. Two browser
pages can't play each other, since a page only connects out, and a computer's
browser doesn't list Chess running on the same computer.

## Tests

```text
python -m unittest discover -s apps/chess/tests -p 'test_*.py'
```

They count the engine's moves against known perft totals, check each rule
and level, drive the screen headless, and play two Chess apps against each
other over UDP. `tools/screens.py` saves the board in every theme as PNGs.

Made by [PyDevices](https://pydevices.com).
