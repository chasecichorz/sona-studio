"""Clips: what is on a track at the playhead, one at a time. Going from one
to the next, moving one a beat or a bar, splitting one in two, and, for a
clip of recorded sound (a recording from the microphone, a recorded loop,
one of My loops), its own volume, normalizing it and fading it in and out.
No window here, so the tests try it all; ui_edit.py has the keys.

A "clip" is an item of a track (song.py): {"start", "loop"}. What is
changed of a clip of sound is kept in its loop, so it is saved with the
song, copied and pasted with it, and undone like the rest:

    "clip": {"db": 3,           its own volume, decibels from as it came
             "fade_in": 1.0,    beats it comes in over, from silence
             "fade_out": 4.0}   beats it goes out over, to silence

An older Sona Studio plays such a clip as it came (it does not know
"clip") and keeps it.

Places are beats, as everywhere in song.py.
"""

from . import bars, meter

BEATS_PER_BAR = 4
EPS = 1e-6
CLIP_DB = (-30, 24)      # a clip's own volume, decibels
NORMAL_TOP_DB = -1.0     # normalizing puts the loudest moment here, a decibel below the top
FADES = [0.0, 0.25, 1.0, 2.0, 4.0, 8.0, 16.0]     # beats to choose from


def _song():
    from . import song      # (song.py brings this module in: not at the top)
    return song


def is_sound(loop):
    """A clip of recorded sound (not notes)."""
    return isinstance(loop, dict) and loop.get("kind") == "audio"


def settings(loop):
    """The clip's own volume and fades: {"db", "fade_in", "fade_out"}."""
    got = loop.get("clip") if isinstance(loop, dict) else None
    got = got if isinstance(got, dict) else {}

    def number(key, low, high):
        try:
            return max(low, min(high, float(got.get(key, 0))))
        except (TypeError, ValueError):
            return 0.0
    return {"db": number("db", *CLIP_DB), "fade_in": number("fade_in", 0, 4096),
            "fade_out": number("fade_out", 0, 4096)}


def _store(loop, new):
    """Keeps only what is not as it came; no "clip" at all when nothing is."""
    kept = {k: (int(v) if k == "db" and float(v).is_integer() else v) for k, v in new.items() if abs(v) > EPS}
    if kept:
        loop["clip"] = kept
    else:
        loop.pop("clip", None)


def beats_words(beats):
    """'a sixteenth note', '1 beat', '2 bars'."""
    if abs(beats - 0.25) < EPS:
        return "a sixteenth note"
    if beats >= BEATS_PER_BAR and abs(beats / BEATS_PER_BAR - round(beats / BEATS_PER_BAR)) < EPS:
        n = int(round(beats / BEATS_PER_BAR))
        return f"{n} bar{'s' if n != 1 else ''}"
    n = int(beats) if float(beats).is_integer() else beats
    return f"{n} beat{'s' if n != 1 else ''}"


def db_words(db):
    db = round(db, 1)
    if abs(db) < 0.05:
        return "as it came"
    n = int(db) if float(db).is_integer() else db
    return f"{abs(n)} decibel{'s' if abs(n) != 1 else ''} {'louder' if db > 0 else 'quieter'}"


def describe(loop):
    """What was changed of a clip, for I and W: '' when nothing."""
    if not is_sound(loop):
        return ""
    s = settings(loop)
    words = []
    if s["db"]:
        words.append(f"its own volume {db_words(s['db'])}")
    if s["fade_in"]:
        words.append(f"fades in over {beats_words(s['fade_in'])}")
    if s["fade_out"]:
        words.append(f"fades out over {beats_words(s['fade_out'])}")
    return (" This clip: " + ", ".join(words) + ".") if words else ""


# ----- what is where -----

def at(song, track_index, beat):
    """(track, the clip at the beat on it) or (track, None)."""
    if not 0 <= track_index < len(song.tracks):
        return None, None
    track = song.tracks[track_index]
    return track, song.item_at(track, beat)


def next_clip(song, track_index, beat, direction):
    """The start of the next clip on the track after the beat (direction 1),
    or of the one before (-1): before the clip the beat is in, or that
    clip's own start when the beat is inside it. (beat or None, words)."""
    if not 0 <= track_index < len(song.tracks):
        return None, "The song is empty."
    track = song.tracks[track_index]
    items = sorted(track["items"], key=lambda i: i["start"])
    if not items:
        return None, f"{track['name']} has nothing on it."
    if direction > 0:
        found = next((i for i in items if i["start"] > beat + EPS), None)
        if found is None:
            return None, f"No more clips on {track['name']} after this."
    else:
        before = [i for i in items if i["start"] < beat - EPS]
        if not before:
            return None, f"No clip on {track['name']} before this."
        found = before[-1]
    n = items.index(found) + 1
    end = found["start"] + _song().loop_beats(found["loop"])
    return found["start"], (f"{found['loop']['name']}, {_song().bars_words(found['start'], end)}, "
                            f"clip {n} of {len(items)}")


# ----- moving and splitting -----

def nudge(song, track_index, beat, beats, unit=None):
    """Moves the clip at the beat by so many beats (earlier when less than
    0), if the track has room there. (new playhead or None, words)."""
    track, item = at(song, track_index, beat)
    if track is None:
        return None, "The song is empty."
    if item is None:
        return None, f"Nothing on {track['name']} here to move."
    name = item["loop"]["name"]
    length = _song().loop_beats(item["loop"])
    start = item["start"] + beats
    if unit in ("beat", "bar"):
        # A counted beat or a bar of the time signature where the clip
        # starts (in six-eight, a dotted quarter; a bar of three-four).
        sig = song.meter.sig_at(item["start"])
        step = meter.pulse_length(sig) if unit == "beat" else meter.bar_length(sig)
        beats = step if beats > 0 else -step
        how = f"a {unit}"
    else:
        how = {1: "a beat", BEATS_PER_BAR: "a bar"}.get(abs(beats)) or beats_words(abs(beats))
    how += " later" if beats > 0 else " earlier"
    if start < -EPS:
        return None, f"{name} is at the start of the song: it can't go earlier."
    if start + length > song.limit() + EPS:
        return None, f"{name} can't go later: that is past the last bar."
    for other in track["items"]:
        if other is item:
            continue
        o_end = other["start"] + _song().loop_beats(other["loop"])
        if other["start"] < start + length - EPS and o_end > start + EPS:
            return None, f"{name} can't go {how}: {other['loop']['name']} is in the way."
    song.change(f"move {name} {how}")
    item["start"] = bars._whole(start)
    track["items"].sort(key=lambda i: i["start"])
    return beat + beats, f"{name} {how}, now at {_song().place_words(start, False)}."


def split(song, track_index, beat):
    """Splits the clip at the beat in two there. What was heard stays as
    it was; both halves are clips of their own. (words)."""
    track, item = at(song, track_index, beat)
    if track is None:
        return "The song is empty."
    if item is None:
        return f"Nothing on {track['name']} here to split."
    loop = item["loop"]
    into = beat - item["start"]
    if into < EPS:
        return f"This is where {loop['name']} begins: move the playhead into it to split it."
    length = _song().loop_beats(loop)
    first = bars.piece(loop, 0, into, song.tempos, item["start"])
    second = bars.piece(loop, into, length, song.tempos, item["start"])
    if first is None or second is None:
        return f"{loop['name']} has no sound left here, so there is nothing to split."
    # (bars.piece keeps the fade in with the first half, the fade out
    # with the second.)
    song.change(f"split {loop['name']} at {_song().place_words(beat, False)}")
    i = track["items"].index(item)
    track["items"][i:i + 1] = [dict(item, loop=first), dict(item, start=bars._whole(beat), loop=second)]
    return f"Split {loop['name']} in two at {_song().place_words(beat, False)}."


# ----- a clip of sound: volume and fades -----

def _sound_clip(song, track_index, beat):
    """(item, None) or (None, why not)."""
    track, item = at(song, track_index, beat)
    if track is None:
        return None, "The song is empty."
    if item is None:
        return None, f"Nothing on {track['name']} here."
    if not is_sound(item["loop"]):
        return None, (f"{item['loop']['name']} is notes, not recorded sound: its track's volume (Control+Up and "
                      f"Down) and its notes (F2) change how it sounds.")
    return item, None


def step_volume(song, track_index, beat, step):
    """The clip's own volume a decibel louder or quieter."""
    item, why = _sound_clip(song, track_index, beat)
    if item is None:
        return why
    loop = item["loop"]
    s = settings(loop)
    new = max(CLIP_DB[0], min(CLIP_DB[1], round(s["db"]) + step))
    if new == s["db"]:
        return f"{loop['name']} is as {'loud' if step > 0 else 'quiet'} as a clip goes: {db_words(new)}."
    song.change(f"volume of the clip {loop['name']}, {db_words(s['db'])} to {db_words(new)}")
    s["db"] = new
    _store(loop, s)
    return f"{loop['name']}: {db_words(new)}."


def normalize_gain(loop, peak_db, base_db=0.0):
    """The clip volume that puts its loudest moment a decibel below the
    top: peak_db is the loudest of its sound file, base_db the gain the
    song gives it anyway (library.gain_for)."""
    return max(CLIP_DB[0], min(CLIP_DB[1], round(NORMAL_TOP_DB - peak_db - base_db, 1)))


def normalize(song, item, peak_db, base_db=0.0):
    """Sets the clip's own volume so its loudest moment is a decibel below
    the top. peak_db: what the engine measured of the part of its sound
    the clip plays."""
    loop = item["loop"]
    if peak_db is None or peak_db <= -90:
        return f"{loop['name']} is silent, so it can't be normalized."
    s = settings(loop)
    new = normalize_gain(loop, peak_db, base_db)
    if abs(new - s["db"]) < 0.05:
        return f"{loop['name']} is normalized already: {db_words(new)}."
    song.change(f"normalize {loop['name']}")
    s["db"] = new
    _store(loop, s)
    return (f"Normalized {loop['name']}: its loudest moment is now a decibel below the top; "
            f"its own volume {db_words(new)}.")


def set_fade(song, track_index, beat, which, beats):
    """which: "fade_in" or "fade_out"; beats 0 takes the fade away."""
    item, why = _sound_clip(song, track_index, beat)
    if item is None:
        return why
    loop = item["loop"]
    length = _song().loop_beats(loop)
    s = settings(loop)
    beats = max(0.0, min(float(beats), float(length)))
    other = "fade_out" if which == "fade_in" else "fade_in"
    if beats + s[other] > length + EPS:
        return (f"{loop['name']} is {beats_words(length)} long, so it can't fade "
                f"{'in' if which == 'fade_in' else 'out'} over {beats_words(beats)} and "
                f"{'out' if which == 'fade_in' else 'in'} over {beats_words(s[other])}.")
    word = "in" if which == "fade_in" else "out"
    if abs(beats - s[which]) < EPS:
        return f"{loop['name']} fades {word} like that already."
    song.change(f"fade {word} of {loop['name']}")
    s[which] = beats
    _store(loop, s)
    if not beats:
        return f"{loop['name']} no longer fades {word}."
    return f"{loop['name']} fades {word} over {beats_words(beats)}."


def as_it_came(song, track_index, beat):
    """Takes away the clip's own volume and fades."""
    item, why = _sound_clip(song, track_index, beat)
    if item is None:
        return why
    loop = item["loop"]
    if not loop.get("clip"):
        return f"{loop['name']} is as it came already."
    song.change(f"{loop['name']} as it came")
    loop.pop("clip", None)
    return f"{loop['name']} is as it came: its own volume and fades are gone."


def peak_question(loop, path, tempo):
    """What to ask the engine to measure for normalizing ("file_peak"):
    the part of the sound file the clip plays. A clip that goes round (a
    recorded loop that follows the tempo) plays all of its file."""
    msg = {"file": path}
    if loop.get("stretch", True) and loop.get("file_bpm"):
        return msg
    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
    lead = float(loop.get("lead") or 0.0)
    begin = float(cut.get("from_seconds", 0.0))
    seconds = float(loop.get("seconds") or 0.0)
    if seconds > 0:
        # A recording's file begins "lead" seconds before its bar; a piece
        # cut from further in begins "from_seconds" after that bar.
        msg["from"], msg["seconds"] = (lead + begin, seconds) if begin > EPS else (0.0, lead + seconds)
    return msg


# ----- for the engine -----

def engine_clip(clip, item, tempo):
    """The clip's own volume and fades, added to what the engine is given
    for it (called last in Song.engine_clip)."""
    if not clip or "audio" not in clip or not item["loop"].get("clip"):
        return clip
    from . import tempo as tempos
    s = settings(item["loop"])
    audio = clip["audio"]
    start, end = float(item["start"]), float(item["start"]) + float(clip.get("length") or 0)
    if s["db"]:
        audio["gain_db"] = float(audio.get("gain_db", 0.0)) + s["db"]
    for which in ("fade_in", "fade_out"):
        if s[which]:
            # Beats, as long as they last where the clip begins or ends.
            seconds = (tempos.span(tempo, start, 0, s[which]) if which == "fade_in"
                       else tempos.span(tempo, end, -s[which], 0))
            had = audio.get(which)
            audio[which] = max(seconds, 0.004 if had is True else 0.0)
    return clip

