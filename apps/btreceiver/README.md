![Bluetooth Receiver playing: a cover on the left with twelve tall spectrum bars under it; beside it the phone's name, the title, artist, album, track number and genre, a progress line with the codec between the times, and thin round transport buttons beside shuffle, lit, and repeat over a volume slider](docs/images/playing.png)

# Bluetooth Receiver

Bluetooth Receiver is a PyDevices app that shows the board's Bluetooth
speaker. Turn the speaker on, pair a phone or a computer with the board and
play anything: it plays through every app, and this one shows the cover, and
beside it everything the sender says: title, artist, album, track number and
count, genre, where the track is up to, and the codec and rate of the stream.
A line the sender leaves empty isn't shown. With **Phone calls** turned on,
the board is also the phone's hands-free unit: its battery and signal show
at the top, and its calls show on the screen.

## On a board

```python
import omip
omip.install("github:PyDevices/apps/apps/btreceiver")
```

Home shows it on the Audio page. It needs a firmware with `btclassic`. The
speaker it shows is applibs.app's Bluetooth speaker service, which plays through
the board config's `audio_out` on the audio pump, wherever Connections sends
it. The spectrum
needs audiodsp's `audioanalysis`; without it the app plays with no spectrum.
While a stream plays, twelve spectrum bars move to it under a smaller cover;
before there's a stream, the cover takes their room.
The screen lays itself out for the display it's on. At 800 x 480 the cover
and its spectrum fill the left and the rest stacks beside it. At 480 x 320 and 320 x 240 a
smaller cover sits beside the track, and the progress line, the transport and
the volume run along the bottom. On a square or round screen everything
stacks down the middle, and the cover, then the album and track details, give
way when there's no room for them. At 320 x 240 and on round screens the
cover is too small to give up room, so it shows no spectrum. The cover and its buffers take about
350 KB, so it wants a board with PSRAM.

![Bluetooth Receiver at 480 x 320: a small cover with tall spectrum bars under it beside the title, artist, album and track number, with the progress line, the transport, shuffle, repeat and the volume along the bottom](docs/images/playing-480x320.png)

![Bluetooth Receiver on an ESP32-S31 board with a 4.3-inch screen, under the status bar with Calls and texts and a Settings button at the top: the track beside its cover, and the phone's name, signal bars and battery above the title](docs/images/board.png)

Here it runs on an ESP32-S31 board with a 4.3-inch screen, with the
speaker's calls turned on in Settings, which the button at the top opens.
The phone had no mobile service when this was taken, so the status reads
No service.

## Use it

![The pairing screen: the Bluetooth mark in thin rings, the board's name as the title, three numbered steps and the PIN for older devices](docs/images/pairing.png)

The Bluetooth speaker is off until you turn it on. While it's off the app
says so, with a button that turns it on; Settings has the same switch, as
**Bluetooth speaker**. It stays on, through every app and across a restart,
until you turn it off there, and turning it off turns the board's Bluetooth
off too unless something else uses it. Choosing a Bluetooth speaker or
headphones to play to in Connections asks first, and turns it off: the board
can't be a speaker and play to one at once.

Until something connects, the screen shows the name to choose in the phone's
Bluetooth list. Once paired, the phone can connect whenever the speaker is
on, whatever app is open. The buttons drive the phone's player: tap the middle one to play or
pause, the outer ones to skip, and hold an outer one to rewind or fast
forward. The slider is the phone's own volume, so either one moves both.
Above it, shuffle and repeat show the modes of the phone's player: tap
shuffle to turn it on or off, and repeat to go from off to all tracks to one
track, marked with a small 1. Each lights in the screen's colour while it's
on, and follows the phone when you change it there. A phone that doesn't
report them shows neither.

The phone's battery shows at the top right whenever its player reports it,
amber when it runs low, and a weak Bluetooth link is noted beside it.

## Phone calls and battery

**Phone calls**, under Bluetooth speaker in Settings, is off until you turn
it on, and the board remembers it. The Settings button at the top right of
this app opens it. Off, the board is a speaker and nothing more.

On, the board also connects as the phone's hands-free unit, the way a car
kit does. The phone's battery and its signal show at the top right while it's
connected, the battery amber when it runs low, and its calls show on the
screen ([Calls](#calls) below). The phone gives these over its hands-free
link, so allow Calls for the board in the phone's Bluetooth settings. A
computer has no hands-free side, and shows neither.

Closing the app leaves the speaker playing; only turning it off in
Settings lets the phone go.

## Its other screens

Connected with nothing playing, the cover is a thin note and the play
button starts the phone's player. The battery here shows it charging.

![Connected and idle: an empty frame with a thin music note, the phone's name as the title and a hint to play something](docs/images/idle.png)

Paused, the spectrum rests as a dashed line under the cover and the middle button turns
back to play. Repeat here is on for one track.

![Paused: the track's details beside its cover, a dashed line under the cover where the spectrum was, a play button in the middle and repeat lit with a small 1](docs/images/paused.png)

A track with no cover gets the note in its place, and lines the phone
doesn't send, here the album and track number, are left out rather than
shown empty. This phone reports no battery, so none shows.

![A podcast episode with no cover: the thin note fills the frame, with the title on two lines and the show's name beneath](docs/images/nocover.png)

A computer often streams with no title at all. The music still plays, so
the screen shows it as playing, under the computer's name, with the spectrum
moving under the cover.

![A stream with no title: the computer's name as the title under NOW PLAYING, an empty frame with the note, and the spectrum under it](docs/images/untitled.png)

A long title wraps to a second line and pushes the details down, and a low
battery turns amber. This phone doesn't report shuffle or repeat, so the
volume sits beside the play button.

![A long title on two lines, with the battery icon in amber at the top right and no shuffle or repeat](docs/images/long.png)

## Calls

Calls come to the board with Phone calls turned on, whatever app is open.

![An incoming call: a card over the player with a thin handset in rings, the caller's number large, and red decline and green answer rings](docs/images/incoming.png)

A call shows a card over the player with the caller's number, and the phone
pauses its music. While it rings, the board plays a falling two-note chime
every four seconds, over the phone's own ringtone if the phone sends it to
the board. Answer it on the card and the call plays
through the board's speaker while the board's microphones go to the phone;
decline it and the card goes.

![An answered call: the number, the call's time, and thin mute, use phone and red hang up rings](docs/images/call.png)

While you talk, the card counts the call's time. Mute turns the board's
microphones off, Use phone takes the call back to the phone (and Use speaker
brings it back), and Hang up ends it. When the call ends the music plays
again where it was. The call's audio needs a board whose `pcm_in` records
while `audio_out` plays; on one that can't, you hear the caller but they
can't hear you, and the card says so.

On an ESP32-S31 board the call's audio stays on the phone for now, because
that chip's Bluetooth can't yet carry it reliably. The card still shows the
caller, and answers, declines and hangs up; you talk on the phone, and the
card says so. The same goes for any board whose `HandsFree.call_audio` is
False, such as the Pico W. On an ESP32-S31 board with the setting on, a
call made through an internet calling app on the phone can reset the board.

With Phone calls off, the board doesn't hear about calls at all:
the phone only pauses its music, which looks the same as pausing it by hand.
So a call chimes only with the setting on.

## Texts

A new text plays a rising two-note chime once, whatever app is open and
whether Phone calls is on or off. Whatever is playing dips under the chime and comes
back after it. During a call whose
audio is on the board, a text doesn't chime. The board reads the
phone's message service for this, so the first time it connects the phone
asks to allow access to its messages: allow it, or turn Message access on
for the board in the phone's Bluetooth settings. The board only hears that a
text arrived; it doesn't read or show the text.

To leave the phone's messages alone, turn **Texts** off under Bluetooth
speaker in Settings.

## On a computer

On a computer, with no `btclassic`, the app plays a demo: a pretend phone
that pairs, plays a few made-up tracks and follows the buttons. The demo
keeps its own speaker while it's open, and its Phone calls and battery switch
sits at the top right, kept in the app's `config.json`. From this
repository's root, with the desktop `lvgl`, `svgio` and `jpegio` installed:

```bash
PYTHONPATH=lib python -c "import applibs.app; applibs.app.run('btreceiver')"
```

A few seconds after it starts playing, a pretend text arrives, and you hear
its chime through the computer's speakers.

`BTRECEIVER_DEMO` holds the demo in one state (`pairing`, `idle`,
`playing`, `paused`, `nocover`, `long`, `untitled`, `incoming`, `call` or
`text`).
`text` plays and has a text arrive, and `incoming` rings with its chime once
Phone calls and battery is on. [`tools/shots.py`](tools/shots.py)
saves a picture of each screen in [`docs/images`](docs/images), where this
page's pictures live:

```bash
python apps/btreceiver/tools/shots.py
```

Give it a folder first to save them somewhere else, `--size 480x320` for
another display size, and `--round` with a square size to see it as a round
screen shows it.

Made by [PyDevices](https://pydevices.com).
