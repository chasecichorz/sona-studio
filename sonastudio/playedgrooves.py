"""Played grooves: real drummers' grooves, recorded as notes. No window
here, so the tests try it all (ui_grooves.py shows them).

They come from Magenta's Groove MIDI Dataset (GMD): about 1,150
performances by ten drummers, played to a click on a Roland TD-11
electronic drum kit and kept as MIDI, with each one's style, tempo, beat
or fill and time signature (info.csv). Google LLC gives it under CC BY
4.0 (https://magenta.tensorflow.org/datasets/groove, read December 11,
2026): anyone may use it in music that is shared or sold, if the
dataset is credited. Sona keeps no copy: "Played grooves" in Grooves
downloads it once (3 MB, the MIDI-only zip, checked against the SHA-256
Magenta gives) through the same jobs as the sampled instruments
(samples.py: room, progress, going on after a restart, several at
once), and makes the index here.

The Expanded Groove MIDI Dataset (E-GMD) is not offered: its MIDI files
are these same performances again, one identical copy for each of the 43
drum kits it was played back on (1,060 performances, 45,537 files);
what it adds is the sound of those kits, 90 GB.

The index (samples_dir()/played-grooves/grooves.json) keeps, for each
performance, its file, style, drummer, tempo, beat or fill, time
signature and bars, and the phrases cut from it; the notes are read from
the file when a phrase is heard or copied (a few milliseconds).

Phrases. A fill is one phrase, its whole length in bars. A beat is cut
at its bar lines into loops of 1, 2, 4 and 8 bars, one after another
from its first bar (up to LIMITS of each length, so a long jam does not
fill the list with near copies). Nothing is moved to a grid and no
velocity changes: each hit keeps the place the drummer played it, in
beats (the file's ticks divided by its ticks to a beat). A hit played a
little before a bar line (less than EARLY beats) belongs to the bar after
it, as a drummer means it: in a phrase, the early hit of its own first
beat goes to the phrase's end, so the loop leads into its next time round
exactly as the drummer played it, and the early hit of the next phrase is
left to that phrase.

Drums. The TD-11 keeps some drums on other keys than General MIDI (the
hi-hat's edge on 22 and 26, the snare's rim on 40, the toms' rims; the
table on the dataset's page). TD11 names each key's drum, and the drum
goes on the key the track's kit has it on (grooves.DRUMS: General MIDI,
the AVL kits, Sona Studio's own kit, Buskman's Holiday).
"""

import csv
import json
import math
import os
import re
import time

from . import grooves, midifile, samples
from . import words as musical

CID = "played-grooves"
FORMAT = "sona-studio-played-grooves"
VERSION = 1
EARLY = 0.125           # beats: a hit this much before a bar line is that bar's
LIMITS = {1: 4, 2: 4, 4: 8, 8: 4}       # phrases of each length taken from one beat
LENGTHS = (1, 2, 4, 8)
MIN_HITS_A_BAR = 2      # a phrase with fewer hits than this a bar is silence, left out
DATASET = "Groove MIDI Dataset"
PAGE = "https://magenta.tensorflow.org/datasets/groove"
LICENSE = "CC BY 4.0"
BY = "Google LLC (Magenta): Jon Gillick, Adam Roberts, Jesse Engel, Douglas Eck and David Bamman"
CREDIT = "gmd"          # what a part pasted from here keeps in the song, for the credits

# The Roland TD-11's keys (the dataset's page, "Drum Mapping"), by the
# drum names of grooves.DRUMS.
TD11 = {
    36: "kick",
    38: "snare", 40: "snare",                   # head, rim
    37: "rim",                                  # cross stick
    48: "tomhi", 50: "tomhi",                   # tom 1, head and rim
    45: "tomlo", 47: "tomlo",                   # tom 2
    43: "floor", 58: "floor",                   # tom 3
    46: "open", 26: "open",                     # hi-hat open, bow and edge
    42: "hat", 22: "hat",                       # hi-hat closed, bow and edge
    44: "pedal",
    49: "crash", 55: "crash", 57: "crash", 52: "crash",     # crash 1 and 2, bow and edge
    51: "ride", 59: "ride",                     # ride, bow and edge
    53: "bell",                                 # ride bell
}

# The styles, as said (the dataset's first word of each).
STYLE_NAMES = {
    "afrobeat": "Afrobeat", "afrocuban": "Afro-Cuban", "blues": "Blues", "country": "Country",
    "dance": "Dance", "funk": "Funk", "gospel": "Gospel", "highlife": "Highlife", "hiphop": "Hip hop",
    "jazz": "Jazz", "latin": "Latin", "middleeastern": "Middle Eastern", "neworleans": "New Orleans",
    "pop": "Pop", "punk": "Punk", "reggae": "Reggae", "rock": "Rock", "soul": "Soul",
}
# Words after the style ("funk/purdieshuffle"), where they need help.
SUB_NAMES = {
    "purdieshuffle": "Purdie shuffle", "secondline": "second line", "chacha": "cha-cha", "sambareggae": "samba reggae",
    "mediumfast": "medium fast", "baiao": "baião", "ijexa": "ijexá", "breakbeat": "breakbeat",
    "motown": "Motown", "rockabilly": "rockabilly", "halftime": "half time", "prog": "progressive",
}
# The genre of genres.py nearest to each style: its drum kit plays a
# groove when it is heard on its own, and its words (words.py, automatic)
# are the song's when a played groove is the first thing in it.
STYLE_GENRES = {
    "afrobeat": "funk", "afrocuban": "salsa", "blues": "blues", "country": "country", "dance": "house",
    "funk": "funk", "gospel": "gospel", "highlife": "funk", "hiphop": "hip-hop", "jazz": "jazz",
    "latin": "salsa", "middleeastern": "rock", "neworleans": "funk", "pop": "pop", "punk": "rock",
    "reggae": "reggae", "rock": "rock", "soul": "soul",
}

# Tempo ranges: (lowest, highest or None).
TEMPO_RANGES = [(0, 79), (80, 99), (100, 119), (120, 139), (140, None)]

KINDS = ("all", "beat", "fill")


# ----- the folder and the index -----

def folder(base=None):
    return os.path.join(base or samples.samples_dir(), CID)


def index_path(base=None):
    return os.path.join(folder(base), "grooves.json")


_cache = {}


def load(base=None):
    """The index, or None when the played grooves are not here."""
    path = index_path(base)
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return None
    hit = _cache.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("performances"), list):
        return None
    _cache[path] = (stamp, data)
    return data


def here(base=None):
    return load(base) is not None


def bar_beats(sig):
    """Beats (quarter notes) in a bar of a time signature."""
    return sig[0] * 4.0 / sig[1]


def sub_words(sub):
    """'brazilian-baiao' -> 'Brazilian baião'; '' for none or 'groove5'."""
    if not sub or re.fullmatch(r"groove\d+", sub):
        return ""
    out = []
    for w in sub.split("-"):
        w = SUB_NAMES.get(w, w)
        out.append(w[0].upper() + w[1:] if w in ("brazilian", "venezuelan", "dominican") else w)
    return " ".join(out)


def phrases_of(beats_long, bb, kind, hits_at):
    """The phrases of one performance: [[first bar, bars]]. beats_long:
    where its last hit begins; bb: beats in a bar; hits_at(start, end): how
    many hits a phrase there has."""
    # A last bar counts when its last hit is past three quarters of it (the
    # drummer played it through; the hits after are the next bar's).
    whole = max(0, int(math.floor((beats_long + bb / 4) / bb + 1e-9)))
    if kind == "fill":
        bars = max(1, int(math.ceil((beats_long + 1e-6) / bb - 0.15)))
        return [[0, bars]] if hits_at(0, bars) >= 1 else []
    if whole == 0 and beats_long > 0:
        whole = 1
    out = []
    for n in LENGTHS:
        taken = 0
        for first in range(0, whole - n + 1, n):
            if taken >= LIMITS[n]:
                break
            if hits_at(first, n) >= MIN_HITS_A_BAR * n:
                out.append([first, n])
                taken += 1
    return out


def build(top, base=None, progress=None, cancel=None):
    """Makes the index from the unpacked dataset (top: the folder that has
    info.csv, or one above it) and writes it. Returns how many phrases."""
    info = None
    for where, dirs, files in os.walk(top):
        dirs.sort()
        if "info.csv" in files:
            info = os.path.join(where, "info.csv")
            break
    if info is None:
        raise samples.LibraryError("The played grooves came without their list (info.csv), so they cannot be used.")
    root = os.path.dirname(info)
    with open(info, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    store = folder(base)
    perfs = []
    for i, r in enumerate(rows):
        if cancel is not None and cancel.is_set():
            raise samples.Cancelled()
        if progress is not None:
            progress(i, len(rows))
        path = os.path.join(root, r.get("midi_filename", ""))
        if not os.path.isfile(path):
            continue
        try:
            midi = midifile.load(path)
        except midifile.NotMidi:
            continue
        hits = [n for p in midi["parts"] for n in p["notes"] if n["pitch"] in TD11]
        if not hits:
            continue
        sig = tuple(int(x) for x in (r.get("time_signature") or "4-4").split("-")[:2])
        if len(sig) != 2 or sig[0] < 1 or sig[1] not in (2, 4, 8, 16):
            sig = tuple(midi["signatures"][0])
        bb = bar_beats(sig)
        beats = sorted(n["beat"] for n in hits)

        def hits_at(first, n, beats=beats, bb=bb):
            a, b = first * bb - EARLY, (first + n) * bb - EARLY
            return sum(1 for x in beats if a <= x < b)
        kind = "fill" if r.get("beat_type") == "fill" else "beat"
        phrases = phrases_of(beats[-1], bb, kind, hits_at)
        if not phrases:
            continue
        style, _, sub = (r.get("style") or "").partition("/")
        drummer = re.sub(r"\D", "", r.get("drummer", "")) or "0"
        try:
            bpm = int(round(float(r.get("bpm") or midi["tempo"] or 120)))
        except ValueError:
            bpm = 120
        perfs.append({"file": os.path.relpath(path, store), "id": r.get("id", ""), "style": style,
                      "sub": sub, "drummer": int(drummer), "bpm": bpm, "kind": kind, "sig": list(sig),
                      "bars": max(p[0] + p[1] for p in phrases), "phrases": phrases})
    os.makedirs(store, exist_ok=True)
    tmp = index_path(base) + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"format": FORMAT, "version": VERSION, "made": time.strftime("%Y-%m-%d"),
                   "dataset": DATASET, "license": LICENSE, "page": PAGE, "performances": perfs}, f)
    os.replace(tmp, index_path(base))
    return sum(len(p["phrases"]) for p in perfs)


# ----- what is shown -----

def all_phrases(index, kind="all", length=None):
    """Every phrase, as a dict: the performance's facts and "first",
    "bars"; only beats or fills (kind), only one length (fills are one
    length of their own: they are kept whatever length is chosen, when
    fills are shown)."""
    out = []
    for p in (index or {}).get("performances", []):
        if kind != "all" and p["kind"] != kind:
            continue
        for first, bars in p["phrases"]:
            if length and p["kind"] == "beat" and bars != length:
                continue
            out.append(dict(p, first=first, bars=bars))
    return out


def styles(phrases):
    """[(style, how many)] in the order of STYLE_NAMES' names."""
    count = {}
    for ph in phrases:
        count[ph["style"]] = count.get(ph["style"], 0) + 1
    return sorted(count.items(), key=lambda kv: style_name(kv[0]).lower())


def style_name(style):
    return STYLE_NAMES.get(style, style.replace("-", " ").capitalize() if style else "Other")


def range_of(bpm):
    for i, (low, high) in enumerate(TEMPO_RANGES):
        if bpm >= low and (high is None or bpm <= high):
            return i
    return 0


def range_words(i):
    low, high = TEMPO_RANGES[i]
    if low == 0:
        return f"Under {high + 1} beats a minute"
    if high is None:
        return f"{low} beats a minute and faster"
    return f"{low} to {high} beats a minute"


def ranges(phrases, style):
    """[(range index, how many)] of a style's phrases."""
    count = {}
    for ph in phrases:
        if ph["style"] == style:
            i = range_of(ph["bpm"])
            count[i] = count.get(i, 0) + 1
    return sorted(count.items())


def in_range(phrases, style, i):
    """A style's phrases in a tempo range: by tempo, then drummer, beats
    before fills, then where in the performance."""
    got = [ph for ph in phrases if ph["style"] == style and range_of(ph["bpm"]) == i]
    got.sort(key=lambda ph: (ph["bpm"], ph["kind"] != "beat", ph["drummer"], ph["file"], ph["bars"], ph["first"]))
    return got


def name_of(ph):
    """'Funk, Purdie shuffle, 96'"""
    sub = sub_words(ph.get("sub", ""))
    return f"{style_name(ph['style'])}{', ' + sub if sub else ''}, {ph['bpm']}"


def line(ph):
    """'Funk, Purdie shuffle, 96 beats a minute, 4 bars, drummer 3, beat'
    in the words chosen (words.py)."""
    sub = sub_words(ph.get("sub", ""))
    sig = tuple(ph["sig"])
    words = (f"{style_name(ph['style'])}{', ' + sub if sub else ''}, {musical.tempo(ph['bpm'])}, "
             f"{ph['bars']} bar{'s' if ph['bars'] != 1 else ''}"
             + (f", {musical.time_signature(*sig)}" if sig != (4, 4) else "")
             + f", drummer {ph['drummer']}, {ph['kind']}")
    if ph["kind"] == "beat" and ph["first"]:
        words += f", from bar {ph['first'] + 1}"
    return musical.text(words)


# ----- the notes -----

_parsed = {}


def file_notes(ph, base=None):
    """Every hit of a phrase's performance (as midifile reads them)."""
    path = os.path.join(folder(base), ph["file"])
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(folder(base)) + os.sep):
        raise samples.LibraryError("A played groove's file is outside its folder.")
    stamp = os.stat(path).st_mtime_ns
    hit = _parsed.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    midi = midifile.load(path)
    notes = sorted((n for p in midi["parts"] for n in p["notes"] if n["pitch"] in TD11),
                   key=lambda n: (n["beat"], n["pitch"]))
    if len(_parsed) > 16:
        _parsed.clear()
    _parsed[path] = (stamp, notes)
    return notes


def cut(notes, first, bars, bb, loop=True):
    """The hits of a phrase, in beats from its start, as played: those
    from EARLY beats before its first bar line to EARLY before its end. A
    hit before the first bar line goes to the end of a loop (loop), where
    it leads into the next time round; in a fill it is the fill's own
    first hit, kept at its start. Places to a millionth of a beat."""
    start, length = first * bb, bars * bb
    out = []
    for n in notes:
        at = n["beat"] - start
        if not -EARLY <= at < length - EARLY:
            continue
        if at < 0:
            at = at + length if loop else 0.0
        out.append({"pitch": n["pitch"], "beat": round(at, 6),
                    "length": round(max(0.01, min(n["length"], length - at)), 6), "velocity": n["velocity"]})
    out.sort(key=lambda n: (n["beat"], n["pitch"]))
    return out


def to_kit(notes, family):
    """The TD-11's keys moved to the keys a kind of kit has each drum on."""
    return [dict(n, pitch=grooves.drum_key(TD11[n["pitch"]], family)) for n in notes]


def td11_notes(ph, base=None):
    sig = tuple(ph["sig"])
    return cut(file_notes(ph, base), ph["first"], ph["bars"], bar_beats(sig), loop=ph["kind"] == "beat")


def part(ph, family, instrument=None, volume=0, base=None):
    """A phrase as a part for Grooves to hear, copy and paste: its hits on
    the keys of a kind of kit. The TD-11's own notes are kept in "_td11",
    so that pasting puts them on the keys of the kit of the track they
    land on; "credit" stays in the song, for the credits file."""
    from . import parts
    sig = tuple(ph["sig"])
    raw = td11_notes(ph, base)
    beats = ph["bars"] * bar_beats(sig)
    name = f"{name_of(ph)}, drummer {ph['drummer']}, {ph['kind']}"
    p = parts.make(name, "drums", [], beats, sig)
    p["notes"] = to_kit(raw, family)        # (as played: parts.clean would round them)
    p["credit"] = CREDIT
    p["_genre"] = STYLE_GENRES.get(ph["style"])
    p["_played"] = True
    p["_td11"] = raw
    p["_family"] = family
    p["_instrument"] = instrument
    p["_track_name"] = "Drums"
    p["_volume"] = volume
    return p


# ----- credits -----

def uses(song):
    """Whether a song has a part pasted from the played grooves."""
    return any(isinstance(i.get("loop"), dict) and i["loop"].get("credit") == CREDIT
               for t in song.tracks for i in t.get("items", []))


def credits_text():
    """The credits file's part for the played grooves (CC BY 4.0 asks for
    the credit, the licence, and whether it was changed)."""
    return "\n".join([
        "Credits for the played drum grooves", "",
        "These drum grooves come from the Groove MIDI Dataset, under a Creative Commons Attribution",
        "licence. If you share or publish this song, this credit must go with it (in the description,",
        "for example).", "",
        f"{DATASET} by {BY}, {PAGE}, licensed {LICENSE} "
        f"({samples.LICENSE_URLS[LICENSE]}). Changed: cut into phrases, and the drums moved to the keys of "
        "the drum kit that plays them.", ""])
