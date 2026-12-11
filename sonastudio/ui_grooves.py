"""Genre starter kits in the window: Grooves in the Library, and New song
from a genre (genres.py writes the notes; this only shows and asks).
Played grooves too: real drummers' grooves, recorded as notes
(playedgrooves.py).

Grooves is a line in the Library. Chosen, Loops shows the genres; Enter
goes into one: its players (drums, bass, chords, melody...), and a line
that makes a new song of that genre; Enter on a player shows its
patterns, each over each of the genre's chord progressions, in the song's
key. Up and Down play each pattern at the song's tempo, with the sound the
genre's band gives it; Enter or Space plays it again, Space or Escape
stops it; Backspace goes back; I says what it is. Control+C copies one:
Control+V pastes it on the track you are on (a drum groove is moved to the
keys of that track's kit), Control+T on a new track with the band's
instrument.

Played grooves is the last line of the genres. Enter gets them the
first time (a 3 MB download, asked first; ui_samples.py does it), then
goes into them: their styles, then tempo ranges, then the grooves, each
said as "Funk, 96 beats a minute, 4 bars, drummer 3, beat". Two lines at
the top of the styles choose what is shown: beats and fills, beats only
or fills only; every length, or 1, 2, 4 or 8 bars only. Up and Down play
each groove as above (on the kit of the drum track you are on, else the
style's kit; with the song when it plays), Control+C copies it,
Control+V pastes it, on the keys of the kit of the drum track it lands
on, Control+T on a new drum track. I says more about it.

New song from a genre (Control+Shift+N, the Song menu, or its line in a
genre) asks for the genre, the tempo, the key and the length, with the
genre's own as the first answers, and makes the band and its first
arrangement.
"""

from gi.repository import GLib, Gtk

from . import genres, grooves, playedgrooves, samples, sounds, ui_plugins, ui_preview, ui_samples
from . import words as musical

KIND = ("grooves", None)
LINE = "Grooves: drums, bass, chords and melodies for any style"


def is_groove(clip):
    return isinstance(clip, dict) and clip.get("kind") == "part" and "_genre" in clip


def have_keys(msg):
    return {p.get("key") for p in (msg or {}).get("instruments", []) if p.get("key")}


class Grooves:
    def __init__(self, win):
        self.win = win
        self.have = None            # the plugin keys there are, once asked (None: not known yet)
        self.asking = False
        self.genre = None           # the genre whose players are shown, or None: the genres
        self.player = None          # the player whose patterns are shown
        self.at_genre = 0
        self.at_player = 0
        self.timer = 0
        self.last_genre = "pop"     # what New song from a genre offers first
        # Played grooves: None (not in them), "styles", "ranges" or "list"
        self.played = None
        self.p_style = None
        self.p_range = None
        self.p_kind = "all"         # playedgrooves.KINDS
        self.p_length = None        # None (every length) or 1, 2, 4, 8 bars
        self.p_at = {}              # where each list was

    # ----- what plays -----
    def ask_plugins(self, then=None):
        win = self.win
        if self.have is not None or self.asking or win.engine is None or not win.engine_ok:
            if then:
                then()
            return

        def got(msg):
            self.asking = False
            self.have = have_keys(msg)
            if then:
                then()
        self.asking = True
        ui_plugins.with_plugins(win, got)

    def key_of(self, g):
        """The song's key, in a mode the genre has (else its first)."""
        song = self.win.song
        mode = song.mode if song.mode in g["progressions"] else genres.modes_of(g)[0]
        return song.root, mode

    # ----- the lists -----
    def label(self, text):
        win = self.win
        win.loop_frame.get_label_widget().set_text_with_mnemonic("_" + win.words(text))
        win.loop_list.get_accessible().set_name(win.words(text))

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

    def show(self):
        self.ask_plugins()
        if self.played is not None:
            self.show_played()
        elif self.genre is None:
            self.show_genres()
        elif self.player is None:
            self.show_players(self.genre)
        else:
            self.show_patterns(self.genre, self.player)

    def show_genres(self, at=None):
        self.genre = self.player = self.played = None
        rows = [(("ggenre", g["id"]), f"{g['name']}: {g['about']}") for g in genres.GENRES]
        rows.append((("played", None), self.played_line()))
        self.put(rows, self.at_genre if at is None else at)
        self.label(f"Grooves, {len(genres.GENRES)} genres")

    # ----- played grooves (playedgrooves.py) -----
    def played_line(self):
        coll = samples.collection(playedgrooves.CID)
        index = playedgrooves.load()
        if index is not None:
            n = len(playedgrooves.all_phrases(index))
            return f"Played grooves: real drummers' grooves and fills, recorded as notes, {n:,}"
        got = ui_samples.getting(self.win).get(playedgrooves.CID, "no")
        if got == "waiting":
            return "Played grooves: waiting their turn to be got. Enter to take them off the list."
        if got is None or got != "no":
            return "Played grooves: being got now" + (f", {got} percent" if got not in (None, "no") else "") + \
                ". Enter to stop."
        size = samples.size_words(samples.download_bytes(coll)) if coll else "small"
        return (f"Played grooves: real drummers' grooves and fills, recorded as notes. Not on this computer yet: "
                f"Enter to get them, a {size} download.")

    def downloads_changed(self):
        """The played grooves came, or began or stopped coming."""
        if self.played is None and self.genre is None:
            row = self.win.loop_list.get_selected_row()
            self.show_genres(row.get_index() if row is not None else None)
        elif self.played is not None and playedgrooves.load() is None:
            self.show_genres(len(genres.GENRES))

    def phrases(self):
        return playedgrooves.all_phrases(playedgrooves.load(), self.p_kind, self.p_length)

    def kind_words(self):
        return {"all": "beats and fills", "beat": "beats only", "fill": "fills only"}[self.p_kind]

    def length_words(self, n=None):
        n = self.p_length if n is None else n
        return "every length" if not n else f"{n} bar{'s' if n != 1 else ''} only"

    def show_played(self, at=None):
        if playedgrooves.load() is None:
            self.show_genres(len(genres.GENRES))
            return
        level = self.played or "styles"
        self.played = level
        got = self.phrases()
        if level == "styles":
            nxt = playedgrooves.KINDS[(playedgrooves.KINDS.index(self.p_kind) + 1) % 3]
            later = playedgrooves.LENGTHS + (None,)
            nlen = later[(later.index(self.p_length) + 1) % len(later)] if self.p_length in later else 1
            rows = [(("pback", None), "Back to the genres"),
                    (("pkind", None), f"Showing {self.kind_words()}. Enter: "
                                      f"{({'all': 'beats and fills', 'beat': 'beats only', 'fill': 'fills only'})[nxt]}"),
                    (("plength", None), f"Lengths: {self.length_words()}. Enter: {self.length_words(nlen)}")]
            rows += [(("pstyle", st), f"{playedgrooves.style_name(st)}: {n:,} groove{'s' if n != 1 else ''}")
                     for st, n in playedgrooves.styles(got)]
            self.put(rows, self.p_at.get("styles", 3) if at is None else at)
            self.label(f"Played grooves, {len(got):,}")
        elif level == "ranges":
            name = playedgrooves.style_name(self.p_style)
            rows = [(("pback", None), "Back to the styles")]
            rows += [(("prange", i), f"{playedgrooves.range_words(i)}: {n:,} groove{'s' if n != 1 else ''}")
                     for i, n in playedgrooves.ranges(got, self.p_style)]
            self.put(rows, 1 if at is None else at)
            self.label(f"Played grooves, {name}")
        else:
            found = playedgrooves.in_range(got, self.p_style, self.p_range)
            rows = [(("pback", None), f"Back to the tempos of {playedgrooves.style_name(self.p_style)}")]
            rows += [(("pgroove", ph), playedgrooves.line(ph)) for ph in found]
            self.put(rows, 1 if at is None else at)
            self.label(f"Played grooves, {playedgrooves.style_name(self.p_style)}, "
                       f"{playedgrooves.range_words(self.p_range).lower()}")

    def played_activated(self, what, thing):
        win = self.win
        if what == "played":
            if playedgrooves.load() is None:
                ui_samples.get_or_stop(win, playedgrooves.CID)
                self.downloads_changed()
                return
            self.at_genre = len(genres.GENRES)
            self.played = "styles"
            self.show_played()
            got = self.phrases()
            win.say(f"Played grooves: {len(got):,} in {len(playedgrooves.styles(got))} styles, by ten drummers. "
                    "Backspace goes back.", log=False)
        elif what == "pkind":
            self.p_kind = playedgrooves.KINDS[(playedgrooves.KINDS.index(self.p_kind) + 1) % 3]
            self.show_played(at=1)
            win.say(f"Showing {self.kind_words()}: {len(self.phrases()):,}.", log=False)
        elif what == "plength":
            later = playedgrooves.LENGTHS + (None,)
            self.p_length = later[(later.index(self.p_length) + 1) % len(later)] if self.p_length in later else 1
            self.show_played(at=2)
            win.say(f"Lengths: {self.length_words()}: {len(self.phrases()):,}.", log=False)
        elif what == "pstyle":
            row = win.loop_list.get_selected_row()
            self.p_at["styles"] = row.get_index() if row else 3
            self.p_style, self.played = thing, "ranges"
            self.show_played()
            n = len(playedgrooves.ranges(self.phrases(), thing))
            win.say(f"{playedgrooves.style_name(thing)}: {n} tempo range{'s' if n != 1 else ''}. "
                    "Backspace goes back.", log=False)
        elif what == "prange":
            row = win.loop_list.get_selected_row()
            self.p_at["ranges"] = row.get_index() if row else 1
            self.p_range, self.played = thing, "list"
            self.show_played()
            n = len(playedgrooves.in_range(self.phrases(), self.p_style, thing))
            win.say(f"{n:,} groove{'s' if n != 1 else ''}. Up and Down play each. Control+C copies one. "
                    "Backspace goes back.", log=False)
        elif what == "pgroove":
            self.hear_now()

    def played_back(self):
        if self.played == "list":
            self.played = "ranges"
            self.show_played(at=self.p_at.get("ranges", 1))
        elif self.played == "ranges":
            self.played = "styles"
            self.show_played()
        else:
            self.show_genres(len(genres.GENRES))
        return True

    def played_kit(self, ph):
        """What plays a played groove when it is heard: (instrument or None,
        kind of kit, volume): the kit of the drum track you are on, else
        the drums of the genre nearest its style."""
        win = self.win
        tracks = win.song.tracks
        if 0 <= win.track_index < len(tracks) and tracks[win.track_index]["sound"] == "drums":
            t = tracks[win.track_index]
            return t.get("instrument"), grooves.drum_family(t), 0
        g = genres.BY_ID.get(playedgrooves.STYLE_GENRES.get(ph["style"], "rock")) or genres.BY_ID["rock"]
        spec = next((sp for sp in g["band"] if sp["role"] == "drums"), None)
        if spec is None:
            return None, "sona", 0
        _base, inst, family = genres.instrument_for(spec, self.have)
        return inst, family, spec["volume"]

    def played_part(self, ph):
        inst, family, volume = self.played_kit(ph)
        try:
            return playedgrooves.part(ph, family, inst, volume)
        except (OSError, ValueError, samples.LibraryError) as e:
            self.win.say(f"That groove could not be read: {e}")
            return None

    def show_players(self, gid, at=None):
        g = genres.BY_ID[gid]
        self.genre, self.player = gid, None
        rows = [(("gback", None), "Back to the genres"),
                (("gnew", gid), "New song from this genre: the band, and a first arrangement")]
        for i, spec in enumerate(g["band"]):
            pats = genres.grooves_of(spec)
            if spec["role"] == "drums":
                n = len([p for p in pats if not p.get("fill")])
                what = f"{n} grooves and a fill"
            else:
                n = len(pats)
                what = f"{n} {'way' if n == 1 else 'ways'} to play, over {len(genres.progressions_of(g, self.key_of(g)[1]))} chord progressions"
            rows.append((("gplayer", i), f"{spec['name']}, {genres.ROLE_WORDS[spec['role']].lower()}: {what}"))
        self.put(rows, self.at_player + 2 if at is None else at)
        self.label(f"Grooves, {g['name']}")

    def pattern_rows(self, g, ti):
        spec = g["band"][ti]
        root, mode = self.key_of(g)
        progs = genres.progressions_of(g, mode)
        rows = []
        for pi, pattern in enumerate(genres.grooves_of(spec)):
            if "groove" in pattern:
                rows.append((("gpattern", (ti, pi, 0)), genres.pattern_words(g, spec, pattern, progs[0], root, mode)))
                continue
            for qi, prog in enumerate(progs):
                rows.append((("gpattern", (ti, pi, qi)), genres.pattern_words(g, spec, pattern, prog, root, mode)))
        return rows

    def show_patterns(self, gid, ti, at=1):
        g = genres.BY_ID[gid]
        self.genre, self.player = gid, ti
        spec = g["band"][ti]
        rows = [(("gback", None), f"Back to the players of {g['name']}")] + self.pattern_rows(g, ti)
        self.put(rows, at)
        self.label(f"Grooves, {g['name']}, {spec['name']}")

    def current(self):
        row = self.win.loop_list.get_selected_row()
        return row.item if row is not None and isinstance(row.item, tuple) else None

    # ----- keys of Loops, while Grooves is chosen -----
    def selected(self):
        self.stop()
        item = self.current()
        if item and item[0] in ("gpattern", "pgroove"):
            self.timer = GLib.timeout_add(250, self.hear_now)

    def activated(self):
        item = self.current()
        if not item:
            return
        what, thing = item
        win = self.win
        if what in ("played", "pkind", "plength", "pstyle", "prange", "pgroove"):
            self.played_activated(what, thing)
            return
        if what == "pback":
            self.back()
            return
        if what == "ggenre":
            self.at_genre = genres.GENRES.index(genres.BY_ID[thing])
            self.at_player = 0
            self.show_players(thing, at=1)
            g = genres.BY_ID[thing]
            win.say(f"{g['name']}: {len(g['band'])} players. Backspace goes back.", log=False)
        elif what == "gplayer":
            self.at_player = thing
            self.show_patterns(self.genre, thing)
            spec = genres.BY_ID[self.genre]["band"][thing]
            n = win.loop_list.get_children().__len__() - 1
            win.say(f"{spec['name']}: {n} pattern{'s' if n != 1 else ''}. Up and Down play each. Control+C "
                    f"copies one. Backspace goes back.", log=False)
        elif what == "gback":
            self.back()
        elif what == "gnew":
            self.new_song(thing)
        elif what == "gpattern":
            self.hear_now()

    def back(self):
        self.stop()
        if self.played is not None:
            return self.played_back()
        if self.player is not None:
            self.show_players(self.genre)
            return True
        if self.genre is not None:
            self.show_genres()
            return True
        return False

    def key(self, key):
        if key == "BackSpace":
            return self.back()
        if key == "space":
            if self.win.auditioning or self.timer:
                self.stop()
            else:
                self.hear_now()
            return True
        if key in ("i", "I"):
            self.about()
            return True
        return False

    def about(self):
        item = self.current()
        win = self.win
        if item and item[0] == "pgroove":
            ph = item[1]
            part = self.played_part(ph)
            if part is not None:
                win.say(f"{playedgrooves.line(ph)}. {len(part['notes'])} hits, as drummer {ph['drummer']} played "
                        f"them at {ph['bpm']}: nothing moved to a grid. Pasted, they follow the song's tempo and play "
                        "on the kit of the drum track they land on. From the Groove MIDI Dataset: the credit goes in "
                        "the credits file when you export.")
            return
        if item and item[0] == "played":
            win.say("Played grooves: about 1,150 drum grooves and fills by ten drummers, recorded as notes on an "
                    "electronic drum kit, from Magenta's Groove MIDI Dataset (CC BY 4.0).")
            return
        if not item or item[0] in ("gback", "pback", "pkind", "plength", "pstyle", "prange"):
            win.say("Choose a genre, a player or a pattern first.")
        elif item[0] in ("ggenre", "gnew"):
            win.say(genres.describe(genres.BY_ID[item[1]]))
        elif item[0] == "gplayer":
            g = genres.BY_ID[self.genre]
            spec = g["band"][item[1]]
            base, inst, _family = genres.instrument_for(spec, self.have)
            plays = sounds.instrument_name(inst, base)
            win.say(f"{spec['name']} of {g['name']}, played by {plays}. Its patterns: "
                    + "; ".join(p["name"] for p in genres.grooves_of(spec)) + ".")
        else:
            part = self.part(item[1])
            win.say(f"{part['name']}: {part['bars']} bar{'s' if part['bars'] != 1 else ''}, "
                    f"{len(part['notes'])} notes, written for {genres.BY_ID[self.genre]['name']} in "
                    f"{musical.key(_key_name(*self.key_of(genres.BY_ID[self.genre])))}. Pasted, it is a part: "
                    f"its notes stay as they are when the song's key changes.")

    # ----- hearing and copying -----
    def part(self, which):
        ti, pi, qi = which
        g = genres.BY_ID[self.genre]
        root, mode = self.key_of(g)
        return genres.groove_part(self.genre, ti, pi, qi, root, mode, self.have)

    def hear_now(self):
        self.timer = 0
        win = self.win
        item = self.current()
        if not item or item[0] not in ("gpattern", "pgroove") or win.engine is None or not win.engine_ok:
            return False
        part = self.part(item[1]) if item[0] == "gpattern" else self.played_part(item[1])
        if part is None:
            return False
        inst = part["_instrument"]
        fields = {"sound": sounds.engine_sound(inst, part["sound"], win.drums, win.patches),
                  "gain_db": sounds.gain_of(inst, part["sound"]) + part["_volume"],
                  "length": part.get("beats") or part["bars"] * 4, "notes": part["notes"]}

        def alone():
            win.stop_audition()
            win.playing = False
            win.stop_polling()
            win.engine.send("audition", win.on_audition, **fields)
        # While the song plays: along with it, in time, on the groove's own
        # instrument (ui_preview.py); else on its own, as before.
        if not ui_preview.hear(win, fields, alone):
            alone()
        return False

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.win.stop_audition()

    def copy(self):
        win = self.win
        item = self.current()
        if not item or item[0] not in ("gpattern", "pgroove"):
            win.say("Choose a pattern first: Enter on a genre, then on a player.")
            return
        part = self.part(item[1]) if item[0] == "gpattern" else self.played_part(item[1])
        if part is None:
            return
        win.clipboard = part
        if win.copied_once:
            win.say(f"Copied {part['name']}.")
        else:
            win.copied_once = True
            win.say(f"Copied {part['name']}. In Song, go to a bar and paste it with Control+V, or on a new "
                    "track with Control+T.")

    # ----- a new song -----
    def new_song(self, gid=None):
        """Asks for the genre, tempo, key and length, then makes the song."""
        if gid:
            self.last_genre = gid
        self.ask_plugins(lambda: self.ask_new_song())

    def ask_new_song(self):
        win = self.win
        choice = ask(win, self.last_genre)
        if choice is None:
            return
        gid, tempo, key, bars = choice
        self.last_genre = gid
        if not win.keep_changes():
            return
        song, words = genres.new_song(gid, tempo=tempo, key=key, bars=bars, have=self.have,
                                      sampled=samples.installed())
        win.stop()
        win.stop_audition()
        win.song = song
        win.playhead, win.track_index, win.loop_on, win.loop_range = 0.0, 0, False, None
        win.arrange.song_changed()
        win.volume_changed()
        win.changed(words)
        # Sampled instruments (VSCO 2, the Salamander piano) are measured
        # once for how loud to play them, as when one is chosen by hand.
        for index, track in enumerate(song.tracks):
            inst = track.get("instrument")
            if inst and "gain_db" not in inst:
                def took(new, index=index, track=track):
                    if win.song is song and index < len(song.tracks) and song.tracks[index] is track:
                        track["instrument"] = new
                        win.sync()
                ui_plugins.with_gain(_Owner(win), inst, track["sound"], took)


def _key_name(root, mode):
    from . import loops
    return loops.key_name(root, mode)


class _Owner:
    """The owner of a measurement made for a new song."""

    def __init__(self, win):
        self.win, self.serial, self.hearing = win, 0, False

    def wanted(self):
        return True

    def say(self, text, log=True):
        self.win.say(text, log=log)


def ask(win, gid):
    """The question: (genre id, tempo, key, bars), or None (Escape)."""
    dialog = Gtk.Dialog(title=win.words("New song from a genre"), transient_for=win, modal=True)
    dialog.add_button("_Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("_Make the song", Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_spacing(6)
    box.set_border_width(8)
    grid = Gtk.Grid(row_spacing=6, column_spacing=8)
    box.pack_start(grid, False, False, 0)

    def labelled(row, text, widget, name):
        lab = Gtk.Label(label=win.words(text), use_underline=True, xalign=0)
        lab.set_mnemonic_widget(widget)
        widget.get_accessible().set_name(win.words(name))
        grid.attach(lab, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)

    genre_combo = Gtk.ComboBoxText()
    for g in genres.GENRES:
        genre_combo.append(g["id"], g["name"])
    tempo = Gtk.SpinButton.new_with_range(40, 240, 1)
    tempo.set_activates_default(True)
    key_combo = Gtk.ComboBoxText()
    length_combo = Gtk.ComboBoxText()
    about = Gtk.Label(xalign=0)
    about.set_line_wrap(True)
    about.set_max_width_chars(60)
    labelled(0, "_Genre:", genre_combo, "Genre")
    labelled(1, "_Tempo, beats a minute:", tempo, "Tempo, beats a minute")
    labelled(2, "_Key:", key_combo, "Key")
    labelled(3, "_Length:", length_combo, "Length")
    box.pack_start(about, False, False, 0)
    state = {"keys": [], "lengths": [], "said": False}

    def name_buttons():
        # The button inside each drop-down says its name and what is chosen.
        for combo, name in ((genre_combo, "Genre"), (key_combo, "Key"), (length_combo, "Length")):
            found = []

            def look(w):
                if isinstance(w, Gtk.ToggleButton):
                    found.append(w)
                elif isinstance(w, Gtk.Container):
                    w.forall(look)
            combo.forall(look)
            for b in found:
                b.get_accessible().set_name(win.words(f"{name}: {combo.get_active_text() or ''}"))

    def genre_changed(_combo):
        g = genres.BY_ID[genre_combo.get_active_id()]
        tempo.set_value(g["tempo"][1])
        key_combo.remove_all()
        state["keys"] = genres.key_choices(g)
        with musical.using(musical.family_of_genre(g["id"])):     # automatic: the genre's own words
            for k in state["keys"]:
                key_combo.append_text(musical.key(_key_name(*k)) if musical.symbols() else _key_name(*k))
        key_combo.set_active(0)
        length_combo.remove_all()
        state["lengths"] = g["lengths"]
        for n in g["lengths"]:
            length_combo.append_text(win.words(f"{n} bars"))
        length_combo.set_active(1 if len(g["lengths"]) > 1 else 0)
        text = genres.describe(g)
        about.set_text(win.words(text))
        genre_combo.get_accessible().set_description(win.words(text))
        name_buttons()
        if state["said"]:
            win.speak(f"{g['about']}. {g['tempo'][1]} beats a minute{genres.pulse_words(g, g['tempo'][1])}, "
                      f"{genres.meter_words(g)}.")
        state["said"] = True

    genre_combo.connect("changed", genre_changed)
    key_combo.connect("changed", lambda _c: name_buttons())
    length_combo.connect("changed", lambda _c: name_buttons())
    genre_combo.set_active_id(gid if gid in genres.BY_ID else "pop")
    dialog.show_all()
    name_buttons()
    genre_combo.grab_focus()
    answer = dialog.run()
    tempo.update()
    result = None
    if answer == Gtk.ResponseType.OK and genre_combo.get_active_id():
        k = key_combo.get_active()
        n = length_combo.get_active()
        result = (genre_combo.get_active_id(), tempo.get_value_as_int(),
                  state["keys"][max(0, k)], state["lengths"][max(0, n)])
    dialog.destroy()
    return result


def paste(win, times=1, new_track=False):
    """Control+V (Control+T) with a groove copied: pasted like any part; a
    new track gets the band's instrument and name, and a drum groove plays
    on the keys of the kit of the track it lands on."""
    clip = win.clipboard
    song = win.song
    before = len(song.tracks)
    index, words = song.paste(clip, win.playhead, win.track_index, times, new_track=new_track)
    if not words.startswith("Pasted "):
        win.say(words)
        return
    landed = song.tracks[index]
    if len(song.tracks) > before and clip.get("_instrument") is not None:
        old = landed["name"]
        landed["instrument"] = dict(clip["_instrument"])
        landed["name"] = sounds.unique_name(song, clip["_track_name"], landed)
        landed["volume"] = int(clip.get("_volume", 0))
        words = words.replace(f" on {old},", f" on {landed['name']},", 1)
    elif len(song.tracks) > before:
        landed["volume"] = int(clip.get("_volume", 0))
    if clip["sound"] == "drums" and sounds.family(landed["sound"]) == "drums":
        family = grooves.drum_family(landed)
        if clip.get("_td11") is not None:
            # A played groove: the drummer's own keys, on this kit's keys.
            for item in landed["items"]:
                lp = item["loop"]
                if lp.get("name") == clip["name"] and lp.get("notes") == clip["notes"]:
                    lp["notes"] = playedgrooves.to_kit(clip["_td11"], family)
        elif family != clip["_family"]:
            for item in landed["items"]:
                lp = item["loop"]
                if lp.get("name") == clip["name"] and lp.get("notes") == clip["notes"]:
                    lp["notes"] = grooves.remap_drums(lp["notes"], clip["_family"], family)
    win.select_track(index)
    win.changed(win.arrange.pasted(words))
