"""The person's own keys: any command (and any macro or script) can be given
another key, or more than one, or none. No window here, so the tests can
try it all; the Keys window is in ui_power.py.

A key is written as the guide writes it: "Control+Shift+V", "Alt+Left",
"Page Down", "Plus", "[". Kept in XDG_CONFIG_HOME/sona-studio/keys.json:

    {"format": "sona-studio-keys",
     "keys": {"split": ["Control+Shift+K"], "macro:Verse": ["Alt+Shift+1"],
              "solo": []}}

Only the commands that were changed are there; an empty list means "no
key". A command keeps its place ("where" in commands.py): a key changed for
Mute still works in Song only. Macros and scripts work anywhere but in a
box being typed in.

A new key is checked before it is given:
    - against Sona Studio's own keys, as they are now (the person's own
      included), where the two commands work in the same place: the key
      can be taken from the other command, which is asked first;
    - against the keys the screen reader keeps for itself (Linda, Orca):
      the Insert and Caps Lock keys, the number pad, Control+Alt and the
      arrows (tables), Control+Alt+N;
    - against the Sona desktop's keys (/etc/sona/keys and the person's own
      ~/.config/sona/keys, as sxhkd reads them, and the window manager's
      Alt+F4, Alt+Space, Alt+Tab ...): those never reach Sona Studio;
    - against the keys the window itself needs (Tab, Escape, F10, the
      arrows in lists, Alt and the letters of the menus).
"""

import json
import os
import re

from . import commands

FORMAT = "sona-studio-keys"
MODS = ("Control", "Alt", "Shift")

# Key names as GTK gives them -> as the guide writes them.
_FROM_GDK = {
    "comma": "Comma", "period": "Period", "slash": "Slash", "space": "Space", "Delete": "Delete",
    "Page_Down": "Page Down", "Page_Up": "Page Up", "Next": "Page Down", "Prior": "Page Up",
    "Return": "Enter", "plus": "Plus", "minus": "Minus", "equal": "Equal",
    "bracketleft": "[", "bracketright": "]", "Menu": "Menu", "Home": "Home", "End": "End",
    "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right", "BackSpace": "Backspace",
    "Tab": "Tab", "Escape": "Escape", "Insert": "Insert", "apostrophe": "Apostrophe",
    "semicolon": "Semicolon", "backslash": "Backslash", "grave": "Grave", "Print": "Print",
    "Pause": "Pause", "Scroll_Lock": "Scroll Lock", "Caps_Lock": "Caps Lock", "Num_Lock": "Num Lock",
}
# Characters typed with Shift: the key under them, with Shift.
_SHIFTED = {
    "less": "Comma", "greater": "Period", "question": "Slash", "braceleft": "[", "braceright": "]",
    "colon": "Semicolon", "quotedbl": "Apostrophe", "bar": "Backslash", "asciitilde": "Grave",
    "underscore": "Minus", "exclam": "1", "at": "2", "numbersign": "3", "dollar": "4", "percent": "5",
    "asciicircum": "6", "ampersand": "7", "asterisk": "8", "parenleft": "9", "parenright": "0",
    "ISO_Left_Tab": "Tab",
}
_MODIFIER_KEYS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Meta_L", "Meta_R",
                  "Super_L", "Super_R", "Hyper_L", "Hyper_R", "ISO_Level3_Shift", "ISO_Level5_Shift",
                  "Mode_switch", "Caps_Lock", "Num_Lock", "ISO_Next_Group", "ISO_Prev_Group"}


# ----- keys as words -----

def parse(word):
    """'Control+Shift+V' -> (frozenset({'Control', 'Shift'}), 'V'); None if
    it is not one key. 'Plus' is the plus key (it never has Shift)."""
    if not isinstance(word, str) or not word.strip() or " to " in word:
        return None
    parts = word.strip().split("+")
    if word.endswith("+"):
        return None
    *mods, name = parts
    named = {m.lower(): m for m in MODS + ("Super",)}
    named["ctrl"] = "Control"
    mods = [named.get(m.strip().lower(), m.strip()) for m in mods]
    if any(m not in MODS + ("Super",) for m in mods) or len(set(mods)) != len(mods):
        return None
    name = name.strip()
    if not name:
        return None
    if len(name) == 1 and name.isalpha():
        name = name.upper()
    return frozenset(mods), name


def word(mods, name):
    """(mods, name) -> 'Control+Alt+Shift+K', always in that order."""
    order = [m for m in ("Super",) + MODS if m in mods]
    return "+".join(order + [name])


def canonical(text):
    """A key written in any order ('Shift+Control+v') as Sona Studio
    writes it ('Control+Shift+V'); None if it is not a key."""
    p = parse(text)
    return word(*p) if p else None


def expand(text):
    """A command's key as written in commands.py: one key, or a range
    ('Control+1 to Control+9'): the single keys it stands for."""
    if " to " in (text or ""):
        a, b = (t.strip() for t in text.split(" to ", 1))
        pa, pb = parse(a), parse(b)
        if pa and pb and pa[0] == pb[0] and pa[1].isdigit() and pb[1].isdigit():
            return [word(pa[0], str(n)) for n in range(int(pa[1]), int(pb[1]) + 1)]
        return []
    c = canonical(text)
    return [c] if c else []


def canonical_all(written):
    """Every single key a command's keys (as written) stand for."""
    return [k for w in written for k in expand(w)]


def from_event(name, ctrl=False, shift=False, alt=False, super_=False):
    """A key pressed (its GDK name and the modifiers held) as written;
    None for a modifier pressed alone."""
    if not name or name in _MODIFIER_KEYS:
        return None
    mods = set()
    if ctrl:
        mods.add("Control")
    if alt:
        mods.add("Alt")
    if super_:
        mods.add("Super")
    if name.startswith("KP_"):
        rest = name[3:]
        if rest in ("Enter",):
            key = "Enter"
        else:
            key = "Numpad " + {"Add": "Plus", "Subtract": "Minus", "Multiply": "Star", "Divide": "Slash",
                               "Decimal": "Period"}.get(rest, rest)
        if key == "Enter":
            if shift:
                mods.add("Shift")
            return word(mods, key)
        if shift:
            mods.add("Shift")
        return word(mods, key)
    if name in _SHIFTED:
        mods.add("Shift")
        return word(mods, _SHIFTED[name])
    if name == "plus":
        return word(mods, "Plus")          # (Plus is written without its Shift)
    if shift:
        mods.add("Shift")
    if len(name) == 1:
        if name.isalpha():
            return word(mods, name.upper())
        if name.isdigit():
            return word(mods, name)
    if name in _FROM_GDK:
        return word(mods, _FROM_GDK[name])
    if re.fullmatch(r"F\d{1,2}", name):
        return word(mods, name)
    return word(mods, name)


def alike(key):
    """Other ways the same key is written, for matching what was pressed:
    the guide's Plus is the = key too, as the window takes it."""
    p = parse(key)
    if p and p[1] == "Equal" and "Shift" not in p[0]:
        return [key, word(p[0], "Plus")]
    return [key]


# ----- what is kept -----

def keys_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "keys.json")


def scopes_meet(a, b):
    """Two places where keys work: do they meet? ("" is anywhere.)"""
    return not a or not b or a == b


class Keys:
    """The person's keys over the commands' own."""

    def __init__(self, path=None):
        self.path = path or keys_path()
        self.mine = {}              # command id -> tuple of keys, only the changed ones
        self.load()

    def load(self):
        self.mine = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("keys"), dict):
            return
        for cid, keys in data["keys"].items():
            if not isinstance(cid, str) or not isinstance(keys, list):
                continue
            good = []
            for k in keys:
                c = canonical(k) if isinstance(k, str) else None
                if c and c not in good:
                    good.append(c)
            self.mine[cid] = tuple(good)

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"format": FORMAT, "keys": {k: list(v) for k, v in sorted(self.mine.items())}}, f, indent=1)
            f.write("\n")
        os.replace(tmp, self.path)

    # ----- a command's keys -----
    @staticmethod
    def default(cmd):
        return tuple(cmd.keys) if cmd is not None else ()

    def keys_of(self, cmd):
        """Its keys now, as written (a range stays one line)."""
        if cmd.id in self.mine:
            return self.mine[cmd.id]
        return self.default(cmd)

    def changed(self, cid):
        return cid in self.mine

    def any_changed(self):
        return bool(self.mine)

    def set(self, cmd, keys):
        """Gives cmd these keys (none: no key); as it came: forgotten."""
        keys = tuple(dict.fromkeys(canonical_all(keys)))
        if keys == tuple(canonical_all(cmd.keys)):
            self.mine.pop(cmd.id, None)         # back as it came
        else:
            self.mine[cmd.id] = keys

    def take_from(self, cmd, words):
        """Take only these individual shortcuts, including their equivalent spellings."""
        taken = {alias for key in words for alias in alike(key)}
        current = canonical_all(self.keys_of(cmd))
        left = [key for key in current if taken.isdisjoint(alike(key))]
        if left == current:
            return False
        self.set(cmd, left)
        return True

    def reset(self, cid):
        self.mine.pop(cid, None)

    def reset_all(self):
        self.mine = {}

    def forget(self, cid):
        """A macro or a script that is gone: its keys go too."""
        self.mine.pop(cid, None)

    def rename(self, old, new):
        if old in self.mine:
            self.mine[new] = self.mine.pop(old)

    # ----- which command a key is -----
    def owners(self, key, scope, every, mine=True):
        """The commands whose key (now, or as they came with mine=False)
        this is, where it works in that place; the ones of the place first."""
        key = canonical(key) if key else None
        if not key:
            return []
        found = []
        for cmd in every:
            keys = self.keys_of(cmd) if mine else self.default(cmd)
            singles = [s for k in keys for s in expand(k)]
            hit = any(key in alike(s) or s in alike(key) for s in singles)
            if hit and cmd.where in ("", scope):
                found.append(cmd)
        found.sort(key=lambda c: 0 if c.where else 1)
        return found

    def command_for(self, key, scope, every):
        found = self.owners(key, scope, every)
        return found[0] if found else None

    def default_for(self, key, scope, every):
        found = self.owners(key, scope, every, mine=False)
        return found[0] if found else None

    def what_to_do(self, key, scope, every):
        """A key pressed in the main window, where ('Song', 'Loops' or '').
        ('run', cmd): it is the person's key for that command, and the
        window's own handling of the key is not what they want;
        ('free', cmd): the key was cmd's and was taken away from it: it does
        nothing now; None: the window does with it what it always does."""
        if not self.mine or not key:
            return None
        now = self.command_for(key, scope, every)
        before = self.default_for(key, scope, every)
        if now is not None and (before is None or now.id != before.id):
            return ("run", now)
        if now is None and before is not None:
            return ("free", before)
        return None

    # ----- may a key be given -----
    def clashes(self, key, cmd, every):
        """The other commands that have this key where cmd works too."""
        key = canonical(key)
        out = []
        for other in every:
            if other.id == cmd.id or not scopes_meet(other.where, cmd.where):
                continue
            singles = [s for k in self.keys_of(other) for s in expand(k)]
            if any(key in alike(s) or s in alike(key) for s in singles):
                out.append(other)
        return out


# ----- keys that are never Sona Studio's -----

READER = [
    # (the key, or a pattern, and why)
    (r"(.*\+)?(Insert|Caps Lock)", "the screen reader's own key (Insert or Caps Lock)"),
    (r"(.*\+)?Numpad .*", "a key of the number pad: the screen reader reads the screen with them"),
    (r"Control\+Alt(\+Shift)?\+(Up|Down|Left|Right)", "the screen reader moves in tables with it"),
    (r"Control\+Alt\+N", "it starts the screen reader again"),
    (r"Control\+Alt\+Shift\+S", "it switches between Linda and Orca"),
]
WINDOW = [
    (r"(Shift\+)?Tab", "it moves between the parts of the window"),
    (r"Control\+(Shift\+)?Tab", "it moves out of a list or a box"),
    (r"Escape", "it closes windows and stops playing"),
    (r"F10", "it opens the menu bar"),
    (r"(Up|Down)", "it moves in lists"),
    (r"Alt\+(" + "|".join(label.split("_")[1][0].upper() for _, label in commands.MENUS) + ")",
     "it opens a menu of the menu bar"),
    (r"(Shift\+)?(Backspace)", "it deletes while you type"),
]
# The window manager's own (Metacity).
WINDOW_MANAGER = [
    (r"Alt\+F4", "it closes the window"),
    (r"Alt\+Space", "it opens the window's own menu"),
    (r"Alt\+(F7|F8|F9|F10)", "the window manager moves and sizes windows with it"),
    (r"Alt\+(Shift\+)?(Tab|Escape)", "it switches windows"),
    (r"Super\+.*", "the Super key belongs to the Sona desktop"),
    (r"(.*\+)?Print", "it takes a picture of the screen"),
    (r"Control\+Alt\+Delete", "it shuts down or restarts"),
]

# The Sona desktop's keys, as in sona-desktop.nix, for when /etc/sona/keys
# can't be read (Sona Studio on another Linux).
DESKTOP_FALLBACK = """
ctrl + alt + t
ctrl + alt + n
ctrl + alt + shift + s
alt + shift + d
ctrl + alt + k
super + space
alt + F1
alt + Tab
alt + shift + Tab
alt + F2
ctrl + alt + s
ctrl + alt + h
super + n
ctrl + alt + e
ctrl + alt + w
ctrl + shift + alt + h
ctrl + alt + Delete
ctrl + alt + l
Print
"""

_SX_MODS = {"ctrl": "Control", "control": "Control", "alt": "Alt", "shift": "Shift", "super": "Super",
            "mod4": "Super", "mod1": "Alt"}


def sxhkd_keys(text):
    """The keys of an sxhkd file (the Sona desktop's): lines at the start
    of a line that are not comments; the commands under them are moved in."""
    out = []
    for line in (text or "").splitlines():
        if not line.strip() or line[0] in " \t#":
            continue
        tokens = [t.strip() for t in line.split("+")]
        mods, name = set(), None
        for t in tokens:
            if t.lower() in _SX_MODS:
                mods.add(_SX_MODS[t.lower()])
            elif t.startswith("@") or t.startswith("~"):
                name = t[1:]
            else:
                name = t
        if not name or "{" in name:
            continue
        if name.startswith("XF86"):
            continue
        key = from_event(name, "Control" in mods, "Shift" in mods, "Alt" in mods, "Super" in mods)
        if key:
            out.append(key)
    return out


def desktop_keys(paths=None):
    """The Sona desktop's keys (the system's and the person's own)."""
    if paths is None:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        paths = ["/etc/sona/keys", os.path.join(base, "sona", "keys")]
    found, read_one = [], False
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                found += sxhkd_keys(f.read())
            read_one = read_one or p.startswith("/etc/")
        except OSError:
            continue
    if not read_one:
        found += sxhkd_keys(DESKTOP_FALLBACK)
    return sorted(set(found))


def not_allowed(key, desktop=None):
    """Why a key can't be given to anything in Sona Studio, or None."""
    key = canonical(key)
    if not key:
        return "that is not a key Sona Studio can use"
    mods, name = parse(key)
    for pattern, why in READER:
        if re.fullmatch(pattern, key):
            return f"{key} belongs to the screen reader: {why}"
    for pattern, why in WINDOW_MANAGER:
        if re.fullmatch(pattern, key):
            return f"{key} belongs to the Sona desktop: {why}"
    for k in (desktop if desktop is not None else desktop_keys()):
        if canonical(k) == key:
            return f"{key} is one of the Sona desktop's keys, so Sona Studio never gets it"
    for pattern, why in WINDOW:
        if re.fullmatch(pattern, key):
            return f"{key} is the window's own: {why}"
    if name in ("Super_L", "Super_R"):
        return f"{key} belongs to the Sona desktop"
    return None


def everything(macros=(), scripts=()):
    """Every command a key can be given: the menus' commands, and the
    person's macros and scripts (as commands, from macros.py and scripts.py)."""
    return list(commands.everything()) + list(macros) + list(scripts)
