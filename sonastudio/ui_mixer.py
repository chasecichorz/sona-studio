"""Sona Studio's Mixer window and its meters (the window side; mixer.py
has the words and the changes, engine/mixer.h the sound's side).

The window (sona-studio) makes one MixerUI and calls it from its keys
anywhere (window_key) and when playing stops (stopped).

Keys:

  Anywhere in the window
    F7                  the Mixer
    F8                  the levels now: the track you are on and the whole
                        song (in the Mixer: the line you are on)
    Shift+F8            the levels now of every track, bus and the song
    Control+F8          since playing began: the whole song's loudness,
                        true peak, loudest moment and mono check, and each
                        track that went over

  In the Mixer (one line for each track and bus, then the whole song)
    Up, Down, Home, End the lines
    Control+Up, Down    louder, quieter (on the song's line: the song)
    Alt+Left, Right     pan (with Shift, 5 percent); Alt+Down the centre
    M, S                mute, solo
    Enter               the line's channel strip
    E                   its effects; B its sends and output
    Space               play or stop; Escape closes

  In a channel strip
    Up, Down            the settings
    Left, Right         change the one you are on (Page Up and Page Down
                        more); Backspace puts it back as it comes
    Enter               mute, solo; opens effects, sends, the output, the
                        pan law
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import mixer, mixing, words  # noqa: E402
from .ui_plugins import Window, choose, run  # noqa: E402

MIXER_KEYS = """Mixer keys:
Up and Down go through the tracks and buses, then the whole song.
Control+Up and Control+Down make the line louder or quieter. Alt+Left and
Alt+Right move it left or right (with Shift, by 5 percent); Alt+Down puts
it in the centre. M mutes, S solos. Enter opens the line's channel strip:
its phase, width, input trim, effects, sends and output. E opens its
effects, B its sends. F8 says the levels of the line now, Shift+F8 of every
line, Control+F8 the whole song since playing began. Space plays or stops;
Escape closes. Control+Z in Song undoes."""

STRIP_KEYS = """Channel strip keys:
Up and Down go through the settings. Left and Right change the one you are
on (Page Up and Page Down by more); Backspace puts it back as it comes.
Enter switches mute and solo, and opens the effects, the sends, the output
and the pan law. F8 says the levels now. Space plays or stops; Escape goes
back to the Mixer."""


class MixerUI:
    def __init__(self, win):
        self.win = win
        self.once = False
        self.dialog = None

    # ----- keys -----
    def window_key(self, key, lower, ctrl, shift, alt, typing):
        if alt or typing:
            return False
        if key == "F7" and not ctrl and not shift:
            self.open()
            return True
        if key == "F8":
            if ctrl:
                self.say_report()
            elif shift:
                self.say_levels(every=True)
            else:
                self.say_levels()
            return True
        return False

    # ----- the meters -----
    def ask(self, then, reset=False):
        win = self.win
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        win.engine.send("meters", lambda msg: then(msg) if msg.get("ok") else
                        win.say(msg.get("error", "The meters could not be read.")), reset=reset)

    def say_levels(self, every=False, tid=None):
        """F8: the line (or the track you are on, and the song); Shift+F8
        every line."""
        win = self.win

        def told(msg):
            tracks = msg.get("tracks") or {}
            ids = mixer.line_ids(win.song)
            if not every:
                if tid is not None:
                    ids = [tid]
                else:
                    track = win.current_track()
                    ids = ([track["id"]] if track else []) + [mixer.SONG]
            parts = []
            for i in ids:
                m = msg.get("song") if i == mixer.SONG else tracks.get(i)
                name = "The whole song" if i == mixer.SONG else (mixing.by_id(win.song, i) or {}).get("name", "")
                parts.append(f"{name}: {mixer.level_words(m)}.")
            if not win.playing:
                parts.append("Not playing: these are the last moments heard.")
            win.say(words.text(" ".join(parts), [t["name"] for t in win.song.tracks]), raw=True)
        self.ask(told)

    def say_report(self):
        win = self.win
        self.ask(lambda msg: win.say(mixer.report_words(win.song, msg), raw=True))

    def stopped(self):
        """After playing stops: each track that went over is said once."""
        win = self.win
        if win.engine is None or not win.engine_ok:
            return

        def told(msg):
            tracks = msg.get("tracks") or {}
            overs = [mixer.overs_words(t["name"], tracks.get(t["id"])) for t in win.song.tracks]
            overs = [o for o in overs if o]
            if overs:
                win.say(words.text(" ".join(overs) + " Control+F8 says more.",
                                   [t["name"] for t in win.song.tracks]), raw=True)
        win.engine.send("meters", lambda msg: msg.get("ok") and told(msg))

    # ----- the window -----
    def open(self):
        win = self.win
        if self.dialog is not None:
            return
        dialog = MixerDialog(win, self)
        self.dialog = dialog
        hint = "" if self.once else " Enter opens a line's channel strip; F1 says the keys."
        self.once = True
        n = len(win.song.tracks)
        at = win.track_index if win.song.tracks else n
        dialog.show_lines(at)
        GLib.idle_add(lambda: (dialog.list.get_selected_row() or dialog.list).grab_focus() and False)
        win.say(f"Mixer: {n} track{'s' if n != 1 else ''} and buses, then the whole song.{hint}", log=False)
        try:
            run(win, dialog)
        finally:
            self.dialog = None
            if win.song.tracks:
                win.select_track(min(win.track_index, len(win.song.tracks) - 1))


class MixerDialog(Window):
    KEYS = MIXER_KEYS
    RAW = True      # (the lines are in the chosen words already: mixer.py)

    def __init__(self, win, ui):
        self.ui = ui
        super().__init__(win, "Mixer", 760, 480)
        self.list = self.make_list("Mixer", activated=lambda _r: self.strip())
        self.box.pack_start(self.titled("_Mixer", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.strip_b = self.button("Channel _strip", self.strip)
        self.levels_b = self.button("_Levels now", lambda: self.levels())
        self.close_b = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.strip_b, self.levels_b, self.close_b]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)

    def current(self):
        row = self.list.get_selected_row()
        return row.item if row is not None else None

    def show_lines(self, at=None):
        song = self.win.song
        ids = mixer.line_ids(song)
        rows = [(i, mixer.line_words(song, i)) for i in ids]
        had = self.inside(self.list)
        if isinstance(at, int):
            at = ids[max(0, min(at, len(ids) - 1))]
        at = at if at is not None else self.current()
        self.fill(self.list, rows)
        index = ids.index(at) if at in ids else 0
        self.select(self.list, index, focus=had)

    def refresh(self):
        """Every line anew (a change on one line may show on another: solo)."""
        song = self.win.song
        for i, tid in enumerate(mixer.line_ids(song)):
            row = self.list.get_row_at_index(i)
            if row is None or row.item != tid:
                self.show_lines()
                return
            self.set_row_text(row, mixer.line_words(song, tid))

    def target(self):
        """Points the main window at this line's track; its index, or None
        for the whole song."""
        tid = self.current()
        if tid is None or tid == mixer.SONG:
            return None
        index = mixing.index_of(self.win.song, tid)
        if index >= 0:
            self.win.track_index = index
        return index

    def act(self, track_action, song_action=None):
        index = self.target()
        if index is None:
            if song_action is None:
                self.say("That is for a track or a bus; this is the whole song.", log=False)
                return
            song_action()
        else:
            track_action()
        self.refresh()

    def levels(self, every=False):
        self.ui.say_levels(every=every, tid=None if every else (self.current() or mixer.SONG))

    def strip(self):
        tid = self.current()
        if tid is None:
            return
        dialog = StripDialog(self.win, self.ui, tid)
        GLib.idle_add(lambda: (dialog.list.get_selected_row() or dialog.list).grab_focus() and False)
        name = "the whole song" if tid == mixer.SONG else mixing.by_id(self.win.song, tid)["name"]
        self.say(f"Channel strip of {name}.", log=False)
        run(self.win, dialog)
        self.show_lines(tid)

    def on_key(self, key, ctrl, shift, alt, typing):
        if typing or not self.inside(self.list):
            return False
        win = self.win
        a = win.arrange
        if key == "F8":
            if ctrl:
                self.ui.say_report()
            else:
                self.levels(every=shift)
            return True
        if alt and not ctrl:
            if key in ("Left", "Right"):
                self.act(lambda: a.pan_step(-1 if key == "Left" else 1, fine=shift))
                return True
            if key == "Down" and not shift:
                self.act(a.pan_centre)
                return True
            return False
        if ctrl and key in ("Up", "Down", "KP_Up", "KP_Down"):
            step = 1 if "Up" in key else -1
            if shift:
                win.step_song_volume(step)
                self.refresh()
            else:
                self.act(lambda: win.step_volume(step), lambda: win.step_song_volume(step))
            return True
        if ctrl:
            return False
        actions = {
            "m": lambda: self.act(lambda: win.toggle("mute")),
            "s": lambda: self.act(lambda: win.toggle("solo")),
            "e": self.effects, "b": self.sends, "space": self.play_or_stop,
            "Return": self.strip, "KP_Enter": self.strip,
        }
        action = actions.get(key.lower() if len(key) == 1 else key)
        if action is None:
            return False
        action()
        return True

    def effects(self):
        from . import ui_plugins
        index = self.target()
        ui_plugins.open_effects(self.win, whole_song=index is None)
        self.refresh()

    def sends(self):
        index = self.target()
        if index is None:
            self.say("The whole song has no sends: it is where everything goes.", log=False)
            return
        self.win.mix.open_sends()
        self.refresh()


class StripDialog(Window):
    KEYS = STRIP_KEYS
    RAW = True

    def __init__(self, win, ui, tid):
        self.ui = ui
        self.tid = tid
        name = "the whole song" if tid == mixer.SONG else mixing.by_id(win.song, tid)["name"]
        super().__init__(win, f"Channel strip of {name}", 640, 420)
        self.list = self.make_list(f"Channel strip of {name}", activated=lambda _r: self.enter())
        self.box.pack_start(self.titled("_Settings", self.list), True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.less_b = self.button("_Less", lambda: self.step(-1))
        self.more_b = self.button("_More", lambda: self.step(1))
        self.reset_b = self.button("As it _comes", self.reset)
        self.close_b = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        self.stops = [self.list, self.less_b, self.more_b, self.reset_b, self.close_b]
        for b in self.stops[1:]:
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.show_settings()

    def index(self):
        if self.tid == mixer.SONG:
            return None
        i = mixing.index_of(self.win.song, self.tid)
        if i >= 0:
            self.win.track_index = i
        return i

    def current(self):
        row = self.list.get_selected_row()
        return row.item if row is not None else None

    def show_settings(self, at=None):
        song = self.win.song
        if self.tid != mixer.SONG and mixing.by_id(song, self.tid) is None:
            self.response(Gtk.ResponseType.CLOSE)       # (undone away)
            return
        keys = mixer.strip_keys(song, self.tid)
        rows = [(k, mixer.strip_words(song, self.tid, k)) for k in keys]
        had = self.inside(self.list)
        at = at if at is not None else self.current()
        if self.list.get_row_at_index(0) is not None and [r.item for r in self.list.get_children()] == keys:
            for i, (_k, text) in enumerate(rows):
                self.set_row_text(self.list.get_row_at_index(i), text)
            return
        self.fill(self.list, rows)
        self.select(self.list, keys.index(at) if at in keys else 0, focus=had)

    def done(self, said):
        if said:
            self.win.changed(said)
        self.show_settings()
        row = self.list.get_selected_row()
        if row is not None and said is None:
            self.say(row.get_child().get_text(), log=False)

    def step(self, by, big=False):
        key = self.current()
        win = self.win
        song = win.song
        index = self.index()
        if key == "volume":
            win.volume_changed()
            for _ in range(5 if big else 1):
                if index is None:
                    win.step_song_volume(by)
                else:
                    win.step_volume(by)
            self.show_settings()
            return
        if index is None:
            self.say("Left and Right change the volume; Enter opens the others.", log=False)
            return
        if key == "pan":
            win.arrange.pan_step(by, fine=not big)      # (Page keys: to the next named place)
            self.show_settings()
            return
        if key == "invert":
            self.done(mixer.step_invert(song, index, by))
        elif key == "width":
            win.volume_changed()
            self.done(mixer.step_width(song, index, by * (50 if big else mixer.WIDTH_STEP)))
        elif key == "trim":
            win.volume_changed()
            self.done(mixer.step_trim(song, index, by * (6 if big else 1)))
        else:
            self.say("Enter opens it.", log=False)

    def reset(self):
        key = self.current()
        index = self.index()
        if index is None:
            self.say("Nothing to put back here.", log=False)
            return
        said = mixer.strip_reset(self.win.song, index, key)
        if said is None:
            self.say("Nothing to put back here.", log=False)
            return
        self.done(said)

    def enter(self):
        key = self.current()
        win = self.win
        index = self.index()
        if key == "pan_law":
            choices = [(n, name) for n, name, _w in mixer.PAN_LAWS]
            got = choose(win, self, "Pan law", "Pan laws", choices)
            if got is not None:
                self.done(mixer.set_pan_law(win.song, got))
            return
        if key == "effects":
            from . import ui_plugins
            ui_plugins.open_effects(win, whole_song=index is None)
        elif key == "sends":
            win.mix.open_sends()
        elif key == "output":
            win.mix.open_sends()        # (its last line is the output)
        elif key in ("mute", "solo"):
            win.toggle(key)
        elif key in ("volume", "pan", "invert", "width", "trim"):
            self.say("Left and Right change it; Backspace puts it back as it comes.", log=False)
            return
        self.show_settings()

    def on_key(self, key, ctrl, shift, alt, typing):
        if typing or alt or not self.inside(self.list):
            return False
        if key == "F8":
            self.ui.say_levels(tid=self.tid)
            return True
        if ctrl:
            return False
        actions = {"Left": lambda: self.step(-1), "Right": lambda: self.step(1),
                   "Page_Down": lambda: self.step(-1, big=True), "Page_Up": lambda: self.step(1, big=True),
                   "BackSpace": self.reset, "Return": self.enter, "KP_Enter": self.enter,
                   "space": self.play_or_stop, "m": lambda: self.toggle("mute"), "s": lambda: self.toggle("solo")}
        action = actions.get(key.lower() if len(key) == 1 else key)
        if action is None:
            return False
        action()
        return True

    def toggle(self, what):
        if self.index() is None:
            self.say("The whole song has no mute or solo.", log=False)
            return
        self.win.toggle(what)
        self.show_settings()
