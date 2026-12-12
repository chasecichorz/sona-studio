"""Parts: what someone played and recorded, or notes changed by hand. No
window here, so the tests can try it all.

A part sits on a track like a loop and is kept in the song the same way,
with "kind": "part". Its notes are real notes ({"pitch", "beat" from the
part's start, "length", "velocity"}), not steps of the song's scale: a
part keeps its notes when the song's key changes, and follows the tempo
because its places are beats. An older Sona Studio plays a part as it is
(it takes it for one of the loops that are written as notes).
"""

import copy
import math

from . import library, loops, notes as words, octave
from . import words as musical
from .song import BEATS_PER_BAR, bars_words, is_audio, loop_beats

GRID = words.SIXTEENTH      # what "tidy" and the Notes keys move by
SHORTEST = 0.05             # a note is never shorter than this, in beats


def is_part(loop):
    return isinstance(loop, dict) and loop.get("kind") == "part"


def is_drums(sound):
    return sound == "drums"


def has_instrument(sound):
    """A track of recorded loops has nothing to play notes with."""
    return sound not in library.AUDIO_SOUNDS


def next_name(song):
    """'Part 3': a name no part of the song has yet."""
    used = {i["loop"].get("name") for t in song.tracks for i in t["items"] if is_part(i["loop"])}
    n = 1
    while f"Part {n}" in used:
        n += 1
    return f"Part {n}"


def clean(note_list, beats):
    """Notes in order, each inside a part "beats" long."""
    out = []
    for n in note_list:
        beat = max(0.0, min(float(n["beat"]), beats - SHORTEST))
        length = max(SHORTEST, min(float(n["length"]), beats - beat))
        out.append({"pitch": max(0, min(127, int(n["pitch"]))), "beat": round(beat, 4),
                    "length": round(length, 4), "velocity": max(1, min(127, int(n.get("velocity", 100))))})
    out.sort(key=lambda n: (n["beat"], n["pitch"]))
    return out


def make(name, sound, note_list, beats, sig=None, event_list=None):
    """A part "beats" long: whole bars of the song where it goes. It has
    what a loop written as notes has, so everything that handles loops
    handles it. A part that is not whole bars of four-four (three bars of
    a waltz, 9 beats) has "beats" besides "bars", as a piece of a loop
    does, so an older Sona Studio plays it as long as it is. sig: the time
    it was written in, when that is not the song's (a genre's pattern
    copied on its own), so pasting it in another time says so."""
    four = beats / BEATS_PER_BAR
    bars = max(1, math.ceil(four - 1e-6))
    category = (loops.SOUNDS.get(sound) or {}).get("category", "Keys")
    part = {"id": "part", "kind": "part", "name": name, "category": category, "sound": sound,
            "bars": bars, "fold": False, "group": "", "notes": []}
    whole = abs(four - round(four)) < 1e-6 and round(four) >= 1
    length = bars * BEATS_PER_BAR if whole or beats <= 0 else round(float(beats), 6)
    if not whole and beats > 0:
        part["beats"] = int(length) if float(length).is_integer() else length
    if sig is not None and tuple(sig) != (4, 4):
        part["meter"] = list(sig)
    part["notes"] = clean(note_list, length)
    if event_list:
        from . import events
        events.put(part, events.clean(event_list, length))     # controllers, bends, programs (events.py)
    return part


def describe(part, m=None, start=None):
    n = len(part["notes"])
    bars = part["bars"]
    if m is not None and start is not None:
        bars = m.bar_count(start, start + loop_beats(part))
    return (f"{part['name']}: {n} note{'s' if n != 1 else ''}, {bars} bar{'s' if bars != 1 else ''}. "
            f"A part keeps its own notes when the song's key changes, and follows its tempo.")


def from_loop(loop, root, mode):
    """One of Sona Studio's own loops as a part: the notes it has in the
    song's key now, which from then on are the part's own."""
    if is_part(loop):
        return copy.deepcopy(loop)
    part = make(changed_name(loop), loop["sound"], loops.realise(loop, root, mode), loop_beats(loop),
                loop.get("meter"))
    return part


def changed_name(loop):
    """'Pop chords, changed' for 'Pop chords, electric piano'."""
    return f"{loop['name'].split(',')[0]}, changed"


# ----- recording -----

def from_recording(song, track_index, from_beat, played, name=None):
    """Puts what was played on the song as a new part.

    played: [{"pitch", "beat" (from the start of the song), "length",
    "velocity"}], as the engine gives them. The part starts at the bar
    "from_beat" is in and ends with the bar the last note ends in. It goes
    on the track the person is on if there is room there, else on another
    track with the same sound, or a new one (as pasting does).
    Returns (the track's index or None, words to say)."""
    if not 0 <= track_index < len(song.tracks):
        return None, "There is no track to record on."
    track = song.tracks[track_index]
    if not played:
        return None, "Nothing was played, so nothing was recorded."
    m = song.meter
    start = m.bar_start_of(from_beat)
    last = max(n["beat"] + n["length"] for n in played)
    end = max(m.bars_from(start, 1), m.ceil_bar(last - 0.02))
    end = min(end, song.limit())
    part = make(name or next_name(song), track["sound"],
                [dict(n, beat=n["beat"] - start) for n in played if n["beat"] < end], end - start)
    count = len(part["notes"])
    tracks_before = len(song.tracks)
    # A recording stays where it was played: if the track is taken there,
    # it goes on a new track with the same sound (pasting would carry the
    # track on after what is there instead).
    taken = not song.is_free(track, start, end - start)
    index, said = song.paste(part, start, track_index, new_track=taken)
    if taken and said.startswith("Pasted "):
        said = said.replace(", a new track,", f", a new track, because {track['name']} already has a loop there,", 1)
    if not said.startswith("Pasted "):
        return None, said        # it would go past the last bar
    # paste() said "Pasted NAME on TRACK, ...": the same, as a recording.
    landed = song.tracks[index]
    if landed is not track:
        # On another track, it must still sound as it was played (octave.py).
        octave.landed(track, landed, len(song.tracks) > tracks_before, song.item_at(landed, start)["loop"])
    rest = said[len(f"Pasted {part['name']} on {landed['name']}"):]
    what = f"{count} note{'s' if count != 1 else ''}"
    song.undo_stack[-1] = (f"record {part['name']} on {landed['name']}, {bars_words(start, end, m)}",
                           song.undo_stack[-1][1])
    return index, f"Recorded {what} on {landed['name']}{rest}"


# ----- tidying the timing -----

def _snap(value, grid=GRID):
    return round(value / grid) * grid


def tidied(note_list, beats, grid=GRID):
    """The notes with every start on the nearest sixteenth note and every
    length a whole number of sixteenths (one at least). Returns (the
    notes, how many were changed)."""
    out, moved = [], 0
    for n in note_list:
        beat = min(_snap(n["beat"], grid), beats - grid)
        length = max(grid, _snap(n["length"], grid))
        length = min(length, beats - beat)
        if abs(beat - n["beat"]) > 0.002 or abs(length - n["length"]) > 0.002:
            moved += 1
        out.append(dict(n, beat=beat, length=length))
    return clean(out, beats), moved


def tidy(song, track_index, beat):
    """Q: the part at the playhead on this track gets its timing tidied
    to sixteenth notes. Returns words to say."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    item = song.item_at(track, beat)
    if item is None:
        return f"Nothing on {track['name']} here to tidy."
    loop = item["loop"]
    if is_audio(loop):
        return f"{loop['name']} is a recorded loop: it has no notes to tidy."
    if not is_part(loop):
        return f"{loop['name']} is one of Sona Studio's own loops: its timing is tidy already."
    new, moved = tidied(loop["notes"], loop_beats(loop))
    if not moved:
        return f"The timing of {loop['name']} is tidy already."
    song.change(f"tidy the timing of {loop['name']}")
    loop["notes"] = new
    total = len(new)
    return (f"Tidied the timing of {loop['name']} to sixteenth notes: {moved} of {total} "
            f"note{'s' if total != 1 else ''} changed.")


# ----- changing notes by hand (the Notes window) -----

class Notes:
    """The notes of one part while they are being changed: a list in
    order of time, and where the person is in it. Every change gives back
    words to say. Nothing reaches the song until store()."""

    def __init__(self, song, track_index, item):
        self.song = song
        self.track = song.tracks[track_index]
        self.item = item
        self.loop = item["loop"]
        self.drums = is_drums(self.track["sound"])
        from . import sampler
        self.pad_names = sampler.pad_names(self.track)
        self.shift = octave.semitones(self.track)      # notes are named as they sound on this track
        self.flats = words.uses_flats(song.root, song.mode)
        self.start = item["start"]
        if is_part(self.loop):
            self.notes = copy.deepcopy(self.loop["notes"])
        else:
            self.notes = loops.realise(self.loop, song.root, song.mode)
        self.notes = clean(self.notes, self.beats_before())
        from . import events
        self.events = events.clean(events.of(self.loop), self.beats_before())
        self.beats = self.beats_before()
        self.index = 0
        self.changed = False

    def beats_before(self):
        return loop_beats(self.loop)

    # ----- reading -----
    def sounding(self, note):
        """The note as it sounds: moved by the track's octave."""
        return dict(note, pitch=octave.shifted(note["pitch"], self.shift)) if self.shift else note

    def line(self, note):
        if "kind" in note:
            from . import events
            return events.describe(note, self.start)
        said = words.describe(self.sounding(note), self.start, self.flats, self.drums, pad_names=self.pad_names)
        from . import scales
        if not self.drums and scales.settings(self.song)["degrees"]:
            root, sid = scales.of(self.song)
            said += ", " + scales.degree_words(self.sounding(note)["pitch"], root, sid)
        chord = self.chord_with(note) if musical.symbols() and not self.drums else None
        return f"{said}, chord: {chord}" if chord else said

    def chord_with(self, note):
        """Jazz and band words: the chord of the notes that start together
        with this one ('D minor 7'; band words 'D minor'), or None."""
        together = [self.sounding(n)["pitch"] for n in self.notes if abs(n["beat"] - note["beat"]) < 0.02]
        return musical.chord(together, self.flats) if len(together) >= 3 else None

    def lines(self):
        return [self.line(n) for n in self.notes]

    def current(self):
        return self.notes[self.index] if 0 <= self.index < len(self.notes) else None

    def select(self, note):
        """The person is on this note now."""
        for i, n in enumerate(self.notes):
            if n is note:
                self.index = i
                return

    def name(self, note):
        if self.drums:
            return (self.pad_names or {}).get(note["pitch"]) or words.drum_name(note["pitch"]) or words.note_name(
                note["pitch"], self.flats)
        return words.note_name(self.sounding(note)["pitch"], self.flats)

    def _resort(self, note):
        self.notes.sort(key=lambda n: (n["beat"], n["pitch"]))
        self.index = next(i for i, n in enumerate(self.notes) if n is note)
        self.changed = True

    # ----- changing -----
    def move(self, steps):
        """Earlier (-1) or later (1) by a sixteenth note."""
        note = self.current()
        if note is None:
            return "There are no notes."
        beat = _snap(note["beat"]) + steps * GRID if abs(note["beat"] - _snap(note["beat"])) < 0.002 \
            else (math.floor(note["beat"] / GRID) + (1 if steps > 0 else 0)) * GRID
        if beat < -1e-9:
            return "It is at the start of the part."
        if beat > self.beats - GRID + 1e-9:
            return "It is at the end of the part."
        note["beat"] = round(max(0.0, beat), 4)
        note["length"] = round(max(SHORTEST, min(note["length"], self.beats - note["beat"])), 4)
        self._resort(note)
        return words.place_words(self.start + note["beat"], capital=True) + "."

    # ----- by the nudge amount (ticks.py) -----
    def nudge(self, beats):
        """Earlier or later by so many beats (the nudge amount, down to a
        tick); the place is kept to the nearest tick."""
        from . import ticks
        note = self.current()
        if note is None:
            return "There are no notes."
        return self.put_at(note["beat"] + beats, how=ticks.amount_words(abs(beats)) +
                           (" later" if beats > 0 else " earlier"))

    def put_at(self, beat, how=None):
        """The note at this place in the part (beats from its start)."""
        from . import ticks
        note = self.current()
        if note is None:
            return "There are no notes."
        beat = ticks.snap(beat)
        if beat < -1e-9:
            return "That is before the start of the part."
        if beat > self.beats - 1.0 / ticks.PPQ + 1e-9:
            return "That is after the end of the part."
        note["beat"] = beat
        note["length"] = ticks.snap(max(1.0 / ticks.PPQ, min(note["length"], self.beats - beat)))
        self._resort(note)
        words = ticks.fine_words(self.start + beat, capital=True, m=self.song.meter)
        return f"{how[0].upper() + how[1:]}, {words}." if how else words + "."

    def stretch(self, beats):
        """Longer or shorter by so many beats (the nudge amount)."""
        from . import ticks
        note = self.current()
        if note is None:
            return "There are no notes."
        new = ticks.snap(note["length"] + beats)
        if new < 1.0 / ticks.PPQ - 1e-9:
            return "It is as short as it goes: a tick."
        if note["beat"] + new > self.beats + 1e-9:
            return "It ends with the part."
        note["length"] = new
        self.changed = True
        t = ticks.to_ticks(new)
        return f"{words.length_words(new).capitalize()}, {t} tick{'s' if t != 1 else ''}."

    def pitch(self, steps):
        """Higher or lower by semitones (12: an octave). On a drum track,
        the next or the one before of the kit's drums."""
        note = self.current()
        if note is None:
            return "There are no notes."
        if self.drums:
            kit = words.DRUM_NOTES
            here = min(range(len(kit)), key=lambda i: abs(kit[i] - note["pitch"]))
            new = kit[max(0, min(len(kit) - 1, here + (1 if steps > 0 else -1)))]
        else:
            new = note["pitch"] + steps
        if not 0 <= new <= 127 or new == note["pitch"]:
            return f"{self.name(note)} is as {'high' if steps > 0 else 'low'} as it goes."
        note["pitch"] = new
        self._resort(note)
        return self.name(note) + "."

    def length(self, steps):
        """Longer (1) or shorter (-1) by a sixteenth note."""
        note = self.current()
        if note is None:
            return "There are no notes."
        on_grid = abs(note["length"] - _snap(note["length"])) < 0.002
        new = _snap(note["length"]) + steps * GRID if on_grid \
            else (math.floor(note["length"] / GRID) + (1 if steps > 0 else 0)) * GRID
        if new < GRID - 1e-9:
            return "It is as short as it goes: a sixteenth note."
        if note["beat"] + new > self.beats + 1e-9:
            return "It ends with the part."
        note["length"] = round(new, 4)
        self.changed = True
        return words.length_words(new).capitalize() + "."

    def loudness(self, steps):
        note = self.current()
        if note is None:
            return "There are no notes."
        level = words.level_of(note["velocity"]) + steps
        if not 0 <= level < len(words.LEVELS):
            return f"It is as {'loud' if steps > 0 else 'soft'} as it goes."
        note["velocity"] = words.LEVELS[level][1]
        self.changed = True
        return words.LEVELS[level][0].capitalize() + "."

    def delete(self):
        note = self.current()
        if note is None:
            return "There are no notes."
        said = f"Deleted {self.name(note)}, {words.place_words(self.start + note['beat'])}."
        del self.notes[self.index]
        self.index = max(0, min(self.index, len(self.notes) - 1))
        self.changed = True
        return said

    def room_after(self):
        """How far the part may grow: to the next loop on its track, or the
        last bar."""
        limit = self.song.limit()
        for other in self.track["items"]:
            if other is not self.item and other["start"] >= self.start + self.beats_before() - 1e-6:
                limit = min(limit, other["start"])
        return limit - self.start

    def add(self, pitch=None, velocity=None):
        """A new note right after the one the person is on, as long and as
        loud as it (or a quarter note of C 4 in an empty part). "pitch":
        the note a keyboard just played. The part grows by whole bars when
        the note would be past its end, if the track has room."""
        after = self.current()
        if after is None:
            beat, length = 0.0, 1.0
            new_pitch = (36 if self.drums else 60) if pitch is None else pitch
            new_velocity = velocity or words.LEVELS[words.DEFAULT_LEVEL][1]
        else:
            beat = math.ceil((after["beat"] + after["length"]) / GRID - 1e-6) * GRID
            length = max(GRID, _snap(after["length"]))
            new_pitch = after["pitch"] if pitch is None else pitch
            new_velocity = velocity or after["velocity"]
        grown = ""
        if beat + length > self.beats + 1e-9:
            m = self.song.meter
            wanted = m.ceil_bar(self.start + beat + length - 1e-6) - self.start
            if wanted > self.room_after() + 1e-9:
                return "There is no room for another note: the part ends here, and the track has a loop after it."
            self.beats = wanted
            grown = f" The part is {m.bar_count(self.start, self.start + wanted)} bars long now."
        note = {"pitch": max(0, min(127, int(new_pitch))), "beat": round(beat, 4), "length": round(length, 4),
                "velocity": max(1, min(127, int(new_velocity)))}
        self.notes.append(note)
        self._resort(note)
        return f"Added {self.name(note)}, {words.place_words(self.start + note['beat'])}.{grown}"

    # ----- events: controllers, pitch bend, program changes (events.py) -----
    def add_event(self, kind, value, number=None, beat=None):
        """A new event at a beat of the part (at first where the note the
        person is on begins). Returns (the event, words)."""
        from . import events
        if beat is None:
            note = self.current()
            beat = note["beat"] if note is not None else 0.0
        ev = events.tidy({"kind": kind, "beat": beat, "value": value, "number": number or 0}, self.beats)
        if ev is None:
            return None, "That event does not fit in the part."
        self.events.append(ev)
        self.events.sort(key=lambda e: (e["beat"], events.KINDS.index(e["kind"]), e.get("number", 0)))
        self.changed = True
        return ev, f"Added {events.describe(ev, self.start)}."

    def event_move(self, ev, steps):
        """An event earlier or later by a sixteenth note."""
        from . import events
        beat = round(ev["beat"] / GRID) * GRID + steps * GRID
        if beat < -1e-9:
            return "It is at the start of the part."
        if beat > self.beats - GRID + 1e-9:
            return "It is at the end of the part."
        ev["beat"] = round(max(0.0, beat), 6)
        self.events.sort(key=lambda e: (e["beat"], events.KINDS.index(e["kind"]), e.get("number", 0)))
        self.changed = True
        return words.place_words(self.start + ev["beat"], capital=True) + "."

    def event_value(self, ev, steps=None, value=None):
        """The event's value a step up or down, or set to a number."""
        from . import events
        if value is None:
            value = events.step(ev, steps)
        low, high = events.LIMITS[ev["kind"]]
        value = max(low, min(high, int(value)))
        if value == ev["value"]:
            return f"{events.what_words(ev)} {events.value_words(ev)}: as far as it goes."
        ev["value"] = value
        self.changed = True
        return f"{events.what_words(ev)} {events.value_words(ev)}."

    def event_delete(self, ev):
        from . import events
        said = f"Deleted {events.describe(ev, self.start)}."
        self.events = [e for e in self.events if e is not ev]
        self.changed = True
        return said

    # ----- keeping -----
    def store(self):
        """Puts the notes in the song, as one thing to undo. Returns words
        to say, or None when nothing was changed."""
        if not self.changed:
            return None
        was = self.loop["name"]
        self.song.change(f"change the notes of {was}")
        if is_part(self.loop):
            part = make(was, self.loop["sound"], self.notes, self.beats, self.loop.get("meter"), self.events)
        else:
            part = make(changed_name(self.loop), self.loop["sound"], self.notes, self.beats, self.loop.get("meter"),
                        self.events)
        self.item["loop"] = part
        n = len(part["notes"])
        if part["name"] != was:
            return (f"{was} is now a part of this song, {part['name']}, with {n} note{'s' if n != 1 else ''}. "
                    f"It keeps these notes when the key changes.")
        return f"{part['name']} now has {n} note{'s' if n != 1 else ''}."
