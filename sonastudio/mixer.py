"""The Mixer: every track and bus on one line, then the whole song, and
each one's channel strip as a list of settings; the song's pan law; and
the words for what the meters measured. No window here, so the tests can
try it all; ui_mixer.py is the window, engine/mixer.h the sound's side.

A track (or bus) may have, besides its volume, pan, mute, solo, effects,
sends and output (song.py, pan.py, mixing.py):

    "trim"     the input trim, whole decibels -24 to 24, before its
               effects (so it drives a compressor harder or softer)
    "invert"   phase: 1 the left side turned upside down, 2 the right, 3
               both (a microphone wired the wrong way, two microphones
               that cancel each other)
    "width"    stereo width in percent: 0 mono, 100 as it is (not
               written), 200 twice as wide; after its effects, before its
               pan

each written in the song file only when it is not as it comes. The song
may have "pan_law" (PAN_LAWS), 0 when not written.

Every change is one thing to undo; steps on the same setting of the same
track, one after another, are undone as one (as the volume keys are).
"""

from . import automation, mixing, pan, sounds, words

TRIM_LIMITS = (-24, 24)
WIDTH_LIMITS = (0, 200)
WIDTH_STEP = 10
INVERTS = ["normal", "left side inverted", "right side inverted", "both sides inverted"]

# The pan laws: (number for the engine, short name, what it means).
PAN_LAWS = [
    (0, "Sona Studio's own (equal loudness, centre as it is)",
     "A track in the centre plays as it is. Moved to one side, that side gets louder and the other "
     "quieter, so the track sounds just as loud as a whole: hard over, the near side is 3 decibels up. "
     "Every song made before there was a choice uses this."),
    (1, "Minus 3 decibels in the centre (equal power)",
     "The classic rule of mixing desks: a track in the centre is 3 decibels quieter on each side, and "
     "hard over it is at full level on that side. It sounds just as loud wherever it is, but everything "
     "in the centre is a little quieter than with Sona Studio's own."),
    (2, "Minus 6 decibels in the centre (a straight line)",
     "Each side goes down in a straight line: in the centre each is at half, 6 decibels down. Played in "
     "mono it stays exactly as loud, but in stereo the centre sounds quieter than the sides."),
    (3, "Balance (the far side fades)",
     "Like the balance knob of a stereo: in the centre both sides are as they are, and moving a track "
     "turns the far side down while the near side stays. A track sounds quieter as it moves out."),
]
PAN_LAW_NAMES = {n: name for n, name, _w in PAN_LAWS}


def pan_law(song):
    return int(getattr(song, "pan_law", 0) or 0)


def pan_law_words(song):
    return PAN_LAW_NAMES.get(pan_law(song), PAN_LAW_NAMES[0])


def set_pan_law(song, law):
    law = int(law)
    if law not in PAN_LAW_NAMES:
        return "There is no such pan law."
    if law == pan_law(song):
        return f"The pan law is {PAN_LAW_NAMES[law]} already."
    song.change(f"pan law {PAN_LAW_NAMES[pan_law(song)]} to {PAN_LAW_NAMES[law]}")
    song.pan_law = law
    explain = next(w for n, _name, w in PAN_LAWS if n == law)
    return f"Pan law: {PAN_LAW_NAMES[law]}. {explain}"


# ----- the values -----

def trim_of(track):
    return _whole(track.get("trim", 0), TRIM_LIMITS, 0) if track else 0


def invert_of(track):
    v = track.get("invert", 0) if track else 0
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 3 else 0


def width_of(track):
    return _whole(track.get("width", 100), WIDTH_LIMITS, 100) if track else 100


def _whole(value, limits, default):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(limits[0], min(limits[1], int(round(value))))


def trim_words(db):
    db = int(db)
    if db == 0:
        return "0 decibels, as it comes"
    return f"{'plus' if db > 0 else 'minus'} {abs(db)} decibel{'s' if abs(db) != 1 else ''}"


def width_words(w):
    w = int(w)
    if w == 0:
        return "mono"
    if w == 100:
        return "100 percent, as it is"
    return f"{w} percent, {'narrower' if w < 100 else 'wider'}"


def is_stereo_source(track):
    """Width means nothing to a sound that is the same on both sides
    until something makes it differ; it is offered anyway."""
    return True


# ----- changing them, with undo -----

def _note(song, track, what, label, old, new, said):
    """Steps of one setting of one track, one after another, are undone as one."""
    whose = (what, track["id"])
    run = song.volume_run
    if run and run[0] == whose and song.undo_stack:
        first = run[1]
        if new == first:
            song.undo_stack.pop()
            song.volume_run = None
        else:
            song.undo_stack[-1] = (f"{label} of {track['name']}, {said(first)} to {said(new)}", song.undo_stack[-1][1])
        song.changed = True
        return
    song.change(f"{label} of {track['name']}, {said(old)} to {said(new)}")
    song.volume_run = (whose, old)


def _set(track, key, value, default):
    if value == default:
        track.pop(key, None)
    else:
        track[key] = value


def set_trim(song, index, db):
    track = song.tracks[index]
    old, new = trim_of(track), _whole(db, TRIM_LIMITS, trim_of(track))
    if new == old:
        return f"{track['name']}: input trim {trim_words(old)}, it goes no further." \
            if db != old else f"{track['name']}: input trim {trim_words(old)} already."
    _note(song, track, "trim", "input trim", old, new, trim_words)
    _set(track, "trim", new, 0)
    return f"{track['name']}: input trim {trim_words(new)}."


def step_trim(song, index, by):
    return set_trim(song, index, trim_of(song.tracks[index]) + by)


def set_width(song, index, w):
    track = song.tracks[index]
    old, new = width_of(track), _whole(w, WIDTH_LIMITS, width_of(track))
    if new == old:
        return f"{track['name']}: width {width_words(old)}, it goes no further." \
            if w != old else f"{track['name']}: width {width_words(old)} already."
    _note(song, track, "width", "width", old, new, width_words)
    _set(track, "width", new, 100)
    return f"{track['name']}: width {width_words(new)}."


def step_width(song, index, by):
    return set_width(song, index, width_of(song.tracks[index]) + by)


def set_invert(song, index, value):
    track = song.tracks[index]
    old = invert_of(track)
    value = int(value) % 4
    if value == old:
        return f"{track['name']}: phase {INVERTS[old]} already."
    song.change(f"phase of {track['name']}, {INVERTS[old]} to {INVERTS[value]}")
    _set(track, "invert", value, 0)
    return f"{track['name']}: phase {INVERTS[value]}."


def step_invert(song, index, by):
    return set_invert(song, index, (invert_of(song.tracks[index]) + by) % 4)


# ----- the engine and the song file -----

def engine_fields(track, out):
    """trim_db, invert and width (percent) for the engine, when set."""
    if trim_of(track):
        out["trim_db"] = float(trim_of(track))
    if invert_of(track):
        out["invert"] = invert_of(track)
    if width_of(track) != 100:
        out["width"] = float(width_of(track))
    return out


def write_track(track, out):
    for key, value, default in (("trim", trim_of(track), 0), ("invert", invert_of(track), 0),
                                ("width", width_of(track), 100)):
        if value != default:
            out[key] = value
    return out


def read_track(track, raw):
    if not isinstance(raw, dict):
        return
    for key, value, default in (("trim", _whole(raw.get("trim", 0), TRIM_LIMITS, 0), 0),
                                ("width", _whole(raw.get("width", 100), WIDTH_LIMITS, 100), 100)):
        if value != default:
            track[key] = value
    inv = raw.get("invert")
    if isinstance(inv, int) and not isinstance(inv, bool) and 1 <= inv <= 3:
        track["invert"] = inv


def write_song(song, data):
    if pan_law(song):
        data["pan_law"] = pan_law(song)


def read_song(song, data):
    law = data.get("pan_law") if isinstance(data, dict) else None
    song.pan_law = law if isinstance(law, int) and not isinstance(law, bool) and law in PAN_LAW_NAMES else 0


# ----- the meters, in words -----

def _num(x):
    """'6', 'minus 6', 'plus 1.2'."""
    x = round(float(x), 1)
    text = f"{abs(x):.1f}".rstrip("0").rstrip(".")
    if text == "0":
        return "0"
    return f"minus {text}" if x < 0 else f"plus {text}"


SILENT = -100.0


def peak_words(db):
    if db is None or db <= SILENT:
        return "silent"
    return f"peak {_num(db)}"


def level_words(m, now=True):
    """A meter's reading, short: 'peak minus 6, loudness minus 14'."""
    if not m:
        return "no reading"
    peak = m.get("peak_now" if now else "peak")
    if peak is None or peak <= SILENT:
        return "silent"
    out = peak_words(peak)
    loud = m.get("short") if now else m.get("integrated")
    if isinstance(loud, (int, float)) and loud > -70:
        out += f", loudness {_num(loud)}"
    if now and isinstance(m.get("true_peak_now"), (int, float)) and m["true_peak_now"] > 0 >= peak:
        out += f", true peak {_num(m['true_peak_now'])}"
    return out


def overs_words(name, m):
    """'Bass went over 3 times, highest plus 1.2.' or None."""
    n = int((m or {}).get("overs") or 0)
    if n <= 0:
        return None
    times = "once" if n == 1 else "twice" if n == 2 else f"{n} times"
    return f"{name} went over {times}, highest {_num(m.get('over_db', 0))}."


def correlation_words(c):
    if c is None:
        return None
    if c > 0.9:
        what = "nearly the same on both sides, safe in mono"
    elif c > 0.5:
        what = "wide, and safe in mono"
    elif c > 0.0:
        what = "very wide: a little is lost in mono"
    elif c > -0.3:
        what = "left and right fight: much is lost in mono"
    else:
        what = "left and right cancel: in mono it nearly disappears. Look for a track with its phase inverted"
    return f"correlation {c:.2f}, {what}"


def report_words(song, msg, place_words=None):
    """Control+F8 after playing: the whole song's loudness, true peak,
    loudest moment and mono check, then each track that went over."""
    from .song import place_words as pw
    place_words = place_words or pw
    s = msg.get("song") or {}
    parts = []
    peak = s.get("peak")
    if peak is None or peak <= SILENT:
        parts.append("Nothing was heard since playing began.")
    else:
        line = f"The whole song since playing began: {peak_words(peak)}"
        if isinstance(s.get("true_peak"), (int, float)) and s["true_peak"] > SILENT:
            line += f", true peak {_num(s['true_peak'])}"
        if isinstance(s.get("integrated"), (int, float)) and s["integrated"] > -70:
            line += f", integrated loudness {_num(s['integrated'])} LUFS"
        if isinstance(s.get("short"), (int, float)) and s["short"] > -70:
            line += f", short-term now {_num(s['short'])}"
        parts.append(line + ".")
        if isinstance(s.get("loudest_short"), (int, float)) and s["loudest_short"] > -70 \
                and isinstance(s.get("loudest_beat"), (int, float)):
            parts.append(f"The loudest moment was the 3 seconds from {place_words(s['loudest_beat'], False)}, "
                         f"at {_num(s['loudest_short'])} LUFS.")
        if isinstance(s.get("peak_beat"), (int, float)):
            parts.append(f"The highest peak was at {place_words(s['peak_beat'], False)}.")
        if isinstance(s.get("true_peak"), (int, float)) and s["true_peak"] > -1.0:
            parts.append("The true peak is above minus 1: an MP3 or a streaming service may distort it. "
                         "A limiter with its ceiling at minus 1 on the whole song keeps it under.")
        c = s.get("correlation_lowest")
        if c is not None:
            parts.append(f"Mono check: at its lowest, {correlation_words(c)}.")
    overs = [overs_words(t["name"], (msg.get("tracks") or {}).get(t["id"])) for t in song.tracks]
    overs = [o for o in overs if o]
    sw = overs_words("The whole song", s)
    if sw:
        overs.append(sw)
    parts.append(" ".join(overs) if overs else "No track went over.")
    return words.text(" ".join(parts), [t["name"] for t in song.tracks])


# ----- the lines -----

SONG = "song"


def line_ids(song):
    """What the Mixer's lines stand for: each track and bus by id, then
    the whole song."""
    return [t["id"] for t in song.tracks] + [SONG]


def _sends_words(song, track):
    names = []
    for s in mixing.sends_of(track):
        bus = mixing.by_id(song, s.get("to"))
        if bus is not None:
            names.append(bus["name"])
    if not names:
        return None
    return "sends to " + (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1])


def line_words(song, tid, meter=None):
    """One line of the Mixer: 'Bass: 3 decibels quieter, a little left,
    2 effects, sends to Reverb bus, peak minus 6, muted'. meter: the
    engine's reading for it, or None."""
    from .song import volume_words
    if tid == SONG:
        out = f"The whole song: {volume_words(song.volume)}"
        n = len(song.effects)
        if n:
            out += f", {n} effect{'s' if n != 1 else ''}"
        if pan_law(song):
            out += ", pan law " + PAN_LAW_NAMES[pan_law(song)].split(" (")[0].lower()
        if meter:
            out += ", " + level_words(meter)
        out += automation.summary(song, None)
        return words.text(out, [song.name])
    track = mixing.by_id(song, tid)
    if track is None:
        return ""
    out = f"{track['name']}: {volume_words(track.get('volume', 0))}"
    if pan.of(track):
        out += f", {pan.words(pan.of(track))}"
    else:
        out += ", centre"
    n = len([e for e in track.get("effects") or []])
    if n:
        out += f", {n} effect{'s' if n != 1 else ''}"
    sends = _sends_words(song, track)
    if sends:
        out += f", {sends}"
    if track.get("output"):
        out += f", {mixing.output_words(song, track)}"
    if mixing.is_bus(track):
        out += ", bus"
    if invert_of(track):
        out += f", phase {INVERTS[invert_of(track)]}"
    if width_of(track) != 100:
        out += f", width {width_words(width_of(track))}"
    if trim_of(track):
        out += f", input trim {trim_words(trim_of(track))}"
    if meter:
        out += ", " + level_words(meter)
    if track.get("mute"):
        out += ", muted"
    if track.get("solo"):
        out += ", solo"
    elif not song.audible(track) and not track.get("mute"):
        out += ", not heard while another is solo"
    if mixing.is_bus(track) and any(t.get("solo") for t in song.tracks) and not track.get("solo"):
        out += ", solo-safe"
    out += automation.summary(song, track)
    return words.text(out, [t["name"] for t in song.tracks])


# ----- a channel strip -----

STRIP_TRACK = ["volume", "pan", "mute", "solo", "invert", "width", "trim", "effects", "sends", "output"]
STRIP_SONG = ["volume", "effects", "pan_law"]


def strip_keys(song, tid):
    return STRIP_SONG if tid == SONG else STRIP_TRACK


def strip_words(song, tid, key):
    """One line of a channel strip."""
    from .song import volume_words
    if tid == SONG:
        if key == "volume":
            out = f"Volume: {volume_words(song.volume)} (Left and Right change it)"
        elif key == "effects":
            names = ", ".join(sounds.effect_words(e) for e in song.effects) or "none"
            out = f"Effects: {names} (Enter opens them)"
        else:
            out = f"Pan law: {pan_law_words(song)} (Enter chooses)"
        return words.text(out, [song.name])
    track = mixing.by_id(song, tid)
    if key == "volume":
        out = f"Volume: {volume_words(track.get('volume', 0))} (Left and Right change it)"
    elif key == "pan":
        out = f"Pan: {pan.words(pan.of(track))} (Left and Right move it, Backspace the centre)"
    elif key == "mute":
        out = f"Mute: {'on' if track.get('mute') else 'off'} (Enter or M)"
    elif key == "solo":
        out = f"Solo: {'on' if track.get('solo') else 'off'} (Enter or S)"
        if mixing.is_bus(track):
            out += ", a bus is solo-safe"
    elif key == "invert":
        out = f"Phase: {INVERTS[invert_of(track)]} (Left and Right change it)"
    elif key == "width":
        out = f"Stereo width: {width_words(width_of(track))} (Left and Right change it by 10)"
    elif key == "trim":
        out = f"Input trim: {trim_words(trim_of(track))} (Left and Right change it)"
    elif key == "effects":
        names = ", ".join(sounds.effect_words(e) for e in track.get("effects") or []) or "none"
        out = f"Effects: {names} (Enter opens them)"
    elif key == "sends":
        sends = [mixing.send_words(song, s) for s in mixing.sends_of(track)]
        out = f"Sends: {'; '.join(sends) if sends else 'none'} (Enter opens them)"
    else:
        out = f"Output: {mixing.output_words(song, track)} (Enter changes it)"
    return words.text(out, [t["name"] for t in song.tracks])


def strip_reset(song, index, key):
    """Backspace on a line of a channel strip: back to as it comes."""
    if key == "invert":
        return set_invert(song, index, 0)
    if key == "width":
        return set_width(song, index, 100)
    if key == "trim":
        return set_trim(song, index, 0)
    if key == "pan":
        return pan.centre(song, index)
    return None
