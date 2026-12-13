"""Sona Studio's window side of audio editing: the Clip menu of the menu
bar, its lines in the clip's own menu (Shift+Enter), the keys, the short
preview after an edit, and what needs the engine (measuring a sound file,
rendering a clip or a track on its own). What is done and said is worked
out in audioedit.py, which has no window, so the tests try it.

Keys, in Song:
    Alt+[, Alt+]                trim the clip's start, its end, to the playhead
    Alt+Page Down, Alt+Page Up  the next peak in the clip, the one before
    Alt+Home                    the clip's loudest moment
    F                           freeze this track, or unfreeze it

Everything else is in the Clip menu (Alt+C) and in the clip's menu
(Shift+Enter), and found by Find a command (F3).

After an edit of a clip (trim, nudge, slip, fades, its sound...), about
three seconds from a second before the change are played, so the change is
heard; "Hear each edit" in the Clip menu switches that off (kept in
XDG_CONFIG_HOME/sona-studio/audio-edit.json).
"""

import json
import os
import shutil

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import audioedit as ae  # noqa: E402
from . import recordings, takes  # noqa: E402
from . import tempo as tempos  # noqa: E402

HEAR_BEFORE = 1.0       # seconds heard before the change
HEAR_FOR = 3.0          # seconds heard in all


def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "audio-edit.json")


def load_settings(path=None):
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {"hear": bool(data.get("hear", True)) if isinstance(data, dict) else True}


def save_settings(s, path=None):
    path = path or settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(s, f)
        os.replace(path + ".part", path)
    except OSError:
        pass


class AudioEditUI:
    def __init__(self, win, cache_folder):
        self.win = win
        self.cache_folder = cache_folder
        self.settings = load_settings()
        self.busy = False
        self.peaks = {}             # a clip as it is now -> its peaks [(beat, db)]
        self.hearing = 0            # which preview of an edit is playing (0: none)

    # ----- keys -----
    def track_key(self, key, ctrl, shift, alt):
        """A key in Song. True if dealt with."""
        if alt and not ctrl and not shift:
            if key == "bracketleft":
                self.trim_to("start")
                return True
            if key == "bracketright":
                self.trim_to("end")
                return True
            if key in ("Page_Down", "Next", "KP_Page_Down", "KP_Next"):
                self.peak(1)
                return True
            if key in ("Page_Up", "Prior", "KP_Page_Up", "KP_Prior"):
                self.peak(-1)
                return True
            if key in ("Home", "KP_Home"):
                self.peak(0)
                return True
            return False
        if not alt and not ctrl and not shift and key in ("f", "F"):
            self.toggle_freeze()
            return True
        return False

    def trim_lines(self, item):
        """The two trim lines, for every clip (ui_edit.fill_clip_menu)."""
        item("Trim its start to the playhead (Alt+[)", lambda: self.trim_to("start"))
        item("Trim its end to the playhead (Alt+])", lambda: self.trim_to("end"))

    def hear_clip(self, end=False):
        """The change of the clip at the playhead heard: from just before
        its start (or its end)."""
        win = self.win
        track = win.current_track()
        found = win.song.item_at(track, win.playhead) if track else None
        if found is not None:
            self.hear(win.song.item_end(found) if end else found["start"])

    # ----- after an edit -----
    def done(self, result, hear=True):
        """result: (point or None, words) from audioedit. Says it; after a
        change, the song goes to the engine and the change is heard."""
        point, words = result
        win = self.win
        if point is None:
            win.say(words)
            return False
        win.volume_changed()
        win.changed(words)
        if hear:
            self.hear(point)
        return True

    def hear(self, beat):
        """About three seconds from a second before the beat."""
        win = self.win
        if not self.settings["hear"] or win.playing or win.engine is None or not win.engine_ok:
            return
        if win.midi.recording or win.mic.recording:
            return
        tm = tempos.as_map(win.song.tempos)
        start = max(0.0, tm.beat_at(max(0.0, tm.seconds_at(beat) - HEAR_BEFORE)))
        self.hearing += 1
        mine = self.hearing
        win.engine.send("play", None, loop=None, **{"from": start})

        def stop():
            if self.hearing == mine and not win.playing and win.engine is not None:
                win.engine.send("stop")
                self.hearing = 0
            return False
        GLib.timeout_add(int(HEAR_FOR * 1000), stop)

    def toggle_hear(self):
        self.settings["hear"] = not self.settings["hear"]
        save_settings(self.settings)
        self.win.say("Hear each edit: on. A moment of the song is played after each change of a clip."
                     if self.settings["hear"] else
                     "Hear each edit: off. Space plays the song to hear a change.")

    # ----- what needs no engine -----
    def args(self):
        return self.win.song, self.win.track_index, self.win.playhead

    def recording_now(self):
        win = self.win
        if win.midi.recording or win.mic.recording:
            win.say("Recording. Space stops it.", log=False)
            return True
        return False

    def trim_to(self, which):
        if self.recording_now():
            return
        point, words = ae.trim_to(*self.args(), which)
        if point is not None:
            self.win.playhead = float(point)
        self.done((point, words))

    def shape(self, which):
        found, why = ae.sound_clip(*self.args())
        if found is None:
            self.win.say(why)
            return
        word = "in" if which == "fade_in" else "out"
        got = self.win.ask_choice(f"How does {found[1]['loop']['name']} fade {word}?",
                                  [("Cancel", None)] + [(w[0].upper() + w[1:], k) for k, w in ae.SHAPES])
        if got:
            self.done(ae.set_shape(*self.args(), which, got))

    def xfade(self):
        found, why = ae.sound_clip(*self.args())
        if found is None:
            self.win.say(why)
            return
        choices = [("Cancel", None), ("None", 0)] + [(f"{ms} ms", ms) for ms in ae.XFADES_MS if ms in (10, 20, 50, 100, 250, 500)]
        got = self.win.ask_choice(f"How long a crossfade from the clip before into {found[1]['loop']['name']}?", choices)
        if got is not None:
            self.done(ae.set_xfade(*self.args(), got))

    def gain(self):
        from . import clips
        found, why = ae.sound_clip(*self.args())
        if found is None:
            self.win.say(why)
            return
        now = clips.settings(found[1]["loop"])["db"]
        text = self.win.ask_text("The clip's own volume", "Decibels louder, or less than 0 for quieter "
                                 "(-30 to 24; 0 is as it came):", f"{now:g}")
        if text is None:
            return
        try:
            db = float(text.replace(",", ".").replace("dB", "").strip())
        except ValueError:
            self.win.say(f"{text} is not a number of decibels.")
            return
        self.done(ae.set_gain(*self.args(), db))

    def pitch(self):
        found, why = ae.sound_clip(*self.args())
        if found is None:
            self.win.say(why)
            return
        now = ae.own(found[1]["loop"]).get("pitch", 0) / 100.0
        text = self.win.ask_text("Pitch", "Semitones higher, or less than 0 for lower (-24 to 24). "
                                 "Cents after the point: 0.5 is 50 cents:", f"{now:g}")
        if text is None:
            return
        try:
            cents = round(float(text.replace(",", ".").strip()) * 100)
        except ValueError:
            self.win.say(f"{text} is not a number of semitones.")
            return
        self.done(ae.set_pitch(*self.args(), cents))

    def step_pitch(self, cents):
        self.done(ae.step_pitch(*self.args(), cents))

    def toggle(self, flag):
        self.done(ae.toggle(*self.args(), flag))

    def stretch_tempo(self):
        self.done(ae.stretch_to_tempo(*self.args()))

    def stretch_bars(self):
        win = self.win
        found, why = ae.sound_clip(*self.args(), "stretch")
        if found is None:
            win.say(why)
            return
        n = win.ask_number("Stretch to a length", "How many bars long:", 4, 1, 256)
        if not n:
            return
        start = found[1]["start"]
        m = win.song.meter
        bar = m.bar_of(start)
        beats = m.bar_start(bar + n) - m.bar_start(bar)
        self.done(ae.stretch_to_beats(*self.args(), beats))

    # ----- what needs the engine -----
    def engine_ok(self):
        win = self.win
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return False
        if self.busy or win.edit.busy or win.mix.export_busy:
            win.say("Still measuring or exporting. A moment.")
            return False
        return True

    def reverse(self):
        win = self.win
        found, why = ae.sound_clip(*self.args(), "reverse")
        if found is None:
            win.say(why)
            return
        item = found[1]
        loop = item["loop"]
        if ae.follows_tempo(loop) or "round" in (loop.get("cut") or {}) or ae.has_takes(loop):
            self.done(ae.reverse(*self.args()))
            return
        path = win.resolve(loop)
        if path is None:
            win.say(f"The sound file of {loop['name']} is missing, so it can't be reversed.")
            return
        if not self.engine_ok():
            return
        self.busy = True

        def measured(msg):
            self.busy = False
            if not msg.get("ok"):
                win.say(msg.get("error", f"{loop['name']} could not be measured."))
                return
            if found[0] not in win.song.tracks or item not in found[0]["items"]:
                win.say("The clip changed while it was measured; nothing was done.")
                return
            self.done(ae.reverse(win.song, win.song.tracks.index(found[0]), item["start"], msg.get("seconds")))
        win.engine.send("file_scan", measured, file=path, threshold_db=-90, min_silence=60)

    def render_clip(self, track, item, then):
        """Renders one clip on its own (its own volume, fades and changes,
        not the track's), then then(path, beat the file begins at)."""
        win = self.win
        song = win.song
        index = song.tracks.index(track)
        tracks = song.engine_tracks(win.drums, win.patches, win.resolve)
        if takes.has_takes(item["loop"]) and takes.kind(item["loop"]) == "audio":
            mine = takes.engine_clips(song, item, win.resolve)
        else:
            mine = tempos.split_clip(song.engine_clip(item, win.resolve, track), song.tempos)
        mine = [c for c in mine if c]
        if not mine:
            win.say(f"The sound file of {item['loop']['name']} is missing.")
            return
        for i, t in enumerate(tracks):
            t["audible"] = i == index
        et = tracks[index]
        et.update(clips=mine, effects=[], gain_db=0.0)
        for key in ("pan", "output", "sends", "automation"):
            et.pop(key, None)
        start = min(float(c["start"]) for c in mine)
        end = song.item_end(item)
        path = os.path.join(self.cache_folder(), "clip-alone.wav")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.busy = True
        win.stop()
        win.stop_audition()

        def rendered(msg):
            self.busy = False
            win.sync()
            if not msg.get("ok"):
                win.say(msg.get("error", "The clip could not be measured."))
                return
            then(path, start)

        def go(_msg):
            win.engine.send("render", rendered, path=path, start=start, end=end, tail=0)
        win.engine.send("song", go, bpm=song.tempo, tempos=song.engine_tempos(), master_db=0.0,
                        effects=[], automation=[], tracks=tracks, meter=song.meter.engine())

    def scan_clip(self, verb, then, **scan):
        """Renders the clip at the playhead on its own and scans it:
        then(track, item, answer, beat the scan begins at)."""
        win = self.win
        found, why = ae.sound_clip(*self.args(), verb)
        if found is None:
            win.say(why)
            return
        if not self.engine_ok():
            return
        track, item = found
        before = json.dumps(item["loop"], sort_keys=True)

        def rendered(path, start):
            def scanned(msg):
                try:
                    os.remove(path)
                except OSError:
                    pass
                if not msg.get("ok"):
                    win.say(msg.get("error", "The clip could not be measured."))
                    return
                if track not in win.song.tracks or item not in track["items"] \
                        or json.dumps(item["loop"], sort_keys=True) != before:
                    win.say("The clip changed while it was measured; nothing was done.")
                    return
                then(track, item, msg, start)
            win.engine.send("file_scan", scanned, file=path, **scan)
        self.render_clip(track, item, rendered)

    def peak_key(self, item):
        return json.dumps([item["start"], item["loop"], self.win.song.tempos.to_json(), self.win.song.tempo],
                          sort_keys=True, default=str)

    def peak(self, direction):
        """Alt+Page Down (1), Alt+Page Up (-1), Alt+Home (0: the loudest)."""
        win = self.win
        found, why = ae.sound_clip(*self.args(), "measure")
        if found is None:
            win.say(why)
            return
        item = found[1]
        key = self.peak_key(item)

        def go(peaks):
            if not peaks:
                win.say(f"{item['loop']['name']} is silent, so it has no peaks.")
                return
            got = ae.loudest(peaks) if direction == 0 else ae.next_peak(peaks, win.playhead, direction)
            if got is None:
                win.say(f"No more peaks in {item['loop']['name']} {'after' if direction > 0 else 'before'} this.")
                return
            words = ae.peak_words(win.song, item, got, peaks.index(got) + 1, len(peaks))
            if direction == 0:
                words = f"The loudest moment of {item['loop']['name']}: " + words[0].lower() + words[1:]
            win.move_playhead(got[0], words)

        if key in self.peaks:
            go(self.peaks[key])
            return

        def scanned(_track, it, msg, start):
            peaks = ae.peaks_in_song(win.song, it, msg.get("peaks") or [], start)
            self.peaks = {key: peaks}
            go(peaks)
        win.say(f"Finding the peaks of {item['loop']['name']}.", log=False)
        self.scan_clip("measure", scanned, spacing=0.1, below_db=30)

    def strip(self):
        win = self.win
        found, why = ae.sound_clip(*self.args(), "strip")
        if found is None:
            win.say(why)
            return
        if ae.has_takes(found[1]["loop"]):
            self.done(ae.strip(*self.args(), []))
            return
        threshold = win.ask_choice("Strip silence: what counts as silence?",
                                   [("Cancel", None)] + [(w, db) for db, w in ae.THRESHOLDS])
        if threshold is None:
            return
        gap = win.ask_choice("And how long must it be quiet, at least?",
                             [("Cancel", None)] + [(w, s) for s, w in ae.MIN_SILENCES])
        if gap is None:
            return

        def scanned(track, item, msg, start):
            tm = tempos.as_map(win.song.tempos)
            shift = tm.seconds_at(item["start"]) - tm.seconds_at(start)
            sounds = [(a - shift, b - shift) for a, b in (msg.get("sounds") or [])]
            index = win.song.tracks.index(track)
            point, words = ae.strip(win.song, index, item["start"], sounds)
            if point is not None:
                win.playhead = float(point)
            self.done((point, words))
        self.scan_clip("strip", scanned, threshold_db=threshold, min_silence=gap)

    # ----- sound files in, bounce, freeze -----
    def song_folder(self):
        win = self.win
        rel = recordings.song_folder(win.song)
        folder = os.path.join(win.recordings_dir, rel)
        os.makedirs(folder, exist_ok=True)
        return rel, folder

    def import_files(self, paths=None):
        win = self.win
        if paths is None:
            dialog = Gtk.FileChooserDialog(title="Bring in sound files at the playhead", transient_for=win,
                                           action=Gtk.FileChooserAction.OPEN)
            dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Bring in", Gtk.ResponseType.OK)
            dialog.set_select_multiple(True)
            flt = Gtk.FileFilter()
            flt.set_name("Sound files")
            for ext in ae.AUDIO_EXTENSIONS:
                flt.add_pattern("*" + ext)
                flt.add_pattern("*" + ext.upper())
            dialog.add_filter(flt)
            music = os.path.join(os.path.expanduser("~"), "Music")
            if os.path.isdir(music):
                dialog.set_current_folder(music)
            answer = dialog.run()
            paths = dialog.get_filenames() if answer == Gtk.ResponseType.OK else []
            dialog.destroy()
        if not paths:
            return
        if not self.engine_ok():
            return
        rel, folder = self.song_folder()
        beat, index = win.playhead, win.track_index
        got, bad = [], []
        self.busy = True

        def next_one(k):
            if k >= len(paths):
                finish()
                return
            src = paths[k]
            name, ext = os.path.splitext(os.path.basename(src))

            def measured(msg):
                if not msg.get("ok") or not msg.get("seconds"):
                    bad.append(os.path.basename(src))
                    next_one(k + 1)
                    return
                file_name = ae.unique_name(folder, name, ext.lower())
                try:
                    shutil.copyfile(src, os.path.join(folder, file_name))
                except OSError:
                    bad.append(os.path.basename(src))
                    next_one(k + 1)
                    return
                got.append((name, f"{rel}/{file_name}", float(msg["seconds"])))
                next_one(k + 1)
            win.engine.send("file_scan", measured, file=os.path.abspath(src), threshold_db=-90, min_silence=60)

        def finish():
            self.busy = False
            if not got:
                win.say("Nothing was brought in: " + ", ".join(bad) + (" could not be read." if len(bad) == 1
                                                                        else " could not be read."))
                return
            to, words = ae.import_files(win.song, index, beat, got)
            if bad:
                words += f" Not brought in, as they could not be read: {', '.join(bad)}."
            if to is not None:
                win.track_index = to
            words += " The sound files were copied to Music, Sona Studio, Recordings, " + rel.replace("/", ", ") + "."
            self.done((beat, words))
        win.say(f"Bringing in {len(paths)} sound file{'s' if len(paths) != 1 else ''}.", log=False)
        next_one(0)

    def render_track(self, kind, then):
        """Renders the track you are on as it sounds itself (instrument and
        effects, before its volume and pan) into the song's folder; then
        then(index, rel file, seconds, start)."""
        from . import mixing
        win = self.win
        song = win.song
        track = win.current_track()
        if track is None:
            win.say("The song is empty.")
            return
        if mixing.is_bus(track):
            win.say(f"{track['name']} is a bus: bounce or freeze the tracks that go into it.")
            return
        span = ae.track_span(song, track)
        if span is None:
            win.say(f"{track['name']} has nothing on it.")
            return
        if not self.engine_ok():
            return
        rel, folder = self.song_folder()
        file_name = ae.unique_name(folder, f"{track['name']} {kind}", ".wav")
        path = os.path.join(folder, file_name)
        index = song.tracks.index(track)
        tracks, feeding = ae.render_tracks(song, index, song.engine_tracks(win.drums, win.patches, win.resolve))
        self.busy = True
        win.stop()
        win.stop_audition()
        win.say(f"{'Bouncing' if kind == 'bounced' else 'Freezing'} {track['name']}.", log=False)

        def measured(msg):
            self.busy = False
            win.sync()
            if not msg.get("ok") or track not in song.tracks or song is not win.song:
                win.say(msg.get("error", f"{track['name']} could not be rendered."))
                return
            then(song.tracks.index(track), f"{rel}/{file_name}", float(msg["seconds"]), span[0])

        def rendered(msg):
            if not msg.get("ok"):
                self.busy = False
                win.sync()
                win.say(msg.get("error", f"{track['name']} could not be rendered."))
                return
            win.engine.send("file_scan", measured, file=path, threshold_db=-90, min_silence=60)

        def go(_msg):
            win.engine.send("render", rendered, path=path, start=span[0], end=span[1], tail=2,
                            **({"process_muted": feeding} if feeding else {}))
        win.engine.send("song", go, bpm=song.tempo, tempos=song.engine_tempos(), master_db=0.0,
                        effects=[], automation=[], tracks=tracks, meter=song.meter.engine())

    def bounce(self):
        def then(index, rel, seconds, start):
            to, words = ae.bounce(self.win.song, index, rel, seconds, start)
            self.win.track_index = to
            self.done((start, words), hear=False)
        self.render_track("bounced", then)

    def toggle_freeze(self):
        win = self.win
        track = win.current_track()
        if track is None:
            win.say("The song is empty.")
            return
        if ae.is_frozen(track):
            self.done(ae.unfreeze(win.song, win.track_index), hear=False)
            return

        def then(index, rel, seconds, start):
            self.done(ae.freeze(win.song, index, rel, seconds, start), hear=False)
        self.render_track("frozen", then)

    # ----- the clip's menu (Shift+Enter) -----
    def fill_clip_menu(self, menu, item):
        """The lines for a clip of sound (ui_edit.fill_clip_menu)."""
        found, _why = ae.sound_clip(*self.args())
        loop = found[1]["loop"] if found else {}
        o = ae.own(loop)
        item(f"Fade in shape, now {ae.shape_words(o.get('fade_in_shape'))}...", lambda: self.shape("fade_in"))
        item(f"Fade out shape, now {ae.shape_words(o.get('fade_out_shape'))}...", lambda: self.shape("fade_out"))
        x = o.get("xfade")
        item(f"Crossfade with the clip before, now {ae.time_words(x) if x else 'none'}...", self.xfade)
        item("Its own volume in decibels...", self.gain)
        menu.append(Gtk.SeparatorMenuItem())
        item(f"Reverse, now {'backwards' if o.get('reverse') else 'forwards'}", self.reverse)
        item(f"Pitch, now {ae.pitch_words(o.get('pitch', 0))}...", self.pitch)
        item("A semitone higher", lambda: self.step_pitch(100))
        item("A semitone lower", lambda: self.step_pitch(-100))
        item(f"Phase invert, now {'on' if o.get('invert') else 'off'}", lambda: self.toggle("invert"))
        item(f"Mono, now {'on' if o.get('mono') else 'off'}", lambda: self.toggle("mono"))
        item("Stretch to the song's tempo", self.stretch_tempo)
        item("Stretch to a length in bars...", self.stretch_bars)
        item("Strip silence...", self.strip)
        menu.append(Gtk.SeparatorMenuItem())
        item("Next peak (Alt+Page Down)", lambda: self.peak(1))
        item("Previous peak (Alt+Page Up)", lambda: self.peak(-1))
        item("Its loudest moment (Alt+Home)", lambda: self.peak(0))
        item(f"Hear each edit: {'on' if self.settings['hear'] else 'off'}", self.toggle_hear)
        if hasattr(self.win, "sampler"):
            menu.append(Gtk.SeparatorMenuItem())
            item("Make a sampler instrument from this clip...", lambda: self.win.sampler.make_sampler(from_clip=True))
            item("Slice this clip into drum pads...", self.win.sampler.slice_clip)
            item("Turn this clip into notes...", lambda: self.win.sampler.sound_to_notes(from_clip=True))

    # ----- the Clip menu of the menu bar (ui_menus.py) -----
    def actions(self):
        return {
            "ae-trim-start": lambda: self.trim_to("start"), "ae-trim-end": lambda: self.trim_to("end"),
            "ae-fade-in-shape": lambda: self.shape("fade_in"), "ae-fade-out-shape": lambda: self.shape("fade_out"),
            "ae-xfade": self.xfade, "ae-gain": self.gain, "ae-reverse": self.reverse, "ae-pitch": self.pitch,
            "ae-pitch-up": lambda: self.step_pitch(100), "ae-pitch-down": lambda: self.step_pitch(-100),
            "ae-invert": lambda: self.toggle("invert"), "ae-mono": lambda: self.toggle("mono"),
            "ae-stretch-tempo": self.stretch_tempo, "ae-stretch-bars": self.stretch_bars, "ae-strip": self.strip,
            "ae-peak-next": lambda: self.peak(1), "ae-peak-previous": lambda: self.peak(-1),
            "ae-peak-loudest": lambda: self.peak(0), "ae-import": self.import_files, "ae-bounce": self.bounce,
            "ae-freeze": self.toggle_freeze, "ae-hear": self.toggle_hear,
        }

    def checks(self):
        win = self.win
        track = win.current_track()
        found, _why = ae.sound_clip(*self.args())
        o = ae.own(found[1]["loop"]) if found else {}
        return {"ae-reverse": bool(o.get("reverse")), "ae-invert": bool(o.get("invert")),
                "ae-mono": bool(o.get("mono")), "ae-freeze": bool(track and ae.is_frozen(track)),
                "ae-hear": self.settings["hear"]}
