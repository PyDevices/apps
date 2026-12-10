# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The PPA's ``srm`` in Python, for an interpreter with no ``pixelops`` module.

Eye Camera crops, scales and turns its RGB565 pictures with ``pixelops.srm``. The
MicroPython builds have the module (in software where there's no PPA), but
CPython doesn't: this takes the same arguments and picks the same source
pixel for each one it writes, so the picture is the same.
"""

from array import array


def srm(src, src_w, src_h, dst, dst_w, dst_h, *, src_rect=None, x=0, y=0, w=0, h=0, rotate=0, mirror_x=False, mirror_y=False, **_ignored):
    """Scale, turn and mirror the RGB565 picture *src* into a block of *dst*.

    The arguments are ``pixelops.srm``'s: the whole source, or its
    ``src_rect=(x, y, w, h)`` block, fills the ``x, y, w, h`` block of the
    destination (0 for the rest of the picture), nearest-neighbour. *rotate*
    is 0, 90, 180 or 270 degrees counter-clockwise, after the scaling and
    before the mirror; with a quarter turn the block is the turned shape.
    Only little-endian RGB565 is taken, and the rest (``approx``,
    ``hardware``) mean nothing here.

    Returns:
        bool: False: no PPA did the work.
    """
    if rotate not in (0, 90, 180, 270):
        raise ValueError("rotate is 0, 90, 180 or 270")
    sx, sy, sw, sh = src_rect if src_rect is not None else (0, 0, src_w, src_h)
    bw = w or dst_w - x
    bh = h or dst_h - y
    rot = rotate // 90
    turn = rot in (1, 3)
    uw, uh = (bh, bw) if turn else (bw, bh)  # the scaled picture before it turns
    px = array("H", bytes(src[: src_w * src_h * 2]))
    out = memoryview(dst)
    # Each output pixel undoes the mirror, then the turn, then the scaling,
    # flooring as the PPA's software path does.
    xs = [bw - 1 - ox if mirror_x else ox for ox in range(bw)]
    for oy in range(bh):
        my = bh - 1 - oy if mirror_y else oy
        if rot == 0:
            row = (sy + my * sh // uh) * src_w + sx
            line = [px[row + mx * sw // uw] for mx in xs]
        elif rot == 2:
            row = (sy + (uh - 1 - my) * sh // uh) * src_w + sx
            line = [px[row + (uw - 1 - mx) * sw // uw] for mx in xs]
        elif rot == 1:
            col = sx + (uw - 1 - my) * sw // uw
            line = [px[(sy + mx * sh // uh) * src_w + col] for mx in xs]
        else:
            col = sx + my * sw // uw
            line = [px[(sy + (uh - 1 - mx) * sh // uh) * src_w + col] for mx in xs]
        at = ((y + oy) * dst_w + x) * 2
        out[at : at + bw * 2] = array("H", line).tobytes()
    return False
