"""Grooves written as notes: drum grooves, bass lines, chords, melodies
and horn parts, for the styles in genres.py. No window here, so the tests
try it all.

Nothing is random and nothing is copied: every part is worked out from a
short written pattern (genres.py) and the song's chords, so the same
choice always gives the same notes, in any key and at any tempo. A part
is real notes ({"pitch", "beat", "length", "velocity"}, as parts.py keeps
them), in the key the song has when it is made.

Patterns are written in a few small languages:

- A drum groove: {drum name: letters}, one letter for each step of the
  bar ("x" loud, "X" accented, "o" normal, "-" soft, "g" a ghost note,
  "." nothing). How many letters a bar has sets the steps: 16 in a bar of
  four beats are sixteenth notes, 12 are triplet eighths, 6 in a bar of
  three beats are eighth notes. "|" starts the next bar. The drum names
  (DRUMS) are turned into the keys of the kit that plays them: General
  MIDI, the AVL drum kits, Sona Studio's own kit, or Buskman's Holiday
  percussion all keep their drums on different keys.
- A line of notes (bass, timpani, picking, a montuno): "TONE:BEAT:LENGTH"
  words, with an optional fourth part for how hard ("x", "o", "-", "g"
  as above). TONE is a note of the chord at that beat: R the root, 3, 5,
  6, 7, 9, 8 (the octave), b7, 5_ (the fifth below), or of the next
  chord: NR, N5; A is a half step below the next chord's root, leading
  into it. A number in square brackets, [0] to [5], is a note of the
  chord as it is voiced (for picking and arpeggios). LENGTH "*" holds
  until the chord changes.
- Chords: "VOICING:BEAT:LENGTH[:loud]" where VOICING is C (the whole
  chord, voiced near the last one), T (the chord without its lowest
  note), S (shell: third and seventh), P (a power chord: root, fifth,
  octave), Q (rootless, as jazz pianists play).

Swing: a style may swing its eighth notes (or sixteenths): notes written
on the straight grid are moved, the second of each pair later. Triplets
written as such (12 steps a bar) are left as they are.
"""

import random
import re

BEAT_EPS = 1e-6

# ----- drums: names, and the keys each kind of kit keeps them on -----

# name: (General MIDI, AVL drum kits, Sona Studio's own kit, Buskman's
# Holiday percussion). The AVL kits have a rack tom (45) and a floor tom
# (41), and keep a hi-hat swish on 48; Sona Studio's own kit has a low (45)
# and a high (48) tom and a shaker (70); Buskman's Holiday is a busker's
# kit: cajon, congas, shakers, tambourines, claves, a cowbell.
DRUMS = {
    "kick": (36, 36, 36, 36), "snare": (38, 38, 38, 38), "rim": (37, 37, 37, 35), "clap": (39, 39, 39, 39),
    "hat": (42, 42, 42, 42), "pedal": (44, 44, 42, 42), "open": (46, 46, 46, 46),
    "crash": (49, 49, 49, 49), "ride": (51, 51, 51, 50), "bell": (53, 53, 51, 50),
    "tomhi": (48, 45, 48, 45), "tomlo": (45, 41, 45, 41), "floor": (41, 41, 45, 43),
    "tamb": (54, 54, 70, 44), "cowbell": (56, 56, 37, 51), "shaker": (70, 61, 70, 42),
    "conga_hi": (63, 45, 48, 45), "conga_mute": (62, 45, 48, 47), "conga_lo": (64, 41, 45, 41),
    "conga_slap": (62, 43, 45, 43), "claves": (75, 37, 37, 48), "snap": (39, 39, 39, 37),
    "stomp": (36, 36, 36, 52), "guiro": (73, 61, 70, 42),
}
FAMILIES = ("gm", "avl", "sona", "busk")
_FAMILY_INDEX = {f: i for i, f in enumerate(FAMILIES)}

# The drums a kit has, by name, for each key (the first name wins).
_KEY_NAME = {}
for _fam in FAMILIES:
    _KEY_NAME[_fam] = {}
    for _name, _keys in DRUMS.items():
        _KEY_NAME[_fam].setdefault(_keys[_FAMILY_INDEX[_fam]], _name)

LOUD = {"X": 122, "x": 106, "o": 88, "-": 66, "g": 46}


def drum_key(name, family):
    return DRUMS[name][_FAMILY_INDEX[family]]


def remap_drums(note_list, from_family, to_family):
    """A drum part written for one kind of kit, for another: each note to
    the key the other kit has the same drum on."""
    if from_family == to_family:
        return [dict(n) for n in note_list]
    out = []
    for n in note_list:
        name = _KEY_NAME[from_family].get(n["pitch"])
        out.append(dict(n, pitch=drum_key(name, to_family) if name else n["pitch"]))
    return out


def drum_family(track):
    """What kind of kit plays a drum track: its instrument's (genres.py
    keeps which), or Sona Studio's own kit."""
    inst = (track or {}).get("instrument") or {}
    key = str(inst.get("plugin", ""))
    if key.endswith("BuskmansHoliday"):
        return "busk"
    if "avldrums" in key:
        return "avl"
    if inst.get("drumgizmo") or inst.get("geonkick") or inst.get("sfz"):
        return "gm"      # moved to the General MIDI drum keys (kits.py, samples.py)
    return "sona"


def _steps(text):
    return [c for c in text if c != " "]


def write_drums(pattern, bars, bar_beats, family, fill=None, crash_first=False, offset_bar=0):
    """The notes of a drum groove for "bars" bars, its fill on the last bar
    when one is given, a crash on the first beat when asked."""
    notes = []
    for bar in range(bars):
        use = fill if (fill is not None and bar == bars - 1) else pattern
        for name, text in use.items():
            if name.startswith("_"):
                continue
            pages = text.split("|")
            steps = _steps(pages[(bar + offset_bar) % len(pages)])
            if not steps:
                continue
            step = bar_beats / len(steps)
            for i, c in enumerate(steps):
                if c in LOUD:
                    notes.append({"pitch": drum_key(name, family), "beat": bar * bar_beats + i * step,
                                  "length": min(step, 0.25), "velocity": _humane(LOUD[c], bar, i, name)})
    if crash_first:
        notes = [n for n in notes if not (n["beat"] < BEAT_EPS and n["pitch"] in
                                          (drum_key("hat", family), drum_key("ride", family)))]
        notes.append({"pitch": drum_key("crash", family), "beat": 0.0, "length": 0.25, "velocity": 112})
    return notes


def _humane(velocity, bar, step, salt=""):
    """A little life in how hard each note is struck, the same every time."""
    h = (bar * 31 + step * 17 + sum(map(ord, salt))) % 7
    return max(1, min(127, velocity + (h - 3) * 2))


# ----- chords -----

QUALITIES = {
    "": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
    "m7b5": (0, 3, 6, 10), "dim": (0, 3, 6), "dim7": (0, 3, 6, 9), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9),
    "9": (0, 4, 7, 10, 14), "m9": (0, 3, 7, 10, 14), "maj9": (0, 4, 7, 11, 14), "sus4": (0, 5, 7),
    "sus2": (0, 2, 7), "5": (0, 7), "add9": (0, 4, 7, 14), "aug": (0, 4, 8), "mmaj7": (0, 3, 7, 11),
}
QUALITY_WORDS = {
    "": "", "m": " minor", "7": " seventh", "maj7": " major seventh", "m7": " minor seventh",
    "m7b5": " half diminished", "dim": " diminished", "dim7": " diminished seventh", "6": " sixth",
    "m6": " minor sixth", "9": " ninth", "m9": " minor ninth", "maj9": " major ninth", "sus4": " suspended",
    "sus2": " suspended second", "5": " power chord", "add9": " add nine", "aug": " augmented",
    "mmaj7": " minor, major seventh",
}
_DEGREES = {"i": 0, "ii": 2, "iii": 4, "iv": 5, "v": 7, "vi": 9, "vii": 11}
_ROMAN = re.compile(r"^(b|#)?(vii|vi|v|iv|iii|ii|i)(.*)$", re.IGNORECASE)


def parse_chord(symbol):
    """'V7' -> (7, '7'); 'bVII' -> (10, ''); 'ii7' -> (2, 'm7'); 'iiø' ->
    (2, 'm7b5'). Upper case numerals are major, lower case minor; the
    accidental is against the major scale of the key's root."""
    m = _ROMAN.match(symbol.strip())
    if not m:
        raise ValueError(f"not a chord: {symbol!r}")
    acc, numeral, rest = m.groups()
    step = _DEGREES[numeral.lower()] + {"b": -1, "#": 1, None: 0}[acc]
    upper = numeral.isupper()
    rest = rest.replace("ø", "m7b5").replace("o7", "dim7")
    if rest == "o":
        rest = "dim"
    if upper:
        quality = {"": "", "7": "7", "maj7": "maj7", "6": "6", "9": "9", "maj9": "maj9", "sus4": "sus4",
                   "sus2": "sus2", "5": "5", "add9": "add9", "aug": "aug", "+": "aug"}.get(rest)
    else:
        quality = {"": "m", "7": "m7", "6": "m6", "9": "m9", "m7b5": "m7b5", "dim": "dim", "dim7": "dim7",
                   "maj7": "mmaj7", "5": "5", "sus4": "sus4"}.get(rest)
    if quality is None:
        raise ValueError(f"not a chord: {symbol!r}")
    return step % 12, quality


def progression(text, bar_beats):
    """'I V vi IV' (a bar each) or 'ii7:2 V7:2 I:4' (beats) as
    [(start beat, length, (step, quality))]."""
    out, at = [], 0.0
    for word in text.split():
        symbol, _, beats = word.partition(":")
        length = float(beats) if beats else float(bar_beats)
        out.append((at, length, parse_chord(symbol)))
        at += length
    return out


def form_beats(prog):
    return prog[-1][0] + prog[-1][1] if prog else 0.0


def chord_at(prog, beat):
    """The chord at a beat of the song, the progression played again and
    again: ((step, quality), where it started, where it ends)."""
    total = form_beats(prog)
    turn, within = divmod(beat + BEAT_EPS, total)
    for start, length, chord in prog:
        if start <= within < start + length:
            base = turn * total
            return chord, base + start, base + start + length
    start, length, chord = prog[-1]
    return chord, turn * total + start, turn * total + start + length


# A chord as a jazz player says it (words.py, jazz words): 'G 7', 'D minor 7'.
JAZZ_QUALITY_WORDS = dict(QUALITY_WORDS, **{
    "7": " 7", "maj7": " major 7", "m7": " minor 7", "m7b5": " half-diminished", "dim7": " diminished 7",
    "6": " 6", "m6": " minor 6", "9": " 9", "m9": " minor 9", "maj9": " major 9", "mmaj7": " minor major 7",
    "sus4": " sus 4", "sus2": " sus 2", "add9": " add 9"})


# A chord as a band reads it (words.py, band words): 'G', 'D 7', 'E minor'.
BAND_QUALITY_WORDS = dict(JAZZ_QUALITY_WORDS, **{"m7b5": " minor 7 flat 5"})


def chord_words(chord, root, flats=False):
    """'G seventh', 'A minor' for a chord in a key ('G 7' with jazz and
    band words)."""
    from . import notes as note_words, words as musical
    step, quality = chord
    table = (JAZZ_QUALITY_WORDS if musical.jazz() else BAND_QUALITY_WORDS if musical.band()
             else QUALITY_WORDS)
    return note_words.pitch_name((root + step) % 12, flats) + table[quality]


def progression_words(prog, root, flats=False):
    """'C, G, A minor, F': the chords, each once where it repeats in a row."""
    said, last = [], None
    for _s, _l, chord in prog:
        if chord != last:
            said.append(chord_words(chord, root, flats))
        last = chord
    return ", ".join(said)


# ----- placing notes -----

def tone_interval(chord, tone):
    """The semitones above the chord's root of a tone named in a pattern."""
    _step, quality = chord
    iv = QUALITIES[quality]
    if tone == "R":
        return 0
    if tone == "3":
        return iv[1] if len(iv) > 2 else (4 if quality == "5" else iv[1])
    if tone == "5":
        return 7 if len(iv) < 3 else iv[2]
    if tone == "6":
        return 9
    if tone == "7":
        return iv[3] if len(iv) > 3 else 10
    if tone == "b7":
        return 10
    if tone == "9":
        return 14
    if tone == "8":
        return 12
    if tone == "5_":
        return (7 if len(iv) < 3 else iv[2]) - 12
    if tone == "4":
        return 5
    if tone == "2":
        return 2
    raise ValueError(f"not a tone: {tone!r}")


def fit(pitch, low, high):
    """A pitch moved by octaves into a range."""
    while pitch < low:
        pitch += 12
    while pitch > high:
        pitch -= 12
    return max(0, min(127, pitch))


def bass_root(root, chord, low):
    """The chord's root in the lowest octave of the range."""
    return fit(low + ((root + chord[0] - low) % 12), low, low + 11)


def _vel(word, default):
    return LOUD.get(word, default) if word else default


def pages(text, bar_beats):
    """A pattern of more than one bar ("|" between the bars) as one, its
    beats counted from the start of the first bar."""
    if "|" not in text:
        return text
    out = []
    for page, part in enumerate(text.split("|")):
        for word in part.split():
            bits = word.split(":")
            bits[1] = f"{float(bits[1]) + page * bar_beats:g}"
            out.append(":".join(bits))
    return " ".join(out)


def parse_line(text):
    """A line of notes: [(tone, beat, length or "*", velocity)]."""
    out = []
    for word in text.split():
        parts = word.split(":")
        tone, beat = parts[0], float(parts[1])
        length = parts[2] if len(parts) > 2 else "1"
        length = "*" if length == "*" else float(length)
        out.append((tone, beat, length, _vel(parts[3] if len(parts) > 3 else "", 92)))
    return out


def _span(pattern_text, bar_beats):
    """How many bars a written pattern covers (its last beat)."""
    last = max((b for _t, b, _l, _v in parse_line(pattern_text)), default=0.0)
    return max(1, int(last // bar_beats) + 1)


def write_line(pattern_text, prog, root, start_bar, bars, bar_beats, low, high, voicer=None):
    """A bass line (or any line of single notes) for "bars" bars from
    start_bar, following the progression; voicer gives the voicing for
    [n] tones."""
    pattern_text = pages(pattern_text, bar_beats)
    words = parse_line(pattern_text)
    span = _span(pattern_text, bar_beats)
    notes = []
    for bar in range(0, bars, span):
        for tone, beat, length, vel in words:
            at = bar * bar_beats + beat
            if at >= bars * bar_beats - BEAT_EPS:
                continue
            song_beat = (start_bar * bar_beats) + at
            chord, _c0, c_end = chord_at(prog, song_beat)
            nxt, _n0, _n1 = chord_at(prog, c_end)
            if length == "*":
                length_ = max(0.25, c_end - song_beat)
            else:
                length_ = length
            length_ = min(length_, bars * bar_beats - at)
            base = bass_root(root, chord, low)
            if tone.startswith("["):
                voicing = voicer(chord) if voicer else [base]
                index = int(tone[1:-1])
                octave, index = divmod(index, len(voicing))
                pitch = voicing[index] + 12 * octave
                pitch = fit(pitch, low, high)
            elif tone in ("NR", "N5", "A"):
                nroot = bass_root(root, nxt, low)
                if tone == "NR":
                    pitch = nroot
                elif tone == "N5":
                    pitch = fit(nroot + 7, low, high)
                else:
                    pitch = nroot - 1 if nroot - 1 >= low else nroot + 11
                pitch = fit(pitch, low, high)
            else:
                pitch = fit(base + tone_interval(chord, tone), low, high)
            notes.append({"pitch": pitch, "beat": at, "length": length_, "velocity": vel})
    return notes


def walking(prog, root, start_bar, bars, bar_beats, low, high, seed):
    """A walking bass: a note on every beat; the chord's root where it
    starts, its tones and the scale between, and a step into the next
    chord's root on the beat before it changes."""
    rng = random.Random(seed)
    notes = []
    last = None
    for beat_i in range(bars * bar_beats):
        song_beat = start_bar * bar_beats + beat_i
        chord, c0, c1 = chord_at(prog, song_beat)
        nxt, _a, _b = chord_at(prog, c1)
        r = bass_root(root, chord, low)
        if last is not None:
            # stay near where the line is
            r = min((r + 12 * k for k in (-1, 0, 1) if low <= r + 12 * k <= high - 7),
                    key=lambda p: abs(p - last), default=r)
        if abs(song_beat - c0) < BEAT_EPS:
            pitch = r
        elif abs(song_beat + 1 - c1) < BEAT_EPS:
            target = bass_root(root, nxt, low)
            target = min((target + 12 * k for k in (-1, 0, 1) if low <= target + 12 * k <= high),
                         key=lambda p: abs(p - (last if last is not None else r)), default=target)
            pitch = target + rng.choice((-1, 1, -2 if nxt[1] in ("m", "m7") else 2))
        else:
            choices = [r + tone_interval(chord, t) for t in ("3", "5", "8", "6" if chord[1] in ("", "6") else "7")]
            choices = [p for p in choices if low <= p <= high] or [r]
            here = last if last is not None else r
            choices.sort(key=lambda p: abs(p - here))
            pitch = choices[rng.randrange(min(2, len(choices)))]
        pitch = fit(pitch, low, high)
        vel = 96 if beat_i % 2 == 0 else 86
        notes.append({"pitch": pitch, "beat": float(beat_i), "length": 0.9, "velocity": vel})
        last = pitch
    return notes


# ----- voicings -----

def chord_pcs(chord, root, kind="C"):
    step, quality = chord
    iv = list(QUALITIES[quality])
    if kind == "S":
        third = iv[1] if len(iv) > 2 else 7
        seventh = iv[3] if len(iv) > 3 else 12
        iv = [third, seventh]
    elif kind == "Q":
        third = iv[1] if len(iv) > 2 else 5
        seventh = iv[3] if len(iv) > 3 else (9 if quality in ("", "m") else 12)
        iv = [third, iv[2] if len(iv) > 2 else 7, seventh, 14]
    elif len(iv) > 4:
        iv = [iv[0], iv[1], iv[3], iv[4]]       # a ninth chord: leave out the fifth
    return [(root + step + i) % 12 for i in iv], (root + step) % 12


class Voicer:
    """Voices chords near each other, inside a range: each chord takes the
    shape that moves least from the one before."""

    def __init__(self, root, low, high, center=None, kind="C"):
        self.root, self.low, self.high, self.kind = root, low, high, kind
        self.center = center if center is not None else (low + high) // 2
        self.last = None

    def __call__(self, chord, kind=None):
        kind = kind or self.kind
        if kind == "P":
            r = bass_root(self.root, chord, self.low)
            return [r, r + 7, r + 12]
        pcs, _rootpc = chord_pcs(chord, self.root, kind)
        best, best_cost = None, None
        for lowest in range(self.low, self.high - 5):
            if lowest % 12 not in pcs:
                continue
            # stack the others above the lowest, each the nearest above
            rest = sorted(((pc - lowest) % 12 for pc in pcs if pc != lowest % 12))
            shape = [lowest] + [lowest + d for d in rest]
            if shape[-1] > self.high:
                continue
            if self.last:
                cost = sum(abs(a - b) for a, b in zip(sorted(shape), sorted(self.last)))
                cost += abs(len(shape) - len(self.last)) * 3
            else:
                cost = abs(sum(shape) / len(shape) - self.center) * 2
            cost += abs(sum(shape) / len(shape) - self.center) * 0.5
            if best_cost is None or cost < best_cost:
                best, best_cost = shape, cost
        if best is None:
            best = [fit(self.center + ((pc - self.center) % 12), self.low, self.high) for pc in pcs]
            best.sort()
        self.last = best
        return best


def write_chords(pattern_text, prog, root, start_bar, bars, bar_beats, low, high, kind="C"):
    """Chords on the beats a comping pattern says, voiced near each other."""
    voicer = Voicer(root, low, high, kind=kind)
    pattern_text = pages(pattern_text, bar_beats)
    words = []
    for word in pattern_text.split():
        parts = word.split(":")
        words.append((parts[0], float(parts[1]), parts[2] if len(parts) > 2 else "*",
                      _vel(parts[3] if len(parts) > 3 else "", 84)))
    span = max(1, int(max(b for _t, b, _l, _v in words) // bar_beats) + 1)
    notes = []
    for bar in range(0, bars, span):
        for voicing, beat, length, vel in words:
            at = bar * bar_beats + beat
            if at >= bars * bar_beats - BEAT_EPS:
                continue
            song_beat = start_bar * bar_beats + at
            chord, _c0, c_end = chord_at(prog, song_beat)
            if length == "*":
                length_ = max(0.25, c_end - song_beat)
            else:
                length_ = float(length)
            length_ = min(length_, bars * bar_beats - at)
            for pitch in voicer(chord, voicing):
                if voicing == "T" and pitch == min(voicer.last):
                    continue
                notes.append({"pitch": fit(pitch, low, high), "beat": at, "length": length_, "velocity": vel})
    return notes


# ----- melodies -----

SCALES = {
    "major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10), "dorian": (0, 2, 3, 5, 7, 9, 10),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10), "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
    "pentatonic": (0, 2, 4, 7, 9), "minor pentatonic": (0, 3, 5, 7, 10), "blues": (0, 3, 5, 6, 7, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10), "lydian": (0, 2, 4, 6, 7, 9, 11),
}

# Rhythms of a two-bar phrase in four beats a bar: (beat, length); a
# phrase in three beats a bar has its own.
RHYTHMS = {
    "long": [(0, 1.5), (1.5, 0.5), (2, 2), (4, 1), (5, 1), (6, 2)],
    "busy": [(0, 0.5), (0.5, 0.5), (1, 1), (2, 0.5), (2.5, 0.5), (3, 1), (4, 0.5), (4.5, 0.5), (5, 0.5),
             (5.5, 0.5), (6, 1.5)],
    "answer": [(0.5, 0.5), (1, 0.5), (1.5, 1.5), (4.5, 0.5), (5, 1), (6, 2)],
    "sparse": [(0, 3), (4, 1), (5, 3)],
    "waltz": [(0, 2), (2, 1), (3, 1.5), (4.5, 0.5), (5, 1)],
    "waltz busy": [(0, 1), (1, 0.5), (1.5, 0.5), (2, 1), (3, 2), (5, 1)],
    "six eight": [(0, 1.5), (1.5, 0.5), (2, 1), (3, 1), (4, 0.5), (4.5, 1.5)],
    "syncopated": [(0, 0.75), (0.75, 0.75), (1.5, 1), (2.5, 1.5), (4, 0.5), (4.5, 1), (5.5, 0.5), (6, 2)],
    # More, December 11, 2026 (genres.py grows every player's patterns).
    "dotted": [(0, 1.5), (1.5, 0.5), (2, 1.5), (3.5, 0.5), (4, 1.5), (5.5, 0.5), (6, 2)],
    "pickup": [(0.5, 0.5), (1, 1), (2, 1), (3, 0.5), (3.5, 0.5), (4, 2), (6.5, 0.5), (7, 1)],
    "riff": [(0, 0.5), (0.5, 0.5), (1.5, 0.5), (2, 1), (4, 0.5), (4.5, 0.5), (5.5, 0.5), (6, 1)],
    "flowing": [(k * 0.5, 0.5) for k in range(14)] + [(7, 1)],
    "held high": [(0, 4), (4, 2), (6, 2)],
    "waltz long": [(0, 3), (3, 2), (5, 1)],
    "waltz answer": [(0, 1), (1, 1), (2, 1), (3, 3)],
    "waltz flowing": [(k * 0.5, 0.5) for k in range(10)] + [(5, 1)],
    "waltz dotted": [(0, 1.5), (1.5, 0.5), (2, 1), (3, 1.5), (4.5, 0.5), (5, 1)],
}


def melody(prog, root, scale, rhythm, start_bar, bars, bar_beats, low, high, seed, velocity=96):
    """A melody of two-bar phrases: chord notes where a beat is strong,
    steps of the scale between; the second phrase of each pair answers
    the first (its rhythm, and it comes home to the chord's root at its
    end)."""
    rng = random.Random(seed)
    steps = SCALES[scale]
    scale_pitches = [p for p in range(low, high + 1) if (p - root) % 12 in steps]
    rhythm_ = RHYTHMS[rhythm]
    phrase_beats = 2 * bar_beats
    notes = []
    middle = (low + high) // 2
    last = fit(root + 12 * 5, low + 3, high - 3)
    motif = None
    for phrase in range(0, bars, 2):
        base = phrase * bar_beats
        answer = (phrase // 2) % 2 == 1
        if not answer:
            motif = [rng.choice((-2, -1, 1, 1, 2)) for _ in rhythm_]
        for i, (beat, length) in enumerate(rhythm_):
            if beat >= phrase_beats - BEAT_EPS:
                continue
            at = base + beat
            if at >= bars * bar_beats - BEAT_EPS:
                continue
            song_beat = start_bar * bar_beats + at
            chord, c0, _c1 = chord_at(prog, song_beat)
            chord_tones = set(chord_pcs(chord, root)[0])
            strong = abs(beat % bar_beats) < BEAT_EPS or abs(song_beat - c0) < BEAT_EPS or i == len(rhythm_) - 1
            if answer and i == len(rhythm_) - 1:
                want = {(root + chord[0]) % 12}
                cands = [p for p in scale_pitches if p % 12 in want] or scale_pitches
            elif strong:
                cands = [p for p in range(low, high + 1) if p % 12 in chord_tones]
            else:
                index = min(range(len(scale_pitches)), key=lambda k: abs(scale_pitches[k] - last))
                move = motif[i]
                # lean back towards the middle of the range
                if last > middle + 7:
                    move = -abs(move)
                elif last < middle - 7:
                    move = abs(move)
                index = max(0, min(len(scale_pitches) - 1, index + move))
                cands = [scale_pitches[index]]
            pitch = min(cands, key=lambda p: (abs(p - last), p))
            if strong and not answer and i == len(rhythm_) - 1:
                # the question ends on a chord note that is not the root
                others = [p for p in cands if p % 12 != (root + chord[0]) % 12]
                if others:
                    pitch = min(others, key=lambda p: abs(p - last))
            length_ = min(length, bars * bar_beats - at)
            notes.append({"pitch": fit(pitch, low, high), "beat": at, "length": length_ * 0.95,
                          "velocity": velocity - (0 if strong else 8)})
            last = pitch
    return notes


# ----- swing -----

def swing_beat(beat, ratio, unit):
    """Where a note written on the straight grid is played with swing:
    the second of each pair of "unit" notes moves to "ratio" of the pair
    (0.5 straight, 2/3 a triplet shuffle). Notes not on the grid stay."""
    if ratio is None or abs(ratio - 0.5) < 1e-9:
        return beat
    pair = 2 * unit
    grid = unit / 2
    if abs(beat / grid - round(beat / grid)) > 1e-6:
        return beat
    n, within = divmod(beat, pair)
    if within < unit - 1e-9:
        moved = within * (ratio * pair) / unit
    else:
        moved = ratio * pair + (within - unit) * ((1 - ratio) * pair) / unit
    return n * pair + moved


def apply_swing(note_list, ratio, unit):
    if ratio is None or abs(ratio - 0.5) < 1e-9:
        return note_list
    out = []
    for n in note_list:
        start = swing_beat(n["beat"], ratio, unit)
        end = swing_beat(n["beat"] + n["length"], ratio, unit)
        length = end - start if end > start else n["length"]
        out.append(dict(n, beat=round(start, 4), length=round(max(0.05, length), 4)))
    return out
