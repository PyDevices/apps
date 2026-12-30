# Contributing

## Run the tests

From a Python that has audiodsp installed, with audioinstruments and audioeffects
cloned beside this repository (so the real-instrument checks run):

```bash
python -m unittest discover -s tests
cd programs/ostinato && python -m unittest discover -s tests
```

MicroPython and CircuitPython runs get `MICROPYPATH` from the test wrapper
and need `-X heapsize=64M`: five instruments outgrow the 8 MB default.
songmodel's page test needs hmilink, from `$HMILINK_PATH` or an omnipython
checkout beside this one. CI sets `HMILINK_REQUIRE=1` so a missing piece fails
instead of skipping.

[How it is checked](docs/how-it-works/how-its-checked.md) says what each
check covers, and the two gates that need REAPER on Windows.

## Add a check

Every check in `tests/engine_contract.py` has a plant in `PLANTS` that must
make it fail. Add one with each new check.

The contract also runs on MicroPython and CircuitPython, so in it: no
`os.path`, no f-strings with `=`, and no `memoryview.cast` (use
`array.array("h", bytes(buf))`). CircuitPython's audio buffers count
samples, not bytes.

## Where code goes

Applications live in `apps/`, and Ostinato in `programs/`. Libraries live in `lib/` (soundmodule, songmodel). Code
two of them share goes in `lib/` (`songmodel`). Ostinato's `tools/gen_boot.py`
lists what its page loads from there, so run it after adding a shared file.

## Every app imports everywhere

An app must load on every Python, whether or not it can run there. Import
what only some boards have (`machine`, a USB device port, a decoder) inside
`main()`, and when it's missing call `applibs.ui.look.missing`: it says why on
the app's screen and offers to hide the app from Home. CI checks this by
installing every app with pip and importing each module:

```bash
pip install ./apps
python tools/import_every_app.py
```

## Update dependency floors

Edit [dependency-floors.json](dependency-floors.json) and run
`python tools/app_packages.py`, or pass `--floor PACKAGE=VERSION` once per
change. The generator updates the wheel metadata, index requirements, CI
install arguments and Ostinato's desktop requirements. Run
`python tools/app_packages.py --check` to find stale copies.

In Prepare release, enter space-separated `PACKAGE=VERSION` pairs in
`dependency-floors`. The `applibs-floor` input and `--applibs-floor VERSION`
still set the `omnipython-applibs` floor. `APPLIBS_FLOOR` is a generated copy.

The ceilings apply to the CI installs that use them. LVGL's floor applies to
the CI tests that specify it. The wheel metadata and Ostinato's desktop
requirements allow any LVGL version. Source and interpreter pins select
exact builds, and board firmware requirements are specific to each runtime.

## The gates

`tools/gate.py` drives Windows from WSL: REAPER, a loopback MIDI port and a
CPython venv on Windows. A Windows process outlives a timeout on the WSL
side, so the gate ends them by command line. REAPER sends CC0 = 0 to every
part when it stops, so what a part played is in `Part.played`, not in its
bank at the end. The gate's docstring lists what it needs on Windows.

## Ostinato's checks

From `programs/ostinato`, run them all in one app session, about ten minutes, against a real Chrome:

```bash
.venv/bin/python tools/check_all.py --cdp http://127.0.0.1:9222
```

`tools/win_chrome.sh` starts the Chrome the tools drive. `--long` adds the
whole demo song's export, and `--only master,demo` picks checks. The checks
give the page a size of their own (1610x831 at 1x), so where the Chrome window
sits doesn't matter. A page's first two minutes drop audio under a heavy edit,
so each boot waits until the page has been up 120 s (`--warm 0` skips that,
and then a dropout count in the first minute means nothing).
