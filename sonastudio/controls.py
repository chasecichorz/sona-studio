"""MIDI controls: the knobs, sliders and buttons of a MIDI controller that
were given a job ("MIDI learn"). No window here, so the tests can try it
all; the engine's side is engine/controls.h.

A control is known by what it sends:

    {"kind": "cc", "channel": 1, "number": 74, "device": "Launchkey"}
        a knob, a slider, or a button that sends a controller number
    {"kind": "note", "channel": 10, "number": 36, "device": "..."}
        a key or a pad (for buttons only)

"device" is the name of the controller it was learned on. It is there for
the words only: the same number on the same channel does the job whichever
controller sends it, so a song works with another controller too.

Knobs that turn a setting are kept with the song, on what they turn:

    track["controls"]   the settings of the track's instrument
    effect["controls"]  the settings of an effect, of a track or of the
                        whole song

each a list of controls with "param" (the setting's own id, as the engine
gives it in "params": it stays the same from one run to the next) and
"name" (the setting's name, for the words). The lists are only there, and
only written to the song file, when they hold something. A knob has one
job, and a setting one knob.

Buttons for what the program does (play and stop, record, the click, go
to the start) are the person's, not the song's: Program, a small file in
the settings folder, so they work in every song.

"where" names what a setting belongs to, as in sounds.keep_state:
("track", index) for a track's instrument, ("effect", index or None, uid)
for an effect.
"""

import json
import os

from . import notes, sounds

# What the program does, in the order the MIDI controls window shows it:
# (id, its name, what a button "now" does).
ACTIONS = [
    ("play_stop", "Play and stop", "plays and stops the song"),
    ("record", "Record", "starts and ends recording"),
    ("click", "Click on and off", "turns the click on and off"),
    ("start", "Go to the start", "goes to the start of the song"),
]
ACTION_NAMES = {a: name for a, name, _does in ACTIONS}
ACTION_DOES = {a: does for a, _name, does in ACTIONS}

FORMAT = "sona-studio-midi-controls"


# ----- a control, and its words -----

def read_source(data, kinds=("cc", "note")):
    """A control from a file or from the engine; None if it is not one."""
    if not isinstance(data, dict) or data.get("kind") not in kinds:
        return None
    channel, number = data.get("channel", 1), data.get("number")
    for value in (channel, number):
        if isinstance(value, bool) or not isinstance(value, int):
            return None
    if not (1 <= channel <= 16 and 0 <= number <= 127):
        return None
    source = {"kind": data["kind"], "channel": channel, "number": number}
    if isinstance(data.get("device"), str) and data["device"].strip():
        source["device"] = data["device"].strip()
    return source


MODES = ("endless", "endless-64")


def knob_kind(values):
    """What a knob sent while it was being learned (the engine keeps what
    it sends for a moment): "" for a knob that turns to a place, "endless"
    or "endless-64" for an endless one (a rotary encoder), which sends how
    far it was turned: the same small numbers again and again (1, 1, 2 one
    way and 127 or 65 the other), or numbers just over and under 64. A
    knob that turns to a place sends each place once, one after another."""
    vals = [v for v in values or [] if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 127]
    if not vals:
        return ""
    repeats = any(a == b for a, b in zip(vals, vals[1:]))
    low = all(1 <= v <= 15 or v >= 113 for v in vals)
    centred = all(49 <= v <= 79 and v != 64 for v in vals)
    signed = all(1 <= v <= 15 or 65 <= v <= 79 for v in vals)
    steady = len(vals) >= 3 and (all(a < b for a, b in zip(vals, vals[1:])) or
                                 all(a > b for a, b in zip(vals, vals[1:])))
    if len(vals) == 1:
        # One click alone: only the numbers endless knobs send for a click.
        return "endless" if vals[0] in (1, 127) else "endless-64" if vals[0] in (63, 65) else ""
    if not repeats and steady:
        return ""
    if low or (signed and not centred):
        return "endless"
    if centred:
        return "endless-64"
    if repeats and all(v < 64 for v in vals):
        return "endless"
    return ""


def same(a, b):
    """Whether two controls are the same one (whatever they were learned on)."""
    return bool(a and b) and all(a.get(k) == b.get(k) for k in ("kind", "channel", "number"))


def control_words(source, button=False, capital=False, device=False):
    """'knob 74', 'button 41', 'the key C 2'; a channel that is not the
    first is said, and the controller's name when asked for."""
    if source["kind"] == "note":
        words = f"the key {notes.note_name(source['number'])}"
    else:
        words = f"{'button' if button else ('endless knob' if source.get('mode') in MODES else 'knob')} {source['number']}"
    if source.get("channel", 1) != 1:
        words += f", channel {source['channel']},"
    if device and source.get("device"):
        words += f" on {source['device']}"
    words = words.rstrip(",")
    return words[0].upper() + words[1:] if capital else words


# ----- knobs for settings, kept with the song -----

def read_list(data):
    """The knobs of an instrument or an effect from a song file."""
    out = []
    for item in data if isinstance(data, list) else []:
        source = read_source(item, kinds=("cc",))
        if source is None or not isinstance(item.get("param"), str) or not item["param"]:
            continue
        if any(same(source, other) or other["param"] == item["param"] for other in out):
            continue
        source["param"] = item["param"]
        source["name"] = str(item.get("name") or "a setting")
        if item.get("mode") in MODES:
            source["mode"] = item["mode"]
        out.append(source)
    return out


def read_effects(effects, data):
    """Gives the effects read from a song file (sounds.read_effects) the
    knobs the file has for them. The two lists go together one for one
    unless the file is damaged; then the knobs are left out."""
    if not isinstance(data, list) or len(data) != len(effects):
        return
    for effect, raw in zip(effects, data):
        found = read_list(raw.get("controls")) if isinstance(raw, dict) else []
        if found:
            effect["controls"] = found
        else:
            effect.pop("controls", None)


def holder(song, where):
    """What holds the list of knobs: the track (for its instrument) or
    the effect. None when it is not there any more."""
    if where[0] == "track":
        return song.tracks[where[1]] if 0 <= where[1] < len(song.tracks) else None
    if where[1] is not None and not 0 <= where[1] < len(song.tracks):
        return None
    for effect in (song.effects if where[1] is None else song.tracks[where[1]].get("effects") or []):
        if effect["uid"] == where[2]:
            return effect
    return None


def owner_words(song, where):
    """'Electric piano', 'Echo on Electric piano', 'Reverb on the whole song'."""
    if where[0] == "track":
        return song.tracks[where[1]]["name"]
    effect = holder(song, where)
    return f"{effect['name'] if effect else 'An effect'} on {sounds.owner_words(song, where[1])}"


def every(song):
    """Every knob of the song: [(where, the knob)], the tracks in order
    (the instrument, then the effects), then the whole song's effects."""
    out = []
    for i, track in enumerate(song.tracks):
        out += [(("track", i), b) for b in track.get("controls") or []]
        for effect in track.get("effects") or []:
            out += [(("effect", i, effect["uid"]), b) for b in effect.get("controls") or []]
    for effect in song.effects:
        out += [(("effect", None, effect["uid"]), b) for b in effect.get("controls") or []]
    return out


def find_source(song, source):
    """What a control turns in this song: (where, the knob), or None."""
    for where, b in every(song):
        if same(b, source):
            return where, b
    return None


def find_setting(song, where, param):
    """The knob that turns a setting, or None."""
    h = holder(song, where)
    for b in (h.get("controls") or []) if h else []:
        if b["param"] == param:
            return b
    return None


def _take(song, where, binding):
    h = holder(song, where)
    if h is None:
        return
    h["controls"] = [b for b in h.get("controls") or [] if b is not binding]
    if not h["controls"]:
        del h["controls"]


def setting_words(song, where, binding):
    return f"{binding['name']} of {owner_words(song, where)}"


def bind(song, where, param, source):
    """A control that was learned is given a setting: param is {"id",
    "name"}, as the engine's "params" has it. It leaves whatever it turned
    before, and another knob the setting had goes. Returns the words."""
    if holder(song, where) is None:
        return "That is not there any more."
    name = str(param.get("name") or "a setting").strip()
    new = {"kind": "cc", "channel": source.get("channel", 1), "number": source["number"],
           "param": str(param["id"]), "name": name}
    if source.get("device"):
        new["device"] = source["device"]
    if source.get("mode") in MODES:
        new["mode"] = source["mode"]
    before = find_source(song, source)
    same_job = before is not None and before[0] == where and before[1]["param"] == new["param"]
    left = "" if before is None or same_job else f" It no longer turns {setting_words(song, *before)}."
    song.change(f"give {control_words(source)} to {name} of {owner_words(song, where)}")
    if before is not None:
        _take(song, *before)
    old = find_setting(song, where, new["param"])
    if old is not None:
        _take(song, where, old)
    holder(song, where).setdefault("controls", []).append(new)
    return f"{control_words(source, capital=True, device=True)} now turns {name}.{left}"


def unbind(song, where, binding):
    """Takes a knob away from its setting. Returns the words."""
    if holder(song, where) is None or binding is None:
        return "No knob is set for it."
    words = control_words(binding)
    song.change(f"take {words} away from {setting_words(song, where, binding)}")
    found = find_setting(song, where, binding["param"])
    if found is not None:
        _take(song, where, found)
    return f"{words[0].upper() + words[1:]} no longer turns {setting_words(song, where, binding)}."


def binding_id(song, where, binding):
    """What the engine knows a knob by: its track, its effect, its setting."""
    track = song.tracks[where[1]]["id"] if where[1] is not None else ""
    return f"{track}/{where[2] if where[0] == 'effect' else ''}/{binding['param']}"


def lines(song, missing=()):
    """The song's knobs as the MIDI controls window lists them:
    [((where, the knob), 'Knob 74: Electric piano, Filter Cutoff')].
    missing: the ids of knobs whose setting the engine did not find (the
    track was given another sound, or the plugin is not on this computer);
    their lines say so."""
    out = []
    for where, b in every(song):
        words = f"{control_words(b, capital=True)}: {owner_words(song, where)}, {b['name']}"
        if binding_id(song, where, b) in missing:
            words += ", which is not there now"
        out.append(((where, b), words))
    return out


def suffix(song, where, param):
    """Added to a setting's line in the Settings window: ', knob 74'."""
    b = find_setting(song, where, param)
    return f", {control_words(b)}" if b else ""


def keep_knob_state(song, where, state):
    """After a knob stopped moving: the plugin's whole state (from the
    engine) is kept with the song, as the Settings window keeps it when
    it closes. Knob after knob on the same instrument or effect, with
    nothing else in between, is one thing to undo. Returns True if the
    song changed."""
    h = holder(song, where)
    if h is None or not state:
        return False
    run = getattr(song, "knob_run", None)
    key = (where[0], h.get("id") or h.get("uid"))
    if run and run[0] == key and song.undo_stack and song.undo_stack[-1] is run[1] and not song.redo_stack:
        target = h.get("instrument") if where[0] == "track" else h
        if isinstance(target, dict) and target.get("state"):
            if target["state"] != state:
                target["state"] = state
                song.changed = True
                return True
            return False
    if sounds.keep_state(song, where, state) is None:
        return False
    song.knob_run = (key, song.undo_stack[-1])
    return True


# ----- for the engine -----

def switched_off(song, where):
    """Whether what a knob turns is switched off because it crashed
    (guard.py). The plugin is not in the engine then, and for a track's
    instrument another sound stands in for it."""
    if where[0] == "track":
        track = song.tracks[where[1]] if 0 <= where[1] < len(song.tracks) else None
        return bool(track) and bool((track.get("instrument") or {}).get("crashed"))
    return bool((holder(song, where) or {}).get("crashed"))


def set_aside(song):
    """The ids of the knobs that are not given to the engine because what
    they turn is switched off (the MIDI controls window says of them, too,
    that their setting is not there now)."""
    return [binding_id(song, where, b) for where, b in every(song) if switched_off(song, where)]


def engine_bindings(song, program=None):
    """The whole list the engine is given ("controls"): the program's
    buttons first, then the song's knobs. A control that is one of the
    program's buttons is that, whatever a song says. The knobs of a plugin
    that is switched off because it crashed are left out: they must not
    turn settings of the sound that stands in for it."""
    out, taken = [], []
    for action, source in (program.actions.items() if program else []):
        out.append({"id": f"action:{action}", "kind": source["kind"], "channel": source["channel"],
                    "number": source["number"], "action": action})
        taken.append(source)
    for where, b in every(song):
        if any(same(b, t) for t in taken) or switched_off(song, where):
            continue
        entry = {"kind": "cc", "channel": b["channel"], "number": b["number"], "param": b["param"]}
        if b.get("mode") in MODES:
            entry["mode"] = b["mode"]
        if where[1] is not None:
            entry["track"] = song.tracks[where[1]]["id"]
        if where[0] == "effect":
            entry["effect"] = where[2]
        entry["id"] = binding_id(song, where, b)
        out.append(entry)
    return out


# ----- buttons for what the program does, kept for the person -----

def program_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "midi-controls.json")


class Program:
    """The buttons for play and stop, record, the click and go to the
    start: {action: control}, kept in a small file."""

    def __init__(self, path=None):
        self.path = path
        self.actions = {}
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = None
            if isinstance(data, dict) and data.get("format") == FORMAT and isinstance(data.get("actions"), dict):
                for action, _name, _does in ACTIONS:
                    source = read_source(data["actions"].get(action))
                    if source is not None and self.find(source) is None:
                        self.actions[action] = source

    def save(self):
        """True if it was written (or there is no file to write)."""
        if not self.path:
            return True
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"format": FORMAT, "version": 1, "actions": self.actions}, f, indent=1)
                f.write("\n")
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def find(self, source):
        """The action a control does, or None."""
        for action, s in self.actions.items():
            if same(s, source):
                return action
        return None

    def line(self, action):
        """'Play and stop: button 41 on Launchkey', 'Record: not set'."""
        source = self.actions.get(action)
        if source is None:
            return f"{ACTION_NAMES[action]}: not set"
        return f"{ACTION_NAMES[action]}: {control_words(source, button=True, device=True)}"

    def set(self, action, source):
        """A button that was learned is given a job; it leaves the job it
        had. Returns the words."""
        source = dict(source)
        had = self.find(source)
        left = ""
        if had is not None and had != action:
            del self.actions[had]
            left = f" It is no longer the button for {ACTION_NAMES[had]}."
        self.actions[action] = source
        kept = "" if self.save() else " It could not be kept for next time: the settings folder can't be written."
        return f"{control_words(source, button=True, capital=True, device=True)} now {ACTION_DOES[action]}.{left}{kept}"

    def clear(self, action):
        source = self.actions.pop(action, None)
        if source is None:
            return f"No button is set for {ACTION_NAMES[action]}."
        self.save()
        return f"{control_words(source, button=True, capital=True)} no longer {ACTION_DOES[action]}."
