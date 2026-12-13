"""Time signatures: how many beats a bar has, and how they are counted.
No window here, so the tests try it all (checks/studio-meter-test.py).

Places in a song are beats from its start, and a beat is always a quarter
note there (song.py; the engine counts the same way, and the tempo is
quarter notes a minute). A time signature only says where the bars begin
and how the beats inside a bar are counted:

    3/4     a bar is 3 quarter notes, counted 1 2 3
    5/4     5 quarter notes
    2/2     4 quarter notes, counted in half notes: 1 2 (cut time)
    7/8     3 and a half quarter notes, counted in eighths: 1 to 7
    6/8     3 quarter notes, counted in two dotted quarters, each in three
            eighths: 1 and a 2 and a (a compound time; so are 9/8, 12/8,
            15/8 and the same over 16)
    12/8    6 quarter notes, four dotted quarters

The beat that is counted is the "pulse": a quarter note over 4, a half
note over 2, an eighth over 8, a dotted quarter in a compound time over 8.
The click plays on each pulse, the first of the bar higher; in a compound
time it also plays each eighth, quieter, so 6/8 is heard as six with two
strong ones.

A song has one time signature from bar 1, and may change at the start of
any bar after it ("changes"): [(bar, (numerator, denominator))], the
first at bar 1. A bar before bar 1 (the count-in before the song) is a bar
of the first time signature. Song files keep them as
[{"bar", "num", "den"}], only when the song is not all in four-four.
"""

import math

EPS = 1e-6
DEFAULT = (4, 4)
PPQ = 960               # ticks to a quarter note (ticks.PPQ: the same; ticks.py uses this file)
WHOLE = 4 * PPQ         # ticks to a whole note
POWERS = (1, 2, 4, 8, 16, 32, 64)
DENOMINATORS = POWERS   # the usual bottom numbers: a whole note, a half, a quarter... a sixty-fourth
# The other bottom numbers ("irrational" time signatures, as in 4/3 or
# 7/12): a beat is a whole note divided by the bottom number, which must
# be a whole number of ticks. 3840 ticks to a whole note divide by these;
# not by 7, 9, 11, 13, 14 and the others, which are refused.
IRRATIONAL = tuple(d for d in range(3, 65) if d not in POWERS and WHOLE % d == 0)
MOST_BEATS = 32         # the most beats a bar may have (the numerator)

# The ones offered first, in the order musicians reach for them.
COMMON = [(4, 4), (3, 4), (2, 4), (6, 8), (12, 8), (9, 8), (2, 2), (5, 4), (7, 8), (5, 8), (3, 8), (6, 4),
          (7, 4), (3, 2)]


class Sig(tuple):
    """A time signature: (numerator, denominator), as a tuple, with its
    groups when it is grouped (additive): 2+2+3/8 is Sig(7, 8, (2, 2, 3)).
    One without groups is equal to the plain tuple, (7, 8) == Sig(7, 8),
    so everything that held (num, den) before still does."""

    def __new__(cls, num, den, groups=None):
        self = tuple.__new__(cls, (int(num), int(den)))
        self.groups = tuple(int(g) for g in groups) if groups else None
        return self

    def __getnewargs__(self):
        return (self[0], self[1], self.groups)

    def __eq__(self, other):
        if isinstance(other, Sig):
            return tuple.__eq__(self, other) and self.groups == other.groups
        if isinstance(other, tuple):
            return self.groups is None and tuple.__eq__(self, other)
        return NotImplemented

    def __ne__(self, other):
        eq = self.__eq__(other)
        return eq if eq is NotImplemented else not eq

    def __hash__(self):
        return tuple.__hash__(self) if self.groups is None else hash((self[0], self[1], self.groups))

    def __repr__(self):
        return f"({self[0]}, {self[1]})" if self.groups is None else f"Sig({self[0]}, {self[1]}, {self.groups})"


def _groups_of(sig):
    if isinstance(sig, Sig):
        return sig.groups
    if isinstance(sig, dict):
        return sig.get("groups")
    try:
        return sig[2] if len(sig) > 2 else None
    except TypeError:
        return None


# ----- one time signature -----

def why_not(num, den, groups=None):
    """Why a time signature can't be counted, in words; '' when it can."""
    try:
        num, den = int(num), int(den)
    except (TypeError, ValueError):
        return "It needs two numbers, like 3/4."
    if not 1 <= num <= MOST_BEATS:
        return f"The top number is how many beats a bar has: 1 to {MOST_BEATS}."
    if den not in POWERS and den not in IRRATIONAL:
        if den < 1 or den > 64:
            return "The bottom number is 1 to 64: 1, 2, 4, 8, 16, 32 or 64, or a bottom number like 3, 6 or 12."
        return (f"A beat of a whole note divided by {den} is not a whole number of ticks (a quarter note is "
                f"{PPQ} ticks), so its places could not be exact. The bottom numbers that work: "
                f"1, 2, 4, 8, 16, 32 and 64, and {', '.join(str(d) for d in IRRATIONAL[:-1])} and {IRRATIONAL[-1]}.")
    if groups:
        if den not in POWERS:
            return "Groups go with a bottom number of 1, 2, 4, 8, 16, 32 or 64."
        try:
            groups = [int(g) for g in groups]
        except (TypeError, ValueError):
            return "Groups are numbers, like 2+2+3/8."
        if any(g < 1 for g in groups) or sum(groups) != num:
            return "The groups must add up to the top number, like 2+2+3 for seven."
    return ""


def valid(sig):
    """A time signature as Sig(numerator, denominator[, groups]), or None
    when it is not one Sona Studio can count (1 to 32 over 1, 2, 4 ... 64,
    or over a bottom number in IRRATIONAL; groups adding up to the top
    number, over a power of two). (num, den), [num, den], [num, den,
    [groups]] and a Sig are all taken."""
    try:
        num, den = int(sig[0]), int(sig[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    groups = _groups_of(sig)
    if groups is not None and not isinstance(groups, (list, tuple)):
        return None
    if why_not(num, den, groups):
        return None
    groups = tuple(int(g) for g in groups) if groups else None
    if groups and len(groups) == 1:
        groups = None
    plain = Sig(num, den)
    if groups and all(g == 3 for g in groups) and compound(plain):
        groups = None           # 3+3/8 is six-eight: counted the same
    return Sig(num, den, groups)


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
          "sixty": 60, "thirtytwo": 32, "sixtyfour": 64}


def _number(word):
    word = word.replace("-", "")
    if word.isdigit():
        return int(word)
    if word in _WORDS:
        return _WORDS[word]
    for tens in ("twenty", "thirty", "forty", "fifty", "sixty"):
        if word.startswith(tens) and word[len(tens):] in _WORDS and _WORDS[word[len(tens):]] < 10:
            return _WORDS[tens] + _WORDS[word[len(tens):]]
    raise KeyError(word)


def parse_why(text):
    """(the time signature typed, or None; why not, in words). Typed as
    '3/4', '6 8', 'six eight', '3-4', or grouped: '2+2+3/8', '3+2/4',
    '2 + 2 + 3 / 8'."""
    raw = str(text or "").lower().strip()
    if "+" in raw:
        top, slash, bottom = raw.rpartition("/")
        if not slash:
            top, _sp, bottom = raw.rpartition(" ")
        try:
            groups = [_number(g.strip()) for g in top.split("+")]
            den = _number(bottom.strip())
        except KeyError:
            return None, "Type the groups and the bottom number, like 2+2+3/8."
        num = sum(groups)
        why = why_not(num, den, groups)
        return (None, why) if why else (valid((num, den, groups)), "")
    for spaced in ("-", ","):
        raw = raw.replace(spaced, " ") if spaced == "," or "/" in raw or " " in raw.strip() else raw
    bits = [b for b in raw.replace("/", " ").replace("-", " ").split() if b not in ("time", "over")]
    if len(bits) == 3 and bits[0] in ("twenty", "thirty", "sixty") and _WORDS.get(bits[1], 10) < 10:
        bits = [bits[0] + bits[1], bits[2]]
    if len(bits) == 3 and bits[1] in ("twenty", "thirty", "sixty"):
        bits = [bits[0], bits[1] + bits[2]]
    if len(bits) != 2:
        return None, "Type two numbers, like 3/4, or groups, like 2+2+3/8."
    try:
        num, den = (_number(b) for b in bits)
    except KeyError:
        return None, "Type two numbers, like 3/4, or groups, like 2+2+3/8."
    why = why_not(num, den)
    return (None, why) if why else (valid((num, den)), "")


def parse(text):
    """'3/4', '6 8', 'six eight', '3-4' -> (3, 4); '2+2+3/8' -> grouped;
    None if it is not one."""
    return parse_why(text)[0]


def grouped(sig):
    """The groups of a grouped time signature, (2, 2, 3); None for others."""
    return getattr(sig, "groups", None)


def irrational(sig):
    """A bottom number that is not a power of two (4/3, 7/12)."""
    return sig[1] not in POWERS


def unit(sig):
    """The note of the bottom number, in quarter notes: 1 over 4, a half
    over 8, four thirds over 3 (a triplet half note)."""
    return 4.0 / sig[1]


def bar_length(sig):
    """How many beats (quarter notes) a bar has: 3/4 is 3, 7/8 is 3.5."""
    return sig[0] * 4.0 / sig[1]


def compound(sig):
    """6/8, 9/8, 12/8, 15/8 (and over 16, 32, 64): counted in dotted
    beats. Not a grouped one, and not over a bottom number like 12."""
    return (sig[1] >= 8 and sig[1] in POWERS and sig[0] % 3 == 0 and sig[0] >= 6
            and not grouped(sig))


def pulse_starts(sig):
    """Where in a bar each counted beat begins, in quarter notes: in 3/4
    [0, 1, 2]; in 6/8 [0, 1.5]; in 2+2+3/8 the groups, [0, 1, 2]."""
    groups = grouped(sig)
    if groups:
        out, at = [], 0
        for g in groups:
            out.append(at * unit(sig))
            at += g
        return out
    step = pulse_length(sig)
    return [i * step for i in range(pulses(sig))]


def pulse_length(sig):
    """The beat that is counted, in quarter notes: 1 over 4, 2 over 2, a
    half over 8, one and a half in 6/8. A grouped time's groups are not
    all as long: this is its bottom note, as a nudge by a beat moves."""
    return (12.0 if compound(sig) else 4.0) / sig[1]


def pulses(sig):
    """How many beats are counted in a bar: 3 in 3/4, 2 in 6/8, 7 in 7/8,
    3 (the groups) in 2+2+3/8."""
    groups = grouped(sig)
    if groups:
        return len(groups)
    return sig[0] // 3 if compound(sig) else sig[0]


def pulse_sizes(sig):
    """How long each counted beat is, in quarter notes."""
    starts = pulse_starts(sig) + [bar_length(sig)]
    return [b - a for a, b in zip(starts, starts[1:])]


def subdivision(sig):
    """What a beat is divided into when places are counted: in a compound
    or grouped time its bottom note (eighths in 6/8 or 2+2+3/8, quarters
    in 3+2/4); else four parts of a beat over 2 and 4 (eighths, sixteenths),
    two over 8 (sixteenths), and none over 16 and smaller. A bottom number
    like 3 or 12 is divided in four, two or none, so that every part is a
    whole number of ticks."""
    if compound(sig) or grouped(sig):
        return 4.0 / sig[1]
    u = unit(sig)
    if irrational(sig):
        return u / 4 if u >= 1 else (u / 2 if u >= 0.5 else u)
    return min(u, max(0.25, u / 4))


def clicks(sig):
    """Where in a bar the click plays, and how strongly: [(beats from the
    bar's start, level)]. Level 2 is the first beat of the bar (the high
    click), 1 another counted beat, 0 an eighth between them in a
    compound time, or a beat inside a group of a grouped time (the same
    click, quieter)."""
    if compound(sig) or grouped(sig):
        step = unit(sig)
        firsts = {round(s / step) for s in pulse_starts(sig)}
        return [(i * step, 2 if i == 0 else (1 if i in firsts else 0)) for i in range(sig[0])]
    step = pulse_length(sig)
    return [(i * step, 2 if i == 0 else 1) for i in range(sig[0])]


_NUMBERS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
            10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen", 15: "fifteen", 16: "sixteen",
            17: "seventeen", 18: "eighteen", 19: "nineteen"}
for _t, _w in ((20, "twenty"), (30, "thirty"), (40, "forty"), (50, "fifty"), (60, "sixty")):
    _NUMBERS[_t] = _w
    for _k in range(1, 10):
        _NUMBERS[_t + _k] = f"{_w}-{_NUMBERS[_k]}"


def number_word(n):
    return _NUMBERS.get(n, str(n))


def groups_words(groups):
    """'two plus two plus three'."""
    return " plus ".join(number_word(g) for g in groups)


def name(sig):
    """'three-four': said, not written as 3/4, which a screen reader may
    read as a date or a fraction. Grouped: 'seven-eight as two plus two
    plus three'."""
    words = f"{number_word(sig[0])}-{number_word(sig[1])}"
    if grouped(sig):
        words += f" as {groups_words(grouped(sig))}"
    return words


def time_words(sig):
    """'seven-eight time', 'seven-eight time as two plus two plus three'."""
    words = f"{number_word(sig[0])}-{number_word(sig[1])} time"
    if grouped(sig):
        words += f" as {groups_words(grouped(sig))}"
    return words


def written(sig):
    """'3/4', '2+2+3/8', for lists where it is also shown, and to type."""
    if grouped(sig):
        return "+".join(str(g) for g in grouped(sig)) + f"/{sig[1]}"
    return f"{sig[0]}/{sig[1]}"


def as_list(sig):
    """For a file: [7, 8], or [7, 8, [2, 2, 3]] when grouped."""
    return [sig[0], sig[1]] + ([list(grouped(sig))] if grouped(sig) else [])


_PULSE_NAMES = {0.0625: "sixty-fourth note", 0.125: "thirty-second note", 0.25: "sixteenth note",
                0.375: "dotted sixteenth note", 0.5: "eighth note", 0.75: "dotted eighth note", 1.0: "quarter note",
                1.5: "dotted quarter note", 2.0: "half note", 3.0: "dotted half note", 4.0: "whole note",
                6.0: "dotted whole note"}
# A beat over a bottom number that is not a power of two: a tuplet note.
_TUPLET_NAMES = {3: "triplet half note", 6: "triplet quarter note", 12: "triplet eighth note",
                 24: "triplet sixteenth note", 48: "triplet thirty-second note", 5: "quintuplet quarter note",
                 10: "quintuplet eighth note", 20: "quintuplet sixteenth note", 40: "quintuplet thirty-second note"}


def _ordinal(n):
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def unit_name(sig):
    """What the bottom number's note is: 'eighth note', 'triplet quarter
    note', 'a fifteenth of a whole note'."""
    if irrational(sig):
        return _TUPLET_NAMES.get(sig[1], f"{_ordinal(sig[1])} of a whole note")
    return _PULSE_NAMES.get(unit(sig), "beat")


def pulse_name(sig):
    """'dotted quarter note': what the counted beat is."""
    if irrational(sig) or grouped(sig):
        return unit_name(sig)
    return _PULSE_NAMES.get(pulse_length(sig), "beat")


def about(sig):
    """'three beats a bar': how a time signature is counted, in words."""
    n = pulses(sig)
    groups = grouped(sig)
    if groups:
        sizes = [str(g) for g in groups]
        each = unit_name(sig).replace(" note", "") + "s"
        return (f"{n} groups a bar, of {', '.join(sizes[:-1])} and {sizes[-1]} {each}; the click is higher on the "
                f"first of each group")
    if compound(sig):
        dotted = _PULSE_NAMES.get(pulse_length(sig), "beat").replace(" note", "")
        sub = _PULSE_NAMES.get(unit(sig), "part").replace(" note", "") + "s"
        return f"{n} beats a bar, each a {dotted} of three {sub}"
    if irrational(sig):
        return (f"{n} beat{'s' if n != 1 else ''} a bar, each a {unit_name(sig)}: "
                f"{_number_words(bar_length(sig))} quarter notes a bar")
    if sig[1] == 4:
        return f"{n} beat{'s' if n != 1 else ''} a bar"
    return f"{n} beat{'s' if n != 1 else ''} a bar, each a {_PULSE_NAMES.get(pulse_length(sig), 'beat')}"


def _number_words(x):
    """5.333... -> '5 and a third'."""
    whole = int(math.floor(x + 1e-9))
    rest = x - whole
    for value, words in ((0, ""), (1 / 3, " and a third"), (2 / 3, " and two thirds"), (0.5, " and a half"),
                         (0.25, " and a quarter"), (0.75, " and three quarters"), (0.2, " and a fifth"),
                         (0.4, " and two fifths"), (0.6, " and three fifths"), (0.8, " and four fifths")):
        if abs(rest - value) < 1e-6:
            return f"{whole}{words}" if whole or not words else words[5:]
    return f"{round(x, 3):g}"


# Grouped time signatures to choose from: (written, where it is heard).
GROUPED_COMMON = [
    ("2+2+3/8", "Balkan, as in a Bulgarian rachenitsa"),
    ("3+2+2/8", "Balkan, as in a Macedonian lesnoto"),
    ("2+3+2/8", "seven in the middle"),
    ("3+3+2/8", "the tresillo feel of Latin music and pop"),
    ("2+3/8", "five, short then long"),
    ("3+2/8", "five, long then short"),
    ("3+2/4", "jazz in five, as in Take Five"),
    ("2+3/4", "five, two then three"),
    ("2+2+2+3/8", "Turkish aksak, as in Blue Rondo a la Turk"),
    ("2+2+3+2+2/8", "Balkan eleven, as in a kopanitsa"),
    ("3+3+3+2+2/8", "thirteen, Balkan"),
    ("4+3/8", "progressive rock in seven"),
    ("3+3+2+2+2/8", "Balkan twelve, as in a Bulgarian dance"),
]


def grouped_choices():
    """[(Sig, written, where it is heard)] of GROUPED_COMMON."""
    return [(parse(w), w, where) for w, where in GROUPED_COMMON]


# ----- a song's time signatures -----

class Meter:
    """The time signatures of one song. Changing them in place keeps the
    object, so whatever holds it (the window, through follow()) sees the
    change."""

    def __init__(self, changes=None):
        self.set(changes or [])

    def set(self, changes):
        """changes: [(bar, (num, den))] or [(bar, num, den)], in any order.
        The first is at bar 1 (four-four when none is); one that is the
        same as the bar before it is left out."""
        found = {}
        for c in changes:
            if len(c) == 4:
                bar, sig = c[0], (c[1], c[2], c[3])
            elif len(c) == 3:
                bar, sig = c[0], (c[1], c[2])
            else:
                bar, sig = c
            sig = valid(sig)
            try:
                bar = int(bar)
            except (TypeError, ValueError):
                continue
            if sig is None or bar < 1:
                continue
            found[bar] = sig
        if 1 not in found:
            found[1] = DEFAULT
        out = []
        for bar in sorted(found):
            if not out or out[-1][1] != found[bar]:
                out.append((bar, found[bar]))
        self.changes = out
        # Where each one begins, in beats.
        self._beats = []
        beat = 0.0
        for i, (bar, sig) in enumerate(out):
            if i:
                prev_bar, prev_sig = out[i - 1]
                beat += (bar - prev_bar) * bar_length(prev_sig)
            self._beats.append(beat)
        return self

    def copy(self):
        return Meter(list(self.changes))

    def plain(self):
        """All four-four, as every song was before time signatures."""
        return self.changes == [(1, DEFAULT)]

    def __eq__(self, other):
        return isinstance(other, Meter) and self.changes == other.changes

    def __repr__(self):
        return f"Meter({self.changes!r})"

    # ----- where -----
    def _index_bar(self, bar):
        i = 0
        for k, (b, _sig) in enumerate(self.changes):
            if b <= bar:
                i = k
        return i

    def _index_beat(self, beat):
        i = 0
        for k, start in enumerate(self._beats):
            if start <= beat + EPS:
                i = k
        return i

    def sig_at_bar(self, bar):
        return self.changes[self._index_bar(bar)][1]

    def bar_start(self, bar):
        """The beat a bar begins on (bar 1 is beat 0; bar 0 is the bar
        before the song, of the first time signature)."""
        i = self._index_bar(bar)
        first_bar, sig = self.changes[i]
        return self._beats[i] + (bar - first_bar) * bar_length(sig)

    def bar_of(self, beat):
        """The number of the bar a beat is in (0 and less before the song)."""
        i = self._index_beat(beat)
        first_bar, sig = self.changes[i]
        return first_bar + int(math.floor((beat - self._beats[i]) / bar_length(sig) + EPS))

    def bar_start_of(self, beat):
        """The first beat of the bar a beat is in."""
        return self.bar_start(self.bar_of(beat))

    def bar_length_at(self, bar):
        return bar_length(self.sig_at_bar(bar))

    def sig_at(self, beat):
        return self.sig_at_bar(self.bar_of(beat))

    def ceil_bar(self, beat):
        """The first bar line at or after a beat."""
        bar = self.bar_of(beat)
        start = self.bar_start(bar)
        return start if beat <= start + EPS else self.bar_start(bar + 1)

    def on_bar_line(self, beat):
        return abs(self.bar_start_of(beat) - beat) < 1e-4

    def bars_from(self, start, count):
        """The beat count bars after the bar line at "start" end on."""
        bar = self.bar_of(start)
        return self.bar_start(bar + int(count))

    def bar_count(self, start, end):
        """How many bars from the bar line at "start" to the bar line at
        "end" (a whole number when both are bar lines)."""
        return self.bar_of(end - 1e-3) - self.bar_of(start) + 1 if end > start + EPS else 0

    def locate(self, beat):
        """Where a beat is, as counted: (bar, the counted beat (1 on), the
        part of that beat it is in (0 on, in subdivisions), how many
        subdivisions a beat has, how far past that subdivision (beats))."""
        bar = self.bar_of(beat)
        sig = self.sig_at_bar(bar)
        within = max(0.0, beat - self.bar_start(bar))
        starts = pulse_starts(sig)
        sizes = pulse_sizes(sig)
        pulse = 0
        for idx, st in enumerate(starts):
            if st <= within + EPS:
                pulse = idx
        rest = max(0.0, within - starts[pulse])
        plen = sizes[pulse]
        sub = subdivision(sig)
        subs = max(1, int(round(plen / sub)))
        part = min(subs - 1, int(math.floor(rest / sub + EPS)))
        return bar, pulse + 1, part, subs, rest - part * sub

    def beat_at(self, bar, pulse=1, part=0):
        """The beat of a bar's counted beat (and a part of it)."""
        sig = self.sig_at_bar(bar)
        starts = pulse_starts(sig)
        idx = max(0, min(len(starts) - 1, int(pulse) - 1))
        return self.bar_start(bar) + starts[idx] + part * subdivision(sig)

    def pulse_line(self, beat, direction):
        """The next counted beat after (direction 1) or the one before
        (-1) a beat: Control+Left and Right in Song."""
        if direction > 0:
            bar = self.bar_of(beat)
            sig = self.sig_at_bar(bar)
            start = self.bar_start(bar)
            for s in pulse_starts(sig):
                pos = start + s
                if pos > beat + EPS:
                    return pos
            return self.bar_start(bar + 1)
        bar = self.bar_of(beat - 1e-3)
        sig = self.sig_at_bar(bar)
        start = self.bar_start(bar)
        best = start
        for s in pulse_starts(sig):
            pos = start + s
            if pos <= beat - 1e-3 + EPS:
                best = pos
        return best

    def snap(self, beat, grid):
        """A beat on the nearest line of a grid ("grid" beats apart),
        counted from the start of its bar, so the grid always meets the
        bar lines."""
        start = self.bar_start_of(beat)
        return start + round((beat - start) / grid) * grid

    # ----- for the engine -----
    def engine(self):
        """What the engine is told, for the click: [{"beat" (where this
        time signature begins), "bar_beats", "clicks": [[offset, level]]}]."""
        return [{"beat": start, "bar_beats": bar_length(sig), "clicks": [[o, lvl] for o, lvl in clicks(sig)]}
                for (_bar, sig), start in zip(self.changes, self._beats)]

    # ----- song files -----
    def to_json(self):
        out = []
        for bar, sig in self.changes:
            entry = {"bar": bar, "num": sig[0], "den": sig[1]}
            if grouped(sig):
                entry["groups"] = list(grouped(sig))
            out.append(entry)
        return out

    @classmethod
    def from_json(cls, data):
        """From a song file; four-four for anything that is not there or
        damaged."""
        changes = []
        for c in data if isinstance(data, list) else []:
            if isinstance(c, dict) and not isinstance(c.get("bar"), bool):
                g = c.get("groups")
                sig = (c.get("num"), c.get("den"), g) if g else (c.get("num"), c.get("den"))
                changes.append((c.get("bar"), sig))
        return cls(changes)

    # ----- changing (the song keeps it for undo) -----
    def _expand(self, upto):
        """The time signature of each bar from 1 to "upto"."""
        out = []
        for bar in range(1, max(1, int(upto)) + 1):
            out.append(self.sig_at_bar(bar))
        return out

    def _last_bar(self):
        return self.changes[-1][0]

    def _compress(self, per_bar):
        changes = [(i + 1, sig) for i, sig in enumerate(per_bar) if i == 0 or sig != per_bar[i - 1]]
        self.set(changes)

    def set_from(self, bar, sig):
        """From this bar on (until the next change after it), the bars are
        in this time signature."""
        sig = valid(sig)
        bar = max(1, int(bar))
        later = [c for c in self.changes if c[0] > bar]
        until = later[0][0] if later else None
        keep = [c for c in self.changes if c[0] < bar]
        new = keep + [(bar, sig)]
        if until is not None:
            new += later
        self.set(new)

    def sigs(self, bar, count):
        """The time signature of each of so many bars from this one."""
        return [self.sig_at_bar(b) for b in range(bar, bar + int(count))]

    def insert(self, bar, sigs):
        """Bars of these time signatures put in before bar "bar": it and
        those after it move later, each keeping its own."""
        bar = max(1, int(bar))
        per_bar = self._expand(max(self._last_bar(), bar))
        per_bar[bar - 1:bar - 1] = list(sigs)
        self._compress(per_bar)

    def delete(self, bar, count):
        """So many bars taken out from bar "bar": those after move earlier,
        each keeping its own time signature."""
        bar, count = max(1, int(bar)), max(0, int(count))
        per_bar = self._expand(max(self._last_bar(), bar + count) + 1)
        del per_bar[bar - 1:bar - 1 + count]
        self._compress(per_bar)

    def describe(self):
        """'four-four' or 'four-four, three-four from bar 9'."""
        first = name(self.changes[0][1])
        rest = [f"{name(sig)} from bar {bar}" for bar, sig in self.changes[1:]]
        return ", ".join([first] + rest)


# ----- the one the window is showing -----

_default = Meter()
_follow = None


def follow(get):
    """The window says where to find its song's time signatures (a
    function giving the Meter); words with no song at hand count with
    that one."""
    global _follow
    _follow = get


def use(m):
    """Count with these time signatures (tests, and a song with no window)."""
    follow((lambda: m) if m is not None else None)


def current():
    if _follow is not None:
        try:
            got = _follow()
        except Exception:      # (a window being made has no song yet)
            got = None
        if isinstance(got, Meter):
            return got
    return _default
