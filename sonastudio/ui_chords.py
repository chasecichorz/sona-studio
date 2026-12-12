"""Sona Studio's window side of the chord track (chords.py): the keys, the
list of chords, and the question that takes a chord typed or picked.

Keys (all in the menu bar, Song and Track, and in Find a command):

  Anywhere
    Control+Shift+C     the chord track, as a list
    Shift+C             the chord at the playhead (where the song is
                        while it plays), and the next one

  In Song
    Shift+F             this track follows the chord track, or plays as
                        written again

  In the chord track's list
    Up, Down            the chords, in order
    Enter               go to the chord, and close
    A or Insert         add chords at the playhead: typed, or picked from
                        the chords of the key
    F2                  change the chord
    Delete              take it away (the one before goes on)
    G                   guess the chords from the parts (the marked bars,
                        or the whole song)
    H                   hear the chords on a pad while the song plays, or
                        not
    Space               play or stop the song
    Control+Z, Control+Y  undo, redo
    Escape              close
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import a11y, chords, ui_plugins  # noqa: E402
from . import words as musical  # noqa: E402

CHORDS_KEYS = """The chord track: the song's chords, in order. Each lasts until the next.
Up, Down      choose a chord
Enter         go to it, and close
A or Insert   add chords at the playhead: type them, or pick one of the key's
F2            change this chord
Delete        take it away; the chord before goes on
G             guess the chords from the parts: the marked bars, or the whole song
H             hear the chords on a pad while the song plays, or not
Space         play or stop the song
Control+Z     undo; Control+Y redo
Escape        close"""

ASK_KEYS = """Type chords, like C, Am, F7, Bb maj7, G/B, or a Roman numeral like V7.
Several: one a bar (C Am F G), or bars split by commas (C, Am, F G).
Down from the box goes to the chords of the key; Enter there takes one."""


class ChordQuestion(Gtk.Dialog):
    """A chord typed, or picked from the chords of the key. The answer
    (ask()): a list of bars, each a list of chords; None for Cancel."""

    def __init__(self, win, parent, title, question, value="", several=True):
        super().__init__(title=musical.text(title), transient_for=parent, modal=True)
        self.win, self.several = win, several
        self.set_default_size(520, 460)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Put it there", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        label = Gtk.Label(label=musical.text(question), xalign=0, use_underline=True)
        label.set_line_wrap(True)
        self.entry = Gtk.Entry(text=value, activates_default=True)
        self.entry.get_accessible().set_name(musical.text(question).replace("_", ""))
        label.set_mnemonic_widget(self.entry)
        box.pack_start(label, False, False, 0)
        box.pack_start(self.entry, False, False, 0)
        lab = Gtk.Label(label="Or pick one of the _chords of the key:", use_underline=True, xalign=0)
        self.list = a11y.own_letter_keys(Gtk.ListBox())
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name("Chords of the key")
        lab.set_mnemonic_widget(self.list)
        for chord, words in chords.key_chord_lines(win.song):
            row = Gtk.ListBoxRow()
            row.item = chord
            text = musical.text(words)
            w = Gtk.Label(label=text, xalign=0)
            w.set_margin_start(6)
            row.add(w)
            row.get_accessible().set_name(text)
            self.list.add(row)
        self.list.connect("row-activated", lambda _l, row: self.take(row))
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.add(self.list)
        box.pack_start(lab, False, False, 0)
        box.pack_start(sc, True, True, 0)
        self.entry.connect("key-press-event", self.on_entry_key)
        self.connect("key-press-event", self.on_key)
        self.picked = None

    def on_entry_key(self, _e, event):
        if ui_plugins.key_name(event) in ("Down", "KP_Down"):
            row = self.list.get_selected_row() or self.list.get_row_at_index(0)
            if row is not None:
                self.list.select_row(row)
                row.grab_focus()
            return True
        return False

    def on_key(self, _d, event):
        if ui_plugins.key_name(event) == "F1":
            self.win.say(ASK_KEYS, log=False)
            return True
        return False

    def take(self, row):
        if row is None:
            return
        self.picked = row.item
        self.response(Gtk.ResponseType.OK)

    def ask(self):
        self.show_all()
        self.entry.grab_focus()
        while True:
            answer = self.run()
            if answer != Gtk.ResponseType.OK:
                self.destroy()
                return None
            if self.picked is not None:
                got = [[self.picked]]
                break
            text = self.entry.get_text().strip()
            if not text:
                row = self.list.get_selected_row()
                if self.list.is_focus() or (row is not None and row.has_focus()):
                    got = [[row.item]]
                    break
                self.win.say("Type a chord, or press Down for the chords of the key.", log=False)
                continue
            try:
                got = chords.parse(text, self.win.song)
            except chords.ChordError as e:
                self.win.say(str(e), log=False)
                self.picked = None
                continue
            if not self.several and (len(got) != 1 or len(got[0]) != 1):
                self.win.say("Type one chord here. To put in several, use A in the chord track.", log=False)
                continue
            break
        self.destroy()
        return got


class ChordsWindow(ui_plugins.Window):
    """The chord track as a list: Enter goes to a chord."""
    KEYS = CHORDS_KEYS

    def __init__(self, ui):
        super().__init__(ui.win, musical.text("Chord track"), 560, 420)
        self.ui = ui
        self.go_to = None
        self.list = self.make_list(musical.text("Chord track"), activated=lambda _r: self.go())
        self.box.pack_start(self.titled("C_hords", self.list), True, True, 0)
        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4)
        self.go_button = self.button("_Go there", self.go)
        self.add_button_ = self.button("_Add at the playhead", self.add)
        self.change_button = self.button("_Change", self.change)
        self.remove_button = self.button("_Delete", self.remove)
        self.guess_button = self.button("G_uess from the parts", self.guess)
        self.hear_button = Gtk.CheckButton(label="_Hear the chords", use_underline=True)
        self.hear_button.set_active(bool(ui.win.song.chords_heard))
        self.hear_button.connect("toggled", lambda b: self.ui.set_heard(b.get_active(), from_window=True))
        self.make_button = self.button("_Make a track", self.make_track)
        self.close_button = self.button("C_lose", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.go_button, self.add_button_, self.change_button, self.remove_button,
                      self.guess_button, self.hear_button, self.make_button, self.close_button]
        for b in self.stops[1:]:
            buttons.add(b)
        self.box.pack_start(buttons, False, False, 0)
        song = ui.win.song
        here = ui.here()
        at = max([i for i, c in enumerate(chords.of(song)) if c["beat"] <= here + chords.EPS], default=0)
        self.show_rows(at)

    def show_rows(self, index=0):
        song = self.win.song
        rows = [(c, musical.text(chords.line(song, c))) for c in chords.of(song)]
        if not rows:
            rows = [(None, "No chords yet. A adds them at the playhead; G guesses them from the parts.")]
        had_focus = self.inside(self.list)
        self.fill(self.list, rows)
        self.select(self.list, max(0, min(index, len(rows) - 1)), focus=had_focus)
        n = len(chords.of(song))
        self.list.get_accessible().set_name(musical.text(f"Chord track, {n} chord{'s' if n != 1 else ''}"))
        for b in (self.go_button, self.change_button, self.remove_button, self.make_button):
            b.set_sensitive(bool(n))
        if self.hear_button.get_active() != bool(song.chords_heard):
            self.hear_button.set_active(bool(song.chords_heard))

    def current(self):
        row = self.list.get_selected_row()
        if row is None or row.item is None:
            return None
        return next((c for c in chords.of(self.win.song) if c is row.item), None)

    def index_of(self, beat):
        cs = chords.of(self.win.song)
        return max([i for i, c in enumerate(cs) if c["beat"] <= beat + chords.EPS], default=0)

    def go(self):
        chord = self.current()
        if chord is None:
            self.say("There is no chord here.")
            return
        self.go_to = chord
        self.response(Gtk.ResponseType.OK)

    def add(self):
        beat = self.ui.add_chords(parent=self)
        if beat is not None:
            self.show_rows(self.index_of(beat))

    def change(self):
        chord = self.current()
        if chord is None:
            self.say("There is no chord here. A adds chords at the playhead.")
            return
        song = self.win.song
        flats = chord.get("flats") or chords.key_flats(song)
        got = ChordQuestion(self.win, self, "Change the chord",
                            f"The chord at {chords.place(song, chord['beat'], False)}, now "
                            f"{chords.name(chord, song)}. Another _chord:", chords.symbol(chord, flats),
                            several=False).ask()
        if got is None:
            self.say("The chord is as it was.", log=False)
            return
        i = chords.of(song).index(chord)
        beat = chord["beat"]
        self.win.changed(chords.change_one(song, chord, got[0][0]))
        self.show_rows(min(i, self.index_of(beat)))

    def remove(self):
        chord = self.current()
        if chord is None:
            self.say("There is no chord here.")
            return
        song = self.win.song
        i = chords.of(song).index(chord)
        self.win.changed(chords.remove(song, chord))
        self.show_rows(min(i, len(chords.of(song)) - 1))

    def guess(self):
        self.ui.guess()
        self.show_rows(self.index_of(self.ui.here()))

    def make_track(self):
        self.ui.make_track()

    def undo(self, redo=False):
        index = self.list.get_selected_row().get_index() if self.list.get_selected_row() else 0
        self.win.undo(redo=redo)
        self.show_rows(index)

    def on_key(self, key, ctrl, shift, alt, typing):
        if typing or alt:
            return False
        if ctrl:
            if key in ("z", "Z"):
                self.undo(redo=shift)
                return True
            if key in ("y", "Y"):
                self.undo(redo=True)
                return True
            return False
        if not self.inside(self.list):
            return False
        if key == "space":
            self.play_or_stop()
            return True
        actions = {"Return": self.go, "KP_Enter": self.go, "F2": self.change, "Delete": self.remove,
                   "KP_Delete": self.remove, "Insert": self.add, "KP_Insert": self.add,
                   "a": self.add, "A": self.add, "g": self.guess, "G": self.guess,
                   "h": lambda: self.ui.toggle_heard(), "H": lambda: self.ui.toggle_heard()}
        if key in actions:
            actions[key]()
            return True
        return False


class ChordsUI:
    def __init__(self, win):
        self.win = win
        self.window = None
        self.told_follow = False

    def here(self):
        win = self.win
        return win.play_beat if win.playing else win.playhead

    # ----- keys -----
    def window_key(self, key, lower, ctrl, shift, alt, typing):
        """A key anywhere in the window. True if dealt with here."""
        win = self.win
        if alt or typing or lower not in ("c", "f"):
            return False
        if ctrl and shift and lower == "c":
            self.open_window()
            return True
        if ctrl or not shift:
            return False
        if lower == "c":
            self.say_here()
            return True
        if lower == "f" and win.focus_in(win.track_list) and not win.midi.mode:
            self.toggle_follow()
            return True
        return False

    # ----- what each does -----
    def say_here(self):
        self.win.say(chords.here_words(self.win.song, self.here()), log=False)

    def open_window(self):
        win = self.win
        dialog = ChordsWindow(self)
        self.window = dialog
        first = dialog.list.get_selected_row()
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        song = win.song
        n = len(chords.of(song))
        if n:
            win.say(f"Chord track: {n} chord{'s' if n != 1 else ''}, {chords.summary(song)}. "
                    "Enter goes to one; A adds, F2 changes, G guesses. F1 says the keys.", log=False)
        else:
            win.say("Chord track: no chords yet. A adds chords at the playhead, typed or picked from the key; "
                    "G guesses them from the parts. F1 says the keys.", log=False)
        try:
            answer = ui_plugins.run(win, dialog)
        finally:
            self.window = None
        if answer == Gtk.ResponseType.OK and dialog.go_to is not None:
            c = dialog.go_to
            win.move_playhead(c["beat"], musical.text(chords.line(song, c)))

    def add_chords(self, parent=None):
        """Chords typed or picked, put at the playhead. Returns the beat
        they start at, or None."""
        win = self.win
        song = win.song
        beat = self.here()
        where = chords.place(song, beat, False)
        got = ChordQuestion(win, parent or win, f"Chords at {where}",
                            f"_Chords at {where}: one, or several (one a bar, or bars split by commas):").ask()
        if got is None:
            win.say("No chords were put in.", log=False)
            return None
        words = chords.put(song, beat, got)
        win.changed(words)
        if not self.told_follow and not any(chords.follows(t) for t in song.tracks):
            self.told_follow = True
            win.say("Shift+F on a track makes its loops and parts follow these chords.", log=False)
        return beat

    def guess(self):
        win = self.win
        song = win.song
        if win.loop_range:
            a, b = win.loop_range
        else:
            a, b = 0.0, song.meter.ceil_bar(song.end())
        if b <= a + chords.EPS:
            win.say("The song is empty: there are no parts to guess chords from.")
            return
        win.changed(chords.guess_into(song, a, b))

    def toggle_follow(self):
        win = self.win
        track = win.current_track()
        if track is None:
            win.say("The song is empty. Copy a loop and paste it first.")
            return
        win.changed(chords.toggle_follow(win.song, track))

    def toggle_heard(self):
        self.set_heard(not self.win.song.chords_heard)

    def set_heard(self, on, from_window=False):
        win = self.win
        song = win.song
        if bool(on) == bool(song.chords_heard):
            return
        song.chords_heard = bool(on)
        song.changed = True
        win.sync()
        if on and not chords.of(song):
            words = "Hear the chords is on, but there are no chords yet."
        elif on:
            sound = dict(chords.SOUNDS).get(song.chords_sound or chords.SOUNDS[0][0])
            words = f"Hear the chords: on, played by {sound} while the song plays. Not in an export."
        else:
            words = "Hear the chords: off. The chord track plays nothing."
        win.say(words)
        if self.window is not None and not from_window:
            if self.window.hear_button.get_active() != bool(song.chords_heard):
                self.window.hear_button.set_active(bool(song.chords_heard))

    def set_sound(self, sound_id):
        win = self.win
        win.song.chords_sound = None if sound_id == chords.SOUNDS[0][0] else sound_id
        win.song.changed = True
        win.sync()
        win.say(f"The chords are heard on {dict(chords.SOUNDS)[sound_id]}.")

    def make_track(self):
        win = self.win
        song = win.song
        a, b = win.loop_range if win.loop_range else (0.0, None)
        index, words = chords.make_track(song, a, b)
        if index is not None:
            win.track_index = index
        win.changed(words)

    def clear(self):
        win = self.win
        song = win.song
        if not chords.of(song):
            win.say("There are no chords to take away.")
            return
        if win.loop_range:
            a, b = win.loop_range
            win.changed(chords.clear(song, a, b))
        else:
            win.changed(chords.clear(song))

    # ----- menus -----
    def fill_song_menu(self, menu):
        """The Song menu's lines for the chord track."""
        def item(label, action):
            mi = Gtk.MenuItem(label=musical.text(label))
            mi.connect("activate", lambda _m: action())
            menu.append(mi)
        n = len(chords.of(self.win.song))
        item(f"Chord track, {n} chord{'s' if n != 1 else ''}... (Control+Shift+C)" if n
             else "Chord track, no chords yet... (Control+Shift+C)", self.open_window)
        item("The chord here (Shift+C)", self.say_here)
        menu.append(Gtk.SeparatorMenuItem())

    def add_to_track_menu(self, item, notes):
        """A track's menu: follow the chord track (ui_plugins.track_menu)."""
        track = self.win.current_track()
        on = track is not None and chords.follows(track)
        item("Play as written, not following the chords (Shift+F)" if on else "Follow the chord track (Shift+F)",
             self.toggle_follow, notes)
