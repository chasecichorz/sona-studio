"""Sona Studio's window side of micro edits: the nudge amount, positions as
bars, beats and ticks, and the keys that move a clip, slip what is inside
it and trim its ends by the nudge amount. What is done and said is worked
out in clips.py and ticks.py, which have no window, so the tests try them.

Keys:

  In Song
    Comma, Period               the clip at the playhead earlier, later by
                                the nudge amount
    Shift+Comma, Shift+Period   slip: what is inside the clip earlier,
                                later; the clip stays where it is
    Control+Comma, Control+Period
                                trim the clip's start earlier, later
    Control+Shift+Comma, Control+Shift+Period
                                trim the clip's end earlier, later
    Alt+Comma, Alt+Period       the nudge amount coarser, finer: a beat,
                                half, a quarter, an eighth, a sixteenth of
                                a beat, 10 ticks, 1 tick
    Slash                       the playhead and the clip there, exactly,
                                and the nudge amount
    Alt+Slash                   positions as bars, beats and ticks, on or
                                off

  In the Notes window (F2)
    Shift+Left, Shift+Right     the note earlier, later by the nudge amount
    Shift+L, Shift+S            the note longer, shorter by it
    G                           put the note at a place typed as
                                bar.beat.tick
    Alt+Comma, Alt+Period, Slash, Alt+Slash  as in Song

The nudge amount and positions as bars, beats and ticks are the person's,
kept for every song (ticks.py).
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from . import clips, ticks  # noqa: E402

COMMA = ("comma", "less")
PERIOD = ("period", "greater")


def which(key):
    """-1 for Comma (earlier), 1 for Period (later), 0 for Slash, None."""
    if key in COMMA:
        return -1
    if key in PERIOD:
        return 1
    if key in ("slash", "question", "KP_Divide"):
        return 0
    return None


class NudgeUI:
    def __init__(self, win):
        self.win = win
        ticks.load()

    # ----- the settings -----
    def step_amount(self, direction):
        words = ticks.step_nudge(direction)
        ticks.save()
        return words

    def toggle_bbt(self):
        ticks.set_bbt(not ticks.bbt_on())
        ticks.save()
        if ticks.bbt_on():
            return ("Positions as bars, beats and ticks: on. The playhead is at "
                    f"{ticks.bbt_words(self.win.playhead, self.win.song.meter)}.")
        return "Positions as bars, beats and ticks: off."

    def set_amount(self, name):
        ticks.set_nudge(name)
        ticks.save()
        self.win.say(f"Nudge: {ticks.nudge_words()}.")

    # ----- keys in Song -----
    def track_key(self, key, ctrl, shift, alt):
        """A key in Song. True if dealt with."""
        d = which(key)
        if d is None:
            return False
        win = self.win
        if alt and not ctrl:
            if d == 0:
                win.say(self.toggle_bbt())
            else:
                win.say(self.step_amount(d))
            return True
        if d == 0:
            if ctrl:
                return False
            win.say(clips.exact_words(win.song, win.track_index, win.playhead), log=False)
            return True
        if win.midi.recording or win.mic.recording:
            win.say("Recording. Space stops it.", log=False)
            return True
        if ctrl:
            new, words = clips.trim(win.song, win.track_index, win.playhead, "end" if shift else "start", d)
        elif shift:
            words = clips.slip(win.song, win.track_index, win.playhead, d)
            new = win.playhead if words.startswith("Inside ") else None
        else:
            new, words = clips.move_by(win.song, win.track_index, win.playhead, d)
        if new is None:
            win.say(words)
            return True
        win.playhead = float(new)
        win.changed(words)
        win.audioedit.hear_clip(end=ctrl and shift)     # the change heard (ui_audioedit.py)
        return True

    # ----- the menus -----
    def fill_song_menu(self, menu):
        def item(label, action, into=menu):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _m: action())
            into.append(mi)

        top = Gtk.MenuItem(label=f"Nudge amount, now {ticks.nudge_words()} (Alt+Comma, Alt+Period)")
        inner = Gtk.Menu()
        for name, _beats, words in ticks.NUDGES:
            label = words[0].upper() + words[1:] + (" (now)" if name == ticks.nudge_name() else "")
            item(label, lambda n=name: self.set_amount(n), inner)
        top.set_submenu(inner)
        menu.append(top)
        item(f"Positions as bars, beats and ticks: {'on' if ticks.bbt_on() else 'off'} (Alt+Slash)",
             lambda: self.win.say(self.toggle_bbt()))
        item("Where exactly: the playhead and the clip there (Slash)",
             lambda: self.win.say(clips.exact_words(self.win.song, self.win.track_index, self.win.playhead)))
        menu.append(Gtk.SeparatorMenuItem())

    def fill_clip_menu(self, menu, item):
        """The clip's menu (ui_edit.fill_clip_menu): the micro edits."""
        win = self.win
        amount = ticks.nudge_amount(win.song, win.playhead)[1]

        def run(fn):
            def go():
                result = fn()
                new, words = result if isinstance(result, tuple) else (
                    win.playhead if result.startswith("Inside ") else None, result)
                if new is None:
                    win.say(words)
                    return
                win.playhead = float(new)
                win.changed(words)
            return go

        s, t = win.song, win.track_index
        item(f"{amount} earlier (Comma)", run(lambda: clips.move_by(s, t, win.playhead, -1)))
        item(f"{amount} later (Period)", run(lambda: clips.move_by(s, t, win.playhead, 1)))
        item(f"Slip inside, {amount} earlier (Shift+Comma)", run(lambda: clips.slip(s, t, win.playhead, -1)))
        item(f"Slip inside, {amount} later (Shift+Period)", run(lambda: clips.slip(s, t, win.playhead, 1)))
        item(f"Start {amount} earlier (Control+Comma)", run(lambda: clips.trim(s, t, win.playhead, "start", -1)))
        item(f"Start {amount} later (Control+Period)", run(lambda: clips.trim(s, t, win.playhead, "start", 1)))
        item(f"End {amount} earlier (Control+Shift+Comma)", run(lambda: clips.trim(s, t, win.playhead, "end", -1)))
        item(f"End {amount} later (Control+Shift+Period)", run(lambda: clips.trim(s, t, win.playhead, "end", 1)))

    # ----- the Notes window -----
    def notes_key(self, notes_window, key, shift, alt):
        """A key in the Notes window (ui_midi.NotesWindow). True if dealt
        with."""
        d = which(key)
        if alt:
            if d is None:
                return False
            notes_window.say(self.toggle_bbt() if d == 0 else self.step_amount(d))
            if d == 0:
                notes_window.refresh_lines()
            return True
        edit = notes_window.edit
        if d == 0:
            note = edit.current()
            where = ticks.fine_words(edit.start + note["beat"], True, self.win.song.meter) if note else "No notes"
            notes_window.say(f"{where}. Nudge: {ticks.nudge_words()}.")
            return True
        if not shift:
            return False
        if key in ("Left", "Right", "KP_Left", "KP_Right"):
            notes_window.changed(edit.nudge(ticks.nudge_beats() * (1 if key.endswith("Right") else -1)), hear=False)
            return True
        if key in ("L", "S", "l", "s"):
            notes_window.changed(edit.stretch(ticks.nudge_beats() * (1 if key.lower() == "l" else -1)))
            return True
        return False

    def ask_place(self, notes_window):
        """G in the Notes window: the note at a place typed as bar.beat.tick."""
        edit = notes_window.edit
        note = edit.current()
        if note is None:
            notes_window.say("There are no notes.")
            return
        m = self.win.song.meter
        dialog = Gtk.Dialog(title="Put the note at", transient_for=notes_window.dialog, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(8)
        label = Gtk.Label(label="Place, as bar.beat.tick (960 ticks to a quarter note; the beat is the time "
                                "signature's bottom note), like 5.2.480:", xalign=0)
        label.set_line_wrap(True)
        entry = Gtk.Entry()
        entry.set_text(".".join(str(n) for n in ticks.bbt(edit.start + note["beat"], m)))
        entry.set_activates_default(True)
        entry.get_accessible().set_name("Place, as bar.beat.tick")
        label.set_mnemonic_widget(entry)
        box.pack_start(label, False, False, 0)
        box.pack_start(entry, False, False, 4)
        dialog.show_all()
        entry.grab_focus()
        answer = dialog.run()
        text = entry.get_text()
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            notes_window.say("Not moved.")
            return
        place = ticks.parse(text, m)
        if place is None:
            notes_window.say(f"{text} is not a place: type bar, beat and tick, like 5.2.480.")
            return
        notes_window.changed(edit.put_at(place - edit.start), hear=False)
