"""Automation: a setting that moves by itself as the song plays (the
volume rising into the chorus, a filter opening over eight bars). No
window here, so the tests can try it all; ui_mix.py is the window's side,
engine/mix.h the sound's.

What can move, each a "lane" of points:

    {"what": "volume"}          a track's volume, in decibels from normal,
                                as Control+Up and Down step it
    {"what": "pan"}             a track's place, -100 (hard left) to 100
    {"what": "mute"}            a track silent (1) or heard (0)
    {"what": "send", "to": ID}  a send to a bus, in decibels (mixing.py)
    {"what": "param", "effect": UID or None, "param": ID, "name": "Cutoff",
     "owner": "Surge XT"}       a setting of the track's sound (no effect)
                                or of one of its effects, 0 to 1, as the
                                Settings window turns it (P)

kept in track["automation"], and the whole song's (its volume, and the
settings of its effects) in song.automation. Each lane has "points":

    [{"beat": 32.0, "value": -6.0, "shape": "line"}]

in order of time. The shape says how the value goes from a point to the
next: "jump" (it stays, and jumps at the next point), "line" (a straight
line) or "smooth" (an S-shaped curve, slow at both ends). Before the first
point the first point's value holds, after the last the last's. A mute
lane always jumps. The engine is only ever given straight lines: a jump is
two points close together, a smooth curve a few short lines (engine()).

Points are added, changed, moved and taken away in a list (the window's
Automation, A), each said in the song's words: "Bar 9: 3 decibels quieter,
straight line to the next". Or recorded: while the song plays with
automation recording on, moving a setting writes points (Recorder below).
"""

import copy
import math

from . import mixing, pan as pans

WHATS = ("volume", "pan", "mute", "send", "param")
SHAPES = ("line", "smooth", "jump")
SHAPE_WORDS = {"line": "straight line", "smooth": "smooth curve", "jump": "jump"}
LIMITS = {"volume": (-60.0, 12.0), "pan": (-100.0, 100.0), "mute": (0.0, 1.0), "send": (-60.0, 6.0),
          "param": (0.0, 1.0)}
SONG_VOLUME_LIMITS = (-60.0, 6.0)
STEPS = {"volume": 1.0, "pan": 5.0, "mute": 1.0, "send": 1.0, "param": 0.01}
SMOOTH_PIECES = 12          # short lines a smooth curve is made of, for the engine
JUMP_GAP = 1.0 / 128        # beats between the two points of a jump, for the engine
MODES = ("touch", "latch", "write")
MODE_WORDS = {
    "touch": "touch: what you move is written while you move it, and the setting goes back to what was there when you let go",
    "latch": "latch: what you move is written from then on, and kept until you stop",
    "write": "write: everything from where you started playing until you stop is written anew",
}
RELEASE_SECONDS = 1.0       # touch: a setting not moved for this long is let go


# ----- lanes -----

def lanes_of(song, owner):
    """A track's lanes (owner: the track), or the whole song's (None)."""
    if owner is None:
        return song.automation
    return owner.get("automation") or []


def lanes_for(song, owner, create=True):
    if owner is None:
        return song.automation
    if create:
        return owner.setdefault("automation", [])
    return owner.get("automation") or []


def same(a, b):
    """Whether two lanes (or a lane and a description of one) are the same
    setting."""
    if a.get("what") != b.get("what"):
        return False
    if a["what"] == "send":
        return a.get("to") == b.get("to")
    if a["what"] == "param":
        return a.get("effect") == b.get("effect") and a.get("param") == b.get("param")
    return True


def find(song, owner, wanted):
    for lane in lanes_of(song, owner):
        if same(lane, wanted):
            return lane
    return None


def limits(lane, owner=None):
    if lane["what"] == "volume" and owner is None:
        return SONG_VOLUME_LIMITS
    return LIMITS[lane["what"]]


def tidy(lane, value, owner=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    low, high = limits(lane, owner)
    v = max(low, min(high, v))
    if lane["what"] == "mute":
        return 1.0 if v >= 0.5 else 0.0
    if lane["what"] == "param":
        return round(v, 4)
    return round(v, 1)


def static_value(song, owner, lane):
    """What the setting is without automation: the track's volume, pan,
    mute, the send's level; None for a plugin's setting (the engine knows
    it)."""
    what = lane["what"]
    if owner is None:
        return float(song.volume) if what == "volume" else None
    if what == "volume":
        return float(owner.get("volume", 0))
    if what == "pan":
        return float(pans.of(owner))
    if what == "mute":
        return 1.0 if owner.get("mute") else 0.0
    if what == "send":
        s = next((s for s in owner.get("sends") or [] if s.get("to") == lane.get("to")), None)
        return float(s["db"]) if s else mixing.SEND_DEFAULT
    return None


def value_at(lane, beat, default=None):
    """The value of a lane at a beat, as the engine plays it."""
    pts = lane.get("points") or []
    if not pts:
        return default
    if beat <= pts[0]["beat"]:
        return pts[0]["value"]
    for a, b in zip(pts, pts[1:]):
        if a["beat"] <= beat < b["beat"]:
            return between(a, b, beat)
    return pts[-1]["value"]


def between(a, b, beat):
    span = b["beat"] - a["beat"]
    if span <= 0 or a.get("shape") == "jump":
        return a["value"]
    t = (beat - a["beat"]) / span
    if a.get("shape") == "smooth":
        t = (1 - math.cos(math.pi * t)) / 2
    return a["value"] + (b["value"] - a["value"]) * t


# ----- words -----

def lane_name(song, owner, lane):
    """'Volume', 'Pan', 'Mute', 'Send to Reverb bus', 'Cutoff of Surge XT'."""
    what = lane["what"]
    if what == "volume":
        return "Volume of the whole song" if owner is None else "Volume"
    if what == "pan":
        return "Pan"
    if what == "mute":
        return "Mute"
    if what == "send":
        bus = mixing.by_id(song, lane.get("to"))
        return f"Send to {bus['name'] if bus else 'a bus that is gone'}"
    name = lane.get("name") or "A setting"
    return f"{name} of {lane.get('owner') or 'the sound'}"


def value_words(lane, value, owner=None, texts=None):
    """A value in the setting's own words. texts: {value: the plugin's own
    words for it} for a plugin's setting (the engine says them)."""
    from .song import volume_words
    what = lane["what"]
    if value is None:
        return "as it is"
    if what == "volume":
        if owner is None:
            return volume_words(value) if float(value).is_integer() else _db(value)
        return volume_words(value) if float(value).is_integer() else _db(value)
    if what == "pan":
        return pans.words(int(round(value)))
    if what == "mute":
        return "muted" if value >= 0.5 else "heard"
    if what == "send":
        return mixing.db_words(value)
    if texts and value in texts:
        return texts[value]
    return f"{round(value * 100)} percent"


def _db(value):
    v = round(float(value), 1)
    word = "louder" if v > 0 else "quieter"
    text = f"{abs(v):.1f}".rstrip("0").rstrip(".")
    return f"{text} decibels {word}" if v else "normal volume"


def shape_words(lane, k):
    """How point k goes on to the next: '', 'straight line to the next',
    'crescendo to the next' (classical words, volume)."""
    from . import words as musical
    pts = lane["points"]
    if k >= len(pts) - 1:
        return "the last point: it holds to the end"
    a, b = pts[k], pts[k + 1]
    shape = "jump" if lane["what"] == "mute" else a.get("shape", "line")
    if shape == "jump":
        return "holds, and jumps at the next point"
    if lane["what"] == "volume" and musical.classical() and b["value"] != a["value"]:
        word = "crescendo" if b["value"] > a["value"] else "diminuendo"
        return f"{word} to the next point{', smoothly' if shape == 'smooth' else ''}"
    return f"{SHAPE_WORDS[shape]} to the next point"


def point_words(song, owner, lane, k, texts=None):
    from .song import place_words
    p = lane["points"][k]
    return (f"{place_words(p['beat'], m=song.meter)}: {value_words(lane, p['value'], owner, texts)}, "
            f"{shape_words(lane, k)}")


def lane_words(song, owner, lane):
    n = len(lane.get("points") or [])
    return f"{lane_name(song, owner, lane)}, {n} point{'s' if n != 1 else ''}" if n else \
        f"{lane_name(song, owner, lane)}, not automated"


def summary(song, owner):
    """', volume and pan automated' for a track's line, or ''."""
    names = [lane_name(song, owner, lane).split(" of ")[0].lower() for lane in lanes_of(song, owner)
             if lane.get("points")]
    if not names:
        return ""
    if len(names) == 1:
        return f", {names[0]} automated"
    return ", " + ", ".join(names[:-1]) + f" and {names[-1]} automated"


def at_words(song, owner, beat):
    """'Volume 3 decibels quieter, pan left' at a beat: what is automated
    there, for T."""
    out = []
    for lane in lanes_of(song, owner):
        if lane.get("points") and lane["what"] != "param":
            out.append(f"{lane_name(song, owner, lane).lower()} {value_words(lane, value_at(lane, beat), owner)}")
    return ", ".join(out)


# ----- changes (each can be undone) -----

def lanes_offered(song, owner, index=None):
    """The lanes a track (or the whole song) can have, those it has first,
    then the rest: volume, pan, mute, a send to each of its buses."""
    have = list(lanes_of(song, owner))
    out = list(have)
    if owner is None:
        wanted = [{"what": "volume"}]
    else:
        wanted = [{"what": "volume"}, {"what": "pan"}, {"what": "mute"}]
        wanted += [{"what": "send", "to": s["to"]} for s in owner.get("sends") or []]
    for w in wanted:
        if not any(same(lane, w) for lane in have):
            out.append(dict(w, points=[]))
    return out


def ensure(song, owner, wanted):
    """The lane in the song for a description, made if missing."""
    lane = find(song, owner, wanted)
    if lane is None:
        lane = dict(copy.deepcopy(wanted))
        lane["points"] = []
        lanes_for(song, owner).append(lane)
    return lane


def _tidy_lanes(song, owner):
    lanes = lanes_for(song, owner, create=False)
    kept = [lane for lane in lanes if lane.get("points")]
    if owner is None:
        song.automation = kept
    elif kept:
        owner["automation"] = kept
    else:
        owner.pop("automation", None)


def _owner_again(song, owner_id):
    """After song.change(), the track is the same object (change() copies
    for undo), so the owner is found again only for safety."""
    return None if owner_id is None else mixing.by_id(song, owner_id)


def _sort(lane):
    lane["points"].sort(key=lambda p: p["beat"])


def add_point(song, owner, wanted, beat, value, shape="line"):
    """A point at a beat (one already there is changed). Returns (its
    place in the lane, words)."""
    beat = max(0.0, round(float(beat), 6))
    v = tidy(wanted, value, owner)
    if v is None:
        return -1, "That is not a value."
    oid = owner["id"] if owner else None
    name = lane_name(song, owner, wanted)
    song.change(f"add a point to {name}{'' if owner is None else ' of ' + owner['name']}")
    owner = _owner_again(song, oid)
    lane = ensure(song, owner, wanted)
    for k, p in enumerate(lane["points"]):
        if abs(p["beat"] - beat) < 1e-6:
            p["value"] = v
            return k, f"Changed the point: {point_words(song, owner, lane, k)}."
    lane["points"].append({"beat": beat, "value": v, "shape": "jump" if lane["what"] == "mute" else shape})
    _sort(lane)
    k = next(k for k, p in enumerate(lane["points"]) if abs(p["beat"] - beat) < 1e-6)
    n = len(lane["points"])
    return k, f"Added a point, {k + 1} of {n}: {point_words(song, owner, lane, k)}."


def _lane_point(song, owner, wanted, k):
    lane = find(song, owner, wanted)
    if lane is None or not 0 <= k < len(lane.get("points") or []):
        return None
    return lane


def set_value(song, owner, wanted, k, value):
    lane = _lane_point(song, owner, wanted, k)
    if lane is None:
        return "There is no point here."
    v = tidy(lane, value, owner)
    if v is None:
        return "That is not a value."
    if v == lane["points"][k]["value"]:
        return f"It is {value_words(lane, v, owner)} already."
    _note_step(song, owner, lane, k, "value")
    lane["points"][k]["value"] = v
    return point_words(song, owner, lane, k) + "."


def step_value(song, owner, wanted, k, steps):
    lane = _lane_point(song, owner, wanted, k)
    if lane is None:
        return "There is no point here."
    now = lane["points"][k]["value"]
    if lane["what"] == "mute":
        new = 0.0 if now >= 0.5 else 1.0
    else:
        new = tidy(lane, now + steps * STEPS[lane["what"]], owner)
    if new == now:
        return f"It is as {'high' if steps > 0 else 'low'} as it goes: {value_words(lane, now, owner)}."
    _note_step(song, owner, lane, k, "value")
    lane["points"][k]["value"] = new
    return point_words(song, owner, lane, k) + "."


def _note_step(song, owner, lane, k, what):
    """Steps on the same point, one after another, are one thing to undo."""
    whose = ("automation", owner["id"] if owner else None, lane["what"], lane.get("to"), lane.get("effect"),
             lane.get("param"), k, what)
    run = song.volume_run
    if run and run[0] == whose and song.undo_stack:
        song.changed = True
        return
    song.change(f"change a point of {lane_name(song, owner, lane)}")
    song.volume_run = (whose, None)


def move_point(song, owner, wanted, k, beats):
    """A point earlier or later; it does not pass the points beside it.
    Returns (its place now, words)."""
    lane = _lane_point(song, owner, wanted, k)
    if lane is None:
        return k, "There is no point here."
    pts = lane["points"]
    new = max(0.0, pts[k]["beat"] + beats)
    if k > 0 and new <= pts[k - 1]["beat"] + 1e-6:
        return k, "It can't go past the point before it."
    if k < len(pts) - 1 and new >= pts[k + 1]["beat"] - 1e-6:
        return k, "It can't go past the point after it."
    if abs(new - pts[k]["beat"]) < 1e-9:
        return k, "It is at the start already."
    _note_step(song, owner, lane, k, "beat")
    pts[k]["beat"] = round(new, 6)
    return k, point_words(song, owner, lane, k) + "."


def set_shape(song, owner, wanted, k, shape=None):
    """How point k goes on to the next: the shape given, or the next one
    in turn (line, smooth, jump)."""
    lane = _lane_point(song, owner, wanted, k)
    if lane is None:
        return "There is no point here."
    if lane["what"] == "mute":
        return "Mute always jumps: it is on or off."
    now = lane["points"][k].get("shape", "line")
    shape = shape or SHAPES[(SHAPES.index(now) + 1) % len(SHAPES)] if now in SHAPES else "line"
    if shape == now:
        return f"It is a {SHAPE_WORDS[shape]} already."
    song.change(f"shape of a point of {lane_name(song, owner, lane)}, {SHAPE_WORDS[now]} to {SHAPE_WORDS[shape]}")
    lane["points"][k]["shape"] = shape
    if k == len(lane["points"]) - 1:
        return (f"{SHAPE_WORDS[shape][0].upper()}{SHAPE_WORDS[shape][1:]}: it counts once a point comes after this "
                f"one, the last.")
    return point_words(song, owner, lane, k) + "."


def remove_point(song, owner, wanted, k):
    lane = _lane_point(song, owner, wanted, k)
    if lane is None:
        return "There is no point here."
    words = point_words(song, owner, lane, k)
    oid = owner["id"] if owner else None
    song.change(f"remove a point of {lane_name(song, owner, lane)}")
    owner = _owner_again(song, oid)
    lane = find(song, owner, wanted)
    del lane["points"][k]
    left = len(lane["points"])
    _tidy_lanes(song, owner)
    return f"Removed the point at {words.split(':')[0].lower()}. {left} point{'s' if left != 1 else ''} left."


def clear(song, owner, wanted):
    lane = find(song, owner, wanted)
    if lane is None or not lane.get("points"):
        return f"{lane_name(song, owner, wanted)} is not automated."
    oid = owner["id"] if owner else None
    song.change(f"remove the automation of {lane_name(song, owner, lane)}")
    owner = _owner_again(song, oid)
    find(song, owner, wanted)["points"] = []
    _tidy_lanes(song, owner)
    return f"{lane_name(song, owner, wanted)} is not automated any more: it stays as it is set."


def copy_points(lane, start=None, end=None):
    """The points in [start, end) (all when no range), with beats from the
    start of the range: what Control+C keeps."""
    pts = [p for p in lane.get("points") or []
           if (start is None or p["beat"] >= start - 1e-6) and (end is None or p["beat"] < end - 1e-6)]
    if not pts:
        return None
    base = start if start is not None else pts[0]["beat"]
    length = (end - start) if start is not None and end is not None else (pts[-1]["beat"] - base)
    return {"what": lane["what"], "length": length,
            "points": [{"beat": p["beat"] - base, "value": p["value"], "shape": p.get("shape", "line")}
                       for p in pts]}


def paste_points(song, owner, wanted, copied, beat):
    """Copied points at a beat: those already there in the copied length
    go. Returns words."""
    if not copied or not copied.get("points"):
        return "No points are copied. Control+C in the points copies them."
    if copied["what"] != wanted["what"]:
        return (f"The copied points are of {copied['what']}, and this is {wanted['what']}: they would mean "
                f"something else here.")
    oid = owner["id"] if owner else None
    song.change(f"paste points into {lane_name(song, owner, wanted)}")
    owner = _owner_again(song, oid)
    lane = ensure(song, owner, wanted)
    length = max(copied.get("length", 0), copied["points"][-1]["beat"])
    lane["points"] = [p for p in lane["points"] if not (beat - 1e-6 <= p["beat"] <= beat + length + 1e-6)]
    for p in copied["points"]:
        v = tidy(lane, p["value"], owner)
        lane["points"].append({"beat": round(beat + p["beat"], 6), "value": v, "shape": p.get("shape", "line")})
    _sort(lane)
    n = len(copied["points"])
    from .song import place_words
    return f"Pasted {n} point{'s' if n != 1 else ''} at {place_words(beat, False, song.meter)}."


# ----- moved with bars (bars.py) -----

def shift(song, at, by):
    """Bars were inserted (by > 0) or deleted (by < 0) at beat "at": the
    points after move with the song; those inside deleted bars go."""
    for owner in [None] + list(song.tracks):
        for lane in lanes_of(song, owner):
            kept = []
            for p in lane.get("points") or []:
                if p["beat"] >= at - 1e-9:
                    if by < 0 and p["beat"] < at - by - 1e-9:
                        continue
                    p = dict(p, beat=round(p["beat"] + by, 6))
                kept.append(p)
            lane["points"] = kept
        _tidy_lanes(song, owner)


# ----- the engine -----

def engine_points(lane, convert, line_pieces=1):
    """Straight-line points [[beat, value]] for the engine, the value made
    the engine's by convert(value). line_pieces: a straight line is given
    as that many short ones (volumes: the engine's own lines are straight
    in the position of a fader, not in decibels, so a fade of 20 decibels
    would be 2.5 decibels out in its middle)."""
    pts = lane.get("points") or []
    out = []
    for k, p in enumerate(pts):
        out.append([p["beat"], convert(p["value"])])
        if k == len(pts) - 1:
            break
        nxt = pts[k + 1]
        shape = "jump" if lane["what"] == "mute" else p.get("shape", "line")
        if shape == "jump":
            before = max(p["beat"], nxt["beat"] - JUMP_GAP)
            if before > p["beat"] + 1e-9:
                out.append([before, convert(p["value"])])
        elif shape == "smooth" or line_pieces > 1:
            pieces = SMOOTH_PIECES if shape == "smooth" else line_pieces
            for i in range(1, pieces):
                t = i / pieces
                beat = p["beat"] + (nxt["beat"] - p["beat"]) * t
                out.append([beat, convert(between(p, nxt, beat))])
    return out


def engine_lanes(song, owner, gain_db=0.0, master_db=0.0, overrides=None):
    """A track's lanes (or the whole song's) as the engine wants them:
    [{"param": "volume" | "pan" | "mute" | "send:N" | {"effect": UID or "",
    "id": ID}, "points": [[beat, value]]}]. Volume is the engine's
    decibels (the sound's own level added), pan -1 to 1, mute 0 (silent)
    or 1 (heard), a send decibels, a plugin's setting 0 to 1. overrides:
    {lane key: value} for settings held by hand while automation is
    recorded (one value, for now)."""
    out = []
    for lane in lanes_of(song, owner):
        if not lane.get("points"):
            continue
        what = lane["what"]
        if what == "volume":
            base = master_db if owner is None else gain_db
            convert = (lambda v, base=base: base + v)
            name = "volume"
        elif what == "pan":
            convert = (lambda v: v / 100.0)
            name = "pan"
        elif what == "mute":
            convert = (lambda v: 0.0 if v >= 0.5 else 1.0)
            name = "mute"
        elif what == "send":
            bus = mixing.by_id(song, lane.get("to"))
            if bus is None or not any(s.get("to") == lane.get("to") for s in (owner or {}).get("sends") or []):
                continue
            convert = (lambda v: v)
            name = f"send:{int(bus.get('bus', 0))}"
        else:
            convert = (lambda v: v)
            name = {"effect": lane.get("effect") or "", "id": lane.get("param", "")}
        key = lane_key(owner, lane)
        if overrides and key in overrides:
            pts = [[0.0, convert(overrides[key])]]
        else:
            pts = engine_points(lane, convert, SMOOTH_PIECES if what in ("volume", "send") else 1)
        out.append({"param": name, "points": pts})
    return out


def lane_key(owner, lane):
    return (owner["id"] if owner else None, lane["what"], lane.get("to"), lane.get("effect"), lane.get("param"))


# ----- song files -----

def write(song, owner):
    """A track's lanes (or the whole song's) for its song file: effects and
    buses named by their place, as the file keeps them."""
    out = []
    ids = [t["id"] for t in song.tracks]
    effects = song.effects if owner is None else owner.get("effects") or []
    uids = [e["uid"] for e in effects]
    for lane in lanes_of(song, owner):
        if not lane.get("points"):
            continue
        w = {"what": lane["what"], "points": copy.deepcopy(lane["points"])}
        if lane["what"] == "send":
            if lane.get("to") not in ids:
                continue
            w["to"] = ids.index(lane["to"])
        if lane["what"] == "param":
            if lane.get("effect") is not None:
                if lane["effect"] not in uids:
                    continue
                w["effect"] = uids.index(lane["effect"])
            w["param"] = lane.get("param", "")
            for k in ("name", "owner"):
                if lane.get(k):
                    w[k] = lane[k]
        out.append(w)
    return out


def read(song, owner, raw, track_ids, effects_raw_ok=True):
    """Lanes from a song file. track_ids: the ids of the file's tracks in
    order; damaged lanes and points are left out."""
    effects = song.effects if owner is None else owner.get("effects") or []
    lanes = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict) or r.get("what") not in WHATS:
            continue
        if owner is None and r["what"] not in ("volume", "param"):
            continue
        lane = {"what": r["what"]}
        if r["what"] == "send":
            to = r.get("to")
            if not (isinstance(to, int) and not isinstance(to, bool) and 0 <= to < len(track_ids)):
                continue
            lane["to"] = track_ids[to]
        if r["what"] == "param":
            if not isinstance(r.get("param"), str) or not r["param"]:
                continue
            lane["param"] = r["param"]
            e = r.get("effect")
            if e is None:
                lane["effect"] = None
            elif isinstance(e, int) and not isinstance(e, bool) and 0 <= e < len(effects) and effects_raw_ok:
                lane["effect"] = effects[e]["uid"]
            else:
                continue
            for k in ("name", "owner"):
                if isinstance(r.get(k), str):
                    lane[k] = r[k]
        pts = []
        for p in r.get("points") or [] if isinstance(r.get("points"), list) else []:
            try:
                beat = max(0.0, float(p["beat"]))
                v = tidy(lane, p["value"], owner)
            except (KeyError, TypeError, ValueError):
                continue
            if v is None or beat != beat:
                continue
            shape = p.get("shape") if p.get("shape") in SHAPES else "line"
            pts.append({"beat": beat, "value": v, "shape": shape})
        pts.sort(key=lambda p: p["beat"])
        if pts and not any(same(x, lane) for x in lanes):
            lane["points"] = pts
            lanes.append(lane)
    return lanes


# ----- recording -----

class Recorder:
    """Writes the moves of settings while the song plays, then puts them in
    the song as points when playing stops (one thing to undo).

    mode "touch": a setting moved is written while it moves; a moment
    (RELEASE_SECONDS) after the last move it is let go, and goes back to
    the lane as it was. "latch": from the first move until the song stops,
    the last value holds. "write": from where playing began until it
    stopped, every moved setting is written anew; the start holds the
    value it had there.

    touch() is called with each move: the lane (owner and description),
    the beat and the value, and the clock (seconds). overrides() are the
    values the engine must hold now instead of the lanes' points.
    """

    def __init__(self, mode="touch"):
        self.mode = mode if mode in MODES else "touch"
        self.armed = False
        self.started = None         # the beat playing began at, while recording
        self.moves = {}             # lane key -> {"owner", "wanted", "points": [(beat, value)], "last": seconds, "let_go": beat}

    def start(self, beat):
        self.started = float(beat)
        self.moves = {}

    def recording(self):
        return self.armed and self.started is not None

    def touch(self, song, owner, wanted, beat, value, now):
        if not self.recording():
            return False
        key = lane_key(owner, wanted)
        m = self.moves.get(key)
        if m is None or m.get("let_go") is not None:
            # (touch: let go before, and taken again: a new stretch)
            if m is None:
                m = {"owner": owner["id"] if owner else None, "wanted": dict(wanted), "stretches": []}
                self.moves[key] = m
            m["stretches"].append([])
            m["let_go"] = None
        m["stretches"][-1].append((float(beat), float(value)))
        m["last"] = now
        return True

    def tick(self, beat, now):
        """Touch: settings not moved for a moment are let go. Returns
        whether any was (the engine must be told)."""
        if self.mode != "touch" or not self.recording():
            return False
        let = False
        for m in self.moves.values():
            if m.get("let_go") is None and now - m.get("last", now) >= RELEASE_SECONDS:
                m["let_go"] = float(beat)
                m["stretches"][-1].append(("release", float(beat)))
                let = True
        return let

    def overrides(self):
        """{lane key: value} held now (latch and write hold the last value
        to the end; touch only while touched)."""
        out = {}
        for key, m in self.moves.items():
            if self.mode == "touch" and m.get("let_go") is not None:
                continue
            last = [v for b, v in m["stretches"][-1] if b != "release"]
            if last:
                out[key] = last[-1]
        return out

    def stop(self, song, beat):
        """Playing stopped at beat: the moves become points. Returns words,
        or '' when nothing was moved."""
        if not self.moves:
            self.started = None
            return ""
        end = float(beat)
        names = []
        first = True
        for key, m in self.moves.items():
            owner = mixing.by_id(song, m["owner"]) if m["owner"] else None
            if m["owner"] and owner is None:
                continue
            wanted = m["wanted"]
            if first:
                song.change("record automation")
                first = False
                owner = mixing.by_id(song, m["owner"]) if m["owner"] else None
            lane = ensure(song, owner, wanted)
            before = copy.deepcopy(lane)
            static = static_value(song, owner, lane)
            for stretch in m["stretches"]:
                moves = [(b, v) for b, v in stretch if b != "release"]
                if not moves:
                    continue
                released = next((v for b, v in stretch if b == "release"), None)
                a = self.started if self.mode == "write" else moves[0][0]
                z = released if (self.mode == "touch" and released is not None) else end
                if z <= a:
                    z = a + JUMP_GAP
                old_start = value_at(before, a, static)
                old_end = value_at(before, z, static)
                lane["points"] = [p for p in lane["points"] if not (a - 1e-6 <= p["beat"] <= z + 1e-6)]
                new = []
                if self.mode == "write" and moves[0][0] > a + 1e-6:
                    new.append((a, old_start if old_start is not None else moves[0][1]))
                elif old_start is not None and moves[0][0] > a + 1e-6:
                    new.append((a, old_start))
                new += moves
                if self.mode == "touch" and released is not None:
                    if old_end is not None:
                        new.append((z, moves[-1][1]))
                        new.append((z + JUMP_GAP * 8, old_end))
                else:
                    new.append((z, moves[-1][1]))
                for b, v in new:
                    vv = tidy(lane, v, owner)
                    if vv is None:
                        continue
                    lane["points"] = [p for p in lane["points"] if abs(p["beat"] - b) > 1e-6]
                    lane["points"].append({"beat": round(b, 6), "value": vv,
                                           "shape": "jump" if lane["what"] == "mute" else "line"})
                _sort(lane)
            lane["points"] = _thin(lane["points"])
            names.append(lane_name(song, owner, lane) + ("" if owner is None else f" of {owner['name']}"))
        self.moves = {}
        self.started = None
        if not names:
            return ""
        return "Recorded automation: " + ", ".join(names) + "."


def _thin(points):
    """Points in a straight line with their neighbours say nothing: they
    go (a knob turned slowly leaves hundreds)."""
    if len(points) < 3:
        return points
    out = [points[0]]
    for k in range(1, len(points) - 1):
        a, p, b = out[-1], points[k], points[k + 1]
        if a.get("shape") == "jump" or p.get("shape") == "jump":
            out.append(p)
            continue
        span = b["beat"] - a["beat"]
        if span <= 0:
            out.append(p)
            continue
        expected = a["value"] + (b["value"] - a["value"]) * (p["beat"] - a["beat"]) / span
        if abs(expected - p["value"]) > 1e-3 * max(1.0, abs(p["value"])):
            out.append(p)
    out.append(points[-1])
    return out
