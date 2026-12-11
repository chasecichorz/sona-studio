"""Audio editing: what can be done to a clip of recorded sound (a
recording from the microphone, a recorded loop, one of My loops, a sound
file brought in), beyond its volume and fades (clips.py). No window here,
so the tests try it all; ui_audioedit.py has the keys and the menus.

What a clip keeps, in its loop, so it is saved with the song, copied and
pasted with it, and undone like the rest:

    "clip": {...                    as in clips.py (db, fade_in, fade_out), and
             "fade_in_shape",       "slow", "fast" or "s" (an S-curve); none
             "fade_out_shape":      is even (linear)
             "xfade": 0.02,         seconds of crossfade with the clip just
                                    before it on the track, which it touches
             "reverse": true,       played backwards
             "invert": true,        upside down (the phase turned round)
             "mono": true,          both sides as one
             "pitch": 150}          cents higher (less than 0: lower), the
                                    speed kept
    "ratio": 1.25                   a sound played once, stretched to so many
                                    times the length of its file (to the
                                    song's tempo, or to a length in bars).
                                    Its "seconds", "lead" and where it was
                                    cut are counted in the stretched sound.

"As it came" (clips.py) takes away what is in "clip"; a stretch stays (it
is undone with Control+Z, or stretched back).

Reversing a sound played once: its places ("lead", where it was cut) are
counted in the backwards sound from then on, so splitting, trimming and
slipping it go on as with any other; the same stretch of sound stays in
the clip, played backwards. A loop that follows the tempo goes backwards
once round, and goes round as before.

The engine makes a changed sound into a file of its own, like a stretched
loop (engine/main.cpp, runStretch), and plays that.

Places are beats, as everywhere in song.py; times inside a sound file are
seconds.
"""

import copy
import os

from . import bars, clips

EPS = 1e-6
SHAPES = [("linear", "even"), ("slow", "slow at first"), ("fast", "fast at first"), ("s", "an S-curve")]
SHAPE_NAMES = dict(SHAPES)
XFADES_MS = [0, 5, 10, 20, 50, 100, 250, 500, 1000]
PITCH_CENTS = (-2400, 2400)
RATIO = (0.25, 4.0)
THRESHOLDS = [(-60, "Only true silence"), (-45, "Quiet sounds too"), (-35, "Soft sounds too")]
MIN_SILENCES = [(0.1, "A tenth of a second"), (0.25, "A quarter of a second"), (0.5, "Half a second"),
                (1.0, "A second")]
PAD_BEFORE = 0.010      # seconds kept before each sound Strip silence keeps (its attack)
PAD_AFTER = 0.060       # and after it (its tail)


def _song():
    from . import song
    return song


def _tempos():
    from . import tempo
    return tempo


# ----- words -----

def time_words(seconds):
    """'20 milliseconds', '1 sample', '1.5 seconds'."""
    from . import ticks
    seconds = abs(seconds)
    samples = seconds * ticks.SAMPLE_RATE
    if samples < 0.5:
        return "less than a sample"
    if samples < 9.5:
        n = int(round(samples))
        return f"{n} sample{'s' if n != 1 else ''}"
    if seconds < 0.0095:
        ms = round(seconds * 1000, 1)
        return f"{ms:g} milliseconds"
    if seconds < 1.0:
        ms = int(round(seconds * 1000))
        return f"{ms} millisecond{'s' if ms != 1 else ''}"
    return f"{seconds:.2f}".rstrip("0").rstrip(".") + " seconds"


def pitch_words(cents):
    """'2 semitones higher', '1 semitone and 10 cents lower', 'as it came'."""
    cents = int(round(cents))
    if not cents:
        return "at its own pitch"
    semis, rest = divmod(abs(cents), 100)
    parts = []
    if semis:
        parts.append(f"{semis} semitone{'s' if semis != 1 else ''}")
    if rest:
        parts.append(f"{rest} cent{'s' if rest != 1 else ''}")
    return " and ".join(parts) + (" higher" if cents > 0 else " lower")


def shape_words(shape):
    return SHAPE_NAMES.get(shape or "linear", "even")


def db_words(db):
    """'3.5 decibels louder', 'as it came'."""
    return clips.db_words(db)


def level_words(db):
    """How loud a peak is: '3 decibels below full level', 'at full level'."""
    if db is None or db <= -90:
        return "silent"
    if db > -0.05:
        return "at full level" if db < 0.05 else f"{db:.1f} decibels over full level"
    return f"{-db:.1f}".rstrip("0").rstrip(".") + " decibels below full level"


def describe(loop):
    """What audio editing changed of a clip, for I and W: '' when nothing."""
    if not clips.is_sound(loop):
        return ""
    own = loop.get("clip") if isinstance(loop.get("clip"), dict) else {}
    words = []
    if own.get("reverse"):
        words.append("backwards")
    if own.get("pitch"):
        words.append(pitch_words(own["pitch"]))
    if own.get("invert"):
        words.append("phase inverted")
    if own.get("mono"):
        words.append("in mono")
    if ratio_of(loop) != 1.0:
        words.append(f"stretched to {ratio_of(loop) * 100:.0f} percent of its length")
    for which, word in (("fade_in", "in"), ("fade_out", "out")):
        if own.get(which) and own.get(which + "_shape"):
            words.append(f"fades {word} {shape_words(own[which + '_shape'])}")
    if own.get("xfade"):
        words.append(f"crossfades over {time_words(own['xfade'])} with the clip before it")
    return (" Edited: " + ", ".join(words) + ".") if words else ""


# ----- the clip -----

def own(loop):
    got = loop.get("clip")
    return dict(got) if isinstance(got, dict) else {}


def _put(loop, new):
    """Keeps the clip's own changes; no "clip" at all when there are none."""
    kept = {k: v for k, v in new.items() if v not in (None, False, 0, 0.0, "", "linear")}
    if kept:
        loop["clip"] = kept
    else:
        loop.pop("clip", None)


def ratio_of(loop):
    try:
        r = float(loop.get("ratio") or 1.0)
    except (TypeError, ValueError):
        return 1.0
    return r if RATIO[0] - EPS <= r <= RATIO[1] + EPS else 1.0


def has_takes(loop):
    from . import takes
    return takes.has_takes(loop)


def sound_clip(song, track_index, beat, verb="change"):
    """(track, item) of the clip of sound at the beat, or (None, why not)."""
    track, item = clips.at(song, track_index, beat)
    if track is None:
        return None, "The song is empty."
    if item is None:
        return None, f"Nothing on {track['name']} here to {verb}."
    if not clips.is_sound(item["loop"]):
        return None, (f"{item['loop']['name']} is notes, not recorded sound: its notes (F2) and the track's "
                      f"sound (O) change how it sounds.")
    return (track, item), None


def follows_tempo(loop):
    return bars._follows_tempo(loop)


def clip_seconds(song, item):
    """How long the clip lasts, in seconds, where it is."""
    return _tempos().span(song.tempos, item["start"], 0, _song().loop_beats(item["loop"]))


def sound_seconds(song, item):
    """How long the clip is heard: a recording plays to its end, whatever
    the tempo (recordings.engine_clip), unless it was cut there."""
    loop = item["loop"]
    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
    secs = clip_seconds(song, item)
    if loop.get("seconds") and not cut.get("end") and not follows_tempo(loop):
        secs = max(secs, float(loop["seconds"]))
    return secs


def file_place(loop):
    """(lead, begin, seconds): the clip's sound in its (changed) file: the
    file has "lead" seconds before the clip's place, the clip plays from
    "begin" seconds into the file, for "seconds"."""
    lead = max(0.0, float(loop.get("lead") or 0.0))
    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
    begin = lead + float(cut.get("from_seconds", 0.0) or 0.0)
    return lead, begin, float(loop.get("seconds") or 0.0)


# ----- trim to the playhead -----

def trim_to(song, track_index, beat, which):
    """The clip at the playhead begins (which "start") or ends ("end") at
    the playhead; what is heard stays where it is. (point or None, words)."""
    found, why = _any_clip(song, track_index, beat, "trim")
    if found is None:
        return None, why
    track, item = found
    loop = item["loop"]
    start, length = item["start"], _song().loop_beats(loop)
    into = beat - start
    tm = song.tempos
    if which == "start":
        if into < EPS:
            return None, f"The playhead is where {loop['name']} begins: move it into the clip to trim its start there."
        new = _piece(loop, into, length, song, start)
        new_start = beat
        how = f"starts {time_words(_tempos().span(tm, start, 0, into))} later"
    else:
        if length - into < EPS or into < EPS:
            return None, f"Move the playhead into {loop['name']} to trim its end there."
        new = _piece(loop, 0, into, song, start)
        new_start = start
        how = f"ends {time_words(_tempos().span(tm, beat, 0, length - into))} earlier"
    if new is None:
        return None, f"{loop['name']} has no sound left there."
    song.change(f"trim {loop['name']} to the playhead")
    item["start"], item["loop"] = new_start, new
    track["items"].sort(key=lambda i: i["start"])
    from .song import place_words
    return beat, f"{loop['name']} {how}, at {place_words(beat, False)}."


def _any_clip(song, track_index, beat, verb):
    track, item = clips.at(song, track_index, beat)
    if track is None:
        return None, "The song is empty."
    if item is None:
        return None, f"Nothing on {track['name']} here to {verb}."
    return (track, item), None


def _piece(loop, a, b, song, at):
    new = copy.deepcopy(loop)
    if clips._kind(new) == "round":
        clips._keep_round(new)
    return bars.piece(new, a, b, song.tempos, at)


# ----- fades and crossfades -----

def set_shape(song, track_index, beat, which, shape):
    """which "fade_in" or "fade_out"; shape one of SHAPES."""
    found, why = sound_clip(song, track_index, beat)
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    word = "in" if which == "fade_in" else "out"
    o = own(loop)
    if (o.get(which + "_shape") or "linear") == shape:
        return None, f"{loop['name']} fades {word} {shape_words(shape)} already."
    song.change(f"shape of the fade {word} of {loop['name']}")
    o[which + "_shape"] = shape
    _put(loop, o)
    point = item["start"] if which == "fade_in" else item["start"] + _song().loop_beats(loop)
    words = f"{loop['name']} fades {word} {shape_words(shape)}."
    if not clips.settings(loop)[which]:
        words += f" It has no fade {word} yet: choose how long in the clip's menu (Shift+Enter)."
    return point, words


def before(song, track, item):
    """The clip just before this one on the track, if it ends where this
    one begins (they touch); else None."""
    for other in track["items"]:
        if other is not item and abs(other["start"] + _song().loop_beats(other["loop"]) - item["start"]) < 1e-4:
            return other
    return None


def set_xfade(song, track_index, beat, ms):
    """A crossfade of so many milliseconds between the clip at the
    playhead and the one just before it (0 takes it away)."""
    found, why = sound_clip(song, track_index, beat)
    if found is None:
        return None, why
    track, item = found
    loop = item["loop"]
    prev = before(song, track, item)
    if prev is None:
        return None, (f"{loop['name']} does not touch a clip before it, so there is nothing to crossfade with. "
                      f"Two clips crossfade where one ends and the next begins (Control+K splits one there).")
    if not clips.is_sound(prev["loop"]):
        return None, f"{prev['loop']['name']} before it is notes: only recorded sound crossfades."
    if has_takes(loop) or has_takes(prev["loop"]):
        return None, "A clip with takes crossfades its own sections (Takes and comping, Control+Shift+Y)."
    seconds = max(0.0, ms / 1000.0)
    o = own(loop)
    if abs(float(o.get("xfade") or 0) - seconds) < 1e-6:
        return None, (f"{loop['name']} crossfades like that already." if seconds
                      else f"{loop['name']} has no crossfade.")
    limit = min(clip_seconds(song, item), clip_seconds(song, prev))
    if seconds > limit + EPS:
        return None, f"That is longer than one of the two clips ({time_words(limit)}): choose a shorter crossfade."
    song.change(f"crossfade of {prev['loop']['name']} and {loop['name']}")
    o["xfade"] = round(seconds, 4)
    _put(loop, o)
    from .song import place_words
    if not seconds:
        return item["start"], f"No crossfade between {prev['loop']['name']} and {loop['name']} any more."
    return item["start"], (f"{prev['loop']['name']} crossfades into {loop['name']} over {time_words(seconds)}, "
                           f"at {place_words(item['start'], False)}.")


def engine_shapes(audio, loop, xfade_in=False, xfade_out=False):
    """The fade shapes for the engine ("fade_in_shape": "concave" ...)."""
    o = own(loop)
    for which in ("fade_in", "fade_out"):
        shape = o.get(which + "_shape")
        if shape == "s":
            audio[which + "_shape"] = "s"
        elif shape == "slow":
            audio[which + "_shape"] = "concave" if which == "fade_in" else "convex"
        elif shape == "fast":
            audio[which + "_shape"] = "convex" if which == "fade_in" else "concave"
    # A crossfade is even on both sides, so the sound keeps its level
    # through the join (measured: a steady tone cut and crossfaded stays
    # within 0.1 dB; with both sides convex, "equal power", it swells 3 dB).
    if xfade_in:
        audio.pop("fade_in_shape", None)
    if xfade_out:
        audio.pop("fade_out_shape", None)


def engine_sound(audio, loop):
    """The changes of the sound itself, for the engine (clips.engine_clip
    and takes.engine_clips)."""
    o = own(loop)
    for flag in ("reverse", "invert", "mono"):
        if o.get(flag):
            audio[flag] = True
    if o.get("pitch"):
        audio["semitones"] = round(float(audio.get("semitones", 0.0)) + float(o["pitch"]) / 100.0, 4)
    r = ratio_of(loop)
    if r != 1.0 and not follows_tempo(loop):
        audio["ratio"] = round(r, 6)


def engine_crossfades(song, track, lists):
    """Overlaps the clips that crossfade (the engine clips of each item of
    the track, in its order, lists[n] for track["items"][n]): the clip
    before goes on past the join and the next begins before it, as far as
    each has sound, by half the crossfade each; both fade over the overlap.
    Where neither has sound to spare, each fades within itself."""
    tm = _tempos().as_map(song.tempos)
    items = track["items"]
    for n in range(1, len(items)):
        item, prev = items[n], items[n - 1]
        x = float(own(item["loop"]).get("xfade") or 0)
        if x <= 0 or not lists[n] or not lists[n - 1] or before(song, track, item) is not prev:
            continue
        if has_takes(item["loop"]) or has_takes(prev["loop"]):
            continue
        right, left = lists[n][0], lists[n - 1][-1]
        if not right or not left or "audio" not in right or "audio" not in left:
            continue
        ra, la = right["audio"], left["audio"]
        join = float(item["start"])
        at = tm.seconds_at(join)
        # Sound to spare: before the right clip's start, after the left's end.
        if ra.get("stretch"):
            spare_r = x
        else:
            spare_r = max(0.0, float(ra.get("offset") or 0.0))
            if abs(float(right["start"]) - join) > 1e-6:
                spare_r = 0.0       # (a recording already heard before its place)
        lcut = prev["loop"].get("cut") if isinstance(prev["loop"].get("cut"), dict) else {}
        spare_l = x if (la.get("stretch") or lcut.get("end")) else 0.0
        h_r = min(spare_r, x / 2)
        h_l = min(spare_l, x - h_r)
        h_r = min(spare_r, x - h_l)
        overlap = h_l + h_r
        if overlap < 0.003:
            # Nothing to spare: the left fades out and the right in, each
            # over half the crossfade, within itself.
            la["fade_out"] = max(x / 2, 0.004)
            ra["fade_in"] = max(x / 2, 0.004)
            engine_shapes(la, prev["loop"], xfade_out=True)
            engine_shapes(ra, item["loop"], xfade_in=True)
            continue
        if h_r > 0:
            new_start = tm.beat_at(at - h_r)
            right["length"] = round(float(right["length"]) + (float(right["start"]) - new_start), 9)
            right["start"] = round(new_start, 9)
            if ra.get("stretch"):
                bpm = float(ra.get("song_bpm") or tm.bpm_at(join))
                cycle = float(ra.get("beats") or 0) * 60.0 / bpm
                off = float(ra.get("offset") or 0.0) - h_r
                ra["offset"] = round(off % cycle, 9) if cycle > 0 else 0.0
            else:
                ra["offset"] = round(float(ra.get("offset") or 0.0) - h_r, 9)
            if float(ra.get("offset") or 0) < 1e-9:
                ra.pop("offset", None)
        if h_l > 0:
            end = tm.beat_at(at + h_l)
            left["length"] = round(end - float(left["start"]), 9)
        la["fade_out"] = overlap
        ra["fade_in"] = overlap
        engine_shapes(la, prev["loop"], xfade_out=True)
        engine_shapes(ra, item["loop"], xfade_in=True)


# ----- its own volume, typed -----

def set_gain(song, track_index, beat, db):
    found, why = sound_clip(song, track_index, beat)
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    s = clips.settings(loop)
    db = max(clips.CLIP_DB[0], min(clips.CLIP_DB[1], round(float(db), 1)))
    if abs(db - s["db"]) < 0.05:
        return None, f"{loop['name']} is {db_words(db)} already."
    song.change(f"volume of the clip {loop['name']}, {db_words(s['db'])} to {db_words(db)}")
    change = db - s["db"]
    s["db"] = db
    clips._store(loop, s)
    more = f"{abs(change):g} decibel{'s' if abs(change) != 1 else ''} {'louder' if change > 0 else 'quieter'} than before"
    return item["start"], f"{loop['name']}: its own volume {db_words(db)}, {more}."


# ----- backwards, upside down, mono, pitch -----

def reverse(song, track_index, beat, file_seconds=None):
    """Plays the clip backwards, or forwards again. file_seconds: how long
    its sound file is (the engine measures it), needed for a sound played
    once."""
    found, why = sound_clip(song, track_index, beat, "reverse")
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    if has_takes(loop):
        return None, f"{loop['name']} has takes: flatten them first (Takes and comping, Control+Shift+Y) to reverse it."
    o = own(loop)
    back = not o.get("reverse")
    new = copy.deepcopy(loop)
    if not follows_tempo(loop) and not ("round" in (loop.get("cut") or {})):
        if not file_seconds:
            return None, f"The sound file of {loop['name']} could not be measured, so it can't be reversed."
        whole = float(file_seconds) * ratio_of(loop)
        lead, begin, secs = file_place(loop)
        if secs <= 0:
            secs = min(clip_seconds(song, item), max(0.0, whole - begin))
        secs = min(secs, max(0.0, whole - begin))
        mirrored = max(0.0, whole - (begin + secs))
        cut = dict(new.get("cut") or {})
        kept_lead = float(new.pop("reversed_lead", 0.0) or 0.0)
        kept_end = bool(new.pop("reversed_end", False))
        if back:
            new["reversed_lead"] = round(lead, 6)
            new["reversed_end"] = bool(cut.get("end"))
            lead_now, from_now = 0.0, mirrored
        else:
            lead_now = kept_lead if mirrored >= kept_lead - 1e-6 else 0.0
            from_now = mirrored - lead_now
        new["lead"] = round(lead_now, 6)
        cut["from_seconds"] = round(max(0.0, from_now), 6)
        after = whole - (lead_now + from_now + secs)
        if (after > 0.001) if back else kept_end:
            cut["end"] = True
        else:
            cut.pop("end", None)
        new["cut"] = cut
        new["seconds"] = round(secs, 6)
        clips._tidy_cut(new)
    o2 = own(new)
    o2["reverse"] = back
    _put(new, o2)
    song.change(f"{'reverse' if back else 'forwards again:'} {loop['name']}")
    item["loop"] = new
    return item["start"], (f"{loop['name']} plays backwards." if back else f"{loop['name']} plays forwards again.")


def toggle(song, track_index, beat, flag):
    """flag "invert" (the phase turned round) or "mono"."""
    found, why = sound_clip(song, track_index, beat)
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    o = own(loop)
    on = not o.get(flag)
    what = {"invert": ("phase inverted", "phase as it came"),
            "mono": ("in mono, both sides as one", "in stereo, as it came")}[flag]
    song.change(f"{loop['name']} {what[0 if on else 1]}")
    o[flag] = on
    _put(loop, o)
    return item["start"], f"{loop['name']}: {what[0 if on else 1]}."


def set_pitch(song, track_index, beat, cents):
    found, why = sound_clip(song, track_index, beat)
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    cents = int(max(PITCH_CENTS[0], min(PITCH_CENTS[1], round(cents))))
    o = own(loop)
    was = int(o.get("pitch") or 0)
    if cents == was:
        if cents in PITCH_CENTS:
            return None, f"{loop['name']} is {pitch_words(cents)}, as far as it goes."
        return None, f"{loop['name']} is {pitch_words(cents)} already."
    song.change(f"pitch of {loop['name']}, {pitch_words(was)} to {pitch_words(cents)}")
    o["pitch"] = cents
    _put(loop, o)
    words = f"{loop['name']}: {pitch_words(cents)}"
    if follows_tempo(loop) and song.follow_key:
        words += ", and in the song's key as well"
    return item["start"], words + "."


def step_pitch(song, track_index, beat, cents):
    found, why = sound_clip(song, track_index, beat)
    if found is None:
        return None, why
    return set_pitch(song, track_index, beat, int(own(found[1]["loop"]).get("pitch") or 0) + cents)


# ----- stretching -----

def _stretch(song, item, r, words_what):
    """Stretches a sound played once by r (its new length / its old)."""
    loop = item["loop"]
    tm = song.tempos
    now = ratio_of(loop)
    total = now * r
    if not RATIO[0] - EPS <= total <= RATIO[1] + EPS:
        return None, (f"That would make {loop['name']} {total * 100:.0f} percent of its own length; "
                      f"a quarter to four times is as far as it goes.")
    old_secs = sound_seconds(song, item)
    new = copy.deepcopy(loop)
    for key in ("lead", "seconds", "reversed_lead"):
        if new.get(key):
            new[key] = round(float(new[key]) * r, 6)
    cut = new.get("cut") if isinstance(new.get("cut"), dict) else None
    if cut and cut.get("from_seconds"):
        cut["from_seconds"] = round(float(cut["from_seconds"]) * r, 6)
    o = own(new)
    if o.get("xfade"):
        o["xfade"] = round(float(o["xfade"]) * r, 4)
        _put(new, o)
    new["ratio"] = round(total, 6)
    if abs(total - 1.0) < 1e-6:
        new.pop("ratio", None)
    beats = _tempos().beats_for(tm, item["start"], old_secs * r)
    clips._set_length(new, max(beats, 1e-3))
    if "seconds" not in new:
        new["seconds"] = round(old_secs * r, 6)
    track = next(t for t in song.tracks if item in t["items"])
    end = item["start"] + _song().loop_beats(new)
    if end > song.limit() + EPS:
        return None, f"{loop['name']} would go past the last bar."
    other = clips._in_the_way(song, track, item, item["start"], _song().loop_beats(new))
    if other is not None:
        return None, f"{loop['name']} can't be that long there: {other['loop']['name']} is in the way."
    song.change(f"stretch {loop['name']} {words_what}")
    item["loop"] = new
    from .song import bars_words
    return item["start"], (f"{loop['name']} stretched {words_what}: now {time_words(old_secs * r)} long, "
                           f"{bars_words(item['start'], end)}, {total * 100:.0f} percent of its own length.")


def stretch_to_tempo(song, track_index, beat):
    found, why = sound_clip(song, track_index, beat, "stretch")
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    if has_takes(loop):
        return None, f"{loop['name']} has takes: flatten them first (Takes and comping, Control+Shift+Y)."
    if follows_tempo(loop):
        return None, f"{loop['name']} follows the song's tempo already."
    was = loop.get("tempo") or loop.get("bpm")
    try:
        was = float(was)
    except (TypeError, ValueError):
        was = 0.0
    if was < 20:
        return None, (f"{loop['name']} has no tempo of its own to go from. Stretch it to a length in bars "
                      f"instead.")
    here = _tempos().bpm_at(song.tempos, item["start"])
    r = was / here
    if abs(r - 1.0) < 1e-4:
        return None, f"{loop['name']} is at the song's tempo already, {here:g} beats a minute."
    point, words = _stretch(song, item, r, f"from {was:g} to {here:g} beats a minute")
    if point is not None:
        item["loop"]["tempo"] = here
    return point, words


def stretch_to_beats(song, track_index, beat, beats):
    found, why = sound_clip(song, track_index, beat, "stretch")
    if found is None:
        return None, why
    _track, item = found
    loop = item["loop"]
    if has_takes(loop):
        return None, f"{loop['name']} has takes: flatten them first (Takes and comping, Control+Shift+Y)."
    if follows_tempo(loop):
        return None, (f"{loop['name']} follows the song's tempo: its length goes with the tempo. Trim it "
                      f"(Alt+[ and Alt+]) to make it shorter.")
    if beats <= 0:
        return None, "That is no length at all."
    now = sound_seconds(song, item)
    want = _tempos().span(song.tempos, item["start"], 0, beats)
    if now <= 0:
        return None, f"{loop['name']} has no length to stretch."
    r = want / now
    if abs(r - 1.0) < 1e-4:
        return None, f"{loop['name']} is that long already."
    from .song import bars_words
    return _stretch(song, item, r, f"to {bars_words(item['start'], item['start'] + beats)}")


# ----- strip silence -----

def strip(song, track_index, beat, sounds):
    """Keeps only the stretches of sound of the clip at the playhead:
    sounds [(from, to)] in seconds from the clip's start (the engine's
    scan of the clip as it plays), a little before and after each kept.
    The clip becomes one clip for each. (point or None, words)."""
    found, why = sound_clip(song, track_index, beat, "strip")
    if found is None:
        return None, why
    track, item = found
    loop = item["loop"]
    if has_takes(loop):
        return None, f"{loop['name']} has takes: flatten them first (Takes and comping, Control+Shift+Y)."
    tm = _tempos().as_map(song.tempos)
    start = item["start"]
    length = _song().loop_beats(loop)
    total = clip_seconds(song, item)
    at0 = tm.seconds_at(start)
    spans = []
    for a, b in sounds:
        a, b = max(0.0, a - PAD_BEFORE), min(total, b + PAD_AFTER)
        if b - a < 0.002:
            continue
        if spans and a <= spans[-1][1] + 0.001:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    if not spans:
        return None, f"{loop['name']} is silent throughout at that level: nothing would be left, so it is kept."
    if len(spans) == 1 and spans[0][0] < 0.002 and spans[0][1] > total - 0.002:
        return None, f"{loop['name']} has no silence that long, so it is kept as it is."
    pieces = []
    for a, b in spans:
        ba = max(0.0, tm.beat_at(at0 + a) - start)
        bb = min(length, tm.beat_at(at0 + b) - start)
        p = _piece(loop, ba, bb, song, start)
        if p is not None:
            pieces.append({"start": round(start + ba, 9), "loop": p})
    if not pieces:
        return None, f"{loop['name']} has nothing left to keep."
    removed = total - sum(b - a for a, b in spans)
    song.change(f"strip silence from {loop['name']}")
    i = track["items"].index(item)
    track["items"][i:i + 1] = pieces
    n = len(pieces)
    return pieces[0]["start"], (f"Strip silence: {loop['name']} is now {n} clip{'s' if n != 1 else ''}; "
                                f"{time_words(removed)} of silence taken out.")


# ----- peaks -----

def peaks_in_song(song, item, peaks, render_start):
    """The engine's peaks of the clip rendered on its own from beat
    render_start ([[seconds, db]]) as [(beat, db)] inside the clip."""
    tm = _tempos().as_map(song.tempos)
    at0 = tm.seconds_at(render_start)
    a, b = item["start"], item["start"] + _song().loop_beats(item["loop"])
    out = []
    for t, db in peaks:
        beat = tm.beat_at(at0 + float(t))
        if a - EPS <= beat < b:
            out.append((round(beat, 9), float(db)))
    return out


def next_peak(peaks, beat, direction):
    """The next peak after the beat (direction 1) or the one before (-1):
    (beat, db) or None."""
    if direction > 0:
        return next(((p, d) for p, d in peaks if p > beat + 1e-5), None)
    before_ = [(p, d) for p, d in peaks if p < beat - 1e-5]
    return before_[-1] if before_ else None


def loudest(peaks):
    return max(peaks, key=lambda pd: pd[1]) if peaks else None


def peak_words(song, item, found, n=None, of=None):
    from . import ticks
    beat, db = found
    words = f"Peak at {ticks.fine_words(beat, m=song.meter)}, {level_words(db)}"
    if n is not None and of:
        words += f", {n} of {of}"
    return words + "."


# ----- sound files brought in, bounced and frozen -----

AUDIO_EXTENSIONS = (".wav", ".flac", ".ogg", ".oga", ".aif", ".aiff", ".mp3")


def file_loop(name, rel_file, seconds, tempo, at, kind="Imported"):
    """A sound file in the song folder as a clip that plays once, as it
    is (like a recording: recordings.take_loop)."""
    from . import recordings
    beats = _tempos().beats_for(tempo, at, seconds)
    return {"kind": "audio", "source": recordings.SOURCE, "id": "rec:" + rel_file, "name": name, "file": rel_file,
            "sound": recordings.SOUND, "category": "Recordings", "seconds": round(float(seconds), 4),
            "lead": 0.0, "beats": max(round(beats, 6), 1e-3), "stretch": False, "bpm": None, "key": None,
            "key_sure": False, "gain_db": 0.0, "made": kind.lower(),
            "tempo": _tempos().tidy(_tempos().bpm_at(tempo, at))}


def unique_name(folder, name, ext):
    """A file name in the folder that is not there yet: 'Name.wav',
    'Name 2.wav'..."""
    base = "".join(c if c not in '/\\\0\n\r\t' else "-" for c in name).strip().lstrip(".") or "Sound"
    try:
        there = {f.lower() for f in os.listdir(folder)}
    except OSError:
        there = set()
    candidate, n = base + ext, 2
    while candidate.lower() in there:
        candidate = f"{base} {n}{ext}"
        n += 1
    return candidate


def import_files(song, track_index, beat, files):
    """Puts sound files in the song at the beat: files [(name, rel_file,
    seconds)]. One file goes on the track the person is on if that is a
    track of recorded sound with room there, else on a new track; several
    (stems) each on a new track of its own, all at the beat, so they line
    up. (track index, words)."""
    from . import recordings
    from .song import bars_words
    if not files:
        return None, "No sound file was chosen."
    loops_ = [file_loop(n, rel, secs, song.tempos, beat) for n, rel, secs in files]
    here = song.tracks[track_index] if 0 <= track_index < len(song.tracks) else None
    one = len(loops_) == 1
    song.change(f"bring in {loops_[0]['name'] if one else f'{len(loops_)} sound files'}")
    first = None
    for lp in loops_:
        length = _song().loop_beats(lp)
        if one and here is not None and here["sound"] == recordings.SOUND and song.is_free(here, beat, length):
            track, index = here, track_index
        else:
            track = song.new_track(recordings.SOUND)
            track["name"] = _unique_track(song, lp["name"], track)
            index = len(song.tracks) - 1
        track["items"].append({"start": float(beat), "loop": lp})
        track["items"].sort(key=lambda i: i["start"])
        first = index if first is None else first
    if one:
        lp = loops_[0]
        return first, (f"Brought in {lp['name']}, {recordings.seconds_words(lp['seconds'])}, on "
                       f"{song.tracks[first]['name']}, {bars_words(beat, beat + _song().loop_beats(lp))}.")
    return first, (f"Brought in {len(loops_)} sound files, each on a new track of its own from "
                   f"{bars_words(beat, beat + 0.001)}: " + ", ".join(lp["name"] for lp in loops_) + ".")


def _unique_track(song, name, but):
    names = {t["name"] for t in song.tracks if t is not but}
    if name not in names:
        return name
    n = 2
    while f"{name} {n}" in names:
        n += 1
    return f"{name} {n}"


def track_span(song, track):
    """(first beat, last beat) of what is on a track; None when nothing."""
    if not track["items"]:
        return None
    return (min(i["start"] for i in track["items"]),
            max(i["start"] + _song().loop_beats(i["loop"]) for i in track["items"]))


def bounce(song, track_index, rel_file, seconds, start):
    """A track bounced in place: its sound, with its instrument and
    effects, as a sound file on a new track just below it, with the same
    volume, pan, sends and output; the track itself is muted and kept as
    it was. (index of the new track, words)."""
    from . import recordings
    track = song.tracks[track_index]
    name = f"{track['name']} bounced"
    song.change(f"bounce {track['name']} in place")
    lp = file_loop(name, rel_file, seconds, song.tempos, start, kind="Bounced")
    new = song.new_track(recordings.SOUND)
    song.tracks.pop()
    new["name"] = _unique_track(song, name, new)
    for key in ("volume", "pan", "sends", "output"):
        if track.get(key):
            new[key] = copy.deepcopy(track[key])
    new["items"].append({"start": float(start), "loop": lp})
    song.tracks.insert(track_index + 1, new)
    track["mute"] = True
    return track_index + 1, (f"Bounced {track['name']} in place: {new['name']}, just below it, "
                             f"{recordings.seconds_words(seconds)} of sound. {track['name']} is muted and kept "
                             f"as it was.")


def is_frozen(track):
    return isinstance(track.get("frozen"), dict) and isinstance(track["frozen"].get("file"), str)


def freeze(song, track_index, rel_file, seconds, start):
    track = song.tracks[track_index]
    song.change(f"freeze {track['name']}")
    track["frozen"] = {"file": rel_file, "start": float(start), "seconds": round(float(seconds), 4)}
    return track_index, (f"{track['name']} is frozen: it plays from a sound file now, its instrument and "
                         f"effects resting. F again unfreezes it. Changes to it are heard once it is unfrozen.")


def unfreeze(song, track_index):
    track = song.tracks[track_index]
    if not is_frozen(track):
        return None, f"{track['name']} is not frozen."
    song.change(f"unfreeze {track['name']}")
    track.pop("frozen", None)
    return track_index, f"{track['name']} is unfrozen: its instrument and effects play again."


def frozen_loop(track):
    """The frozen sound of a track as a clip, for the engine."""
    from . import recordings
    f = track["frozen"]
    return {"kind": "audio", "source": recordings.SOURCE, "file": f["file"], "name": f"{track['name']}, frozen",
            "seconds": float(f.get("seconds") or 0), "stretch": False, "gain_db": 0.0}


def engine_frozen(song, track, out, resolve):
    """A frozen track as the engine gets it: its sound file, no
    instrument, no effects, and only the automation the frozen sound does
    not have in it (volume, pan, mute, sends). out: what
    Song.engine_tracks made for it."""
    lp = frozen_loop(track)
    path = resolve(lp) if resolve else None
    f = track["frozen"]
    out["sound"] = {"kind": "audio"}
    out["effects"] = []
    out.pop("transpose", None)
    out["gain_db"] = int(track.get("volume", 0))
    if path is None:
        out["clips"] = []
        return out
    tm = _tempos().as_map(song.tempos)
    start = float(f.get("start") or 0)
    length = tm.beats_after(start, float(f.get("seconds") or 0)) if hasattr(tm, "beats_after") else 0
    out["clips"] = [{"start": start, "length": max(length, 1e-3), "name": lp["name"],
                     "audio": {"file": path, "stretch": False, "bpm": 0, "beats": 0, "semitones": 0, "gain_db": 0.0}}]
    if out.get("automation"):
        # Its volume's lanes without the sound's own level, which the
        # frozen sound file has in it already.
        from . import automation
        lanes = [lane for lane in automation.engine_lanes(song, track, 0.0) if isinstance(lane.get("param"), str)]
        if lanes:
            out["automation"] = lanes
        else:
            out.pop("automation")
    return out


def render_tracks(song, index, tracks, out_index=None):
    """The engine's tracks for rendering one track as it sounds itself,
    before its volume, pan and sends (bounce and freeze): the others
    silent but still feeding a sidechain; its effects' automation kept,
    its volume's left out. Returns (tracks, feeding)."""
    from . import mixing, sounds
    track = song.tracks[index]
    feeding = []
    for t, et in zip(song.tracks, tracks):
        et["audible"] = t is track
        if t is track:
            et.pop("output", None)
            et.pop("sends", None)
            et.pop("pan", None)
            et["gain_db"] = 0.0 if mixing.is_bus(t) else sounds.gain_of(t.get("instrument"), t["sound"]) \
                if t["sound"] not in _library().AUDIO_SOUNDS else 0.0
            if et.get("automation"):
                et["automation"] = [lane for lane in et["automation"] if isinstance(lane.get("param"), dict)]
                if not et["automation"]:
                    et.pop("automation")
        elif song.audible(t) and not mixing.is_bus(t):
            feeding.append(t["id"])
    return tracks, feeding


def _library():
    from . import library
    return library
