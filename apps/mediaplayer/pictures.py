# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Read just the pixels needed for a local image preview."""

from .library import IMAGES, JPEG

try:
    from PIL import Image, ImageChops, ImageOps
except ImportError:
    Image = ImageChops = ImageOps = None


def formats():
    if Image is not None:
        return IMAGES
    try:
        import jpegio
    except ImportError:
        return ()
    return JPEG


def preview(path, width, height):
    """Fit an image to the given box and return RGB565 pixels and dimensions."""
    if Image is not None:
        with Image.open(path) as source:
            # JPEG can downsample on decode, before allocating full-resolution pixels.
            limit = max(width, height)
            source.draft("RGB", (limit, limit))
            photo = ImageOps.exif_transpose(source)
            photo.thumbnail((width, height))
            photo = photo.convert("RGB")
        red, green, blue = photo.split()
        hi = ImageChops.add(red.point(lambda n: n & 0xf8), green.point(lambda n: n >> 5))
        lo = ImageChops.add(green.point(lambda n: (n & 0x1c) << 3), blue.point(lambda n: n >> 3))
        return Image.merge("LA", (lo, hi)).tobytes(), photo.width, photo.height

    import jpegio

    if not any(path.lower().endswith(ending) for ending in JPEG):
        raise ValueError("This device can display JPEG photos")
    with open(path, "rb") as file:
        file.seek(0, 2)
        size = file.tell()
        if size > 2 * 1024 * 1024:
            raise ValueError("This picture is too large to preview")
        file.seek(0)
        decoder = jpegio.JpegDecoder()
        w, h = decoder.open(file.read())
        scale = 0
        while scale < 3 and (w >> scale > width or h >> scale > height):
            scale += 1
        w, h = w >> scale, h >> scale
        if not w or not h or w * h > max(width * height, 24576):
            raise ValueError("This picture is too large to preview")
        pixels = bytearray(w * h * 2)
        decoder.decode(pixels, scale)
    return pixels, w, h
