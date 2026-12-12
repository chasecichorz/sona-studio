"""The window's side of song packages, DAWproject files, and sound from
videos: sending a song as one file (Control+Shift+K), exporting as a
DAWproject, opening either (Control+O), bringing in the sound of a video,
saying its time code (Control+Shift+C, and with T), and making markers
from its chapters. The work without a window is songpackage.py,
dawproject.py and video.py.
"""

import os
import shutil
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import audioedit, dawproject, recordings, songpackage, video  # noqa: E402

_last_video_folder = None


def is_package(path):
    return str(path).lower().endswith(songpackage.EXTENSION)


def is_dawproject(path):
    return dawproject.is_dawproject(path)


def add_patterns(file_filter):
    """Open a song's filter also shows song packages and DAWproject files."""
    for ext in (songpackage.EXTENSION, dawproject.EXTENSION):
        file_filter.add_pattern("*" + ext)
        file_filter.add_pattern("*" + ext.upper())


class SharingUI:
    def __init__(self, win, studio_folder):
        self.win = win
        self.studio_folder = studio_folder
        self.busy = False

    def window_key(self, _key, lower, ctrl, shift, alt, _typing):
        """Control+Shift+K (Send a song) and Control+Shift+C (Video time code)."""
        if alt or not (ctrl and shift):
            return False
        if lower == "k":
            self.send_package()
            return True
        if lower == "c":
            self.say_timecode()
            return True
        return False

    def _start_busy(self, words):
        if self.busy:
            self.win.say("Already working on a file; wait a moment.")
            return False
        self.busy = True
        self.win.say(words, log=False)
        return True

    # ----- song packages -----

    def send_package(self):
        """Control+Shift+K: pack the song and all its sound files into one
        file in Music, Sona Studio."""
        win = self.win
        if not self._start_busy("Packing the song."):
            return
        folder = self.studio_folder()
        song_data = win.song.to_json()
        resolve = win.resolve
        rec_dir = win.recordings_dir
        file_name = songpackage.clean_name(win.song.name) + songpackage.EXTENSION
        path = os.path.join(folder, file_name)

        def work():
            try:
                os.makedirs(folder, exist_ok=True)
                collected = songpackage.collect(song_data, resolve, rec_dir)
                size = songpackage.write(path, song_data, collected)
                words = songpackage.send_words(file_name, size, collected, song_data)
            except (OSError, songpackage.PackageError) as e:
                words = f"The song package could not be made: {getattr(e, 'strerror', None) or e}"
            GLib.idle_add(done, words)

        def done(words):
            self.busy = False
            win.say(words)
            return False

        threading.Thread(target=work, daemon=True).start()

    def open_package(self, path):
        """Control+O (or command line) on a .sona-song-package."""
        win = self.win
        if not self._start_busy("Unpacking the song package."):
            return
        folder = self.studio_folder()
        rec_dir = win.recordings_dir

        def work():
            try:
                song_path, manifest = songpackage.unpack(path, folder, rec_dir)
                err = None
            except (OSError, songpackage.PackageError) as e:
                song_path, manifest, err = None, None, str(getattr(e, "strerror", None) or e)
            GLib.idle_add(done, song_path, manifest, err)

        def done(song_path, manifest, err):
            self.busy = False
            if err is not None:
                win.say(f"{os.path.basename(path)} was not opened. {err}")
                return False
            win.open_path(song_path)
            name = win.song.name
            song_data = win.song.to_json()
            engine = getattr(win, "engine", None)
            if engine is not None and not engine.gone and win.engine_ok:
                def got(msg):
                    keys = {p.get("key") for kind in ("instruments", "effects")
                            for p in (msg.get(kind) or []) if isinstance(p, dict)}
                    missing = songpackage.missing_here(song_data, keys, plugins_known=bool(msg.get("ok")))
                    win.say(songpackage.open_words(name, manifest, missing))
                engine.send("plugins", got)
            else:
                missing = songpackage.missing_here(song_data, set(), plugins_known=False)
                win.say(songpackage.open_words(name, manifest, missing))
            return False

        threading.Thread(target=work, daemon=True).start()

    # ----- DAWproject -----

    def export_dawproject(self):
        """File > Export as a DAWproject."""
        win = self.win
        if not self._start_busy("Exporting the song as a DAWproject."):
            return
        folder = self.studio_folder()
        song = win.song
        resolve = win.resolve
        file_name = songpackage.clean_name(song.name) + dawproject.EXTENSION
        path = os.path.join(folder, file_name)

        def work():
            try:
                os.makedirs(folder, exist_ok=True)
                info = dawproject.export(song, path, resolve=resolve)
                words = dawproject.export_words(file_name, info)
            except (OSError, dawproject.DawProjectError) as e:
                words = f"The DAWproject could not be exported: {getattr(e, 'strerror', None) or e}"
            GLib.idle_add(done, words)

        def done(words):
            self.busy = False
            win.say(words)
            return False

        threading.Thread(target=work, daemon=True).start()

    def open_dawproject(self, path):
        """Control+O (or command line) on a .dawproject."""
        win = self.win
        if not self._start_busy("Opening the DAWproject."):
            return
        folder = self.studio_folder()
        rec_dir = win.recordings_dir

        def work():
            try:
                song_path, info = dawproject.unpack(path, folder, rec_dir)
                err = None
            except (OSError, dawproject.DawProjectError) as e:
                song_path, info, err = None, None, str(getattr(e, "strerror", None) or e)
            GLib.idle_add(done, song_path, info, err)

        def done(song_path, info, err):
            self.busy = False
            if err is not None:
                win.say(f"{os.path.basename(path)} was not opened. {err}")
                return False
            win.open_path(song_path)
            win.say(dawproject.open_words(win.song.name, info))
            return False

        threading.Thread(target=work, daemon=True).start()

    # ----- sound from videos -----

    def choose_video(self):
        global _last_video_folder
        win = self.win
        dialog = Gtk.FileChooserDialog(title="Bring in the sound of a video", transient_for=win,
                                       action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Bring in", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        start = _last_video_folder
        if not start or not os.path.isdir(start):
            for cand in (os.path.join(os.path.expanduser("~"), "Videos"),
                         os.path.join(os.path.expanduser("~"), "Music"),
                         os.path.expanduser("~")):
                if os.path.isdir(cand):
                    start = cand
                    break
        if start:
            dialog.set_current_folder(start)
        flt = Gtk.FileFilter()
        flt.set_name("Videos")
        for ext in video.EXTENSIONS:
            flt.add_pattern("*" + ext)
            flt.add_pattern("*" + ext.upper())
        dialog.add_filter(flt)
        every = Gtk.FileFilter()
        every.set_name("All files")
        every.add_pattern("*")
        dialog.add_filter(every)
        answer = dialog.run()
        path = dialog.get_filename()
        dialog.destroy()
        if answer != Gtk.ResponseType.OK or not path:
            return None
        _last_video_folder = os.path.dirname(path)
        return path

    def import_video(self, path=None):
        """File > Bring in the sound of a video..."""
        win = self.win
        path = path or self.choose_video()
        if not path:
            return
        if not self._start_busy(f"Taking the sound out of {os.path.basename(path)}."):
            return
        stem = os.path.splitext(os.path.basename(path))[0] or "Video"
        rel_dir = recordings.song_folder(win.song)
        folder = os.path.join(win.recordings_dir, rel_dir)
        beat = win.playhead
        track_index = win.track_index
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        ffprobe = video.ffprobe_next_to(ffmpeg)

        def work():
            try:
                info = video.probe(path, ffprobe=ffprobe)
                if not info["audio"]:
                    raise video.VideoError("That video has no sound.")
                os.makedirs(folder, exist_ok=True)
                wav_name = audioedit.unique_name(folder, stem, ".wav")
                dest = os.path.join(folder, wav_name)
                video.extract(path, dest, ffmpeg=ffmpeg)
                rel_file = f"{rel_dir}/{wav_name}"
                err = None
            except (OSError, video.VideoError) as e:
                info, rel_file, err = None, None, str(getattr(e, "strerror", None) or e)
            GLib.idle_add(done, info, rel_file, err)

        def done(info, rel_file, err):
            self.busy = False
            if err is not None:
                win.say(f"{os.path.basename(path)} was not brought in. {err}")
                return False
            index, words = video.put(win.song, track_index, beat, stem, rel_file, info)
            if index is None:
                win.say(words)
                return False
            win.select_track(index)
            win.changed(words)
            return False

        threading.Thread(target=work, daemon=True).start()

    def say_timecode(self):
        """Control+Shift+C: video time code at the playhead."""
        words = video.here_words(self.win.song, self.win.playhead)
        if words is None:
            self.win.say("The song has no video in it. Bring in the sound of a video first, from the File menu.")
            return
        self.win.say(words)

    def timecode_extra(self):
        """For T (say_state): video time code when the song has a video."""
        return video.here_words(self.win.song, self.win.playhead)

    def chapter_markers(self):
        """Song > Markers from the video's chapters."""
        words = video.chapter_markers(self.win.song, self.win.playhead)
        if words.startswith("Made "):
            self.win.changed(words)
        else:
            self.win.say(words)
