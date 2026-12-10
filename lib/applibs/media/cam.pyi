# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""What the camera apps share: opening the camera, its settings, and where photos go."""

from typing import Any

from applibs.app.scope import AppScope

FORMAT: str
BRIGHT: int
LIGHT: tuple[tuple[str, int], ...]
PHOTOS: str
BROWSERS: tuple[str, ...]
CHOSEN: tuple[str, ...]
FIRST_MS: int
UVC_SIZE: tuple[int, int]

class NoCameraPort(OSError):
    """The board has no CSI camera port at all, as opposed to a port with no camera on it."""

class ChosenCameraError(OSError):
    """The camera chosen under Camera in Connections didn't open."""

def no_camera_text(err: BaseException, app: str) -> str:
    """What `app` shows when `open_camera` raised `err`."""
def options(scope: AppScope) -> dict[str, Any]:
    """The camera settings the camera apps share: the Camera app's store."""
def chosen_camera(registry: Any = None) -> Any:
    """The `camera` endpoint chosen in Connections when it's a USB webcam or a medialink camera, else None."""
def open_camera(opts: dict[str, Any], registry: Any = None) -> Any:
    """The camera chosen in Connections when it's a USB webcam or a medialink camera, else the CSI camera, turned as `opts` say."""
def open_chosen(ep: Any, opts: dict[str, Any]) -> Any:
    """Camera endpoint `ep` (a USB webcam or a medialink camera) as the camera apps read a CSI camera."""
def apply_controls(c: Any, opts: dict[str, Any]) -> None:
    """Brightness and the light level (the AE target, the gain ceiling)."""
def preview_size(cam: Any, longest: int) -> tuple[int, int]:
    """The preview's `(width, height)`, its longer side `longest`."""
def mount_sd(readonly: bool = True) -> tuple[Any, Any]:
    """Mount the SD card at `/sd` and a USB flash drive at `/usb`: `applibs.app.places.mount`."""
def unmount_sd(mounted: tuple[Any, Any]) -> None: ...
def save_folder() -> str:
    """Where the next photo goes, as a person on this device writes it."""
def photos(scope: AppScope | None = None) -> list[tuple[str, str]]:
    """`[(key, path)]` of every photo, newest name first."""
def next_name(scope: AppScope | None = None) -> str:
    """A new photo's path, numbered after the highest `IMG_` anywhere."""
def aligned(n: int) -> memoryview:
    """A writable `n`-byte memoryview that starts on a 64-byte boundary."""

class Preview:
    """The camera's picture in a box: straight into the panel's framebuffer, or an LVGL image on a panel with none."""

    buf: memoryview | None
    fb: memoryview | None
    image: Any
    x: int
    y: int
    def __init__(
        self,
        parent: Any,
        x: int,
        y: int,
        w: int,
        h: int,
        origin: tuple[int, int] = (0, 0),
        own: bool = False,
        display: Any = None,
    ) -> None: ...
    def capture(self, c: Any, timeout: int = 200) -> bool:
        """The next frame from camera `c` into the preview; False when none came."""
    def show(self) -> None:
        """Redraw the picture after a frame went into `buf` (a panel with no framebuffer)."""

class UvcFrames:
    """A USB webcam's pictures as whole JPEGs."""

    cam: Any
    def __init__(self, dev: Any, max_size: tuple[int, int] = ..., fps: int = 30) -> None: ...
    def take(self, timeout_ms: int) -> memoryview | None:
        """The next picture as a JPEG, or None when none came in `timeout_ms`."""
    def close(self) -> None: ...

class PeerFrames:
    """A medialink camera's pictures as whole JPEGs."""

    peer: Any
    def __init__(self, peer: Any) -> None: ...
    def take(self, timeout_ms: int) -> bytes | None:
        """The next picture as a JPEG, or None when none came in `timeout_ms`."""
    def close(self) -> None: ...

class JpegCamera:
    """A camera that sends JPEGs, read the way cameraio reads a CSI camera."""

    def __init__(self, frames: Any, name: str, flip: bool = False, mirror: bool = False) -> None: ...
    def size(self) -> tuple[int, int, int]: ...
    def sensor(self) -> tuple[str]: ...
    def capture_scaled(
        self,
        dst: Any,
        pic_w: int,
        pic_h: int,
        *,
        x: int = 0,
        y: int = 0,
        w: int = 0,
        h: int = 0,
        rotate: int = 0,
        mirror: bool = False,
        src_rect: tuple[int, int, int, int] | None = None,
        swap: bool = False,
        yuv420: bool = False,
        timeout: int = 1000,
    ) -> tuple[int, int] | None:
        """Scale the next picture into a block of a `pic_w` x `pic_h` picture."""
    def capture_jpeg(self, quality: int = 80, timeout: int = 1000) -> bytes | None:
        """The next picture as a JPEG, or the last one when none came."""
    def flip(self, on: bool | None = None) -> bool: ...
    def mirror(self, on: bool | None = None) -> bool: ...
    def exposure(self, pct: int | None = None, raw: bool = False) -> None: ...
    def gain(self, pct: int | None = None, raw: bool = False) -> None: ...
    def reg(self, *args: Any) -> None: ...
    def deinit(self) -> None: ...
    def close(self) -> None: ...
