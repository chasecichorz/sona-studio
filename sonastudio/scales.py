"""Scales: the song's key and scale, notes snapped into it, scale steps
and scale degrees. No window here, so the tests can try it all.

A song has a key (its root and major or minor: song.root, song.mode, the
Key box) as it always had. Its scale is the key's own (major, or natural
minor) until another one is chosen (Shift+K in Song): dorian, the
pentatonics, the blues scale, harmonic minor and the rest. It is kept in
song.scale:

    {"name": "dorian", "snap": False, "degrees": False}

"name" None follows the key (major or natural minor); "snap" moves the
notes played with Play notes (N) onto the scale; "degrees" has the Notes
list (F2) say each note's scale degree. Generated notes (G, D) always
follow the scale. A song without any of it writes nothing new to its file.
"""

from . import notes as note_words

# id, words, semitones above the root. Major-sounding scales first, then
# minor ones, then the rest.
SCALES = [
    ("major", "major", (0, 2, 4, 5, 7, 9, 11)),
    ("minor", "natural minor", (0, 2, 3, 5, 7, 8, 10)),
    ("harmonic minor", "harmonic minor", (0, 2, 3, 5, 7, 8, 11)),
    ("melodic minor", "melodic minor", (0, 2, 3, 5, 7, 9, 11)),
    ("dorian", "dorian", (0, 2, 3, 5, 7, 9, 10)),
    ("phrygian", "phrygian", (0, 1, 3, 5, 7, 8, 10)),
    ("lydian", "lydian", (0, 2, 4, 6, 7, 9, 11)),
    ("mixolydian", "mixolydian", (0, 2, 4, 5, 7, 9, 10)),
    ("locrian", "locrian", (0, 1, 3, 5, 6, 8, 10)),
    ("pentatonic", "major pentatonic", (0, 2, 4, 7, 9)),
    ("minor pentatonic", "minor pentatonic", (0, 3, 5, 7, 10)),
    ("blues", "blues", (0, 3, 5, 6, 7, 10)),
    ("major blues", "major blues", (0, 2, 3, 4, 7, 9)),
    ("phrygian dominant", "phrygian dominant", (0, 1, 4, 5, 7, 8, 10)),
    ("hungarian minor", "hungarian minor", (0, 2, 3, 6, 7, 8, 11)),
    ("whole tone", "whole tone", (0, 2, 4, 6, 8, 10)),
    ("chromatic", "chromatic, every note", tuple(range(12))),
]
BY_ID = {sid: (words, steps) for sid, words, steps in SCALES}
IDS = [sid for sid, _w, _s in SCALES]

_ORDINALS = {1: "1st", 2: "2nd", 3: "3rd"}


def ordinal(n):
    return _ORDINALS.get(n, f"{n}th")


def steps_of(sid):
    return BY_ID.get(sid, BY_ID["major"])[1]


def words_of(sid):
    return BY_ID.get(sid, BY_ID["major"])[0]


def quality(sid):
    """'minor' for a scale with a minor third and no major third, else
    'major': which of the Key box's two it belongs with."""
    steps = steps_of(sid)
    return "minor" if 3 in steps and 4 not in steps else "major"


# ----- the song's -----

def settings(song):
    """The song's scale choices, with nothing missing."""
    s = getattr(song, "scale", None) or {}
    return {"name": s.get("name") if s.get("name") in BY_ID else None,
            "snap": bool(s.get("snap")), "degrees": bool(s.get("degrees"))}


def of(song):
    """(root, scale id) of the song: its chosen scale, or its key's own."""
    name = settings(song)["name"]
    return song.root % 12, name or ("minor" if song.mode == "minor" else "major")


def song_words(song):
    """'C dorian', 'A natural minor'."""
    root, sid = of(song)
    flats = note_words.uses_flats(root, song.mode)
    return f"{note_words.pitch_name(root, flats)} {words_of(sid)}"


def read(data):
    """A song file's scale (None for an old song or a damaged one)."""
    if not isinstance(data, dict):
        return None
    out = {"name": data.get("name") if data.get("name") in BY_ID else None,
           "snap": bool(data.get("snap")), "degrees": bool(data.get("degrees"))}
    return out if (out["name"] or out["snap"] or out["degrees"]) else None


def write(song):
    s = settings(song)
    return s if (s["name"] or s["snap"] or s["degrees"]) else None


def choose(song, name=None, snap=None, degrees=None):
    """Sets the song's scale (one thing to undo). The key's major or minor
    goes with the scale (dorian is a minor one), so the song's own loops
    follow it as near as they can. Returns words."""
    s = settings(song)
    new = dict(s)
    if name is not None:
        new["name"] = None if name in ("", "key") else name
    if snap is not None:
        new["snap"] = bool(snap)
    if degrees is not None:
        new["degrees"] = bool(degrees)
    mode = quality(new["name"]) if new["name"] else song.mode
    if new == s and mode == song.mode:
        return f"The scale is {song_words(song)} already."
    song.change(f"the scale {song_words(song)} to "
                f"{note_words.pitch_name(song.root, note_words.uses_flats(song.root, mode))} "
                f"{words_of(new['name'] or ('minor' if mode == 'minor' else 'major'))}")
    song.mode = mode
    # The key's own scale needs no name.
    if new["name"] == ("minor" if mode == "minor" else "major"):
        new["name"] = None
    song.scale = new if (new["name"] or new["snap"] or new["degrees"]) else None
    said = f"The scale is {song_words(song)}."
    if new["snap"]:
        said += " Notes you play with Play notes are moved onto it."
    if new["degrees"]:
        said += " The Notes list says each note's scale degree."
    return said


def key_changed(song):
    """After the Key box changed major and minor: a chosen scale of the
    other kind no longer fits, so the song follows its key again."""
    s = settings(song)
    if s["name"] and quality(s["name"]) != song.mode:
        s["name"] = None
        song.scale = s if (s["snap"] or s["degrees"]) else None


# ----- notes -----

def classes(root, sid):
    return {(root + step) % 12 for step in steps_of(sid)}


def in_scale(pitch, root, sid):
    return int(pitch) % 12 in classes(root, sid)


def snap(pitch, root, sid):
    """The nearest note of the scale (a note halfway between two goes
    down)."""
    pitch = int(pitch)
    pcs = classes(root, sid)
    for d in range(0, 7):
        for cand in (pitch - d, pitch + d):
            if 0 <= cand <= 127 and cand % 12 in pcs:
                return cand
    return pitch


def snap_for(song, pitch, drum_track=False):
    """A played note as Play notes gives it: on the scale when the song
    says so (never on a drum track)."""
    s = settings(song)
    if drum_track or not s["snap"]:
        return pitch
    root, sid = of(song)
    return snap(pitch, root, sid)


def pitches(root, sid, low, high):
    """Every note of the scale from low to high."""
    pcs = classes(root, sid)
    return [p for p in range(max(0, low), min(127, high) + 1) if p % 12 in pcs]


def step(pitch, steps, root, sid):
    """So many steps of the scale up (or down: negative) from a note; a
    note outside the scale first goes to the nearest note in it."""
    start = snap(pitch, root, sid)
    pcs = classes(root, sid)
    p, left = start, abs(int(steps))
    way = 1 if steps > 0 else -1
    while left > 0:
        p += way
        if p < 0 or p > 127:
            return max(0, min(127, p - way))
        if p % 12 in pcs:
            left -= 1
    return p


def degree(pitch, root, sid):
    """(the degree, 1 for the root, or None when the note is outside the
    scale)."""
    steps = steps_of(sid)
    d = (int(pitch) - root) % 12
    return steps.index(d) + 1 if d in steps else None


def degree_words(pitch, root, sid):
    """'the 3rd of the scale', 'the root', or 'outside the scale'."""
    n = degree(pitch, root, sid)
    if n is None:
        return "outside the scale"
    return "the root" if n == 1 else f"the {ordinal(n)} of the scale"
