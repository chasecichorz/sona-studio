"""Touch pads: drum pads, the XY pad and the notes pad, played with the
fingers on a touchscreen, with the mouse or with the keys. No window here,
so the tests can try it all; ui_touch.py is the window, engine/touchfx.h
the Touch effects the XY pad plays.

Drum pads      16 pads (4 by 4). On a drum track each is a drum; on a
               track with an instrument each is a note of the song's
               scale, from its root, upwards. Pad 1 is at the bottom left,
               as on a drum machine. A pad struck higher up is louder;
               a touchscreen that tells how hard it is pressed gives the
               loudness instead.
XY pad         one finger on a square: across (X) and up (Y) are two
               settings. At first the Touch effects' filter: X how open
               it is, Y how much it rings. Echo, Beat repeat and Gate are
               the other effects; any setting of the track's sound or of
               an effect can be chosen for X and for Y instead. Lifting
               the finger goes back to where it started, or holds.
Notes pad      two rows of 8 notes of the song's scale; a finger sliding
               along a row plays each note it comes to.

The keys, in the window:
    Drum pads  1 2 3 4 / Q W E R / A S D F / Z X C V, the top row of keys
               the top row of pads (pads 13 to 16) and Z X C V pads 1 to 4
    Notes pad  A S D F G H J K the lower row, Q W E R T Y U I the upper
               row; Z and X an octave down and up
    XY pad     the arrow keys move the point while they are held (with
               Shift, slower; with Control, faster); letting go of them is
               lifting the finger
"""

from . import notes as note_words, scales

COLUMNS = 4
ROWS = 4
PADS = COLUMNS * ROWS

# The drum pads on a drum track: (General MIDI note, the pad's words), from
# pad 1 (bottom left). Sona Studio's own kit has eleven drums; for the
# other five it plays the drum nearest (midifile.DRUM_NEAREST).
DRUM_PADS = [36, 38, 42, 46, 39, 37, 45, 48, 49, 51, 70, 44, 47, 54, 56, 53]
GM_DRUM_WORDS = {44: "pedal hi-hat", 47: "middle tom", 54: "tambourine", 56: "cowbell", 53: "ride bell"}

# The keys of the drum pads, from pad 1: bottom row of keys first.
DRUM_KEYS = ["z", "x", "c", "v", "a", "s", "d", "f", "q", "w", "e", "r", "1", "2", "3", "4"]
# The notes pad: lower row, then upper row.
NOTE_KEYS = ["a", "s", "d", "f", "g", "h", "j", "k", "q", "w", "e", "r", "t", "y", "u", "i"]
NOTE_COLUMNS = 8

LOUDEST, SOFTEST = 127, 36


# ----- drum pads -----

def own_kit(track):
    """True for a drum track with Sona Studio's own kit."""
    inst = (track or {}).get("instrument") or {}
    return inst.get("kind") in (None, "sona")


def drum_pads(track):
    """[(pitch, words)] for the 16 pads of a drum track."""
    from . import sampler
    custom = sampler.pad_names(track)
    if custom is not None:
        return [(pitch, custom.get(pitch) or f"pad {k + 1}, empty") for k, pitch in enumerate(DRUM_PADS)]
    from .midifile import DRUM_NEAREST
    own = own_kit(track)
    out = []
    for pitch in DRUM_PADS:
        if pitch in GM_DRUM_WORDS:
            if own:
                near = DRUM_NEAREST.get(pitch, pitch)
                out.append((near, f"{GM_DRUM_WORDS[pitch]} (Sona Studio's kit plays its "
                                  f"{note_words.drum_name(near)})"))
            else:
                out.append((pitch, GM_DRUM_WORDS[pitch]))
        else:
            out.append((pitch, note_words.drum_name(pitch)))
    return out


def scale_notes(song, count, low_octave=3):
    """count notes of the song's scale, from its root in low_octave up."""
    root, sid = scales.of(song)
    steps = scales.steps_of(sid)
    out = []
    k = 0
    while len(out) < count:
        pitch = 12 * (low_octave + 1) + root + 12 * (k // len(steps)) + steps[k % len(steps)]
        if pitch > 127:
            break
        out.append(pitch)
        k += 1
    return out


def note_pads(song, count=PADS, low_octave=3):
    """[(pitch, words)]: notes of the song's scale, named."""
    flats = note_words.uses_flats(song.root, song.mode)
    return [(p, note_words.note_name(p, flats)) for p in scale_notes(song, count, low_octave)]


def pads_for(song, track, low_octave=3):
    """The 16 drum pads of the track the window plays."""
    from .parts import is_drums
    if track is not None and is_drums(track["sound"]):
        return drum_pads(track)
    return note_pads(song, PADS, low_octave)


def notes_pad(song, low_octave=4):
    """The 16 notes of the notes pad: two rows of 8 notes of the scale, the
    upper row an octave above the lower."""
    lower = scale_notes(song, NOTE_COLUMNS, low_octave)
    upper = [p + 12 for p in lower if p + 12 <= 127]
    flats = note_words.uses_flats(song.root, song.mode)
    return [(p, note_words.note_name(p, flats)) for p in lower + upper]


def pad_words(k, words, count=PADS):
    """'Pad 1, kick': what the screen reader says for a pad."""
    return f"Pad {k + 1}, {words}"


def grid_place(k, columns=COLUMNS, rows=ROWS):
    """(column, row from the top) of pad k, pad 1 at the bottom left."""
    return k % columns, rows - 1 - k // columns


def pad_at(column, row, columns=COLUMNS, rows=ROWS):
    """The pad at a column and a row (from the top)."""
    return (rows - 1 - row) * columns + column


def key_pad(key, keys):
    """The pad a key plays (key: its lower-case name), or None."""
    try:
        return keys.index(key)
    except ValueError:
        return None


# ----- how loud -----

def velocity_at(y, pressure=None):
    """How hard a pad is struck: from the pressure a touchscreen gives (0
    to 1), else from where it was struck, y from 0 (the top of the pad,
    loudest) to 1 (the bottom, softest)."""
    if pressure is not None and pressure > 0:
        v = SOFTEST + (LOUDEST - SOFTEST) * min(1.0, max(0.0, float(pressure)))
    else:
        v = LOUDEST - (LOUDEST - SOFTEST) * min(1.0, max(0.0, float(y)))
    return int(round(min(LOUDEST, max(1, v))))


# ----- the XY pad -----

# The Touch effects (engine/touchfx.h): each effect, its words, its X and
# Y (the settings' ids), and the point it rests at (x, y, each 0 to 1).
EFFECTS = [
    ("filter", "Filter sweep", "cutoff", "resonance", (1.0, 0.0)),
    ("echo", "Echo", "echotime", "echo", (0.5, 0.0)),
    ("repeat", "Beat repeat", "repeatlength", "repeat", (0.5, 0.0)),
    ("gate", "Gate", "gaterate", "gate", (0.5, 0.0)),
]
EFFECT_IDS = [e[0] for e in EFFECTS]
EFFECT_WORDS = {e[0]: e[1] for e in EFFECTS}
TOUCHFX = "touchfx"
TOUCHFX_NAME = "Touch effects"

# Each setting of the Touch effects: its words, and how many places it has
# (0: it moves smoothly).
TOUCHFX_PARAMS = {
    "cutoff": ("filter", 0), "resonance": ("resonance", 0), "echo": ("echo", 0),
    "echotime": ("echo time", 4), "repeat": ("beat repeat", 0), "repeatlength": ("repeat length", 4),
    "gate": ("gate", 0), "gaterate": ("gate speed", 4),
}
TOUCHFX_NEUTRAL = {"cutoff": 1.0, "resonance": 0.0, "echo": 0.0, "repeat": 0.0, "gate": 0.0}
CHOICE_WORDS = {
    "echotime": ["a quarter note", "a dotted eighth note", "an eighth note", "a sixteenth note"],
    "repeatlength": ["a beat", "half a beat", "a sixteenth note", "a thirty-second note"],
    "gaterate": ["quarter notes", "eighth notes", "sixteenth notes", "thirty-second notes"],
}

LIFT_MODES = ("return", "hold")
LIFT_WORDS = {"return": "Lifting the finger goes back to the start", "hold": "Lifting the finger holds"}

KEY_STEP = 0.02         # the arrow keys move the point this much each time (a key held repeats)
FINE_STEP = 0.005       # with Shift
COARSE_STEP = 0.1       # with Control


def clamp(v):
    return min(1.0, max(0.0, float(v)))


def percent(v):
    return int(round(clamp(v) * 100))


def touchfx_value_words(param, v):
    """'60 percent', 'an eighth note': a Touch effects setting's value."""
    places = CHOICE_WORDS.get(param)
    if places:
        return places[int(round(clamp(v) * (len(places) - 1)))]
    return f"{percent(v)} percent"


def axis_words(axis, v):
    """'cutoff 60 percent': one axis, named and with its value. axis:
    {"name", "param", "touchfx": bool}."""
    if axis.get("touchfx"):
        name = TOUCHFX_PARAMS.get(axis["param"], (axis.get("name", "setting"), 0))[0]
        if axis["param"] == "cutoff":
            name = "cutoff"
        return f"{name} {touchfx_value_words(axis['param'], v)}"
    return f"{axis.get('name', 'setting')} {percent(v)} percent"


def values_words(x_axis, y_axis, x, y):
    """What the XY pad says on request: 'cutoff 60 percent, resonance 30 percent'."""
    return f"{axis_words(x_axis, x)}, {axis_words(y_axis, y)}"


def effect_axes(effect):
    """(X axis, Y axis, the resting point) of one of the Touch effects."""
    for eid, words, x, y, rest in EFFECTS:
        if eid == effect:
            return ({"param": x, "name": TOUCHFX_PARAMS[x][0], "touchfx": True},
                    {"param": y, "name": TOUCHFX_PARAMS[y][0], "touchfx": True}, rest)
    raise KeyError(effect)


def stepped(v, by):
    return clamp(v + by)


def key_move(x, y, key, shift=False, ctrl=False):
    """The point after an arrow key: (x, y). Up is more (Y grows upwards)."""
    step = FINE_STEP if shift else COARSE_STEP if ctrl else KEY_STEP
    if key in ("Left", "KP_Left"):
        return stepped(x, -step), y
    if key in ("Right", "KP_Right"):
        return stepped(x, step), y
    if key in ("Up", "KP_Up"):
        return x, stepped(y, step)
    if key in ("Down", "KP_Down"):
        return x, stepped(y, -step)
    return x, y


def point_from(px, py, width, height):
    """The XY point (0 to 1 each, Y upwards) for a place on the square."""
    if width <= 0 or height <= 0:
        return 0.5, 0.5
    return clamp(px / width), clamp(1.0 - py / height)


# ----- the Touch effects in the song -----

def find_touchfx(song, track_index):
    """The Touch effects of a track (or of the whole song: None), or None."""
    from . import sounds
    if track_index is not None and not 0 <= track_index < len(song.tracks):
        return None
    for e in sounds.effects_of(song, track_index):
        if e.get("kind") == "builtin" and e.get("type") == TOUCHFX:
            return e
    return None


def ensure_touchfx(song, track_index):
    """The Touch effects of a track or the whole song, added (last) if it
    has none: (effect, words, or '' when it was there)."""
    from . import sounds
    e = find_touchfx(song, track_index)
    if e is not None:
        return e, ""
    uid, words = sounds.add_effect(song, track_index, {"kind": "builtin", "type": TOUCHFX, "name": TOUCHFX_NAME})
    return find_touchfx(song, track_index), words


# ----- what the window says -----

HELP = ("Touch pads. Alt+D drum pads, Alt+X the XY pad, Alt+N the notes pad, Alt+B pads and XY pad together. "
        "Drum pads: 1 2 3 4, Q W E R, A S D F, Z X C V play the pads, top row to bottom row; pad 1 is Z, at the "
        "bottom left. Higher up in a pad is louder. Comma and period: softer and louder from the keys. "
        "Notes pad: A to K the lower row, Q to I the upper row, Z and X an octave down and up; slide a finger "
        "along a row to play each note. XY pad: the arrow keys move the point while they are held (Shift "
        "slower, Control faster), letting go is lifting the finger. Slash, or a tap with a second finger, says "
        "where the point is. Alt+E the effect, Alt+A and Alt+P choose the settings across and up, Alt+L what "
        "lifting the finger does, Alt+O on this track or the whole song. Control+R records what you play into the track, and the XY pad's moves as automation; "
        "Space or Control+R stops. Space plays the song or stops it. F11 fills the screen. Escape closes.")


def record_words(recording):
    return ("Recording what you play on the pads, and the XY pad's moves as automation. Space stops."
            if recording else "Recording stopped.")
