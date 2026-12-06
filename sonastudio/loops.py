"""The loops that come with Sona Studio, and the sounds that play them.

Every loop here is written as notes, not recorded, so it follows the
song: its notes are counted in beats (so it keeps the song's tempo) and,
apart from drums, in steps of the song's scale (so it keeps the song's
key, major or minor). Loops that share a chord pattern ("Pop", "Ballad",
...) fit together.

The sounds are Surge XT's own factory patches (Surge XT is free, GPL 3)
and Sona Studio's own drum kit (drums.py). Nothing here belongs to anyone
else.
"""

import os

from . import drums

CATEGORIES = ["Drums", "Bass", "Keys", "Synths"]

# Sound id: spoken name, category, Surge XT patch (folder/name), the octave
# its notes sit in (4 is the one with middle C), how much louder or softer
# it is played so all sounds are about as loud as each other, and whether
# its notes are folded into one octave (chords) or keep their shape.
SOUNDS = {
    "drums": {"name": "Drum kit", "category": "Drums", "gain_db": -7.0},
    "electric-bass": {"name": "Electric bass", "category": "Bass", "patch": "Basses/Fingered",
                      "octave": 2, "gain_db": 0.0},
    "synth-bass": {"name": "Synth bass", "category": "Bass", "patch": "Basses/Bass 1",
                   "octave": 2, "gain_db": -6.0},
    "electric-piano": {"name": "Electric piano", "category": "Keys", "patch": "Keys/EP 1",
                       "octave": 4, "gain_db": 0.0},
    "organ": {"name": "Organ", "category": "Keys", "patch": "Keys/Organ 1",
              "octave": 4, "gain_db": 0.0},
    "warm-pad": {"name": "Warm pad", "category": "Synths", "patch": "Pads/MKS-70 Warm Pad",
                 "octave": 4, "gain_db": -2.5},
    "pluck": {"name": "Pluck", "category": "Synths", "patch": "Plucks/FM Pluck",
              "octave": 4, "gain_db": 0.0},
    "lead": {"name": "Lead synth", "category": "Synths", "patch": "Leads/Classic Lead 1",
             "octave": 5, "gain_db": -11.5},
    "bells": {"name": "Bells", "category": "Synths", "patch": "Plucks/Bell 1",
              "octave": 5, "gain_db": 0.0},
}

MAJOR = [0, 2, 4, 5, 7, 9, 11]
MINOR = [0, 2, 3, 5, 7, 8, 10]

KEY_NAMES = {
    "major": ["C", "D flat", "D", "E flat", "E", "F", "F sharp", "G", "A flat", "A", "B flat", "B"],
    "minor": ["C", "C sharp", "D", "E flat", "E", "F", "F sharp", "G", "G sharp", "A", "B flat", "B"],
}


def key_name(root, mode):
    return f"{KEY_NAMES[mode][root % 12]} {mode}"


def pitch(degree, octave, root, mode, fold=False):
    """The MIDI note for a step of the scale. Keys above F sharp sit a
    little lower, so changing the key never moves a part far up."""
    scale = MAJOR if mode == "major" else MINOR
    octaves, step = divmod(degree, 7)
    offset = root if root <= 6 else root - 12
    base = 12 * (octave + 1) + offset
    p = base + scale[step] + 12 * octaves
    if fold:
        while p >= base + 12:
            p -= 12
        while p < base - 3:
            p += 12
    return max(0, min(127, p))


# ----- writing loops down -----

LOOPS = []


def _add(loop_id, name, category, sound, bars, notes, fold=False, group=""):
    LOOPS.append({"id": loop_id, "name": name, "category": category, "sound": sound,
                  "bars": bars, "fold": fold, "group": group, "notes": notes})


def _drum_notes(parts):
    """parts: {"kick": "x...x...", ...}, 16 letters a bar: x loud, o
    normal, g soft (a ghost note), . nothing."""
    loud = {"x": 118, "o": 92, "g": 52}
    notes = []
    for drum, steps in parts.items():
        note = drums.KIT[drum][0]
        for i, c in enumerate(steps):
            if c in loud:
                notes.append({"pitch": note, "beat": i / 4, "length": 0.25, "velocity": loud[c]})
    return notes


def _drums(loop_id, name, parts):
    bars = max(len(s) for s in parts.values()) // 16
    _add(loop_id, name, "Drums", "drums", bars, _drum_notes(parts))


_drums("drums-basic", "Basic beat", {
    "kick": "x.......x.x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o.o."})
_drums("drums-four", "Four on the floor", {
    "kick": "x...x...x...x...", "clap": "....x.......x...", "open-hat": "..o...o...o...o.",
    "hat": "g.g.g.g.g.g.g.g."})
_drums("drums-hiphop", "Hip hop beat", {
    "kick": "x......x..x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.ooo."})
_drums("drums-halftime", "Half time", {
    "kick": "x.........x.....", "snare": "........x.......", "hat": "o.o.o.o.o.o.o.o."})
_drums("drums-busy", "Busy hi-hats", {
    "kick": "x.....x...x.....", "snare": "....x.......x...", "hat": "xgogxgogxgogxgog"})
_drums("drums-funk", "Funk", {
    "kick": "x.x....x..x.....x.x.......x.x...",
    "snare": "....x..g.g..x...g...x..g.g..x..g",
    "hat": "ogogogogogogogogogogogogogogogog"})
_drums("drums-break", "Breakbeat", {
    "kick": "x.........x.....x.x.......x.....",
    "snare": "....x.......x.......x.......x...",
    "hat": "o.o.o.o.o.o.o.o.o.o.o.o.o.o.o.o."})
_drums("drums-onedrop", "One drop, reggae", {
    "kick": "........x.......", "rim": "........x.......", "hat": "o.o.o.o.o.o.o.o."})
_drums("drums-soft", "Soft beat", {
    "kick": "x.......x.......", "rim": "....o.......o...", "hat": "g.g.g.g.g.g.g.g."})
_drums("drums-disco", "Disco", {
    "kick": "x...x...x...x...", "snare": "....x.......x...", "open-hat": "..o...o...o...o.",
    "hat": "g.g.g.g.g.g.g.g."})
_drums("drums-trap", "Trap", {
    "kick": "x......x........x.x.....x.......",
    "snare": "........x...............x.......",
    "hat": "o.o.o.o.o.o.ooooo.o.o.o.ogggo.o."})
_drums("drums-ride", "Ride groove", {
    "kick": "x.......x.......", "snare": "....x.......x...", "ride": "x.o.x.o.x.o.x.o."})
_drums("drums-shaker", "Shaker", {"shaker": "xgogxgogxgogxgog"})
_drums("drums-clap", "Claps and shaker", {
    "clap": "....x.......x...", "shaker": "o.o.o.o.o.o.o.o."})
_drums("drums-fill", "Tom fill", {
    "tom-high": "x.o.x.o.........", "tom-low": "........x.o.x.o.", "kick": "x..............."})
_drums("drums-crash", "Crash to start a part", {"crash": "x...............", "kick": "x..............."})

# Chord patterns: the step of the scale each bar's chord is built on.
# In a major key "Pop" is I V vi IV; in a minor key the same steps.
PROGRESSIONS = [
    ("home", "Home", [0, 0]),
    ("two", "Two chords", [0, 3]),
    ("pop", "Pop", [0, 4, 5, 3]),
    ("ballad", "Ballad", [0, 5, 3, 4]),
    ("lift", "Lift", [5, 3, 0, 4]),
]


def _tonal(beats_and_degrees, bar_chords, velocity=96):
    """[(bar, beat, degree from the chord's root, length)], the chord of
    each bar, into notes in steps of the scale."""
    notes = []
    for bar, beat, deg, length in beats_and_degrees:
        notes.append({"degree": bar_chords[bar] + deg, "beat": bar * 4 + beat,
                      "length": length, "velocity": velocity})
    return notes


def _each_bar(chords, pattern):
    return [(bar, beat, deg, length) for bar in range(len(chords)) for beat, deg, length in pattern]


for pid, pname, chords in PROGRESSIONS:
    n = len(chords)
    # Bass
    _add(f"bass-{pid}-eighths", f"{pname} bass, steady eighths", "Bass", "synth-bass", n,
         _tonal(_each_bar(chords, [(b / 2, 0, 0.4) for b in range(8)]), chords, 100), group=pid)
    _add(f"bass-{pid}-fifth", f"{pname} bass, root and fifth", "Bass", "electric-bass", n,
         _tonal(_each_bar(chords, [(0, 0, 1.4), (1.5, 0, 0.5), (2, 4, 1.4), (3.5, -3, 0.5)]), chords, 105),
         group=pid)
    # Keys
    _add(f"keys-{pid}-chords", f"{pname} chords, electric piano", "Keys", "electric-piano", n,
         _tonal(_each_bar(chords, [(0, d, 1.9) for d in (0, 2, 4)] + [(2.5, d, 1.4) for d in (0, 2, 4)]),
                chords, 88),
         fold=True, group=pid)
    # Synths
    _add(f"synth-{pid}-pad", f"{pname} pad", "Synths", "warm-pad", n,
         _tonal(_each_bar(chords, [(0, d, 3.95) for d in (0, 2, 4, 7)]), chords, 80),
         fold=True, group=pid)

_add("bass-pop-octaves", "Pop bass, jumping octaves", "Bass", "synth-bass", 4,
     _tonal(_each_bar([0, 4, 5, 3], [(b / 2, 0 if b % 2 == 0 else 7, 0.35) for b in range(8)]),
            [0, 4, 5, 3], 100), group="pop")
_add("bass-home-walk", "Home bass, walking", "Bass", "electric-bass", 2,
     _tonal([(0, 0, 0, 0.9), (0, 1, 2, 0.9), (0, 2, 4, 0.9), (0, 3, 5, 0.9),
             (1, 0, 7, 0.9), (1, 1, 5, 0.9), (1, 2, 4, 0.9), (1, 3, 2, 0.9)], [0, 0], 100), group="home")

for pid, pname, chords in PROGRESSIONS:
    if pid in ("two", "pop", "lift"):
        _add(f"keys-{pid}-organ", f"{pname} organ, offbeat stabs", "Keys", "organ", len(chords),
             _tonal(_each_bar(chords, [(b + 0.5, d, 0.3) for b in range(4) for d in (0, 2, 4)]), chords, 84),
             fold=True, group=pid)
    if pid in ("pop", "ballad", "lift", "home"):
        up = [0, 2, 4, 7, 4, 2, 0, 2, 4, 7, 9, 7, 4, 2, 4, 7]
        _add(f"synth-{pid}-arp", f"{pname} arpeggio, pluck", "Synths", "pluck", len(chords),
             _tonal(_each_bar(chords, [(i / 4, d, 0.22) for i, d in enumerate(up)]), chords, 90), group=pid)

_add("keys-home-piano", "Home chords, slow", "Keys", "electric-piano", 2,
     _tonal([(0, 0, d, 3.9) for d in (0, 2, 4)] + [(1, 0, d, 3.9) for d in (0, 2, 4, 6)], [0, 0], 82),
     fold=True, group="home")

# Tunes, built on the chord tones of each bar.
_add("synth-pop-melody", "Pop tune, lead synth", "Synths", "lead", 4,
     _tonal([(0, 0, 4, 1), (0, 1, 2, 0.5), (0, 1.5, 4, 0.5), (0, 2, 7, 1.5),
             (1, 0, 4, 1), (1, 1, 2, 1), (1, 2, 0, 2),
             (2, 0, 2, 1), (2, 1, 4, 0.5), (2, 1.5, 2, 0.5), (2, 2, 0, 1.5),
             (3, 0, 4, 1), (3, 1, 2, 1), (3, 2, 1, 2)], [0, 4, 5, 3], 92), group="pop")
_add("synth-ballad-melody", "Ballad tune, bells", "Synths", "bells", 4,
     _tonal([(0, 0, 2, 1.5), (0, 1.5, 4, 0.5), (0, 2, 7, 2),
             (1, 0, 4, 1), (1, 1, 2, 1), (1, 2, 0, 2),
             (2, 0, 4, 1.5), (2, 1.5, 2, 0.5), (2, 2, 0, 2),
             (3, 0, 2, 1), (3, 1, 4, 1), (3, 2, 7, 2)], [0, 5, 3, 4], 86), group="ballad")
_add("synth-lift-melody", "Lift tune, lead synth", "Synths", "lead", 4,
     _tonal([(0, 0, 0, 0.5), (0, 0.5, 2, 0.5), (0, 1, 4, 1), (0, 2.5, 2, 1.5),
             (1, 0, 4, 1), (1, 1, 2, 0.5), (1, 1.5, 0, 2.5),
             (2, 0, 4, 0.5), (2, 0.5, 7, 0.5), (2, 1, 4, 1), (2, 2.5, 2, 1.5),
             (3, 0, 0, 1), (3, 1, 2, 1), (3, 2, 4, 2)], [5, 3, 0, 4], 92), group="lift")
_add("synth-home-bells", "Home tune, bells", "Synths", "bells", 2,
     _tonal([(0, 0, 0, 1), (0, 1, 2, 1), (0, 2, 4, 1), (0, 3, 2, 1),
             (1, 0, 7, 1.5), (1, 1.5, 4, 0.5), (1, 2, 2, 2)], [0, 0], 80), group="home")

BY_ID = {loop["id"]: loop for loop in LOOPS}


def in_category(category):
    return [loop for loop in LOOPS if loop["category"] == category]


def describe(loop):
    """What the screen reader says for a loop in the list."""
    bars = loop["bars"]
    follows = "follows the song's tempo" if loop["category"] == "Drums" else "follows the song's tempo and key"
    return f"{loop['name']}. {bars} bar{'s' if bars != 1 else ''}, {follows}."


def realise(loop, root, mode):
    """The loop's notes as MIDI notes in the song's key."""
    sound = SOUNDS.get(loop["sound"], {})
    octave = sound.get("octave", 4)
    out = []
    for n in loop["notes"]:
        if "degree" in n:
            p = pitch(n["degree"], octave, root, mode, loop.get("fold", False))
        else:
            p = n["pitch"]
        out.append({"pitch": p, "beat": n["beat"], "length": n["length"], "velocity": n["velocity"]})
    return out


def engine_sound(sound_id, drums_dir, surge_patches):
    """What the engine needs to make the sound: the drum kit for drums,
    Surge XT with the patch for the others."""
    sound = SOUNDS.get(sound_id) or SOUNDS["electric-piano"]
    if sound_id == "drums":
        return drums.sound(drums_dir)
    patch = os.path.join(surge_patches, sound["patch"] + ".fxp") if surge_patches else ""
    if not patch or not os.path.exists(patch):
        return {"kind": "synth"}
    return {"kind": "plugin", "plugin": "Surge XT", "patch": patch}
