# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Settings' Second screen page: the receiver a cast goes to.

The second screen's own card (its switch, what the TV shows, and what it
shows while the board is at Home) is the service's, from `services`; this
adds Cast to under it, which opens the picker at the receivers: a TV, a
Windows PC, the board's streams, or a browser.

On an ESP32-P4 the board looks for receivers while this page is open
(`applibs.app.receivers`), and each one is listed under Cast to as it answers:
a TV in a few seconds, a Windows PC with its Wireless Display app open in
under a minute. Look again looks once more, after you turn a TV on or open
that app.
"""

import lvgl as lv

from applibs.ui import look as ui

from . import pages

KIND = "cast.target"


def _has():
    return bool(pages._registry().providers(KIND))


@pages.card("Second screen", has=_has)
def cast_to(scope, parent):
    """The Cast to card: what's chosen, opening the picker, and the search."""
    from applibs.ui import picker

    reg = pages._registry()
    card = pages.box(parent, "Cast to")
    chosen = pages._kind_row(scope, card, KIND)

    def changed(event, kind):
        if kind == KIND:
            chosen.set_text(picker.summary(reg, KIND))

    chosen.set_text(picker.summary(reg, KIND))
    reg.subscribe(None, changed)
    card.add_event_cb(lambda e: reg.unsubscribe(changed), lv.EVENT.DELETE, None)
    _search(scope, card, reg)
    return card


def _search(scope, card, reg):
    """Look for receivers while *card* is up, on a board that casts."""
    try:
        import castio  # noqa: F401 - only an ESP32-P4 sends to a receiver itself

        from applibs.app import receivers
        from castdisplay import endpoints
    except ImportError:
        return  # a computer's connections list what it finds

    # DLNA renderers too, while the page is open, as their own provider.
    stop_renderers = None
    register = getattr(endpoints, "register_renderers", None)
    if register is not None:
        renderers = register(reg)
        if renderers not in reg.providers(KIND):
            reg.register(renderers)  # back after an earlier page took it out

        def stop_renderers():
            if renderers in reg.providers(KIND):
                reg.unregister(renderers)

    row = pages.row(card)
    said = pages.note(row, "")
    said.set_width(1)
    said.set_flex_grow(1)
    again, _ = ui.button(row, "Look again", lambda: look(), color=ui.PANEL, font=ui.small)
    st = {"search": None, "hosts": []}

    def found(got):
        for r in got:
            if r["host"] not in st["hosts"]:
                st["hosts"].append(r["host"])
        receivers.add(got)
        say()

    def say():
        n = len(st["hosts"])
        looking = st["search"] is not None and st["search"].looking
        if looking:
            said.set_text("Looking on the network: %d found so far." % n if n else "Looking on the network.")
            again.add_state(lv.STATE.DISABLED)
            return
        again.remove_state(lv.STATE.DISABLED)
        if n:
            said.set_text("Found %d. A TV that was off, or a PC whose Wireless Display app was closed, shows after Look again." % n)
        else:
            said.set_text("Nothing answered. Turn the TV on, or open the Wireless Display app on a PC, then Look again.")

    def look():
        stop()
        st["search"] = receivers.Search(found, scope.every, hosts=receivers.chosen_hosts(reg, KIND), done=say)
        say()

    def stop():
        s, st["search"] = st["search"], None
        if s is not None:
            s.close()

    def gone(e=None):
        stop()
        if stop_renderers is not None:
            stop_renderers()

    card.add_event_cb(gone, lv.EVENT.DELETE, None)
    scope.on_close(gone)
    look()
