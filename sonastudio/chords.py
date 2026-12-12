"""The chord track: the song's chords, bar by bar, as a list. No window
here, so the tests try it all (checks/studio-chords-test.py);
ui_chords.py has the keys and the questions.

song.chords is a list of {"beat", "root", "quality"} in order of place,
with "bass" for a chord over another bass note ("G over B") and "flats"
when its name was written with a flat. Each chord lasts until the next
one; the last until the end of the song. A chord with root None is "no
chord" (N.C.): parts that follow the chords are left as they are there.
Roots and basses are pitch classes (0 is C), qualities those of
grooves.QUALITIES ("" major, "m" minor, "7", "maj7", "m7b5" ...).

Chords come three ways:
    typed       "C", "Am", "F7", "Bb maj7", "G/B", "F sharp minor 7",
                "V7" (a Roman numeral, in the song's key), "N.C."; several
                at once, one a bar ("C Am F G") or bars split by "|" or a
                comma ("C | Am | F G": F and G share bar 3)
    picked      from the chords of the song's key (key_chords)
    guessed     from the notes of the parts already there, bar by bar,
                with how sure the guess is (guess)

Tracks set to follow the chords (track["follow_chords"]) play their loops,
grooves and parts moved to fit each chord (fit_notes): the chord each bar
of the part was written over is worked out from its notes, and each note
goes to the same place in the chord track's chord (a root stays a root,
a third becomes the new chord's third, a passing note moves with the
root and stays in the song's scale), as near as it can to where it was.
The part itself is not changed: change the chords and it follows again.

The chord track plays nothing unless "Hear the chords" is on (song
.chords_heard): then a pad (or keys, song.chords_sound) plays them, while
the song plays in the window. It is not in an export: "Make a track from
the chords" writes them as a part on a track of their own for that.

Chords are said in the chosen words (words.py): producer "C major",
"G seventh"; classical "G dominant seventh", "C major, first inversion";
jazz "D minor 7", "C major 7 over E"; band "E minor", "D 7".
"""

import re

from . import grooves, meter as meters, scales
from . import notes as note_words
from . import words as musical

EPS = 1e-4
MOST = 999
SOUNDS = [("warm-pad", "Warm pad"), ("electric-piano", "Electric piano"), ("organ", "Organ")]

# ----- reading chord names -----

_ROOTS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_LETTER = re.compile(r"^([A-Ga-g])(#|♯|b(?![a-z])|♭|sharp|flat|-sharp|-flat)?\s*(.*)$")
_LETTER_WORDS = re.compile(r"^([A-Ga-g])\s+(sharp|flat)\b\s*(.*)$", re.IGNORECASE)

# Qualities as they are written, after tidy(): lower case, no spaces, no
# brackets, words made short.
_QUALITY_NAMES = {
    "": "", "maj": "", "major": "", "ma": "", "Δ": "maj7",
    "m": "m", "min": "m", "mi": "m", "minor": "m", "-": "m",
    "7": "7", "dom7": "7", "dom": "7", "seventh": "7", "dominant7": "7",
    "maj7": "maj7", "ma7": "maj7", "Δ7": "maj7", "major7": "maj7", "j7": "maj7",
    "m7": "m7", "min7": "m7", "mi7": "m7", "-7": "m7", "minor7": "m7",
    "m7b5": "m7b5", "min7b5": "m7b5", "-7b5": "m7b5", "ø": "m7b5", "ø7": "m7b5", "halfdiminished": "m7b5",
    "halfdim": "m7b5", "halfdiminished7": "m7b5", "minor7flat5": "m7b5", "m7flat5": "m7b5",
    "dim": "dim", "o": "dim", "°": "dim", "diminished": "dim",
    "dim7": "dim7", "o7": "dim7", "°7": "dim7", "diminished7": "dim7",
    "aug": "aug", "+": "aug", "augmented": "aug", "#5": "aug",
    "6": "6", "maj6": "6", "added6": "6", "add6": "6",
    "m6": "m6", "min6": "m6", "-6": "m6", "minor6": "m6",
    "9": "9", "dom9": "9", "m9": "m9", "min9": "m9", "-9": "m9", "minor9": "m9",
    "maj9": "maj9", "Δ9": "maj9", "major9": "maj9",
    "sus": "sus4", "sus4": "sus4", "suspended": "sus4", "suspended4": "sus4",
    "sus2": "sus2", "suspended2": "sus2",
    "5": "5", "power": "5", "powerchord": "5", "no3": "5",
    "add9": "add9", "add2": "add9", "added9": "add9",
    "mmaj7": "mmaj7", "minmaj7": "mmaj7", "m(maj7)": "mmaj7", "-maj7": "mmaj7", "minormajor7": "mmaj7",
    "mmaj": "mmaj7", "mΔ7": "mmaj7",
}
_WORDS = [("seventh", "7"), ("ninth", "9"), ("nine", "9"), ("sixth", "6"), ("six", "6"), ("seven", "7"),
          ("fourth", "4"), ("four", "4"), ("second", "2"), ("two", "2"), ("fifth", "5"), ("five", "5"),
          ("dominant", "dom"), ("with", ""), ("added", "add"), ("chord", "")]
_NO_CHORD = {"nc", "n.c.", "n.c", "none", "nochord", "no", "x"}


class ChordError(ValueError):
    pass


def _tidy(rest):
    """A quality as written, made comparable: 'maj 7' and 'Maj7' are
    'maj7'; 'M7' (a capital M) is major seven."""
    rest = rest.strip().replace("(", "").replace(")", "").replace("_", "")
    if rest.startswith("M") and not rest.lower().startswith(("maj", "min", "mi")):
        rest = "maj" + rest[1:]
    low = rest.lower().replace("half-diminished", "halfdiminished").replace("half diminished", "halfdiminished")
    for word, short in _WORDS:
        low = re.sub(rf"\b{word}\b", short, low)
    low = low.replace("flat", "b").replace("sharp", "#").replace(" ", "")
    return low


def _quality(rest):
    q = _QUALITY_NAMES.get(_tidy(rest))
    if q is None and _tidy(rest).startswith("maj") and _tidy(rest)[3:] in ("", "7", "9", "6"):
        q = {"": "", "7": "maj7", "9": "maj9", "6": "6"}[_tidy(rest)[3:]]
    return q


def _root(text):
    """(pitch class, written with a flat, the rest) of a chord name that
    begins with a letter, or None."""
    m = _LETTER_WORDS.match(text)
    if m:
        letter, acc, rest = m.groups()
        acc = acc.lower()
    else:
        m = _LETTER.match(text)
        if not m:
            return None
        letter, acc, rest = m.groups()
        acc = (acc or "").lstrip("-")
    pc = _ROOTS[letter.lower()]
    flat = acc in ("b", "♭", "flat")
    if acc in ("#", "♯", "sharp"):
        pc += 1
    elif flat:
        pc -= 1
    return pc % 12, flat, rest


def parse_one(text, song=None):
    """One chord by its name: a dict without "beat". ChordError with plain
    words if it is not one. A Roman numeral ("V7", "bVII", "ii") is in the
    song's key."""
    text = " ".join(str(text).split())
    if not text:
        raise ChordError("There is no chord name.")
    if text.lower().replace(" ", "") in _NO_CHORD or text.lower() in ("no chord", "n. c."):
        return {"root": None, "quality": ""}
    bass, flat_bass = None, False
    main = text
    over = re.split(r"\s*/\s*|\s+over\s+", text, maxsplit=1, flags=re.IGNORECASE)
    if len(over) == 2:
        main, below = over
        got = _root(below)
        if got is None or got[2].strip():
            raise ChordError(f"{below} is not a bass note. After the slash comes a note: G/B, C over E.")
        bass, flat_bass = got[0], got[1]
    got = _root(main)
    if got is not None:
        pc, flat, rest = got
        q = _quality(rest)
        if q is not None:
            chord = {"root": pc, "quality": q}
            if bass is not None and bass != pc:
                chord["bass"] = bass
            if flat or flat_bass:
                chord["flats"] = True
            return chord
    # A Roman numeral, in the song's key.
    try:
        step, quality = grooves.parse_chord(main)
    except ValueError:
        raise ChordError(f"{text} is not a chord Sona Studio knows. Write it like C, Am, F7, Bb maj7, G/B or V7, "
                         "or pick one from the chords of the key.") from None
    root = (song.root if song is not None else 0) + step
    chord = {"root": root % 12, "quality": quality}
    if bass is not None and bass != chord["root"]:
        chord["bass"] = bass
    return chord


def _one_bar(text, song):
    """The chords of one bar, written one after another: 'F G',
    'Bb maj7 C7'. The longest run of words that is one chord is taken
    each time, so 'Bb maj7' is one chord and 'C Am' two."""
    words = text.split()
    out, i = [], 0
    while i < len(words):
        for j in range(min(len(words), i + 5), i, -1):
            try:
                chord = parse_one(" ".join(words[i:j]), song)
            except ChordError:
                continue
            out.append(chord)
            i = j
            break
        else:
            parse_one(words[i], song)       # says why it is not one
            i += 1
    return out


def parse(text, song=None):
    """Typed chords: a list of bars, each a list of chords. 'C Am F G' is
    four bars; 'C | Am | F G' (or commas) three, with F and G sharing the
    last. ChordError with plain words when part of it is not a chord."""
    text = str(text or "").strip()
    if not text:
        raise ChordError("Nothing was typed. Type a chord name, like C, Am or G7.")
    if "|" in text or "," in text:
        bars = [_one_bar(part, song) for part in re.split(r"[|,]", text)]
        bars = [b for b in bars if b]
    else:
        bars = [[c] for c in _one_bar(text, song)]
    if not bars:
        raise ChordError("Nothing was typed. Type a chord name, like C, Am or G7.")
    return bars


# ----- saying them -----

_CLASSICAL = {
    "": " major", "m": " minor", "7": " dominant seventh", "maj7": " major seventh", "m7": " minor seventh",
    "m7b5": " half-diminished seventh", "dim": " diminished", "dim7": " diminished seventh", "aug": " augmented",
    "6": " major, added sixth", "m6": " minor, added sixth", "9": " dominant ninth", "m9": " minor ninth",
    "maj9": " major ninth", "sus4": " suspended fourth", "sus2": " suspended second", "5": " open fifth",
    "add9": " major, added ninth", "mmaj7": " minor, major seventh",
}
_INVERSIONS = {1: "first inversion", 2: "second inversion", 3: "third inversion"}


def key_flats(song):
    return note_words.uses_flats(song.root, song.mode) if song is not None else False


def name(chord, song=None, flats=None):
    """A chord in the words chosen: 'C major', 'G seventh' (producer);
    'G dominant seventh', 'C major, first inversion' (classical);
    'D minor 7', 'C major 7 over E' (jazz); 'E minor', 'D 7' (band)."""
    if chord.get("root") is None:
        return "no chord"
    if flats is None:
        flats = chord.get("flats", False) or key_flats(song)
    root, quality = chord["root"], chord.get("quality", "")
    if musical.jazz():
        table = grooves.JAZZ_QUALITY_WORDS
    elif musical.band():
        table = grooves.BAND_QUALITY_WORDS
    elif musical.classical():
        table = _CLASSICAL
    else:
        table = dict(grooves.QUALITY_WORDS, **{"": " major"})
    said = note_words.pitch_name(root, flats) + table.get(quality, "")
    bass = chord.get("bass")
    if bass is not None and bass != root:
        if musical.classical():
            tones = [i % 12 for i in grooves.QUALITIES[quality]]
            rel = (bass - root) % 12
            if rel in tones[1:4] and tones.index(rel) in _INVERSIONS:
                return f"{said}, {_INVERSIONS[tones.index(rel)]}"
        said += f" over {note_words.pitch_name(bass, flats)}"
    return said


def symbol(chord, flats=False):
    """The chord as it is written on a chart: 'Bbmaj7', 'G/B', 'N.C.'."""
    if chord.get("root") is None:
        return "N.C."
    names = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"] if flats else \
        ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    q = {"": "", "m": "m", "m7b5": "m7b5", "aug": "+"}.get(chord["quality"], chord["quality"])
    out = names[chord["root"]] + q
    if chord.get("bass") is not None:
        out += "/" + names[chord["bass"]]
    return out


def same(a, b):
    return (a.get("root"), a.get("quality", ""), a.get("bass")) == (b.get("root"), b.get("quality", ""), b.get("bass"))


# ----- the song's chords -----

def of(song):
    return getattr(song, "chords", None) or []


def _whole(x):
    return int(round(x)) if abs(x - round(x)) < 1e-6 else round(float(x), 6)


def _clean(chord, beat):
    out = {"beat": _whole(max(0.0, float(beat))), "root": chord.get("root"), "quality": chord.get("quality", "")}
    if out["root"] is not None and chord.get("bass") is not None and chord["bass"] != out["root"]:
        out["bass"] = int(chord["bass"]) % 12
    if chord.get("flats"):
        out["flats"] = True
    return out


def read(data):
    """The chord track from a song file (damaged lines left out)."""
    out = []
    for c in data if isinstance(data, list) else []:
        if not isinstance(c, dict) or isinstance(c.get("beat"), bool):
            continue
        try:
            beat = float(c.get("beat"))
        except (TypeError, ValueError):
            continue
        if beat < 0 or beat != beat:
            continue
        root = c.get("root")
        if root is not None and (isinstance(root, bool) or not isinstance(root, int)):
            continue
        quality = c.get("quality", "")
        if quality not in grooves.QUALITIES:
            continue
        bass = c.get("bass")
        if bass is not None and (isinstance(bass, bool) or not isinstance(bass, int)):
            bass = None
        out.append(_clean({"root": None if root is None else root % 12, "quality": quality, "bass": bass,
                           "flats": bool(c.get("flats"))}, beat))
    out.sort(key=lambda c: c["beat"])
    return _tidy_list(out)[:MOST]


def write(chords):
    return [dict(c) for c in chords]


def _tidy_list(chords):
    """One chord at a place (the later one wins); a chord the same as the
    one before it is left out (it goes on anyway)."""
    out = []
    for c in sorted(chords, key=lambda c: c["beat"]):
        if out and abs(out[-1]["beat"] - c["beat"]) < EPS:
            out[-1] = c
            continue
        out.append(c)
    kept = []
    for c in out:
        if kept and same(kept[-1], c):
            continue
        kept.append(c)
    return kept


def at(song, beat):
    """The chord sounding at a beat (None before the first)."""
    found = None
    for c in of(song):
        if c["beat"] <= beat + EPS:
            found = c
        else:
            break
    return found


def starting_at(song, beat):
    return next((c for c in of(song) if abs(c["beat"] - beat) < EPS), None)


def end_of(song, chord):
    """Where a chord stops: the next chord, or the end of the song (at
    least the end of its own bar)."""
    chords = of(song)
    i = chords.index(chord)
    if i + 1 < len(chords):
        return chords[i + 1]["beat"]
    m = song.meter
    return max(m.bars_from(chord["beat"], 1) if m.on_bar_line(chord["beat"]) else m.ceil_bar(chord["beat"]),
               m.ceil_bar(song.end()))


def segments(song, a, b):
    """[(start, end, chord)] of the chord track between beats a and b."""
    out = []
    chords = of(song)
    for i, c in enumerate(chords):
        s = c["beat"]
        e = chords[i + 1]["beat"] if i + 1 < len(chords) else float("inf")
        lo, hi = max(a, s), min(b, e)
        if hi > lo + EPS:
            out.append((lo, hi, c))
    return out


def place(song, beat, capital=True):
    from .song import place_words
    return place_words(beat, capital, song.meter)


def line(song, chord):
    """A chord as its line in the list: 'Bar 5: F', 'Bar 5 beat 3: G'."""
    return f"{place(song, chord['beat'])}: {name(chord, song)}"


def summary(song, a=None, b=None):
    """The chords bar by bar: 'bar 1: C major, bar 3: A minor, bar 5: F,
    G'. Chords that share a bar are said together."""
    chords = [c for c in of(song) if (a is None or c["beat"] >= a - EPS) and (b is None or c["beat"] < b - EPS)]
    if not chords:
        return "no chords"
    m = song.meter
    parts, last_bar = [], None
    for c in chords:
        bar = m.bar_of(c["beat"])
        if bar == last_bar:
            parts[-1] += f", {name(c, song)}"
        else:
            parts.append(f"{place(song, m.bar_start(bar), False)}: {name(c, song)}")
        last_bar = bar
    return ", ".join(parts)


def here_words(song, beat):
    """Shift+C: the chord at a place and the next one."""
    if not of(song):
        return "No chords yet. Control+Shift+C opens the chord track, where you type, pick or guess them."
    c = at(song, beat)
    nxt = next((x for x in of(song) if x["beat"] > beat + EPS), None)
    if c is None:
        words = f"No chord yet at {place(song, beat, False)}."
    else:
        since = "" if abs(c["beat"] - beat) < EPS else f", since {place(song, c['beat'], False)}"
        words = f"{name(c, song)}{since}."
    if nxt is not None:
        words += f" Next: {name(nxt, song)} at {place(song, nxt['beat'], False)}."
    return words[0].upper() + words[1:]


# ----- changing them (each one thing to undo) -----

def _keep_after(song, end):
    """The chord sounding at "end" carries on there after a change before
    it (put again at "end" when nothing starts there)."""
    c = at(song, end - EPS)
    if c is not None and starting_at(song, end) is None:
        return _clean(c, end)
    return None


def bar_split(song, bar, count):
    """Where 'count' chords that share a bar begin: the bar's counted
    beats shared out, the first chords getting the extra one (in four-four
    two chords are on beats 1 and 3; in three-four on 1 and 3 too)."""
    m = song.meter
    sig = m.sig_at_bar(bar)
    n = meters.pulses(sig)
    plen = meters.pulse_length(sig)
    start = m.bar_start(bar)
    count = max(1, count)
    if count > n:
        length = meters.bar_length(sig) / count
        return [start + k * length for k in range(count)]
    out, at_pulse = [], 0
    for k in range(count):
        out.append(start + at_pulse * plen)
        at_pulse += n // count + (1 if k < n % count else 0)
    return out


def put(song, beat, bars):
    """Typed or picked chords from a place: one chord at the beat itself;
    several bars from the bar the beat is in, each bar's chords sharing
    it. What was there is replaced; the chord after them goes on. Returns
    words."""
    m = song.meter
    if len(bars) == 1 and len(bars[0]) == 1:
        bar, pulse, _part, _subs, _off = m.locate(max(0.0, beat))
        start = _whole(m.beat_at(bar, pulse))          # the counted beat the place is in
        chord = bars[0][0]
        here = at(song, start)
        if here is not None and abs(here["beat"] - start) < EPS and same(here, chord):
            return f"{name(chord, song)} is there already, at {place(song, start, False)}."
        nxt = next((c for c in of(song) if c["beat"] > start + EPS), None)
        end = nxt["beat"] if nxt is not None else None
        song.change(f"put the chord {name(chord, song)} at {place(song, start, False)}")
        kept = [c for c in of(song) if abs(c["beat"] - start) >= EPS]
        song.chords = _tidy_list(kept + [_clean(chord, start)])[:MOST]
        words = f"{name(chord, song)} at {place(song, start, False)}"
        if end is not None:
            words += f", until {place(song, end, False)}"
        return words[0].upper() + words[1:] + "."
    first = m.bar_of(beat)
    if first + len(bars) - 1 > 999:
        return "That would go past bar 999, the last there is."
    start, end = m.bar_start(first), m.bar_start(first + len(bars))
    from .song import bars_words
    song.change(f"put {sum(len(b) for b in bars)} chords in {bars_words(start, end, m)}")
    after = _keep_after(song, end)
    kept = [c for c in of(song) if not (start - EPS <= c["beat"] < end - EPS)]
    new = []
    for k, chords in enumerate(bars):
        for place_at, chord in zip(bar_split(song, first + k, len(chords)), chords):
            new.append(_clean(chord, place_at))
    song.chords = _tidy_list(kept + new + ([after] if after else []))[:MOST]
    return f"Chords in {bars_words(start, end, m)}: {summary(song, start, end)}."


def change_one(song, chord, new):
    """F2 in the list: another chord at the same place."""
    if same(chord, new):
        return f"It is {name(new, song)} already."
    old = name(chord, song)
    song.change(f"change the chord {old} at {place(song, chord['beat'], False)} to {name(new, song)}")
    i = of(song).index(chord)
    song.chords[i] = _clean(new, chord["beat"])
    song.chords = _tidy_list(song.chords)
    return f"{place(song, chord['beat'])}: {name(new, song)}, was {old}."


def remove(song, chord):
    song.change(f"delete the chord {name(chord, song)} at {place(song, chord['beat'], False)}")
    song.chords = _tidy_list([c for c in of(song) if c is not chord])
    before = at(song, chord["beat"])
    words = f"Deleted {name(chord, song)} at {place(song, chord['beat'], False)}."
    if before is not None:
        words += f" {name(before, song)} goes on there."
    return words


def clear(song, a=None, b=None):
    """Takes the chords away (all, or those from a to b)."""
    if not of(song):
        return "There are no chords to take away."
    song.change("delete the chords" if a is None else "delete the chords in the marked bars")
    if a is None:
        song.chords = []
        return "Deleted every chord of the chord track."
    after = _keep_after(song, b)
    song.chords = _tidy_list([c for c in of(song) if not (a - EPS <= c["beat"] < b - EPS)]
                             + ([after] if after else []))
    from .song import bars_words
    return f"Deleted the chords of {bars_words(a, b, song.meter)}."


# ----- the chords of the key -----

def _quality_of(intervals):
    rel = tuple(sorted({i % 12 for i in intervals}))
    for q, iv in grooves.QUALITIES.items():
        if tuple(sorted({i % 12 for i in iv})) == rel:
            return q
    return None


_NUMERALS = ["1", "2", "3", "4", "5", "6", "7"]


def key_chords(song):
    """The chords of the song's key: on each step of its scale, the chord
    of three notes and the seventh chord, then a few borrowed ones that
    songs in the key often use. [(label, chord)]: '1: C major'."""
    root, sid = scales.of(song)
    steps = list(scales.steps_of(sid))
    out = []
    if len(steps) == 7:
        for d in range(7):
            def tone(k):
                return steps[(d + k) % 7] + 12 * ((d + k) // 7)
            for size in (3, 4):
                ivs = [tone(2 * k) - steps[d] for k in range(size)]
                q = _quality_of(ivs)
                if q is not None:
                    out.append((_NUMERALS[d], {"root": (root + steps[d]) % 12, "quality": q}))
    else:
        for d, st in enumerate(steps):
            for q in ("", "m"):
                tones = [(st + i) % 12 for i in grooves.QUALITIES[q]]
                if all(t in steps for t in tones):
                    out.append((str(d + 1), {"root": (root + st) % 12, "quality": q}))
    minor = scales.quality(sid) == "minor"
    borrowed = [(7, ""), (7, "7")] if minor else [(10, ""), (5, "m"), (8, "")]
    for st, q in borrowed:
        c = {"root": (root + st) % 12, "quality": q}
        if not any(same(c, x) for _l, x in out):
            out.append(("borrowed", c))
    return out


def key_chord_lines(song):
    """[(chord, its line in the list)]: '1: C major', 'borrowed: B flat
    major'."""
    lines = []
    for label, chord in key_chords(song):
        lead = f"{label}: " if label != "borrowed" else "Borrowed: "
        lines.append((chord, lead + name(chord, song)))
    lines.append(({"root": None, "quality": ""}, "No chord: parts that follow the chords play as written"))
    return lines


# ----- guessing chords from notes -----

_CANDIDATES = ["", "m", "7", "maj7", "m7", "dim", "m7b5", "sus4", "aug", "6", "m6"]


def _weights(notes, a, b):
    """How much each pitch class sounds between a and b: its length there,
    a little more for louder notes; and the lowest note."""
    w = [0.0] * 12
    low = None
    for n in notes:
        s, e = n["beat"], n["beat"] + n["length"]
        overlap = min(e, b) - max(s, a)
        if overlap <= EPS:
            continue
        w[n["pitch"] % 12] += overlap * (0.6 + n.get("velocity", 100) / 250.0)
        if low is None or n["pitch"] < low:
            low = n["pitch"]
    return w, (low % 12 if low is not None else None)


def best_chord(notes, a, b, root=0, sid="major", diatonic_only=False):
    """The chord the notes between a and b make: (chord, how sure from 0
    to 1), or (None, 0) when nothing sounds there. A chord of the song's
    scale is liked a little better when two fit as well (C and E alone are
    C major in C major, but A minor in A minor)."""
    w, low = _weights(notes, a, b)
    total = sum(w)
    if total <= EPS:
        return None, 0.0
    scale = {(root + s) % 12 for s in scales.steps_of(sid)}
    best, best_score, best_sure = None, None, 0.0
    for r in range(12):
        for q in _CANDIDATES:
            tones = {(r + i) % 12 for i in grooves.QUALITIES[q]}
            diatonic = tones <= scale
            if diatonic_only and not diatonic:
                continue
            inside = sum(w[t] for t in tones)
            outside = total - inside
            present = sum(1 for t in tones if w[t] > EPS)
            missing = len(tones) - present
            score = inside - 1.2 * outside - 0.22 * total * missing - 0.04 * total * (len(tones) - 3)
            score += 0.25 * w[r]
            if low == r:
                score += 0.2 * total
            if diatonic:
                score += 0.06 * total
            if q in ("6", "m6", "aug", "sus4"):
                score -= 0.03 * total      # only when they fit better than the plain chord
            if best_score is None or score > best_score + 1e-9:
                sure = (inside / total) * (present / len(tones))
                best, best_score, best_sure = {"root": r, "quality": q}, score, sure
    if best is not None and low is not None and low != best["root"]:
        tones = {(best["root"] + i) % 12 for i in grooves.QUALITIES[best["quality"]]}
        if low in tones and w[low] > 0.15 * total:
            best["bass"] = low
    return best, best_sure


def sure_words(sure):
    if sure >= 0.85:
        return "sure"
    if sure >= 0.6:
        return "fairly sure"
    return "not sure, a guess"


def song_notes(song, a, b):
    """The notes of every track with notes (not drums, not buses, not
    recorded sound) sounding between a and b, as heard: in the song's key,
    with each track's octave, places in beats of the song. The chord
    track's own fitting is left out (it is what is being guessed)."""
    from . import loops, mixing, octave, parts
    from .song import is_audio, loop_beats
    out = []
    for track in song.tracks:
        if mixing.is_bus(track) or parts.is_drums(track["sound"]) or not parts.has_instrument(track["sound"]):
            continue
        for item in track["items"]:
            lp = item["loop"]
            if is_audio(lp):
                continue
            s = item["start"]
            if s >= b or s + loop_beats(lp) <= a:
                continue
            for n in octave.notes(loops.realise(lp, song.root, song.mode), octave.semitones(track)):
                out.append(dict(n, beat=s + n["beat"]))
    return out


def guess(song, a, b):
    """Chords guessed from the notes from a to b, bar by bar (a bar whose
    halves plainly differ gets two). Returns (chords with their beats,
    [(bar, how sure)], how many tracks had notes). Nothing is changed."""
    notes = song_notes(song, a, b)
    root, sid = scales.of(song)
    m = song.meter
    out, sureness = [], []
    bar = m.bar_of(a)
    while m.bar_start(bar) < b - EPS:
        s, e = m.bar_start(bar), min(m.bar_start(bar + 1), b)
        whole, sure = best_chord(notes, s, e, root, sid)
        if whole is not None:
            sig = m.sig_at_bar(bar)
            n = meters.pulses(sig)
            if n >= 2 and n % 2 == 0 and e - s > 1.0:
                mid = s + (n // 2) * meters.pulse_length(sig)
                first, s1 = best_chord(notes, s, mid, root, sid)
                second, s2 = best_chord(notes, mid, e, root, sid)
                if (first is not None and second is not None and not same(first, second)
                        and min(s1, s2) > sure + 0.08 and min(s1, s2) >= 0.6):
                    out += [dict(first, beat=s), dict(second, beat=mid)]
                    sureness.append((bar, (s1 + s2) / 2))
                    bar += 1
                    continue
            out.append(dict(whole, beat=s))
            sureness.append((bar, sure))
        bar += 1
    tracks = len({id(t) for t in song.tracks for i in t["items"]
                  if not i["loop"].get("kind") == "audio" and i["start"] < b and i["start"] + song.item_length(i) > a})
    return out, sureness, tracks


def guess_into(song, a, b):
    """G in the chord track: the chords of a to b guessed and put there
    (one thing to undo). Returns words, with how sure."""
    from .song import bars_words
    m = song.meter
    found, sureness, _tracks = guess(song, a, b)
    if not found:
        return (f"There are no notes in {bars_words(a, b, m)} to guess chords from. Recorded sound is not "
                "listened to; only parts and loops written as notes, and drums are left out.")
    song.change(f"guess the chords of {bars_words(a, b, m)}")
    after = _keep_after(song, b)
    kept = [c for c in of(song) if not (a - EPS <= c["beat"] < b - EPS)]
    song.chords = _tidy_list(kept + [_clean(c, c["beat"]) for c in found] + ([after] if after else []))[:MOST]
    average = sum(s for _b, s in sureness) / len(sureness)
    unsure = [bar for bar, s in sureness if s < 0.6]
    words = f"Guessed the chords of {bars_words(a, b, m)}: {summary(song, a, b)}. {sure_words(average).capitalize()}"
    words += f", about {int(round(average * 100))} percent."
    if unsure:
        listed = ", ".join(str(x) for x in unsure[:6]) + (" and more" if len(unsure) > 6 else "")
        words += f" Least sure about bar{'s' if len(unsure) != 1 else ''} {listed}."
    return words


# ----- parts that follow the chords -----

def _map_interval(rel, src_q, dst_q, root_shift, key_root, sid):
    """Where a note rel semitones above the old chord's root goes above
    the new one's: chord tones keep their place in the chord (root, third,
    fifth, seventh); other notes keep their distance and are put in the
    scale. Returns semitones above the new root."""
    src = [i % 12 for i in grooves.QUALITIES[src_q]]
    dst = [i % 12 for i in grooves.QUALITIES[dst_q]]
    if rel in src:
        k = src.index(rel)
        if k < len(dst):
            return dst[k]
        return dst[0] if k == 3 else dst[-1]
    return rel


def fit_notes(song, notes, start):
    """The notes of one loop or part (beats from its start at "start",
    pitches as heard) moved to fit the chord track. Where the chord track
    has no chord, or the part's own chord there can't be told, the notes
    stay as they are."""
    if not of(song) or not notes:
        return notes
    root, sid = scales.of(song)
    m = song.meter
    end = start + max(n["beat"] + n["length"] for n in notes)
    out = list(notes)
    indexed = list(enumerate(notes))
    # Windows: each chord of the chord track, cut at the bar lines.
    for s, e, target in segments(song, start, end):
        if target.get("root") is None:
            continue
        bar = m.bar_of(s)
        cuts = [s]
        while m.bar_start(bar + 1) < e - EPS:
            bar += 1
            cuts.append(m.bar_start(bar))
        cuts.append(e)
        for lo, hi in zip(cuts, cuts[1:]):
            local = [(idx, n) for idx, n in indexed if lo - start - EPS <= n["beat"] < hi - start - EPS]
            if not local:
                continue
            src, _sure = best_chord(notes, lo - start, hi - start, root, sid, diatonic_only=True)
            if src is None:
                src, _sure = best_chord(notes, lo - start, hi - start, root, sid)
            if src is None:
                continue
            scale_now = sid
            min_pitch = min(x["pitch"] for _i, x in local)
            for idx, n in local:
                p = n["pitch"]
                rel = (p - src["root"]) % 12
                new_rel = _map_interval(rel, src["quality"], target["quality"],
                                        target["root"] - src["root"], root, scale_now)
                pc = (target["root"] + new_rel) % 12
                if new_rel == rel and rel not in [i % 12 for i in grooves.QUALITIES[src["quality"]]]:
                    pc = scales.snap(target["root"] + new_rel + 60, root, sid) % 12
                if target.get("bass") is not None and n["pitch"] == min_pitch and rel == 0:
                    pc = target["bass"]       # the lowest root goes to the bass of a slash chord
                # The octave nearest to where the note was.
                q = p + ((pc - p) % 12)
                if q - p > 6:
                    q -= 12
                q = max(0, min(127, q))
                out[idx] = dict(n, pitch=q)
    return out


def follows(track):
    return bool(track.get("follow_chords"))


def why_cannot_follow(track):
    from . import mixing, parts
    if mixing.is_bus(track):
        return f"{track['name']} is a bus: it has no parts of its own to follow the chords."
    if parts.is_drums(track["sound"]):
        return f"{track['name']} is drums: drums have no chords to follow."
    if not parts.has_instrument(track["sound"]):
        return (f"{track['name']} plays recorded sound, which can follow the song's key (K) but not each chord. "
                "Loops and parts written as notes can.")
    return None


def toggle_follow(song, track):
    """Shift+F in Song: the track follows the chord track, or plays as
    written again. Returns words."""
    why = why_cannot_follow(track)
    if why and not follows(track):
        return why
    song.change(("stop following the chords on " if follows(track) else "follow the chords on ") + track["name"])
    if follows(track):
        track.pop("follow_chords", None)
        return f"{track['name']} plays as written again."
    track["follow_chords"] = True
    if not of(song):
        return (f"{track['name']} follows the chord track, which has no chords yet: Control+Shift+C opens it. "
                "Until then it plays as written.")
    return f"{track['name']} follows the chord track: {summary(song)}."


# ----- hearing them -----

def voiced(song, a=0.0, b=None, low=52, high=76):
    """The chord track as notes (beats of the song): each chord voiced near
    the one before, with its bass an octave or two below."""
    if b is None:
        b = max([end_of(song, c) for c in of(song)] or [0.0])
    voicer = grooves.Voicer(0, low, high)
    out = []
    for s, e, c in segments(song, a, b):
        if c.get("root") is None or e == float("inf"):
            continue
        shape = voicer((c["root"], c["quality"]))
        for p in shape:
            out.append({"pitch": p, "beat": s, "length": max(0.1, (e - s) - 0.05), "velocity": 70})
        bass = c.get("bass", c["root"])
        out.append({"pitch": grooves.fit(36 + bass, 36, 47), "beat": s, "length": max(0.1, (e - s) - 0.05),
                    "velocity": 66})
    return out


def engine_track(song, drums_dir, surge_patches):
    """While "Hear the chords" is on: a track for the engine that plays
    them (not part of the song's tracks; not exported). None when off."""
    if not getattr(song, "chords_heard", False) or not of(song):
        return None
    from . import sounds
    sound_id = getattr(song, "chords_sound", None) or SOUNDS[0][0]
    notes = voiced(song)
    if not notes:
        return None
    length = max(n["beat"] + n["length"] for n in notes) + 0.1
    return {"id": "chord-track", "sound": sounds.engine_sound(None, sound_id, drums_dir, surge_patches),
            "gain_db": sounds.gain_of(None, sound_id) - 8.0, "effects": [], "audible": True,
            "clips": [{"start": 0.0, "length": length, "name": "Chord track", "notes": notes}]}


def make_track(song, a=0.0, b=None):
    """Writes the chords as a part on a new track (a pad), for an export
    or to change by hand. Returns (track index or None, words)."""
    from . import parts
    if not of(song):
        return None, "There are no chords yet. Control+Shift+C opens the chord track."
    m = song.meter
    if b is None:
        b = m.ceil_bar(max(end_of(song, c) for c in of(song)))
    start = m.bar_start_of(a)
    notes = [dict(n, beat=n["beat"] - start) for n in voiced(song, start, b)]
    if not notes:
        return None, "Those bars have no chords to play."
    sound = getattr(song, "chords_sound", None) or SOUNDS[0][0]
    song.change("make a track from the chords")
    track = song.new_track(sound)
    track["name"] = "Chords" if "Chords" not in {t["name"] for t in song.tracks if t is not track} else track["name"]
    part = parts.make("Chords", sound, notes, b - start, m.sig_at(start))
    track["items"].append({"start": start, "loop": part})
    from .song import bars_words
    return len(song.tracks) - 1, f"Made the track {track['name']}: the chords of {bars_words(start, b, m)} as notes."


# ----- moving with bars (bars.py) -----

def insert(song, at_beat, beats):
    for c in of(song):
        if c["beat"] >= at_beat - EPS:
            c["beat"] = _whole(c["beat"] + beats)


def delete(song, a, b):
    """Chords inside deleted bars go (the one sounding at the end carries
    on where the gap closes); those after move earlier."""
    after = _keep_after(song, b)
    kept = []
    for c in of(song) + ([after] if after else []):
        if c["beat"] < a - EPS:
            kept.append(c)
        elif c["beat"] >= b - EPS:
            c["beat"] = _whole(c["beat"] - (b - a))
            kept.append(c)
    song.chords = _tidy_list(kept)


def cut(song, a, b):
    """For copied bars: the chords sounding in them, from their start."""
    out = []
    for s, _e, c in segments(song, a, b):
        out.append(dict(c, beat=_whole(s - a)))
    return out


def paste(song, copied, at_beat, beats):
    """Copied bars' chords put in at a place (after room was made)."""
    if not copied:
        return
    after = _keep_after(song, at_beat + beats)
    kept = [c for c in of(song) if not (at_beat - EPS <= c["beat"] < at_beat + beats - EPS)]
    new = [_clean(c, at_beat + c["beat"]) for c in copied]
    song.chords = _tidy_list(kept + new + ([after] if after else []))[:MOST]
