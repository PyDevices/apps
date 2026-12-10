![A black control panel: a red dot-matrix display, sixteen patch pads with one lit, and sixteen encoders with red LED rings](docs/images/controlpanel.png)

# applibs.ui.controls

The shared controls for every PyDevices app that draws a front panel: the
encoder with its LED ring, the dot-matrix display, the sixteen patch pads,
the slider with an optional lamp, the LED segment meter, the lamp button,
the illuminated pad grid, a thin-line ring button and spectrum bars, the
envelope view and the routing diagram. They are drawn in LVGL on
MicroPython-compatible boards, CircuitPython-compatible boards and
CPython, and they import nothing from any app.

A panel is a layout of these controls. The layouts live with the code that
edits through them:

- `audioinstruments/lib/audioinstruments/panel_view.py` lays out the panel
  for an instrument;
- `audioeffects/lib/audioeffects/panel_view.py` does the same for an effect.

Each file imports `applibs.ui.controls` and LVGL inside a guard, so it loads on a host
with neither, and `build()` raises ImportError there. A host with its own
control surface never needs this package.

## The controls

| Control | Module | What it is |
|---|---|---|
| `Encoder` | `encoder` | One endless encoder: a knurled cap, a pointer, and sixteen LEDs in a ring |
| `DotMatrix` | `dotmatrix` | The dot-matrix display, one line of text per row |
| `Slider` | `slider` | A fader, vertical or horizontal, with an optional lamp |
| `LedMeter` | `meter` | A column or row of lit segments, green, amber and red |
| `LampButton` | `lamp_button` | A labelled push button with a coloured lamp, momentary or toggle |
| `PadGrid` | `pad_grid` | A grid of illuminated pads, each lit in any colour, with an optional legend; reports a tap, or each finger landing and lifting |
| `RingButton` | `ring_button` | A round button drawn as a thin ring with an icon or text, unfilled; reports a tap, and a hold when asked |
| `SpectrumBars` | `bars` | A row of thin bars, one per band, that jump to a louder level and fall back; a small spectrum or a set of levels |
| `NowPlaying` | `nowplaying` | A player's screen: the cover, the track, a progress line, round transport buttons, a volume slider and spectrum bars, laid out by `Layout` for the display |
| `EnvelopeView` | `envelope_view` | A rate and level envelope of any number of stages, drawn as a curve, with the edited stage lit and a moving playhead |
| `RoutingDiagram` | `routing_diagram` | Boxes and arrows for a small modulation graph given as data: modulators stacked over their targets, carriers along the bottom, and a feedback loop |
| `Lamp` | `_draw` | An indicator LED, the lamp the encoder and the buttons use |

Every control takes a theme, a parent and coordinates in its parent. The
slider, the meter, the lamp button, the pad grid, the envelope view and the
routing diagram each have a short docstring that says what the host calls.

An encoder's ring shows its value in one of three ways. Pass `mode=` when you
build it: `"fill"` (the default) lights the ring up to the value, `"bipolar"`
lights it from the middle out, for pan or detune, and `"dot"` lights only the
LED at the value.

![Three rows of five encoders at 0, 32, 64, 96 and 127: the ring filled from its start, filled from the middle, and a single lit LED](docs/images/encoder-modes.png)

```python
from applibs.ui.controls import LampButton, LedMeter, PadGrid, Slider
from applibs.ui.controls.theme import BLACK

slider = Slider(screen, 20, 20, 60, 200, BLACK, legend="Cutoff", led=True,
                on_change=lambda s, value: print("cutoff", value))
slider.set_led(0xFF2814)

meter = LedMeter(screen, 100, 20, 30, 200, BLACK, segments=16, legend="Out")
meter.set_level(0.6)

grid = PadGrid(screen, 20, 260, 320, 120, BLACK, cols=8, rows=2,
               on_press=lambda g, index: print("pad", index))
grid.set_color(3, 0x00FF00)
```

LVGL gives a screen one pointer, so keys and pads built on it play one note
at a time. `applibs.ui.controls.multitouch.MultiTouch` follows each finger itself where
the screen reports them all (a computer's window, a browser page, a phone),
so a chord plays every note. Hand it to `PadGrid(touch=...)`, or `add` your
own keys. A target can also follow its finger as it moves (`move=`), and
keep it past its edge until it lifts (`lock=True`): a game's stick held
with one thumb while the other presses buttons. On a board whose touch
panel reports one point, the targets keep LVGL's one press, as before, and
a knob's press on a focused target plays it too.

```python
from applibs.ui.controls.multitouch import MultiTouch

touch = MultiTouch(scope.app.devices, scope.subscribe)
touch.add(key, lambda x, y: note_on(60), lambda: note_off(60))
touch.add(stick, stick_to, stick_centre, move=stick_to, lock=True)
```

The ring button and the spectrum bars are for a flatter screen: one colour,
thin lines, nothing filled until it's pressed. The ring button's icon is any
LVGL image source drawn in white, and the ring tints it.

```python
from applibs.ui.controls import RingButton, SpectrumBars
from applibs.ui.controls.theme import BLACK

play = RingButton(screen, 20, 20, 72, BLACK, icon=lv.SYMBOL.PLAY, color=0x4DB6AC, ring=2, hit=92,
                  on_press=lambda b: print("play"))
skip = RingButton(screen, 110, 28, 56, BLACK, icon=lv.SYMBOL.NEXT, hit=84,
                  on_press=lambda b: print("next"), on_hold=lambda b, held: print("fast forward", held))

bars = SpectrumBars(screen, 20, 120, 360, 30, BLACK, bands=24, color=0x4DB6AC)
bars.set_levels(levels)  # one 0.0 to 1.0 per band, each frame
```

Put together, they make a player's now-playing screen: the cover, the
track's lines, a progress line, the transport, the volume and twelve
spectrum bars under the cover, laid out for 320 x 240 up to 800 x 480, and
square and round screens. `set_bars(True)` gives the bars their room from
the cover while there's audio to show; until then the cover keeps it.
`applibs.media.nowplaying` has it, as `Layout` and `NowPlaying`; Bluetooth
Receiver and Spotify build on it, and each adds what's its own. It draws its
icons (`applibs.ui.controls.glyphs`) with svgio, or with the icons module's Material
Symbols on a firmware without svgio, so `applibs.ui.controls` doesn't import it
for you.

```python
from applibs.media.nowplaying import Layout, NowPlaying

on = {"play": toggle, "next": skip, "previous": back, "volume": set_volume}
player = NowPlaying(screen, Layout(800, 440), on, volume_max=100)
player.set_accent(0x4DB6AC)
player.show_eyebrow("NOW PLAYING")
player.show_position(83000, 231000)
```

Its labels draw the accented letters music metadata is full of, such as
Beyoncé, Sigur Rós and Mötley Crüe, which LVGL's built-in Montserrat can't.
`applibs.ui.controls.fonts` does that for any label: `fonts.use(label, 24)` puts
Latin-1's letters in front of the built-in Montserrat 24, loads them the
first time a label asks, and frees them when the last such label is
deleted. Each size costs about as much RAM as its letters, from 6 KB at
14 px to 35 KB at 40 px.

## Envelopes and routings

An `EnvelopeView` shows an envelope and edits nothing: put encoders or
sliders beside it and pass their values on. Each stage moves to its level at
its rate, so a higher rate draws a shorter segment. `sustain=` names the
stage whose level holds, drawn dashed.

![Six envelopes of four stages, each with one stage drawn in white and an amber playhead](docs/images/envelope-view.png)

```python
from applibs.ui.controls import EnvelopeView, RoutingDiagram
from applibs.ui.controls.theme import BLACK

view = EnvelopeView(screen, 20, 20, 240, 160, BLACK, stages=4, sustain=2,
                    rates=(127, 80, 50, 70), levels=(127, 70, 40, 0))
view.set_selected(1)        # the stage an encoder is editing
view.set_position(2, 0.5)   # the playhead, halfway through the third stage

diagram = RoutingDiagram(screen, 280, 20, 240, 160, BLACK,
                         nodes=(1, 2, 3, 4), edges=((2, 1), (4, 3)),
                         carriers=(1, 3), feedback=(4, 4),
                         on_press=lambda d, name: d.set_selected(name))
```

A `RoutingDiagram` draws whatever graph you give it. An edge `(2, 1)` means
node 2 modulates node 1, the carriers are the nodes that are heard, and the
feedback pair is drawn as a loop in its own colour. Here it draws the 32
six-operator FM algorithms listed in `examples/routing_algorithms.py`, each
240 x 160:

![Thirty-two small diagrams of six numbered boxes: carriers along the bottom joined by an output line, modulators stacked above them, and one feedback loop in each](docs/images/routing-diagram.png)

`examples/controls_envelope.py` and `examples/controls_routing.py` run the
two on a screen.

## Themes

`theme.py` holds every colour the controls draw, in a plain dict. `BLACK` and
`SILVER` are built in. Copy one, change what you like, and pass it as
`theme=`; any key you leave out comes from `BLACK`.

## The adapter a panel edits through

The panel edits through an adapter, an object you write that knows your
instrument. It needs these attributes and methods:

| | |
|---|---|
| `script_name` | The name on the faceplate |
| `macro_labels`, `macro_count` | Up to 16 labels, and how many of the 16 encoders are in use |
| `macro_values` | The 16 current values, MIDI 0 to 127 |
| `patches`, `patch_index` | Patch names (up to 128, so up to eight banks of 16) and the current one; an empty list hides the pads |
| `bypass`, `engine_ready`, `engine_error` | What the engine light and the display report |
| `set_macro(index, value)`, `set_patch(index)` | The user turned an encoder or pressed a pad |
| `set_bypass(enabled)`, `request_reload()` | The BYPASS and RELOAD buttons |
| `on_external_change(callback)` | Register `callback(kind, index, value)` for changes from elsewhere |

Call the callback with `("macro", index, value)` when a host's automation or
a controller moves a macro, and `("patch", index, index)` when the patch
changes from outside. The panel moves its encoders and pads to match and
publishes nothing back, so the two sides never chase each other. After a
patch change it reads `macro_values` again, so every encoder follows even if
your adapter reports only the patch.

`mock.py` here is a complete adapter with no sound, and the source to copy from.
It also has a few envelopes and graphs to show, and `MockEnvelope`, which
moves a playhead the way an engine would.

## Play it

- Drag an encoder up or right to raise it, down or left to lower it. FINE
  makes a drag four times finer and the wheel step one at a time.
- Click an encoder, then use the wheel or the arrow keys. Quick notches turn
  it faster. Home and End go to the ends.
- With two wheels, one turns the control that has focus and the other moves
  between the controls. The applibs.app app sets this up on a desktop: scroll to
  turn, tilt the wheel (or turn the thumb wheel) to move. Pass
  `two_wheels=True` to `build()` for your own two-wheel setup.
- With one knob, as on a board, a turn moves between the controls and a
  press switches to turning the one that has focus; press again to move on.
  The ring round the control is one colour while the knob moves focus and
  another while it turns.
- Double-click an encoder, or press Backspace, to return it to the value the
  patch gave it. A knob's quick double press doesn't: its presses only
  switch between moving and turning. An asterisk after the patch number on the display means the
  sound has been edited away from the patch.
- The bank buttons A to H show another bank's pads without changing the
  sound; a pad press picks the patch.

## Tests

From the apps repository's `tests/`:

```bash
python -m unittest discover -s tests -p 'test_controls.py' -v
python -m unittest discover -s tests -p 'test_panel_contract.py' -v
```

`test_controls.py` builds each control on a display with no window and
drives it by hand and by a host, on CPython and on unix MicroPython. Its
`--plant` run stops a slider reporting its changes, makes an envelope ignore
its rates and flattens a routing diagram, and each of those must fail.
`test_panel_contract.py` runs the instrument panel the same way. It needs
`AUDIOINSTRUMENTS_DIR`, a checkout of audioinstruments.

OmniPython is made by [PyDevices](https://pydevices.com).
