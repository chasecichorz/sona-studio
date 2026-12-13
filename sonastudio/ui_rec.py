"""The window's side of recording on several tracks: arming (Shift+R),
a track's input and monitoring (Shift+I, Shift+M), punch (Shift+P), the
recording options (Control+Shift+I), what is armed (Shift+W), and the
takes of a clip (Y, Shift+Y, and the Takes window, Control+Shift+Y). The
recording itself is in ui_mic.py; what needs no window in recsetup.py and
takes.py.

GTK is handed in, so that nothing here is loaded when the tests use the
other modules without a display.
"""

import os

from . import a11y, recordings, recsetup, takes, ticks
from .song import place_words

TAKES_HELP = ("Takes: Up and Down, each said with when it was recorded. Enter: hear this take over the whole "
              "clip. Space: hear it alone; Space again stops. Delete: take it out of the clip (its sound file "
              "stays). Sections: Left and Right choose the take of the section; Space hears the section with "
              "the song, round and round; A hears it alone; K cuts it in two; J joins it with the next. Plus "
              "and Minus: the crossfades longer and shorter. F: flatten, make the clip one recording as heard. "
              "Escape: done. Everything here can be undone with Control+Z.")

INPUT_HELP = ("Choose the sound input this track records from, its channels and whether you hear it. Enter on "
              "an input chooses it; L listens to it for three seconds. Escape: done.")


class RecUI:
    def __init__(self, win, Gtk, Gdk, GLib):
        self.win, self.Gtk, self.Gdk, self.GLib = win, Gtk, Gdk, GLib
        self.window = None              # the Takes window or the input window, while open
        self.monitor_said = set()       # tracks whose monitoring latency was said
        self.latency_timer = 0

    def engine(self):
        win = self.win
        engine = getattr(win, "engine", None)
        return engine if engine is not None and win.engine_ok else None

    def choice_name(self):
        choice = recordings.load_choice()
        return choice.get("name") or ""

    # ----- keys -----
    def key_press(self, key, lower, ctrl, shift, alt, typing):
        """Called early for every key in the window. True if it was dealt
        with here."""
        win = self.win
        if alt or typing:
            return False
        if ctrl:
            if shift and lower == "i":
                self.open_options()
                return True
            if shift and lower == "y":
                self.open_takes()
                return True
            return False
        if shift and lower == "w":
            self.say_armed()
            return True
        if not win.focus_in(win.track_list):
            return False
        if shift and lower == "r":
            self.toggle_arm()
            return True
        if shift and lower == "i":
            self.open_input()
            return True
        if shift and lower == "m":
            self.cycle_monitor()
            return True
        if shift and lower == "p":
            self.toggle_punch()
            return True
        if lower == "y":
            self.step_take(-1 if shift else 1)
            return True
        return False

    # ----- arming and monitoring -----
    def toggle_arm(self):
        win = self.win
        if win.current_track() is None:
            win.say("The song is empty: Control+T makes a track, or N one to play on.")
            return
        words = recsetup.toggle_arm(win.song, win.track_index, self.choice_name())
        win.refresh_tracks()
        win.update_status()
        win.say(words)
        win.midi.retarget()         # an armed track of notes plays what you play
        self.sync_monitors()

    def cycle_monitor(self):
        win = self.win
        if win.current_track() is None:
            win.say("The song is empty.")
            return
        words = recsetup.cycle_monitor(win.song, win.track_index)
        win.refresh_tracks()
        win.say(words)
        track = win.current_track()
        self.monitor_said.discard(track["id"])
        self.sync_monitors(announce=track["id"])

    def say_armed(self):
        win = self.win
        win.say(recsetup.summary(win.song, self.choice_name(), win.loop_on, win.loop_bars()))

    def sync_monitors(self, announce=None):
        """Tells the engine which tracks' inputs are heard now. announce: a
        track whose monitoring was just turned on: how late it is heard is
        said once it is known."""
        engine = self.engine()
        if engine is None:
            return
        win = self.win
        recording = win.mic.recording or win.midi.recording
        tracks = recsetup.engine_monitors(win.song, recordings.load_choice(), win.playing and not recording, recording)

        def done(msg):
            for m in msg.get("monitoring") or []:
                if not m.get("ok"):
                    name = next((t["name"] for t in win.song.tracks if t["id"] == m.get("track")), "A track")
                    win.say(f"{name}'s input can't be heard: {m.get('error', '')}")
            if announce and any(m.get("track") == announce and m.get("ok") for m in msg.get("monitoring") or []):
                if self.latency_timer:
                    self.GLib.source_remove(self.latency_timer)
                self.latency_timer = self.GLib.timeout_add(700, lambda: self.say_latency(announce))
        engine.send("monitor", done, tracks=tracks)

    def say_latency(self, track_id):
        self.latency_timer = 0
        engine = self.engine()
        if engine is None:
            return False

        def done(msg):
            for m in msg.get("monitors") or []:
                if m.get("track") == track_id and "ms" in m and track_id not in self.monitor_said:
                    self.monitor_said.add(track_id)
                    self.win.say(f"Its input is {recsetup.latency_words(m['ms'])}.", log=False)
        engine.send("state", done)
        return False

    # ----- punch and options -----
    def toggle_punch(self):
        win = self.win
        words = recsetup.toggle_punch(win.song, win.loop_range)
        win.update_status()
        win.say(words)

    def open_options(self):
        if self.window is not None:
            return
        OptionsDialog(self).run()

    def open_input(self):
        win = self.win
        if self.window is not None:
            return
        track = win.current_track()
        if track is None:
            win.say("The song is empty.")
            return
        if not recsetup.can_record(track):
            win.say(f"{track['name']} is a bus: it has nothing to record.")
            return
        engine = self.engine()
        if engine is None or not recsetup.is_audio(track):
            InputWindow(self, track, None).run()
            return
        engine.send("inputs", lambda msg: InputWindow(self, track, recordings.inputs(msg)).run()
                    if self.window is None else None)

    # ----- takes -----
    def clip_here(self):
        """(track index, item) of a clip that holds takes or can, at the
        playhead; or (None, words)."""
        win = self.win
        track = win.current_track()
        if track is None:
            return None, "The song is empty."
        item = win.song.item_at(track, win.playhead)
        if item is None:
            return None, f"Nothing on {track['name']} at {place_words(win.playhead, False)}."
        if takes.kind(item["loop"]) is None:
            return None, (f"{item['loop']['name']} is a loop, not a recording: only recordings and parts you "
                          f"played have takes.")
        return item, None

    def step_take(self, direction):
        win = self.win
        item, why = self.clip_here()
        if item is None:
            win.say(why)
            return
        words = takes.step(win.song, win.track_index, item, direction)
        win.changed(words)

    def open_takes(self):
        win = self.win
        if self.window is not None:
            return
        item, why = self.clip_here()
        if item is None:
            win.say(why)
            return
        if not takes.has_takes(item["loop"]):
            win.say(f"{item['loop']['name']} has one take. Record over its bars again for more: each time is a take.")
            return
        TakesWindow(self, win.track_index, item).run()


# ----- the recording options -----

class OptionsDialog:
    def __init__(self, ui):
        Gtk = ui.Gtk
        self.ui, self.win = ui, ui.win
        win = self.win
        song = win.song
        o = recsetup.options(song)
        self.dialog = Gtk.Dialog(title=win.words("Recording options"), transient_for=win, modal=True)
        self.dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
        self.dialog.set_default_response(Gtk.ResponseType.OK)
        box = self.dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        grid = Gtk.Grid(row_spacing=6, column_spacing=8)
        box.pack_start(grid, True, True, 0)
        row = 0

        def labelled(text, widget, why=""):
            nonlocal row
            widget.get_accessible().set_name(win.words(text).replace("_", ""))
            lab = Gtk.Label(label=win.words(text), use_underline=True, xalign=0)
            lab.set_mnemonic_widget(widget)
            grid.attach(lab, 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)
            if why:
                widget.get_accessible().set_description(win.words(why))
            row += 1

        self.punch = Gtk.CheckButton(label="_Punch in and out (Shift+P in Song)", use_underline=True)
        self.punch.set_active(bool(o["punch"]))
        self.punch.get_accessible().set_description(
            "Control+R records only between the two points; what is outside stays as it is.")
        grid.attach(self.punch, 0, row, 2, 1)
        row += 1
        m = song.meter
        self.punch_in = Gtk.Entry()
        self.punch_in.set_text(ticks.bbt_words(o["punch_in"], m).replace(", ", ".") if o["punch_in"] is not None else "")
        labelled("Punch _in at (bar.beat.tick)", self.punch_in, "Typed like 5 or 5.3 or 5.3.480.")
        self.punch_out = Gtk.Entry()
        self.punch_out.set_text(ticks.bbt_words(o["punch_out"], m).replace(", ", ".") if o["punch_out"] is not None else "")
        labelled("Punch _out at (bar.beat.tick)", self.punch_out, "Where recording stops keeping what comes in.")
        marks = Gtk.Button(label=win.words("From the _marked bars"), use_underline=True)
        marks.connect("clicked", lambda _b: self.from_marks())
        grid.attach(marks, 0, row, 1, 1)
        markers = Gtk.Button(label="From the mar_kers around the playhead", use_underline=True)
        markers.connect("clicked", lambda _b: self.from_markers())
        grid.attach(markers, 1, row, 1, 1)
        row += 1
        self.preroll = Gtk.SpinButton.new_with_range(*recsetup.ROLL_LIMITS, 1)
        self.preroll.set_value(o["preroll"])
        labelled("Pre-_roll, bars played before recording", self.preroll,
                 "The song plays this many bars before the place recording begins, to play along to.")
        self.postroll = Gtk.SpinButton.new_with_range(*recsetup.ROLL_LIMITS, 1)
        self.postroll.set_value(o["postroll"])
        labelled("Post-ro_ll, bars played after a punch out", self.postroll,
                 "With punch on, the song plays on this many bars after the punch out, then stops by itself.")
        self.count = Gtk.ComboBoxText()
        for n in recsetup.COUNT_INS:
            self.count.append_text("None" if n == 0 else f"{n} bar{'s' if n != 1 else ''} of clicks")
        self.count.set_active(recsetup.COUNT_INS.index(o["count_in"]))
        labelled("_Count-in", self.count, "Clicks before recording begins, in the time signature there.")
        self.loop_takes = Gtk.CheckButton(label=win.words("Loop recording: with Loop on, each time round is a _take"),
                                          use_underline=True)
        self.loop_takes.set_active(bool(o["loop_takes"]))
        grid.attach(self.loop_takes, 0, row, 2, 1)
        row += 1

    def from_marks(self):
        win = self.win
        if win.loop_range is None:
            win.say("No bars are marked: [ and ] in Song mark them.")
            return
        m = win.song.meter
        self.punch_in.set_text(ticks.bbt_words(win.loop_range[0], m).replace(", ", "."))
        self.punch_out.set_text(ticks.bbt_words(win.loop_range[1], m).replace(", ", "."))
        win.say(win.words(f"Punch points: {place_words(win.loop_range[0], False)} to {place_words(win.loop_range[1], False)}."))

    def from_markers(self):
        win = self.win
        found = recsetup.punch_from_markers(win.song, win.playhead)
        if found is None:
            win.say("There is not a marker before the playhead and one after it.")
            return
        m = win.song.meter
        self.punch_in.set_text(ticks.bbt_words(found[0], m).replace(", ", "."))
        self.punch_out.set_text(ticks.bbt_words(found[1], m).replace(", ", "."))
        win.say(win.words(f"Punch points: {place_words(found[0], False)} to {place_words(found[1], False)}."))

    def run(self):
        ui, win, Gtk = self.ui, self.win, self.ui.Gtk
        ui.window = self
        self.dialog.show_all()
        self.punch.grab_focus()
        win.say(win.words("Recording options. " + recsetup.plan_words(win.song, win.loop_on, win.loop_bars())), log=False)
        try:
            while self.dialog.run() == Gtk.ResponseType.OK:
                if self.apply():
                    break
        finally:
            self.dialog.destroy()
            ui.window = None

    def apply(self):
        win = self.win
        m = win.song.meter
        a_text, b_text = self.punch_in.get_text().strip(), self.punch_out.get_text().strip()
        a = ticks.parse(a_text, m) if a_text else None
        b = ticks.parse(b_text, m) if b_text else None
        if (a_text and a is None) or (b_text and b is None):
            win.say("Type the punch points like 5, 5.3 or 5.3.480: bar, beat and tick.")
            return False
        if a is not None and b is not None and b <= a:
            win.say("The punch out must come after the punch in.")
            return False
        punch = self.punch.get_active()
        if punch and (a is None or b is None):
            win.say("Punch needs both points.")
            return False
        recsetup.set_options(win.song, punch=punch, punch_in=a, punch_out=b,
                             preroll=int(self.preroll.get_value()), postroll=int(self.postroll.get_value()),
                             count_in=recsetup.COUNT_INS[max(0, self.count.get_active())],
                             loop_takes=self.loop_takes.get_active())
        win.update_status()
        win.say(recsetup.plan_words(win.song, win.loop_on, win.loop_bars()))
        return True


# ----- a track's input -----

class InputWindow:
    """Input and monitoring of one track: for a track of sound its input
    (a list), channels and monitoring; for a track of notes its keyboard
    and how notes are recorded; armed or not."""

    def __init__(self, ui, track, rows):
        Gtk = ui.Gtk
        self.ui, self.win, self.track = ui, ui.win, track
        win = self.win
        self.audio = recsetup.is_audio(track)
        self.rows = rows or []
        self.listening = False
        r = recsetup.rec_of(track)
        self.dialog = Gtk.Dialog(title=f"Input and monitoring of {track['name']}", transient_for=win, modal=True)
        self.dialog.add_buttons("Done", Gtk.ResponseType.CLOSE)
        self.dialog.set_default_size(560, 440)
        box = self.dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        self.arm = Gtk.CheckButton(label="_Armed for recording (Shift+R in Song)", use_underline=True)
        self.arm.set_active(r["arm"])
        self.arm.connect("toggled", self.on_arm)
        self.list = None
        if self.audio:
            label = Gtk.Label(label=INPUT_HELP, xalign=0)
            label.set_line_wrap(True)
            box.pack_start(label, False, False, 0)
            self.list = a11y.own_letter_keys(Gtk.ListBox())      # L is a key of this list
            self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
            self.list.get_accessible().set_name("Sound inputs")
            self.list.get_accessible().set_description(INPUT_HELP)
            self.list.connect("row-activated", lambda _l, row: self.choose(row))
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.get_accessible().set_name("Sound inputs")
            scroller.add(self.list)
            box.pack_start(scroller, True, True, 0)
            if not self.rows:
                self.rows = [{"id": "", "name": "The computer's microphone", "words": "The computer's microphone"}]
            for row in self.rows:
                line = Gtk.ListBoxRow()
                line.item = row
                lab = Gtk.Label(label=self.row_text(row), xalign=0)
                lab.set_margin_start(6)
                line.add(lab)
                line.get_accessible().set_name(self.row_text(row))
                self.list.add(line)
            here = next((i for i, row in enumerate(self.rows) if row["id"] == r["input"]), 0)
            self.list.select_row(self.list.get_row_at_index(here))
            grid = Gtk.Grid(row_spacing=6, column_spacing=8)
            box.pack_start(grid, False, False, 0)
            self.channels = Gtk.ComboBoxText()
            self.fill_channels(self.chosen_row())
            lab = Gtk.Label(label="_Channels", use_underline=True, xalign=0)
            lab.set_mnemonic_widget(self.channels)
            grid.attach(lab, 0, 0, 1, 1)
            grid.attach(self.channels, 1, 0, 1, 1)
            self.channels.connect("changed", self.on_channels)
            self.monitor = Gtk.ComboBoxText()
            for m in recsetup.MONITOR:
                self.monitor.append_text({"off": "Off", "on": "On: always hear its input",
                                          "auto": "Automatic: while armed, when stopped or recording"}[m])
            self.monitor.set_active(recsetup.MONITOR.index(r["monitor"]))
            self.monitor.get_accessible().set_description(recsetup.MONITOR_WHY)
            self.monitor.connect("changed", self.on_monitor)
            lab = Gtk.Label(label="_Monitoring, through the track's effects", use_underline=True, xalign=0)
            lab.set_mnemonic_widget(self.monitor)
            grid.attach(lab, 0, 1, 1, 1)
            grid.attach(self.monitor, 1, 1, 1, 1)
            why = Gtk.Label(label=recsetup.MONITOR_WHY, xalign=0)
            why.set_line_wrap(True)
            box.pack_start(why, False, False, 0)
            listen = Gtk.Button(label="_Listen for three seconds", use_underline=True)
            listen.connect("clicked", lambda _b: self.listen())
            box.pack_start(listen, False, False, 0)
        else:
            grid = Gtk.Grid(row_spacing=6, column_spacing=8)
            box.pack_start(grid, False, False, 0)
            self.keyboard = Gtk.ComboBoxText()
            self.keyboards = [""] + list(win.midi.keyboards)
            if r["keyboard"] and r["keyboard"] not in self.keyboards:
                self.keyboards.append(r["keyboard"])
            for k in self.keyboards:
                self.keyboard.append_text("Any MIDI keyboard, and the computer's keys" if not k
                                          else (k if k in win.midi.keyboards else f"{k} (not connected)"))
            self.keyboard.set_active(self.keyboards.index(r["keyboard"]))
            self.keyboard.connect("changed", self.on_keyboard)
            lab = Gtk.Label(label="_Keyboard it records", use_underline=True, xalign=0)
            lab.set_mnemonic_widget(self.keyboard)
            grid.attach(lab, 0, 0, 1, 1)
            grid.attach(self.keyboard, 1, 0, 1, 1)
            self.mode = Gtk.ComboBoxText()
            for mode in recsetup.MIDI_MODES:
                self.mode.append_text({"takes": "New takes: over a part, each recording is a take of it",
                                       "merge": "Merge: added to the part there (loop recording layers)",
                                       "replace": "Replace: the notes in the bars recorded replaced"}[mode])
            self.mode.set_active(recsetup.MIDI_MODES.index(r["midi"]))
            self.mode.connect("changed", self.on_mode)
            lab = Gtk.Label(label="_Recording notes", use_underline=True, xalign=0)
            lab.set_mnemonic_widget(self.mode)
            grid.attach(lab, 0, 1, 1, 1)
            grid.attach(self.mode, 1, 1, 1, 1)
        box.pack_start(self.arm, False, False, 0)
        self.dialog.connect("key-press-event", self.on_key)

    def row_text(self, row):
        n = row.get("channels")
        words = row["words"] + (f", {n} channels" if n and n != 2 else "")
        if row["id"] == recsetup.rec_of(self.track)["input"]:
            words += ", chosen"
        return words

    def chosen_row(self):
        r = recsetup.rec_of(self.track)
        return next((row for row in self.rows if row["id"] == r["input"]), self.rows[0] if self.rows else None)

    def fill_channels(self, row):
        self.channels.remove_all()
        self.channel_choices = recsetup.channel_choices((row or {}).get("channels") or 2)
        now = recsetup.rec_of(self.track)["channels"]
        for _c, words in self.channel_choices:
            self.channels.append_text(words)
        index = next((i for i, (c, _w) in enumerate(self.channel_choices) if c == now), 0)
        self.channels.set_active(index)

    def changed(self, words):
        self.win.song.changed = True
        self.win.refresh_tracks()
        self.win.say(words)
        self.ui.sync_monitors(announce=self.track["id"])

    def choose(self, line):
        if line is None or self.list is None:
            return
        row = line.item
        recsetup.set_rec(self.track, input=row["id"], input_name=row["name"] if row["id"] else "", channels=[])
        for other in self.list.get_children():
            text = self.row_text(other.item)
            other.get_child().set_text(text)
            other.get_accessible().set_name(text)
        self.fill_channels(row)
        self.changed(f"{self.track['name']} records from {row['words']}, both sides as they come.")

    def on_channels(self, combo):
        i = combo.get_active()
        if i < 0 or not hasattr(self, "channel_choices"):
            return
        chans, words = self.channel_choices[i]
        if chans == recsetup.rec_of(self.track)["channels"]:
            return
        recsetup.set_rec(self.track, channels=list(chans))
        self.changed(f"{self.track['name']}: {words}.")

    def on_monitor(self, combo):
        i = combo.get_active()
        if i < 0:
            return
        mode = recsetup.MONITOR[i]
        if mode == recsetup.rec_of(self.track)["monitor"]:
            return
        recsetup.set_rec(self.track, monitor=mode)
        self.ui.monitor_said.discard(self.track["id"])
        self.changed(f"{self.track['name']}: {recsetup.MONITOR_WORDS[mode]}.")

    def on_keyboard(self, combo):
        i = combo.get_active()
        if i >= 0:
            recsetup.set_rec(self.track, keyboard=self.keyboards[i])
            self.changed(f"{self.track['name']} records {self.keyboards[i] or 'any MIDI keyboard'}.")
            self.win.midi.retarget()

    def on_mode(self, combo):
        i = combo.get_active()
        if i >= 0:
            recsetup.set_rec(self.track, midi=recsetup.MIDI_MODES[i])
            self.changed(f"{self.track['name']}: {recsetup.MIDI_WORDS[recsetup.MIDI_MODES[i]]}.")

    def on_arm(self, button):
        if button.get_active() != recsetup.rec_of(self.track)["arm"]:
            index = self.win.song.tracks.index(self.track)
            words = recsetup.toggle_arm(self.win.song, index, self.ui.choice_name())
            self.changed(words)
            self.win.midi.retarget()

    def listen(self):
        engine = self.ui.engine()
        if engine is None:
            self.win.say("The sound engine is not running.")
            return
        if self.listening:
            self.win.say("Still listening.", log=False)
            return
        r = recsetup.rec_of(self.track)
        spec = {"input": r["input"] if r["input"] or r["input_name"] else recordings.load_choice().get("input", ""),
                "seconds": recordings.CHECK_SECONDS, "skip": recordings.CHECK_SKIP}
        if r["channels"]:
            spec["channels"] = r["channels"]
        self.listening = True
        self.win.say("Listening: play or speak now.")

        def opened(msg):
            if not msg.get("ok"):
                self.listening = False
                self.win.say(msg.get("error", "The sound input could not be opened."))
        engine.send("input_check", opened, **spec)

    def level(self, msg):
        if self.listening:
            self.listening = False
            self.win.say(recordings.level_words(msg, recsetup.input_words(self.track)))

    def run(self):
        ui = self.ui
        ui.window = self
        self.dialog.show_all()
        if self.list is not None:
            line = self.list.get_selected_row() or self.list.get_row_at_index(0)
            if line is not None:
                line.grab_focus()
            self.win.say(f"Input and monitoring of {recsetup.track_words(self.track, ui.choice_name())}. "
                         f"{len(self.rows)} sound input{'s' if len(self.rows) != 1 else ''}.", log=False)
        else:
            self.keyboard.grab_focus()
            self.win.say(f"Recording notes on {recsetup.track_words(self.track)}.", log=False)
        self.dialog.run()
        if self.listening:
            engine = ui.engine()
            if engine is not None:
                engine.send("input_check_stop")
        self.dialog.destroy()
        ui.window = None

    def on_key(self, _dialog, event):
        Gdk = self.ui.Gdk
        key = Gdk.keyval_name(event.keyval)
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        if key == "F1":
            self.win.say(INPUT_HELP)
            return True
        if self.list is None or not self.win.inside(self.dialog.get_focus(), self.list):
            return False
        if key in ("l", "L"):
            self.listen()
            return True
        if key in ("space", "Return", "KP_Enter"):
            self.choose(self.list.get_selected_row())
            return True
        return False


# ----- the Takes window -----

class TakesWindow:
    def __init__(self, ui, track_index, item):
        Gtk = ui.Gtk
        self.ui, self.win = ui, ui.win
        self.track_index, self.item = track_index, item
        self.hearing = None             # "alone" or "song", while something is heard
        win = self.win
        track = win.song.tracks[track_index]
        self.dialog = Gtk.Dialog(title=f"Takes of {item['loop']['name']} on {track['name']}", transient_for=win,
                                 modal=True)
        self.dialog.add_buttons("Done", Gtk.ResponseType.CLOSE)
        self.dialog.set_default_size(620, 520)
        box = self.dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        label = Gtk.Label(label=win.words(TAKES_HELP), xalign=0)
        label.set_line_wrap(True)
        box.pack_start(label, False, False, 0)
        self.takes_list = self.make_list(box, "_Takes")
        self.sections_list = self.make_list(box, "_Sections of the comp")
        grid = Gtk.Grid(row_spacing=6, column_spacing=8)
        box.pack_start(grid, False, False, 0)
        self.split = Gtk.ComboBoxText()
        self.split.append_text("Choose where the sections are...")
        for _k, words in takes.SPLITS:
            self.split.append_text(win.words("Sections " + words))
        self.split.set_active(0)
        self.split.connect("changed", self.on_split)
        lab = Gtk.Label(label="Make the s_ections", use_underline=True, xalign=0)
        lab.set_mnemonic_widget(self.split)
        grid.attach(lab, 0, 0, 1, 1)
        grid.attach(self.split, 1, 0, 1, 1)
        self.xfade = Gtk.SpinButton.new_with_range(*takes.XFADE_LIMITS, 1)
        self.xfade.set_value(takes.xfade_ms(item["loop"]))
        self.xfade.get_accessible().set_name("Crossfade where sections meet, milliseconds")
        self.xfade.connect("value-changed", self.on_xfade)
        lab = Gtk.Label(label="_Crossfade where sections meet, milliseconds", use_underline=True, xalign=0)
        lab.set_mnemonic_widget(self.xfade)
        grid.attach(lab, 0, 1, 1, 1)
        grid.attach(self.xfade, 1, 1, 1, 1)
        flat = Gtk.Button(label="_Flatten: make the clip one recording, as heard", use_underline=True)
        flat.connect("clicked", lambda _b: self.flatten())
        box.pack_start(flat, False, False, 0)
        self.dialog.connect("key-press-event", self.on_key)
        self.fill()

    def make_list(self, box, title):
        Gtk = self.ui.Gtk
        lab = Gtk.Label(label=title, use_underline=True, xalign=0)
        box.pack_start(lab, False, False, 0)
        lb = a11y.own_letter_keys(Gtk.ListBox())       # A, K, J, F are keys of these lists
        lb.set_selection_mode(Gtk.SelectionMode.BROWSE)
        lb.get_accessible().set_name(title.replace("_", ""))
        lb.get_accessible().set_description(self.win.words(TAKES_HELP))
        lab.set_mnemonic_widget(lb)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.get_accessible().set_name(title.replace("_", ""))
        scroller.set_min_content_height(140)
        scroller.add(lb)
        box.pack_start(scroller, True, True, 0)
        return lb

    # ----- the lists -----
    def item_now(self):
        """The clip, as it is in the song now (after undo or a change, the
        song holds a new copy): the one at the same place on the track."""
        win = self.win
        if not 0 <= self.track_index < len(win.song.tracks):
            return None
        for it in win.song.tracks[self.track_index]["items"]:
            if abs(it["start"] - self.item["start"]) < 1e-6 and takes.kind(it["loop"]) is not None:
                self.item = it
                return it
        return None

    def fill(self, take_row=None, section_row=None):
        Gtk = self.ui.Gtk
        win = self.win
        item = self.item_now()
        for lb in (self.takes_list, self.sections_list):
            for child in lb.get_children():
                lb.remove(child)
        if item is None or not takes.has_takes(item["loop"]):
            return
        song = win.song
        for k in range(len(takes.takes_of(item["loop"]))):
            self.add_row(self.takes_list, win.words(takes.take_words(song, item, k)), k)
        for i in range(len(takes.sections(song, item))):
            self.add_row(self.sections_list, win.words(takes.section_words(song, item, i)), i)
        for lb, want in ((self.takes_list, take_row), (self.sections_list, section_row)):
            row = lb.get_row_at_index(want if want is not None else 0) or lb.get_row_at_index(0)
            if row is not None:
                lb.select_row(row)
        _ = Gtk

    def add_row(self, lb, text, value):
        Gtk = self.ui.Gtk
        line = Gtk.ListBoxRow()
        line.value = value
        lab = Gtk.Label(label=text, xalign=0)
        lab.set_margin_start(6)
        lab.set_line_wrap(True)
        line.add(lab)
        line.get_accessible().set_name(text)
        lb.add(line)
        line.show_all()

    def refocus(self, lb, index):
        row = lb.get_row_at_index(index) or lb.get_row_at_index(0)
        if row is not None:
            lb.select_row(row)
            row.grab_focus()

    def changed(self, words, lb=None):
        """After a change: the song resent, the lists made again, words."""
        t = self.takes_list.get_selected_row()
        s = self.sections_list.get_selected_row()
        ti = t.get_index() if t else 0
        si = s.get_index() if s else 0
        self.win.changed(words)
        self.fill(ti, si)
        if lb is not None:
            self.refocus(lb, si if lb is self.sections_list else ti)

    # ----- hearing -----
    def stop_hearing(self):
        engine = self.ui.engine()
        if self.hearing and engine is not None:
            engine.send("audition_stop" if self.hearing == "alone" else "stop")
        self.hearing = None

    def hear_alone(self, take=None, section=None):
        """A take over the whole clip, or a section's take, on its own, round
        and round."""
        win = self.win
        engine = self.ui.engine()
        item = self.item_now()
        if engine is None or item is None:
            return
        if self.hearing:
            self.stop_hearing()
            win.say("Stopped.", log=False)
            return
        import copy
        probe = copy.deepcopy(item)
        if take is not None:
            probe["loop"]["take"] = take
            probe["loop"].pop("comp", None)
            clips = takes.engine_clips(win.song, probe, win.resolve)
        else:
            clips = takes.engine_clips(win.song, probe, win.resolve)
            clips = [clips[section]] if 0 <= section < len(clips) else []
        if not clips:
            win.say("That take has no sound here, or its sound file is missing.")
            return
        c = clips[0]
        audio = dict(c["audio"])
        audio.pop("fade_in", None)
        audio.pop("fade_out", None)
        win.stop()
        engine.send("audition", sound={"kind": "audio"}, length=max(0.25, c["length"]), audio=audio, name=c["name"])
        self.hearing = "alone"

    def hear_with_song(self, section):
        win = self.win
        engine = self.ui.engine()
        item = self.item_now()
        if engine is None or item is None:
            return
        if self.hearing:
            self.stop_hearing()
            win.say("Stopped.", log=False)
            return
        a, b, _k = takes.sections(win.song, item)[section]
        ba, bb = takes.to_beat(win.song, item, a), takes.to_beat(win.song, item, b)
        win.stop()
        engine.send("play", loop=[ba, bb], **{"from": ba})
        self.hearing = "song"

    # ----- actions -----
    def selected(self, lb):
        row = lb.get_selected_row()
        return row.value if row is not None else None

    def on_split(self, combo):
        i = combo.get_active()
        if i <= 0:
            return
        how = takes.SPLITS[i - 1][0]
        combo.set_active(0)
        item = self.item_now()
        if item is not None:
            self.changed(takes.split_every(self.win.song, self.track_index, item, how))

    def on_xfade(self, spin):
        item = self.item_now()
        if item is None or int(spin.get_value()) == int(round(takes.xfade_ms(item["loop"]))):
            return
        self.win.changed(takes.set_xfade(self.win.song, self.track_index, item, spin.get_value()))

    def flatten(self):
        win = self.win
        item = self.item_now()
        engine = self.ui.engine()
        if item is None:
            return
        self.stop_hearing()
        if takes.kind(item["loop"]) == "notes":
            words = takes.flatten_notes(win.song, self.track_index, item)
            win.changed(words)
            self.dialog.response(self.ui.Gtk.ResponseType.CLOSE)
            return
        if engine is None:
            win.say("The sound engine is not running.")
            return
        pieces, total, lead = takes.flatten_pieces(win.song, item, win.resolve)
        if pieces is None:
            win.say(total)
            return
        folder = os.path.join(win.recordings_dir, recordings.song_folder(win.song))
        n = 1
        while os.path.exists(os.path.join(folder, f"comp {n}.wav")):
            n += 1
        path = os.path.join(folder, f"comp {n}.wav")
        track_index = self.track_index

        def done(msg):
            if not msg.get("ok"):
                win.say("The comp could not be made into one clip. " + msg.get("error", ""))
                return
            here = self.item_now() if self.dialog.get_visible() else item
            here = here or item
            words = takes.flattened(win.song, track_index, here, os.path.relpath(msg["path"], win.recordings_dir),
                                    total, lead, words_name=f"Comp {n}")
            win.changed(words)
        win.say("Making the comp into one clip.", log=False)
        engine.send("join_audio", done, path=path, pieces=pieces, seconds=total)
        self.dialog.response(self.ui.Gtk.ResponseType.CLOSE)

    def run(self):
        ui = self.ui
        ui.window = self
        self.dialog.show_all()
        self.refocus(self.takes_list, takes.active(self.item["loop"]))
        item = self.item
        n = len(takes.takes_of(item["loop"]))
        secs = takes.sections(self.win.song, item)
        self.win.say(f"Takes of {item['loop']['name']}: {n} takes, {len(secs)} section{'s' if len(secs) != 1 else ''}. "
                     f"F1 says the keys.", log=False)
        self.dialog.run()
        self.stop_hearing()
        self.dialog.destroy()
        ui.window = None

    def on_key(self, _dialog, event):
        Gdk = self.ui.Gdk
        win = self.win
        key = Gdk.keyval_name(event.keyval)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and key in ("z", "Z", "y", "Y"):
            redo = key in ("y", "Y") or bool(event.state & Gdk.ModifierType.SHIFT_MASK)
            words = win.song.redo() if redo else win.song.undo()
            self.changed(words)
            return True
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        if key == "F1":
            win.say(win.words(TAKES_HELP))
            return True
        if key == "Escape" and self.hearing:
            self.stop_hearing()
            win.say("Stopped.", log=False)
            return True
        focus = self.dialog.get_focus()
        item = self.item_now()
        if item is None:
            return False
        song = win.song
        if key in ("plus", "equal", "KP_Add", "minus", "KP_Subtract"):
            words = takes.step_xfade(song, self.track_index, item, 1 if key in ("plus", "equal", "KP_Add") else -1)
            self.xfade.handler_block_by_func(self.on_xfade)
            self.xfade.set_value(takes.xfade_ms(self.item_now()["loop"]) if self.item_now() else 0)
            self.xfade.handler_unblock_by_func(self.on_xfade)
            self.changed(words)
            return True
        if key in ("f", "F") and (win.inside(focus, self.takes_list) or win.inside(focus, self.sections_list)):
            self.flatten()
            return True
        if win.inside(focus, self.takes_list):
            k = self.selected(self.takes_list)
            if k is None:
                return False
            if key in ("Return", "KP_Enter"):
                self.changed(takes.choose(song, self.track_index, item, k), self.takes_list)
                return True
            if key == "space":
                self.hear_alone(take=k)
                return True
            if key in ("Delete", "KP_Delete"):
                self.stop_hearing()
                self.changed(takes.delete(song, self.track_index, item, k), self.takes_list)
                return True
            return False
        if win.inside(focus, self.sections_list):
            i = self.selected(self.sections_list)
            if i is None:
                return False
            if key in ("Left", "Right"):
                self.changed(takes.choose_for_section(song, self.track_index, item, i,
                                                      direction=1 if key == "Right" else -1), self.sections_list)
                return True
            if key == "space":
                self.hear_with_song(i)
                return True
            if key in ("a", "A"):
                self.hear_alone(section=i)
                return True
            if key in ("k", "K"):
                self.changed(takes.split_section(song, self.track_index, item, i), self.sections_list)
                return True
            if key in ("j", "J"):
                self.changed(takes.join_section(song, self.track_index, item, i), self.sections_list)
                return True
        return False
