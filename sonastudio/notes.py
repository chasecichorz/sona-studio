"""Notes in words, the way musicians say them: "C 4", "C major", "a
quarter note", "loud". No window here, so the tests can try it all.

Middle C is C 4 (MIDI note 60). Places and lengths are in beats (quarter
notes); a sixteenth note is a quarter of a beat. Where the bars are, and
how the beats in them are counted, is the song's time signature
(meter.py).
"""

from . import drums, meter
from . import words as musical

BEATS_PER_BAR = 4
SIXTEENTH = 0.25

SHARP_NAMES = ["C", "C sharp", "D", "D sharp", "E", "F", "F sharp", "G", "G sharp", "A", "A sharp", "B"]
FLAT_NAMES = ["C", "D flat", "D", "E flat", "E", "F", "G flat", "G", "A flat", "A", "B flat", "B"]

# Keys written with flats (the rest are written with sharps).
FLAT_KEYS = {"major": {5, 10, 3, 8, 1}, "minor": {2, 7, 0, 5, 10, 3}}

# How hard a key is struck, from softest: the name, and what the
# computer's keys play for it (1 to 127).
LEVELS = [("very soft", 30), ("soft", 56), ("medium", 90), ("loud", 108), ("very loud", 124)]
DEFAULT_LEVEL = 2
_LEVEL_EDGES = [43, 73, 100, 117]     # where one name ends and the next begins


def uses_flats(root, mode):
    """Whether a song in this key calls the black keys flats."""
    return root % 12 in FLAT_KEYS["minor" if mode == "minor" else "major"]


def pitch_name(pitch, flats=False):
    """'C', 'F sharp', 'B flat': the note without its octave."""
    return (FLAT_NAMES if flats else SHARP_NAMES)[int(pitch) % 12]


def note_name(pitch, flats=False):
    """'C 4', 'F sharp 3'. Middle C is C 4."""
    return f"{pitch_name(pitch, flats)} {int(pitch) // 12 - 1}"


_DRUM_NAMES = {note: name for note, name in drums.KIT.values()}
DRUM_NOTES = sorted(_DRUM_NAMES)


def drum_name(pitch):
    """'kick', 'snare', ...; None for a note the drum kit has nothing on."""
    return _DRUM_NAMES.get(int(pitch))


def level_of(velocity):
    """Which of LEVELS a velocity (1 to 127) is."""
    for i, edge in enumerate(_LEVEL_EDGES):
        if velocity < edge:
            return i
    return len(LEVELS) - 1


def loudness_words(velocity):
    """'soft', 'loud', ...: how hard the note is struck ('piano',
    'forte' with musicians' words)."""
    said = musical.struck(level_of(velocity))
    if said:
        return said
    return LEVELS[level_of(velocity)][0]


# ----- chords -----

# The notes of a chord above its root, in semitones, and its name. The
# fuller chords come first, so that they are found before a part of them.
_CHORDS = [
    ((0, 4, 7, 11), "major seventh"), ((0, 4, 7, 10), "seventh"), ((0, 3, 7, 10), "minor seventh"),
    ((0, 3, 6, 10), "half diminished"), ((0, 3, 6, 9), "diminished seventh"),
    ((0, 3, 7, 11), "minor, major seventh"), ((0, 4, 7, 9), "sixth"), ((0, 3, 7, 9), "minor sixth"),
    ((0, 4, 7), "major"), ((0, 3, 7), "minor"), ((0, 3, 6), "diminished"), ((0, 4, 8), "augmented"),
    ((0, 5, 7), "suspended fourth"), ((0, 2, 7), "suspended second"),
]


def chord_name(pitches, flats=False):
    """'C major', 'A minor seventh', ... for three or more different
    notes that make a chord it knows; None otherwise. The lowest note
    decides between chords with the same notes (C sixth, A minor seventh)."""
    classes = sorted({int(p) % 12 for p in pitches})
    if len(classes) < 3:
        return None
    lowest = min(int(p) for p in pitches) % 12
    found = None
    for shape, name in _CHORDS:
        if len(shape) != len(classes):
            continue
        for root in classes:
            if sorted((root + step) % 12 for step in shape) == classes:
                if root == lowest:
                    return f"{pitch_name(root, flats)} {name}"
                if found is None:
                    found = f"{pitch_name(root, flats)} {name}"
    return found


def played_words(pitches, flats=False, drum_track=False, pad_names=None):
    """What to say for the notes held now: one note's name, a chord's
    name, or the names of the notes."""
    pitches = sorted({int(p) for p in pitches})
    if not pitches:
        return ""
    if drum_track:
        return ", ".join((pad_names or {}).get(p) or drum_name(p) or note_name(p, flats) for p in pitches[:4])
    if len(pitches) == 1:
        return note_name(pitches[0], flats)
    chord = musical.chord(pitches, flats) if musical.symbols() else chord_name(pitches, flats)
    if chord:
        return chord
    return ", ".join(note_name(p, flats) for p in pitches[:5])


# ----- lengths and places -----

_LENGTHS = [
    (0.25, "a sixteenth note"), (1 / 3, "an eighth note of a triplet"), (0.5, "an eighth note"),
    (2 / 3, "a quarter note of a triplet"), (0.75, "a dotted eighth note"), (1.0, "a quarter note"),
    (1.5, "a dotted quarter note"), (2.0, "a half note"), (3.0, "a dotted half note"), (4.0, "a whole note"),
]


def _number(n):
    return f"{n:g}"


_PARTS_OF_A_BEAT = {0: "", 1: " and a quarter", 2: " and a half", 3: " and three quarters"}


def length_words(beats):
    """'a quarter note', 'a dotted half note', '2 bars', 'about an eighth
    note': a length the way it is written, as near as it comes."""
    if musical.on():
        value = musical.note_value(beats)   # 'quarter note', 'triplet eighth note'
        if value:
            return value
        with musical.producer_for_now():
            said = length_words(beats)      # as it is always said, without its "a"
        for article in ("a ", "an "):
            if said.startswith(article):
                return said[len(article):]
        return said
    if beats <= 0.19:
        return "very short"
    value, name = min(_LENGTHS, key=lambda v: abs(v[0] - beats) / v[0])
    if abs(value - beats) / value < 0.03:
        return name
    if beats > 4.4:
        bars = beats / meter.bar_length(meter.current().changes[0][1]) if len(meter.current().changes) == 1 \
            else beats / BEATS_PER_BAR
        if abs(bars - round(bars)) < 0.06:
            return f"{round(bars)} bars"
        return f"{_number(round(beats * 2) / 2)} beats"
    sixteenths = round(beats / SIXTEENTH)
    if abs(beats - sixteenths * SIXTEENTH) < 0.01:
        # On the sixteenth note, but not a length with a name: in beats.
        whole, part = divmod(sixteenths, 4)
        return f"{whole}{_PARTS_OF_A_BEAT[part]} beats"
    # As it was played: the nearest length with a name (a triplet's only
    # when it really is one, which was looked for above).
    value, name = min((v for v in _LENGTHS if "triplet" not in v[1]), key=lambda v: abs(v[0] - beats) / v[0])
    return name if abs(value - beats) / value < 0.13 else f"about {name}"


# The parts of a counted beat in other times (meter.subdivision): two
# (a sixteenth of an eighth-note beat, as in seven-eight).
_PARTS_OF_2 = {0: "", 1: " and a half"}


def place_words(beat, capital=False, m=None):
    """'bar 2 beat 3', 'bar 2 beat 3 and a half', 'a little after bar 2
    beat 3': a place to the nearest sixteenth note, and which side of it
    when it is not on it. With musicians' words, as counted: 'measure 2,
    the and of beat 3'. In six-eight a beat is a dotted quarter: 'bar 2
    beat 1, second eighth'."""
    from . import ticks
    if ticks.bbt_on():
        return ticks.bbt_words(beat, m)       # '2, 3, 240' (ticks.py)
    if musical.on():
        return musical.note_place(beat, capital, m)
    bar, pulse, part, subs, off = musical.counted_place(beat, m)
    m = m or meter.current()
    sig = m.sig_at_bar(bar)
    if subs == 1 or part == 0:
        tail = ""
    elif subs == 2:
        tail = _PARTS_OF_2.get(part, "")
    elif subs == 3:
        unit = meter.unit_name(sig).replace(" note", "")
        tail = f", {'second' if part == 1 else 'third'} {unit}"
    elif subs == 4:
        tail = _PARTS_OF_A_BEAT.get(part, "")
    else:
        unit = meter.unit_name(sig).replace(" note", "")
        tail = f", {meter._ordinal(part + 1)} {unit}"
    words = f"bar {bar} beat {pulse}{tail}"
    if off > 0.04:
        words = "a little after " + words
    elif off < -0.04:
        words = "a little before " + words
    return words[0].upper() + words[1:] if capital else words


def describe(note, part_start=0.0, flats=False, drum_track=False, pad_names=None):
    """A note as a line of the Notes list: 'C 4, bar 1 beat 2, a quarter
    note, loud'. On a drum track: 'snare, bar 1 beat 2, loud'."""
    where = place_words(part_start + note["beat"])
    loud = loudness_words(note.get("velocity", 100))
    if drum_track:
        name = (pad_names or {}).get(note["pitch"]) or drum_name(note["pitch"]) or note_name(note["pitch"], flats)
        return f"{name}, {where}, {loud}"
    if musical.on():
        # 'C sharp 4, quarter note, measure 3, beat 2, forte': the note as written first.
        said = f"{note_name(note['pitch'], flats)}, {length_words(note['length'])}, {where}"
        push = musical.pushed(part_start + note["beat"], note["length"])     # jazz: 'pushed into bar 5'
        return f"{said}, {push}, {loud}" if push else f"{said}, {loud}"
    return f"{note_name(note['pitch'], flats)}, {where}, {length_words(note['length'])}, {loud}"


# ----- the computer's keys as a piano -----

# The middle row of letters is the white keys from C, the row above it the
# black keys between them: semitones above the C of the octave chosen.
PIANO_KEYS = {
    "a": 0, "w": 1, "s": 2, "e": 3, "d": 4, "f": 5, "t": 6, "g": 7, "y": 8, "h": 9, "u": 10, "j": 11,
    "k": 12, "o": 13, "l": 14, "p": 15, "semicolon": 16, "apostrophe": 17,
}

# On a drum track the middle row hits the drums, the most used first.
DRUM_KEYS = {
    "a": 36, "s": 38, "d": 42, "f": 46, "g": 39, "h": 45, "j": 48, "k": 49, "l": 51, "semicolon": 37,
    "apostrophe": 70,
}


def key_pitch(key, octave, drum_track=False, start=0):
    """The note a key of the computer plays (key: its lower-case name);
    None for a key that plays nothing. start: how many half steps above
    the C of the octave the A key is (C and V in Play notes move it); the
    other keys keep their places from it, as a piano's do from C."""
    if drum_track:
        return DRUM_KEYS.get(key)
    step = PIANO_KEYS.get(key)
    if step is None:
        return None
    pitch = 12 * (octave + 1) + start + step
    return pitch if 0 <= pitch <= 127 else None


WHITE_STEPS = (0, 2, 4, 5, 7, 9, 11)     # C D E F G A B: the steps C and V go by
KEYS_LOWEST, KEYS_HIGHEST = 0, 7          # the octaves the A key can be in


def keys_moved(octave, start, up, half=False):
    """C and V in Play notes: where the A key goes next, by note name (C,
    D, E, F, G, A, B, C an octave up; from C sharp, V goes to D), or by a
    half step. Returns (octave, start), or None when the keys go no
    further that way."""
    a_key = 12 * (octave + 1) + start
    step = 1 if up else -1
    a_key += step
    if not half:
        while a_key % 12 not in WHITE_STEPS:
            a_key += step
    new_octave, new_start = divmod(a_key, 12)
    new_octave -= 1
    if not KEYS_LOWEST <= new_octave <= KEYS_HIGHEST:
        return None
    return new_octave, new_start


def keys_words(octave, drum_track=False, start=0, flats=False):
    """What is said when the computer's keys become a piano."""
    if drum_track:
        return ("Play notes on. The middle row of letters hits the drums: A kick, S snare, D closed hi-hat, "
                "F open hi-hat, G clap, H and J toms, K crash, L ride. Comma and period: softer and louder. "
                "N or Escape leaves.")
    if start:
        where = (f"Play notes on. The A key is {note_name(12 * (octave + 1) + start, flats)}, and the keys go "
                 f"up from it as a piano's do from C: the middle row of letters, A to K, as the white keys, "
                 "W, E, T, Y and U as the black keys. ")
    else:
        where = (f"Play notes on. The middle row of letters, A to K, is the white keys from C {octave}; "
                 "W, E, T, Y and U are the black keys. ")
    return (where + "Z and X: an octave down and up. "
            "C and V: the keys down and up to the next note, C, D, E; with Shift, a half step. "
            "Comma and period: softer and louder. N or Escape leaves.")
