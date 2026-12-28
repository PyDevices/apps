# applibs.app

Run several apps in one program, switch between them, and get each app's
memory back when it closes. A launcher and the apps it runs make an **app
set**: a watch with a face, a step counter and a TV remote, or a panel with
a camera, a music player and a home screen.

applibs.app builds on [appdev](https://github.com/PyDevices/omnipython/blob/main/docs/guides/the-app-loop.md)
and runs wherever appdev does: CPython, MicroPython and CircuitPython, on a
desktop or a board. You don't need it to write an app. A script that builds
an `App` and runs works exactly as before. applibs.app is for when you want
several apps on one device and a way to move between them.

## Install

omnipython is frozen into the firmware, and applibs.app needs it for `appdev`,
`events` and `multimer`. applibs.app itself comes from this repository: copy the
files of [`lib/applibs/app`](.) to `/lib/applibs/app` on a board, with
[mcuctl](https://github.com/PyDevices/mcuctl), `mpremote` or any file tool. On a
CPython or CircuitPython desktop, put this repository's `lib` on `PYTHONPATH`.

Home and the app shell draw Material Symbols with [icons](https://github.com/PyDevices/omnipython/tree/main/packages/icons) when it is installed. On a computer, `pip install --pre omnipython-desktop` supplies it. On a board, a build with `--modules ttfio,icons` supplies it. With neither module, `applibs.ui.symbols` draws LVGL's built-in symbols or small bitmaps.

Use `symbols.image(parent, name, size, color)` to draw a named icon. `symbols.dsc(name, size)` gives you an image source you can pass to `lv.image.set_src`, and `symbols.tint(img, color)` changes the colour of an existing image. `symbols.has(name)` checks Material Symbol names when the package is installed. On firmware without it, any nonempty name can draw, with a neutral symbol for names that have no matching LVGL symbol.

The root `manifest.py` freezes all shared libraries, including `applibs.ui.symbols`. The narrower `applibs.app` manifest freezes the app package. With `apps=` it checks app icon names against the host's `icons` package in `$OMNIPYTHON_LIBRARY` or on the build's import path.

On a Wi-Fi board, `omip` installs applibs.app with the other libraries the apps
share (the `applibs` package), or an app with everything it needs, into the
folders applibs.app looks in:

```python
import omip
omip.install("applibs")
omip.install("github:PyDevices/apps/apps/home")
```

[Install an app](../../../docs/guides/install-an-app.md) has the rest, and the
`main.py` that starts Home at boot. On a round or small screen it opens
Clock when installed. Tap the face to open the app wheel.

## An app

An app is a module, or a package, with a `main(scope)` that does nothing
at import time. It makes everything through `scope`:

```python
import lvgl as lv

def main(scope):
    label = lv.label(scope.root)
    label.set_text("0 s")
    seconds = [0]

    @scope.every(1000)
    def tick(timer):
        seconds[0] += 1
        label.set_text("%d s" % seconds[0])
```

When the app closes, its scope cancels its timers, drops its event
subscriptions, unregisters its devices, deletes its screen and removes its
modules from `sys.modules`.

## What an app gets on `scope`

| | |
|---|---|
| `scope.root` | The LVGL object to build on: the whole screen, or the area a shell leaves for apps |
| `scope.size`, `scope.rect` | `root`'s `(width, height)`, and its `(x, y, width, height)` on the panel, for drawing straight into the framebuffer |
| `scope.worker` | A background thread shared by every app |
| `scope.data_dir` | A folder for the app's own files; `scope.data_dir_of("camera")` is another app's |
| `scope.at` | The opening place from `scope.switch(name, at=...)`, carried through a restart |
| `scope.store()` | A dict that's still there the next time the app opens |
| `scope.foreground(fn)` | The program's main loop calls `fn()` over and over, for work too heavy for a timer |
| `scope.follow(kind, fn)` | `fn` hears when the sound output, MIDI inputs or network chosen for the device change ([Choosing connections](#choosing-connections)) |

`scope.worker.submit(work, done)` runs `work()` in the background and then
calls `done(value, error)` on the main thread, so the screen never waits on
the network:

```python
def main(scope):
    label = lv.label(scope.root)

    def done(value, error):
        label.set_text("failed: %s" % error if error else value)

    scope.worker.submit(lambda: fetch_weather(), done, key="weather")
```

A second job with the same `key` replaces one still waiting. When the app
closes, anything it queued and hasn't started is dropped, and a job of its
that finishes later isn't delivered. `scope.worker.busy` is true while the
thread is running a job, any app's: check it before closing a connection
a job might be using. Where there are no threads (the
browser, CircuitPython on a board, MicroPython on Windows) the work runs on
a timer instead, one job at a time.

A blocking call that uses something the app would close at once, such as an
mDNS server, passes `release=`. `release()` runs once for that job, on the
thread after `work()` returns, even if the app has closed by then; a job
dropped before it starts gets its `release()` at close. Close doesn't wait
for a call in progress, and the call is never left using a closed resource:

```python
def main(scope):
    mdns = MDNS()
    scope.worker.submit(lambda: mdns.find("peer", timeout=2), done,
                        key="peer", release=mdns.deinit)
```

Don't also `adopt()` the object that `release` closes, or close will tear it
down while the call still uses it.

`scope.data_dir` is made the first time an app asks for it, at
`<data root>/<app>`, and `scope.data_dir_of(name)` is app *name*'s folder,
for an app that shows another's files. The data root is:

| Where | Data root |
|---|---|
| Linux | `$XDG_DATA_HOME/appkit`, or `~/.local/share/appkit` |
| Windows | `%LOCALAPPDATA%\appkit` |
| macOS | `~/Library/Application Support/appkit` |
| A board, the browser | `/data` |

`applibs.app.run(data_root="/sd/data")` (or the same argument to `Shell`) moves
it everywhere. Without that, `APPKIT_DATA` moves it on a desktop.

Files a person brings or keeps, like songs, SoundFonts, photos and models,
aren't the app's own: they go where [`applibs.app.places`](#where-files-go) says.

`scope.store()` is the app's own dict, kept in RAM while the program runs;
`scope.store("other")` is another app's. Nothing in it is written to flash,
so save what must survive a reset to `data_dir`. Keep plain data in it:
a function or object of the app's would keep the whole app in memory.

## Where files go

Ask `applibs.app.places` by kind, and it answers for the device the app is on:

```python
from applibs.app import places
def main(scope):
    places.hold(scope)                         # a board's USB drive and SD card, while the app is open
    songs = places.files("music", (".mp3",))   # from every folder music lives in
    folder = places.write_folder("photos")     # where a new photo goes, made if missing
    print("Put songs in", places.where_text("music"))
```

`where_text` gives the folder as a person on that device types it, so a message
on Windows says `C:\Users\ana\Music` and one on a board says
`/usb/music, /sd/music, /music or /data/music`.

| Kind | Windows | Linux | macOS | Android |
|---|---|---|---|---|
| `music` | Music | Music | Music | Music |
| `photos` | Pictures\OmniPython | Pictures/OmniPython | Pictures/OmniPython | Pictures/OmniPython |
| `videos` | Videos\OmniPython | Videos/OmniPython | Movies/OmniPython | Movies/OmniPython |
| anything else (`midi`, `soundfonts`, `models`) | Documents\OmniPython\<kind> | Documents/OmniPython/<kind> | Documents/OmniPython/<kind> | Documents/OmniPython/<kind> |

Each column is the system's own folder, wherever it keeps it: Windows' known
folders (one moved into OneDrive is found there), the XDG user folders on
Linux (`~/Music` when `user-dirs.dirs` names none), and on Android the shared
storage in `$EXTERNAL_STORAGE`. Apps used other folders on a computer before:
`~/music`, `~/midi`, `~/soundfonts` and the data
root's `<kind>`. Those are still read, after the folder above, and never
written, so files left there keep working.

A board has the same folder name in every place, looked at in this order, and
saves to the first one that takes a file:

| Place | `music`, for example |
|---|---|
| A USB flash drive, while one is mounted | `/usb/music` |
| The SD card | `/sd/music` |
| Flash | `/music` (`/flash/music` on an STM32) |
| The data root | `/data/music` (`/flash/data/music` on an STM32) |

`places.hold(scope)` mounts the card and a flash drive while the app is open
(read-only unless you pass `write=True`). The drive is looked for only where
the board's USB host port is already running, which the Shell does on a board
where automatic startup is allowed, such as an ESP32-P4 or ESP32-S31.
Startup waits if a USB host is using the same controller. The drive needs
`usbdev-host-msc`. In a browser page the files live in the page's own
filesystem: `/music`, then `/data/music`.

Holders share one mount, which stays until the last lets go. Something that
outlives an app, such as the device's synth with its SoundFont open, holds
with itself as the owner and calls `places.release(owner)` when it's done.

### What can be done with a file

An app holding a file, such as a photo just taken or the song playing, can
offer what the device can do with it: cast it to a TV, or send it to a phone.
`applibs.app.fileactions` gives it a button that lists those actions:

```python
from applibs.app import fileactions
share = fileactions.button(root, scope, lambda: st["last"])  # hidden until something can take a file
fileactions.refresh(share)                                    # after st["last"] changes
```

Whatever does the work registers its action while it can, and a tap calls
`run(scope, path)`:

```python
fileactions.register("Cast to", lambda path: path.endswith(".jpg"), cast_it)
fileactions.unregister("Cast to")
```

`fileactions.actions(path)` gives the `(label, run)` pairs that take a file,
for an app that lists them its own way.

## Work too heavy for a timer

Some work can't run from a timer: waiting on each camera frame, or copying
audio every millisecond. Hand it to the program's main loop instead:

```python
def main(scope):
    def frame():
        camera.capture(buffer)      # waits for one frame, then returns
        display.show(buffer)

    scope.foreground(frame)
```

The loop calls `frame()` over and over, outside every timer callback, until
the app closes or calls `scope.foreground(None)`. `applibs.app.run()` ends in
that loop. A program that builds its own `Launcher` ends in it too, with
`applibs.app.serve()` as the last line of `main.py`.

There's one foreground function at a time. The timers still preempt it,
so a switch can close the app while its function is mid-call: return
promptly once the app has closed, and anything raised after that is
ignored.

Where nothing runs the loop (a browser page, or the REPL after Ctrl-C), a
function that does one step and returns, like `frame()`, runs from a timer
instead. One that never returns, like an audio loop, says so with
`scope.foreground(loop, steps=False)`. It then waits for the loop, so it
can't take over the REPL, and `scope.foreground()` returns False so the
app can say it's waiting. Ctrl-C in the loop gives you the REPL with every
timer still running, and `applibs.app.serve()` picks the loop up again. A Ctrl-C
that lands inside a timer's callback is held until the callback ends, so
it sometimes needs pressing twice.

On a CircuitPython board Ctrl-C ends `code.py`, display and all, so there's
no REPL to go to while the apps run. The loop reads the console instead:
type a line and it runs in `code.py`'s namespace, with its value printed.
`launcher.current` or `import apps.info; apps.info.stats()` answer
while the apps keep running.

CircuitPython's serial console at 115200 baud can drop characters on lines
longer than about 200 bytes. A host sending code should pace its writes: small
chunks (48 bytes worked) with short pauses between them. Open the serial port
with DTR and RTS set to False so opening it doesn't reset the board.

## An app set

Put each app in its own folder under `apps/`, with an `app.json` naming it:

```text
main.py
apps/
    __init__.py         empty: apps/ is a package
    hello/
        app.json        {"name": "hello", "title": "Hello", "icon": "language"}
        __init__.py     def main(scope): ...
    ticker/
        ...
```

[`apps/app.schema.json`](../../../apps/app.schema.json) defines every key `app.json` takes, and [What an applibs.app app must provide](../../../docs/reference/app-requirements.md) lists who reads each one.

Then `main.py` is:

```python
import applibs.app
applibs.app.run()            # a home screen with a button for each app
```

The apps are imported as `apps.hello`, `apps.ticker`, so an app can be
called anything, `json` or the name of a library it uses, without either
hiding the other. Every app's package installs `apps/__init__.py`. When
`apps/` has none, `scan()` makes one; where it can't (a read-only
filesystem) it says to add an empty one and carries on, since the folder
still imports as a namespace package.

When `apps/` holds an app named `home`, `applibs.app.run()` starts that as the
home screen instead of its own list of buttons.

An app that can't run on this board says so with `applibs.ui.look.missing()`.
When there's a home screen, that message has a Hide from Home button:
`launcher.hide(name, reason)` takes the app off Home's pages and keeps the
list in the data folder, for every app set on the board. The Show apps
app, on Home's System page, lists every app under Home's tabs with a switch
to show or hide each, and the reason beside one hidden this way
(`launcher.hide(name)`, `launcher.unhide(name)`). A hidden app still runs
when something asks for it.

`applibs.app.run("hello")` runs one app on its own, with no home screen. An app
set that wants its own home screen, chrome or launcher setup builds a
`Launcher` itself. Its `Shell` subclass gives apps a smaller
area by overriding `make_root()`, and its own Home button by overriding
`make_home_button()`. With the status bar off (`applibs.app.run(bar=False)`),
every app gets the whole screen and the Home button sits at the top right; on
a round screen it's a small round button on the diagonal, inside the circle.

[`examples/appkit_simpletest`](examples/appkit_simpletest) is an app set of
two apps, a counter and a greeter, laid out this way.

With a mouse, buttons, list rows, tabs, sliders and switches show a thin
outline while the pointer is over them, in every app, because `Shell` adds
one hover style to the display's theme. A finger never hovers: the display
driver lifts the pointer off the screen when a touch ends, so a tap doesn't
leave its button lit.

## The status bar

`applibs.app.run()` puts a bar along the top of the screen: Home, the app's title
and its status line at the left. At the right, from the edge in, are a
chevron that drops down quick settings on a device with something for them
to set, a button that opens the picker, the clock, the network, then Bluetooth, the
audio output, a cast icon while the screen is being mirrored, and the
battery where the board reports one; an app's own items go left of those.
While an alarm rings, a bell shows with its label on every screen, and a tap
on it brings back the alarm's card. While a call rings on the Bluetooth speaker, a phone shows with the caller's
name on every screen, and a tap on it opens the Receiver. While a file comes
in over Bluetooth, and for a few seconds after it's saved, its name shows
there too. A bell shows for half a minute after the doorbell rings, and a baby
monitor's sound shows while it plays. Open Link in Doorbell or Baby monitor mode
to take over from the corresponding listener. The bar
is 32 px tall on a screen under 480 px tall and 40 px from there up. Each app
gets the screen below it, `scope.root`, and should size itself from
`scope.size` rather than the display.

`scope.status` is the app's status line: set its text to say what the app is
doing. A long title ends in dots before the status line does. On a screen
under 480 px wide the status line has a row of its own under the bar, which
shows the first time the app asks for `scope.status`. The app's area moves
down to make room right then, so `scope.size` and `scope.rect` are smaller
afterwards: ask for the status line before you place anything from them. An
app that never asks keeps the whole area.
`scope.header` is the stretch of the bar that holds the title, for a small
control of the app's own; it's cleared when the next app opens. On the home
screen the title is the Home icon (`Shell.home_title()` returns None; override
it to show words instead). An app that wants the whole screen says so in its
`app.json` with `"bar": "none"`, and one that draws its own bar says
`"bar": "own"` and reads what to show from `scope.bar.status()`. Those apps
get the Home button in the corner instead. `applibs.app.run(bar=False)` leaves the
bar off.

```python
from applibs.ui import bar
def main(scope):
    scope.bar.add(bar.Item("cast", lambda: ("cast", "Living room")), scope)
```

An item is a name and a function that returns an icon and a short text, or
None to show nothing for now. Passing the scope takes the item off the bar
when the app closes. `scope.bar.hide()` gives the app the whole screen for a
while (a video, a game) and `show()` gives the strip back. On a round screen
or one under 320x240 the bar is a small cap at the top with the clock, the
network and the battery, and tapping it opens quick settings (the picker, on
a device with nothing for them to set); Home is the corner
button there. The board's shell gives each app a short row under the cap for
its title and status line, inside the circle on a round screen, with Home at
its left. The bar checks its items once a second and redraws only those
that changed. It draws through `applibs.ui.symbols`, so it can use LVGL's
built-in symbols on a board without the `icons` package.

## Quick settings

The bar's chevron, or a tap on the cap, drops down a panel with a Brightness
slider on a board that can dim its screen and a Volume slider on a board
whose sound plays through its `audio_out`, with buttons for the picker and
Settings. A slider works as you drag and saves when your finger lifts. A tap
outside the panel puts it away.

The volume is the device's (`applibs.app.volume`): every output opened through the
board's `audio_out` plays at it, now and from every start after. An app's own
`set_volume` still works, as a share of the device's: an output at 50% on a
device at 60% plays at 30%. A computer keeps its own volume, so there's no
Volume slider on one.

```python
from applibs.app import volume
volume.set_level(40)   # every output playing now, and every start after
```

## The device's look

Settings' Look card, on its Device page, sets an accent colour and light or
dark mode for the whole device (`applibs.ui.theme`). The Shell's LVGL theme and
`applibs.ui.look`'s palette follow it, so an app that draws with `ui.BG`,
`ui.CARD`, `ui.TEXT`, `ui.ACCENT` and the rest takes the look with no code of
its own. Read the palette when you draw, not into your own constants at
import, and an app opened after a change has the new look.

```python
from applibs.ui import theme
from applibs.ui import look as ui

theme.set_accent("Blue")          # one of theme.ACCENTS
theme.set_light(True)
card.set_style_bg_color(ui.CARD, 0)
label.set_style_text_color(ui.ink(ui.ACCENT), 0)   # text that reads on the accent
```

The status bar and quick settings keep their own dark look. An app with a
face of its own, such as a camera's viewfinder or an instrument's panel,
keeps it too.

## Choosing connections

`shell.open_picker()` opens Connections over the running app. Where the
device can discover peers for pairing, **Pair new device** opens one list for
Bluetooth Classic and LE. Tap a device and enter its PIN or password when
asked. Its device page opens with all service ticks off. Leaving the pairing
list stops discovery.

The Devices list shows paired and plugged-in devices. Saved devices appear dimmed while
unavailable. Open a device and tick **Use** to use one of its services, or
**Be** to offer one of your own services to it. A dash means that role is
unavailable. Service rows show connection status and errors when available. Use
**Refresh** to scan again. Open **This board** for the Bluetooth keyboard,
mouse or gamepad your board can offer. On MicroPython, turn on **Keep on at
start** to restore those **Be** choices when the board starts again. On
**USB port**, choose Speaker,
Microphone or Headset where your board supports them. USB changes take effect
together when you leave the page. Turn on **Keep on at start** to restore your
USB choices when the board starts again.

On CircuitPython the USB port page works differently. CircuitPython fixes the
board's USB roles in `boot.py` when it starts, so ticking Keyboard, Mouse,
Gamepad or the CIRCUITPY drive writes your choice into `boot.py` and each row
says **On after reset** or **Off after reset**. Tap **Reset now** to apply them;
there is no **Keep on at start** switch, because the choices apply at each
start. If your computer has the CIRCUITPY drive open for writing, the page says
so and offers no ticks until you eject it and reset.

Settings opens **This board** from Bluetooth and **USB port** from USB.
Each card shows the current choices for its transport.

Below Devices, open Sound, MIDI or Screens to choose where a connection goes.
These kind pages list devices with the matching service ticked, along with any
local options. Choose **Add a device** to return to Devices and enable a service.

Pass a device ID to `shell.open_picker(device=...)` to open its service ticks
directly. Back closes that page and returns to your app. Pass a kind such as
`"audio.out"` to open its list and use `only` to limit it to the providers you name.

```python
shell.open_picker(device="usb:local")
```

The choices are endpointkit's, for the whole device, so every app and script
sees them at once. Settings also opens kind pages for the network, input
devices, storage and the assistant. Back returns you to Settings from those
pages.
On a device with nothing else to connect, Connections says so and has a
button to Settings.
A kind that takes one endpoint (the network) moves its
choice to what you tap; one that takes many (audio out, MIDI) adds or drops
it. To join a protected Wi-Fi network, enter its password on the on-screen keyboard.
A choice that would stop something sharing its radio or bus asks first,
and a kind an app has pinned says which app, keeping your choice for after.
Every keypad and encoder works it while it's open, and goes back to the
app's own group when it closes. The picker needs endpointkit installed
(`mip.install("endpointkit")`); the rest of applibs.app doesn't.

The first time the Shell opens the picker or makes the bar, it registers
what the device has to show (`applibs.app.connections.register()`): on a board
with Wi-Fi, the networks in range, which the picker joins, and on any board
the sound outputs its firmware can drive: its own, a USB speaker on the host
port, and Bluetooth headphones or a speaker once Scan finds them. A board
whose screen is drawn in memory can also be mirrored: choose "Browser on this
network" under Cast to, and the picker shows the address to open. The browser
asks for the board's WebREPL password before it shows the screen or takes
taps and keys, and a board without one says to set it. The mirror is off
again after a restart. Settings' Second screen page
adds the Rokus on a board while it's open, so looking for them doesn't slow
every other screen. On a computer
it's the operating system's network link (reported only), and the sound
outputs and inputs, MIDI ports, keyboard, mouse, gamepads and Rokus that
the computer's own libraries find, each where that library is installed.

An app that plays, casts or connects follows its kind, so a choice made
while it runs moves it there. `scope.follow(kind, callback)` calls
`callback(endpoints)` whenever what's in use for that kind changes, and
returns what's in use now; it stops when the app closes, and without
endpointkit it returns `[]` and never calls. On a computer,
`connections.device(endpoints)` is the name to open the chosen sound device
by, or None for the default:

```python
from applibs.app import connections
def main(scope):
    def moved(endpoints):
        reopen(connections.device(endpoints))   # close the old output, open this one

    start(connections.device(scope.follow("audio.out", moved)))
```

On a board, `device` is None and the board's `audio_out` follows the
choice itself, so opening it again in `moved` plays on the new output.
Until a chosen speaker is connected, the board's own output plays.

## The device's synth

Every app can play General MIDI without a synth of its own: choose "Board
synth" under MIDI out and write to `midiports.endpoints.fan_out()`, as MIDI
Controller's pads do. It's one of the [services](#services), on until it's
turned off in Settings, under Sound, where the SoundFont,
how much memory its samples may take and "MIDI in plays the synth" are
chosen too.

```python
import endpointkit
from midiports import endpoints

endpointkit.select("midi.out", "synth:board")
endpoints.fan_out().write(b"\x90\x3c\x64")   # middle C: the SoundFont opens, then it sounds
```

It costs nothing until the first note. After 30 seconds of quiet it leaves
the audio pump, and after 10 minutes it closes the SoundFont, so the next
app has its memory back. With "MIDI in plays the synth" on, the inputs
chosen under MIDI in play it with no app open; an app that reads MIDI in
itself pins `midi.in` while it runs (`endpointkit.pin`), and the synth
leaves the inputs to it. On a computer the SoundFont can be the computer's
own General MIDI synth instead, and `$SOUNDFONT` is the first choice. The
details are in [`synth.py`](../media/synth.py).

## Services

A service is something the device keeps running whatever app is open, or
with none: the Bluetooth speaker plays a phone through Home, Clock and every
app in between, Receive files saves what a phone or computer sends over
Bluetooth (in the `received` folder, [`btfiles.py`](../bt/btfiles.py)), the
[synth](#the-devices-synth) plays MIDI from any app, the alarms ring over
whatever is open ([`alarms.py`](../time/alarms.py)), and [Link's listeners](../../../apps/link/README.md)
play incoming sound or show an alert you can tap to open that mode
([`linklisten.py`](linklisten.py)).
Each one is off until someone turns it on in Settings (the synth and the
alarms are on until someone turns them off), and a restart brings it back. Its setting lives in the data root's
`.services.json` (a browser page's `localStorage`).

```python
from applibs.app import services
services.enable("btspeaker", True)    # what Settings' switch does
speaker = services.get("btspeaker")   # the running service, or None while it's off
```

An app that shows a service takes it as a user and lets go when it closes,
so the service never belongs to one app:

```python
def main(scope):
    speaker = services.get("btspeaker")
    if speaker is None:
        return                        # offer to turn it on instead
    speaker.use("myapp")
    speaker.listen("myapp", lambda event, value: redraw(event))
    scope.on_close(lambda: speaker.release("myapp"))   # its listeners go with it
```

To add one, subclass `services.Service` and register it before the Shell
starts:

```python
from applibs.app import services
class Lamp(services.Service):
    name = "lamp"
    title = "Desk lamp"
    page = "Device"                   # the Settings page its card is on
    about = "Light the lamp at dusk, whatever app is open."
    defaults = {"on": False, "dim": True}
    options = (("dim", "Dim it after midnight."),)

    def start(self):
        services.Service.start(self)
        self.every(60000, self.check)   # on the launcher's App, not an app's scope

    def check(self, timer=None):
        ...

services.register("lamp", "mylamp", "Lamp")
```

Settings shows a card for each service the device can run (`available()`),
on the page its `page` names, with a switch for it and one for each of its `options`. The Shell starts the
ones that are on (`services.boot`): the synth first, and the rest after Connections is registered. A service
takes its timers from the App (`self.every`, `self.after`), so switching apps
leaves it alone, and `stop` ends them. `changed(key, value)` hears an option
change while it runs. `shed()` gives back what it can without stopping (the
Bluetooth speaker closes its audio output while nothing plays), and the
launcher asks for it before it restarts for a low heap. A service tells
whoever listens what changed with `tell(event, value)`. If `start` raises,
the service stays off and `stop` is called to give back what it took, so a
`stop` has to cope with a `start` that got part of the way.

## The Spotify speaker

Where the firmware has earful, Spotify Connect's module, the board can be a
Spotify speaker whatever app is open. Turn it on in Settings under Sound, and
the board shows in Spotify's list of devices on your phone or computer. The
Spotify app is its screen and remote. `services.get("spotify")` is the
running service, and its `dev` is earful's `Device` once the speaker is up;
the docstring in `spotify.py` has the rest.

## Alarms

The Alarms app sets them, and any app can too. An alarm is a time, the days
it repeats (0 is Monday; none rings once), a label and on or off:

```python
from applibs.time import alarms
a = alarms.save_alarm({"hour": 7, "minute": 0, "days": [0, 1, 2, 3, 4], "label": "Work"})
alarms.turn(a["id"], False)          # skip it for now
when, nxt = alarms.next_alarm()      # local wall-clock seconds since 1970, and the alarm
alarms.remove(a["id"])
```

When one is due, the service shows a card over whatever app is open, with
Snooze (9 minutes) and Stop, and chimes through the chosen audio output,
starting quiet and rising over a minute. It keeps the time by the clock
Clock shows (`applibs.time.localtime` where it's installed), saves what's ringing
and what's snoozed, and after a restart rings one that came due less than a
minute ago; later than that, it's skipped. `shed()` never drops an armed
alarm. [Set an alarm](../../../docs/guides/set-an-alarm.md) is the guide.

## Share a hotspot

Where the board can run a Wi-Fi access point (every ESP32 can), Settings'
Network page has Share a hotspot. Turn it on, and a phone or computer joins the
board's own network with the name and password on the card and reaches the
board at `192.168.4.1`: its WebREPL, or a page an app serves. It doesn't pass
on the internet. The board stays on its own Wi-Fi network meanwhile, and the
card says so. The name and password are kept by `wifi_manager` with the
board's networks; the docstring in `hotspot.py` has the rest.

## A second screen

The second screen service keeps a TV or a second display showing while you
go Home and open apps. Turn it on in Settings under Second screen, and choose
the screen under Cast to: a TV needs an ESP32-P4 to stream to it, and on a
computer a second window is offered too. In Mirror the TV shows the board's
screen, scaled to fill it. In Cast only each app opens on the TV at
1280 x 720, and the board's screen keeps a card with Stop and the TV's
volume. In Split each app opens on the TV the same way, and the board's
screen becomes a trackpad for it: slide to move a pointer on the TV, tap to
click, and scroll with two fingers or down the right edge. When a text field
on the TV takes the focus, the keyboard fills the board's screen until you
press Enter. An app the board starts as it comes up, such as one it
restarts into, waits for the TV: the board's screen says it's opening the
app on the TV, and the app starts there once the TV is found, or on the
board after 20 seconds.

An app doesn't need to do anything for Cast only or Split: `scope.root` and
`scope.size` are the TV's. An app that wants another surface than the
trackpad names it under `split` in its `app.json`:

```json
{"name": "snake", "split": "gamepad"}
```

`gamepad` is the Gamepad app's pad, whose d-pad and buttons are the arrow
keys, Enter and Escape on the TV. `midi` is MIDI Controller's pads, knobs
and keys, played into the app's MIDI in as the input "This board's screen";
an app with no `split` key that follows MIDI in gets it too. `own` calls a
`split(scope, surface)` function in the app's module once its `main` has
run, to draw on `surface.room`. In Split, `scope.control` is what the
board's screen is (it's None otherwise), and `scope.control.show(name)`
switches it while the app runs; `applibs.ui.split` has the details. An app that
belongs on the board, such as one that's all touch, says so in its
`app.json`:

```json
{"second_screen": false}
```

The on-screen keyboard and the picker always open on the board.
`services.get("secondscreen")` is the running service, and its `display`
is the TV's LVGL display in Cast only and Split; the docstring in
`secondscreen.py` has the rest.

A board without the P4's encoder casts files instead. Turn on Cast media
under Second screen, choose a Roku or a DLNA receiver (a smart TV, Kodi, or
a software renderer) under Cast to, and choose Cast to on a video, song or
photo from Files. You can also cast from Share in Camera or, on a wide
screen, in Media Player's Now Playing view. The receiver fetches it from
the board and keeps playing when you go Home or close the browser page
that shows the board. The card that opens (`castto.py`) pauses, stops and
moves it. Use the Roku's own remote to control playback. While a Roku is
chosen, the board is a DLNA media server, and
Roku Media Player lists its videos, music and photos under All, under the
board's name. The card says where to find the file there.
`services.get("castmedia")` is the running service; `castmedia.py` has the
rest.

## Assistant servers

An app that talks to an OpenAI-compatible server, such as Huey or Backline,
asks for the one chosen for the device under Assistant in the picker. The
servers are listed in `assistants.json` in the data root (`/data` on a
board), and the picker shows every one of them, whether or not an app that
uses one has ever run:

```json
{
  "servers": [
    {"name": "Desk box", "base_url": "http://192.168.0.10:5000/v1", "key_file": "/lite-assistant.key", "chat_model": "gemma-4-E2B-it", "stt_model": "moonshine", "tts_model": "kokoro", "voice": "am_puck"},
    {"name": "DeepInfra", "base_url": "https://api.deepinfra.com/v1/openai", "key_file": "/deepinfra.key", "chat_model": "mistralai/Mistral-Small-3.2-24B-Instruct-2506"}
  ]
}
```

Each server needs a `name` and a `base_url`, and may give `key_file`,
`chat_model`, `stt_model`, `tts_model`, `voice` and `speech_rate`. The API
key goes in the file `key_file` names, on one line, never in
`assistants.json`; a server that asks for none leaves `key_file` out. An app
asks for the chosen server, naming what it can't work without, and gets a
dict of its settings:

```python
from applibs.app import assistants
server = assistants.chosen(needs=("chat_model",))
print(server["name"], server["base_url"], server["chat_model"])
```

When no server is chosen, the chosen one isn't listed any more, or it lacks
one of `needs`, `chosen` raises `assistants.AssistantError`, whose message
says what's missing and where to fix it. An app may keep a model of its own
in its settings and ask the chosen server for that one instead.

The first time the device starts without `assistants.json`, the servers in
Huey's and Backline's own `settings.json` are written into it, with a line
saying so. A server Huey had chosen in the picker stays chosen, and with none
chosen the first one moved is. From
then on those apps' old server settings aren't read.

## Typing

Hand a text field to `keys.attach` and it takes typing from any keyboard: the
computer's, a USB or Bluetooth one on a board, or the one on the screen. The
on-screen keyboard opens when you tap the field or reach it with an encoder,
and closes on its Enter or as soon as a real keyboard types.

```python
from applibs.app import keys
field = lv.textarea(parent)
keys.attach(field)
```

A keyboard LVGL doesn't read itself feeds the same input with
`keys.push("a")`, or `keys.hid_key(usage, modifiers)` for a HID keycode. An
overlay of your own calls `keys.focus(group)` when it opens and
`keys.release(group)` when it closes, so an encoder or a gamepad reaches its
buttons and then comes back.

On a board whose USB host port is apart from the REPL's port (an ESP32-P4,
an ESP32-S31, the Arduino GIGA), plug a keyboard into it and type. On some
ESP32-P4 boards, a USB host can be using the same controller. Connections
shows when startup was refused. Disconnect the USB host and try again.
If the port stays busy, restart the board with the USB host disconnected. A mouse
there moves a pointer over the screen, and its left button taps. A receiver
with both gives you both, and a Bluetooth keyboard or mouse chosen in the
picker works the same way. The ones in use are those chosen under `keys`
and `pointer`, or every one plugged in while none is chosen. appdev reads
them, so they work in every app and script, not only in applibs.app's: the
omnipython guide [the app loop](https://github.com/PyDevices/omnipython/blob/main/docs/guides/the-app-loop.md#mice-and-keyboards-on-a-board)
has the details. A keyboard plugged in while an overlay is open types into
the overlay. On an ESP32-S2 or S3 the host would take the REPL's port, so
it's read only once something else has started it.

## Plain scripts

A script that builds its own `App` when it's imported, like a game, can sit
on the home screen too. Give it a folder with an `app.json` that names the
module to run:

```text
apps/
    blocks/
        app.json        {"name": "blocks", "title": "Blocks", "icon": "sports_esports", "script": "blocks"}
        blocks.py       app = App(board_config) ...
```

A script needs a fresh program, so choosing it restarts into it. The script
has the board until its `App` quits, even if it keeps running on timers
after its last line. Then the program restarts to the home screen.
On a board, the script can call `applibs.app.launcher.restart_into()` to
restart into another app or script.

While a script runs, the board has no WebREPL unless `boot.py` started it:
the script starts before the program joins Wi-Fi and starts WebREPL. A board
set up with `mcuctl wifi enable` joins and starts WebREPL in `boot.py`, so it
stays reachable while a script runs. Otherwise, connect again after the script
quits, or reset the board.
`launcher.add_script("blocks", "examples.blocks")` registers one without a
folder.

`applibs.app.run()` runs a pending script before anything else. An app set that
builds its own `Launcher` calls `applibs.app.run_pending_script()` first thing in
`main.py`, before anything opens the display. Where the script keeps running on
timers after it returns, as on an ESP32, it returns True, and `main.py` then
does nothing more:

```python
from applibs.app import Launcher, run_pending_script
if not run_pending_script():
    import board_config
    ...
```

On a CircuitPython board the launcher keeps the next app's name in
`/data/.next_app`, so CIRCUITPY has to be writable from code. While a
computer has the drive mounted it isn't: a script then doesn't start, and a
restart for memory carries on in-process instead.

## A frozen build

A firmware build can freeze the apps with applibs.app. MicroPython can't freeze
an `app.json`, so applibs.app's manifest turns them into one module,
`_appkit_apps`, and `scan()` reads it as well as the `apps` folder: a board
can have some apps frozen and others in `/apps`, and an app in `/apps` takes
the place of a frozen one of the same name. The apps are frozen as the
package `frozen_apps`, whatever their folder is called, since `/apps` is
already the package `apps`. The files an app reads beside its code are frozen
as bytes, and [`applibs.app.assets`](assets.py) reads them from there.
In the board's `manifest.py`:

```python
import os
include("/path/to/apps/lib/applibs/app", apps=os.path.abspath("apps"))
```

`python -m applibs.app.index apps -o _appkit_apps.py` writes the index alone
from a shell. To freeze this repository's apps, see
[Freeze the apps into a firmware](../../../docs/guides/freeze-the-apps.md).

## Memory

Three things keep an app's memory alive after it closes, so avoid them:
storing one of its functions or objects in another module (a callback
parked in a shared list), making timers or subscriptions on `scope.app`
instead of `scope`, and helper modules outside the app's own package.

If an app leaks anyway, the launcher notices. After each close it checks
free heap and the largest free block. When either is below its threshold, it
first asks the running [services](#services) to give back what they can, and
checks again. When either is still low, or the app's `close()` failed, it
restarts the program straight into the
next app: a soft reset on a board, a fresh process on the desktop, a reload
in the browser. On desktop MicroPython, `applibs.app.run()` does those restarts
itself: it runs the program again as a child, with the same heap, and starts
it again each time it asks. A program that builds its own `Launcher` instead
runs under the launcher so it can restart, into an app or a script:

```bash
python -m applibs.app.launcher -- micropython main.py
```

`micropython.exe` on Windows has no `sys.executable`, so there the restart
runs `micropython.exe` from your `PATH`, where the install guide puts it.

## What's here

| Path | What it is |
|---|---|
| [`lib/applibs/app/`](.) | The package: `AppScope`, `Launcher`, `Shell`, `run()`, the worker, the foreground loop, the data folders and the index generator |
| [`manifest.py`](manifest.py) | applibs.app's MicroPython manifest, for a frozen build |
| [`tests/`](../../../tests) | The scope's leak test, the launcher's switch and restart runs, the services on `scope`, and a round trip through a script on a sample app set, on CPython and MicroPython, each with planted faults that must fail |

## Tests

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

Run them from this folder. They take omnipython's `lib` from this repository
(or `OMNIPYTHON_LIB`), icons from `packages/icons` in the same
omnipython checkout (or `ICONS_LIB`) with `freetype-py` installed and, for the MicroPython half, a unix `micropython`
(from `OMNIPYTHON_MICROPYTHON` or `PATH`); the picker's checks need one with `ttfio` and `icons` built in. Without one, the MicroPython checks
skip loudly.

Planned work is in [ROADMAP.md](ROADMAP.md).
