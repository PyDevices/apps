# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Sound page: where sound goes, the device's own synth, "Board
synth" under MIDI out, and the Spotify speaker where the firmware has one.

Audio out, at the top, says what's chosen and opens the picker at it: the
board's own speaker or headphones, a USB sound card, or a Bluetooth speaker.
It's there on any device with somewhere to send sound, so a board with no
speaker of its own picks a Bluetooth one here.

The synth is one of the device's services, so its card is on the page its
service names (Sound), through `services.card_for`. The Spotify speaker
(`applibs.media.spotify`) is another, with the plain card every service gets: "Be a
Spotify speaker", and the board shows in Spotify's devices whatever app is
open.

Synth turns it on and off. Off, "Board synth" leaves the MIDI out list and
midiEngine has nothing to play through. SoundFont is the bank it plays:
"First found" is the first ``.sf2`` in the soundfonts folders, and on a
computer the computer's own General MIDI synth is offered too, which plays
in its place. Memory is how much of the heap the bank's samples may take on
a board; the default is a quarter of it. MIDI in plays the synth lets the
inputs chosen under MIDI in play it with no app open.

Every choice is kept with the device's services and takes effect on the
next note.
"""

import lvgl as lv

from applibs.media import synth
from applibs.app.shell import is_round
from applibs.ui import look as ui
from applibs.ui.setting import SettingRow

from . import pages, services

@pages.card("Sound", pages._has_auto, first=True)
def _auto_sound(scope, parent):
    box = pages.box(parent, "New devices")
    pages._auto_switch(box, pages._registry(), "Use new sound devices automatically", ("audio.out", "audio.in"))
    return box


pages.connections("Sound", "Audio out", ("audio.out",), first=True)

MB = 1048576
#: The memory choices offered on a board, in MB, up to half its heap.
BUDGETS_MB = (1, 2, 4, 8, 16)
FIRST_FOUND = "First found"


def _name(path):
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def soundfont_choices(found=None, hosts=None):
    """``[(setting, text)]`` for the SoundFont list: first found, each ``.sf2``
    by name and size, then a computer's own synths."""
    found = synth.soundfonts() if found is None else found
    hosts = synth.host_synths() if hosts is None else hosts
    names = [_name(path) for path, _ in found]
    out = [(None, FIRST_FOUND)]
    for path, size in found:
        text = _name(path)
        if names.count(text) > 1:  # the same name on the card and on flash
            text = "%s (%s)" % (text, path.rsplit("/", 1)[0])
        if size:
            text += "  %.1f MB" % (size / MB)
        out.append((path, text))
    for name in hosts:
        out.append((synth.HOST + name, "Computer: " + name))
    return out


def budget_choices(own=None, heap=None):
    """``[(setting, text)]`` for the Memory list on a board: the board's own,
    then each of `BUDGETS_MB` up to half of *heap*. Empty on a computer."""
    own = synth.budget() if own is None else own
    if not own:
        return []
    if heap is None:
        import gc

        heap = gc.mem_free() + gc.mem_alloc()
    out = [(None, "Default (%.1f MB)" % (own / MB))]
    for mb in BUDGETS_MB:
        if mb * MB <= heap // 2 and mb * MB != own:
            out.append((mb * MB, "%d MB" % mb))
    return out


def state_text(service):
    """What the synth is doing, for the card's note."""
    if service is None:
        return "Off. Turn it on to play MIDI here and list Board synth under MIDI out."
    if service.error:
        return service.error
    if service.module is not None:
        return "Playing %s." % (_name(service.bank),) if service.playing else "%s loaded, quiet." % (_name(service.bank),)
    return "Ready. The SoundFont opens on the first note."


def _setting(card, text, kind, value, change, choices=()):
    stack = choices and is_round()
    parent = card
    if stack:
        parent = pages.row(card)
        parent.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        pages.note(parent, text)
    row = SettingRow(parent, "" if stack else text, kind, value, on_change=change, options=choices, font=ui.small)
    row.row.set_height(lv.SIZE_CONTENT)
    if stack:
        row.control.set_style_text_font(ui.tiny, 0)
    elif choices:
        row.control.set_width(lv.pct(60))
    return parent if stack else row.row


@services.card_for(synth.KEY)
def synth_card(scope, parent, name=synth.KEY):
    """The Synth card: on or off, the SoundFont, its memory and MIDI in."""
    card = pages.box(parent, "Synth")
    now = synth.settings()
    parts = []

    def show():
        said.set_text(state_text(synth.get() if synth.settings()["on"] else None))
        for row in parts:
            if synth.settings()["on"]:
                row.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                row.add_flag(lv.obj.FLAG.HIDDEN)

    def keep(changes):
        synth.save(changes)
        show()

    _setting(card, "Board synth", "switch", now["on"], lambda on: keep({"on": on}))
    parts.append(_setting(card, "SoundFont", "dropdown", now["soundfont"], lambda v: keep({"soundfont": v}),
                          soundfont_choices()))
    budgets = budget_choices()
    if budgets:
        parts.append(_setting(card, "Memory", "dropdown", now["budget"], lambda v: keep({"budget": v}), budgets))
    parts.append(_setting(card, "MIDI in plays the synth", "switch", now["midi_in"], lambda on: keep({"midi_in": on})))
    said = pages.note(card, "")
    show()
    return card
