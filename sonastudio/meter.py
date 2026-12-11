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
DENOMINATORS = (2, 4, 8, 16)
MOST_BEATS = 16         # the most beats a bar may have (the numerator)

# The ones offered first, in the order musicians reach for them.
COMMON = [(4, 4), (3, 4), (2, 4), (6, 8), (12, 8), (9, 8), (2, 2), (5, 4), (7, 8), (5, 8), (3, 8), (6, 4),
          (7, 4), (3, 2)]


# ----- one time signature -----

def valid(sig):
    """A time signature as (numerator, denominator), or None when it is
    not one Sona Studio has (1 to 16 over 2, 4, 8 or 16)."""
    try:
        num, den = int(sig[0]), int(sig[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    if not 1 <= num <= MOST_BEATS or den not in DENOMINATORS:
        return None
    return (num, den)


def parse(text):
    """'3/4', '6 8', 'six eight', '3-4' -> (3, 4); None if it is not one."""
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
             "sixteen": 16}
    bits = [b for b in str(text or "").lower().replace("/", " ").replace("-", " ").replace(",", " ").split()
            if b not in ("time", "over")]
    if len(bits) != 2:
        return None
    try:
        nums = [int(b) if b.isdigit() else words[b] for b in bits]
    except KeyError:
        return None
    return valid(nums)


def bar_length(sig):
    """How many beats (quarter notes) a bar has: 3/4 is 3, 7/8 is 3.5."""
    return sig[0] * 4.0 / sig[1]


def compound(sig):
    """6/8, 9/8, 12/8, 15/8 (and over 16): counted in dotted beats."""
    return sig[1] >= 8 and sig[0] % 3 == 0 and sig[0] >= 6


def pulse_length(sig):
    """The beat that is counted, in quarter notes: 1 over 4, 2 over 2, a
    half over 8, one and a half in 6/8."""
    return (12.0 if compound(sig) else 4.0) / sig[1]


def pulses(sig):
    """How many beats are counted in a bar: 3 in 3/4, 2 in 6/8, 7 in 7/8."""
    return sig[0] // 3 if compound(sig) else sig[0]


def subdivision(sig):
    """What a beat is divided into when places are counted: in a compound
    time its three eighths (over 16, sixteenths); else four parts of a
    beat over 2 and 4 (eighths, sixteenths), two over 8 (sixteenths), and
    none over 16."""
    if compound(sig):
        return 4.0 / sig[1]
    return max(0.25, pulse_length(sig) / 4)


def clicks(sig):
    """Where in a bar the click plays, and how strongly: [(beats from the
    bar's start, level)]. Level 2 is the first beat of the bar (the high
    click), 1 another counted beat, 0 an eighth between them in a
    compound time (the same click, quieter)."""
    if compound(sig):
        step = 4.0 / sig[1]
        per = 3
        return [(i * step, 2 if i == 0 else (1 if i % per == 0 else 0)) for i in range(sig[0])]
    step = pulse_length(sig)
    return [(i * step, 2 if i == 0 else 1) for i in range(sig[0])]


_NUMBERS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
            10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen", 15: "fifteen", 16: "sixteen"}


def name(sig):
    """'three-four': said, not written as 3/4, which a screen reader may
    read as a date or a fraction."""
    return f"{_NUMBERS.get(sig[0], sig[0])}-{_NUMBERS.get(sig[1], sig[1])}"


def written(sig):
    """'3/4', for lists where it is also shown."""
    return f"{sig[0]}/{sig[1]}"


_PULSE_NAMES = {0.25: "sixteenth note", 0.5: "eighth note", 0.75: "dotted eighth note", 1.0: "quarter note",
                1.5: "dotted quarter note", 2.0: "half note", 3.0: "dotted half note", 6.0: "dotted whole note"}


def pulse_name(sig):
    """'dotted quarter note': what the counted beat is."""
    return _PULSE_NAMES.get(pulse_length(sig), "beat")


def about(sig):
    """'three beats a bar': how a time signature is counted, in words."""
    n = pulses(sig)
    if compound(sig):
        sub = "eighths" if sig[1] == 8 else "sixteenths"
        return f"{n} beats a bar, each a dotted {'quarter' if sig[1] == 8 else 'eighth'} of three {sub}"
    if sig[1] == 4:
        return f"{n} beat{'s' if n != 1 else ''} a bar"
    return f"{n} beat{'s' if n != 1 else ''} a bar, each a {_PULSE_NAMES.get(pulse_length(sig), 'beat')}"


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
            if len(c) == 3:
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
        plen, sub = pulse_length(sig), subdivision(sig)
        pulse = min(pulses(sig) - 1, int(math.floor(within / plen + EPS)))
        rest = within - pulse * plen
        part = int(math.floor(rest / sub + EPS))
        subs = max(1, int(round(plen / sub)))
        part = min(part, subs - 1)
        return bar, pulse + 1, part, subs, rest - part * sub

    def beat_at(self, bar, pulse=1, part=0):
        """The beat of a bar's counted beat (and a part of it)."""
        sig = self.sig_at_bar(bar)
        return self.bar_start(bar) + (pulse - 1) * pulse_length(sig) + part * subdivision(sig)

    def pulse_line(self, beat, direction):
        """The next counted beat after (direction 1) or the one before
        (-1) a beat: Control+Left and Right in Song."""
        if direction > 0:
            bar = self.bar_of(beat)
            sig = self.sig_at_bar(bar)
            start = self.bar_start(bar)
            step = pulse_length(sig)
            k = math.floor((beat - start) / step + EPS) + 1
            nxt = start + k * step
            end = self.bar_start(bar + 1)
            return min(nxt, end) if nxt < end - EPS else end
        bar = self.bar_of(beat - 1e-3)
        sig = self.sig_at_bar(bar)
        start = self.bar_start(bar)
        step = pulse_length(sig)
        k = math.floor((beat - 1e-3 - start) / step + EPS)
        return max(start, start + k * step)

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
        return [{"bar": bar, "num": sig[0], "den": sig[1]} for bar, sig in self.changes]

    @classmethod
    def from_json(cls, data):
        """From a song file; four-four for anything that is not there or
        damaged."""
        changes = []
        for c in data if isinstance(data, list) else []:
            if isinstance(c, dict) and not isinstance(c.get("bar"), bool):
                changes.append((c.get("bar"), (c.get("num"), c.get("den"))))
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
