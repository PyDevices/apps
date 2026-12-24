# Install

To use the apps on a computer, pip installs every one of them as the package
`apps`, with the libraries they share (`omnipython-applibs` of the same
version) and everything else they need. Then `omnipython-apps` starts Home,
which finds the installed apps, or one app on its own:

```bash
pip install --pre omnipython-apps
omnipython-apps
omnipython-apps chess
```

`--pre` lets pip take release candidates, and can be left off once the current ones have a final release.

On Windows, `omnipython-apps` opens no terminal window. To read what the apps
print, start `omnipython-apps-terminal` instead, which takes the same
arguments. From Python, `import applibs.app; applibs.app.run()` does the same.

## A Start menu entry on Windows

To start Home from the Start menu, with its own icon, add a shortcut once
after installing:

```bash
omnipython-apps --add-shortcut
```

It's called OmniPython Apps. `omnipython-apps --remove-shortcut` takes it away
again, before you `pip uninstall omnipython-apps`.

Each release of this repository publishes a new `omnipython-apps`. For the
apps on the main branch, or to work on them, use a [clone](#from-a-clone)
and install it the same way, with its own libraries:

```bash
pip install ./apps ./apps/apps
```

## Every app on desktop MicroPython

OmniPython's desktop `micropython` installs every app from the OmniPython
index, into `apps` and `lib` under `~/.micropython`, and starts Home from
there:

```bash
cd ~/.micropython
micropython -c "import omip; omip.install('apps')"
micropython -c "import applibs.app; applibs.app.run()"
```

## The shared libraries on desktop MicroPython

OmniPython's desktop `micropython` and `circuitpython` take the shared
libraries from the OmniPython index, into the library folder both of them
read. Add `--no-mpy` when `circuitpython` will use them:

```bash
cd ~/.micropython
micropython -m mip install --target lib --index https://lib.omnipython.org applibs
```

Use `omip` to install the apps themselves. It places them beside `lib` and
checks the minimum versions of libraries supplied by other repositories.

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
`Documents/OmniPython/soundfonts`, in your own Documents folder wherever the
system keeps it, where the apps look for SoundFonts too. A bank in the older
`~/soundfonts` (`%USERPROFILE%\soundfonts` on Windows) is still found. Without one, the
General MIDI parts stay silent and the run prints `no SoundFont found`.

## What else a program needs

- **MIDI ports** (the sound module running live): `midiports`, from the
  [omnipython](https://github.com/PyDevices/omnipython) repository.
- **Ostinato** in a browser or a desktop window: see
  [Run Ostinato](../guides/run-ostinato.md).

Once the pip lines have run, [render a MIDI file](first-program.md).
