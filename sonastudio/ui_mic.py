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

from . import a11y, library, recordings
from .song import MAX_BARS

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
        win = self.win
        engine = self.engine()
        if engine is None:
            win.say("The sound engine is not running.")
            return
        if self.recording or self.starting or win.midi.recording or self.window is not None:
            return
        start = win.song.meter.bar_start_of(win.playhead)
        if win.song.meter.bar_of(start) >= MAX_BARS:
            win.say("That is the last bar: there is no room to record.")
            return
        self.starting = True
        engine.send("inputs", lambda msg: self.begin(start, msg))

    def begin(self, start, answer):
        """The inputs are known: the chosen one is still there, so the
        engine is asked to record from it."""
        win = self.win
        self.starting = False
        engine = self.engine()
        if engine is None:
            return
        choice = recordings.load_choice()
        rows = recordings.inputs(answer)
        if rows is not None and not rows:
            win.say("No sound input was found. Plug in a microphone or a sound interface, and try again.")
            return
        gone = recordings.gone_words(rows, choice)
        if gone:
            win.say(gone)
            return
        folder = os.path.join(win.recordings_dir, recordings.song_folder(win.song))
        self.take_number, name = recordings.next_take(folder)
        win.stop()
        win.stop_audition()
        win.midi.leave_mode(say=False)
        self.record_from = start
        self.record_index = win.track_index
        self.so_far = None
        self.recording = True
        win.playing = True
        win.play_beat = start
        engine.send("record_audio", self.on_started, input=choice["input"], path=os.path.join(folder, name),
                    monitor=choice["hear"], **{"from": start, "count_in": win.song.meter.bar_length_at(win.song.meter.bar_of(start))})
        if not win.poll_timer:
            win.poll_timer = self.GLib.timeout_add(250, win.poll)
        win.update_status()
        # Short: the count-in has begun.
        win.say(f"Recording the microphone from bar {win.song.meter.bar_of(start)}.")

    def on_started(self, msg):
        if getattr(self.win.engine, "gone", False):
            return                      # the engine stopped: engine_gone() says what became of it
        if not msg.get("ok") and self.recording:
            self.recording = False
            self.win.playing = False
            self.win.stop_polling()
            self.win.update_status()
            self.win.say("Recording could not start. " + msg.get("error", ""))

    def on_poll(self, msg):
        """The engine's answer to "where are you", while recording."""
        win = self.win
        if not self.recording or not msg.get("ok"):
            return
        win.play_beat = float(msg.get("beat", 0))
        if isinstance(msg.get("take_so_far"), dict):
            self.so_far = msg["take_so_far"]
        win.update_status()
        if (not msg.get("playing") or msg.get("input_error")
                or win.song.meter.bar_of(win.play_beat) >= MAX_BARS):
            self.stop_recording()

    def status_words(self):
        """What the status line says in place of "Playing"."""
        win = self.win
        if win.play_beat < self.record_from:
            return "Recording the microphone: the count-in. "
        return f"Recording the microphone, bar {win.song.meter.bar_of(win.play_beat)}. "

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
        engine.send("record_audio_stop", self.on_recorded)

    def on_recorded(self, msg):
        win = self.win
        bar = self.win.song.meter.bar_of(self.record_from)
        take, words = recordings.outcome(msg, bar)
        if take is None:
            win.update_status()
            win.say(words)
            return
        rel = os.path.relpath(take["path"], win.recordings_dir)
        loop = recordings.take_loop(self.take_number, rel, take, win.song.tempos, at=self.record_from)
        index, said = recordings.place(win.song, self.record_index, self.record_from, loop)
        win.select_track(index)
        win.changed((said + " " + words).strip())

    def engine_gone(self, was):
        """The engine stopped by itself (ui_guard.gone). A recording that
        was going is kept up to where the engine last wrote the header of
        its sound file, if that is a whole sound file and the engine had
        said where it belongs; otherwise its part file is removed. The
        take goes in the song (so the engine started again gets it) and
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
        so_far, self.so_far = self.so_far, None
        kind, take = recordings.rescue(so_far)
        if kind in ("broken", "missing") and win.play_beat < self.record_from:
            kind = "early"              # (still in the count-in: the file had nothing to keep yet)
        if kind != "kept":
            return recordings.rescue_words(kind)
        rel = os.path.relpath(take["path"], win.recordings_dir)
        loop = recordings.take_loop(self.take_number, rel, take, win.song.tempos, at=self.record_from)
        index, said = recordings.place(win.song, self.record_index, self.record_from, loop)
        win.track_index = index         # (ui_guard.gone shows it there)
        self.rescued = True
        return recordings.rescue_words(kind, said)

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
