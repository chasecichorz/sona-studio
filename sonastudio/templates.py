"""Templates: a song's tracks without what is on them, to start new songs
from. No window here, so the tests try it; ui_edit.py asks.

A template keeps the tracks, each with its name, sound, instrument,
effects, volume, pan, octave and MIDI knobs, and the song's tempo, key,
volume and effects. It has no loops, parts or recordings, and no sections
(they name bars that would be empty). It is an ordinary song file, in
Music, Sona Studio, Templates, so it can also be opened as a song.
"""

import json
import os

from . import song as song_mod
from . import tempo

FOLDER = "Templates"


def folder(studio_folder):
    return os.path.join(studio_folder, FOLDER)


def names(studio_folder):
    """The templates there are, by name, in order."""
    try:
        files = os.listdir(folder(studio_folder))
    except OSError:
        return []
    return sorted((f[:-len(song_mod.EXTENSION)] for f in files if f.endswith(song_mod.EXTENSION)),
                  key=str.lower)


def path_of(studio_folder, name):
    return os.path.join(folder(studio_folder), name.replace("/", "-") + song_mod.EXTENSION)


def save(song, studio_folder, name):
    """Writes the song's tracks as a template. Returns words to say."""
    if not song.tracks:
        return False, "The song has no tracks, so there is nothing to keep as a template."
    data = song.to_json()
    data["name"] = name
    for t in data["tracks"]:
        t["items"] = []
        t["mute"] = t["solo"] = False
        t.pop("automation", None)       # (places in that song: automation.py)
    data.pop("automation", None)
    data.pop("sections", None)
    data.pop("markers", None)           # (places in that song: markers.py, tempo.py)
    data.pop("tempo_changes", None)
    path = path_of(studio_folder, name)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        os.replace(path + ".part", path)
    except OSError as e:
        return False, f"The template could not be saved: {e.strerror}."
    n = len(data["tracks"])
    return True, (f"Saved the template {name}: {n} track{'s' if n != 1 else ''}, "
                  f"{tempo.number(song.tempo)} beats a minute, {song.key_words()}. "
                  f"New songs can start from it: Song menu, New song from a template.")


def new_song(studio_folder, name):
    """A new song from a template: (song or None, words)."""
    try:
        song = song_mod.Song.load(path_of(studio_folder, name))
    except ValueError as e:
        return None, f"The template {name} could not be read. {e}"
    for t in song.tracks:
        t["items"] = []
        t.pop("automation", None)
    song.automation = []
    song.sections = []
    song.markers = []
    song.tempos.set([])
    song.name = "New song"
    song.path = None
    song.changed = False
    song.undo_stack.clear()
    song.redo_stack.clear()
    n = len(song.tracks)
    names_ = ", ".join(t["name"] for t in song.tracks[:6]) + (", and more" if n > 6 else "")
    return song, (f"A new song from the template {name}: {n} track{'s' if n != 1 else ''} ({names_}), "
                  f"{tempo.number(song.tempo)} beats a minute, {song.key_words()}.")
