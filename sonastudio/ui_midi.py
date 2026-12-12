"""The window's side of MIDI keyboards, playing notes, recording, and the
Notes window. The window (sona-studio) makes one MidiUI and calls it from
a few places; everything about notes that needs no window is in notes.py
and parts.py.

GTK is handed in, so that nothing here is loaded when the tests use the
other modules without a display.
"""

import os

from . import a11y, loops, notes as words, octave, parts, recsetup
from .song import MAX_BARS, is_audio

# For the tests of the window only: with this set, F9 to F12 stand in for a
# MIDI keyboard that is not there (see test_key).
TESTING = bool(os.environ.get("SONA_STUDIO_TEST_MIDI"))

SAY_AFTER_MS = 150      # notes are said this long after the last key went down: a chord is said as one

NOTES_HELP = ("Up and Down: the notes, each played as you come to it. Left and Right: earlier and later, by a "
              "sixteenth note. U and D: up and down a semitone; with Shift, an octave. L and S: longer and "
              "shorter. With Shift, Left, Right, L and S go by the nudge amount (Alt+Comma and Alt+Period change it); "
              "G puts the note at a place typed as bar.beat.tick; Slash says its exact place. "
              "Plus and Minus: louder and softer. A: add a note after this one; a key played on a "
              "MIDI keyboard adds that note. Delete: remove the note. Space: hear it again. "
              "E or Shift+Insert: add a controller, pitch bend or program change; on one of those, Left and Right "
              "move it, U and D change its value (Shift: by ten), Enter types it. K: scale degrees said or not. "
              "Escape: done.")


class MidiUI:
    def __init__(self, win, Gtk, Gdk, GLib):
        self.win, self.Gtk, self.Gdk, self.GLib = win, Gtk, Gdk, GLib
        self.mode = False               # the computer's keys play notes
        self.octave = 4                 # the octave the middle row of letters starts in
        self.start = 0                  # half steps above its C the A key is (C and V move it)
        self.level = words.DEFAULT_LEVEL
        self.down = {}                  # computer key -> the note it holds
        self.target = None              # the id of the track the engine was told to play
        self.keyboards = []             # the names of the MIDI keyboards connected
        self.say_notes = False          # say each note or chord as it is played
        self.sounding = set()           # notes held now, from anywhere
        self.fresh = set()              # notes struck since the last time something was said
        self.say_timer = 0
        self.recording = False
        self.record_from = 0.0
        self.record_index = 0
        self.notes_window = None        # the Notes window, while it is open
        self.on_stop = None             # called once when a recording stops (the Touch pads: ui_touch.py)

    # ----- small helpers -----
    def engine(self):
        """The engine, once it is running (None before, and after it stopped)."""
        win = self.win
        engine = getattr(win, "engine", None)
        return engine if engine is not None and win.engine_ok else None

    def track(self):
        return self.win.current_track()

    def is_drums(self):
        track = self.track()
        return bool(track) and parts.is_drums(track["sound"])

    def flats(self):
        return words.uses_flats(self.win.song.root, self.win.song.mode)

    def retarget(self):
        """Tells the engine which track the keys play: the one the person
        is on in Song."""
        engine = self.engine()
        if engine is None:
            return
        track = self.track()
        target = track["id"] if track else None
        if target != self.target:
            # The engine lets go of what was held on the track before.
            self.target = target
            self.down.clear()
            self.sounding.clear()
        # Armed tracks of notes play what their keyboard plays too.
        also = [{"track": t["id"], "keyboard": recsetup.rec_of(t)["keyboard"]}
                for t in recsetup.armed_notes(self.win.song) if t["id"] != target]
        engine.send("live", track=target, also=also)

    def engine_started(self):
        self.target = None
        engine = self.engine()
        if engine is not None and self.say_notes:
            engine.send("midi_echo", on=True)

    def ensure_track(self):
        """The track to play on. In a song with no tracks yet one is made:
        with the sound of the loop that was copied, or of the loop chosen
        in Loops, or an electric piano."""
        win = self.win
        track = self.track()
        if track is not None:
            return track
        sound = "electric-piano"
        for loop in (win.clipboard, win.current_loop()):
            if isinstance(loop, dict) and loop.get("sound") in loops.SOUNDS:
                sound = loop["sound"]
                break
        name = loops.SOUNDS[sound]["name"]
        win.song.change(f"add the track {name}")
        win.song.new_track(sound)
        win.track_index = 0
        win.changed(f"A new track to play on: {name}.")
        return self.track()

    def no_instrument_words(self, track):
        return (f"{track['name']} plays recorded loops and has no instrument to play notes on. "
                f"Go to a track that has one.")

    # ----- events from the engine -----
    def on_event(self, msg):
        win = self.win
        event = msg.get("event")
        if event == "midi_connected":
            self.keyboards = list(msg.get("keyboards") or [])
            win.say(f"MIDI keyboard connected: {msg.get('name', 'no name')}.")
        elif event == "midi_disconnected":
            self.keyboards = list(msg.get("keyboards") or [])
            win.say(f"MIDI keyboard disconnected: {msg.get('name', 'no name')}.")
        elif event == "note":
            pitch = int(msg.get("pitch", 60))
            if msg.get("on"):
                if self.notes_window is not None:
                    self.notes_window.keyboard_note(pitch, int(msg.get("velocity") or 100))
                self.heard(True, pitch)
            else:
                self.heard(False, pitch)
        elif event == "midi_unused":
            track = self.track()
            if track is None:
                win.say("A MIDI keyboard is playing, but the song has no track yet. In Song, N makes one to play on.")
            elif not parts.has_instrument(track["sound"]):
                win.say(self.no_instrument_words(track))
            else:
                # A track that was given a sound whose plugin is not on
                # this computer (sounds.py): the engine has nothing to play.
                win.say(f"The instrument of {track['name']} is not on this computer, so its notes are not heard. "
                        f"O gives the track another sound.")

    def say_keyboards(self):
        engine = self.engine()
        if engine is None:
            self.win.say("The sound engine is not running.")
            return
        engine.send("midi", self.on_keyboards)

    def on_keyboards(self, msg):
        self.keyboards = list(msg.get("keyboards") or [])
        if not self.keyboards:
            self.win.say("No MIDI keyboard is connected. The computer's keys can play notes: N in Song.")
        elif len(self.keyboards) == 1:
            self.win.say(f"MIDI keyboard: {self.keyboards[0]}.")
        else:
            self.win.say(f"{len(self.keyboards)} MIDI keyboards: {', '.join(self.keyboards)}.")

    # ----- saying what is played -----
    def toggle_say_notes(self):
        self.say_notes = not self.say_notes
        self.set_echo()
        self.win.say("Notes are said as you play: one note by its name, a chord by its name." if self.say_notes
                     else "Notes are not said.")

    def set_echo(self):
        engine = self.engine()
        if engine is not None:
            engine.send("midi_echo", on=self.say_notes or self.notes_window is not None)

    def heard(self, on, pitch):
        """A note went down or came up, on the computer's keys or on a
        MIDI keyboard."""
        if not on:
            self.sounding.discard(pitch)
            return
        self.sounding.add(pitch)
        if not self.say_notes or self.notes_window is not None:
            return
        self.fresh.add(pitch)
        if self.say_timer:
            self.GLib.source_remove(self.say_timer)
        self.say_timer = self.GLib.timeout_add(SAY_AFTER_MS, self.say_played)

    def say_played(self):
        self.say_timer = 0
        # (Named as they sound: moved by the track's octave.)
        from . import sampler
        track = self.track()
        by = octave.semitones(track)
        said = words.played_words({octave.shifted(p, by) for p in self.fresh | self.sounding}, self.flats(),
                                  self.is_drums(), pad_names=sampler.pad_names(track))
        self.fresh.clear()
        if said:
            self.win.say(said, log=False)
        return False

    # ----- the computer's keys as a piano -----
    def toggle_mode(self):
        win = self.win
        if self.mode:
            self.leave_mode()
            return
        if self.engine() is None:
            win.say("The sound engine is not running.")
            return
        track = self.ensure_track()
        if track is None:
            return
        if not parts.has_instrument(track["sound"]):
            win.say(self.no_instrument_words(track))
            return
        self.retarget()
        self.mode = True
        win.say(words.keys_words(self.octave, self.is_drums(), self.start, self.flats()) + octave.keys_words(track))

    def leave_mode(self, say=True):
        if not self.mode:
            return
        self.mode = False
        self.all_up()
        if say:
            self.win.say("Play notes off.")

    def all_up(self):
        """Every note held from the computer's keys is let go."""
        engine = self.engine()
        if engine is not None and (self.down or self.mode):
            engine.send("notes_off")
        for pitch in self.down.values():
            self.sounding.discard(pitch)
        self.down.clear()

    def play_key(self, key, lower, shift=False):
        """A key while the computer's keys are a piano. True if it was
        one of the piano's."""
        name = lower if len(lower) == 1 else key
        win = self.win
        drums = self.is_drums()
        if name in ("c", "v") and not drums:
            # Where the keys start: V up, C down, by note name (the A key
            # plays C, then D, E, F...); with Shift, a half step. Only the
            # computer's keys move, as with Z and X: not the track, and what
            # is recorded is the notes that were played.
            moved = words.keys_moved(self.octave, self.start, name == "v", half=shift)
            if moved is None:
                win.say(f"The A key is {self.a_key_name()}: as {'high' if name == 'v' else 'low'} as the keys go.",
                        log=False)
            else:
                self.all_up()
                self.octave, self.start = moved
                win.say(f"The A key is {self.a_key_name()}." + octave.keys_words(self.track()), log=False)
            return True
        if name in ("z", "x") and not drums:
            keys = self.octave + (1 if name == "x" else -1)
            if words.KEYS_LOWEST <= keys <= words.KEYS_HIGHEST:
                self.all_up()
                self.octave = keys
                win.say(f"Octave {keys}: the A key is {self.a_key_name()}." + octave.keys_words(self.track()),
                        log=False)
            else:
                win.say(f"Octave {self.octave} is as {'high' if name == 'x' else 'low'} as the keys go.", log=False)
            return True
        if name in ("comma", "period"):
            level = self.level + (1 if name == "period" else -1)
            if 0 <= level < len(words.LEVELS):
                self.level = level
            win.say(words.LEVELS[self.level][0].capitalize() + ".", log=False)
            return True
        pitch = words.key_pitch(name, self.octave, drums, self.start)
        if pitch is None:
            return False
        from . import scales
        pitch = scales.snap_for(win.song, pitch, drums)      # onto the song's scale, when chosen (Shift+K)
        if name in self.down:
            return True                 # the key is held: the computer repeats it
        track = self.track()
        if track is None or not parts.has_instrument(track["sound"]):
            self.leave_mode(say=False)
            if track is not None:
                win.say(self.no_instrument_words(track))
            return True
        engine = self.engine()
        if engine is None:
            return True
        self.down[name] = pitch
        engine.send("note", on=True, pitch=pitch, velocity=words.LEVELS[self.level][1])
        self.heard(True, pitch)
        return True

    def a_key_name(self):
        """'D 4': the note the A key plays now (as the keys have it, before
        the track's own octave and key)."""
        return words.note_name(12 * (self.octave + 1) + self.start, self.flats())

    def key_release(self, key):
        if not key:
            return False
        name = key.lower() if len(key) == 1 else key
        pitch = self.down.pop(name, None)
        if pitch is None:
            return False
        engine = self.engine()
        if engine is not None:
            engine.send("note", on=False, pitch=pitch)
        self.heard(False, pitch)
        return True

    def focus_changed(self, widget):
        """The keys are a piano only while the person is in Song."""
        win = self.win
        if self.mode and not self.recording and widget is not None and not win.inside(widget, win.track_list):
            self.leave_mode()

    def window_left(self):
        """Another window took the keyboard: a key held now would never
        be seen coming up."""
        if self.down:
            self.all_up()

    # ----- keys -----
    def key_press(self, key, lower, ctrl, shift, typing):
        """Called first for every key in the window. True if it was dealt
        with here."""
        win = self.win
        if TESTING and self.test_key(key, shift):
            return True
        if self.recording:
            if key in ("space", "Escape") or (lower == "r" and not ctrl):
                self.stop_recording()
                return True
            if not ctrl and self.mode and self.play_key(key, lower, shift):
                return True
            if not ctrl and lower == "c":
                return False            # the click, on or off
            if not ctrl and key == "F4":
                self.toggle_say_notes()
                return True
            if key in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R",
                       "Caps_Lock", "Insert", "KP_Insert"):
                return True
            win.say("Recording. Space stops it.", log=False)
            return True
        if key in ("Tab", "ISO_Left_Tab"):
            return False
        if ctrl:
            if lower == "m" and not typing:
                self.say_keyboards()
                return True
            return False
        if typing:
            return False
        in_song = win.focus_in(win.track_list)
        if key == "F4":
            self.toggle_say_notes()
            return True
        if key == "F2" and in_song:
            self.open_notes()
            return True
        if self.mode:
            if key == "Escape" or lower == "n":
                self.leave_mode()
                return True
            if self.play_key(key, lower, shift):
                return True
        elif in_song and lower == "n":
            self.toggle_mode()
            return True
        if in_song and lower == "r":
            self.start_recording()
            return True
        if in_song and lower == "q" and not shift:
            win.time.quantize()         # (Shift+Q asks how first: ui_time.py)
            return True
        return False

    def test_key(self, key, shift):
        """Tests only: F9 plugs in a made-up keyboard, F10 takes it out,
        F11 presses its E 4 and F12 lets it go; Shift+F11 has it play G 4
        on each of the next 12 clicks."""
        engine = self.engine()
        if engine is None or key not in ("F9", "F10", "F11", "F12"):
            return False
        if key == "F9":
            engine.send("midi_test", connect="Test keyboard")
        elif key == "F10":
            engine.send("midi_test", disconnect="Test keyboard")
        elif key == "F11" and shift:
            engine.send("midi_test", play_on_clicks=67, count=12, ms=150)
        elif key == "F11":
            engine.send("midi_test", message=[144, 64, 100])
        else:
            engine.send("midi_test", message=[128, 64, 0])
        return True

    # ----- recording -----
    def start_recording(self):
        win = self.win
        engine = self.engine()
        if engine is None:
            win.say("The sound engine is not running.")
            return
        track = self.ensure_track()
        if track is None:
            return
        if not parts.has_instrument(track["sound"]):
            win.say(self.no_instrument_words(track))
            return
        # Punch, pre-roll, the count-in and loop recording (recsetup.py).
        plan = recsetup.plan(win.song, win.playhead, win.loop_on, win.loop_bars() if win.loop_on else None)
        if isinstance(plan, str):
            win.say(plan)
            return
        start = plan["from"]
        win.stop()
        win.stop_audition()
        self.all_up()
        self.retarget()
        self.plan = plan
        self.record_from = start
        self.record_index = win.track_index
        self.recording = True
        self.last_beat = None
        win.playing = True
        win.play_beat = start
        args = {"from": start, "count_in": plan["count_in"], "preroll": plan["preroll"]}
        if plan["loop"]:
            args["loop"] = list(plan["loop"])
        engine.send("record", self.on_record_started, **args)
        if not win.poll_timer:
            win.poll_timer = self.GLib.timeout_add(250, win.poll)
        win.update_status()
        # Short: the count-in has begun.
        win.say(recsetup.start_words(plan) or f"Recording from bar {win.song.meter.bar_of(start)}.")

    def on_record_started(self, msg):
        if not msg.get("ok") and self.recording:
            self.recording = False
            self.win.playing = False
            self.win.stop_polling()
            self.win.update_status()
            self.win.say(msg.get("error", "Recording could not start."))

    def on_poll(self, msg):
        """The engine's answer to "where are you", while recording."""
        win = self.win
        if not self.recording or not msg.get("ok"):
            return
        win.play_beat = float(msg.get("beat", 0))
        win.update_status()
        if self.on_stop is not None:
            win.mix.polled(win.play_beat)       # the XY pad's moves are written as automation too
        plan = getattr(self, "plan", None)
        if (not msg.get("playing") or win.song.meter.bar_of(win.play_beat) >= MAX_BARS
                or (plan and plan.get("stop_at") is not None and win.play_beat >= plan["stop_at"])):
            self.stop_recording()

    def status_words(self):
        """What the status line says in place of "Playing"."""
        win = self.win
        if win.play_beat < self.record_from:
            return "Recording: the count-in. "
        return f"Recording, bar {win.song.meter.bar_of(win.play_beat)}. "

    def stop_recording(self):
        win = self.win
        if not self.recording:
            return
        if self.on_stop is not None:
            then, self.on_stop = self.on_stop, None
            then()
        self.recording = False
        win.playing = False
        win.stop_polling()
        self.down.clear()
        self.sounding.clear()
        engine = getattr(win, "engine", None)
        if engine is None:
            win.update_status()
            return
        engine.send("record_stop", self.on_recorded)

    def on_recorded(self, msg):
        win = self.win
        if not msg.get("ok"):
            win.update_status()
            win.say("The recording was lost. " + msg.get("error", ""))
            return
        plan = getattr(self, "plan", None) or {"kind": "plain", "from": self.record_from, "loop": None, "to": None}
        if not 0 <= self.record_index < len(win.song.tracks):
            win.say("There is no track to record on.")
            return
        from .ui_mic import land_played
        mode = recsetup.rec_of(win.song.tracks[self.record_index])["midi"]
        index, said = land_played(win.song, self.record_index, msg.get("notes") or [], plan, mode)
        if index is None:
            win.update_status()
            win.say(said)
            return
        win.select_track(index)
        win.changed(said)

    # ----- the Notes window -----
    def open_notes(self):
        win = self.win
        track = self.track()
        if track is None:
            win.say("The song is empty.")
            return
        item = win.song.item_at(track, win.playhead)
        if item is None:
            win.say(f"Nothing on {track['name']} here. F2 shows the notes of a part or a loop at the playhead.")
            return
        if is_audio(item["loop"]):
            win.say(f"{item['loop']['name']} is a recorded loop: it has no notes to show.")
            return
        win.stop()
        self.leave_mode(say=False)
        self.retarget()
        NotesWindow(self, win.track_index, item).run()


class NotesWindow:
    """The notes of a part as a list, one line a note, to read, hear and
    change. Nothing reaches the song until it is closed; then it is one
    thing to undo."""

    def __init__(self, ui, track_index, item):
        Gtk = ui.Gtk
        self.ui, self.win = ui, ui.win
        self.edit = parts.Notes(self.win.song, track_index, item)
        self.filling = False
        name = item["loop"]["name"]
        self.dialog = Gtk.Dialog(title=self.win.words(f"Notes of {name}"), transient_for=self.win, modal=True)
        self.dialog.add_buttons("Done", Gtk.ResponseType.CLOSE)
        self.dialog.set_default_size(560, 440)
        box = self.dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        label = Gtk.Label(label=self.win.words(NOTES_HELP), xalign=0)
        label.set_line_wrap(True)
        box.pack_start(label, False, False, 0)
        self.list = a11y.own_letter_keys(Gtk.ListBox())
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name("Notes")
        self.list.get_accessible().set_description(self.win.words(NOTES_HELP))
        self.list.connect("row-selected", self.on_selected)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.list)
        box.pack_start(scroller, True, True, 0)
        self.dialog.connect("key-press-event", self.on_key)

    def run(self):
        ui, win = self.ui, self.win
        ui.notes_window = self
        ui.set_echo()
        self.fill()
        self.dialog.show_all()
        row = self.list.get_selected_row() or self.list.get_row_at_index(0)
        if row is not None:
            row.grab_focus()
        self.dialog.run()
        self.dialog.destroy()
        ui.notes_window = None
        ui.set_echo()
        engine = ui.engine()
        if engine is not None:
            engine.send("notes_off")
        said = self.edit.store()
        if said:
            win.changed(said)

    # ----- the list -----
    def add_row(self, note):
        Gtk = self.ui.Gtk
        text = self.win.words(self.edit.line(note) if note is not None else "No notes. A adds one.")
        row = Gtk.ListBoxRow()
        row.note = note
        lab = Gtk.Label(label=text, xalign=0)
        lab.set_margin_start(6)
        row.add(lab)
        row.get_accessible().set_name(text)
        self.list.add(row)
        row.show_all()
        return row

    def fill(self):
        """One line for each note. The list keeps itself in order of time
        (and from low to high), so a note that is moved keeps its line,
        and the place in the list, without being read again."""
        self.filling = True
        for child in self.list.get_children():
            self.list.remove(child)

        def order(a, b):
            ka = (a.note["beat"], a.note.get("pitch", -1)) if a.note else (0, 0)
            kb = (b.note["beat"], b.note.get("pitch", -1)) if b.note else (0, 0)
            return (ka > kb) - (ka < kb)
        self.list.set_sort_func(order)
        for note in self.edit.notes:
            self.add_row(note)
        for ev in self.edit.events:
            self.add_row(ev)            # controllers, pitch bend, programs (events.py)
        if not self.edit.notes and not self.edit.events:
            self.add_row(None)
        self.filling = False
        self.select(self.edit.current())

    def row_of(self, note):
        for row in self.list.get_children():
            if row.note is note:
                return row
        return None

    def select(self, note):
        row = self.row_of(note)
        if row is None:
            return
        self.filling = True
        self.list.select_row(row)
        self.filling = False
        if self.dialog.get_visible():
            row.grab_focus()

    def on_selected(self, _list, row):
        if self.filling or row is None or row.note is None:
            return
        if "kind" in row.note:
            return                      # an event: its line says it
        self.edit.select(row.note)
        self.hear()

    def say(self, text):
        win = self.win
        text = win.words(text)
        if win.announce_ok:
            try:
                self.dialog.get_accessible().emit("announcement", text)
                return
            except Exception:  # noqa: BLE001
                pass
        win.speak(text, raw=True)

    def hear(self):
        """Plays the note the person is on, through the track's instrument."""
        note = self.edit.current()
        engine = self.ui.engine()
        if note is None or engine is None:
            return
        place = self.edit.start + note["beat"]      # (as long as it lasts where it is: tempo.py)
        seconds = self.win.song.tempos.seconds_between(place, place + note["length"])
        engine.send("note", on=True, pitch=note["pitch"], velocity=note["velocity"],
                    ms=int(max(0.12, min(1.5, seconds)) * 1000))

    def changed(self, said, hear=True):
        """After the note the person is on changed: its line, its place in
        the list, and what to say."""
        note = self.edit.current()
        row = self.row_of(note)
        if row is not None:
            text = self.win.words(self.edit.line(note))
            row.get_child().set_text(text)
            row.get_accessible().set_name(text)
            row.changed()               # the list puts it where it now belongs
        self.say(said)
        if hear:
            self.hear()

    def refresh_lines(self):
        """Every line said anew (positions as bars, beats and ticks; scale
        degrees)."""
        for row in self.list.get_children():
            if row.note is not None:
                text = self.win.words(self.edit.line(row.note))
                row.get_child().set_text(text)
                row.get_accessible().set_name(text)

    def added(self, said):
        """After a note was added: its line, and the person is on it."""
        placeholder = self.row_of(None)
        if placeholder is not None and self.edit.notes:
            self.list.remove(placeholder)
        note = self.edit.current()
        if note is not None and self.row_of(note) is None:
            self.add_row(note)
            self.select(note)
        self.say(said)

    def keyboard_note(self, pitch, velocity):
        """A key played on a MIDI keyboard while this window is open: that
        note is added after the one the person is on. (It is heard as it
        is played.)"""
        self.added(self.edit.add(pitch, velocity))

    # ----- events: controllers, pitch bend, program changes -----
    def current_event(self):
        row = self.list.get_selected_row()
        return row.note if row is not None and row.note is not None and "kind" in row.note else None

    def event_changed(self, ev, said):
        row = self.row_of(ev)
        if row is not None:
            text = self.win.words(self.edit.line(ev))
            row.get_child().set_text(text)
            row.get_accessible().set_name(text)
            row.changed()
        self.say(said)

    def event_key(self, ev, key, lower, shift):
        """A key on an event's line. True if it was one of its keys."""
        edit = self.edit
        if key in ("Left", "Right", "KP_Left", "KP_Right"):
            self.event_changed(ev, edit.event_move(ev, 1 if key.endswith("Right") else -1))
        elif lower in ("u", "d"):
            self.event_changed(ev, edit.event_value(ev, (10 if shift else 1) * (1 if lower == "u" else -1)))
        elif key in ("plus", "equal", "KP_Add", "minus", "KP_Subtract"):
            self.event_changed(ev, edit.event_value(ev, 10 if key in ("plus", "equal", "KP_Add") else -10))
        elif key in ("Return", "KP_Enter"):
            from . import events
            low, high = events.LIMITS[ev["kind"]]
            got = self.win.ask_number(events.what_words(ev), f"The value, {low} to {high}:", ev["value"], low, high)
            if got is not None:
                self.event_changed(ev, edit.event_value(ev, value=got))
        elif key in ("Delete", "KP_Delete"):
            said = edit.event_delete(ev)
            row = self.row_of(ev)
            if row is not None:
                self.list.remove(row)
            if not edit.notes and not edit.events:
                self.add_row(None)
                self.select(None)
            else:
                self.select(edit.current() if edit.notes else edit.events[0])
            self.say(said)
        elif lower in ("l", "s"):
            self.say("A controller, a pitch bend or a program change has no length.")
        elif key == "space":
            self.say(self.edit.line(ev) + ".")
        elif lower == "g" or key in ("slash", "comma", "period"):
            self.say("On an event, Left and Right move it by a sixteenth note.")
        else:
            return False
        return True

    def add_event(self):
        """E or Shift+Insert: what kind of event, and its value, at the
        place of the line the person is on."""
        from . import events
        Gtk = self.ui.Gtk
        dialog = Gtk.Dialog(title=self.win.words("Add an event"), transient_for=self.dialog, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Add", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(8)
        box.set_spacing(6)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        from .ui_time import labelled_combo, value_of
        kinds = [(("cc", n), events.cc_name(n).capitalize()) for n in events.COMMON]
        kinds += [(("bend", None), "Pitch bend"), (("program", None), "Program change")]
        kinds += [(("cc", n), f"Controller {n}" + (f", {events.CC_NAMES[n]}" if n in events.CC_NAMES else ""))
                  for n in range(128) if n not in events.COMMON and n not in (0, 32) and n < 120]
        kind = labelled_combo(g, 0, "_Kind:", "Kind", kinds, ("cc", 64))
        lab = Gtk.Label(label="_Value:", use_underline=True, xalign=0)
        spin = Gtk.SpinButton.new_with_range(-8192, 8191, 1)
        spin.set_value(127)
        spin.get_accessible().set_name("Value")
        lab.set_mnemonic_widget(spin)
        g.attach(lab, 0, 1, 1, 1)
        g.attach(spin, 1, 1, 1, 1)
        note = Gtk.Label(label=self.win.words("A pedal: 127 down, 0 up. Pitch bend: -8192 to 8191, 0 the centre. "
                                              "Program: 0 to 127 (General MIDI's 1 to 128)."), xalign=0)
        note.set_line_wrap(True)
        box.pack_start(note, False, False, 0)
        dialog.show_all()
        kind.grab_focus()
        answer = dialog.run()
        (k, number), value = value_of(kind), int(spin.get_value())
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            self.say("No event was added.")
            return
        here = self.list.get_selected_row()
        beat = here.note["beat"] if here is not None and here.note is not None else None
        ev, said = self.edit.add_event(k, value, number, beat)
        if ev is not None:
            placeholder = self.row_of(None)
            if placeholder is not None:
                self.list.remove(placeholder)
            self.add_row(ev)
            self.select(ev)
        self.say(said)

    def toggle_degrees(self):
        from . import scales
        song = self.win.song
        s = scales.settings(song)
        s["degrees"] = not s["degrees"]
        song.scale = s if (s["name"] or s["snap"] or s["degrees"]) else None
        song.changed = True
        self.refresh_lines()
        self.say(f"Scale degrees of {scales.song_words(song)} said." if s["degrees"] else "Scale degrees not said.")

    def on_key(self, _dialog, event):
        Gdk = self.ui.Gdk
        key = Gdk.keyval_name(event.keyval)
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            return False
        if key == "F1" and not event.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.MOD1_MASK):
            self.win.say(self.win.words(NOTES_HELP), log=False)      # its keys, as in every other window
            return True
        if not self.win.inside(self.dialog.get_focus(), self.list):
            return False                    # on the Done button
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        low = key.lower() if len(key) == 1 else key
        if not alt and (low == "e" or (shift and key in ("Insert", "KP_Insert"))):
            self.add_event()
            return True
        if not alt and low == "k":
            self.toggle_degrees()
            return True
        ev = self.current_event()
        if ev is not None and not alt and self.event_key(ev, key, low, shift):
            return True
        # By the nudge amount, the exact place, ticks (ui_nudge.py).
        if self.win.nudge.notes_key(self, key, shift, bool(event.state & Gdk.ModifierType.MOD1_MASK)):
            return True
        if event.state & Gdk.ModifierType.MOD1_MASK:
            return False
        if key in ("g", "G") and not shift:
            self.win.nudge.ask_place(self)
            return True
        if TESTING and self.ui.test_key(key, shift):
            return True
        lower = key.lower() if len(key) == 1 else key
        edit = self.edit
        if key in ("Left", "Right", "KP_Left", "KP_Right"):
            self.changed(edit.move(1 if key.endswith("Right") else -1), hear=False)
        elif lower in ("u", "d"):
            self.changed(edit.pitch((12 if shift else 1) * (1 if lower == "u" else -1)))
        elif lower in ("l", "s"):
            self.changed(edit.length(1 if lower == "l" else -1))
        elif key in ("plus", "equal", "KP_Add", "minus", "KP_Subtract"):
            self.changed(edit.loudness(1 if key in ("plus", "equal", "KP_Add") else -1))
        elif key in ("Delete", "KP_Delete"):
            gone = edit.current()
            said = edit.delete()
            row = self.row_of(gone)
            if gone is not None and row is not None:
                self.list.remove(row)
            if not edit.notes and not edit.events:
                self.add_row(None)
                self.select(None)
            else:
                self.select(edit.current() if edit.notes else edit.events[0])
            self.say(said)
        elif lower == "a" or key in ("Insert", "KP_Insert"):
            self.added(edit.add())
            self.hear()
        elif key in ("space", "Return", "KP_Enter"):
            self.hear()
        else:
            return False
        return True
