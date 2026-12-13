"""The window's side of recording from a microphone (or any sound input):
Control+R in Song records, Control+Shift+R checks the microphone. The
window (sona-studio) makes one MicUI and calls it from a few places; what
needs no window is in recordings.py, the engine's side in audioin.h.

Nothing is recorded unless the person presses the key, and the microphone
is only open while it is checked or recorded from.

GTK is handed in, so that nothing here is loaded when the tests use the
other modules without a display.
"""

import os

from . import a11y, library, recordings, recsetup, takes
from .song import MAX_BARS

PASSES = 50         # takes kept of one loop recording, for each input

CHECK_HELP = ("Up and Down: the sound inputs. Enter: use this one, and listen to it for three seconds. Speak or "
              "play, and Sona Studio says whether the level is good. H: hear yourself while recording, on or "
              "off. Escape: done. Nothing is recorded here, and the microphone is only open while Sona Studio "
              "listens.")


class MicUI:
    def __init__(self, win, Gtk, Gdk, GLib):
        self.win, self.Gtk, self.Gdk, self.GLib = win, Gtk, Gdk, GLib
        self.recording = False          # from the key until the engine has stopped
        self.starting = False           # the inputs are being looked at; the engine was not asked yet
        self.record_from = 0.0
        self.record_index = 0
        self.take_number = 1
        self.window = None              # the "Check the microphone" window, while it is open
        self.so_far = None              # the engine's "take_so_far", while recording (rescue, below)
        self.rescued = False            # engine_gone() put what was recorded in the song
        self.plan = None                # recsetup.plan of the recording going on
        self.lanes = []                 # each input recorded: {"track" (None: the microphone, no track armed), "index", "numbers"}
        self.notes_tracks = []          # the armed tracks of notes recorded with them
        self.so_far_lanes = []
        self.passes = 0
        self.last_beat = None
        self.only_notes = False

    def engine(self):
        """The engine, once it is running (None before, and after it stopped)."""
        win = self.win
        engine = getattr(win, "engine", None)
        return engine if engine is not None and win.engine_ok else None

    # ----- keys -----
    def key_press(self, key, lower, ctrl, shift, alt, typing):
        """Called first for every key in the window. True if it was dealt
        with here."""
        win = self.win
        if self.recording:
            if key in ("space", "Escape") or (ctrl and lower == "r" and not shift and not alt):
                self.stop_recording()
                return True
            if lower == "c" and not ctrl and not alt and not typing:
                return False            # the click, on or off
            if key in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R",
                       "Caps_Lock", "Insert", "KP_Insert"):
                return True
            win.say("Recording. Space stops it.", log=False)
            return True
        if self.starting:
            return True                 # a moment: the recording is about to begin
        if alt or lower != "r" or typing or win.midi.recording:
            return False
        if not ctrl:
            # R records notes. On a track of recorded sound there are none
            # to record: the key that is meant there is Control+R.
            track = win.current_track()
            if (shift or win.midi.mode or track is None or track["sound"] not in library.AUDIO_SOUNDS
                    or not win.focus_in(win.track_list)):
                return False
            win.say(f"{track['name']} plays recorded loops and has no instrument to play notes on. "
                    f"Control+R records from the microphone.")
            return True
        if shift:
            self.open_check()
        elif win.focus_in(win.track_list):
            self.start_recording()
        else:
            win.say("Recording from the microphone starts in Song: Tab goes there.")
        return True

    # ----- events from the engine -----
    def on_event(self, msg):
        if msg.get("event") == "input_level" and self.window is not None:
            self.window.level(msg)

    # ----- recording -----
    def start_recording(self):
        """Control+R: every armed track, each from its own input (and the
        armed tracks of notes from the MIDI keyboards); with none armed, the
        microphone on the track you are on, as always. Punch, pre-roll, the
        count-in and loop recording as recsetup.plan says."""
        win = self.win
        engine = self.engine()
        if engine is None:
            win.say("The sound engine is not running.")
            return
        if self.recording or self.starting or win.midi.recording or self.window is not None:
            return
        plan = recsetup.plan(win.song, win.playhead, win.loop_on, win.loop_bars() if win.loop_on else None)
        if isinstance(plan, str):
            win.say(plan)
            return
        audio = recsetup.armed_audio(win.song)
        notes = recsetup.armed_notes(win.song)
        self.starting = True
        if not audio and notes:
            self.begin(plan, [], notes, None)
            return
        engine.send("inputs", lambda msg: self.begin(plan, audio, notes, msg))

    def begin(self, plan, audio, notes, answer):
        """The inputs are known: the chosen ones are still there, so the
        engine is asked to record from them."""
        win = self.win
        self.starting = False
        engine = self.engine()
        if engine is None:
            return
        song = win.song
        choice = recordings.load_choice()
        legacy = not audio and not notes
        lanes = []
        if audio or legacy:
            rows = recordings.inputs(answer)
            if rows is not None and not rows:
                win.say("No sound input was found. Plug in a microphone or a sound interface, and try again.")
                return
            for track in audio or [None]:
                r = recsetup.rec_of(track) if track else recsetup.DEFAULT_REC
                if r["input"] or r["input_name"]:
                    if rows is not None and not any(row["id"] == r["input"] for row in rows):
                        win.say(f"{track['name']}: {r['input_name'] or r['input']} is not connected. Plug it in, "
                                f"or choose another input with Shift+I.")
                        return
                    row = next((row for row in rows or [] if row["id"] == r["input"]), {})
                    if r["channels"] and row.get("channels") and max(r["channels"]) > row["channels"]:
                        # (PipeWire would give channels it does not have, silent.)
                        win.say(f"{track['name']}: {r['input_name'] or r['input']} has {row['channels']} channels, "
                                f"so it has no channel {max(r['channels'])}. Shift+I chooses others.")
                        return
                else:
                    gone = recordings.gone_words(rows, choice)
                    if gone:
                        win.say(gone)
                        return
                lanes.append(track)
        folder = os.path.join(win.recordings_dir, recordings.song_folder(song))
        many = PASSES if plan["kind"] == "loop" else 1
        names = recordings.next_takes(folder, many * max(1, len(lanes)))
        specs, self.lanes = [], []
        for j, track in enumerate(lanes):
            mine = [names[k * len(lanes) + j] for k in range(many)]
            path = os.path.join(folder, mine[0][1])
            if track is None:
                spec = {"track": "", "input": choice["input"], "path": path, "monitor": bool(choice["hear"])}
            else:
                r = recsetup.rec_of(track)
                spec = recsetup.lane(track, choice, path, monitor=r["monitor"] in ("on", "auto"))
            if many > 1:
                spec["paths"] = [os.path.join(folder, name) for _n, name in mine]
            specs.append(spec)
            self.lanes.append({"track": track["id"] if track else None, "index": win.track_index if track is None else None,
                               "numbers": {os.path.join(folder, name): n for n, name in mine}})
        self.notes_tracks = [t["id"] for t in notes]
        win.stop()
        win.stop_audition()
        win.midi.leave_mode(say=False)
        win.midi.retarget()
        self.plan = plan
        self.record_from = plan["from"]
        self.record_index = win.track_index
        self.take_number = self.lanes[0]["numbers"].get(specs[0]["path"], 1) if specs else 1
        self.so_far = None
        self.so_far_lanes = []
        self.passes = 0
        self.last_beat = None
        self.recording = True
        self.only_notes = not specs
        win.playing = True
        win.play_beat = plan["from"] - plan["count_in"]
        args = {"from": plan["from"], "count_in": plan["count_in"], "preroll": plan["preroll"]}
        if plan["loop"]:
            args["loop"] = list(plan["loop"])
        if self.only_notes:
            engine.send("record", self.on_started, **args)
        else:
            engine.send("record_audio", self.on_started, lanes=specs, notes=bool(notes), **args)
        if not win.poll_timer:
            win.poll_timer = self.GLib.timeout_add(250, win.poll)
        win.update_status()
        win.rec.sync_monitors()
        bar = win.song.meter.bar_of(plan["from"])
        # Short: the count-in has begun.
        if legacy and plan["kind"] == "plain":
            win.say(f"Recording the microphone from bar {bar}.")
        else:
            n = len(specs) + len(notes)
            what = f"{n} track{'s' if n != 1 else ''}" if n != 1 else (audio or notes)[0]["name"]
            first = recsetup.start_words(plan) or f"Recording from bar {bar}."
            win.say(f"{first[:-1]}: {what}.")

    def on_started(self, msg):
        if getattr(self.win.engine, "gone", False):
            return                      # the engine stopped: engine_gone() says what became of it
        if not msg.get("ok") and self.recording:
            self.recording = False
            self.win.playing = False
            self.win.stop_polling()
            self.win.update_status()
            track = next((t["name"] for t in self.win.song.tracks if t["id"] == msg.get("track")), None)
            self.win.say("Recording could not start. " + (f"{track}: " if track else "") + msg.get("error", ""))
            self.win.rec.sync_monitors()

    def on_poll(self, msg):
        """The engine's answer to "where are you", while recording."""
        win = self.win
        if not self.recording or not msg.get("ok"):
            return
        beat = float(msg.get("beat", 0))
        plan = self.plan
        if plan and plan["loop"] and self.last_beat is not None and beat < self.last_beat - (plan["loop"][1] - plan["loop"][0]) / 2:
            self.passes += 1
            win.say(f"Take {self.passes + 1}.", log=False)
        self.last_beat = beat
        win.play_beat = beat
        if isinstance(msg.get("take_so_far"), dict):
            self.so_far = msg["take_so_far"]
        if isinstance(msg.get("lanes"), list):
            self.so_far_lanes = [x.get("take_so_far") for x in msg["lanes"]]
        win.update_status()
        errors = [x for x in msg.get("lanes") or [] if x.get("input_error")]
        if (not msg.get("playing") or msg.get("input_error") or errors
                or win.song.meter.bar_of(win.play_beat) >= MAX_BARS
                or (plan and plan["stop_at"] is not None and beat >= plan["stop_at"])):
            self.stop_recording()

    def status_words(self):
        """What the status line says in place of "Playing"."""
        win = self.win
        plan = self.plan or {}
        legacy = self.lanes and self.lanes[0]["track"] is None
        what = "the microphone" if legacy else "the armed tracks"
        if win.play_beat < self.record_from and not self.passes:
            return f"Recording {what}: the count-in. "
        if plan.get("kind") == "loop":
            return f"Loop recording {what}, take {self.passes + 1}, bar {win.song.meter.bar_of(win.play_beat)}. "
        return f"Recording {what}, bar {win.song.meter.bar_of(win.play_beat)}. "

    def stop_recording(self):
        win = self.win
        if not self.recording:
            return
        self.recording = False
        win.playing = False
        win.stop_polling()
        engine = getattr(win, "engine", None)
        if engine is None:
            win.update_status()
            return
        engine.send("record_stop" if self.only_notes else "record_audio_stop", self.on_recorded)

    def track_index_of(self, lane):
        if lane["track"] is None:
            return lane["index"]
        return next((i for i, t in enumerate(self.win.song.tracks) if t["id"] == lane["track"]), None)

    def on_recorded(self, msg):
        win = self.win
        song = win.song
        plan = self.plan
        bar = song.meter.bar_of(self.record_from)
        before = len(song.undo_stack)
        said, first_index = [], None
        results = msg.get("lanes") if isinstance(msg.get("lanes"), list) else None
        if not self.only_notes and results is None:
            # The engine could not record at all (one input, as before).
            take, words = recordings.outcome(msg, bar)
            win.update_status()
            win.say(words)
            win.rec.sync_monitors()
            return
        for lane, result in zip(self.lanes, results or []):
            index = self.track_index_of(lane)
            name = song.tracks[index]["name"] if index is not None and index < len(song.tracks) else ""
            legacy = lane["track"] is None
            prefix = "" if legacy or len(self.lanes) == 1 else f"{name}: "
            if isinstance(result.get("takes"), list) and result["takes"]:
                found = [(lane["numbers"].get(t["path"], 0), os.path.relpath(t["path"], win.recordings_dir), t)
                         for t in result["takes"]]
                _t, warn = recordings.outcome(dict(result, take=result["takes"][-1]), bar)
                a, b = plan["loop"]
                index, words = takes.land_audio(song, index if index is not None else 0, found, a, a, b)
                said.append((words + " " + warn).strip())
                first_index = index if first_index is None else first_index
                continue
            take, words = recordings.outcome(result, bar)
            if take is None:
                said.append(prefix + words)
                continue
            rel = os.path.relpath(take["path"], win.recordings_dir)
            n = lane["numbers"].get(take["path"], self.take_number)
            beats = recordings.beats_for(float(take.get("seconds") or 0), song.tempos, self.record_from)
            a, b = recsetup.range_of(plan, beats)
            if index is None:
                index = 0
            index, landed = takes.land_audio(song, index, [(n, rel, take)], self.record_from, a, b, legacy=legacy)
            said.append((landed + " " + words).strip())
            first_index = index if first_index is None else first_index
        notes = msg.get("notes") if isinstance(msg.get("notes"), list) else None
        if notes is not None:
            for tid in self.notes_tracks:
                index = next((i for i, t in enumerate(song.tracks) if t["id"] == tid), None)
                if index is None:
                    continue
                r = recsetup.rec_of(song.tracks[index])
                mine = [n for n in notes if recsetup.keyboard_of(n, r["keyboard"])]
                index2, words = land_played(song, index, mine, plan, r["midi"])
                said.append(words)
                if index2 is not None and first_index is None:
                    first_index = index2
        merge_undo(song, before)
        if first_index is not None:
            win.select_track(first_index)
        if len(song.undo_stack) > before:
            win.changed(" ".join(w for w in said if w))
        else:
            win.update_status()
            win.say(" ".join(w for w in said if w) or "Nothing was recorded.")
        win.rec.sync_monitors()

    def engine_gone(self, was):
        """The engine stopped by itself (ui_guard.gone). A recording that
        was going is kept up to where the engine last wrote the header of
        its sound file, if that is a whole sound file and the engine had
        said where it belongs; otherwise its part file is removed. The
        takes go in the song (so the engine started again gets them) and
        the words are returned for the one sentence; "" when nothing was
        being recorded. was: whether a recording was going (the window
        has already set recording to False)."""
        win = self.win
        self.rescued = False
        self.recording = self.starting = False
        if self.window is not None:
            self.window.engine_stopped()
        if not was:
            return ""
        so_far_lanes = self.so_far_lanes or [self.so_far]
        self.so_far, self.so_far_lanes = None, []
        out = []
        for lane, so_far in zip(self.lanes or [{"track": None, "index": self.record_index, "numbers": {}}], so_far_lanes):
            kind, take = recordings.rescue(so_far)
            if kind in ("broken", "missing") and win.play_beat < self.record_from:
                kind = "early"              # (still in the count-in: the file had nothing to keep yet)
            if kind != "kept":
                out.append(recordings.rescue_words(kind))
                continue
            index = self.track_index_of(lane)
            index = 0 if index is None else index
            rel = os.path.relpath(take["path"], win.recordings_dir)
            n = lane["numbers"].get(take["path"], self.take_number)
            if lane["track"] is None:
                loop = recordings.take_loop(n, rel, take, win.song.tempos, at=self.record_from)
                index, said = recordings.place(win.song, index, self.record_from, loop)
            else:
                beats = recordings.beats_for(float(take.get("seconds") or 0), win.song.tempos, self.record_from)
                index, said = takes.land_audio(win.song, index, [(n, rel, take)], self.record_from,
                                               self.record_from, self.record_from + beats)
            win.track_index = index         # (ui_guard.gone shows it there)
            self.rescued = True
            out.append(recordings.rescue_words(kind, said))
        return " ".join(dict.fromkeys(out))

    # ----- checking the microphone -----
    def open_check(self):
        win = self.win
        engine = self.engine()
        if engine is None:
            win.say("The sound engine is not running.")
            return
        if self.recording or self.starting or win.midi.recording or self.window is not None:
            return
        win.stop()
        win.stop_audition()
        engine.send("inputs", self.show_check)

    def show_check(self, answer):
        if self.window is None and self.engine() is not None:
            MicWindow(self, recordings.inputs(answer)).run()


class MicWindow:
    """Check the microphone: the sound inputs as a list, to choose one and
    hear how loud it comes in, and the choice to hear yourself while
    recording."""

    def __init__(self, ui, rows):
        Gtk = ui.Gtk
        self.ui, self.win = ui, ui.win
        self.choice = recordings.load_choice()
        self.listening = None           # the line being listened to
        self.asked = rows is not None
        self.rows = rows or []
        self.dialog = Gtk.Dialog(title="Check the microphone", transient_for=self.win, modal=True)
        self.dialog.add_buttons("Done", Gtk.ResponseType.CLOSE)
        self.dialog.set_default_size(560, 420)
        box = self.dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        label = Gtk.Label(label=CHECK_HELP, xalign=0)
        label.set_line_wrap(True)
        box.pack_start(label, False, False, 0)
        self.list = a11y.own_letter_keys(Gtk.ListBox())      # H is a key of this list: Linda must leave it
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name("Sound inputs")
        self.list.get_accessible().set_description(CHECK_HELP)
        self.list.connect("row-activated", lambda _l, row: self.listen(row))
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.get_accessible().set_name("Sound inputs")
        scroller.add(self.list)
        box.pack_start(scroller, True, True, 0)
        self.hear = Gtk.CheckButton(label="_Hear yourself while recording", use_underline=True)
        self.hear.set_active(bool(self.choice["hear"]))
        self.hear.get_accessible().set_description(recordings.HEAR_WHY)
        self.hear.set_tooltip_text(recordings.HEAR_WHY)
        self.hear.connect("toggled", self.on_hear)
        box.pack_start(self.hear, False, False, 0)
        why = Gtk.Label(label=recordings.HEAR_WHY, xalign=0)
        why.set_line_wrap(True)
        box.pack_start(why, False, False, 0)
        self.button = Gtk.Button(label="_Listen for three seconds", use_underline=True)
        self.button.connect("clicked", lambda _b: self.listen(self.list.get_selected_row()))
        box.pack_start(self.button, False, False, 0)
        self.dialog.connect("key-press-event", self.on_key)
        self.fill()

    # ----- the list -----
    def row_text(self, row):
        return row["words"] + (", chosen" if row["id"] == self.choice["input"] else "")

    def fill(self):
        Gtk = self.ui.Gtk
        for row in self.rows or [None]:
            line = Gtk.ListBoxRow()
            line.item = row
            if row is not None:
                text = self.row_text(row)
            elif self.asked:
                text = "No sound input was found. Plug in a microphone or a sound interface, then open this again."
            else:
                text = ("The computer's sound system could not be asked which sound inputs there are. "
                        "Enter listens to the computer's own microphone.")
                line.item = {"id": "", "name": "The computer's microphone", "words": "The computer's microphone"}
            lab = Gtk.Label(label=text, xalign=0)
            lab.set_margin_start(6)
            lab.set_line_wrap(True)
            line.add(lab)
            line.get_accessible().set_name(text)
            self.list.add(line)
            line.show_all()
        chosen = self.list.get_row_at_index(recordings.chosen_index(self.rows, self.choice) if self.rows else 0)
        if chosen is not None:
            self.list.select_row(chosen)
        self.button.set_sensitive(bool(self.rows) or not self.asked)

    def relabel(self):
        for line in self.list.get_children():
            if line.item is not None and line.item in self.rows:
                text = self.row_text(line.item)
                line.get_child().set_text(text)
                line.get_accessible().set_name(text)

    def run(self):
        ui = self.ui
        ui.window = self
        self.dialog.show_all()
        line = self.list.get_selected_row() or self.list.get_row_at_index(0)
        if line is not None:
            line.grab_focus()
        n = len(self.rows)
        if n:
            now = self.rows[recordings.chosen_index(self.rows, self.choice)]["words"]
            self.say(f"Check the microphone. {n} sound input{'s' if n != 1 else ''}; chosen: {now}. "
                     f"Enter listens to one for three seconds.")
        gone = recordings.gone_words(self.rows if self.asked else None, self.choice)
        if gone:
            self.say(gone)
        self.dialog.run()
        if self.listening is not None:
            engine = ui.engine()
            if engine is not None:
                engine.send("input_check_stop")
            self.listening = None
        self.dialog.destroy()
        ui.window = None

    def say(self, text, log=True):
        self.win.say(text, log=log)

    # ----- listening -----
    def listen(self, line):
        """Uses the input of that line from now on, and listens to it."""
        if line is None or line.item is None:
            self.say("There is no sound input to listen to.")
            return
        if self.listening is not None:
            self.say("Still listening.", log=False)
            return
        engine = self.ui.engine()
        if engine is None:
            self.say("The sound engine is not running.")
            return
        row = line.item
        if row["id"] != self.choice["input"] or row["name"] != self.choice["name"]:
            self.choice["input"], self.choice["name"] = row["id"], row["name"]
            if not recordings.save_choice(self.choice):
                self.say("Your choice could not be kept for next time.")
            self.relabel()
        self.listening = row
        # Short: with speakers, the microphone hears the screen reader too.
        self.say("Listening: speak or play now.")
        engine.send("input_check", self.on_listening, input=row["id"], seconds=recordings.CHECK_SECONDS,
                    skip=recordings.CHECK_SKIP)

    def on_listening(self, msg):
        if not msg.get("ok") and self.listening is not None:
            self.listening = None
            self.say(msg.get("error", "The sound input could not be opened."))

    def engine_stopped(self):
        """The engine stopped by itself while this window is open: a
        listen that was going ends (the engine that was listening is
        gone), and Enter can listen again once it was started again."""
        if self.listening is not None:
            self.listening = None
            self.say("Listening stopped, because the sound engine stopped.")

    def level(self, msg):
        """The engine has listened: how loud it was."""
        row, self.listening = self.listening, None
        if row is not None:
            self.say(recordings.level_words(msg, row["name"]))

    def on_hear(self, button):
        self.choice["hear"] = bool(button.get_active())
        recordings.save_choice(self.choice)
        self.say(recordings.HEAR_WORDS_ON if self.choice["hear"] else recordings.HEAR_WORDS_OFF)

    def on_key(self, _dialog, event):
        Gdk = self.ui.Gdk
        key = Gdk.keyval_name(event.keyval)
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        if key == "F1" and not event.state & Gdk.ModifierType.SHIFT_MASK:
            self.say(CHECK_HELP)            # its keys, as in every other window
            return True
        if not self.win.inside(self.dialog.get_focus(), self.list):
            return False                    # on the check box or a button
        if key in ("h", "H"):
            self.hear.set_active(not self.hear.get_active())
            return True
        if key in ("space", "Return", "KP_Enter"):
            self.listen(self.list.get_selected_row())
            return True
        return False


def end_of_notes(song, start, played):
    """Where a part of played notes recorded from "start" ends: the bar the
    last note ends in (one bar at least), as parts.from_recording has it."""
    m = song.meter
    if not played:
        return m.bars_from(start, 1)
    last = max(float(n["beat"]) + float(n["length"]) for n in played)
    return min(max(m.bars_from(start, 1), m.ceil_bar(last - 0.02)), song.limit())


def land_played(song, index, played, plan, mode):
    """Notes recorded on an armed track (or with R), by the plan of the
    recording and the track's way of recording notes. (index or None,
    words)."""
    if plan["kind"] == "loop":
        a, b = plan["loop"]
        passes = takes.note_passes([n for n in played if float(n["beat"]) >= a - 0.25], a, b - a)
        return takes.land_notes(song, index, played, a, b, mode, passes=passes)
    if plan["kind"] == "punch":
        a, b = plan["from"], plan["to"]
        inside = [n for n in played if a - 1e-6 <= float(n["beat"]) < b - 1e-6]
        return takes.land_notes(song, index, inside, a, b, mode)
    start = song.meter.bar_start_of(plan["from"])
    return takes.land_notes(song, index, played, start, end_of_notes(song, start, played), mode)


def merge_undo(song, before):
    """The changes one recording made to several tracks become one thing to
    undo (the first one's snapshot, all their words)."""
    if len(song.undo_stack) - before <= 1:
        return
    added = song.undo_stack[before:]
    del song.undo_stack[before:]
    words = "; ".join(w for w, _s in added)
    song.undo_stack.append((words, added[0][1]))
