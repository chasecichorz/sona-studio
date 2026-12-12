"""Recording from a microphone, or from any other sound input (a USB
interface, a line in): everything that needs no window, so the tests try
it. The window's side is ui_mic.py; the engine's is engine/audioin.h.

Nothing is ever recorded unless the person presses the key, and a sound
input is only open while it is checked or recorded from.

Which input. The person's choice is kept in
XDG_CONFIG_HOME/sona-studio/microphone.json: {"input", "name", "hear"}.
"input" is the name the computer's sound system (PipeWire) has for the
source, or "" for the one the computer itself uses, whichever that is at
the time. The inputs there are, by their plain names, come from "pactl
-f json list sources" (without the "monitors", which are what the
computer plays, not inputs). With the engine's stand-in sound device (the
tests) the engine names its own made-up inputs instead and pactl is never
run.

A recording in the song. The sound file is kept with the song:

    Music, Sona Studio, Recordings, SONG NAME, take 3.wav

A song that was never saved has no name of its own yet: its recordings go
in a folder named for the song and the moment ("New song, 2026-12-09
14.05"). They stay there when the song is saved later (the song remembers
the path), and later takes go in the folder with the song's name. Nothing
is ever moved or removed by Sona Studio: deleting a recording from the
song, or undoing it, leaves its sound file where it is.

In the song a recording is an item like a recorded loop that plays once,
as it is:

    {"kind": "audio", "source": "recording", "id": "rec:FILE",
     "name": "Take 3", "file": FILE (inside Recordings), "sound":
     "audio-mine", "seconds" (from the bar it was recorded at), "lead"
     (seconds in the file before that: someone who comes in a little
     early is not cut off), "beats" (whole beats it covers, at the tempo
     it was recorded at), "stretch": false, "gain_db": 0, "recorded"
     (when), "tempo" (the song's, then)}

It sits on a track of the person's own sounds ("audio-mine", the kind of
track My loops go on), which is called Microphone when recording makes
it. It is not moved in tempo or key. An older Sona Studio opens such a
song, says the recording is missing, plays the rest and keeps it.
"""

import json
import os
import re
import subprocess
import time

SOUND = "audio-mine"        # the track a recording goes on
SOURCE = "recording"
TRACK = "Microphone"
CHECK_SECONDS = 3.0         # how long a check listens
CHECK_SKIP = 1.2            # and how long it waits first: the screen reader is still talking
COUNT_IN = 4                # beats of click before a recording

# How loud is right, by the loudest moment (0 is the most there is).
SILENT_DB = -60.0           # below this nothing came in
QUIET_DB = -30.0            # below this it is too quiet to use
LOUD_DB = -1.0              # from here on it distorts

HEAR_WORDS_ON = ("Hear yourself while recording: on. Use headphones: with speakers the microphone hears "
                 "itself and it howls.")
HEAR_WORDS_OFF = "Hear yourself while recording: off."
HEAR_WHY = ("Off unless you turn it on: with speakers instead of headphones the microphone hears itself, "
            "and it howls.")


# ----- the person's choice -----

def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "microphone.json")


def load_choice(path=None):
    """{"input", "name", "hear"}: the input "" is the one the computer
    itself uses."""
    choice = {"input": "", "name": "", "hear": False}
    try:
        with open(path or config_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return choice
    if isinstance(data, dict):
        if isinstance(data.get("input"), str):
            choice["input"] = data["input"]
        if isinstance(data.get("name"), str):
            choice["name"] = data["name"]
        choice["hear"] = data.get("hear") is True
    return choice


def save_choice(choice, path=None):
    path = path or config_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump({"input": choice.get("input", ""), "name": choice.get("name", ""),
                       "hear": bool(choice.get("hear"))}, f, indent=1)
            f.write("\n")
        os.replace(path + ".part", path)
        return True
    except OSError:
        return False


# ----- the sound inputs there are -----

def parse_sources(text):
    """What "pactl -f json list sources" printed, as [{"id", "name"}]:
    the inputs, without the monitors of the outputs."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    found = []
    for src in data if isinstance(data, list) else []:
        if not isinstance(src, dict) or not isinstance(src.get("name"), str) or not src["name"]:
            continue
        props = src.get("properties") if isinstance(src.get("properties"), dict) else {}
        if src["name"].endswith(".monitor") or props.get("device.class") == "monitor":
            continue
        name = src.get("description") or props.get("device.description") or src["name"]
        one = {"id": src["name"], "name": str(name)}
        # How many channels it has ("s32le 4ch 48000Hz"), for choosing them.
        spec = str(src.get("sample_specification") or "")
        got = re.search(r"(\d+)ch", spec)
        if got:
            one["channels"] = int(got.group(1))
        found.append(one)
    return found


def system_inputs(run=None):
    """(the computer's sound inputs, the id of the one it uses itself), or
    (None, None) when its sound system can't be asked."""
    run = run or subprocess.run
    try:
        listed = run(["pactl", "-f", "json", "list", "sources"], capture_output=True, text=True, timeout=4)
        if listed.returncode != 0:
            return None, None
        default = run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return None, None
    return parse_sources(listed.stdout), (default.stdout.strip() if default.returncode == 0 else "")


def inputs(engine_answer, system=system_inputs):
    """The inputs to choose from, as [{"id", "name", "words"}], the first
    one the computer's own choice (id ""). engine_answer: what the engine
    said to "inputs". None when the sound system can't be asked; [] when
    there is no sound input at all."""
    own = [i for i in (engine_answer or {}).get("inputs") or [] if isinstance(i, dict) and i.get("id")]
    if own or not (engine_answer or {}).get("system"):
        # The stand-in sound device: only what the engine itself offers.
        if not own:
            return []
        first = {"id": "", "name": "The computer's microphone", "words": "The computer's microphone"}
        return [first] + [dict({"id": i["id"], "name": str(i.get("name") or i["id"]),
                                "words": str(i.get("name") or i["id"])},
                               **({"channels": int(i["channels"])} if isinstance(i.get("channels"), int) else {}))
                          for i in own]
    found, default = system()
    if found is None:
        return None
    if not found:
        return []
    usual = next((i["name"] for i in found if i["id"] == default), "")
    first = {"id": "", "name": usual or "The computer's microphone",
             "words": "The computer's microphone" + (f": {usual}" if usual else "")}
    return [first] + [dict(i, words=i["name"]) for i in found]


def chosen_index(rows, choice):
    """The line of the person's choice (the first, when it is gone)."""
    for n, row in enumerate(rows):
        if row["id"] == choice.get("input", ""):
            return n
    return 0


def gone_words(rows, choice):
    """Words when the input the person chose is not there now; else None."""
    wanted = choice.get("input", "")
    if not wanted or rows is None or any(row["id"] == wanted for row in rows):
        return None
    name = choice.get("name") or "The sound input you chose"
    return f"{name} is not connected. Plug it in, or choose another sound input with Control+Shift+R."


# ----- how loud -----

def level_kind(level):
    """'nothing', 'quiet', 'good' or 'loud', from what the engine measured:
    {"peak_db", "clipped" (the share of samples at full level), "arrived"}."""
    try:
        peak = float(level.get("peak_db", -100.0))
        clipped = float(level.get("clipped", 0.0))
    except (TypeError, ValueError, AttributeError):
        return "nothing"
    if level.get("arrived") is False or peak < SILENT_DB:
        return "nothing"
    if clipped > 0.00002 or peak >= LOUD_DB:
        return "loud"
    if peak < QUIET_DB:
        return "quiet"
    return "good"


def level_words(level, name=""):
    """What a check of the microphone says."""
    kind = level_kind(level)
    if kind == "nothing":
        what = name or "the microphone"
        if isinstance(level, dict) and level.get("error"):
            return f"Nothing was heard from {what}. {level['error']}"
        return f"Nothing was heard from {what}. Is it switched on, plugged in and not muted?"
    if kind == "loud":
        return "Too loud: it distorts. Move back, or turn the input down in Sona Manager, Sound."
    if kind == "quiet":
        return "Too quiet: move closer, or turn the input up in Sona Manager, Sound."
    return "Good level."


# ----- where the sound files go -----

def recordings_folder(studio_folder):
    return os.path.join(studio_folder, "Recordings")


def clean_name(name):
    name = "".join(c if c not in '/\\\0\n\r\t' else "-" for c in str(name)).strip().lstrip(".")
    return name or "Song"


def song_folder(song, now=None):
    """The folder inside Recordings for this song's takes: its name; or,
    for a song that was never saved, its name and the moment the first
    take was made (kept for as long as the song is open)."""
    if song.path:
        return clean_name(song.name)
    kept = getattr(song, "recordings_folder", None)
    if not kept:
        kept = f"{clean_name(song.name)}, {time.strftime('%Y-%m-%d %H.%M', time.localtime(now))}"
        song.recordings_folder = kept
    return kept


def next_takes(folder, count):
    """[(number, file name)] of so many takes in a folder that no sound
    file there has yet, in order."""
    try:
        there = {f.lower() for f in os.listdir(folder)}
    except OSError:
        there = set()
    out, n = [], 1
    while len(out) < count:
        if f"take {n}.wav" not in there and not any(f.startswith(f".take {n}.") for f in there):
            out.append((n, f"take {n}.wav"))
        n += 1
    return out


def next_take(folder):
    """(number, file name) of the next take in a folder: the first number
    no sound file there has yet."""
    try:
        there = {f.lower() for f in os.listdir(folder)}
    except OSError:
        there = set()
    n = 1
    while f"take {n}.wav" in there or any(f.startswith(f".take {n}.") for f in there):
        n += 1
    return n, f"take {n}.wav"


def resolver(base, folder):
    """A function: loop -> the full path of its sound, or None if it is
    missing. Recordings are looked for in folder (Music, Sona Studio,
    Recordings); everything else is left to base."""
    def resolve(loop):
        if loop.get("source") != SOURCE:
            path = base(loop) if base else None
            if path is None and loop.get("packed"):
                # A loop that came in a song package (songpackage.py): its
                # copy there, when this computer does not have it.
                rel = str(loop["packed"])
                if folder and not os.path.isabs(rel) and ".." not in rel.replace("\\", "/").split("/"):
                    packed = os.path.join(folder, rel)
                    return packed if os.path.isfile(packed) else None
            return path
        rel = str(loop.get("file", ""))
        if not rel or not folder or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
            return None
        path = os.path.join(folder, rel)
        return path if os.path.isfile(path) else None
    return resolve


# ----- a recording in the song -----

def is_recording(loop):
    return isinstance(loop, dict) and loop.get("kind") == "audio" and loop.get("source") == SOURCE


def seconds_words(seconds):
    """'12 seconds', '1 minute 5 seconds'."""
    seconds = max(1, int(round(seconds)))
    minutes, rest = divmod(seconds, 60)
    words = []
    if minutes:
        words.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if rest or not minutes:
        words.append(f"{rest} second{'s' if rest != 1 else ''}")
    return " ".join(words)


def beats_for(seconds, tempo, at=0.0):
    """The whole beats a sound of so many seconds covers, from beat "at"
    (tempo: the song's tempos, tempo.py, or one tempo)."""
    from . import tempo as tempos
    beats = tempos.beats_for(tempo, at, seconds)
    return max(1, int(beats) + (1 if beats - int(beats) > 0.02 else 0))


def take_loop(number, rel_file, take, tempo, now=None, at=0.0):
    """The item for the song, from what the engine said of the take:
    {"seconds", "lead"}. at: the beat it was recorded from."""
    from . import tempo as tempos
    seconds = float(take.get("seconds") or 0)
    beats = beats_for(seconds, tempo, at)
    tempo = tempos.tidy(tempos.bpm_at(tempo, at))
    return {"kind": "audio", "source": SOURCE, "id": "rec:" + rel_file, "name": f"Take {number}", "file": rel_file,
            "sound": SOUND, "category": "Recordings", "seconds": round(seconds, 3),
            "lead": round(float(take.get("lead") or 0), 4), "beats": beats, "bars": beats / 4,
            "stretch": False, "bpm": None, "key": None, "key_sure": False, "gain_db": 0.0,
            "recorded": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), "tempo": tempo}


def track_name(song, but=None):
    """'Microphone', 'Microphone 2': a name no other track has."""
    names = {t["name"] for t in song.tracks if t is not but}
    if TRACK not in names:
        return TRACK
    n = 2
    while f"{TRACK} {n}" in names:
        n += 1
    return f"{TRACK} {n}"


def place(song, track_index, start, loop):
    """Puts a finished recording in the song at the beat it was recorded
    from, where it stays: on the track the person was on, if that is a
    track of their own recorded sound with room there. Where that track
    is taken, on a new track (Microphone, Microphone 2 ...). From a track
    of another kind (drums, say), on the first track of recorded sound
    with room there, as pasting does, or else on a new track. One thing
    to undo. Returns (the index of the track, words to say)."""
    from .song import bars_words
    length = loop["beats"]
    here = song.tracks[track_index] if 0 <= track_index < len(song.tracks) else None
    index, why = None, ""
    if here is not None and here["sound"] == SOUND:
        if song.is_free(here, start, length):
            index = track_index
        else:
            why = f", because {here['name']} is taken there"
    else:
        index = next((n for n, t in enumerate(song.tracks)
                      if t["sound"] == SOUND and song.is_free(t, start, length)), None)
    name = song.tracks[index]["name"] if index is not None else track_name(song)
    where = bars_words(start, start + length)
    song.change(f"record {loop['name']} on {name}, {where}")
    if index is not None:
        track, note = song.tracks[index], ""
    else:
        # A track of recorded sound has no octave and no instrument to
        # take over from the track it was recorded on (octave.py): the new
        # track is a plain one of the same kind.
        track = song.new_track(SOUND)
        track["name"] = name
        index, note = len(song.tracks) - 1, ", a new track" + why
    track["items"].append({"start": float(start), "loop": dict(loop)})
    track["items"].sort(key=lambda i: i["start"])
    return index, f"Recorded {seconds_words(loop['seconds'])} on {name}{note}, {where}."


def pasted(song, index, words, loop):
    """After Song.paste: a track that was made for a pasted recording is
    called Microphone too (not My loops). Returns the words to say."""
    if not is_recording(loop) or ", a new track" not in words or not 0 <= index < len(song.tracks):
        return words
    track = song.tracks[index]
    old, track["name"] = track["name"], track_name(song, but=song.tracks[index])
    return words.replace(f" on {old}", f" on {track['name']}", 1)


def engine_clip(clip, loop, tempo):
    """What the engine is given for a recording: its sound file begins
    "lead" seconds before the bar, so the clip does too. At the very
    start of the song there is no earlier: then it is played from that
    much into the file. And it is played to its end, whatever the tempo
    is now."""
    if not is_recording(loop) or "audio" not in clip:
        return clip
    from . import tempo as tempos
    tmap = tempos.as_map(tempo)
    lead = max(0.0, float(loop.get("lead") or 0.0))
    start = float(clip["start"])
    at = tmap.seconds_at(start)          # where its bar is heard, in seconds
    length = max(float(clip["length"]), tmap.beats_after(start, float(loop.get("seconds") or 0)))
    if at >= lead:
        begin = tmap.beat_at(at - lead)
        clip["start"], clip["length"] = begin, length + (start - begin)
    else:
        clip["audio"]["offset"] = lead - at
        clip["start"], clip["length"] = 0.0, length + start
    return clip


def describe(loop):
    """Everything about one recording, for the I key."""
    words = [f"{loop.get('name', 'A recording')}: {seconds_words(loop.get('seconds') or 0)}, recorded here"]
    try:
        when = time.strptime(str(loop.get("recorded")), "%Y-%m-%d %H:%M")
        words[0] += f" on {time.strftime('%B', when)} {when.tm_mday}, {when.tm_year}, at {time.strftime('%H:%M', when)}"
    except ValueError:
        pass
    words[0] += "."
    words.append("It plays once, as it is, and is not moved in tempo or key.")
    if loop.get("tempo"):
        words.append(f"The song was at {loop['tempo']} beats a minute then.")
    words.append("Its sound file: Music, Sona Studio, Recordings, " + str(loop.get("file", "")).replace("/", ", ") + ".")
    return " ".join(words)


def missing_words(missing):
    """Words for the recordings whose sound files are not there, or None."""
    gone = [lp for lp in missing if is_recording(lp)]
    if not gone:
        return None
    names = ", ".join(f"{lp['name']} ({lp.get('file', '')})" for lp in gone[:5]) + (", and more" if len(gone) > 5 else "")
    if len(gone) == 1:
        return (f"A recording is missing, so it is silent: {names}. Its sound file is not in Music, Sona Studio, "
                f"Recordings. The rest of the song plays, and nothing is lost when it is saved.")
    return (f"{len(gone)} recordings are missing, so they are silent: {names}. Their sound files are not in Music, "
            f"Sona Studio, Recordings. The rest of the song plays, and nothing is lost when it is saved.")


# ----- what is said when a recording ends -----

def outcome(answer, bar):
    """What the engine said to "record_audio_stop", as (the take or None,
    words). With a take, the words are only what is to be added after
    "Recorded ...": a warning, or nothing."""
    if not isinstance(answer, dict) or not answer.get("ok"):
        error = (answer or {}).get("error", "") if isinstance(answer, dict) else ""
        return None, ("Nothing was recorded. " + error).strip()
    if answer.get("nothing"):
        return None, f"Stopped before bar {bar}, so nothing was recorded."
    take = answer.get("take")
    if answer.get("silent") or not isinstance(take, dict) or not take.get("path"):
        return None, ("Nothing was heard from the microphone, so nothing was kept. "
                      "Control+Shift+R checks the microphone.")
    notes = []
    kind = level_kind(dict(answer.get("level") or {}, arrived=True))
    if kind == "loud":
        notes.append("Careful: it was too loud in places and distorts there. Move back or turn the input down, "
                     "and record it again.")
    elif kind == "quiet":
        notes.append("It came in quiet. Control+Shift+R checks the level.")
    if answer.get("stopped"):
        notes.append(f"The recording ends early. {str(answer['stopped']).rstrip('.')}. What came before is kept.")
    gaps = int(answer.get("gaps") or 0)
    lost = float(answer.get("lost") or 0)
    if gaps or lost > 0.01:
        notes.append("The computer was too busy for a moment while recording: there "
                     + ("is a short silence" if gaps <= 1 else f"are {gaps} short silences") + " in it.")
    return take, " ".join(notes)


# ----- when the engine stops in the middle of a recording -----

def _wav_layout(path):
    """(channels, rate, bits, float, data offset, data bytes) of a WAV file
    as its header says, or None when it is not a whole sound file: no
    header, a header that says no sound, or one that says more than the
    file holds."""
    import struct
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(12)
            if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return None
            fmt = None
            at = 12
            while at + 8 <= size:
                f.seek(at)
                name, length = struct.unpack("<4sI", f.read(8))
                if name == b"fmt ":
                    body = f.read(min(length, 40))
                    if len(body) < 16:
                        return None
                    tag, channels, rate, _bps, _align, bits = struct.unpack("<HHIIHH", body[:16])
                    if tag == 0xFFFE and len(body) >= 26:
                        tag = struct.unpack("<H", body[24:26])[0]   # the sub-format's first two bytes
                    fmt = (tag, channels, rate, bits)
                elif name == b"data":
                    if fmt is None or length == 0 or at + 8 + length > size:
                        return None
                    tag, channels, rate, bits = fmt
                    if channels < 1 or rate < 1 or not ((tag == 3 and bits == 32) or (tag == 1 and bits in (16, 24, 32))):
                        return None
                    return channels, rate, bits, tag == 3, at + 8, length
                at += 8 + length + (length & 1)
    except (OSError, struct.error):
        return None
    return None


def rescue(so_far, min_seconds=0.05, silent_level=0.001, fade_seconds=0.005):
    """A recording from the microphone was going when the engine stopped
    by itself (a plugin crashed). While recording, the engine writes the
    sound to a part file beside the take (".take 2.PID.part.wav", 32-bit
    float) and writes its header again after every second of sound, so
    that the part file is a whole sound file up to there; and each answer
    to "state" says where in the song that file's first sample belongs
    ("take_so_far": {"part", "path", "from", "lead", "first"}).

    Here the part file becomes the take, as the engine would have made it
    (from "lead" seconds before the place, with the two ends faded), but
    kept as 32-bit float and with both sides. The part file is removed in
    every case. Returns (kind, take): kind "kept" with take {"path",
    "seconds", "lead"}; "early" (stopped before the place was reached);
    "silent"; "broken" (not a whole sound file, or nothing says where it
    belongs); "missing" (there was no part file)."""
    import array
    import struct
    import sys
    part = str((so_far or {}).get("part") or "")
    dest = str((so_far or {}).get("path") or "")
    if not part or not os.path.isfile(part):
        return "missing", None
    made = False
    try:
        layout = _wav_layout(part)
        if layout is None or "first" not in so_far or not dest or os.path.exists(dest):
            return "broken", None
        channels, rate, _bits, is_float, offset, length = layout
        if not is_float or sys.byteorder != "little":
            return "broken", None     # the engine's part file is always 32-bit float
        frame_bytes = 4 * channels
        frames = length // frame_bytes
        from_frame = round((float(so_far["from"]) - float(so_far["first"])) * rate)
        lead_frames = round(float(so_far.get("lead") or 0.0) * rate)
        if frames - from_frame < min_seconds * rate:
            return "early", None
        begin = from_frame - lead_frames
        out_frames = frames - begin
        fade = max(1, round(fade_seconds * rate))
        peak = 0.0
        with open(part, "rb") as src, open(dest, "xb") as out:
            made = True
            data = out_frames * frame_bytes
            # A WAVE_FORMAT_IEEE_FLOAT file: fmt (18 bytes), fact, data.
            out.write(struct.pack("<4sI4s", b"RIFF", 4 + (8 + 18) + (8 + 4) + (8 + data), b"WAVE"))
            out.write(struct.pack("<4sIHHIIHHH", b"fmt ", 18, 3, channels, rate, rate * frame_bytes, frame_bytes, 32, 0))
            out.write(struct.pack("<4sII", b"fact", 4, out_frames))
            out.write(struct.pack("<4sI", b"data", data))
            if begin < 0:
                out.write(bytes(-begin * frame_bytes))     # silence, if the input was not open that early
            src.seek(offset + max(0, begin) * frame_bytes)
            left = (frames - max(0, begin)) * frame_bytes
            while left > 0:
                chunk = src.read(min(left, 1 << 20))
                if not chunk:
                    break
                left -= len(chunk)
                samples = array.array("f", chunk[:len(chunk) - len(chunk) % 4])
                if samples:
                    peak = max(peak, max(samples), -min(samples))
                out.write(chunk)
            if left > 0:
                raise OSError("the part file ended early")
        if peak < silent_level:
            made = False
            os.remove(dest)
            return "silent", None
        # The two ends faded, as the engine does.
        header = 12 + (8 + 18) + (8 + 4) + 8     # RIFF and WAVE, fmt, fact, the data chunk's name and size
        n = min(fade, out_frames // 2)
        with open(dest, "r+b") as f:
            for start, ramp in ((0, lambda i: i / fade), (out_frames - n, lambda i: (n - i - 1) / fade)):
                f.seek(header + start * frame_bytes)
                block = array.array("f", f.read(n * frame_bytes))
                for i in range(n):
                    g = ramp(i)
                    for c in range(channels):
                        block[i * channels + c] = max(-1.0, min(1.0, block[i * channels + c])) * g
                f.seek(header + start * frame_bytes)
                f.write(block.tobytes())
        return "kept", {"path": dest, "seconds": (frames - from_frame) / rate, "lead": lead_frames / rate}
    except (OSError, ValueError, TypeError, KeyError):
        if made:
            try:
                os.remove(dest)     # (only the file made here, never one that was there)
            except OSError:
                pass
        return "broken", None
    finally:
        try:
            os.remove(part)
        except OSError:
            pass


def rescue_words(kind, placed=""):
    """What is said, after the sentence about the engine, of a recording
    from the microphone that was going when it stopped. placed: what
    place() said, for a take that was kept."""
    if kind == "kept":
        return f"The recording from the microphone stopped there, and what came before is kept. {placed}".strip()
    if kind == "early":
        return "The recording from the microphone had not reached its first bar yet, so nothing was recorded."
    if kind == "silent":
        return "Nothing had been heard from the microphone, so nothing was kept."
    return "What you were recording from the microphone is lost."
