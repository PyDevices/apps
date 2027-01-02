# Changelog

## v0.3.3.dev3 (2027-01-02)

- Connections: restore saved routes before a boot auto-pick takes over (#939)
- Release workflows: verification waits for PyPI's file list (#937)
- Prepare release: raise dependency floors without editing workflows (#936)
- Release workflows: verification waits for PyPI's index (#934)

## v0.3.3.dev2 (2027-01-01)

- Connections: restore saved choices before applying new devices (#931)
- packaging: build the apps wheel without setuptools warnings (#929)
- packaging: keep the apps wheels on OmniPython 0.11 (#930)
- tests: the midi_not_chosen plant fails loudly without set_auto (#928)

## v0.3.3.dev1 (2027-01-01)

- CI: exercise plug and play with the real registry (#923)
- releases: verify published Home packages (#922)
- Bluetooth: pair devices from Settings and Connections (#921)
- Connections: automatic device switches and Undo in Home (#920)
- Gate: count other jobs named gate or evaluate (#919)

## v0.3.2 (2027-01-01)

- applibs: require omnipython 0.11.0 or newer (#917)
- Gate: decide from events and never hold a runner while other checks wait (#916)

## v0.3.1 (2027-01-01)

- Prepare release: an unset floors input asks for no floor (#913)
- CI: a gate job that waits for every other check (#912)
- Dependency floors: generate Apps package and test requirements (#910)
- Cast display: use HttpDisplay for browser mirroring (#909)
- Publishing: require the selected Apps release tag before building (#911)
- 0.11.0: Migrate Apps to httpserver (#908)
- launcher: a script tile's restart_into() hands off, not back to Home (#907)
- Home: bring up Ethernet from settings.toml (#905)
- Home: skip Wi-Fi and Bluetooth LE on a board without a radio (#902)

## v0.3.0 (2026-12-28)

- Floors: the omnipython 0.10.0, audiodsp 0.7.0 and library finals (#903)

## v0.2.1rc44 (2026-12-27)

- Eye Camera: keep recording after switching to 1080P (#900)

## v0.2.1rc43 (2026-12-26)

- Bluetooth speaker: buttons and connections still answer when audio runs behind (#897)

## v0.2.1rc42 (2026-12-26)

- Bluetooth speaker: play smoothly through USB speakers that convert the rate (#895)

## v0.2.1rc41 (2026-12-25)

- Bluetooth speaker: reserve the 44.1 kHz audio output when the service starts (#892)
- Bluetooth speaker: the music no longer stops when the phone asks about texts (#884)
- CI: a Release pull request runs the release check, not the full suite (#890)
- Home: no NoneType line at boot when WebREPL has no password (#888)
- appkit tests: a timed-out round trip prints the child's output (#885)

## v0.2.1rc40 (2026-12-25)

- applibs.program: a source already down at the first read is not a press (#881)

## v0.2.1rc39 (2026-12-25)

- packaging: omnipython-apps and omnipython-applibs name their repository, so About lists them (#877)

## v0.2.1rc38 (2026-12-24)

- Camera: a card held by another program isn't reported as missing (#872)
- install docs: pip needs --pre for release candidates (#869)
- About: Packages lists installed distributions on Android (#871)
- Roadmap: a USB port button that hands USB back to CircuitPython (#867)

## v0.2.1rc37 (2026-12-24)

- apps: omnipython-applibs is a floor, raised only on request (#865)
- Tests: a pull request skips app jobs whose applibs subfolders it didn't change (#862)

## v0.2.1rc36 (2026-12-24)

- connections: the Android Runner lists the phone's sound routes and MIDI ports (#857)
- Connections: USB port page for CircuitPython, applied at a reset (#859)
- Tests: how to run the picker checks against an installed wheel (#860)
- Now Playing: follows the device ticked under Use in Connections (#858)
- Setup: no phone hotspot on CircuitPython (#856)

## v0.2.1rc35 (2026-12-23)

- Setup: tell a phone to keep the network when the page isn't on port 80 (#853)
- Setup: the first page load no longer fails on the Assistant step (#852)

## v0.2.1rc34 (2026-12-23)

- Setup: a phone can join the hotspot on CircuitPython (#851)
- CI: Ostinato's job back on the newest Python (#849)

## v0.2.1rc33 (2026-12-23)

- Home: a screenless board with no remote password keeps serving (#847)
- Setup: Skip, Save and Join work on CircuitPython (#845)

## v0.2.1rc32 (2026-12-23)

- Connections: keep This board Bluetooth roles on at start (#839)
- tests: import apps and applibs from the checkout, not installed wheels (#840)
- Connections: allow browser permissions from the Pair list (#838)
- Setup: finish on the board when the phone finishes (#837)

## v0.2.1rc31 (2026-12-23)

- Settings: Bluetooth page draws with the radio off (#828)
- Setup: a Done button on the finished page (#829)
- Setup: apps need OmniPython 0.10.0rc35 for the captive hotspot (#832)
- Setup: offer Wi-Fi setup at boot on screenless boards (#823)
- Tests: the Improv catalog stub answers is_script (#831)
- Improv: open Setup after joining Wi-Fi (#826)
- Spotify: sign in from the device's Setup page (#825)
- Home: offer setup above the launcher (#822)

## v0.2.1rc30 (2026-12-23)

- Setup: walk through device setup on the screen or phone (#820)
- Connections: one Pair new device button for Bluetooth (#818)
- Setup: open the phone page through a captive hotspot (#815)
- Tests: run against OmniPython 0.10.0rc35 (#819)
- Settings: Bluetooth and USB cards open This board and USB port (#817)
- Connections: device pages refresh, show service status and close to Settings (#816)
- Tests: a pull request touching only the shared UI or setup libraries runs the appkit job (#811)
- Setup: serve guarded forms on the shared board web server (#810)
- Connections: Bluetooth HID and USB audio on device pages (#814)
- Text Editor: close safely after LVGL shuts down (#809)

## v0.2.1rc29 (2026-12-23)

- Apps: use the top-level OmniPython modules (#799)
- Connections: choose services from the device list (#802)
- app_packages.py: generate and check in seconds, not minutes (#806)
- Media Player: browse music and pictures from Home (#805)
- Connections: remember device ticks across restarts (#800)
- Text Editor: edit plain-text files from Home and Files (#804)
- castdisplay: keep mirroring before LVGL starts (#803)
- applibs.setup: add Wi-Fi, board name and assistant steps (#797)
- applibs.setup: share setup steps and their live state (#796)
- Release: hold the Apps index dispatch (#798)

## v0.2.1rc28 (2026-12-22)

- Camera and Spotify: use the shared boardweb server (#794)

## v0.2.1rc27 (2026-12-22)

- Now Playing: control Bluetooth playback from the board (#792)
- Bluetooth: keep the media link open for a remote display (#791)
- Spectrum: show the audio pump output in a separate app (#790)

## v0.2.1rc26 (2026-12-22)

- Stompbox, MultiFX: live input on Windows desktop Python (#788)
- Stompbox, MultiFX: live input on desktop Python without _audioif (#787)
- Roadmap: browse a phone's files over Bluetooth from Files (#785)
- docs: say which firmware release reads settings.toml (#784)

## v0.2.1rc25 (2026-12-21)

- Home: show full app names on narrow screens (#780)
- chatclient: declare omnipython-core mip dependency (#781)
- Eye Camera joins the Wi-Fi in settings.toml; docs drop secrets.py (#775)
- release: add Prepare release workflow (#778)

## v0.2.1rc24 (2026-12-21)

- bitworld: load board_config through appdev.load_board_config() (#776)

## v0.2.1rc23 (2026-12-18)

- Wireless Display: a cast ended by minimizing the window comes back on its own (#773)
- AGENTS.md: tips for working from a separate worktree (#772)

## v0.2.1rc22 (2026-12-18)

- Wireless Display: Ctrl+Alt gives the pointer back and turns the cast's mouse off (#763)

## v0.2.1rc21 (2026-12-18)

- Ostinato: checks measure how long the host starved the browser (#764)

## v0.2.1rc20 (2026-12-18)

- MultiFX, Stompbox: effect loads measured as the board runs them (#766)
- Stompbox: one effect, live, with a bypass switch (#758)

## v0.2.1rc19 (2026-12-18)

- Calculator: a Windows-style calculator app for Home (#765)
- MultiFX: live input only, no clip player (#756)

## v0.2.1rc18 (2026-12-18)

- Ostinato: the master stops waiting for a lagging engine; demo check waits for the list (#759)
- Synth Station: held keys get their voices back whenever the load has room for one (#757)
- castdisplay: Windows Wireless Display's mouse, keyboard and touch reach the app in Mirror and Cast only (#760)
- Rename Stompbox to MultiFX (#754)
- Ostinato: a late play keeps its first notes; checks at priority, with host stalls (#753)
- Ostinato checks: own page size, gate click only with a gate, warm-up (#750)
- install-an-app: install an old release with mip or omip (#752)

## v0.2.1rc17 (2026-12-17)

- Synth Station: voices the governor cut come back while keys are held (#747)
- Contract checks: find omnipython's lib in a worktree, keep fixtures out of the cwd (#749)
- Releases: stop asking for an all-apps page build (#746)
- Synth Station: a restored drum kit settles before playback starts (#744)
- CI: each package install stops below its next minor series (#743)

## v0.2.1rc16 (2026-12-17)

- Stompbox: load a mono clip once, in seconds, on boards (#741)
- Huey and applibs.app docs: pick the server at the REPL; pace CircuitPython console writes (#739)

## v0.2.1rc15 (2026-12-16)

- Bluetooth: phone contacts and recent calls, a contact card from Files, and Forget for each BLE device (#737)
- Link: listen in the background in all seven modes (#736)
- Connections: ESP-NOW peers and Thread networks under Links (#735)
- applibs and sayso: a simpletest for every module, under the module's name (#734)
- Engine tests: load audio checkouts before frozen modules (#732)

## v0.2.1rc14 (2026-12-16)

- Ostinato: tools/win_run.sh runs the README's Windows venv (#730)
- Ostinato: read the master feed status from audioutility (#728)
- Settings: the Look card redraws after an accent or light-mode tap (#727)
- Ostinato: a master LowPass exports what plays live on the desktop (#726)
- Ostinato: master_check reads a silenced part as no treble (#724)
- Audio: keep Stompbox routing, chime fades and Bit World voices (#722)
- Audio: keep MP3 retries and playback clocks accurate on 16-bit views (#723)
- Stompbox: play all four Lead pedals with mono USB mics on the P4 (#721)
- Synth Station, FM Synth, Info: count frames skipped to catch up (#720)
- Stompbox: keep all four Lead pedals playing on the P4 USB mic (#719)
- Roadmap: Home shows app names in full on a 170-pixel screen (#718)
- Audio: play and meter through audiodev, and follow Audio Out (#717)
- Home, Camera and Info: keep content inside a round screen (#715)
- Camera: hide mode and settings buttons when no camera opens (#714)
- Link: Videophone clears Talking... when you release the talk button (#712)
- Link: keep answers audible while the video doorbell draws VGA frames (#711)

## v0.2.1rc13 (2026-12-15)

- Link: clear Talking... when you release the doorbell button (#706)
- Link: show Walkie-talkie and Hands free when the mode list opens (#701)
- Settings: keep the page list inside a round screen (#707)
- Bluetooth Receiver: keep call buttons in reach on 170-pixel screens (#696)
- Small screens: midiEngine needs 800 x 480, Receiver row clears the clock (#694)
- Ostinato: the browser page opens with OmniPython 0.9.1rc12 (#704)

## v0.2.1rc12 (2026-12-15)

- Home: leave the port to a connected USB host, and say so in Connections (#687)
- Home, Camera and Clock fit a narrow 170 px screen (#691)

## v0.2.1rc11 (2026-12-14)

- Apps: run on audiodsp's five new modules (#689)

## v0.2.1rc10 (2026-12-14)

- Link: every mode finds its peer by name while a listener runs (#686)
- Apps: each app asks for the applibs it was released with (#681)
- Apps: settings rows, menus, questions and notices look the same everywhere (#679)
- Apps: check every app.json against a schema, and retire the old System folder (#678)
- Link: one app for the seven device-to-device modes (#677)
- Camera: photos, security and object detection in one app (#676)
- btreceiver: the call screen fits 240x320 and 320x240 panels (#683)
- Clock: one app for every face, and Home on round and small screens (#675)
- Tests: stay below audiodsp 0.6.21rc2, which renames modules (#680)

## v0.2.1rc9 (2026-12-14)

- Home and Bluetooth Receiver draw on firmware without icons (#674)

## v0.2.1rc8 (2026-12-13)

- Security cam: opens on a build without threads, with no RTSP switch (#665)
- Terminal: says so on a panel LVGL turns, instead of failing to draw (#666)
- Stompbox: says it needs a speaker on a board without one (#667, #671)
- Spotify: says the device is not a Spotify Connect receiver, not that it has no speaker (#668)
- Launcher: an app too big for a fresh heap goes back to Home (#669)
- Bar: a board's own speaker shows as a speaker, not sound off (#670)
- Clock: opens on CircuitPython before the board's clock is set (#672)

## v0.2.1rc7 (2026-12-11)

- applibs.ui.level: the segment meter joins it as Segments (#659)
- applibs.app.boardshell: one board shell module, with DeskShell beside TouchShell (#660)
- applibs.app.clock: one clock reads, sets and keeps the time (#661)
- applibs.ui: one palette; look draws from theme's DARK and LIGHT (#662)
- Spotify sign-in, Camera and Security cam pages share the board's web server, under /setup/spotify, /camera and /security; needs omnipython 0.9.1rc6 (#663)

## v0.2.1rc6 (2026-12-11)

- applibs.ui.controls: the instrument and effect panels move in from audioinstruments and audioeffects (#657)

## v0.2.1rc5 (2026-12-10)

- applibs: the five kits move in, each part under what it does (#655)
- applibs.app: Open with, so any app opens a file in the app that handles it (#646)
- appkit: an accent colour and light or dark mode, set in Settings (#645)
- appkit: quick settings from the bar, and one volume for the device (#644)

## 0.2.1rc4

- Bit World's folder and package are now `bitworld`. The apps follow omnipython 0.9.1rc4's module names: `omnipython.events` and `omnipython.keys`, `appdev.lvgl` with `start()` in place of `display_driver`, `pixelops`, `castio`, `cameraio`, `_sdl2`, `endpointkit.providers` and the `usbdev` packages. This needs omnipython and omnipython-desktop 0.9.1rc4 or later.
- applibs.ui gains the shared widgets: a setting row, a choice page, a text field, confirm and toast notices, progress and level meters, a waveform and a busy spinner. Update shows the spinner while it joins Wi-Fi, checks and updates.
- castdisplay is one of the apps' libraries now. Roku Cam, Settings' screen page and Backline install it with the other app libraries, and on a computer it comes in omnipython-applibs.
- applibs splits into applibs.ui and applibs.app, each installed on its own, so a board takes only the parts its apps import. Watch and Eye Camera share one wheel from applibs.ui.
- apps-small installs 38 apps for a board with less than 16 MB of flash: every app under 100 KB, plus Chess and Spotify.

## 0.2.1rc3

- Watch, Clock and alarm times follow the 12/24-hour setting in Settings, Device.
- The status bar clock shows local time while the forecast library is still loading, instead of UTC.
- Wi-Fi setup over Bluetooth (Improv) turns Bluetooth on from the main loop, so a board no longer hangs starting it from a timer.

## 0.2.1rc2

- The status bar picks where sound goes, shows an armed alarm and when the board is listening, and its clock reads 12-hour unless Settings, Device turns on 24-hour.
- Settings' USB page lists only USB; the Bluetooth page has the board as a keyboard, mouse or gamepad.
- Spotify blanks the old cover as soon as the track changes and catches a track's end sooner.
- Watch fills a screen that isn't square with the face's background.
- Every app installs the apps folder's `__init__.py`, so apps copied from a computer start on CircuitPython.
- Backline is no longer published as an app; it lives in `programs/backline` for copying onto a board.

## 0.2.1rc1

- Update lists the newer releases of installed libraries and apps and installs them. A library the firmware can't run yet waits for a firmware update, and Home finishes an update a reset stopped partway.
- Show apps hides or shows any app from one list; the Shell app is gone.
- A USB mouse on the host port moves a pointer, and keyboards and mice come through appdev.
- A Bluetooth speaker whose output wouldn't open is tried again while the phone plays.
- Wi-Fi setup over Bluetooth, Chess and MIDI Controller no longer nest an asyncio loop. Roku remote is left out of Home on a screen smaller than 800 x 480.
- This needs omnipython-desktop 0.9.1rc1 or later.

## 0.2.1.dev4

- Home draws its first screen before it loads every connection provider, about 5 s sooner on a QT Py and 9 s sooner on an ESP32-S31.
- The status bar asks a tenth of its connections ten times a second rather than all of them once a second, so a board no longer stalls for up to a quarter of a second each second, and notes from a MIDI controller land on time more often. A rescan with no USB drive plugged in looks at the SD card only. This needs omnipython 0.9.1.dev6 or later.
- A MIDI controller whose link stops is reported once and opened again 2 s later, rather than filling the console with the same error.
- The clock keeps its time zone from boot, and a service whose app isn't installed is left out without a message.

## 0.2.1.dev3

- The board synth starts opening its SoundFont within a tenth of a second of a chosen MIDI controller connecting, in any app, and opens the sound output then too. A note played once the bank has loaded, about 2 s on an ESP32-S31 with it on an SD card, no longer waits for either.
- MP3 Player starts a song on a Bluetooth speaker with the speaker's buffer mostly full.

## 0.2.1.dev2

- The board synth opens its SoundFont as soon as a MIDI controller chosen under MIDI in connects, so the first notes you play are no longer held back by over a second while it loads.
- MP3 Player plays when the heap is broken into pieces, with a shallower buffer, and says on screen what stops a song. A song that follows an MP3 of another format no longer stalls.

## 0.2.1.dev1

- Services keep running while you switch apps: a Bluetooth speaker, a Spotify speaker, the board synth under MIDI out, Cast media (a DLNA receiver for the board's own files) and alarms that ring over any app, with Snooze and Stop. A ringing call shows on the status bar.
- A second screen: Home's pages on a TV, an app kept casting as you go Home and open others, and Split, which puts the app on the TV and turns the board into its trackpad, gamepad or MIDI surface. Casting moved into Settings and a Cast to file action, and the Cast app is gone. A Roku lists the board's videos, music and photos in Roku Media Player.
- New apps: Alarms, Files (browse flash, the SD card and a USB drive, and act on a file), Photos (the pictures on a phone or camera plugged into the board) and Snake. REPL is now Terminal, and opens a serial port chosen in Connections.
- File actions: an app holding a file can share it, send it over Bluetooth, cast it or open it in another app. Camera and MP3 Player share the last shot or the song playing.
- Settings has a page for each part of the device: hotspot sharing, REPL and files over Bluetooth, Improv Wi-Fi setup, paired devices with Forget, received files, the USB sound card role, and link apps' setup so the doorbell or the baby monitor is heard with any app open.
- Connections is grouped, lists MIDI out before MIDI in, and points to Settings when a group is empty. Camera apps use a USB webcam or a medialink camera chosen there, and Backline follows an OSC app.
- The SD card shared over USB as a drive is kept across a restart, and apps keep off it while a computer has it.
- Bluetooth Receiver shows caller names, has a keypad, and reads and answers texts. Security cam streams RTSP with sound beside MJPEG, for a recorder.
- MP3 Player says why it can't play with no output, fills its buffer before playing, and plays nothing on the old output during a change; a classic ESP32 gets no spectrum.

## 0.2.1.dev0

- Spotify sets up and signs in from its own screen, on a board as well as a computer: the form stays above the keyboard and MicroPython saves the config.
- Cast to lists DLNA renderers beside the Rokus on a computer, and a board's Cast app casts its screen to one. Link apps find each other with mDNS or SSDP, and touchkit's Roku remote finds Rokus with OmniPython's `ssdp` module.
- Connections offers a LoRa radio and medialink peers, and Synth Station, Backline, Stompbox and Gamepad follow its choices.
- A board with no USB host no longer stalls every 2 seconds, which broke up a Bluetooth speaker's sound in every app. The guides say how to play through a Bluetooth speaker and how to share the board's files with a computer over USB.
- MP3 player runs songs into each other, shows one meter whatever the output, fits its spectrum on a board with 2 MB of PSRAM, and keeps its memory when the output changes. midiEngine drops voices when the board can't keep up, rather than breaking up.
- Now-playing screens draw accented letters, such as Beyoncé and Sigur Rós.
- On a computer, Object detection runs through onnxruntime, and Wake word runs on LiteRT with `pip install "omnipython-apps[wake]"`. MP3 player and Stompbox open on a Windows account with no Music folder.
- Home Assistant says up front that MicroPython's browser page has no HTTP client, and Ostinato fetches its fonts from omnipython-lvgl.

## 0.2.0

- Connections: pick a board's MIDI links (UART, Bluetooth, USB), its Bluetooth keyboards, mice and gamepads, a phone's audio and calls, the board's serial ports, storage places, an ESP32-P4's cast targets and a board's own camera. MIDI Controller, midiEngine and FM Synth use the links you chose, and Gamepad reads Bluetooth pads.
- Settings has a Brightness slider on boards whose backlight can dim. Songs, photos, models and SoundFonts each live in one place on every device, and an app's downloads carry their sha256 so `omip` fetches them once. `mcuctl omip` installs an app from a computer.
- MIDI Controller, Synth Station and Backline play keys, pads and pedals together; a knob reaches every control; Gamepad follows each finger and MultiTouch plays chords.
- Medialink apps fit a 240 x 240 or round screen, Detect and Wake word fetch their model the first time they open, and the Cast receiver sweep no longer ends a WebREPL session. Huey and Backline share one list of assistant servers.
- Closing the window while Home starts ends quietly, and on an ESP32-S2 or S3 midiEngine leaves the one USB port to the computer.
- REPL, Shell, Gamepad and Wake word open on a computer, and Home on desktop MicroPython opens a script app and comes back after it.
## 0.1.4

- `pip install omnipython-apps` installs every app, the libraries they share and everything else they need on a computer, so `omnipython-apps` opens Home, or `omnipython-apps chess` one app, from any folder. On Windows it opens no terminal window, shows why in a message box when Home can't start, and `--add-shortcut` puts OmniPython Apps in the Start menu. It needs omnipython-desktop 0.8.2.dev14 or later.
- New apps: About, Chess, FM Synth, Home Assistant, Roku camera and Stompbox. Vamp is removed.
- Home opens Watch on a round or small screen, lays its grid out to the screen's shape, and leaves out an app whose `"screen"` in `app.json` is bigger than the display, on MicroPython and CircuitPython too. appkit's `Launcher.scan()` raises `OSError` when nothing it reads holds an app, instead of giving an empty Home.
- Apps that make sound or use a camera follow the Connections picker and move when the choice changes. Video Camera, Security cam and Eye Camera run on a computer with its own camera.
- In a browser on Pyodide, Backline, Clock, Weather, Huey, Roku remote, Spotify and Chess open, MIDI apps hear Web MIDI, and the all-apps page runs a script app given as `?app=`. Ostinato draws its icons with the icons package.
- FM Synth, Synth Station, the MIDI engine and Gamepad hear a USB keyboard through the USB host Home runs. chatclient runs on CircuitPython.

## 0.1.4.dev12

- `omnipython-apps` and `omnipython-apps-terminal` open Home with every installed app from any folder. Started from a folder holding a folder named `apps`, such as the parent of a checkout of this repository, they used to read that folder and open an empty Home.
- appkit's `Launcher.scan()` raises `OSError` when neither its folder nor anything frozen in holds an app, instead of giving an empty Home.

## 0.1.4.dev11

- Spotify opens on the Pyodide page as the remote, through the browser's HTTP, instead of stopping with "no sockets"; it still reads its setup files from `/data/spotify`.
- soundmodule plays from Web MIDI in a browser page (Pyodide or MicroPython's WebAssembly port), and `--play` plays through `boarddev.audio_out` on every host.
- Bluetooth Receiver shows "TRACK 2" rather than "TRACK 2 OF 1" when the phone's track count is its queue.
- Needs omnipython-desktop 0.8.2.dev14 or later, which says it needs Python 3.10.

## 0.1.4.dev10

- On Windows, when Home can't start, `omnipython-apps` shows why in a message box, the error first and its traceback under it, instead of closing with nothing on screen.
- Needs omnipython-desktop 0.8.2.dev13 or later, whose window opens on Python 3.12 (before it, Home there fell back to SDL, and without SDL2.dll didn't open) and which brings SDL2.dll on Windows.

## 0.1.4.dev9

- `omnipython-apps` opens Home, or `omnipython-apps chess` one app, with no terminal window on Windows; `omnipython-apps-terminal` keeps the terminal for what the apps print.
- On Windows, `omnipython-apps --add-shortcut` puts OmniPython Apps in the Start menu with its icon, and `--remove-shortcut` takes it away. Home has a taskbar identity of its own, which the shortcut carries too, so its taskbar button is named OmniPython Apps.
- Needs omnipython-desktop 0.8.2.dev12 or later, whose window shows the OmniPython mark on Windows.

## 0.1.4.dev8

- `pip install omnipython-apps` installs every app as the package `apps`, with omnipython-applibs of the same version, LVGL and omnipython-desktop, so `import appkit; appkit.run()` opens Home on a computer. The same package installs with micropip on Pyodide. It needs omnipython-desktop 0.8.2.dev11 or later, which opens an 800 x 480 window.
- Home Assistant: a new wall panel app for a Home Assistant server's lights, switches and sensors.
- Every app gets the board's dark theme on a computer too, so Home Assistant's "Not set up" screen and the other apps' white text no longer sit on LVGL's light background.
- Install: how to put the shared libraries on desktop micropython and circuitpython.
- The examples say which simpletests ran on OmniPython 0.8.2.dev9.

## 0.1.4.dev7

- chatclient runs on CircuitPython: it opens, writes and reads its connections through omnipython's `sockets`, so it needs omnipython 0.8.2.dev9 or later. sayso finds its HTTP client on its first request, so importing it no longer needs Wi-Fi up.
- Bluetooth Receiver and Spotify's now-playing screen open on firmware built without svgio: their player icons come from the icons font instead.
- In the browser, Roku remote, Roku camera and Spotify say a page can't open network sockets instead of waiting at "joining Wi-Fi..." for good. On Pyodide, Chess's Bluetooth guest runs without a thread and FM Synth hears Web MIDI. Baby monitor and Hands free say "No microphone" and why when the browser refuses it. About no longer shows LVGL's version as OmniPython's.
- chatclient's simpletest says it runs on stock MicroPython.

## 0.1.4.dev6

- Home's grid follows the screen's shape: 4 by 2 tiles on a landscape screen, 2 by 4 on a portrait one and 3 by 3 on a square one.
- In the browser on Pyodide, Backline, Clock, Weather, Huey, Roku remote and Spotify open instead of stopping on "can't start new thread", and Wake word says what it needs instead of crashing back to Home.
- FM Synth opens its bank when the app is frozen into the firmware, as on the all-apps browser page.
- On a computer, MIDI Controller opens on the computer's own MIDI outputs, and Bluetooth LE MIDI works on CPython. Weather starts on the place the computer's IP address is in and leaves its clock alone.
- Roku remote and Spotify get online on unix MicroPython, and in the browser page they say a page has no sockets instead of "joining Wi-Fi..." for good.
- Backline's desk view casts over Miracast only; `companion:HOST` is gone.
- Vamp is removed.

## 0.1.4.dev5

- Synth Station says, in the middle of its screen, that it needs a board with audio out, instead of opening to an empty screen on a board that has none.
- Baby monitor sends every sound again, thuds and bumps from the cot as well as cries.

## 0.1.4.dev4

- About, a new System app: the board's name and chip, its firmware, OmniPython and package versions, memory, storage, network, and the open-source licences and credits. Its first screen draws in about a second.
- Chess, a new game: play its engine at five levels, or a friend's board or computer on the same network. In a browser page, Friend connects to a board or computer nearby over Bluetooth.
- Roku camera, a new app: the board's camera full screen on a Roku over Miracast, with Start, Stop, size, frame rate and picture controls on the board's screen.
- Spotify takes Bluetooth Receiver's look, and both show twelve spectrum bars under a smaller cover while the board plays. The bars are taller on small screens and show for streams without a title too.
- FM Synth plays only the Bluetooth device it remembers, shows `BT REFUSED` for another, and its `BT NEW` pad lets a new one in.
- FM Synth, Synth Station, the MIDI engine and Gamepad join the USB host Home already runs, so a USB keyboard is heard on an ESP32-P4 WIFI6 DEV-KIT.
- Video doorbell stops talking when the talk button is released.

## 0.1.4.dev3

- FM Synth, a six-operator FM synthesizer played from a MIDI keyboard or over Bluetooth MIDI, with every parameter of a voice on its screen and 32-voice banks in the classic bulk-dump format.
- An app can name the smallest screen it is made for (`"screen": [800, 480]` in its `app.json`), and Home leaves it out on a smaller one. FM Synth needs 800 x 480.

## 0.1.4.dev2

- Stompbox is a board of up to four pedals from audioeffects, each drawn in the style of the kind of pedal it models, with starter boards, saved boards and a MIDI foot controller that switches the first four.
- In a browser, Stompbox plays the microphone live through the board, and its delay comes back to a quarter of a second after the page is held up.

## 0.1.4.dev1

- programkit's press timing works on a computer too, so a desktop board with touch or keys no longer fails on its first press.
- Simple tests for eight libraries, and the examples share one way to run them.

## 0.1.4.dev0

- Home opens Watch on a round screen or one smaller than 320 by 240, a 240 by 320 portrait screen included.
- Wake, Detect, Watch and the status labels fit small and round screens, and Watch's hybrid face keeps its time and date apart on a narrow screen. The REPL app says it's starting, and the all-apps browser page opens and closes apps cleanly.
- Apps that make sound or use a camera follow the picker: Backline, Stompbox, Spotify, Walkie-talkie, Baby monitor, Doorbell, Hands free, Surveillance camera, Video doorbell and Videophone play, listen and show video on the device chosen there, and move when the choice changes.
- Connections keeps its choices across restarts, lists Ethernet and a computer's cameras, and reruns its checks.
- touchkit lists the board in a computer's Network folder, with a switch in Settings. Home's launch stops trying to join Wi-Fi after 30 s and carries on.
- Backline: a song asked for "four times through" comes back four times through.
- USB keyboard: Caps Lock types capitals and lights its LED.

## 0.1.3

- Watch, a home screen for round and small screens: a watch face first, then a wheel of apps. Watch and Clock open on the hybrid face, Weather fits a 240-pixel watch, and its words stay clear of the Home button on a round screen.
- Eye Camera is an app of its own in `apps/eyecam`, installed by name. It also runs in the all-apps browser page, on the Video tab, with the page's camera and object detector.
- Bluetooth Receiver plays a chime over the music when a call rings and when a new text arrives.
- Home: a tab with more apps than its grid holds turns in pages, with dots, where before the extra apps never showed.
- In a browser page, Connections lists the page's MIDI ports, gamepads, speakers, microphones, camera and serial ports, and the apps use what's chosen there: MIDI apps play and hear the page's other tabs, Gamepad tests the browser's pad, Video Camera runs, and the REPL can be a terminal to a board on a serial port. The page keeps what was chosen.
- Weather in a browser opens on the visitor's own forecast. Detect's status line names the model that runs.
- Backline and Bit World start in a build with every app frozen in.
- Releases publish the all-apps page to apps.omnipython.org.

## 0.1.3rc5

- Home: the board's own apps share a System tab, with Info (what System was), a new Settings app, a new Hidden apps app, the REPL and the Shell; Gamepad has a Games tab. Settings sets the board's name and holds the Wi-Fi power saving switch on every screen size, and Hidden apps lists what's hidden, with each reason, and puts it back.
- Home: the tabs are as tall as the status bar, and on the home screen the bar's title is just the Home icon. A title too long for its tile takes a second line where the tile has room, and small tiles with room for it show a 48 px icon.
- appkit: an app that takes the whole screen, such as Clock or Huey's Perch, gets a small square glass Home button you can see the app through, in place of the solid 128 px one. The corner Home buttons show the Home icon instead of the word.
- Touch, a new app on Home's System tab: tap five targets and it says whether taps land where you touch and, if not, whether the axes are swapped, mirrored, turned, scaled or offset, and which rotation table entry and calibration would be right.
- Camera and Detect show a live preview on a panel with no framebuffer, such as the ESP32-P4X-EYE's SPI display, where before they stopped at "no framebuffer".
- The Camera program's Home tile says Eye Camera, so it no longer shares its name with the Camera app.
- Text fields take keys from a hardware keyboard, or from the browser showing a RemoteDisplay screen, where before they went to the on-screen keyboard.
- deskkit: when the time-zone lookup fails at boot, it tries again after a minute and then at longer waits, so the clock no longer stays on UTC until the next daily sync.
- Camera's install guide says the firmware brings mp4mux and how long the install takes on an ESP32-P4X-EYE.

## 0.1.3rc4

- Bluetooth Receiver, System, Huey, Backline and the status bar fall back to LVGL's default font on a firmware without the larger Montserrat sizes, such as the ESP32 Audio Kit's, where Bluetooth Receiver failed to start.
- The status bar's clock shows local time, the same as Clock, once deskkit has found the time zone.
- Closing an app that held an SPI SD card unmounts it cleanly, where before the close failed and Home restarted.

## 0.1.3rc3

- Home and Wake word fit a 170 px wide screen, such as the T-Display-S3 and T-Embed. Home starts its own row below the status bar's cap when the cap would cover its title and buttons, and Wake word lays itself out from the app's area: the ring beside the text on a wide screen and above it on a tall or square one. A missing model's message also shows under the ring, where it wraps.

## 0.1.3rc2

- Each app and each shared library is its own package on the library index. An app's package.json lists, under `applibs`, the libraries it imports, and `lib/applibs.json` says what each library needs, so `omip.install("app-btreceiver")` brings only appkit, controlkit, deskkit, spectrum and touchkit. The libraries no longer pull in the instruments; MIDI Engine still names audioinstruments and audioeffects in its own package.
- Bluetooth Receiver: the now-playing screen fits any display size. From 600 x 360 up it looks as before; on 480 x 320 and 320 x 240 a smaller cover sits beside the track and the controls run along the bottom; on square and round screens everything stacks down the middle, clear of the Home button.

## 0.1.3rc1

- appkit: one bar along the top instead of two. The status bar carries Home, the app's title and its status line, then the clock and the icons, so apps get up to 32 px more of the screen. On a narrow screen the status line takes a row under the bar only once the app asks for it, and the app's area makes room before the app lays out, so nothing is cut off at the bottom. Home's settings and hidden-apps buttons are on the bar too, and the tiles take the row they used.
- touchkit: under the compact cap, the title row sits inside the circle on a round screen, with Home at its left.
- Apps that have a status line ask for it before they measure their area: Spotify, MP3, Roku, Cast, Camera, Detect, Security, midiEngine, Backline, Stompbox, Surveillance Camera and Videophone.
- Bluetooth Receiver: the calls switch moves into the app's area when the bar is too narrow for it.
- applibs: the apps extra asks for omnipython-desktop 0.8.1.dev5 or later, the first with the status bar's Bluetooth item.

## 0.1.3.dev6

- appkit: mirror a board's screen to a browser from the picker's Cast to, behind the board's WebREPL password; the status bar shows a cast icon while it's on, and "viewing" while a browser watches.
- appkit: type on a USB keyboard plugged into the board's host port.
- Backline: the asked-for song shows on a board's own desk; one view's art at a time, so the desk opens on an 8 MB board, and switching views is quicker.

## 0.1.3.dev5

- applibs: one package on the library index holds every library in lib/, chatclient included, so `mip install applibs` brings them all, and a library added to lib/ is published with it. Each app's package.json asks for applibs.
- Backline: a drum machine played with your foot, from a switch on a pin, the BOOT button or a MIDI foot controller, with a desk view on the box, another computer, a browser or a TV, and grooves you can ask for in words.
- appkit: a status bar, on by default, and a picker over the running app for every connection that pairs, joins and asks for a password or PIN on the keyboard. Apps follow the sound output, MIDI and network chosen for them, and Home and the apps draw with icons instead of iconkit.
- Home: hide an app that can't run here, and put it back.
- midiEngine: reads the MIDI inputs chosen in the picker, and moves when they change.

## 0.1.3.dev4

- Bluetooth Receiver: shows the phone's battery and signal, has a call card, and shuffle and repeat buttons that follow the phone's player.
- Bit World: frames make a tenth of the garbage they did, draw without returning an Area, and put frames and sprites outside the heap where the firmware has offheap.

## 0.1.3.dev3

- controlkit: EnvelopeView draws a multi-stage envelope and RoutingDiagram draws an operator routing diagram.

## 0.1.3.dev2

- Stompbox: recordings keep every block the audio pump sends. A block that landed while the recorder was reading used to be lost and another doubled, about 29 splices a second on an ESP32-P4.

## 0.1.3.dev1

- soundmodule: opening a bank makes channel 1's and the drums' instruments, so the first key on a keyboard plays on time. With a large SoundFont on an ESP32-P4 that first note took 200 ms or more; it now takes about 50 ms. It needs audioinstruments 0.5.3.dev2 or later.
- Ostinato installs the released stack without `--pre`.

## 0.1.2

- The 0.1.2 release: everything in 0.1.2.dev1 to 0.1.2.dev16 below. `pip install omnipython-applibs` gets it from PyPI.

## 0.1.2.dev16

- omnipython-applibs is on PyPI, pre-releases included: `pip install --pre omnipython-applibs`.

## 0.1.2.dev15

- appkit: a launcher switch tries to allocate the heap an app wants before it restarts the board. On an ESP32 whose heap grows on demand, switching apps no longer restarts it for room it could have had.
- Camera: closing it closes the camera, and the next open makes a new one, so its frame buffers are free again. A 1080P photo on the ESP32-P4X-EYE encodes on the P4's JPEG engine, in under a second instead of ten.
- Synth Station, midiEngine: play them over Bluetooth MIDI on a board with Bluetooth LE. It uses `midiports.ble` from omnipython 0.8.0.dev24 or later.
- Synth Station: a pause in the main thread no longer counts as starved sound, and a board playing on its own I2S reports the silence the driver counted, where the firmware has it.
- Bluetooth speaker: a one-second sink, so a phone's bursts don't drop frames; it needs omnipython 0.8.0.dev20 or later.
- Home: a Wi-Fi connection that `boot.py` already made stays up, and a running WebREPL is left alone.
- Bit World: colors come from the palettes library, which installing the app now pulls in.

## 0.1.2.dev14

- appkit: a worker no longer hangs when a callback submits a job while another `submit()`, `pending()` or `cancel()` is running on the same thread.
- sayso: the same fix for a callback inside a call on its own thread.
- The apps are named OmniPython: environment variables begin `OMNIPYTHON_` (the `PYDEVICES_` names are no longer read), and the packages and mip names are `omnipython-*`.
- Huey: lite-assistant is the default server, and speech starts with the first words.
- Huey's Perch: needs svgio's compact form; Huey is "he" throughout.

## 0.1.2.dev13

- Huey: a new app. Hold Huey the chameleon, ask him something out loud, and he answers in speech and a speech bubble, acting the answer out with a mood, colours, a prop or a place. It talks to an OpenAI-compatible server named in its settings file.
- Huey's Perch: a new app of vector art drawn by svgio. Huey, a chameleon, walks, catches bugs and changes colour at the coast, a workbench and a desk, with each season ready before it shows. It needs firmware with `svgio`.
- appkit: a worker's `done()` runs on the main thread on an ESP32 too. There it could run on the worker's own thread, and a `done()` that submitted the next job could stop every timer on the board.
- Synth Station: an instrument for each MIDI channel, with one voice cap shared by every instrument playing; on boards that play through `audio_out` it caps voices and counts underruns.
- Stompbox: a level meter and a clip light beside Master.
- Ostinato: layouts for phones and for windows around 1280x720; `fetch_midi.py` finds midiports where it lives now.
- controlkit: an encoder's ring can fill from the middle or show one dot, and an encoder in a small cell drops its legend.
- sayso: Spotify's limits are checked before a request, and removed endpoints are marked.
- songmodel: the front panel page installs with the package.

## 0.1.2.dev12

- Gamepad: a new app that makes the board a USB game controller, or tests a gamepad plugged into its USB host port. It needs pydevices 0.8.0.dev20 or later, and firmware that freezes `usb.host.hid_generic` for the host side.
- MIDI Controller: a new app with pads, knobs, faders, a mixer, an XY pad and keys. It plays out as a USB MIDI device, to a synth on the USB host port, over BLE-MIDI, or to a computer's or a browser's MIDI outputs.
- Vamp: a front panel for an 800x480 touch screen, and a take recorded from the box's MIDI keyboard.
- touchkit, Desk Clock, Card: the board answers to `boarddev.name()`, the one name Wi-Fi, Bluetooth and mDNS use. It needs pydevices 0.8.0.dev20 or later.
- appkit: buttons, list rows, tabs, sliders and switches light up under the mouse.
- REPL: page back through the scrollback.
- Ostinato, Vamp: the MIDI loopback's name comes from `midiports.LOOPBACK` (PyDevices Loopback on Windows).
- Sound module: a REAPER bank file with the patch names.
- applibs: type stubs for the 61 public modules in `lib/`.

## 0.1.2.dev11

- touchkit.net: a CircuitPython board rejoins its network after the access point drops, on the same 30 s to 5 minute schedule as a first join. MicroPython's poll still stops at the first join.
- touchkit.net: an offline MicroPython board joins in the background through `wifi_manager.connect(wait=False)`, the route CircuitPython takes. It needs pydevices 0.8.0.dev19 or later.
- touchkit: Home leaves a WebREPL that `boot.py` already started listening, so an open session isn't dropped, and CircuitPython no longer prints an error about the missing `webrepl` module at every boot.
- midi-module: its install line names lib.omnipython.org.

## 0.1.2.dev10

- touchkit.net: an offline CircuitPython board keeps its screen. A join there holds the screen for about 10 s, and one used to start on every poll; now a failed join waits 30 s before the next, doubling to 5 minutes. `keep_time()` raises a `RuntimeError` when LVGL hasn't started, where it used to crash the interpreter.
- Bit World makes its four full-screen buffers first, so it fits on an 800x480 panel.

## 0.1.2.dev9

- touchkit.net: an offline CircuitPython board joins Wi-Fi through wifi_manager, where it used to print an error every few seconds and never join.

## 0.1.2.dev8

- CircuitPython: Clock, Weather, Roku and Spotify run there. appkit.net gives sockets, HTTP and the clock with the same calls on every Python: a socketpool on CircuitPython, with adafruit_requests for HTTP, and an SNTP query for the clock. The board now sets its clock from the network on CircuitPython too, and the timezone lookup from the IP address works there.
- An app.json can list what an app needs from the interpreter (`"needs": ["os.dupterm"]`), and Home leaves out an app this Python lacks. REPL needs `os.dupterm`, so CircuitPython boards don't list it.
- MP3 says so when the board has no audio out, and Bit World runs silent without `board_peripherals`, where both used to stop with an ImportError.
- Each app's package.json lists adafruit_requests under `circuitpython` when the app reaches HTTP.

## 0.1.2.dev7

- Weather shows a forecast straight away: until you choose a ZIP code it uses the city the board's public IP address is in (ipwho.is), marked with a location pin, in °F in the US and °C elsewhere. A place you choose wins and is the one saved; if the lookup fails, Weather asks for a ZIP code as before.

## 0.1.2.dev6

- deskkit: the clock runs on CircuitPython, which has no time.gmtime, so Clock shows local time there too.
- Install guide: what to do when CircuitPython installs stop with Errno 5.

## 0.1.2.dev5

- Clock shows local time before a place is chosen: when the board joins a network it looks up the timezone of its public IP address (ipwho.is), and again each day for daylight saving. A place chosen in Weather still wins.
- touchkit installs deskkit, which sets the board's clock on joining a network; a board without it now reports the missing package instead of skipping the clock.

## 0.1.2.dev4

- The board sets its clock when it joins a network, and again each day, so Clock shows the time without waiting for a forecast. With no place chosen it shows UTC.
- Home joins a known network and starts WebREPL at boot.
- Camera: the P4 camera program installs with omip, as a Home app or the board's main.py; it has a Home icon, and closes and opens again cleanly.
- Video Camera: the preview app's new name; it says photos go to the SD card when one is in.
- Video Camera, Detect, Security and Mp3 work on a display with no framebuffer.
- Synth Station installs controlkit, which its instrument panel draws with.
- Cast casts with the castdisplay package.
- Install an app: spots an older omip, updates it on CircuitPython, and removes code.py for Home.

## 0.1.2.dev3

- Install any app on a board with one omip line: each app has its own package.json and installs to /apps/<name>.
- REPL: the board's Python prompt as an app.
- Bit World: a script app with an exit button; Home's main.py doesn't build Home over a script app that runs on timers.
- Apps find and save their files on the SD card, then flash, then the data root.
- Models: one page says which model files Wake word, Object detection and Camera need, and where to get them.
- The libraries in the index declare what they import, so installing appkit brings iconkit; deskkit and programkit are published.

## 0.1.2.dev2

- Camera: the camera app for any ESP32-P4 board and a USB camera.
- Home and the apps draw Material icons from iconkit.
- Programs: Ostinato and Vamp move to programs/; internet radio, MIDI module and Bluetooth speaker run on any board.
- Sound module: patch, key and macro names for DAWs (MIDNAM and .ins).
- Sound card and Surveillance camera say what is missing on a board without it.
- touchkit: a board with no BOOT button role boots without a warning.

## 0.1.2.dev1

- appkit, touchkit and System run on CircuitPython boards.
- System: an at-a-glance check that scales from 240x240 to 1280x720, laid out inside the circle on round screens.
- appkit and Home: no restart after System, and a round-screen layout.
- Sound module: Expression (CC11) works on instrument parts as well as SoundFont parts, and a part keeps it when its instrument is made again, by a bank change or All Sound Off.

## 0.1.2.dev0

- Wake word: the app listens through medialink.wakeword and tflite.
- `appkit.run()` starts the folder's own Home when it has one, and keeps a scanned Home.
- Spectrum runs on CPython and moves every frame on a desktop window.
- midiEngine says on the status line when the sound can't start.

## 0.1.1

- midiEngine hears every MIDI input on a computer, and on a MicroPython without a
  native emitter it opens in a moment rather than 15 s over a network drive.
- Synth Station and midiEngine ask a computer's audio output for its low-latency
  profile, so a key sounds about 50 ms after it's played, not 200.
- sayso, the Spotify Web API client, moves into `lib/` and ships with `applibs`:
  on the library index, where it also installs on its own, and in
  `omnipython-applibs`. It imports as `sayso`, as before.
- The Effects rig app is gone. Stompbox replaces it.
- Object detection shows about two frames a second on an ESP32-P4. It was one
  frame every seven seconds, nearly all of it spent copying the preview to the panel.
- Stompbox is a real app: open it from Home on a board or a desktop interpreter,
  with Live where the board's microphone shares the speaker's clocks. On a board
  it measures the effect against real time, opens on the first one that keeps
  up, and says on screen when one you pick doesn't.
- touchkit's Home button and BOOT button work without `main.py` setting
  `shell.launcher`: making a `TouchShell` sets it. Before, they did nothing.
- Synth Station stops trying a voice count that went over budget until you lift
  your hands: each try stole a note you were holding.
- The shared libraries publish as `applibs`: on the library index, where each
  also installs on its own, and on TestPyPI as `omnipython-applibs`.
- The sound module: sixteen parts on one pool of voices, General MIDI from a
  SoundFont, audioinstruments' instruments on bank 80 and drum machines on
  bank 81, RPN pitch bend and tuning, reverb and chorus sends, and the
  Identity Reply. It runs headless on CPython, MicroPython and CircuitPython.
- Ostinato, the pattern sequencer and song editor, and Vamp, which plays its
  songs on a board, move into this repository.
- The instruments on banks 80 and 81 are audioinstruments' rack set. A
  program an earlier set had and this one doesn't plays nothing, and the
  programs after it keep their numbers. `Module.fill()` moves the
  instruments' notes and knobs into the sound: call it before each pull of
  `output` (`soundmodule.run` and `render_mid.py` do). MicroPython needs ulab
  built in as well as audiodsp.
- Ostinato plays audioinstruments' 33 instruments. Its new-project tracks, demo
  song and sketches use the rack's names, knob labels and drum notes; the
  browser app loads numpy for them. `tools/sketch_render.py` renders each
  song's tracks and checks every one makes sound.
- A gate that plays ordinary General MIDI files through the module and
  measures the result.
