# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The endpointkit providers this device has, registered once for the picker and the bar."""

from collections.abc import Callable
from typing import Any

HOSTS: tuple[str, ...]
BROWSERS: tuple[str, ...]
BOARD_PROVIDERS: tuple[tuple[str, Callable[[Any], bool]], ...]
HOST_PROVIDERS: tuple[tuple[str, Callable[[Any], None]], ...]
WEB_PROVIDERS: tuple[tuple[str, Callable[[Any], None]], ...]
ANDROID_PROVIDERS: tuple[tuple[str, Callable[[Any], None]], ...]
OPENS: dict[str, str]
USB_HOST_APART: dict[str, bool]
BT_AUDIO: tuple[str, ...]

class BoardCamera:
    """The board's own camera under ``camera``: one endpoint, ``board-camera:csi``."""

    kind: str
    name: str
    def scan(self) -> list[Any]: ...

def name_page(name_of: Callable[[], str]) -> None:
    """In a browser, what the page's other tabs call this one."""

PAGE_KEY: str

DATA_FILE: str
NOT_KEPT: tuple[str, ...]

def remember_in_data(registry: Any, path: str | None = None) -> bool: ...
def remember_in_page(registry: Any, storage: Any = None) -> bool:
    """Keep *registry*'s choices in the browser page's storage, and bring back the ones kept before."""

def register(registry: Any = None) -> list[str]:
    """Register the device's providers once; returns the names registered."""

def start(registry: Any = None) -> list[str]:
    """Register the network now and leave the other providers, and the kept choices, for `register`."""

def pending() -> bool:
    """True after `start` until `register` has registered the rest."""

def control(scope: Any, device: Any) -> bool:
    """Let OSC, when it's chosen in Connections, drive *device* until the app closes."""

BTHID_FILE: str

def bluetooth_hid(registry: Any = None) -> bool:
    """Register the Bluetooth keyboards, mice and gamepads this board can pair with (`bthid`), once."""

INPUT_KINDS: tuple[str, ...]

def inputs(registry: Any = None, path: str | None = None) -> bool:
    """Bring the keyboards and mice chosen on the device into a script that runs on its own."""

def usb_host(registry: Any = None) -> bool:
    """Register what's plugged into the board's USB host port once; True when it's registered."""

def usb_host_ours() -> bool:
    """Whether a program may start or join this board's USB host port."""

def start_usb_host(**options: Any) -> bool:
    """Start or join the USB host. Return False if a USB host is using the port."""

def usb_host_status(kind: str | None = None) -> str:
    """Describe a refused USB host start, or return an empty string."""

def device(endpoints: list[Any]) -> str | None:
    """The device name a computer's backend opens for the first of `endpoints`, or None for the default."""

def opens(endpoint: Any) -> str | None:
    """The name of the app that shows `endpoint` once it's chosen, or None."""

def shares_photos(endpoint: Any) -> bool:
    """Whether `endpoint`, under storage, is a phone or a camera sharing its pictures over USB."""

class Sound:
    """A talking app's speaker and microphone, moving with the picker's choice."""

    audio: Any
    latency: str
    on_error: Callable[[str], None] | None
    intercom: Any
    out_device: str | None
    in_device: str | None

    def __init__(
        self,
        scope: Any,
        audio: Any,
        mic: bool = True,
        speaker: bool = True,
        latency: str = "low",
        on_error: Callable[[str], None] | None = None,
    ) -> None: ...
    def open_speaker(self) -> Any:
        """The speaker on the chosen output."""

    def open_mic(self) -> Any:
        """The microphone on the chosen input."""

    def attach(self, intercom: Any) -> None:
        """Swap `intercom`'s sound devices from now on when the choice moves."""

FRAME_SIZES: dict[str, tuple[int, int]]

class HostCamera:
    """A computer's camera, the one chosen under ``camera``, moving when the choice does."""

    size: tuple[int, int]
    fps: int
    quality: int
    on_error: Callable[[str], None] | None
    spec: str | None
    camera: Any
    def __init__(
        self,
        scope: Any,
        size: str | tuple[int, int] = "VGA",
        fps: int = 15,
        quality: int = 60,
        on_error: Callable[[str], None] | None = None,
    ) -> None: ...
    def take(self) -> bytes | None:
        """The next picture as JPEG bytes, or None when the camera hasn't made one yet."""
    def capture_jpeg(self) -> bytes | None: ...
    def deinit(self) -> None:
        """Let go of the camera."""
