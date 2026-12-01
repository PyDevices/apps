# Install

To use the apps on a computer, pip installs every one of them, with
everything they need, from the main branch:

```bash
pip install "omnipython-apps @ git+https://github.com/PyDevices/apps#subdirectory=apps"
```

Then `import apps.home`, or start Home with appkit, which finds the installed
apps. To work on the apps themselves, use a clone instead.

## The shared libraries on desktop MicroPython

OmniPython's desktop `micropython` and `circuitpython` take the shared
libraries from the OmniPython index, into the library folder both of them
read. Add `--no-mpy` when `circuitpython` will use them:

```bash
cd ~/.micropython
micropython -m mip install --target lib --index https://lib.omnipython.org applibs
```

[OmniPython's install page](https://github.com/PyDevices/omnipython/blob/main/docs/get-started/install.md#desktop-with-micropython-mip)
sets up that folder and the interpreters.

## From a clone

The apps repo is used from a clone, beside the libraries it builds on. The sound
module needs audiodsp, which provides the audio nodes, and
audioinstruments and audioeffects, which provide the instruments and effects:

```bash
git clone https://github.com/PyDevices/apps
git clone https://github.com/PyDevices/audioinstruments
git clone https://github.com/PyDevices/audioeffects
git clone https://github.com/PyDevices/audiodsp
pip install ./audiodsp numpy
pip install --no-deps ./audioinstruments ./audioeffects/lib/audioeffects
```

## A SoundFont

The sound module plays General MIDI from a SoundFont, which the apps repo does not
ship. Download a General MIDI `.sf2`, such as
[GeneralUser GS](https://schristiancollins.com/generaluser.php), and either
pass it with `--bank`, set the `SOUNDFONT` environment variable, or put it in
`~/soundfonts` (`%USERPROFILE%\soundfonts` on Windows). Without one, the
General MIDI parts stay silent and the run prints `no SoundFont found`.

## What else a program needs

- **MIDI ports** (the sound module running live): `midiports`, from the
  [omnipython](https://github.com/PyDevices/omnipython) repository.
- **Ostinato** in a browser or a desktop window: see
  [Run Ostinato](../guides/run-ostinato.md).

Once the pip lines have run, [render a MIDI file](first-program.md).
