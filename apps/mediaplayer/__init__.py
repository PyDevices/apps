# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Browse local music and photos, and play tracks from Home or Files."""

from applibs.app import openwith, places

from . import library, pictures
from .playback import Player


def main(scope):
    import lvgl as lv

    root = scope.root
    root.remove_flag(lv.obj.FLAG.SCROLLABLE)
    opened = getattr(scope, "at", None)
    path = opened.replace("\\", "/") if isinstance(opened, str) else None
    kind = openwith.ending(path) if path else ""
    audio = path if kind in library.AUDIO else None
    photo = path if kind in library.IMAGES else None
    if path and "/" not in path:
        audio = "./" + audio if audio else None
        photo = "./" + photo if photo else None
    places.hold(scope)
    formats = pictures.formats()
    songs, music_folder = library.collection("music", library.AUDIO, audio)
    photos, photo_folder = library.collection("photos", formats, photo)
    player = Player(scope, songs)

    # Scope closes the display objects itself after the close hooks run.
    from .view import LibraryView

    view = LibraryView(scope, player, photos, formats, music_folder, photo_folder)
    scope.on_close(view.close)
    if audio:
        index = songs.index(audio)
        player.index = index
        view.show("playing")
        scope.after(80, lambda _: player.play(index))
    elif photo:
        view.open_photo(photos.index(photo))
    else:
        view.show("music")
    scope.every(80, view.tick)
