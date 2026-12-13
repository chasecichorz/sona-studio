"""Scripts: Python files that change the song, run from Find a command
(F3), the menu bar (Tools, Run a script) or a key of their own. No window
here, so the tests can try it all; the interface a script sees is
scriptapi.py, and the guide explains it with examples.

Where they are:
    XDG_DATA_HOME/sona-studio/scripts       the person's own (Tools, Open
                                            the scripts folder makes it)
    sonastudio/example-scripts              the examples that come with
                                            Sona Studio (one of the
                                            person's with the same name is
                                            used instead)

How one is run, so that it can never lose the song: in a Python of its
own (a separate process), on a copy of the song, for at most half a
minute. What it gives back is checked (it must still be a song that can
be saved), and only then put in the song, as one step that one Undo takes
back. An error, a script that takes too long, or one that leaves the song
damaged changes nothing, and what went wrong is said.
"""

import copy
import io
import os
import pickle
import subprocess
import sys
import traceback

PREFIX = "script:"
TIMEOUT = 30
HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(HERE, "example-scripts")

README = """Sona Studio scripts
===================

Put Python files (ending in .py) in this folder. Each one is in Sona
Studio's Find a command (F3) and in Tools, Run a script, under its file
name, and can be given a key of its own in Tools, Keys.

A script finds the song as "studio". For example, a file called
"Louder parts.py" with:

    for track in studio.tracks:
        for clip in track.clips:
            for note in clip.notes:
                note.velocity += 10
    studio.say("Every part is a little louder.")

The guide (F1), section "Scripts", lists everything a script can do, and
Sona Studio's own examples are in this folder's "Examples" (Tools, Run a
script lists them too).
"""


def folder():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "sona-studio", "scripts")


def make_folder():
    """The scripts folder, made with a short README the first time."""
    f = folder()
    os.makedirs(f, exist_ok=True)
    readme = os.path.join(f, "README.txt")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as out:
            out.write(README)
    return f


def name_of(path):
    return os.path.splitext(os.path.basename(path))[0].replace("_", " ")


def about(path):
    """The first line of a script's docstring or first comment: what it does."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read(4000)
    except (OSError, UnicodeDecodeError):
        return ""
    for line in text.splitlines():
        s = line.strip().strip('"').strip("'").strip()
        if line.strip().startswith("#"):
            return line.strip().lstrip("#").strip()
        if s:
            return s if line.strip().startswith(('"""', "'''")) else ""
    return ""


def found():
    """[(name, path, own)]: the person's scripts and the examples, by name."""
    out = {}
    for base, own in ((EXAMPLES, False), (folder(), True)):
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for n in names:
            p = os.path.join(base, n)
            if n.endswith(".py") and not n.startswith((".", "_")) and os.path.isfile(p):
                out[name_of(p).lower()] = (name_of(p), p, own)
    return sorted(out.values(), key=lambda x: x[0].lower())


def cid(name):
    return PREFIX + name


def is_script(command_id):
    return isinstance(command_id, str) and command_id.startswith(PREFIX)


def by_name(name):
    return next((s for s in found() if s[0].lower() == str(name).lower()), None)


def as_commands():
    from . import commands
    out = []
    for name, path, own in found():
        what = about(path)
        label = name + (f": {what}" if what else "") + ("" if own else " (an example)")
        out.append(commands.Command(cid(name), "Scripts", label, (), "", "do", 0))
    return out


# ----- running one -----

def command_line(path):
    """The separate Python that runs a script: the same Python, without
    the person's own site packages and environment's paths, with Sona
    Studio's modules."""
    boot = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from sonastudio import scripts; scripts.child(sys.argv[2])")
    return [sys.executable, "-I", "-c", boot, os.path.dirname(HERE), path]


def song_for_script(song):
    """A copy of the song to give a script: without its undo steps."""
    keep_u, keep_r = song.undo_stack, song.redo_stack
    song.undo_stack, song.redo_stack = [], []
    try:
        return copy.deepcopy(song)
    finally:
        song.undo_stack, song.redo_stack = keep_u, keep_r


def prepare(song, playhead=0.0, track=0, marked=None):
    """What a script is given (made where the song is: in the window's own
    thread)."""
    return pickle.dumps({"song": song_for_script(song), "playhead": playhead, "track": track,
                         "marked": tuple(marked) if marked else None})


def execute(path, payload, timeout=TIMEOUT):
    """Runs a script in its own Python (any thread): its answer, a dict:
    {"ok": True, "changed", "snapshot", "said", "playhead", "track"} or
    {"ok": False, "error": words}."""
    try:
        proc = subprocess.Popen(command_line(path), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, cwd=os.path.dirname(path) or None)
    except OSError as e:
        return {"ok": False, "error": f"Python could not be started: {e.strerror}."}
    try:
        out, err = proc.communicate(payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return {"ok": False, "error": f"It took longer than {timeout} seconds, so it was stopped."}
    try:
        result = pickle.loads(out)
    except Exception:  # noqa: BLE001
        last = (err.decode("utf-8", "replace").strip().splitlines() or ["it ended without an answer"])[-1]
        return {"ok": False, "error": f"It stopped: {last[:300]}"}
    if not isinstance(result, dict) or "ok" not in result:
        return {"ok": False, "error": "It gave back something that is not an answer."}
    return result


def run(path, song, playhead=0.0, track=0, marked=None, timeout=TIMEOUT):
    """prepare, execute and check at once (the tests). Never changes the
    song itself."""
    result = execute(path, prepare(song, playhead, track, marked), timeout)
    if result["ok"] and result.get("changed"):
        problem = check_snapshot(song, result.get("snapshot"))
        if problem:
            return {"ok": False, "error": problem, "said": result.get("said", [])}
    return result


def check_snapshot(song, snap):
    """Whether what a script gave back is a song that still works: None,
    or the words that say what is wrong."""
    if not isinstance(snap, dict) or "tracks" not in snap:
        return "It gave back no song."
    trial = song_for_script(song)
    try:
        trial._restore(snap)
        trial.to_json()
        for t in trial.tracks:
            for item in t["items"]:
                if not isinstance(item.get("start"), (int, float)) or item["start"] < 0:
                    return f"It left a clip on {t['name']} at no real place."
    except Exception as e:  # noqa: BLE001
        return f"It left the song damaged ({type(e).__name__}), so nothing was changed."
    return None


def apply(song, result, name):
    """Puts what a script changed into the song, as one step to undo.
    Returns whether anything changed."""
    if not result.get("ok") or not result.get("changed"):
        return False
    song.change(f"the script {name}")
    song._restore(result["snapshot"])
    return True


def _error_words(exc, path):
    """'line 4: name 'x' is not defined'."""
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if os.path.abspath(frame.filename) == os.path.abspath(path):
            line = frame.lineno
    words = str(exc) or type(exc).__name__
    if isinstance(exc, SyntaxError):
        line, words = exc.lineno, f"it is not Python as written ({exc.msg})"
    elif type(exc).__name__ != "ScriptError":
        words = f"{type(exc).__name__}: {words}"
    return f"line {line}: {words}" if line else words


def child(path):
    """In the separate Python: runs the script and writes the answer."""
    from .scriptapi import Studio
    answer_to = sys.stdout.buffer
    sys.stdout = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", line_buffering=True)   # (print goes to errors)
    try:
        given = pickle.loads(sys.stdin.buffer.read())
        song = given["song"]
        before = pickle.dumps(song._snapshot())
        studio = Studio(song, given.get("playhead", 0.0), given.get("track", 0), given.get("marked"))
        with open(path, encoding="utf-8") as f:
            code = compile(f.read(), path, "exec")
        scope = {"studio": studio, "__name__": "__sona_script__", "__file__": path}
        exec(code, scope)
        if callable(scope.get("run")):
            scope["run"](studio)
        studio.tidy()
        snap = song._snapshot()
        answer = {"ok": True, "changed": pickle.dumps(snap) != before, "snapshot": snap,
                  "said": studio._said, "playhead": studio.playhead, "track": studio._track}
    except BaseException as e:  # noqa: BLE001
        answer = {"ok": False, "error": _error_words(e, path)}
        try:
            answer["said"] = studio._said      # noqa: F821
        except NameError:
            pass
    answer_to.write(pickle.dumps(answer))
    answer_to.flush()
