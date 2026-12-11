"""Sona Studio's window side of clips, levels, exports and templates.

    clips.py      the clip at the playhead: next and previous, moving,
                  splitting, and a clip of sound's own volume and fades
    levels.py     how loud the song or a track is, in words
    templates.py  a song's tracks kept to start new songs from

The window (sona-studio) makes one EditUI and calls it from its keys
(track_key in Song, window_key anywhere); the track's menu has a "Clip"
submenu from here, and the Song menu (F10) lines from here. What is done
and said is worked out in clips.py, levels.py and templates.py, which have
no window, so the tests can try them.

Keys:

  In Song
    Page Down, Page Up      the next clip on this track, the one before
    Shift+Left, Shift+Right the clip at the playhead a beat earlier, later
    Control+Shift+Left/Right  a bar earlier, later
    Control+K               split the clip at the playhead in two there
    Shift+Enter             the clip's menu: volume, normalize, fades

  Anywhere
    Shift+Space             while the song plays: stop, and the playhead
                            stays where it stopped
    Control+L               how loud the whole song is
    Control+Shift+L         how loud the track you are on is, on its own
"""

import os

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import clips, levels, library, templates  # noqa: E402
from . import words as musical  # noqa: E402



class EditUI:
    def __init__(self, win, studio_folder, cache_folder):
        self.win = win
        self.studio_folder = studio_folder      # functions: the folders can change with the person's settings
        self.cache_folder = cache_folder
        self.busy = False                       # measuring or exporting tracks
        self.split_once = False

    # ----- keys -----
    def track_key(self, key, ctrl, shift, alt):
        """A key in Song, before the window's own. True if dealt with."""
        if alt:
            return False
        if key in ("Page_Down", "Next", "KP_Page_Down", "KP_Next", "Page_Up", "Prior", "KP_Page_Up", "KP_Prior") \
                and not ctrl and not shift:
            self.go_to_clip(1 if "Down" in key or "Next" in key else -1)
            return True
        if shift and key in ("Left", "Right", "KP_Left", "KP_Right"):
            self.nudge(1 if "Right" in key else -1, "bar" if ctrl else "beat")
            return True
        if ctrl and not shift and key in ("k", "K"):
            self.split()
            return True
        if shift and not ctrl and key in ("Return", "KP_Enter"):
            row = self.win.track_list.get_selected_row()
            self.clip_menu(row or self.win.track_list)
            return True
        return False

    def window_key(self, key, lower, ctrl, shift, alt, typing):
        """A key anywhere in the window. True if dealt with."""
        win = self.win
        if alt or typing:
            return False
        if key == "space" and shift and not ctrl:
            if win.playing and not (win.midi.recording or win.mic.recording):
                self.stop_here()
                return True
            return False            # Space as ever
        if ctrl and lower == "l":
            self.measure(win.track_index if shift else None)
            return True
        return False

    # ----- moving about -----
    def stop_here(self):
        """Stops the song, and the playhead stays where it stopped (on the
        beat it was in)."""
        win = self.win
        beat = float(int(win.play_beat))
        if win.loop_on:
            a, b = win.loop_bars()
            beat = min(max(beat, a), b - 1)
        win.stop()
        from .song import place_words
        win.move_playhead(beat, f"Stopped. The playhead is at {place_words(beat, False)}"
                          f"{win.arrange.where_words(beat).replace('In ', ', in ').rstrip('. ')}.")

    def go_to_clip(self, direction):
        win = self.win
        beat, words = clips.next_clip(win.song, win.track_index, win.playhead, direction)
        if beat is None:
            win.say(words, log=False)
            return
        win.move_playhead(beat, words[0].upper() + words[1:])

    def nudge(self, beats, unit=None):
        win = self.win
        if win.midi.recording or win.mic.recording:
            win.say("Recording. Space stops it.", log=False)
            return
        new, words = clips.nudge(win.song, win.track_index, win.playhead, beats, unit)
        if new is not None:
            win.playhead = float(new)
        win.changed(words) if new is not None else win.say(words)

    def split(self):
        win = self.win
        words = clips.split(win.song, win.track_index, win.playhead)
        if not words.startswith("Split "):
            win.say(words)
            return
        if not self.split_once:
            self.split_once = True
            words += " Delete takes away the half at the playhead; Control+Z puts it back as it was."
        win.changed(words)

    # ----- a clip of sound -----
    def clip_change(self, words):
        self.win.volume_changed()       # "too loud" is listened for anew
        self.win.changed(words)

    def normalize(self):
        win = self.win
        item, why = clips._sound_clip(win.song, win.track_index, win.playhead)
        if item is None:
            win.say(why)
            return
        loop = item["loop"]
        path = win.resolve(loop)
        if path is None:
            win.say(f"The sound file of {loop['name']} is missing, so it can't be normalized.")
            return
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        track = win.current_track()

        def measured(msg):
            if not msg.get("ok"):
                win.say(msg.get("error", f"{loop['name']} could not be measured."))
                return
            if track not in win.song.tracks or item not in track["items"]:
                win.say("The clip changed while it was measured; nothing was done.")
                return
            base = 0.0 if loop.get("source") == "recording" else library.gain_for(loop)
            self.clip_change(clips.normalize(win.song, item, msg.get("peak_db"), base))
        win.engine.send("file_peak", measured, **clips.peak_question(loop, path, win.song.tempo))

    # ----- how loud -----
    def measure(self, track_index=None):
        """How loud the whole song is (as you hear it: mute and solo count),
        or one track on its own. The engine plays it into a file, as fast
        as it can, and measures that."""
        win = self.win
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        if self.busy:
            win.say("Still measuring or exporting. A moment.")
            return
        end = win.song.end()
        if not end:
            win.say("The song is empty, so there is nothing to measure.")
            return
        track = None
        if track_index is not None:
            track = win.song.tracks[track_index] if 0 <= track_index < len(win.song.tracks) else None
            if track is None:
                win.say("The song is empty.")
                return
            if not track["items"]:
                win.say(f"{track['name']} has nothing on it.")
                return
        win.stop()
        win.stop_audition()
        path = os.path.join(self.cache_folder(), "measure.wav")
        what = track["name"] if track else "The whole song"
        win.say(f"Measuring {what if track else 'the whole song'}.")
        self.busy = True

        def done(msg):
            self.busy = False
            try:
                os.remove(path)
            except OSError:
                pass
            if track is not None:
                win.sync()          # every track as it was
            if msg.get("ok"):
                win.say(levels.words(what, msg, 0.0, win.song.tempos))
            else:
                win.say(f"{what} could not be measured. {msg.get('error', '')}")

        def render(_msg=None):
            win.engine.send("render", done, path=path, start=0, end=end, tail=2, measure=True)

        if track is None:
            render()
        else:
            self.send_alone(win.song.tracks.index(track), render)

    def send_alone(self, index, then):
        """Sends the song to the engine with only one track to be heard."""
        win = self.win
        tracks = win.song.engine_tracks(win.drums, win.patches, win.resolve)
        for i, t in enumerate(tracks):
            t["audible"] = i == index
        win.engine.send("song", then, bpm=win.song.tempo, tempos=win.song.engine_tempos(), master_db=win.song.master_db(),
                        effects=win.song.engine_effects(), tracks=tracks)

    # ----- exports -----
    def export_marked(self):
        """The bars marked with [ and ] as a sound file of their own."""
        win = self.win
        if win.loop_range is None:
            win.say("No bars are marked. In Song, [ marks the first bar and ] the last; then export them.")
            return
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        a, b = win.loop_range
        from .song import bars_words
        name = f"{win.song.name.replace('/', '-')}, {bars_words(a, b)}.wav"
        path = os.path.join(self.studio_folder(), name)
        win.stop()
        win.stop_audition()
        win.say(f"Exporting {bars_words(a, b)} as a sound file.")
        win.engine.send("render", lambda m: win.on_exported(m, path), path=path, start=a, end=b, tail=2)

    def export_tracks(self):
        """Each track that is heard, as a sound file of its own, all as long
        as the song, so that they line up when put together elsewhere."""
        win = self.win
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        if self.busy:
            win.say("Still measuring or exporting. A moment.")
            return
        end = win.song.end()
        todo = [i for i, t in enumerate(win.song.tracks) if t["items"] and win.song.audible(t)]
        if not end or not todo:
            win.say("The song is empty, so there is nothing to export." if not end else "Every track is muted.")
            return
        win.stop()
        win.stop_audition()
        folder_name = f"{win.song.name.replace('/', '-')} tracks"
        folder = os.path.join(self.studio_folder(), folder_name)
        n = len(todo)
        win.say(f"Exporting {n} tracks, each as a sound file of its own." if n != 1
                else "Exporting 1 track as a sound file of its own.")
        self.busy = True
        made, loud, failed = [], [], []

        def next_one(k):
            if k >= len(todo):
                finish()
                return
            i = todo[k]
            track = win.song.tracks[i]
            path = os.path.join(folder, f"{k + 1:02d} {track['name'].replace('/', '-')}.wav")

            def rendered(msg):
                if msg.get("ok"):
                    made.append(track["name"])
                    if msg.get("too_loud"):
                        loud.append(track["name"])
                else:
                    failed.append(track["name"])
                next_one(k + 1)
            self.send_alone(i, lambda _m: win.engine.send("render", rendered, path=path, start=0, end=end,
                                                          tail=2))

        def finish():
            self.busy = False
            win.sync()
            words = (f"Exported {len(made)} track{'s' if len(made) != 1 else ''} to Music, Sona Studio, "
                     f"{folder_name}. Each is as long as the song, so they line up.")
            if failed:
                words += f" Not exported: {', '.join(failed)}."
            if loud:
                words += f" Too loud in places, so it distorts: {', '.join(loud)}."
            win.say(words)
        next_one(0)

    # ----- templates -----
    def save_template(self):
        win = self.win
        if not win.song.tracks:
            win.say("The song has no tracks, so there is nothing to keep as a template.")
            return
        name = win.ask_text("Save as a template", "Name of the template:",
                            win.song.name if win.song.name != "New song" else "")
        if not name:
            return
        name = name.replace("/", "-")
        if name in templates.names(self.studio_folder()):
            if win.ask_choice(f"There is already a template called {name}. Replace it?",
                              [("Cancel", False), ("Replace", True)]) is not True:
                return
        _ok, words = templates.save(win.song, self.studio_folder(), name)
        win.say(words)

    def new_from_template(self, name):
        win = self.win
        if not win.keep_changes():
            return
        song, words = templates.new_song(self.studio_folder(), name)
        if song is None:
            win.say(words)
            return
        win.stop()
        win.stop_audition()
        win.song = song
        win.playhead, win.track_index, win.loop_on, win.loop_range = 0.0, 0, False, None
        win.arrange.song_changed()
        win.volume_changed()
        win.changed(words)

    # ----- menus -----
    def fill_song_menu(self, menu):
        """The Song menu's lines from here (ui_arrange.fill_menu)."""
        win = self.win

        def item(label, action, into=menu):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _m: action())
            into.append(mi)
            return mi

        menu.append(Gtk.SeparatorMenuItem())
        item("How loud is the whole song (Control+L)", lambda: self.measure(None))
        item("How loud is this track on its own (Control+Shift+L)", lambda: self.measure(win.track_index))
        menu.append(Gtk.SeparatorMenuItem())
        item("Export the song (Control+E)", win.export)
        item("Export the marked bars", self.export_marked)
        item("Export each track as a sound file of its own", self.export_tracks)
        menu.append(Gtk.SeparatorMenuItem())
        genre = Gtk.MenuItem.new_with_mnemonic("New song from a _genre... (Control+Shift+N)")    # ui_grooves.py
        genre.connect("activate", lambda _m: win.grooves.new_song())
        menu.append(genre)
        item("Save as a template...", self.save_template)
        names = templates.names(self.studio_folder())
        if not names:
            item("New song from a template: none saved yet",
                 lambda: win.say("No templates yet. Save as a template, in this menu, keeps this song's "
                                 "tracks and their sounds to start new songs from."))
        else:
            top = Gtk.MenuItem(label=f"New song from a template ({len(names)})")
            inner = Gtk.Menu()
            for n in names:
                item(n, lambda n=n: self.new_from_template(n), inner)
            top.set_submenu(inner)
            menu.append(top)
        # Words (words.py): automatic (the song's own), or producer,
        # classical, jazz or band, a choice of the person's; then the
        # song's own words. These lines keep their own words in every mode
        # (keep_words: win.words_menu leaves them).
        menu.append(Gtk.SeparatorMenuItem())
        top = Gtk.MenuItem(label="Words")
        top.keep_words = True
        inner = Gtk.Menu()
        group = None
        for mode in musical.CHOICES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(group, musical.MENU_LABELS[mode])
            group = radio
            radio.keep_words = True
            radio.set_active(musical.choice() == mode)
            radio.connect("toggled", lambda m, mode=mode: m.get_active() and win.set_words(mode))
            inner.append(radio)
        sep = Gtk.SeparatorMenuItem()
        sep.keep_words = True
        inner.append(sep)
        song = win.song
        now = musical.FAMILY_NAMES.get(song.words, "None yet")
        whence = {"genre": ", from its genre", "loops": ", from its loops", "song": ", from its loops",
                  "chosen": ", chosen by you"}.get(song.words_from, "") if song.words else ""
        this = Gtk.MenuItem(label=f"This song's words: {now}{whence}")
        this.keep_words = True
        sub = Gtk.Menu()
        for family in musical.MODES:
            # Plain lines, not a radio group: a song may have none yet.
            label = f"{musical.FAMILY_NAMES[family]} words" + (" (now)" if song.words == family else "")
            mi = Gtk.MenuItem(label=label)
            mi.keep_words = True
            mi.connect("activate", lambda _m, f=family: win.set_song_words(f))
            sub.append(mi)
        again = Gtk.MenuItem(label="Decide again, from its loops")
        again.keep_words = True
        again.connect("activate", lambda _m: win.set_song_words(None))
        sub.append(again)
        this.set_submenu(sub)
        inner.append(this)
        top.set_submenu(inner)
        menu.append(top)

    def fill_clip_menu(self, menu):
        """The lines for the clip at the playhead (its own menu, Shift+Enter,
        and a submenu of the track's menu)."""
        win = self.win
        track = win.current_track()
        item_ = win.song.item_at(track, win.playhead) if track else None
        loop = item_["loop"] if item_ else None
        sound = loop is not None and clips.is_sound(loop)
        s = clips.settings(loop) if sound else None

        def item(label, action, into=menu):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _m: action())
            into.append(mi)

        item("Next clip (Page Down)", lambda: self.go_to_clip(1))
        item("Previous clip (Page Up)", lambda: self.go_to_clip(-1))
        item("A beat earlier (Shift+Left)", lambda: self.nudge(-1, "beat"))
        item("A beat later (Shift+Right)", lambda: self.nudge(1, "beat"))
        item("A bar earlier (Control+Shift+Left)", lambda: self.nudge(-1, "bar"))
        item("A bar later (Control+Shift+Right)", lambda: self.nudge(1, "bar"))
        win.nudge.fill_clip_menu(menu, item)      # by the nudge amount, slip, trim (ui_nudge.py)
        item("Split it in two here (Control+K)", self.split)
        menu.append(Gtk.SeparatorMenuItem())
        why = (lambda: win.say(clips._sound_clip(win.song, win.track_index, win.playhead)[1]))
        if not sound:
            item("Volume, normalize and fades: for recordings and recorded loops", why)
            return
        item(f"Its own volume louder, now {clips.db_words(s['db'])}",
             lambda: self.clip_change(clips.step_volume(win.song, win.track_index, win.playhead, 1)))
        item("Its own volume quieter",
             lambda: self.clip_change(clips.step_volume(win.song, win.track_index, win.playhead, -1)))
        item("Normalize: its loudest moment a decibel below the top", self.normalize)
        for which, title in (("fade_in", "Fade in"), ("fade_out", "Fade out")):
            now = s[which]
            top = Gtk.MenuItem(label=f"{title}, now {clips.beats_words(now) if now else 'none'}")
            inner = Gtk.Menu()
            for beats in clips.FADES:
                label = "None" if not beats else f"Over {clips.beats_words(beats)}"
                if abs(beats - now) < 1e-6:
                    label += " (now)"
                item(label, lambda w=which, b=beats: self.clip_change(
                    clips.set_fade(win.song, win.track_index, win.playhead, w, b)), inner)
            top.set_submenu(inner)
            menu.append(top)
        item("As it came: no volume of its own, no fades",
             lambda: self.clip_change(clips.as_it_came(win.song, win.track_index, win.playhead)))

    def clip_title(self):
        win = self.win
        track = win.current_track()
        found = win.song.item_at(track, win.playhead) if track else None
        return f"The clip here: {found['loop']['name']}" if found else "The clip here: none"

    def add_to_track_menu(self, menu):
        """A submenu of the track's menu (ui_plugins.track_menu)."""
        inner = Gtk.Menu()
        self.fill_clip_menu(inner)
        top = Gtk.MenuItem(label=f"{self.clip_title()} (Shift+Enter)")
        top.set_submenu(inner)
        menu.append(top)

    def clip_menu(self, widget):
        """Shift+Enter in Song: the clip's menu."""
        win = self.win
        track = win.current_track()
        if track is None:
            win.say("The song is empty.")
            return None
        menu = Gtk.Menu()
        title = Gtk.MenuItem(label=self.clip_title())
        title.connect("activate", lambda _m: win.say(win.song.what_is_at(win.playhead)))
        menu.append(title)
        self.fill_clip_menu(menu)
        win.words_menu(menu)          # musicians' words, when they are on (words.py)
        menu.show_all()
        menu.attach_to_widget(widget, None)
        menu.popup_at_widget(widget, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
        menu.select_first(True)
        return menu
