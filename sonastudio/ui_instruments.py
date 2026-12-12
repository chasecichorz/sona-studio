"""Instruments in the main window: every sound a track can be given, to
browse like loops, hear as a demo, copy, and paste on a track.

"Instruments" is a line in Library. Chosen, Loops shows the same kinds
as the Sounds window (sounds.kinds, with drum kits first); Enter goes into
one, Backspace (or its first line) goes back; Search finds sounds in every
kind. Up and Down play each one's demo (demos.py), as loud as a track's
own sound would be. Control+C copies one; in Song, Control+V gives the
track you are on that sound and Control+T makes a new track with it (the
window's paste() comes here when what is copied is an instrument).

The lists, the demos and the hearing are the Sounds window's own
(sounds.py, demos.py, and with_gain, audition, ask_programs in
ui_plugins.py); this only puts them in Loops.
"""

from gi.repository import GLib

from . import demos, loops, sounds, ui_plugins, ui_samples

KIND = ("instruments", None)
LINE = "Instruments: every sound to give a track"


class Browser:
    def __init__(self, win):
        self.win = win
        self.plugins = None         # what the engine has (ui_plugins.with_plugins), once asked
        self.asking = False
        self.kinds = []
        self.open = None            # the kind whose sounds are shown, or None: the kinds
        self.at_kind = 0            # where the kinds list was
        self.serial = 0
        self.hearing = False
        self.timer = 0

    # (what ui_plugins' hearing functions want of their owner)
    def wanted(self):
        return self.win.kind == KIND

    def say(self, text, log=True):
        self.win.say(text, log=log)

    # ----- the lists -----
    def make_kinds(self):
        getting = ui_samples.getting(self.win)
        plugins = self.plugins or []
        # The drum kits, and Geonkick's kicks (sounds for drum tracks too).
        drum_kinds = [dict(k, drums=True) for k in sounds.kinds("drums", plugins, self.win.patches, getting=getting)
                      if k["label"] in ("My instruments", "Drum kits", sounds.GEONKICK_KICKS)]
        for kind in drum_kinds:
            if kind["label"] == "My instruments":
                kind["label"] = "My instruments (drum kits)"
            for s in kind["sounds"]:
                s["drums"] = True
                s["kind_label"] = kind["label"]
        return drum_kinds + sounds.kinds("", plugins, self.win.patches, getting=getting)

    def show(self, announce=False):
        """Loops shows the kinds of instrument (after asking the engine
        what plugins there are, the first time)."""
        win = self.win
        if self.plugins is None and not self.asking and win.engine is not None and win.engine_ok:
            def got(msg):
                self.asking = False
                self.plugins = msg.get("instruments", [])
                if self.wanted():
                    self.show(announce)
            self.asking = True
            ui_plugins.with_plugins(win, got)
        self.kinds = self.make_kinds()
        words = win.search.get_text().strip()
        if words:
            self.show_found(words, announce)
        elif self.open is not None:
            self.show_sounds(self.open)
        else:
            self.show_kinds()

    def label(self, text):
        win = self.win
        win.loop_frame.get_label_widget().set_text_with_mnemonic("_" + text)
        win.loop_list.get_accessible().set_name(text)

    def put(self, rows, at=0):
        win = self.win
        had_focus = win.focus_in(win.loop_list)
        win.filling = True
        win.fill(win.loop_list, rows)
        row = win.loop_list.get_row_at_index(max(0, min(at, len(rows) - 1)))
        if row:
            win.loop_list.select_row(row)
        win.filling = False
        if had_focus and row:
            row.grab_focus()

    def show_kinds(self):
        self.open = None
        self.put([(("ikind", i), ui_plugins.kind_text(k)) for i, k in enumerate(self.kinds)], self.at_kind)
        self.label("Instruments, kinds")

    def show_sounds(self, index, at=1):
        index = max(0, min(index, len(self.kinds) - 1))
        self.open = index
        kind = self.kinds[index]
        rows = [(("iback", None), "Back to the kinds of instrument")]
        rows += [(("isound", s), s["label"]) for s in kind["sounds"]]
        self.put(rows, at)
        self.label(f"Instruments, {kind['label']}")
        if kind.get("plugin") and not kind.get("loaded") and not kind.get("asked"):
            def got(_n):
                if self.wanted() and self.open == index and self.kinds[index] is kind:
                    row = self.win.loop_list.get_selected_row()
                    self.show_sounds(index, row.get_index() if row else 1)
            ui_plugins.ask_programs(self, kind, "", got)

    def show_found(self, words, announce=True):
        found = sounds.search(self.kinds, words)
        rows = [(("isound", s), f"{s['label']}, {s['kind_label']}") for s in found]
        self.put(rows or [(None, "No instruments match. Change the search.")])
        self.label(f"Instruments, {len(found):,} found")
        if announce:
            n = len(found)
            self.say(f"{n:,} instrument{'s' if n != 1 else ''} found." if n else "No instruments match.", log=False)

    def current(self):
        row = self.win.loop_list.get_selected_row()
        return row.item if row is not None and isinstance(row.item, tuple) else None

    # ----- keys of Loops, while Instruments is chosen -----
    def selected(self):
        self.stop()
        item = self.current()
        if item and item[0] == "isound" and not item[1].get("action"):
            self.timer = GLib.timeout_add(250, self.hear_now)

    def activated(self):
        item = self.current()
        if not item:
            return
        what, thing = item
        if what == "ikind":
            self.at_kind = thing
            self.stop()
            self.show_sounds(thing)
            kind = self.kinds[thing]
            n = len(kind["sounds"])
            self.say(f"{kind['label']}: {n:,} sound{'s' if n != 1 else ''}. Backspace goes back.", log=False)
        elif what == "iback":
            self.back()
        elif what == "isound" and thing.get("action") == "samples":
            self.stop()
            ui_samples.get_or_stop(self.win, thing["collection"])
            self.show()
        elif what == "isound":
            self.hear_now()

    def back(self):
        if self.open is None:
            return False
        self.stop()
        self.show_kinds()
        return True

    def key(self, key):
        if key == "BackSpace":
            return self.back()
        if key == "space":
            if self.hearing or self.timer:
                self.stop()
            else:
                self.hear_now()
            return True
        return False

    # ----- hearing -----
    @staticmethod
    def reference(sound):
        """The sound of Sona Studio's own a sound is measured against, so
        each is heard about as loud as a track would play it."""
        if sound.get("drums"):
            return "drums"
        role = demos.role_of(sound.get("kind_label", ""), sound.get("instrument"))
        return {"bass": "electric-bass", "melody": "lead"}.get(role, "electric-piano")

    def hear_now(self):
        self.timer = 0
        item = self.current()
        if not item or item[0] != "isound" or item[1].get("action"):
            return False
        sound = item[1]
        ref = self.reference(sound)
        notes, length = ui_plugins.demo_notes(self.win, sound, sound["instrument"], ref)
        self.win.stop_audition()
        ui_plugins.with_gain(self, sound["instrument"], ref,
                             lambda inst: ui_plugins.audition(self, inst, ref, notes, length))
        return False

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        ui_plugins.stop_hearing(self)

    # ----- copying -----
    def copy(self):
        item = self.current()
        if not item or item[0] != "isound" or item[1].get("action"):
            self.say("Choose an instrument first.")
            return
        sound = item[1]
        inst = sound["instrument"]
        name = sounds.instrument_name(inst, "drums" if sound.get("drums") else "electric-piano")
        win = self.win
        win.clipboard = {"instrument_copy": True, "instrument": inst, "name": name,
                         "drums": bool(sound.get("drums")), "kind_label": sound.get("kind_label", ""),
                         "sound": self.reference(sound)}
        if win.copied_instrument_once:
            self.say(f"Copied {name}.")
        else:
            win.copied_instrument_once = True
            self.say(f"Copied {name}. In Song, Control+V gives the track you are on this sound; Control+T makes "
                     "a new track with it.")


def is_instrument(clip):
    return isinstance(clip, dict) and clip.get("instrument_copy") is True


class _Measure:
    """The owner of a measurement made for a paste."""

    def __init__(self, win):
        self.win, self.serial, self.hearing = win, 0, False

    def wanted(self):
        return True

    def say(self, text, log=True):
        self.win.say(text, log=log)


def paste(win, new_track=False):
    """Control+V (or Control+T) with an instrument copied: the track you are
    on gets its sound, or a new track is made with it (also when the song
    is empty). As loud as the sound it takes the place of; undone in one."""
    clip = win.clipboard
    song = win.song
    track = win.current_track()
    name = clip["name"]
    if not new_track and track is not None:
        fam = sounds.family(track["sound"])
        if fam == "bus":
            win.say(f"{track['name']} is a bus: it has no sound of its own. Control+T makes a new track with {name}.")
            return
        if fam == "audio":
            win.say(f"{track['name']} plays recorded loops, which have their own sound. Control+T makes a new "
                    f"track with {name}.")
            return
        if clip["drums"] and fam != "drums":
            win.say(f"{name} is a drum kit, and {track['name']} plays notes. Go to a drum track, or press "
                    f"Control+T for a new track with it.")
            return
        if not clip["drums"] and fam == "drums":
            win.say(f"{track['name']} is a drum track, and {name} plays notes. Control+T makes a new track "
                    "with it.")
            return
        index = win.track_index

        def took(inst):
            if index < len(song.tracks) and song.tracks[index] is track:
                from . import recordings, sampler
                inst = sampler.adopt(song, inst, recordings.song_folder(song))
                win.volume_changed()
                win.changed(sounds.set_instrument(song, index, inst))
        ui_plugins.with_gain(_Measure(win), clip["instrument"], track["sound"], took)
        return

    base = "drums" if clip["drums"] else clip.get("sound") or "electric-piano"
    if base not in loops.SOUNDS:
        base = "electric-piano"

    def made(inst):
        from . import recordings, sampler
        inst = sampler.adopt(song, inst, recordings.song_folder(song))
        song.change(f"new track {name}")
        new = song.new_track(base)
        new["instrument"] = dict(inst) if inst else None
        new["name"] = sounds.unique_name(song, sounds.instrument_name(inst, base), new)
        index = len(song.tracks) - 1
        win.select_track(index)
        n = len(song.tracks)
        win.changed(f"{new['name']}: a new track, {n} of {n}. Paste a loop on it, or play notes on it.")
    ui_plugins.with_gain(_Measure(win), clip["instrument"], base, made)
