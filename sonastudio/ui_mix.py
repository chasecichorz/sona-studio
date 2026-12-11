"""Sona Studio's window side of mixing: automation, buses and sends,
sidechains, export choices, autosave and backups, and naming and moving
tracks. What is done and said is worked out in automation.py, mixing.py,
exporting.py and autosave.py, which have no window, so the tests can try
them; engine/mix.h is the sound's side.

The window (sona-studio) makes one MixUI and calls it from its keys
(track_key in Song, window_key anywhere), from playing and stopping, and
from the engine's news; the track's menu and the Song menu (F10) get lines
from here.

Keys:

  In Song
    A                   automation of this track: its volume, pan, mute,
                        sends and any setting of its sound or effects, as
                        lists of points (Shift+A: the whole song's)
    B                   sends and output of this track: to which buses it
                        sends and how much, and where its sound goes
    Shift+B             a new bus (after the track you are on)
    Shift+F2            rename this track or bus
    Alt+Shift+Up, Alt+Shift+Down  move this track up or down in Song

  Anywhere
    Control+Shift+A     record automation on or off: while it is on and
                        the song plays, the volume, pan, mute and settings
                        you move (keys, the Settings window, a MIDI knob)
                        are written as points
    Control+Shift+F     export choices: the kind of sound file, its
                        quality, how loud, and what part of the song;
                        Control+E then exports that way
"""

import os
import subprocess
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import automation, autosave, exporting, mixing, pan, sounds  # noqa: E402
from .ui_plugins import Window, ask_text, choose, run  # noqa: E402

AUTOMATION_KEYS = """Automation keys:
In Settings (the left list): Up and Down choose what moves; Enter or Tab
goes to its points; Delete takes all its points away; the last line adds a
setting of the track's sound or one of its effects.
In Points: Up and Down go from point to point (the playhead goes with
them); Insert or A adds a point at the playhead, at the value there; Left
and Right change the value (Page Up and Page Down more); Enter types a
value; Shift+Left and Shift+Right move the point a beat (with Control, a
bar); C changes how it goes on to the next point: a straight line, a
smooth curve, or a jump; Delete takes it away; Control+C copies the
points of the marked bars (or all of them), Control+V pastes them at the
playhead.
Space plays the song or stops it. R chooses how recording writes: touch,
latch or write. Escape closes; Control+Z in Song undoes."""

SENDS_KEYS = """Sends keys:
Up and Down go through the sends, then the output, the last line.
Insert or A adds a send to a bus (or makes a new bus); Left and Right make
a send a decibel quieter or louder; Enter types its level; P takes it
before or after the track's volume; Delete takes it away. On the output,
Enter chooses where the track's sound goes: to the whole song, or into a
bus. Space plays the song or stops it; Escape closes."""


class MixUI:
    def __init__(self, win, studio_folder, cache_folder):
        self.win = win
        self.studio_folder = studio_folder
        self.cache_folder = cache_folder
        self.recorder = automation.Recorder(self.load_mode())
        self.copied_points = None
        self.polled_at = None           # (beat, clock) of the last answer while playing
        self.settings = autosave.load_settings()
        self.last_autosave = time.monotonic()
        self.autosave_failed = False
        self.export_busy = False
        self.automation_once = self.sends_once = False
        GLib.timeout_add_seconds(15, self.autosave_tick)

    # ----- keys -----
    def track_key(self, key, ctrl, shift, alt):
        """A key in Song, before the others. True if dealt with."""
        if alt and shift and not ctrl and key in ("Up", "Down", "KP_Up", "KP_Down"):
            self.move(-1 if "Up" in key else 1)
            return True
        if alt or ctrl:
            return False
        if key == "F2" and shift:
            self.rename()
            return True
        if key in ("a", "A"):
            self.open_automation(whole_song=shift)
            return True
        if key in ("b", "B"):
            if shift:
                self.new_bus()
            else:
                self.open_sends()
            return True
        if self.on_bus() and not shift and key in ("o", "O", "p", "P"):
            self.say_bus()
            return True
        if self.on_bus() and shift and key in ("Up", "Down", "KP_Up", "KP_Down"):
            self.say_bus()
            return True
        return False

    def window_key(self, key, lower, ctrl, shift, alt, typing):
        """A key anywhere in the window. True if dealt with."""
        win = self.win
        if alt or typing:
            return False
        if ctrl and shift and lower == "a":
            self.toggle_recording()
            return True
        if ctrl and shift and lower == "f":
            self.export_choices()
            return True
        # (Before the Notes list, which F2 alone opens.)
        if key == "F2" and shift and not ctrl and win.focus_in(win.track_list):
            self.rename()
            return True
        # On a bus, the keys of notes and loops say what a bus is instead.
        if not ctrl and self.on_bus() and win.focus_in(win.track_list) and not win.midi.mode \
                and (lower in ("n", "r", "q", "u") or key == "F2" and not shift):
            self.say_bus()
            return True
        return False

    def on_bus(self):
        return mixing.is_bus(self.win.current_track())

    def say_bus(self):
        track = self.win.current_track()
        self.win.say(f"{track['name']} is a bus: it plays no notes or loops, it mixes what tracks send to it. "
                     "B on a track sends to it; E gives the bus effects, A automation.")

    # ----- naming and order -----
    def rename(self):
        win = self.win
        track = win.current_track()
        if track is None:
            win.say("The song is empty.")
            return
        name = win.ask_text("Rename", f"New name for {track['name']}:", track["name"])
        if name is None:
            win.say(f"{track['name']} keeps its name.")
            return
        win.changed(mixing.rename(win.song, win.track_index, name))

    def move(self, direction):
        win = self.win
        if not win.song.tracks:
            win.say("The song is empty.")
            return
        index, words = mixing.move(win.song, win.track_index, direction)
        win.track_index = index
        win.changed(words)
        win.select_track(index)

    # ----- buses and sends -----
    def new_bus(self):
        win = self.win
        name = win.ask_text("New bus", "Name of the bus:", mixing.default_bus_name(win.song))
        if name is None:
            win.say("No bus was made.", log=False)
            return
        index, words = mixing.new_bus(win.song, name, win.track_index if win.song.tracks else None)
        if index < 0:
            win.say(words)
            return
        win.track_index = index
        win.changed(words)
        win.select_track(index)

    def open_sends(self):
        win = self.win
        track = win.current_track()
        if track is None:
            win.say("The song is empty. Copy a loop and paste it first.")
            return
        dialog = SendsDialog(win, self, win.track_index)
        hint = "" if self.sends_once else " A adds a send. F1 says the other keys."
        self.sends_once = True
        n = len(mixing.sends_of(track))
        GLib.idle_add(lambda: (dialog.list.get_selected_row() or dialog.list).grab_focus() and False)
        win.say(f"Sends of {track['name']}: {n if n else 'none'}; it goes {mixing.output_words(win.song, track)}.{hint}",
                log=False)
        run(win, dialog)

    def choose_bus(self, parent, index, title):
        """A bus to send to or go into, or None; offers to make one."""
        win = self.win
        track = win.song.tracks[index]
        choices = [(b["id"], b["name"]) for b in mixing.buses(win.song) if b is not track]
        choices.append(("new", "A new bus..."))
        got = choose(win, parent, title, "Buses", choices)
        if got == "new":
            name = ask_text(parent, "New bus", f"Name of the bus (nothing: {mixing.default_bus_name(win.song)}):")
            new_index, words = mixing.new_bus(win.song, name)
            if new_index < 0:
                win.say(words)
                return None
            win.changed(words)
            return win.song.tracks[new_index]["id"]
        return got

    # ----- sidechain (from the Settings window of an effect) -----
    def choose_sidechain(self, parent, where):
        """where: ("effect", track index or None, uid)."""
        win = self.win
        _kind, index, uid = where
        choices = [("own", "Its own sound (no other track)")]
        choices += [(t["id"], f"{t['name']}{', a bus' if mixing.is_bus(t) else ''}")
                    for t in mixing.sidechain_sources(win.song, index)]
        got = choose(win, parent, "Listens to", "Tracks", choices)
        if got is None:
            return
        win.changed(mixing.set_sidechain(win.song, index, uid, None if got == "own" else got))

    def sidechain_words(self, where):
        win = self.win
        _kind, index, uid = where
        effect = next((e for e in sounds.effects_of(win.song, index) if e["uid"] == uid), None)
        if effect is None:
            return ""
        src = mixing.by_id(win.song, effect.get("sidechain")) if effect.get("sidechain") else None
        return f"Listens to: {src['name'] if src else 'its own sound'} (Enter chooses a track)"

    # ----- automation -----
    def open_automation(self, whole_song=False):
        win = self.win
        track = None if whole_song else win.current_track()
        if not whole_song and track is None:
            win.say("The song is empty. Copy a loop and paste it first.")
            return
        dialog = AutomationDialog(win, self, None if whole_song else win.track_index)
        hint = "" if self.automation_once else " Up and Down choose a setting; Tab goes to its points. F1 says the keys."
        self.automation_once = True
        GLib.idle_add(lambda: (dialog.lanes.get_selected_row() or dialog.lanes).grab_focus() and False)
        n = sum(1 for lane in automation.lanes_of(win.song, track) if lane.get("points"))
        win.say(f"Automation of {dialog.whose}: {n if n else 'nothing'} automated.{hint}", log=False)
        run(win, dialog)

    def load_mode(self):
        try:
            import json
            with open(self.mode_path(), encoding="utf-8") as f:
                mode = json.load(f).get("mode")
            return mode if mode in automation.MODES else "touch"
        except (OSError, ValueError, AttributeError):
            return "touch"

    @staticmethod
    def mode_path():
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(base, "sona-studio", "automation.json")

    def set_mode(self, mode):
        import json
        self.recorder.mode = mode
        try:
            os.makedirs(os.path.dirname(self.mode_path()), exist_ok=True)
            with open(self.mode_path(), "w", encoding="utf-8") as f:
                json.dump({"mode": mode}, f)
        except OSError:
            pass
        self.win.say(f"Recording automation in {automation.MODE_WORDS[mode]}.")

    def toggle_recording(self):
        win = self.win
        r = self.recorder
        if r.armed:
            if r.recording():
                self.finish_recording(win.play_beat)
            r.armed = False
            win.controls.sync()
            win.say("Recording automation off.")
            return
        r.armed = True
        if win.playing:
            r.start(win.play_beat)
        win.controls.sync()      # every move of a knob is told now
        win.say(f"Recording automation on, in {automation.MODE_WORDS[r.mode]}. Play the song and move a "
                "setting: the volume, the pan, a setting in the Settings window, or a MIDI knob.")

    def wants_moves(self):
        return self.recorder.armed

    def overrides(self):
        return self.recorder.overrides() if self.recorder.recording() else None

    def beat_now(self):
        win = self.win
        if not win.playing or self.polled_at is None:
            return win.playhead
        beat, at = self.polled_at
        return beat + (time.monotonic() - at) * win.song.bpm_at(beat) / 60.0

    # hooks from the window
    def play_started(self, beat):
        self.polled_at = (beat, time.monotonic())
        if self.recorder.armed:
            self.recorder.start(beat)

    def polled(self, beat):
        self.polled_at = (beat, time.monotonic())
        if self.recorder.recording() and self.recorder.tick(beat, time.monotonic()):
            self.win.sync()      # a setting let go goes back to its lane

    def stopped(self, beat):
        if self.recorder.recording():
            self.finish_recording(beat)
            if self.recorder.armed:
                self.recorder.started = None

    def finish_recording(self, beat):
        win = self.win
        words = self.recorder.stop(win.song, beat)
        if words:
            win.changed(words + " Control+Z takes it away; A shows the points.")

    def recording(self):
        return self.recorder.recording()

    def record(self, owner, wanted, value, words):
        """A setting moved while automation is recorded: written, held in
        the engine, said."""
        win = self.win
        self.recorder.touch(win.song, owner, wanted, self.beat_now(), value, time.monotonic())
        win.sync()
        win.say(words, log=False)
        win.update_status()

    def current_value(self, owner, wanted):
        key = automation.lane_key(owner, wanted)
        held = self.recorder.overrides()
        if key in held:
            return held[key]
        lane = automation.find(self.win.song, owner, wanted)
        static = automation.static_value(self.win.song, owner, wanted)
        if lane is not None and lane.get("points"):
            return automation.value_at(lane, self.beat_now(), static)
        return static

    def record_volume(self, step, whole_song=False):
        """Control+Up and Down while recording: True if it was written."""
        if not self.recording():
            return False
        win = self.win
        owner = None if whole_song else win.current_track()
        if not whole_song and owner is None:
            return False
        wanted = {"what": "volume"}
        low, high = automation.limits(wanted, owner)
        new = max(low, min(high, round(self.current_value(owner, wanted)) + step))
        name = "The whole song" if owner is None else owner["name"]
        self.record(owner, wanted, new, f"Recording {name}: {automation.value_words(wanted, new, owner)}.")
        return True

    def record_pan(self, direction, fine=False, centre=False):
        if not self.recording():
            return False
        win = self.win
        owner = win.current_track()
        if owner is None:
            return False
        wanted = {"what": "pan"}
        now = int(round(self.current_value(owner, wanted)))
        new = 0 if centre else pan._next(now, direction, fine)
        self.record(owner, wanted, new, f"Recording {owner['name']}: {pan.words(new)}.")
        return True

    def record_mute(self):
        if not self.recording():
            return False
        owner = self.win.current_track()
        if owner is None:
            return False
        wanted = {"what": "mute"}
        new = 0.0 if self.current_value(owner, wanted) >= 0.5 else 1.0
        self.record(owner, wanted, new, f"Recording {owner['name']}: {'muted' if new else 'heard'}.")
        return True

    def param_moved(self, where, p, value):
        """A setting changed in the Settings window, or by a MIDI knob,
        while automation is recorded."""
        if not self.recording():
            return
        win = self.win
        owner, wanted = self.param_lane(where, p)
        if wanted is None:
            return
        self.recorder.touch(win.song, owner, wanted, self.beat_now(), value, time.monotonic())
        win.sync()

    def param_lane(self, where, p):
        """(owner, the lane's description) for a plugin's setting."""
        win = self.win
        if where[0] == "track":
            if not 0 <= where[1] < len(win.song.tracks):
                return None, None
            owner = win.song.tracks[where[1]]
            return owner, {"what": "param", "effect": None, "param": p.get("id", ""), "name": p.get("name", ""),
                           "owner": sounds.plugin_of(owner)}
        index, uid = where[1], where[2]
        owner = None if index is None else win.song.tracks[index]
        effect = next((e for e in sounds.effects_of(win.song, index) if e["uid"] == uid), None)
        return owner, {"what": "param", "effect": uid, "param": p.get("id", ""), "name": p.get("name", ""),
                       "owner": effect["name"] if effect else "an effect"}

    def on_event(self, msg):
        """A knob moved while automation is recorded ("control_move"). True
        if it was that."""
        if msg.get("event") != "control_move":
            return False
        if not self.recording():
            return True
        win = self.win
        tid, uid = msg.get("track") or None, msg.get("effect") or None
        index = mixing.index_of(win.song, tid) if tid else None
        if tid and index < 0:
            return True
        where = ("track", index) if uid is None else ("effect", index, uid)
        self.param_moved(where, {"id": msg.get("param", ""), "name": msg.get("name", "")}, float(msg.get("value", 0)))
        return True

    def state_words(self):
        """For T: what is automated on this track at the playhead."""
        win = self.win
        track = win.current_track()
        beat = win.play_beat if win.playing else win.playhead
        out = ""
        if track is not None:
            here = automation.at_words(win.song, track, beat)
            if here:
                out += f" {track['name']} here: {here}."
        song_here = automation.at_words(win.song, None, beat)
        if song_here:
            out += f" The whole song here: {song_here}."
        if self.recorder.armed:
            out += f" Recording automation, {self.recorder.mode}."
        return out

    # ----- exporting -----
    def export_choices(self):
        win = self.win
        if not win.song.end():
            win.say("The song is empty, so there is nothing to export.")
            return
        dialog = ExportDialog(win, self)
        dialog.show_all()
        answer = dialog.run()
        choice = dialog.chosen() if answer == Gtk.ResponseType.OK else None
        dialog.destroy()
        if choice is None:
            win.say("Nothing was exported.", log=False)
            return
        options, what, part = choice
        if exporting.tidy(options) != exporting.of(win.song):
            win.song.export = exporting.tidy(options)
            win.song.changed = True
            win.update_status()
        if what == "stems":
            self.export_stems(part)
        else:
            self.export(part)

    def export(self, part=None):
        """Control+E: the song (or a part of it) as the song's choices say."""
        win = self.win
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        if self.export_busy or win.edit.busy:
            win.say("Still measuring or exporting. A moment.")
            return
        song = win.song
        end = song.end()
        if not end:
            win.say("The song is empty, so there is nothing to export.")
            return
        part = part or ("song", "The whole song", 0.0, end)
        key, words, start, stop = part
        o = exporting.of(song)
        win.stop()
        win.stop_audition()
        what = None if key == "song" else words.split(", ", 1)[-1] if key == "marked" else words
        name = exporting.file_name(song.name, o, what)
        path = os.path.join(self.studio_folder(), name)
        as_said = f"Exporting {'the song' if key == 'song' else words[0].lower() + words[1:]} as {exporting.words(o)}."
        if song.export is None:
            as_said = "Exporting the song as a sound file." if key == "song" else as_said
        win.say(as_said)
        self.render_to(path, o, start, stop, lambda msg: self.exported(msg, path, o), title=song.name)

    def render_to(self, path, o, start, stop, done, title=None, **more):
        """The engine writes the file; for MP3 and Opus, ffmpeg then makes
        it from the engine's WAV. done(msg) is called with the engine's
        answer (and "error" if ffmpeg failed)."""
        win = self.win
        lossy = exporting.ffmpeg_args(o, "a", "b") is not None
        target = path + ".engine.wav" if lossy else path
        args = exporting.engine_render(o, target)
        args.update(start=start, end=stop, **more)
        self.export_busy = True

        def rendered(msg):
            if not msg.get("ok") or not lossy:
                self.export_busy = False
                done(msg)
                return
            try:
                proc = subprocess.Popen(exporting.ffmpeg_args(o, target, path, title), stdout=subprocess.DEVNULL,
                                        stderr=subprocess.PIPE, text=True)
            except OSError:
                self.export_busy = False
                done({"ok": False, "error": "ffmpeg, which makes MP3 and Opus files, is not there."})
                return

            def ended(_pid, status):
                err = proc.stderr.read() if proc.stderr else ""
                proc.wait()
                try:
                    os.remove(target)
                except OSError:
                    pass
                self.export_busy = False
                if status != 0:
                    done({"ok": False, "error": f"The {exporting.SHORT[o['format']]} file could not be made. {err[:200]}"})
                else:
                    done(dict(msg, path=path))
            GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, ended)
        win.engine.send("render", rendered, **args)

    def exported(self, msg, path, o):
        win = self.win
        win.on_exported(msg, path)
        if msg.get("ok") and o.get("loudness") is not None:
            win.say(exporting.loudness_words(o["loudness"], msg.get("lufs")).strip())

    def export_stems(self, part):
        """Each track on its own (as it sounds itself, without its sends and
        not through a bus) and each bus (with what is sent to it and goes
        into it), each as long as the part, so that they line up."""
        win = self.win
        song = win.song
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        if self.export_busy or win.edit.busy:
            win.say("Still measuring or exporting. A moment.")
            return
        _key, _words, start, stop = part
        todo = [i for i, t in enumerate(song.tracks)
                if song.audible(t) and (t["items"] or (mixing.is_bus(t) and mixing.feeders(song, t)))]
        if not todo:
            win.say("Every track is muted, so there is nothing to export.")
            return
        win.stop()
        win.stop_audition()
        o = exporting.of(song)
        folder_name = f"{song.name.replace('/', '-')} tracks"
        folder = os.path.join(self.studio_folder(), folder_name)
        n = len(todo)
        win.say(f"Exporting {n} track{'s' if n != 1 else ''} and buses, each as a sound file of its own, as "
                f"{exporting.words(o)}.")
        made, failed = [], []

        def next_one(k):
            if k >= len(todo):
                finish()
                return
            i = todo[k]
            track = song.tracks[i]
            path = os.path.join(folder, f"{k + 1:02d} {track['name'].replace('/', '-')}{exporting.extension(o)}")
            tracks = song.engine_tracks(win.drums, win.patches, win.resolve)
            feeding = []
            if mixing.is_bus(track):
                into = {t["id"] for t in song.tracks if mixing.leads_to(song, t, track["id"])}
                for t, et in zip(song.tracks, tracks):
                    et["audible"] = t is track or t["id"] in into
                    if et["audible"] is False and song.audible(t):
                        feeding.append(t["id"])
            else:
                for t, et in zip(song.tracks, tracks):
                    et["audible"] = t is track
                    if t is track:
                        et.pop("output", None)      # as it sounds itself, not through its bus
                        et.pop("sends", None)
                    elif song.audible(t) and not mixing.is_bus(t):
                        feeding.append(t["id"])     # (a track its compressor listens to goes on)

            def rendered(msg):
                (made if msg.get("ok") else failed).append(track["name"])
                next_one(k + 1)

            def go(_msg):
                self.render_to(path, o, start, stop, rendered, title=f"{song.name}, {track['name']}",
                               **({"process_muted": feeding} if feeding else {}))
            win.engine.send("song", go, bpm=song.tempo, tempos=song.engine_tempos(), master_db=song.master_db(),
                            effects=song.engine_effects(), automation=song.engine_automation(), tracks=tracks)

        def finish():
            win.sync()
            words = (f"Exported {len(made)} sound file{'s' if len(made) != 1 else ''} to Music, Sona Studio, "
                     f"{folder_name}. Each is as long as the others, so they line up.")
            if failed:
                words += f" Not exported: {', '.join(failed)}."
            win.say(words)
        next_one(0)

    # ----- autosave -----
    def autosave_tick(self):
        win = self.win
        minutes = self.settings["minutes"]
        if win.closing:
            return False
        if not minutes or not win.song.changed or not any(t["items"] for t in win.song.tracks):
            return True
        if time.monotonic() - self.last_autosave < minutes * 60:
            return True
        self.last_autosave = time.monotonic()
        try:
            autosave.write(win.song)
            self.autosave_failed = False
        except OSError as e:
            if not self.autosave_failed:
                win.say(f"Autosave could not write the song: {e.strerror}. Save it with Control+S.")
            self.autosave_failed = True
        return True

    def saved(self):
        """The song was saved, opened anew or left: its autosave goes."""
        autosave.remove()
        self.last_autosave = time.monotonic()

    def backup_before_save(self, path):
        """Called just before the song is written over its file."""
        try:
            autosave.keep_backup(path, self.studio_folder(), self.win.song.name, self.settings["backups"])
        except OSError:
            pass

    def offer_recovery(self):
        """At the start: a song a Sona Studio left unsaved when it stopped."""
        win = self.win
        left = autosave.left_behind()
        if not left:
            return
        info = left[0]
        answer = win.ask_choice(
            f"Sona Studio stopped without saving {info.get('name') or 'a song'}. It was autosaved"
            f"{autosave.when_words(info.get('time'))}. Bring it back?",
            [("Throw it away", "away"), ("Not now", "later"), ("Bring it back", "back")])
        if answer == "back":
            song, words = autosave.recover(info)
            if song is None:
                win.say(words)
                return
            win.stop()
            win.song = song
            win.playhead, win.track_index, win.loop_on, win.loop_range = 0.0, 0, False, None
            win.arrange.song_changed()
            win.follow_song_words()
            autosave.throw_away(info)
            autosave.write(song)            # kept safe again, now as this window's
            win.changed(words)
        elif answer == "away":
            autosave.throw_away(info)
            win.say("The autosaved song was thrown away.")
        else:
            win.say("It is kept: it is offered again the next time Sona Studio starts.")

    def set_autosave(self, minutes=None, backups=None):
        if minutes is not None:
            self.settings["minutes"] = minutes
        if backups is not None:
            self.settings["backups"] = backups
        try:
            autosave.save_settings(self.settings)
        except OSError as e:
            self.win.say(f"The choice could not be kept: {e.strerror}.")
            return
        self.win.say(f"{autosave.minutes_words(self.settings['minutes'])}. {autosave.backups_words(self.settings['backups'])}.")

    def open_backup(self):
        win = self.win
        found = autosave.backups(self.studio_folder(), win.song.name)
        if not found:
            win.say(f"There are no backups of {win.song.name} yet. One is kept each time the song is saved over its file.")
            return
        choices = [(p, os.path.basename(p)[:-len(autosave.EXTENSION)]) for p in found]
        got = choose(win, win, "Open a backup", f"Backups of {win.song.name}", choices)
        if got:
            win.open_path(got)

    # ----- menus -----
    def add_to_track_menu(self, item, has):
        track = self.win.current_track()
        item("Rename... (Shift+F2)", self.rename, has)
        item("Move up (Alt+Shift+Up)", lambda: self.move(-1), has)
        item("Move down (Alt+Shift+Down)", lambda: self.move(1), has)
        item("Automation... (A)", lambda: self.open_automation(), has)
        item("Sends and output... (B)", self.open_sends, has)
        item("New bus... (Shift+B)", self.new_bus)
        del track

    def fill_song_menu(self, menu):
        win = self.win

        def item(label, action, into=menu):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _m: action())
            into.append(mi)
            return mi

        menu.append(Gtk.SeparatorMenuItem())
        item("Automation of the whole song... (Shift+A)", lambda: self.open_automation(True))
        r = self.recorder
        item(f"Record automation: {'on' if r.armed else 'off'} (Control+Shift+A)", self.toggle_recording)
        top = Gtk.MenuItem(label=f"How recording writes: {r.mode}")
        inner = Gtk.Menu()
        for mode in automation.MODES:
            label = automation.MODE_WORDS[mode][0].upper() + automation.MODE_WORDS[mode][1:]
            item(label + (" (now)" if mode == r.mode else ""), lambda m=mode: self.set_mode(m), inner)
        top.set_submenu(inner)
        menu.append(top)
        item("New bus... (Shift+B)", self.new_bus)
        menu.append(Gtk.SeparatorMenuItem())
        item(f"Export choices... (Control+Shift+F), now {exporting.words(exporting.of(win.song))}", self.export_choices)
        top = Gtk.MenuItem(label=autosave.minutes_words(self.settings["minutes"]))
        inner = Gtk.Menu()
        for m in autosave.MINUTES:
            item(autosave.minutes_words(m) + (" (now)" if m == self.settings["minutes"] else ""),
                 lambda m=m: self.set_autosave(minutes=m), inner)
        top.set_submenu(inner)
        menu.append(top)
        top = Gtk.MenuItem(label=autosave.backups_words(self.settings["backups"]))
        inner = Gtk.Menu()
        for b in autosave.BACKUPS:
            item(autosave.backups_words(b) + (" (now)" if b == self.settings["backups"] else ""),
                 lambda b=b: self.set_autosave(backups=b), inner)
        top.set_submenu(inner)
        menu.append(top)
        item("Open a backup of this song...", self.open_backup)


# ----- the Sends window -----

class SendsDialog(Window):
    KEYS = SENDS_KEYS

    def __init__(self, win, mix, index):
        self.index = index
        self.mix = mix
        track = win.song.tracks[index]
        super().__init__(win, f"Sends of {track['name']}", 560, 380)
        self.list = self.make_list("Sends", activated=lambda _r: self.enter())
        self.box.pack_start(self.titled("_Sends", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.add_b = self.button("_Add a send", self.add)
        self.louder_b = self.button("_Louder", lambda: self.step(1))
        self.quieter_b = self.button("_Quieter", lambda: self.step(-1))
        self.pre_b = self.button("_Before or after the volume", self.pre)
        self.remove_b = self.button("Re_move", self.remove)
        self.close_b = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.add_b, self.louder_b, self.quieter_b, self.pre_b, self.remove_b, self.close_b]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.show_sends()

    def track(self):
        return self.win.song.tracks[self.index]

    def show_sends(self, at=None):
        song = self.win.song
        sends = mixing.sends_of(self.track())
        rows = [(k, f"{mixing.send_words(song, s)}, {k + 1} of {len(sends)}") for k, s in enumerate(sends)]
        rows.append(("output", f"Output: {mixing.output_words(song, self.track())} (Enter changes it)"))
        had = self.inside(self.list)
        self.fill(self.list, rows)
        index = next((i for i, (k, _t) in enumerate(rows) if k == at), 0)
        self.select(self.list, index, focus=had)

    def current(self):
        row = self.list.get_selected_row()
        return row.item if row is not None else None

    def did(self, words, at=None):
        self.win.changed(words)
        self.show_sends(at if at is not None else self.current())

    def add(self):
        bus = self.mix.choose_bus(self, self.index, "Send to which bus")
        if bus is None:
            self.say("No send was added.", log=False)
            return
        k, words = mixing.add_send(self.win.song, self.index, bus)
        self.did(words, k if k >= 0 else None)

    def step(self, by):
        k = self.current()
        if not isinstance(k, int):
            self.say("Choose a send first.", log=False)
            return
        self.win.volume_changed()
        self.did(mixing.step_send(self.win.song, self.index, k, by), k)

    def pre(self):
        k = self.current()
        if not isinstance(k, int):
            self.say("Choose a send first.", log=False)
            return
        send = mixing.sends_of(self.track())[k]
        self.did(mixing.set_send(self.win.song, self.index, k, pre=not send.get("pre")), k)

    def remove(self):
        k = self.current()
        if not isinstance(k, int):
            self.say("Choose a send first.", log=False)
            return
        self.did(mixing.remove_send(self.win.song, self.index, k))

    def enter(self):
        k = self.current()
        song = self.win.song
        if k == "output":
            choices = [("song", "To the whole song")] + [(b["id"], f"Into {b['name']}")
                                                         for b in mixing.destinations(song, self.track())]
            got = choose(self.win, self, "Where the sound goes", "Outputs", choices)
            if got is None:
                return
            self.did(mixing.set_output(song, self.index, None if got == "song" else got), "output")
            return
        if not isinstance(k, int):
            return
        send = mixing.sends_of(self.track())[k]
        typed = ask_text(self, "Send level", f"Level of the send, now {mixing.db_words(send['db'])}. Decibels, minus 60 to 6:")
        if typed is None:
            return
        self.did(mixing.set_send(song, self.index, k, db=typed.lower().replace("minus", "-").replace("db", "").strip()), k)

    def on_key(self, key, ctrl, shift, alt, typing):
        if alt or ctrl or typing or not self.inside(self.list):
            return False
        actions = {"Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Insert": self.add,
                   "KP_Insert": self.add, "a": self.add, "A": self.add, "p": self.pre, "P": self.pre,
                   "Delete": self.remove, "KP_Delete": self.remove, "Return": self.enter, "KP_Enter": self.enter,
                   "space": self.play_or_stop}
        if key in actions:
            actions[key]()
            return True
        return False


# ----- the Automation window -----

class AutomationDialog(Window):
    KEYS = AUTOMATION_KEYS

    def __init__(self, win, mix, index):
        self.index = index
        self.mix = mix
        self.whose = "the whole song" if index is None else win.song.tracks[index]["name"]
        super().__init__(win, f"Automation of {self.whose}", 680, 480)
        self.texts = {}         # a plugin's own words for values: {value: words}
        panes = Gtk.Box(spacing=6)
        self.lanes = self.make_list("Settings that can move")
        self.lanes.connect("row-selected", lambda *_a: self.lane_chosen())
        self.lanes.connect("row-activated", lambda *_a: self.to_points())
        self.points = self.make_list("Points")
        self.points.connect("row-selected", lambda *_a: self.point_chosen())
        self.points.connect("row-activated", lambda *_a: self.type_value())
        self.lanes_frame = self.titled("S_ettings", self.lanes, width=260)
        self.points_frame = self.titled("_Points", self.points)
        panes.pack_start(self.lanes_frame, False, True, 0)
        panes.pack_start(self.points_frame, True, True, 0)
        self.box.pack_start(panes, True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.add_b = self.button("_Add a point here", self.add_point)
        self.value_b = self.button("T_ype a value", self.type_value)
        self.shape_b = self.button("S_hape", self.shape)
        self.remove_b = self.button("Re_move", self.remove)
        self.mode_b = self.button(f"_Recording: {mix.recorder.mode}", self.choose_mode)
        self.close_b = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.lanes, self.points, self.add_b, self.value_b, self.shape_b, self.remove_b, self.mode_b,
                      self.close_b]
        for b in self.stops[2:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.offered = []
        self.show_lanes()

    # what is shown
    def owner(self):
        return None if self.index is None else self.win.song.tracks[self.index]

    def show_lanes(self, at=None):
        song = self.win.song
        owner = self.owner()
        self.offered = automation.lanes_offered(song, owner)
        rows = [(k, automation.lane_words(song, owner, lane)) for k, lane in enumerate(self.offered)]
        rows.append(("add", "Add a setting of the sound or an effect..." if owner is not None
                     else "Add a setting of one of the whole song's effects..."))
        had = self.inside(self.lanes)
        self.fill(self.lanes, rows)
        index = at if isinstance(at, int) and at < len(rows) else 0
        self.select(self.lanes, index, focus=had)
        self.lane_chosen()

    def wanted(self):
        row = self.lanes.get_selected_row()
        if row is None or not isinstance(row.item, int) or row.item >= len(self.offered):
            return None
        lane = self.offered[row.item]
        return {k: v for k, v in lane.items() if k != "points"}

    def lane(self):
        w = self.wanted()
        return automation.find(self.win.song, self.owner(), w) if w else None

    def lane_chosen(self):
        if self.filling:
            return
        self.texts = {}
        self.show_points()
        w = self.wanted()
        if w and w["what"] == "param":
            self.ask_texts()

    def ask_texts(self):
        """The plugin's own words for the values of the points."""
        win = self.win
        lane = self.lane()
        w = self.wanted()
        if lane is None or win.engine is None or not win.engine_ok:
            return
        values = sorted({p["value"] for p in lane["points"]})
        target = self.target(w)
        if target is None:
            return

        def got(msg):
            if msg.get("ok"):
                self.texts = dict(zip(values, msg.get("texts", [])))
                self.show_points(self.point())
        win.engine.send("param_words", got, param=w["param"], values=values, **target)

    def target(self, w):
        owner = self.owner()
        t = {}
        if owner is not None:
            t["track"] = owner["id"]
        if w.get("effect"):
            t["effect"] = w["effect"]
        elif owner is None:
            return None
        return t

    def show_points(self, at=None):
        song = self.win.song
        lane = self.lane()
        w = self.wanted()
        owner = self.owner()
        if w is None:
            rows = [(None, "Choose a setting in the list on the left.")]
        elif lane is None or not lane.get("points"):
            rows = [(None, f"{automation.lane_name(song, owner, w)} does not move yet. Insert adds a point at the "
                           f"playhead.")]
        else:
            n = len(lane["points"])
            rows = [(k, f"{automation.point_words(song, owner, lane, k, self.texts)}, {k + 1} of {n}")
                    for k in range(n)]
        had = self.inside(self.points)
        self.fill(self.points, rows)
        index = at if isinstance(at, int) and at < len(rows) else 0
        self.select(self.points, index, focus=had)
        self.points.get_accessible().set_name(f"Points of {automation.lane_name(song, owner, w)}" if w else "Points")

    def point(self):
        row = self.points.get_selected_row()
        return row.item if row is not None and isinstance(row.item, int) else None

    def point_chosen(self):
        """The playhead goes with the point, quietly (the point is said)."""
        k = self.point()
        lane = self.lane()
        if self.filling or k is None or lane is None:
            return
        beat = lane["points"][k]["beat"]
        if not self.win.playing:
            self.win.playhead = beat
            self.win.refresh_tracks()

    def to_points(self):
        if self.lanes.get_selected_row() is not None and self.lanes.get_selected_row().item == "add":
            self.add_param_lane()
            return
        (self.points.get_selected_row() or self.points).grab_focus()

    def changed(self, words, at=None):
        self.win.changed(words)
        lane_row = self.lanes.get_selected_row()
        here = lane_row.item if lane_row is not None else 0
        keep_focus = self.inside(self.points)
        self.show_lanes(here)
        self.show_points(at)
        if keep_focus:
            (self.points.get_selected_row() or self.points).grab_focus()
        w = self.wanted()
        if w and w["what"] == "param":
            self.ask_texts()

    # changes
    def add_point(self):
        win = self.win
        w = self.wanted()
        if w is None:
            self.say("Choose a setting first.", log=False)
            return
        owner = self.owner()
        beat = win.play_beat if win.playing else win.playhead
        lane = self.lane()
        static = automation.static_value(win.song, owner, w)
        value = automation.value_at(lane, beat, static) if lane else static
        if value is None:
            # A plugin's setting: as it is now.
            target = self.target(w)

            def got(msg):
                v = msg.get("value") if msg.get("ok") else None
                if v is None:
                    self.say(msg.get("error", "The setting could not be read."))
                    return
                k, words = automation.add_point(win.song, owner, w, beat, v)
                self.changed(words, k)
            if target is None:
                return
            win.engine.send("param_words", got, param=w["param"], values=[], **target)
            return
        k, words = automation.add_point(win.song, owner, w, beat, value)
        self.changed(words, k)

    def step(self, by):
        k = self.point()
        w = self.wanted()
        if k is None or w is None:
            self.say("Choose a point first.", log=False)
            return
        self.win.volume_changed()
        self.changed(automation.step_value(self.win.song, self.owner(), w, k, by), k)

    def type_value(self):
        k = self.point()
        w = self.wanted()
        if k is None or w is None:
            self.add_point() if w is not None else self.say("Choose a point first.", log=False)
            return
        lane = self.lane()
        now = automation.value_words(w, lane["points"][k]["value"], self.owner(), self.texts)
        hints = {"volume": "decibels from normal, like minus 6", "pan": "minus 100 (left) to 100 (right), or a name "
                 "like left", "mute": "muted or heard", "send": "decibels, minus 60 to 6",
                 "param": "as the plugin says it, like 1200 Hz, or a percent"}
        typed = ask_text(self, "Value", f"Now {now}. New value, {hints[w['what']]}:")
        if typed is None:
            return
        if w["what"] == "param":
            self.typed_param(w, k, typed)
            return
        value = self.understand(w, typed)
        if value is None:
            self.say(f"{typed} was not understood.")
            return
        self.changed(automation.set_value(self.win.song, self.owner(), w, k, value), k)

    @staticmethod
    def understand(w, typed):
        t = typed.strip().lower()
        if w["what"] == "mute":
            return 1.0 if t in ("muted", "mute", "on", "1", "yes") else 0.0 if t in ("heard", "off", "0", "no") else None
        if w["what"] == "pan":
            for place, name in pan.PLACES:
                if t == name:
                    return place
        t = t.replace("minus", "-").replace("decibels", "").replace("db", "").replace("percent", "").replace("%", "")
        try:
            return float(t.replace(" ", ""))
        except ValueError:
            return None

    def typed_param(self, w, k, typed):
        """A plugin's value typed in its own words: the engine reads it."""
        win = self.win
        target = self.target(w)
        if target is None or win.engine is None:
            return

        def got(msg):
            if not msg.get("ok"):
                self.say(msg.get("error", "The setting could not be found."))
                return
            ps = {p.get("id"): p for p in msg.get("params", [])}
            p = ps.get(w["param"])
            if p is None:
                self.say("The setting could not be found.")
                return

            def set_back(answer):
                if answer.get("understood") is False:
                    self.say(f"{typed} was not understood.")
                    return
                self.changed(automation.set_value(win.song, self.owner(), w, k, answer.get("value")), k)
            win.engine.send("param", set_back, n=p["n"], text=typed, **target)
        win.engine.send("params", got, **target)

    def move(self, beats):
        k = self.point()
        w = self.wanted()
        if k is None or w is None:
            self.say("Choose a point first.", log=False)
            return
        k, words = automation.move_point(self.win.song, self.owner(), w, k, beats)
        self.changed(words, k)

    def shape(self):
        k = self.point()
        w = self.wanted()
        if k is None or w is None:
            self.say("Choose a point first.", log=False)
            return
        self.changed(automation.set_shape(self.win.song, self.owner(), w, k), k)

    def remove(self):
        w = self.wanted()
        if w is None:
            self.say("Choose a setting first.", log=False)
            return
        if self.inside(self.lanes):
            self.changed(automation.clear(self.win.song, self.owner(), w))
            return
        k = self.point()
        if k is None:
            self.say("Choose a point first.", log=False)
            return
        self.changed(automation.remove_point(self.win.song, self.owner(), w, k), max(0, k - 1))

    def copy(self):
        lane = self.lane()
        if lane is None or not lane.get("points"):
            self.say("There are no points here to copy.", log=False)
            return
        marked = self.win.loop_range
        self.mix.copied_points = automation.copy_points(lane, *marked) if marked else automation.copy_points(lane)
        if self.mix.copied_points is None:
            self.say("There are no points in the marked bars.", log=False)
            return
        n = len(self.mix.copied_points["points"])
        self.say(f"Copied {n} point{'s' if n != 1 else ''}{' of the marked bars' if marked else ''}.", log=False)

    def paste(self):
        w = self.wanted()
        if w is None:
            self.say("Choose a setting first.", log=False)
            return
        beat = self.win.play_beat if self.win.playing else self.win.playhead
        self.changed(automation.paste_points(self.win.song, self.owner(), w, self.mix.copied_points, beat))

    def choose_mode(self):
        modes = [(m, automation.MODE_WORDS[m][0].upper() + automation.MODE_WORDS[m][1:]) for m in automation.MODES]
        got = choose(self.win, self, "How recording writes", "Recording", modes)
        if got:
            self.mix.set_mode(got)
            self.mode_b.set_label(f"_Recording: {got}")

    def add_param_lane(self):
        """A setting of the track's sound or one of its effects (or of the
        whole song's effects), chosen from lists."""
        win = self.win
        owner = self.owner()
        holders = []
        if owner is not None and sounds.family(owner["sound"]) in ("notes", "drums"):
            holders.append((("instrument", None), f"The sound: {sounds.plugin_of(owner)}"))
        for e in sounds.effects_of(win.song, self.index):
            holders.append((("effect", e["uid"]), f"The effect {e['name']}"))
        if not holders:
            self.say(f"{self.whose} has no sound or effects with settings. E adds effects.")
            return
        got = choose(win, self, "Whose setting", "Sound and effects", holders)
        if not got:
            return
        kind, uid = got
        target = {}
        if owner is not None:
            target["track"] = owner["id"]
        if uid:
            target["effect"] = uid
        holder_name = sounds.plugin_of(owner) if kind == "instrument" else \
            next(e["name"] for e in sounds.effects_of(win.song, self.index) if e["uid"] == uid)

        def got_params(msg):
            if not msg.get("ok") or not msg.get("params"):
                self.say(msg.get("error", f"{holder_name} has no settings."))
                return
            choices = [(p, f"{p['name']}: {p['text']}") for p in msg["params"]]
            p = choose(win, self, "Which setting", f"Settings of {holder_name}", choices)
            if not p:
                return
            w = {"what": "param", "effect": uid, "param": p.get("id", ""), "name": p["name"], "owner": holder_name}
            beat = win.play_beat if win.playing else win.playhead
            _k, words = automation.add_point(win.song, owner, w, beat, p["value"])
            self.win.changed(words)
            self.show_lanes()
            for i, lane in enumerate(self.offered):
                if automation.same(lane, w):
                    self.select(self.lanes, i, focus=False)
                    self.lane_chosen()
            (self.points.get_selected_row() or self.points).grab_focus()
        if win.engine is None or not win.engine_ok:
            self.say("The sound engine is not running.")
            return
        win.engine.send("params", got_params, **target)

    def on_key(self, key, ctrl, shift, alt, typing):
        if alt or typing:
            return False
        in_points, in_lanes = self.inside(self.points), self.inside(self.lanes)
        if not (in_points or in_lanes):
            return False
        if ctrl and not shift and key in ("c", "C"):
            self.copy()
            return True
        if ctrl and not shift and key in ("v", "V"):
            self.paste()
            return True
        if key in ("Insert", "KP_Insert") or (key in ("a", "A") and not ctrl):
            self.add_point()
            return True
        if key in ("r", "R") and not ctrl:
            self.choose_mode()
            return True
        if key == "space" and not ctrl:
            self.play_or_stop()
            return True
        if key in ("Delete", "KP_Delete"):
            self.remove()
            return True
        if in_lanes:
            if key in ("Return", "KP_Enter", "Right"):
                self.to_points()
                return True
            return False
        if key in ("Left", "Right") and shift:
            way = 1 if key == "Right" else -1
            beats = 1.0 * way
            lane, k = self.lane(), self.point()
            if ctrl and lane is not None and k is not None:
                # A bar: as long as the bar the point is in (meter.py).
                m = self.win.song.meter
                bar = m.bar_of(lane["points"][k]["beat"])
                beats = (m.bar_start(bar + 1) - m.bar_start(bar)) * way
            self.move(beats)
            return True
        if ctrl:
            return False
        actions = {"Left": lambda: self.step(-1), "Right": lambda: self.step(1),
                   "Page_Up": lambda: self.step(5), "Prior": lambda: self.step(5),
                   "Page_Down": lambda: self.step(-5), "Next": lambda: self.step(-5),
                   "c": self.shape, "C": self.shape}
        if key in actions:
            actions[key]()
            return True
        return False


# ----- the Export window -----

def name_button(combo):
    """The button inside a drop-down gets its name and what is chosen, so
    the screen reader says both (as the main window's do)."""
    found = []

    def look(w):
        if isinstance(w, Gtk.ToggleButton):
            found.append(w)
        elif isinstance(w, Gtk.Container):
            w.forall(look)
    combo.forall(look)
    for button in found:
        button.get_accessible().set_name(f"{combo.filter_name}: {combo.get_active_text()}")

class ExportDialog(Gtk.Dialog):
    """Choices for exporting, as plain lists with words."""

    def __init__(self, win, mix):
        super().__init__(title="Export", transient_for=win, modal=True)
        self.win = win
        self.set_default_size(520, 0)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Export", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        o = exporting.of(win.song)
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        box.pack_start(grid, False, False, 0)
        self.ranges = exporting.ranges(win.song, win.loop_range)
        self.combos = {}
        rows = [
            ("what", "_What", [("song", "The song, as one sound file"),
                               ("stems", "Each track and each bus, as sound files of their own (stems)")], "song"),
            ("part", "_Part", [(r[0], r[1]) for r in self.ranges], "song"),
            ("format", "_Kind of file", [(f, exporting.FORMAT_WORDS[f]) for f in exporting.FORMATS], o["format"]),
            ("rate", "_Sample rate", [(r, exporting.RATE_WORDS[r]) for r in exporting.RATES], o["rate"]),
            ("bits", "_Bits", [(b, exporting.BIT_WORDS[b]) for b in exporting.BITS], o["bits"]),
            ("dither", "_Dither", [(False, "No dither"), (True, "Dither when going down to 16 or 24 bits "
                                                                "(a faint noise that keeps quiet endings smooth)")],
             o["dither"]),
            ("quality", "_Quality", [(q, exporting.QUALITY_WORDS[q]) for q in exporting.QUALITIES], o["quality"]),
            ("loudness", "_Loudness", [(v, exporting.LOUDNESS_WORDS[v]) for v in exporting.LOUDNESS], o["loudness"]),
        ]
        for i, (key, label, choices, now) in enumerate(rows):
            lab = Gtk.Label(label=label, use_underline=True, xalign=0)
            combo = Gtk.ComboBoxText()
            for _value, words in choices:
                combo.append_text(words)
            values = [v for v, _w in choices]
            combo.set_active(values.index(now) if now in values else 0)
            combo.values = values
            combo.filter_name = label.replace("_", "")
            combo.get_accessible().set_name(combo.filter_name)
            lab.set_mnemonic_widget(combo)
            combo.connect("changed", lambda _c: self.follow())
            combo.connect("realize", name_button)
            grid.attach(lab, 0, i, 1, 1)
            grid.attach(combo, 1, i, 1, 1)
            self.combos[key] = combo
        self.note = Gtk.Label(label="", xalign=0)
        self.note.set_line_wrap(True)
        box.pack_start(self.note, False, False, 0)
        self.follow()

    def value(self, key):
        c = self.combos[key]
        return c.values[max(0, c.get_active())]

    def options(self):
        return exporting.tidy({k: self.value(k) for k in ("format", "rate", "bits", "dither", "quality", "loudness")})

    def follow(self):
        """Only what goes with the kind of file can be chosen."""
        o = self.options()
        lossless = o["format"] in ("wav", "flac")
        self.combos["bits"].set_sensitive(lossless)
        self.combos["dither"].set_sensitive(lossless)
        self.combos["quality"].set_sensitive(not lossless)
        self.combos["rate"].set_sensitive(o["format"] != "opus")
        self.note.set_text(f"It will be: {exporting.words(o)}.")
        for combo in self.combos.values():
            name_button(combo)

    def chosen(self):
        part = next(r for r in self.ranges if r[0] == self.value("part"))
        return self.options(), self.value("what"), part

