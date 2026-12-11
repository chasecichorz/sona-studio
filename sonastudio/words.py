"""Word modes: Sona Studio in the words of a studio, a school band or
orchestra, or a jazz band. Three choices (F10, the Song menu, Words):

    producer     bars, tracks, decibels: what Sona Studio always said.
                 The default; with it, everything here gives back exactly
                 what Sona Studio always said.
    classical    measures, parts, dynamics, Italian tempo markings (the
                 "musicians' words" of December 10, 2026).
    jazz         bars and beats as counted, parts and takes, plain levels,
                 jazz tempo words, keys and chord symbols, choruses.

The choice is kept in XDG_CONFIG_HOME/sona-studio/words.json as
{"words": "jazz"}, not in the song. The first version kept
{"musicians_words": true}; that is read as classical, false as producer.

Classical words:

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

Jazz words:

    bar          stays bar: "Bar 9, beat 3"
    track        part ("Deleted the part Bass")
    part         take (what is recorded or written as notes: "Take 1")
    timing       time ("tighten the time")
    muted        laying out; "plays again" is "comes back in"
    tempo        the number and a jazz tempo word: "120 beats a minute,
                 medium tempo" (JAZZ_TEMPOS). No feel (swing, straight
                 eighths) is claimed: Sona Studio has no swing setting.
    key          "in F", "in B flat minor"
    volume       levels: "medium", "a little over medium loud"
                 (JAZZ_LEVELS), "up a step", "down a step"
    too loud     "the band is too loud at bar 9 and will distort"
    notes        "C sharp 4, quarter note, bar 3, the and of two"; "on
                 the one"; a note from the and of four over the bar line
                 is "pushed into bar 4"
    chords       chord symbols as a jazz player reads them: "D minor 7",
                 "G 7", "C major 7 over E", "F 7 sharp 9" (jazz_chord)
    sections     the examples offered are the jazz form: head, A section,
                 bridge, solos, out chorus
    the loop     going round the whole song is going round the form, and
                 each time round is a chorus: "Chorus 2"

Loops keep their name (that is what the files are), and the windows of
plugins (their settings, looking for plugins, Windows plugins) stay as
they are in every mode: their words are the plugins' own.

Everything is a plain function, so the tests can try it without a window
(checks/studio-words-test.py).
"""

import json
import os
import re

from . import meter as meters

BEATS_PER_BAR = 4       # in four-four; a song's own bars follow its time signatures (meter.py)

PRODUCER, CLASSICAL, JAZZ = "producer", "classical", "jazz"
MODES = (PRODUCER, CLASSICAL, JAZZ)

_mode = PRODUCER


# ----- the choice -----

def mode():
    """Which words are used: PRODUCER, CLASSICAL or JAZZ."""
    return _mode


def set_mode(value):
    global _mode
    _mode = value if value in MODES else PRODUCER


def on():
    """Whether the words differ from the producer's (classical or jazz)."""
    return _mode != PRODUCER


def classical():
    return _mode == CLASSICAL


def jazz():
    return _mode == JAZZ


def set_on(value):
    """The first version's switch: on is classical, off is producer."""
    set_mode(CLASSICAL if value else PRODUCER)


def choice_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "words.json")


def load(path=None):
    """Reads the kept choice (producer when there is none) and uses it.
    Returns whether the words differ from the producer's. The first
    version's {"musicians_words": true} is classical."""
    try:
        with open(path or choice_path(), encoding="utf-8") as f:
            got = json.load(f)
        chosen = got.get("words")
        if chosen not in MODES:
            chosen = CLASSICAL if got.get("musicians_words") is True else PRODUCER
    except (OSError, ValueError, AttributeError):
        chosen = PRODUCER
    set_mode(chosen)
    return on()


def save(path=None):
    path = path or choice_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"words": _mode}, f)
    except OSError:
        pass


# The lines of F10, Words. Their words are never changed by a mode.
MENU_LABELS = {PRODUCER: "Producer words (bars, decibels, tracks)",
               CLASSICAL: "Classical words (measures, forte, Allegro)",
               JAZZ: "Jazz words (bars, choruses, D minor 7)"}


def switched_words():
    """What is said when the choice changes: which words are used now."""
    if _mode == CLASSICAL:
        return ("Classical words: measures instead of bars, parts instead of tracks, dynamics like mezzo "
                "forte instead of decibels, and tempo markings like Allegro. F10, Words, changes it.")
    if _mode == JAZZ:
        return ("Jazz words: bars and beats as counted, like the and of three; parts and takes; levels like "
                "medium loud instead of decibels; tempos like medium or up-tempo; keys like in F; chords "
                "like D minor 7; and choruses when the loop goes round the whole song. F10, Words, changes it.")
    return "Producer words: bars, tracks and decibels. F10, Words, changes it."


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


# Jazz words, in one pass too: a track that became a part is not made a
# take. "muted" stays after "not" (a microphone that is "not muted").
_JAZZ_WORDS = {"track": "part", "tracks": "parts", "part": "take", "parts": "takes", "timing": "time",
               "tidy": "tighten", "tidied": "tightened", "muted": "laying out"}
_JAZZ_RE = re.compile(r"\b(" + "|".join(sorted(_JAZZ_WORDS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
_JAZZ_PHRASES = [("is tidy already", "is tight already"), ("M mutes it", "M lays it out"),
                 ("plays again", "comes back in"), ("is muted", "is laying out"), (", muted", ", laying out"),
                 (" muted.", " is laying out.")]


def text(words, names=()):
    """Any text Sona Studio shows or says, in the words chosen (classical
    or jazz; as it is with producer words). names: names of songs, tracks,
    loops and sections, which stay as they are ("Bar band" is not
    "Measure band")."""
    if _mode == PRODUCER or not words:
        return words
    table, regex, phrases = ((_JAZZ_WORDS, _JAZZ_RE, _JAZZ_PHRASES) if _mode == JAZZ
                             else (_WORDS, _WORD_RE, _PHRASES))
    keep = sorted({n for n in names if n and regex.search(n) and not _MADE_NAME.match(n)},
                  key=len, reverse=True)
    held = []
    for n in keep:
        if n in words:
            held.append(n)
            words = words.replace(n, f"\x00{len(held) - 1}\x00")
    for old, new in phrases:
        words = words.replace(old, new)

    def swap(m):
        found = m.group(0)
        if found.lower() == "muted" and m.string[max(0, m.start() - 4):m.start()].lower() == "not ":
            return found
        return _same_case(table[found.lower()], found)

    words = regex.sub(swap, words)
    for i, n in enumerate(held):
        words = words.replace(f"\x00{i}\x00", n)
    return words


# ----- places -----

def bar_of(beat, m=None):
    return (m or meters.current()).bar_of(beat)


def _bar_word():
    return "bar" if _mode == JAZZ else "measure"


def place(beat, capital=True, m=None):
    """'Measure 9', or 'Measure 9, beat 3' when not on the first beat
    (jazz: 'Bar 9, beat 3'). The beat is the one counted in the bar's time
    signature (meter.py)."""
    m = m or meters.current()
    bar, pulse, _part, _subs, _off = m.locate(beat)
    within = beat - m.bar_start(bar)
    words = f"{_bar_word()} {bar}" if within < 0.001 else f"{_bar_word()} {bar}, beat {pulse}"
    return words[0].upper() + words[1:] if capital else words


def span(start, end, m=None):
    """'measure 9' or 'measures 9 to 12' (jazz: 'bar 9', 'bars 9 to 12')."""
    first, last = bar_of(start, m), bar_of(end - 0.001, m)
    word = _bar_word()
    return f"{word} {first}" if first == last else f"{word}s {first} to {last}"


# The sixteenths of a beat, as they are counted: "1 e and a".
_COUNTED = {0: "beat {b}", 1: "the e of beat {b}", 2: "the and of beat {b}", 3: "the a of beat {b}"}

# A jazz player counts the same, with the beat as a word: "on the one",
# "beat two", "the and of three", "the e of four".
_BEAT_WORDS = dict(meters._NUMBERS)
_JAZZ_COUNTED = {0: "beat {b}", 1: "the e of {b}", 2: "the and of {b}", 3: "the a of {b}"}


def counted_place(beat, m=None):
    """A place to the nearest part of a counted beat (meter.py: a
    sixteenth note in four-four, an eighth in six-eight): (bar, beat,
    part, parts in a beat, how far it is from there in beats)."""
    m = m or meters.current()
    bar = m.bar_of(max(0.0, beat))
    sig = m.sig_at_bar(bar)
    start = m.bar_start(bar)
    grid = meters.subdivision(sig)
    nearest = start + max(0, round((beat - start) / grid)) * grid
    if nearest >= m.bar_start(bar + 1) - 1e-6:
        nearest = m.bar_start(bar + 1)
    got = m.locate(nearest)
    return got[0], got[1], got[2], got[3], beat - nearest


# The eighths of a dotted beat (six-eight), as counted: "1 and a".
_COUNTED_3 = {0: "beat {b}", 1: "the and of beat {b}", 2: "the a of beat {b}"}
_JAZZ_COUNTED_3 = {0: "beat {b}", 1: "the and of {b}", 2: "the a of {b}"}


def note_place(beat, capital=False, m=None):
    """A place to the nearest sixteenth note, as counted: 'measure 2,
    beat 3', 'measure 2, the and of beat 3', 'a little after measure 2,
    the e of beat 1'. Jazz: 'bar 2, on the one', 'bar 2, beat three',
    'bar 2, the and of three'. In other times, by their own count: six-
    eight is 'the and of beat 1', 'the a of beat 1'; seven-eight counts
    eighths, 'the and of beat 3' being the sixteenth after the third."""
    bar, pulse, part, subs, off = counted_place(beat, m)
    if subs == 3:
        own, jazz_own = _COUNTED_3, _JAZZ_COUNTED_3
    elif subs == 2:
        own, jazz_own = {0: _COUNTED[0], 1: _COUNTED[2]}, {0: _JAZZ_COUNTED[0], 1: _JAZZ_COUNTED[2]}
    else:
        own, jazz_own = _COUNTED, _JAZZ_COUNTED
    if _mode == JAZZ:
        beat_word = _BEAT_WORDS.get(pulse, str(pulse))
        counted = "on the one" if pulse == 1 and part == 0 else jazz_own[part].format(b=beat_word)
        words = f"bar {bar}, {counted}"
    else:
        words = f"measure {bar}, " + own[part].format(b=pulse)
    if off > 0.04:
        words = "a little after " + words
    elif off < -0.04:
        words = "a little before " + words
    return words[0].upper() + words[1:] if capital else words


def pushed(beat, length, m=None):
    """Jazz: a note that starts on the and of four (the last eighth of the
    bar, in any time) and goes on over the bar line is pushed (an
    anticipation of the next bar's one): 'pushed into bar 5'. '' for any
    other note, and with other words."""
    if _mode != JAZZ or length <= 0:
        return ""
    m = m or meters.current()
    nearest = round(beat / 0.25) * 0.25
    if abs(beat - nearest) > 0.04:
        return ""
    bar = m.bar_of(nearest)
    line = m.bar_start(bar + 1)          # the bar line it would be pushed over
    if abs(line - 0.5 - nearest) > 1e-6:
        return ""
    if beat + length <= line + 0.04:
        return ""
    return f"pushed into bar {bar + 1}"


def time_signature(beats=BEATS_PER_BAR, unit=4):
    """'four-four time': said, not written as 4/4, which a screen reader
    may read as a date or a fraction."""
    return f"{meters.name((beats, unit))} time"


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


# Jazz tempo words, by beats per minute (the lowest of each). Players
# differ; these are the usual ones, made to meet end to end:
#     ballad        below 80
#     medium slow   80 to 99
#     medium        100 to 149
#     medium up     150 to 179
#     up-tempo      180 to 239
#     burning       240 and faster (Sona Studio's fastest is 240)
# Only the tempo: Sona Studio has no swing or shuffle setting, so no feel
# ("medium swing", "straight eighths") is claimed.
JAZZ_TEMPOS = [(0, "ballad tempo"), (80, "medium-slow tempo"), (100, "medium tempo"),
               (150, "medium-up tempo"), (180, "up-tempo"), (240, "burning tempo")]


def jazz_tempo(bpm):
    found = JAZZ_TEMPOS[0][1]
    for lowest, name in JAZZ_TEMPOS:
        if bpm >= lowest:
            found = name
    return found


def tempo(bpm):
    """'120 beats a minute'; with classical words '120 beats per minute,
    Allegro'; with jazz words '120 beats a minute, medium tempo'."""
    if _mode == CLASSICAL:
        return f"{bpm} beats per minute, {tempo_marking(bpm)}"
    if _mode == JAZZ:
        return f"{bpm} beats a minute, {jazz_tempo(bpm)}"
    return f"{bpm} beats a minute"


def key(name):
    """A key as it is said with the words chosen: 'F major' is 'in F' and
    'B flat minor' is 'in B flat minor' with jazz words; as it is with
    the others."""
    if _mode != JAZZ:
        return name
    if name.endswith(" major"):
        name = name[:-len(" major")]
    return f"in {name}"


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


# Jazz levels: plain words, at the same places as the dynamics, normal
# being medium (as mezzo forte is). Four presses go from one to the next.
JAZZ_LEVELS = [(-16, "a whisper"), (-12, "very soft"), (-8, "soft"), (-4, "medium soft"), (0, "medium"),
               (4, "medium loud"), (8, "loud"), (12, "shouting")]


def dynamics(db):
    """A volume as dynamics: 'mezzo forte', 'a little over piano',
    'between piano and mezzo piano', 'a little under forte'. With jazz
    words as levels: 'medium', 'a little over soft', 'between medium and
    medium loud'."""
    table = [(d, "", n) for d, n in JAZZ_LEVELS] if _mode == JAZZ else DYNAMICS
    db = int(db)
    if db > table[-1][0]:
        return f"louder than {table[-1][2]}"
    if db < table[0][0]:
        return "nearly silent" if db <= NEARLY_SILENT else f"softer than {table[0][2]}"
    for (low, _s, low_name), (high, _t, high_name) in zip(table, table[1:] + [table[-1]]):
        if db == low:
            return low_name
        if low < db < high:
            off = db - low
            if off * 4 < DYNAMICS_STEP * 2:
                return f"a little over {low_name}"
            if off * 4 > DYNAMICS_STEP * 2:
                return f"a little under {high_name}"
            return f"between {low_name} and {high_name}"
    return table[-1][2]


def on_marking(db):
    return any(int(db) == d for d, _s, _n in DYNAMICS)


def change(name, old, new):
    """What is said when a volume changed: 'Drum kit: louder, now forte.'
    'The whole song: softer, a little under mezzo forte.'"""
    if _mode == JAZZ:
        # 'Bass: up a step, now medium loud.' A step is one press.
        way = "up a step" if new > old else "down a step"
        if abs(new - old) != 1:
            way = "up" if new > old else "down"
    else:
        way = "louder" if new > old else "softer"
    level = dynamics(new)
    return f"{name}: {way}, {'now ' if on_marking(new) else ''}{level}."


# How hard a note is struck (notes.LEVELS, softest first), as dynamics.
STRUCK = ["pianissimo", "piano", "mezzo forte", "forte", "fortissimo"]


def struck(level):
    """How hard a note is struck, with the words chosen: classical words
    say it as dynamics; None means as Sona Studio always says it (jazz
    keeps the plain 'soft', 'medium', 'loud')."""
    return STRUCK[level] if _mode == CLASSICAL else None


def too_loud(bar, over, told, once):
    """The warning while playing, in the words chosen (classical or
    jazz): how far to turn down in presses (each is a decibel), not in
    decibels. told: said already for this; once: said before in this
    window, so the keys are not said again."""
    steps = f"about {over} step{'s' if over != 1 else ''}"
    if _mode == JAZZ:
        if told:
            return f"Still too loud at bar {bar}: bring it down {steps} more."
        if once:
            return f"The band is too loud at bar {bar} and will distort. Bring it down {steps}."
        return (f"The band is too loud at bar {bar} and will distort. Bring it down {steps}: "
                f"Control+Shift+Down brings the whole song down; Control+Down in Song, one part.")
    if told:
        return f"Still too loud at measure {bar}: turn it down {steps} more."
    if once:
        return f"The music is too loud at measure {bar} and will distort. Turn it down {steps}."
    return (f"The music is too loud at measure {bar} and will distort. Turn it "
            f"down {steps}: Control+Shift+Down softens the whole song; Control+Down in "
            f"Song, one part.")


def export_too_loud():
    """Added when an exported sound file distorts, in the words chosen."""
    if _mode == JAZZ:
        return (" Careful: the band is too loud in places, and the sound file distorts there. "
                "Bring the whole song down with Control+Shift+Down, then export it again.")
    return (" Careful: the music is too loud in places, and the sound file distorts there. "
            "Turn the whole song down with Control+Shift+Down, then export it again.")


# ----- form (jazz) -----

def section_examples():
    """The examples given when a section is named."""
    if _mode == JAZZ:
        return "Intro, Head, A section, Bridge, Solos, Out chorus or Tag"
    return "Verse or Chorus"


def whole_song_loop():
    """How the loop round the whole song is called."""
    return "the whole form" if _mode == JAZZ else "the whole song"


def chorus(number):
    """Said when the loop round the whole form starts again (jazz)."""
    return f"Chorus {number}."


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


# ----- chord symbols (jazz) -----

# Chord symbols as a jazz player reads them aloud. Each is (the notes it
# must have, the notes it may have, its name), in semitones above the
# root. The fifth (7) may be left out of seventh chords and beyond, as it
# is in most jazz voicings; the ninth (2) of an eleventh or thirteenth
# chord too. A three-note shell (root, third, seventh) is a seventh
# chord. Chords that need their fifth to be told apart from a triad
# (sixths, sus) must have it.
_JAZZ_CHORDS = [
    # triads
    ({0, 4, 7}, set(), "major"), ({0, 3, 7}, set(), "minor"), ({0, 3, 6}, set(), "diminished"),
    ({0, 4, 8}, set(), "augmented"), ({0, 5, 7}, set(), "sus 4"), ({0, 2, 7}, set(), "sus 2"),
    # sevenths and sixths
    ({0, 4, 11}, {7}, "major 7"), ({0, 4, 10}, {7}, "7"), ({0, 3, 10}, {7}, "minor 7"),
    ({0, 3, 6, 10}, set(), "half-diminished"), ({0, 3, 6, 9}, set(), "diminished 7"),
    ({0, 3, 11}, {7}, "minor major 7"), ({0, 4, 7, 9}, set(), "6"), ({0, 3, 7, 9}, set(), "minor 6"),
    ({0, 5, 7, 10}, set(), "7 sus 4"), ({0, 4, 8, 10}, {2}, "7 sharp 5"), ({0, 4, 8, 11}, set(), "major 7 sharp 5"),
    ({0, 4, 6, 10}, set(), "7 flat 5"),
    # added notes and extensions
    ({0, 4, 7, 2}, set(), "add 9"), ({0, 3, 7, 2}, set(), "minor add 9"),
    ({0, 4, 9, 2}, {7}, "6 9"), ({0, 3, 9, 2}, {7}, "minor 6 9"),
    ({0, 4, 11, 2}, {7}, "major 9"), ({0, 4, 10, 2}, {7}, "9"), ({0, 3, 10, 2}, {7}, "minor 9"),
    ({0, 5, 10, 2}, {7}, "9 sus 4"),
    ({0, 4, 10, 1}, {7}, "7 flat 9"), ({0, 4, 10, 3}, {7}, "7 sharp 9"),
    ({0, 4, 7, 10, 6}, {2}, "7 sharp 11"), ({0, 4, 11, 6}, {7, 2}, "major 7 sharp 11"),
    ({0, 4, 10, 9}, {7, 2}, "13"), ({0, 4, 10, 9, 1}, {7}, "13 flat 9"), ({0, 4, 7, 10, 8}, {2}, "7 flat 13"),
    ({0, 3, 10, 5}, {7, 2}, "minor 11"), ({0, 4, 11, 9}, {7, 2}, "major 13"),
    ({0, 4, 10, 1, 3}, {7}, "7 flat 9 sharp 9"),
]


def _pitch_class_name(pc, flats):
    return (FLAT_NAMES if flats else SHARP_NAMES)[pc % 12]


def jazz_chord(pitches, flats=False):
    """The chord symbol of three or more different notes sounding
    together, as a jazz player says it: 'D minor 7', 'G 7', 'C major 7',
    'C 6', 'F 7 sharp 9', 'B half-diminished', 'C major 7 over E'. None
    when it is not sure (then say the notes by name).

    The lowest note is the root when it can be; when the notes only make
    a chord on another root, the lowest note is said as the bass: 'over
    E'."""
    pitches = [int(p) for p in pitches]
    classes = {p % 12 for p in pitches}
    if len(classes) < 3 or len(classes) > 6:
        return None
    bass = min(pitches) % 12
    roots = [bass] + sorted(classes - {bass})
    for root in roots:
        rel = {(c - root) % 12 for c in classes}
        for must, may, name in _JAZZ_CHORDS:
            if must <= rel <= must | may:
                said = f"{_pitch_class_name(root, flats)} {name}"
                if root != bass:
                    said += f" over {_pitch_class_name(bass, flats)}"
                return said
    return None
