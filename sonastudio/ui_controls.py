"""The window's side of MIDI controls: learning a knob for a setting (L in
the Settings window), the MIDI controls window (Control+Shift+M) with the
buttons for play and stop, record, the click and go to the start, and
what happens when a knob is turned or a button pressed.

The window (sona-studio) makes one ControlsUI and calls it from a few
places: keys first, engine events, and after the song was sent to the
engine. What a control is, what it turns and the words for it are in
controls.py, which has no window, so the tests can try it; the engine's
side is engine/controls.h.
"""

import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import controls, ui_midifile, ui_plugins  # noqa: E402

# For the tests of the window only: with this set, F6 to F8 stand in for
# the knobs and buttons of a MIDI controller that is not there (test_key).
TESTING = bool(os.environ.get("SONA_STUDIO_TEST_MIDI"))

CONTROLS_KEYS = """MIDI controls: the knobs and buttons of a MIDI controller.
Tab moves between Buttons for every song and Knobs in this song.
In Buttons for every song:
Enter                learn the button for this line: then press it on your
                     controller (a button, a pad or a key)
Delete               take the button away
In Knobs in this song:
Enter, Delete        take the knob away from its setting
Escape               stop learning; or close
A knob or slider is given a setting in the settings of a sound or an
effect: L on the setting, then move the knob."""


class ControlsUI:
    def __init__(self, win, folder):
        self.win = win
        self.folder = folder            # gives the folder songs are kept in (Music, Sona Studio)
        self.program = controls.Program(controls.program_path())
        self.learning = None            # {"what", "done", "owner"} while a control is being learned
        self.once = False
        self.window = None              # the MIDI controls window, while it is open
        self.missing = set()            # knobs whose setting the engine did not find (their ids)

    # ----- the engine -----
    def engine(self):
        win = self.win
        engine = getattr(win, "engine", None)
        return engine if engine is not None and win.engine_ok else None

    def sync(self):
        """Tells the engine every knob and button that has a job (after
        the song was sent, and whenever one changes)."""
        engine = self.engine()
        if engine is None:
            return

        def told(msg):
            # (And the knobs of a plugin that is switched off because it
            # crashed, which the engine was not given: guard.py.)
            self.missing = set(msg.get("unresolved") or []) | set(controls.set_aside(self.win.song))
            if self.window is not None:
                self.window.show_knobs(keep=True)
        # While automation is recorded, every move of a knob is told
        # (ui_mix.py), not only where it stopped.
        mix = getattr(self.win, "mix", None)
        engine.send("controls", told, bindings=controls.engine_bindings(self.win.song, self.program),
                    moves=bool(mix and mix.wants_moves()))

    def on_event(self, msg):
        """News from the engine. True if it was about controls."""
        event = msg.get("event")
        if event == "learned":
            self.learned(msg)
        elif event == "control":
            self.knob_stopped(msg)
        elif event == "control_action":
            self.do(msg.get("action"))
        else:
            return False
        return True

    # ----- keys in the main window -----
    def key_press(self, key, lower, ctrl, shift, typing):
        """Called first for every key in the main window. True if it was
        dealt with here."""
        win = self.win
        if TESTING and not ctrl and self.test_key(key, shift):
            return True
        if not (ctrl and shift) or win.midi.recording:
            return False
        if lower == "m":
            self.open()
        elif lower == "o":
            ui_midifile.import_file(win, self.folder())     # a MIDI file into this song
        elif lower == "e":
            ui_midifile.export_song(win, self.folder())     # the song as a MIDI file
        else:
            return False
        return True

    def test_key(self, key, shift):
        """Tests only: F7 turns knob 74 of a made-up controller up (with
        Shift: down), F8 presses and lets go its button 41 (with Shift:
        turns knob 75), F6 presses its Play button, which sends MIDI
        Machine Control (with Shift: Stop)."""
        if key in ("F9", "F10", "F11", "F12"):
            return self.win.midi.test_key(key, shift)       # the made-up keyboard itself (ui_midi.py)
        engine = self.engine()
        if engine is None or key not in ("F6", "F7", "F8"):
            return False
        if key == "F7":
            engine.send("midi_test", message=[0xB0, 74, 25 if shift else 100])
        elif key == "F8" and shift:
            engine.send("midi_test", message=[0xB0, 75, 64])
        elif key == "F8":
            engine.send("midi_test", message=[0xB0, 41, 127])
            engine.send("midi_test", message=[0xB0, 41, 0])
        else:
            engine.send("midi_test", message=[0xF0, 0x7F, 0x7F, 0x06, 0x01 if shift else 0x02, 0xF7])
        return True

    # ----- learning -----
    def can_learn(self, say):
        if self.engine() is None:
            say("The sound engine is not running.")
            return False
        if not self.win.midi.keyboards:
            say("No MIDI controller is connected. Plug one in, then try again.")
            return False
        return True

    def start_learning(self, what, done, owner):
        """The next control moved ("knob") or pressed ("button") is given
        to done(control, raw message). owner: the window it is for."""
        engine = self.engine()
        if engine is None:
            return
        self.learning = {"what": what, "done": done, "owner": owner}
        engine.send("learn", on=True, what=what)

    def stop_learning(self, words=None, say=None):
        if self.learning is None:
            return False
        self.learning = None
        engine = self.engine()
        if engine is not None:
            engine.send("learn", on=False)
        if words:
            (say or self.win.say)(words, log=False)
        return True

    def learned(self, msg):
        learning, self.learning = self.learning, None
        if learning is not None:
            learning["done"](controls.read_source(msg), msg)
        # The engine holds the control back until it is told what it is for.
        self.sync()

    # ----- the Settings window (ui_plugins.SettingsDialog calls these) -----
    def suffix(self, where, p):
        """Added to a setting's line: ', knob 74' when a knob turns it."""
        return controls.suffix(self.win.song, where, p.get("id")) if p.get("id") else ""

    def settings_key(self, dialog, key, ctrl, shift):
        """A key in the Settings window. True if it was dealt with here:
        L learns a knob for the setting (or takes it away), Shift+Delete
        takes it away, Escape stops learning."""
        if TESTING and not ctrl and self.test_key(key, shift):
            return True
        mine = self.learning is not None and self.learning["owner"] is dialog
        if mine and key == "Escape":
            self.stop_learning("Nothing was learned.", dialog.say)
            return True
        if ctrl or not dialog.inside(dialog.list):
            return False
        if key in ("l", "L"):
            if mine:
                self.stop_learning("Nothing was learned.", dialog.say)
            else:
                self.learn_setting(dialog)
            return True
        if key in ("Delete", "KP_Delete") and shift:
            self.unbind_setting(dialog)
            return True
        return False

    def refresh_settings(self, dialog):
        """The lines of the Settings window, after a knob came or went."""
        for row in dialog.list.get_children():
            p = dialog.params.get(row.item)
            if p is not None:
                dialog.set_row_text(row, dialog.words(p))

    def unbind_setting(self, dialog):
        n = dialog.current()
        p = dialog.params.get(n)
        if p is None:
            dialog.say("Choose a setting first.")
            return
        bound = controls.find_setting(self.win.song, dialog.where, p.get("id"))
        if bound is None:
            dialog.say(f"No knob is set for {p['name']}. L learns one.", log=False)
            return
        self.win.changed(controls.unbind(self.win.song, dialog.where, bound))
        self.refresh_settings(dialog)

    def learn_setting(self, dialog):
        win = self.win
        n = dialog.current()
        p = dialog.params.get(n)
        if p is None:
            dialog.say("Choose a setting first.")
            return
        if not p.get("id"):
            dialog.say("This setting can't be given a knob.")
            return
        if controls.find_setting(win.song, dialog.where, p["id"]) is not None:
            self.unbind_setting(dialog)     # L again takes the knob away
            return
        if not self.can_learn(dialog.say):
            return

        def moved_on(_list, row):
            # Another setting was chosen: the knob was meant for the one before.
            if not dialog.filling and row is not None and row.item != n:
                stop()
                self.stop_learning("Nothing was learned.", dialog.say)

        def stop(*_a):
            for handler in handlers:
                if dialog.list.handler_is_connected(handler):
                    dialog.list.disconnect(handler)
            handlers.clear()

        def closed(*_a):
            stop()
            if self.learning is not None and self.learning["owner"] is dialog:
                self.stop_learning()

        def done(source, _msg):
            stop()
            if source is None or source["kind"] != "cc":
                dialog.say("That was not a knob or a slider. Nothing was learned.")
                return
            action = self.program.find(source)
            if action is not None:
                dialog.say(f"{controls.control_words(source, button=True, capital=True)} is the button for "
                           f"{controls.ACTION_NAMES[action]} in every song, so it was not taken. Move another knob, "
                           f"or take that button away in MIDI controls, Control+Shift+M.")
                return
            kind = controls.knob_kind(_msg.get("values") or [_msg.get("value")])
            if kind:
                source["mode"] = kind       # an endless knob (a rotary encoder): it turns from where it is
            win.changed(controls.bind(win.song, dialog.where, p, source))
            self.refresh_settings(dialog)

        handlers = [dialog.list.connect("row-selected", moved_on)]
        dialog.connect("destroy", closed)
        self.start_learning("knob", done, dialog)
        dialog.say("Move a knob or a slider on your MIDI controller (an endless knob: turn it a few clicks). "
                   "Escape cancels.", log=False)

    # ----- a knob was turned -----
    def where_of(self, msg):
        """What the engine's news is about, as controls.py names it."""
        song = self.win.song
        track, effect = msg.get("track") or "", msg.get("effect") or ""
        index = next((i for i, t in enumerate(song.tracks) if t["id"] == track), None)
        if track and index is None:
            return None
        where = ("effect", index, effect) if effect else (("track", index) if track else None)
        return where if where is not None and controls.holder(song, where) is not None else None

    def knob_stopped(self, msg):
        """A knob that turns a setting has stopped moving for a moment:
        the setting is said, once, and kept with the song."""
        win = self.win
        win.say(f"{msg.get('name', 'Setting')}: {msg.get('text', '')}", log=False)
        where = self.where_of(msg)
        if where is None:
            return
        target, _name = ui_plugins.target_of(win, where)
        dialog = win.plugin_window
        if isinstance(dialog, ui_plugins.SettingsDialog) and dialog.target == target:
            # Its Settings window is open: the line follows, and the window
            # keeps the settings when it closes.
            dialog.took({"n": msg.get("n"), "text": msg.get("text"), "value": msg.get("value"), "changed": True})
            return
        engine = self.engine()
        if engine is None:
            return

        def keep(st):
            if st.get("ok") and st.get("state") and controls.keep_knob_state(win.song, where, st["state"]):
                win.update_status()
        engine.send("plugin_state", keep, **target)

    # ----- a button was pressed -----
    def dialog_open(self):
        """Whether a window of ours other than the main one has the keys."""
        grab = Gtk.grab_get_current()
        return grab is not None and grab.get_toplevel() is not self.win

    def do(self, action):
        """What a button of the controller does: what the key for it
        would. "play" and "stop" (controllers that send the standard
        messages have a button for each) only do that."""
        win = self.win
        mic = getattr(win, "mic", None)
        if mic is not None and (mic.recording or mic.starting):
            # The microphone is recording (ui_mic.py): Record, Stop and
            # Play/stop end that, the click still works, and nothing else
            # happens (a recording of notes started now would end it).
            if action == "click":
                win.toggle_click()
            elif action in ("record", "stop", "play_stop") and mic.recording:
                mic.stop_recording()
            return
        if action == "click":
            win.toggle_click()
        elif action == "start":
            if not win.midi.recording:
                win.move_playhead(0.0)
        elif action == "record":
            if win.midi.recording:
                win.midi.stop_recording()
            elif self.dialog_open():
                win.say("Close this window first, then record.")
            else:
                win.midi.start_recording()
        elif action in ("play_stop", "play", "stop"):
            if win.midi.recording:
                if action != "play":
                    win.midi.stop_recording()
                return
            if win.auditioning or win.audition_timer:
                win.stop_audition()
                if action != "play":
                    return
            if win.playing:
                if action != "play":
                    win.say_too_loud()
                    win.stop()
            elif action != "stop":
                win.loud_said = win.loud_told = False
                win.loud_since = None
                win.loud_skip = 0
                win.play()

    # ----- the MIDI controls window -----
    def open(self):
        win = self.win
        if self.window is not None:
            return
        dialog = ControlsDialog(self)
        self.window = dialog
        hint = "" if self.once else (" Tab moves between the buttons for every song and the knobs in this song. "
                                     "F1 says the keys.")
        self.once = True
        first = dialog.button_list.get_row_at_index(0)
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        n = len(controls.every(win.song))
        win.say(f"MIDI controls: {len(self.program.actions)} of {len(controls.ACTIONS)} buttons set, "
                f"{n} knob{'s' if n != 1 else ''} in this song.{hint}", log=False)
        try:
            ui_plugins.run(win, dialog)
        finally:
            self.window = None
            self.stop_learning()


class ControlsDialog(ui_plugins.Window):
    KEYS = CONTROLS_KEYS

    def __init__(self, ui):
        super().__init__(ui.win, "MIDI controls", 620, 460)
        self.ui = ui
        self.button_list = self.make_list("Buttons for every song", activated=lambda _r: self.learn())
        self.box.pack_start(self.titled("_Buttons for every song", self.button_list), True, True, 0)
        self.knob_list = self.make_list("Knobs in this song", activated=lambda _r: self.remove_knob())
        self.box.pack_start(self.titled("_Knobs in this song", self.knob_list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.learn_button = self.button("_Learn the button", self.learn)
        self.away_button = self.button("Take _away", self.take_away)
        self.close_button = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        for b in (self.learn_button, self.away_button, self.close_button):
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.stops = [self.button_list, self.knob_list, self.learn_button, self.away_button, self.close_button]
        self.last_list = self.button_list
        self.connect("set-focus", self.on_focus)
        self.show_buttons()
        self.show_knobs()

    # ----- the lists -----
    def on_focus(self, _win, widget):
        for lb in (self.button_list, self.knob_list):
            w = widget
            while w is not None:
                if w is lb:
                    self.last_list = lb
                    return
                w = w.get_parent()

    def show_buttons(self, at=None):
        program = self.ui.program
        had_focus = self.inside(self.button_list)
        rows = [(action, program.line(action)) for action, _name, _does in controls.ACTIONS]
        self.fill(self.button_list, rows)
        index = next((i for i, (action, _t) in enumerate(rows) if action == at), 0)
        self.select(self.button_list, index, focus=had_focus)

    def show_knobs(self, at=0, keep=False):
        had_focus = self.inside(self.knob_list)
        rows = controls.lines(self.win.song, self.ui.missing)
        if keep:
            # The same knobs, read again: the lines change, the place stays.
            now = self.knob_list.get_children()
            if not rows and len(now) == 1 and now[0].item is None:
                return
            if len(now) == len(rows) and all(r.item is not None and r.item[1] is item[1] for r, (item, _t) in zip(now, rows)):
                for row, (_item, text) in zip(now, rows):
                    self.set_row_text(row, text)
                return
            selected = self.knob_list.get_selected_row()
            at = selected.get_index() if selected is not None else 0
        if not rows:
            rows = [(None, "No knobs are set in this song. In the settings of a sound or an effect, L on a setting "
                           "learns one.")]
        self.fill(self.knob_list, rows)
        self.select(self.knob_list, min(at, len(rows) - 1), focus=had_focus)

    def current_action(self):
        row = self.button_list.get_selected_row()
        return row.item if row is not None else None

    # ----- buttons for every song -----
    def learn(self):
        ui = self.ui
        action = self.current_action()
        if action is None:
            return
        if ui.learning is not None:
            ui.stop_learning("Nothing was learned.", self.say)
            return
        if not ui.can_learn(self.say):
            return

        def done(source, msg):
            win = self.win
            if msg.get("kind") == "mmc":
                self.say("That button already works: it sends a standard message for play, stop or record, "
                         "which Sona Studio follows by itself. Nothing was learned.")
                return
            if source is None:
                self.say("That could not be used. Nothing was learned.")
                return
            words = ui.program.set(action, source)
            turned = controls.find_source(win.song, source)
            if turned is not None:
                # In this song the same control turned a setting.
                left = controls.setting_words(win.song, *turned)
                controls.unbind(win.song, *turned)
                words += f" In this song it no longer turns {left}."
                win.changed()
                self.show_knobs()
            ui.sync()
            self.show_buttons(action)
            self.say(words)

        ui.start_learning("button", done, self)
        self.say(f"Press the button on your MIDI controller for {controls.ACTION_NAMES[action]}. Escape cancels.",
                 log=False)

    def take_away(self):
        if self.last_list is self.knob_list:
            self.remove_knob()
            return
        action = self.current_action()
        if action is None:
            return
        self.say(self.ui.program.clear(action))
        self.ui.sync()
        self.show_buttons(action)

    # ----- knobs in this song -----
    def remove_knob(self):
        row = self.knob_list.get_selected_row()
        if row is None or row.item is None:
            self.say("No knobs are set in this song.", log=False)
            return
        where, binding = row.item
        at = row.get_index()
        self.win.changed(controls.unbind(self.win.song, where, binding))
        self.show_knobs(at)

    def on_key(self, key, ctrl, shift, alt, typing):
        ui = self.ui
        if TESTING and not ctrl and not alt and ui.test_key(key, shift):
            return True
        if key == "Escape" and ui.learning is not None:
            ui.stop_learning("Nothing was learned.", self.say)
            return True
        if ctrl or alt:
            return False
        if self.inside(self.button_list):
            if key in ("Return", "KP_Enter", "l", "L"):
                self.learn()
                return True
            if key in ("Delete", "KP_Delete", "BackSpace"):
                self.take_away()
                return True
        elif self.inside(self.knob_list):
            if key in ("Return", "KP_Enter", "Delete", "KP_Delete", "BackSpace"):
                self.remove_knob()
                return True
        return False
