"""Musicians' words: Sona Studio in the words of a school band or an
orchestra, for those to whom "track", "bar" and "decibel" are a studio's
jargon. Off unless the person turns it on (F10, the Song menu, "Use
musicians' words"); the choice is kept in
XDG_CONFIG_HOME/sona-studio/words.json, not in the song.

With it off, everything here gives back exactly what Sona Studio always
said. With it on:

    bar          measure ("measure 5", "measures 9 to 16")
    track        part ("part 3: Piano", "the Trumpet part")
    part         passage (what is recorded or written as notes)
    clip         passage
    timing       rhythm ("tidy the rhythm")
    tempo        the number and its Italian marking: "120 beats per
                 minute, Allegro" (TEMPO_MARKINGS)
    volume       dynamics: "mezzo forte", "a little over piano"
                 (DYNAMICS), instead of decibels
    too loud     "the music is too loud and will distort"
    notes        "C sharp 4, quarter note, measure 3, beat 2, forte"; the
                 places within a beat as counted: "the e of beat 2",
                 "the and of beat 2", "the a of beat 2"
    time         "four-four time"

Loops keep their name (that is what the files are), and the windows of
plugins (their settings, looking for plugins, Windows plugins) stay as
they are: their words are the plugins' own.

Everything is a plain function, so the tests can try it without a window
(checks/studio-words-test.py).
"""

import json
import os
import re

BEATS_PER_BAR = 4

_on = False


# ----- the choice -----

def on():
    """Whether musicians' words are used."""
    return _on


def set_on(value):
    global _on
    _on = bool(value)


def choice_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "words.json")


def load(path=None):
    """Reads the kept choice (off when there is none) and uses it."""
    try:
        with open(path or choice_path(), encoding="utf-8") as f:
            got = json.load(f).get("musicians_words")
    except (OSError, ValueError, AttributeError):
        got = False
    set_on(got is True)
    return on()


def save(path=None):
    path = path or choice_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"musicians_words": on()}, f)
    except OSError:
        pass


def switched_words():
    """What is said when the choice changes."""
    if on():
        return ("Musicians' words on: measures instead of bars, parts instead of tracks, dynamics like mezzo "
                "forte instead of decibels, and tempo markings like Allegro. F10, Use musicians' words, "
                "turns it off.")
    return "Musicians' words off: bars, tracks and decibels again."


# ----- words in any text -----

# One pass, so that a track that became a part is not made a passage too.
_WORDS = {"bar": "measure", "bars": "measures", "track": "part", "tracks": "parts",
          "part": "passage", "parts": "passages", "clip": "passage", "clips": "passages",
          "timing": "rhythm"}
_WORD_RE = re.compile(r"\b(" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
_PHRASES = [("beats a minute", "beats per minute")]

# Names Sona Studio gives by itself, which are words too: "Part 2" (a
# recorded part) is "Passage 2", "Track 3" (from a MIDI file) is "Part 3".
_MADE_NAME = re.compile(r"^(Part|Track|Bar) \d+$", re.IGNORECASE)


def _same_case(new, old):
    if old.isupper() and len(old) > 1:
        return new.upper()
    if old[0].isupper():
        return new[0].upper() + new[1:]
    return new


def text(words, names=()):
    """Any text Sona Studio shows or says, in musicians' words when they
    are on. names: names of songs, tracks, loops and sections, which stay
    as they are ("Bar band" is not "Measure band")."""
    if not _on or not words:
        return words
    keep = sorted({n for n in names if n and _WORD_RE.search(n) and not _MADE_NAME.match(n)},
                  key=len, reverse=True)
    held = []
    for n in keep:
        if n in words:
            held.append(n)
            words = words.replace(n, f"\x00{len(held) - 1}\x00")
    for old, new in _PHRASES:
        words = words.replace(old, new)
    words = _WORD_RE.sub(lambda m: _same_case(_WORDS[m.group(0).lower()], m.group(0)), words)
    for i, n in enumerate(held):
        words = words.replace(f"\x00{i}\x00", n)
    return words


# ----- places -----

def bar_of(beat):
    return int(beat // BEATS_PER_BAR) + 1


def place(beat, capital=True):
    """'Measure 9', or 'Measure 9, beat 3' when not on the first beat."""
    bar = bar_of(beat)
    within = beat - (bar - 1) * BEATS_PER_BAR
    words = f"measure {bar}" if within < 0.001 else f"measure {bar}, beat {int(within) + 1}"
    return words[0].upper() + words[1:] if capital else words


def span(start, end):
    """'measure 9' or 'measures 9 to 12'."""
    first, last = bar_of(start), bar_of(end - 0.001)
    return f"measure {first}" if first == last else f"measures {first} to {last}"


# The sixteenths of a beat, as they are counted: "1 e and a".
_COUNTED = {0: "beat {b}", 1: "the e of beat {b}", 2: "the and of beat {b}", 3: "the a of beat {b}"}


def note_place(beat, capital=False):
    """A place to the nearest sixteenth note, as counted: 'measure 2,
    beat 3', 'measure 2, the and of beat 3', 'a little after measure 2,
    the e of beat 1'."""
    sixteenth = 0.25
    nearest = round(beat / sixteenth)
    off = beat - nearest * sixteenth
    nearest = max(0, nearest)
    bar, within = divmod(nearest, 16)
    words = f"measure {bar + 1}, " + _COUNTED[within % 4].format(b=within // 4 + 1)
    if off > 0.04:
        words = "a little after " + words
    elif off < -0.04:
        words = "a little before " + words
    return words[0].upper() + words[1:] if capital else words


def time_signature(beats=BEATS_PER_BAR, unit=4):
    """'four-four time': said, not written as 4/4, which a screen reader
    may read as a date or a fraction."""
    names = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
             12: "twelve", 16: "sixteen"}
    return f"{names.get(beats, beats)}-{names.get(unit, unit)} time"


# ----- tempo -----

# The Italian tempo markings, by beats per minute (the lowest of each; a
# marking lasts until the next one begins). Books differ by a few beats;
# this follows the usual metronome ranges, made to meet end to end:
#     Grave        below 45
#     Largo        45 to 59
#     Larghetto    60 to 65
#     Adagio       66 to 75
#     Andante      76 to 99
#     Moderato     100 to 111
#     Allegretto   112 to 119
#     Allegro      120 to 155
#     Vivace       156 to 167
#     Presto       168 to 199
#     Prestissimo  200 and faster
TEMPO_MARKINGS = [(0, "Grave"), (45, "Largo"), (60, "Larghetto"), (66, "Adagio"), (76, "Andante"),
                  (100, "Moderato"), (112, "Allegretto"), (120, "Allegro"), (156, "Vivace"),
                  (168, "Presto"), (200, "Prestissimo")]


def tempo_marking(bpm):
    found = TEMPO_MARKINGS[0][1]
    for lowest, name in TEMPO_MARKINGS:
        if bpm >= lowest:
            found = name
    return found


def tempo(bpm):
    """'120 beats a minute', or with musicians' words '120 beats per
    minute, Allegro'."""
    if not _on:
        return f"{bpm} beats a minute"
    return f"{bpm} beats per minute, {tempo_marking(bpm)}"


# ----- dynamics -----

# Sona Studio's volumes are whole decibels from "normal" (0): every sound
# comes balanced to be about as loud as the others, so normal is mezzo
# forte. A marking is 4 decibels from the next: four presses of
# Control+Up or Control+Down. A track goes from -30 to +12, the whole
# song from -30 to +6.
DYNAMICS = [(-16, "ppp", "pianississimo"), (-12, "pp", "pianissimo"), (-8, "p", "piano"),
            (-4, "mp", "mezzo piano"), (0, "mf", "mezzo forte"), (4, "f", "forte"),
            (8, "ff", "fortissimo"), (12, "fff", "fortississimo")]
DYNAMICS_STEP = 4
NEARLY_SILENT = -23     # and below: nearly silent


def marking_db(marking):
    """The volume of a marking, by its letters ('mf') or its name ('mezzo
    forte'); None for one it does not know."""
    marking = marking.strip().lower()
    for db, short, name in DYNAMICS:
        if marking in (short, name):
            return db
    return None


def nearest_marking(db):
    """The marking nearest a volume, by its letters: 'mf', 'pp'."""
    return min(DYNAMICS, key=lambda d: (abs(d[0] - db), d[0]))[1]


def dynamics(db):
    """A volume as dynamics: 'mezzo forte', 'a little over piano',
    'between piano and mezzo piano', 'a little under forte'."""
    db = int(db)
    if db > DYNAMICS[-1][0]:
        return f"louder than {DYNAMICS[-1][2]}"
    if db < DYNAMICS[0][0]:
        return "nearly silent" if db <= NEARLY_SILENT else f"softer than {DYNAMICS[0][2]}"
    for (low, _s, low_name), (high, _t, high_name) in zip(DYNAMICS, DYNAMICS[1:] + [DYNAMICS[-1]]):
        if db == low:
            return low_name
        if low < db < high:
            off = db - low
            if off * 4 < DYNAMICS_STEP * 2:
                return f"a little over {low_name}"
            if off * 4 > DYNAMICS_STEP * 2:
                return f"a little under {high_name}"
            return f"between {low_name} and {high_name}"
    return DYNAMICS[-1][2]


def on_marking(db):
    return any(int(db) == d for d, _s, _n in DYNAMICS)


def change(name, old, new):
    """What is said when a volume changed: 'Drum kit: louder, now forte.'
    'The whole song: softer, a little under mezzo forte.'"""
    way = "louder" if new > old else "softer"
    level = dynamics(new)
    return f"{name}: {way}, {'now ' if on_marking(new) else ''}{level}."


# How hard a note is struck (notes.LEVELS, softest first), as dynamics.
STRUCK = ["pianissimo", "piano", "mezzo forte", "forte", "fortissimo"]


# ----- notes -----

SHARP_NAMES = ["C", "C sharp", "D", "D sharp", "E", "F", "F sharp", "G", "G sharp", "A", "A sharp", "B"]
FLAT_NAMES = ["C", "D flat", "D", "E flat", "E", "F", "G flat", "G", "A flat", "A", "B flat", "B"]


def note_name(pitch, flats=False):
    """'C 4', 'F sharp 3', 'B flat 2' (MIDI note 60 is middle C, C 4)."""
    return f"{(FLAT_NAMES if flats else SHARP_NAMES)[int(pitch) % 12]} {int(pitch) // 12 - 1}"


# Note values, in beats (a quarter note is a beat). Only a length that is
# one of these, to within 3 in a hundred, gets its name; any other is said
# as Sona Studio always says it.
NOTE_VALUES = [
    (1 / 6, "triplet sixteenth note"), (0.25, "sixteenth note"), (1 / 3, "triplet eighth note"),
    (0.375, "dotted sixteenth note"), (0.5, "eighth note"), (2 / 3, "triplet quarter note"),
    (0.75, "dotted eighth note"), (1.0, "quarter note"), (4 / 3, "triplet half note"),
    (1.5, "dotted quarter note"), (2.0, "half note"), (3.0, "dotted half note"), (4.0, "whole note"),
    (6.0, "dotted whole note"),
]


def note_value(beats):
    """'quarter note', 'dotted eighth note', 'triplet eighth note'; None
    when the length is none of them exactly."""
    if beats <= 0:
        return None
    value, name = min(NOTE_VALUES, key=lambda v: abs(v[0] - beats) / v[0])
    return name if abs(value - beats) / value < 0.03 else None


def rest_value(beats):
    """'quarter rest', 'dotted half rest'; None when not exact."""
    name = note_value(beats)
    return name[:-len("note")] + "rest" if name else None


def note(pitch, beats, flats=False):
    """'C sharp 4, quarter note'."""
    value = note_value(beats)
    return f"{note_name(pitch, flats)}, {value}" if value else note_name(pitch, flats)
