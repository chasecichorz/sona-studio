"""Takes and comping: a clip that was recorded more than once. No window
here, so the tests try it all; ui_rec.py has the keys and the Takes window.

A recording from the microphone (recordings.py) or a part of played notes
(parts.py) can hold takes: each time the same bars are recorded again (a
pass of loop recording, a punch in, Control+R or R over it) the new
recording is kept as a take of that clip, not put on another track. One
take is heard ("the active take"), or a comp: the clip's bars cut into
sections, each with the take chosen for it, joined with short crossfades.

In the loop the song keeps for the clip (beside what it had before):

    "takes": [TAKE, ...]    each take
    "take": 2               the active take, counted from 0
    "comp": {"sections": [{"at": A, "take": 1}, ...], "xfade_ms": 10}
                            the comp, when there is one: each section
                            from its "at" to the next one's

A take of recorded sound:
    {"name", "file" (inside Recordings), "seconds" (from its place on),
     "lead" (seconds in its file before its place), "at" (where its place
     is, in seconds from the clip's origin), "recorded", "tempo", "pass"
     (the pass of loop recording it was, from 0), "partial" (a last pass
     that was stopped part way)}
A take of notes:
    {"name", "notes" (beats from the clip's start), "at" and "beats" (the
     beats it was recorded over, from the clip's start), "recorded"}

Where things are. A clip of recorded sound is played as it is, not moved
in tempo, so its takes and sections are counted in seconds from its
"origin": the moment the clip's start was when it was made. Moving the
clip moves the origin with it; cutting the clip, slipping it or trimming
it (bars.py, clips.py: "cut": {"from_seconds"}) changes only which part of
it is heard, as for a single recording. A clip of notes counts beats from
its start; a part that was cut in two keeps its notes but no longer offers
its takes ("take_span" says the length the takes were made for).

What the song file has at the top of such a loop is the active take, as a
single recording would have it ("file", "lead", "seconds" of the whole
clip; "notes" of what is heard, for a part), so an older Sona Studio
plays the active take and keeps the rest.

Nothing here removes a sound file: deleting a take takes it out of the
clip, and its file stays in Recordings.
"""

import copy
import time

from . import recordings
from . import tempo as tempos

EPS = 1e-6
XFADE_MS = 10               # the crossfade where two sections meet, as it comes
XFADE_LIMITS = (0, 500)
XFADE_STEPS = [0, 5, 10, 20, 50, 100, 200, 500]
SPLITS = [("bar", "every bar"), ("2", "every 2 bars"), ("4", "every 4 bars"), ("8", "every 8 bars"),
          ("markers", "at the markers and sections")]
MOST_TAKES = 100


def _song():
    from . import song      # (song.py brings this module in)
    return song


def _clips():
    from . import clips
    return clips


# ----- what a clip is -----

def kind(loop):
    """'audio' for a recording from the microphone, 'notes' for a part of
    played notes, None for anything else (it holds no takes)."""
    if recordings.is_recording(loop):
        return "audio"
    if isinstance(loop, dict) and loop.get("kind") == "part":
        return "notes"
    return None


def has_takes(loop):
    """Whether the clip holds takes that can be chosen."""
    k = kind(loop)
    takes = loop.get("takes") if isinstance(loop, dict) else None
    if k is None or not isinstance(takes, list) or not takes:
        return False
    if k == "notes":
        span = loop.get("take_span")
        return isinstance(span, (int, float)) and abs(float(span) - _song().loop_beats(loop)) < 1e-4
    return True


def takes_of(loop):
    return loop["takes"] if has_takes(loop) else []


def active(loop):
    n = len(takes_of(loop))
    try:
        k = int(loop.get("take", n - 1))
    except (TypeError, ValueError):
        k = n - 1
    return max(0, min(n - 1, k))


def comp_of(loop):
    comp = loop.get("comp") if has_takes(loop) else None
    if not isinstance(comp, dict) or not isinstance(comp.get("sections"), list) or not comp["sections"]:
        return None
    return comp


def xfade_ms(loop):
    comp = loop.get("comp") if isinstance(loop.get("comp"), dict) else {}
    try:
        return max(XFADE_LIMITS[0], min(XFADE_LIMITS[1], float(comp.get("xfade_ms", XFADE_MS))))
    except (TypeError, ValueError):
        return float(XFADE_MS)


# ----- places -----

def origin(song, item):
    """Where the clip's origin is, in seconds from the start of the song
    (audio); its start, in beats (notes)."""
    if kind(item["loop"]) == "notes":
        return float(item["start"])
    cut = item["loop"].get("cut") if isinstance(item["loop"].get("cut"), dict) else {}
    return song.tempos.seconds_at(item["start"]) - float(cut.get("from_seconds", 0.0) or 0.0)


def window(song, item):
    """The part of the clip that is heard, (from, to), counted as takes are
    (seconds from the origin; beats from the start)."""
    length = float(_song().loop_beats(item["loop"]))
    if kind(item["loop"]) == "notes":
        return 0.0, length
    o = origin(song, item)
    return (song.tempos.seconds_at(item["start"]) - o,
            song.tempos.seconds_at(item["start"] + length) - o)


def to_beat(song, item, x):
    """A place counted as takes are, as a beat of the song."""
    if kind(item["loop"]) == "notes":
        return float(item["start"]) + x
    return song.tempos.beat_at(origin(song, item) + x)


def from_beat(song, item, beat):
    """A beat of the song, counted as takes are."""
    if kind(item["loop"]) == "notes":
        return beat - float(item["start"])
    return song.tempos.seconds_at(beat) - origin(song, item)


def take_span(loop, take):
    """(from, to) where a take has sound, counted as takes are."""
    if kind(loop) == "notes":
        a = float(take.get("at", 0.0))
        return a, a + float(take.get("beats", 0.0))
    a = float(take.get("at", 0.0))
    return a, a + float(take.get("seconds", 0.0))


# ----- sections -----

def sections(song, item):
    """What is heard, as [(from, to, take)], counted as takes are, over the
    part of the clip that is heard: the comp's sections, or the whole clip
    with the active take."""
    loop = item["loop"]
    w0, w1 = window(song, item)
    comp = comp_of(loop)
    n = len(takes_of(loop))
    if comp is None:
        return [(w0, w1, active(loop))]
    cuts = sorted((float(s.get("at", 0.0)), int(s.get("take", 0))) for s in comp["sections"]
                  if isinstance(s, dict))
    out = []
    for i, (a, k) in enumerate(cuts):
        b = cuts[i + 1][0] if i + 1 < len(cuts) else w1
        a, b = max(a, w0) if i else w0, min(b, w1)
        if b - a > EPS:
            out.append((a, b, max(0, min(n - 1, k))))
    return out or [(w0, w1, active(loop))]


def _store_sections(loop, secs):
    """Keeps sections [(from, to, take)] as the comp, with neighbours that
    use the same take joined."""
    joined = []
    for a, b, k in secs:
        if joined and joined[-1][2] == k:
            joined[-1] = (joined[-1][0], b, k)
        else:
            joined.append((a, b, k))
    comp = loop.get("comp") if isinstance(loop.get("comp"), dict) else {}
    loop["comp"] = {"sections": [{"at": _round(a), "take": k} for a, _b, k in joined],
                    "xfade_ms": comp.get("xfade_ms", XFADE_MS)}


def _round(x):
    x = float(x)
    return int(round(x)) if abs(x - round(x)) < 1e-9 else round(x, 6)


def put_in_comp(song, item, a, b, k):
    """The take k is heard from a to b (counted as takes are); the rest
    stays as it was."""
    loop = item["loop"]
    secs = sections(song, item)
    out = []
    for x0, x1, t in secs:
        if x1 <= a + EPS or x0 >= b - EPS:
            out.append((x0, x1, t))
            continue
        if x0 < a - EPS:
            out.append((x0, a, t))
        if x1 > b + EPS:
            out.append((b, x1, t))
    out.append((max(a, secs[0][0]), min(b, secs[-1][1]), k))
    out.sort()
    _store_sections(loop, out)


# ----- keeping the top of the loop as the active take -----

def refresh(song, item):
    """After the takes or the comp changed: what is at the top of the loop
    (for everything else that reads it, and an older Sona Studio)."""
    loop = item["loop"]
    takes = takes_of(loop)
    if not takes:
        return
    k = active(loop)
    comp = comp_of(loop)
    if comp is not None and len(sections(song, item)) == 1:
        # One section left: that take is heard, and there is no comp.
        k = sections(song, item)[0][2]
        comp = None
    loop["take"] = k
    if comp is None:
        loop.pop("comp", None)
    take = takes[k]
    n = len(takes)
    if kind(loop) == "notes":
        loop["notes"] = notes_heard(song, item)
        return
    for key in ("file", "lead", "recorded", "tempo"):
        if key in take:
            loop[key] = take[key]
    loop["id"] = "rec:" + str(take.get("file", ""))
    # The clip's sound, from its origin on: the longest of its takes.
    loop["seconds"] = round(max(take_span(loop, t)[1] for t in takes), 3)
    loop["name"] = (f"Comp of {n} takes" if comp is not None else f"Take {k + 1} of {n}") if n > 1 else take.get("name", "Take")


def as_take(song, item):
    """The clip as it is now, as its first take."""
    loop = item["loop"]
    now = time.strftime("%Y-%m-%d %H:%M")
    if kind(loop) == "notes":
        return {"name": "Take 1", "notes": copy.deepcopy(loop.get("notes") or []), "at": 0.0,
                "beats": float(_song().loop_beats(loop)), "recorded": loop.get("recorded", now)}
    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
    seconds = float(cut.get("from_seconds", 0.0) or 0.0) + float(loop.get("seconds") or 0.0)
    take = {"name": loop.get("name", "Take"), "file": loop.get("file", ""), "seconds": round(seconds, 3),
            "lead": float(loop.get("lead") or 0.0), "at": 0.0, "recorded": loop.get("recorded", now)}
    if loop.get("tempo"):
        take["tempo"] = loop["tempo"]
    return take


def make_group(song, item):
    """A clip without takes becomes one with itself as take 1."""
    loop = item["loop"]
    if has_takes(loop):
        return
    loop["takes"] = [as_take(song, item)]
    loop["take"] = 0
    loop.pop("comp", None)
    if kind(loop) == "notes":
        loop["take_span"] = _round(_song().loop_beats(loop))


# ----- words -----

def _when(take):
    try:
        t = time.strptime(str(take.get("recorded")), "%Y-%m-%d %H:%M")
    except ValueError:
        return ""
    return f", recorded at {time.strftime('%H:%M', t)}"


def take_words(song, item, k, heard=True):
    """'Take 3 of 5, recorded at 14:05, bars 1 to 4, heard.'"""
    loop = item["loop"]
    takes = takes_of(loop)
    if not takes:
        return f"{loop.get('name', 'This clip')} has one take."
    take = takes[k]
    a, b = take_span(loop, take)
    w0, w1 = window(song, item)
    a, b = max(a, w0), min(b, w1)
    words = f"Take {k + 1} of {len(takes)}{_when(take)}"
    if take.get("partial"):
        words += ", stopped part way"
    if b - a > EPS:
        words += ", " + _song().bars_words(to_beat(song, item, a), to_beat(song, item, b), song.meter)
    else:
        words += ", no sound in the part of the clip that is heard"
    if heard:
        comp = comp_of(loop)
        if comp is None and k == active(loop):
            words += ", heard"
        elif comp is not None:
            used = sum(1 for _a, _b, t in sections(song, item) if t == k)
            if used:
                words += f", in {used} section{'s' if used != 1 else ''} of the comp"
    return words + "."


def section_words(song, item, i):
    """'Bars 3 to 4: take 2.' (and when that take has no sound there)."""
    secs = sections(song, item)
    a, b, k = secs[i]
    loop = item["loop"]
    take = takes_of(loop)[k]
    ta, tb = take_span(loop, take)
    where = _song().bars_words(to_beat(song, item, a), to_beat(song, item, b), song.meter)
    words = f"{where[0].upper()}{where[1:]}: take {k + 1}"
    if tb <= a + EPS or ta >= b - EPS:
        words += ", which has no sound here"
    elif ta > a + EPS or tb < b - EPS:
        words += ", which has sound in only part of it"
    return words + "."


def summary(song, item):
    """What the I key adds about the takes of a clip."""
    loop = item["loop"]
    takes = takes_of(loop)
    if len(takes) < 2 and comp_of(loop) is None:
        return ""
    comp = comp_of(loop)
    if comp is None:
        return f" It has {len(takes)} takes; take {active(loop) + 1} is heard. Control+Shift+Y opens its takes."
    secs = sections(song, item)
    return (f" It has {len(takes)} takes, heard as a comp of {len(secs)} sections with "
            f"{xfade_words(xfade_ms(loop))} crossfades. Control+Shift+Y opens its takes.")


def xfade_words(ms):
    ms = int(round(ms))
    return "no" if ms <= 0 else f"{ms} millisecond"


# ----- what is heard: notes -----

def notes_heard(song, item):
    """The notes a part with takes plays: each section's from its take."""
    loop = item["loop"]
    takes = takes_of(loop)
    out = []
    for a, b, k in sections(song, item):
        for n in takes[k].get("notes") or []:
            if a - EPS <= float(n["beat"]) < b - EPS:
                m = dict(n)
                m["length"] = max(0.02, min(float(n["length"]), b - float(n["beat"])))
                out.append(m)
    out.sort(key=lambda n: (n["beat"], n.get("pitch", 0)))
    return out


# ----- what is heard: recorded sound -----

def engine_clips(song, item, resolve):
    """The clips the engine is given for a clip of recorded sound with
    takes: one for each section, each from its take's sound file, the
    sections meeting with crossfades. A take whose file is missing is
    silent. Returns a list (Song.engine_tracks)."""
    from . import library
    loop = item["loop"]
    takes = takes_of(loop)
    tmap = song.tempos
    o = origin(song, item)
    w0, w1 = window(song, item)
    secs = sections(song, item)
    comp = comp_of(loop)
    xf = xfade_ms(loop) / 1000.0 if comp is not None else 0.0
    own = _clips().settings(loop)
    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
    out = []
    last = len(secs) - 1
    for n, (a, b, k) in enumerate(secs):
        take = takes[k]
        path = resolve({"kind": "audio", "source": recordings.SOURCE, "file": take.get("file", "")}) if resolve else None
        if path is None:
            continue
        lead = float(take.get("lead") or 0.0)
        t0, t1 = take_span(loop, take)
        file_from = t0 - lead
        lo = a - (xf / 2 if n > 0 else 0.0)
        hi = b + (xf / 2 if n < last else 0.0)
        if n == 0 and not cut.get("from_seconds"):
            lo = a - lead           # (someone who came in a little early is heard, as with one recording)
        lo, hi = max(lo, file_from), min(hi, t1 + (lead if n == last and not cut.get("end") else 0.0))
        if n == last:
            hi = min(hi, w1)
        if hi - lo < 0.002:
            continue
        offset = lo - file_from
        at = o + lo
        if at < 0:
            offset -= at
            at = 0.0
        start = tmap.beat_at(at)
        end = tmap.beat_at(o + hi)
        audio = {"file": path, "stretch": False, "bpm": 0, "beats": 0, "semitones": 0,
                 "gain_db": library.gain_for(loop) + own["db"]}
        if offset > 1e-6:
            audio["offset"] = round(offset, 6)
        from . import audioedit
        audioedit.engine_sound(audio, loop)     # pitch, phase, mono (audioedit.py)
        if n > 0:
            audio["fade_in"] = xf if xf > 0 else True
        elif own["fade_in"]:
            audio["fade_in"] = tempos.span(tmap, item["start"], 0, own["fade_in"])
        elif cut.get("from_seconds"):
            audio["fade_in"] = True
        if n < last:
            audio["fade_out"] = xf if xf > 0 else True
        elif own["fade_out"]:
            end_beat = item["start"] + _song().loop_beats(loop)
            audio["fade_out"] = tempos.span(tmap, end_beat, -own["fade_out"], 0)
        elif hi < t1 - EPS or cut.get("end"):
            audio["fade_out"] = True
        out.append({"start": _round(start), "length": round(end - start, 9),
                    "name": take.get("name", "Take"), "audio": audio})
    return out


def flatten_pieces(song, item, resolve):
    """For "Flatten the comp": the pieces of sound the engine joins into one
    file ("join_audio"), and where that file begins. Returns (pieces,
    seconds, lead) or (None, words why not). Each piece: {"file", "offset"
    (seconds into it), "at" (seconds into the new file), "length",
    "fade_in", "fade_out"} (fades in seconds). The clip's own volume and
    fades are not put in the file: they stay the clip's."""
    loop = item["loop"]
    secs = sections(song, item)
    takes = takes_of(loop)
    o = origin(song, item)
    w0, w1 = window(song, item)
    xf = xfade_ms(loop) / 1000.0 if comp_of(loop) is not None else 0.0
    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
    lead = 0.0
    if not cut.get("from_seconds"):
        first = takes[secs[0][2]]
        lead = min(float(first.get("lead") or 0.0), max(0.0, o + w0))
    begin = w0 - lead
    pieces = []
    last = len(secs) - 1
    for n, (a, b, k) in enumerate(secs):
        take = takes[k]
        path = resolve({"kind": "audio", "source": recordings.SOURCE, "file": take.get("file", "")}) if resolve else None
        if path is None:
            return None, f"The sound file of take {k + 1} is missing, so the comp can't be made into one clip."
        t0, t1 = take_span(loop, take)
        file_from = t0 - float(take.get("lead") or 0.0)
        lo = begin if n == 0 else a - xf / 2
        hi = w1 if n == last else b + xf / 2
        lo, hi = max(lo, file_from), min(hi, t1)
        if hi - lo < 0.002:
            continue
        pieces.append({"file": path, "offset": round(lo - file_from, 6), "at": round(lo - begin, 6),
                       "length": round(hi - lo, 6), "fade_in": xf if n > 0 else 0.0,
                       "fade_out": xf if n < last else 0.0})
    if not pieces:
        return None, "None of the takes has sound in this clip, so there is nothing to make into one clip."
    return pieces, round(w1 - begin, 6), round(lead, 6)


def flattened(song, track_index, item, rel_file, seconds, lead, words_name="Comp"):
    """The clip becomes one recording, the joined file (after the engine
    made it). One change to undo. Returns words to say."""
    loop = item["loop"]
    track = song.tracks[track_index]
    n = len(takes_of(loop))
    song.change(f"flatten the takes of {loop['name']} on {track['name']}")
    for key in ("takes", "take", "comp", "take_span", "cut"):
        loop.pop(key, None)
    loop.update({"file": rel_file, "id": "rec:" + rel_file, "seconds": round(float(seconds) - float(lead), 3),
                 "lead": round(float(lead), 4), "name": words_name,
                 "recorded": time.strftime("%Y-%m-%d %H:%M")})
    return (f"The {n} takes are now one clip, {words_name}, as they were heard. Their own sound files stay "
            f"in Recordings, and Control+Z brings the takes back.")


def flatten_notes(song, track_index, item):
    """A part with takes becomes a plain part, with the notes it plays."""
    loop = item["loop"]
    track = song.tracks[track_index]
    n = len(takes_of(loop))
    song.change(f"flatten the takes of {loop['name']} on {track['name']}")
    loop["notes"] = notes_heard(song, item)
    for key in ("takes", "take", "comp", "take_span"):
        loop.pop(key, None)
    return f"The {n} takes are now one part, {loop['name']}, with the notes it played. Control+Z brings the takes back."


# ----- choosing -----

def _save_edits(song, item):
    """A part's notes may have been changed (the Notes list, quantize):
    when only one take is heard, the change is that take's, so it is kept
    before another take is chosen."""
    loop = item["loop"]
    if kind(loop) == "notes" and comp_of(loop) is None and has_takes(loop):
        loop["takes"][active(loop)]["notes"] = copy.deepcopy(loop.get("notes") or [])


def choose(song, track_index, item, k):
    """The take k is heard over the whole clip (the comp, if any, goes)."""
    loop = item["loop"]
    takes = takes_of(loop)
    if not 0 <= k < len(takes):
        return "There is no such take."
    if comp_of(loop) is None and k == active(loop):
        return take_words(song, item, k)
    track = song.tracks[track_index]
    song.change(f"choose take {k + 1} of {loop['name']} on {track['name']}")
    _save_edits(song, item)
    loop["take"] = k
    loop.pop("comp", None)
    refresh(song, item)
    return take_words(song, item, k)


def step(song, track_index, item, direction):
    """Y and Shift+Y: the next take, or the one before, heard."""
    takes = takes_of(item["loop"])
    if len(takes) < 2:
        return f"{item['loop']['name']} has only one take."
    k = (active(item["loop"]) + direction) % len(takes)
    return choose(song, track_index, item, k)


def delete(song, track_index, item, k):
    """Takes take k out of the clip (its sound file stays)."""
    loop = item["loop"]
    takes = takes_of(loop)
    if len(takes) < 2:
        return "This is the only take. Delete in Song deletes the whole clip."
    if not 0 <= k < len(takes):
        return "There is no such take."
    track = song.tracks[track_index]
    song.change(f"delete take {k + 1} of {loop['name']} on {track['name']}")
    _save_edits(song, item)
    secs = sections(song, item) if comp_of(loop) is not None else None
    was = active(loop)
    del loop["takes"][k]
    new_active = was if was < k else max(0, was - 1)
    loop["take"] = new_active
    if secs is not None:
        moved = [(a, b, (t if t < k else t - 1) if t != k else new_active) for a, b, t in secs]
        _store_sections(loop, moved)
        if len({t for _a, _b, t in moved}) == 1:
            loop["take"] = moved[0][2]
            loop.pop("comp", None)
    refresh(song, item)
    return f"Take {k + 1} is taken out of the clip; its sound file stays in Recordings. {len(loop['takes'])} take{'s' if len(loop['takes']) != 1 else ''} left."


# ----- the comp -----

def start_comp(song, item):
    """A comp of one section, the active take, when there is none yet
    (nothing heard changes)."""
    loop = item["loop"]
    if comp_of(loop) is None:
        w0, w1 = window(song, item)
        _store_sections(loop, [(w0, w1, active(loop))])


def boundaries(song, item, how):
    """Where sections begin for "Sections: every bar" and the rest, as
    beats of the song inside the clip."""
    start = float(item["start"])
    end = start + float(_song().loop_beats(item["loop"]))
    m = song.meter
    out = []
    if how == "markers":
        out = [mk["beat"] for mk in song.markers] + [s["beat"] for s in song.sections]
    else:
        every = 1 if how == "bar" else int(how)
        bar = m.bar_of(start + EPS)
        b = m.bar_start(bar)
        count = 0
        while b < end - EPS and count < 10000:
            if b > start + EPS and (bar - m.bar_of(start + EPS)) % every == 0:
                out.append(b)
            bar += 1
            b = m.bar_start(bar)
            count += 1
    return sorted({round(x, 6) for x in out if start + EPS < x < end - EPS})


def split_every(song, track_index, item, how):
    """The comp's sections made anew (every bar, every 2, 4 or 8 bars, or at
    the markers and sections), each keeping the take that was heard at
    its start."""
    loop = item["loop"]
    track = song.tracks[track_index]
    label = dict(SPLITS).get(how, how)
    before = sections(song, item)
    cuts = [from_beat(song, item, b) for b in boundaries(song, item, how)]
    w0, w1 = window(song, item)
    edges = [w0] + [c for c in cuts if w0 + EPS < c < w1 - EPS] + [w1]
    new = []
    for a, b in zip(edges, edges[1:]):
        k = next((t for x0, x1, t in before if x0 - EPS <= a < x1 - EPS), before[-1][2])
        new.append((a, b, k))
    song.change(f"sections {label} in the takes of {loop['name']} on {track['name']}")
    comp = loop.get("comp") if isinstance(loop.get("comp"), dict) else {}
    loop["comp"] = {"sections": [{"at": _round(a), "take": k} for a, _b, k in new],
                    "xfade_ms": comp.get("xfade_ms", XFADE_MS)}
    refresh(song, item)
    n = len(new)
    return f"{n} section{'s' if n != 1 else ''}, {label}. Left and Right choose the take of each."


def split_section(song, track_index, item, i):
    """K: the section is cut in two at the bar nearest its middle (or, for
    a section within one bar, at its middle beat)."""
    loop = item["loop"]
    secs = sections(song, item)
    a, b, k = secs[i]
    ba, bb = to_beat(song, item, a), to_beat(song, item, b)
    m = song.meter
    bars_in = [m.bar_start(n) for n in range(m.bar_of(ba + EPS) + 1, m.bar_of(bb - EPS) + 1)]
    bars_in = [x for x in bars_in if ba + EPS < x < bb - EPS]
    if bars_in:
        mid = (ba + bb) / 2
        at = min(bars_in, key=lambda x: abs(x - mid))
    else:
        at = round((ba + bb) / 2 * 4) / 4
        if not ba + 0.2 < at < bb - 0.2:
            return "This section is too short to cut in two."
    track = song.tracks[track_index]
    song.change(f"cut a section of the takes of {loop['name']} on {track['name']}")
    c = from_beat(song, item, at)
    new = secs[:i] + [(a, c, k), (c, b, k)] + secs[i + 1:]
    comp = loop.get("comp") if isinstance(loop.get("comp"), dict) else {}
    loop["comp"] = {"sections": [{"at": _round(x0), "take": t} for x0, _x1, t in new],
                    "xfade_ms": comp.get("xfade_ms", XFADE_MS)}
    refresh(song, item)
    return f"Cut in two at {_song().place_words(at, False, song.meter)}. " + section_words(song, item, i)


def join_section(song, track_index, item, i):
    """J: the section and the next one become one, with this one's take."""
    loop = item["loop"]
    secs = sections(song, item)
    if i + 1 >= len(secs):
        return "This is the last section: there is none after it to join."
    track = song.tracks[track_index]
    song.change(f"join two sections of the takes of {loop['name']} on {track['name']}")
    a, _b, k = secs[i]
    new = secs[:i] + [(a, secs[i + 1][1], k)] + secs[i + 2:]
    comp = loop.get("comp") if isinstance(loop.get("comp"), dict) else {}
    loop["comp"] = {"sections": [{"at": _round(x0), "take": t} for x0, _x1, t in new],
                    "xfade_ms": comp.get("xfade_ms", XFADE_MS)}
    refresh(song, item)
    return "Joined with the next section. " + section_words(song, item, i)


def choose_for_section(song, track_index, item, i, direction=None, k=None):
    """Left and Right: the next take, or the one before, for section i (or
    take k). Makes a comp if there was none."""
    loop = item["loop"]
    takes = takes_of(loop)
    if len(takes) < 2:
        return f"{loop['name']} has only one take."
    start_comp(song, item)
    secs = sections(song, item)
    if not 0 <= i < len(secs):
        return "There is no such section."
    a, b, now = secs[i]
    if k is None:
        k = (now + (direction or 1)) % len(takes)
    track = song.tracks[track_index]
    song.change(f"take {k + 1} for a section of {loop['name']} on {track['name']}")
    _save_edits(song, item)
    new = secs[:i] + [(a, b, k)] + secs[i + 1:]
    comp = loop.get("comp") if isinstance(loop.get("comp"), dict) else {}
    loop["comp"] = {"sections": [{"at": _round(x0), "take": t} for x0, _x1, t in new],
                    "xfade_ms": comp.get("xfade_ms", XFADE_MS)}
    refresh(song, item)
    return section_words(song, item, i)


def set_xfade(song, track_index, item, ms):
    """The length of the crossfades where sections meet."""
    loop = item["loop"]
    ms = int(max(XFADE_LIMITS[0], min(XFADE_LIMITS[1], round(float(ms)))))
    start_comp(song, item)
    if int(round(xfade_ms(loop))) == ms:
        return f"Crossfades: {xfade_words(ms)}{'s' if ms > 0 else ''}."
    track = song.tracks[track_index]
    song.change(f"crossfades of {ms} milliseconds in {loop['name']} on {track['name']}")
    loop["comp"]["xfade_ms"] = ms
    refresh(song, item)
    return f"Crossfades: {xfade_words(ms)}{'s' if ms > 0 else ''}."


def step_xfade(song, track_index, item, direction):
    now = xfade_ms(item["loop"])
    steps = XFADE_STEPS
    if direction > 0:
        ms = next((s for s in steps if s > now + 0.5), steps[-1])
    else:
        ms = next((s for s in reversed(steps) if s < now - 0.5), steps[0])
    return set_xfade(song, track_index, item, ms)


# ----- recording onto a clip -----

def covering(song, track, a, b, want):
    """The clip on the track of that kind ('audio' or 'notes') that covers
    the beats a to b, or None."""
    for item in track["items"]:
        if kind(item["loop"]) != want:
            continue
        if want == "notes" and item["loop"].get("take_span") is not None and not has_takes(item["loop"]):
            continue        # (a piece of a cut part: it no longer has its takes)
        if item["start"] <= a + 1e-4 and song.item_end(item) >= b - 1e-4:
            return item
    return None


def audio_take(number, rel_file, take, at, tempo, place, now=None, pass_no=None):
    """A take of recorded sound, from what the engine said of it."""
    out = {"name": f"Take {number}", "file": rel_file, "seconds": round(float(take.get("seconds") or 0.0), 3),
           "lead": round(float(take.get("lead") or 0.0), 4), "at": _round(at),
           "recorded": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
           "tempo": tempos.tidy(tempos.bpm_at(tempo, place))}
    if pass_no is not None:
        out["pass"] = int(pass_no)
    if take.get("partial"):
        out["partial"] = True
    return out


def onto(song, track_index, item, new_takes, a, b, words_what, grow_to=None):
    """New takes (made for this clip: "at" counted from its origin) are
    added to a clip that covers a to b (beats). Recorded over the whole
    clip, the newest is heard; over part of it, the comp has the newest
    from a to b and the rest as it was. One change to undo. Returns words."""
    loop = item["loop"]
    track = song.tracks[track_index]
    song.change(f"record {words_what} on {track['name']}, {_song().bars_words(a, b, song.meter)}")
    _save_edits(song, item)
    make_group(song, item)
    if grow_to is not None and grow_to > song.item_end(item):
        # Recorded again from the clip's start, for longer: the clip grows.
        beats = _round(grow_to - item["start"])
        loop["beats"] = beats
        if "bars" in loop:
            loop["bars"] = beats / 4
    room = MOST_TAKES - len(loop["takes"])
    kept = new_takes[-room:] if room > 0 else []
    loop["takes"].extend(kept)
    if not kept:
        return f"This clip has {MOST_TAKES} takes already: delete some in its Takes window first."
    newest = len(loop["takes"]) - 1
    whole = a <= item["start"] + 1e-4 and b >= song.item_end(item) - 1e-4
    if whole:
        loop["take"] = newest
        loop.pop("comp", None)
    else:
        put_in_comp(song, item, from_beat(song, item, a), from_beat(song, item, b), newest)
    refresh(song, item)
    n = len(loop["takes"])
    count = len(kept)
    where = _song().bars_words(a, b, song.meter)
    if count == 1:
        heard = "heard" if whole else f"heard in {where}, the rest as before"
        return f"Recorded take {newest + 1} of {n} on {track['name']}, {where}, {heard}."
    return (f"Recorded {count} takes on {track['name']}, {where}: takes {n - count + 1} to {n} of {n}. "
            f"Take {newest + 1} is heard{'' if whole else ' there'}; Y and Shift+Y choose another.")


def new_group(song, track_index, start, beats, takes_list, words_what):
    """A new clip of recorded sound with these takes ("at" from its start),
    on the track if there is room, else on a new track like it. Returns
    (the track's index, words)."""
    track = song.tracks[track_index]
    Song = _song()
    where = Song.bars_words(start, start + beats, song.meter)
    index = track_index
    note = ""
    if not song.is_free(track, start, beats):
        index = None
    song.change(f"record {words_what} on {track['name']}, {where}")
    if index is None:
        new = song.new_track(track["sound"])
        names = {t["name"] for t in song.tracks if t is not new}
        n = 2
        while f"{track['name']} {n}" in names:
            n += 1
        new["name"] = f"{track['name']} {n}"
        index = len(song.tracks) - 1
        note = f", a new track, because {track['name']} already has something there"
    k = len(takes_list) - 1
    first = takes_list[k]
    loop = {"kind": "audio", "source": recordings.SOURCE, "id": "rec:" + first["file"], "name": first["name"],
            "file": first["file"], "sound": recordings.SOUND, "category": "Recordings",
            "seconds": first["seconds"], "lead": first["lead"], "beats": _round(beats), "bars": beats / 4,
            "stretch": False, "bpm": None, "key": None, "key_sure": False, "gain_db": 0.0,
            "recorded": first["recorded"], "tempo": first.get("tempo"), "takes": list(takes_list), "take": k}
    item = {"start": float(start), "loop": loop}
    song.tracks[index]["items"].append(item)
    song.tracks[index]["items"].sort(key=lambda i: i["start"])
    refresh(song, item)
    name = song.tracks[index]["name"]
    if len(takes_list) == 1:
        return index, f"Recorded {recordings.seconds_words(first['seconds'])} on {name}{note}, {where}."
    return index, (f"Recorded {len(takes_list)} takes on {name}{note}, {where}. Take {k + 1} is heard; "
                   f"Y and Shift+Y choose another.")


def land_audio(song, track_index, results, place, a, b, legacy=False):
    """Puts what one sound input recorded in the song.

    results: [(number, rel_file, take)] from the engine, each take {"seconds"
    (from its place on), "lead", "pass", "partial"}; place: the beat they
    were recorded from (the loop's start, for loop recording); a, b: the
    beats they are heard over (the punch in and out; the loop; or the
    take's own length). legacy: Control+R with no track armed, as it
    always was when nothing covers those bars (recordings.place).
    Returns (the track's index, words)."""
    track = song.tracks[track_index] if 0 <= track_index < len(song.tracks) else None
    tmap = song.tempos
    what = "takes" if len(results) > 1 else "a take"
    item = covering(song, track, a, b, "audio") if track is not None else None
    grow = None
    if item is None and track is not None:
        # Recorded again from where a recording begins, for longer than it
        # lasts: a take of it, and the clip grows (when there is room).
        same = next((i for i in track["items"] if kind(i["loop"]) == "audio" and abs(i["start"] - a) < 1e-4), None)
        if same is not None and all(i is same or song.item_end(i) <= song.item_end(same) or i["start"] >= b
                                    for i in track["items"]):
            item, grow = same, b
    if item is not None:
        o = origin(song, item)
        new = [audio_take(n, rel, take, tmap.seconds_at(place) - o, tmap, place, pass_no=take.get("pass"))
               for n, rel, take in results]
        return track_index, onto(song, track_index, item, new, a, b, what, grow_to=grow)
    n, rel, take = results[-1]
    plain_length = recordings.beats_for(float(take.get("seconds") or 0), tmap, place)
    if legacy and len(results) == 1 and abs(a - place) < 1e-6 and abs(b - (place + plain_length)) < 1e-6:
        loop = recordings.take_loop(n, rel, take, tmap, at=place)
        return recordings.place(song, track_index, place, loop)
    if track is None or track["sound"] not in recordings_sounds():
        # Recorded from a track that can't hold recorded sound: on the
        # first track of recorded sound with room there, or a new one.
        index = next((i for i, t in enumerate(song.tracks)
                      if t["sound"] == recordings.SOUND and song.is_free(t, a, b - a)), None)
        if index is None:
            song.change("make a track for the recording")
            new_track = song.new_track(recordings.SOUND)
            new_track["name"] = recordings.track_name(song, but=new_track)
            index = len(song.tracks) - 1
            song.undo_stack.pop()       # (one thing to undo: the recording)
        track_index = index
    o = tmap.seconds_at(a)
    new = [audio_take(n, rel, take, tmap.seconds_at(place) - o, tmap, place, pass_no=take.get("pass"))
           for n, rel, take in results]
    return new_group(song, track_index, a, b - a, new, what)


def recordings_sounds():
    from . import library
    return library.AUDIO_SOUNDS


# ----- notes -----

def note_passes(played, a, length):
    """Notes recorded while the song went round a to a+length (their beats
    counted on and on, as the engine gives them): one list for each pass,
    each note's beat counted from a. A note held across the end of a pass
    ends there."""
    passes = {}
    for n in played:
        beat = float(n["beat"])
        k = max(0, int((beat - a + 1e-6) // length)) if length > 0 else 0
        into = beat - a - k * length
        m = dict(n, beat=max(0.0, into))
        m["length"] = max(0.02, min(float(n["length"]), length - m["beat"]))
        passes.setdefault(k, []).append(m)
    return [passes.get(k, []) for k in range(max(passes) + 1)] if passes else []


def land_notes(song, track_index, played, a, b, mode, passes=None, name=None):
    """Puts notes that were recorded on the track, by the track's way of
    recording notes (mode): "takes" (over a part that is there, a take of
    it; else a new part, as R always made), "merge" (added to the part
    there) or "replace" (the part's notes in those beats replaced).

    played: the notes, beats from the start of the song; passes: for loop
    recording, the notes of each pass (note_passes), beats from a. a, b:
    the beats recorded over. Returns (the track's index or None, words)."""
    from . import parts
    track = song.tracks[track_index]
    Song = _song()
    where = Song.bars_words(a, b, song.meter)
    if passes is not None:
        passes = [p for p in passes if p]
        if not passes:
            return None, "Nothing was played, so nothing was recorded."
    elif not played:
        return None, "Nothing was played, so nothing was recorded."
    item = covering(song, track, a, b, "notes")
    if item is None:
        if passes is None:
            return parts.from_recording(song, track_index, a, played, name=name)
        if mode == "merge":
            merged = [dict(n, beat=n["beat"] + a) for p in passes for n in p]
            return parts.from_recording(song, track_index, a, merged, name=name)
        # A part of the loop's length, with a take for each pass.
        if not song.is_free(track, a, b - a):
            return parts.from_recording(song, track_index, a, [dict(n, beat=n["beat"] + a) for n in passes[-1]],
                                        name=name)
        song.change(f"record takes on {track['name']}, {where}")
        part = parts.make(name or parts.next_name(song), track["sound"], passes[-1], b - a)
        part["takes"] = [{"name": f"Take {i + 1}", "notes": parts.clean(p, b - a), "at": 0.0, "beats": _round(b - a),
                          "recorded": time.strftime("%Y-%m-%d %H:%M")} for i, p in enumerate(passes)]
        part["take"] = len(passes) - 1
        part["take_span"] = _round(_song().loop_beats(part))
        new = {"start": float(a), "loop": part}
        track["items"].append(new)
        track["items"].sort(key=lambda i: i["start"])
        refresh(song, new)
        count = sum(len(p) for p in passes)
        return track_index, (f"Recorded {len(passes)} takes on {track['name']}, {where}, {count} notes in all. "
                             f"Take {len(passes)} is heard; Y and Shift+Y choose another.")
    loop = item["loop"]
    s = float(item["start"])
    rel_a, rel_b = a - s, b - s
    if passes is not None:
        lists = [[dict(n, beat=n["beat"] + a - s) for n in p] for p in passes]
    else:
        lists = [[dict(n, beat=float(n["beat"]) - s) for n in played if a - 1e-6 <= float(n["beat"]) < b - 1e-6]]
        if not lists[0]:
            return None, "Nothing was played in the bars recorded, so nothing was recorded."
    length = float(Song.loop_beats(loop))

    def inside(n_list):
        return [dict(n, length=max(0.02, min(float(n["length"]), length - n["beat"]))) for n in n_list
                if 0 <= n["beat"] < length]
    lists = [inside(x) for x in lists]
    if mode == "merge":
        song.change(f"record notes into {loop['name']} on {track['name']}, {where}")
        added = [n for x in lists for n in x]
        loop["notes"] = parts.clean(list(loop.get("notes") or []) + added, length)
        _save_edits(song, item)
        return track_index, (f"Recorded {len(added)} note{'s' if len(added) != 1 else ''} into "
                             f"{loop['name']} on {track['name']}, {where}, with what was there.")
    if mode == "replace":
        song.change(f"record notes over {loop['name']} on {track['name']}, {where}")
        new = lists[-1]
        kept = [n for n in (loop.get("notes") or []) if not rel_a - 1e-6 <= float(n["beat"]) < rel_b - 1e-6]
        loop["notes"] = parts.clean(kept + new, length)
        _save_edits(song, item)
        return track_index, (f"Recorded {len(new)} note{'s' if len(new) != 1 else ''} in place of the notes of "
                             f"{loop['name']} on {track['name']}, {where}.")
    # Takes.
    new_takes = []
    base = len(takes_of(loop)) or 1
    for i, x in enumerate(lists):
        new_takes.append({"name": f"Take {base + i + 1}", "notes": parts.clean(x, length), "at": _round(rel_a),
                          "beats": _round(rel_b - rel_a), "recorded": time.strftime("%Y-%m-%d %H:%M")})
    return track_index, onto(song, track_index, item, new_takes, a, b, "takes" if len(new_takes) > 1 else "a take")


# ----- the song file -----

def read(loop):
    """A clip's takes from a song file, with damaged ones left out (and no
    takes at all when nothing usable is left)."""
    takes = loop.get("takes")
    if takes is None:
        return loop
    k = kind(loop)
    good = []
    for t in takes if isinstance(takes, list) else []:
        if not isinstance(t, dict):
            continue
        try:
            if k == "audio":
                if not isinstance(t.get("file"), str) or not t["file"]:
                    continue
                t["seconds"] = float(t.get("seconds") or 0.0)
                t["lead"] = float(t.get("lead") or 0.0)
                t["at"] = float(t.get("at") or 0.0)
            elif k == "notes":
                if not isinstance(t.get("notes"), list):
                    continue
                t["at"] = float(t.get("at") or 0.0)
                t["beats"] = float(t.get("beats") or 0.0)
            else:
                continue
        except (TypeError, ValueError):
            continue
        t["name"] = str(t.get("name") or f"Take {len(good) + 1}")
        good.append(t)
    if not good:
        for key in ("takes", "take", "comp", "take_span"):
            loop.pop(key, None)
        return loop
    loop["takes"] = good[:MOST_TAKES]
    try:
        loop["take"] = max(0, min(len(loop["takes"]) - 1, int(loop.get("take", 0))))
    except (TypeError, ValueError):
        loop["take"] = 0
    comp = loop.get("comp")
    if comp is not None:
        ok = isinstance(comp, dict) and isinstance(comp.get("sections"), list) and comp["sections"]
        if ok:
            secs = []
            for s in comp["sections"]:
                if isinstance(s, dict) and isinstance(s.get("take"), int) and 0 <= s["take"] < len(loop["takes"]):
                    try:
                        secs.append({"at": float(s.get("at") or 0.0), "take": s["take"]})
                    except (TypeError, ValueError):
                        pass
            ok = bool(secs)
            if ok:
                comp["sections"] = sorted(secs, key=lambda s: s["at"])
                try:
                    comp["xfade_ms"] = max(XFADE_LIMITS[0], min(XFADE_LIMITS[1], float(comp.get("xfade_ms", XFADE_MS))))
                except (TypeError, ValueError):
                    comp["xfade_ms"] = XFADE_MS
        if not ok:
            loop.pop("comp", None)
    return loop


def files(loop):
    """The sound files a clip's takes use (for the credits and missing files)."""
    return [t.get("file") for t in takes_of(loop) if kind(loop) == "audio" and t.get("file")]
