"""The window's side of the power user's things: the person's own keys and
the Keys window, macros, scripts, the Undo history, how much is said, a
control surface (Mackie Control) and MPE.

The window (sona-studio) makes one PowerUI and calls it: first for every
key (key_press), for engine news (on_event), after the song was sent to
the engine (synced), and when the engine has started (engine_started).
What each thing is lives in a module with no window, so the tests can try
it: keys.py, macros.py, scripts.py and scriptapi.py, verbosity.py,
surface.py.
"""

import os
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gdk, Gtk  # noqa: E402

from . import a11y, commands, keys, macros, scripts, surface, verbosity  # noqa: E402

# For the tests of the window only: Control+F6 to Control+F9 stand in for
# a control surface that is not there (test_key).
TESTING = bool(os.environ.get("SONA_STUDIO_TEST_MIDI"))

# The commands whose keys are dealt with here (the window has no key of
# its own for them).
OWN_KEYS = {"history", "macro-record", "verbosity-next", "keys-window", "macros", "run-macro", "run-script",
            "scripts-folder", "surface", "mpe", "verbosity"}

KEYS_WINDOW_KEYS = """Keys: every command and its key.
Type words to find a command (its name, its menu or its key).
Down           from the search box to the commands
Enter          change the key of the command: then press the new key
Alt+A          add another key to it, keeping the ones it has
Delete         take its keys away: it has no key
Alt+R          its keys back as they came; Alt+L: every key as it came
Escape         close
A key the screen reader, the Sona desktop or the window keeps for itself
can't be given, and one another command has is asked about first."""

MACROS_KEYS = """Macros: Enter runs the macro; Alt+S shows its steps.
F2 renames it, Alt+K gives it a key, Delete removes it.
In its steps: Alt+Shift+Up and Alt+Shift+Down move a step, Delete removes
it, Alt+A adds a command after it. Escape closes."""


class PowerUI:
    def __init__(self, win):
        self.win = win
        self.keys = keys.Keys()
        self.macros = macros.Macros()
        self.recorder = macros.Recorder()
        self.running = None             # the name of the macro being done
        self.script_busy = None         # the name of the script running
        self.desk = None                # a Surface, while a control surface is chosen
        self.desk_device = surface.load_device()
        self.desk_timer = None
        self._scripts = None

    # ----- every command, with the person's keys -----
    def extra_commands(self):
        # (The scripts folder is looked at again at most every 2 seconds:
        # this is asked for every key.)
        now = GLib.get_monotonic_time()
        if self._scripts is None or now - self._scripts[0] > 2_000_000:
            self._scripts = (now, scripts.as_commands())
        return self.macros.as_commands() + self._scripts[1]

    def fresh(self):
        """The scripts folder is looked at anew next time (a window that
        lists the commands is opening)."""
        self._scripts = None

    def all_commands(self):
        return commands.everything() + self.extra_commands()

    def keys_of(self, cmd):
        return self.keys.keys_of(cmd)

    def with_keys(self, cmd):
        return commands.with_keys(cmd, self.keys_of)

    def scope(self):
        win = self.win
        if win.focus_in(win.track_list):
            return "Song"
        if win.focus_in(win.loop_list):
            return "Loops"
        return ""

    # ----- keys -----
    def key_press(self, key, ctrl, shift, alt, typing):
        """Every key of the main window, early. True if dealt with here: a
        key the person gave to a command (or took away from one)."""
        if TESTING and ctrl and key in ("F6", "F7", "F8", "F9") and self.test_key(key, shift):
            return True
        word = keys.from_event(key, ctrl, shift, alt)
        if word is None:
            return False
        if typing and not ctrl and not alt:
            return False            # typing in a box
        if getattr(self.win.midi, "mode", None) and not ctrl and not alt:
            return False            # the computer's keys are a piano (N)
        scope = self.scope()
        every = self.all_commands()
        cmd = self.keys.command_for(word, scope, every)
        if cmd is not None and (cmd.id in OWN_KEYS or cmd.menu in ("Macros", "Scripts")):
            self.win.menus.run(cmd.id)      # a key of the things here (Alt+Shift+M ...), or a macro's or script's
            return True
        todo = self.keys.what_to_do(word, scope, every)
        if todo is not None:
            kind, cmd = todo
            if kind == "run":
                self.win.menus.run(cmd.id)
            else:
                now = self.keys.keys_of(cmd)
                self.win.say(f"{word} does nothing now: {cmd.label.rstrip('.')} is on "
                             f"{' or '.join(now) if now else 'no key'} (Tools, Keys).")
            return True
        if self.recorder.on and self.running is None:
            cmd = self.keys.command_for(word, scope, every)
            if cmd is not None:
                self.recorder.note(cmd.id)
        return False

    def test_key(self, key, shift):
        """Tests only: Control+F9 plugs in a made-up desk ("Test desk") and
        makes it the control surface; Control+F6 moves its first fader to
        the top (with Shift: to the middle), Control+F7 presses Mute on its
        second strip (with Shift: touches the first fader), Control+F8
        presses Play (with Shift: turns the first knob three clicks right)."""
        engine = getattr(self.win, "engine", None)
        if engine is None or not self.win.engine_ok:
            return False
        desk = "Test desk"
        if key == "F9":
            engine.send("midi_test", connect=desk)
            self.choose_surface(desk)
            return True

        def msg(*data):
            engine.send("midi_test", message=list(data), **{"from": desk})
        if key == "F6":
            msg(0xE0, 0x7F, 0x7F) if not shift else msg(0xE0, 0x00, 0x40)
        elif key == "F7" and shift:
            msg(0x90, surface.TOUCH, 127)
        elif key == "F7":
            msg(0x90, surface.MUTE + 1, 127)
            msg(0x90, surface.MUTE + 1, 0)
        elif key == "F8" and shift:
            msg(0xB0, surface.VPOT_CC, 3)
        else:
            msg(0x90, surface.PLAY, 127)
            msg(0x90, surface.PLAY, 0)
        return True

    def noted(self, cid):
        """A command done from a menu, Find a command or a key: kept, if a
        macro is being recorded."""
        if self.running is None:
            self.recorder.note(cid)

    def open_keys(self, at=None):
        KeysWindow(self, at).run()

    def guide_file(self, path):
        """The guide to open: with the person's own keys in its list of
        commands when they have any (a copy, in the cache folder)."""
        if not path or not self.keys.any_changed():
            return path
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if commands.GUIDE_START not in text:
                return path
            before, rest = text.split(commands.GUIDE_START, 1)
            _old, after = rest.split(commands.GUIDE_END, 1)
            note = "<p><strong>Your own keys are shown here: Tools, Keys changes them.</strong></p>"
            text = (before + commands.GUIDE_START + "\n" + note + commands.guide_html(self.keys_of) + "\n"
                    + commands.GUIDE_END + after)
            folder = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"),
                                  "sona-studio")
            os.makedirs(folder, exist_ok=True)
            out = os.path.join(folder, "guide-with-your-keys.html")
            with open(out, "w", encoding="utf-8") as f:
                f.write(text)
            return out
        except (OSError, ValueError):
            return path

    # ----- macros -----
    def toggle_recording(self):
        win = self.win
        if not self.recorder.on:
            self.recorder.start()
            win.say("Recording a macro: every command you do now is kept. Alt+Shift+M again ends it.")
            return
        steps = self.recorder.stop()
        if not steps:
            win.say("The macro was not kept: no command was done while it was recorded.")
            return
        name = win.ask_text("Name the macro", f"A name for the macro of {len(steps)} "
                            f"step{'s' if len(steps) != 1 else ''}:", self.macros.free_name())
        if name is None:
            win.say("The macro was not kept.")
            return
        replaced = self.macros.get(name) is not None
        m = self.macros.add(name, steps)
        if not self._save_macros():
            return
        win.say(f"Macro {m['name']}{' replaced' if replaced else ''}: {macros.steps_words(m)}. Find a command, F3, "
                f"runs it; Tools, Macros changes it.")
        if win.ask_choice(f"Give the macro {m['name']} a key of its own?", [("Not now", False), ("Give it a key", True)]):
            self.give_key(self.macro_command(m["name"]))

    def _save_macros(self):
        try:
            self.macros.save()
            return True
        except OSError as e:
            self.win.say(f"The macros could not be kept: {e.strerror}.")
            return False

    def macro_command(self, name):
        return next((c for c in self.macros.as_commands() if c.id == macros.cid(name)), None)

    def run_macro(self, name):
        win = self.win
        m = self.macros.get(name)
        if m is None:
            win.say(f"There is no macro called {name}.")
            return
        if self.running is not None:
            win.say(f"The macro {self.running} is still being done.")
            return
        if self.recorder.on:
            win.say("A macro can't be done while one is recorded: Alt+Shift+M ends the recording first.")
            return
        steps = list(m["steps"])
        if not steps:
            win.say(f"The macro {m['name']} has no steps. Tools, Macros adds some.")
            return
        self.running = m["name"]
        win.song.volume_run = None          # (a step after it is not joined to a change from before)
        before = len(win.song.undo_stack)
        song = win.song

        def step(i):
            if win.song is not song:
                self.running = None         # another song was opened by a step: it stops there
                return False
            if i >= len(steps):
                self.running = None
                if macros.squash_undo(song, before, f"the macro {m['name']}"):
                    win.update_status()
                    win.say(f"Macro {m['name']} done. Control+Z takes all of it back.")
                else:
                    win.say(f"Macro {m['name']} done.")
                return False
            try:
                win.menus.run(steps[i])
            except Exception as e:  # noqa: BLE001
                self.running = None
                win.say(f"The macro {m['name']} stopped at step {i + 1}: {e}.")
                return False
            GLib.idle_add(step, i + 1)
            return False
        GLib.idle_add(step, 0)

    def open_macros(self):
        MacrosWindow(self).run()

    def macro_choices(self):
        if not self.macros.items:
            return [("None yet: Alt+Shift+M records one", False,
                     lambda: self.win.say("No macros yet. Alt+Shift+M starts recording one."))]
        return [(f"{m['name']}, {macros.steps_words(m)}", False, lambda n=m["name"]: self.run_macro(n))
                for m in self.macros.items]

    # ----- scripts -----
    def script_choices(self):
        self.fresh()
        found = scripts.found()
        out = [(f"{name}{'' if own else ' (an example)'}", False, lambda n=name: self.run_script(n))
               for name, _p, own in found]
        out.append(("Open the scripts folder", False, self.open_scripts_folder))
        return out

    def open_scripts_folder(self):
        win = self.win
        try:
            folder = scripts.make_folder()
        except OSError as e:
            win.say(f"The scripts folder could not be made: {e.strerror}.")
            return
        examples = os.path.join(folder, "Examples")
        if not os.path.exists(examples):
            try:
                os.symlink(scripts.EXAMPLES, examples)
            except OSError:
                pass
        opener = os.environ.get("SONA_STUDIO_OPEN") or "xdg-open"
        import subprocess
        try:
            subprocess.Popen([opener, folder], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
        win.say(f"The scripts folder: {folder}. Put Python files there; its README says how, and the guide's "
                f"section Scripts lists what a script can do.")

    def run_script(self, name):
        win = self.win
        found = scripts.by_name(name)
        if found is None:
            win.say(f"There is no script called {name}.")
            return
        if self.script_busy:
            win.say(f"The script {self.script_busy} is still running.")
            return
        _n, path, _own = found
        song = win.song
        before = len(song.undo_stack), len(song.redo_stack), song.changed
        try:
            payload = scripts.prepare(song, win.playhead, win.track_index, win.loop_range)
        except Exception as e:  # noqa: BLE001
            win.say(f"The song could not be given to the script: {e}.")
            return
        self.script_busy = name
        win.say(f"Running the script {name}.")

        def work():
            result = scripts.execute(path, payload)
            GLib.idle_add(lambda: self.script_ended(name, song, before, result) and False)
        threading.Thread(target=work, daemon=True).start()

    def script_ended(self, name, song, before, result):
        win = self.win
        self.script_busy = None
        said = " ".join(result.get("said") or [])
        if not result.get("ok"):
            win.say(f"The script {name} did not change the song: {result.get('error')}" + (f" It said: {said}" if said else ""))
            return
        if win.song is not song or (len(song.undo_stack), len(song.redo_stack)) != before[:2]:
            win.say(f"The song changed while the script {name} ran, so what it did was not put in.")
            return
        problem = scripts.check_snapshot(song, result.get("snapshot")) if result.get("changed") else None
        if problem:
            win.say(f"The script {name} did not change the song: {problem}")
            return
        changed = scripts.apply(song, result, name)
        if changed:
            win.volume_changed()
        t = result.get("track")
        if isinstance(t, int) and 0 <= t < len(song.tracks) and t != win.track_index:
            win.select_track(t)
        p = result.get("playhead")
        if isinstance(p, (int, float)) and p != win.playhead:
            win.playhead = max(0.0, float(p))
        words = said or (f"The script {name} changed the song." if changed else f"The script {name} changed nothing.")
        if changed:
            words += " Control+Z takes it back."
        win.changed(words) if changed else (win.refresh_tracks(), win.say(words))

    # ----- the Undo history -----
    def open_history(self):
        HistoryWindow(self).run()

    def go_to_step(self, place):
        """The song as it was after step "place" of the history (0: before
        the first one)."""
        win = self.win
        song = win.song
        k = song.steps_to(place)
        if k == 0:
            win.say("That is how the song is now.")
            return
        for _ in range(abs(k)):
            song.undo() if k < 0 else song.redo()
            win.arrange.follow()
        win.volume_changed()
        history = song.history()
        if place == 0:
            words = f"Back to the start: {abs(k)} step{'s' if abs(k) != 1 else ''} undone. Control+Y brings them back."
        else:
            what = history[place - 1][0]
            words = (f"{'Back' if k < 0 else 'On'} to: {what}. {abs(k)} step{'s' if abs(k) != 1 else ''} "
                     f"{'undone' if k < 0 else 'redone'}.")
        win.changed(words)

    # ----- how much is said -----
    def verbosity_choices(self):
        now = verbosity.level()
        return [(verbosity.NAMES[k], k == now, lambda k=k: self.set_verbosity(k)) for k in verbosity.LEVELS]

    def set_verbosity(self, level):
        verbosity.set_level(level)
        self.win.refresh_tracks()
        self.win.say(f"{verbosity.NAMES[level]}: {verbosity.WORDS[level]}.")

    def next_verbosity(self):
        words = verbosity.cycle()
        self.win.refresh_tracks()
        self.win.say(words)

    # ----- MPE -----
    def toggle_mpe(self):
        win = self.win
        if not win.song.tracks:
            win.say("The song is empty.")
            return
        win.changed(win.song.toggle_mpe(win.track_index))

    # ----- a control surface -----
    def surface_choices(self):
        devices = list(getattr(self.win.midi, "keyboards", []) or [])
        if self.desk_device and self.desk_device not in devices:
            devices.append(self.desk_device)
        out = [("None", not self.desk_device, lambda: self.choose_surface(None))]
        for d in devices:
            there = d in (getattr(self.win.midi, "keyboards", []) or [])
            out.append((d + ("" if there else ", not connected now"), d == self.desk_device,
                        lambda d=d: self.choose_surface(d)))
        return out

    def choose_surface(self, device):
        win = self.win
        self.desk_device = device
        try:
            surface.save_device(device)
        except OSError:
            pass
        self.start_surface()
        if device:
            win.say(f"{device} is the control surface: it speaks Mackie Control. Its faders, knobs and buttons "
                    f"mix and play the song; what changes is said. Its notes are not played on tracks.")
        else:
            win.say("No control surface.")

    def start_surface(self):
        win = self.win
        engine = getattr(win, "engine", None)
        if engine is None or not win.engine_ok:
            return
        engine.send("surface", device=self.desk_device or "")
        if self.desk_device:
            if self.desk is None:
                self.desk = surface.Surface(DeskHost(self))
            self.desk.refresh(everything=True)
            if self.desk_timer is None:
                self.desk_timer = GLib.timeout_add(100, self.desk_tick)
        else:
            self.desk = None

    def desk_tick(self):
        if self.desk is None:
            self.desk_timer = None
            return False
        for words in self.desk.due():
            self.win.say(words, log=False)
        return True

    def engine_started(self):
        if self.desk_device:
            self.start_surface()

    def synced(self):
        if self.desk is not None:
            self.desk.refresh()

    def on_event(self, msg):
        """Engine news. True if it was ours."""
        event = msg.get("event")
        if event == "surface":
            if self.desk is not None:
                data = [int(b) for b in msg.get("data") or [] if isinstance(b, int)]
                self.desk.incoming(data)
            return True
        if event == "midi_connected" and self.desk_device and msg.get("name") == self.desk_device:
            GLib.idle_add(lambda: self.start_surface() and False)
        return False

    # ----- the commands -----
    def checks(self, cid):
        track = self.win.current_track()
        return {"macro-record": self.recorder.on, "mpe": bool(track and track.get("mpe"))}.get(cid)

    def details(self, cid):
        if cid == "verbosity":
            return verbosity.NAMES[verbosity.level()]
        if cid == "surface":
            return self.desk_device or "none"
        if cid == "macros":
            n = len(self.macros.items)
            return f"{n}" if n else "none yet"
        return ""

    def run_extra(self, cid):
        if macros.is_macro(cid):
            self.run_macro(cid[len(macros.PREFIX):])
            return True
        if scripts.is_script(cid):
            self.run_script(cid[len(scripts.PREFIX):])
            return True
        return False

    def give_key(self, cmd, add=False, say=None, parent=None):
        """Asks for a key and gives it to cmd (asking first about one another
        command has). Returns True if it was given."""
        win = self.win
        say = say or win.say
        if cmd is None:
            return False
        word = capture_key(win, f"Press the new key for {cmd.label.rstrip('.')}. Escape: no change.", parent)
        if word is None:
            say("No key was changed.")
            return False
        why = keys.not_allowed(word)
        if why:
            say(f"{why}. No key was changed.")
            return False
        every = self.all_commands()
        current = list(self.keys.keys_of(cmd))
        if word in [s for k in current for s in keys.expand(k)]:
            say(f"{word} is {cmd.label.rstrip('.')}'s key already.")
            return False
        clash = self.keys.clashes(word, cmd, every)
        if clash:
            names = " and ".join(c.label.rstrip(".") for c in clash)
            if not win.ask_choice(f"{word} is the key of {names}. Give it to {cmd.label.rstrip('.')} instead? "
                                  f"{names} then {'lose' if len(clash) > 1 else 'loses'} that key.",
                                  [("Keep the keys as they are", False), (f"Give {word} to it", True)],
                                  parent=parent, title="Shortcut already in use"):
                say("No key was changed.")
                return False
            for other in clash:
                self.keys.take_from(other, [word])
        self.keys.set(cmd, (current + [word]) if add else [word])
        try:
            self.keys.save()
        except OSError as e:
            say(f"The key could not be kept for next time: {e.strerror}.")
        now = self.keys.keys_of(cmd)
        taken = f" {' and '.join(c.label.rstrip('.') for c in clash)} no longer {'have' if len(clash) > 1 else 'has'} it." if clash else ""
        say(f"{cmd.label.rstrip('.')}: {' or '.join(now)}{commands.where_words(cmd)}.{taken}")
        return True


class DeskHost:
    """What a control surface does to the song (surface.Surface's host)."""

    def __init__(self, power):
        self.power = power
        self.win = power.win
        self.soon = None

    def changed_soon(self):
        """A fader or a knob sends many messages a second: the song goes to
        the engine at most every 50 ms, not for each one."""
        if self.soon is not None:
            return

        def now():
            self.soon = None
            self.win.changed()
            return False
        self.soon = GLib.timeout_add(50, now)

    def tracks(self):
        return self.win.song.tracks

    def current(self):
        return self.win.track_index

    def select(self, i):
        win = self.win
        win.select_track(i)
        row = win.track_list.get_row_at_index(i)
        if not win.focus_in(win.track_list) and row is not None:
            win.say(row.get_accessible().get_name(), log=False)

    def set_volume(self, i, db):
        win = self.win
        win.volume_changed()
        words = win.song.set_volume(i, db)
        self.changed_soon()
        return words

    def song_volume(self):
        return self.win.song.volume

    def pan_by(self, i, amount):
        from . import pan
        win = self.win
        win.volume_changed()
        track = win.song.tracks[i]
        old = pan.of(track)
        new = pan.read(old + amount)
        if new == old:
            return f"{track['name']} is {pan.words(old)} already."
        pan._note(win.song, track, old, new)        # clicks in a row are one thing to undo, as with the keys
        pan._set(track, new)
        words = f"{track['name']}: {pan.words(new)}."
        self.changed_soon()
        return words

    def pan_centre(self, i):
        from . import pan
        words = pan.centre(self.win.song, i)
        self.win.changed()
        return words

    def toggle(self, i, what):
        win = self.win
        win.volume_changed()
        words = win.song.toggle(i, what)
        win.changed()
        return words

    def arm(self, i):
        win = self.win
        keep = win.track_index
        win.track_index = i
        try:
            win.rec.toggle_arm()
        finally:
            win.track_index = keep
        return None

    def transport(self, name):
        win = self.win
        menus = win.menus
        ids = {"play": "play", "stop": "stop-here", "record": "record-mic", "start": "go-start", "end": "go-end",
               "bar-next": "bar-next", "bar-previous": "bar-previous", "beat-next": "beat-next",
               "beat-previous": "beat-previous", "loop": "loop", "click": "click"}
        if name == "play":
            if not win.playing:
                win.play_or_stop()
            return None
        if name == "stop":
            if win.playing:
                win.stop()
                return "Stopped."
            return None
        cid = ids.get(name)
        if cid:
            menus.run(cid)
        return None

    def playing(self):
        return bool(self.win.playing)

    def say(self, words):
        if words:
            self.win.say(words)

    def send(self, message):
        engine = getattr(self.win, "engine", None)
        if engine is not None and self.win.engine_ok:
            engine.send("surface_send", messages=[message])


def capture_key(win, question, parent=None):
    """A small window that waits for one key: the key as written, or None
    (Escape, or closed)."""
    dialog = Gtk.Dialog(title="Press a key", transient_for=parent or win, modal=True)
    dialog.set_default_size(420, 120)
    label = Gtk.Label(label=question, xalign=0, wrap=True)
    label.set_can_focus(True)
    label.set_selectable(True)
    label.get_accessible().set_name(question)
    dialog.get_content_area().pack_start(label, True, True, 8)
    got = {}

    def on_key(_d, event):
        name = Gdk.keyval_name(event.keyval)
        if name == "Escape" and not event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
                                                  | Gdk.ModifierType.MOD1_MASK):
            dialog.response(Gtk.ResponseType.CANCEL)
            return True
        word = keys.from_event(name, bool(event.state & Gdk.ModifierType.CONTROL_MASK),
                               bool(event.state & Gdk.ModifierType.SHIFT_MASK),
                               bool(event.state & Gdk.ModifierType.MOD1_MASK),
                               bool(event.state & Gdk.ModifierType.SUPER_MASK))
        if word is None:
            return True             # a modifier alone: waits for the key
        got["key"] = word
        dialog.response(Gtk.ResponseType.OK)
        return True
    dialog.connect("key-press-event", on_key)
    dialog.show_all()
    label.grab_focus()
    label.select_region(0, 0)
    win.say(question, log=False)
    dialog.run()
    dialog.destroy()
    return got.get("key")


class _ListWindow:
    """A window with a search box and a list, as Find a command has."""

    def __init__(self, power, title, list_name, help_text, size=(680, 480), letters=False):
        self.power = power
        win = self.win = power.win
        self.help_text = help_text
        d = self.dialog = Gtk.Dialog(title=title, transient_for=win, modal=True)
        d.set_default_size(*size)
        self.box = d.get_content_area()
        self.box.set_spacing(6)
        self.box.set_border_width(8)
        self.list = Gtk.ListBox()
        if letters:
            a11y.own_letter_keys(self.list)     # its letters are the window's (sonastudio/a11y.py)
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.get_accessible().set_name(list_name)
        self.list.connect("row-activated", lambda _l, row: self.activated(row))
        self.list.connect("key-press-event", self.on_list_key)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.add(self.list)
        self.list_label = Gtk.Label(label="_" + list_name, use_underline=True, xalign=0)
        self.list_label.set_mnemonic_widget(self.list)
        self.scroller = sc
        d.connect("key-press-event", self.on_key)
        self.buttons = Gtk.Box(spacing=6)

    def button(self, mnemonic, action):
        b = Gtk.Button.new_with_mnemonic(mnemonic)
        b.connect("clicked", lambda _b: action())
        self.buttons.pack_start(b, False, False, 0)
        return b

    def fill(self, lines, at=0):
        """lines: [(item, words)]."""
        for child in self.list.get_children():
            self.list.remove(child)
        for item, words in lines:
            row = Gtk.ListBoxRow()
            row.item = item
            lab = Gtk.Label(label=words, xalign=0)
            lab.set_margin_start(6)
            row.add(lab)
            row.get_accessible().set_name(words)
            self.list.add(row)
        self.list.show_all()
        row = self.list.get_row_at_index(max(0, min(at, len(lines) - 1)))
        if row is not None:
            self.list.select_row(row)
        return row

    def current(self):
        row = self.list.get_selected_row()
        return getattr(row, "item", None) if row is not None else None

    def index(self):
        row = self.list.get_selected_row()
        return row.get_index() if row is not None else 0

    def focus_row(self, at=None):
        row = self.list.get_row_at_index(at) if at is not None else None
        row = row or self.list.get_selected_row() or self.list.get_row_at_index(0)
        if row is not None:
            self.list.select_row(row)
            row.grab_focus()

    def say(self, words):
        self.win.say(words)

    def on_key(self, _d, event):
        if Gdk.keyval_name(event.keyval) == "F1":
            self.win.say(self.help_text, log=False)
            return True
        return False

    def on_list_key(self, _l, event):
        return False

    def activated(self, row):
        pass

    def run(self):
        back = self.win.get_focus()
        self.dialog.show_all()
        self.start()
        self.dialog.run()
        self.dialog.destroy()
        target = back if (back is not None and back.get_visible() and back.get_can_focus()) else (
            self.win.track_list.get_selected_row() if hasattr(self.win, "track_list") else None
        )
        if target is not None:
            target.grab_focus()
            GLib.idle_add(lambda t=target: (t.grab_focus() if t.get_visible() else None) and False)

    def start(self):
        self.focus_row()


class KeysWindow(_ListWindow):
    """Tools, Keys: every command with its key; Enter changes it."""

    def __init__(self, power, at=None):
        super().__init__(power, "Keys", "Commands and their keys", KEYS_WINDOW_KEYS, letters=True)
        power.fresh()
        label = Gtk.Label(label="_Find a command:", use_underline=True, xalign=0)
        self.entry = Gtk.SearchEntry()
        self.entry.get_accessible().set_name("Find a command")
        label.set_mnemonic_widget(self.entry)
        self.entry.connect("search-changed", lambda _e: self.show(say=True))
        self.entry.connect("key-press-event", self.on_entry_key)
        self.box.pack_start(label, False, False, 0)
        self.box.pack_start(self.entry, False, False, 0)
        self.box.pack_start(self.list_label, False, False, 0)
        self.box.pack_start(self.scroller, True, True, 0)
        self.button("_Change the key", lambda: self.change(False))
        self.button("_Add a key", lambda: self.change(True))
        self.button("_No key", self.no_key)
        self.button("_Reset this one", self.reset_one)
        self.button("Reset a_ll", self.reset_all)
        self.button("Close", lambda: self.dialog.response(Gtk.ResponseType.CLOSE))
        self.box.pack_start(self.buttons, False, False, 0)
        self.at = at
        self.show(say=False)

    def words(self, cmd):
        now = self.power.keys_of(cmd)
        mine = self.power.keys.changed(cmd.id)
        keys_w = " or ".join(now) if now else "no key"
        text = f"{cmd.label.rstrip('.')}: {keys_w}{commands.where_words(cmd) if now else ''}"
        if mine:
            text += ", your own"
        text += f", {cmd.menu}"
        return text if cmd.id in ("words", "song-words") or cmd.menu in ("Macros", "Scripts") else self.win.words(text)

    def show(self, say=False, keep=None):
        found = commands.find(self.entry.get_text(), self.power.all_commands())
        lines = [(c, self.words(c)) for c in found] or [(None, "No command has those words.")]
        at = 0
        want = keep or self.at
        if want:
            at = next((i for i, c in enumerate(found) if c.id == want), 0)
        self.fill(lines, at)
        if say:
            n = len(found)
            self.win.speak(f"{n} command{'s' if n != 1 else ''}" if n else "No command has those words.")

    def start(self):
        if self.at:
            self.focus_row()
            self.at = None
        else:
            self.entry.grab_focus()
        self.win.say("Keys: every command and its key. Type to find one, Enter on it changes its key. "
                     "F1 says the keys.", log=False)

    def on_entry_key(self, _e, event):
        key = Gdk.keyval_name(event.keyval)
        if key == "Escape":
            self.dialog.response(Gtk.ResponseType.CLOSE)
            return True
        if key in ("Down", "KP_Down", "Return", "KP_Enter"):
            self.focus_row()
            return True
        return False

    def on_list_key(self, _l, event):
        key = Gdk.keyval_name(event.keyval)
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        if key in ("Delete", "KP_Delete"):
            self.no_key()
            return True
        ch = Gdk.keyval_to_unicode(event.keyval)
        if key == "BackSpace" or (ch and chr(ch).isprintable() and key != "space"):
            self.entry.grab_focus_without_selecting()
            text = self.entry.get_text()[:-1] if key == "BackSpace" else self.entry.get_text() + chr(ch)
            self.entry.set_text(text)
            self.entry.set_position(-1)
            return True
        return False

    def activated(self, row):
        self.change(False)

    def chosen(self):
        cmd = self.current()
        if cmd is None:
            self.say("Choose a command first.")
        return cmd

    def after(self, cmd):
        self.show(keep=cmd.id)
        self.focus_row()

    def change(self, add):
        cmd = self.chosen()
        if cmd is None:
            return
        self.power.give_key(cmd, add=add, parent=self.dialog)
        self.after(cmd)

    def no_key(self):
        cmd = self.chosen()
        if cmd is None:
            return
        self.power.keys.set(cmd, [])
        self._save()
        self.say(f"{cmd.label.rstrip('.')} has no key now. Alt+R gives it its own back.")
        self.after(cmd)

    def reset_one(self):
        cmd = self.chosen()
        if cmd is None:
            return
        if not self.power.keys.changed(cmd.id):
            self.say(f"{cmd.label.rstrip('.')} has its keys as they came.")
            return
        came = keys.canonical_all(cmd.keys)
        every = self.power.all_commands()
        taken = []
        for other in every:
            if other.id != cmd.id and keys.scopes_meet(other.where, cmd.where):
                if self.power.keys.take_from(other, came):
                    taken.append(other)
        self.power.keys.reset(cmd.id)
        self._save()
        now = self.power.keys_of(cmd)
        words = f"{cmd.label.rstrip('.')}: {' or '.join(now) if now else 'no key'}, as it came."
        if taken:
            words += f" {' and '.join(o.label.rstrip('.') for o in taken)} gave it back."
        self.say(words)
        self.after(cmd)

    def reset_all(self):
        if not self.power.keys.any_changed():
            self.say("Every key is as it came already.")
            return
        if not self.win.ask_choice("Every command's keys as they came? Your own keys are forgotten.",
                                   [("Keep my keys", False), ("Every key as it came", True)]):
            return
        cmd = self.current()
        self.power.keys.reset_all()
        self._save()
        self.say("Every key is as it came.")
        if cmd is not None:
            self.after(cmd)

    def _save(self):
        try:
            self.power.keys.save()
        except OSError as e:
            self.say(f"The keys could not be kept for next time: {e.strerror}.")

    def on_key(self, d, event):
        key = Gdk.keyval_name(event.keyval)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        if alt and key in ("r", "R"):
            self.reset_one()
            return True
        if alt and key in ("l", "L"):
            self.reset_all()
            return True
        return super().on_key(d, event)


class MacrosWindow(_ListWindow):
    """Tools, Macros: the macros, and the steps of one."""

    def __init__(self, power):
        super().__init__(power, "Macros", "Macros", MACROS_KEYS)
        self.box.pack_start(self.list_label, False, False, 0)
        self.box.pack_start(self.scroller, True, True, 0)
        self.steps_label = Gtk.Label(label="S_teps", use_underline=True, xalign=0)
        self.steps = Gtk.ListBox()
        self.steps.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.steps.get_accessible().set_name("Steps")
        self.steps.connect("key-press-event", self.on_steps_key)
        self.steps_label.set_mnemonic_widget(self.steps)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.add(self.steps)
        self.box.pack_start(self.steps_label, False, False, 0)
        self.box.pack_start(sc, True, True, 0)
        self.list.connect("row-selected", lambda *_a: self.show_steps())
        self.button("_Run", self.run_one)
        self.button("_Steps", self.go_steps)
        self.button("Rena_me", self.rename)
        self.button("_Key...", self.key)
        self.button("_Delete", self.remove)
        self.button("_Add a step", self.add_step)
        self.button("Close", lambda: self.dialog.response(Gtk.ResponseType.CLOSE))
        self.box.pack_start(self.buttons, False, False, 0)
        self.refill()

    def line(self, m):
        cmd = self.power.macro_command(m["name"])
        k = self.power.keys_of(cmd) if cmd else ()
        return f"{m['name']}: {macros.steps_words(m)}, {('key ' + ' or '.join(k)) if k else 'no key'}"

    def refill(self, at=None, name=None):
        items = self.power.macros.items
        if name is not None:
            at = next((i for i, m in enumerate(items) if m["name"] == name), 0)
        lines = [(m["name"], self.line(m)) for m in items] or \
                [(None, "No macros yet. Alt+Shift+M in the main window records one.")]
        self.fill(lines, at or 0)
        self.show_steps()

    def macro(self):
        name = self.current()
        return self.power.macros.get(name) if name else None

    def show_steps(self, at=0):
        for child in self.steps.get_children():
            self.steps.remove(child)
        m = self.macro()
        lines = [(i, f"{i + 1}. {self.win.words(macros.step_label(s))}") for i, s in enumerate(m["steps"])] if m else []
        if m and not lines:
            lines = [(None, "No steps. Alt+A adds one.")]
        for i, words in lines:
            row = Gtk.ListBoxRow()
            row.item = i
            row.add(Gtk.Label(label=words, xalign=0))
            row.get_accessible().set_name(words)
            self.steps.add(row)
        self.steps.show_all()
        row = self.steps.get_row_at_index(max(0, min(at, len(lines) - 1)))
        if row is not None:
            self.steps.select_row(row)

    def start(self):
        self.focus_row()
        n = len(self.power.macros.items)
        self.win.say(f"Macros: {n}. Enter runs one, Alt+S its steps. F1 says the keys." if n else
                     "Macros: none yet. Alt+Shift+M in the main window records one.", log=False)

    def chosen(self):
        m = self.macro()
        if m is None:
            self.say("No macro is chosen.")
        return m

    def save(self):
        return self.power._save_macros()

    def activated(self, row):
        self.run_one()

    def run_one(self):
        m = self.chosen()
        if m is None:
            return
        self.dialog.response(Gtk.ResponseType.CLOSE)
        GLib.idle_add(lambda: self.power.run_macro(m["name"]) and False)

    def go_steps(self):
        m = self.chosen()
        if m is None:
            return
        row = self.steps.get_selected_row() or self.steps.get_row_at_index(0)
        if row is not None:
            row.grab_focus()

    def rename(self):
        m = self.chosen()
        if m is None:
            return
        new = self.win.ask_text("Rename the macro", "Its new name:", m["name"])
        if not new or new == m["name"]:
            return
        old = m["name"]
        if not self.power.macros.rename(old, new):
            self.say(f"There is a macro called {new} already.")
            return
        self.power.keys.rename(macros.cid(old), macros.cid(m["name"]))
        try:
            self.power.keys.save()
        except OSError:
            pass
        self.save()
        self.say(f"Renamed: {m['name']}.")
        self.refill(name=m["name"])
        self.focus_row()

    def key(self):
        m = self.chosen()
        if m is None:
            return
        self.power.give_key(self.power.macro_command(m["name"]), parent=self.dialog)
        self.refill(name=m["name"])
        self.focus_row()

    def remove(self):
        m = self.chosen()
        if m is None:
            return
        if not self.win.ask_choice(f"Remove the macro {m['name']}?", [("Keep it", False), ("Remove it", True)]):
            return
        at = self.index()
        self.power.macros.remove(m["name"])
        self.power.keys.forget(macros.cid(m["name"]))
        try:
            self.power.keys.save()
        except OSError:
            pass
        self.save()
        self.say(f"The macro {m['name']} is removed.")
        self.refill(at=max(0, at - 1))
        self.focus_row()

    def step_index(self):
        row = self.steps.get_selected_row()
        return getattr(row, "item", None) if row is not None else None

    def on_list_key(self, _l, event):
        key = Gdk.keyval_name(event.keyval)
        if key in ("Delete", "KP_Delete") and not event.state & Gdk.ModifierType.CONTROL_MASK:
            self.remove()
            return True
        if key == "F2":
            self.rename()
            return True
        return False

    def on_steps_key(self, _l, event):
        key = Gdk.keyval_name(event.keyval)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        m = self.macro()
        i = self.step_index()
        if m is None:
            return False
        if alt and shift and key in ("Up", "Down"):
            if i is None:
                return True
            to = self.power.macros.move_step(m["name"], i, -1 if key == "Up" else 1)
            if to is None:
                self.say("It is the first step already." if key == "Up" else "It is the last step already.")
                return True
            self.save()
            self.show_steps(to)
            self.focus_steps(to)
            self.say(f"Step {to + 1}: {self.win.words(macros.step_label(m['steps'][to]))}.")
            return True
        if key in ("Delete", "KP_Delete") and i is not None:
            gone = self.power.macros.remove_step(m["name"], i)
            self.save()
            self.show_steps(max(0, i - 1) if i >= len(m["steps"]) else i)
            self.focus_steps(None)
            self.refresh_line()
            self.say(f"Removed: {self.win.words(macros.step_label(gone))}. {macros.steps_words(m)} left.")
            return True
        return False

    def focus_steps(self, at):
        row = self.steps.get_row_at_index(at) if at is not None else self.steps.get_selected_row()
        row = row or self.steps.get_row_at_index(0)
        if row is not None:
            self.steps.select_row(row)
            row.grab_focus()

    def refresh_line(self):
        row = self.list.get_selected_row()
        m = self.macro()
        if row is not None and m is not None:
            words = self.line(m)
            row.get_child().set_text(words)
            row.get_accessible().set_name(words)

    def add_step(self):
        m = self.chosen()
        if m is None:
            return
        from .ui_plugins import choose
        every = [c for c in commands.everything() if c.id not in macros.NOT_IN_MACROS]
        picked = choose(self.win, self.dialog, "Add a step", "Commands",
                        [(c.id, self.win.words(commands.path_words(self.power.with_keys(c)))) for c in every])
        if picked is None:
            return
        i = self.step_index()
        at = len(m["steps"]) if i is None else i + 1
        if not self.power.macros.insert_step(m["name"], at, picked):
            self.say("No more steps can be added.")
            return
        self.save()
        self.show_steps(at)
        self.focus_steps(at)
        self.refresh_line()
        self.say(f"Step {at + 1}: {self.win.words(macros.step_label(picked))}.")

    def on_key(self, d, event):
        key = Gdk.keyval_name(event.keyval)
        if key == "Escape":
            self.dialog.response(Gtk.ResponseType.CLOSE)
            return True
        return super().on_key(d, event)


class HistoryWindow(_ListWindow):
    """Edit, Undo history: every step, oldest first; Enter goes there."""

    def __init__(self, power):
        super().__init__(power, "Undo history", "Steps", "Undo history: Up and Down go through what was done, "
                         "the oldest first. Enter goes back (or on) to the song as it was after that step. "
                         "Escape closes, changing nothing.")
        self.box.pack_start(self.list_label, False, False, 0)
        self.box.pack_start(self.scroller, True, True, 0)
        self.button("_Go to this step", lambda: self.activated(self.list.get_selected_row()))
        self.button("Close", lambda: self.dialog.response(Gtk.ResponseType.CLOSE))
        self.box.pack_start(self.buttons, False, False, 0)
        song = self.win.song
        history = song.history()
        now = len(song.undo_stack)
        lines = [(0, "The start: the song before the first step" + (" (now)" if now == 0 else ""))]
        for i, (words, done) in enumerate(history, start=1):
            mark = " (now)" if i == now else ("" if done else " (undone: Enter brings it back)")
            lines.append((i, f"{i}. {words[:1].upper() + words[1:]}{mark}"))
        self.now = now
        self.fill(lines, now)
        self.empty = not history

    def start(self):
        self.focus_row(self.now)
        n = len(self.win.song.history())
        self.win.say(f"Undo history: {n} step{'s' if n != 1 else ''}; you are at the last one done. Enter on a "
                     f"step goes there." if n else "Undo history: nothing done yet.", log=False)

    def activated(self, row):
        if row is None:
            return
        place = row.item
        self.dialog.response(Gtk.ResponseType.OK)
        GLib.idle_add(lambda: self.power.go_to_step(place) and False)

    def on_key(self, d, event):
        if Gdk.keyval_name(event.keyval) == "Escape":
            self.dialog.response(Gtk.ResponseType.CLOSE)
            return True
        return super().on_key(d, event)
