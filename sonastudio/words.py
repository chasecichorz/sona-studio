"""Word modes: Sona Studio in the words of a studio, a school band or
orchestra, a jazz band, or a pop, rock or country band. The choices (F10,
the Song menu, Words):

    automatic    each song uses the words of its own style (see "Automatic"
                 below). The choice of everyone who never chose.

    producer     bars, tracks, decibels: what Sona Studio always said.
                 The default; with it, everything here gives back exactly
                 what Sona Studio always said.
    classical    measures, parts, dynamics, Italian tempo markings (the
                 "musicians' words" of December 10, 2026).
    jazz         bars and beats as counted, parts and takes, plain levels,
                 jazz tempo words, keys and chord symbols, choruses.
    band         bars, parts and takes, verse and chorus, plain levels
                 (quiet to very loud), slow to fast, keys and plain chord
                 names ("G", "E minor", "D 7").

The choice is kept in XDG_CONFIG_HOME/sona-studio/words.json as
{"words": "jazz"} (or "automatic"). The first version kept
{"musicians_words": true}; that is read as classical, false as producer:
both were the person's choice, and stay fixed. Nothing kept, or a damaged
file, is automatic.

Automatic: a song has a word family of its own (Song.words, kept in the
song file as {"words": {"family": "jazz", "from": "loops"}}). It comes
from the genre of "New song from a genre" (GENRE_FAMILIES), else from the
first loops and grooves added to the song (STYLE_FAMILIES for the
library's styles, the genre for a groove; decide()): one loop of one
style decides at once, two decide when most of them agree, the third
always decides (the tempo breaks a tie). Then it stays, whatever comes
later, until the person changes it (F10, Words, This song's words). A song
with no family yet, and an old song whose loops tell nothing, uses
producer words. A fixed choice always wins over the song's.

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

Band words:

    bar          stays bar: "Bar 9, beat 3"
    track        part; part (recorded or written) is take ("Take 2")
    tidy         "tighten up the timing"
    muted        sitting out; "plays again" is "comes back in"
    tempo        "120 beats a minute, upbeat" (BAND_TEMPOS)
    key          "in G", "in E minor"
    volume       levels: "medium", "a little over loud" (BAND_LEVELS),
                 "turned up", "turned down"
    too loud     "the mix is too loud at bar 9 and will distort"
    chords       plain names: "G", "E minor", "D 7", "C add 9", "G over B"
                 (band_chord)
    sections     the examples offered are a band's: intro, verse,
                 pre-chorus, chorus, bridge, solo, breakdown, outro

Loops keep their name (that is what the files are), and the windows of
plugins (their settings, looking for plugins, Windows plugins) stay as
they are in every mode: their words are the plugins' own.

Everything is a plain function, so the tests can try it without a window
(checks/studio-words-test.py).
"""

import contextlib
import json
import os
import re

from . import meter as meters

BEATS_PER_BAR = 4       # in four-four; a song's own bars follow its time signatures (meter.py)

PRODUCER, CLASSICAL, JAZZ, BAND = "producer", "classical", "jazz", "band"
MODES = (PRODUCER, CLASSICAL, JAZZ, BAND)
AUTOMATIC = "automatic"
CHOICES = (AUTOMATIC,) + MODES

_mode = PRODUCER        # the words used now
_choice = PRODUCER      # the person's choice; load() makes it automatic when they never chose
_song_family = None     # the song's own words (automatic), None when it has none yet


# ----- the choice -----

def mode():
    """Which words are used now: PRODUCER, CLASSICAL, JAZZ or BAND (with
    automatic, the song's)."""
    return _mode


def choice():
    """What the person chose: AUTOMATIC or one of MODES."""
    return _choice


def automatic():
    return _choice == AUTOMATIC


def set_mode(value):
    """A fixed choice: these words, whatever the song is."""
    global _mode, _choice
    _mode = value if value in MODES else PRODUCER
    _choice = _mode


def choose(value):
    """The person's choice, from F10, Words: AUTOMATIC or one of MODES."""
    global _mode, _choice
    if value == AUTOMATIC:
        _choice = AUTOMATIC
        _mode = _song_family or PRODUCER
    else:
        set_mode(value)


def follow(family):
    """The song now open has these words of its own (None: none yet).
    With automatic they are used; returns whether the words used changed."""
    global _mode, _song_family
    _song_family = family if family in MODES else None
    if _choice != AUTOMATIC:
        return False
    new = _song_family or PRODUCER
    changed = new != _mode
    _mode = new
    return changed


@contextlib.contextmanager
def using(family):
    """With automatic: the words of a song that is not open yet (a new
    song from a genre says itself in its own words). Nothing changes with
    a fixed choice."""
    global _mode
    was = _mode
    if _choice == AUTOMATIC and family in MODES:
        _mode = family
    try:
        yield
    finally:
        _mode = was


@contextlib.contextmanager
def producer_for_now():
    """Producer words for a moment (as Sona Studio always said it), the
    choice left as it is."""
    global _mode
    was = _mode
    _mode = PRODUCER
    try:
        yield
    finally:
        _mode = was


def on():
    """Whether the words differ from the producer's."""
    return _mode != PRODUCER


def classical():
    return _mode == CLASSICAL


def jazz():
    return _mode == JAZZ


def band():
    return _mode == BAND


def symbols():
    """Whether keys are said 'in F' and chords as symbols ('D 7'): jazz
    and band words."""
    return _mode in (JAZZ, BAND)


def set_on(value):
    """The first version's switch: on is classical, off is producer."""
    set_mode(CLASSICAL if value else PRODUCER)


def choice_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "words.json")


def load(path=None):
    """Reads the kept choice and uses it: automatic when there is none (or
    the file is damaged). Returns whether the words used now differ from
    the producer's. The first version's {"musicians_words": true} is
    classical, false producer: a choice the person made, kept fixed."""
    try:
        with open(path or choice_path(), encoding="utf-8") as f:
            got = json.load(f)
        chosen = got.get("words")
        if chosen not in CHOICES:
            old = got.get("musicians_words")
            chosen = CLASSICAL if old is True else PRODUCER if old is False else AUTOMATIC
    except (OSError, ValueError, AttributeError):
        chosen = AUTOMATIC
    choose(chosen)
    return on()


def save(path=None):
    path = path or choice_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"words": _choice}, f)
    except OSError:
        pass


# The lines of F10, Words. Their words are never changed by a mode.
MENU_LABELS = {AUTOMATIC: "Automatic, from the song",
               PRODUCER: "Producer words (bars, decibels, tracks)",
               CLASSICAL: "Classical words (measures, forte, Allegro)",
               JAZZ: "Jazz words (bars, choruses, D minor 7)",
               BAND: "Band words (bars, verse, chorus)"}

FAMILY_NAMES = {PRODUCER: "Producer", CLASSICAL: "Classical", JAZZ: "Jazz", BAND: "Band"}


def _about(m):
    if m == CLASSICAL:
        return ("Classical words: measures instead of bars, parts instead of tracks, dynamics like mezzo "
                "forte instead of decibels, and tempo markings like Allegro.")
    if m == JAZZ:
        return ("Jazz words: bars and beats as counted, like the and of three; parts and takes; levels like "
                "medium loud instead of decibels; tempos like medium or up-tempo; keys like in F; chords "
                "like D minor 7; and choruses when the loop goes round the whole song.")
    if m == BAND:
        return ("Band words: bars, parts and takes; verse, chorus and bridge; levels like medium or loud "
                "instead of decibels; tempos like mid-tempo or upbeat; keys like in G; chords like E minor "
                "or D 7.")
    return "Producer words: bars, tracks and decibels."


def switched_words():
    """What is said when the choice changes: which words are used now."""
    if _choice == AUTOMATIC:
        now = (f"This song uses {FAMILY_NAMES[_song_family].lower()} words." if _song_family
               else "This song has no style yet, so producer words until it has.")
        return ("Automatic words: each song uses the words of its style, from the genre it was started "
                f"from or the first loops you add. {now} View, Words, changes it.")
    return _about(_mode) + " View, Words, changes it."


def decided_words(family, source):
    """Said once, when a song's words are decided: 'Jazz words, from your
    loops.' source: "loops", "genre" or "song" (an old song's loops)."""
    whence = {"genre": "from the genre", "song": "from the song's loops"}.get(source, "from your loops")
    return f"{FAMILY_NAMES.get(family, 'Producer')} words, {whence}."


# ----- automatic: which words a song's style speaks -----

# The genres of "New song from a genre" (genres.py), by id.
GENRE_FAMILIES = {
    # electronic music and hip hop: the producer's words
    "hip-hop": PRODUCER, "trap": PRODUCER, "house": PRODUCER, "techno": PRODUCER, "dnb": PRODUCER,
    "ambient": PRODUCER,
    # orchestra and classical
    "orchestral": CLASSICAL, "chamber": CLASSICAL, "minuet": CLASSICAL,
    # jazz, and the music jazz players also play
    "jazz": JAZZ, "jazz-waltz": JAZZ, "big-band": JAZZ, "blues": JAZZ, "slow-blues": JAZZ, "funk": JAZZ,
    "soul": JAZZ, "soul-68": JAZZ, "gospel": JAZZ, "gospel-128": JAZZ,
    # bands: pop, rock, country, folk, Latin, reggae
    "pop": BAND, "rock": BAND, "metal": BAND, "country": BAND, "country-waltz": BAND, "bluegrass": BAND,
    "folk": BAND, "salsa": BAND, "bossa": BAND, "cumbia": BAND, "reggaeton": BAND, "reggae": BAND,
}

# The styles of the loop library (library.STYLES).
STYLE_FAMILIES = {
    "Electronic": PRODUCER, "House and techno": PRODUCER, "Bass music": PRODUCER, "Dance": PRODUCER,
    "Hip hop": PRODUCER, "Cinematic": CLASSICAL, "Live sounds": BAND, "World": BAND,
}


def family_of_genre(gid):
    """The words of a genre; producer for one it does not know."""
    return GENRE_FAMILIES.get(gid, PRODUCER)


def loop_vote(loop):
    """What a loop or groove added to a song tells of its style:
    {family: weight}, the weights adding up to 1; None when it tells
    nothing (Sona Studio's own loops, recordings, notes played in). A
    groove tells its genre; a library loop its styles, shared between
    them."""
    if not isinstance(loop, dict):
        return None
    gid = loop.get("_genre") or loop.get("genre")
    if gid in GENRE_FAMILIES:
        return {GENRE_FAMILIES[gid]: 1.0}
    found = [STYLE_FAMILIES[st] for st in loop.get("styles") or () if st in STYLE_FAMILIES]
    if not found:
        return None
    vote = {}
    for fam in found:
        vote[fam] = vote.get(fam, 0.0) + 1.0 / len(found)
    return vote


def tempo_hint(bpm, families):
    """The tempo as a weak hint, only to break a tie: of the families
    tied, the one whose genres' tempos hold this one, when only one does;
    else None."""
    if bpm is None:
        return None
    from . import genres          # here, as genres.py uses this module
    holding = []
    for fam in families:
        if any(lo <= bpm <= hi for g in genres.GENRES if GENRE_FAMILIES.get(g["id"]) == fam
               for lo, _usual, hi in [g["tempo"]]):
            holding.append(fam)
    return holding[0] if len(holding) == 1 else None


def decide(votes, bpm=None):
    """The words of a song from what its first additions told (votes, as
    loop_vote gives them, those that told nothing left out), or None when
    it is too early. One addition decides when it is one style; two when
    one style has most of them (more than half); the third always: the
    style with the most, a tie broken by the tempo, then by the first
    addition."""
    if not votes:
        return None
    total = {}
    for v in votes:
        for fam, w in v.items():
            total[fam] = total.get(fam, 0.0) + w
    best = max(total.values())
    leaders = [f for f in MODES if f in total and abs(total[f] - best) < 1e-9]
    n = len(votes)
    if n == 1:
        return leaders[0] if len(total) == 1 else None
    if n == 2:
        return leaders[0] if len(leaders) == 1 and best > 1.0 + 1e-9 else None
    if len(leaders) == 1:
        return leaders[0]
    hint = tempo_hint(bpm, leaders)
    if hint:
        return hint
    first = votes[0]
    for fam in sorted(leaders, key=lambda f: -first.get(f, 0.0)):
        if first.get(fam):
            return fam
    return leaders[0]


# ----- words in any text -----

# One pass, so that a track that became a part is not made a passage too.
_WORDS = {"bar": "measure", "bars": "measures", "track": "part", "tracks": "parts",
          "part": "passage", "parts": "passages", "clip": "passage", "clips": "passages",
          "timing": "rhythm"}
_WORD_RE = re.compile(r"\b(" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
_PHRASES = [("chord track", "chord chart"), ("Chord track", "Chord chart"), ("beats a minute", "beats per minute"),
            ("half steps", "semitones"), ("half step", "semitone")]

# (The chord track is a "chord chart" to musicians: chords.py.)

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
_JAZZ_PHRASES = [("chord track", "chord chart"), ("Chord track", "Chord chart"),
                 ("is tidy already", "is tight already"), ("M mutes it", "M lays it out"),
                 ("plays again", "comes back in"), ("is muted", "is laying out"), (", muted", ", laying out"),
                 (" muted.", " is laying out.")]


# Band words, in one pass too. "Tidy" is "tighten up" ("tighten up the
# timing"); a muted part is sitting out.
_BAND_WORDS = {"track": "part", "tracks": "parts", "part": "take", "parts": "takes",
               "tidy": "tighten up", "tidied": "tightened up", "muted": "sitting out"}
_BAND_RE = re.compile(r"\b(" + "|".join(sorted(_BAND_WORDS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
_BAND_PHRASES = [("chord track", "chord chart"), ("Chord track", "Chord chart"),
                 ("is tidy already", "is tight already"), ("M mutes it", "M sits it out"),
                 ("plays again", "comes back in"), ("is muted", "is sitting out"), (", muted", ", sitting out"),
                 (" muted.", " is sitting out.")]


def text(words, names=()):
    """Any text Sona Studio shows or says, in the words chosen (classical,
    jazz or band; as it is with producer words). names: names of songs, tracks,
    loops and sections, which stay as they are ("Bar band" is not
    "Measure band")."""
    if _mode == PRODUCER or not words:
        return words
    table, regex, phrases = ((_JAZZ_WORDS, _JAZZ_RE, _JAZZ_PHRASES) if _mode == JAZZ
                             else (_BAND_WORDS, _BAND_RE, _BAND_PHRASES) if _mode == BAND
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
    return "bar" if _mode in (JAZZ, BAND) else "measure"


def place(beat, capital=True, m=None):
    """'Measure 9', or 'Measure 9, beat 3' when not on the first beat
    (jazz and band: 'Bar 9, beat 3'). The beat is the one counted in the bar's time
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
    'bar 2, the and of three'. Band: 'bar 2, the and of beat 3'. In other times, by their own count: six-
    eight is 'the and of beat 1', 'the a of beat 1'; seven-eight counts
    eighths, 'the and of beat 3' being the sixteenth after the third."""
    bar, pulse, part, subs, off = counted_place(beat, m)
    if subs > 4:
        if _mode == JAZZ:
            beat_word = _BEAT_WORDS.get(pulse, str(pulse))
            counted = ("on the one" if pulse == 1 else f"beat {beat_word}") if part == 0 else f"beat {beat_word}, part {part + 1}"
            words = f"bar {bar}, {counted}"
        else:
            words = f"{_bar_word()} {bar}, beat {pulse}" + ("" if part == 0 else f", part {part + 1}")
    else:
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
            words = f"{_bar_word()} {bar}, " + own[part].format(b=pulse)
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


def time_signature(beats=BEATS_PER_BAR, unit=None, groups=None):
    """'four-four time' or 'seven-eight time as two plus two plus three':
    said, not written as 4/4, which a screen reader may read as a date or a
    fraction. Accepts either a Sig/tuple or (beats, unit[, groups])."""
    if isinstance(beats, (tuple, list)):
        return meters.time_words(beats)
    unit = 4 if unit is None else unit
    sig = meters.Sig(beats, unit, groups) if groups else (beats, unit)
    return meters.time_words(sig)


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


# Band tempo words, by beats per minute (the lowest of each):
#     slow        below 80
#     mid-tempo   80 to 109
#     upbeat      110 to 139
#     fast        140 and faster
BAND_TEMPOS = [(0, "slow"), (80, "mid-tempo"), (110, "upbeat"), (140, "fast")]


def band_tempo(bpm):
    found = BAND_TEMPOS[0][1]
    for lowest, name in BAND_TEMPOS:
        if bpm >= lowest:
            found = name
    return found


def tempo(bpm):
    """'120 beats a minute'; with classical words '120 beats per minute,
    Allegro'; with jazz words '120 beats a minute, medium tempo'; with
    band words '120 beats a minute, upbeat'. A tempo that is not a whole
    number is said with its decimals: '92.5 beats a minute'."""
    n, bpm = _number(bpm), _value(bpm)
    if _mode == CLASSICAL:
        return f"{n} beats per minute, {tempo_marking(bpm)}"
    if _mode == JAZZ:
        return f"{n} beats a minute, {jazz_tempo(bpm)}"
    if _mode == BAND:
        return f"{n} beats a minute, {band_tempo(bpm)}"
    return f"{n} beats a minute"


def _number(bpm):
    """A tempo as a word: 110, 92.5 (tempo.py)."""
    from . import tempo as tempos
    said = tempos.number(bpm)
    return said if said else bpm


def _value(bpm):
    try:
        return float(bpm)
    except (TypeError, ValueError):
        return 0.0


def tempo_change(before, bpm, over=None, first=None):
    """How a change of tempo is said (tempo.py), without its place:
    before: the tempo just before it; bpm: the one it goes to; over: how
    long a gradual change takes, in words ("4 bars", "6 beats"), None
    for one at once; first: the song's first tempo.

    producer   'speeding up to 128 beats a minute over 2 bars',
               'down to 90 beats a minute'
    classical  'ritardando to 80 beats per minute over 4 measures,
               Andante', 'accelerando ...', 'a tempo, 110 beats per
               minute, Moderato' (back to the song's tempo after another),
               'più mosso' (faster at once), 'meno mosso' (slower)
    jazz       'slowing down to 80 over 4 bars, ballad tempo', 'double
               time, 240 beats a minute', 'half time, ...', 'up to 140
               beats a minute, medium tempo'
    band       'slowing down to 80 over 4 bars, mid-tempo', 'up to 140
               beats a minute, fast'
    """
    before, value = _value(before), _value(bpm)
    n = _number(bpm)
    if abs(value - before) < 0.005:
        return f"staying at {tempo(bpm)}"
    faster = value > before
    if _mode == CLASSICAL:
        mark = tempo_marking(value)
        if over:
            return f"{'accelerando' if faster else 'ritardando'} to {n} beats per minute over {over}, {mark}"
        if first is not None and abs(value - _value(first)) < 0.005:
            return f"a tempo, {n} beats per minute, {mark}"
        return f"{'più mosso' if faster else 'meno mosso'}, {n} beats per minute, {mark}"
    if _mode in (JAZZ, BAND):
        word = jazz_tempo(value) if _mode == JAZZ else band_tempo(value)
        if over:
            return f"{'speeding up' if faster else 'slowing down'} to {n} over {over}, {word}"
        if _mode == JAZZ and abs(value - 2 * before) < 0.01:
            return f"double time, {n} beats a minute"
        if _mode == JAZZ and abs(2 * value - before) < 0.01:
            return f"half time, {n} beats a minute"
        return f"{'up' if faster else 'down'} to {n} beats a minute, {word}"
    if over:
        return f"{'speeding up' if faster else 'slowing down'} to {n} beats a minute over {over}"
    return f"{'up' if faster else 'down'} to {n} beats a minute"


def tempo_in_ramp(now, bpm, by_place):
    """The tempo in the middle of a gradual change: 'slowing down, now
    104.5 beats a minute, to 80 by bar 19'; classical 'ritardando, now
    104.5 beats per minute, to 80 by measure 19'."""
    faster = _value(bpm) > _value(now)
    n, to = _number(now), _number(bpm)
    if _mode == CLASSICAL:
        return f"{'accelerando' if faster else 'ritardando'}, now {n} beats per minute, to {to} by {by_place}"
    return f"{'speeding up' if faster else 'slowing down'}, now {n} beats a minute, to {to} by {by_place}"


def key(name):
    """A key as it is said with the words chosen: 'F major' is 'in F' and
    'B flat minor' is 'in B flat minor' with jazz and band words; as it
    is with the others."""
    if _mode not in (JAZZ, BAND):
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


# Band levels: plain words, at the same places, normal being medium.
BAND_LEVELS = [(-16, "barely there"), (-12, "very quiet"), (-8, "quiet"), (-4, "soft"), (0, "medium"),
               (4, "loud"), (8, "very loud"), (12, "full blast")]


def dynamics(db):
    """A volume as dynamics: 'mezzo forte', 'a little over piano',
    'between piano and mezzo piano', 'a little under forte'. With jazz
    words as levels: 'medium', 'a little over soft', 'between medium and
    medium loud'. With band words: 'medium', 'a little over loud'."""
    table = ([(d, "", n) for d, n in JAZZ_LEVELS] if _mode == JAZZ
             else [(d, "", n) for d, n in BAND_LEVELS] if _mode == BAND else DYNAMICS)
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
    elif _mode == BAND:
        way = "turned up" if new > old else "turned down"     # 'Bass: turned up, now loud.'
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
    if _mode == BAND:
        if told:
            return f"Still too loud at bar {bar}: turn it down {steps} more."
        if once:
            return f"The mix is too loud at bar {bar} and will distort. Turn it down {steps}."
        return (f"The mix is too loud at bar {bar} and will distort. Turn it down {steps}: "
                f"Control+Shift+Down turns the whole song down; Control+Down in Song, one part.")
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
    if _mode == BAND:
        return (" Careful: the mix is too loud in places, and the sound file distorts there. "
                "Turn the whole song down with Control+Shift+Down, then export it again.")
    return (" Careful: the music is too loud in places, and the sound file distorts there. "
            "Turn the whole song down with Control+Shift+Down, then export it again.")


# ----- form (jazz and band) -----

def section_examples():
    """The examples given when a section is named."""
    if _mode == JAZZ:
        return "Intro, Head, A section, Bridge, Solos, Out chorus or Tag"
    if _mode == BAND:
        return "Intro, Verse, Pre-chorus, Chorus, Bridge, Solo, Breakdown or Outro"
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


# Band words: the same chords, named plainly as a band reads a chart: a
# major triad is its letter ("G"), half-diminished is "minor 7 flat 5".
_BAND_NAMES = {"major": "", "half-diminished": "minor 7 flat 5"}


def band_chord(pitches, flats=False):
    """The chord of three or more different notes, as a band says it: 'G',
    'E minor', 'D 7', 'C add 9', 'G over B'. None when it is not sure."""
    said = jazz_chord(pitches, flats)
    if said is None:
        return None
    over = ""
    if " over " in said:
        said, over = said.split(" over ", 1)
        over = " over " + over
    root, _, name = said.partition(" ")
    if name.startswith(("sharp ", "flat ")):        # 'F sharp minor': the root is two words
        accidental, _, name = name.partition(" ")
        root = f"{root} {accidental}"
    name = _BAND_NAMES.get(name, name)
    return (f"{root} {name}" if name else root) + over


def chord(pitches, flats=False):
    """The chord with the words chosen: a symbol with jazz words, a plain
    name with band words; None with the others (they name it as Sona
    Studio always did)."""
    if _mode == JAZZ:
        return jazz_chord(pitches, flats)
    if _mode == BAND:
        return band_chord(pitches, flats)
    return None
