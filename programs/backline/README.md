# Backline

Backline is a drum machine you play with your foot: tap a pedal to start a
song's intro, tap for a fill, hold for the next part, and double-tap for the
ending. Eight songs come with it, played on its own SoundFont drum kit
([give Backline its drums](../../docs/guides/give-backline-its-drums.md)), a
drum machine or any General MIDI SoundFont; on a computer, Space is the pedal.
A MIDI foot controller works too: learn each switch from the desk view's
Pedals section, and make it a pedal or one action such as tap tempo. With OSC
chosen in Connections, an OSC app such as TouchOSC drives it: buttons at
`/cmd/pedal_a`, `/cmd/fill`, `/cmd/stop` and the other actions, and faders at
`/tempo` and `/tracks/0/volume`. Ask for a groove in words ("a slow 12-bar
blues at 72, 4 times through, slowing in the outro") and the assistant server
chosen for the device writes the song, from the servers in `assistants.json`
([applibs.app](../../lib/applibs/app/README.md#assistant-servers)).

Runs on: a MicroPython board with a screen and audio out, in Home, with
`svgio` in its firmware; or a computer with Python, LVGL and the audio modules.
[Backline in a web page](../backline-web) runs it in a browser tab.

## Put it on a board

Backline runs from Home, so the board needs Home and its libraries first
([install an app](../../docs/guides/install-an-app.md)). Then install what
Backline uses, at the board's REPL:

```python
import omip
for name in ("audioinstruments", "bledev", "endpointkit", "icons", "midiports", "requests",
             "github:PyDevices/omnipython/packages/castdisplay"):
    omip.install(name)
```

and copy Backline into Home's apps folder from the apps repo's root:

```bash
mcuctl put -r programs/backline /apps/backline
```

Home lists it after a reset. The first time it starts with Wi-Fi it fetches
its drum kit.

## Run it on a computer

Install OmniPython for the desktop, LVGL and the audio modules:

```bash
pip install --pre omnipython omnipython-desktop omnipython-lvgl omnipython-audiodsp omnipython-audioinstruments
```

`--pre` lets pip take release candidates, and can be left off once the current ones have a final release.

Then, from the apps repo's root:

```bash
PYTHONPATH=lib python -c "import applibs.app; applibs.app.run('backline', folder='programs')"
```

`tools/backline/host.py` runs a box with no screen for desks to join, and
`python -m backline.desk_main HOST`, run from `programs/`, is a desk for a box
somewhere else.
