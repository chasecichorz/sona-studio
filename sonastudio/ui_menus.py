"""Sona Studio's menu bar, View, and Find a command (F3).

Every line comes from commands.py, which lists every command once; here
each command gets what it does (actions), whether it is on now (checks),
its choices (choices) and, for some, what it is set to now (details).

Lines are never greyed out: a screen reader passes over a line that can't
be chosen, and nobody would know it is there. A command that can't act
now says why, as the keys do.

The menu bar opens with F10 (GTK's own key), with Alt pressed and let go
alone, and with Alt and a menu's letter. A command chosen in a menu runs
once the menu has closed, with the keyboard back where it was, so it acts
on the track, loop or list the person was on, as its key would.
"""

import os

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gdk, Gtk  # noqa: E402

from . import a11y, automation, autosave, chords, commands, exporting, preview, recsetup, samples, templates, ticks  # noqa: E402
from . import words as musical  # noqa: E402
from .song import EXTENSION  # noqa: E402

FIND_KEYS = """Find a command: type words from its name, its menu or its key.
Down          from the search box to the commands found
Up, Down      choose a command
Enter         do it (from the search box: the first one found)
Letters       typed in the list go on into the search box
Escape        close, doing nothing"""


class MenusUI:
    def __init__(self, win):
        self.win = win
        self.hidden = commands.load_view()
        self.items = {}         # command id -> its menu line
        self.tops = {}          # menu name -> its line in the menu bar
        self.blocking = False
        self.alt_alone = False  # Alt is down, and nothing else was pressed since
        self.opening = False    # the made-up F10 that opens the menu bar is on its way
        self.actions = actions(win, self)
        self.menubar = self.build()

    # ----- the menu bar -----
    def build(self):
        bar = Gtk.MenuBar()
        bar.get_accessible().set_name("Menu bar")
        for menu, mnemonic in commands.MENUS:
            top = Gtk.MenuItem.new_with_mnemonic(mnemonic)
            sub = Gtk.Menu()
            sub.get_accessible().set_name(menu)
            group = None
            for cmd in commands.in_menu(menu):
                if group is not None and cmd.group != group:
                    sub.append(Gtk.SeparatorMenuItem())
                group = cmd.group
                sub.append(self.line(cmd))
            sub.connect("show", lambda _m, menu=menu: self.refresh(menu))
            top.set_submenu(sub)
            bar.append(top)
            self.tops[menu] = top
        return bar

    def line(self, cmd):
        if cmd.kind == "check":
            mi = Gtk.CheckMenuItem(label=cmd.label)
        else:
            mi = Gtk.MenuItem(label=cmd.label)
        mi.cmd = cmd
        cmd = self.win.power.with_keys(cmd)       # the person's own keys (ui_power.py, keys.py)
        self.set_accel(mi, cmd)
        if cmd.keys and not commands.accelerator(cmd.keys[0]):
            mi.set_label(f"{cmd.label} ({commands.keys_words(cmd)})")
        if cmd.kind == "choose":
            mi.set_submenu(Gtk.Menu())
        else:
            mi.connect("activate", lambda _m, cid=cmd.id: self.chosen(cid))
        self.items[cmd.id] = mi
        return mi

    @staticmethod
    def set_accel(mi, cmd):
        """The key shown at the end of a menu line (the first of its keys)."""
        accel = commands.accelerator(cmd.keys[0]) if cmd.keys else None
        key, mods = Gtk.accelerator_parse(accel) if accel else (0, 0)
        mi.get_child().set_accel(key or 0, mods if key else 0)

    def chosen(self, cid):
        if self.blocking:
            return
        # Once the menu has closed and the keyboard is back where it was.
        GLib.idle_add(lambda: self.run(cid) and False)

    def run(self, cid):
        """Does a command (from a menu, or Find a command)."""
        power = self.win.power
        power.noted(cid)                # a macro being recorded keeps it (ui_power.py)
        if power.run_extra(cid):        # a macro or a script
            return
        action = self.actions.get(cid)
        if action is None:
            self.win.say("That can't be done here.")
            return
        action()

    def label_of(self, cmd):
        """A line's words now: musicians' words when they are on, and what
        it is set to for some."""
        cmd = self.win.power.with_keys(cmd)
        label = cmd.label
        extra = details(self.win, self, cmd.id)
        if extra:
            label = f"{label.rstrip('.')}: {extra}"
        if cmd.keys and not commands.accelerator(cmd.keys[0]):
            label += f" ({commands.keys_words(cmd)})"
        if cmd.id in ("words", "song-words"):
            return label            # these keep their own words
        return self.win.words(label)

    def refresh(self, menu):
        """Just before a menu opens: each line says what is so now."""
        self.blocking = True
        try:
            for cmd in commands.in_menu(menu):
                mi = self.items[cmd.id]
                self.set_accel(mi, self.win.power.with_keys(cmd))
                text = self.label_of(cmd)
                if mi.get_label() != text:
                    mi.set_label(text)
                if cmd.kind == "check":
                    mi.set_active(bool(checks(self.win, self, cmd.id)))
                elif cmd.kind == "choose":
                    self.fill_choices(mi.get_submenu(), cmd.id)
        finally:
            self.blocking = False

    def fill_choices(self, sub, cid):
        for child in sub.get_children():
            sub.remove(child)
        for label, now, action in choices(self.win, self, cid):
            mi = Gtk.MenuItem(label=label + (" (now)" if now else ""))
            mi.connect("activate", lambda _m, a=action: (not self.blocking) and GLib.idle_add(lambda: a() and False))
            sub.append(mi)
        sub.show_all()

    def open_bar(self, time=0):
        """Opens the menu bar at File, as F10 does."""
        win = self.win
        ev = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        ev.key.window = win.get_window()
        ev.key.keyval = Gdk.KEY_F10
        ev.key.send_event = True
        ev.key.time = time or Gtk.get_current_event_time()
        seat = Gdk.Display.get_default().get_default_seat()
        if seat is not None:
            ev.set_device(seat.get_keyboard())
        self.opening = True
        try:
            win.emit("key-press-event", ev)
        finally:
            self.opening = False

    # ----- keys -----
    def note_key(self, key, ctrl, shift):
        """Every key of the window, first: is Alt pressed alone?"""
        self.alt_alone = key in ("Alt_L", "Alt_R") and not ctrl and not shift

    def key_press(self, key, ctrl, shift, alt, typing):
        """A key of the window (after recording had its keys). True if
        dealt with."""
        if getattr(self, "opening", False):
            return False                # the made-up F10: the menu bar's own
        if key == "F3" and not (ctrl or shift or alt):
            self.find()
            return True
        if alt and not ctrl and not shift and len(key) == 1:
            part = PART_KEYS.get(key.lower())
            if part:
                self.go_to(part)
                return True
        if ctrl and not alt and not shift and key in ("x", "X") and not typing:
            self.win.cut()
            return True
        return False

    def key_release(self, key, time):
        """Alt let go with no other key pressed since: the menu bar."""
        if key in ("Alt_L", "Alt_R") and self.alt_alone:
            self.alt_alone = False
            self.open_bar(time)
            return True
        self.alt_alone = False
        return False

    def focus_left(self):
        self.alt_alone = False

    # ----- the parts of the window: going there, hiding, showing -----
    def part_widget(self, part):
        win = self.win
        return {"library": win.kind_frame, "search": win.search_part, "loops": win.loop_frame,
                "boxes": win.controls_box, "messages": win.log_frame, "status": win.status_box}[part]

    def apply_view(self):
        """At the start: the parts hidden last time stay hidden."""
        for part, _name in commands.HIDEABLE:
            w = self.part_widget(part)
            w.set_no_show_all(True)
            w.set_visible(part not in self.hidden)

    def toggle_part(self, part):
        win = self.win
        name = dict(commands.HIDEABLE)[part]
        w = self.part_widget(part)
        if part in self.hidden:
            self.hidden.discard(part)
            w.set_visible(True)
            words = f"{name} shown."
        else:
            moved = win.focus_in(w)
            self.hidden.add(part)
            w.set_visible(False)
            words = f"{name} hidden: View shows it again."
            if moved:
                row = win.track_list.get_selected_row() or win.track_list.get_row_at_index(0)
                (row or win.track_list).grab_focus()
                words += " The keyboard is in Song."
        try:
            commands.save_view(self.hidden)
        except OSError as e:
            words += f" It could not be kept for next time: {e.strerror}."
        win.say(words)

    def go_to(self, part):
        """Alt and a letter: the keyboard to a part of the window."""
        win = self.win
        target = {"library": win.kind_list, "search": win.search, "loops": win.loop_list, "song": win.track_list,
                  "tempo": win.tempo_spin, "key": win.key_combo, "meter": win.meter_combo,
                  "messages": win.log}[part]
        hid = {"library": "library", "search": "search", "loops": "loops", "tempo": "boxes", "key": "boxes",
               "meter": "boxes", "messages": "messages"}.get(part)
        name = dict((p, n) for p, n, _k in commands.PARTS)[part]
        if hid in self.hidden:
            win.say(f"{name} is hidden. View, Show {dict(commands.HIDEABLE)[hid]}, shows it.")
            return
        if part == "search" and not win.search.get_mapped():
            win.say("Search is for recorded loops, My loops and Instruments: choose one of them in Library first.")
            return
        if isinstance(target, Gtk.ListBox):
            row = target.get_selected_row() or target.get_row_at_index(0)
            (row or target).grab_focus()
        else:
            target.grab_focus()

    # ----- Find a command -----
    def find(self):
        FindWindow(self).ask()


PART_KEYS = {}
for _p, _n, _keys in commands.PARTS:
    for _k in _keys:
        PART_KEYS[_k.split("+")[1].lower()] = _p


class FindWindow:
    """F3: a search box and the commands found, with their keys and menus."""

    def __init__(self, menus):
        self.menus = menus
        win = self.win = menus.win
        win.power.fresh()           # scripts added since are found too
        d = self.dialog = Gtk.Dialog(title="Find a command", transient_for=win, modal=True)
        d.set_default_size(620, 460)
        box = d.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        label = Gtk.Label(label="_Find a command:", use_underline=True, xalign=0)
        self.entry = Gtk.SearchEntry()
        self.entry.get_accessible().set_name("Find a command")
        label.set_mnemonic_widget(self.entry)
        self.entry.connect("search-changed", lambda _e: self.show())
        self.entry.connect("key-press-event", self.on_entry_key)
        box.pack_start(label, False, False, 0)
        box.pack_start(self.entry, False, False, 0)
        self.list = a11y.own_letter_keys(Gtk.ListBox())
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name("Commands")
        self.list.connect("row-activated", lambda _l, row: self.take(row))
        self.list.connect("key-press-event", self.on_list_key)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.add(self.list)
        lab = Gtk.Label(label="_Commands", use_underline=True, xalign=0)
        lab.set_mnemonic_widget(self.list)
        box.pack_start(lab, False, False, 0)
        box.pack_start(sc, True, True, 0)
        d.connect("key-press-event", self.on_key)
        self.chosen = None
        self.found = []
        self.show(say=False)

    def show(self, say=True):
        for child in self.list.get_children():
            self.list.remove(child)
        power = self.win.power
        self.found = commands.find(self.entry.get_text(), [power.with_keys(c) for c in power.all_commands()])
        for cmd in self.found:
            text = self.win.words(commands.path_words(cmd)) if cmd.id not in ("words", "song-words") \
                and cmd.menu not in ("Macros", "Scripts") else commands.path_words(cmd)
            row = Gtk.ListBoxRow()
            row.cmd = cmd
            lab = Gtk.Label(label=text, xalign=0)
            lab.set_margin_start(6)
            row.add(lab)
            row.get_accessible().set_name(text)
            self.list.add(row)
        if not self.found:
            row = Gtk.ListBoxRow()
            row.cmd = None
            words = "No command has those words."
            row.add(Gtk.Label(label=words, xalign=0))
            row.get_accessible().set_name(words)
            self.list.add(row)
        self.list.show_all()
        first = self.list.get_row_at_index(0)
        if first is not None:
            self.list.select_row(first)
        if say:
            n = len(self.found)
            self.win.speak(f"{n} command{'s' if n != 1 else ''}" if n else "No command has those words.")

    def on_entry_key(self, _e, event):
        key = Gdk.keyval_name(event.keyval)
        if key == "Escape":
            # (A search box takes Escape to empty itself: here it closes.)
            self.dialog.response(Gtk.ResponseType.CANCEL)
            return True
        if key in ("Down", "KP_Down"):
            row = self.list.get_selected_row() or self.list.get_row_at_index(0)
            if row is not None:
                row.grab_focus()
            return True
        if key in ("Return", "KP_Enter"):
            self.take(self.list.get_selected_row() or self.list.get_row_at_index(0))
            return True
        return False

    def on_list_key(self, _l, event):
        key = Gdk.keyval_name(event.keyval)
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        ch = Gdk.keyval_to_unicode(event.keyval)
        if key == "BackSpace" or (ch and chr(ch).isprintable() and key != "space"):
            # Typing in the list goes on in the search box.
            self.entry.grab_focus_without_selecting()
            if key == "BackSpace":
                text = self.entry.get_text()[:-1]
            else:
                text = self.entry.get_text() + chr(ch)
            self.entry.set_text(text)
            self.entry.set_position(-1)
            return True
        return False

    def on_key(self, _d, event):
        key = Gdk.keyval_name(event.keyval)
        if key == "F1":
            self.win.say(FIND_KEYS, log=False)
            return True
        return False

    def take(self, row):
        if row is None or getattr(row, "cmd", None) is None:
            self.win.speak("No command has those words.")
            return
        self.chosen = row.cmd
        self.dialog.response(Gtk.ResponseType.OK)

    def ask(self):
        self.dialog.show_all()
        self.entry.grab_focus()
        self.win.say(f"Find a command: type words from its name, menu or key. "
                     f"{len(self.found)} commands. F1 says the keys.", log=False)
        self.dialog.run()
        self.dialog.destroy()
        cmd = self.chosen
        if cmd is None:
            return
        if cmd.kind == "choose":
            self.win.power.noted(cmd.id)
            GLib.idle_add(lambda: self.choose(cmd) and False)
        else:
            GLib.idle_add(lambda: self.menus.run(cmd.id) and False)

    def choose(self, cmd):
        choose_from(self.win, self.menus, cmd)


def choose_from(win, menus, cmd):
    """A command that is a choice, run from Find a command: a list of its
    choices to pick one from."""
    from .ui_plugins import choose
    listed = choices(win, menus, cmd.id)
    if not listed:
        return
    picked = choose(win, win, cmd.label, cmd.label,
                    [(i, label + (" (now)" if now else "")) for i, (label, now, _a) in enumerate(listed)])
    if picked is not None:
        listed[picked][2]()


# ----- what each command does -----

def actions(win, menus):
    """Command id -> what it does: the same as its key does."""
    from . import ui_effectpacks, ui_instrumentpacks, ui_midifile, ui_plugins, ui_preview, ui_samples, ui_windows
    from . import ui_guard
    a, m, e, t, n, x = win.arrange, win.mix, win.edit, win.time, win.nudge, win.midi
    p = win.power
    ae = win.audioedit.actions()
    sm = win.sampler.actions()

    def nudge(key, ctrl=False, shift=False, alt=False):
        return lambda: n.track_key(key, ctrl, shift, alt)

    def song_only(fn):
        """Commands of a track: the song must have one."""
        def go():
            if not win.song.tracks:
                win.say("The song is empty. Copy a loop and paste it first.")
                return
            fn()
        return go

    def notes_track(fn):
        """Commands for notes: not on a bus, not on a track of recordings."""
        def go():
            track = win.current_track()
            if track is None:
                win.say("The song is empty. Copy a loop and paste it first.")
            elif m.on_bus():
                m.say_bus()
            else:
                fn()
        return go

    def stop_here():
        if win.playing and not (x.recording or win.mic.recording):
            e.stop_here()
        else:
            win.say("The song is not playing.")

    def marker_number():
        k = win.ask_number("Go to a marker", "Go to marker number:", 1, 1, 9)
        if k:
            t.go_to_number(k)

    def recover():
        if not autosave.left_behind():
            win.say("No autosaved song is waiting to be brought back.")
            return
        m.offer_recovery()

    def look_for_plugins():
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        win.say("Looking for new plugins.")
        win.engine.send("scan", background=True, fresh=False)

    def get_played():
        from . import playedgrooves
        if playedgrooves.load() is not None:
            win.say("The played grooves are here already: View, Go to Played grooves, or Grooves in the Library.")
            return
        ui_samples.get_or_stop(win, playedgrooves.CID)
        ui_samples.changed(win)

    def go_played():
        """The played grooves, in Grooves in the Library (got first, if they
        are not here yet: asked)."""
        from . import ui_grooves
        rows = win.kind_list.get_children()
        row = next((r for r in rows if getattr(r, "item", None) == ui_grooves.KIND), None)
        if row is None:
            win.say("Grooves is not in the Library.")
            return
        if "library" in menus.hidden or "loops" in menus.hidden:
            win.say("The Library or the list of loops is hidden. View shows them.")
            return
        win.kind_list.select_row(row)
        win.grooves.played_activated("played", None)
        first = win.loop_list.get_selected_row() or win.loop_list.get_row_at_index(0)
        (first or win.loop_list).grab_focus()

    def install_all_instruments():
        """Get more instruments, with Install all packs asked at once (Alt+A
        there)."""
        dialog = ui_instrumentpacks.InstrumentPacksDialog(win)
        GLib.idle_add(lambda: dialog.install_all() and False)
        ui_plugins.run(win, dialog)

    def about():
        words = ("Sona Studio: make songs from loops, by ear and with the keyboard. Part of Sona, "
                 "free software under the GNU Affero General Public License, version 3 or later. "
                 "F1 opens the guide.")
        win.say(words)
        dialog = Gtk.MessageDialog(transient_for=win, modal=True, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text="About Sona Studio")
        dialog.format_secondary_text(words)
        dialog.run()
        dialog.destroy()

    out = {
        # File
        "new": win.new_song, "new-genre": win.grooves.new_song, "open": win.open_song,
        "open-backup": m.open_backup, "recover": recover,
        "save": win.save, "save-as": lambda: win.save(new_name=True), "save-template": e.save_template,
        "import-midi": lambda: ui_midifile.import_file(win, win.controls.folder()),
        "import-video": win.sharing.import_video,
        "send-package": win.sharing.send_package,
        "export": win.export, "export-choices": m.export_choices, "export-marked": e.export_marked,
        "export-stems": e.export_tracks, "export-midi": lambda: ui_midifile.export_song(win, win.controls.folder()),
        "export-dawproject": win.sharing.export_dawproject,
        "quit": win.on_close,
        # Edit
        "undo": win.undo, "redo": lambda: win.undo(redo=True), "cut": win.cut, "copy": win.copy_loop,
        "paste": win.paste, "paste-many": win.paste_many, "paste-new": lambda: win.paste(new_track=True),
        "delete": win.delete,
        "clip-next": lambda: e.go_to_clip(1), "clip-previous": lambda: e.go_to_clip(-1),
        "clip-menu": song_only(lambda: e.clip_menu(win.track_list.get_selected_row() or win.track_list)),
        "split": e.split, "where": nudge("slash"),
        "clip-beat-earlier": lambda: e.nudge(-1, "beat"), "clip-beat-later": lambda: e.nudge(1, "beat"),
        "clip-bar-earlier": lambda: e.nudge(-1, "bar"), "clip-bar-later": lambda: e.nudge(1, "bar"),
        "nudge-earlier": nudge("comma"), "nudge-later": nudge("period"),
        "slip-earlier": nudge("comma", shift=True), "slip-later": nudge("period", shift=True),
        "trim-start-earlier": nudge("comma", ctrl=True), "trim-start-later": nudge("period", ctrl=True),
        "trim-end-earlier": nudge("comma", ctrl=True, shift=True),
        "trim-end-later": nudge("period", ctrl=True, shift=True),
        "nudge-coarser": nudge("comma", alt=True), "nudge-finer": nudge("period", alt=True),
        "quantize": notes_track(t.quantize), "quantize-how": notes_track(t.quantize_dialog),
        "humanize": notes_track(t.humanize), "humanize-how": notes_track(t.humanize_dialog),
        # The MIDI tools (ui_miditools.py).
        "midi-transform": notes_track(lambda: win.miditools.transform_dialog()),
        "midi-variation": notes_track(lambda: win.miditools.vary()),
        "midi-roll": notes_track(lambda: win.miditools.roll_dialog()),
        "midi-roll-again": notes_track(lambda: win.miditools.roll_again()),
        "midi-generate": notes_track(lambda: win.miditools.generate_dialog()),
        "midi-generate-again": notes_track(lambda: win.miditools.generate_again()),
        "midi-scale": lambda: win.miditools.scale_dialog(),
        "insert-bars": a.insert_bars, "delete-bars": a.delete_bars, "copy-bars": a.copy_bars,
        "paste-bars": a.paste_bars,
        # Song
        "play": win.play_or_stop, "stop-here": stop_here,
        "record-notes": notes_track(x.start_recording), "record-mic": win.mic.start_recording,
        "arm": song_only(win.rec.toggle_arm), "armed": win.rec.say_armed, "punch": win.rec.toggle_punch,
        "rec-options": win.rec.open_options, "rec-input": song_only(win.rec.open_input),
        "monitor": song_only(win.rec.cycle_monitor), "take-next": song_only(lambda: win.rec.step_take(1)),
        "take-previous": song_only(lambda: win.rec.step_take(-1)), "takes": win.rec.open_takes,
        "loop": win.toggle_loop, "loop-start": lambda: win.set_loop_edge(True),
        "loop-end": lambda: win.set_loop_edge(False), "loop-forget": win.forget_loop_marks,
        "click": win.toggle_click, "go-bar": win.go_to_bar,
        "bar-next": lambda: win.step_playhead(1), "bar-previous": lambda: win.step_playhead(-1),
        "beat-next": lambda: win.step_playhead(1, beat=True), "beat-previous": lambda: win.step_playhead(-1, beat=True),
        "go-start": win.go_start, "go-end": win.go_end,
        "what-here": lambda: win.say(win.song.what_is_at(win.playhead)), "state": win.say_state,
        "video-timecode": win.sharing.say_timecode,
        "faster": lambda: t.step(5), "slower": lambda: t.step(-5),
        "tempo-here": lambda: t.tempo_at(t.here()), "tempos": t.open_tempos, "meter-here": a.time_signature,
        "meter-grouped": a.grouped_time_signature,
        "follow-key": lambda: win.changed(win.song.toggle_follow_key()),
        "marker-add": t.add_marker, "markers": t.open_markers, "marker-next": lambda: t.jump(1),
        "marker-previous": lambda: t.jump(-1), "marker-number": marker_number,
        "video-chapters": win.sharing.chapter_markers,
        "section-name": a.name_section, "sections": a.open_sections, "section-next": lambda: a.jump(1),
        "section-previous": lambda: a.jump(-1),
        "chords": win.chords.open_window, "chord-here": win.chords.say_here,
        "chord-add": win.chords.add_chords, "chord-guess": win.chords.guess,
        "chord-hear": win.chords.toggle_heard, "chord-make-track": win.chords.make_track,
        "chord-clear": win.chords.clear,
        # Track
        "track-menu": lambda: ui_plugins.track_menu(win, win.track_list.get_selected_row() or win.track_list),
        "about-loop": win.about_loop_here,
        "sound": lambda: ui_plugins.open_sounds(win), "midi-out": win.hardware.open_track_midi_out,
        "sound-settings": lambda: ui_plugins.open_settings(win),
        "effects": lambda: ui_plugins.open_effects(win), "sends": m.open_sends, "automation": m.open_automation,
        "switch-on": song_only(lambda: ui_guard.switch_on(win)),
        "mute": lambda: win.toggle("mute"), "solo": lambda: win.toggle("solo"),
        "louder": lambda: win.step_volume(1), "quieter": lambda: win.step_volume(-1),
        "pan-left": lambda: a.pan_step(-1), "pan-right": lambda: a.pan_step(1),
        "pan-left-fine": lambda: a.pan_step(-1, fine=True), "pan-right-fine": lambda: a.pan_step(1, fine=True),
        "pan-centre": a.pan_centre, "octave-up": lambda: win.step_octave(1), "octave-down": lambda: win.step_octave(-1),
        "follow-chords": song_only(win.chords.toggle_follow),
        "key-up": lambda: win.step_key(True), "key-down": lambda: win.step_key(False),
        "half-up": lambda: win.step_key(True, half=True), "half-down": lambda: win.step_key(False, half=True),
        "rename": m.rename, "move-up": lambda: m.move(-1), "move-down": lambda: m.move(1),
        "delete-track": win.delete_track,
        # Mix
        "song-louder": lambda: win.step_song_volume(1), "song-quieter": lambda: win.step_song_volume(-1),
        "loudness": lambda: e.measure(None), "loudness-track": song_only(lambda: e.measure(win.track_index)),
        "song-effects": lambda: ui_plugins.open_effects(win, whole_song=True),
        "song-automation": lambda: m.open_automation(True), "record-automation": m.toggle_recording,
        "new-bus": m.new_bus,
        "mixer": win.mixer.open, "levels": win.mixer.say_levels,
        "levels-all": lambda: win.mixer.say_levels(every=True), "meter-report": win.mixer.say_report,
        # Tools
        "play-notes": notes_track(x.toggle_mode), "notes": notes_track(x.open_notes),
        "say-notes": x.toggle_say_notes, "touch-pads": win.touch.open, "keyboards": x.say_keyboards,
        "midi-controls": win.controls.open, "midi-clock": win.hardware.open_midi_clock,
        "midi-panic": win.hardware.panic,
        "mic-check": win.mic.open_check, "get-library": win.get_library,
        "get-everything": lambda: ui_samples.get_everything(win),
        "get-instruments": lambda: ui_instrumentpacks.open_packs(win),
        "get-played-grooves": get_played, "played-grooves": go_played,
        "install-all-instruments": install_all_instruments,
        "get-effects": lambda: ui_effectpacks.open_packs(win), "windows-plugins": lambda: ui_windows.open_windows(win),
        "look-plugins": look_for_plugins,
        # Clip (ui_audioedit.py)
        "ae-trim-start": ae["ae-trim-start"], "ae-trim-end": ae["ae-trim-end"],
        "ae-fade-in-shape": ae["ae-fade-in-shape"], "ae-fade-out-shape": ae["ae-fade-out-shape"],
        "ae-xfade": ae["ae-xfade"], "ae-gain": ae["ae-gain"], "ae-reverse": ae["ae-reverse"],
        "ae-pitch": ae["ae-pitch"], "ae-pitch-up": ae["ae-pitch-up"], "ae-pitch-down": ae["ae-pitch-down"],
        "ae-invert": ae["ae-invert"], "ae-mono": ae["ae-mono"], "ae-stretch-tempo": ae["ae-stretch-tempo"],
        "ae-stretch-bars": ae["ae-stretch-bars"], "ae-strip": ae["ae-strip"], "ae-peak-next": ae["ae-peak-next"],
        "ae-peak-previous": ae["ae-peak-previous"], "ae-peak-loudest": ae["ae-peak-loudest"],
        "ae-import": ae["ae-import"], "ae-bounce": ae["ae-bounce"], "ae-freeze": ae["ae-freeze"],
        "ae-hear": ae["ae-hear"],
        # Sampler, drum sampler, slicer, sound to notes (ui_sampler.py)
        "sampler-make": sm["sampler-make"], "sampler-kit": sm["sampler-kit"],
        "sampler-edit": sm["sampler-edit"], "sampler-save": sm["sampler-save"],
        "sampler-slice": sm["sampler-slice"], "sampler-notes": sm["sampler-notes"],
        # View
        "bbt": lambda: win.say(n.toggle_bbt()),
        "preview": lambda: ui_preview.toggle(win), "preview-key": lambda: win.say(preview.toggle_follow_key()),
        "preview-louder": lambda: win.say(preview.step_level(1)),
        "preview-quieter": lambda: win.say(preview.step_level(-1)),
        # Help
        "guide": win.open_guide, "keys": win.show_keys, "find": menus.find,
        # The power user's things (ui_power.py).
        "history": p.open_history, "mpe": p.toggle_mpe, "keys-window": p.open_keys,
        "macro-record": p.toggle_recording, "macros": p.open_macros, "scripts-folder": p.open_scripts_folder,
        "verbosity-next": p.next_verbosity,
        "whats-new": lambda: win.open_guide("whats-new"), "about": about,
    }
    for part, _name in commands.HIDEABLE:
        out[commands.hide_id(part)] = lambda part=part: menus.toggle_part(part)
    for part, _name, _keys in commands.PARTS:
        out["go-" + part] = lambda part=part: menus.go_to(part)
    # The commands that are a choice: a list to pick from.
    for cmd in commands.COMMANDS:
        if cmd.kind == "choose":
            out[cmd.id] = lambda cmd=cmd: choose_from(win, menus, cmd)
    return out


# ----- on or off -----

def checks(win, menus, cid):
    track = win.current_track()
    if cid.startswith("show-"):
        return cid[5:] not in menus.hidden
    if cid in ("macro-record", "mpe"):
        return win.power.checks(cid)
    if cid.startswith("ae-"):
        return win.audioedit.checks().get(cid, False)
    return {
        "loop": win.loop_on, "click": win.click, "follow-key": win.song.follow_key,
        "mute": bool(track and track.get("mute")), "solo": bool(track and track.get("solo")),
        "record-automation": win.mix.recorder.armed, "play-notes": bool(win.midi.mode),
        "arm": bool(track and recsetup.rec_of(track)["arm"]), "punch": recsetup.options(win.song)["punch"],
        "chord-hear": bool(win.song.chords_heard), "follow-chords": bool(track and chords.follows(track)),
        "say-notes": win.midi.say_notes, "bbt": ticks.bbt_on(), "preview": preview.with_song(),
        "preview-key": preview.follow_key(),
    }.get(cid, False)


# ----- what some are set to now -----

def details(win, menus, cid):
    song = win.song
    if cid == "nudge-amount":
        return ticks.nudge_words()
    if cid == "autosave":
        return autosave.minutes_words(win.mix.settings["minutes"])
    if cid == "backups":
        return autosave.backups_words(win.mix.settings["backups"])
    if cid == "pan-law":
        from . import mixer
        return mixer.pan_law_words(win.song)
    if cid == "automation-mode":
        return win.mix.recorder.mode
    if cid == "export-choices":
        return exporting.words(exporting.of(song))
    if cid == "tempos":
        k = len(song.tempos.changes)
        return f"{k}" if k else "none yet"
    if cid == "markers":
        k = len(song.markers)
        return f"{k}" if k else "none yet"
    if cid == "sections":
        k = len(song.sections)
        return f"{k}" if k else "none yet"
    if cid == "chords":
        k = len(chords.of(song))
        return f"{k}" if k else "none yet"
    if cid == "chord-sound":
        return dict(chords.SOUNDS).get(song.chords_sound or chords.SOUNDS[0][0], chords.SOUNDS[0][1])
    if cid == "song-words":
        return musical.FAMILY_NAMES.get(song.words, "none yet")
    if cid == "words":
        return musical.MENU_LABELS[musical.choice()]
    if cid in ("verbosity", "surface", "macros"):
        return win.power.details(cid)
    return ""


# ----- the choices of the commands that are a choice -----

def choices(win, menus, cid):
    """[(label, chosen now, action)]."""
    m = win.mix
    if cid == "run-macro":
        return win.power.macro_choices()
    if cid == "run-script":
        return win.power.script_choices()
    if cid == "surface":
        return win.power.surface_choices()
    if cid == "verbosity":
        return win.power.verbosity_choices()
    if cid == "new-template":
        names = templates.names(win.edit.studio_folder())
        if not names:
            return [("None saved yet: File, Save as a template, keeps one", False,
                     lambda: win.say("No templates yet. File, Save as a template, keeps this song's tracks and "
                                     "their sounds to start new songs from."))]
        return [(name, False, lambda name=name: win.edit.new_from_template(name)) for name in names]
    if cid == "open-recent":
        found = recent_songs(win.edit.studio_folder())
        if not found:
            return [("No songs saved yet", False, lambda: win.say("No songs are saved in Music, Sona Studio yet."))]
        return [(os.path.basename(p)[:-len(EXTENSION)], p == win.song.path,
                 lambda p=p: win.open_recent(p)) for p in found]
    if cid == "autosave":
        return [(autosave.minutes_words(k), k == m.settings["minutes"], lambda k=k: m.set_autosave(minutes=k))
                for k in autosave.MINUTES]
    if cid == "backups":
        return [(autosave.backups_words(k), k == m.settings["backups"], lambda k=k: m.set_autosave(backups=k))
                for k in autosave.BACKUPS]
    if cid == "nudge-amount":
        return [(words[0].upper() + words[1:], name == ticks.nudge_name(), lambda name=name: win.nudge.set_amount(name))
                for name, _b, words in ticks.NUDGES]
    if cid == "pan-law":
        from . import mixer
        return [(name, n == mixer.pan_law(win.song), lambda n=n: win.changed(mixer.set_pan_law(win.song, n)))
                for n, name, _w in mixer.PAN_LAWS]
    if cid == "automation-mode":
        return [(automation.MODE_WORDS[k][0].upper() + automation.MODE_WORDS[k][1:], k == m.recorder.mode,
                 lambda k=k: m.set_mode(k)) for k in automation.MODES]
    if cid == "chord-sound":
        now = win.song.chords_sound or chords.SOUNDS[0][0]
        return [(label, sid == now, lambda sid=sid: win.chords.set_sound(sid)) for sid, label in chords.SOUNDS]
    if cid == "track-key":
        return octave_choices(win)
    if cid == "words":
        return [(musical.MENU_LABELS[k], musical.choice() == k, lambda k=k: win.set_words(k))
                for k in musical.CHOICES]
    if cid == "song-words":
        song = win.song
        out = [(f"{musical.FAMILY_NAMES[f]} words", song.words == f, lambda f=f: win.set_song_words(f))
               for f in musical.MODES]
        out.append(("Decide again, from its loops", False, lambda: win.set_song_words(None)))
        return out
    if cid == "get-samples":
        from . import ui_samples
        busy = ui_samples.getting(win)
        out = []
        for coll in samples.collections():
            got = busy.get(coll["id"], False) if isinstance(busy, dict) else (coll["id"] == busy or False)
            state = ("waiting its turn: Enter stops" if got == "waiting"
                     else "being got: Enter stops" if got is not False
                     else "here" if samples.has(coll["id"])
                     else f"{samples.size_words(samples.download_bytes(coll))} download")
            out.append((f"{coll['name']}, {state}", False, lambda cid=coll["id"]: ui_samples.get_or_stop(win, cid)))
        out.append(("Get everything", False, lambda: ui_samples.get_everything(win)))
        return out
    if cid in ("played-kind", "played-length"):
        from . import playedgrooves
        g = win.grooves

        def put(kind=None, length=0):
            if kind is not None:
                g.p_kind = kind
            if length != 0:
                g.p_length = length
            if g.played is not None:
                g.show_played()
            words = g.kind_words() if cid == "played-kind" else g.length_words()
            win.say(f"Played grooves: {words}." + ("" if g.played is not None else
                                                   " View, Go to Played grooves, shows them."))
        if cid == "played-kind":
            names = {"all": "Beats and fills", "beat": "Beats only", "fill": "Fills only"}
            return [(names[k], g.p_kind == k, lambda k=k: put(kind=k)) for k in playedgrooves.KINDS]
        return [("Every length" if n is None else f"{n} bar{'s' if n != 1 else ''} only", g.p_length == n,
                 lambda n=n: put(length=n)) for n in (None,) + playedgrooves.LENGTHS]
    if cid == "gm-set":
        from . import instrumentpacks, ui_instrumentpacks
        now = instrumentpacks.chosen_set()
        out = []
        for gm in instrumentpacks.GM_SETS:
            if instrumentpacks.set_here(gm):
                action = (lambda gm=gm: win.say(instrumentpacks.choose_set(gm["id"])))
                label = gm["name"]
            else:
                action = (lambda gm=gm: (win.say(f"{gm['name']} is not on this computer yet. The window that gets it "
                                                 "opens."), ui_instrumentpacks.open_packs(win, at=gm["pack"])))
                label = f"{gm['name']}, not installed: Get more instruments has it"
            out.append((label, gm is now, action))
        return out
    return []


def recent_songs(folder, most=10):
    """The songs in Music, Sona Studio, the last changed first."""
    try:
        names = [n for n in os.listdir(folder) if n.endswith(EXTENSION)]
    except OSError:
        return []
    paths = [os.path.join(folder, n) for n in names]
    paths.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
    return paths[:most]


def octave_choices(win):
    """The track's key, for the menu bar and Find a command: as it comes,
    then the twelve keys (octave.py)."""
    from . import octave
    track = win.current_track()
    total = octave.semitones(track)
    here = (win.song.root + total) % 12
    out = [("As it comes" + (f", in {octave.key_of(win.song, 0)}" if track else ""), bool(track) and not total,
            win.shift_as_it_comes)]
    for pc, name in octave.key_choices(win.song):
        out.append((f"In {name}", bool(track) and bool(total) and pc == here,
                    lambda pc=pc: win.choose_track_key(pc)))
    return out
