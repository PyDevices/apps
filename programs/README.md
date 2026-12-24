# Programs

A program is something you copy from this repository and start yourself. The
apps in [`apps/`](../apps) install by name, from the OmniPython index or with
`pip install --pre omnipython-apps`, and Home lists them; a program installs neither
way. Most programs run on their own, without Home. Backline is a Home app you
copy into `/apps` yourself.

| Program | What it does |
|---|---|
| [Backline](backline) | A drum machine you play with your foot: songs with intros, fills and endings, on its own SoundFont drum kit, a drum machine or any General MIDI SoundFont. |
| [Backline in a web page](backline-web) | Backline's drum machine in a browser tab, as the box or as a box's desk, with a board as the other half. |
| [Bluetooth speaker](bt-speaker) | A speaker your phone or computer pairs with, on a board with Bluetooth Classic. |
| [Internet radio](internet-radio) | Plays MP3 streams over Wi-Fi; a press changes station. |
| [MIDI module](midi-module) | A General MIDI sound module: MIDI from a DIN socket plays a SoundFont. |
| [Ostinato](ostinato) | A pattern sequencer and song editor, in a browser or a desktop window. |

Every program folder has a `README.md` that opens with what the program does,
then a `Runs on:` line naming the boards or computers it works on, then how to
put it there.
