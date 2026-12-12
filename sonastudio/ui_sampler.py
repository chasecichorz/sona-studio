"""Sona Studio's windows for the sampler, the drum sampler, the slicer and
sound to notes (sonastudio/sampler.py).

Every list with letter keys uses a11y.own_letter_keys (plain role "list")
so Linda does not eat keys. Heavy audio work (ffmpeg, aubio) runs off the
main thread so the window and screen reader stay responsive.
"""

import os
import re
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import a11y, audioedit, notes as note_words, recordings, sampler, touchpads  # noqa: E402

SAMPLER_HELP = (
    "Up and Down choose a setting. Left and Right change it (Shift finer, Page Up and Page Down larger). "
    "Enter types a value or switches Loop. D finds the root note in the sound. H or Space hears the sound. "
    "K keeps it in My instruments. Escape closes."
)

KIT_HELP = (
    "Up and Down choose a pad. Enter puts a sound file on it. H or Space hears it. "
    "F2 renames it. Delete empties it. K keeps the kit in My instruments. Escape closes."
)

AUDIO_EXTS = ("*.wav", "*.flac", "*.mp3", "*.ogg", "*.opus", "*.m4a", "*.aiff", "*.aif")

_NOTE_OFFSETS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def parse_note(text):
    """Parses a MIDI number ('60') or a note name ('C 4', 'F#3', 'Bb2',
    'A sharp 4') into a MIDI note 0..127, or None."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        n = int(text)
        return max(0, min(127, n))
    except ValueError:
        pass
    m = re.fullmatch(r"([a-gA-G])\s*(#|sharp|b|flat)?\s*(-?\d+)", text, re.IGNORECASE)
    if not m:
        return None
    step = _NOTE_OFFSETS[m.group(1).lower()]
    acc = (m.group(2) or "").lower()
    if acc in ("#", "sharp"):
        step += 1
    elif acc in ("b", "flat"):
        step -= 1
    octave = int(m.group(3))
    pitch = (octave + 1) * 12 + step
    return max(0, min(127, pitch))


def _focus_in(dialog, widget):
    w = dialog.get_focus()
    while w is not None:
        if w is widget:
            return True
        w = w.get_parent()
    return False


def _pick_audio_file(parent, title, folder=None):
    dialog = Gtk.FileChooserDialog(title=title, transient_for=parent, action=Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
    if folder and os.path.isdir(folder):
        dialog.set_current_folder(folder)
    filt = Gtk.FileFilter()
    filt.set_name("Sound files")
    for pat in AUDIO_EXTS:
        filt.add_pattern(pat)
        filt.add_pattern(pat.upper())
    dialog.add_filter(filt)
    all_f = Gtk.FileFilter()
    all_f.set_name("All files")
    all_f.add_pattern("*")
    dialog.add_filter(all_f)
    path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.OK else None
    dialog.destroy()
    return path


def _audition_sampler(win, track, pitch, length=1.2):
    """Plays one note through the track's sampler instrument."""
    if win.engine is None or not win.engine_ok:
        win.say("The sound engine is not running.")
        return
    sound = sampler.engine_sound(track["instrument"])
    if sound is None:
        win.say("The sampler's sound file is missing.")
        return
    win.engine.send("audition", sound=sound, notes=[{"pitch": int(pitch), "beat": 0.0, "length": length, "velocity": 100}],
                    length=max(1.0, length + 0.3), tempo=120)


class SamplerUI:
    def __init__(self, win, studio_folder, cache_folder):
        self.win = win
        self.studio_folder = studio_folder
        self.cache_folder = cache_folder
        self.busy = False

    def _sync_folders(self):
        sampler.FOLDERS["recordings"] = self.win.recordings_dir
        sampler.FOLDERS["studio"] = self.studio_folder()
        sampler.FOLDERS["cache"] = self.cache_folder()

    def _sampler_folder(self):
        self._sync_folders()
        rel = recordings.song_folder(self.win.song)
        folder = os.path.join(self.win.recordings_dir, rel, sampler.FOLDER)
        return rel, folder

    def _default_browse_folder(self):
        studio = self.studio_folder()
        for candidate in (os.path.join(studio, "My loops"), self.win.recordings_dir, studio):
            if candidate and os.path.isdir(candidate):
                return candidate
        return os.path.expanduser("~")

    def _audio_clip_here(self):
        win = self.win
        found, why = audioedit.sound_clip(win.song, win.track_index, win.playhead)
        if not found:
            return None, why
        track, item = found
        src = win.resolve(item["loop"])
        if not src or not os.path.isfile(src):
            return None, "The clip's sound file is missing."
        return (track, item, src), None

    def _run_bg(self, doing, work, done):
        if self.busy:
            self.win.say("Already working on a sound. Wait a moment.")
            return
        self.busy = True
        self.win.say(doing)

        def worker():
            try:
                result = work()
                GLib.idle_add(finish, result, None)
            except sampler.SamplerError as e:
                GLib.idle_add(finish, None, str(e))
            except Exception as e:
                GLib.idle_add(finish, None, f"Could not finish: {e}.")

        def finish(result, err):
            self.busy = False
            if err:
                self.win.say(err)
            else:
                done(result)
            return False

        threading.Thread(target=worker, daemon=True).start()

    # ----- 1. Sampler (one sound across the keys) -----
    def make_sampler(self, from_clip=False):
        win = self.win
        self._sync_folders()
        found, why = self._audio_clip_here()
        if from_clip:
            if not found:
                win.say(why)
                return
            use_clip = True
        elif found:
            choice = win.ask_choice(
                f"Make a sampler instrument from {found[1]['loop']['name']}, or choose a sound file?",
                [("Cancel", None), ("Choose a sound file...", "file"), ("This clip", "clip")],
            )
            if choice is None:
                return
            use_clip = choice == "clip"
        else:
            use_clip = False

        if use_clip:
            _track, item, src = found
            origin, _spb, length = sampler.clip_timing(win.song, item)
            default_name = sampler.clean_name(item["loop"].get("name") or "Sampler")
            start, seconds = origin, length
        else:
            src = _pick_audio_file(win, "Choose a sound file for the sampler", self._default_browse_folder())
            if not src:
                return
            default_name = sampler.name_from_file(src)
            start, seconds = None, None

        name = win.ask_text("Sampler", "Name for this instrument:", default_name)
        if not name or not name.strip():
            return
        name = sampler.clean_name(name)
        rel, folder = self._sampler_folder()
        target_index = win.track_index

        def work():
            return sampler.make_keys_from_file(src, folder, rel, name, start=start, seconds=seconds)

        def done(spec):
            idx, words = sampler.give(win.song, target_index, name, spec, drums=False)
            win.select_track(idx)
            flats = note_words.uses_flats(win.song.root, win.song.mode)
            win.changed(f"{words} {sampler.describe(spec, flats)} Press P to adjust it, or N to play it.")

        self._run_bg(f"Preparing {name} for the sampler.", work, done)

    # ----- 2. Drum sampler (a kit of your own sounds) -----
    def make_kit(self):
        win = self.win
        self._sync_folders()
        name = win.ask_text("Drum sampler", "Name for this drum kit:", "My drum kit")
        if not name or not name.strip():
            return
        name = sampler.clean_name(name)
        spec = sampler.kit_spec(slices=False)
        idx, words = sampler.give(win.song, win.track_index, name, spec, drums=True)
        win.select_track(idx)
        win.changed(words)
        self.open_sampler(idx)

    # ----- 3. Edit sampler or drum kit -----
    def open_sampler(self, track_index=None):
        win = self.win
        self._sync_folders()
        if not win.song.tracks:
            win.say("The song is empty.")
            return
        index = win.track_index if track_index is None else track_index
        if index < 0 or index >= len(win.song.tracks):
            return
        track = win.song.tracks[index]
        spec = sampler.of(track)
        if spec is None:
            win.say(f"{track['name']} is not a sampler or drum kit. Use Tools, Sampler or Drum sampler to make one.")
            return
        if spec.get("mode") == "kit":
            dialog = DrumSamplerWindow(self, index)
        else:
            dialog = SamplerWindow(self, index)
        dialog.run()
        dialog.destroy()
        if win.engine is not None:
            win.engine.send("audition_stop", forget=True)

    # ----- 4. Keep in My instruments -----
    def save_mine(self, track_index=None, parent=None):
        win = self.win
        self._sync_folders()
        if not win.song.tracks:
            win.say("The song is empty.")
            return
        index = win.track_index if track_index is None else track_index
        track = win.song.tracks[index]
        spec = sampler.of(track)
        if spec is None:
            win.say(f"{track['name']} is not a sampler instrument.")
            return
        if spec.get("mode") == "kit" and not [p for p in spec.get("pads", []) if p.get("file")]:
            win.say("This drum kit has no sounds on its pads yet.")
            return
        name = win.ask_text("Keep in My instruments", "Name in My instruments:", track["name"])
        if not name or not name.strip():
            return
        res = sampler.save_mine(spec, name, replace=False)
        if res is None:
            ans = win.ask_choice(
                f"{sampler.clean_name(name)} is already in My instruments. Replace it?",
                [("No, keep the old one", False), ("Yes, replace it", True)],
            )
            if not ans:
                win.say("Kept the existing instrument.")
                return
            res = sampler.save_mine(spec, name, replace=True)
        win.say(res)
        if hasattr(win, "instruments") and win.instruments.wanted():
            win.instruments.show()

    # ----- 5. Slicer (cut a clip into drum pads + part) -----
    def slice_clip(self):
        win = self.win
        self._sync_folders()
        found, why = self._audio_clip_here()
        if not found:
            win.say(why)
            return
        _track, item, src = found
        dialog = SliceDialog(win, item["loop"]["name"])
        ok = dialog.run() == Gtk.ResponseType.OK
        mode, threshold, beats_each = dialog.choice()
        dialog.destroy()
        if not ok:
            return
        rel, folder = self._sampler_folder()
        target_index = win.track_index

        def work():
            # Run audio extraction + aubio analysis off the main thread, then mutate song on main thread.
            origin, spb, length = sampler.clip_timing(win.song, item)
            name = sampler.clean_name(item["loop"].get("name") or "Clip")
            fname, file_seconds = sampler.keep_sound(src, folder, name, start=origin, seconds=length)
            out_path = os.path.join(folder, fname)
            file_rel = f"{rel}/{sampler.FOLDER}/{fname}"
            if mode == "beats":
                from . import tempo as tempos
                beat_sec = spb or (60.0 / tempos.as_map(win.song.tempos).bpm_at(item["start"]))
                cuts = sampler.slices_by_beats(0.0, file_seconds, beat_sec, beats_each)
            else:
                pts = sampler.onsets(out_path, threshold=threshold)
                cuts = sampler.slices_by_hits(pts, 0.0, file_seconds)
            return file_rel, file_seconds, cuts, name

        def done(res):
            file_rel, file_seconds, cuts, name = res
            idx, words = sampler.slice_to_kit(win.song, target_index, item, file_rel, file_seconds, cuts, name,
                                              origin=0.0)
            if idx is None:
                win.say(words)
                return
            win.select_track(idx)
            win.changed(words)

        self._run_bg(f"Slicing {item['loop']['name']}.", work, done)

    # ----- 6. Sound to notes (audio to MIDI) -----
    def sound_to_notes(self, from_clip=False):
        win = self.win
        self._sync_folders()
        found, why = self._audio_clip_here()
        if from_clip and not found:
            win.say(why)
            return
        dialog = SoundToNotesDialog(win, found[1]["loop"]["name"] if found else None)
        ok = dialog.run() == Gtk.ResponseType.OK
        use_clip, drums, tidy = dialog.choice()
        dialog.destroy()
        if not ok:
            return

        if use_clip and found:
            _track, item, src = found
            origin, spb, length = sampler.clip_timing(win.song, item)
            start_beat = item["start"]
            label = item["loop"]["name"]
        else:
            src = _pick_audio_file(win, "Choose a sound file to turn into notes", self._default_browse_folder())
            if not src:
                return
            origin, spb, length = 0.0, None, None
            start_beat = win.playhead
            label = sampler.name_from_file(src)

        target_index = win.track_index

        def work():
            return sampler.analyze_to_notes(src, win.song, start_beat, drums=drums, spb=spb, origin=origin,
                                            length=length)

        def done(notes):
            idx, words = sampler.place_notes(win.song, target_index, start_beat, notes, drums=drums, tidy=tidy,
                                             name=f"{sampler.clean_name(label)}, notes")
            if idx is None:
                win.say(words)
                return
            win.select_track(idx)
            win.changed(words)

        self._run_bg(f"Listening to {label} for {'drum hits' if drums else 'notes'}.", work, done)

    # ----- menu bar actions (ui_menus.py) -----
    def actions(self):
        return {
            "sampler-make": self.make_sampler,
            "sampler-kit": self.make_kit,
            "sampler-edit": self.open_sampler,
            "sampler-save": self.save_mine,
            "sampler-slice": self.slice_clip,
            "sampler-notes": self.sound_to_notes,
        }


class SamplerWindow(Gtk.Dialog):
    """Settings of a playable sampler instrument (mode == 'keys')."""

    def __init__(self, ui, track_index):
        self.ui = ui
        self.win = ui.win
        self.track_index = track_index
        self.run_undo = []
        track = self.win.song.tracks[track_index]
        super().__init__(title=f"Sampler: {track['name']}", transient_for=self.win, modal=True)
        self.set_default_size(560, 420)
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)

        help_lbl = Gtk.Label(label=SAMPLER_HELP, xalign=0)
        help_lbl.set_line_wrap(True)
        box.pack_start(help_lbl, False, False, 0)

        self.list = a11y.own_letter_keys(Gtk.ListBox())
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name("Sampler settings")
        self.list.get_accessible().set_description(SAMPLER_HELP)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.list)
        box.pack_start(scroller, True, True, 0)

        btns = Gtk.Box(spacing=6)
        hear_b = Gtk.Button(label="Hear (H)")
        hear_b.connect("clicked", lambda _b: self.hear())
        keep_b = Gtk.Button(label="Keep in My instruments... (K)")
        keep_b.connect("clicked", lambda _b: self.ui.save_mine(self.track_index, parent=self))
        close_b = Gtk.Button(label="Close")
        close_b.connect("clicked", lambda _b: self.response(Gtk.ResponseType.CLOSE))
        for b in (hear_b, keep_b, close_b):
            btns.pack_start(b, False, False, 0)
        box.pack_start(btns, False, False, 0)

        self.connect("key-press-event", self.on_key)
        self.fill(0)
        self.show_all()
        row = self.list.get_row_at_index(0)
        if row:
            row.grab_focus()
        self.win.say(f"Sampler: {track['name']}. {sampler.describe(self.spec(), self.flats())}")

    def track(self):
        return self.win.song.tracks[self.track_index]

    def spec(self):
        return sampler.of(self.track())

    def flats(self):
        return note_words.uses_flats(self.win.song.root, self.win.song.mode)

    def current_key(self):
        row = self.list.get_selected_row()
        idx = row.get_index() if row else 0
        return sampler.SETTINGS[max(0, min(idx, len(sampler.SETTINGS) - 1))]

    def fill(self, select=None):
        if select is None:
            row = self.list.get_selected_row()
            select = row.get_index() if row else 0
        for child in list(self.list.get_children()):
            self.list.remove(child)
        spec = self.spec()
        flats = self.flats()
        for key in sampler.SETTINGS:
            row = Gtk.ListBoxRow()
            lbl = Gtk.Label(label=sampler.setting_words(spec, key, flats), xalign=0)
            lbl.set_margin_start(6)
            lbl.set_margin_end(6)
            lbl.set_margin_top(4)
            lbl.set_margin_bottom(4)
            row.add(lbl)
            self.list.add(row)
        self.list.show_all()
        target = self.list.get_row_at_index(max(0, min(select, len(sampler.SETTINGS) - 1)))
        if target:
            self.list.select_row(target)
            target.grab_focus()

    def apply(self, key, value):
        words = sampler.set_value(self.win.song, self.track_index, key, value, run=self.run_undo)
        self.win.refresh_tracks()
        self.win.sync()
        self.fill()
        self.win.say(words)

    def hear(self):
        spec = self.spec()
        if spec:
            _audition_sampler(self.win, self.track(), spec.get("root", 60))

    def detect_root(self):
        spec = self.spec()
        path = sampler.file_path(spec.get("file"))
        if not path:
            self.win.say("The sound file is missing.")
            return
        try:
            found = sampler.find_root(path, spec.get("start", 0.0), spec.get("end"))
        except sampler.SamplerError as e:
            self.win.say(str(e))
            return
        if not found:
            self.win.say("No steady pitch was heard in this sound.")
            return
        root, cents, sure = found
        # Set root, cents, found cleanly
        self.apply("root", root)
        new = dict(self.spec(), cents=cents, found=sure)
        self.track()["instrument"] = dict(self.track()["instrument"], sampler=new)
        self.win.sync()
        self.fill()
        self.win.say(sampler.setting_words(new, "root", self.flats()))

    def type_value(self):
        key = self.current_key()
        spec = self.spec()
        if key == "loop":
            self.apply("loop", not spec.get("loop"))
            return
        if key == "root":
            cur = sampler.note_words(spec["root"], self.flats())
            ans = self.win.ask_text("Root note", "Root note (for example C 4, A 4, or a MIDI number):", cur)
            if ans is None:
                return
            p = parse_note(ans)
            if p is None:
                self.win.say("That is not a note name or MIDI number.")
                return
            self.apply("root", p)
            return
        ans = self.win.ask_text("Sampler setting", f"Value in seconds ({key.replace('_', ' ')}):", f"{spec[key]:g}")
        if ans is None:
            return
        try:
            val = float(ans.strip())
        except ValueError:
            self.win.say("Type a number in seconds.")
            return
        self.apply(key, val)

    def on_key(self, _w, event):
        key = Gdk.keyval_name(event.keyval) or ""
        lower = key.lower()
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        if key == "Escape":
            self.response(Gtk.ResponseType.CLOSE)
            return True
        if ctrl or alt:
            return False
        if not _focus_in(self, self.list):
            return False
        cur = self.current_key()
        spec = self.spec()
        if key in ("Left", "Right"):
            direction = 1 if key == "Right" else -1
            self.apply(cur, sampler.step(spec, cur, direction, fine=shift))
            return True
        if key in ("Page_Up", "Page_Down", "Prior", "Next"):
            direction = 1 if "Up" in key or "Prior" in key else -1
            if cur == "root":
                self.apply(cur, spec["root"] + direction * 12)
            elif cur in ("start", "end", "loop_start", "loop_end"):
                self.apply(cur, float(spec[cur]) + direction * 0.1)
            else:
                self.apply(cur, sampler.step(spec, cur, direction, fine=False))
            return True
        if key in ("Return", "KP_Enter"):
            self.type_value()
            return True
        if key == "space" or lower == "h":
            self.hear()
            return True
        if lower == "d":
            self.detect_root()
            return True
        if lower == "k":
            self.ui.save_mine(self.track_index, parent=self)
            return True
        return False


class DrumSamplerWindow(Gtk.Dialog):
    """The pads of a drum sampler or sliced kit (mode == 'kit')."""

    def __init__(self, ui, track_index):
        self.ui = ui
        self.win = ui.win
        self.track_index = track_index
        track = self.win.song.tracks[track_index]
        super().__init__(title=f"Drum sampler: {track['name']}", transient_for=self.win, modal=True)
        self.set_default_size(620, 460)
        box = self.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)

        help_lbl = Gtk.Label(label=KIT_HELP, xalign=0)
        help_lbl.set_line_wrap(True)
        box.pack_start(help_lbl, False, False, 0)

        self.list = a11y.own_letter_keys(Gtk.ListBox())
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name("Drum pads")
        self.list.get_accessible().set_description(KIT_HELP)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.list)
        box.pack_start(scroller, True, True, 0)

        btns = Gtk.Box(spacing=6)
        put_b = Gtk.Button(label="Put a sound on this pad... (Enter)")
        put_b.connect("clicked", lambda _b: self.put_sound())
        hear_b = Gtk.Button(label="Hear pad (H)")
        hear_b.connect("clicked", lambda _b: self.hear_pad())
        ren_b = Gtk.Button(label="Rename pad... (F2)")
        ren_b.connect("clicked", lambda _b: self.rename_pad())
        clr_b = Gtk.Button(label="Clear pad (Delete)")
        clr_b.connect("clicked", lambda _b: self.clear_pad())
        keep_b = Gtk.Button(label="Keep in My instruments... (K)")
        keep_b.connect("clicked", lambda _b: self.ui.save_mine(self.track_index, parent=self))
        close_b = Gtk.Button(label="Close")
        close_b.connect("clicked", lambda _b: self.response(Gtk.ResponseType.CLOSE))
        for b in (put_b, hear_b, ren_b, clr_b, keep_b, close_b):
            btns.pack_start(b, False, False, 0)
        box.pack_start(btns, False, False, 0)

        self.connect("key-press-event", self.on_key)
        self.fill(0)
        self.show_all()
        row = self.list.get_row_at_index(0)
        if row:
            row.grab_focus()
        self.win.say(f"Drum sampler: {track['name']}. {sampler.describe(self.spec())}")

    def track(self):
        return self.win.song.tracks[self.track_index]

    def spec(self):
        return sampler.of(self.track())

    def pad_count(self):
        spec = self.spec()
        n = len(spec.get("pads", [])) if spec.get("slices") else touchpads.PADS
        return max(touchpads.PADS, min(n, len(sampler.KIT_NOTES)))

    def current_pad(self):
        row = self.list.get_selected_row()
        return row.get_index() if row else 0

    def fill(self, select=None):
        if select is None:
            select = self.current_pad()
        for child in list(self.list.get_children()):
            self.list.remove(child)
        spec = self.spec()
        count = self.pad_count()
        for k in range(count):
            row = Gtk.ListBoxRow()
            lbl = Gtk.Label(label=sampler.pad_line(spec, k), xalign=0)
            lbl.set_margin_start(6)
            lbl.set_margin_end(6)
            lbl.set_margin_top(4)
            lbl.set_margin_bottom(4)
            row.add(lbl)
            self.list.add(row)
        self.list.show_all()
        target = self.list.get_row_at_index(max(0, min(select, count - 1)))
        if target:
            self.list.select_row(target)
            target.grab_focus()

    def put_sound(self):
        k = self.current_pad()
        src = _pick_audio_file(self, f"Choose a sound for pad {k + 1}", self.ui._default_browse_folder())
        if not src:
            return
        rel, folder = self.ui._sampler_folder()
        name = sampler.name_from_file(src)
        try:
            fname, seconds = sampler.keep_sound(src, folder, name)
        except sampler.SamplerError as e:
            self.win.say(str(e))
            return
        file_rel = f"{rel}/{sampler.FOLDER}/{fname}"
        words = sampler.set_pad(self.win.song, self.track_index, k, file_rel, seconds, name=name)
        self.win.refresh_tracks()
        self.win.sync()
        self.fill(k)
        self.win.say(words)
        self.hear_pad()

    def hear_pad(self):
        k = self.current_pad()
        note = sampler.KIT_NOTES[k]
        if sampler.pad_of(self.spec(), note) is None:
            self.win.say(f"Pad {k + 1} is empty.")
            return
        _audition_sampler(self.win, self.track(), note, length=1.0)

    def rename_pad(self):
        k = self.current_pad()
        pad = sampler.pad_of(self.spec(), sampler.KIT_NOTES[k])
        if pad is None:
            self.win.say(f"Pad {k + 1} is empty. Put a sound on it first.")
            return
        ans = self.win.ask_text("Rename pad", f"Name for pad {k + 1}:", pad.get("name", ""))
        if not ans or not ans.strip():
            return
        words = sampler.rename_pad(self.win.song, self.track_index, k, ans)
        if words:
            self.win.refresh_tracks()
            self.fill(k)
            self.win.say(words)

    def clear_pad(self):
        k = self.current_pad()
        words = sampler.clear_pad(self.win.song, self.track_index, k)
        self.win.refresh_tracks()
        self.win.sync()
        self.fill(k)
        self.win.say(words)

    def on_key(self, _w, event):
        key = Gdk.keyval_name(event.keyval) or ""
        lower = key.lower()
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        if key == "Escape":
            self.response(Gtk.ResponseType.CLOSE)
            return True
        if ctrl or alt:
            return False
        if not _focus_in(self, self.list):
            return False
        if key in ("Return", "KP_Enter"):
            self.put_sound()
            return True
        if key == "space" or lower == "h":
            self.hear_pad()
            return True
        if key == "F2":
            self.rename_pad()
            return True
        if key in ("Delete", "BackSpace"):
            self.clear_pad()
            return True
        if lower == "k":
            self.ui.save_mine(self.track_index, parent=self)
            return True
        return False


class SliceDialog(Gtk.Dialog):
    """Choose how to slice an audio clip into drum pads."""

    SENSITIVITIES = [("Normal", 0.3), ("More hits", 0.15), ("Fewer hits", 0.5)]
    LENGTHS = [
        ("Half a beat (eighth note)", 0.5),
        ("One beat (quarter note)", 1.0),
        ("A quarter of a beat (sixteenth note)", 0.25),
        ("Two beats (half a bar)", 2.0),
        ("One bar (four beats)", 4.0),
    ]

    def __init__(self, win, clip_name):
        super().__init__(title=f"Slice {clip_name}", transient_for=win, modal=True)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Slice", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        box = self.get_content_area()
        box.set_spacing(8)
        box.set_border_width(10)

        lbl = Gtk.Label(label=f"Cut {clip_name} into slices on a new drum track:", xalign=0)
        box.pack_start(lbl, False, False, 0)

        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.append_text("At each hit (found in the sound)")
        self.mode_combo.append_text("In equal parts")
        self.mode_combo.set_active(0)
        self.mode_combo.get_accessible().set_name("How to slice")
        box.pack_start(self.mode_combo, False, False, 0)

        self.sens_lbl = Gtk.Label(label="Sensitivity for hits:", xalign=0)
        self.sens_combo = Gtk.ComboBoxText()
        for name, _v in self.SENSITIVITIES:
            self.sens_combo.append_text(name)
        self.sens_combo.set_active(0)
        self.sens_combo.get_accessible().set_name("Sensitivity for hits")
        box.pack_start(self.sens_lbl, False, False, 0)
        box.pack_start(self.sens_combo, False, False, 0)

        self.len_lbl = Gtk.Label(label="Length of each equal part:", xalign=0)
        self.len_combo = Gtk.ComboBoxText()
        for name, _v in self.LENGTHS:
            self.len_combo.append_text(name)
        self.len_combo.set_active(0)
        self.len_combo.get_accessible().set_name("Length of each equal part")
        box.pack_start(self.len_lbl, False, False, 0)
        box.pack_start(self.len_combo, False, False, 0)

        self.mode_combo.connect("changed", self._sync)
        self.connect("key-press-event", self._on_key)
        self.show_all()
        self._sync()

    def _on_key(self, _w, event):
        key = Gdk.keyval_name(event.keyval) or ""
        if key in ("Return", "KP_Enter"):
            if any(c.get_property("popup-shown") for c in (self.mode_combo, self.sens_combo, self.len_combo)):
                return False
            self.response(Gtk.ResponseType.OK)
            return True
        return False

    def _sync(self, *_a):
        by_hits = self.mode_combo.get_active() == 0
        self.sens_lbl.set_visible(by_hits)
        self.sens_combo.set_visible(by_hits)
        self.len_lbl.set_visible(not by_hits)
        self.len_combo.set_visible(not by_hits)

    def choice(self):
        mode = "hits" if self.mode_combo.get_active() == 0 else "beats"
        sens = self.SENSITIVITIES[max(0, self.sens_combo.get_active())][1]
        beats = self.LENGTHS[max(0, self.len_combo.get_active())][1]
        return mode, sens, beats


class SoundToNotesDialog(Gtk.Dialog):
    """Choose source, melody or drums, and timing tidy for sound to notes."""

    def __init__(self, win, clip_name=None):
        super().__init__(title="Sound to notes", transient_for=win, modal=True)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Turn into notes", Gtk.ResponseType.OK)
        self.set_default_response(Gtk.ResponseType.OK)
        self.has_clip = clip_name is not None
        box = self.get_content_area()
        box.set_spacing(8)
        box.set_border_width(10)

        self.source_combo = Gtk.ComboBoxText()
        if clip_name:
            self.source_combo.append_text(f"The clip at the playhead ({clip_name})")
        self.source_combo.append_text("A sound file...")
        self.source_combo.set_active(0)
        self.source_combo.get_accessible().set_name("Sound to turn into notes")
        src_lbl = Gtk.Label(label="Sound to turn into notes:", xalign=0)
        box.pack_start(src_lbl, False, False, 0)
        box.pack_start(self.source_combo, False, False, 0)

        kind_lbl = Gtk.Label(label="What kind of sound is it:", xalign=0)
        self.kind_combo = Gtk.ComboBoxText()
        self.kind_combo.append_text("Melody (one voice or instrument)")
        self.kind_combo.append_text("Drums or rhythm (tapping or beatbox)")
        self.kind_combo.set_active(0)
        self.kind_combo.get_accessible().set_name("What kind of sound is it")
        box.pack_start(kind_lbl, False, False, 0)
        box.pack_start(self.kind_combo, False, False, 0)

        self.tidy_check = Gtk.CheckButton(label="Tidy the timing to sixteenth notes")
        self.tidy_check.set_active(True)
        box.pack_start(self.tidy_check, False, False, 0)

        self.connect("key-press-event", self._on_key)
        self.show_all()

    def _on_key(self, _w, event):
        key = Gdk.keyval_name(event.keyval) or ""
        if key in ("Return", "KP_Enter"):
            if any(c.get_property("popup-shown") for c in (self.source_combo, self.kind_combo)):
                return False
            self.response(Gtk.ResponseType.OK)
            return True
        return False

    def choice(self):
        use_clip = self.has_clip and self.source_combo.get_active() == 0
        drums = self.kind_combo.get_active() == 1
        tidy = self.tidy_check.get_active()
        return use_clip, drums, tidy
