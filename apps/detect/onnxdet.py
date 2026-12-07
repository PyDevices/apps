# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Object detection on a computer: YOLOX-nano through onnxruntime.

Where there is no ``espdl`` this gives the app the same ``YOLO11`` class: it
takes a frame, and returns ``[(x, y, w, h, score, class), ...]``, best first.
The model is Megvii's YOLOX-nano (Apache-2.0), the one the browser page runs
with ONNX Runtime Web; it knows the same 80 COCO classes as a board's
YOLO11n. The preprocessing and the way boxes are read from the output are the
page's (``detect.mjs``), so the boxes match the page's. They can differ a
little from a board's.

It needs the ``numpy`` and ``onnxruntime`` packages (the app checks for
onnxruntime before it opens a detector):
``pip install "omnipython-apps[detect]"``.
"""

import numpy as np

SIZE = 416
STRIDES = (8, 16, 32)


class Frame:
    """An RGB565 frame (little-endian) in *buffer*, as the app draws it."""

    def __init__(self, buffer, width, height):
        self.buffer, self.w, self.h = buffer, width, height

    def bytearray(self):
        return self.buffer

    def width(self):
        return self.w

    def height(self):
        return self.h


def preprocess(pixels, w, h, size=SIZE):
    """YOLOX's input from RGB565 *pixels*: the frame fitted into *size* x
    *size* keeping its shape, in the top left corner, the rest grey (114),
    as BGR planes of 0..255. Returns ``(array, scale)``."""
    scale = min(size / w, size / h)
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    p = np.frombuffer(pixels, dtype="<u2", count=w * h).reshape(h, w)
    sy = np.minimum(h - 1, ((np.arange(nh) + 0.5) / scale).astype(np.int64))
    sx = np.minimum(w - 1, ((np.arange(nw) + 0.5) / scale).astype(np.int64))
    p = p[sy][:, sx].astype(np.int32)
    r = (((p >> 11) & 31) * 255 + 15) // 31
    g = (((p >> 5) & 63) * 255 + 31) // 63
    b = ((p & 31) * 255 + 15) // 31
    data = np.full((1, 3, size, size), 114, dtype=np.float32)
    data[0, 0, :nh, :nw] = b
    data[0, 1, :nh, :nw] = g
    data[0, 2, :nh, :nw] = r
    return data, scale


def _iou(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def boxes(out, scale, w, h, score, nms, topk, size=SIZE):
    """Boxes from YOLOX's output (``[anchors, 5 + classes]``): each cell of
    the 8, 16 and 32 pixel grids gives offsets from the cell and log sizes,
    an object score, then each class's score. A box scores the object score
    times its best class's. Keeps those scoring *score* or more, drops
    overlaps above *nms* within a class, best *topk* first, in the frame's
    pixels."""
    grids = [size // s for s in STRIDES]
    if sum(g * g for g in grids) != out.shape[0]:
        raise OSError("the model's output has %d boxes, not YOLOX's for a %d x %d input" % (out.shape[0], size, size))
    cells = []
    for s, g in zip(STRIDES, grids):
        gy, gx = np.divmod(np.arange(g * g), g)
        cells.append(np.stack([gx, gy, np.full(g * g, s)], axis=1))
    cells = np.concatenate(cells).astype(np.float32)
    cls = out[:, 5:].argmax(axis=1)
    best = out[np.arange(out.shape[0]), 5 + cls] * out[:, 4]
    keep = np.nonzero((out[:, 4] >= score) & (best >= score))[0]
    found = []
    for i in keep:
        gx, gy, s = cells[i]
        cx, cy = (out[i, 0] + gx) * s, (out[i, 1] + gy) * s
        bw, bh = float(np.exp(out[i, 2])) * s, float(np.exp(out[i, 3])) * s
        x0 = min(max((cx - bw / 2) / scale, 0), w)
        y0 = min(max((cy - bh / 2) / scale, 0), h)
        x1 = min(max((cx + bw / 2) / scale, 0), w)
        y1 = min(max((cy + bh / 2) / scale, 0), h)
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        found.append((x0, y0, x1 - x0, y1 - y0, float(best[i]), int(cls[i])))
    found.sort(key=lambda f: -f[4])
    kept = []
    for f in found:
        if len(kept) >= topk:
            break
        if any(k[5] == f[5] and _iou(k, f) > nms for k in kept):
            continue
        kept.append(f)
    return [(round(x), round(y), round(bw), round(bh), s, c) for x, y, bw, bh, s, c in kept]


class YOLO11:
    """Object detection, the 80 COCO classes, as a board's ``YOLO11`` gives it.

    Args:
        path: the ONNX file of YOLOX-nano.
        score: the lowest confidence kept, 0.25 when None.
        nms: the overlap above which a weaker box of the same class goes.
        topk: the most detections a frame returns.

    Raises:
        OSError: onnxruntime can't load the file.
    """

    #: The model that runs, for a label.
    model = "YOLOX-nano"

    def __init__(self, path, *, score=None, nms=None, topk=10):
        self._score = 0.25 if score is None else float(score)
        self._nms = 0.45 if nms is None else float(nms)
        self._topk = int(topk)
        import onnxruntime as ort  # here, so the module loads without it

        try:
            self._s = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        except Exception as e:
            raise OSError("onnxruntime couldn't load %s: %s" % (path, e))
        self._in = self._s.get_inputs()[0].name

    def detect(self, frame):
        """Detect objects in *frame* (a `Frame`, or an ``image.Image``).

        Returns:
            ``[(x, y, w, h, score, class), ...]``, best first, in the frame's
            pixels.
        """
        if self._s is None:
            raise OSError("the detector is closed")
        w, h = frame.width(), frame.height()
        data, scale = preprocess(frame.bytearray(), w, h)
        out = self._s.run(None, {self._in: data})[0][0]
        return boxes(out, scale, w, h, self._score, self._nms, self._topk)

    def deinit(self):
        """Let the model go."""
        self._s = None
