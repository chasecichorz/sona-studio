"""The window's side of MIDI files: importing one into the song
(Control+Shift+O), opening one as a new song (Control+O), and exporting
the song as one (Control+Shift+E). Reading and writing the files, and
what goes into the song, is midifile.py, which has no window.
"""

import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import midifile, sounds  # noqa: E402
from . import tempo as tempos  # noqa: E402
from .song import Song  # noqa: E402

ENDINGS = (".mid", ".midi")
_last_folder = None         # where the last MIDI file was chosen


def is_midi(path):
    return path.lower().endswith(ENDINGS)


def add_patterns(file_filter):
    """A file chooser's filter also shows MIDI files."""
    for pattern in ("*.mid", "*.midi", "*.MID", "*.MIDI", "*.Mid"):
        file_filter.add_pattern(pattern)


def with_instruments(win, then, waited=0):
    """Calls then(whether the General MIDI Synth is on this computer),
    once the engine can say. When the engine knows of no instrument at
    all yet (the first time Sona Studio runs), it looks for them first."""
    engine = getattr(win, "engine", None)
    if engine is None or engine.gone:
        then(False)
        return
    if not win.engine_ok:
        # Still starting (a file given when Sona Studio was opened).
        if waited < 150:
            GLib.timeout_add(200, lambda: with_instruments(win, then, waited + 1) and False)
        else:
            then(False)
        return

    def got(msg, looked=False):
        found = msg.get("instruments") or []
        if msg.get("ok") and not found and not looked:
            engine.send("scan", lambda m: got(m, True))
            return
        then(sounds.has_plugin(found, sounds.GM_SYNTH))
    engine.send("plugins", got)


def choose_file(win, title, folder):
    global _last_folder
    dialog = Gtk.FileChooserDialog(title=title, transient_for=win, action=Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Import", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    start = _last_folder if _last_folder and os.path.isdir(_last_folder) else folder
    try:
        os.makedirs(start, exist_ok=True)
    except OSError:
        pass
    dialog.set_current_folder(start)
    midi = Gtk.FileFilter()
    midi.set_name("MIDI files")
    add_patterns(midi)
    dialog.add_filter(midi)
    every = Gtk.FileFilter()
    every.set_name("All files")
    every.add_pattern("*")
    dialog.add_filter(every)
    answer = dialog.run()
    path = dialog.get_filename()
    dialog.destroy()
    if answer != Gtk.ResponseType.OK or not path:
        return None
    _last_folder = os.path.dirname(path)
    return path


def import_file(win, folder, path=None):
    """Control+Shift+O: a MIDI file's tracks are added to the song, from
    the bar the playhead is in."""
    path = path or choose_file(win, "Import a MIDI file", folder)
    if not path:
        return
    name = os.path.basename(path)
    try:
        midi = midifile.load(path)
    except midifile.NotMidi as e:
        win.say(f"{name} was not imported. {e}")
        return
    if not midi["parts"]:
        win.say(f"{name} has no notes, so nothing was imported.")
        return
    song = win.song
    empty = not any(t["items"] for t in song.tracks)
    take = empty
    tempo = midifile.song_tempo(midi)
    if not empty and tempo is not None and tempo != song.tempo:
        answer = win.ask_choice(f"{name} is at {tempos.number(tempo)} beats a minute, and the song is at "
                                f"{tempos.number(song.tempo)}. Keep the "
                                f"song's tempo, or take the file's? Either way the notes keep their places in "
                                f"the bars.",
                                [("Cancel", None), ("Take the file's tempo", True), ("Keep the song's tempo", False)])
        if answer is None:
            win.say("Nothing was imported.", log=False)
            return
        take = answer

    def go(gm):
        index, words = midifile.into_song(win.song, midi, win.playhead, name, gm=gm, take_tempo=take, take_key=empty)
        if index is None:
            win.say(words)
            return
        win.select_track(index)
        win.volume_changed()
        win.changed(words)
    with_instruments(win, go)


def open_as_song(win, path):
    """A MIDI file opened as a new song (Control+O, or given when Sona
    Studio is started): the same import, into an empty song that takes
    the file's tempo and key."""
    name = os.path.basename(path)
    try:
        midi = midifile.load(path)
    except midifile.NotMidi as e:
        win.say(f"{name} was not opened. {e}")
        return
    if not midi["parts"]:
        win.say(f"{name} has no notes, so it was not opened.")
        return

    def go(gm):
        song = Song((os.path.splitext(name)[0] or "MIDI file").replace("/", "-"))
        index, words = midifile.into_song(song, midi, 0, name, gm=gm, take_tempo=True, take_key=True)
        if index is None:
            win.say(words)
            return
        song.undo_stack.clear()         # a song just opened has nothing to undo
        win.stop()
        win.stop_audition()
        win.song = song
        win.playhead, win.track_index, win.loop_on, win.loop_range = 0.0, 0, False, None
        win.changed(words.replace(f"Imported {name}:", f"Opened {name} as a new song:", 1)
                    + " Control+S saves it as a Sona Studio song.")
    with_instruments(win, go)


def export_song(win, folder):
    """Control+Shift+E: the song as a MIDI file, next to its sound file."""
    data, info = midifile.from_song(win.song)
    if data is None:
        win.say(midifile.nothing_words(info))
        return
    name = win.song.name.replace("/", "-") + ".mid"
    path = os.path.join(folder, name)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
    except OSError as e:
        win.say(f"The MIDI file could not be written: {e.strerror}.")
        return
    win.say(midifile.export_words(name, info) + " It is in Music, Sona Studio.")
