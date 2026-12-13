"""A song: tracks, each with loops placed at bars. No window here, so the
tests can try everything the keys do.

Places are counted in beats (quarter notes) from the start of the song
(beat 0 is the start of bar 1). How many beats a bar has is the song's
time signature (meter.py): four in four-four, three in three-four, and it
may change at a bar. Every change that can be undone
goes through change(), which keeps the song as it was and a few words
saying what was done, for "Undid ...".
"""

import copy
import json
import os

from . import bars, clips, controls, guard, kits, library, loops, markers, meter, octave, pan, recordings, samples, sounds
from . import automation, mixer, mixing
from . import grid, hardware, recsetup, takes, tempo as tempos, ticks
from . import words as musical

BEATS_PER_BAR = 4       # in a loop of Sona Studio's own, and in four-four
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


def checked_timing(loop):
    """A recorded loop of the library in a song saved before the timing
    check (library.apply_timing): it gets the check's tempo and start
    when that leaves its length in the song as it is, so the song stays
    the same shape and its loops land on the click. Pieces of a loop
    ("cut") and loops already checked are left as they are."""
    if (loop.get("source") != "library" or "timing" in loop or "cut" in loop
            or not loop.get("stretch", True)):
        return loop
    checked = library.apply_timing(copy.deepcopy(loop))
    return checked if checked.get("beats") == loop.get("beats") else loop


def is_audio(loop):
    return loop.get("kind") == "audio"


def parts_kind(loop):
    """A part: played or written in this song (parts.py)."""
    return isinstance(loop, dict) and loop.get("kind") == "part"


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


def bar_of(beat, m=None):
    """The bar a beat is in, by the song's time signatures (m; the ones
    the window shows when none are given)."""
    return (m or meter.current()).bar_of(beat)


def place_words(beat, capital=True, m=None):
    """'Bar 9', or 'Bar 9 beat 3' when not on the first beat. The beat is
    the one counted in the bar's time signature (in six-eight, a dotted
    quarter)."""
    if ticks.bbt_on():
        return ticks.bbt_words(beat, m or meter.current())     # '9, 3, 0' (ticks.py)
    if musical.on():
        return musical.place(beat, capital, m)   # 'Measure 9, beat 3'
    m = m or meter.current()
    bar, pulse, _part, _subs, _off = m.locate(beat)
    within = beat - m.bar_start(bar)
    words = f"bar {bar}" if within < 0.001 else f"bar {bar} beat {pulse}"
    return words[0].upper() + words[1:] if capital else words


def bars_words(start, end, m=None):
    """'bar 9' or 'bars 9 to 12' for the bars something covers."""
    if musical.on():
        return musical.span(start, end, m)
    first, last = bar_of(start, m), bar_of(end - 0.001, m)
    return f"bar {first}" if first == last else f"bars {first} to {last}"


class Song:
    def __init__(self, name="New song"):
        self.name = name
        self.tempos = tempos.TempoMap(110)     # the first tempo and its changes (tempo.py)
        self.markers = []           # named places, at any beat: [{"beat", "name"}] (markers.py)
        self.chords = []            # the chord track: [{"beat", "root", "quality"}] (chords.py)
        self.chords_heard = False   # "Hear the chords": a pad plays them while the song plays
        self.chords_sound = None    # what plays them then (chords.SOUNDS); None: the warm pad
        self.grid = None            # quantize and humanize as chosen for this song (grid.py); None: as Q always did
        self.root = 0
        self.mode = "major"
        self.scale = None           # another scale than the key's, snapping, degrees (scales.py)
        self.follow_key = True      # recorded loops are moved to the song's key
        self.volume = 0             # the whole song, decibels from normal
        self.pan_law = 0            # how loud each side is as a track moves (mixer.py)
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
        self.meter = meter.Meter()  # the time signatures: four-four until changed (meter.py)
        self.automation = []        # the whole song's automation: its volume, its effects' settings (automation.py)
        self.export = None          # how the song is exported, as last chosen (exporting.py); None: as always
        self.recording = None       # punch, pre-roll, count-in, loop takes (recsetup.py); None: as they come
        self.midi_clock = hardware.normalize_clock(None)  # MIDI clock to external gear (hardware.py)
        self.next_effect = 1
        self.tracks = []
        self.next_track = 1
        self.undo_stack = []
        self.redo_stack = []
        self.changed = False
        self.path = None

    # ----- the tempo -----
    @property
    def tempo(self):
        """The song's first tempo (the Tempo box); tempo.py has the changes."""
        return self.tempos.first

    @tempo.setter
    def tempo(self, bpm):
        self.tempos.set(self.tempos.changes, first=bpm)

    def bpm_at(self, beat):
        return self.tempos.bpm_at(beat)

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
        if track.get("frozen"):
            words += ", frozen"
        return words

    def what_is_at(self, beat):
        """'Bar 9: Drum kit, Basic beat; Electric bass, Pop bass.'"""
        here = []
        for track in self.tracks:
            item = self.item_at(track, beat)
            if item:
                here.append(f"{self.track_words(track)}, {item['loop']['name']}")
        where = place_words(beat, m=self.meter)
        if self.chords:
            from . import chords
            chord = chords.at(self, beat)
            if chord is not None:
                where += f", {chords.name(chord, self)}"
        if not here:
            return f"{where}: nothing." if self.tracks else f"{where}: nothing. The song is empty."
        return f"{where}: " + "; ".join(here) + "."

    def row_words(self, track):
        """A track as its line in Song says it: with its octave and its
        volume, when they are not as the track comes."""
        words = self.track_words(track)
        if pan.of(track):
            words += f", {pan.words(pan.of(track))}"       # left or right of the centre (pan.py)
        if octave.semitones(track):
            words += f", {octave.shift_words(octave.semitones(track))}"     # moved by octaves, half steps
            if octave.half_of(track):
                words += f", in {octave.key_of(self, octave.semitones(track))}"
        if track.get("follow_chords"):
            words += ", following the chords"
        if track.get("volume"):
            words += f", {volume_words(track['volume'])}"
        if mixing.is_bus(track):
            words += mixing.bus_words(self, track)       # ", bus, 2 tracks send here" (mixing.py)
        if track.get("output"):
            words += f", {mixing.output_words(self, track)}"
        words += automation.summary(self, track)         # ", volume automated"
        words += recsetup.row_note(track)                # ", armed, monitoring automatic"
        hw = hardware.track_row_note(track)
        if hw:
            words += f", {hw}"
        return words + guard.row_note(track)       # its sound crashed and is switched off

    def audible(self, track):
        """Mute and solo; buses are solo-safe (mixing.py)."""
        return mixing.audible(self, track)

    def key_words(self):
        return loops.key_name(self.root, self.mode)

    # ----- changes that can be undone -----
    def _snapshot(self):
        return {"tempo": self.tempo, "tempo_changes": self.tempos.to_json(),
                "markers": copy.deepcopy(self.markers), "chords": copy.deepcopy(self.chords), "root": self.root, "mode": self.mode, "volume": self.volume,
                "pan_law": self.pan_law, "scale": copy.deepcopy(self.scale),
                "effects": copy.deepcopy(self.effects), "next_effect": self.next_effect,
                "sections": copy.deepcopy(self.sections), "meter": list(self.meter.changes),
                "tracks": copy.deepcopy(self.tracks), "next_track": self.next_track,
                "automation": copy.deepcopy(self.automation),
                "midi_clock": copy.deepcopy(self.midi_clock)}

    def _restore(self, snap):
        self.tempos.set(snap.get("tempo_changes") or [], first=snap["tempo"])
        self.markers = copy.deepcopy(snap.get("markers", []))
        self.chords = copy.deepcopy(snap.get("chords", []))
        self.root, self.mode = snap["root"], snap["mode"]
        self.scale = copy.deepcopy(snap.get("scale"))
        self.volume = snap.get("volume", 0)
        self.pan_law = snap.get("pan_law", 0)
        self.effects = copy.deepcopy(snap.get("effects", []))
        self.next_effect = max(self.next_effect, snap.get("next_effect", 1))
        self.sections = copy.deepcopy(snap.get("sections", []))
        self.meter.set(snap.get("meter") or [])     # (the same Meter: the window keeps following it)
        self.tracks, self.next_track = copy.deepcopy(snap["tracks"]), snap["next_track"]
        self.automation = copy.deepcopy(snap.get("automation", []))
        self.midi_clock = hardware.normalize_clock(snap.get("midi_clock"))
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

    def history(self):
        """What was done, oldest first, as (words, done): the steps that
        can be undone (done), then the ones undone that can be redone (not
        done), the next to redo first. The Undo history window lists them."""
        done = [(words, True) for words, _snap in self.undo_stack]
        undone = [(words, False) for words, _snap in reversed(self.redo_stack)]
        return done + undone

    def steps_to(self, place):
        """How to get to the song as it was after step "place" of history()
        (0: before the first): negative, that many undos; positive, redos."""
        place = max(0, min(place, len(self.undo_stack) + len(self.redo_stack)))
        return place - len(self.undo_stack)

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
            loop["beats"] = library.beats_at(loop, self.tempos, beat)
        length = loop_beats(loop)
        total = length * times
        if beat + total > self.limit() + 1e-6:
            return track_index, f"That would go past bar {MAX_BARS}, the end."
        what = loop["name"] + ("" if times == 1 else f" {times} times")
        here = self.tracks[track_index] if 0 <= track_index < len(self.tracks) else None
        note = ""
        if here is not None and not new_track and self.takes(here, loop):
            # On the track the person is on; where it is taken, after
            # what is there.
            start = self.first_room(here, beat, total)
            if start + total > self.limit() + 1e-6:
                return track_index, f"That would go past bar {MAX_BARS}, the end."
            if start != beat:
                before = self.item_at(here, start - 0.001)
                note = f", after {before['loop']['name']}" if before else ""
            if here["sound"] != loop["sound"] and sounds.family(loop["sound"]) == "notes":
                note += ", played by this track's sound"
            beat = start
        where = bars_words(beat, beat + total, self.meter)
        self.change(f"paste {what} at {place_words(beat, False, self.meter)}")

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
        other_time = self.meter_note(loop, beat, length, times)
        return index, (f"Pasted {what} on {track['name']}{note}, {where}.{' ' + why if why else ''}"
                       f"{' ' + other_time if other_time else ''}")

    def limit(self):
        """The beat the last bar there may be ends on."""
        return self.meter.bar_start(MAX_BARS + 1)

    def meter_note(self, loop, beat, length, times=1):
        """When a loop is in another time than the song where it was
        pasted (a loop in four-four in a waltz), that is said plainly: the
        loop is pasted all the same, and its bars are not the song's.
        '' when the times are the same, and for a part that does not say
        its time (it was played or written in this song). A loop says its time as "meter": [3, 4];
        Sona Studio's own loops and recorded loops are in four-four."""
        if parts_kind(loop) and not loop.get("meter"):
            return ""
        own = meter.valid(loop.get("meter") or meter.DEFAULT) or meter.DEFAULT
        here = self.meter.sig_at(beat)
        if own == here:
            return ""
        end = beat + length * times
        bar = self.meter.bar_of(end - 0.001)
        words = (f"{loop['name']} is in {musical.time_signature(own)} and the song is in "
                 f"{musical.time_signature(here)} here, so its bars are not the song's")
        if self.meter.on_bar_line(end):
            return words + f": it ends with bar {bar}."
        words += f": it ends inside bar {bar}, at {place_words(end, False, self.meter)}."
        for more in range(2, 17):
            if self.meter.on_bar_line(beat + length * times * more):
                return words + f" Pasted {times * more} times one after another, it ends on a bar line."
        return words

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
        if mixing.is_bus(track):
            return False        # a bus plays no loops: it mixes (mixing.py)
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
        if mixing.is_bus(track):
            return f"{kinds[loop_kind]} can't go on {track['name']}: it is a bus, which mixes what tracks send to it."
        return f"{kinds[loop_kind]} can't go on {track['name']}: {lacks.get((loop_kind, track_kind), 'it is another kind of track')}."

    def delete_at(self, track_index, beat):
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        item = self.item_at(track, beat)
        if not item:
            return f"Nothing on {track['name']} at {place_words(beat, False, self.meter)}."
        where = bars_words(item["start"], self.item_end(item), self.meter)
        self.change(f"delete {item['loop']['name']} from {track['name']}, {where}")
        track["items"].remove(item)
        return f"Deleted {item['loop']['name']} from {track['name']}, {where}."

    def delete_track(self, track_index):
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        self.change(f"delete {'the bus' if mixing.is_bus(track) else 'the track'} {track['name']}")
        del self.tracks[track_index]
        mixing.forget(self, track["id"])         # nothing sends to it or listens to it any more
        return f"Deleted {'the bus' if mixing.is_bus(track) else 'the track'} {track['name']}."

    def set_tempo(self, bpm):
        """The first tempo, from bar 1 (the Tempo box): 20 to 400, to a
        hundredth."""
        bpm = tempos.tidy(bpm)
        if bpm is None:
            return self.tempo
        if bpm != self.tempo:
            self.change(f"tempo {tempos.number(self.tempo)} to {tempos.number(bpm)}")
            self.tempo = bpm
        return bpm

    def set_meter(self, bar, sig):
        """The time signature from this bar on, until the next change after
        it (bar 1: the whole song, until a change). Loops stay where they
        are in time; the bars are counted anew around them. A section's
        name stays on the bar line at or before where it was. Returns the
        words to say."""
        sig = meter.valid(sig)
        if sig is None:
            return (f"That is not a time signature. The top number is 1 to "
                    f"{meter.MOST_BEATS}, the bottom 1 to 64 (like 4, 8, 16, 32, 64, or 3, 6, 12), "
                    f"or grouped like 2+2+3/8.")
        bar = max(1, min(MAX_BARS, int(bar)))
        now = self.meter.sig_at_bar(bar)
        said = musical.time_signature(sig)
        if now == sig:
            return f"Bar {bar} is in {said} already."
        self.change(f"time signature from bar {bar}, {musical.time_signature(now)} to {said}")
        self.meter.set_from(bar, sig)
        for s in self.sections:
            s["beat"] = self.meter.bar_start_of(s["beat"])
        later = [c for c in self.meter.changes if c[0] > bar]
        if bar == 1 and not later:
            words = f"The song is in {said} now."
        elif not any(c[0] == bar for c in self.meter.changes):
            words = f"Bar {bar} goes on in {said}, like the bars before it."
        else:
            words = f"Now in {said} from bar {bar}."
        if later:
            words += f" At bar {later[0][0]} it changes to {musical.time_signature(later[0][1])}."
        return words

    def meter_words(self, beat=None):
        """'three-four time', or with changes 'four-four time, three-four
        time from bar 9': the song's time signatures; with a beat, the one
        there first when the song has more than one."""
        changes = self.meter.changes
        if beat is not None and len(changes) > 1:
            bar = self.meter.bar_of(beat)
            return f"{musical.time_signature(self.meter.sig_at_bar(bar))} here"
        first = musical.time_signature(changes[0][1])
        rest = [f"{musical.time_signature(sig)} from bar {b}" for b, sig in changes[1:]]
        return ", ".join([first] + rest)

    def set_key(self, root, mode):
        if (root, mode) != (self.root, self.mode):
            self.change(f"key {self.key_words()} to {loops.key_name(root, mode)}")
            self.root, self.mode = root % 12, mode
            from . import scales
            scales.key_changed(self)       # a dorian song made major follows its key again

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

    def set_volume(self, track_index, db):
        """This track at a volume given in decibels (a fader of a control
        surface); None for the whole song. Steps in a row undo as one."""
        if track_index is None:
            old = self.volume
            new = max(SONG_VOLUME[0], min(SONG_VOLUME[1], int(round(db))))
            if new != old:
                self._volume_step("song", "the whole song", old, new)
                self.volume = new
            return f"The whole song: {volume_words(new)}."
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        old = int(track.get("volume", 0))
        new = max(TRACK_VOLUME[0], min(TRACK_VOLUME[1], int(round(db))))
        if new != old:
            self._volume_step(track["id"], track["name"], old, new)
            track["volume"] = new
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
        from . import playedgrooves     # (it reads MIDI files, which need this module)
        if playedgrooves.uses(self):
            parts.append(playedgrooves.credits_text())
        parts = [p for p in parts if p]
        return "\n".join(parts) if parts else None

    def instruments(self):
        """Every instrument the song's tracks are given."""
        return [t["instrument"] for t in self.tracks if t.get("instrument")]

    def needs_credit(self):
        from . import playedgrooves
        return (library.needs_credit(self.audio_loops()) or samples.needs_credit(self.sampled())
                or kits.geonkick_needs_credit(self.instruments()) or playedgrooves.uses(self))

    def toggle_mpe(self, track_index):
        """An MPE controller plays this track as MPE, or not: each note
        with its own bend, pressure and slide (an instrument that knows
        MPE: Surge XT, Vitalium). Kept with the song; undone."""
        if not 0 <= track_index < len(self.tracks):
            return "There is no track here."
        track = self.tracks[track_index]
        if mixing.is_bus(track) or sounds.family(track.get("sound")) == "audio":
            return f"{track['name']} has no instrument to play."
        on = not track.get("mpe")
        self.change(f"MPE {'on' if on else 'off'} for {track['name']}")
        if on:
            track["mpe"] = True
            return (f"MPE on for {track['name']}: an MPE controller plays each note with its own bend, pressure "
                    f"and slide, on an instrument that knows MPE, such as Surge XT and Vitalium.")
        track.pop("mpe", None)
        return f"MPE off for {track['name']}: every note comes on one channel, as from any keyboard."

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
            recordings.engine_clip(clip, lp, self.tempos)     # a microphone recording begins a moment before its bar
        else:
            heard = loops.realise(lp, self.root, self.mode)
            if track is not None and track.get("follow_chords") and self.chords:
                from . import chords
                heard = chords.fit_notes(self, heard, item["start"])     # moved to fit the chord track
            clip["notes"] = octave.notes(heard, octave.semitones(track))
            if lp.get("events"):
                from . import events
                clip["events"] = events.engine(lp["events"], clip["length"])     # controllers, bends (events.py)
        clip = bars.engine_clip(clip, item, self.tempos)     # a piece of a recorded loop that was cut (bars.py)
        return clips.engine_clip(clip, item, self.tempos)    # its own volume and fades (clips.py)

    def engine_tracks(self, drums_dir, surge_patches, resolve=None, overrides=None):
        """resolve(loop) gives the full path of a recorded loop's sound.
        overrides: values held by hand while automation is recorded
        (automation.Recorder.overrides)."""
        out = []
        for track in self.tracks:
            if mixing.is_bus(track):
                sound, gain = {"kind": "bus"}, 0.0
            elif track["sound"] in library.AUDIO_SOUNDS:
                sound, gain = {"kind": "audio"}, 0.0
            else:
                # Its own sound, or the instrument it was given (sounds.py).
                sound = sounds.engine_sound(track.get("instrument"), track["sound"], drums_dir, surge_patches)
                gain = sounds.gain_of(track.get("instrument"), track["sound"])
            lists = []
            for i in track["items"]:
                if takes.has_takes(i["loop"]) and takes.kind(i["loop"]) == "audio":
                    # A recording with takes: each section from its take (takes.py).
                    lists.append(takes.engine_clips(self, i, resolve))
                    continue
                # A recorded loop that follows the tempo is cut where the
                # tempo changes, each piece stretched to its own (tempo.py).
                lists.append(tempos.split_clip(self.engine_clip(i, resolve, track), self.tempos))
            from . import audioedit
            audioedit.engine_crossfades(self, track, lists)     # clips that crossfade overlap (audioedit.py)
            clips = [c for one in lists for c in one]
            out.append({
                "id": track["id"],
                "sound": sound,
                "gain_db": gain + int(track.get("volume", 0)),
                "effects": mixing.engine_effect_fields(self, track.get("effects"),
                                                       sounds.engine_effects(track.get("effects"))),
                "audible": self.audible(track),
                "clips": [c for c in clips if c is not None],
            })
            if pan.of(track):
                out[-1]["pan"] = pan.engine(track)      # left or right of the centre (pan.py)
            if octave.semitones(track):
                # The notes played live on the track are moved as well.
                out[-1]["transpose"] = octave.semitones(track)
            hw_out = hardware.to_engine_midi_out(track)
            if hw_out:
                out[-1]["midi_out"] = hw_out                # MIDI output to hardware synth (hardware.py)
            if track.get("mpe"):
                out[-1]["mpe"] = True       # an MPE controller plays it as MPE (the track's menu)
            mixing.engine_fields(self, track, out[-1])      # a bus, sends, where its sound goes (mixing.py)
            mixer.engine_fields(track, out[-1])             # input trim, phase, width (mixer.py)
            lanes = automation.engine_lanes(self, track, gain,
                                            overrides=overrides)
            if lanes:
                out[-1]["automation"] = lanes               # settings that move by themselves (automation.py)
            if audioedit.is_frozen(track):
                audioedit.engine_frozen(self, track, out[-1], resolve)     # plays its frozen sound file
        return out

    def engine_automation(self, overrides=None):
        """The whole song's automation, for the engine."""
        return automation.engine_lanes(self, None, master_db=MASTER_DB, overrides=overrides)

    def engine_tempos(self):
        """The tempo's steps, for the engine (tempo.py)."""
        return self.tempos.engine()

    def engine_effects(self):
        """The effects of the whole song, for the engine."""
        return mixing.engine_effect_fields(self, self.effects, sounds.engine_effects(self.effects))

    def engine_midi_clock(self):
        """MIDI clock settings for the engine (hardware.py)."""
        return hardware.to_engine_clock(self)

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
            if octave.half_of(t):
                out["semitones"] = octave.half_of(t)     # half steps beyond the octaves (octave.py)
            if t.get("mpe"):
                out["mpe"] = True
            if t.get("controls"):
                # MIDI knobs that turn the instrument's settings (controls.py);
                # those of an effect are written with the effect.
                out["controls"] = copy.deepcopy(t["controls"])
            mixing.write_track(self, t, out)        # a bus, sends, output, sidechains (mixing.py)
            mixer.write_track(t, out)               # input trim, phase, width (mixer.py)
            if t.get("rec"):
                out["rec"] = copy.deepcopy(t["rec"])     # armed, its input, monitoring (recsetup.py)
            if t.get("midi_out"):
                hw_out = hardware.normalize_midi_out(t["midi_out"])
                if hw_out:
                    out["midi_out"] = hw_out             # hardware MIDI output (hardware.py)
            if t.get("follow_chords"):
                out["follow_chords"] = True              # plays moved to fit the chord track (chords.py)
            if t.get("frozen"):
                out["frozen"] = dict(t["frozen"])        # played from a sound file (audioedit.py)
            lanes = automation.write(self, t)
            if lanes:
                out["automation"] = lanes
        mixer.write_song(self, data)                    # the pan law (mixer.py)
        if self.effects:
            data["effects"] = sounds.write_effects(self.effects)
            mixing.write_sidechains(self, self.effects, data["effects"])
        if automation.write(self, None):
            data["automation"] = automation.write(self, None)     # the whole song's (automation.py)
        if self.export:
            data["export"] = dict(self.export)                  # exporting.py: as last chosen
        if self.sections:
            data["sections"] = bars.write_sections(self.sections, self.meter)      # names for parts of the song (bars.py)
        if not self.meter.plain():
            data["meter"] = self.meter.to_json()      # time signatures (meter.py); none: four-four
        if self.words:
            data["words"] = {"family": self.words, "from": self.words_from or "loops"}     # words.py
        if self.tempos.changes:
            data["tempo_changes"] = self.tempos.to_json()      # tempo.py: changes after the first tempo
        if self.markers:
            data["markers"] = markers.write(self.markers)       # markers.py
        if self.chords:
            from . import chords
            data["chords"] = chords.write(self.chords)          # the chord track (chords.py)
        if self.chords_heard or self.chords_sound:
            data["chords_heard"] = {"on": bool(self.chords_heard), "sound": self.chords_sound}
        from . import scales
        if scales.write(self):
            data["scale"] = scales.write(self)                  # scales.py: another scale, snapping
        if self.grid:
            data["grid"] = dict(self.grid)                      # grid.py: quantize and humanize
        if self.recording:
            data["recording"] = dict(self.recording)            # recsetup.py: punch, pre-roll, count-in
        if not hardware.is_default_clock(self.midi_clock):
            data["midi_clock"] = hardware.normalize_clock(self.midi_clock)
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
            song.tempos.set(tempos.read(data.get("tempo_changes")), first=tempos.tidy(data.get("tempo", 110)) or 110)
            song.markers = markers.read(data.get("markers"))
            from . import chords
            song.chords = chords.read(data.get("chords"))
            heard = data.get("chords_heard")
            if isinstance(heard, dict):
                song.chords_heard = bool(heard.get("on"))
                song.chords_sound = heard.get("sound") if heard.get("sound") in dict(chords.SOUNDS) else None
            song.grid = grid.read(data.get("grid"))
            song.recording = recsetup.read_options(data.get("recording"))
            song.midi_clock = hardware.normalize_clock(data.get("midi_clock"))
            key = data.get("key") or {}
            song.root = int(key.get("root", 0)) % 12
            song.mode = "minor" if key.get("mode") == "minor" else "major"
            song.follow_key = bool(data.get("follow_key", True))
            from . import scales
            song.scale = scales.read(data.get("scale"))
            song.volume = as_volume(data.get("volume", 0), SONG_VOLUME)
            song.effects = sounds.read_effects(data.get("effects"), song)
            song.meter.set(meter.Meter.from_json(data.get("meter")).changes)
            song.sections = bars.read_sections(data.get("sections"), song.meter)
            controls.read_effects(song.effects, data.get("effects"))
            raw_tracks = []
            for t in data.get("tracks", []):
                if isinstance(t, dict) and t.get("kind") == "bus":
                    # A bus (mixing.py): no loops, no sound of its own.
                    bus = mixing.read_bus(t, song)
                    if bus is not None:
                        bus["volume"] = as_volume(t.get("volume", 0), TRACK_VOLUME)
                        bus["effects"] = sounds.read_effects(t.get("effects"), song)
                        controls.read_effects(bus["effects"], t.get("effects"))
                        if pan.read(t.get("pan")):
                            bus["pan"] = pan.read(t.get("pan"))
                        raw_tracks.append((bus, t))
                    continue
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
                if t.get("mpe") is True and sounds.family(sound) != "audio":
                    track["mpe"] = True
                if octave.read(t.get("octave"), sound) or octave.read(t.get("semitones"), sound, octave.HALF_LIMIT):
                    octave.set_total(track, 12 * octave.read(t.get("octave"), sound)
                                     + octave.read(t.get("semitones"), sound, octave.HALF_LIMIT))
                if t.get("follow_chords") is True and sounds.family(sound) != "audio":
                    track["follow_chords"] = True
                if recsetup.read_rec(t.get("rec")):
                    track["rec"] = recsetup.read_rec(t.get("rec"))      # armed, its input (recsetup.py)
                hw_out = hardware.normalize_midi_out(t.get("midi_out"))
                if hw_out:
                    track["midi_out"] = hw_out                          # hardware MIDI output (hardware.py)
                frozen = t.get("frozen")
                if isinstance(frozen, dict) and isinstance(frozen.get("file"), str):
                    track["frozen"] = {"file": frozen["file"], "start": max(0.0, float(frozen.get("start") or 0)),
                                       "seconds": max(0.0, float(frozen.get("seconds") or 0))}
                for i in t.get("items", []):
                    loop = i["loop"]
                    if not isinstance(loop, dict):
                        continue
                    if is_audio(loop):
                        # A recorded loop: its file (inside the library or My
                        # loops), its tempo and length. Kept even when the
                        # file is missing; the window says so.
                        if not (isinstance(loop.get("file"), str) and float(loop.get("beats") or 0) > 0
                                and isinstance(loop.get("name"), str)):
                            continue
                        loop = checked_timing(loop)
                    elif not (int(loop.get("bars", 0)) >= 1 and isinstance(loop.get("notes"), list)):
                        continue
                    takes.read(loop)        # its takes and comp, if it has any (takes.py)
                    track["items"].append({"start": max(0.0, float(i["start"])), "loop": loop})
                track["items"].sort(key=lambda i: i["start"])
                raw_tracks.append((track, t))
            # Sends, outputs, sidechains and automation name tracks by their
            # place in the file (mixing.py, automation.py).
            mixing.read_links(song, raw_tracks, data.get("effects"))
            for track, raw in raw_tracks:
                mixer.read_track(track, raw)        # input trim, phase, width (mixer.py)
            mixer.read_song(song, data)
            ids = [tr["id"] for tr, _raw in raw_tracks]
            for track, raw in raw_tracks:
                ok = isinstance(raw.get("effects"), list) and len(raw["effects"]) == len(track.get("effects") or [])
                lanes = automation.read(song, track, raw.get("automation"), ids, ok or not track.get("effects"))
                if lanes:
                    track["automation"] = lanes
            ok = isinstance(data.get("effects"), list) and len(data["effects"]) == len(song.effects)
            song.automation = automation.read(song, None, data.get("automation"), ids, ok or not song.effects)
            from . import exporting
            song.export = exporting.read(data.get("export"))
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
