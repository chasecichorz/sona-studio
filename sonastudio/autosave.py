"""Autosave and backups. No window here, so the tests can try it all;
ui_mix.py runs the clock and asks.

Autosave: every few minutes (2 unless the person chose otherwise; 0 is
off) a song with unsaved changes is written to a file of its own, never to
the person's song file:

    ~/.local/state/sona-studio/autosave/PID.sona-song   the song
    ~/.local/state/sona-studio/autosave/PID.json        {"pid", "path" (the
                                                         song's own file, or
                                                         null), "name", "time"}

PID is the number of the Sona Studio that wrote it, so two windows never
write over each other's. When the song is saved, or the window closes
without anything left unsaved, those files go. If they are still there
when Sona Studio starts, and the Sona Studio that wrote them is no longer
running, it closed without saving (a crash, the power, the computer
restarted): Sona Studio offers to bring the song back. Brought back, it is
a song with unsaved changes, and Control+S saves it to its own file.

Backups: when a song is saved over its file, the file as it was is kept
first in Music, Sona Studio, Backups, SONG NAME, named with the date and
time; the newest few (5 unless chosen otherwise; 0 is none) are kept.

The choices are the person's, for every song: settings folder,
sona-studio/autosave.json {"minutes": 2, "backups": 5}.
"""

import json
import os
import shutil
import time

DEFAULT = {"minutes": 2, "backups": 5}
MINUTES = (0, 1, 2, 5, 10)
BACKUPS = (0, 3, 5, 10, 20)
EXTENSION = ".sona-song"


def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "autosave.json")


def state_folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "sona-studio", "autosave")


def load_settings(path=None):
    out = dict(DEFAULT)
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            got = json.load(f)
        if got.get("minutes") in MINUTES:
            out["minutes"] = got["minutes"]
        if got.get("backups") in BACKUPS:
            out["backups"] = got["backups"]
    except (OSError, ValueError, AttributeError):
        pass
    return out


def save_settings(settings, path=None):
    path = path or settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump({"minutes": settings["minutes"], "backups": settings["backups"]}, f)
    os.replace(path + ".part", path)


def minutes_words(n):
    return "Autosave off" if not n else f"Autosave every {n} minute{'s' if n != 1 else ''}"


def backups_words(n):
    return "No backups kept" if not n else f"Keep the last {n} saves as backups"


# ----- autosave -----

def files(pid=None, folder=None):
    folder = folder or state_folder()
    pid = os.getpid() if pid is None else pid
    return os.path.join(folder, f"{pid}{EXTENSION}"), os.path.join(folder, f"{pid}.json")


def write(song, folder=None, now=None):
    """Writes the song to this window's autosave file. Returns True if it
    did. The song's own file, its name and whether it has unsaved changes
    are left as they were."""
    song_file, info_file = files(folder=folder)
    os.makedirs(os.path.dirname(song_file), exist_ok=True)
    data = song.to_json()
    with open(song_file + ".part", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
        f.write("\n")
    os.replace(song_file + ".part", song_file)
    info = {"pid": os.getpid(), "path": song.path, "name": song.name, "time": now if now is not None else time.time()}
    with open(info_file + ".part", "w", encoding="utf-8") as f:
        json.dump(info, f)
    os.replace(info_file + ".part", info_file)
    return True


def remove(folder=None, pid=None):
    """This window's autosave is not needed any more (the song was saved,
    or there is nothing unsaved)."""
    for path in files(pid, folder):
        try:
            os.remove(path)
        except OSError:
            pass


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def left_behind(folder=None):
    """Autosaves of Sona Studios that are no longer running, the newest
    first: [{"pid", "path", "name", "time", "song": its autosave file}]."""
    folder = folder or state_folder()
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            pid = int(name[:-5])
        except ValueError:
            continue
        if pid == os.getpid() or _alive(pid):
            continue
        song_file, info_file = files(pid, folder)
        try:
            with open(info_file, encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, ValueError):
            continue
        if not os.path.isfile(song_file) or not isinstance(info, dict):
            continue
        info["pid"] = pid
        info["song"] = song_file
        out.append(info)
    out.sort(key=lambda i: -float(i.get("time") or 0))
    return out


def recover(info):
    """The song from an autosave, as it was then: (song or None, words).
    It has unsaved changes and its own file (if it had one), so Control+S
    saves it there."""
    from .song import Song
    try:
        song = Song.load(info["song"])
    except ValueError as e:
        return None, f"The autosaved song could not be read. {e}"
    song.path = info.get("path") if isinstance(info.get("path"), str) else None
    song.name = str(info.get("name") or song.name)
    song.changed = True
    return song, (f"Brought back {song.name} as it was autosaved{when_words(info.get('time'))}. "
                  "It is not saved yet: Control+S saves it.")


def when_words(t):
    try:
        t = float(t)
    except (TypeError, ValueError):
        return ""
    stamp = time.localtime(t)
    hour = stamp.tm_hour % 12 or 12
    day = "today" if time.strftime("%Y-%m-%d", stamp) == time.strftime("%Y-%m-%d") else time.strftime("%B %d", stamp)
    return f" at {hour}:{stamp.tm_min:02d} {'AM' if stamp.tm_hour < 12 else 'PM'} {day}"


def throw_away(info):
    remove(os.path.dirname(info["song"]), info["pid"])


# ----- backups -----

def backup_folder(studio_folder, song_name):
    return os.path.join(studio_folder, "Backups", song_name.replace("/", "-"))


def keep_backup(path, studio_folder, song_name, keep, now=None):
    """Before a song is saved over its file: the file as it was goes into
    the backups, and only the newest "keep" stay. Returns the backup's
    path, or None (nothing to keep, or backups are off)."""
    if not keep or not os.path.isfile(path):
        return None
    folder = backup_folder(studio_folder, song_name)
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(now if now is not None else time.time()))
    base = os.path.join(folder, f"{song_name.replace('/', '-')} {stamp}")
    dest, n = base + EXTENSION, 2
    while os.path.exists(dest):
        dest = f"{base} {n}{EXTENSION}"
        n += 1
    shutil.copy2(path, dest)
    prune(folder, keep)
    return dest


def prune(folder, keep):
    try:
        found = [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(EXTENSION)]
    except OSError:
        return
    found.sort(key=lambda p: (os.path.getmtime(p), p), reverse=True)
    for old in found[keep:]:
        try:
            os.remove(old)
        except OSError:
            pass


def backups(studio_folder, song_name):
    """The backups of a song, the newest first."""
    folder = backup_folder(studio_folder, song_name)
    try:
        found = [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(EXTENSION)]
    except OSError:
        return []
    return sorted(found, key=lambda p: (os.path.getmtime(p), p), reverse=True)
