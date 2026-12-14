# How the apps are built

An app is a folder under `apps/` with an `__init__.py` and an `app.json`.
The app is a module with a `main(scope)` that builds its screen on
`scope.root` and does nothing when it is imported. applibs.app calls `main` when
the app opens and cancels everything it made when the app closes, so one
app's memory goes back when it's closed.

The apps share code in `lib/`, and draw their icons with [icons](https://github.com/PyDevices/omnipython/tree/main/packages/icons), a package of the omnipython repository that draws Material Symbols at any size (its README shows them). On firmware without `icons` they draw LVGL's built-in symbols.

The shared code is:

- `applibs.app`: running apps, and what they share: the launcher, the board's
  shell, settings, Wi-Fi, storage and services.
- `applibs.ui`: the status bar, the theme and the widgets every app shares.
  `applibs.ui.controls` holds the controls (knobs, sliders, meters, buttons,
  pads, envelope and routing views) the instrument panel is laid out from.
- `applibs.time`: clock faces, alarms, chimes, the local time and the forecast.
- `applibs.media`: the synth, Spotify, casting, the camera and what's playing.
- `applibs.bt`: a Bluetooth speaker, file transfer, a REPL over BLE and Wi-Fi
  setup over Bluetooth.
- `applibs.program`: the pieces a program made for one board is built from.
- `soundmodule`: the General MIDI engine that midiEngine runs.
- `songmodel`: the song that Ostinato edits and Backline plays, and what carries
  it to a front panel.

An app imports from `lib/` and from the libraries in omnipython.

On a board, an app opens under the status bar, which carries Home, the app's
title and its status line (`scope.status`), then the icons, the clock and the
connections button at the right edge;
`scope.root` is everything below it. An app whose `app.json` says
`"bar": "none"` or `"own"` gets the whole screen instead, with Home in the
corner. [applibs.app's README](../../lib/applibs/app/README.md#the-status-bar) has the
details.
