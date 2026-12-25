![Now Playing desktop demo with the album cover, track details and playback controls](docs/images/playing.png)

# Now Playing

Now Playing is a PyDevices app that shows the track on a Bluetooth phone or
computer and controls its player. You can listen through the phone or
another speaker while the board shows the track.

## On a board

```python
import omip
omip.install("github:PyDevices/apps/apps/nowplaying")
```

Open **Now Playing** under Audio in Home. Pair with the name on the screen
from your phone's Bluetooth settings. Keep the board connected for media,
then select the phone's speaker or another output in the phone's media
output picker. Tested with Android 14.

Now Playing follows a device once you turn it on. Open the device's page in
Connections and tick **Now Playing** under Use. Until then the screen shows
the device's name and a hint, and the buttons send nothing. Untick it and
the app stops following. The tick belongs to the Bluetooth media link, so
it applies to whichever phone or computer is connected to the board.

Tap the center button to play or pause. The outer buttons skip tracks, and
the volume buttons step the volume of the active output up or down. The
board needs firmware with Bluetooth Classic audio and HID.
The cover and its buffers take about 350 KB, so it wants a board with
PSRAM.

![Now Playing on an ESP32-S31 board with a 4.3-inch screen, under the status bar with Calls and texts and a Settings button at the top: the track beside its cover, and the phone's name, signal bars and battery above the title](docs/images/board.png)

To use the board as a speaker, turn on **Bluetooth speaker** in
**Settings → Bluetooth** and select the board as the output on the phone.
That setting stays on when you leave the app. Open **Spectrum** in Home
to see what is playing through the board's audio pump.

## Phone calls and battery

**Phone calls**, under Bluetooth speaker in Settings, is off until you turn
it on, and the board remembers it. The Settings button at the top right of
this app opens it. Turn on Bluetooth speaker to use its phone and text features.

On, the board also connects as the phone's hands-free unit, the way a car
kit does. The phone's battery and its signal show at the top right while it's
connected, the battery amber when it runs low, and its calls show on the
screen ([Calls](#calls) below). The phone gives these over its hands-free
link, so allow Calls for the board in the phone's Bluetooth settings. A
computer has no hands-free side, and shows neither.

With **Bluetooth speaker** on, closing Now Playing leaves the speaker
playing. With it off, closing the app ends its Bluetooth media link.

## Demo screens

The demo shows connected, paused and track states as well as calls and texts.

![Connected and idle: an empty frame with a thin music note, the phone's name as the title and a hint to play something](docs/images/idle.png)

Paused, the middle button turns back to play. Repeat here is on for one track.

![Paused: the track's details beside its cover, a play button in the middle and repeat lit with a small 1](docs/images/paused.png)

A track with no cover gets the note in its place, and lines the phone
doesn't send, here the album and track number, are left out rather than
shown empty. This phone reports no battery, so none shows.

![A podcast episode with no cover: the thin note fills the frame, with the title on two lines and the show's name beneath](docs/images/nocover.png)

The demo also shows a stream whose sender gives no track title.

![A stream with no title: the computer's name as the title under NOW PLAYING, an empty frame with the note](docs/images/untitled.png)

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
phone's message service for this. A phone the board hasn't used for texts
before is asked only once its music pauses or stops, since the phone's
"Allow access to messages?" question would otherwise interrupt the music:
allow it, or turn Message access on for the board in the phone's Bluetooth
settings. Until then that phone's texts don't chime. After that the board asks
a few seconds after the phone connects. The board only hears that a text
arrived; it doesn't read or show the text.

To leave the phone's messages alone, turn **Texts** off under Bluetooth
speaker in Settings.

## On a computer

On a computer without `btclassic`, Now Playing opens a demo: a pretend phone
that pairs, plays a few made-up tracks and follows the buttons. The demo
keeps its own speaker while it's open, and its Phone calls and battery switch
sits at the top right, kept in the app's `config.json`. From this
repository's root, with the desktop `lvgl`, `svgio` and `jpegio` installed:

```bash
PYTHONPATH=lib python -c "import applibs.app; applibs.app.run('nowplaying')"
```

A few seconds after it starts playing, a pretend text arrives, and you hear
its chime through the computer's speakers.

`NOWPLAYING_DEMO` holds the demo in one state (`pairing`, `idle`,
`playing`, `paused`, `nocover`, `long`, `untitled`, `incoming`, `call` or
`text`).
`text` plays and has a text arrive, and `incoming` rings with its chime once
Phone calls and battery is on. [`tools/shots.py`](tools/shots.py)
saves a picture of each screen in [`docs/images`](docs/images), where this
page's pictures live:

```bash
python apps/nowplaying/tools/shots.py
```

Give it a folder first to save them somewhere else, `--size 480x320` for
another display size, and `--round` with a square size to see it as a round
screen shows it.

Made by [PyDevices](https://pydevices.com).
