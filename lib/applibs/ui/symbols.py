# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Draw Material Symbols, with LVGL symbols on firmware without icons."""

import lvgl as lv

try:
    import icons as _icons
except ImportError:
    _icons = None
else:
    from icons import lvgl as _lvicons


if _icons is None:
    _s = lv.SYMBOL
    _symbols = {
        "alarm": _s.BELL, "alarm_on": _s.BELL, "schedule": _s.BELL,
        "arrow_back": _s.LEFT, "chevron_right": _s.RIGHT, "expand_more": _s.DOWN,
        "battery_full": _s.BATTERY_FULL, "battery_charging_full": _s.CHARGE,
        "battery_0_bar": _s.BATTERY_EMPTY, "battery_1_bar": _s.BATTERY_1,
        "battery_2_bar": _s.BATTERY_1, "battery_3_bar": _s.BATTERY_2,
        "battery_4_bar": _s.BATTERY_2, "battery_5_bar": _s.BATTERY_3, "battery_6_bar": _s.BATTERY_3,
        "bluetooth": _s.BLUETOOTH, "bluetooth_connected": _s.BLUETOOTH,
        "brightness_6": _s.TINT, "cable": _s.USB, "link": _s.USB, "usb": _s.USB, "lan": _s.USB,
        "call": _s.CALL, "phone_in_talk": _s.CALL, "cast": _s.VIDEO, "videocam": _s.VIDEO,
        "chat": _s.ENVELOPE, "close": _s.CLOSE, "folder": _s.DIRECTORY, "home": _s.HOME,
        "photo_camera": _s.IMAGE, "photo_library": _s.IMAGE,
        "headphones": _s.AUDIO, "music_note": _s.AUDIO, "audio_file": _s.AUDIO, "library_music": _s.AUDIO,
        "pause": _s.PAUSE, "play_arrow": _s.PLAY, "skip_next": _s.NEXT, "skip_previous": _s.PREV,
        "keyboard": _s.KEYBOARD, "piano": _s.KEYBOARD, "refresh": _s.REFRESH, "repeat": _s.LOOP, "shuffle": _s.SHUFFLE,
        "settings": _s.SETTINGS, "tune": _s.BARS, "hub": _s.BARS, "sd_card": _s.SD_CARD,
        "speaker": _s.VOLUME_MAX, "volume_up": _s.VOLUME_MAX, "volume_off": _s.MUTE,
        "wifi": _s.WIFI, "cell_tower": _s.WIFI, "wifi_off": _s.WARNING,
    }

    # Each mask is 24 rows of three bytes, most significant bit on the left.
    _masks = {
        "call_end": (
            b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
            b"\x00\x00\x00\x00\x00\x00\x00\x7e\x00\x01\xff\x80\x07\xff\xe0\x0f\xff\xf0"
            b"\x1f\xff\xf8\x3f\x81\xfc\x3f\x81\xfc\x3f\x81\xfc\x3e\x00\x7c\x08\x00\x10"
            b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
        ),
        "mic": (
            b"\x00\x00\x00\x00\x00\x00\x00\x18\x00\x00\x3c\x00\x00\x7e\x00\x00\x7e\x00"
            b"\x00\x7e\x00\x00\x7e\x00\x00\x7e\x00\x00\x7e\x00\x00\x7e\x00\x06\x7e\x60"
            b"\x06\x3c\x60\x03\x18\xc0\x03\x00\xc0\x01\xc3\x80\x00\xff\x00\x00\x3c\x00"
            b"\x00\x18\x00\x00\x18\x00\x00\xff\x00\x00\xff\x00\x00\x00\x00\x00\x00\x00"
        ),
        "mic_off": (
            b"\x00\x00\x00\x00\x00\x00\x00\x18\x00\x08\x3c\x00\x1c\x7e\x00\x0e\x3e\x00"
            b"\x07\x1e\x00\x03\x8e\x00\x01\xc6\x00\x00\xe2\x00\x00\x70\x00\x06\x78\x60"
            b"\x06\x3c\x60\x03\x1e\x00\x03\x07\x00\x01\xc3\x80\x00\xff\xc0\x00\x3c\xe0"
            b"\x00\x18\x70\x00\x18\x38\x00\xff\x1c\x00\xff\x08\x00\x00\x00\x00\x00\x00"
        ),
        "dialpad": (
            b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x03\x18\xc0\x07\xbd\xe0\x07\xbd\xe0"
            b"\x03\x18\xc0\x00\x00\x00\x03\x18\xc0\x07\xbd\xe0\x07\xbd\xe0\x03\x18\xc0"
            b"\x00\x00\x00\x03\x18\xc0\x07\xbd\xe0\x07\xbd\xe0\x03\x18\xc0\x00\x00\x00"
            b"\x00\x18\x00\x00\x3c\x00\x00\x3c\x00\x00\x18\x00\x00\x00\x00\x00\x00\x00"
        ),
        "smartphone": (
            b"\x00\x00\x00\x00\x00\x00\x01\xff\x80\x03\xff\xc0\x03\x00\xc0\x03\x00\xc0"
            b"\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0"
            b"\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0\x03\x00\xc0"
            b"\x03\x3c\xc0\x03\x3c\xc0\x03\xff\xc0\x01\xff\x80\x00\x00\x00\x00\x00\x00"
        ),
        "battery_alert": (
            b"\x00\x00\x00\x00\x00\x00\x00\x7e\x00\x00\x7e\x00\x07\xff\xe0\x07\xff\xe0"
            b"\x06\x00\x60\x06\x18\x60\x06\x18\x60\x06\x18\x60\x06\x18\x60\x06\x18\x60"
            b"\x06\x18\x60\x06\x18\x60\x06\x00\x60\x06\x18\x60\x06\x18\x60\x06\x00\x60"
            b"\x06\x00\x60\x06\x00\x60\x07\xff\xe0\x07\xff\xe0\x00\x00\x00\x00\x00\x00"
        ),
    }

_cache = {}


def has(name):
    """Whether *name* can draw. LVGL can show a neutral symbol for any name."""
    return _icons.has(name) if _icons is not None else isinstance(name, str) and bool(name)


def _cached_source(name, size, cache):
    key = (name, size)
    hit = cache.get(key)
    if hit is not None:
        return hit[0]
    if _icons is None:
        mask = _masks.get(name)
        if mask is None:
            return _symbols.get(name, lv.SYMBOL.FILE)
        w = h = size
        data = bytearray(size * size)
        grid = [i * 24 // size for i in range(size)]
        for y in range(size):
            row = grid[y] * 3
            for x in range(size):
                col = grid[x]
                if mask[row + (col >> 3)] & (128 >> (col & 7)):
                    data[y * size + x] = 255
    else:
        data, w, h = _icons.mask(name, size, bytearray(size * size))
    desc = lv.image_dsc_t()
    desc.header.magic = lv.IMAGE_HEADER_MAGIC
    desc.header.cf = lv.COLOR_FORMAT.A8
    desc.header.w = w
    desc.header.h = h
    desc.header.stride = w
    desc.data_size = len(data)
    desc.data = data
    cache[key] = (desc, data)
    return desc


def dsc(name, size=24):
    """Return an LVGL image descriptor or symbol string for *name*."""
    if _icons is not None:
        return _lvicons.dsc(name, size)
    return _cached_source(name, size, _cache)


def set_source(img, src, size):
    """Set an image source, using the largest available symbol font that fits."""
    if isinstance(src, str) and src and ord(src[0]) >= 0x80:
        smallest = lv.font_get_default()
        for px in (48, 46, 44, 42, 40, 38, 36, 34, 32, 30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 8):
            font = getattr(lv, "font_montserrat_%d" % px, None)
            if font is not None:
                smallest = font
                if px <= size:
                    break
        img.set_style_text_font(smallest, 0)
    img.set_src(src)


def image(parent, name, size=24, color=None):
    """Make an `lv.image` for *name* in *color*, which defaults to white."""
    if _icons is not None:
        return _lvicons.image(parent, name, size, color)
    img = lv.image(parent)
    set_source(img, dsc(name, size), size)
    tint(img, lv.color_white() if color is None else color)
    return img


def tint(img, color):
    """Set the colour of a symbol string or a white image."""
    img.set_style_image_recolor(color, 0)
    img.set_style_image_recolor_opa(lv.OPA.COVER, 0)
    img.set_style_text_color(color, 0)
