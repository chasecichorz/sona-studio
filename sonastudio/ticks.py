"""Ticks: places finer than a beat, the nudge amount, and positions as
bars, beats and ticks. No window here, so the tests try it all; ui_nudge.py
has the keys.

A tick is a 960th of a quarter note (960 ticks to a quarter note, as in
Pro Tools, Logic and Cakewalk). Places in a song stay beats (quarter
notes, song.py); a place moved by ticks is kept to the nearest tick.

The nudge amount is one setting for every nudge key (moving a clip,
slipping what is inside it, trimming its ends, moving a note and changing
its length): a beat, half a beat, a quarter, an eighth or a sixteenth of a
beat, 10 ticks or 1 tick; or, for tightening a recording, a step of the
song's grid (Shift+Q chooses it, a sixteenth note until then), 10
milliseconds or one sample (a 48,000th of a second). Those three are
worked out where the clip is, by the tempo there; a place moved by 10
milliseconds or a sample is not kept to the nearest tick. It is the
person's, not the song's: chosen once, kept in
XDG_CONFIG_HOME/sona-studio/positions.json with the next setting.

"Positions as bars, beats and ticks" (off at first) says every place as
the three numbers: "5, 2, 480" is bar 5, beat 2, 480 ticks into the beat.
The beat is the time signature's bottom note (an eighth in 6/8 and 7/8,
a half note in 2/2), as those programs count. With it off, places are said
in the song's words as before, and a place between the beats adds its
ticks: "bar 3, beat 2, plus 12 ticks".
"""

import json
import math
import os
import re

from . import meter as meters

PPQ = 960       # ticks to a quarter note
EPS = 1e-9

# (name, beats, words): coarse to fine.
NUDGES = [
    ("beat", 1.0, "a beat"),
    ("half", 0.5, "half a beat, an eighth note"),
    ("quarter", 0.25, "a quarter of a beat, a sixteenth note"),
    ("eighth", 0.125, "an eighth of a beat, a thirty-second note"),
    ("sixteenth", 0.0625, "a sixteenth of a beat, a sixty-fourth note"),
    ("10-ticks", 10.0 / PPQ, "10 ticks"),
    ("tick", 1.0 / PPQ, "1 tick"),
    # Worked out where the clip is (nudge_amount): None here.
    ("grid", None, "a grid step"),
    ("10-ms", None, "10 milliseconds"),
    ("sample", None, "1 sample"),
]
SAMPLE_RATE = 48000     # "1 sample": a 48,000th of a second
TIMED = ("10-ms", "sample")
DEFAULT_NUDGE = "quarter"

_state = {"bbt": False, "nudge": DEFAULT_NUDGE}


# ----- the settings -----

def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "positions.json")


def load(path=None):
    """Reads the person's settings (when there are none: as at first)."""
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    _state["bbt"] = bool(data.get("bbt", False))
    _state["nudge"] = data.get("nudge") if data.get("nudge") in names() else DEFAULT_NUDGE
    return dict(_state)


def save(path=None):
    path = path or settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(_state, f)
        os.replace(path + ".part", path)
    except OSError:
        pass


def names():
    return [n for n, _b, _w in NUDGES]


def bbt_on():
    return _state["bbt"]


def set_bbt(on):
    _state["bbt"] = bool(on)


def nudge_name():
    return _state["nudge"]


def nudge_beats(song=None, at=0.0):
    """The nudge amount in beats, where "at" is in the song (the grid, 10
    milliseconds and a sample depend on the song and its tempo there).
    Without a song: a sixteenth note for the grid, 10 milliseconds at 120
    beats a minute, a tick for a sample (the Notes window)."""
    return nudge_amount(song, at)[0]


def timed():
    """Whether the nudge amount is a time (10 milliseconds, a sample): then
    places moved by it are not kept to the nearest tick."""
    return _state["nudge"] in TIMED


def nudge_amount(song=None, at=0.0):
    """(beats, words): the nudge amount where "at" is, and how it is said
    ("10 milliseconds", "a grid step, a sixteenth note")."""
    name = _state["nudge"]
    fixed = dict((n, b) for n, b, _w in NUDGES)[name]
    if fixed is not None:
        return fixed, amount_words(fixed)
    if name == "grid":
        from . import grid
        g = grid.settings(song)["grid"] if song is not None else "1/16"
        _n, label, beats = grid.grid_of(g)
        one = label[:-1] if label.endswith("s") else label
        return beats, f"a grid step, {'an' if one[0] in 'aeiou' else 'a'} {one}"
    seconds = 0.010 if name == "10-ms" else 1.0 / SAMPLE_RATE
    if song is None:
        beats = seconds * 120 / 60.0 if name == "10-ms" else 1.0 / PPQ
    else:
        from . import tempo as tempos
        beats = tempos.beats_for(song.tempos, at, seconds)
    return beats, nudge_words(name)


def nudge_said(song=None, at=0.0):
    """The nudge amount as Slash says it: in full ("a quarter of a beat, a
    sixteenth note"), and for the grid which step it is."""
    if dict((n, b) for n, b, _w in NUDGES)[_state["nudge"]] is not None:
        return nudge_words()
    return nudge_amount(song, at)[1]


def place(beat):
    """A place moved by the nudge amount: to the nearest tick, or for a
    time (10 milliseconds, a sample) as it is."""
    return round(beat, 9) if timed() else snap(beat)


def nudge_words(name=None):
    return dict((n, w) for n, _b, w in NUDGES)[name or _state["nudge"]]


def set_nudge(name):
    if name in names():
        _state["nudge"] = name


def step_nudge(direction):
    """A finer amount (direction 1) or a coarser one (-1). Returns the
    words to say."""
    i = names().index(_state["nudge"])
    j = max(0, min(len(NUDGES) - 1, i + direction))
    if j == i:
        return f"Nudge: {nudge_words()}, the {'finest' if direction > 0 else 'coarsest'} there is."
    _state["nudge"] = NUDGES[j][0]
    return f"Nudge: {nudge_words()}."


# ----- ticks -----

def to_ticks(beat):
    return int(round(beat * PPQ))


def snap(beat):
    """A place kept to the nearest tick (whole numbers stay whole)."""
    t = to_ticks(beat)
    return t // PPQ if t % PPQ == 0 else round(t / PPQ, 9)


def amount_words(beats):
    """A nudge as words: 'a beat', '1 tick', '12 ticks', 'half a beat'."""
    for _n, b, w in NUDGES:
        if abs(b - beats) < EPS:
            return w.split(",")[0]
    t = to_ticks(beats)
    if t % PPQ == 0:
        n = t // PPQ
        return f"{n} beat{'s' if n != 1 else ''}"
    return f"{t} tick{'s' if t != 1 else ''}"


def bbt(beat, m=None):
    """(bar, beat, tick): the beat counted in the time signature's bottom
    note, the ticks from its start."""
    m = m if m is not None else meters.current()
    beat = snap(beat)
    bar = m.bar_of(beat + EPS)
    sig = m.sig_at_bar(bar)
    unit = 4.0 / sig[1]
    within = to_ticks(beat - m.bar_start(bar))
    per = int(round(unit * PPQ))
    b = within // per
    return bar, b + 1, within - b * per


def bbt_words(beat, m=None):
    """'5, 2, 480'."""
    bar, b, t = bbt(beat, m)
    return f"{bar}, {b}, {t}"


def fine_words(beat, capital=False, m=None):
    """A place exactly: with Positions as bars, beats and ticks '5, 2,
    480'; else the song's words and the ticks after the counted beat: 'bar
    3, beat 2, plus 12 ticks'."""
    if bbt_on():
        return bbt_words(beat, m)
    from . import words as musical
    m = m if m is not None else meters.current()
    beat = snap(beat)
    bar = m.bar_of(beat + EPS)
    sig = m.sig_at_bar(bar)
    plen = meters.pulse_length(sig)
    within = beat - m.bar_start(bar)
    pulse = min(meters.pulses(sig) - 1, int(math.floor(within / plen + 1e-6)))
    ticks = to_ticks(within - pulse * plen)
    word = musical._bar_word() if musical.on() else "bar"
    words = f"{word} {bar}, beat {pulse + 1}"
    if ticks:
        words += f", plus {ticks} tick{'s' if ticks != 1 else ''}"
    return words[0].upper() + words[1:] if capital else words


def parse(text, m=None):
    """A place typed as bar.beat.tick ('5.2.480', '5:2:480', '5 2 480',
    '5.2', '5'), counted as bbt() does. The beat (None when it is not
    one, or past the bar)."""
    m = m if m is not None else meters.current()
    parts = [p for p in re.split(r"[.:,\s]+", str(text).strip()) if p]
    if not 1 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    bar, b, t = (int(p) for p in parts + ["1", "0"][len(parts) - 1:])
    if bar < 1 or b < 1:
        return None
    sig = m.sig_at_bar(bar)
    unit = 4.0 / sig[1]
    if b > sig[0] or t >= int(round(unit * PPQ)):
        return None
    return snap(m.bar_start(bar) + (b - 1) * unit + t / PPQ)
