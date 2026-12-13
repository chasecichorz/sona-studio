"""The sampler, the drum sampler, the slicer and sound to notes. No window
here, so the tests try everything; ui_sampler.py is the window's side.

The sampler. An instrument made from one sound (a recording, a clip of
the song, a sound file): it plays across the keys, each key at its own
pitch from the sound's root note, which is found in the sound (aubio) or
chosen. It may loop while a key is held, and has an attack and a release.
The drum sampler. A kit made of your own sounds, one on each of the 16
drum pads (the General MIDI drum notes the touch pads and the computer's
keys play: touchpads.DRUM_PADS). The slicer. A recorded loop or drum
break cut into its hits (where each sound begins), or into equal parts by
beats: the slices are a kit, one on each pad, and a part that plays them in
their first order, to change in the Notes list.

None of it is a new sound engine: sfizz, the SFZ player that comes with
Sona Studio (samples.py), plays an SFZ file written here from what the
song keeps. A track's instrument:

    {"kind": "plugin", "plugin": "sfizz", "plugin_name": "sfizz",
     "name": "My voice", "sampler": SPEC}

    SPEC for the sampler ("keys"):
        {"mode": "keys", "file": FILE, "seconds": length of the file,
         "start", "end" (seconds: the part of the file that plays),
         "root": 60 (the key that plays the sound as it is), "cents": 0
         (how far the sound is from that key), "found": True (the root was
         found in the sound, not chosen), "loop": False, "loop_start",
         "loop_end" (seconds), "attack", "release" (seconds)}
    SPEC for a kit ("kit"):
        {"mode": "kit", "slices": False, "release": seconds,
         "pads": [{"note": 36, "name": "kick", "file": FILE, "seconds",
                   "start", "end"}]}

FILE is where the sound is kept, as recordings are: under Music, Sona
Studio, Recordings, in the song's own folder and its Sampler folder
("My song/Sampler/voice.wav"), so a song carries its sounds with it. A
sound is always kept there as a WAV file of 48,000 samples a second, made
by ffmpeg from whatever it was. "mine:NAME/FILE" is a sound of one of My
instruments (Music, Sona Studio, My instruments, NAME): given to a track,
its sounds are copied into the song's folder first (adopt()).

Sound to notes. aubio (aubionotes, aubioonset, aubiopitch; GPL) finds the
notes of one voice or one instrument at a time, where each sound begins,
and the pitch of a sound. A drum hit is told apart here: low (kick), very
high and hissing (hi-hat), or between (snare).
"""

import array
import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess

from . import touchpads

RATE = 48000                    # every sound the sampler keeps
ANALYSIS_RATE = 22050           # what is listened to here
FOLDER = "Sampler"              # in the song's folder in Recordings
MY_FOLDER = "My instruments"    # in Music, Sona Studio
MINE = "mine:"
SFIZZ = "sfizz"
MAX_SECONDS = 120               # a sound for the sampler or the slicer, at most
MAX_SLICES = 64
# The notes the pads are on: the 16 pads, then (for slices past 16) up from C 4.
KIT_NOTES = list(touchpads.DRUM_PADS) + [n for n in range(60, 128) if n not in touchpads.DRUM_PADS][:MAX_SLICES - 16]
LOWEST, HIGHEST = 21, 108       # the keys of a piano: the range the sampler plays

# Where things are: set by the window (and the tests).
FOLDERS = {"recordings": None, "studio": None, "cache": None}

ATTACKS = [0.0, 0.005, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
RELEASES = [0.01, 0.05, 0.1, 0.3, 0.6, 1.0, 2.0, 4.0]


class SamplerError(Exception):
    pass


# ----- folders and files -----

def recordings_folder():
    return FOLDERS.get("recordings")


def my_folder():
    studio = FOLDERS.get("studio")
    return os.path.join(studio, MY_FOLDER) if studio else None


def cache_folder():
    base = FOLDERS.get("cache") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "sona-studio")
    return os.path.join(base, "sampler")


def _safe(rel):
    rel = str(rel or "")
    return bool(rel) and not os.path.isabs(rel) and ".." not in rel.replace("\\", "/").split("/")


def file_path(rel, must_exist=True):
    """The full path of a sound the sampler keeps (FILE), or None."""
    rel = str(rel or "")
    if rel.startswith(MINE):
        base, rel = my_folder(), rel[len(MINE):]
    else:
        base = recordings_folder()
    if not base or not _safe(rel):
        return None
    path = os.path.join(base, rel)
    if must_exist and not os.path.isfile(path):
        return None
    return path


def clean_name(name):
    name = "".join(c if c not in '/\\\0\n\r\t:' else "-" for c in str(name)).strip().lstrip(".")
    return name[:60] or "Sound"


def unique_file(folder, name, ext=".wav"):
    name = clean_name(name)
    there = set()
    try:
        there = {f.lower() for f in os.listdir(folder)}
    except OSError:
        pass
    if (name + ext).lower() not in there:
        return name + ext
    n = 2
    while f"{name} {n}{ext}".lower() in there:
        n += 1
    return f"{name} {n}{ext}"


def tool(name):
    """A program of aubio or ffmpeg, from PATH (SONA_STUDIO_AUBIO may name
    aubio's bin folder)."""
    folder = os.environ.get("SONA_STUDIO_AUBIO")
    if folder and name.startswith("aubio") and os.access(os.path.join(folder, name), os.X_OK):
        return os.path.join(folder, name)
    found = shutil.which(name)
    if not found:
        raise SamplerError(f"{name} is missing, so this cannot be done.")
    return found


def _run(args, timeout=120, binary=False):
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                           text=not binary)
    except subprocess.TimeoutExpired:
        raise SamplerError("It took too long, so it was given up.")
    except OSError as e:
        raise SamplerError(f"{os.path.basename(args[0])} could not be started: {e.strerror}.")
    if r.returncode != 0:
        raise SamplerError("The sound could not be read.")
    return r.stdout


def keep_sound(src, folder, name, start=None, seconds=None):
    """Copies a sound into folder as a WAV file the sampler keeps (48,000
    samples a second, 24 bits, mono or stereo), from start for so many
    seconds if given. Returns (file name, its length in seconds)."""
    os.makedirs(folder, exist_ok=True)
    file_name = unique_file(folder, name)
    out = os.path.join(folder, file_name)
    args = [tool("ffmpeg"), "-nostdin", "-v", "error", "-y"]
    if start:
        args += ["-ss", f"{max(0.0, float(start)):.6f}"]
    args += ["-i", src]
    args += ["-t", f"{float(seconds):.6f}"] if seconds else ["-t", str(MAX_SECONDS)]
    args += ["-af", "aformat=channel_layouts=mono|stereo", "-ar", str(RATE), "-c:a", "pcm_s24le", out + ".part.wav"]
    try:
        _run(args)
        os.replace(out + ".part.wav", out)
    except SamplerError:
        try:
            os.remove(out + ".part.wav")
        except OSError:
            pass
        raise
    length = wav_seconds(out)
    if length <= 0.005:
        os.remove(out)
        raise SamplerError("The sound is empty.")
    return file_name, length


def wav_seconds(path):
    import wave
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except (OSError, EOFError, wave.Error):
        return 0.0


def mono(path, rate=ANALYSIS_RATE):
    """The sound as one list of samples (-1 to 1), at rate."""
    raw = _run([tool("ffmpeg"), "-nostdin", "-v", "error", "-i", path, "-t", str(MAX_SECONDS), "-ac", "1",
                "-ar", str(rate), "-f", "s16le", "-"], binary=True)
    a = array.array("h")
    a.frombytes(raw[:len(raw) // 2 * 2])
    return [x / 32768.0 for x in a]


# ----- listening -----

def _db(x):
    return 20 * math.log10(x) if x > 1e-9 else -180.0


def sound_edges(samples, rate=ANALYSIS_RATE, threshold_db=-50.0):
    """(start, end) in seconds of where there is sound, leaving silence
    before and after out (a little kept on each side); None for silence."""
    loudest = max((abs(x) for x in samples), default=0.0)
    if loudest <= 1e-6:
        return None
    level = max(loudest * 10 ** (-40 / 20.0), 10 ** (threshold_db / 20.0))
    first = next((i for i, x in enumerate(samples) if abs(x) >= level), None)
    last = next((i for i in range(len(samples) - 1, -1, -1) if abs(samples[i]) >= level), None)
    if first is None:
        return None
    start = max(0.0, first / rate - 0.005)
    end = min(len(samples) / rate, last / rate + 0.05)
    return start, end


def _lines(text):
    out = []
    for line in text.splitlines():
        try:
            out.append([float(v) for v in line.split()])
        except ValueError:
            continue
    return out


def find_root(path, start=0.0, end=None):
    """The note a sound is, by aubio: (MIDI note, cents above it, sure).
    None when no steady pitch is heard (a drum, a noise)."""
    rows = _lines(_run([tool("aubiopitch"), "-i", path, "-u", "midi", "-s", "-45", "-l", "0.3"]))
    values = [v for t, v in ((r[0], r[1]) for r in rows if len(r) >= 2)
              if v > 10 and t >= start and (end is None or t <= end)]
    if len(values) < 5:
        return None
    values.sort()
    mid = values[len(values) // 2]
    near = [v for v in values if abs(v - mid) <= 0.5]
    sure = len(near) >= 0.5 * len(values)
    if not near:
        return None
    exact = sum(near) / len(near)
    note = int(round(exact))
    return note, int(round((exact - note) * 100)), sure


def onsets(path, threshold=0.3, min_gap=0.05):
    """Where each sound begins, in seconds (aubio)."""
    rows = _lines(_run([tool("aubioonset"), "-i", path, "-t", f"{threshold:.2f}", "-M", f"{min_gap:.3f}",
                        "-s", "-55"]))
    out = []
    for r in rows:
        if r and (not out or r[0] - out[-1] >= min_gap * 0.9):
            out.append(r[0])
    return out


def melody(path):
    """The notes of one voice or instrument: [(MIDI note, from, to)] in
    seconds (aubio)."""
    rows = _lines(_run([tool("aubionotes"), "-i", path, "-s", "-45", "-M", "0.06"]))
    out = []
    for r in rows:
        if len(r) == 3 and r[0] > 10 and r[2] - r[1] >= 0.04:
            out.append((int(round(r[0])), r[1], r[2]))
    # aubio ends a note only when the next begins: one that sounds into
    # silence is cut where the sound stops (sound_edges does that below).
    return out


def ends_in_silence(notes, samples, rate=ANALYSIS_RATE, quiet_db=-40.0):
    """Each note ends where the sound goes quiet, if that is before aubio
    said."""
    out = []
    block = max(1, rate // 100)
    loudest = max((abs(x) for x in samples), default=0.0) or 1.0
    quiet = loudest * 10 ** (quiet_db / 20.0)
    for pitch, a, b in notes:
        i = int(a * rate) + block * 3
        stop = min(len(samples), int(b * rate))
        end = b
        while i < stop:
            if max((abs(x) for x in samples[i:i + block]), default=0.0) < quiet:
                end = i / rate
                break
            i += block
        out.append((pitch, a, max(a + 0.04, end)))
    return out


def hit_kind(samples, at, rate=ANALYSIS_RATE):
    """A drum hit in words: "kick" (low), "hihat" (high and hissing) or
    "snare" (between), by how often the sound crosses zero in its first
    50 ms and how much of it is low."""
    a = int(at * rate)
    part = samples[a:a + int(0.05 * rate)]
    if len(part) < 32:
        return "snare"
    crossings = sum(1 for x, y in zip(part, part[1:]) if (x < 0) != (y < 0))
    hz = crossings / 2.0 / (len(part) / rate)
    k = 1 - math.exp(-2 * math.pi * 200 / rate)
    y = 0.0
    low = whole = 0.0
    for x in part:
        y += k * (x - y)
        low += y * y
        whole += x * x
    low_share = low / whole if whole > 0 else 0
    if hz < 350 or low_share > 0.6:
        return "kick"
    if hz > 3500:
        return "hihat"
    return "snare"


HIT_NOTES = {"kick": 36, "snare": 38, "hihat": 42}


def loudness_of(samples, a, b, rate=ANALYSIS_RATE):
    part = samples[int(a * rate):max(int(a * rate) + 1, int(b * rate))]
    return max((abs(x) for x in part), default=0.0)


def velocity_for(level, loudest):
    """How hard a note is struck, from how loud it is beside the loudest."""
    if loudest <= 0 or level <= 0:
        return 64
    db = _db(level / loudest)
    return max(30, min(127, int(round(120 + db * 2.0))))


# ----- words -----

def seconds_words(s):
    s = float(s)
    if s < 1:
        ms = int(round(s * 1000))
        return f"{ms} millisecond{'s' if ms != 1 else ''}"
    return f"{s:.2f} seconds".replace(".00 ", " ")


def time_words(s):
    """'5 milliseconds', '0.3 seconds'."""
    s = float(s)
    if s < 0.001:
        return "none"
    if s < 1:
        return f"{int(round(s * 1000))} milliseconds"
    return f"{s:g} seconds" if s != 1 else "1 second"


def note_words(pitch, flats=False):
    from . import notes
    return notes.note_name(pitch, flats)


def pad_default_name(k):
    from . import notes
    note = KIT_NOTES[k]
    if k < touchpads.PADS:
        return touchpads.GM_DRUM_WORDS.get(note) or notes.drum_name(note) or f"pad {k + 1}"
    return f"pad {k + 1}"


def keys_of_pad(k):
    """'the A key' for the pads the computer's keys play in Play notes."""
    from . import notes
    for key, note in notes.DRUM_KEYS.items():
        if note == KIT_NOTES[k]:
            return "the semicolon key" if key == "semicolon" else (
                "the apostrophe key" if key == "apostrophe" else f"the {key.upper()} key")
    return ""


# ----- the instrument -----

def is_sampler(inst):
    return isinstance(inst, dict) and inst.get("kind") == "plugin" and isinstance(inst.get("sampler"), dict)


def of(track):
    inst = (track or {}).get("instrument")
    return inst["sampler"] if is_sampler(inst) else None


def instrument(name, spec):
    return {"kind": "plugin", "plugin": SFIZZ, "plugin_name": SFIZZ, "name": name, "sampler": spec}


def keys_spec(file_rel, seconds, start=0.0, end=None, root=60, cents=0, found=False):
    end = seconds if end is None else end
    return {"mode": "keys", "file": file_rel, "seconds": round(float(seconds), 6),
            "start": round(float(start), 6), "end": round(float(end), 6), "root": int(root), "cents": int(cents),
            "found": bool(found), "loop": False, "loop_start": round(float(start), 6), "loop_end": round(float(end), 6),
            "attack": 0.005, "release": 0.3}


def kit_spec(slices=False):
    return {"mode": "kit", "slices": bool(slices), "release": 0.05, "pads": []}


def pad_of(spec, note):
    return next((p for p in spec.get("pads", []) if p.get("note") == note), None)


def pad_names(track):
    """{note: name} of a track's own kit (the drum sampler, slices), so
    the Notes list, the touch pads and Play notes say "my kick" or
    "slice 3" and not a drum of the General MIDI kit; None otherwise."""
    spec = of(track)
    if not spec or spec.get("mode") != "kit":
        return None
    return {int(p["note"]): str(p.get("name") or "") for p in spec.get("pads", []) if p.get("file")}


def sfz_text(spec):
    """The SFZ file for a sampler or a kit; None if a sound is missing.
    Sounds are named by their full paths (sfizz takes those)."""
    lines = ["// Made by Sona Studio's sampler (sonastudio/sampler.py).", "<control>", "<global>"]
    if spec.get("mode") == "kit":
        lines.append(f"ampeg_release={float(spec.get('release', 0.05)):.4f}")
        any_pad = False
        for p in spec.get("pads", []):
            path = file_path(p.get("file"))
            if path is None:
                continue
            any_pad = True
            start = max(0.0, float(p.get("start", 0)))
            end = float(p.get("end") or p.get("seconds") or 0)
            region = (f"<region> key={int(p['note'])} pitch_keycenter={int(p['note'])} "
                      f"loop_mode=one_shot offset={int(round(start * RATE))}")
            if end > start:
                region += f" end={max(int(round(start * RATE)) + 1, int(round(end * RATE)) - 1)}"
            lines.append(region)
            lines.append(f"sample={path}")
        return "\n".join(lines) + "\n" if any_pad else None
    path = file_path(spec.get("file"))
    if path is None:
        return None
    start = max(0.0, float(spec.get("start", 0)))
    end = float(spec.get("end") or spec.get("seconds") or 0)
    region = (f"<region> lokey=0 hikey=127 pitch_keycenter={int(spec.get('root', 60))} "
              f"tune={-int(spec.get('cents', 0))} offset={int(round(start * RATE))} "
              f"ampeg_attack={float(spec.get('attack', 0.005)):.4f} ampeg_release={float(spec.get('release', 0.3)):.4f}")
    if end > start:
        region += f" end={max(int(round(start * RATE)) + 1, int(round(end * RATE)) - 1)}"
    if spec.get("loop"):
        a, b = float(spec.get("loop_start", start)), float(spec.get("loop_end", end))
        if b - a >= 0.005:
            region += f" loop_mode=loop_continuous loop_start={int(round(a * RATE))} loop_end={int(round(b * RATE)) - 1}"
        else:
            region += " loop_mode=no_loop"
    else:
        region += " loop_mode=no_loop"
    lines.append(region)
    lines.append(f"sample={path}")
    return "\n".join(lines) + "\n"


def sfz_file(spec):
    """Writes the SFZ file (named by what is in it, so a change is a new
    file the engine notices) and returns its path; None if sounds are
    missing."""
    text = sfz_text(spec)
    if text is None:
        return None
    folder = cache_folder()
    path = os.path.join(folder, hashlib.sha1(text.encode()).hexdigest()[:16] + ".sfz")
    if not os.path.isfile(path):
        try:
            os.makedirs(folder, exist_ok=True)
            with open(path + ".part", "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(path + ".part", path)
        except OSError:
            return None
    return path


def engine_sound(inst):
    """What the engine plays for a sampler instrument (sounds.engine_sound);
    None if its sounds are missing (the track plays its own sound)."""
    path = sfz_file(inst["sampler"])
    if path is None:
        return None
    return {"kind": "plugin", "plugin": SFIZZ, "name": SFIZZ, "sfz": path}


def files_of(spec):
    if spec.get("mode") == "kit":
        return [p["file"] for p in spec.get("pads", []) if p.get("file")]
    return [spec["file"]] if spec.get("file") else []


def missing(song):
    """The tracks whose sampler sounds are not on this computer."""
    out = []
    for t in song.tracks:
        spec = of(t)
        if spec and any(file_path(f) is None for f in files_of(spec)):
            out.append(t)
    return out


def missing_words(song):
    gone = missing(song)
    if not gone:
        return None
    names = ", ".join(t["name"] for t in gone[:5]) + (", and more" if len(gone) > 5 else "")
    return (f"The sounds of {len(gone)} sampler instrument{'s are' if len(gone) != 1 else ' is'} missing from "
            f"Music, Sona Studio, Recordings: {names}. What is there still plays.")


def describe(spec, flats=False):
    """The instrument in one sentence."""
    if spec.get("mode") == "kit":
        pads = [p for p in spec.get("pads", []) if p.get("file")]
        if spec.get("slices"):
            return f"{len(pads)} slice{'s' if len(pads) != 1 else ''}, one on each pad."
        return f"A kit of your own sounds, {len(pads)} of 16 pads with a sound."
    words = (f"Plays across the keys. Root note {note_words(spec['root'], flats)}"
             + (", found in the sound" if spec.get("found") else ", chosen") + ". "
             + f"{seconds_words(float(spec['end']) - float(spec['start']))} of sound. ")
    words += "Loops while a key is held. " if spec.get("loop") else "Plays once. "
    return words + f"Attack {time_words(spec['attack'])}, release {time_words(spec['release'])}."


# ----- changes that can be undone -----

def _song_mod():
    from . import song
    return song


def give(song, track_index, name, spec, drums=False):
    """A track gets a sampler instrument: the track you are on if it can
    play it (a track of notes for the sampler, a drum track for a kit),
    else a new one. Returns (index, words)."""
    from . import sounds
    here = song.tracks[track_index] if 0 <= track_index < len(song.tracks) else None
    want = "drums" if drums else None
    fits = here is not None and (here["sound"] == "drums" if drums else sounds.family(here["sound"]) == "notes")
    inst = instrument(name, spec)
    if fits:
        old = here["name"]
        new = sounds.unique_name(song, name, here)
        song.change(f"sampler on {old}")
        here["instrument"] = inst
        here["name"] = new
        return track_index, (f"{old} is now {new}, from the sampler." if old != new else f"{new} is from the sampler.")
    song.change(f"new track {name}, from the sampler")
    track = song.new_track(want or "electric-piano")
    track["instrument"] = inst
    track["name"] = sounds.unique_name(song, name, track)
    return len(song.tracks) - 1, f"A new track, {track['name']}, from the sampler."


SETTINGS = ("root", "loop", "loop_start", "loop_end", "start", "end", "attack", "release")


def set_value(song, track_index, key, value, run=None):
    """Changes one setting of the sampler on a track. run: a list kept by
    the window while its Sampler window is open; the first change in it
    is one thing to undo, the rest join it. Returns words."""
    track = song.tracks[track_index]
    spec = of(track)
    if spec is None or spec.get("mode") != "keys":
        return f"{track['name']} is not from the sampler."
    new = copy.deepcopy(spec)
    length = float(spec["seconds"])
    if key == "root":
        new["root"] = max(0, min(127, int(value)))
        new["found"] = False
        new["cents"] = 0 if value != spec["root"] else spec.get("cents", 0)
    elif key == "loop":
        new["loop"] = bool(value)
    elif key in ("start", "end", "loop_start", "loop_end"):
        v = max(0.0, min(length, float(value)))
        new[key] = round(v, 4)
        if key == "start":
            new["start"] = min(new["start"], new["end"] - 0.01)
            new["loop_start"] = max(new["loop_start"], new["start"])
        elif key == "end":
            new["end"] = max(new["end"], new["start"] + 0.01)
            new["loop_end"] = min(new["loop_end"], new["end"])
        elif key == "loop_start":
            new["loop_start"] = max(new["start"], min(new["loop_start"], new["loop_end"] - 0.005))
        else:
            new["loop_end"] = min(new["end"], max(new["loop_end"], new["loop_start"] + 0.005))
    elif key in ("attack", "release"):
        new[key] = max(0.0, min(10.0, float(value)))
    else:
        return "That is not a setting of the sampler."
    if new == spec:
        return setting_words(spec, key)
    if run is None or not run:
        song.change(f"sampler settings of {track['name']}")
        if run is not None:
            run.append(True)
    else:
        song.changed = True
    track["instrument"] = dict(track["instrument"], sampler=new)
    return setting_words(new, key)


def setting_words(spec, key, flats=False):
    if key == "root":
        return (f"Root note {note_words(spec['root'], flats)}"
                + (", found in the sound" if spec.get("found") else "") + ".")
    if key == "loop":
        return "Loops while a key is held." if spec.get("loop") else "Plays once, no loop."
    names = {"start": "Starts at", "end": "Ends at", "loop_start": "Loop starts at", "loop_end": "Loop ends at",
             "attack": "Attack", "release": "Release"}
    if key in ("attack", "release"):
        return f"{names[key]} {time_words(spec[key])}."
    return f"{names[key]} {spec[key]:.3f} seconds."


def step(spec, key, direction, fine=False):
    """The next value of a setting, for Left and Right (Up and Down)."""
    if key == "root":
        return spec["root"] + direction * (1 if fine else 1)
    if key == "loop":
        return not spec.get("loop")
    if key in ("attack", "release"):
        choices = ATTACKS if key == "attack" else RELEASES
        now = float(spec[key])
        if direction > 0:
            return next((c for c in choices if c > now + 1e-9), choices[-1])
        return next((c for c in reversed(choices) if c < now - 1e-9), choices[0])
    amount = 0.001 if fine else 0.01
    return float(spec[key]) + direction * amount


def set_pad(song, track_index, k, file_rel, seconds, start=0.0, end=None, name=None):
    """Puts a sound on pad k (0 to 15) of a track's own kit."""
    track = song.tracks[track_index]
    spec = of(track)
    if spec is None or spec.get("mode") != "kit":
        return f"{track['name']} is not a kit of your own sounds."
    note = KIT_NOTES[k]
    new = copy.deepcopy(spec)
    new["pads"] = [p for p in new["pads"] if p.get("note") != note]
    pad = {"note": note, "name": name or pad_default_name(k), "file": file_rel, "seconds": round(float(seconds), 6),
           "start": round(float(start), 6), "end": round(float(seconds if end is None else end), 6)}
    new["pads"].append(pad)
    new["pads"].sort(key=lambda p: KIT_NOTES.index(p["note"]) if p["note"] in KIT_NOTES else 999)
    song.change(f"pad {k + 1} of {track['name']}")
    track["instrument"] = dict(track["instrument"], sampler=new)
    return f"Pad {k + 1}, {pad['name']}: {os.path.basename(str(file_rel))}."


def clear_pad(song, track_index, k):
    track = song.tracks[track_index]
    spec = of(track)
    note = KIT_NOTES[k]
    if spec is None or pad_of(spec, note) is None:
        return f"Pad {k + 1} has no sound."
    new = copy.deepcopy(spec)
    new["pads"] = [p for p in new["pads"] if p.get("note") != note]
    song.change(f"pad {k + 1} of {track['name']} emptied")
    track["instrument"] = dict(track["instrument"], sampler=new)
    return f"Pad {k + 1} is empty now."


def rename_pad(song, track_index, k, name):
    track = song.tracks[track_index]
    spec = of(track)
    pad = pad_of(spec or {}, KIT_NOTES[k])
    name = " ".join(str(name).split())[:40]
    if pad is None or not name:
        return None
    new = copy.deepcopy(spec)
    pad_of(new, KIT_NOTES[k])["name"] = name
    song.change(f"pad {k + 1} of {track['name']} renamed")
    track["instrument"] = dict(track["instrument"], sampler=new)
    return f"Pad {k + 1} is called {name}."


def pad_line(spec, k):
    """'Pad 1, kick, the A key: take 3.wav, 0.32 seconds' or '...: empty'."""
    note = KIT_NOTES[k]
    pad = pad_of(spec, note)
    keys = keys_of_pad(k)
    name = (pad or {}).get("name") or pad_default_name(k)
    head = f"Pad {k + 1}, {name}" + (f", {keys}" if keys else "")
    if pad is None:
        return head + ": empty"
    gone = "" if file_path(pad["file"]) else ", its sound is missing"
    return (f"{head}: {os.path.basename(str(pad['file']).replace(MINE, ''))}, "
            f"{seconds_words(float(pad['end']) - float(pad['start']))}{gone}")


# ----- the slicer -----

def clip_timing(song, item):
    """How a recorded clip's sound file lies in the song: (origin, the
    file's seconds of one beat or None, the clip's length in file
    seconds). origin: where in the file the clip's first beat is."""
    lp = item["loop"]
    beats = float(_song_mod().loop_beats(lp))
    if lp.get("stretch", True) and lp.get("file_bpm"):
        spb = 60.0 / float(lp["file_bpm"])
        origin = float(lp.get("start") or 0.0)
        return origin, spb, beats * spb
    from . import tempo as tempos
    tm = tempos.as_map(song.tempos)
    origin = float(lp.get("lead") or 0.0)
    cut = lp.get("cut")
    if isinstance(cut, dict) and "from_seconds" in cut:
        origin += float(cut["from_seconds"])
    seconds = tm.seconds_at(item["start"] + beats) - tm.seconds_at(item["start"])
    return origin, None, seconds


def slices_by_hits(points, origin, length):
    """[(start, end)] in file seconds, one for each sound found between
    origin and origin + length: the first begins at the origin."""
    inside = sorted(p for p in points if origin + 0.02 < p < origin + length - 0.02)
    starts = [origin] + inside
    starts = starts[:MAX_SLICES]
    ends = starts[1:] + [origin + length]
    return [(round(a, 5), round(b, 5)) for a, b in zip(starts, ends) if b - a > 0.01]


def slices_by_beats(origin, length, beat_seconds, beats_each):
    """[(start, end)]: equal parts, each so many beats long."""
    size = beat_seconds * beats_each
    if size <= 0.005:
        return []
    out = []
    a = origin
    while a < origin + length - 0.005 and len(out) < MAX_SLICES:
        b = min(origin + length, a + size)
        out.append((round(a, 5), round(b, 5)))
        a = b
    return out


def fewer(points, keep):
    """Every other point dropped, the weakest first, so that at most keep
    are left (points: [(seconds, strength)])."""
    pts = sorted(points, key=lambda p: -p[1])[:keep]
    return sorted(p[0] for p in pts)


def slice_to_kit(song, track_index, item, file_rel, file_seconds, cuts, name, origin=None):
    """The slices (cuts: [(start, end)] in seconds of file_rel, which is the
    clip's sound kept for the sampler) become a kit on a new drum track,
    and a part on it at the clip's place plays them in their first order.
    Returns (the new track's index, words)."""
    if not cuts:
        return None, "There are no slices."
    S = _song_mod()
    clip_origin, spb, _length = clip_timing(song, item)
    if origin is None:
        origin = clip_origin
    spec = kit_spec(slices=True)
    for k, (a, b) in enumerate(cuts[:MAX_SLICES]):
        spec["pads"].append({"note": KIT_NOTES[k], "name": f"slice {k + 1}", "file": file_rel,
                             "seconds": round(float(file_seconds), 6), "start": a, "end": b})
    from . import parts, tempo as tempos
    start = item["start"]
    tm = tempos.as_map(song.tempos)
    t0 = tm.seconds_at(start)

    def beat_of(sec):
        if spb:
            return (sec - origin) / spb
        return tm.beat_at(t0 + (sec - origin)) - start
    notes = []
    for k, (a, b) in enumerate(cuts[:MAX_SLICES]):
        on, off = beat_of(a), beat_of(b)
        notes.append({"pitch": KIT_NOTES[k], "beat": round(max(0.0, on), 4),
                      "length": round(max(parts.SHORTEST, off - on), 4), "velocity": 100})
    beats = float(S.loop_beats(item["loop"]))
    song.change(f"slice {item['loop']['name']}")
    track = song.new_track("drums")
    track["name"] = _unique(song, f"{name}, slices", track)
    track["instrument"] = instrument(track["name"], spec)
    part = parts.make(f"{name}, slices", "drums", notes, beats)
    track["items"].append({"start": start, "loop": part})
    index = len(song.tracks) - 1
    n = len(spec["pads"])
    return index, (f"{n} slice{'s' if n != 1 else ''} of {item['loop']['name']} on a new track, {track['name']}, "
                   f"one on each pad, with a part that plays them in order, {S.bars_words(start, start + beats)}. "
                   f"Change their order in the Notes list (F2). The clip itself still plays on its own track: "
                   f"mute that track (M) to hear only the slices.")


def _unique(song, name, but):
    names = {t["name"] for t in song.tracks if t is not but}
    if name not in names:
        return name
    n = 2
    while f"{name} {n}" in names:
        n += 1
    return f"{name} {n}"


# ----- sound to notes -----

def notes_from_melody(found, samples, at_seconds, beat_of):
    """aubio's notes as notes of a part: beats from the start."""
    loudest = max((abs(x) for x in samples), default=0.0)
    out = []
    for pitch, a, b in found:
        on, off = beat_of(a), beat_of(b)
        out.append({"pitch": max(0, min(127, pitch)), "beat": round(max(0.0, on), 4),
                    "length": round(max(0.05, off - on), 4),
                    "velocity": velocity_for(loudness_of(samples, a, min(b, a + 0.2)), loudest)})
    return out


def notes_from_hits(points, samples, beat_of):
    loudest = max((abs(x) for x in samples), default=0.0)
    out = []
    for t in points:
        kind = hit_kind(samples, t)
        out.append({"pitch": HIT_NOTES[kind], "beat": round(max(0.0, beat_of(t)), 4), "length": 0.25,
                    "velocity": velocity_for(loudness_of(samples, t, t + 0.05), loudest)})
    return out


def notes_words(notes, drums=False, flats=False):
    """'12 notes, from C 4 to G 4' or '9 hits: 4 kicks, 3 snares, 2 hi-hats'."""
    n = len(notes)
    if not n:
        return "No notes"
    if drums:
        counts = {}
        for x in notes:
            counts[x["pitch"]] = counts.get(x["pitch"], 0) + 1
        names = {36: ("kick", "kicks"), 38: ("snare", "snares"), 42: ("hi-hat", "hi-hats")}
        parts_ = [f"{c} {names[p][0] if c == 1 else names[p][1]}" for p, c in sorted(counts.items()) if p in names]
        return f"{n} hit{'s' if n != 1 else ''}: " + ", ".join(parts_)
    low = min(x["pitch"] for x in notes)
    high = max(x["pitch"] for x in notes)
    span = (f"all {note_words(low, flats)}" if low == high
            else f"from {note_words(low, flats)} to {note_words(high, flats)}")
    return f"{n} note{'s' if n != 1 else ''}, {span}"


def place_notes(song, track_index, start, notes, drums=False, tidy=False, name=None):
    """The notes found become a part at start (a beat): on the track you
    are on when it plays notes (a drum track for drums) and has room
    there, else on a new track. Returns (index, words)."""
    from . import parts, sounds
    S = _song_mod()
    if not notes:
        return None, ("No notes were heard in it. Hum or sing one note at a time, clearly, with a little "
                      "silence around it." if not drums else
                      "No hits were heard in it. Tap or beatbox clearly, with a little space between the hits.")
    m = song.meter
    first = m.bar_start_of(start)
    shift = start - first
    notes = [dict(n, beat=n["beat"] + shift) for n in notes]
    last = max(n["beat"] + n["length"] for n in notes)
    end = max(m.bars_from(first, 1), m.ceil_bar(first + last - 0.02))
    end = min(end, song.limit())
    beats = end - first
    if tidy:
        notes, _moved = parts.tidied(notes, beats)
    here = song.tracks[track_index] if 0 <= track_index < len(song.tracks) else None
    if drums:
        target = here if here is not None and here["sound"] == "drums" else None
        sound = "drums"
    else:
        target = here if here is not None and sounds.family(here["sound"]) == "notes" else None
        sound = target["sound"] if target else "electric-piano"
    part = parts.make(name or parts.next_name(song), sound, notes, beats)
    if target is not None and song.is_free(target, first, beats):
        song.change(f"sound to notes, {part['name']}")
        target["items"].append({"start": first, "loop": part})
        target["items"].sort(key=lambda i: i["start"])
        index = song.tracks.index(target)
    else:
        song.change(f"sound to notes, {part['name']}")
        track = song.new_track(sound)
        track["items"].append({"start": first, "loop": part})
        index = len(song.tracks) - 1
    flats = False
    try:
        from . import notes as nw
        flats = nw.uses_flats(song.root, song.mode)
    except Exception:
        pass
    said = notes_words(part["notes"], drums, flats)
    return index, (f"{said}, as {part['name']} on {song.tracks[index]['name']}, "
                   f"{S.bars_words(first, end)}" + (", the timing tidied to sixteenth notes" if tidy else "")
                   + ". Undo takes it away.")


def seconds_to_beats(song, start):
    """A function: seconds from start (a beat) -> beats from start."""
    from . import tempo as tempos
    tm = tempos.as_map(song.tempos)
    t0 = tm.seconds_at(start)
    return lambda sec: tm.beat_at(t0 + sec) - start


# ----- My instruments -----

def my_list():
    """[{"name", "folder", "spec", "drums"}] of My instruments."""
    base = my_folder()
    out = []
    if not base or not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base), key=str.lower):
        path = os.path.join(base, name, "instrument.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        spec = data.get("sampler") if isinstance(data, dict) else None
        if not isinstance(spec, dict) or spec.get("mode") not in ("keys", "kit"):
            continue
        out.append({"name": str(data.get("name") or name), "folder": name, "spec": spec,
                    "drums": spec.get("mode") == "kit"})
    return out


def mine_instrument(entry):
    """One of My instruments as a track's instrument: its sounds named
    where they are in My instruments (adopt() copies them into the song)."""
    spec = copy.deepcopy(entry["spec"])
    folder = entry["folder"]

    def mine(rel):
        return f"{MINE}{folder}/{os.path.basename(str(rel))}"
    if spec.get("mode") == "kit":
        for p in spec.get("pads", []):
            p["file"] = mine(p["file"])
    else:
        spec["file"] = mine(spec["file"])
    return instrument(entry["name"], spec)


def save_mine(spec, name, replace=False):
    """Keeps a sampler instrument in My instruments: its sounds are copied
    there with it. Returns words."""
    base = my_folder()
    if not base:
        return "My instruments could not be found."
    name = clean_name(name)
    folder = os.path.join(base, name)
    if os.path.exists(folder) and not replace:
        return None         # the window asks first
    new = copy.deepcopy(spec)
    try:
        os.makedirs(folder, exist_ok=True)
        copied = {}

        def bring(rel):
            if rel in copied:
                return copied[rel]
            src = file_path(rel)
            if src is None:
                raise SamplerError(f"The sound {os.path.basename(str(rel))} is missing.")
            fname = os.path.basename(src)
            dst = os.path.join(folder, fname)
            if os.path.realpath(src) != os.path.realpath(dst):
                shutil.copyfile(src, dst)
            copied[rel] = fname
            return fname
        if new.get("mode") == "kit":
            for p in new.get("pads", []):
                p["file"] = bring(p["file"])
        else:
            new["file"] = bring(new["file"])
        with open(os.path.join(folder, "instrument.json.part"), "w", encoding="utf-8") as f:
            json.dump({"format": "sona-studio-instrument", "version": 1, "name": name, "sampler": new}, f, indent=1)
        os.replace(os.path.join(folder, "instrument.json.part"), os.path.join(folder, "instrument.json"))
    except (OSError, SamplerError) as e:
        return f"{name} could not be kept in My instruments: {getattr(e, 'strerror', None) or e}."
    return (f"Kept {name} in My instruments, in Music, Sona Studio, My instruments. It is in the Library under "
            f"Instruments, and in the Sounds window (O), for any song.")


def adopt(song, inst, song_folder_rel):
    """A sampler instrument given to a track: sounds of My instruments are
    copied into the song's own folder (song_folder_rel, in Recordings),
    so the song keeps its sounds. Returns the instrument to keep."""
    if not is_sampler(inst):
        return inst
    spec = copy.deepcopy(inst["sampler"])
    rec = recordings_folder()
    if not rec:
        return inst
    target = os.path.join(rec, song_folder_rel, FOLDER)
    done = {}

    def bring(rel):
        if not str(rel).startswith(MINE):
            return rel
        if rel in done:
            return done[rel]
        src = file_path(rel)
        if src is None:
            return rel
        os.makedirs(target, exist_ok=True)
        fname = unique_file(target, os.path.splitext(os.path.basename(src))[0])
        shutil.copyfile(src, os.path.join(target, fname))
        done[rel] = f"{song_folder_rel}/{FOLDER}/{fname}"
        return done[rel]
    try:
        if spec.get("mode") == "kit":
            for p in spec.get("pads", []):
                p["file"] = bring(p["file"])
        else:
            spec["file"] = bring(spec.get("file"))
    except OSError:
        return inst
    return dict(inst, sampler=spec)


def name_from_file(path):
    base = os.path.splitext(os.path.basename(str(path)))[0]
    return re.sub(r"\s+", " ", base).strip() or "Sound"


# ----- high-level helpers (used by ui_sampler.py and tests) -----

def make_keys_from_file(src, sampler_folder, song_folder_rel, name, start=None, seconds=None):
    """Copies a sound (or part of it) into sampler_folder, trims leading and
    trailing silence, finds its root note if steady, and returns a keys_spec."""
    fname, length = keep_sound(src, sampler_folder, name, start=start, seconds=seconds)
    out_path = os.path.join(sampler_folder, fname)
    file_rel = f"{song_folder_rel}/{FOLDER}/{fname}"
    samples = mono(out_path)
    edges = sound_edges(samples)
    s0, s1 = edges if edges else (0.0, length)
    found = None
    try:
        found = find_root(out_path, s0, s1)
    except SamplerError:
        found = None
    if found:
        root, cents, sure = found
        return keys_spec(file_rel, length, start=s0, end=s1, root=root, cents=cents, found=sure)
    return keys_spec(file_rel, length, start=s0, end=s1, root=60, cents=0, found=False)


def slice_clip(song, track_index, item, src, sampler_folder, song_folder_rel, mode="hits", threshold=0.3,
               beats_each=0.5):
    """Extracts an audio clip into sampler_folder, slices it by hits or equal
    beats, and creates a drum kit track + part via slice_to_kit."""
    origin, spb, length = clip_timing(song, item)
    name = clean_name(item["loop"].get("name") or "Clip")
    fname, file_seconds = keep_sound(src, sampler_folder, name, start=origin, seconds=length)
    out_path = os.path.join(sampler_folder, fname)
    file_rel = f"{song_folder_rel}/{FOLDER}/{fname}"
    if mode == "beats":
        from . import tempo as tempos
        beat_sec = spb or (60.0 / tempos.as_map(song.tempos).bpm_at(item["start"]))
        cuts = slices_by_beats(0.0, file_seconds, beat_sec, beats_each)
    else:
        pts = onsets(out_path, threshold=threshold)
        cuts = slices_by_hits(pts, 0.0, file_seconds)
    return slice_to_kit(song, track_index, item, file_rel, file_seconds, cuts, name, origin=0.0)


def analyze_to_notes(src, song, start, drums=False, spb=None, origin=0.0, length=None, threshold=0.3):
    """Turns a sound file (or a segment [origin, origin+length] of it) into
    a list of notes (melody or drum hits) aligned to song beats from start."""
    import tempfile
    tmp = None
    path = src
    try:
        if origin or length is not None:
            fd, tmp = tempfile.mkstemp(prefix="sona-s2n-", suffix=".wav")
            os.close(fd)
            args = [tool("ffmpeg"), "-nostdin", "-v", "error", "-y"]
            if origin:
                args += ["-ss", f"{max(0.0, float(origin)):.6f}"]
            args += ["-i", src]
            args += ["-t", f"{float(length):.6f}"] if length else ["-t", str(MAX_SECONDS)]
            args += ["-ac", "1", "-ar", str(ANALYSIS_RATE), "-c:a", "pcm_s16le", tmp]
            _run(args)
            path = tmp
        samples = mono(path)
        beat_of = (lambda sec: sec / spb) if spb else seconds_to_beats(song, start)
        if drums:
            pts = onsets(path, threshold=threshold)
            return notes_from_hits(pts, samples, beat_of)
        raw = melody(path)
        trimmed = ends_in_silence(raw, samples)
        return notes_from_melody(trimmed, samples, 0.0, beat_of)
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
