"""Quantize and humanize: the timing of a part's notes moved onto a grid,
with a strength and swing; or loosened a little, as a player would play
it. No window here, so the tests try it all (checks/studio-tempo-test.py).

Q quantizes the part at the playhead with the song's choices; Shift+Q
asks for them first (a grid, a strength, a swing), keeps them with the
song and quantizes. Until anything is chosen Q does what it always did:
sixteenth notes, at full strength, every start and every length.

    grid        quarter, eighth, sixteenth or thirty-second notes, or
                quarter-, eighth- or sixteenth-note triplets. The grid
                is counted from the start of each bar, so it always meets
                the bar lines (seven-eight too).
    strength    100 percent puts each start on the grid; 50 moves it half
                the way there, so a little of the feel stays.
    swing       0 to 75 percent: every second line of the grid (the off
                beats) is moved later by that much of a grid step. 33 is
                a triplet shuffle, 50 a dotted feel. Not with triplets.

At full strength and no swing the lengths are tidied too (a whole number
of grid steps, one at least); otherwise only the starts move.

U humanizes the part at the playhead: each start moves a little earlier
or later (up to so many milliseconds, by the tempo where the note is) and
each velocity a little up or down. Shift+U asks how much. The changes
look random but are worked out from the notes themselves, so the same
notes always get the same changes: undo and redo give back exactly what
was there.

One of Sona Studio's own loops becomes a part of the song when it is
quantized or humanized ("Pop chords, changed"), as when its notes are
changed by hand.

A song keeps the choices as "grid": {"grid", "strength", "swing",
"timing_ms", "velocity"} in its file, only when they were chosen.
"""

import json
import random
import zlib

GRIDS = [("1/4", "quarter notes", 1.0), ("1/8", "eighth notes", 0.5), ("1/16", "sixteenth notes", 0.25),
         ("1/32", "thirty-second notes", 0.125), ("1/4T", "quarter-note triplets", 2 / 3),
         ("1/8T", "eighth-note triplets", 1 / 3), ("1/16T", "sixteenth-note triplets", 1 / 6)]
STRENGTHS = [100, 90, 75, 50, 25]
SWINGS = [0, 10, 20, 25, 33, 40, 50, 60, 66, 75]
TIMINGS = [5, 10, 15, 20, 30]           # milliseconds, at most, earlier or later
VELOCITIES = [0, 4, 8, 12, 20]          # at most, up or down
DEFAULT = {"grid": "1/16", "strength": 100, "swing": 0, "timing_ms": 10, "velocity": 8}
SHORTEST = 0.05


def read(data):
    """The song's choices from its file; None when there are none (or
    nothing in them is usable)."""
    if not isinstance(data, dict):
        return None
    out = {}
    if data.get("grid") in [g for g, _n, _b in GRIDS]:
        out["grid"] = data["grid"]
    for key, choices in (("strength", STRENGTHS), ("swing", SWINGS), ("timing_ms", TIMINGS),
                         ("velocity", VELOCITIES)):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            lo, hi = min(choices), max(choices)
            out[key] = int(max(lo, min(hi, round(value))))
    return out or None


def settings(song):
    s = dict(DEFAULT)
    s.update(song.grid or {})
    return s


def grid_of(name):
    return next(((n, w, b) for n, w, b in GRIDS if n == name), GRIDS[2])


def triplet(name):
    return name.endswith("T")


def describe(s):
    """'sixteenth notes', 'eighth notes, 75 percent, swing 33 percent'."""
    words = grid_of(s["grid"])[1]
    if s["strength"] != 100:
        words += f", {s['strength']} percent"
    if s["swing"] and not triplet(s["grid"]):
        words += f", swing {s['swing']} percent"
    return words


def humanize_words(s):
    v = f", velocity by up to {s['velocity']}" if s["velocity"] else ", velocity as it is"
    return f"timing by up to {s['timing_ms']} milliseconds{v}"


# ----- quantize -----

def target(m, beat, step, swing):
    """The grid line nearest a place in the song (beats from its start),
    counted from its bar; the off-beat lines moved later by the swing."""
    bar = m.bar_of(beat + 1e-6)
    start, end = m.bar_start(bar), m.bar_start(bar + 1)
    k = round((beat - start) / step)
    line = start + k * step
    if line > end - 1e-9 or end - beat < abs(beat - line):
        return end              # the next bar line is nearer
    if swing and k % 2 == 1:
        line += step * swing / 100.0
    return line


def quantized(notes, at, beats, m, s):
    """The notes of a part that starts at beat "at" in a song of time
    signatures m, quantized with choices s. Returns (notes, how many
    changed)."""
    from . import parts
    name, _w, step = grid_of(s["grid"])
    swing = 0 if triplet(name) else s["swing"]
    strength = s["strength"] / 100.0
    whole = strength >= 0.999 and not swing
    out, moved = [], 0
    for n in notes:
        place = at + float(n["beat"])
        goal = target(m, place, step, swing)
        new_place = place + (goal - place) * strength
        beat = max(0.0, min(new_place - at, beats - (step if whole else SHORTEST)))
        length = float(n["length"])
        if whole:
            length = max(step, round(length / step) * step)
        length = max(SHORTEST, min(length, beats - beat))
        if abs(beat - n["beat"]) > 0.002 or abs(length - n["length"]) > 0.002:
            moved += 1
        out.append(dict(n, beat=round(beat, 4), length=round(length, 4)))
    return parts.clean(out, beats), moved


# ----- humanize -----

def seed_of(notes, s):
    text = json.dumps([[n["pitch"], n["beat"], n["length"], n.get("velocity", 100)] for n in notes])
    return zlib.crc32(f"{text}|{s['timing_ms']}|{s['velocity']}".encode())


def humanized(notes, at, beats, tempos, s):
    """The notes with each start moved up to timing_ms milliseconds (by
    the tempo where it is) and each velocity up to "velocity", the same
    every time for the same notes. Returns (notes, how many changed)."""
    from . import parts
    from . import tempo as tempo_mod
    rng = random.Random(seed_of(notes, s))
    out, moved = [], 0
    for n in notes:
        place = at + float(n["beat"])
        bpm = tempo_mod.bpm_at(tempos, place)
        shift = rng.uniform(-1.0, 1.0) * s["timing_ms"] / 1000.0 * bpm / 60.0
        vel = int(n.get("velocity", 100))
        if s["velocity"]:
            vel = max(1, min(127, vel + rng.randint(-s["velocity"], s["velocity"])))
        beat = max(0.0, min(float(n["beat"]) + shift, beats - SHORTEST))
        length = max(SHORTEST, min(float(n["length"]), beats - beat))
        if abs(beat - n["beat"]) > 1e-4 or vel != n.get("velocity", 100):
            moved += 1
        out.append(dict(n, beat=round(beat, 4), length=round(length, 4), velocity=vel))
    return parts.clean(out, beats), moved


# ----- on the song -----

def _part_at(song, track_index, beat, verb):
    """The part at the playhead on a track, its notes, or words why not."""
    from . import loops, parts
    from .song import is_audio
    if not 0 <= track_index < len(song.tracks):
        return None, None, "There is no track here."
    track = song.tracks[track_index]
    item = song.item_at(track, beat)
    if item is None:
        return None, None, f"Nothing on {track['name']} here to {verb}."
    loop = item["loop"]
    if is_audio(loop):
        return None, None, f"{loop['name']} is a recorded loop: it has no notes to {verb}."
    notes = loop["notes"] if parts.is_part(loop) else loops.realise(loop, song.root, song.mode)
    return item, notes, None


def _store(song, item, new, what):
    """The new notes into the song (one of Sona Studio's own loops becomes
    a part). Returns the name the part has."""
    from . import parts
    from .song import loop_beats
    loop = item["loop"]
    song.change(what)
    if parts.is_part(loop):
        loop["notes"] = new
        return loop["name"]
    part = parts.make(parts.changed_name(loop), loop["sound"], new, loop_beats(loop), loop.get("meter"))
    item["loop"] = part
    return part["name"]


def quantize(song, track_index, beat, s=None):
    """Q (and Shift+Q): the part at the playhead, quantized. Returns the
    words to say."""
    from . import parts
    from .song import loop_beats
    s = s or settings(song)
    item, notes, why = _part_at(song, track_index, beat, "quantize")
    if why:
        return why
    loop = item["loop"]
    beats = loop_beats(loop)
    if s == DEFAULT or (grid_of(s["grid"])[0] == "1/16" and s["strength"] == 100 and not s["swing"]):
        if not parts.is_part(loop):
            return f"{loop['name']} is one of Sona Studio's own loops: its timing is tidy already."
        return parts.tidy(song, track_index, beat)          # as Q always did
    new, moved = quantized(notes, item["start"], beats, song.meter, s)
    if not moved:
        return f"{loop['name']} is quantized to {describe(s)} already."
    name = _store(song, item, new, f"quantize {loop['name']} to {describe(s)}")
    total = len(new)
    became = f" It is a part of this song now, {name}." if name != loop["name"] else ""
    return (f"Quantized {loop['name']} to {describe(s)}: {moved} of {total} note{'s' if total != 1 else ''} "
            f"changed.{became}")


def humanize(song, track_index, beat, s=None):
    """U (and Shift+U): the part at the playhead, humanized."""
    from .song import loop_beats
    s = s or settings(song)
    item, notes, why = _part_at(song, track_index, beat, "humanize")
    if why:
        return why
    loop = item["loop"]
    if not notes:
        return f"{loop['name']} has no notes to humanize."
    new, moved = humanized(notes, item["start"], loop_beats(loop), song.tempos, s)
    name = _store(song, item, new, f"humanize {loop['name']}")
    total = len(new)
    became = f" It is a part of this song now, {name}." if name != loop["name"] else ""
    return (f"Humanized {loop['name']}, {humanize_words(s)}: {moved} of {total} note{'s' if total != 1 else ''} "
            f"changed.{became}")


def choose(song, s):
    """The song keeps these choices (not undone: they are how Q and U
    work, not the song's music)."""
    clean = {k: s[k] for k in DEFAULT if k in s and s[k] != DEFAULT[k]}
    old = song.grid
    song.grid = clean or None
    if song.grid != old:
        song.changed = True
