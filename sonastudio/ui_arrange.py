"""Sona Studio's window side of pan, bars and sections.

    pan.py       a track's place between left and right
    bars.py      insert, delete, copy and paste bars of the whole song;
                 names for the sections of a song

The window (sona-studio) makes one ArrangeUI and calls it from a few
places: its keys first (track_key in Song, window_key anywhere), when the
playhead moves, while the song plays, and after undo and redo. What is
done and what is said is worked out in pan.py and bars.py, which have no
window, so the tests can try them; this file is only keys, questions, the
Song menu and the list of sections.

Keys (all of them are in the menu bar too, and the pan keys in the
track's menu):

  In Song
    Alt+Left, Alt+Right     this track a step to the left, to the right
    Alt+Shift+Left/Right    a finer step
    Alt+Down                this track back in the centre
    H, Shift+H              the next section, the one before

  Anywhere
    Control+T               paste the copied loop on a new track
    Control+I, Control+D    insert bars, delete bars, at the playhead
    Control+B               copy bars of the whole song
    Control+Shift+B         paste the copied bars at the playhead
    Control+H               name the section that starts at this bar
    Control+Shift+H         the list of sections
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import bars, meter, pan, ui_plugins, ui_preview  # noqa: E402
from . import words as musical  # noqa: E402

SECTIONS_KEYS = """Sections: the named parts of the song, in order.
Up, Down      choose a section
Enter         go to its first bar, and close
F2            give it another name
Delete        take its name away (the bars stay as they are)
Escape        close"""


def ask_name(parent, title, question, value=""):
    """A line of text. None for Cancel or Escape; "" when OK is pressed
    with nothing typed."""
    title, question = musical.text(title), musical.text(question)    # musicians' words, when on
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_spacing(6)
    box.set_border_width(8)
    label = Gtk.Label(label=question, xalign=0)
    label.set_line_wrap(True)
    entry = Gtk.Entry(text=value, activates_default=True)
    entry.get_accessible().set_name(question)
    label.set_mnemonic_widget(entry)
    box.pack_start(label, False, False, 0)
    box.pack_start(entry, False, False, 0)
    dialog.show_all()
    entry.grab_focus()
    answer = dialog.run()
    text = entry.get_text().strip()
    dialog.destroy()
    return text if answer == Gtk.ResponseType.OK else None


class SectionsDialog(ui_plugins.Window):
    """The sections of the song as a list: Enter goes to one."""
    KEYS = SECTIONS_KEYS

    def __init__(self, win):
        super().__init__(win, "Sections", 480, 360)
        self.go_to = None
        self.list = self.make_list("Sections", activated=lambda _r: self.go())
        self.box.pack_start(self.titled("_Sections", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.go_button = self.button("_Go there", self.go)
        self.name_button = self.button("_Rename", self.rename)
        self.remove_button = self.button("_Take the name away", self.remove)
        self.close_button = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.go_button, self.name_button, self.remove_button, self.close_button]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.show_sections(bars.section_at(win.song, win.playhead))

    def show_sections(self, at=None):
        song = self.win.song
        rows = [(s["beat"], bars.section_words(song, s)) for s in song.sections]
        if not rows:
            rows = [(None, "No sections are named.")]
        had_focus = self.inside(self.list)
        self.fill(self.list, rows)
        index = next((i for i, (beat, _t) in enumerate(rows) if at is not None and beat == at["beat"]), 0)
        self.select(self.list, index, focus=had_focus)
        for b in (self.go_button, self.name_button, self.remove_button):
            b.set_sensitive(bool(song.sections))

    def current(self):
        row = self.list.get_selected_row()
        beat = row.item if row is not None else None
        return next((s for s in self.win.song.sections if s["beat"] == beat), None)

    def go(self):
        section = self.current()
        if section is None:
            self.say("There is no section here.")
            return
        self.go_to = section["beat"]
        self.response(Gtk.ResponseType.OK)

    def rename(self):
        section = self.current()
        if section is None:
            self.say("There is no section here.")
            return
        bar = bars.bar_number(section["beat"])
        name = ask_name(self, "Rename the section", f"Name of the section that starts at bar {bar}:", section["name"])
        if not name:
            return
        self.win.changed(bars.name_section(self.win.song, section["beat"], name))
        self.show_sections(section)

    def remove(self):
        section = self.current()
        if section is None:
            self.say("There is no section here.")
            return
        song = self.win.song
        i = song.sections.index(section)
        self.win.changed(bars.name_section(song, section["beat"], ""))
        left = song.sections
        self.show_sections(left[min(i, len(left) - 1)] if left else None)

    def on_key(self, key, ctrl, shift, alt, typing):
        if ctrl or alt or not self.inside(self.list):
            return False
        actions = {"Return": self.go, "KP_Enter": self.go, "F2": self.rename,
                   "Delete": self.remove, "KP_Delete": self.remove}
        if key in actions:
            actions[key]()
            return True
        return False


class ArrangeUI:
    def __init__(self, win):
        self.win = win
        self.clip = None            # the bars that were copied (bars.copy_bars)
        self.heard = None           # where the section last said while playing starts
        self.copied_once = False    # the key to paste bars was said
        self.other_once = False     # "played by this track's sound" was explained

    # ----- keys -----
    def track_key(self, key, ctrl, shift, alt):
        """A key in Song, before the window's own. True if it was dealt
        with here."""
        win = self.win
        if alt and not ctrl:
            left, right = key in ("Left", "KP_Left"), key in ("Right", "KP_Right")
            if not (left or right or (key in ("Down", "KP_Down") and not shift)):
                return False
            if win.midi.recording:
                win.say("Recording. Space stops it.", log=False)
            elif left or right:
                self.pan_step(-1 if left else 1, fine=shift)
            else:
                self.pan_centre()
            return True
        if not ctrl and not alt and key in ("h", "H"):
            self.jump(-1 if shift else 1)
            return True
        return False

    def window_key(self, key, lower, ctrl, shift, alt, typing):
        """A key anywhere in the window. True if it was dealt with here."""
        if alt:
            return False
        if not ctrl or typing:
            return False
        actions = {
            ("i", False): self.insert_bars, ("d", False): self.delete_bars,
            ("b", False): self.copy_bars, ("b", True): self.paste_bars,
            ("h", False): self.name_section, ("h", True): self.open_sections,
            ("t", False): self.paste_on_new_track, ("t", True): self.time_signature,
        }
        action = actions.get((lower, shift))
        if action is None:
            return False
        action()
        return True

    # ----- pan -----
    def pan_step(self, direction, fine=False):
        win = self.win
        if not win.song.tracks:
            win.say("The song is empty.")
            return
        win.volume_changed()        # one side gets louder: "too loud" is listened for anew
        if win.mix.record_pan(direction, fine):
            return                  # written as automation (ui_mix.py)
        from . import verbosity
        name = win.song.tracks[win.track_index]["name"] if 0 <= win.track_index < len(win.song.tracks) else ""
        win.changed(verbosity.track_change(pan.step(win.song, win.track_index, direction, fine), name))

    def pan_centre(self):
        win = self.win
        if not win.song.tracks:
            win.say("The song is empty.")
            return
        win.volume_changed()
        if win.mix.record_pan(0, centre=True):
            return
        win.changed(pan.centre(win.song, win.track_index))

    # ----- pasting a loop -----
    def paste_on_new_track(self):
        self.win.paste(new_track=True)

    def pasted(self, words):
        """After a loop was pasted: the first time one lands on a track
        with another sound, how to give it a track of its own is said."""
        if "played by this track's sound" in words and not self.other_once:
            self.other_once = True
            words += " To give it a track and a sound of its own instead, undo and press Control+T."
        return words

    # ----- bars -----
    def at(self):
        """(the first beat of the playhead's bar, that bar's number)."""
        beat = bars.bar_start(self.win.playhead)
        return beat, bars.bar_number(beat)

    def how_many(self, title, verb, beat, bar):
        """Asks for a number of bars. It starts at the length of the
        section that begins at this bar, or of the bars marked with [ and
        ] when they begin here; else 8."""
        win = self.win
        song = win.song
        default, hint = bars.DEFAULT_BARS, ""
        section = next((s for s in song.sections if abs(s["beat"] - beat) < bars.EPS), None)
        if section is not None:
            n = song.meter.bar_count(beat, song.meter.ceil_bar(bars.section_end(song, section)))
            if n >= 1:
                default, hint = n, f" {section['name']} is {bars.bars_of(n)}."
        elif win.loop_range and abs(win.loop_range[0] - beat) < bars.EPS:
            n = song.meter.bar_count(*win.loop_range)
            if n >= 1:
                default, hint = n, f" {bars.bars_of(n).capitalize()} are marked." if n != 1 else " 1 bar is marked."
        return win.ask_number(title, f"{verb} how many bars, from bar {bar}?{hint}", min(default, bars.MOST_BARS),
                              1, bars.MOST_BARS)

    def follow(self):
        """After bars were inserted or deleted (or that was undone): the
        bars marked with [ and ] move with them. Returns words to add."""
        win = self.win
        moved, win.song.moved = win.song.moved, None
        if not moved or not win.loop_range:
            return ""
        new = bars.moved_range(moved, *win.loop_range)
        win.loop_range = new
        if new is None:
            return " The bars marked for the loop were among them, so the marks are forgotten."
        return ""

    def did(self, words, beat=None):
        """After the bars of the song changed: the marks, the playhead,
        the list, the engine, and the words."""
        win = self.win
        words += self.follow()
        if beat is not None:
            win.playhead = float(beat)
        win.volume_changed()
        win.changed(words)
        if win.playing:
            win.play()

    def insert_bars(self):
        win = self.win
        beat, bar = self.at()
        if beat >= bars.last_place(win.song) - bars.EPS:
            win.say(bars.insert(win.song, beat, 1))      # (nothing is there to move: it says so)
            return
        n = win.ask_number("Insert bars", f"Insert how many empty bars at bar {bar}?", bars.DEFAULT_BARS,
                           1, bars.MOST_BARS)
        if n:
            self.did(bars.insert(win.song, beat, n), beat)

    def delete_bars(self):
        win = self.win
        beat, bar = self.at()
        if beat >= bars.last_place(win.song) - bars.EPS:
            win.say(bars.delete(win.song, beat, 1))
            return
        n = self.how_many("Delete bars", "Delete", beat, bar)
        if n:
            self.did(bars.delete(win.song, beat, n), beat)

    def copy_bars(self):
        win = self.win
        beat, bar = self.at()
        if not win.song.end():
            win.say("The song is empty, so there are no bars to copy.")
            return
        n = self.how_many("Copy bars", "Copy", beat, bar)
        if not n:
            return
        clip, words = bars.copy_bars(win.song, beat, n)
        if clip is not None:
            self.clip = clip
            if not self.copied_once:
                self.copied_once = True
                words += " Control+Shift+B pastes them at the playhead, and makes room for them there."
        win.say(words)

    def paste_bars(self):
        win = self.win
        if self.clip is None:
            win.say("No bars are copied yet. Control+B copies bars of the whole song.")
            return
        beat, _bar = self.at()
        words = bars.paste_bars(win.song, self.clip, beat)
        if words.startswith("Pasted "):
            self.did(words, beat)
        else:
            win.say(words)

    # ----- sections -----
    def name_section(self):
        win = self.win
        beat, bar = self.at()
        had = next((s for s in win.song.sections if abs(s["beat"] - beat) < bars.EPS), None)
        question = (f"Name of the section that starts at bar {bar}, for example {musical.section_examples()}"
                    + (" (nothing takes the name away):" if had else ":"))
        name = ask_name(win, "Name a section", question, had["name"] if had else "")
        if name is None or (not name and had is None):
            return
        win.changed(bars.name_section(win.song, beat, name))

    def jump(self, direction):
        win = self.win
        beat, words = bars.next_section(win.song, win.playhead, direction)
        if beat is None:
            win.say(words, log=False)
            return
        track = win.current_track()
        item = win.song.item_at(track, beat) if track else None
        if item:
            words += f", {item['loop']['name']}"
        win.move_playhead(beat, words)

    def open_sections(self):
        win = self.win
        if not win.song.sections:
            win.say("No sections are named yet. Control+H names the bar at the playhead.")
            return
        dialog = SectionsDialog(win)
        first = dialog.list.get_selected_row()
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        n = len(win.song.sections)
        win.say(f"Sections: {n}. Enter goes to one.", log=False)
        answer = ui_plugins.run(win, dialog)
        if answer == Gtk.ResponseType.OK and dialog.go_to is not None:
            self.heard = None
            section = bars.section_at(win.song, dialog.go_to)
            win.move_playhead(dialog.go_to, f"{section['name']}, bar {bars.bar_number(dialog.go_to)}"
                              if section else None)

    def entering(self, old, new):
        """Added to what is said when the playhead moves: ", Chorus" when
        it comes into another section."""
        name = bars.entered(self.win.song, old, new)
        return f", {name}" if name else ""

    def where_words(self, beat):
        """For the status line and T: the section a place is in."""
        section = bars.section_at(self.win.song, beat)
        return f"In {section['name']}. " if section else ""

    def play_started(self, beat):
        """The section the song is played from is not said: the person
        is there."""
        section = bars.section_at(self.win.song, beat)
        self.heard = section["beat"] if section else None

    def playing(self, beat):
        """While the song plays: a section is said as it begins."""
        win = self.win
        section = bars.section_at(win.song, beat)
        now = section["beat"] if section else None
        if now != self.heard:
            self.heard = now
            if section is not None:
                win.say(section["name"], log=False)

    def after_undo(self):
        """Undo or redo may have moved bars: the marks follow."""
        note = self.follow()
        if note:
            self.win.say(note.strip())

    def song_changed(self):
        """Another song was opened or started."""
        self.heard = None

    # ----- menus -----
    def fill_menu(self, menu):
        """The actions for the whole song, as lines of a menu. Every line
        can always be chosen (a line that can't is passed over by the
        arrow keys, and nobody would know it is there): what can't be
        done yet says why."""
        win = self.win

        def item(label, action):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _m: action())
            menu.append(mi)

        item("Insert bars... (Control+I)", self.insert_bars)
        item("Delete bars... (Control+D)", self.delete_bars)
        item("Copy bars... (Control+B)", self.copy_bars)
        item("Paste bars (Control+Shift+B)" if self.clip is None
             else f"Paste bars: {bars.clip_words(self.clip)} (Control+Shift+B)", self.paste_bars)
        menu.append(Gtk.SeparatorMenuItem())
        item("Name the section that starts here... (Control+H)", self.name_section)
        item("Next section (H)", lambda: self.jump(1))
        item("Previous section (Shift+H)", lambda: self.jump(-1))
        item("Sections... (Control+Shift+H)", self.open_sections)
        menu.append(Gtk.SeparatorMenuItem())
        item("Go to a bar... (Control+G)", win.go_to_bar)
        here = win.song.meter.bar_of(win.playhead)
        item(f"Time signature from bar {here}, now {meter.name(win.song.meter.sig_at_bar(here))}... "
             f"(Control+Shift+T)", self.time_signature)
        item(f"Grouped time signature from bar {here}...", self.grouped_time_signature)
        menu.append(Gtk.SeparatorMenuItem())
        win.time.fill_song_menu(menu)      # tempo changes and markers (ui_time.py)
        win.chords.fill_song_menu(menu)    # the chord track (ui_chords.py)
        win.nudge.fill_song_menu(menu)     # the nudge amount, positions in ticks (ui_nudge.py)
        win.edit.fill_song_menu(menu)      # how loud, exports, templates (ui_edit.py)
        win.mix.fill_song_menu(menu)       # automation, buses, export choices, autosave (ui_mix.py)
        ui_preview.fill_song_menu(win, menu)   # previews with the song (ui_preview.py)

    # ----- time signatures -----
    def time_signature(self, bar=None):
        """Control+Shift+T: the time signature from the playhead's bar on
        (from bar 1 for the whole song), typed like 3/4, 6/8, 2+2+3/8 or 4/3."""
        win = self.win
        song = win.song
        bar = bar or song.meter.bar_of(win.playhead)
        now = song.meter.sig_at_bar(bar)
        text = win.ask_text("Time signature",
                            f"Time signature from bar {bar}, now {musical.time_signature(now)}. "
                            f"Type it like 3/4, 6/8, 2+2+3/8 or 4/3:", meter.written(now))
        if text is None:
            win.say("The time signature is as it was.")
            return
        sig, why = meter.parse_why(text)
        if sig is None:
            win.say(f"{text} is not a time signature Sona Studio can count. {why}")
            return
        self.set_meter(bar, sig)

    def grouped_time_signature(self, bar=None):
        """Pick one of the common grouped (additive) time signatures like
        2+2+3/8 or 3+2/4, or type another grouped time."""
        win = self.win
        song = win.song
        bar = bar or song.meter.bar_of(win.playhead)
        choices = meter.grouped_choices()
        dialog = Gtk.Dialog(title=win.words("Grouped time signature"), transient_for=win, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Choose", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.set_default_size(560, 420)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        intro = Gtk.Label(
            label=win.words(f"Grouped time signature from bar {bar}. "
                            "Arrow keys move, Enter chooses, Escape cancels."),
            xalign=0,
        )
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.get_accessible().set_name("Grouped time signatures")
        picked = {"sig": None, "other": False}
        for sig, written, where in choices:
            row = Gtk.ListBoxRow()
            text = f"{written}, {meter.name(sig)}: {where}"
            lbl = Gtk.Label(label=text, xalign=0)
            lbl.set_line_wrap(True)
            row.add(lbl)
            row.get_accessible().set_name(text)
            row.sig = sig
            row.other = False
            lb.add(row)
        other_row = Gtk.ListBoxRow()
        other_text = "Type another grouped time signature..."
        other_row.add(Gtk.Label(label=other_text, xalign=0))
        other_row.get_accessible().set_name(other_text)
        other_row.sig = None
        other_row.other = True
        lb.add(other_row)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(lb)
        box.pack_start(scroll, True, True, 0)

        def on_select(_lb, r):
            if r is not None:
                picked["sig"] = r.sig
                picked["other"] = r.other

        def accept(*_a):
            on_select(lb, lb.get_selected_row())
            dialog.response(Gtk.ResponseType.OK)

        lb.connect("row-selected", on_select)
        lb.connect("row-activated", accept)
        first = lb.get_row_at_index(0)
        if first is not None:
            lb.select_row(first)
            GLib.idle_add(lambda: first.grab_focus() and False)
        dialog.show_all()
        answer = ui_plugins.run(win, dialog)
        if answer != Gtk.ResponseType.OK:
            win.say("The time signature is as it was.")
            return
        if picked["other"]:
            self.time_signature(bar=bar)
            return
        if picked["sig"] is not None:
            self.set_meter(bar, picked["sig"])

    def set_meter(self, bar, sig):
        """The time signature from a bar on, with the words to say: what it
        is now, and how it is counted when that is not plain."""
        win = self.win
        song = win.song
        before = len(song.undo_stack)
        words = song.set_meter(bar, sig)
        if len(song.undo_stack) != before:
            if win.loop_range:
                # The marked bars stay on bar lines.
                a = song.meter.bar_start_of(win.loop_range[0])
                b = max(song.meter.ceil_bar(win.loop_range[1]), song.meter.bars_from(a, 1))
                win.loop_range = (a, b)
            if sig != meter.DEFAULT:
                words += f" {meter.about(sig).capitalize()}."
            if not song.meter.on_bar_line(win.playhead):
                win.playhead = song.meter.bar_start_of(win.playhead)
        win.changed(words)

    def add_to_track_menu(self, menu):
        """The last line of a track's menu: the Song menu, inside it."""
        menu.append(Gtk.SeparatorMenuItem())
        inner = Gtk.Menu()
        self.fill_menu(inner)
        top = Gtk.MenuItem(label="The whole song: bars and sections")
        top.set_submenu(inner)
        menu.append(top)


def track_menu_pan(win, item, has):
    """The pan lines of a track's menu (ui_plugins.track_menu)."""
    track = win.current_track()
    where = pan.words(pan.of(track)) if has else "centre"
    item(f"To the left (Alt+Left), now {where}", lambda: win.arrange.pan_step(-1), has and pan.of(track) > -100)
    item("To the right (Alt+Right)", lambda: win.arrange.pan_step(1), has and pan.of(track) < 100)
    item("Back to the centre (Alt+Down)", win.arrange.pan_centre, has and pan.of(track) != 0)

