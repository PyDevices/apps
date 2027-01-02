# Install an app on a board

You can put any app in this repository on a Wi-Fi board with one line at its
REPL. The board fetches the app from GitHub and what it needs from the
OmniPython index and micropython-lib, then Home lists it.

## Before you start

The board needs OmniPython firmware with LVGL, its board config, and Wi-Fi
details in `settings.toml` as `CIRCUITPY_WIFI_SSID` and `CIRCUITPY_WIFI_PASSWORD`
(`omip` asks at the REPL if there's none). MicroPython firmware reads that file
from [firmware 0.10.0rc7](https://github.com/PyDevices/omnipython-builds/releases/tag/firmware-0.10.0rc7)
on; an older one takes them from a `secrets.py`, as `WIFI_SSID` and
`WIFI_PASSWORD`. The board config is one line too; the name is
the board's folder under
[board_configs](https://github.com/PyDevices/omnipython/tree/main/board_configs):

```python
import omip
omip.install("github:PyDevices/omnipython/board_configs/busdisplay/i80/wt32sc01-plus")
```

On a CircuitPython board with native USB, the `CIRCUITPY` drive belongs to
your computer, and every install fails with `Read-only filesystem`. Put this
`boot.py` on the drive to hand it to the board, then reset the board. Don't
write to the drive from your computer while the board owns it.

```python
import storage
storage.remount("/", readonly=False)
```

Installing an app needs a current `omip`. Your firmware's copy is older if
`omip.install` on an app puts `app.json` in `/lib`, or if midiEngine's install
copies `/lib/audioinstruments` although the firmware has it frozen in, which
fills a 2 MB filesystem. Put the current one at the board's root, where it runs
ahead of the frozen one, then reset the board:

```python
import mip
mip.install("github:PyDevices/omnipython/lib/omip.py", target="/")
```

CircuitPython has no `mip`, and `omip` skips itself as frozen unless you force
it:

```python
import omip
omip.install("github:PyDevices/omnipython/lib/omip.py", target="/", force=True)
```

On an Arduino GIGA, whose firmware has no `omip`, the writable drive is
`/flash`: put `omip` on it with `mip.install(..., target="/flash/lib")`, and use
`target="/flash"` where a line below says `target="/"`. The
[GIGA Display Shield page](https://github.com/PyDevices/omnipython/blob/main/docs/boards/arduino-giga-display-shield.md)
has the lines.

## Install apps

Name the app's folder under [`apps/`](../../apps):

```python
import omip
omip.install("github:PyDevices/apps/apps/home")
omip.install("github:PyDevices/apps/apps/info")
omip.install("github:PyDevices/apps/apps/bitworld")
```

The full list, with what each app does and needs, is in
[the apps](../reference/apps.md); any folder there installs the same way.

Each app lands in `/apps/<name>`, where Home looks, and what it imports goes in
`/lib`: applibs.app, applibs.ui and the other libraries the apps share from the
OmniPython index, as one package (`applibs`), vtterm for Terminal,
`requests` from micropython-lib for the apps that go online. Anything the
firmware has frozen in is skipped. On a WT32-SC01 Plus over Wi-Fi each of these
took between 6 and 22 seconds.

On CircuitPython, a long run of installs can reach a point where every request
fails at once with `[Errno 5] Input/output error`, or where the board can't
join Wi-Fi again. Ctrl-D doesn't clear it. Reset the board with its reset
button, or with `import microcontroller; microcontroller.reset()`, and run the
line that failed again. What was already installed stays, so you carry on from
that app.

## Install every app

One line puts every app in this repository on the board, each in its own
folder under `/apps`, with what each needs:

```python
import omip
omip.install("apps")
```

That installs the apps of this repository's latest release, compiled for
MicroPython, from the OmniPython index. For the apps on the main branch, as
source, name the folder on GitHub instead:

```python
omip.install("github:PyDevices/apps/apps")
```

On a computer, `pip install --pre omnipython-apps` installs the same apps:
[install](../get-started/install.md) has the lines.

Every app installs, whether or not the board can run it. One that can't says
why when you start it, and Home can hide it. The apps take about 1.5 MB.
What they need from the index takes up to 1.9 MB more, less whatever your
firmware has frozen in: an `--modules all` build already has most of it. Give
the board 4 MB free to be safe. On a smaller drive, an app that doesn't fit is
skipped with a message, the apps after it still install, and the last line
lists what was left out. If an app that doesn't fit is already on the board,
or a shared library doesn't fit, omip stops before replacing anything, so the
board never runs two releases at once. It leaves alone any app in `/apps` that
isn't from this repository.

A board with less than 16 MB of flash gets a smaller set instead: every app
under 100 KB, and Chess. It fits the 1,984 KB filesystem of the QT Py ESP32
Pico and Feather ESP32 V2 with about 70 KB to spare.
[`apps-small.json`](../../apps/apps-small.json) lists them. Spotify isn't in
it; install it on its own if you have the room.

```python
import omip
omip.install("apps-small")
```

For the same set from the main branch, name it on GitHub:
`omip.install("github:PyDevices/apps/apps/apps-small.json")`. Any other app
still installs by name.

Home draws its icons with `icons` and `ttfio`, which are part of the firmware,
not files omip installs. On a firmware without them, Home and the apps draw
LVGL's built-in symbols instead.

Run the same line again to update every app. It fetches each app's files
afresh, so a changed file is replaced. It never deletes, so a file an app no
longer has stays on the board, unused. To clear those out, remove the app's
folder and run the line again.

## Install from a computer

A board without Wi-Fi, or one you'd rather not wait on, can take the same
installs over USB with [mcuctl](https://github.com/PyDevices/mcuctl). The
computer works out and downloads the files, by the same rules as `omip` on the
board, and copies them on:

```bash
mcuctl omip qualia_tl040hds20 apps -d <port>
mcuctl omip github:PyDevices/apps/apps/home/main.py --target / -d <port>
```

That's the board config, every app, and Home at start-up. It works on
MicroPython and CircuitPython alike. On CircuitPython the board config's plain
name installs its CircuitPython config, the files go through the `CIRCUITPY`
drive or over the serial line, whichever the board allows, and the `boot.py`
above isn't needed. mcuctl removes the `code.py` a freshly erased board has,
and stops at any other `code.py` rather than remove it.
[Install packages](https://github.com/PyDevices/mcuctl/blob/main/docs/guides/install-packages.md)
in mcuctl's docs has the rest.

## Use Ethernet with Home

On a MicroPython board whose config declares Ethernet and has no Wi-Fi,
Home turns the wired port on at startup and uses DHCP. For a static IPv4
address, add these lines to `/settings.toml` and restart the board. Use
addresses that match your network.

```toml
OMNIPYTHON_ETH_IP = "192.168.137.50"
OMNIPYTHON_ETH_GATEWAY = "192.168.137.1"
OMNIPYTHON_ETH_NETMASK = "255.255.255.0"
OMNIPYTHON_ETH_DNS = "192.168.137.1"
```

Set the IP and gateway for a static address. The netmask defaults to
`255.255.255.0` and DNS defaults to the gateway. Leave the IP out, set it to
an empty string, or use `"dhcp"` to get an address from your network. If a
static setting is invalid, Home prints the key and uses DHCP. If
`boot.py` already gave the port an address, Home keeps it.

## Install an app the bundle leaves out

Eye Camera, the ESP32-P4X-EYE's camera app, is about 1.4 MB with its
pictures, so the line that installs every app leaves it out, on desktop MicroPython as
on a board (`pip install --pre omnipython-apps` has it on CPython). Install it by
name, and it lands in `/apps/eyecam`, where Home lists it:

```python
omip.install("github:PyDevices/apps/apps/eyecam")
```

It needs a firmware with the camera modules and, for detection, model files on
the card: its [README](../../apps/eyecam/README.md#put-it-on-a-board) says
which.

## Start Home when the board starts

Home's `main.py` goes at the board's root:

```python
omip.install("github:PyDevices/apps/apps/home/main.py", target="/")
```

Reset the board. Home comes up with a tile for each app you installed, on a
tab per category; Info is on the System tab. On CircuitPython, remove `code.py` first (`os.remove("/code.py")`):
CircuitPython runs it ahead of `main.py`, and a freshly erased board has one. Installing Home doesn't touch `main.py`, so a board that
starts something else keeps doing so until you run this line.

If Setup is installed and still has steps to do, Home offers to open it.
**Not now** hides the offer and leaves Setup on the System tab.

A board that should start in Eye Camera, as a camera does, takes Eye Camera's
`main.py` in its place:

```python
omip.install("github:PyDevices/apps/apps/eyecam/main.py", target="/")
```

Like Home's, it joins the Wi-Fi in `settings.toml` ([`secrets.py` on older
firmware](#before-you-start)) or a network the board remembered, and starts
WebREPL once the picture is up. With no network to join, Eye Camera runs
offline, keeps looking, and offers Wi-Fi setup over Bluetooth.

## Start in one app, with Home behind it

A board can start in any app and still have Home and every other app one
press away. Copy Home's `main.py` to the board and change the app that
`launcher.boot` starts, here the Camera app (`apps/camera`):

```python
import applibs.app

if not applibs.app.run_pending_script():
    from appdev import lvgl
    app = lvgl.start()
    from applibs.app import boardshell as shell, wifi as net

    shell.quiet_app_timers(app)
    launcher = shell.TouchLauncher(app, home="home")
    launcher.scan("apps")
    launcher.shell = shell.TouchShell(launcher)
    launcher.boot("camera")
    net.boot()
    applibs.app.serve()
```

The Home button, and BOOT on a board that has one, still go to Home. For a
board with one job, where nothing else should show, name that app as `home=`
too: then Home is never started, and the Home button comes back to the app.

## Updating, and a particular version

Pass `version=` to install a specific release from the OmniPython index.
The app, its shared libraries, and the apps folder's `__init__.py` all come
from that release while the index still carries it. The index keeps
the newest final, pre-release and development release of each app, and
every release of the shared libraries from 0.2.1rc10 on. For an older app,
install its tag from GitHub, as below. Older index entries, published
before release minimums, select the latest shared libraries.

With a `github:` address, pass the tag including its `v` prefix. The app and
apps folder's `__init__.py` come from that tag. The compiled `applibs` bundle
comes from the index: the newest one, provided it is at least the version the
tag names as its oldest. Tags before v0.2.1rc10 name none and take the latest
bundle. If the index's newest bundle is older than that, omip says so before
changing any files. Leave out `version=` to
follow the default branch, which takes the newest bundle in the index. A
release changes that minimum only when the apps need a newer bundle.

Plain `mip` can install an old release too, but only when you name the
OmniPython index, because its default index has no `applibs`:

```python
import mip
mip.install("github:PyDevices/apps/apps/home", version="v0.2.1rc14", index="https://lib.omnipython.org")
```

Use omip, not `mip`, for 0.2.1rc10 to 0.2.1rc12. In those releases `applibs.app`
needs `applibs.bt`, which needs `applibs.app` again, and `mip` never finishes
following the loop. omip installs them:

```python
omip.install("github:PyDevices/apps/apps/home", version="v0.2.1rc11")
```

Use `omip.update("app-clock")` for an app installed from the index. Its
shared libraries update with it, along with installed apps whose new
releases need those same library versions or newer. Installing a newer app directly
leaves older apps running with the shared libraries it installs. Use
`omip.update` to bring those apps up to the same release. If the firmware has
a different version of a required library frozen in, a current omip reports
which version the app needs before changing files. If the update needs a
pre-release of an outside library, pass `pre=True` or wait for a suitable
final release.

What each app does, and what it needs from the board, is in
[the apps](../reference/apps.md). How `omip` finds packages is in omnipython'
[bring-up guide](https://github.com/PyDevices/omnipython/blob/main/docs/guides/bring-up-a-board.md#2-installing-over-wi-fi).
