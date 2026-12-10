"""A short demo for each kind of instrument, written as notes.

The Sounds window plays a sound with the track's own notes, so you hear
your song with it; on an empty or sparse track that shows little. Then (or
when the person chose "Hear its demo", D) it plays a demo made for that
kind of instrument, in the song's key, at the song's tempo:

    chords   pianos, keys, organs, pads, choirs, accordions: four chords
    bass     basses: a bass line under the same chords
    melody   leads, strings, brass, reeds, flutes, guitars, bells: a tune
    drums    drum kits: a groove on the General MIDI drum keys
    neutral  anything else (an unknown plugin): chords, then a short tune

What kind an instrument is comes from the kind it is listed under in the
Sounds window ("Real instruments: Bass", "Surge XT: Leads", "Sampled
instruments: Guitars") or from its name.

No window here.
"""

import json
import os

from . import loops

ROLES = ("chords", "bass", "melody", "drums", "neutral")

# Words in a kind's label or an instrument's name, and what they mean. The
# first that matches counts, so the more particular ones come first.
_WORDS = [
    ("drums", ("drum kit", "drums")),
    ("bass", ("bass",)),
    ("neutral", ("sound effects", "synth effects", "effect", "fx", "percussive", "rhythm", "sequence",
                 "atmosphere", "texture", "noise", "drone", "chiptune")),
    ("chords", ("piano", "keys", "organ", "pad", "choir", "ensemble", "accordion", "chord", "polysynth",
                "harpsichord", "clavinet", "electric piano", "stab", "rhodes")),
    ("melody", ("lead", "string", "violin", "viola", "cello", "brass", "trumpet", "trombone", "horn", "tuba",
                "reed", "sax", "oboe", "clarinet", "bassoon", "flute", "piccolo", "recorder", "ocarina", "pipe",
                "woodwind", "wind", "guitar", "ukulele", "pluck", "bell", "mallet", "marimba", "xylophone",
                "glockenspiel", "vibraphone", "tuned percussion", "chromatic percussion", "harp", "kalimba",
                "hang", "world", "ethnic", "bagpipe", "voice", "vox", "whistle", "sitar", "banjo", "koto",
                "glass", "timpani", "arp", "chime")),
]

# Sona Studio's own sounds, by what they are.
_OWN = {"drums": "drums", "electric-bass": "bass", "synth-bass": "bass", "electric-piano": "chords",
        "organ": "chords", "warm-pad": "chords", "pluck": "melody", "lead": "melody", "bells": "melody"}

# Fewer notes than this on the track, and the demo shows more.
ENOUGH_NOTES = 6


def role_of(kind_label="", instrument=None, track_sound=None):
    """What kind of demo suits a sound: one of ROLES."""
    if track_sound == "drums":
        return "drums"
    inst = instrument or {}
    if inst.get("kind") == "sona":
        return _OWN.get(inst.get("sound"), "neutral")
    if not instrument and track_sound in _OWN:
        return _OWN[track_sound]
    # The group a program or preset is in says most ("Bass", "Pads": a
    # ZynAddSubFX bank, the folder of one of Odin 2's sounds), then the kind
    # and the name. (A bassoon is not a bass.)
    group = inst.get("group") or ""
    if not group and isinstance(inst.get("preset"), str):
        group = os.path.basename(os.path.dirname(inst["preset"]))
    texts = [str(t or "").lower().replace("bassoon", "oboe") for t in (group, kind_label, inst.get("name"))]
    for text in texts:
        for role, words in _WORDS:
            if any(w in text for w in words):
                return role
    return "neutral"


# Scale steps of the chords (from the key's root), major and minor:
# I V vi IV, and i VI III VII.
_PROGRESSION = {"major": [(0, 4, 7), (7, 11, 14), (9, 12, 16), (5, 9, 12)],
                "minor": [(0, 3, 7), (8, 12, 15), (3, 7, 10), (10, 14, 17)]}
_SCALE = {"major": [0, 2, 4, 5, 7, 9, 11, 12, 14], "minor": [0, 2, 3, 5, 7, 8, 10, 12, 14]}
# A tune, as (scale step, beat, length): two bars.
_TUNE = [(0, 0, 0.5), (2, 0.5, 0.5), (4, 1, 1), (5, 2, 0.5), (4, 2.5, 0.5), (2, 3, 1),
         (3, 4, 0.5), (4, 4.5, 0.5), (5, 5, 0.5), (7, 5.5, 0.5), (6, 6, 0.5), (4, 6.5, 0.5), (7, 7, 1)]


def _base(root, octave):
    return 12 * (octave + 1) + (root % 12)


def _chords(root, mode, octave=4, beats=8):
    out = []
    each = beats / 4
    for i, chord in enumerate(_PROGRESSION[mode]):
        for step in chord:
            out.append({"pitch": _base(root, octave) + step, "beat": i * each, "length": each - 0.1, "velocity": 84})
    return out


def _bass(root, mode, octave=2):
    out = []
    for i, chord in enumerate(_PROGRESSION[mode]):
        low = _base(root, octave) + chord[0] % 12
        for beat, length, up in ((0, 0.9, 0), (1, 0.4, 0), (1.5, 0.4, 12)):
            out.append({"pitch": low + up, "beat": i * 2 + beat, "length": length, "velocity": 100})
    return out


def _melody(root, mode, octave=4, start=0.0, bars=2):
    scale = _SCALE[mode]
    notes = [{"pitch": _base(root, octave) + scale[step], "beat": start + beat, "length": length - 0.05,
              "velocity": 92} for step, beat, length in _TUNE]
    return [n for n in notes if n["beat"] < start + bars * 4]


def _drums():
    out = []
    for bar in range(2):
        b = bar * 4
        for beat in (0, 2.5):
            out.append({"pitch": 36, "beat": b + beat, "length": 0.25, "velocity": 110})       # kick
        for beat in (1, 3):
            out.append({"pitch": 38, "beat": b + beat, "length": 0.25, "velocity": 105})       # snare
        for i in range(8):
            out.append({"pitch": 42, "beat": b + i * 0.5, "length": 0.2, "velocity": 70 + 15 * (i % 2 == 0)})
    out.append({"pitch": 46, "beat": 7.5, "length": 0.5, "velocity": 90})                    # open hi-hat
    out.append({"pitch": 49, "beat": 0, "length": 1, "velocity": 90})                        # crash
    return out


def phrase(role, root=0, mode="major", octave=None):
    """The demo: (notes, beats), two bars."""
    mode = mode if mode in _PROGRESSION else "major"
    if role == "drums":
        return _drums(), 8
    if role == "bass":
        return _bass(root, mode, 2 if octave is None else octave), 8
    if role == "chords":
        return _chords(root, mode, 4 if octave is None else octave), 8
    if role == "melody":
        return _melody(root, mode, 4 if octave is None else octave), 8
    return _chords(root, mode, 4 if octave is None else octave, beats=4) + \
        _melody(root, mode, 4 if octave is None else octave, start=4, bars=1), 8


def track_notes(song, track):
    """How many notes the track's loops and parts have (not recorded sound)."""
    n = 0
    for item in track.get("items", []):
        lp = item["loop"]
        if lp.get("kind") != "audio":
            try:
                n += len(loops.realise(lp, song.root, song.mode))
            except (KeyError, TypeError, ValueError):
                pass
    return n


def use_demo(choice, song, track):
    """Whether a sound is heard with its demo: when that is the choice, and
    when the track has too few notes to show it."""
    return choice == "demo" or track is None or track_notes(song, track) < ENOUGH_NOTES


# ----- the choice, kept -----

def choice_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "hearing.json")


def load_choice(path=None):
    """"track" (hear a sound with the track's notes, the demo when there
    are too few) or "demo" (always the demo)."""
    try:
        with open(path or choice_path(), encoding="utf-8") as f:
            got = json.load(f).get("hear")
        return got if got in ("track", "demo") else "track"
    except (OSError, ValueError, AttributeError):
        return "track"


def save_choice(choice, path=None):
    path = path or choice_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"hear": choice}, f)
    except OSError:
        pass


def choice_words(choice):
    if choice == "demo":
        return "Hear its demo: each sound plays a short demo made for its kind of instrument."
    return ("Hear it with your track's notes: each sound plays what this track plays, or its demo when the "
            "track has too few notes.")
