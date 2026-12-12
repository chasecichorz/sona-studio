"""How much Sona Studio says: everything (as it always did), short, or
the least. No window here, so the tests can try it.

It changes the words of what is said most often:
    - a track's line in Song (what the screen reader reads on Up and Down):
      full: its name, mute and solo, pan, octave, volume, bus, output,
            automation, armed, and what is at the playhead;
      short: its name, muted, solo, armed, and what is at the playhead;
      minimal: its name, and muted or solo;
    - the playhead moved (Left, Right, Home, J, H ...):
      full: the bar, a section or a marker come to, and the loop there on
            this track; short: the bar, and a section or a marker;
      minimal: the bar's number alone (and the beat, if not on the first);
    - mute, solo, a track's volume and pan: short and minimal leave out
      the track's name ("Muted." for "Drum kit muted.").
What was done, warnings and questions are always said in full, and
Messages keeps them all.

Kept in XDG_CONFIG_HOME/sona-studio/verbosity.json: {"level": "short"}.
"""

import json
import os
import re

LEVELS = ("full", "short", "minimal")
NAMES = {"full": "Say everything", "short": "Say less", "minimal": "Say the least"}
WORDS = {"full": "everything is said", "short": "less is said", "minimal": "the least is said"}


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "verbosity.json")


_level = None


def level(file=None):
    global _level
    if _level is None or file:
        try:
            with open(file or path(), encoding="utf-8") as f:
                got = json.load(f).get("level")
        except (OSError, ValueError, AttributeError):
            got = None
        _level = got if got in LEVELS else "full"
    return _level


def set_level(new, file=None):
    global _level
    if new not in LEVELS:
        return level()
    _level = new
    p = file or path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".new", "w", encoding="utf-8") as f:
            json.dump({"level": new}, f)
        os.replace(p + ".new", p)
    except OSError:
        pass
    return new


def cycle(file=None):
    """The next level; the words that say it."""
    now = LEVELS[(LEVELS.index(level(file)) + 1) % len(LEVELS)]
    set_level(now, file)
    return f"{NAMES[now]}: {WORDS[now]}."


def track_line(song, track, here, at=None):
    """A track's line in Song; "here" is the name of what is at the playhead."""
    at = at or level()
    if at == "full":
        words = song.row_words(track)
    else:
        words = song.track_words(track)
        if at == "short" and (track.get("rec") or {}).get("arm"):
            words += ", armed"
    if at == "minimal":
        return words
    return f"{words}: {here}"


def place(full, bar_words, extra="", loop="", at=None):
    """The playhead moved. full: the words as they always were; bar_words:
    "Bar 5"; extra: ", Chorus, marker Hit"; loop: ", Basic beat"."""
    at = at or level()
    if at == "full":
        return full
    if at == "short":
        return bar_words + extra
    # "Bar 5, beat 3" -> "5, beat 3": the number first, the word left out.
    return re.sub(r"^[A-Za-z]+ (?=\d)", "", bar_words)


def track_change(words, name, at=None):
    """'Drum kit muted.' -> 'Muted.' when less is said."""
    at = at or level()
    if at == "full" or not name or not words:
        return words
    for lead in (f"{name} ", f"{name}, ", f"{name}: "):
        if words.startswith(lead):
            rest = words[len(lead):]
            return rest[:1].upper() + rest[1:]
    return words.replace(f" of {name}", "", 1)
