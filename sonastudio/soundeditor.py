"""Sona Sound Editor's commands, in one list: its menu bar, its key list
(Shift+F1) and its keys are all made from it, so they can't drift apart.
No window here, so the tests can read it all; the window is the program
sona-sound-editor, and what each command does to the sound is in
sounddoc.py.

A command: (id, menu, label, keys, kind, group). kind "do" or "check" (on
or off, a check line in the menu); lines with another group number have a
line between them. The first key is shown in the menu.

The access keys (Alt and a letter): the menus Alt+F File, Alt+E Edit,
Alt+G Go, Alt+P Play, Alt+C Effects, Alt+H Help; the parts Alt+S Sound,
Alt+A Messages. No letter is on two things.
"""

import json
import os
from collections import namedtuple

Command = namedtuple("Command", "id menu label keys kind group")

NAME = "Sona Sound Editor"
MENUS = [("File", "_File"), ("Edit", "_Edit"), ("Go", "_Go"), ("Play", "_Play"), ("Effects", "Effe_cts"),
         ("Help", "_Help")]
PARTS = [("sound", "_Sound", "Alt+S"), ("messages", "Mess_ages", "Alt+A")]

# Steps of the cursor, in seconds.
SMALL, LARGE, LONG, TINY = 0.1, 1.0, 10.0, 0.010
PREVIEW = 0.3           # seconds heard after a move, when moves are heard
HEAR_BEFORE, HEAR_AFTER = 1.0, 2.0      # heard round an edit, when edits are heard


def _c(id, menu, label, keys=(), kind="do", group=0):
    if isinstance(keys, str):
        keys = (keys,)
    return Command(id, menu, label, tuple(keys), kind, group)


COMMANDS = [
    # ----- File -----
    _c("new", "File", "New, empty sound", "Control+N"),
    _c("open", "File", "Open a sound file...", "Control+O"),
    _c("save", "File", "Save", "Control+S", group=1),
    _c("save-as", "File", "Save as...", "Control+Shift+S", group=1),
    _c("quit", "File", "Quit", "Control+Q", group=2),

    # ----- Edit -----
    _c("undo", "Edit", "Undo", "Control+Z"),
    _c("redo", "Edit", "Redo", ("Control+Y", "Control+Shift+Z")),
    _c("cut", "Edit", "Cut the selection", "Control+X", group=1),
    _c("copy", "Edit", "Copy the selection", "Control+C", group=1),
    _c("paste", "Edit", "Paste at the cursor", "Control+V", group=1),
    _c("mix-paste", "Edit", "Mix paste: mix it into what is there", "Control+Shift+V", group=1),
    _c("delete", "Edit", "Delete the selection, closing the gap", "Delete", group=1),
    _c("trim", "Edit", "Keep only the selection", "Control+T", group=1),
    _c("silence", "Edit", "Insert silence at the cursor...", "Control+I", group=1),
    _c("mark-start", "Edit", "Start of the selection at the cursor", "[", group=2),
    _c("mark-end", "Edit", "End of the selection at the cursor", "]", group=2),
    _c("select-all", "Edit", "Select all", "Control+A", group=2),
    _c("select-to-start", "Edit", "Select from the start to the cursor", "Shift+Home", group=2),
    _c("select-to-end", "Edit", "Select from the cursor to the end", "Shift+End", group=2),
    _c("clear", "Edit", "Clear the selection", "Escape", group=2),
    _c("say-selection", "Edit", "Say the selection: where and how long", "S", group=2),

    # ----- Go -----
    _c("where", "Go", "Where the cursor is, and how long the sound is", "Slash"),
    _c("go-time", "Go", "Go to a time...", "Control+G"),
    _c("start", "Go", "The start", "Home", group=1),
    _c("end", "Go", "The end", "End", group=1),
    _c("go-mark-start", "Go", "The start of the selection", "Control+[", group=1),
    _c("go-mark-end", "Go", "The end of the selection", "Control+]", group=1),
    _c("back", "Go", "A tenth of a second back", "Left", group=2),
    _c("on", "Go", "A tenth of a second on", "Right", group=2),
    _c("back-large", "Go", "A second back", "Control+Left", group=2),
    _c("on-large", "Go", "A second on", "Control+Right", group=2),
    _c("back-long", "Go", "Ten seconds back", "Page Up", group=2),
    _c("on-long", "Go", "Ten seconds on", "Page Down", group=2),
    _c("back-tiny", "Go", "Ten milliseconds back", "Comma", group=2),
    _c("on-tiny", "Go", "Ten milliseconds on", "Period", group=2),
    _c("sound-next", "Go", "Next sound, after a silence", "Alt+Right", group=3),
    _c("sound-previous", "Go", "Previous sound", "Alt+Left", group=3),
    _c("silence-next", "Go", "Next silence", "Alt+Shift+Right", group=3),
    _c("silence-previous", "Go", "Previous silence", "Alt+Shift+Left", group=3),

    # ----- Play -----
    _c("play", "Play", "Play from the cursor, or stop", "Space"),
    _c("stop-here", "Play", "Stop, and the cursor stays where it stopped", "Shift+Space"),
    _c("play-selection", "Play", "Play the selection", "Control+Space"),
    _c("play-before", "Play", "Play the two seconds before the cursor", "Shift+Comma"),
    _c("play-after", "Play", "Play the two seconds after the cursor", "Shift+Period"),
    _c("record", "Play", "Record from the microphone at the cursor, or stop", "Control+R"),
    _c("hear-moves", "Play", "Hear a moment of sound after each move", kind="check", group=1),
    _c("hear-edits", "Play", "Hear each edit", kind="check", group=1),

    # ----- Effects (on the selection, or on the whole sound) -----
    _c("volume", "Effects", "Volume, in decibels..."),
    _c("normalize", "Effects", "Normalize: as loud as it can be"),
    _c("fade-in", "Effects", "Fade in over the selection"),
    _c("fade-out", "Effects", "Fade out over the selection"),
    _c("reverse", "Effects", "Reverse"),
    _c("mono", "Effects", "Mono: both sides the same"),
    _c("pitch", "Effects", "Pitch, in semitones...", group=1),
    _c("tempo", "Effects", "Tempo: faster or slower, the pitch kept...", group=1),
    _c("speed", "Effects", "Speed: faster and higher, or slower and lower...", group=1),
    _c("learn-noise", "Effects", "Learn the background noise from the selection", group=2),
    _c("reduce-noise", "Effects", "Reduce background noise...", group=2),
    _c("strip-silence", "Effects", "Strip silence...", group=2),

    # ----- Help -----
    _c("guide", "Help", "Guide", "F1"),
    _c("keys", "Help", "Keys", "Shift+F1"),
    _c("about", "Help", "About Sona Sound Editor"),
]

BY_ID = {c.id: c for c in COMMANDS}


def in_menu(menu):
    return [c for c in COMMANDS if c.menu == menu]


# ----- keys -----

_NAMES = {"Comma": "comma", "Period": "period", "Slash": "slash", "Space": "space", "Delete": "Delete",
          "Page Down": "Page_Down", "Page Up": "Page_Up", "Escape": "Escape", "Home": "Home", "End": "End",
          "Left": "Left", "Right": "Right", "Up": "Up", "Down": "Down", "[": "bracketleft", "]": "bracketright"}
_MODS = {"Control": "<Control>", "Shift": "<Shift>", "Alt": "<Alt>"}
# Other names GTK gives the same key (the number pad; Shift and a key).
SAME = {"Prior": "Page_Up", "KP_Page_Up": "Page_Up", "KP_Prior": "Page_Up", "Next": "Page_Down",
        "KP_Page_Down": "Page_Down", "KP_Next": "Page_Down", "KP_Home": "Home", "KP_End": "End",
        "KP_Left": "Left", "KP_Right": "Right", "KP_Delete": "Delete", "KP_Divide": "slash",
        "less": "comma", "greater": "period", "question": "slash", "braceleft": "bracketleft",
        "braceright": "bracketright", "KP_Space": "space"}


def _split(keys):
    *mods, name = keys.split("+")
    return mods, name


def accelerator(keys):
    """A key as written ("Control+Shift+S") as GTK writes it
    ("<Control><Shift>s"); None when GTK can't show it."""
    mods, name = _split(keys)
    out = ""
    for m in mods:
        if m not in _MODS:
            return None
        out += _MODS[m]
    if name in _NAMES:
        name = _NAMES[name]
    elif len(name) == 1 and name.isalnum():
        name = name.lower()
    elif not (name.startswith("F") and name[1:].isdigit()):
        return None
    return out + name


def key_of(keys):
    """(control, shift, alt, GTK's key name) of a key as written."""
    mods, name = _split(keys)
    gtk = _NAMES.get(name, name.lower() if len(name) == 1 else name)
    return ("Control" in mods, "Shift" in mods, "Alt" in mods, gtk)


TABLE = {key_of(k): c.id for c in COMMANDS for k in c.keys}


def command_for(key, ctrl, shift, alt):
    """The command a key press is, or None. key: GTK's name of the key."""
    key = SAME.get(key, key)
    if len(key) == 1:
        key = key.lower()
    return TABLE.get((ctrl, shift, alt, key))


def key_list():
    """Every command by menu, as plain text, for the key list."""
    lines = ["Every command, by menu (F10 opens the menu bar):"]
    for menu, mnemonic in MENUS:
        lines.append("")
        lines.append(f"  {menu} (Alt+{mnemonic[mnemonic.index('_') + 1].upper()})")
        for c in in_menu(menu):
            label = c.label.rstrip(".")
            lines.append(f"    {label}: {' or '.join(c.keys)}" if c.keys else f"    {label}")
    return "\n".join(lines)


def guide_html():
    """The commands as the guide lists them, between its two markers."""
    def esc(t):
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = []
    for menu, mnemonic in MENUS:
        out.append(f"<h3>{menu} (Alt+{mnemonic[mnemonic.index('_') + 1].upper()})</h3>")
        out.append("<ul>")
        for c in in_menu(menu):
            line = esc(c.label.rstrip("."))
            if c.keys:
                line += ": " + " or ".join(f"<kbd>{esc(k)}</kbd>" for k in c.keys)
            out.append(f"<li>{line}</li>")
        out.append("</ul>")
    return "\n".join(out)


GUIDE_START = "<!-- commands: made from sonastudio/soundeditor.py by tools/commands-in-guide.py -->"
GUIDE_END = "<!-- commands: end -->"


# ----- the engine -----

def engine_song(path, seconds):
    """Sona Studio's engine's song for playing a sound file: the file
    alone on one track, at its own level, at 60 beats a minute, so that a
    beat is a second."""
    from . import meter, tempo
    clip = {"start": 0.0, "length": max(float(seconds), 0.001), "name": "Sound",
            "audio": {"file": path, "stretch": False, "bpm": 0, "beats": 0, "semitones": 0, "gain_db": 0.0}}
    track = {"id": "t1", "sound": {"kind": "audio"}, "gain_db": 0.0, "effects": [], "audible": True,
             "clips": [clip]}
    return {"bpm": 60, "tempos": tempo.TempoMap(60).engine(), "master_db": 0.0, "effects": [],
            "automation": [], "tracks": [track], "meter": meter.Meter().engine()}


# ----- settings, kept for next time -----

DEFAULTS = {"hear-moves": True, "hear-edits": True, "folder": None}


def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-sound-editor", "settings.json")


def load_settings(path=None):
    out = dict(DEFAULTS)
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        for k in ("hear-moves", "hear-edits"):
            if isinstance(data.get(k), bool):
                out[k] = data[k]
        if isinstance(data.get("folder"), str):
            out["folder"] = data["folder"]
    return out


def save_settings(s, path=None):
    path = path or settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(s, f)
        os.replace(path + ".part", path)
    except OSError:
        pass
