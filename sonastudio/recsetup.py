"""Recording on several tracks at once: which tracks are armed, the input
each records from, hearing an input (monitoring), punching in and out,
pre-roll, post-roll, the count-in and loop recording. No window here, so
the tests try it all; ui_rec.py has the keys and windows, ui_mic.py does
the recording, the engine's side is engine/audioin.h.

A track's own recording settings are kept in the song, with the track,
only when they are not as a track comes:

    "rec": {"arm": true,            armed: Control+R records it
            "input": "alsa_input...",   the sound input (PipeWire's name;
                                    "" the computer's own, or the one chosen
                                    in Check the microphone)
            "input_name": "Scarlett 4i4",
            "channels": [3, 4],     its channels, counted from 1: [] both
                                    sides as they come, [3] one (mono),
                                    [3, 4] two (stereo)
            "monitor": "auto",      hearing the input through the track's
                                    effects: "off", "on" (all the time)
                                    or "auto" (while armed, when the song
                                    is stopped or recording)
            "keyboard": "",         a track of notes: the MIDI keyboard it
                                    records ("" any)
            "midi": "takes"}        a track of notes: "takes", "merge" or
                                    "replace" (takes.land_notes)

Arming and monitoring are like mute and solo: they are for the session,
not part of the song's music, so they are not undone (but they are saved).

The song's recording options, also kept in the song when not as they come:

    "recording": {"punch": true, "punch_in": 16, "punch_out": 24,
                  "preroll": 2, "postroll": 1, "count_in": 1,
                  "loop_takes": true}

Beats are counted from the start of the song as everywhere (song.py);
pre-roll, post-roll and the count-in are in bars of the time signature
where the recording begins.

Privacy: a sound input is only open while it is checked, recorded from,
or heard because the person turned monitoring on for a track.
"""

import copy

MONITOR = ("off", "on", "auto")
MONITOR_WORDS = {"off": "monitoring off", "on": "monitoring on", "auto": "monitoring automatic"}
MIDI_MODES = ("takes", "merge", "replace")
MIDI_WORDS = {"takes": "new takes", "merge": "merge with what is there", "replace": "replace what is there"}
MOST_CHANNELS = 64
ROLL_LIMITS = (0, 16)       # bars of pre-roll and post-roll
COUNT_INS = (0, 1, 2)
DEFAULT_OPTIONS = {"punch": False, "punch_in": None, "punch_out": None, "preroll": 0, "postroll": 0,
                   "count_in": 1, "loop_takes": True}
DEFAULT_REC = {"arm": False, "input": "", "input_name": "", "channels": [], "monitor": "off",
               "keyboard": "", "midi": "takes"}

MONITOR_WHY = ("Use headphones: with speakers the microphone hears itself, and it howls. While a track's "
               "input is heard, that input is open.")


def _song():
    from . import song
    return song


def is_audio(track):
    from . import library
    return track.get("sound") in library.AUDIO_SOUNDS and track.get("kind") != "bus"


def can_record(track):
    """A bus has no recording; every other track does (sound or notes)."""
    from . import mixing
    return not mixing.is_bus(track)


# ----- a track's settings -----

def rec_of(track):
    got = track.get("rec") if isinstance(track.get("rec"), dict) else {}
    out = copy.deepcopy(DEFAULT_REC)
    out.update({k: copy.deepcopy(v) for k, v in got.items() if k in DEFAULT_REC})
    return out


def set_rec(track, **changes):
    now = rec_of(track)
    now.update(changes)
    kept = {k: v for k, v in now.items() if v != DEFAULT_REC[k]}
    if kept:
        track["rec"] = kept
    else:
        track.pop("rec", None)


def read_rec(data):
    """A track's settings from a song file (what is damaged left out)."""
    if not isinstance(data, dict):
        return None
    out = {}
    if data.get("arm") is True:
        out["arm"] = True
    for key in ("input", "input_name", "keyboard"):
        if isinstance(data.get(key), str) and data[key]:
            out[key] = data[key][:300]
    chans = data.get("channels")
    if (isinstance(chans, list) and 1 <= len(chans) <= 2
            and all(isinstance(c, int) and not isinstance(c, bool) and 1 <= c <= MOST_CHANNELS for c in chans)):
        out["channels"] = list(chans)
    if data.get("monitor") in MONITOR and data["monitor"] != "off":
        out["monitor"] = data["monitor"]
    if data.get("midi") in MIDI_MODES and data["midi"] != "takes":
        out["midi"] = data["midi"]
    return out or None


def armed(song):
    return [t for t in song.tracks if rec_of(t)["arm"] and can_record(t)]


def armed_audio(song):
    return [t for t in armed(song) if is_audio(t)]


def armed_notes(song):
    from . import parts
    return [t for t in armed(song) if not is_audio(t) and parts.has_instrument(t["sound"])]


# ----- words -----

def channels_words(chans):
    if not chans:
        return "both sides as they come"
    if len(chans) == 1:
        return f"channel {chans[0]}, mono"
    return f"channels {chans[0]} and {chans[1]}, stereo"


def input_words(track, default_name=""):
    r = rec_of(track)
    name = r["input_name"] or default_name or ("the computer's microphone" if not r["input"] else r["input"])
    return f"{name}, {channels_words(r['channels'])}"


def track_words(track, default_name=""):
    """'Vocals, from Scarlett 4i4, channel 1, mono, monitoring automatic.'"""
    r = rec_of(track)
    if is_audio(track):
        words = f"{track['name']}, from {input_words(track, default_name)}"
        if r["monitor"] != "off":
            words += f", {MONITOR_WORDS[r['monitor']]}"
    else:
        keys = f"the MIDI keyboard {r['keyboard']}" if r["keyboard"] else "any MIDI keyboard and the computer's keys"
        words = f"{track['name']}, notes from {keys}, {MIDI_WORDS[r['midi']]}"
    return words


def row_note(track):
    """What a track's line in Song adds: ', armed', ', monitoring on'."""
    if not isinstance(track.get("rec"), dict):
        return ""
    r = rec_of(track)
    words = ", armed" if r["arm"] else ""
    if r["monitor"] != "off" and is_audio(track):
        words += f", {MONITOR_WORDS[r['monitor']]}"
    return words


def toggle_arm(song, track_index, default_name=""):
    """Shift+R: the track armed or not. Returns words."""
    track = song.tracks[track_index]
    if not can_record(track):
        return f"{track['name']} is a bus: it has nothing to record."
    from . import parts
    if not is_audio(track) and not parts.has_instrument(track["sound"]):
        return f"{track['name']} can't be recorded."
    r = rec_of(track)
    set_rec(track, arm=not r["arm"])
    song.changed = True
    n = len(armed(song))
    if r["arm"]:
        return f"{track['name']} not armed. {count_words(n)}"
    return f"Armed: {track_words(track, default_name)}. {count_words(n)} Control+R records."


def count_words(n):
    return "No track is armed." if n == 0 else f"{n} track{'s' if n != 1 else ''} armed."


def cycle_monitor(song, track_index):
    """Shift+M: monitoring off, on, automatic. Returns words."""
    track = song.tracks[track_index]
    if not is_audio(track) or not can_record(track):
        return (f"{track['name']} plays notes: what you play on a MIDI keyboard is heard on the track you are on, "
                f"or on any armed track.")
    r = rec_of(track)
    new = MONITOR[(MONITOR.index(r["monitor"]) + 1) % len(MONITOR)]
    set_rec(track, monitor=new)
    song.changed = True
    words = f"{track['name']}: {MONITOR_WORDS[new]}"
    if new == "on":
        words += ": its input is heard all the time, through the track's effects. " + MONITOR_WHY
    elif new == "auto":
        words += ": its input is heard while the track is armed, when the song is stopped or recording. " + MONITOR_WHY
    else:
        words += "."
    return words


def monitored(song, playing, recording):
    """The tracks whose input is heard now."""
    out = []
    for t in song.tracks:
        if not is_audio(t) or not can_record(t):
            continue
        r = rec_of(t)
        if r["monitor"] == "on" or (r["monitor"] == "auto" and r["arm"] and (recording or not playing)):
            out.append(t)
    return out


def latency_words(ms):
    if ms is None:
        return ""
    ms = max(0, int(round(float(ms))))
    return f"heard about {ms} millisecond{'s' if ms != 1 else ''} late"


# ----- the song's options -----

def options(song):
    got = getattr(song, "recording", None)
    out = dict(DEFAULT_OPTIONS)
    if isinstance(got, dict):
        out.update({k: v for k, v in got.items() if k in DEFAULT_OPTIONS})
    return out


def set_options(song, **changes):
    now = options(song)
    now.update(changes)
    kept = {k: v for k, v in now.items() if v != DEFAULT_OPTIONS[k]}
    song.recording = kept or None
    song.changed = True


def read_options(data):
    if not isinstance(data, dict):
        return None
    out = {}
    if data.get("punch") is True:
        out["punch"] = True
    for key in ("punch_in", "punch_out"):
        v = data.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 999 * 64:
            out[key] = v
    for key, (low, high) in (("preroll", ROLL_LIMITS), ("postroll", ROLL_LIMITS)):
        v = data.get(key)
        if isinstance(v, int) and not isinstance(v, bool) and low < v <= high:
            out[key] = v
    if data.get("count_in") in COUNT_INS and data["count_in"] != 1:
        out["count_in"] = data["count_in"]
    if data.get("loop_takes") is False:
        out["loop_takes"] = False
    if "punch_in" in out and "punch_out" in out and out["punch_out"] <= out["punch_in"]:
        out.pop("punch_in")
        out.pop("punch_out")
    return out or None


def punch_range(song):
    o = options(song)
    if o["punch_in"] is None or o["punch_out"] is None or o["punch_out"] <= o["punch_in"]:
        return None
    return float(o["punch_in"]), float(o["punch_out"])


def punch_words(song):
    r = punch_range(song)
    S = _song()
    if r is None:
        return "no punch points are set"
    return f"from {S.place_words(r[0], False, song.meter)} to {S.place_words(r[1], False, song.meter)}"


def toggle_punch(song, loop_range=None):
    """Shift+P: punch in and out on or off. With no points set, the marked
    bars ([ and ]) become them. Returns words."""
    o = options(song)
    if o["punch"]:
        set_options(song, punch=False)
        return "Punch off: Control+R records from the playhead."
    if punch_range(song) is None:
        if loop_range is None:
            return ("Punch needs two points: mark the bars with [ and ], or type them in Recording options, "
                    "Control+Shift+I.")
        set_options(song, punch_in=float(loop_range[0]), punch_out=float(loop_range[1]))
    set_options(song, punch=True)
    words = f"Punch on: Control+R records only {punch_words(song)}"
    pre = options(song)["preroll"]
    if pre:
        words += f", after {pre} bar{'s' if pre != 1 else ''} of pre-roll"
    return words + "; what is outside stays as it is."


def punch_from_markers(song, beat):
    """The markers just before and after a place, as punch points (None
    when there is not one on each side)."""
    before = [m["beat"] for m in song.markers if m["beat"] <= beat + 1e-6]
    after = [m["beat"] for m in song.markers if m["beat"] > beat + 1e-6]
    if not before or not after:
        return None
    return before[-1], after[0]


def summary(song, default_name="", loop_on=False, loop_bars=None):
    """Shift+W: what is armed and how recording goes."""
    tracks = armed(song)
    if not tracks:
        words = "No track is armed: Control+R records the microphone on the track you are on. Shift+R arms a track."
    else:
        words = count_words(len(tracks)) + " " + "; ".join(track_words(t, default_name) for t in tracks) + "."
    heard = [t for t in song.tracks if is_audio(t) and rec_of(t)["monitor"] != "off" and not rec_of(t)["arm"]]
    if heard:
        words += " Monitoring also on " + ", ".join(t["name"] for t in heard) + "."
    return words + " " + plan_words(song, loop_on, loop_bars)


def plan_words(song, loop_on=False, loop_bars=None):
    o = options(song)
    S = _song()
    if loop_on and loop_bars is not None and o["loop_takes"]:
        words = f"Loop recording, {S.bars_words(loop_bars[0], loop_bars[1], song.meter)}: each time round is a take."
    elif o["punch"] and punch_range(song):
        words = f"Punch on, {punch_words(song)}."
    else:
        words = "Recording starts at the bar of the playhead."
    ci = o["count_in"]
    words += f" Count-in: {'none' if not ci else f'{ci} bar' + ('s' if ci != 1 else '')}."
    if o["preroll"]:
        words += f" Pre-roll: {o['preroll']} bar{'s' if o['preroll'] != 1 else ''}."
    if o["postroll"]:
        words += f" Post-roll: {o['postroll']} bar{'s' if o['postroll'] != 1 else ''}."
    return words


# ----- what a recording does -----

def plan(song, playhead, loop_on=False, loop_bars=None):
    """How the next recording goes: {"kind": "plain", "punch" or "loop",
    "from" (the beat it is kept from), "to" (punch out, or the loop's end;
    None for plain), "loop": (a, b) or None, "count_in" and "preroll"
    (beats before "from"; the song plays from the larger of the two),
    "stop_at" (the beat the recording stops by itself at, or None)}, or a
    string: why it can't."""
    o = options(song)
    m = song.meter
    from .song import MAX_BARS
    if loop_on and loop_bars is not None and o["loop_takes"]:
        a, b = float(loop_bars[0]), float(loop_bars[1])
        kind, start, to, stop_at = "loop", a, b, None
    elif o["punch"]:
        r = punch_range(song)
        if r is None:
            return "Punch is on but has no points: mark bars with [ and ] and press Shift+P twice, or set them with Control+Shift+I."
        kind, start, to = "punch", r[0], r[1]
        post = o["postroll"]
        # Post-roll: so many bars after the punch out, from the bar line it
        # is at or the next one.
        stop_at = m.bars_from(m.ceil_bar(to - 1e-6), post) if post else to
        a = b = None
    else:
        kind, start, to, stop_at = "plain", m.bar_start_of(playhead), None, None
        a = b = None
    if m.bar_of(start) >= MAX_BARS:
        return "That is the last bar: there is no room to record."
    bar_len = m.bar_length_at(m.bar_of(start))
    count_in = bar_len * o["count_in"]
    preroll = 0.0
    if o["preroll"]:
        first = m.bar_start(max(1, m.bar_of(start) - o["preroll"]))
        preroll = max(0.0, start - first)
    return {"kind": kind, "from": start, "to": to, "loop": (a, b) if kind == "loop" else None,
            "count_in": count_in, "preroll": preroll, "stop_at": stop_at}


def start_words(plan_):
    """What is said as a recording starts (short: the count-in has begun)."""
    S = _song()
    if plan_["kind"] == "loop":
        a, b = plan_["loop"]
        return f"Loop recording, {S.bars_words(a, b)}."
    if plan_["kind"] == "punch":
        return f"Punch recording, {S.place_words(plan_['from'], False)} to {S.place_words(plan_['to'], False)}."
    return None


def range_of(plan_, take_beats=None):
    """The beats a recording is heard over: (a, b)."""
    if plan_["kind"] in ("loop", "punch"):
        return plan_["from"], plan_["to"]
    return plan_["from"], plan_["from"] + (take_beats or 0)


# ----- inputs, for the engine -----

def lane(track, choice, path, paths=None, monitor=False):
    """One sound input to record, as the engine is given it."""
    r = rec_of(track)
    out = {"track": track["id"], "input": r["input"] if r["input"] or r["input_name"] else choice.get("input", ""),
           "path": path, "monitor": bool(monitor)}
    if r["channels"]:
        out["channels"] = list(r["channels"])
    if paths:
        out["paths"] = list(paths)
    return out


def engine_monitors(song, choice, playing, recording):
    """What the engine's "monitor" command is given."""
    out = []
    for t in monitored(song, playing, recording):
        r = rec_of(t)
        one = {"track": t["id"], "input": r["input"] if r["input"] or r["input_name"] else choice.get("input", "")}
        if r["channels"]:
            one["channels"] = list(r["channels"])
        out.append(one)
    return out


def channel_choices(count):
    """The channel choices for an input with so many channels: [(channels,
    words)]."""
    count = max(1, min(MOST_CHANNELS, int(count or 2)))
    out = [([], "Both sides, as they come")]
    out += [([c], f"Channel {c}, mono") for c in range(1, count + 1)]
    out += [([c, c + 1], f"Channels {c} and {c + 1}, stereo") for c in range(1, count, 2)]
    return out


def keyboard_of(note, wanted):
    """Whether a recorded note (with "device": the keyboard it came from,
    "" for the computer's keys) is one this track records."""
    return not wanted or note.get("device", "") == wanted
