"""Sona Studio's window side of time: tempo changes, markers, quantize and
humanize.

    tempo.py     the tempo map: changes at once and gradual ones
    markers.py   named places at any bar and beat
    grid.py      quantize (grid, strength, swing) and humanize

What is done and what is said is worked out there, with no window, so
the tests can try it; this file is only keys, questions and lists. The
window (sona-studio) makes one TimeUI and calls it from its keys, when
the playhead moves and while the song plays.

Keys (all in the Song menu, F10; quantize and humanize in a track's menu):

  Anywhere
    Shift+T                 a tempo change at the playhead: the tempo, at
                            once or gradually over some bars (on one,
                            change it or take it away)
    Control+Shift+P         the tempo changes, as a list
    Control+J               a marker at the playhead (while playing: where
                            the song is)
    Control+Shift+J         the markers, as a list
    Control+1 to Control+9  go to marker 1 to 9

  In Song
    J, Shift+J              the next marker, the one before
    Q                       quantize the part at the playhead (as chosen
                            for the song; at first sixteenth notes)
    Shift+Q                 choose the grid, strength and swing, and
                            quantize
    U                       humanize the part at the playhead
    Shift+U                 choose how much, and humanize
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import grid, markers, tempo, ui_plugins  # noqa: E402
from . import words as musical  # noqa: E402

TEMPOS_KEYS = """Tempo changes: the song's tempo from bar 1, and each change, in order.
Up, Down      choose one
Enter         change it
Delete        take it away (the first, the song's own tempo, stays)
Alt+G         go there
Alt+A         a new change at the playhead
Escape        close"""

MARKERS_KEYS = """Markers: named places in the song, in order, numbered from 1.
Up, Down      choose a marker
Enter         go to it, and close
F2            give it another name
Delete        take it away
Escape        close"""


def place(song, beat, capital=False):
    from .song import place_words
    return place_words(beat, capital, song.meter)


def labelled_combo(grid_box, row, label, name, choices, active):
    """A drop-down with its label: choices [(value, words)]. Returns it;
    combo.values holds the values."""
    lab = Gtk.Label(label=label, use_underline=True, xalign=0)
    combo = Gtk.ComboBoxText()
    combo.values = [v for v, _w in choices]
    for _v, words in choices:
        combo.append_text(words)
    combo.set_active(max(0, combo.values.index(active)) if active in combo.values else 0)
    combo.get_accessible().set_name(name)
    lab.set_mnemonic_widget(combo)

    def name_button(*_a):
        found = []

        def look(w):
            if isinstance(w, Gtk.ToggleButton):
                found.append(w)
            elif isinstance(w, Gtk.Container):
                w.forall(look)
        combo.forall(look)
        for b in found:
            b.get_accessible().set_name(f"{name}: {combo.get_active_text()}")
    combo.connect("realize", name_button)
    combo.connect("changed", name_button)
    grid_box.attach(lab, 0, row, 1, 1)
    grid_box.attach(combo, 1, row, 1, 1)
    return combo


def value_of(combo):
    i = combo.get_active()
    return combo.values[i] if i >= 0 else combo.values[0]


class TempoDialog(Gtk.Dialog):
    """Shift+T: a tempo change at a place. The answer: ("set", bpm,
    ramp beats), ("remove",) or None."""

    def __init__(self, win, beat, parent=None, first_tempo=False):
        song = win.song
        here = place(song, beat)
        super().__init__(title=musical.text(f"Tempo change at {here}"), transient_for=parent or win, modal=True)
        self.win, self.beat = win, beat
        # (A gradual change may start at bar 1; the first line of the list
        # of tempo changes is the song's own tempo all the same.)
        had = None if first_tempo else song.tempos.change_at(beat)
        self.had = had
        first = beat <= 1e-4
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        if had is not None:
            self.add_button("_Take this change away", 2)
        self.add_button("OK", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        before = song.tempos.bpm_before(beat)
        if had is not None:
            intro = f"{tempo.change_words(song, had)}. Change it:"
        elif first:
            intro = f"The song's tempo is {musical.tempo(song.tempo)}. From the start:"
        else:
            intro = f"The tempo here is {musical.tempo(song.tempos.bpm_at(beat))}. From {here}:"
        label = Gtk.Label(label=musical.text(intro), xalign=0)
        label.set_line_wrap(True)
        box.pack_start(label, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        tlab = Gtk.Label(label="_Tempo, beats a minute:", use_underline=True, xalign=0)
        self.spin = make_tempo_spin()
        self.spin.set_value(float(had["bpm"]) if had else song.tempos.bpm_at(beat))
        self.spin.set_activates_default(True)
        self.spin.get_accessible().set_name(musical.text("Tempo, beats a minute, 20 to 400"))
        tlab.set_mnemonic_widget(self.spin)
        g.attach(tlab, 0, 0, 1, 1)
        g.attach(self.spin, 1, 0, 1, 1)
        gradual = bool(had and had.get("ramp"))
        self.how = labelled_combo(g, 1, "_How:", "How", [
            ("once", "At once"),
            ("ramp", f"Gradually, from {tempo.number(before)} beats a minute, over some bars")], "ramp" if gradual else "once")
        blab = Gtk.Label(label=musical.text("_Over how many bars:"), use_underline=True, xalign=0)
        self.bars = Gtk.SpinButton.new_with_range(1, 64, 1)
        self.bars.set_activates_default(True)
        m = song.meter
        bar = m.bar_of(beat)
        if gradual:
            n = max(1, m.bar_count(m.bar_start(bar), m.ceil_bar(beat + float(had["ramp"]))))
        else:
            n = 4
        self.bars.set_value(n)
        self.bars.get_accessible().set_name(musical.text("Over how many bars"))
        blab.set_mnemonic_widget(self.bars)
        g.attach(blab, 0, 2, 1, 1)
        g.attach(self.bars, 1, 2, 1, 1)
        self.how.connect("changed", lambda *_a: self.bars.set_sensitive(value_of(self.how) == "ramp"))
        self.bars.set_sensitive(gradual)
        self.show_all()
        self.spin.grab_focus()

    def ask(self):
        answer = self.run()
        self.spin.update()
        self.bars.update()
        bpm = self.spin.get_value()
        how = value_of(self.how)
        n = self.bars.get_value_as_int()
        self.destroy()
        if answer == 2:
            return ("remove",)
        if answer != Gtk.ResponseType.OK:
            return None
        ramp = 0.0
        if how == "ramp":
            m = self.win.song.meter
            bar = m.bar_of(self.beat)
            ramp = m.bar_start(bar + n) - m.bar_start(bar)
        return ("set", bpm, ramp)


def make_tempo_spin():
    """A box for a tempo: 20 to 400, decimals allowed (92.5), shown without
    ".00" when whole, so the screen reader says "110"."""
    spin = Gtk.SpinButton.new_with_range(tempo.LOWEST, tempo.HIGHEST, 1)
    spin.set_digits(2)

    def output(s):
        s.set_text(tempo.number(s.get_value()))
        return True
    spin.connect("output", output)
    return spin


class TemposWindow(ui_plugins.Window):
    """The song's tempo and its changes, as a list."""
    KEYS = TEMPOS_KEYS

    def __init__(self, ui):
        super().__init__(ui.win, "Tempo changes", 560, 380)
        self.ui = ui
        self.go_to = None
        self.list = self.make_list("Tempo changes", activated=lambda _r: self.edit())
        self.box.pack_start(self.titled("_Tempo changes", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.edit_button = self.button("_Change", self.edit)
        self.remove_button = self.button("_Delete", self.remove)
        self.go_button = self.button("_Go there", self.go)
        self.add_button_ = self.button("_Add a change at the playhead", self.add)
        self.close_button = self.button("C_lose", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.edit_button, self.remove_button, self.go_button, self.add_button_,
                      self.close_button]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        win = ui.win
        here = win.song.tempos.index_before(ui.here())
        self.show_rows(here + 1)

    def rows(self):
        song = self.win.song
        first = f"{place(song, 0, True)}: the song's tempo, {musical.tempo(song.tempo)}"
        if song.tempos.changes and song.tempos.changes[0]["beat"] < 1e-4:
            first = f"{place(song, 0, True)}: the song starts at {musical.tempo(song.tempo)}"
        rows = [(None, musical.text(first))]
        for c in song.tempos.changes:
            rows.append((c["beat"], musical.text(tempo.change_words(song, c))))
        return rows

    def show_rows(self, index=0):
        had_focus = self.inside(self.list)
        rows = self.rows()
        self.fill(self.list, rows)
        self.select(self.list, min(index, len(rows) - 1), focus=had_focus)
        self.list.get_accessible().set_name(f"Tempo changes, {len(rows) - 1}")

    def current(self):
        row = self.list.get_selected_row()
        return (row.get_index(), row.item) if row is not None else (0, None)

    def edit(self):
        index, beat = self.current()
        self.ui.tempo_at(beat if beat is not None else 0.0, parent=self, first_tempo=beat is None)
        self.show_rows(self.index_of(beat))

    def index_of(self, beat):
        if beat is None:
            return 0
        for i, c in enumerate(self.win.song.tempos.changes):
            if abs(c["beat"] - beat) < 1e-4:
                return i + 1
        return 0

    def remove(self):
        index, beat = self.current()
        if beat is None:
            self.say("The song's own tempo can't be taken away. Enter changes it.")
            return
        self.win.changed(tempo.remove_change(self.win.song, beat))
        self.show_rows(index)

    def go(self):
        _index, beat = self.current()
        self.go_to = beat if beat is not None else 0.0
        self.response(Gtk.ResponseType.OK)

    def add(self):
        beat = self.ui.here()
        self.ui.tempo_at(beat, parent=self)
        self.show_rows(self.index_of(beat))

    def on_key(self, key, ctrl, shift, alt, typing):
        if ctrl or alt or not self.inside(self.list):
            return False
        actions = {"Return": self.edit, "KP_Enter": self.edit, "Delete": self.remove, "KP_Delete": self.remove}
        if key in actions:
            actions[key]()
            return True
        return False


class MarkersWindow(ui_plugins.Window):
    """The markers of the song as a list: Enter goes to one."""
    KEYS = MARKERS_KEYS

    def __init__(self, ui):
        super().__init__(ui.win, "Markers", 480, 360)
        self.ui = ui
        self.go_to = None
        self.list = self.make_list("Markers", activated=lambda _r: self.go())
        self.box.pack_start(self.titled("_Markers", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.go_button = self.button("_Go there", self.go)
        self.name_button = self.button("_Rename", self.rename)
        self.remove_button = self.button("_Delete", self.remove)
        self.close_button = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.go_button, self.name_button, self.remove_button, self.close_button]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        song = ui.win.song
        here = ui.here()
        at = max([i for i, m in enumerate(song.markers) if m["beat"] <= here + 1e-4], default=0)
        self.show_rows(at)

    def show_rows(self, index=0):
        song = self.win.song
        rows = [(m, musical.text(markers.words(song, m, lambda b, c: place(song, b, c)))) for m in song.markers]
        if not rows:
            rows = [(None, "No markers. Control+J adds one at the playhead.")]
        had_focus = self.inside(self.list)
        self.fill(self.list, rows)
        self.select(self.list, min(index, len(rows) - 1), focus=had_focus)
        for b in (self.go_button, self.name_button, self.remove_button):
            b.set_sensitive(bool(song.markers))

    def current(self):
        row = self.list.get_selected_row()
        return row.item if row is not None and row.item in self.win.song.markers else None

    def go(self):
        marker = self.current()
        if marker is None:
            self.say("There is no marker here.")
            return
        self.go_to = marker
        self.response(Gtk.ResponseType.OK)

    def rename(self):
        marker = self.current()
        if marker is None:
            self.say("There is no marker here.")
            return
        from .ui_arrange import ask_name
        song = self.win.song
        name = ask_name(self, "Rename the marker", f"Name of marker {markers.number_of(song, marker)}, at "
                        f"{place(song, marker['beat'])}:", marker["name"])
        if name is None:
            return
        i = song.markers.index(marker)
        self.win.changed(markers.rename(song, marker, name, lambda b, c: place(song, b, c)))
        self.show_rows(i)

    def remove(self):
        marker = self.current()
        if marker is None:
            self.say("There is no marker here.")
            return
        song = self.win.song
        i = song.markers.index(marker)
        self.win.changed(markers.remove(song, marker, lambda b, c: place(song, b, c)))
        self.show_rows(min(i, len(song.markers) - 1))

    def on_key(self, key, ctrl, shift, alt, typing):
        if ctrl or alt or not self.inside(self.list):
            return False
        actions = {"Return": self.go, "KP_Enter": self.go, "F2": self.rename,
                   "Delete": self.remove, "KP_Delete": self.remove}
        if key in actions:
            actions[key]()
            return True
        return False


class TimeUI:
    def __init__(self, win):
        self.win = win
        self.heard = 0.0            # where the song was at the last look while playing (markers passed)
        self.marker_once = False

    def here(self):
        """The place things happen at: where the song is while it plays,
        else the playhead."""
        win = self.win
        return win.play_beat if win.playing else win.playhead

    def place_fn(self):
        song = self.win.song
        return lambda b, c=True: place(song, b, c)

    # ----- keys -----
    def window_key(self, key, lower, ctrl, shift, alt, typing):
        """A key anywhere in the window (after Play notes and recording had
        theirs). True if dealt with here."""
        win = self.win
        if alt or typing:
            return False
        if ctrl and not shift and len(key) == 1 and key in "123456789":
            self.go_to_number(int(key))
            return True
        if ctrl and lower == "j":
            if shift:
                self.open_markers()
            else:
                self.add_marker()
            return True
        if ctrl and shift and lower == "p":
            self.open_tempos()
            return True
        if ctrl:
            return False
        if shift and lower == "t":
            self.tempo_at(win.playhead if not win.playing else self.here())
            return True
        if not win.focus_in(win.track_list):
            return False
        if lower == "j":
            self.jump(-1 if shift else 1)
            return True
        if lower == "q" and shift:
            self.quantize_dialog()
            return True
        if lower == "u":
            if shift:
                self.humanize_dialog()
            else:
                self.humanize()
            return True
        return False

    # ----- tempo -----
    def tempo_at(self, beat, parent=None, first_tempo=False):
        """Shift+T: asks for a tempo change at a beat."""
        win = self.win
        song = win.song
        beat = max(0.0, float(beat))
        answer = TempoDialog(win, beat, parent, first_tempo).ask()
        if answer is None:
            win.say("The tempo is as it was.", log=False)
            return
        if answer[0] == "remove":
            win.changed(tempo.remove_change(song, beat))
        elif first_tempo and answer[2] <= 0 and song.tempos.change_at(0):
            # Only the tempo the song starts at; its gradual change from
            # there stays.
            before = song.tempo
            bpm = song.set_tempo(answer[1])
            win.changed(f"The song starts at {tempo.number(bpm)} beats a minute." if bpm != before
                        else f"The song starts at {tempo.number(bpm)} beats a minute already.")
        else:
            win.changed(tempo.put_change(song, beat, answer[1], answer[2]))
        win.refresh_controls()
        win.update_status()

    def open_tempos(self):
        win = self.win
        dialog = TemposWindow(self)
        first = dialog.list.get_selected_row()
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        n = len(win.song.tempos.changes)
        win.say(f"Tempo changes: {n}. Enter changes one, Delete takes it away." if n
                else "No tempo changes yet: the song is at one tempo. Enter changes it; Shift+T in the song adds a "
                     "change at the playhead.", log=False)
        answer = ui_plugins.run(win, dialog)
        if answer == Gtk.ResponseType.OK and dialog.go_to is not None:
            beat = dialog.go_to
            c = win.song.tempos.change_at(beat)
            win.move_playhead(beat, musical.text(tempo.change_words(win.song, c)) if c else None)

    def step(self, step):
        """Minus and Plus: the tempo where the playhead is 5 slower or
        faster: the song's own (from bar 1), or the change it is in."""
        win = self.win
        song = win.song
        i = song.tempos.index_before(self.here())
        if i < 0:
            bpm = song.set_tempo(song.tempo + step)
            win.refresh_controls()
            win.update_status()
            win.sync()
            win.say(f"{musical.tempo(bpm)}.")
            return
        c = song.tempos.changes[i]
        words = tempo.put_change(song, c["beat"], c["bpm"] + step, c.get("ramp") or 0)
        win.changed(words)

    # ----- markers -----
    def add_marker(self):
        win = self.win
        beat = self.here()
        if win.playing:
            # Where the song is, to the nearest sixteenth of a beat's count.
            beat = round(beat * 16) / 16
        marker, words = markers.add(win.song, beat, self.place_fn())
        if marker is not None and not self.marker_once:
            self.marker_once = True
            words += " J goes to the next marker; Control+Shift+J lists them, and F2 there names one."
        if marker is not None:
            win.changed(words)
        else:
            win.say(words)

    def jump(self, direction):
        win = self.win
        song = win.song
        if not song.markers:
            win.say("No markers yet. Control+J adds one at the playhead.", log=False)
            return
        marker = markers.next_one(song, win.playhead, direction)
        if marker is None:
            win.say("No more markers after this." if direction > 0 else "No markers before this.", log=False)
            return
        self.go_to(marker)

    def go_to(self, marker):
        win = self.win
        song = win.song
        win.move_playhead(marker["beat"], musical.text(markers.words(song, marker, self.place_fn())))

    def go_to_number(self, n):
        win = self.win
        marker = markers.by_number(win.song, n)
        if marker is None:
            k = len(win.song.markers)
            win.say(f"There is no marker {n}: the song has {k} marker{'s' if k != 1 else ''}." if k
                    else "No markers yet. Control+J adds one at the playhead.", log=False)
            return
        self.go_to(marker)

    def open_markers(self):
        win = self.win
        if not win.song.markers:
            win.say("No markers yet. Control+J adds one at the playhead.")
            return
        dialog = MarkersWindow(self)
        first = dialog.list.get_selected_row()
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        n = len(win.song.markers)
        win.say(f"Markers: {n}. Enter goes to one.", log=False)
        answer = ui_plugins.run(win, dialog)
        if answer == Gtk.ResponseType.OK and dialog.go_to is not None:
            self.go_to(dialog.go_to)

    def entering(self, beat):
        """Added to what is said when the playhead lands on a marker."""
        m = markers.at(self.win.song, beat)
        return f", marker {m['name']}" if m else ""

    def play_started(self, beat):
        self.heard = beat

    def playing(self, beat):
        """While the song plays: each marker is said as it is passed."""
        win = self.win
        passed = markers.passed(win.song, self.heard, beat)
        if beat < self.heard:
            passed = []             # (went round the loop)
        self.heard = beat
        if passed:
            win.say(", ".join(m["name"] for m in passed[-2:]), log=False)

    # ----- quantize and humanize -----
    def quantize(self):
        win = self.win
        win.changed(grid.quantize(win.song, win.track_index, win.playhead))

    def quantize_dialog(self):
        win = self.win
        s = grid.settings(win.song)
        dialog = Gtk.Dialog(title="Quantize", transient_for=win, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Quantize", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        intro = Gtk.Label(label=musical.text("Quantize the part at the playhead. The choices are kept with the "
                                             "song, for Q."), xalign=0)
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        grids = labelled_combo(g, 0, "_Grid:", "Grid", [(n, w.capitalize()) for n, w, _b in grid.GRIDS], s["grid"])
        strength = labelled_combo(g, 1, "_Strength:", "Strength",
                                  [(v, f"{v} percent" + (", all the way onto the grid" if v == 100 else ""))
                                   for v in grid.STRENGTHS], s["strength"])
        swing_words = {0: ", straight", 33: ", a triplet shuffle", 50: ", a dotted feel", 66: ", a hard shuffle"}
        swing = labelled_combo(g, 2, "S_wing:", "Swing",
                               [(v, f"{v} percent{swing_words.get(v, '')}") for v in grid.SWINGS], s["swing"])
        dialog.show_all()
        grids.grab_focus()
        answer = dialog.run()
        chosen = dict(s, grid=value_of(grids), strength=value_of(strength), swing=value_of(swing))
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            win.say("Nothing was quantized.", log=False)
            return
        grid.choose(win.song, chosen)
        words = grid.quantize(win.song, win.track_index, win.playhead, chosen)
        if grid.triplet(chosen["grid"]) and chosen["swing"]:
            words += " Swing is not used with triplets."
        win.changed(words)

    def humanize(self):
        win = self.win
        win.changed(grid.humanize(win.song, win.track_index, win.playhead))

    def humanize_dialog(self):
        win = self.win
        s = grid.settings(win.song)
        dialog = Gtk.Dialog(title="Humanize", transient_for=win, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Humanize", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        intro = Gtk.Label(label=musical.text("Humanize the part at the playhead: each note a little earlier or "
                                             "later, a little softer or harder. The choices are kept with the "
                                             "song, for U."), xalign=0)
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        timing = labelled_combo(g, 0, "_Timing, up to:", "Timing, up to",
                                [(v, f"{v} milliseconds") for v in grid.TIMINGS], s["timing_ms"])
        velocity = labelled_combo(g, 1, "_Velocity, up to:", "Velocity, up to",
                                  [(v, "as it is" if v == 0 else f"{v} up or down") for v in grid.VELOCITIES],
                                  s["velocity"])
        dialog.show_all()
        timing.grab_focus()
        answer = dialog.run()
        chosen = dict(s, timing_ms=value_of(timing), velocity=value_of(velocity))
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            win.say("Nothing was humanized.", log=False)
            return
        grid.choose(win.song, chosen)
        win.changed(grid.humanize(win.song, win.track_index, win.playhead, chosen))

    # ----- menus -----
    def fill_song_menu(self, menu):
        """The Song menu's lines for tempo and markers."""
        win = self.win

        def item(label, action):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _m: action())
            menu.append(mi)

        song = win.song
        here = place(song, self.here())
        item(f"Tempo change at {here}... (Shift+T)", lambda: self.tempo_at(self.here()))
        n = len(song.tempos.changes)
        item(f"Tempo changes, {n}... (Control+Shift+P)" if n else "Tempo changes, none yet... (Control+Shift+P)",
             self.open_tempos)
        item(f"Add a marker at {here} (Control+J)", self.add_marker)
        item("Next marker (J)", lambda: self.jump(1))
        item("Previous marker (Shift+J)", lambda: self.jump(-1))
        k = len(song.markers)
        item(f"Markers, {k}... (Control+Shift+J)" if k else "Markers, none yet... (Control+Shift+J)",
             self.open_markers)
        menu.append(Gtk.SeparatorMenuItem())

    def add_to_track_menu(self, item, notes):
        """A track's menu: quantize and humanize (ui_plugins.track_menu)."""
        s = grid.settings(self.win.song)
        item(f"Quantize to {grid.describe(s)} (Q)", self.quantize, notes)
        item("Quantize, choosing how... (Shift+Q)", self.quantize_dialog, notes)
        item("Humanize (U)", self.humanize, notes)
        item("Humanize, choosing how much... (Shift+U)", self.humanize_dialog, notes)

