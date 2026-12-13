"""MIDI tools: the hi-hat roll, note generators, transformations of notes
and variations, the way Ableton Live 12's generators and transformations
work, but each said in words and done from the keyboard. No window here,
so the tests can try it all; ui_miditools.py has the keys and the
questions.

Everything here writes real notes into a part (parts.py), follows the
song's key and scale (scales.py) and is one thing to undo. Generators and
variations are the same every time for the same choices and the same
"take" number (a seed), so Control+Z and doing it again give exactly what
was there, and "another take" gives a new one.

Where notes go: into the part (or Sona Studio's own loop, which becomes a
part) that is on the track there; on an empty stretch of the track, a new
part; when something else is in the way, a new track with the same
sound. The stretch is the bars marked with [ and ] when they are marked,
else from the playhead (the roll can also end at the end of the
playhead's bar, where a trap roll usually goes).

The hi-hat roll. Hits at a rate (a sixteenth to a sixty-fourth, triplets
too) or a ratchet whose rate changes as it goes (a sixteenth, then a
thirty-second, then a sixty-fourth), on any drum or note, its velocity
flat, rising, falling or accented, its pitch rising or falling (an 808 or
a melodic roll), and a pan sweep: points of pan automation on the track
(automation.py), from the left into the centre as trap producers do, or
any other way. With a pan sweep the roll goes on a track of its own (a
copy of the drum track's sound), so the rest of the kit stays where it
is; that can be changed.
"""

import copy
import math
import random

from . import automation, grooves, octave, parts, scales
from .song import is_audio, loop_beats

EPS = 1e-6
TICK = 1.0 / 960

# ----- the roll -----

# id, words, beats between hits.
RATES = [
    ("1/8", "eighth notes", 0.5),
    ("1/8T", "eighth-note triplets", 1 / 3),
    ("1/16", "sixteenth notes", 0.25),
    ("1/16T", "sixteenth-note triplets", 1 / 6),
    ("1/32", "thirty-second notes", 0.125),
    ("1/32T", "thirty-second-note triplets", 1 / 12),
    ("1/64", "sixty-fourth notes", 0.0625),
]
RATE_BEATS = {r: b for r, _w, b in RATES}
RATE_WORDS = {r: w for r, w, _b in RATES}
# A ratchet: rates one after another, each an equal share of the roll.
RATCHETS = [
    ("1/16>1/32", "a sixteenth, then thirty-seconds"),
    ("1/16>1/32>1/64", "sixteenths, thirty-seconds, then sixty-fourths"),
    ("1/32>1/64", "thirty-seconds, then sixty-fourths"),
    ("1/16T>1/32T", "sixteenth triplets, then thirty-second triplets"),
    ("1/8>1/16>1/32>1/64", "eighths down to sixty-fourths, a build-up"),
    ("1/32>1/16", "thirty-seconds, then sixteenths, slowing down"),
]
RATCHET_WORDS = dict(RATCHETS)
RATE_CHOICES = [(r, w) for r, w, _b in RATES] + [(r, "ratchet: " + w) for r, w in RATCHETS]

LENGTHS = [(0.5, "half a beat"), (1.0, "a beat"), (2.0, "two beats"), (3.0, "three beats"),
           ("bar", "a bar"), ("2bars", "two bars"), ("4bars", "four bars")]
PLACES = [("end", "ending at the end of the playhead's bar"), ("playhead", "from the playhead"),
          ("marked", "the marked bars")]
VELOCITIES = [
    ("up", "rising, a crescendo"), ("flat", "all the same"), ("down", "falling"),
    ("beat", "an accent on each beat"), ("3", "an accent every third hit"),
    ("4", "an accent every fourth hit"), ("up4", "rising, with an accent every fourth hit"),
]
SWEEPS = [
    ("left-centre", "from the left into the centre", (-1.0, 0.0)),
    ("right-centre", "from the right into the centre", (1.0, 0.0)),
    ("left-right", "from left to right", (-1.0, 1.0)),
    ("right-left", "from right to left", (1.0, -1.0)),
    ("centre-left", "from the centre out to the left", (0.0, -1.0)),
    ("centre-right", "from the centre out to the right", (0.0, 1.0)),
    ("none", "no pan sweep", None),
]
SWEEP_WORDS = {s: w for s, w, _e in SWEEPS}
SWEEP_ENDS = {s: e for s, _w, e in SWEEPS}
AMOUNTS = [100, 80, 60, 40, 20]
PITCH_RAMPS = [0, 12, 7, 5, 3, 2, -2, -3, -5, -7, -12]
DRUMS = [("hat", "closed hi-hat"), ("pedal", "pedal hi-hat"), ("open", "open hi-hat"), ("snare", "snare"),
         ("rim", "side stick"), ("clap", "clap"), ("kick", "kick"), ("tomhi", "high tom"), ("tomlo", "low tom"),
         ("ride", "ride"), ("shaker", "shaker"), ("tamb", "tambourine"), ("cowbell", "cowbell")]
HATS = ("hat", "pedal", "open")

DEFAULT_ROLL = {"rate": "1/32", "length": 1.0, "place": "end", "drum": "hat", "pitch": None, "velocity": 100,
                "shape": "up", "ramp": 0, "sweep": "left-centre", "amount": 80, "own_track": True,
                "replace": True}

PRESETS = [
    ("trap", "Trap roll: thirty-seconds on the last beat, rising, panned in from the left",
     {"rate": "1/32", "length": 1.0, "place": "end", "drum": "hat", "shape": "up", "ramp": 0,
      "sweep": "left-centre", "amount": 80}),
    ("triplet", "Triplet trap roll: sixteenth triplets with accents, from the right into the centre",
     {"rate": "1/16T", "length": 1.0, "place": "end", "drum": "hat", "shape": "3", "ramp": 0,
      "sweep": "right-centre", "amount": 80}),
    ("ratchet", "Ratchet: the rate speeds up from sixteenths to sixty-fourths over two beats",
     {"rate": "1/16>1/32>1/64", "length": 2.0, "place": "end", "drum": "hat", "shape": "up4", "ramp": 0,
      "sweep": "left-right", "amount": 60}),
    ("buildup", "Build-up: a snare roll over two bars, eighths to sixty-fourths, rising",
     {"rate": "1/8>1/16>1/32>1/64", "length": "2bars", "place": "end", "drum": "snare", "shape": "up",
      "ramp": 0, "sweep": "none", "amount": 80}),
    ("808", "808 roll: thirty-seconds on one note, rising an octave",
     {"rate": "1/32", "length": 1.0, "place": "end", "drum": "kick", "shape": "up", "ramp": 12,
      "sweep": "none", "amount": 80}),
]
PRESET_BY_ID = {p: (w, s) for p, w, s in PRESETS}


def rate_words(rate):
    return RATE_WORDS.get(rate) or RATCHET_WORDS.get(rate) or rate


def segments(rate):
    """The rates of a roll, in order: one, or a ratchet's."""
    return [r for r in rate.split(">") if r in RATE_BEATS] or ["1/16"]


def roll_places(length, rate):
    """Where each hit of a roll is, in beats from its start, and its rate:
    [(beat, step)]. A ratchet shares the roll equally between its rates;
    each share is filled at its own rate from its own start."""
    segs = segments(rate)
    share = length / len(segs)
    # Each share begins on its own rate's grid, so the hits stay in time.
    edges = [round(k * share / RATE_BEATS[r]) * RATE_BEATS[r] for k, r in enumerate(segs)] + [length]
    out = []
    for k, r in enumerate(segs):
        step = RATE_BEATS[r]
        begin, finish = edges[k], edges[k + 1]
        n = max(1, int(math.floor((finish - begin) / step + 1e-6)))
        for i in range(n):
            beat = begin + i * step
            if beat < length - EPS:
                out.append((round(beat, 6), step))
    return out


def velocity_at(shape, i, n, beat_in_song, top):
    """The velocity of hit i of n."""
    top = max(1, min(127, int(top)))
    low = max(20, int(round(top * 0.4)))
    t = i / (n - 1) if n > 1 else 1.0
    if shape == "up":
        return int(round(low + (top - low) * t))
    if shape == "down":
        return int(round(top - (top - low) * t))
    if shape == "beat":
        on = abs(beat_in_song - round(beat_in_song)) < 1e-4
        return top if on else max(1, int(round(top * 0.68)))
    if shape in ("3", "4"):
        return top if i % int(shape) == 0 else max(1, int(round(top * 0.68)))
    if shape == "up4":
        v = low + (top - low) * t
        return max(1, min(127, int(round(v if i % 4 == 0 else v * 0.75))))
    return top


def roll_notes(length, s, pitch, at=0.0):
    """The notes of a roll "length" beats long: beats from its start.
    at: where it starts in the song (for accents on the beat)."""
    places = roll_places(length, s["rate"])
    n = len(places)
    out = []
    ramp = int(s.get("ramp") or 0)
    for i, (beat, step) in enumerate(places):
        p = pitch + (int(round(ramp * i / (n - 1))) if n > 1 and ramp else 0)
        gate = max(TICK * 10, step * 0.5)
        out.append({"pitch": max(0, min(127, p)), "beat": beat, "length": round(min(gate, length - beat), 6),
                    "velocity": velocity_at(s["shape"], i, n, at + beat, s.get("velocity", 100))})
    return out


def roll_length(song, s, start):
    """A roll's length in beats from where it starts."""
    m = song.meter
    v = s["length"]
    if v in ("bar", "2bars", "4bars"):
        bars = {"bar": 1, "2bars": 2, "4bars": 4}[v]
        return m.bars_from(m.bar_start_of(start), bars) - m.bar_start_of(start)
    return float(v)


def end_span(song, playhead, s):
    """A roll that ends at the end of the playhead's bar (or, longer than
    the song before it, starts at the start of the song)."""
    bar_end = song.meter.bar_start(song.meter.bar_of(playhead) + 1)
    length = roll_length(song, s, song.meter.bar_start_of(playhead))
    if bar_end - length < -EPS:
        return 0.0, length
    return max(0.0, bar_end - length), bar_end


def roll_words(s):
    what = dict(DRUMS).get(s.get("drum"), "notes")
    length = dict((k, w) for k, w in LENGTHS).get(s["length"], f"{s['length']} beats")
    said = f"{what}, {rate_words(s['rate'])}, {length}, {dict(VELOCITIES).get(s['shape'], s['shape'])}"
    if s.get("ramp"):
        said += f", the pitch {'up' if s['ramp'] > 0 else 'down'} {abs(s['ramp'])} semitones"
    if s.get("sweep") and s["sweep"] != "none":
        said += f", panned {SWEEP_WORDS[s['sweep']]}"
        if s.get("amount", 100) != 100:
            said += f" ({s['amount']} percent of the way)"
    return said


# ----- where notes go -----

def span(song, playhead, marks, place, length=None):
    """(start, end) in beats: the marked bars, from the playhead, or
    ending at the end of the playhead's bar."""
    m = song.meter
    if place == "marked" and marks:
        return float(marks[0]), float(marks[1])
    if place == "end":
        end = m.bar_start(m.bar_of(playhead) + 1)
        length = length or (end - m.bar_start_of(playhead))
        return max(0.0, end - length), end
    if length is None:
        length = m.bars_from(m.bar_start_of(playhead), 1) - m.bar_start_of(playhead)
    return playhead, playhead + length


def _drum_track(track):
    return parts.is_drums(track["sound"])


def drum_pitch(track, drum):
    """The note a drum is on, on this track's kind of kit."""
    return grooves.drum_key(drum, grooves.drum_family(track))


def _copy_track(song, track, name):
    """A new track right after "track", with its sound, instrument and
    volume (not its loops, automation or sends)."""
    new = song.new_track(track["sound"])
    for key in ("instrument", "volume", "octave", "semitones"):
        if track.get(key) is not None:
            new[key] = copy.deepcopy(track[key])
    names = {t["name"] for t in song.tracks if t is not new}
    base, k = name, 2
    while name in names:
        name, k = f"{base} {k}", k + 1
    new["name"] = name
    song.tracks.remove(new)
    song.tracks.insert(song.tracks.index(track) + 1, new)
    return new


def roll_track(song, track, name):
    """The track a roll with a pan sweep goes on: the one right after
    this track made for rolls before, else a new one."""
    i = song.tracks.index(track)
    if i + 1 < len(song.tracks):
        nxt = song.tracks[i + 1]
        if nxt.get("_roll_of") == track["id"] or (nxt["name"].startswith(name) and nxt["sound"] == track["sound"]):
            return nxt, False
    new = _copy_track(song, track, name)
    new["_roll_of"] = track["id"]
    return new, True


def write_notes(song, track, start, end, notes, name, replace=None, new_name=None):
    """Puts notes (beats from "start") on a track between start and end,
    as part of the song (call song.change first). replace: which pitches
    already there go (None: none; "all": every note in the stretch).
    Returns (the track it went on, words of where)."""
    length = end - start
    over = [i for i in track["items"] if i["start"] < end - EPS and song.item_end(i) > start + EPS]
    if len(over) == 1 and not is_audio(over[0]["loop"]) and over[0]["start"] <= start + EPS \
            and song.item_end(over[0]) >= end - EPS:
        item = over[0]
        loop = item["loop"]
        if not parts.is_part(loop):
            item["loop"] = parts.from_loop(loop, song.root, song.mode)
            loop = item["loop"]
        off = start - item["start"]
        kept = []
        for n in loop["notes"]:
            inside = off - EPS <= n["beat"] < off + length - EPS
            if inside and (replace == "all" or (replace and n["pitch"] in replace)):
                continue
            kept.append(n)
        kept += [dict(n, beat=n["beat"] + off) for n in notes]
        loop["notes"] = parts.clean(kept, loop_beats(loop))
        return track, f"in {loop['name']} on {track['name']}"
    if over:
        # Something else is there: a new track, with the same sound.
        track = _copy_track(song, track, new_name or f"{track['name']}, {name}")
        where = f"on a new track, {track['name']}, because something else is in the way there"
    else:
        where = f"on {track['name']}"
    # A new part: whole bars when there is room for them.
    m = song.meter
    a, b = m.bar_start_of(start), m.ceil_bar(end - EPS)
    if b <= a:
        b = m.bars_from(a, 1)
    if song.is_free(track, a, b - a) and b <= song.limit() + EPS:
        begin, finish = a, b
    else:
        begin, finish = start, end
    part = parts.make(f"{name} {parts.next_name(song).split()[-1]}", track["sound"],
                      [dict(n, beat=n["beat"] + start - begin) for n in notes], finish - begin)
    track["items"].append({"start": float(begin), "loop": part})
    track["items"].sort(key=lambda i: i["start"])
    return track, f"{where}, a new part, {part['name']}"


def pan_sweep(song, track, start, end, sweep, amount):
    """Pan automation points on a track (amount: how far to the side, 0
    to 100 percent): from one side to the other over the stretch, and back to what was there before and after it. (Call
    song.change first.) Returns the number of points written."""
    ends = SWEEP_ENDS.get(sweep)
    if not ends:
        return 0
    a, b = (round(e * amount, 1) for e in ends)
    lane = automation.ensure(song, track, {"what": "pan"})
    static = automation.static_value(song, track, lane)
    before = automation.value_at(lane, start - 2 * automation.JUMP_GAP, static)
    after = automation.value_at(lane, end + 2 * automation.JUMP_GAP, static)
    pts = [p for p in lane["points"] if not (start - 2 * automation.JUMP_GAP <= p["beat"] <= end + 2 * automation.JUMP_GAP)]
    pts += [
        {"beat": round(max(0.0, start - automation.JUMP_GAP), 6), "value": before, "shape": "jump"},
        {"beat": round(start, 6), "value": a, "shape": "line"},
        {"beat": round(end - automation.JUMP_GAP, 6), "value": b, "shape": "jump"},
        {"beat": round(end, 6), "value": after, "shape": "line"},
    ]
    if start - automation.JUMP_GAP < 0:
        pts = [p for p in pts if not (p["beat"] == 0.0 and p["value"] == before and p["shape"] == "jump")]
    lane["points"] = sorted(pts, key=lambda p: p["beat"])
    return 4


def apply_roll(song, track_index, playhead, marks, s):
    """D: a roll on the track, as chosen. Returns (the index of the track
    it went on or None, words)."""
    s = dict(DEFAULT_ROLL, **s)
    if not 0 <= track_index < len(song.tracks):
        return None, "There is no track here. Control+T makes one."
    track = song.tracks[track_index]
    if not parts.has_instrument(track["sound"]):
        return None, f"{track['name']} plays recorded sound: a roll needs a track with an instrument or drums."
    drums = _drum_track(track)
    if s.get("pitch") is not None:
        pitch = int(s["pitch"])
    elif drums:
        pitch = drum_pitch(track, s.get("drum") or "hat")
    else:
        root, _sid = scales.of(song)
        pitch = 36 + root if s.get("drum") == "kick" else 60 + root
    if s["place"] == "marked" and not marks:
        s["place"] = "playhead"
    if s["place"] == "marked":
        start, end = span(song, playhead, marks, "marked")
    else:
        anchor = playhead
        if s["place"] == "end":
            start, end = end_span(song, playhead, s)
        else:
            length = roll_length(song, s, anchor)
            start, end = anchor, anchor + length
    if end > song.limit() + EPS:
        return None, "The roll would go past the last bar."
    notes = roll_notes(end - start, s, pitch, start)
    sweep = s.get("sweep") if s.get("sweep") in SWEEP_ENDS else "none"
    what = "Hi-hat roll" if s.get("drum") in HATS and drums else "Roll"
    song.change(f"a {what.lower()} on {track['name']}")
    target = track
    made = False
    if sweep != "none" and s.get("own_track", True):
        target, made = roll_track(song, track, f"{track['name']} roll")
    hats = None
    if s.get("replace", True):
        hats = {pitch} | ({drum_pitch(track, h) for h in HATS} if drums and s.get("drum") in HATS else set())
    target, where = write_notes(song, target, start, end, notes, what, replace=hats)
    if sweep != "none":
        pan_sweep(song, target, start, end, sweep, s.get("amount", 100))
    from .song import bars_words
    said = f"{what}: {len(notes)} hits, {roll_words(s)}, {bars_words(start, end, song.meter)}, {where}."
    if made and target.get("_roll_of"):
        said += " It is on a track of its own, so only the roll moves across."
    return song.tracks.index(target), said


# ----- the notes something works on -----

def target(song, track_index, playhead, marks):
    """The part (or loop) at the playhead on the track, and the stretch of
    it to work on: (item, notes, (a, b) beats inside it, words why not).
    With bars marked inside the part, only those; else all of it."""
    if not 0 <= track_index < len(song.tracks):
        return None, None, None, "There is no track here."
    track = song.tracks[track_index]
    item = song.item_at(track, playhead)
    if item is None:
        return None, None, None, f"Nothing on {track['name']} at the playhead to change."
    loop = item["loop"]
    if is_audio(loop):
        return None, None, None, f"{loop['name']} is a recorded loop: it has no notes."
    from . import loops
    notes = copy.deepcopy(loop["notes"]) if parts.is_part(loop) else loops.realise(loop, song.root, song.mode)
    length = loop_beats(loop)
    a, b = 0.0, length
    if marks:
        ma, mb = marks[0] - item["start"], marks[1] - item["start"]
        if ma < length - EPS and mb > EPS and (ma > EPS or mb < length - EPS):
            a, b = max(0.0, ma), min(length, mb)
    return item, notes, (a, b), None


def store(song, item, new, what, events_too=None):
    """New notes into the item at the playhead (Sona Studio's own loop
    becomes a part). Call song.change first. Returns the part's name."""
    loop = item["loop"]
    length = loop_beats(loop)
    if parts.is_part(loop):
        loop["notes"] = parts.clean(new, length)
        return loop["name"]
    part = parts.make(parts.changed_name(loop), loop["sound"], new, length, loop.get("meter"))
    item["loop"] = part
    return part["name"]


# ----- transformations -----

TRANSFORMS = [
    ("transpose", "Transpose: up or down by semitones"),
    ("scale-steps", "Move by steps of the scale"),
    ("invert", "Invert: upside down, around the middle note"),
    ("reverse", "Reverse: backwards in time"),
    ("stretch", "Twice as long: double time stretched"),
    ("compress", "Half as long: double time"),
    ("legato", "Legato: each note lasts until the next"),
    ("staccato", "Staccato: every note half as long"),
    ("randomise", "Randomise velocity and timing a little"),
    ("strum-up", "Strum up: chord notes one after another, lowest first"),
    ("strum-down", "Strum down: chord notes one after another, highest first"),
    ("crescendo", "Velocity rising: a crescendo"),
    ("decrescendo", "Velocity falling: a diminuendo"),
    ("swell", "Velocity swelling up and back down"),
    ("snap", "Snap to the scale: notes outside it move into it"),
    ("arpeggiate", "Arpeggiate: chords become arpeggios"),
]
TRANSFORM_WORDS = dict(TRANSFORMS)


def _inside(n, a, b):
    return a - EPS <= n["beat"] < b - EPS


def transformed(notes, op, a, b, opts, root=0, sid="major", drums=False):
    """The notes with one transformation done on those starting in [a, b)
    (beats of the part). Pure: returns (new notes, how many changed,
    words of what was done) or (None, 0, words why not)."""
    opts = opts or {}
    inside = [n for n in notes if _inside(n, a, b)]
    outside = [n for n in notes if not _inside(n, a, b)]
    if not inside:
        return None, 0, "There are no notes there to change."
    pitched = op in ("transpose", "scale-steps", "invert", "snap", "strum-up", "strum-down", "arpeggiate")
    if drums and pitched and op not in ("transpose",):
        return None, 0, "That changes the notes' pitches, which on a drum track would change the drums."
    new = [dict(n) for n in inside]
    said = TRANSFORM_WORDS.get(op, op)
    if op == "transpose":
        by = int(opts.get("semitones", 12))
        for n in new:
            n["pitch"] = max(0, min(127, n["pitch"] + by))
        said = f"up {by} semitones" if by > 0 else f"down {-by} semitones"
    elif op == "scale-steps":
        by = int(opts.get("steps", 1))
        for n in new:
            n["pitch"] = scales.step(n["pitch"], by, root, sid)
        said = f"{'up' if by > 0 else 'down'} {abs(by)} step{'s' if abs(by) != 1 else ''} of the scale"
    elif op == "invert":
        low, high = min(n["pitch"] for n in new), max(n["pitch"] for n in new)
        axis = low + high
        for n in new:
            p = axis - n["pitch"]
            n["pitch"] = max(0, min(127, scales.snap(p, root, sid) if opts.get("in_scale", True) else p))
        said = "inverted around the middle of its notes"
    elif op == "reverse":
        for n in new:
            n["beat"] = round(a + (b - (n["beat"] + n["length"])), 6)
            if n["beat"] < a:
                n["length"] -= a - n["beat"]
                n["beat"] = a
        said = "reversed"
    elif op in ("stretch", "compress"):
        f = 2.0 if op == "stretch" else 0.5
        for n in new:
            n["beat"] = round(a + (n["beat"] - a) * f, 6)
            n["length"] = round(n["length"] * f, 6)
        dropped = [n for n in new if n["beat"] >= b - EPS]
        new = [n for n in new if n["beat"] < b - EPS]
        for n in new:
            n["length"] = min(n["length"], b - n["beat"])
        said = "twice as long" if f > 1 else "twice as fast, half as long"
        if dropped:
            said += f"; {len(dropped)} note{'s' if len(dropped) != 1 else ''} past the end left out"
    elif op == "legato":
        starts = sorted({n["beat"] for n in new})
        for n in new:
            later = [s for s in starts if s > n["beat"] + EPS]
            n["length"] = round((later[0] if later else b) - n["beat"], 6)
        said = "legato"
    elif op == "staccato":
        for n in new:
            n["length"] = round(max(TICK * 10, n["length"] / 2), 6)
        said = "staccato"
    elif op == "randomise":
        rng = random.Random(int(opts.get("seed", 1)) * 7919 + len(new))
        vel, ticks_ = int(opts.get("velocity", 12)), int(opts.get("ticks", 20))
        for n in new:
            n["velocity"] = max(1, min(127, n["velocity"] + rng.randint(-vel, vel)))
            n["beat"] = round(max(a, n["beat"] + rng.randint(-ticks_, ticks_) * TICK), 6)
        said = f"randomised: velocity up to {vel} either way, timing up to {ticks_} ticks"
    elif op in ("strum-up", "strum-down"):
        by = int(opts.get("ticks", 30)) * TICK
        groups = {}
        for n in new:
            groups.setdefault(round(n["beat"], 4), []).append(n)
        for g in groups.values():
            g.sort(key=lambda n: n["pitch"], reverse=(op == "strum-down"))
            for k, n in enumerate(g):
                n["beat"] = round(n["beat"] + k * by, 6)
                n["length"] = round(max(TICK * 10, n["length"] - k * by), 6)
        said = f"strummed {'up' if op == 'strum-up' else 'down'}, {int(opts.get('ticks', 30))} ticks apart"
    elif op in ("crescendo", "decrescendo", "swell"):
        lo, hi = int(opts.get("low", 50)), int(opts.get("high", 115))
        for n in new:
            t = (n["beat"] - a) / (b - a) if b > a else 1.0
            if op == "decrescendo":
                t = 1 - t
            elif op == "swell":
                t = 1 - abs(2 * t - 1)
            n["velocity"] = max(1, min(127, int(round(lo + (hi - lo) * t))))
        said = {"crescendo": "a crescendo", "decrescendo": "a diminuendo", "swell": "a swell"}[op] + \
            f", velocity {lo} to {hi}"
    elif op == "snap":
        for n in new:
            n["pitch"] = scales.snap(n["pitch"], root, sid)
        said = "snapped to the scale"
    elif op == "arpeggiate":
        new = arpeggiated(new, a, b, opts)
        said = f"arpeggiated, {ARP_STYLES_WORDS.get(opts.get('style', 'up'), 'up')}, " \
            f"{RATE_WORDS.get(opts.get('rate', '1/16'), '')}"
    else:
        return None, 0, f"There is no transformation called {op}."
    changed = sum(1 for x, y in zip(sorted(inside, key=_key), sorted(new, key=_key)) if x != y) \
        + abs(len(new) - len(inside))
    out = sorted(outside + new, key=_key)
    return out, changed, said


def _key(n):
    return (n["beat"], n["pitch"], n["length"], n["velocity"])


def transform(song, track_index, playhead, marks, op, opts=None):
    """X: a transformation of the part at the playhead (the marked bars of
    it, when marked). Returns words."""
    item, notes, ab, why = target(song, track_index, playhead, marks)
    if why:
        return why
    track = song.tracks[track_index]
    root, sid = scales.of(song)
    shift = octave.semitones(track)
    # The scale is the song's as heard: a track an octave up is the same.
    new, changed, said = transformed(notes, op, ab[0], ab[1], opts, (root - shift) % 12, sid,
                                     _drum_track(track))
    if new is None:
        return said
    if not changed:
        return f"Nothing changed: {item['loop']['name']} is like that already."
    name = item["loop"]["name"]
    song.change(f"{TRANSFORM_WORDS.get(op, op).split(':')[0].lower()} {name}")
    became = store(song, item, new, op)
    from .song import bars_words
    where = bars_words(item["start"] + ab[0], item["start"] + ab[1], song.meter)
    out = f"{name}, {where}: {said}. {changed} note{'s' if changed != 1 else ''} changed."
    if became != name:
        out += f" It is a part of this song now, {became}."
    return out


# ----- generators -----

GENERATORS = [
    ("rhythm", "Rhythm: hits on one note, as dense and syncopated as you choose"),
    ("euclid", "Euclidean rhythm: so many hits spread as evenly as they go"),
    ("arpeggio", "Arpeggio: the chords there, or a progression, one note at a time"),
    ("chords", "Chord progression: chords of a mood or a genre, voiced close together"),
    ("melody", "Melody: a tune from the scale, in phrases"),
    ("bass", "Bass line: roots and passing notes under the chords"),
]
GENERATOR_WORDS = dict(GENERATORS)
ARP_STYLES = [("up", "up"), ("down", "down"), ("updown", "up and down"), ("downup", "down and up"),
              ("random", "in a random order"), ("played", "in the order played")]
ARP_STYLES_WORDS = dict(ARP_STYLES)
# Moods: progressions in Roman numerals (grooves.progression), major and minor.
MOODS = [
    ("happy", "happy", {"major": "I V vi IV", "minor": "i bVI bIII bVII"}),
    ("sad", "sad", {"major": "vi IV I V", "minor": "i iv bVI V"}),
    ("dreamy", "dreamy", {"major": "Imaj7 IVmaj7 vi7 V", "minor": "i7 bVImaj7 bIIImaj7 iv7"}),
    ("epic", "epic", {"major": "I bVI bVII I", "minor": "i bVI bIII bVII"}),
    ("dark", "dark", {"major": "I bII bVII I", "minor": "i bII bVII i"}),
    ("jazzy", "jazzy, two five one", {"major": "ii7 V7 Imaj7 vi7", "minor": "iiø V7 i7 i7"}),
    ("soulful", "soulful", {"major": "Imaj7 iii7 vi7 IV", "minor": "i7 iv7 bVII7 bIIImaj7"}),
    ("blues", "a twelve-bar blues", {"major": "I7 I7 I7 I7 IV7 IV7 I7 I7 V7 IV7 I7 V7",
                                     "minor": "i7 i7 i7 i7 iv7 iv7 i7 i7 bVI7 V7 i7 V7"}),
    ("pop", "the pop four chords", {"major": "I V vi IV", "minor": "i bVII bVI bVII"}),
    ("trap", "trap, dark and slow", {"major": "vi IV vi V", "minor": "i bVI i bVII"}),
]
MOOD_BY_ID = {m: (w, p) for m, w, p in MOODS}
CHORD_RHYTHMS = [("held", "held"), ("halves", "two to a bar"), ("quarters", "on each beat"),
                 ("pushed", "pushed, on one and the and of two"), ("eighths", "pulsing eighths")]
BASS_STYLES = [("roots", "held roots"), ("eighths", "roots in eighths"), ("root-fifth", "root and fifth"),
               ("octaves", "octaves"), ("walking", "walking, a note a beat"), ("syncopated", "syncopated")]
DENSITIES = [(25, "sparse"), (50, "medium"), (75, "busy"), (100, "every step")]

DEFAULT_GEN = {"kind": "melody", "bars": 4, "seed": 1, "density": 50, "syncopation": 30, "accents": True,
               "pitch": None, "hits": 5, "steps": 16, "rotate": 0, "step": 0.25, "style": "up", "rate": "1/16",
               "octaves": 1, "gate": 80, "mood": "pop", "rhythm": "held", "bass": "roots", "phrase": 2,
               "replace": True}


TRACK_MOOD = ("track", "the song's chord track")


def track_chords(song, start, length, root_here):
    """The chord track's chords over a stretch, as the generators use
    them: [(start, length, (step above root_here, quality))], beats from
    the stretch's start; places with no chord are left out. And the words
    for them."""
    from . import chords as chord_track
    out = []
    for s, e, c in chord_track.segments(song, start, start + length):
        if c.get("root") is None:
            continue
        out.append((s - start, e - s, ((c["root"] - root_here) % 12, c["quality"])))
    names, last = [], None
    for _s, _e, c in chord_track.segments(song, start, start + length):
        if c.get("root") is not None and (last is None or not chord_track.same(c, last)):
            names.append(chord_track.name(c, song))
        last = c
    return out, ", ".join(names) or "no chords"


def mood_progression(song, mood):
    _w, progs = MOOD_BY_ID.get(mood, MOOD_BY_ID["pop"])
    return progs["minor" if scales.quality(scales.of(song)[1]) == "minor" else "major"]


def chords_of(prog_text, bar_beats, length):
    """[(start, length, chord)] filling "length" beats, the progression
    round and round."""
    prog = grooves.progression(prog_text, bar_beats)
    total = grooves.form_beats(prog)
    out, base = [], 0.0
    while base < length - EPS and total > 0:
        for s, l, c in prog:
            if base + s >= length - EPS:
                break
            out.append((base + s, min(l, length - base - s), c))
        base += total
    return out


def euclid(hits, steps, rotate=0):
    """Bjorklund's even spread of hits over steps, as a list of booleans."""
    hits = max(0, min(int(hits), int(steps)))
    if steps <= 0:
        return []
    pattern = [((i * hits) % steps) < hits for i in range(steps)]
    # the even spread starting on a hit
    first = pattern.index(True) if True in pattern else 0
    pattern = pattern[first:] + pattern[:first]
    r = int(rotate) % steps
    return pattern[-r:] + pattern[:-r] if r else pattern


def rhythm_steps(length, step, density, syncopation, rng):
    """Which steps of a stretch have a hit: on the beat more often, off it
    as much as "syncopation" says; "density" percent of steps in all."""
    n = int(round(length / step))
    if density >= 100:
        return [True] * n
    out = []
    for i in range(n):
        beat = i * step
        on_beat = abs(beat - round(beat)) < EPS
        half = abs(beat * 2 - round(beat * 2)) < EPS
        weight = 1.0 if on_beat else (0.55 if half else 0.3)
        weight = weight * (1 - syncopation / 100.0) + (1 - weight) * (syncopation / 100.0)
        out.append(rng.random() < min(1.0, weight * density / 50.0))
    if n and not any(out):
        out[0] = True
    return out


def _gen_pitch(song, track, opts, low_default=60):
    if opts.get("pitch") is not None:
        return int(opts["pitch"])
    if _drum_track(track):
        return drum_pitch(track, opts.get("drum") or "hat")
    root, _sid = scales.of(song)
    return low_default + root


def _range(track, role):
    drums = _drum_track(track)
    if drums:
        return 35, 81
    return {"bass": (28, 52), "chords": (52, 76), "melody": (62, 84), "arpeggio": (55, 84)}.get(role, (48, 84))


def arpeggiated(notes, a, b, opts):
    """Each group of notes sounding together, played one note at a time
    at the rate, for as long as the group lasts."""
    rate = RATE_BEATS.get(opts.get("rate", "1/16"), 0.25)
    style = opts.get("style", "up")
    octs = max(1, min(4, int(opts.get("octaves", 1))))
    gate = max(10, min(100, int(opts.get("gate", 80)))) / 100.0
    rng = random.Random(int(opts.get("seed", 1)))
    starts = sorted({round(n["beat"], 4) for n in notes})
    out = []
    for k, s in enumerate(starts):
        group = [n for n in notes if abs(n["beat"] - s) < 1e-3]
        end = max(n["beat"] + n["length"] for n in group)
        if k + 1 < len(starts):
            end = min(end, starts[k + 1]) if end > starts[k + 1] else end
        end = min(end, b)
        ordered = group if style == "played" else sorted(group, key=lambda n: n["pitch"])
        pitches = [n["pitch"] + 12 * o for o in range(octs) for n in ordered if n["pitch"] + 12 * o <= 127]
        if style == "down":
            pitches = pitches[::-1]
        elif style == "updown":
            pitches = pitches + pitches[-2:0:-1]
        elif style == "downup":
            pitches = pitches[::-1] + pitches[1:-1]
        vel = int(round(sum(n["velocity"] for n in group) / len(group)))
        i, t = 0, s
        while t < end - EPS:
            p = rng.choice(pitches) if style == "random" else pitches[i % len(pitches)]
            out.append({"pitch": p, "beat": round(t, 6), "length": round(min(rate * gate, end - t), 6),
                        "velocity": vel})
            i += 1
            t = s + i * rate
    return out


def generated(song, track, start, length, opts):
    """The notes a generator makes for a stretch: beats from its start.
    Returns (notes, words of what was made) or (None, words why not)."""
    o = dict(DEFAULT_GEN, **(opts or {}))
    kind = o["kind"]
    rng = random.Random(f"{kind}|{o['seed']}|{round(length, 4)}")
    root, sid = scales.of(song)
    shift = octave.semitones(track)
    root_here = (root - shift) % 12       # the track's octave moves what it plays
    bar_beats = float(song.meter.bar_length_at(song.meter.bar_of(start)))
    drums = _drum_track(track)
    low, high = _range(track, kind)
    notes = []
    if kind in ("rhythm", "euclid"):
        pitch = _gen_pitch(song, track, o)
        step = float(o.get("step", 0.25))
        if kind == "euclid":
            steps = max(2, int(o["steps"]))
            pattern = euclid(o["hits"], steps, o["rotate"])
            n = int(round(length / step))
            hits = [pattern[i % steps] for i in range(n)]
        else:
            hits = rhythm_steps(length, step, o["density"], o["syncopation"], rng)
        for i, on in enumerate(hits):
            if not on:
                continue
            beat = i * step
            accent = o.get("accents", True) and abs(beat - round(beat)) < EPS
            notes.append({"pitch": pitch, "beat": round(beat, 6), "length": round(step * 0.8, 6),
                          "velocity": 110 if accent else 84})
        if kind == "euclid":
            words = f"a Euclidean rhythm, {o['hits']} hits in {o['steps']} steps"
        else:
            words = f"a rhythm, {dict(DENSITIES).get(o['density'], o['density'])}, syncopation {o['syncopation']} percent"
        return notes, words
    if drums:
        return None, "That makes notes of a scale; on a drum track, use Rhythm or Euclidean rhythm."
    flats = False
    if o["mood"] == "track" and getattr(song, "chords", None):
        # The song's own chord track (chords.py) instead of a mood.
        chords, said = track_chords(song, start, length, root_here)
        if not chords:
            return None, "The chord track has no chords in those bars. Control+Shift+C adds some."
        prog_words = said
    else:
        prog_text = mood_progression(song, o["mood"] if o["mood"] != "track" else "pop")
        chords = chords_of(prog_text, bar_beats, length)
        prog_words = grooves.progression_words(grooves.progression(prog_text, bar_beats), root_here, flats)
    voicer = grooves.Voicer(root_here, low, high)
    if kind == "chords":
        pulse = {"held": None, "halves": 2.0, "quarters": 1.0, "eighths": 0.5}.get(o["rhythm"])
        for s, ln, c in chords:
            shape = voicer(c)
            if o["rhythm"] == "pushed":
                hits = [(0.0, 1.5), (1.5, ln - 1.5)] if ln > 1.5 else [(0.0, ln)]
            elif pulse is None:
                hits = [(0.0, ln)]
            else:
                hits = [(k * pulse, pulse) for k in range(int(round(ln / pulse)))]
            for k, (t, d) in enumerate(hits):
                for p in shape:
                    notes.append({"pitch": p, "beat": round(s + t, 6), "length": round(d * 0.95, 6),
                                  "velocity": 92 if k == 0 else 80})
        mood_words = MOOD_BY_ID[o['mood']][0] if o['mood'] in MOOD_BY_ID else TRACK_MOOD[1]
        words = (f"a chord progression, {mood_words}: {prog_words}, "
                 f"{dict(CHORD_RHYTHMS).get(o['rhythm'], o['rhythm'])}")
        return notes, words
    if kind == "arpeggio":
        for s, ln, c in chords:
            for p in voicer(c):
                notes.append({"pitch": p, "beat": s, "length": ln, "velocity": 90})
        notes = arpeggiated(notes, 0.0, length, o)
        words = (f"an arpeggio, {ARP_STYLES_WORDS.get(o['style'], o['style'])}, {RATE_WORDS.get(o['rate'], '')}, "
                 f"{o['octaves']} octave{'s' if int(o['octaves']) != 1 else ''}, over {prog_words}")
        return notes, words
    if kind == "bass":
        style = o["bass"]
        for s, ln, c in chords:
            r = grooves.bass_root(root_here, c, low)
            fifth = r + 7 if r + 7 <= high else r - 5
            if style == "roots":
                notes.append({"pitch": r, "beat": s, "length": ln * 0.95, "velocity": 100})
            elif style in ("eighths", "octaves"):
                for k in range(int(round(ln / 0.5))):
                    p = r + 12 if style == "octaves" and k % 2 and r + 12 <= high + 12 else r
                    notes.append({"pitch": p, "beat": s + k * 0.5, "length": 0.45, "velocity": 104 if k % 2 == 0 else 86})
            elif style == "root-fifth":
                half = ln / 2
                notes.append({"pitch": r, "beat": s, "length": half * 0.95, "velocity": 102})
                notes.append({"pitch": fifth, "beat": s + half, "length": half * 0.95, "velocity": 90})
            elif style == "walking":
                pcs = scales.pitches(root_here, sid, low, high)
                p = r
                for k in range(int(round(ln))):
                    notes.append({"pitch": p, "beat": s + k, "length": 0.9, "velocity": 100 if k == 0 else 88})
                    cands = [q for q in pcs if 0 < abs(q - p) <= 4] or [r]
                    p = rng.choice(cands)
            else:   # syncopated
                for t, d, v in ((0.0, 0.75, 104), (0.75, 0.75, 88), (1.5, 1.0, 96), (3.0, 0.5, 86), (3.5, 0.5, 92)):
                    if t < ln - EPS:
                        p = fifth if t in (1.5,) else r
                        notes.append({"pitch": p, "beat": s + t, "length": min(d, ln - t) * 0.95, "velocity": v})
        words = f"a bass line, {dict(BASS_STYLES).get(style, style)}, under {prog_words}"
        return notes, words
    if kind == "melody":
        pcs = scales.pitches(root_here, sid, low, high)
        if not pcs:
            return None, "The scale has no notes in this track's range."
        density = int(o["density"])
        phrase = max(1, int(o["phrase"])) * bar_beats
        motif = None
        last = min(pcs, key=lambda p: abs(p - (low + high) // 2))
        t0 = 0.0
        while t0 < length - EPS:
            answer = int(t0 // phrase) % 2 == 1
            if not answer or motif is None:
                grid = 0.5 if density <= 50 else 0.25
                steps = int(round(phrase / grid))
                rhythm = [k * grid for k in range(steps)
                          if k == 0 or rng.random() < (0.25 + density / 140.0) * (1.0 if (k * grid) % 1 < EPS else 0.7)]
                moves = [rng.choice((-2, -1, -1, 1, 1, 2, 3, -3)) for _ in rhythm]
                motif = (rhythm, moves)
            rhythm, moves = motif
            for k, t in enumerate(rhythm):
                at = t0 + t
                if at >= length - EPS:
                    break
                nxt = rhythm[k + 1] if k + 1 < len(rhythm) else phrase
                dur = min(nxt - t, length - at)
                chord = next((c for s, ln, c in chords if s - EPS <= at < s + ln - EPS), None)
                strong = abs(t % 1) < EPS and (t % 2) < EPS
                index = min(range(len(pcs)), key=lambda i: abs(pcs[i] - last))
                move = moves[k] if not answer or k < len(rhythm) - 1 else 0
                p = pcs[max(0, min(len(pcs) - 1, index + move))]
                if chord is not None and (strong or (answer and k == len(rhythm) - 1)):
                    tones = set(grooves.chord_pcs(chord, root_here)[0])
                    if answer and k == len(rhythm) - 1:
                        tones = {(root_here + chord[0]) % 12}
                    cands = [q for q in pcs if q % 12 in tones]
                    if cands:
                        p = min(cands, key=lambda q: abs(q - p))
                notes.append({"pitch": p, "beat": round(at, 6), "length": round(dur * 0.92, 6),
                              "velocity": 100 if strong else 86})
                last = p
            t0 += phrase
        words = f"a melody in {scales.song_words(song)}, {dict(DENSITIES).get(density, density)}, phrases of " \
            f"{o['phrase']} bar{'s' if int(o['phrase']) != 1 else ''}"
        return notes, words
    return None, f"There is no generator called {kind}."


def generate(song, track_index, playhead, marks, opts):
    """G: notes generated on the track, at the playhead or in the marked
    bars. Returns (the track's index or None, words)."""
    o = dict(DEFAULT_GEN, **(opts or {}))
    if not 0 <= track_index < len(song.tracks):
        return None, "There is no track here. Control+T makes one."
    track = song.tracks[track_index]
    if not parts.has_instrument(track["sound"]):
        return None, f"{track['name']} plays recorded sound: notes need a track with an instrument or drums."
    m = song.meter
    if marks:
        start, end = float(marks[0]), float(marks[1])
    else:
        start = m.bar_start_of(playhead)
        end = m.bars_from(start, int(o["bars"]))
    end = min(end, song.limit())
    if end <= start + EPS:
        return None, "There is no room there: that is the last bar."
    notes, words = generated(song, track, start, end - start, o)
    if notes is None:
        return None, words
    root, sid = scales.of(song)
    if not _drum_track(track) and o["kind"] not in ("rhythm", "euclid"):
        shift = octave.semitones(track)
        notes = [dict(n, pitch=scales.snap(n["pitch"], (root - shift) % 12, sid)) for n in notes]
    name = {"rhythm": "Rhythm", "euclid": "Euclid", "arpeggio": "Arpeggio", "chords": "Chords", "melody": "Melody",
            "bass": "Bass line"}.get(o["kind"], "Notes")
    song.change(f"generate {name.lower()} on {track['name']}")
    target_track, where = write_notes(song, track, start, end, notes, name,
                                      replace="all" if o.get("replace", True) else None)
    from .song import bars_words
    return song.tracks.index(target_track), (f"Generated {words}, take {o['seed']}: {len(notes)} notes, "
                                             f"{bars_words(start, end, m)}, {where}.")


# ----- variations -----

def varied(notes, length, seed, drums=False, root=0, sid="major", family="gm"):
    """A new take on a groove or a part in the same style: the same notes
    mostly, with some accents moved, a few notes changed and, on drums,
    hi-hats opened, ghost notes added and a fill at the end. The same
    seed gives the same take. Returns (notes, words)."""
    rng = random.Random(f"variation|{seed}|{len(notes)}|{round(length, 3)}")
    out = [dict(n) for n in notes]
    changes = []
    if drums:
        hat = grooves.drum_key("hat", family)
        open_ = grooves.drum_key("open", family)
        snare = grooves.drum_key("snare", family)
        kick = grooves.drum_key("kick", family)
        tom_hi, tom_lo = grooves.drum_key("tomhi", family), grooves.drum_key("tomlo", family)
        hats = [n for n in out if n["pitch"] == hat and abs((n["beat"] * 2) % 2 - 1) < 1e-3]
        for n in rng.sample(hats, min(len(hats), max(1, len(hats) // 4))) if hats else []:
            n["pitch"] = open_
        if hats:
            changes.append("some hi-hats opened")
        taken = {(round(n["beat"], 4), n["pitch"]) for n in out}
        ghosts = 0
        for k in range(int(length / 0.25)):
            b = k * 0.25
            if (b % 1) in (0.25, 0.75) and rng.random() < 0.12 and (round(b, 4), snare) not in taken:
                out.append({"pitch": snare, "beat": b, "length": 0.1, "velocity": 40})
                ghosts += 1
        if ghosts:
            changes.append(f"{ghosts} ghost note{'s' if ghosts != 1 else ''} on the snare")
        kicks = [n for n in out if n["pitch"] == kick and n["beat"] > 0]
        if kicks and rng.random() < 0.7:
            k = rng.choice(kicks)
            nb = k["beat"] + rng.choice((-0.25, 0.25, 0.5))
            if 0 < nb < length and (round(nb, 4), kick) not in taken:
                k["beat"] = nb
                changes.append("a kick moved")
        if length >= 4 and rng.random() < 0.6:
            fill_from = length - 1.0
            out = [n for n in out if n["beat"] < fill_from - EPS or n["pitch"] in (kick, hat)]
            toms = [snare, snare, tom_hi, tom_hi, tom_lo, tom_lo] if rng.random() < 0.5 else [snare] * 4 + [tom_hi, tom_lo]
            for k in range(4):
                out.append({"pitch": toms[min(len(toms) - 1, k + (2 if len(toms) > 6 else 0))],
                            "beat": fill_from + k * 0.25, "length": 0.2, "velocity": 80 + k * 10})
            changes.append("a fill on the last beat")
    else:
        movable = [n for n in out if abs(n["beat"] % 1) > EPS]
        for n in rng.sample(movable, min(len(movable), max(1, len(movable) // 4))) if movable else []:
            n["pitch"] = scales.step(n["pitch"], rng.choice((-1, 1)), root, sid)
        if movable:
            changes.append("some notes off the beat changed")
        longs = [n for n in out if n["length"] >= 1.0 - EPS]
        if longs and rng.random() < 0.7:
            n = rng.choice(longs)
            half = round(n["length"] / 2, 6)
            n["length"] = half * 0.95
            out.append(dict(n, beat=round(n["beat"] + half, 6),
                            pitch=scales.step(n["pitch"], rng.choice((-1, 1, 2)), root, sid), length=half * 0.95))
            changes.append("a long note split in two")
    for n in out:
        if rng.random() < 0.3:
            n["velocity"] = max(1, min(127, n["velocity"] + rng.choice((-14, -8, 8, 12))))
    changes.append("accents moved")
    out = [n for n in out if 0 <= n["beat"] < length - EPS]
    out.sort(key=_key)
    return out, ", ".join(changes)


def variation(song, track_index, playhead, marks, seed=1):
    """V: a variation of the part or groove at the playhead. Returns words."""
    item, notes, ab, why = target(song, track_index, playhead, marks)
    if why:
        return why
    track = song.tracks[track_index]
    if not notes:
        return f"{item['loop']['name']} has no notes to vary."
    a, b = ab
    root, sid = scales.of(song)
    inside = [dict(n, beat=n["beat"] - a) for n in notes if _inside(n, a, b)]
    outside = [n for n in notes if not _inside(n, a, b)]
    shift = octave.semitones(track)
    new, said = varied(inside, b - a, seed, _drum_track(track), (root - shift) % 12, sid,
                       grooves.drum_family(track))
    new = [dict(n, beat=round(n["beat"] + a, 6)) for n in new]
    name = item["loop"]["name"]
    song.change(f"variation {seed} of {name}")
    became = store(song, item, outside + new, "variation")
    out = f"Variation {seed} of {name}: {said}. V again for another, Control+Z for the one before."
    if became != name:
        out += f" It is a part of this song now, {became}."
    return out
