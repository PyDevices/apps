# Roadmap

What's planned for the apps and libraries here. An app or library with a
longer list keeps its own roadmap beside its code, linked below.

## Sound module

The sound module (`lib/soundmodule`) plays whatever a DAW, sequencer or
keyboard sends it over MIDI, the way a hardware tone module does.

- A SysEx request that returns the module's instruments, patches, effects and
  controls, shaped after MIDI-CI Property Exchange.
- On an ESP32-P4 as a USB MIDI device, with 24 voices at 48 kHz stereo.
- A browser page that plays the sound module from a keyboard or DAW over
  WebMIDI, with no install.
- Reverb and chorus as true sends per channel, once the sampler can mix its
  voices into a send bus. Today CC91 and CC93 set one master level.

## Backline

- The drum kit as its own install, apart from the app, so a board with a
  small drive can keep the kit on an SD card and still run Backline.

## Eye Camera

- Record a USB camera's microphone as the video's sound on a board with no microphone of its own.
- Run on ESP32-S31 boards with a USB camera.

## Ostinato

- A published copy of the app on the web, so it installs without running a
  local server.
- The rest is in [Ostinato's roadmap](programs/ostinato/ROADMAP.md).

## Synth Station

- [Synth Station's roadmap](apps/synthstation/ROADMAP.md).

## MultiFX

- A tuner on the board, so you can tune without leaving MultiFX.

## Media Player

- Play local video files from the library and from Files.
- Play audio and video streams from a URL.

## Now Playing

- Calls' audio through the speaker and microphones on ESP32-S31 boards, once
  that chip's Bluetooth controller carries a call's audio link reliably.

## Link apps

- Walkie-talkie, Baby monitor, Doorbell and Hands free from a phone's or
  computer's browser: the board answers the page over WebSocket beside UDP,
  so a browser can be the other end. Video doorbell and Videophone follow.

## Files

- Browse a paired phone's or computer's files over Bluetooth from Files, and
  copy one onto the board, beside Receive files taking what they send.

## Home

- An app store in Home: browse the apps on lib.omnipython.org, install and
  remove them from the screen, and open an app's page from a link.
- Notifications: an app or a background service posts a message, and it waits
  in a drawer you pull down from any app.

## Clock

- More faces on the clock, and a way to pick a face that's saved.

## Settings

- An Assistants card in Settings that adds, edits and removes the assistant
  servers in `assistants.json`, so Huey's and Backline's server can be set up
  from the screen, without copying a file to the board.
- An app lists its settings in `app.json` (name, kind, default) and Settings
  draws the page for it, so an app needs no settings code.
- On a CircuitPython board, a button on the USB port page that hands USB back
  to CircuitPython's defaults, taking the roles' lines out of `boot.py` and
  `safemode.py`. Today that takes `usbdev.device.cpboot.remove()` at the REPL.

## Programs

- The programs in `programs/` that run on a computer rather than a board
  move to a repository of their own; any that run on a board become apps.

## Libraries

- [applibs.app](lib/applibs/app/ROADMAP.md), [applibs.ui.controls](lib/applibs/ui/controls/ROADMAP.md)
  and [sayso](lib/sayso/ROADMAP.md) keep their own roadmaps.
