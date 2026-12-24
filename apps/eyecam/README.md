![the camera's main menu](docs/screens/01-main-camera.png)

# Eye Camera

Eye Camera is a camera app for an ESP32-P4 board: photos, H.264 video with sound,
an album, the card as a USB disk, pedestrian and face detection, four screen
rotations and interval shooting. It is the ESP32-P4X-EYE's own camera app,
screen for screen, written as a PyDevices app so that other boards run it too.

Runs on: the ESP32-P4X-EYE, where it starts with the board, any other ESP32-P4
board as an app in Home, desktop MicroPython and CPython at 240x240 or larger
(`pip install --pre omnipython-apps`, then `omnipython-apps eyecam`), and the
all-apps browser page, where the picture is your browser's camera. A board
without one of the Eye's parts steps down to what it has; the USB camera source
is written and not yet run on a camera.
[What each board does](docs/how-it-works.md#what-a-board-needs).

## Try it on a desktop

You need desktop MicroPython with LVGL and the OmniPython libraries
(`bin/micropython` from omnipython-builds). From this app's folder:

```
MICROPYTHON=path/to/micropython tools/run.sh
```

The picture is a test card with a figure walking across it. The keys stand in
for the board:

| Key | Board control |
|---|---|
| M | Menu button |
| Up, Down | Up and Down buttons |
| Enter, middle mouse button | knob press |
| `+` and `-`, mouse wheel | one knob detent left or right (three make a step) |
| S | card in or out |
| F | card full |
| U | a USB host on the upper port, or not |
| R | turn the board 90 degrees |

The mouse works as a touch screen too: click a Menu, Up or Down picture, click
the page for the knob press, and drag up or down to turn the knob.

`OMNIPYTHON_WIDTH` and `OMNIPYTHON_HEIGHT` pick a bigger panel. The layout is
drawn once at 240x240, enlarged by a whole number and centred, so
`OMNIPYTHON_WIDTH=720 OMNIPYTHON_HEIGHT=720 tools/run.sh` shows it at 3x.

## Put it on a board

The firmware is MicroPython from omnipython-builds with `cameraio`, `pixelops`,
`jpegio`, `h264enc` and `vision`, and OmniPython 0.8.1 or later, which carries
`mp4mux` for video. With your board's config installed, one line at the
board's REPL puts Eye Camera in `/apps/eyecam`, where Home lists it, and the
libraries the apps share in `/lib`. On the ESP32-P4X-EYE over Wi-Fi it takes
about eight minutes:

```python
import omip
omip.install("github:PyDevices/apps/apps/eyecam")
```

The app is about 1.4 MB with its pictures and fonts, so the line that
installs every app leaves it out.
[Install an app](../../docs/guides/install-an-app.md) has the board config and
Wi-Fi lines that come first.

To have the board start in Eye Camera, full screen, as the Eye does, make its
`main.py` the board's:

```python
omip.install("github:PyDevices/apps/apps/eyecam/main.py", target="/")
```

It joins the Wi-Fi network in the board's `settings.toml` ([`secrets.py` before
firmware 0.10.0rc7](../../docs/guides/install-an-app.md#before-you-start)), or one
the board remembered, and starts WebREPL once Eye Camera is on the screen, as Home does.
On the Eye the picture starts about nine seconds after a reset, and keeps moving
while the radio starts and joins. With no network to join it runs offline, keeps
looking, and offers Wi-Fi setup over Bluetooth, also as Home does.

On a board with Home installed, Home's `main.py` puts it back
(`omip.install("github:PyDevices/apps/apps/home/main.py", target="/")`). Under
Home, on a panel bigger than the Eye's, a press held in the top-left corner
goes back to Home.

Pedestrian and face detection need two model files that the app doesn't
carry. Put them in `/sd/models` on the card: the
[model files page](../../docs/reference/models.md) has the downloads and the
names to save them as. Without them the AI page draws no boxes, and the REPL
says which file it looked for and where.

Docs: [how it works](docs/how-it-works.md). Examples: [the shot lists](tools).
Roadmap: [ROADMAP.md](../../ROADMAP.md).

The factory pictures are Espressif's, under the Apache licence, and the
fonts are KoHo, under the SIL Open Font Licence: see [NOTICE](NOTICE).

Made by [PyDevices](https://pydevices.com).
