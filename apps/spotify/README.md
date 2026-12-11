![Spotify with the board as the speaker: a cover on the left with twelve tall spectrum bars under it; beside it the device, the title, artist and album, a progress line with the two times, thin round transport buttons and a volume slider](docs/images/speaker.png)

# Spotify

Spotify is a PyDevices app that shows what Spotify is playing and drives it:
play and pause, skip, and the volume, on whichever device Spotify plays on.
On a firmware with earful the board is a Spotify Connect receiver too: turn
on "Spotify speaker" in Settings under Sound, or tap "Play here", which turns
it on and moves playback to the board. The speaker keeps playing whatever app
you open, and stays on, across restarts too, until you turn it off in
Settings. This app is its screen.

## On a board

```python
import omip
omip.install("github:PyDevices/apps/apps/spotify")
```

Home shows it on the Audio page. It needs Wi-Fi and the account's say-so
files in its data folder, `/data/spotify`: `sayso.local.json` and
`tokens.json`, made once with say-so's login on a computer. The docstring in
[`__init__.py`](__init__.py) lists everything that folder can hold.

## In a browser

On the Pyodide page the app is the remote, with no speaker: it reaches
Spotify through the browser. It needs the same two files in the page's
`/data/spotify`, and the page can't take them yet: signing in from the page
is on [sayso's roadmap](../../lib/sayso/ROADMAP.md).

## What it shows

The screen has Bluetooth Receiver's look: the cover on the left, and beside
it the device Spotify plays on, the title, artist and album, a progress line
with the two times, round transport buttons and a volume slider. The screen
takes its colour from the cover.

While the board is the speaker, twelve spectrum bars move to what it plays,
under a smaller cover. While Spotify plays on another device the board has
no audio, so there's no spectrum, and the cover takes the whole space. The
slider is then that device's own volume.

![Spotify playing on another device: the cover fills the left, with the device's name over the title](docs/images/remote.png)

The screen lays itself out for the display it's on, as Bluetooth Receiver's
does. At 480 x 320 a smaller cover sits beside the track, with the progress
line, the transport and the volume along the bottom. At 320 x 240 the cover
is too small to give up room, so it shows no spectrum.

![Spotify at 480 x 320, the board as the speaker: a small cover with the spectrum under it beside the track, and the transport and volume along the bottom](docs/images/speaker-480x320.png)

## Pictures

[`tools/shots.py`](tools/shots.py) saves the screen in each mode in
[`docs/images`](docs/images), from a stand-in for Spotify, the cover's
download and the speaker, so it needs no account and plays no audio:

```bash
python apps/spotify/tools/shots.py
```

Give it a folder first to save them somewhere else, and `--size 480x320` for
another display size.

Made by [PyDevices](https://pydevices.com).
