"""Sona Studio's windows for sounds, settings and effects.

Three windows, opened from a track in Song (and from the track's menu):

    Sounds      another sound for the track: Up and Down hear each one
                with the track's own notes, Enter takes it.
    Settings    every setting of an instrument or an effect as a line,
                "Name: value" in the plugin's own words; Left and Right
                change it.
    Effects     the effects of a track or of the whole song, in order.

The window (sona-studio) gives itself as "win": its song, its engine, its
say(). What is chosen and what is said is worked out in sounds.py, which
has no window, so the tests can try it; this file is only the lists and
the keys.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gdk, Gtk  # noqa: E402

from . import a11y, demos, effectpacks, guard, loops, octave, sounds, ui_samples  # noqa: E402

SOUNDS_KEYS = """Sounds: another sound for this track.
Tab moves between Kinds of sound, Search and Sounds.
Up, Down      in Sounds: hear each sound, with this track's own notes
              (or its demo, when the track has too few notes)
D             switch between hearing a sound with this track's notes and
              hearing its demo, made for its kind of instrument
Space         hear it again, or stop
Enter         take the sound
Escape        leave the track as it was
F5            look for new plugins (Shift+F5: also try again those that
              could not be used before)
Search        type words to find sounds in every kind; Down goes to them
Real instruments' sound set, before the Real instruments: which General
MIDI soundfont they are played from; Enter on one chooses it.
Get more instruments, the last kind but one, opens the window where packs
of free instruments and sound sets are installed. The last kind, Windows
plugins, opens the window where instruments made for Windows are added
and removed."""

SETTINGS_KEYS = """Settings: every setting, as "Name: value".
Up, Down             choose a setting
Left, Right          a little lower or higher
Page Down, Page Up   much lower or higher
Home, End            the lowest, the highest
Enter                type a value
Backspace, Delete    back to where the setting starts (or, when the plugin
                     does not say where that is, to how it was when this
                     window was opened)
Control+Home, Control+End   the first and the last setting
L                    learn a knob or slider of a MIDI controller for this
                     setting: press L, then move the knob. L again, or
                     Shift+Delete, takes the knob away
Space                play the song, or stop
F5                   read the settings again
Escape               close; the settings are kept with the song
An effect that can listen to another track (a compressor) has "Listens
to" as its first line: Enter there chooses the track."""

EFFECTS_KEYS = """Effects, one after another: each works on what the one before made of the sound.
Up, Down             choose an effect
A, Insert            add an effect
Enter                its settings
B                    switch it off or on, without taking it away
Alt+Up, Alt+Down     move it earlier or later
Delete               take it away
Space                play the song, or stop
F5                   look for new plugins (Shift+F5: also try again those
                     that could not be used before)
Escape               close
The last two lines of the effects to add: Get more effects opens the
window where packs of free effects are installed; Windows plugins opens
the window where effects made for Windows are added and removed."""


def key_name(event):
    return Gdk.keyval_name(event.keyval) or ""


def mods(event):
    return (bool(event.state & Gdk.ModifierType.CONTROL_MASK), bool(event.state & Gdk.ModifierType.SHIFT_MASK),
            bool(event.state & Gdk.ModifierType.MOD1_MASK))


class Window(Gtk.Dialog):
    """What the three windows share: named lists, Tab between them, and
    saying things through the main window."""

    def __init__(self, win, title, width=640, height=480):
        super().__init__(title=title, transient_for=win, modal=True)
        self.win = win
        self.set_default_size(width, height)
        self.stops = []
        self.filling = False
        self.box = self.get_content_area()
        self.box.set_spacing(6)
        self.box.set_border_width(8)
        self.connect("key-press-event", self.on_dialog_key)

    RAW = False     # True: what this window says are a plugin's own words, never changed (words.py)

    def say(self, text, log=True):
        self.win.say(text, log=log, raw=self.RAW)

    def make_list(self, name, activated=None):
        lb = a11y.own_letter_keys(Gtk.ListBox())
        lb.set_selection_mode(Gtk.SelectionMode.BROWSE)
        lb.get_accessible().set_name(name)
        if activated:
            lb.connect("row-activated", lambda _lb, row: activated(row))
        return lb

    def titled(self, title, child, width=0):
        frame = Gtk.Frame()
        lab = Gtk.Label(label=title, use_underline=True)
        lab.set_mnemonic_widget(child)
        frame.set_label_widget(lab)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.get_accessible().set_name(title.replace("_", ""))
        if width:
            sc.set_min_content_width(width)
        sc.add(child)
        frame.add(sc)
        frame.title_label = lab
        return frame

    def fill(self, lb, items):
        """items: [(what the row stands for, its words)]."""
        self.filling = True
        for child in lb.get_children():
            lb.remove(child)
        for item, text in items:
            row = Gtk.ListBoxRow()
            row.item = item
            lab = Gtk.Label(label=text, xalign=0)
            lab.set_margin_start(6)
            lab.set_ellipsize(3)
            row.add(lab)
            row.get_accessible().set_name(text)
            lb.add(row)
            row.show_all()
        self.filling = False

    @staticmethod
    def set_row_text(row, text):
        if row.get_child().get_text() != text:
            row.get_child().set_text(text)
            row.get_accessible().set_name(text)

    def select(self, lb, index, focus=False):
        row = lb.get_row_at_index(max(0, index))
        if row is None:
            return None
        self.filling = True
        lb.select_row(row)
        self.filling = False
        if focus:
            row.grab_focus()
        return row

    def inside(self, container):
        widget = self.get_focus()
        while widget is not None:
            if widget is container:
                return True
            widget = widget.get_parent()
        return False

    def button(self, label, action, name=None):
        b = Gtk.Button(label=label, use_underline=True)
        b.connect("clicked", lambda _b: action())
        if name:
            b.get_accessible().set_name(name)
        return b

    def cycle(self, back):
        """Tab and Shift+Tab move between the stops; a list is one stop."""
        stops = [w for w in self.stops if w.get_visible() and w.get_sensitive() and w.get_mapped()
                 and not (isinstance(w, Gtk.ListBox) and w.get_row_at_index(0) is None)]
        if not stops:
            return False
        focus, here = self.get_focus(), None
        while focus is not None and here is None:
            if focus in stops:
                here = stops.index(focus)
            focus = focus.get_parent()
        if here is None:
            here = len(stops) - 1 if not back else 0
        stop = stops[(here + (-1 if back else 1)) % len(stops)]
        if isinstance(stop, Gtk.ListBox):
            (stop.get_selected_row() or stop.get_row_at_index(0) or stop).grab_focus()
        else:
            stop.grab_focus()
        return True

    def on_dialog_key(self, _w, event):
        key = key_name(event)
        ctrl, shift, alt = mods(event)
        if key in ("Tab", "ISO_Left_Tab") and not ctrl and not alt:
            return self.cycle(key == "ISO_Left_Tab" or shift)
        if key == "F1":
            self.say(self.KEYS)
            return True
        return self.on_key(key, ctrl, shift, alt, isinstance(self.get_focus(), Gtk.Entry))

    def on_key(self, key, ctrl, shift, alt, typing):
        return False

    def engine_stopped(self, fact):
        """The sound engine stopped by itself while this window is open
        (fact: what guard.switch_off did about it). It is started again."""

    def play_or_stop(self):
        """Space in Settings and Effects: the song, so a change is heard."""
        win = self.win
        if win.playing:
            win.say_too_loud()
            win.stop()
            self.say("Stopped.", log=False)
        else:
            win.loud_said = win.loud_told = False
            win.loud_since = None
            win.loud_skip = 0
            win.play()

    KEYS = ""


# ----- Sounds -----

class SoundsDialog(Window):
    KEYS = SOUNDS_KEYS

    def __init__(self, win, track_index, plugins):
        super().__init__(win, f"Sounds for {win.song.tracks[track_index]['name']}", 760, 520)
        self.track = win.song.tracks[track_index]
        self.track_index = track_index
        self.plugins = plugins
        self.kinds = self.make_kinds()
        self.kind_index = 0
        self.shown = []             # the sounds in the list now
        self.serial = 0             # so an answer for a sound that was left is dropped
        self.hear_timer = 0
        self.search_timer = 0
        self.hearing = False
        self.taken = None

        row = Gtk.Box(spacing=6)
        self.kind_list = self.make_list("Kinds of sound", activated=lambda _r: self.kind_activated())
        self.kind_list.connect("row-selected", self.on_kind_selected)
        row.pack_start(self.titled("_Kinds of sound", self.kind_list, width=260), False, True, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        srow = Gtk.Box(spacing=6)
        slabel = Gtk.Label(label="Sea_rch:", use_underline=True)
        self.search = Gtk.SearchEntry()
        self.search.get_accessible().set_name("Search sounds")
        self.search.connect("search-changed", self.on_search_changed)
        slabel.set_mnemonic_widget(self.search)
        srow.pack_start(slabel, False, False, 0)
        srow.pack_start(self.search, True, True, 0)
        right.pack_start(srow, False, False, 0)
        self.sound_list = self.make_list("Sounds", activated=lambda _r: self.take())
        self.sound_list.connect("row-selected", self.on_sound_selected)
        self.sound_frame = self.titled("_Sounds", self.sound_list)
        right.pack_start(self.sound_frame, True, True, 0)
        row.pack_start(right, True, True, 0)
        self.box.pack_start(row, True, True, 0)

        buttons = Gtk.Box(spacing=6)
        self.use_button = self.button("_Use this sound", self.take)
        self.look_button = self.button("_Look for new plugins", self.look)
        self.cancel_button = self.button("_Cancel", self.leave)
        for b in (self.use_button, self.look_button, self.cancel_button):
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.stops = [self.kind_list, self.search, self.sound_list, self.use_button, self.look_button,
                      self.cancel_button]
        self.connect("delete-event", lambda *_a: self.leave() or True)
        self.show_kinds(at_current=True)

    def make_kinds(self):
        kinds = sounds.kinds(self.track["sound"], self.plugins, self.win.patches,
                             getting=ui_samples.getting(self.win))
        # The choice of sound set, before the Real instruments it is for,
        # and Get more instruments before Windows plugins (instrumentpacks.py).
        at = next((i for i, k in enumerate(kinds) if k["label"].startswith("Real instruments: ")), None)
        if at is not None:
            kinds.insert(at, gm_set_kind(self.plugins))
        return kinds + [instrument_packs_kind(), windows_kind()]

    def samples_changed(self):
        """A collection of sampled instruments came, or is being got, or
        stopped: the lists show it, keeping the place."""
        kind = self.current_kind()
        label = kind["label"] if kind else ""
        sound = self.current_sound()
        at = self.shown.index(sound) if sound in self.shown else 0
        self.kinds = self.make_kinds()
        self.kind_index = next((i for i, k in enumerate(self.kinds) if k["label"] == label), self.kind_index)
        self.kind_index = max(0, min(self.kind_index, len(self.kinds) - 1))
        had_focus = self.inside(self.kind_list)
        self.fill(self.kind_list, [(i, kind_text(k)) for i, k in enumerate(self.kinds)])
        self.select(self.kind_list, self.kind_index, focus=had_focus)
        if self.current_kind() is not None and self.current_kind()["label"] != label:
            at = 0
        self.show_sounds(at)

    # ----- the lists -----
    def show_kinds(self, at_current=False):
        self.fill(self.kind_list, [(i, kind_text(k)) for i, k in enumerate(self.kinds)])
        sound_index = 0
        if at_current:
            # Where the track's sound is now.
            now = self.track.get("instrument")
            for i, kind in enumerate(self.kinds):
                for j, s in enumerate(kind["sounds"]):
                    if not s.get("action") and sounds.same_instrument(s["instrument"], now):
                        self.kind_index, sound_index = i, j
        self.kind_index = max(0, min(self.kind_index, len(self.kinds) - 1))
        self.select(self.kind_list, self.kind_index)
        self.show_sounds(sound_index)

    def current_kind(self):
        return self.kinds[self.kind_index] if self.kinds else None

    def show_sounds(self, at=0):
        words = self.search.get_text().strip()
        kind = self.current_kind()
        if words:
            self.shown = sounds.search(self.kinds, words)
            rows = [(s, f"{s['label']}, {s['kind_label']}") for s in self.shown]
            label = f"Sounds, {len(self.shown):,} found"
        else:
            self.shown = list(kind["sounds"]) if kind else []
            rows = [(s, s["label"]) for s in self.shown]
            label = "Sounds"
            if kind and kind.get("plugin") and not kind.get("loaded") and not kind.get("asked"):
                self.ask_programs(kind)
        if not rows:
            rows = [(None, "No sounds match. Change the search.")]
        had_focus = self.inside(self.sound_list)
        self.fill(self.sound_list, rows)
        self.select(self.sound_list, min(at, len(rows) - 1), focus=had_focus)
        self.sound_frame.title_label.set_text_with_mnemonic("_" + label)
        self.sound_list.get_accessible().set_name(label)

    def left_alone(self, instrument, say=True):
        """Whether a sound's plugin crashed while it was heard, since Sona
        Studio was opened: it is not loaded again."""
        if guard.heard_key(instrument) not in self.win.guard.heard:
            return False
        if say:
            self.say(f"{guard.plugin_name(instrument)} crashed when it was heard, so it is left alone until "
                     f"Sona Studio is opened again.")
        return True

    def engine_stopped(self, fact):
        self.hearing = False
        self.serial += 1
        if fact["kind"] == "heard":
            sound = self.current_sound()
            key = guard.heard_key(sound["instrument"]) if sound else None
            if key:
                self.win.guard.heard.add(key)

    def wanted(self):
        """Whether answers about hearing still matter (a sound was not taken
        and the window is open)."""
        return self.taken is None and self.get_visible()

    def ask_programs(self, kind):
        """A plugin's own programs are asked for when its kind is first
        shown: the plugin is loaded for it."""
        def got(n):
            index = self.kinds.index(kind)
            row = self.kind_list.get_row_at_index(index)
            if row is not None:
                self.set_row_text(row, kind_text(kind))
            if self.current_kind() is kind and not self.search.get_text().strip():
                selected = self.sound_list.get_selected_row()
                self.show_sounds(selected.get_index() if selected else 0)
        ask_programs(self, kind, self.track["sound"], got)

    def on_kind_selected(self, _lb, row):
        # (A list says a row was chosen again when it gets focus: only
        # another kind is something new.)
        if row is None or self.filling or row.item == self.kind_index:
            return
        self.kind_index = row.item
        if not self.search.get_text().strip():
            self.stop_hearing()
            self.show_sounds()

    def focus_sounds(self):
        row = self.sound_list.get_selected_row() or self.sound_list.get_row_at_index(0)
        if row:
            row.grab_focus()

    def kind_activated(self):
        """Enter on a kind goes to its sounds; on the last line, to the
        Windows plugins window."""
        kind = self.current_kind()
        if kind and kind.get("action") == "windows":
            self.windows_plugins()
        elif kind and kind.get("action") == "instpacks":
            self.instrument_packs()
        else:
            self.focus_sounds()

    def instrument_packs(self, at=None):
        from . import ui_instrumentpacks
        self.stop_hearing()
        ui_instrumentpacks.open_packs(self.win, parent=self, at=at)
        self.samples_changed()          # a sound set may have come or gone

    def choose_gm_set(self, sound):
        """Enter on a sound set: chosen when it is here, else the window
        that gets it opens on its pack."""
        from . import instrumentpacks
        gm_set = instrumentpacks.GM_BY_ID[sound["set"]]
        if not sounds.has_plugin(self.plugins, gm_set["key"]):
            self.say(f"{gm_set['name']} is not on this computer yet. The window that gets it opens.")
            self.instrument_packs(at=gm_set["pack"])
            return
        self.say(instrumentpacks.choose_set(gm_set["id"]))
        self.samples_changed()

    def windows_plugins(self):
        from . import ui_windows
        self.stop_hearing()
        ui_windows.open_windows(self.win, parent=self)

    def on_search_changed(self, _entry):
        if self.search_timer:
            GLib.source_remove(self.search_timer)
        self.search_timer = GLib.timeout_add(350, self.search_now)

    def search_now(self):
        self.search_timer = 0
        self.stop_hearing()
        self.show_sounds()
        words = self.search.get_text().strip()
        if words:
            n = len(self.shown)
            self.say(f"{n:,} sound{'s' if n != 1 else ''} found." if n else "No sounds match.", log=False)
        return False

    def current_sound(self):
        row = self.sound_list.get_selected_row()
        return row.item if row is not None and isinstance(row.item, dict) else None

    # ----- hearing -----
    def on_sound_selected(self, _lb, row):
        if self.filling or row is None or not self.inside(self.sound_list):
            return
        if self.hear_timer:
            GLib.source_remove(self.hear_timer)
        # A moment's wait, so moving quickly through the list stays quiet.
        self.hear_timer = GLib.timeout_add(250, self.hear_now)

    def hear_now(self):
        self.hear_timer = 0
        sound = self.current_sound()
        if sound is not None and sound.get("action") in ("samples", "gmset", "instpacks"):
            return False        # a collection to get, a sound set or packs: nothing to hear
        if sound is not None and not sound.get("action") and not self.left_alone(sound["instrument"]):
            self.with_gain(sound, self.audition)
        return False

    def notes(self, sound=None, instrument=None):
        """What the sound is heard with: the track's loop at the playhead,
        else its first loop; its demo when the track has too few notes or
        the demo was chosen (D, demos.py)."""
        win = self.win
        if demos.use_demo(win.hear_choice, win.song, self.track):
            return demo_notes(win, sound, instrument, self.track["sound"], self.track)
        item = win.song.item_at(self.track, win.playhead) or (self.track["items"][0] if self.track["items"] else None)
        if item is not None:
            clip = win.song.engine_clip(item, win.resolve, self.track)     # (in the track's octave)
            if clip and clip.get("notes"):
                return clip["notes"], clip["length"]
        return demo_notes(win, sound, instrument, self.track["sound"], self.track)

    def engine_sound(self, instrument):
        return sounds.engine_sound(instrument, self.track["sound"], self.win.drums, self.win.patches)

    def with_gain(self, sound, then):
        """then(sound, instrument with its gain), once it is known how loud
        it must be to be as loud as the track's own (with_gain)."""
        with_gain(self, sound["instrument"], self.track["sound"], lambda inst: then(sound, inst))

    def audition(self, sound, instrument):
        notes, length = self.notes(sound, instrument)
        audition(self, instrument, self.track["sound"], notes, length)

    def stop_hearing(self):
        if self.hear_timer:
            GLib.source_remove(self.hear_timer)
            self.hear_timer = 0
        stop_hearing(self)

    def switch_hearing(self):
        """D: with the track's notes, or the demo; kept for next time."""
        win = self.win
        win.hear_choice = "demo" if win.hear_choice == "track" else "track"
        demos.save_choice(win.hear_choice)
        self.say(demos.choice_words(win.hear_choice), log=False)
        sound = self.current_sound()
        if sound is not None and not sound.get("action") and self.inside(self.sound_list):
            self.stop_hearing()
            self.hear_timer = GLib.timeout_add(900, self.hear_now)   # (after the words have begun)

    # ----- taking, leaving -----
    def take(self):
        sound = self.current_sound()
        if sound is None:
            self.say("Choose a sound first.")
            return
        if sound.get("action") == "windows":
            self.windows_plugins()
            return
        if sound.get("action") == "instpacks":
            self.instrument_packs()
            return
        if sound.get("action") == "gmset":
            self.choose_gm_set(sound)
            return
        if sound.get("action") == "samples":
            self.stop_hearing()
            ui_samples.get_or_stop(self.win, sound["collection"])
            self.samples_changed()
            return
        if self.left_alone(sound["instrument"]):
            return
        if sounds.same_instrument(sound["instrument"], self.track.get("instrument")):
            if guard.is_off(self.track.get("instrument")):
                # The sound the track had before it crashed: tried again,
                # with the settings it had.
                self.taken = "again"
                self.stop_hearing()
                self.response(Gtk.ResponseType.OK)
                return
            self.leave()
            return
        if self.hear_timer:
            GLib.source_remove(self.hear_timer)
            self.hear_timer = 0

        def finish(_sound, instrument):
            self.taken = instrument
            self.stop_hearing()
            self.response(Gtk.ResponseType.OK)
        self.with_gain(sound, finish)

    def leave(self):
        self.stop_hearing()
        self.taken = None
        self.response(Gtk.ResponseType.CANCEL)

    def look(self, again=False):
        look_for_plugins(self, again)

    def scanned(self, msg, say=True):
        """The engine finished looking (the main window passes it on; the
        Windows plugins window too, which says what was found itself)."""
        if say:
            self.say(scan_words(msg))
        self.plugins = msg.get("instruments", [])
        kind = self.current_kind()
        label = kind["label"] if kind else ""
        self.kinds = self.make_kinds()
        self.kind_index = next((i for i, k in enumerate(self.kinds) if k["label"] == label), 0)
        had_focus = self.inside(self.kind_list)
        self.fill(self.kind_list, [(i, kind_text(k)) for i, k in enumerate(self.kinds)])
        self.select(self.kind_list, self.kind_index, focus=had_focus)
        self.show_sounds()

    def on_key(self, key, ctrl, shift, alt, typing):
        if ctrl or alt:
            return False
        if key == "Escape":
            self.leave()
            return True
        if key == "F5":
            self.look(again=shift)
            return True
        if typing:
            if key in ("Down", "Return", "KP_Enter"):
                if self.search_timer:
                    GLib.source_remove(self.search_timer)
                    self.search_now()
                self.focus_sounds()
                return True
            return False
        if key in ("d", "D") and not shift and (self.inside(self.sound_list) or self.inside(self.kind_list)):
            self.switch_hearing()
            return True
        if self.inside(self.sound_list):
            if key in ("Return", "KP_Enter"):
                self.take()
                return True
            if key == "space":
                if self.hearing or self.hear_timer:
                    self.stop_hearing()
                else:
                    self.hear_now()
                return True
        return False


# ----- hearing a sound: the Sounds window and Instruments in the main window -----
#
# owner: the one hearing; it has .win, .serial (a number that changes when
# what is heard changes, so late answers are dropped), .hearing, .say()
# and .wanted() (whether answers still matter).

def demo_notes(win, sound, instrument, track_sound, track=None):
    """The demo for a sound (demos.py), in the song's key, and in the
    track's octave when there is a track."""
    role = demos.role_of((sound or {}).get("kind_label", ""), instrument, track_sound)
    notes, beats = demos.phrase(role, win.song.root, win.song.mode)
    if track is not None and role != "drums":
        notes = octave.notes(notes, octave.semitones(track))
    return notes, beats


def with_gain(owner, inst, track_sound, then):
    """Works out how much louder or softer a sound must be played to be as
    loud as track_sound's own (measuring it once, which takes a moment),
    then calls then(instrument with its gain)."""
    win = owner.win
    owner.serial += 1
    serial = owner.serial
    if not inst or inst.get("kind") == "sona" or win.engine is None or not win.engine_ok:
        then(inst)
        return
    own = None
    own_key = sounds.measure_key(sounds.engine_sound(None, track_sound, win.drums, win.patches), track_sound)
    new_key = sounds.measure_key(sounds.engine_sound(inst, track_sound, win.drums, win.patches), track_sound)
    phrase_notes, beats = sounds.phrase(track_sound)

    def measure(key, engine_sound, done):
        known = win.loudness.get(key)
        if known:
            done(known)
            return

        def got(msg):
            if serial != owner.serial or not owner.wanted():
                return
            if not msg.get("ok"):
                owner.say(msg.get("error", "The sound could not be loaded."))
                return
            win.loudness.put(key, msg["rms_db"], msg["peak_db"])
            done((msg["rms_db"], msg["peak_db"]))
        win.engine.send("measure", got, sound=engine_sound, notes=phrase_notes, length=beats)

    def have_own(level):
        nonlocal own
        own = level
        measure(new_key, sounds.engine_sound(inst, track_sound, win.drums, win.patches), have_new)

    def have_new(level):
        target = own[0] + loops.SOUNDS.get(track_sound, {}).get("gain_db", 0.0)
        then(dict(inst, gain_db=sounds.balance(target, level[0], level[1])))

    measure(own_key, sounds.engine_sound(None, track_sound, win.drums, win.patches), have_own)


def audition(owner, instrument, track_sound, notes, length):
    win = owner.win
    if win.engine is None or not win.engine_ok or not owner.wanted():
        return
    serial = owner.serial

    def started(msg):
        if serial != owner.serial:
            return
        if not msg.get("ok"):
            owner.say(msg.get("error", "The sound could not be played."))
    owner.hearing = True
    win.engine.send("audition", started, sound=sounds.engine_sound(instrument, track_sound, win.drums, win.patches),
                    notes=notes, length=length, gain_db=sounds.gain_of(instrument, track_sound))


def stop_hearing(owner):
    owner.serial += 1
    if owner.hearing and owner.win.engine is not None:
        owner.win.engine.send("audition_stop")
    owner.hearing = False


def ask_programs(owner, kind, track_sound, done):
    """Asks the engine for a plugin's own programs (it is loaded for it),
    and adds them to its kind; done(number of them) after."""
    kind["asked"] = True
    if guard.heard_key(kind["sounds"][0]["instrument"]) in owner.win.guard.heard:
        kind["loaded"] = True       # it crashed when it was heard: left alone
        return
    sound = sounds.engine_sound(kind["sounds"][0]["instrument"], track_sound, owner.win.drums, owner.win.patches)

    def got(msg):
        if not owner.wanted():
            return
        if msg.get("ok"):
            sounds.with_programs(kind, msg.get("programs", []))
            n = len([s for s in kind["sounds"][1:] if "program" in s["instrument"]])
            if n:
                owner.say(f"{kind['label']} has {n} sound{'s' if n != 1 else ''} of its own.", log=False)
        else:
            kind["loaded"] = True
            owner.say(msg.get("error", f"{kind['label']} did not load."))
        done(len(kind["sounds"]) - 1)
    owner.win.engine.send("programs", got, sound=sound)


WINDOWS_LINE = "Windows plugins..."


def instrument_packs_kind():
    """The last kind but one: it opens the Get more instruments window
    (ui_instrumentpacks.py)."""
    from . import instrumentpacks
    line = instrumentpacks.LINE
    return {"label": line, "plugin": None, "action": "instpacks",
            "sounds": [{"label": "Packs of free instruments, and other sound sets for Real instruments, are added "
                                 "and removed in a window of their own. Enter opens it.",
                        "instrument": None, "action": "instpacks", "kind_label": line}]}


def gm_set_kind(plugins):
    """The kind before the Real instruments: which sound set they come
    from (instrumentpacks.py). Enter on a set chooses it."""
    from . import instrumentpacks
    now = instrumentpacks.chosen_set(plugins)
    label = f"Real instruments' sound set: {now['name']}"
    return {"label": label, "plugin": None, "action": "gmset",
            "sounds": [{"label": words, "instrument": None, "action": "gmset", "set": s["id"], "kind_label": label}
                       for s, words in instrumentpacks.set_lines(plugins)]}


def windows_kind():
    """The last line of the kinds of sound: it opens the Windows plugins
    window (ui_windows.py)."""
    return {"label": WINDOWS_LINE, "plugin": None, "action": "windows",
            "sounds": [{"label": "Instruments made for Windows are added and removed in a window of their own. "
                                 "Enter opens it.",
                        "instrument": None, "action": "windows", "kind_label": WINDOWS_LINE}]}


def kind_text(kind):
    return kind["label"] if kind.get("action") else sounds.kind_label(kind)


def look_for_plugins(dialog, again=False):
    """F5 in the Sounds and Effects windows. The answer comes later, as
    news from the engine (scanned)."""
    win = dialog.win
    if win.engine is None or not win.engine_ok:
        dialog.say("The sound engine is not running.")
        return
    dialog.say("Looking for new plugins, and again at those that could not be used." if again
               else "Looking for new plugins.")
    win.engine.send("scan", background=True, fresh=bool(again))


def scan_words(msg):
    new = msg.get("new", [])
    failed = msg.get("failed", [])
    words = "No new plugins were found." if not new else \
        f"{len(new)} new plugin{'s' if len(new) != 1 else ''}: {', '.join(new[:12])}{', and more' if len(new) > 12 else ''}."
    if failed:
        words += (f" {len(failed)} could not be used: {', '.join(failed[:8])}"
                  f"{', and more' if len(failed) > 8 else ''}.")
    return words


# ----- Settings -----

class SettingsDialog(Window):
    KEYS = SETTINGS_KEYS
    RAW = True      # the settings' names and values are the plugin's own

    def __init__(self, win, where, target, name, params):
        super().__init__(win, f"Settings of {name}", 640, 520)
        self.where = where
        self.target = target
        self.name = name
        self.params = {p["n"]: dict(p) for p in params}
        self.first = {p["n"]: p["value"] for p in params}      # as they were when the window was opened
        self.order = [p["n"] for p in params]
        # An effect that can listen to another track (a sidechain): its
        # first line says which (ui_mix.py, mixing.py).
        self.sidechain = bool(getattr(self, "can_sidechain", False)) and where[0] == "effect"
        self.changed_any = False
        self.search_timer = 0

        srow = Gtk.Box(spacing=6)
        slabel = Gtk.Label(label="Sea_rch:", use_underline=True)
        self.search = Gtk.SearchEntry()
        self.search.get_accessible().set_name("Search settings")
        self.search.connect("search-changed", self.on_search_changed)
        slabel.set_mnemonic_widget(self.search)
        srow.pack_start(slabel, False, False, 0)
        srow.pack_start(self.search, True, True, 0)
        self.box.pack_start(srow, False, False, 0)
        self.list = self.make_list("Settings", activated=lambda _r: self.type_value())
        self.frame = self.titled("Se_ttings", self.list)
        self.box.pack_start(self.frame, True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.lower = self.button("_Lower", lambda: self.step(-1))
        self.higher = self.button("_Higher", lambda: self.step(1))
        self.type_button = self.button("T_ype a value", self.type_value)
        self.reset_button = self.button("_Back to the start", self.reset)
        self.close_button = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        for b in (self.lower, self.higher, self.type_button, self.reset_button, self.close_button):
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.stops = [self.search, self.list, self.lower, self.higher, self.type_button, self.reset_button,
                      self.close_button]
        self.show_params()

    def engine_stopped(self, fact):
        # What this window shows was in the engine that stopped.
        self.changed_any = False
        self.response(Gtk.ResponseType.CLOSE)

    def words(self, p):
        head = f"{p['group']}: {p['name']}" if p.get("group") else p["name"]
        # (ui_controls.py: ", knob 74" when a MIDI knob turns it.)
        return f"{head}: {p['text']}" + self.win.controls.suffix(self.where, p)

    def show_params(self, at_n=None):
        wanted = [w for w in self.search.get_text().lower().split() if w]
        rows = []
        if self.sidechain:
            text = self.win.mix.sidechain_words(self.where)
            if all(w in text.lower() for w in wanted):
                rows.append(("sidechain", text))
        for n in self.order:
            p = self.params[n]
            text = self.words(p)
            if all(w in text.lower() for w in wanted):
                rows.append((n, text))
        label = f"Settings, {len(rows):,}" + (" found" if wanted else "")
        if not rows:
            rows = [(None, "No settings match. Change the search.")]
        had_focus = self.inside(self.list)
        self.fill(self.list, rows)
        index = next((i for i, (n, _t) in enumerate(rows) if n == at_n), 0)
        self.select(self.list, index, focus=had_focus)
        self.frame.title_label.set_text_with_mnemonic("Se_ttings" if not wanted else "Se_ttings found")
        self.list.get_accessible().set_name(label)
        return len(rows) if rows[0][0] is not None else 0

    def on_search_changed(self, _entry):
        if self.search_timer:
            GLib.source_remove(self.search_timer)
        self.search_timer = GLib.timeout_add(350, self.search_now)

    def search_now(self):
        self.search_timer = 0
        n = self.show_params(self.current())
        if self.search.get_text().strip():
            self.say(f"{n:,} setting{'s' if n != 1 else ''} found." if n else "No settings match.", log=False)
        return False

    def current(self):
        row = self.list.get_selected_row()
        return row.item if row is not None and row.item != "sidechain" else None

    def on_sidechain(self):
        row = self.list.get_selected_row()
        return row is not None and row.item == "sidechain"

    def row_of(self, n):
        for row in self.list.get_children():
            if row.item == n:
                return row
        return None

    def send(self, done=None, **change):
        """One change to the setting that is chosen."""
        n = self.current()
        win = self.win
        if n is None:
            self.say("Choose a setting first.")
            return
        if win.engine is None or not win.engine_ok:
            self.say("The sound engine is not running.")
            return

        def got(msg):
            if not msg.get("ok"):
                self.say(msg.get("error", "The setting could not be changed."))
                return
            self.took(msg)
            if done:
                done(msg)
            else:
                # Just the value: the name is known.
                self.say(msg.get("text", ""), log=False)
        win.engine.send("param", got, n=n, **self.target, **change)

    def took(self, msg):
        """Puts an answer from the engine into the list."""
        if msg.get("changed"):
            self.changed_any = True
            p = self.params.get(msg.get("n"))
            if p is not None and "value" in msg:
                # While automation is recorded, the move is written (ui_mix.py).
                self.win.mix.param_moved(self.where, p, float(msg["value"]))
        for q in [msg] + list(msg.get("others", [])):
            p = self.params.get(q.get("n"))
            if p is None:
                continue
            for key in ("name", "text", "value"):
                if key in q:
                    p[key] = q[key]
            row = self.row_of(p["n"])
            if row is not None:
                self.set_row_text(row, self.words(p))

    def step(self, by):
        self.send(step=by)

    def edge(self, which):
        self.send(to=which)

    def type_value(self):
        if self.on_sidechain():
            self.win.mix.choose_sidechain(self, self.where)
            self.show_params("sidechain")
            return
        n = self.current()
        if n is None:
            self.say("Choose a setting first.")
            return
        p = self.params[n]
        typed = ask_text(self, p["name"], f"{p['name']}, now {p['text']}. New value:")
        if typed is None:
            return

        def done(msg):
            if msg.get("understood") is False:
                self.say(f"{typed} was not understood. {p['name']} stays at {msg.get('text', p['text'])}.")
            else:
                self.say(f"{p['name']}: {msg.get('text', '')}.", log=False)
        self.send(done, text=typed)

    def reset(self):
        n = self.current()
        if n is None:
            self.say("Choose a setting first.")
            return
        p = self.params[n]

        def done(msg):
            if msg.get("no_default"):
                # The plugin does not say where it starts: as it was when
                # this window was opened, then.
                self.send(lambda m: self.say(f"As it was when this window was opened: {m.get('text', '')}.", log=False),
                          value=self.first.get(n, p["value"]))
            else:
                self.say(f"Back to where it starts: {msg.get('text', '')}.", log=False)
        self.send(done, to="default")

    def refresh(self):
        win = self.win

        def got(msg):
            if not msg.get("ok"):
                self.say(msg.get("error", "The settings could not be read."))
                return
            at = self.current()
            self.params = {p["n"]: dict(p) for p in msg.get("params", [])}
            self.order = [p["n"] for p in msg.get("params", [])]
            n = self.show_params(at)
            self.say(f"{n:,} settings read again.", log=False)
        win.engine.send("params", got, **self.target)

    def on_key(self, key, ctrl, shift, alt, typing):
        if alt:
            return False
        # MIDI controls (ui_controls.py): L learns a knob for the setting.
        if self.win.controls.settings_key(self, key, ctrl, shift):
            return True
        if typing:
            if key in ("Down", "Return", "KP_Enter") and not ctrl:
                if self.search_timer:
                    GLib.source_remove(self.search_timer)
                    self.search_now()
                row = self.list.get_selected_row() or self.list.get_row_at_index(0)
                if row:
                    row.grab_focus()
                return True
            return False
        if key == "F5":
            self.refresh()
            return True
        if not self.inside(self.list):
            return False
        if ctrl:
            if key in ("Home", "End"):
                rows = self.list.get_children()
                if rows:
                    self.select(self.list, 0 if key == "Home" else len(rows) - 1, focus=True)
                return True
            return False
        actions = {
            "Left": lambda: self.step(-1), "Right": lambda: self.step(1),
            "Page_Down": lambda: self.step(-10), "Page_Up": lambda: self.step(10),
            "Next": lambda: self.step(-10), "Prior": lambda: self.step(10),
            "Home": lambda: self.edge("lowest"), "End": lambda: self.edge("highest"),
            "Return": self.type_value, "KP_Enter": self.type_value,
            "BackSpace": self.reset, "Delete": self.reset, "KP_Delete": self.reset,
            "space": self.play_or_stop,
        }
        if key in actions:
            actions[key]()
            return True
        return False


# ----- Effects -----

class EffectsDialog(Window):
    KEYS = EFFECTS_KEYS

    def __init__(self, win, track_index, plugins):
        whose = sounds.owner_words(win.song, track_index)
        super().__init__(win, f"Effects of {whose}", 560, 420)
        self.track_index = track_index
        self.whose = whose
        self.plugins = plugins
        self.list = self.make_list("Effects", activated=lambda _r: self.settings())
        self.list.connect("row-selected", lambda *_a: self.name_buttons())
        self.box.pack_start(self.titled("_Effects", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.add_button = self.button("_Add an effect", self.add)
        self.settings_button = self.button("_Settings", self.settings)
        self.switch_button = self.button("S_witch off", self.switch)
        self.earlier_button = self.button("Ea_rlier", lambda: self.move(-1))
        self.later_button = self.button("_Later", lambda: self.move(1))
        self.remove_button = self.button("Re_move", self.remove)
        self.close_button = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.add_button, self.settings_button, self.switch_button, self.earlier_button,
                      self.later_button, self.remove_button, self.close_button]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.show_effects()

    def effects(self):
        return sounds.effects_of(self.win.song, self.track_index)

    def engine_stopped(self, fact):
        e = self.current()
        self.show_effects(e["uid"] if e else None)

    def show_effects(self, at_uid=None):
        effects = self.effects()
        if effects:
            rows = [(e["uid"], f"{sounds.effect_words(e)}, {i + 1} of {len(effects)}") for i, e in enumerate(effects)]
        else:
            rows = [(None, "No effects yet. Press A to add one.")]
        had_focus = self.inside(self.list)
        self.fill(self.list, rows)
        index = next((i for i, (uid, _t) in enumerate(rows) if uid == at_uid), 0)
        self.select(self.list, index, focus=had_focus)
        self.name_buttons()

    def current(self):
        row = self.list.get_selected_row()
        uid = row.item if row is not None else None
        return next((e for e in self.effects() if e["uid"] == uid), None)

    def name_buttons(self):
        e = self.current()
        self.switch_button.set_label("S_witch on" if e is not None and not e.get("on", True) else "S_witch off")
        for b in (self.settings_button, self.switch_button, self.earlier_button, self.later_button,
                  self.remove_button):
            b.set_sensitive(e is not None)

    def did(self, words, at_uid=None):
        """After the song's effects changed: the engine, the list, words."""
        self.win.volume_changed()
        self.win.changed(words)
        self.show_effects(at_uid)

    def add(self):
        choices = [({"kind": "builtin", "type": t, "name": name}, name) for t, name in sounds.BUILTIN_EFFECTS]
        choices += [({"strip": key}, name) for key, name, _parts in sounds.STRIPS]       # several at once
        for p in sounds.effects_to_offer(self.plugins):
            name, line = sounds.effect_offer(p)
            choices.append(({"kind": "plugin", "plugin": p["key"], "name": name}, line))
        choices.append(({"action": "packs"}, effectpacks.LINE))
        choices.append(({"action": "windows"}, WINDOWS_LINE))
        picked = choose(self.win, self, f"Add an effect to {self.whose}", "Effects to add", choices)
        if picked is None:
            return
        if picked.get("action") == "packs":
            # Packs of more effects, installed in a window of their own.
            from . import ui_effectpacks
            ui_effectpacks.open_packs(self.win, parent=self)
            return
        if picked.get("action") == "windows":
            # Effects made for Windows are added in a window of their own.
            from . import ui_windows
            ui_windows.open_windows(self.win, parent=self)
            return
        if picked.get("strip"):
            uid, words = sounds.add_strip(self.win.song, self.track_index, picked["strip"])
        else:
            uid, words = sounds.add_effect(self.win.song, self.track_index, picked)
        self.did(words, uid)
        row = self.list.get_selected_row()
        if row:
            row.grab_focus()

    def settings(self):
        e = self.current()
        if e is None:
            self.say("There is no effect here. Press A to add one.")
            return
        if guard.is_off(e):
            self.say(f"{e['name']} is switched off because it crashed. B switches it on again.")
            return
        open_settings(self.win, ("effect", self.track_index, e["uid"]), parent=self)

    def switch(self):
        e = self.current()
        if e is None:
            self.say("There is no effect here.")
            return
        self.did(sounds.toggle_effect(self.win.song, self.track_index, e["uid"]), e["uid"])

    def move(self, step):
        e = self.current()
        if e is None:
            self.say("There is no effect here.")
            return
        before = [x["uid"] for x in self.effects()]
        words = sounds.move_effect(self.win.song, self.track_index, e["uid"], step)
        if [x["uid"] for x in self.effects()] == before:
            self.say(words)
        else:
            self.did(words, e["uid"])

    def remove(self):
        e = self.current()
        if e is None:
            self.say("There is no effect here.")
            return
        effects = self.effects()
        i = next(i for i, x in enumerate(effects) if x["uid"] == e["uid"])
        after = effects[i + 1]["uid"] if i + 1 < len(effects) else (effects[i - 1]["uid"] if i else None)
        self.did(sounds.remove_effect(self.win.song, self.track_index, e["uid"]), after)

    def look(self, again=False):
        look_for_plugins(self, again)

    def scanned(self, msg, say=True):
        if say:
            self.say(scan_words(msg))
        self.plugins = msg.get("effects", [])

    def on_key(self, key, ctrl, shift, alt, typing):
        if key == "F5" and not ctrl and not alt:
            self.look(again=shift)
            return True
        if not self.inside(self.list):
            return False
        if alt and key in ("Up", "Down", "KP_Up", "KP_Down"):
            self.move(-1 if key.endswith("Up") else 1)
            return True
        if ctrl or alt:
            return False
        actions = {"a": self.add, "A": self.add, "Insert": self.add, "KP_Insert": self.add,
                   "Return": self.settings, "KP_Enter": self.settings,
                   "b": self.switch, "B": self.switch,
                   "Delete": self.remove, "KP_Delete": self.remove,
                   "space": self.play_or_stop}
        if key in actions:
            actions[key]()
            return True
        return False


def ask_text(parent, title, question):
    """A line of text, or None (Escape, or nothing typed)."""
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_spacing(6)
    box.set_border_width(8)
    label = Gtk.Label(label=question, xalign=0)
    entry = Gtk.Entry(activates_default=True)
    entry.get_accessible().set_name(question)
    label.set_mnemonic_widget(entry)
    box.pack_start(label, False, False, 0)
    box.pack_start(entry, False, False, 0)
    dialog.show_all()
    answer = dialog.run()
    text = entry.get_text().strip()
    dialog.destroy()
    return text if answer == Gtk.ResponseType.OK and text else None


def choose(win, parent, title, list_name, choices, ok="Add"):
    """A list to pick one thing from: [(what, words)]. Enter takes it,
    Escape gives None."""
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_default_size(520, 420)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, ok, Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    lb = a11y.own_letter_keys(Gtk.ListBox())
    lb.set_selection_mode(Gtk.SelectionMode.BROWSE)
    lb.get_accessible().set_name(list_name)
    for what, words in choices:
        row = Gtk.ListBoxRow()
        row.item = what
        lab = Gtk.Label(label=words, xalign=0)
        lab.set_margin_start(6)
        lab.set_ellipsize(3)
        row.add(lab)
        row.get_accessible().set_name(words)
        lb.add(row)
    lb.connect("row-activated", lambda *_a: dialog.response(Gtk.ResponseType.OK))
    sc = Gtk.ScrolledWindow()
    sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sc.get_accessible().set_name(list_name)
    sc.add(lb)
    dialog.get_content_area().pack_start(sc, True, True, 0)
    dialog.show_all()
    first = lb.get_row_at_index(0)
    if first is not None:
        lb.select_row(first)
        first.grab_focus()
    answer = dialog.run()
    row = lb.get_selected_row()
    dialog.destroy()
    return row.item if answer == Gtk.ResponseType.OK and row is not None else None


# ----- opening them -----

def with_plugins(win, then):
    """Asks the engine what plugins there are, then calls then(answer).

    In a new account nothing was ever looked for, and the engine only
    looks by itself when a song needs a plugin: a first-time user with a
    drum track was told that Sona Studio's drum kit was the only one, and
    offered no effects but Sona Studio's own. So when the engine says its
    lists mean nothing yet ("unlooked"), it is asked to look first, in the
    background; "Looking for plugins." is said if that takes more than a
    moment, and then() is called when it is done."""
    if win.engine is None or not win.engine_ok:
        win.say("The sound engine is not running.")
        return

    def got(msg):
        if not msg.get("ok"):
            win.say(msg.get("error", "The plugins could not be listed."))
            return
        if msg.get("unlooked"):
            if getattr(win, "first_look", None) is not None:
                win.say("Still looking for plugins.", log=False)
                return
            first_look(win, then)
            return
        then(msg)
    win.engine.send("plugins", got)


def first_look(win, then):
    """Has the engine look for plugins, for whoever asked for the lists."""
    def slow():
        look["timer"] = 0
        win.say("Looking for plugins.", log=False)
        return False
    look = {"then": then, "timer": GLib.timeout_add(1200, slow)}
    win.first_look = look
    win.engine.send("scan", background=True)


def looked_first(win, msg=None):
    """The engine's news that looking has ended (msg), or that the engine
    stopped (no msg). True if it was the first look that with_plugins
    asked for: then what asked for the lists gets them now."""
    look = getattr(win, "first_look", None)
    if look is None:
        return False
    win.first_look = None
    if look["timer"]:
        GLib.source_remove(look["timer"])
    if msg is not None:
        with_plugins(win, look["then"])
    return True


def run(win, dialog):
    """Shows one of the windows until it is closed; meanwhile the engine's
    news about new plugins goes to it."""
    before = win.plugin_window
    win.plugin_window = dialog
    dialog.under = before       # (ui_guard.py tells every open one when the engine stopped)
    dialog.show_all()
    try:
        return dialog.run()
    finally:
        win.plugin_window = before
        dialog.destroy()


def open_sounds(win):
    track = win.current_track()
    if track is None:
        win.say("The song is empty. Copy a loop and paste it first.")
        return
    if sounds.family(track["sound"]) == "audio":
        win.say(f"{track['name']} plays recorded loops, which have their own sound. It can have effects: press E.")
        return
    if sounds.family(track["sound"]) == "bus":
        win.mix.say_bus()
        return
    index = win.track_index
    win.stop()
    win.stop_audition()

    def show(found):
        if sounds.family(track["sound"]) == "drums" \
                and sum(len(k["sounds"]) for k in sounds.kinds(track["sound"], found.get("instruments", []), win.patches)) < 2:
            win.say("Sona Studio's drum kit is the only drum kit on this computer.")
            return
        dialog = SoundsDialog(win, index, found.get("instruments", []))
        win.sounds_dialog = dialog      # (told when sampled instruments come: ui_samples.py)
        demo = demos.use_demo(win.hear_choice, win.song, track)
        hint = "" if win.sounds_once else (" Up and Down hear each sound " + ("as a demo of its kind" if demo else "with this track's notes")
                                           + "; D switches. Enter takes one, Escape leaves the track as it was.")
        win.sounds_once = True
        # Focus starts on the sound the track has now.
        GLib.idle_add(lambda: (dialog.sound_list.get_selected_row() or dialog.kind_list).grab_focus() and False)
        win.say(f"Sounds for {track['name']}.{hint}", log=False)
        answer = run(win, dialog)
        win.sounds_dialog = None
        if win.engine is not None:
            # (and the instruments that were only loaded to be heard go)
            win.engine.send("audition_stop", forget=True)
        if answer == Gtk.ResponseType.OK and index < len(win.song.tracks) and win.song.tracks[index] is track:
            win.volume_changed()
            if dialog.taken == "again":
                win.changed(guard.switch_on(win.song, index))      # the sound that had crashed
            else:
                from . import recordings, sampler
                taken = sampler.adopt(win.song, dialog.taken, recordings.song_folder(win.song))
                win.changed(sounds.set_instrument(win.song, index, taken))
        else:
            win.say(f"{track['name']} keeps its sound.", log=False)
    with_plugins(win, show)


def target_of(win, where):
    """What the engine is told a plugin is, and its name."""
    if where[0] == "track":
        track = win.song.tracks[where[1]]
        return {"track": track["id"]}, sounds.plugin_of(track)
    effects = sounds.effects_of(win.song, where[1])
    effect = next(e for e in effects if e["uid"] == where[2])
    target = {"effect": effect["uid"]}
    if where[1] is not None:
        target["track"] = win.song.tracks[where[1]]["id"]
    return target, f"{effect['name']} on {sounds.owner_words(win.song, where[1])}"


def open_settings(win, where=None, parent=None):
    if where is None:
        track = win.current_track()
        if track is None:
            win.say("The song is empty. Copy a loop and paste it first.")
            return
        if sounds.family(track["sound"]) == "audio":
            win.say(f"{track['name']} plays recorded loops, which have no settings. It can have effects: press E.")
            return
        if sounds.family(track["sound"]) == "bus":
            win.mix.say_bus()
            return
        if guard.is_off(track.get("instrument")):
            win.say(f"The sound {guard.plugin_name(track['instrument'])} of this track crashed and is switched "
                    f"off, so its settings can't be reached. The track's menu (Enter) switches it on again.")
            return
        from . import sampler
        if sampler.is_sampler(track.get("instrument")) and hasattr(win, "sampler"):
            win.sampler.open_sampler(win.track_index)
            return
        where = ("track", win.track_index)
    if win.engine is None or not win.engine_ok:
        win.say("The sound engine is not running.")
        return
    target, name = target_of(win, where)

    def got(msg):
        if not msg.get("ok"):
            win.say(msg.get("error", "The settings could not be read."))
            return
        params = msg.get("params", [])
        if not params:
            win.say(f"{name} has no settings.")
            return
        SettingsDialog.can_sidechain = bool(msg.get("sidechain"))
        dialog = SettingsDialog(win, where, target, name, params)
        if parent is not None:
            dialog.set_transient_for(parent)
        hint = "" if win.settings_once else " Up and Down choose a setting, Left and Right change it. F1 says the other keys."
        win.settings_once = True
        first = dialog.list.get_selected_row()
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        win.say(f"Settings of {name}: {len(params):,}.{hint}", log=False)
        run(win, dialog)
        if dialog.changed_any:
            def keep(st):
                if st.get("ok") and st.get("state"):
                    words = sounds.keep_state(win.song, where, st["state"])
                    if words:
                        win.changed(words)
            win.engine.send("plugin_state", keep, **target)
    win.engine.send("params", got, **target)


def open_effects(win, whole_song=False):
    track = win.current_track()
    if not whole_song and track is None:
        win.say("The song is empty. Copy a loop and paste it first.")
        return
    index = None if whole_song else win.track_index

    def show(found):
        dialog = EffectsDialog(win, index, found.get("effects", []))
        n = len(dialog.effects())
        hint = "" if win.effects_once else " A adds one. F1 says the other keys."
        win.effects_once = True
        first = dialog.list.get_selected_row()
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        win.say(f"Effects of {dialog.whose}: {n if n else 'none yet'}.{hint}", log=False)
        run(win, dialog)
    with_plugins(win, show)


def track_menu(win, widget):
    """The menu of a track in Song: Menu key, Shift+F10, or Enter."""
    from . import ui_arrange        # (it uses this module's windows: not at the top)
    track = win.current_track()
    menu = Gtk.Menu()

    def item(label, action, sensitive=True):
        # Never greyed out: a screen reader passes over a line that can't
        # be chosen, and nobody would know it is there. One that can't act
        # here says why (the actions themselves say it for most).
        mi = Gtk.MenuItem(label=label)
        mi.connect("activate", lambda _m: action() if sensitive else why(action))
        menu.append(mi)

    def why(action):
        if win.current_track() is None:
            win.say("The song is empty. Copy a loop and paste it first.")
        elif win.mix.on_bus():
            win.mix.say_bus()
        else:
            action()

    has = track is not None
    notes = has and sounds.family(track["sound"]) not in ("audio", "bus")
    if has and guard.is_off(track.get("instrument")):
        # Its sound crashed and was set aside (guard.py).
        from . import ui_guard
        item(f"Switch {guard.plugin_name(track['instrument'])} on again (it crashed)", lambda: ui_guard.switch_on(win))
    item("Sound... (O)", lambda: open_sounds(win), notes)
    item("MIDI output to hardware... (Shift+O)", win.hardware.open_track_midi_out, notes)
    item("Settings of the sound... (P)", lambda: open_settings(win), notes)
    from . import sampler
    if has and sampler.is_sampler(track.get("instrument")) and hasattr(win, "sampler"):
        item("Keep this sampler in My instruments...", win.sampler.save_mine)
    item("Effects of this track... (E)", lambda: open_effects(win), has)
    item("Effects of the whole song... (Shift+E)", lambda: open_effects(win, True))
    menu.append(Gtk.SeparatorMenuItem())
    # Playing and recording notes (ui_midi.py). While Play notes is on its
    # letters play notes (E, O and P too), so this menu is the way to the
    # windows above.
    item("Stop playing notes (N)" if win.midi.mode else "Play notes (N)", win.midi.toggle_mode, notes)
    item("Record (R)", win.midi.start_recording, notes)
    item("Notes... (F2)", win.midi.open_notes, notes)
    win.time.add_to_track_menu(item, notes)         # quantize and humanize (ui_time.py)
    win.miditools.add_to_track_menu(item, notes)    # roll, generate, transform, variation (ui_miditools.py)
    item("Copy (Control+C)", win.copy_loop, has)
    item("Paste on a new track (Control+T)", lambda: win.paste(new_track=True), win.clipboard is not None)
    menu.append(Gtk.SeparatorMenuItem())
    item("Plays again (M)" if has and track.get("mute") else "Mute (M)", lambda: win.toggle("mute"), has)
    item("Solo off (S)" if has and track.get("solo") else "Solo (S)", lambda: win.toggle("solo"), has)
    item("Louder (Control+Up)", lambda: win.step_volume(1), has)
    item("Quieter (Control+Down)", lambda: win.step_volume(-1), has)
    ui_arrange.track_menu_pan(win, item, has)       # left, right, back to the centre (ui_arrange.py)
    # The track's octave (octave.py): tracks of notes, not drums.
    pitched = has and sounds.family(track["sound"]) == "notes"
    item("An octave higher (Shift+Up)", lambda: win.step_octave(1), pitched)
    item("An octave lower (Shift+Down)", lambda: win.step_octave(-1), pitched)
    win.chords.add_to_track_menu(item, pitched)     # follow the chord track (ui_chords.py)
    item("Up to the next key (Shift+Page Up)", lambda: win.step_key(True), pitched)
    item("Down to the next key (Shift+Page Down)", lambda: win.step_key(False), pitched)
    item("A half step higher (Control+Shift+Page Up)", lambda: win.step_key(True, half=True), pitched)
    item("A half step lower (Control+Shift+Page Down)", lambda: win.step_key(False, half=True), pitched)
    if pitched:
        # The twelve keys by name, and as it comes (octave.py).
        from . import ui_menus
        sub = Gtk.Menu()
        for label, now, action in ui_menus.octave_choices(win):
            mi = Gtk.MenuItem(label=label + (" (now)" if now else ""))
            mi.connect("activate", lambda _m, action=action: action())
            sub.append(mi)
        key_item = Gtk.MenuItem(label=f"Key: {octave.state_words(win.song, track).split(': ', 1)[1].rstrip('.')}")
        key_item.set_submenu(sub)
        menu.append(key_item)
    else:
        item("Key", lambda: win.step_key(True), pitched)
    menu.append(Gtk.SeparatorMenuItem())
    win.mix.add_to_track_menu(item, has)            # rename, move, automation, sends, buses (ui_mix.py)
    menu.append(Gtk.SeparatorMenuItem())
    item("Delete this track (Control+Delete)", win.delete_track, has)
    if has:
        win.edit.add_to_track_menu(menu)            # the clip at the playhead (ui_edit.py)
    # The microphone (ui_mic.py): a group of its own, near the end, just
    # before the whole song's menu, the last line.
    menu.append(Gtk.SeparatorMenuItem())
    from . import recsetup
    armed = len(recsetup.armed(win.song))
    item(f"Record the {armed} armed track{'s' if armed != 1 else ''} (Control+R)" if armed
         else "Record from the microphone (Control+R)", win.mic.start_recording)
    item("Check the microphone... (Control+Shift+R)", win.mic.open_check)
    # Recording on armed tracks (ui_rec.py).
    if has:
        here = recsetup.rec_of(track)
        item("Not armed for recording (Shift+R)" if here["arm"] else "Arm for recording (Shift+R)", win.rec.toggle_arm)
        item("Input and monitoring... (Shift+I)", win.rec.open_input)
        if recsetup.is_audio(track):
            item(f"Monitoring, now {here['monitor']} (Shift+M)", win.rec.cycle_monitor)
    win.arrange.add_to_track_menu(menu)             # the whole song: bars and sections (ui_arrange.py)
    win.words_menu(menu)              # musicians' words, when they are on (words.py)
    menu.show_all()
    menu.attach_to_widget(widget, None)
    menu.popup_at_widget(widget, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
    # Opened with a key, a menu has nothing chosen and the screen reader
    # says nothing: its first line is chosen.
    menu.select_first(True)
    return menu
