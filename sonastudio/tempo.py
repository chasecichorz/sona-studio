"""Tempo changes: a song's tempo may change at any bar or beat, at once or
gradually (a ramp: faster or slower over some bars). No window here, so
the tests try it all (checks/studio-tempo-test.py).

Places in a song are beats (quarter notes) from its start (song.py), and
a tempo is quarter notes a minute, 20 to 400, to a hundredth (92.5). A
song has its first tempo (Song.tempo, the Tempo box) and may have changes
after it ("changes"), each {"beat", "bpm", "ramp"}:

    {"beat": 64, "bpm": 128}                at bar 17 (in four-four) the
                                            tempo is 128, at once
    {"beat": 56, "bpm": 80, "ramp": 8}      from bar 15 the tempo goes
                                            gradually from what it was to
                                            80, over 8 beats (2 bars);
                                            then it stays at 80

A ramp starts from the tempo just before it (the first tempo, or where
the change before it left off) and goes in a straight line, beat by beat,
to its tempo. When the next change comes before a ramp is over, the ramp
stops there, at the tempo it had reached. A ramp may start at beat 0 (the
song begins at its first tempo and speeds up or slows down from there);
a change at once at beat 0 is the first tempo itself.

How time is counted (steps()). A ramp is played as a staircase of small
steps, four to a beat, each at the tempo the straight line has in its
middle; everything else is at one tempo. The sound engine is given the
same steps (engine()), so the window and the engine agree on where every
beat is, to the sample. seconds_at() and beat_at() turn places into
seconds and back by these steps; before the start of the song (the
count-in) it is the first tempo.

Song files keep the first tempo as "tempo" (as always) and the changes as
"tempo_changes": [{"beat", "bpm", "ramp" (only for a ramp)}], only when
there are any, so an old song is written as it always was.
"""

import bisect
import math

LOWEST, HIGHEST = 20, 400
STEP = 0.25             # a ramp's steps, in beats
EPS = 1e-6


def tidy(bpm):
    """A tempo as a song keeps it: 20 to 400, to a hundredth; a whole
    number is an int (110, not 110.0)."""
    try:
        bpm = float(bpm)
    except (TypeError, ValueError):
        return None
    if math.isnan(bpm) or math.isinf(bpm):
        return None
    bpm = max(LOWEST, min(HIGHEST, round(bpm, 2)))
    return int(bpm) if abs(bpm - round(bpm)) < 1e-9 else bpm


def number(bpm):
    """'110', '92.5', '92.25': as it is said and shown."""
    bpm = tidy(bpm)
    if bpm is None:
        return ""
    return str(bpm) if isinstance(bpm, int) else f"{bpm:.2f}".rstrip("0").rstrip(".")


def parse(text):
    """'92.5', '92,5', '128 bpm' -> a tempo, or None."""
    text = str(text or "").strip().lower().replace(",", ".")
    for word in ("beats a minute", "beats per minute", "bpm"):
        text = text.replace(word, "")
    try:
        value = float(text.strip())
    except ValueError:
        return None
    if not LOWEST <= value <= HIGHEST:
        return None
    return tidy(value)


def _lerp(a, b, f):
    return a + (b - a) * f


class TempoMap:
    """The tempos of one song: its first tempo and its changes."""

    def __init__(self, first=110, changes=()):
        self.first = tidy(first) or 110
        self.set(changes)

    # ----- what there is -----
    def set(self, changes, first=None):
        """changes: [{"beat", "bpm", "ramp"}] in any order. One at once at
        beat 0 becomes the first tempo; two at one beat: the last wins."""
        if first is not None:
            self.first = tidy(first) or self.first
        found = {}
        for c in changes or ():
            if not isinstance(c, dict):
                continue
            try:
                beat = round(float(c.get("beat")), 6)
                ramp = max(0.0, round(float(c.get("ramp") or 0), 6))
            except (TypeError, ValueError):
                continue
            bpm = tidy(c.get("bpm"))
            if bpm is None or beat < -EPS or math.isnan(beat) or math.isinf(beat) or math.isinf(ramp):
                continue
            beat = max(0.0, beat)
            if beat < EPS and ramp < EPS:
                self.first = bpm
                found.pop(0.0, None)
                continue
            found[beat] = {"beat": _whole(beat), "bpm": bpm, **({"ramp": _whole(ramp)} if ramp > EPS else {})}
        self.changes = [found[b] for b in sorted(found)]
        self._steps = None
        return self

    def copy(self):
        return TempoMap(self.first, [dict(c) for c in self.changes])

    def plain(self):
        """One tempo for the whole song, as every song was before."""
        return not self.changes

    def __eq__(self, other):
        return isinstance(other, TempoMap) and self.first == other.first and self.changes == other.changes

    def __repr__(self):
        return f"TempoMap({self.first!r}, {self.changes!r})"

    def change_at(self, beat):
        return next((c for c in self.changes if abs(c["beat"] - beat) < 1e-4), None)

    def index_before(self, beat):
        """The index of the last change at or before a beat, -1 for none."""
        i = -1
        for k, c in enumerate(self.changes):
            if c["beat"] <= beat + 1e-4:
                i = k
        return i

    def next_after(self, beat):
        return next((c for c in self.changes if c["beat"] > beat + 1e-4), None)

    # ----- the steps the tempo goes in -----
    def steps(self):
        """[(beat, bpm, in_ramp)]: from each beat on, this tempo, until
        the next. The first is at beat 0."""
        if self._steps is not None:
            return self._steps
        out = [(0.0, float(self.first), False)]
        now = float(self.first)
        for i, c in enumerate(self.changes):
            start = float(c["beat"])
            following = float(self.changes[i + 1]["beat"]) if i + 1 < len(self.changes) else math.inf
            ramp = float(c.get("ramp") or 0)
            if ramp < EPS:
                out.append((start, float(c["bpm"]), False))
                now = float(c["bpm"])
                continue
            n = max(1, int(math.ceil(ramp / STEP - EPS)))
            step = ramp / n
            begin = now
            for k in range(n):
                a = start + k * step
                if a >= following - EPS:
                    break
                b = min(a + step, following)
                mid = (a + b) / 2
                out.append((a, round(_lerp(begin, float(c["bpm"]), (mid - start) / ramp), 6), True))
            end = start + ramp
            if end < following - EPS:
                out.append((end, float(c["bpm"]), False))
                now = float(c["bpm"])
            else:
                now = _lerp(begin, float(c["bpm"]), (following - start) / ramp)
        # One tempo per beat: a later step at the same beat wins, and a
        # step at the tempo already playing is no step.
        merged = []
        for beat, bpm, ramp in out:
            if merged and abs(merged[-1][0] - beat) < EPS:
                merged[-1] = (merged[-1][0], bpm, ramp)
            elif merged and abs(merged[-1][1] - bpm) < 1e-9:
                continue
            else:
                merged.append((beat, bpm, ramp))
        # Where each step begins, in seconds.
        self._starts = [b for b, _t, _r in merged]
        self._seconds = [0.0]
        for (b0, t0, _r0), (b1, _t1, _r1) in zip(merged, merged[1:]):
            self._seconds.append(self._seconds[-1] + (b1 - b0) * 60.0 / t0)
        self._steps = merged
        return merged

    def seconds_at(self, beat):
        """Seconds from the start of the song to a beat (before the start,
        at the first tempo)."""
        steps = self.steps()
        beat = float(beat)
        if beat <= 0:
            return beat * 60.0 / steps[0][1]
        i = bisect.bisect_right(self._starts, beat) - 1
        return self._seconds[i] + (beat - steps[i][0]) * 60.0 / steps[i][1]

    def beat_at(self, seconds):
        """The beat heard so many seconds from the start of the song."""
        steps = self.steps()
        seconds = float(seconds)
        if seconds <= 0:
            return seconds * steps[0][1] / 60.0
        i = bisect.bisect_right(self._seconds, seconds) - 1
        return steps[i][0] + (seconds - self._seconds[i]) * steps[i][1] / 60.0

    def seconds_between(self, a, b):
        return self.seconds_at(b) - self.seconds_at(a)

    def beats_after(self, start, seconds):
        """How many beats so many seconds take from a beat on."""
        return self.beat_at(self.seconds_at(start) + seconds) - start

    def bpm_at(self, beat):
        """The tempo at a beat, as the straight line of a ramp has it there
        (what is said; the sound goes by steps())."""
        beat = float(beat)
        now = float(self.first)
        for i, c in enumerate(self.changes):
            start = float(c["beat"])
            if beat < start - EPS:
                break
            following = float(self.changes[i + 1]["beat"]) if i + 1 < len(self.changes) else math.inf
            ramp = float(c.get("ramp") or 0)
            if ramp < EPS:
                now = float(c["bpm"])
                continue
            begin = now
            upto = min(beat, following, start + ramp)
            now = _lerp(begin, float(c["bpm"]), (upto - start) / ramp)
            if upto >= start + ramp - EPS:
                now = float(c["bpm"])
            if beat < following - EPS:
                break
        return round(now, 2)

    def bpm_before(self, beat):
        """The tempo just before a beat (where a ramp from there starts)."""
        return self.bpm_at(beat - 1e-4) if beat > 1e-4 else float(self.first)

    def ramp_at(self, beat):
        """The ramp a beat is inside: (its change, where it started, where
        it ends), or None."""
        for i, c in enumerate(self.changes):
            ramp = float(c.get("ramp") or 0)
            if ramp < EPS:
                continue
            following = float(self.changes[i + 1]["beat"]) if i + 1 < len(self.changes) else math.inf
            end = min(c["beat"] + ramp, following)
            if c["beat"] - EPS <= beat < end - EPS:
                return c, c["beat"], end
        return None

    def ramp_end(self, c):
        """Where a change's ramp is over (cut short by the next change)."""
        i = self.changes.index(c)
        following = self.changes[i + 1]["beat"] if i + 1 < len(self.changes) else math.inf
        return min(c["beat"] + float(c.get("ramp") or 0), following)

    def lowest_highest(self):
        bpms = [self.first] + [c["bpm"] for c in self.changes]
        return min(bpms), max(bpms)

    def pieces(self, a, b):
        """The stretch of beats from a to b cut where the tempo changes,
        for recorded loops that follow the tempo (song.py): [(from, to,
        bpm)], each at one tempo. Inside a ramp, a piece is a beat at
        most, at the tempo that fills it exactly, so every beat lands
        where it should."""
        steps = self.steps()
        a, b = float(a), float(b)
        cuts = [a] + [s for s, _t, _r in steps if a + EPS < s < b - EPS] + [b]
        out = []
        for x, y in zip(cuts, cuts[1:]):
            i = bisect.bisect_right(self._starts, x + EPS) - 1
            in_ramp = steps[max(0, i)][2]
            if not in_ramp:
                out.append([x, y, steps[max(0, i)][1]])
                continue
            # A ramp's steps are joined into pieces of up to a beat.
            if out and out[-1][3:] == ["ramp"] and y - out[-1][0] <= 1.0 + EPS:
                out[-1][1] = y
            else:
                out.append([x, y, 0.0, "ramp"])
        result = []
        for p in out:
            x, y = p[0], p[1]
            bpm = (y - x) * 60.0 / self.seconds_between(x, y) if len(p) > 3 else p[2]
            if result and len(p) == 3 and abs(result[-1][2] - bpm) < 1e-9:
                result[-1] = (result[-1][0], y, bpm)
            else:
                result.append((x, y, bpm))
        return result

    # ----- for the engine -----
    def engine(self):
        """[[beat, bpm]]: the steps, for the engine's tempo sequence."""
        return [[round(b, 6), round(t, 6)] for b, t, _r in self.steps()]

    # ----- song files -----
    def to_json(self):
        return [dict(c) for c in self.changes]

    # ----- changing (the song keeps it for undo) -----
    def put(self, beat, bpm, ramp=0.0):
        """A change at a beat (replacing one there)."""
        rest = [c for c in self.changes if abs(c["beat"] - beat) >= 1e-4]
        self.set(rest + [{"beat": beat, "bpm": bpm, "ramp": ramp}])

    def remove(self, beat):
        self.set([c for c in self.changes if abs(c["beat"] - beat) >= 1e-4])

    def insert(self, at, beats):
        """Bars put in at "at": changes from there on move later; a ramp
        running across "at" grows by them, so it still ends where it did
        in the music."""
        out = []
        for c in self.changes:
            c = dict(c)
            if c["beat"] >= at - EPS:
                c["beat"] = _whole(c["beat"] + beats)
            elif c.get("ramp") and c["beat"] + c["ramp"] > at + EPS:
                c["ramp"] = _whole(c["ramp"] + beats)
            out.append(c)
        self.set(out)

    def delete(self, a, b):
        """The beats from a to b taken out: changes after move earlier. The
        tempo after the gap stays what it was at b: the last change inside
        moves to a (a ramp inside goes, its tempo kept). A ramp running
        into the gap is cut to end at a."""
        at_b = self.bpm_at(b)
        inside = [c for c in self.changes if a - EPS <= c["beat"] < b - EPS]
        out = []
        for c in self.changes:
            c = dict(c)
            if c["beat"] < a - EPS:
                if c.get("ramp") and c["beat"] + c["ramp"] > a + EPS:
                    end = c["beat"] + c["ramp"]
                    if end <= b + EPS:
                        # Cut where the gap begins, at the tempo it had reached there.
                        c["bpm"] = tidy(self.bpm_at(a))
                        c["ramp"] = _whole(a - c["beat"])
                    else:
                        c["ramp"] = _whole(c["ramp"] - (b - a))
                out.append(c)
            elif c["beat"] >= b - EPS:
                c["beat"] = _whole(c["beat"] - (b - a))
                out.append(c)
        if inside:
            before = TempoMap(self.first, [c for c in out if c["beat"] < a - EPS]).bpm_at(a)
            if abs(before - at_b) > 0.005 and not any(abs(c["beat"] - a) < EPS for c in out):
                out.append({"beat": a, "bpm": tidy(at_b)})
        self.set(out)

    def cut(self, a, b):
        """The changes from a to b, counted from a, for copying bars, and
        the tempo at a."""
        return self.bpm_at(a), [dict(c, beat=_whole(c["beat"] - a)) for c in self.changes if a - EPS <= c["beat"] < b - EPS]


def _whole(x):
    x = float(x)
    return int(round(x)) if abs(x - round(x)) < EPS else round(x, 6)


def as_map(tempo):
    """A TempoMap from a TempoMap or a plain number of beats a minute."""
    if isinstance(tempo, TempoMap):
        return tempo
    return TempoMap(tempo if tempo else 110)


def span(tempo, at, a, b):
    """Seconds from beat at+a to beat at+b; tempo is a TempoMap or a plain
    number (then "at" does not matter)."""
    if isinstance(tempo, TempoMap):
        return tempo.seconds_between(at + a, at + b)
    return (b - a) * 60.0 / float(tempo)


def beats_for(tempo, at, seconds):
    """How many beats so many seconds take from beat "at" on."""
    if isinstance(tempo, TempoMap):
        return tempo.beats_after(at, seconds)
    return float(seconds) * float(tempo) / 60.0


def bpm_at(tempo, beat):
    return tempo.bpm_at(beat) if isinstance(tempo, TempoMap) else float(tempo)


def read(data):
    """The changes from a song file (damaged ones left out)."""
    return TempoMap(110, data if isinstance(data, list) else []).changes


# ----- recorded loops that follow the tempo -----

def split_clip(clip, tempo):
    """A recorded loop that follows the tempo, as the engine is given it
    (Song.engine_clip), cut where the tempo changes: each piece is
    stretched to its own tempo ("song_bpm") and begins at its place in
    the loop ("offset", seconds at that tempo). With one tempo it is as
    it always was. Returns a list of clips."""
    audio = clip.get("audio") if isinstance(clip, dict) else None
    if not isinstance(audio, dict):
        return [clip]
    into = float(audio.pop("into_beats", 0.0) or 0.0)
    if not audio.get("stretch") or not isinstance(tempo, TempoMap) or tempo.plain():
        return [clip]
    start, length = float(clip["start"]), float(clip["length"])
    once = float(audio.get("beats") or 0)
    parts = tempo.pieces(start, start + length)
    out = []
    for n, (a, b, bpm) in enumerate(parts):
        piece = dict(clip, start=_whole(a), length=round(b - a, 9))
        au = dict(audio, song_bpm=round(bpm, 6))
        where = (into + a - start) % once if once > 0 else 0.0
        au.pop("offset", None)
        if where > 1e-6 and once - where > 1e-6:
            au["offset"] = round(where * 60.0 / bpm, 9)
        if n > 0:
            au.pop("fade_in", None)
        if n < len(parts) - 1:
            au.pop("fade_out", None)
        piece["audio"] = au
        out.append(piece)
    return out


# ----- words (what is said; words.py says it in the words chosen) -----

def over_words(m, beat, ramp):
    """How long a ramp takes: '4 bars' when it starts and ends on bar
    lines, else '6 beats' (quarter notes)."""
    end = beat + ramp
    if m.on_bar_line(beat) and m.on_bar_line(end):
        n = m.bar_count(beat, end)
        return f"{n} bar{'s' if n != 1 else ''}"
    n = number(ramp) if ramp >= LOWEST else (str(int(ramp)) if abs(ramp - round(ramp)) < EPS else f"{ramp:g}")
    return f"{n} beat{'s' if abs(ramp - 1) > EPS else ''}"


def change_words(song, c, with_place=True):
    """'Bar 17: up to 128 beats a minute', 'Bar 15: slowing down to 80
    beats a minute over 4 bars'."""
    from . import words as musical
    from .song import place_words
    tmap = song.tempos
    before = tmap.bpm_before(c["beat"])
    ramp = float(c.get("ramp") or 0)
    over = over_words(song.meter, c["beat"], ramp) if ramp > EPS else None
    said = musical.tempo_change(before, c["bpm"], over, tmap.first)
    if ramp > EPS and tmap.ramp_end(c) < c["beat"] + ramp - EPS:
        said += f", cut short by the next change at {place_words(tmap.ramp_end(c), False, song.meter)}"
    return f"{place_words(c['beat'], True, song.meter)}: {said}" if with_place else said


def here_words(song, beat):
    """The tempo at a place, for T and the status line: '110 beats a
    minute', or in a ramp 'slowing down, now 104.5 beats a minute, to 80
    by bar 19'; with what comes next: ', next: Bar 25: up to 128 beats a
    minute'."""
    from . import words as musical
    from .song import place_words
    tmap = song.tempos
    ramp = tmap.ramp_at(beat)
    if ramp is not None:
        c, _start, end = ramp
        target = c["bpm"] if end >= c["beat"] + float(c["ramp"]) - EPS else tmap.bpm_at(end)
        said = musical.tempo_in_ramp(tmap.bpm_at(beat), target, place_words(end, False, song.meter))
    else:
        said = musical.tempo(tmap.bpm_at(beat))
    following = tmap.next_after(beat)
    if following is not None and (ramp is None or following is not ramp[0]):
        then = change_words(song, following)
        said += f"; next, {then[0].lower()}{then[1:]}"
    return said


# ----- changing the song (with undo) -----

def put_change(song, beat, bpm, ramp=0.0):
    """Shift+T: a change at a beat, at once (ramp 0) or gradual over
    "ramp" beats; at beat 0 at once, the song's own tempo. Returns the
    words to say."""
    from .song import MAX_BARS, place_words
    bpm = tidy(bpm)
    if bpm is None:
        return f"That is not a tempo. Type a number from {LOWEST} to {HIGHEST}, like 92.5."
    beat = max(0.0, float(beat))
    ramp = max(0.0, float(ramp or 0))
    limit = song.meter.bar_start(MAX_BARS + 1)
    if beat + ramp > limit:
        ramp = max(0.0, limit - beat)
    tmap = song.tempos
    where = place_words(beat, False, song.meter)
    if beat < EPS and ramp < EPS:
        if bpm == tmap.first and not tmap.change_at(0):
            return f"The song's tempo is {number(bpm)} already."
        song.change(f"tempo {number(tmap.first)} to {number(bpm)}")
        tmap.remove(0)
        tmap.set(tmap.changes, first=bpm)
        return f"The song's tempo, from the start: {number(bpm)} beats a minute."
    had = tmap.change_at(beat)
    if had is not None and had["bpm"] == bpm and abs(float(had.get("ramp") or 0) - ramp) < EPS:
        return "The tempo change is as it was."
    if had is None and ramp < EPS and abs(tmap.bpm_at(beat) - bpm) < 0.005 and tmap.ramp_at(beat) is None:
        return f"The tempo at {where} is {number(bpm)} already."
    song.change(f"tempo change at {where}" if had is None else f"the tempo change at {where}")
    tmap.put(beat, bpm, ramp)
    c = tmap.change_at(beat)
    return change_words(song, c) + "."


def remove_change(song, beat):
    from .song import place_words
    c = song.tempos.change_at(beat)
    if c is None:
        return "There is no tempo change here."
    where = place_words(beat, False, song.meter)
    song.change(f"take away the tempo change at {where}")
    song.tempos.remove(beat)
    return f"The tempo change at {where} is gone: from there it is {number(song.tempos.bpm_at(beat))} beats a minute."
