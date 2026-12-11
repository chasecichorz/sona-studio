"""Sona Studio's window side of the MIDI tools: the hi-hat roll, note
generators, transformations, variations and the song's scale.

    miditools.py   what is done and said (no window, tested)
    scales.py      the song's scale, snapping, scale degrees

This file is only keys and questions. The window (sona-studio) makes one
MidiToolsUI and gives it keys first in Song. Every question can be heard
before it is applied ("Hear it", Alt+H): the change is made, the bars
round it play over and over, and it is taken back again unless it is
applied.

Keys in Song (not while Play notes is on: its letters play notes):
    D               a hi-hat roll (or any roll) on this track: choose it, hear it
    Shift+D         the last roll again, at the playhead, as it was chosen
    G               generate notes: a rhythm, a Euclidean rhythm, an
                    arpeggio, a chord progression, a melody or a bass line
    Shift+G         another take of the last notes generated (the one
                    before is taken back first)
    X               transform the part at the playhead (the marked bars of
                    it): transpose, scale steps, invert, reverse, longer,
                    shorter, legato, staccato, randomise, strum, velocity
                    shapes, snap to the scale, arpeggiate
    V               a variation of the part or groove at the playhead; V
                    again for the next one (the one before is taken back)
    Shift+K         the song's scale, snapping played notes to it, and
                    scale degrees in the Notes list

TODO(menu bar): when the menu bar's command registry (studio-menu-bar) is
in main, register these commands there too: COMMANDS below lists them.
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from . import miditools as M  # noqa: E402
from . import mixing, notes as note_words, scales  # noqa: E402
from .ui_time import labelled_combo, value_of  # noqa: E402

HEAR = 1

# (id, words, key) of each command, for the menu bar's registry.
COMMANDS = [
    ("midi-roll", "Hi-hat roll...", "D"),
    ("midi-roll-again", "The last roll again", "Shift+D"),
    ("midi-generate", "Generate notes...", "G"),
    ("midi-generate-again", "Another take of the generated notes", "Shift+G"),
    ("midi-transform", "Transform notes...", "X"),
    ("midi-variation", "A variation of the part", "V"),
    ("midi-scale", "Scale of the song...", "Shift+K"),
]


def _check(box, label, active):
    b = Gtk.CheckButton.new_with_mnemonic(label)
    b.set_active(bool(active))
    box.pack_start(b, False, False, 0)
    return b


class MidiToolsUI:
    def __init__(self, win):
        self.win = win
        self.last_roll = None           # the roll's choices, for Shift+D
        self.last_gen = None            # (choices, undo depth after it) for Shift+G
        self.last_variation = None      # (item start, track id, seed, undo depth after it)
        self.preview = None             # (undo depth before, song.changed before)

    # ----- keys -----
    def window_key(self, key, lower, ctrl, shift, alt, typing):
        win = self.win
        if ctrl or alt or typing or lower not in ("d", "g", "x", "v", "k"):
            return False
        if not win.focus_in(win.track_list) or win.midi.mode or win.midi.recording:
            return False
        if lower == "k":
            if not shift:
                return False            # K: recorded loops follow the key (the window's own)
            self.scale_dialog()
            return True
        if not self.notes_track():
            return True
        if lower == "d":
            if shift:
                self.roll_again()
            else:
                self.roll_dialog()
        elif lower == "g":
            if shift:
                self.generate_again()
            else:
                self.generate_dialog()
        elif lower == "x":
            self.transform_dialog()
        elif lower == "v" and not shift:
            self.vary()
        else:
            return False
        return True

    def notes_track(self):
        """True if the track the person is on can have notes (else said)."""
        win = self.win
        track = win.current_track()
        if track is None:
            win.say("The song is empty. Control+T makes a track.")
            return False
        if mixing.is_bus(track):
            win.say(f"{track['name']} is a bus: it has no notes of its own.")
            return False
        return True

    def marks(self):
        return self.win.loop_range

    # ----- hearing before applying -----
    def hear(self, apply, region):
        """Makes the change, plays the bars round it over and over."""
        win = self.win
        self.end_preview()
        song = win.song
        depth, was = len(song.undo_stack), song.changed
        _index, words = apply()
        if len(song.undo_stack) == depth:
            win.say(words)
            return
        self.preview = (depth, was)
        win.sync()
        a, b = region()
        m = song.meter
        a = m.bar_start_of(max(0.0, m.bar_start_of(a) - 0.001)) if a > 0 else 0.0
        b = max(b, a + 1.0)
        if win.engine is not None and win.engine_ok:
            win.engine.send("play", loop=[a, b], **{"from": a})
            win.say("Hearing it, round and round. Hear it again after a change, Apply keeps it, Cancel or "
                    "Escape takes it away.")

    def end_preview(self):
        win = self.win
        if self.preview is None:
            return
        depth, was = self.preview
        self.preview = None
        if win.engine is not None:
            win.engine.send("stop")
        song = win.song
        while len(song.undo_stack) > depth:
            song.undo()
            song.redo_stack.pop()
        song.changed = was
        win.sync()

    # ----- the roll -----
    def roll_dialog(self):
        win = self.win
        track = win.current_track()
        drums = M.parts.is_drums(track["sound"])
        s = dict(M.DEFAULT_ROLL, **(self.last_roll or {}))
        dialog = Gtk.Dialog(title=win.words("Hi-hat roll"), transient_for=win, modal=True)
        dialog.add_button("_Hear it", HEAR)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Apply", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        intro = Gtk.Label(label=win.words(
            f"A roll on {track['name']}. Choose a preset or each part of it; Hear it plays it with the song. "
            "With a pan sweep it goes on a track of its own, so only the roll moves across."), xalign=0)
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        preset = labelled_combo(g, 0, "_Preset:", "Preset",
                                [("", "As chosen below")] + [(p, w) for p, w, _s in M.PRESETS], "")
        rate = labelled_combo(g, 1, "_Rate:", "Rate", M.RATE_CHOICES, s["rate"])
        length = labelled_combo(g, 2, "_Length:", "Length", M.LENGTHS, s["length"])
        places = M.PLACES if self.marks() else M.PLACES[:2]
        place = labelled_combo(g, 3, "_Where:", "Where", places, s["place"])
        if drums:
            note = labelled_combo(g, 4, "_Drum:", "Drum", M.DRUMS, s.get("drum") or "hat")
        else:
            root, _sid = scales.of(win.song)
            flats = note_words.uses_flats(win.song.root, win.song.mode)
            pitches = [(root + 12 * (o + 1), note_words.note_name(root + 12 * (o + 1), flats)) for o in range(1, 6)]
            note = labelled_combo(g, 4, "N_ote:", "Note", pitches, s.get("pitch") or root + 60)
        vel = labelled_combo(g, 5, "_Velocity shape:", "Velocity shape", M.VELOCITIES, s["shape"])
        loud = labelled_combo(g, 6, "Loudes_t:", "Loudest", [(v, f"{v}") for v in (127, 115, 100, 85, 70)],
                              s.get("velocity", 100))
        ramp = labelled_combo(g, 7, "P_itch:", "Pitch",
                              [(r, "stays the same" if r == 0 else f"{'up' if r > 0 else 'down'} {abs(r)} semitones")
                               for r in M.PITCH_RAMPS], s.get("ramp", 0))
        sweep = labelled_combo(g, 8, "Pa_n sweep:", "Pan sweep", [(k, w) for k, w, _e in M.SWEEPS], s["sweep"])
        amount = labelled_combo(g, 9, "How _far to the side:", "How far to the side",
                                [(a, f"{a} percent") for a in M.AMOUNTS], s.get("amount", 80))
        own = _check(box, "_Separate track when it pans: only the roll moves across", s.get("own_track", True))
        replace = _check(box, "Repla_ce the same drum there" if drums else "Repla_ce the same note there",
                         s.get("replace", True))

        def use_preset(*_a):
            p = value_of(preset)
            if not p:
                return
            chosen = M.PRESET_BY_ID[p][1]
            for combo, key in ((rate, "rate"), (length, "length"), (vel, "shape"), (ramp, "ramp"),
                               (sweep, "sweep"), (amount, "amount"), (place, "place")):
                if chosen.get(key) in combo.values:
                    combo.set_active(combo.values.index(chosen[key]))
            if drums and chosen.get("drum") in note.values:
                note.set_active(note.values.index(chosen["drum"]))
        preset.connect("changed", use_preset)

        def chosen():
            out = {"rate": value_of(rate), "length": value_of(length), "place": value_of(place),
                   "shape": value_of(vel), "velocity": value_of(loud), "ramp": value_of(ramp),
                   "sweep": value_of(sweep), "amount": value_of(amount), "own_track": own.get_active(),
                   "replace": replace.get_active()}
            if drums:
                out["drum"], out["pitch"] = value_of(note), None
            else:
                out["drum"], out["pitch"] = None, value_of(note)
            return out
        dialog.show_all()
        preset.grab_focus()
        self.run(dialog, lambda: self.apply_roll(chosen()), lambda: self.roll_region(chosen()),
                 "No roll was made.", keep=lambda: setattr(self, "last_roll", chosen()))

    def roll_region(self, s):
        win = self.win
        song = win.song
        if s["place"] == "marked" and self.marks():
            return self.marks()
        if s["place"] == "end":
            return M.end_span(song, win.playhead, s)
        return win.playhead, win.playhead + M.roll_length(song, s, win.playhead)

    def apply_roll(self, s):
        win = self.win
        return M.apply_roll(win.song, win.track_index, win.playhead, self.marks(), s)

    def roll_again(self):
        win = self.win
        s = self.last_roll or dict(M.DEFAULT_ROLL)
        index, words = self.apply_roll(s)
        if index is not None:
            win.select_track(win.track_index)
        win.changed(words)

    def run(self, dialog, apply, region, nothing, keep=None):
        """Runs a question with Hear it: applies, previews or takes back."""
        win = self.win
        while True:
            answer = dialog.run()
            if answer == HEAR:
                self.hear(apply, region)
                continue
            break
        self.end_preview()
        if answer != Gtk.ResponseType.OK:
            dialog.destroy()
            win.say(nothing, log=False)
            return None
        if keep is not None:
            keep()
        index, words = apply()          # (while the choices are still there to read)
        dialog.destroy()
        win.changed(words)
        return index

    # ----- generators -----
    def generate_dialog(self):
        win = self.win
        track = win.current_track()
        drums = M.parts.is_drums(track["sound"])
        last = dict(M.DEFAULT_GEN, **((self.last_gen or ({}, 0))[0]))
        if drums and last["kind"] not in ("rhythm", "euclid"):
            last["kind"] = "rhythm"
        dialog = Gtk.Dialog(title=win.words("Generate notes"), transient_for=win, modal=True)
        dialog.add_button("_Hear it", HEAR)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Generate", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        where = "the marked bars" if self.marks() else "the bar of the playhead on"
        intro = Gtk.Label(label=win.words(
            f"Notes for {track['name']}, in {where}, in {scales.song_words(win.song)}. The same take number "
            "makes the same notes; Shift+G in Song makes another take."), xalign=0)
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        kinds = [(k, w) for k, w in M.GENERATORS if not drums or k in ("rhythm", "euclid")]
        kind = labelled_combo(g, 0, "_What:", "What", kinds, last["kind"])
        bars = labelled_combo(g, 1, "_Bars:", "Bars", [(1, "1 bar"), (2, "2 bars"), (4, "4 bars"), (8, "8 bars")],
                              last["bars"])
        bars.set_sensitive(not self.marks())
        take = labelled_combo(g, 2, "Ta_ke:", "Take", [(n, f"take {n}") for n in range(1, 31)], last["seed"])
        density = labelled_combo(g, 3, "_Density:", "Density", M.DENSITIES, last["density"])
        sync = labelled_combo(g, 4, "S_yncopation:", "Syncopation", [(v, f"{v} percent") for v in (0, 15, 30, 50, 70)],
                              last["syncopation"])
        hits = labelled_combo(g, 5, "H_its:", "Hits", [(n, f"{n} hits") for n in range(1, 17)], last["hits"])
        steps = labelled_combo(g, 6, "_Steps:", "Steps", [(n, f"{n} steps") for n in (4, 5, 6, 7, 8, 9, 10, 12, 16)],
                               last["steps"])
        rotate = labelled_combo(g, 7, "Ro_tate:", "Rotate", [(n, f"by {n}") for n in range(0, 16)], last["rotate"])
        step = labelled_combo(g, 8, "Ste_p length:", "Step length",
                              [(0.5, "eighth notes"), (0.25, "sixteenth notes"), (1 / 6, "sixteenth-note triplets"),
                               (0.125, "thirty-second notes")], last["step"])
        if drums:
            note = labelled_combo(g, 9, "D_rum:", "Drum", M.DRUMS, last.get("drum") or "hat")
        else:
            note = None
        mood = labelled_combo(g, 10, "_Mood:", "Mood", [(m, w) for m, w, _p in M.MOODS], last["mood"])
        rhythm = labelled_combo(g, 11, "_Chord rhythm:", "Chord rhythm", M.CHORD_RHYTHMS, last["rhythm"])
        style = labelled_combo(g, 12, "Arpeggio _order:", "Arpeggio order", M.ARP_STYLES, last["style"])
        rate = labelled_combo(g, 13, "Arpeggio r_ate:", "Arpeggio rate", [(r, w) for r, w, _b in M.RATES],
                              last["rate"])
        octs = labelled_combo(g, 14, "Octa_ves:", "Octaves", [(n, f"{n}") for n in (1, 2, 3)], last["octaves"])
        gate = labelled_combo(g, 15, "Gat_e:", "Gate", [(v, f"{v} percent of each step") for v in (100, 80, 50, 25)],
                              last["gate"])
        bass = labelled_combo(g, 16, "Bass _feel:", "Bass feel", M.BASS_STYLES, last["bass"])
        phrase = labelled_combo(g, 17, "Phrase le_ngth:", "Phrase length", [(1, "1 bar"), (2, "2 bars"), (4, "4 bars")],
                                last["phrase"])
        replace = _check(box, "Rep_lace the notes there", last.get("replace", True))
        uses = {"rhythm": (density, sync, step, note), "euclid": (hits, steps, rotate, step, note),
                "arpeggio": (mood, style, rate, octs, gate), "chords": (mood, rhythm), "melody": (mood, density, phrase),
                "bass": (mood, bass)}

        def show(*_a):
            k = value_of(kind)
            for w in (density, sync, hits, steps, rotate, step, note, mood, rhythm, style, rate, octs, gate, bass,
                      phrase):
                if w is not None:
                    w.set_sensitive(w in uses.get(k, ()))
        kind.connect("changed", show)
        show()

        def chosen():
            out = {"kind": value_of(kind), "bars": value_of(bars), "seed": value_of(take),
                   "density": value_of(density), "syncopation": value_of(sync), "hits": value_of(hits),
                   "steps": value_of(steps), "rotate": value_of(rotate), "step": value_of(step),
                   "mood": value_of(mood), "rhythm": value_of(rhythm), "style": value_of(style),
                   "rate": value_of(rate), "octaves": value_of(octs), "gate": value_of(gate),
                   "bass": value_of(bass), "phrase": value_of(phrase), "replace": replace.get_active()}
            if note is not None:
                out["drum"] = value_of(note)
            return out
        dialog.show_all()
        kind.grab_focus()
        song = win.song
        depth = len(song.undo_stack)
        self.run(dialog, lambda: self.apply_gen(chosen()), lambda: self.gen_region(chosen()),
                 "Nothing was generated.")
        if len(song.undo_stack) > depth and song.undo_stack[-1][0].startswith("generate"):
            self.last_gen = (self.gen_kept, len(song.undo_stack))

    def gen_region(self, o):
        win = self.win
        if self.marks():
            return self.marks()
        m = win.song.meter
        start = m.bar_start_of(win.playhead)
        return start, m.bars_from(start, int(o["bars"]))

    def apply_gen(self, o):
        win = self.win
        self.gen_kept = dict(o)
        return M.generate(win.song, win.track_index, win.playhead, self.marks(), o)

    def generate_again(self):
        win = self.win
        song = win.song
        if self.last_gen is None:
            self.generate_dialog()
            return
        o, depth = self.last_gen
        o = dict(o, seed=int(o["seed"]) % 99 + 1)
        if len(song.undo_stack) == depth and song.undo_stack[-1][0].startswith("generate"):
            song.undo()
            song.redo_stack.clear()
        _index, words = self.apply_gen(o)
        self.last_gen = (o, len(song.undo_stack))
        win.changed(words)

    # ----- transformations -----
    def transform_dialog(self):
        win = self.win
        dialog = Gtk.Dialog(title=win.words("Transform notes"), transient_for=win, modal=True)
        dialog.add_button("_Hear it", HEAR)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_Apply", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        intro = Gtk.Label(label=win.words(
            "Change the notes of the part at the playhead (only the marked bars of it, when bars are marked)."),
            xalign=0)
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        last = getattr(self, "last_transform", {"op": "transpose"})
        op = labelled_combo(g, 0, "_Transformation:", "Transformation", M.TRANSFORMS, last["op"])
        semis = labelled_combo(g, 1, "_Semitones:", "Semitones",
                               [(n, f"{'up' if n > 0 else 'down'} {abs(n)}") for n in
                                (12, 7, 5, 4, 3, 2, 1, -1, -2, -3, -4, -5, -7, -12)], last.get("semitones", 12))
        steps = labelled_combo(g, 2, "Scale st_eps:", "Scale steps",
                               [(n, f"{'up' if n > 0 else 'down'} {abs(n)}") for n in (1, 2, 3, 4, 7, -1, -2, -3, -4, -7)],
                               last.get("steps", 1))
        ticks = labelled_combo(g, 3, "Strum spa_cing:", "Strum spacing",
                               [(n, f"{n} ticks") for n in (10, 20, 30, 60, 120)], last.get("ticks", 30))
        low = labelled_combo(g, 4, "Velocity _from:", "Velocity from", [(v, f"{v}") for v in (20, 40, 50, 64, 80)],
                             last.get("low", 50))
        high = labelled_combo(g, 5, "Velocity _up to:", "Velocity up to", [(v, f"{v}") for v in (127, 115, 100, 90)],
                              last.get("high", 115))
        vel = labelled_combo(g, 6, "Randomise _velocity:", "Randomise velocity",
                             [(v, f"up to {v}") for v in (4, 8, 12, 20, 30)], last.get("velocity", 12))
        tim = labelled_combo(g, 7, "Randomise t_iming:", "Randomise timing",
                             [(v, f"up to {v} ticks") for v in (0, 5, 10, 20, 40)], last.get("rticks", 20))
        style = labelled_combo(g, 8, "Arpeggio _order:", "Arpeggio order", M.ARP_STYLES, last.get("style", "up"))
        rate = labelled_combo(g, 9, "Arpeggio _rate:", "Arpeggio rate", [(r, w) for r, w, _b in M.RATES],
                              last.get("rate", "1/16"))
        take = labelled_combo(g, 10, "Ta_ke:", "Take", [(n, f"take {n}") for n in range(1, 31)], last.get("seed", 1))
        uses = {"transpose": (semis,), "scale-steps": (steps,), "strum-up": (ticks,), "strum-down": (ticks,),
                "crescendo": (low, high), "decrescendo": (low, high), "swell": (low, high),
                "randomise": (vel, tim, take), "arpeggiate": (style, rate, take)}

        def show(*_a):
            k = value_of(op)
            for w in (semis, steps, ticks, low, high, vel, tim, style, rate, take):
                w.set_sensitive(w in uses.get(k, ()))
        op.connect("changed", show)
        show()

        def chosen():
            return {"op": value_of(op), "semitones": value_of(semis), "steps": value_of(steps),
                    "ticks": value_of(ticks) if value_of(op).startswith("strum") else value_of(tim),
                    "rticks": value_of(tim), "low": value_of(low), "high": value_of(high),
                    "velocity": value_of(vel), "style": value_of(style), "rate": value_of(rate),
                    "seed": value_of(take)}

        def apply():
            c = chosen()
            depth = len(win.song.undo_stack)
            words = M.transform(win.song, win.track_index, win.playhead, self.marks(), c["op"], c)
            return (win.track_index if len(win.song.undo_stack) > depth else None), words

        def region():
            item = win.song.item_at(win.current_track(), win.playhead)
            if item is None:
                return win.playhead, win.playhead + 4
            return item["start"], win.song.item_end(item)
        dialog.show_all()
        op.grab_focus()
        self.run(dialog, apply, region, "Nothing was changed.",
                 keep=lambda: setattr(self, "last_transform", chosen()))

    # ----- variations -----
    def vary(self):
        win = self.win
        song = win.song
        track = win.current_track()
        seed = 1
        lv = self.last_variation
        if lv and lv[0] == (track["id"], win.playhead) and len(song.undo_stack) == lv[2] \
                and song.undo_stack and song.undo_stack[-1][0].startswith("variation"):
            song.undo()                 # the one before is taken back: each take is from the same notes
            song.redo_stack.clear()
            seed = lv[1] + 1
        words = M.variation(song, win.track_index, win.playhead, self.marks(), seed)
        if song.undo_stack and song.undo_stack[-1][0].startswith("variation"):
            self.last_variation = ((track["id"], win.playhead), seed, len(song.undo_stack))
        win.changed(words)

    # ----- the scale -----
    def scale_dialog(self):
        win = self.win
        song = win.song
        s = scales.settings(song)
        root, sid = scales.of(song)
        flats = note_words.uses_flats(song.root, song.mode)
        key = note_words.pitch_name(root, flats)
        dialog = Gtk.Dialog(title=win.words("Scale of the song"), transient_for=win, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "_OK", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(6)
        box.set_border_width(8)
        intro = Gtk.Label(label=win.words(
            f"The scale on {key} (the key's root; the Key box changes it). Generated notes follow it; "
            "transformations can move notes by its steps."), xalign=0)
        intro.set_line_wrap(True)
        box.pack_start(intro, False, False, 0)
        g = Gtk.Grid(row_spacing=6, column_spacing=6)
        box.pack_start(g, False, False, 0)
        scale = labelled_combo(g, 0, "_Scale:", "Scale", [(i, f"{key} {w}") for i, w, _s in scales.SCALES], sid)
        snap = _check(box, "S_nap the notes I play with Play notes to the scale", s["snap"])
        degrees = _check(box, "Say scale _degrees in the Notes list", s["degrees"])
        dialog.show_all()
        scale.grab_focus()
        answer = dialog.run()
        chosen = (value_of(scale), snap.get_active(), degrees.get_active())
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            win.say("The scale stays as it was.", log=False)
            return
        win.changed(scales.choose(song, chosen[0], chosen[1], chosen[2]))

    # ----- menus -----
    def add_to_track_menu(self, item, notes):
        item("Hi-hat roll... (D)", self.roll_dialog, notes)
        item("The last roll again (Shift+D)", self.roll_again, notes and self.last_roll is not None)
        item("Generate notes... (G)", self.generate_dialog, notes)
        item("Transform notes... (X)", self.transform_dialog, notes)
        item("A variation (V)", self.vary, notes)
        item("Scale of the song... (Shift+K)", self.scale_dialog, True)
