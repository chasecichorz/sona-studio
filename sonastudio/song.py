"""A song: tracks, each with loops placed at bars. No window here, so the
tests can try everything the keys do.

Places are counted in beats from the start of the song (beat 0 is the
start of bar 1; four beats to a bar). Every change that can be undone
goes through change(), which keeps the song as it was and a few words
saying what was done, for "Undid ...".
"""

import copy
import json
import os

from . import bars, clips, controls, guard, kits, library, loops, octave, pan, recordings, samples, sounds
from . import words as musical

BEATS_PER_BAR = 4
MAX_BARS = 999
FORMAT = "sona-studio-song"
EXTENSION = ".sona-song"

# Volumes are whole decibels away from "normal": for a track, the level its
# sound comes at (every sound is balanced to be about as loud as the
# others); for the whole song, the level that leaves room for a band.
TRACK_VOLUME = (-30, 12)
SONG_VOLUME = (-30, 6)
MASTER_DB = -6.0     # the whole song at normal volume, in the engine


def loop_beats(loop):
    """How many beats a loop lasts in the song: its "beats" for a recorded
    loop, four to each of its bars for one written as notes."""
    return loop.get("beats") or loop["bars"] * BEATS_PER_BAR


def song_copy(loop):
    """What a song keeps of a loop: everything needed to play it, without
    the search words the browser adds."""
    return {k: copy.deepcopy(v) for k, v in loop.items() if not k.startswith("_") and k != "tags"}


def is_audio(loop):
    return loop.get("kind") == "audio"


def sound_name(sound):
    return (loops.SOUNDS.get(sound) or library.AUDIO_SOUNDS.get(sound) or {}).get("name", "Track")


def volume_words(db):
    """'normal volume', '3 decibels quieter', '1 decibel louder'."""
    if musical.on():
        return musical.dynamics(db)       # 'mezzo forte', 'a little over piano'
    db = int(db)
    if db == 0:
        return "normal volume"
    return f"{abs(db)} decibel{'s' if abs(db) != 1 else ''} {'louder' if db > 0 else 'quieter'}"


def as_volume(value, limits):
    """A volume read from a song file, kept inside its limits."""
    try:
        return max(limits[0], min(limits[1], int(round(float(value)))))
    except (TypeError, ValueError):
        return 0


def bar_of(beat):
    return int(beat // BEATS_PER_BAR) + 1


def place_words(beat, capital=True):
    """'Bar 9', or 'Bar 9 beat 3' when not on the first beat."""
    if musical.on():
        return musical.place(beat, capital)   # 'Measure 9, beat 3'
    bar = bar_of(beat)
    within = beat - (bar - 1) * BEATS_PER_BAR
    words = f"bar {bar}" if within < 0.001 else f"bar {bar} beat {int(within) + 1}"
    return words[0].upper() + words[1:] if capital else words


def bars_words(start, end):
    """'bar 9' or 'bars 9 to 12' for the bars something covers."""
    if musical.on():
        return musical.span(start, end)
    first, last = bar_of(start), bar_of(end - 0.001)
    return f"bar {first}" if first == last else f"bars {first} to {last}"


class Song:
    def __init__(self, name="New song"):
        self.name = name
        self.tempo = 110
        self.root = 0
        self.mode = "major"
        self.follow_key = True      # recorded loops are moved to the song's key
        self.volume = 0             # the whole song, decibels from normal
        self.volume_run = None      # (whose, from): volume steps that undo as one
        self.effects = []           # the effects of the whole song (sounds.py)
        self.sections = []          # names for parts of the song: [{"beat", "name"}] (bars.py)
        # The song's own words (words.py, automatic): "producer", "classical",
        # "jazz" or "band", and where they came from ("genre", "loops",
        # "song" for an old song's loops, "chosen"); None until decided.
        # Not undone: once decided they stay.
        self.words = None
        self.words_from = None
        self.word_votes = []        # what the first additions told, until it is decided
        self.moved = None           # how places moved with the last change of bars (bars.py)
        self.next_effect = 1
        self.tracks = []
        self.next_track = 1
        self.undo_stack = []
        self.redo_stack = []
        self.changed = False
        self.path = None

    # ----- what there is -----
    @staticmethod
    def item_length(item):
        return loop_beats(item["loop"])

    def item_end(self, item):
        return item["start"] + self.item_length(item)

    def end(self):
        """Where the last loop ends (0 for an empty song)."""
        return max((self.item_end(i) for t in self.tracks for i in t["items"]), default=0)

    def item_at(self, track, beat):
        for item in track["items"]:
            if item["start"] <= beat < self.item_end(item):
                return item
        return None

    def is_free(self, track, start, length):
        return all(self.item_end(i) <= start or i["start"] >= start + length for i in track["items"])

    def track_words(self, track):
        words = track["name"]
        if track.get("mute"):
            words += ", muted"
        if track.get("solo"):
            words += ", solo"
        return words

    def what_is_at(self, beat):
        """'Bar 9: Drum kit, Basic beat; Electric bass, Pop bass.'"""
        here = []
        for track in self.tracks:
            item = self.item_at(track, beat)
            if item:
                here.append(f"{self.track_words(track)}, {item['loop']['name']}")
        where = place_words(beat)
        if not here:
            return f"{where}: nothing." if self.tracks else f"{where}: nothing. The song is empty."
        return f"{where}: " + "; ".join(here) + "."

    def row_words(self, track):
        """A track as its line in Song says it: with its octave and its
        volume, when they are not as the track comes."""
        words = self.track_words(track)
        if pan.of(track):
            words += f", {pan.words(pan.of(track))}"       # left or right of the centre (pan.py)
        if octave.of(track):
            words += f", {octave.words(octave.of(track))}"
        if track.get("volume"):
            words += f", {volume_words(track['volume'])}"
        return words + guard.row_note(track)       # its sound crashed and is switched off

    def audible(self, track):
        if any(t.get("solo") for t in self.tracks):
            return bool(track.get("solo"))
        return not track.get("mute")

    def key_words(self):
        return loops.key_name(self.root, self.mode)

    # ----- changes that can be undone -----
    def _snapshot(self):
        return {"tempo": self.tempo, "root": self.root, "mode": self.mode, "volume": self.volume,
                "effects": copy.deepcopy(self.effects), "next_effect": self.next_effect,
                "sections": copy.deepcopy(self.sections),
                "tracks": copy.deepcopy(self.tracks), "next_track": self.next_track}

    def _restore(self, snap):
        self.tempo, self.root, self.mode = snap["tempo"], snap["root"], snap["mode"]
        self.volume = snap.get("volume", 0)
        self.effects = copy.deepcopy(snap.get("effects", []))
        self.next_effect = max(self.next_effect, snap.get("next_effect", 1))
        self.sections = copy.deepcopy(snap.get("sections", []))
        self.tracks, self.next_track = copy.deepcopy(snap["tracks"]), snap["next_track"]
        self.volume_run = None

    def change(self, words):
        """Call before changing the song; words say what the change is."""
        self.undo_stack.append((words, self._snapshot()))
        del self.undo_stack[:-200]
        self.redo_stack.clear()
        self.changed = True
        self.volume_run = None

    def undo(self):
        if not self.undo_stack:
            return "Nothing to undo."
        words, snap = self.undo_stack.pop()
        self.redo_stack.append((words, self._snapshot()))
        bars.carry(self, snap, self.redo_stack[-1][1], back=True)      # how places moved, for the window
        self._restore(snap)
        self.changed = True
        return f"Undid: {words}."

    def redo(self):
        if not self.redo_stack:
            return "Nothing to redo."
        words, snap = self.redo_stack.pop()
        self.undo_stack.append((words, self._snapshot()))
        bars.carry(self, snap, self.undo_stack[-1][1], back=False)     # how places moved, for the window
        self._restore(snap)
        self.changed = True
        return f"Redid: {words}."

    def new_track(self, sound):
        name = sound_name(sound)
        names = {t["name"] for t in self.tracks}
        if name in names:
            n = 2
            while f"{name} {n}" in names:
                n += 1
            name = f"{name} {n}"
        track = {"id": f"t{self.next_track}", "name": name, "sound": sound,
                 "mute": False, "solo": False, "volume": 0, "instrument": None, "effects": [], "items": []}
        self.next_track += 1
        self.tracks.append(track)
        return track

    def first_room(self, track, beat, length):
        """The first place at or after the beat where the track has room
        for so many beats: the beat itself, or the end of the loops that
        are in the way."""
        place = beat
        for _ in range(10000):
            blocking = [self.item_end(i) for i in track["items"]
                        if i["start"] < place + length and self.item_end(i) > place]
            if not blocking:
                return place
            place = max(blocking)
        return place

    def paste(self, loop, beat, track_index, times=1, new_track=False):
        """Puts the loop at the beat, "times" times one after another, on
        the track the person is on if that track can play it (takes()):
        any loop of notes on any track of notes, played by that track's
        sound; any drum loop on a drum track; any recorded loop on a track
        of recorded loops. Where that track already has a loop, the paste
        goes on after it, so pasting again and again carries the track on.
        A loop the track can't play goes on a track with the loop's own
        sound and room there, or on a new track, and the words end with why;
        with new_track it always goes on a new track with its own sound.
        Returns (index of the track it went on, words to say)."""
        times = max(1, min(64, int(times)))
        vote = musical.loop_vote(loop)          # before the copy: a groove's genre is in "_genre"
        loop = song_copy(loop)
        if is_audio(loop) and not loop.get("stretch", True):
            # Played as it is: it takes the beats its seconds fill now.
            loop["beats"] = library.beats_at(loop, self.tempo)
        length = loop_beats(loop)
        total = length * times
        if beat + total > MAX_BARS * BEATS_PER_BAR:
            return track_index, f"That would go past bar {MAX_BARS}, the end."
        what = loop["name"] + ("" if times == 1 else f" {times} times")
        here = self.tracks[track_index] if 0 <= track_index < len(self.tracks) else None
        note = ""
        if here is not None and not new_track and self.takes(here, loop):
            # On the track the person is on; where it is taken, after
            # what is there.
            start = self.first_room(here, beat, total)
            if start + total > MAX_BARS * BEATS_PER_BAR:
                return track_index, f"That would go past bar {MAX_BARS}, the end."
            if start != beat:
                before = self.item_at(here, start - 0.001)
                note = f", after {before['loop']['name']}" if before else ""
            if here["sound"] != loop["sound"] and sounds.family(loop["sound"]) == "notes":
                note += ", played by this track's sound"
            beat = start
        where = bars_words(beat, beat + total)
        self.change(f"paste {what} at {place_words(beat, False)}")

        fits = [i for i, t in enumerate(self.tracks)
                if t["sound"] == loop["sound"] and self.is_free(t, beat, total)]
        why = ""
        if here is not None and not new_track and self.takes(here, loop):
            index = track_index
        elif new_track:
            self.new_track(loop["sound"])
            index = len(self.tracks) - 1
            note = ", a new track"
        else:
            if fits:
                index = fits[0]
            else:
                self.new_track(loop["sound"])
                index = len(self.tracks) - 1
                note = ", a new track"
            if here is not None:
                why = self.why_not(here, loop)
        track = self.tracks[index]
        for n in range(times):
            item = {"start": beat + n * length, "loop": copy.deepcopy(loop)}
            track["items"].append(item)
        track["items"].sort(key=lambda i: i["start"])
        news = self.vote_words(vote)
        why = (why + " " + news).strip() if news else why
        # Where it went comes first, always in the same words; then why,
        # when it is not the track the person was on: "Pasted Basic beat
        # on Drum kit, a new track, bars 5 to 8. A drum loop can't go on
        # Electric piano: it has no drums."
        return index, f"Pasted {what} on {track['name']}{note}, {where}.{' ' + why if why else ''}"

    # ----- the song's own words (words.py, automatic) -----
    def vote_words(self, vote):
        """Something added to the song told its style (words.loop_vote):
        counted until the song's words are decided, then never again.
        Returns what to say when this decided them ('Jazz words, from
        your loops.', only with automatic), else ''."""
        if self.words or not vote:
            return ""
        self.word_votes.append(vote)
        found = musical.decide(self.word_votes, self.tempo)
        if not found:
            return ""
        self.words, self.words_from = found, "loops"
        self.word_votes = []
        return musical.decided_words(found, "loops") if musical.automatic() else ""

    def guess_words(self):
        """The words of a song that has none (an old song, or "decide
        again"): from its loops, the earliest first, as if they had been
        added in that order. Returns the words, or None."""
        items = sorted(((i["start"], n, i["loop"]) for n, t in enumerate(self.tracks) for i in t["items"]),
                       key=lambda x: (x[0], x[1]))
        votes = []
        for _start, _n, loop in items:
            vote = musical.loop_vote(loop)
            if not vote:
                continue
            votes.append(vote)
            found = musical.decide(votes, self.tempo)
            if found:
                return found
        return None

    def set_words(self, family, source):
        """The song's words, given (source "genre", "chosen") or None."""
        self.words = family if family in musical.MODES else None
        self.words_from = source if self.words else None
        self.word_votes = []

    @staticmethod
    def takes(track, loop):
        """Whether a loop can go on a track: both are notes (the track's
        sound plays the loop, whatever sound the loop was written for),
        both are drums, or both are recorded sound."""
        return sounds.family(track["sound"]) == sounds.family(loop["sound"])

    @staticmethod
    def why_not(track, loop):
        """Why a loop can't go on a track, in plain words."""
        kinds = {"notes": "A loop of notes", "drums": "A drum loop", "audio": "A recorded loop"}
        lacks = {
            ("drums", "notes"): "it has no drums",
            ("drums", "audio"): "it plays recorded sound, and has no drums",
            ("notes", "drums"): "it only has drums",
            ("notes", "audio"): "it plays recorded sound, and has no instrument",
            ("audio", "notes"): "it plays notes, not recorded sound",
            ("audio", "drums"): "it plays drums, not recorded sound",
        }
        loop_kind, track_kind = sounds.family(loop["sound"]), sounds.family(track["sound"])
        return f"{kinds[loop_kind]} can't go on {track['name']}: {lacks.get((loop_kind, track_kind), 'it is another kind of track')}."

    def delete_at(self, track_index, beat):
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        item = self.item_at(track, beat)
        if not item:
            return f"Nothing on {track['name']} at {place_words(beat, False)}."
        where = bars_words(item["start"], self.item_end(item))
        self.change(f"delete {item['loop']['name']} from {track['name']}, {where}")
        track["items"].remove(item)
        return f"Deleted {item['loop']['name']} from {track['name']}, {where}."

    def delete_track(self, track_index):
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        self.change(f"delete the track {track['name']}")
        del self.tracks[track_index]
        return f"Deleted the track {track['name']}."

    def set_tempo(self, bpm):
        bpm = max(40, min(240, int(bpm)))
        if bpm != self.tempo:
            self.change(f"tempo {self.tempo} to {bpm}")
            self.tempo = bpm
        return bpm

    def set_key(self, root, mode):
        if (root, mode) != (self.root, self.mode):
            self.change(f"key {self.key_words()} to {loops.key_name(root, mode)}")
            self.root, self.mode = root % 12, mode

    # ----- volume -----
    def _volume_step(self, whose, name, old, new):
        """Notes a change of volume for undo. Steps on the same thing, one
        after another, are undone as one: "volume of Drum kit, normal
        volume to 3 decibels quieter"."""
        run = self.volume_run
        if run and run[0] == whose and self.undo_stack:
            first = run[1]
            if new == first:
                # Back where it began: there is nothing to undo.
                self.undo_stack.pop()
                self.volume_run = None
            else:
                self.undo_stack[-1] = (f"volume of {name}, {volume_words(first)} to {volume_words(new)}",
                                       self.undo_stack[-1][1])
            self.changed = True
            return
        self.change(f"volume of {name}, {volume_words(old)} to {volume_words(new)}")
        self.volume_run = (whose, old)

    def step_volume(self, track_index, step):
        """This track louder (step 1) or quieter (step -1)."""
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        old = int(track.get("volume", 0))
        new = max(TRACK_VOLUME[0], min(TRACK_VOLUME[1], old + step))
        if new == old:
            if step > 0:
                return f"{track['name']} is as loud as it goes: {volume_words(old)}."
            return f"{track['name']} is as quiet as it goes: {volume_words(old)}. M mutes it."
        self._volume_step(track["id"], track["name"], old, new)
        track["volume"] = new
        if musical.on():
            return musical.change(track["name"], old, new)     # 'Drum kit: louder, now forte.'
        return f"{track['name']}: {volume_words(new)}."

    def step_song_volume(self, step):
        """The whole song louder or quieter."""
        old = self.volume
        new = max(SONG_VOLUME[0], min(SONG_VOLUME[1], old + step))
        if new == old:
            return f"The whole song is as {'loud' if step > 0 else 'quiet'} as it goes: {volume_words(old)}."
        self._volume_step("song", "the whole song", old, new)
        self.volume = new
        if musical.on():
            return musical.change("The whole song", old, new)
        return f"The whole song: {volume_words(new)}."

    def master_db(self):
        """The whole song's level, for the engine."""
        return MASTER_DB + self.volume

    def toggle_follow_key(self):
        """Recorded loops moved to the song's key, or left in their own."""
        self.follow_key = not self.follow_key
        self.changed = True
        if self.follow_key:
            return "Recorded loops follow the song's key."
        return "Recorded loops keep their own key."

    def audio_loops(self):
        """Every recorded loop the song uses, once each."""
        seen, out = set(), []
        for t in self.tracks:
            for i in t["items"]:
                lp = i["loop"]
                if is_audio(lp) and lp.get("id") not in seen:
                    seen.add(lp.get("id"))
                    out.append(lp)
        return out

    def missing(self, resolve):
        """The recorded loops whose sound files are not there."""
        return [lp for lp in self.audio_loops() if resolve(lp) is None]

    def sampled(self):
        """The sampled instruments the song's tracks are given (samples.py)."""
        return [t["instrument"] for t in self.tracks if samples.is_sampled(t.get("instrument"))]

    def missing_samples(self):
        """The tracks whose sampled instrument is not on this computer."""
        return [t for t in self.tracks
                if samples.is_sampled(t.get("instrument")) and not samples.is_here(t["instrument"])]

    def credits(self):
        """The credits file written on export: the recorded loops and the
        sampled instruments that need or deserve credit; None if none."""
        parts = [library.credits_text(self.name, self.audio_loops())]
        sampled = samples.credits_text(self.sampled())
        if sampled:
            parts.append(sampled if parts[0] else f"{self.name}: " + sampled[0].lower() + sampled[1:])
        parts.append(kits.geonkick_credits_text(self.instruments()))
        parts = [p for p in parts if p]
        return "\n".join(parts) if parts else None

    def instruments(self):
        """Every instrument the song's tracks are given."""
        return [t["instrument"] for t in self.tracks if t.get("instrument")]

    def needs_credit(self):
        return (library.needs_credit(self.audio_loops()) or samples.needs_credit(self.sampled())
                or kits.geonkick_needs_credit(self.instruments()))

    def toggle(self, track_index, what):
        """Mute or solo (not undone: they are for listening, not the song)."""
        track = self.tracks[track_index]
        track[what] = not track.get(what)
        self.changed = True
        if what == "mute":
            return f"{track['name']} muted." if track["mute"] else f"{track['name']} plays again."
        return f"{track['name']} solo." if track["solo"] else f"{track['name']}: solo off."

    # ----- for the engine -----
    def engine_clip(self, item, resolve, track=None):
        """One item of a track as the engine wants it; None for a recorded
        loop whose sound file is missing. With the track, its notes are
        moved by the track's octave (octave.py)."""
        lp = item["loop"]
        clip = {"start": item["start"], "length": self.item_length(item), "name": lp["name"]}
        if is_audio(lp):
            path = resolve(lp) if resolve else None
            if path is None:
                return None
            clip["audio"] = library.engine_audio(lp, path, self.root, self.mode, self.follow_key)
            recordings.engine_clip(clip, lp, self.tempo)     # a microphone recording begins a moment before its bar
        else:
            clip["notes"] = octave.notes(loops.realise(lp, self.root, self.mode), octave.semitones(track))
        clip = bars.engine_clip(clip, item, self.tempo)     # a piece of a recorded loop that was cut (bars.py)
        return clips.engine_clip(clip, item, self.tempo)    # its own volume and fades (clips.py)

    def engine_tracks(self, drums_dir, surge_patches, resolve=None):
        """resolve(loop) gives the full path of a recorded loop's sound."""
        out = []
        for track in self.tracks:
            if track["sound"] in library.AUDIO_SOUNDS:
                sound, gain = {"kind": "audio"}, 0.0
            else:
                # Its own sound, or the instrument it was given (sounds.py).
                sound = sounds.engine_sound(track.get("instrument"), track["sound"], drums_dir, surge_patches)
                gain = sounds.gain_of(track.get("instrument"), track["sound"])
            clips = [self.engine_clip(i, resolve, track) for i in track["items"]]
            out.append({
                "id": track["id"],
                "sound": sound,
                "gain_db": gain + int(track.get("volume", 0)),
                "effects": sounds.engine_effects(track.get("effects")),
                "audible": self.audible(track),
                "clips": [c for c in clips if c is not None],
            })
            if pan.of(track):
                out[-1]["pan"] = pan.engine(track)      # left or right of the centre (pan.py)
            if octave.of(track):
                # The notes played live on the track are moved as well.
                out[-1]["transpose"] = octave.semitones(track)
        return out

    def engine_effects(self):
        """The effects of the whole song, for the engine."""
        return sounds.engine_effects(self.effects)

    # ----- files -----
    def to_json(self):
        data = {"format": FORMAT, "version": 2, "name": self.name, "tempo": self.tempo,
                "key": {"root": self.root, "mode": self.mode}, "follow_key": self.follow_key,
                "volume": self.volume,
                "tracks": [{"name": t["name"], "sound": t["sound"], "mute": t["mute"], "solo": t["solo"],
                            "volume": int(t.get("volume", 0)),
                            "items": [{"start": i["start"], "loop": i["loop"]} for i in t["items"]]}
                           for t in self.tracks]}
        # A sound given by hand and effects (sounds.py): only when there
        # are any, so a song without them is written as it always was.
        for t, out in zip(self.tracks, data["tracks"]):
            if t.get("instrument"):
                out["instrument"] = t["instrument"]
            if t.get("effects"):
                out["effects"] = sounds.write_effects(t["effects"])
            if pan.of(t):
                out["pan"] = pan.of(t)      # only when it is not in the centre
            if octave.of(t):
                out["octave"] = octave.of(t)
            if t.get("controls"):
                # MIDI knobs that turn the instrument's settings (controls.py);
                # those of an effect are written with the effect.
                out["controls"] = copy.deepcopy(t["controls"])
        if self.effects:
            data["effects"] = sounds.write_effects(self.effects)
        if self.sections:
            data["sections"] = bars.write_sections(self.sections)      # names for parts of the song (bars.py)
        if self.words:
            data["words"] = {"family": self.words, "from": self.words_from or "loops"}     # words.py
        return data

    def save(self, path):
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_json(), f, indent=1)
            f.write("\n")
        os.replace(tmp, path)
        self.path = path
        self.changed = False

    @classmethod
    def load(cls, path):
        """Reads a song file; ValueError with plain words if it is not one."""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except OSError as e:
            raise ValueError(f"It could not be read: {e.strerror}.") from e
        except ValueError as e:
            raise ValueError("It is not a Sona Studio song: it is damaged or another kind of file.") from e
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValueError("It is not a Sona Studio song.")
        song = cls(str(data.get("name") or os.path.splitext(os.path.basename(path))[0]))
        try:
            song.tempo = max(40, min(240, int(data.get("tempo", 110))))
            key = data.get("key") or {}
            song.root = int(key.get("root", 0)) % 12
            song.mode = "minor" if key.get("mode") == "minor" else "major"
            song.follow_key = bool(data.get("follow_key", True))
            song.volume = as_volume(data.get("volume", 0), SONG_VOLUME)
            song.effects = sounds.read_effects(data.get("effects"), song)
            song.sections = bars.read_sections(data.get("sections"))
            controls.read_effects(song.effects, data.get("effects"))
            for t in data.get("tracks", []):
                sound = t.get("sound")
                if sound not in loops.SOUNDS and sound not in library.AUDIO_SOUNDS:
                    sound = "electric-piano"
                track = song.new_track(sound)
                track["name"] = str(t.get("name") or track["name"])
                track["mute"], track["solo"] = bool(t.get("mute")), bool(t.get("solo"))
                track["volume"] = as_volume(t.get("volume", 0), TRACK_VOLUME)
                if sounds.family(sound) != "audio":
                    track["instrument"] = sounds.read_instrument(t.get("instrument"))
                track["effects"] = sounds.read_effects(t.get("effects"), song)
                if pan.read(t.get("pan")):
                    track["pan"] = pan.read(t.get("pan"))
                controls.read_effects(track["effects"], t.get("effects"))
                if sounds.family(sound) != "audio" and controls.read_list(t.get("controls")):
                    track["controls"] = controls.read_list(t.get("controls"))
                if octave.read(t.get("octave"), sound):
                    track["octave"] = octave.read(t.get("octave"), sound)
                for i in t.get("items", []):
                    loop = i["loop"]
                    if not isinstance(loop, dict):
                        continue
                    if is_audio(loop):
                        # A recorded loop: its file (inside the library or My
                        # loops), its tempo and length. Kept even when the
                        # file is missing; the window says so.
                        if not (isinstance(loop.get("file"), str) and int(loop.get("beats") or 0) >= 1
                                and isinstance(loop.get("name"), str)):
                            continue
                    elif not (int(loop.get("bars", 0)) >= 1 and isinstance(loop.get("notes"), list)):
                        continue
                    track["items"].append({"start": max(0.0, float(i["start"])), "loop": loop})
                track["items"].sort(key=lambda i: i["start"])
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError("Part of the song is damaged, so it was not opened.") from e
        # Its own words (words.py, automatic); an older song has none, and
        # its loops tell them if they can.
        kept = data.get("words")
        if isinstance(kept, dict) and kept.get("family") in musical.MODES:
            source = kept.get("from") if kept.get("from") in ("genre", "loops", "song", "chosen") else "loops"
            song.set_words(kept["family"], source)
        else:
            song.set_words(song.guess_words(), "song")
        song.path = path
        return song
