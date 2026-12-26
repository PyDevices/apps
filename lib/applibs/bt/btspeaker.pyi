# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""The Bluetooth speaker: a phone plays through the board, whatever app is open."""

from typing import Any

from applibs.app.services import Service

UI_MS: int
BUFFER_MS: int
HF_RETRY_MS: int
HF_TRIES: int
RING_MS: int
MAP_WAIT_MS: int
MAP_TRIES: int
MAP_PENDING_MS: int
MAP_BYTES: int
TEXTS_KEPT: int
TEXT_START: int
BOOK_BYTES: int
BOOK_MS: int
BOOK_WAIT_MS: int
BOOK_TRIES: int
BOOK_PAGE: int
IDLE_MS: int
OUT_RETRY_MS: int
AHEAD_MS: int
PULLED_MIX_BYTES: int
USER: str
MEDIA: str
MEDIA_ID: str
OLD_CONFIG: tuple[str, str]
RADIO: str

class Speaker(Service):
    """The Bluetooth speaker service."""

    parts: Any
    bt: Any
    sink: Any
    bits: Any
    was_on: bool
    demo: bool
    status: str
    st: dict[str, Any]
    texts: list[dict[str, Any]]
    def __init__(self, app: Any, settings: dict[str, Any], parts: Any = None, *, metadata_only: bool = False) -> None: ...
    def say(self, text: str) -> None:
        """Set `status`, and tell the listeners."""
    def route(self) -> None:
        """Open the output at the stream's rate, and again if it changes."""
    def open_out(self, rate: int, music: bool = True) -> bool:
        """Open the output at *rate*."""
    def chime(self, kind: str) -> None:
        """Chime for a "call" or a "text"."""
    def close_out(self) -> None:
        """Close the output and the chimes' mixer."""
    def open_phone(self) -> None:
        """The calls setting on: the phone's hands-free link."""
    def close_phone(self) -> None:
        """The calls setting off: the link goes, and with it a call's audio."""
    def call_phone(self) -> None:
        """Call a phone that was connected before the unit started."""
    def route_call(self) -> None:
        """Follow the call's audio to the board and back."""
    def drop_call(self) -> None:
        """The call's audio leaves the board."""
    def mute(self) -> None:
        """Turn the call's microphones off, or on again."""
    def ringing(self) -> str | None:
        """Who's calling while a call rings here, by name where the contacts know them; "" when the phone doesn't say, None when nothing rings."""
    def name_of(self, number: str | None) -> str:
        """The contact's name for *number*, else *number*."""
    def dial(self, number: str | None = None) -> None:
        """Call *number* from the phone, or its last number again."""
    def ring(self) -> None:
        """Chime for a ringing call now and every RING_MS."""
    def contacts(self, offset: int = 0, count: int = 2) -> list[dict[str, Any]]:
        """Read a page of contacts from the linked phone."""
    def recents(self, offset: int = 0, count: int = 2) -> list[dict[str, Any]]:
        """Read a page of received, dialed and missed calls."""
    def follow_book(self) -> None:
        """Open the phone book once the hands-free link is up, ahead of any call, asking up to BOOK_TRIES times."""
    def open_texts(self) -> None:
        """The texts setting on: the phone's message service."""
    def close_texts(self) -> None:
        """The texts setting off: the message service goes."""
    def call_messages(self) -> None:
        """Ask the phone's message service, a few times if it fails."""
    def follow_texts(self) -> None:
        """Chime once for any new texts the phone reported, and keep them in `texts`."""
    def read_text(self, text: dict[str, Any]) -> dict[str, Any]:
        """*text*, one of `texts`, filled in whole from the phone."""
    def reply(self, text: dict[str, Any], words: str, folder: str = "outbox") -> None:
        """Send *words* to *text*'s sender."""


class MediaRemote:
    """Follow a Bluetooth player's track details and send HID media keys."""

    speaker: Speaker
    def __init__(self, app: Any) -> None: ...
    def follow(self) -> None: ...
    def key(self, action: str) -> bool: ...
    def close(self) -> None: ...
