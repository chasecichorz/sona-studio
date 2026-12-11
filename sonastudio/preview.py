"""Previews with the song: a loop chosen in the Loops list while the song
plays is heard WITH the song, in time, as in Logic's loop browser. No
window here, so the tests try it all; the window (sona-studio) has the
keys and sends what this module makes to the engine ("preview",
engine/main.cpp).

What it does, while the song plays:
- The loop begins on the next bar line when it lasts a bar or more, on
  the next counted beat when it is shorter, far enough ahead for the
  engine to be ready (a quarter of a second). It goes round and round in
  the song's time, at the song's tempo at each place (tempo changes too),
  with the loop's timing corrections, as it would once pasted: to the end
  of the song, or all round the marked bars while the song loops them.
- Choosing another loop changes over on its own next bar line or beat;
  the one before stops there (a recorded loop fades out over 8 ms while
  the next fades in, so the change does not click).
- Its level is set from the song's: every loop and sound of Sona Studio
  is made about as loud as the others (recorded loops measured, to -20
  LUFS; Sona Studio's own sounds balanced by ear and measurement), so the
  song's loudness where it plays is about the sum of the tracks that play
  there, each with its own volume. The preview goes PREVIEW_UNDER_DB
  under that, plus the person's own setting (Control+Up and Control+Down
  in Loops, 3 decibels a press).
- A recorded loop follows the song's key as it would once pasted, when
  "Previews follow the song's key" is on and the song's own K is on.
  Signalsmith Stretch moves it (the same as for pasted loops). The studio
  check measures a tone moved up 2 and down 5 semitones: within 7 cents of
  where it should be (10 allowed), and what else it adds more than 50 dB
  under it (checks/studio-preview-test.py). That is good enough to hear
  a loop against the song, so it is on at first.

When the song is stopped nothing of this is used: a loop is heard on its
own, as it was before.

The settings are the person's, not the song's, in
XDG_CONFIG_HOME/sona-studio/preview.json.
"""

import json
import math
import os

PREVIEW_UNDER_DB = 4.0      # the preview sits this far under the song
LEVEL_STEP = 3              # Control+Up, Control+Down: decibels a press
LEVEL_LOW, LEVEL_HIGH = -18, 12
OFFSET_LOW, OFFSET_HIGH = -12.0, 9.0    # what the song's own loudness may move it by
DEFAULT = {"with_song": True, "level": 0, "follow_key": True}

_state = dict(DEFAULT)


# ----- the settings -----

def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "preview.json")


def load(path=None):
    """Reads the person's settings (when there are none: as at first)."""
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    _state.update(DEFAULT)
    if isinstance(data.get("with_song"), bool):
        _state["with_song"] = data["with_song"]
    if isinstance(data.get("follow_key"), bool):
        _state["follow_key"] = data["follow_key"]
    level = data.get("level")
    if isinstance(level, (int, float)) and not isinstance(level, bool):
        _state["level"] = int(max(LEVEL_LOW, min(LEVEL_HIGH, round(level))))
    return dict(_state)


def save(path=None):
    path = path or settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(_state, f)
        os.replace(path + ".part", path)
    except OSError:
        pass


def with_song():
    return _state["with_song"]


def follow_key():
    return _state["follow_key"]


def level():
    return _state["level"]


def toggle_with_song():
    """P in Loops, and the Song menu. Returns what to say."""
    _state["with_song"] = not _state["with_song"]
    save()
    return with_song_words()


def with_song_words():
    if _state["with_song"]:
        return ("Preview with the song on: while the song plays, each loop you come to plays along with it, "
                "in time.")
    return "Preview with the song off: a loop you come to stops the song and plays on its own."


def toggle_follow_key():
    _state["follow_key"] = not _state["follow_key"]
    save()
    if _state["follow_key"]:
        return "Previews with the song follow the song's key, as pasted loops do."
    return "Previews with the song keep the loop's own key."


def step_level(direction):
    """Control+Up (1), Control+Down (-1) in Loops. Returns what to say."""
    new = max(LEVEL_LOW, min(LEVEL_HIGH, _state["level"] + LEVEL_STEP * direction))
    if new == _state["level"]:
        return ("The preview is as loud as it goes." if direction > 0 else "The preview is as quiet as it goes.")
    _state["level"] = new
    save()
    return "Preview " + level_words()


def level_words(n=None):
    n = _state["level"] if n is None else n
    if n == 0:
        return "level as set by the song."
    return f"{abs(n)} decibels {'louder' if n > 0 else 'quieter'} than the song sets it."


# ----- where and how loud -----

def step_for(song, beat, length):
    """'bar': a loop of a bar or more begins on the next bar line; 'beat':
    a shorter one on the next counted beat."""
    bar_beats = song.meter.bar_length_at(song.meter.bar_of(beat))
    return "bar" if length >= bar_beats - 1e-6 else "beat"


def song_level_db(song, beat, ahead=4.0):
    """About how loud the song is from "beat" on, in decibels from one of
    Sona Studio's loops at its own level: the tracks that play there (in
    the next "ahead" beats), each with its volume, added up as sound adds
    up. None when nothing plays there."""
    from . import mixing
    total = 0.0
    for track in song.tracks:
        if mixing.is_bus(track) or not song.audible(track):
            continue
        for item in track["items"]:
            start, end = item["start"], song.item_end(item)
            if start < beat + ahead and end > beat:
                total += 10 ** (float(track.get("volume", 0) or 0) / 10.0)
                break
    return 10.0 * math.log10(total) if total > 0 else None


def offset_db(song, beat):
    """How much a preview is turned up or down from its own level: under
    the song by PREVIEW_UNDER_DB, plus the person's setting."""
    here = song_level_db(song, beat)
    base = -PREVIEW_UNDER_DB if here is None else max(OFFSET_LOW, min(OFFSET_HIGH, here - PREVIEW_UNDER_DB))
    return round(base + _state["level"], 2)


def request(song, beat, length, gain_db=0.0):
    """The parts of the engine's "preview" that come from the song: where
    it begins ("step"), where it ends ("until", half a bar after the song's
    end, where the window stops), and its level."""
    bar_beats = song.meter.bar_length_at(song.meter.bar_of(beat))
    end = max(song.end(), beat) + bar_beats
    return {"step": step_for(song, beat, length), "until": round(end, 6),
            "gain_db": round(gain_db + offset_db(song, beat), 2), "length": length}


def audio(loop, path, song):
    """A recorded loop as the engine is given it for a preview with the
    song: as it would be pasted (it follows the song's tempo and its
    timing corrections), in the song's key when both K and "Previews
    follow the song's key" are on."""
    from . import library
    return library.engine_audio(loop, path, song.root, song.mode, song.follow_key and _state["follow_key"])
