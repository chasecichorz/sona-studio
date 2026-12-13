"""Macros: a series of commands, recorded once, named, and done again with
one key or from Find a command. No window here, so the tests can try it
all; the window's side is in ui_power.py.

A macro is a name and its steps, each the id of a command of commands.py
(the same command its key or its menu line does):

    {"format": "sona-studio-macros",
     "macros": [{"name": "Verse again", "steps": ["copy-bars", "go-end", "paste-bars"]}]}

kept in XDG_CONFIG_HOME/sona-studio/macros.json, the person's, for every
song. Its key is kept with the other keys (keys.py) as "macro:NAME".

A macro is done step by step, as if each command had been chosen in Find
a command: a step that asks something (a number of bars, a name) asks it
again each time. What the steps changed in the song is taken back by one
Undo.
"""

import json
import os

from . import commands

FORMAT = "sona-studio-macros"
PREFIX = "macro:"
MOST_STEPS = 200

# Commands a macro never keeps: they are about macros themselves, or would
# start one inside another.
NOT_IN_MACROS = {"macro-record", "macros", "run-macro", "keys-window", "find", "quit"}


def macros_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "macros.json")


def cid(name):
    return PREFIX + name


def is_macro(command_id):
    return isinstance(command_id, str) and command_id.startswith(PREFIX)


def step_label(step):
    cmd = commands.BY_ID.get(step)
    if cmd is None:
        return f"{step} (a command this Sona Studio does not have)"
    return f"{cmd.menu} > {cmd.label.rstrip('.')}"


def tidy_name(name):
    return " ".join(str(name or "").split())[:60]


class Macros:
    def __init__(self, path=None):
        self.path = path or macros_path()
        self.items = []         # [{"name", "steps"}]
        self.load()

    def load(self):
        self.items = []
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("macros"), list):
            return
        for m in data["macros"]:
            if not isinstance(m, dict):
                continue
            name = tidy_name(m.get("name"))
            steps = [s for s in m.get("steps") or [] if isinstance(s, str) and s not in NOT_IN_MACROS]
            if name and not self.get(name):
                self.items.append({"name": name, "steps": steps[:MOST_STEPS]})

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"format": FORMAT, "macros": self.items}, f, indent=1)
            f.write("\n")
        os.replace(tmp, self.path)

    def get(self, name):
        name = tidy_name(name).lower()
        return next((m for m in self.items if m["name"].lower() == name), None)

    def free_name(self, base="Macro"):
        n = 1
        while self.get(f"{base} {n}"):
            n += 1
        return f"{base} {n}"

    def add(self, name, steps):
        """A new macro; a macro of that name is replaced. Returns it."""
        name = tidy_name(name) or self.free_name()
        steps = [s for s in steps if s not in NOT_IN_MACROS][:MOST_STEPS]
        old = self.get(name)
        if old:
            old["steps"] = steps
            return old
        m = {"name": name, "steps": steps}
        self.items.append(m)
        return m

    def remove(self, name):
        m = self.get(name)
        if m:
            self.items.remove(m)
        return m

    def rename(self, old, new):
        """False (and nothing done) if the new name is empty or taken."""
        m, new = self.get(old), tidy_name(new)
        if m is None or not new or (self.get(new) and self.get(new) is not m):
            return False
        m["name"] = new
        return True

    def move_step(self, name, index, by):
        m = self.get(name)
        if m is None or not 0 <= index < len(m["steps"]) or not 0 <= index + by < len(m["steps"]):
            return None
        s = m["steps"]
        s[index], s[index + by] = s[index + by], s[index]
        return index + by

    def remove_step(self, name, index):
        m = self.get(name)
        if m is None or not 0 <= index < len(m["steps"]):
            return None
        return m["steps"].pop(index)

    def insert_step(self, name, index, step):
        m = self.get(name)
        if m is None or step in NOT_IN_MACROS or len(m["steps"]) >= MOST_STEPS:
            return False
        m["steps"].insert(max(0, min(index, len(m["steps"]))), step)
        return True

    def as_commands(self):
        """The macros as commands, for Find a command and the Keys window."""
        return [commands.Command(cid(m["name"]), "Macros", f"{m['name']} ({steps_words(m)})", (), "", "do", 0)
                for m in self.items]


def steps_words(m):
    n = len(m["steps"])
    return f"{n} step{'s' if n != 1 else ''}"


class Recorder:
    """While a macro is recorded: every command done is noted."""

    def __init__(self):
        self.steps = None

    @property
    def on(self):
        return self.steps is not None

    def start(self):
        self.steps = []

    def note(self, command_id):
        if self.steps is None or not command_id or command_id in NOT_IN_MACROS or is_macro(command_id):
            return False
        if command_id.startswith("script:"):
            return False
        if len(self.steps) < MOST_STEPS:
            self.steps.append(command_id)
        return True

    def stop(self):
        steps, self.steps = self.steps or [], None
        return steps


def squash_undo(song, before, words):
    """After a macro or a script: the changes it made to the song (the
    undo steps after the first "before" ones) become one, so that one Undo
    takes them all back."""
    added = len(song.undo_stack) - before
    if added <= 0:
        return False
    first = song.undo_stack[before]
    del song.undo_stack[before:]
    song.undo_stack.append((words, first[1]))
    song.redo_stack.clear()
    song.volume_run = None
    return True
