"""The loop library: about 8,000 recorded loops, and the person's own loops.

The recorded loops come from the Freesound Loop Dataset (FSL10K, Zenodo
record 3967852, made by the Music Technology Group in Barcelona from loops
people shared on Freesound). Sona keeps no copy of its own: "Get the loop
library" downloads the dataset once, on the person's own computer, from
Zenodo, keeps only the loops anyone may use in a song (CC0, and CC BY,
which asks for credit), turns them into FLAC files (lossless, about half
the size) and writes an index. The download itself is removed afterwards.

    library_dir()/index.json        what every loop is: name, creator,
                                    licence, tempo, key, length, style,
                                    kind of instrument, loudness
    library_dir()/NUMBER.flac       the sounds (NUMBER is the Freesound id)

Loops that are not free to use in songs (CC BY-NC, Sampling+) are left
out entirely: never unpacked, never listed.

The person's own loops are any .wav, .flac, .ogg or .mp3 in Music, Sona
Studio, My loops. A tempo in the file name ("120bpm", "120 BPM") makes it
follow the song's tempo; without one it plays once, as it is.

No window here, so the tests try everything. The window runs Job on a
thread and shows what it says.

    python3 -m sonastudio.library build FSL10K.zip annotations.zip FOLDER
    python3 -m sonastudio.library download FOLDER
"""

import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile

FORMAT = "sona-studio-loop-library"
VERSION = 1

RECORD = "https://zenodo.org/records/3967852"
# What is downloaded: name, address, size in bytes, md5 (as Zenodo gives it).
SOURCE = [
    {"name": "FSL10K.zip", "url": RECORD + "/files/FSL10K.zip?download=1",
     "size": 8841802341, "md5": "c260a1203a82c1dda80ec1de75e5e23f"},
    {"name": "annotations.zip", "url": RECORD + "/files/annotations.zip?download=1",
     "size": 1564890, "md5": "3920ee437802cf047a990b2968fa066c"},
]
# What the finished library takes, measured on the real dataset (8,050
# loops as FLAC). Used to say how much room is needed before starting.
LIBRARY_BYTES = 4_300_000_000
MARGIN_BYTES = 300_000_000

LICENSES = {
    "http://creativecommons.org/publicdomain/zero/1.0/": "CC0",
    "http://creativecommons.org/licenses/by/3.0/": "CC BY 3.0",
}
LICENSE_URLS = {
    "CC0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC BY 3.0": "https://creativecommons.org/licenses/by/3.0/",
}

CATEGORIES = ["Drums", "Bass", "Keys", "Guitar", "Synths", "Pads", "Vocals", "Other"]
# The track a recorded loop goes on, by its kind of instrument.
AUDIO_SOUNDS = {
    "audio-drums": {"name": "Recorded drums", "category": "Drums"},
    "audio-bass": {"name": "Recorded bass", "category": "Bass"},
    "audio-keys": {"name": "Recorded keys", "category": "Keys"},
    "audio-guitar": {"name": "Recorded guitar", "category": "Guitar"},
    "audio-synths": {"name": "Recorded synths", "category": "Synths"},
    "audio-pads": {"name": "Recorded pads", "category": "Pads"},
    "audio-vocals": {"name": "Recorded vocals", "category": "Vocals"},
    "audio-other": {"name": "Recorded sounds", "category": "Other"},
    "audio-mine": {"name": "My loops", "category": "My loops"},
}
SOUND_OF_CATEGORY = {v["category"]: k for k, v in AUDIO_SOUNDS.items()}

STYLES = ["Electronic", "House and techno", "Bass music", "Dance", "Hip hop", "Cinematic", "Live sounds", "World"]
_GENRES = {"electronic": "Electronic", "house / techno": "House and techno", "bass music": "Bass music",
           "other dance music": "Dance", "hip hop": "Hip hop", "cinematic": "Cinematic",
           "live sounds": "Live sounds", "global": "World"}
_STYLE_TAGS = [
    ("Bass music", {"dubstep", "dub-step", "wobble", "dnb", "jungle", "drumandbass", "drum-and-bass", "grime",
                    "brostep", "neurofunk"}),
    ("House and techno", {"house", "techno", "trance", "minimal", "acid", "deep-house", "tech-house"}),
    ("Hip hop", {"hiphop", "hip-hop", "rap", "trap", "boom-bap", "boombap", "lofi", "lo-fi"}),
    ("Dance", {"dance", "edm", "disco", "club", "rave", "dancehall", "garage"}),
    ("Cinematic", {"cinematic", "film", "movie", "soundtrack", "trailer", "score"}),
    ("World", {"ethnic", "world", "african", "latin", "indian", "arabic", "global", "reggae", "tabla",
               "djembe", "samba", "bossa"}),
    ("Live sounds", {"acoustic", "live", "rock", "blues", "funk", "jazz", "metal", "punk", "folk"}),
    ("Electronic", {"electronic", "electro", "synth", "glitch", "idm", "electronica", "chiptune", "8bit"}),
]

NOTE_NAMES = {"c": 0, "c#": 1, "db": 1, "d": 2, "d#": 3, "eb": 3, "e": 4, "f": 5, "f#": 6, "gb": 6,
              "g": 7, "g#": 8, "ab": 8, "a": 9, "a#": 10, "bb": 10, "b": 11}
MAX_SHIFT = 6       # semitones; never more, the nearer way round
TARGET_LUFS = -20.0  # each loop is turned up or down to about this loudness
AUDIO_EXTENSIONS = (".wav", ".flac", ".ogg", ".mp3")


class Cancelled(Exception):
    pass


class LibraryError(Exception):
    """Something went wrong; the words are for the person."""


# ----- folders -----

def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")


def library_dir():
    return os.environ.get("SONA_STUDIO_LIBRARY") or os.path.join(data_home(), "sona-studio", "loops")


def download_dir():
    return os.environ.get("SONA_STUDIO_LIBRARY_DOWNLOAD") or os.path.join(data_home(), "sona-studio", "download")


def source():
    """What to download. SONA_STUDIO_LIBRARY_SOURCE may name a JSON file
    with a list like SOURCE (the tests use a small made-up dataset)."""
    path = os.environ.get("SONA_STUDIO_LIBRARY_SOURCE")
    if path:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return SOURCE


def gigabytes(n):
    return f"{n / 1e9:.1f} GB"


# ----- what a loop is called, what it is -----

_EXT = re.compile(r"\.(wav|wave|aif|aiff|flac|mp3|ogg|m4a)\b", re.I)
_BPM_WORDS = re.compile(r"\(?\s*-?\s*\b(?:p|c)?(\d{2,3}(?:[.,]\d+)?)\s*-?\s*bpms?\b\s*\)?|\bbpms?\s*[-_ ]?\s*(\d{2,3})\b", re.I)


def clean_name(name, bpm=None):
    """'Synth Loop 26_2 - (90 BPM)' -> 'Synth Loop 26 2'. File endings and
    tempo words go (the tempo is said on its own); underscores become
    spaces."""
    text = "".join(ch if ch.isprintable() else " " for ch in (name or ""))
    text = re.sub(r"[_]+", " ", text)
    text = _EXT.sub(" ", text)
    text = _BPM_WORDS.sub(" ", text)
    text = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", text)   # camelCase
    text = re.sub(r"\(\s*\)|\[\s*\]", " ", text)
    text = re.sub(r"\s*-\s*(?=-|$)", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -.,;:#")
    if bpm and re.fullmatch(r"\d+", text.split(" ")[0] if text else "") and text.split(" ")[0] == str(int(bpm)):
        text = text.split(" ", 1)[1] if " " in text else ""
    text = re.sub(r"\s+", " ", text).strip(" -.,;:#")
    if not re.search(r"[A-Za-z]", text):
        return ""
    return text[0].upper() + text[1:]


def _tokens(text):
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text or "")
    text = text.lower()
    for phrase in ("drum and bass", "drum n bass", "drum & bass", "drum'n'bass", "drumnbass", "drum-and-bass",
                   "drum-n-bass", "bass music", "bass-music"):
        text = text.replace(phrase, " dnb ")
    text = text.replace("bass drum", " kick ").replace("bass-drum", " kick ").replace("bassdrum", " kick ")
    return [t for t in re.split(r"[^a-z0-9#]+", text) if t]


# Words that say what instrument a loop is. First match wins, in this order.
_KIND_WORDS = [
    ("Vocals", {"vocal", "vocals", "vox", "voice", "voices", "singing", "sing", "sung", "choir", "rap", "rapping",
                "acapella", "acappella", "spoken", "chant", "chants", "beatbox", "humming", "lyrics"},
     ("vocal",)),
    ("Bass", {"bass", "basses", "bassline", "basslines", "subbass", "sub", "303", "wobble", "wobbles", "wub",
              "reese", "pbass"}, ("bassline",)),
    ("Guitar", {"guitar", "guitars", "gtr", "riff", "riffs", "strum", "strumming", "banjo", "ukulele", "uke",
                "mandolin", "sitar", "strat", "telecaster"}, ("guitar",)),
    ("Keys", {"piano", "pianos", "keys", "rhodes", "epiano", "organ", "organs", "keyboard", "wurlitzer", "wurli",
              "clavinet", "clav", "harpsichord", "celesta", "marimba", "vibraphone", "xylophone"}, ("piano",)),
    ("Drums", {"drum", "drums", "beat", "beats", "percussion", "perc", "percs", "percussive", "kick", "kicks",
               "snare", "snares", "hihat", "hihats", "hat", "hats", "cymbal", "cymbals", "crash", "crashes",
               "ride", "clap", "claps", "tom", "toms", "breakbeat", "breakbeats", "break", "breaks", "amen",
               "shaker", "shakers", "tambourine", "conga", "congas", "bongo", "bongos", "djembe", "tabla", "cajon",
               "fill", "fills", "cowbell", "rimshot", "groove", "grooves", "drumbeat", "drumloop", "drumloops",
               "toploop", "tops"}, ("drum", "perc", "snare", "hihat", "kick", "breakbeat")),
    ("Pads", {"pad", "pads", "drone", "drones", "ambient", "ambience", "atmosphere", "atmospheric", "atmos",
              "texture", "textures", "soundscape", "strings", "string", "swell", "swells"}, ("drone", "atmospher")),
    ("Synths", {"synth", "synths", "synthesizer", "synthesiser", "arp", "arps", "arpeggio", "arpeggios",
                "arpeggiator", "lead", "leads", "pluck", "plucks", "sequence", "seq", "chiptune", "chip", "8bit",
                "nes", "saw", "saws", "sawtooth", "juno", "moog", "stab", "stabs", "chord", "chords", "melody",
                "melodic", "hoover", "supersaw", "trance"}, ("synth", "arpeg")),
]


def _kind_of(tokens):
    for category, words, stems in _KIND_WORDS:
        for t in tokens:
            if t in words or any(t.startswith(s) for s in stems):
                return category
    return None


def classify(name, tags=(), instruments=None):
    """The kind of instrument: from the name first (what its maker called
    it), then what the experts heard, then its tags; else Other."""
    found = _kind_of(_tokens(name))
    if found:
        return found
    if instruments:
        on = {k for k, v in instruments.items() if v}
        if "vocal" in on:
            return "Vocals"
        if on == {"percussion"}:
            return "Drums"
        if "bass" in on and not on & {"chords", "melody"}:
            return "Bass"
        if "chords" in on or "melody" in on:
            tag_kind = _kind_of([t for tag in tags for t in _tokens(tag)])
            return tag_kind if tag_kind in ("Keys", "Guitar", "Synths", "Pads") else "Synths"
        if on == {"fx"}:
            return "Other"
    found = _kind_of([t for tag in tags for t in _tokens(tag)])
    return found or "Other"


def styles_of(sid, expert_genres, parent_genres, tags):
    """Styles in plain words: the experts', else the dataset's, else from tags."""
    for source_genres in (expert_genres, parent_genres.get(sid)):
        if source_genres:
            out = []
            for g in source_genres:
                if _GENRES.get(g) and _GENRES[g] not in out:
                    out.append(_GENRES[g])
            if out:
                return out
    words = {t.lower() for t in tags}
    return [style for style, tagset in _STYLE_TAGS if words & tagset][:3]


def parse_key(text):
    """'G major', 'a# minor', 'F#m' -> (root, mode); None if not a key."""
    if not text:
        return None
    m = re.fullmatch(r"\s*([a-gA-G])\s*([#b]?)\s*(major|minor|maj|min|m)?\s*", str(text))
    if not m:
        return None
    root = NOTE_NAMES.get((m.group(1) + m.group(2)).lower())
    if root is None:
        return None
    mode = "minor" if (m.group(3) or "").lower() in ("minor", "min", "m") else "major"
    return root, mode


def _most_common(values):
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return max(counts, key=lambda v: (counts[v], -values.index(v))) if counts else None


def choose_tempo(expert, metadata_bpm, analysis_tempo):
    """(bpm, where it came from): the experts' (if they found a steady
    tempo), else the one its maker gave, else the analysis."""
    heard = []
    for a in expert:
        if a.get("defined_tempo") is False or a.get("discard"):
            continue
        try:
            bpm = float(str(a.get("bpm", "")).replace(",", "."))
        except ValueError:
            continue
        if 30 <= bpm <= 300:
            heard.append(round(bpm, 2))
    if heard:
        return _most_common(heard), "expert"
    for bpm, where in ((metadata_bpm, "creator"), (analysis_tempo, "analysis")):
        try:
            bpm = float(bpm)
        except (TypeError, ValueError):
            continue
        if 30 <= bpm <= 300:
            return bpm, where
    return None, None


def choose_key(expert, tonality, confidence):
    """(key or None, where it came from, sure). Experts first: if most of
    them heard no key, there is none. Else the analysis, sure only when
    it was fairly confident."""
    keys = []
    for a in expert:
        k, mode = str(a.get("key", "")).lower(), str(a.get("mode", "")).lower()
        if k in ("", "unknown") or a.get("discard"):
            continue
        if k == "none":
            keys.append(None)
            continue
        root = NOTE_NAMES.get(k)
        if root is not None:
            keys.append((root, "minor" if mode == "min" else "major" if mode == "maj" else None))
    if keys:
        best = _most_common(keys)
        if best is None:
            return None, "expert", True
        root, mode = best
        return {"root": root, "mode": mode or "major"}, "expert", True
    parsed = parse_key(tonality)
    if parsed:
        sure = (confidence or 0) >= 0.6
        return {"root": parsed[0], "mode": parsed[1]}, "analysis", sure
    return None, None, False


def beats_and_fit(seconds, bpm):
    """How many whole beats the loop lasts, the tempo that fits the file
    exactly, and whether it is cut cleanly on a beat."""
    if not bpm or not seconds:
        return None, None, False
    exact = seconds * bpm / 60.0
    beats = max(1, round(exact))
    clean = abs(exact - beats) <= max(0.15, 0.01 * beats)
    file_bpm = beats * 60.0 / seconds if clean else bpm
    return beats, round(file_bpm, 4), clean


KEY_NAMES = {
    "major": ["C", "D flat", "D", "E flat", "E", "F", "F sharp", "G", "A flat", "A", "B flat", "B"],
    "minor": ["C", "C sharp", "D", "E flat", "E", "F", "F sharp", "G", "G sharp", "A", "B flat", "B"],
}


def key_words(key):
    if not key:
        return "no key"
    return f"{KEY_NAMES[key.get('mode') or 'major'][key['root'] % 12]} {key.get('mode') or 'major'}"


def shift_to(key, root, mode):
    """Semitones (-5 to +6) that take a loop in "key" to the song's key.
    A minor loop in a major song goes to the song's relative minor, so the
    notes it uses stay the same family."""
    if not key:
        return 0
    loop_home = (key["root"] + (3 if key.get("mode") == "minor" else 0)) % 12
    song_home = (root + (3 if mode == "minor" else 0)) % 12
    s = (song_home - loop_home) % 12
    if s > MAX_SHIFT:
        s -= 12
    return s


def follows_key(loop):
    """Is this loop moved to the song's key? Only tonal loops whose key is
    known well enough; never drums."""
    return bool(loop.get("key")) and loop.get("key_sure", False) and loop.get("category") != "Drums"


def gain_for(loop):
    lufs = loop.get("lufs")
    if isinstance(lufs, (int, float)) and lufs > -70:
        return max(-20.0, min(15.0, TARGET_LUFS - lufs))
    return float(loop.get("gain_db", 0.0))


def length_words(beats):
    beats = int(round(beats))
    if beats % 4 == 0:
        bars = beats // 4
        return f"{bars} bar{'s' if bars != 1 else ''}"
    return f"{beats} beat{'s' if beats != 1 else ''}"


def describe(loop, long=True):
    """What the screen reader says for a recorded loop in the list:
    'Funky guitar riff, Guitar, 96 beats a minute, A minor, 2 bars'."""
    parts = [loop["name"]]
    if long:
        parts.append(loop.get("category", ""))
    if loop.get("stretch", True) and loop.get("bpm"):
        parts.append(f"{loop['bpm']:g} beats a minute")
    elif loop.get("seconds"):
        parts.append(f"{loop['seconds']:.1f} seconds, plays as it is")
    if loop.get("source") == "library":
        parts.append(key_words(loop.get("key")) + ("" if loop.get("key_sure") or not loop.get("key") else ", maybe"))
    if loop.get("stretch", True) and loop.get("beats"):
        parts.append(length_words(loop["beats"]))
    return ", ".join(p for p in parts if p)


def details(loop):
    """Everything about one loop, for the I key."""
    words = [describe(loop) + "."]
    if loop.get("source") == "library":
        words.append(f"By {loop.get('creator', 'unknown')}, licence {loop.get('license')}.")
        if loop.get("styles"):
            words.append("Style: " + ", ".join(loop["styles"]) + ".")
        where = {"expert": "heard by experts", "creator": "given by its maker", "analysis": "worked out"}
        words.append(f"Tempo {where.get(loop.get('bpm_from'), 'unknown')}.")
        if loop.get("key"):
            kw = {"expert": "heard by experts", "analysis": "worked out"}.get(loop.get("key_from"), "")
            words.append(f"Key {kw}{'' if loop.get('key_sure') else ', not sure, so it is not moved'}.")
        if not loop.get("clean_cut", True):
            words.append("It is not cut exactly on a beat, so it may not loop smoothly.")
        if timing_words(loop):
            words.append(timing_words(loop))
        words.append(f"Freesound: {loop.get('url')}.")
    else:
        words.append(f"Your own loop: {loop.get('file')}.")
    return " ".join(words)


# ----- downloading -----

def free_bytes(folder):
    while folder and not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    try:
        return shutil.disk_usage(folder or "/").free
    except OSError:
        return 0


def space_needed(files=None, folder=None):
    """(bytes still needed at the peak, bytes kept at the end): what is
    left to download, plus the finished library, plus a little room."""
    files = files or source()
    folder = folder or download_dir()
    left = 0
    for f in files:
        have = 0
        for suffix in ("", ".part"):
            p = os.path.join(folder, f["name"] + suffix)
            if os.path.exists(p):
                have = max(have, os.path.getsize(p))
        left += max(0, f["size"] - have)
    keep = LIBRARY_BYTES if files is SOURCE or files == SOURCE else sum(f["size"] for f in files)
    return left + keep + MARGIN_BYTES, keep


def md5_of(path, cancel=None, progress=None, kind="md5"):
    """The file's check, as a download names it: "md5", "sha256", or
    "git" (git's own: sha1 of "blob SIZE", a zero byte, then the file)."""
    size = os.path.getsize(path)
    h = hashlib.sha1(b"blob %d\0" % size) if kind == "git" else hashlib.new(kind)
    done = 0
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            block = f.read(4 << 20)
            if not block:
                break
            h.update(block)
            done += len(block)
            if progress:
                progress(done, size)
    return h.hexdigest()


def download(url, path, size, md5, progress=None, cancel=None, attempts=8, wait=2.0, timeout=60, check="md5"):
    """Downloads url to path, going on from path + '.part' if an earlier
    download was stopped (an HTTP range request), checks it (md5 is the
    check's value; check says which kind, see md5_of), and renames it
    into place. progress(bytes so far, size) now and then.
    Raises Cancelled, or LibraryError in plain words."""
    part = path + ".part"
    if os.path.exists(path) and os.path.getsize(path) == size:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have > size:
        os.remove(part)
        have = 0
    failures = 0
    while have < size:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        request = urllib.request.Request(url, headers={"User-Agent": "Sona Studio", "Range": f"bytes={have}-"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = response.status
                if status == 200 and have:
                    # The server would not go on from the middle: start again.
                    have = 0
                elif status == 206:
                    got = response.headers.get("Content-Range", "")
                    m = re.match(r"bytes (\d+)-", got)
                    if not m or int(m.group(1)) != have:
                        raise LibraryError("The download server sent the wrong part of the file.")
                elif status != 200:
                    raise urllib.error.HTTPError(url, status, "unexpected answer", response.headers, None)
                with open(part, "r+b" if have else "wb") as f:
                    f.seek(have)
                    f.truncate()
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise Cancelled()
                        block = response.read(1 << 18)
                        if not block:
                            break
                        f.write(block)
                        have += len(block)
                        failures = 0
                        if progress:
                            progress(have, size)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code == 416 and have >= size:
                break
            failures += 1
            if failures >= attempts:
                why = getattr(e, "reason", None) or getattr(e, "code", None) or e
                raise LibraryError(f"The download stopped and could not go on ({why}). "
                                   "What came so far is kept: try again later and it goes on from there.") from e
            for _ in range(int(wait * failures * 10)):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                time.sleep(0.1)
            have = os.path.getsize(part) if os.path.exists(part) else 0
    if have != size:
        raise LibraryError("The download is not the size it should be.")
    if md5:
        got = md5_of(part, cancel, kind=check)
        if got != md5:
            os.remove(part)
            raise LibraryError("The download was damaged on the way (its check did not match), so it was "
                               "removed. Try again.")
    os.replace(part, path)
    return path


# ----- making the library -----

def _wav_seconds(path):
    """The length of a WAV file, from its header."""
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            return None
        rate = block = None
        while True:
            chunk = f.read(8)
            if len(chunk) < 8:
                return None
            cid, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
            if cid == b"fmt ":
                fmt = f.read(size + (size & 1))
                _tag, channels, rate, _bps, block, _bits = struct.unpack("<HHIIHH", fmt[:16])
            elif cid == b"data":
                if not rate or not block:
                    return None
                left = os.path.getsize(path) - f.tell()
                return min(size, left) / block / rate
            else:
                f.seek(size + (size & 1), 1)


_LUFS = re.compile(r"I:\s+(-?[\d.]+|-inf)\s+LUFS")


def convert(src, dest, ffmpeg="ffmpeg"):
    """src (any sound file) -> dest (FLAC, same sample rate and bits), and
    its loudness in LUFS (None if it could not be measured)."""
    tmp = dest + ".part"
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "info", "-y", "-i", src,
           "-map", "0:a:0", "-c:a", "flac", "-compression_level", "8", "-f", "flac", tmp,
           "-map", "0:a:0", "-af", "ebur128=framelog=quiet", "-f", "null", "-"]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       text=True, errors="replace")
    if r.returncode != 0 or not os.path.exists(tmp):
        if os.path.exists(tmp):
            os.remove(tmp)
        raise LibraryError(f"ffmpeg could not convert {os.path.basename(src)}: {r.stderr.strip()[-300:]}")
    os.replace(tmp, dest)
    found = _LUFS.findall(r.stderr)
    if not found or found[-1] == "-inf":
        return None
    return float(found[-1])


def measure(path, ffmpeg="ffmpeg"):
    """(seconds, LUFS) of any sound file, through ffmpeg."""
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "info", "-i", path,
           "-map", "0:a:0", "-af", "ebur128=framelog=quiet", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           text=True, errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None, None
    seconds = None
    for m in re.finditer(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr):
        seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    if seconds is None:
        m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
        if m:
            seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    found = _LUFS.findall(r.stderr)
    lufs = float(found[-1]) if found and found[-1] != "-inf" else None
    return seconds, lufs


def _read_expert(annotations_zip):
    expert = {}
    if not annotations_zip or not os.path.exists(annotations_zip):
        return expert
    with zipfile.ZipFile(annotations_zip) as z:
        for info in z.infolist():
            m = re.search(r"sound-(\d+)\.json$", info.filename)
            if not m:
                continue
            try:
                expert.setdefault(m.group(1), []).append(json.loads(z.read(info)))
            except ValueError:
                continue
    return expert


def plan(dataset_zip, annotations_zip=None):
    """What the dataset holds that may be used: [(entry without sound
    measurements, the zip member)], and counts of what was left out."""
    expert = _read_expert(annotations_zip)
    with zipfile.ZipFile(dataset_zip) as z:
        names = {i.filename for i in z.infolist()}
        meta_name = next((n for n in names if n.endswith("metadata.json") and n.count("/") <= 1), None)
        if meta_name is None:
            raise LibraryError("The download is not the loop dataset: it has no metadata.")
        metadata = json.loads(z.read(meta_name))
        prefix = meta_name[:-len("metadata.json")]
        try:
            parent = json.loads(z.read(prefix + "parent_genres.json"))
        except KeyError:
            parent = {}
        audio = {}
        analysis = {}
        for n in names:
            m = re.match(re.escape(prefix) + r"audio/wav/(\d+)_[^/]*\.wav$", n)
            if m:
                audio[m.group(1)] = n
            m = re.match(re.escape(prefix) + r"ac_analysis/(\d+)_[^/]*\.json$", n)
            if m:
                analysis[m.group(1)] = n
        out, left_out = [], {"licence": 0, "no sound": 0}
        for sid, meta in metadata.items():
            licence = LICENSES.get(meta.get("license", "").replace("https://", "http://").rstrip("/") + "/")
            if licence is None:
                left_out["licence"] += 1
                continue
            if sid not in audio:
                left_out["no sound"] += 1
                continue
            ac = {}
            if sid in analysis:
                try:
                    ac = json.loads(z.read(analysis[sid]))
                except ValueError:
                    ac = {}
            ex = expert.get(sid, [])
            bpm, bpm_from = choose_tempo(ex, (meta.get("annotations") or {}).get("bpm"), ac.get("tempo"))
            key, key_from, key_sure = choose_key(ex, ac.get("tonality"), ac.get("tonality_confidence"))
            instruments = {}
            for a in ex:
                for k, v in (a.get("instrumentation") or {}).items():
                    instruments[k] = instruments.get(k, False) or bool(v)
            tags = [str(t) for t in meta.get("tags", [])]
            name = clean_name(meta.get("name", ""), bpm)
            category = classify(meta.get("name", ""), tags, instruments or None)
            if not name:
                name = f"{category} loop {sid}"
            genres = [g for a in ex for g in a.get("genres", [])]
            entry = {
                "id": f"fsl-{sid}", "fs_id": int(sid), "name": name,
                "creator": meta.get("username", ""), "license": licence,
                "url": f"https://freesound.org/s/{sid}/",
                "bpm": round(bpm, 2) if bpm else None, "bpm_from": bpm_from,
                "key": key, "key_from": key_from, "key_sure": key_sure,
                "category": category, "styles": styles_of(sid, genres, parent, tags),
                "tags": sorted({t.lower() for t in tags})[:20],
                "pack": meta.get("pack_name") or "",
                "downloads": int(meta.get("num_downloads") or 0),
                "rating": round(float(meta.get("avg_rating") or 0), 2),
                "file": f"{sid}.flac",
            }
            out.append((entry, audio[sid]))
    out.sort(key=lambda e: e[0]["fs_id"])
    return out, left_out


def build(dataset_zip, annotations_zip, out_dir, progress=None, cancel=None, workers=None, ffmpeg="ffmpeg",
          limit=None):
    """Makes the library in out_dir from the downloaded dataset: only the
    loops free to use, as FLAC, with index.json. Goes on where it stopped
    if it was stopped (files already made are kept). progress(done, all).
    Returns the index."""
    entries, left_out = plan(dataset_zip, annotations_zip)
    if limit:
        entries = entries[:limit]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, ".work")
    os.makedirs(work, exist_ok=True)
    done_path = os.path.join(work, "done.jsonl")
    done = {}
    if os.path.exists(done_path):
        with open(done_path, encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if os.path.exists(os.path.join(out_dir, d["file"])):
                    done[d["file"]] = d
    lock = threading.Lock()
    count = [len([e for e, _m in entries if e["file"] in done])]
    failed = []
    workers = workers or max(1, min(8, (os.cpu_count() or 2)))

    with zipfile.ZipFile(dataset_zip) as z, open(done_path, "a", encoding="utf-8") as log:
        def one(entry, member):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            wav = os.path.join(work, entry["file"][:-5] + ".wav")
            try:
                with z.open(member) as src, open(wav, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                seconds = _wav_seconds(wav)
                lufs = convert(wav, os.path.join(out_dir, entry["file"]), ffmpeg)
            except (LibraryError, OSError, zipfile.BadZipFile) as e:
                with lock:
                    failed.append(f"{entry['file']}: {e}")
                return
            finally:
                if os.path.exists(wav):
                    os.remove(wav)
            measured = {"file": entry["file"], "seconds": round(seconds or 0, 4),
                        "lufs": None if lufs is None else round(lufs, 2)}
            with lock:
                done[entry["file"]] = measured
                log.write(json.dumps(measured) + "\n")
                log.flush()
                count[0] += 1
                if progress:
                    progress(count[0], len(entries))

        todo = [(e, m) for e, m in entries if e["file"] not in done]
        if progress:
            progress(count[0], len(entries))
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            futures = [pool.submit(one, e, m) for e, m in todo]
            try:
                for fut in concurrent.futures.as_completed(futures):
                    fut.result()
            except Cancelled:
                for fut in futures:
                    fut.cancel()
                raise

    loops = []
    for entry, _member in entries:
        d = done.get(entry["file"])
        if not d or not d.get("seconds"):
            continue
        entry = dict(entry)
        entry["seconds"] = d["seconds"]
        entry["lufs"] = d["lufs"]
        entry["gain_db"] = round(gain_for(entry), 2)
        beats, file_bpm, clean = beats_and_fit(d["seconds"], entry["bpm"])
        entry["beats"], entry["file_bpm"], entry["clean_cut"] = beats, file_bpm, clean
        if not beats:
            continue
        loops.append(entry)
    index = {"format": FORMAT, "version": VERSION,
             "source": "Freesound Loop Dataset (FSL10K), " + RECORD + ", by Antonio Ramires and others, "
                       "from sounds on freesound.org; the dataset is CC BY 4.0.",
             "made": time.strftime("%Y-%m-%d"),
             "left_out": left_out, "failed": failed, "loops": loops}
    tmp = os.path.join(out_dir, "index.json.part")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))
    os.replace(tmp, os.path.join(out_dir, "index.json"))
    shutil.rmtree(work, ignore_errors=True)
    return index


# ----- the library, for the window -----

# ----- the timing check (tools/loop-timing.py) -----

TIMING_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "loop-timing.json")
_timing = None


def timing_table(path=None):
    """The timing check of the loop library, as Sona Studio has it: {"ok":
    set of Freesound ids, "uncertain": set, "fixed": {id: {"file_bpm",
    "beats", "start", "was"}}}. Empty when the file is missing."""
    global _timing
    if path is None and _timing is not None:
        return _timing
    try:
        with open(path or TIMING_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    table = {"ok": set(data.get("ok") or ()), "uncertain": set(data.get("uncertain") or ()),
             "fixed": {int(k): v for k, v in (data.get("fixed") or {}).items() if isinstance(v, dict)}}
    if path is None:
        _timing = table
    return table


def apply_timing(loop, table=None):
    """A loop of the library as the timing check found it: "timing" is
    "checked" (on the beat as it is), "fixed" (its tempo, length or start
    were put right) or "uncertain" (no clear beat; left as it is). A fixed
    loop gets the tempo that fits its file ("file_bpm"), its length in
    beats and "start": the seconds into its file where its first beat is
    (less than 0: that many seconds before the file ends, for a loop that
    comes in early). The tempo it was given stays in "bpm_given" when it
    was off. Loops not in the table are left alone. Returns the loop."""
    if loop.get("source", "library") != "library" or "timing" in loop:
        return loop
    table = table or timing_table()
    try:
        fs_id = int(loop.get("fs_id") or str(loop.get("id", "")).replace("fsl-", ""))
    except ValueError:
        return loop
    fix = table["fixed"].get(fs_id)
    if fix:
        try:
            file_bpm, beats, start = float(fix["file_bpm"]), int(fix["beats"]), float(fix.get("start", 0.0))
        except (KeyError, TypeError, ValueError):
            return loop
        if not (20 <= file_bpm <= 400 and beats >= 1 and abs(start) < 1.0):
            return loop
        if fix.get("was") == "tempo" and loop.get("bpm") and abs(file_bpm / loop["bpm"] - 1) > 0.005:
            loop["bpm_given"] = loop["bpm"]
            loop["bpm"] = round(file_bpm, 1)
        loop.update(file_bpm=file_bpm, beats=beats, clean_cut=True, timing="fixed")
        if start:
            loop["start"] = start
        else:
            loop.pop("start", None)
    elif fs_id in table["ok"]:
        loop["timing"] = "checked"
    elif fs_id in table["uncertain"]:
        loop["timing"] = "uncertain"
    return loop


def timing_words(loop):
    """What the timing check says of a loop, for I: '' when it was not
    checked (your own loops)."""
    t = loop.get("timing")
    if t == "checked":
        return "Timing checked: it is on the beat."
    if t == "fixed":
        parts = []
        if loop.get("bpm_given"):
            parts.append(f"its tempo is {loop['bpm']:g}, not {loop['bpm_given']:g} as it was given")
        start = float(loop.get("start") or 0)
        if abs(start) >= 0.001:
            parts.append(f"it came in {round(abs(start) * 1000)} milliseconds {'late' if start > 0 else 'early'}")
        if not parts:
            parts.append("its tempo was a little off")
        return "Timing checked and put right: " + ", and ".join(parts) + ". It now lands on the click."
    if t == "uncertain":
        return "Timing uncertain: it has no clear beat, so it plays as it came."
    return ""


def _ready(loop, source_name):
    loop["kind"] = "audio"
    loop["source"] = source_name
    if source_name == "library":
        apply_timing(loop)
    loop["sound"] = SOUND_OF_CATEGORY.get(loop.get("category"), "audio-other")
    loop["bars"] = (loop.get("beats") or 4) / 4
    loop.setdefault("stretch", True)
    return loop


def load_index(folder=None):
    """The library's loops, ready for the window; [] when there is none."""
    folder = folder or library_dir()
    try:
        with open(os.path.join(folder, "index.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return []
    return [_ready(dict(lp), "library") for lp in data.get("loops", []) if isinstance(lp, dict) and lp.get("file")]


def installed(folder=None):
    return os.path.exists(os.path.join(folder or library_dir(), "index.json"))


def resolver(library=None, mine=None):
    """A function: loop -> the full path of its sound, or None if missing."""
    def resolve(loop):
        root = (mine or "") if loop.get("source") == "mine" else (library or library_dir())
        rel = str(loop.get("file", ""))
        if not rel or not root or os.path.isabs(rel) or ".." in rel.split("/"):
            return None
        path = os.path.join(root, rel)
        return path if os.path.isfile(path) else None
    return resolve


_NAME_BPM = re.compile(r"(?<![\d.])(\d{2,3}(?:\.\d+)?)\s*[-_ ]?\s*bpm\b|\bbpm\s*[-_ ]?\s*(\d{2,3})\b", re.I)


def bpm_from_name(name):
    m = _NAME_BPM.search(name)
    if not m:
        return None
    bpm = float(m.group(1) or m.group(2))
    return bpm if 40 <= bpm <= 300 else None


def my_loops(folder, cache_path=None, ffmpeg="ffmpeg"):
    """The person's own loops in folder (and the folders inside it). The
    length and loudness of each file are measured once and kept in
    cache_path."""
    if not folder or not os.path.isdir(folder):
        return []
    cache = {}
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as f:
                cache = json.load(f)
        except (OSError, ValueError):
            cache = {}
    found, changed = [], False
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames.sort()
        for fn in sorted(filenames):
            if not fn.lower().endswith(AUDIO_EXTENSIONS) or fn.startswith("."):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, folder)
            try:
                st = os.stat(path)
            except OSError:
                continue
            stamp = f"{st.st_size}:{int(st.st_mtime)}"
            known = cache.get(rel)
            if not known or known.get("stamp") != stamp:
                seconds, lufs = measure(path, ffmpeg)
                if not seconds and fn.lower().endswith(".wav"):
                    try:
                        seconds = _wav_seconds(path)
                    except OSError:
                        seconds = None
                known = {"stamp": stamp, "seconds": seconds, "lufs": lufs}
                cache[rel] = known
                changed = True
            if not known.get("seconds"):
                continue
            stem = os.path.splitext(fn)[0]
            bpm = bpm_from_name(stem)
            loop = {"id": "mine:" + rel, "name": clean_name(stem, bpm) or stem, "file": rel,
                    "category": "My loops", "seconds": known["seconds"], "lufs": known.get("lufs"),
                    "bpm": bpm, "key": None, "key_sure": False, "stretch": bool(bpm)}
            if bpm:
                beats, file_bpm, clean = beats_and_fit(known["seconds"], bpm)
                loop.update(beats=beats, file_bpm=file_bpm, clean_cut=clean)
            else:
                loop["beats"] = None
            loop["gain_db"] = round(gain_for(loop), 2)
            found.append(_ready(loop, "mine"))
    if changed and cache_path:
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path + ".part", "w", encoding="utf-8") as f:
                json.dump(cache, f)
            os.replace(cache_path + ".part", cache_path)
        except OSError:
            pass
    return found


def beats_at(loop, tempo, at=0.0):
    """How many beats a loop takes in the song: its own length for a loop
    that follows the tempo; for one that plays as it is, its seconds at
    the song's tempo (from beat "at", with tempo changes; tempo.py), made
    up to whole beats."""
    from . import tempo as tempos
    if loop.get("stretch", True) and loop.get("beats"):
        return int(loop["beats"])
    seconds = float(loop.get("seconds") or 1)
    beats = tempos.beats_for(tempo, at, seconds)
    return max(1, int(beats) + (1 if beats - int(beats) > 0.02 else 0))


def engine_audio(loop, path, root, mode, follow_key=True):
    """What the engine needs to play a recorded loop (see addAudioClip in
    engine/main.cpp)."""
    stretch = bool(loop.get("stretch", True) and loop.get("file_bpm") and loop.get("beats"))
    semitones = shift_to(loop.get("key"), root, mode) if follow_key and follows_key(loop) else 0
    audio = {"file": path, "stretch": stretch, "bpm": loop.get("file_bpm") or 0,
             "beats": loop.get("beats") or 0, "semitones": semitones, "gain_db": gain_for(loop)}
    start = loop.get("start")
    if stretch and isinstance(start, (int, float)) and abs(start) > 1e-4:
        # The timing check: its first beat is this far into the file (or
        # before its end); one time round the loop begins there.
        audio["start"] = round(float(start), 5)
    return audio


# ----- finding loops -----

def matches(loop, words):
    if not words:
        return True
    hay = loop.get("_hay")
    if hay is None:
        hay = " ".join([loop.get("name", ""), loop.get("creator", ""), loop.get("category", ""),
                        " ".join(loop.get("styles", [])), " ".join(loop.get("tags", [])),
                        loop.get("pack", ""), key_words(loop.get("key"))]).lower()
        loop["_hay"] = hay
    return all(w in hay for w in words)


TEMPO_CHOICES = [
    ("any", "Any tempo"), ("near", "Near the song's tempo"), ("slow", "Slow, under 90"),
    ("medium", "90 to 110"), ("upbeat", "110 to 130"), ("fast", "130 to 150"), ("very-fast", "Over 150"),
]
_TEMPO_RANGES = {"slow": (0, 90), "medium": (90, 110), "upbeat": (110, 130), "fast": (130, 150),
                 "very-fast": (150, 1000)}
TIMING_CHOICES = [("any", "Any timing"), ("checked", "Timing checked only")]
SORT_CHOICES = [("name", "Sort by name"), ("tempo", "Sort by tempo"), ("length", "Sort by length"),
                ("popular", "Most downloaded first"), ("rating", "Best rated first")]


def find(loops, category=None, style=None, tempo="any", key=None, words="", sort="name", song_tempo=120,
         song_key=None, timing="any"):
    """The loops that match, sorted. key: None (any), "none" (loops with no
    key), "song" (in the song's key or its relative, without moving), or
    (root, mode). timing "checked": only the library's loops whose timing
    was checked (your own loops are always shown)."""
    words = [w for w in re.split(r"\s+", words.lower().strip()) if w]
    lo_hi = _TEMPO_RANGES.get(tempo)
    out = []
    for lp in loops:
        if category and lp.get("category") != category:
            continue
        if style and style not in lp.get("styles", ()):
            continue
        bpm = lp.get("bpm")
        if tempo == "near":
            if not bpm or not (song_tempo * 0.88 <= bpm <= song_tempo * 1.12):
                continue
        elif lo_hi:
            if not bpm or not (lo_hi[0] <= bpm < lo_hi[1]):
                continue
        if key == "none":
            if lp.get("key"):
                continue
        elif key == "song":
            if not lp.get("key") or song_key is None or shift_to(lp["key"], *song_key) != 0:
                continue
        elif key:
            k = lp.get("key")
            if not k or (k["root"], k.get("mode")) != tuple(key):
                continue
        if timing == "checked" and lp.get("source") == "library" and lp.get("timing") not in ("checked", "fixed"):
            continue
        if not matches(lp, words):
            continue
        out.append(lp)
    if sort == "tempo":
        out.sort(key=lambda lp: (lp.get("bpm") or 0, lp["name"].lower()))
    elif sort == "length":
        out.sort(key=lambda lp: (lp.get("beats") or 0, lp["name"].lower()))
    elif sort == "popular":
        out.sort(key=lambda lp: (-lp.get("downloads", 0), lp["name"].lower()))
    elif sort == "rating":
        out.sort(key=lambda lp: (-lp.get("rating", 0), -lp.get("downloads", 0)))
    else:
        out.sort(key=lambda lp: (lp["name"].lower(), lp.get("fs_id", 0)))
    return out


# ----- credits -----

def needs_credit(loops):
    """True if any of these loops is CC BY (credit required when shared)."""
    return any(lp.get("source") == "library" and lp.get("license") == "CC BY 3.0" for lp in loops)


def credits_text(song_name, loops):
    """The credits for a song: every CC BY loop it uses (required when the
    song is shared), and the CC0 ones with thanks."""
    seen, by, cc0 = set(), [], []
    for lp in loops:
        if lp.get("source") != "library" or lp.get("id") in seen:
            continue
        seen.add(lp.get("id"))
        (by if lp.get("license") == "CC BY 3.0" else cc0).append(lp)
    if not by and not cc0:
        return None
    lines = [f"{song_name}: credits for the recorded loops", ""]
    if by:
        lines += ["These loops are under the Creative Commons Attribution 3.0 licence",
                  f"({LICENSE_URLS['CC BY 3.0']}). If you share or publish this song,",
                  "these credits must go with it (in the description, for example).", ""]
        for lp in sorted(by, key=lambda x: x["name"].lower()):
            lines.append(f'"{lp["name"]}" by {lp.get("creator", "unknown")}, {lp.get("url", "")}, licensed CC BY 3.0.')
        lines.append("")
    if cc0:
        lines += ["With thanks: these loops were given to everyone (CC0, no credit needed).", ""]
        for lp in sorted(cc0, key=lambda x: x["name"].lower()):
            lines.append(f'"{lp["name"]}" by {lp.get("creator", "unknown")}, {lp.get("url", "")}')
        lines.append("")
    lines += ["The loops come from the Freesound Loop Dataset (FSL10K) by Antonio Ramires and others,",
              f"{RECORD}, made from sounds shared on freesound.org.", "",
              "Some loops may be changed in tempo or key in this song.", ""]
    return "\n".join(lines)


# ----- the whole job, for the window -----

class Job:
    """Get the loop library: check room, download (or go on), check, make
    the library, remove the download. Runs on a thread; say(words) is
    called now and then with what to tell the person (every 5 percent of
    the download, every 10 of the making), status(words) more often for
    the window's own line. A state file lets it go on after Sona Studio
    was closed."""

    def __init__(self, say, status=None, done=None, ffmpeg="ffmpeg", files=None, library=None, folder=None):
        self.say = say
        self.status = status or (lambda words: None)
        self.done = done or (lambda ok: None)
        self.ffmpeg = ffmpeg
        self.files = files
        self.library = library or library_dir()
        self.folder = folder or download_dir()
        self.cancel = threading.Event()
        self.closing = False
        self.thread = None

    @staticmethod
    def state_path(folder=None):
        return os.path.join(folder or download_dir(), "state.json")

    @classmethod
    def unfinished(cls, folder=None):
        """True if a Get the loop library was started and not finished or
        cancelled (so it should go on)."""
        try:
            with open(cls.state_path(folder), encoding="utf-8") as f:
                return json.load(f).get("stage") in ("download", "build")
        except (OSError, ValueError):
            return False

    def _stage(self, stage):
        os.makedirs(self.folder, exist_ok=True)
        with open(self.state_path(self.folder), "w", encoding="utf-8") as f:
            json.dump({"stage": stage, "when": time.strftime("%Y-%m-%d %H:%M")}, f)

    def check_space(self):
        """None if there is room, else the words saying why not."""
        files = self.files or source()
        need, keep = space_needed(files, self.folder)
        free = free_bytes(self.folder)
        if free < need:
            return (f"There is not enough room. The loop library needs {gigabytes(need)} free while it is made: "
                    f"{gigabytes(sum(f['size'] for f in files))} to download, and about {gigabytes(keep)} for the "
                    f"loops, which stay. There are {gigabytes(free)} free.")
        return None

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self, closing=False):
        """Stops. closing: Sona Studio is being closed, so it goes on the
        next time it is opened."""
        self.closing = closing
        self.cancel.set()

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def run(self):
        # Only one Sona Studio window gets the library at a time: two would
        # write into the same file and spoil it.
        import fcntl
        try:
            os.makedirs(self.folder or download_dir(), exist_ok=True)
            self._lock = open(os.path.join(self.folder or download_dir(), "lock"), "w")
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.say("The loop library is already being got by another Sona Studio window. It goes on there.")
            self.done(False)
            return
        try:
            self._run_locked()
        finally:
            self._lock.close()        # (which lets go of the lock)

    def _run_locked(self):
        ok = False
        try:
            ok = self._run()
        except Cancelled:
            if self.closing:
                self.done(False)
                return
            self._stage("stopped")
            self.say("Getting the loop library stopped. What was downloaded is kept; choose Get the loop library "
                     "again to go on from there.")
        except LibraryError as e:
            self._stage("stopped")
            self.say(str(e))
        except Exception as e:  # noqa: BLE001 - the window must hear about anything
            self._stage("stopped")
            self.say(f"Getting the loop library went wrong: {e}")
        self.done(ok)

    def _run(self):
        files = self.files or source()
        problem = self.check_space()
        if problem:
            self.say(problem)
            return False
        self._stage("download")
        paths = []
        total = sum(f["size"] for f in files)
        before = 0
        for f in files:
            path = os.path.join(self.folder, f["name"])
            last = [-1, 0.0]

            def progress(have, size, before=before):
                pct = int((before + have) * 100 / total)
                now = time.monotonic()
                if pct != last[0] and now - last[1] > 1:
                    self.status(f"Downloading the loop library: {pct} percent, "
                                f"{gigabytes(before + have)} of {gigabytes(total)}.")
                if pct // 5 != last[0] // 5 and last[0] >= 0:
                    self.say(f"Loop library: {pct} percent downloaded.")
                if pct != last[0]:
                    last[0], last[1] = pct, now
            self.status("Downloading the loop library.")
            download(f["url"], path, f["size"], f["md5"], progress, self.cancel)
            before += f["size"]
            paths.append(path)
        self._stage("build")
        self.say("The download is complete and checked. Now the loops are unpacked and made ready; "
                 "this takes a few minutes.")
        last = [-1]

        def made(n, of):
            pct = int(n * 100 / max(1, of))
            self.status(f"Making the loop library ready: {n} of {of} loops.")
            if pct // 10 != last[0] // 10 and last[0] >= 0:
                self.say(f"Loop library: {pct} percent made ready.")
            last[0] = pct
        index = build(paths[0], paths[1] if len(paths) > 1 else None, self.library, made, self.cancel,
                      ffmpeg=self.ffmpeg)
        for p in paths:
            if os.path.exists(p):
                os.remove(p)
        self._stage("done")
        n = len(index["loops"])
        self.say(f"The loop library is ready: {n:,} recorded loops. The download was removed to free the room. "
                 "They are in Loop kinds, after Sona Studio's own loops.")
        return True


def _main(argv):
    import sys
    if len(argv) >= 4 and argv[0] == "build":
        started = time.monotonic()
        last = [0.0]

        def progress(n, of):
            if time.monotonic() - last[0] > 5 or n == of:
                last[0] = time.monotonic()
                print(f"{n}/{of} {time.monotonic() - started:.0f}s", flush=True)
        workers = int(os.environ.get("WORKERS", "0")) or None
        index = build(argv[1], argv[2], argv[3], progress, workers=workers,
                      ffmpeg=os.environ.get("FFMPEG", "ffmpeg"))
        took = time.monotonic() - started
        loops = index["loops"]
        print(f"{len(loops)} loops in {took:.0f} s; left out {index['left_out']}; failed {len(index['failed'])}")
        return 0
    if len(argv) == 2 and argv[0] == "download":
        files = source()
        for f in files:
            download(f["url"], os.path.join(argv[1], f["name"]), f["size"], f["md5"],
                     lambda have, size: print(f"\r{have * 100 // size}%", end="", flush=True))
        print()
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(_main(sys.argv[1:]))
