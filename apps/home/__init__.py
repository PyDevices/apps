# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Home: the apps on pages, a tab for each category.

Each app says what it is in its ``app.json``: ``category`` (its tab), ``icon``
(a Material Symbols name from the icons package, required), ``color`` (a "#RRGGBB" tile colour) and ``tile`` (false to
keep it off the tabs). Tabs come in alphabetical order by category. An app
with no category goes on a tab of its own, "More", last. Home knows no app by
name: the board's own apps (Info, Settings, Show apps, Terminal) are on the
System tab because their ``app.json`` says so.

A tab with more apps than its grid holds gets as many pages as it needs,
the apps in the same order, with a dot for each page under the grid. A
swipe across the screen turns the tab's pages, and past its last page
slides on to the next tab; backwards, past the first page, to the previous
tab's last page. A tap on a dot turns to that page, and a tap on a tab
switches to its first page at once. Home comes back to the tab and page it
was last on. The tabs are as tall as the status bar.

An app hidden (``Launcher.hide``) stays off the pages. The Show apps app
lists every app under these tabs, with a switch to hide or show each; an app
that can't run here can hide itself from its can't-run screen too.

A title too long for its tile takes a second line where the tile has room
for one, broken at a space or a hyphen; a single word too long for the tile
is cut short with dots. A small tile with room for a 48 px icon over its two
lines shows one, as large tiles do, so a 480x320 screen gets them; a smaller
tile keeps the 24 px icon.

On small screens (longer side at most 320 px), where a stacked tile can't show
every app's title in full—too short for two lines, or too narrow for the
longest word—Home adjusts the grid to fit: dropping a row when height is the
only limit, or halving columns and putting each 24 px icon beside a left-aligned
title (adding rows when the card has room for more two-line rows). On screens
with the compact status cap, Home scales its own header icon and card margins
down to match the cap. Larger screens keep their stacked grid unchanged.

On a round screen (see ``applibs.app.shell.is_round``) the pages and their tabs
sit inside the circle, two apps by two. Swipe the tabs sideways when
there isn't room for all their names.
"""

import lvgl as lv

from applibs.app import host, settings
from applibs.ui import symbols
from applibs.ui.bar import height_for
from applibs.app.shell import is_round
from applibs.ui import look as ui

DEFAULT_COLOR = "#44505E"

LARGE_PAD = 4  # least space between the large layout's icon or title and the tile's edge
BIG_ICON = 48  # the large layout's icon, and a small tile's when it has the room
SMALL_ICON = 24
SMALL_PAD = 2  # a small tile's padding
COLS, ROWS = 4, 2  # landscape; see grid_shape()
GAP = 12
TOP = 56
MARGIN = 8  # around each page's card
DOT = 6  # a page dot
DOTS = 14  # the row of page dots under the grid, when a tab has more than one page
SMALL_SIDE = 320  # longer side at or below which Home adjusts its grid for long names


def grid_shape(w, h):
    """The tiles per page as (columns, rows): 4 by 2 on a landscape screen, 2 by 4
    on a portrait one and 3 by 3 on a square one."""
    if w > h:
        return COLS, ROWS
    if w < h:
        return ROWS, COLS
    return 3, 3


def _tall_enough(h):
    """Whether a tile *h* pixels tall fits the large layout: the 48 px icon, centred 22 px
    above the middle, and the title 40 px below it, each with LARGE_PAD to spare."""
    return h >= max(2 * (22 + 24 + LARGE_PAD), 2 * (40 + ui.font.line_height // 2 + LARGE_PAD))


def _tile_box(cw, ch, cols, rows, small, margin):
    """How a page's tiles sit in a card *cw* by *ch*: ``(small, gap, w, h)``.
    Tiles too short for the large layout (see `_tall_enough`) come out small."""
    if not small and not _tall_enough((ch - (rows + 1) * GAP) // rows):
        small = True
    gap = GAP // 2 if small else GAP
    if margin < MARGIN:
        gap = 3
    return small, gap, (cw - (cols + 1) * gap) // cols, (ch - (rows + 1) * gap) // rows


def _words(title):
    """The pieces of *title* that `wrap` can't break: its words, a hyphen staying
    with the word before it."""
    return title.replace("-", "- ").split()


def _widest_word(titles, font):
    """How wide the widest unbreakable piece of any of *titles* draws in *font*."""
    return max((text_width(word, font) for title in titles for word in _words(title)), default=0)


def _fits_lines(title, font, room, lines):
    """Whether *title* fits inside *room* pixels across at most *lines* lines."""
    if lines == 1:
        return text_width(title, font) <= room
    wrapped = wrap(title, font, room)
    parts = wrapped.split("\n")
    return (len(parts) <= 2 and all(text_width(p, font) <= room for p in parts)
            and wrapped.replace("-\n", "-").replace("\n", " ") == title)


def _stacked_fits(titles, cw, ph, cols, rows, margin, max_apps):
    """Whether stacked *cols* by *rows* tiles fit every title in full: returns
    ``(all_fit, words_fit)``."""
    dots = DOTS if max_apps > cols * rows else 0
    small, gap, w, h = _tile_box(cw, ph - dots - 2 * margin, cols, rows, False, margin)
    font = ui.tiny if small else ui.font
    pad = SMALL_PAD if small else LARGE_PAD
    room = w - 2 * pad
    if small:
        two = h - 2 * SMALL_PAD >= SMALL_ICON + LARGE_PAD + 2 * ui.tiny.line_height
    else:
        two = h // 2 >= 40 + ui.font.line_height + LARGE_PAD
    words_ok = _widest_word(titles, font) <= room
    lines = 2 if two else 1
    return words_ok and all(_fits_lines(t, font, room, lines) for t in titles), words_ok


def _side_fits(titles, cw, ph, cols, rows, margin, max_apps):
    """Whether side-by-side *cols* by *rows* tiles fit every title in full: returns
    ``(fits, lines)``."""
    dots = DOTS if max_apps > cols * rows else 0
    _, _, w, h = _tile_box(cw, ph - dots - 2 * margin, cols, rows, True, margin)
    room = w - 2 * SMALL_PAD - SMALL_ICON - LARGE_PAD
    lines = 2 if h >= 2 * ui.tiny.line_height + 2 else 1
    ok = h >= SMALL_ICON and all(_fits_lines(t, ui.tiny, room, lines) for t in titles)
    return ok, lines


def _fit_grid(titles, cw, ph, cols, rows, margin, max_apps):
    """The ``(cols, rows, side)`` layout for a card *cw* wide in a page *ph* tall:
    keeps stacked tiles while every title fits, drops a row when stacked tiles only
    lack height for two lines, else switches to side tiles (halving columns until
    titles fit, then adding rows while two-line tiles still fit)."""
    ok, words_ok = _stacked_fits(titles, cw, ph, cols, rows, margin, max_apps)
    if ok:
        return cols, rows, False
    if words_ok:
        for r in range(rows - 1, 0, -1):
            if _stacked_fits(titles, cw, ph, cols, r, margin, max_apps)[0]:
                return cols, r, False
    scols, srows = max(1, cols // 2), rows
    ok, lines = _side_fits(titles, cw, ph, scols, srows, margin, max_apps)
    while scols >= 2 and not ok:
        scols //= 2
        ok, lines = _side_fits(titles, cw, ph, scols, srows, margin, max_apps)
    while True:
        okn, ln = _side_fits(titles, cw, ph, scols, srows + 1, margin, max_apps)
        if not okn or (lines == 2 and ln < 2):
            break
        srows += 1
        lines = ln
    return scols, srows, True


def _grid(scope, page, cw, ch, apps, cols=COLS, rows=ROWS, small=False, margin=MARGIN, side=False):
    """The app tiles on one page: a card *cw* by *ch*, *cols* by *rows* tiles.
    *small* tiles take the smaller fonts and stack the icon over the title; so do
    tiles too short for the large layout (see `_tall_enough`). *side* tiles put the
    24 px icon to the left of the title instead."""
    launcher = scope.launcher
    small, gap, w, h = _tile_box(cw, ch, cols, rows, small or side, margin)
    card = lv.obj(page)
    card.remove_style_all()
    card.set_pos(margin, margin)
    card.set_size(cw, ch)
    card.set_style_bg_color(ui.CARD, 0)
    card.set_style_bg_opa(lv.OPA.COVER, 0)
    card.set_style_radius(12 if small else 20, 0)
    card.set_style_border_width(1, 0)
    card.set_style_border_color(ui.LINE, 0)
    card.remove_flag(lv.obj.FLAG.SCROLLABLE)
    card.add_flag(lv.obj.FLAG.EVENT_BUBBLE)  # a swipe on the card still turns the page
    if side:
        lh = ui.tiny.line_height
        lines = 2 if h >= 2 * lh + 2 else 1
        room = w - 2 * SMALL_PAD - SMALL_ICON - LARGE_PAD
    elif small:
        # Icon and title stacked and centred as one, the title given two lines'
        # room where the tile has it; the larger icon where there's room for
        # that too, so every icon in a row lines up whatever its title.
        lh = ui.tiny.line_height
        inner = h - 2 * SMALL_PAD
        lines = 2 if inner >= SMALL_ICON + LARGE_PAD + 2 * lh else 1
        size = BIG_ICON if lines == 2 and w >= 2 * BIG_ICON and inner >= BIG_ICON + 2 * LARGE_PAD + 2 * lh else SMALL_ICON
        top = (inner - size - LARGE_PAD - lines * lh) // 2
    else:
        lh = ui.font.line_height
        # The title's first line sits 40 px below the middle; a second goes under it.
        lines = 2 if h // 2 >= 40 + lh + LARGE_PAD else 1
    for i, (name, icon_name, color) in enumerate(apps):
        col, row = i % cols, i // cols
        b = lv.button(card)
        b.set_size(w, h)
        b.set_pos(gap + col * (w + gap), gap + row * (h + gap))
        b.set_style_bg_color(lv.color_hex(color), 0)
        title = launcher.info.get(name, {}).get("title", name)
        if side:
            b.set_style_radius(10, 0)
            b.set_style_pad_hor(SMALL_PAD, 0)
            b.set_style_pad_ver(0, 0)
            icon = symbols.image(b, icon_name, SMALL_ICON, ui.WHITE)
            icon.align(lv.ALIGN.LEFT_MID, 0, 0)
            text = wrap(title, ui.tiny, room) if lines == 2 else title
            lbl = ui.label(b, text, ui.tiny, ui.WHITE)
            lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
            lbl.set_size(room, lh * (2 if "\n" in text else 1))
            lbl.set_style_text_align(lv.TEXT_ALIGN.LEFT, 0)
            lbl.align(lv.ALIGN.RIGHT_MID, 0, 0)
        elif small:
            b.set_style_radius(10, 0)
            b.set_style_pad_all(SMALL_PAD, 0)
            icon = symbols.image(b, icon_name, size, ui.WHITE)
            text = wrap(title, ui.tiny, w - 2 * SMALL_PAD) if lines == 2 else title
            lbl = ui.label(b, text, ui.tiny, ui.WHITE)
            lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
            # A fixed height is what lets DOTS cut a long title.
            lbl.set_size(w - 2 * SMALL_PAD, lh * (2 if "\n" in text else 1))
            lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            if lines == 1:
                icon.align(lv.ALIGN.CENTER, 0, -lh // 2)
                lbl.align(lv.ALIGN.BOTTOM_MID, 0, 0)
            else:
                icon.align(lv.ALIGN.TOP_MID, 0, top)
                lbl.align(lv.ALIGN.TOP_MID, 0, top + size + LARGE_PAD)
        else:
            b.set_style_radius(18, 0)
            icon = symbols.image(b, icon_name, BIG_ICON, ui.WHITE)
            icon.align(lv.ALIGN.CENTER, 0, -22)
            width = w - 2 * LARGE_PAD
            text = wrap(title, ui.font, width) if lines == 2 else title
            two = "\n" in text
            lbl = ui.label(b, text, ui.font, ui.WHITE)
            lbl.set_long_mode(lv.label.LONG_MODE.DOTS)
            lbl.set_size(width, lh * (2 if two else 1))
            lbl.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
            lbl.align(lv.ALIGN.CENTER, 0, 40 + (lh // 2 if two else 0))
        b.add_event_cb((lambda n: lambda e: scope.switch(n))(name), lv.EVENT.CLICKED, None)


def text_width(text, font):
    """How wide *text* draws in *font*, in pixels."""
    n = len(text.encode())  # LVGL counts bytes
    try:
        attrs = lv.text_attributes_t()
        attrs.init()
        return lv.text_get_width(text, n, font, attrs)
    except AttributeError:  # LVGL before 9.4 takes the letter spacing itself
        return lv.text_get_width(text, n, font, 0)


def wrap(title, font, width):
    """*title* as a tile *width* pixels wide shows it in *font*: as it is when
    it fits on one line, else broken into two at the last space or hyphen
    that lets the first line fit. A title with no such break comes back as
    it is, for the label to cut short."""
    if text_width(title, font) <= width:
        return title
    best = None
    for i, ch in enumerate(title):
        if ch == " ":
            head, tail = title[:i], title[i + 1:]
        elif ch == "-":
            head, tail = title[: i + 1], title[i + 1:]
        else:
            continue
        if head.strip() and tail.strip() and text_width(head, font) <= width:
            best = head + "\n" + tail
    return title if best is None else best


def paged(apps, per):
    """*apps* cut into pages of *per*, in order: one page at least, empty
    when there are no apps."""
    return [apps[i: i + per] for i in range(0, len(apps), per)] or [[]]


def _dots(parent, count, w, y, turn):
    """A row of *count* page dots centred across *w* at *y*; a tap on one
    calls *turn* with its page. Returns the dots."""
    out = []
    step = 3 * DOT
    x = (w - (count - 1) * step - DOT) // 2
    for k in range(count):
        d = lv.obj(parent)
        d.remove_style_all()
        d.set_size(DOT, DOT)
        d.set_pos(x + k * step, y + (DOTS - DOT) // 2)
        d.set_style_radius(DOT // 2, 0)
        d.set_style_bg_opa(lv.OPA.COVER, 0)
        d.set_style_bg_color(ui.MUTED, 0)
        d.set_ext_click_area(DOT)  # a fingertip, not just the dot
        d.add_flag(lv.obj.FLAG.CLICKABLE)
        d.add_event_cb((lambda k: lambda e: turn(k))(k), lv.EVENT.CLICKED, None)
        out.append(d)
    return out


class _Tab:
    """One category's pages: a strip of grids that scrolls a page at a time,
    and its dots. At either end of the strip a swipe passes on to the tab
    view, which turns the tab."""

    def __init__(self, scope, page, pw, ph, apps, cols, rows, small, dots, side=False, margin=None):
        self.pw = pw
        self.grids = paged(apps, cols * rows)
        gh = ph - dots
        strip = lv.obj(page)
        strip.remove_style_all()
        strip.set_size(pw, gh)
        strip.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
        strip.set_scrollbar_mode(lv.SCROLLBAR_MODE.OFF)
        if len(self.grids) > 1:
            strip.set_scroll_dir(lv.DIR.HOR)
            strip.set_scroll_snap_x(lv.SCROLL_SNAP.CENTER)
            strip.add_flag(lv.obj.FLAG.SCROLL_ONE)
            strip.add_event_cb(lambda e: self.landed(), lv.EVENT.SCROLL_END, None)
        else:
            strip.remove_flag(lv.obj.FLAG.SCROLLABLE)
        # On the watch, leave room for both icons and labels above the dots.
        if margin is None:
            margin = 2 if small and pw < 240 else MARGIN
        for k, grid in enumerate(self.grids):
            g = lv.obj(strip)
            g.remove_style_all()
            g.set_pos(k * pw, 0)
            g.set_size(pw, gh)
            g.add_flag(lv.obj.FLAG.EVENT_BUBBLE)
            g.remove_flag(lv.obj.FLAG.SCROLLABLE)
            _grid(scope, g, pw - 2 * margin, gh - 2 * margin, grid, cols, rows, small, margin, side)
        self.strip = strip
        self.dots = _dots(page, len(self.grids), pw, gh - margin // 2, self.turn) if len(self.grids) > 1 else []
        self.at = 0
        self.on_turn = None

    def last(self):
        return len(self.grids) - 1

    def show(self, k, anim=False):
        """Turn to page *k* (counted from 0)."""
        k = max(0, min(k, self.last()))
        self.strip.scroll_to_x(k * self.pw, bool(anim))
        if not anim:
            self.mark(k)

    def turn(self, k):
        self.show(k, True)

    def landed(self):
        self.mark((self.strip.get_scroll_x() + self.pw // 2) // self.pw)

    def mark(self, k):
        k = max(0, min(k, self.last()))
        for i, d in enumerate(self.dots):
            d.set_style_bg_color(ui.ACCENT if i == k else ui.MUTED, 0)
        changed = k != self.at
        self.at = k
        if changed and self.on_turn is not None:
            self.on_turn(k)


def _tile(name, entry):
    icon = entry.get("icon")
    if icon is None:
        raise ValueError(
            'app %r has no "icon" in its app.json. Every app with a tile needs one: add "icon": '
            '"<Material icon name>", taken from icons.names(), or set "tile": false.' % (name,)
        )
    if not symbols.has(icon):
        raise ValueError(
            "app %r names icon %r in its app.json, which the icons package hasn't. "
            "icons.names() lists the ones it has." % (name, icon)
        )
    return (name, icon, int(entry.get("color", DEFAULT_COLOR)[1:], 16))


def _pages(info, hidden=()):
    """``[(category, [(app, icon, colour), ...]), ...]``, from each app's
    ``app.json``, leaving out the apps in *hidden*."""
    by_category = {}
    more = []
    for name in sorted(info):
        entry = info[name]
        if not entry.get("tile", True) or name in hidden:
            continue
        category = entry.get("category")
        if category is None:
            more.append(_tile(name, entry))
        else:
            by_category.setdefault(category, []).append(_tile(name, entry))
    out = [(category, by_category[category]) for category in sorted(by_category)]
    if more:
        out.append(("More", more))
    return out


def _below_cap(scope, title, right):
    """How far Home's own row has to move down to clear the status bar's
    compact cap, which floats at the top middle: 0 when the cap fits between
    *title* and *right*, else the cap's height."""
    cap = getattr(scope, "bar", None)
    if cap is None or not cap.compact or not cap.is_shown():
        return 0
    cap.root.update_layout()
    title.update_layout()
    w = cap.root.get_width()
    left = (scope.size[0] - w) // 2
    if left >= title.get_x() + title.get_width() + 4 and left + w + 4 <= right:
        return 0
    return cap.root.get_y() + cap.root.get_height() + 4


def tab_height(scope):
    """How tall Home's tabs are: as tall as the status bar, or as the bar
    would be on this screen when there's none or it's the compact cap."""
    cap = getattr(scope, "bar", None)
    if cap is not None and not cap.compact:
        return cap.height
    disp = lv.display_get_default()
    return height_for(disp.get_horizontal_resolution(), disp.get_vertical_resolution())


def _labels_clear(tv, bar):
    """Whether the tab labels leave a gap of at least 4 px between them."""
    tv.update_layout()
    spans = []
    for i in range(bar.get_child_count()):
        lbl = bar.get_child(i).get_child(0)
        a = lv.area_t()
        lbl.get_coords(a)
        spans.append((a.x1, a.x2))
    spans.sort()
    return all(b[0] - a[1] > 4 for a, b in zip(spans, spans[1:]))


def _setup_offer(scope, x, y, width, margin):
    if (host() not in ("board", "circuitpython") or "setup" not in scope.launcher.names
            or settings.get("setup_offer_dismissed", False)):
        return 0
    import boarddev
    from applibs import setup

    try:
        setup.discover(scope.launcher)
        if not setup.pending():
            return 0
    except (ImportError, OSError, ValueError) as exc:
        print("Home: setup offer:", exc)
        return 0

    def dismiss():
        settings.put("setup_offer_dismissed", True)
        scope.switch(scope.name)

    banner = ui.box(scope.root, x + margin, y, width - 2 * margin, lv.SIZE_CONTENT)
    compact = width <= SMALL_SIDE
    pad, button_h = (4, 24) if compact else (6, 30)
    banner.set_style_pad_all(pad, 0)
    banner.set_style_pad_gap(pad, 0)
    banner.set_flex_flow(lv.FLEX_FLOW.ROW if width >= 320 else lv.FLEX_FLOW.ROW_WRAP)
    banner.set_flex_align(lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
    font = ui.tiny if compact else ui.small
    title = ui.label(banner, "Set up %s?" % boarddev.name(), font, ui.TEXT)
    title.set_height(font.line_height)
    title.set_long_mode(lv.label.LONG_MODE.DOTS)
    if width >= 320:
        title.set_flex_grow(1)
    else:
        title.set_width(lv.pct(100))
        title.set_style_text_align(lv.TEXT_ALIGN.CENTER, 0)
    ui.button(banner, "Start", lambda: scope.switch("setup"), w=60, h=button_h, font=font, color=ui.ACCENT)
    ui.button(banner, "Not now", dismiss, w=76, h=button_h, font=font, color=ui.KEY)
    banner.update_layout()
    return banner.get_height() + min(margin, pad)


def main(scope):
    scr = scope.root
    W, H = scope.size
    kept = scope.store()
    info = scope.launcher.info
    # Dark whether or not the shell put a dark theme on the display.
    scr.set_style_bg_color(ui.BG, 0)
    scr.set_style_bg_opa(lv.OPA.COVER, 0)
    round_ = is_round() and W == lv.display_get_default().get_horizontal_resolution()
    if round_:
        x, y, width, height = ui.round_area(scope)
        tab_bar = ui.tiny.line_height + 10 if W < 360 else ui.small.line_height + 14
    else:
        x, y, width, height = 0, 0, W, H
        tab_bar = tab_height(scope)
    # With the status bar's header, its title is the Home icon and the pages
    # take the whole area. Without it, Home draws its own row—matching the
    # compact cap on small screens, or TOP pixels otherwise.
    header = None if round_ else getattr(scope, "header", None)
    cap = getattr(scope, "bar", None)
    compact = not round_ and cap is not None and cap.compact
    margin = MARGIN // 2 if compact else MARGIN
    top = 0
    if not round_ and header is None:
        if compact:
            icon_sz = cap.icon
            row_h = cap.height + 4
            title = symbols.image(scr, "home", icon_sz, ui.ACCENT)
            title.set_pos(margin + 4, 2 + (cap.height - icon_sz) // 2)
            drop = _below_cap(scope, title, W - margin)
            if drop:
                title.set_y(drop + (row_h - icon_sz) // 2)
                top = drop + row_h
            else:
                top = row_h
        else:
            top = TOP
            title = symbols.image(scr, "home", 32, ui.ACCENT)
            title.set_pos(GAP + 4, (TOP - 32) // 2)
            drop = _below_cap(scope, title, W - GAP)
            if drop:
                title.set_y((TOP - 32) // 2 + drop)
                top += drop

    offer = _setup_offer(scope, x, y + top, width, 0 if round_ else margin)
    top += offer
    tv = lv.tabview(scr)
    tv.set_pos(x, y + top)
    tv.set_size(width, height - top)
    tv.set_tab_bar_position(lv.DIR.BOTTOM)
    tv.set_tab_bar_size(tab_bar)
    tv.set_style_bg_color(ui.BG, 0)
    tv.get_content().set_style_bg_color(ui.BG, 0)

    pages = _pages(info, scope.launcher.hidden())
    # The display's shape, not the area under the status bar, picks the grid.
    disp = lv.display_get_default()
    shape = (disp.get_horizontal_resolution(), disp.get_vertical_resolution()) if disp else (W, H)
    cols, rows = (2, 2) if round_ else grid_shape(*shape)
    side = False
    page_h = height - top - tab_bar
    if offer and page_h < 120:
        cols, rows, side, margin = 2, 1, True, 2
    elif not round_ and max(shape) <= SMALL_SIDE:
        titles = [info.get(name, {}).get("title", name) for _, apps in pages for name, _, _ in apps]
        max_apps = max((len(apps) for _, apps in pages), default=0)
        cols, rows, side = _fit_grid(titles, W - 2 * margin, page_h, cols, rows, margin, max_apps)
    # Every tab keeps the dots' row when one of them needs it, so the tiles
    # are the same size on every tab.
    dots = DOTS if any(len(apps) > cols * rows for _, apps in pages) else 0
    tabs = []
    for name, apps in pages:
        page = tv.add_tab(name)
        page.set_style_pad_all(0, 0)
        page.set_style_bg_color(ui.BG, 0)
        page.remove_flag(lv.obj.FLAG.SCROLLABLE)
        tabs.append(_Tab(scope, page, width, page_h, apps, cols, rows, round_, dots, side,
                         None if round_ and not side else margin))

    bar = tv.get_tab_bar()
    if round_:
        tab_font = ui.tiny
    else:
        # The status bar's title font, or the largest that leaves the tab room.
        tab_font = getattr(getattr(scope, "bar", None), "title_font", None)
        if tab_font is None:
            tab_font = ui.font if ui.font.line_height + 8 <= tab_bar else ui.small
    bar.set_style_bg_color(ui.PANEL, 0)
    bar.set_style_bg_opa(lv.OPA.COVER, 0)
    bar.set_style_border_side(lv.BORDER_SIDE.TOP, 0)
    bar.set_style_border_width(1, 0)
    bar.set_style_border_color(ui.LINE, 0)
    on = lv.STATE.CHECKED
    stripe = 3 if tab_bar < 40 else 4
    for i in range(bar.get_child_count()):
        t = bar.get_child(i)
        t.set_style_radius(0, 0)
        t.set_style_pad_ver(0, 0)
        t.set_style_text_font(tab_font, 0)
        t.set_style_text_color(ui.MUTED, 0)
        t.set_style_bg_opa(lv.OPA.TRANSP, 0)
        t.set_style_border_width(0, 0)
        t.set_style_shadow_width(0, 0)
        # the active tab: a lighter fill and an accent stripe along its top edge
        t.set_style_text_color(ui.WHITE, on)
        t.set_style_bg_color(ui.PANEL, on)
        t.set_style_bg_opa(lv.OPA.COVER, on)
        t.set_style_border_side(lv.BORDER_SIDE.TOP, on)
        t.set_style_border_width(stripe, on)
        t.set_style_border_color(ui.ACCENT, on)
    scroll_tabs = W < 240 and W < H
    if round_:
        scroll_tabs = any(text_width(name, tab_font) + 4 > width // len(pages) for name, _ in pages)
    elif not scroll_tabs and not _labels_clear(tv, bar):
        # The labels touch at this width: a smaller font keeps them apart, or
        # scroll the strip if even the tiny font can't fit every tab cleanly.
        for font in (ui.small, ui.tiny):
            if font.line_height >= tab_font.line_height:
                continue
            tab_font = font
            for i in range(bar.get_child_count()):
                bar.get_child(i).set_style_text_font(font, 0)
            if _labels_clear(tv, bar):
                break
        if not _labels_clear(tv, bar):
            scroll_tabs = True
    if scroll_tabs:
        bar.add_flag(lv.obj.FLAG.SCROLLABLE)
        bar.set_scroll_dir(lv.DIR.HOR)
        bar.set_scrollbar_mode(lv.SCROLLBAR_MODE.ACTIVE)
        for i, (name, _) in enumerate(pages):
            t = bar.get_child(i)
            t.set_flex_grow(0)
            if round_:
                t.set_width(max(width // 3, text_width(name, tab_font) + 4))
                t.set_style_pad_hor(2, 0)
            else:
                t.set_width(text_width(name, ui.tiny) + 12)
                t.set_style_pad_hor(6, 0)
            t.set_style_text_font(ui.tiny, 0)

    def line_up(active):
        # The tabs either side show the pages a swipe reaches next: the
        # last page of the tabs before, the first page of the tabs after.
        for i, t in enumerate(tabs):
            if i != active:
                t.show(t.last() if i < active else 0)

    def turned(k):
        kept["page"] = k

    tv.update_layout()
    tab = kept.get("tab", 0)
    if not 0 <= tab < len(pages):
        tab = 0
    if tab:
        tv.set_active(tab, False)  # no animation
        if scroll_tabs:
            bar.get_child(tab).scroll_to_view(False)
    if tabs:
        tabs[tab].show(kept.get("page", 0))
        line_up(tab)
    for t in tabs:
        t.on_turn = turned

    def tapped(i):
        def cb(e):
            tabs[i].show(0)
            kept["page"] = 0
        return cb

    for i in range(min(bar.get_child_count(), len(tabs))):
        bar.get_child(i).add_event_cb(tapped(i), lv.EVENT.CLICKED, None)

    def changed(e):
        active = tv.get_tab_active()
        if scroll_tabs:
            bar.get_child(active).scroll_to_view(True)
        kept["tab"] = active
        kept["page"] = tabs[active].at
        line_up(active)

    tv.add_event_cb(changed, lv.EVENT.VALUE_CHANGED, None)

    # With the second screen casting, the TV shows the page chosen for Home
    # while Home is open (its clock, the Camera app's photos, the camera, or
    # About). It's only on while Settings has it on, and Home closes to open
    # Settings, so it's enough to look as Home opens, once the shell has
    # started the services: on a board that's after Home's first frame.
    from applibs.app import services

    def look():
        if not getattr(scope, "closed", False) and services.get("secondscreen") is not None:
            from .tv import follow

            follow(scope)

    shell = getattr(scope.launcher, "shell", None)
    if hasattr(shell, "when_connected"):
        shell.when_connected(look)
    else:
        look()
