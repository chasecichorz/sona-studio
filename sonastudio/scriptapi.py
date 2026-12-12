"""What a Sona Studio script sees of the song: a small, plain interface.
A script is a Python file in the scripts folder
(~/.local/share/sona-studio/scripts). It is run in a program of its own,
on a copy of the song; when it ends without an error, what it changed is
put in the song as one step, which one Undo takes back. If it fails, or
takes longer than half a minute, the song is left as it was and the error
is said.

The script finds one name ready for it, "studio", and may also define
run(studio), which is then called. Places are in beats from the start of
the song (beat 0 is the start of bar 1); bars count from 1.

    studio.tracks                 every track, in order (Track)
    studio.track                  the track you are on in Song, or None
    studio.track = t              go to another track
    studio.playhead               where the playhead is, in beats (settable)
    studio.bar                    the bar at the playhead (settable)
    studio.marked                 the marked bars, (first beat, end beat), or None
    studio.tempo                  beats a minute at the start (settable)
    studio.key                    "A minor"
    studio.beats_per_bar(bar=None)  beats in that bar (the playhead's)
    studio.beat_of_bar(bar)       where a bar starts, in beats
    studio.bar_of(beat)           the bar a place is in
    studio.markers                every marker (Marker: name, beat, bar)
    studio.add_marker(name, beat=None)   a marker at a place (the playhead)
    studio.remove_marker(marker)
    studio.say(text)              said when the script has ended, and kept
                                  in Messages

    Track: name (settable), index, sound, volume (decibels from normal,
           settable, -30 to 12), mute, solo (settable), pan (-100 left to
           100 right, settable), clips (Clip, in order), kind ("notes",
           "recordings" or "bus"), clip_at(beat),
           add_part(beat, beats, notes=(), name=None): a new part of notes
           ((pitch, beat, length, velocity) or Note-like dicts), returned
    Clip:  name (settable), kind ("loop", "part" or "recording"), start
           (beats, settable: it moves), bar, beats (how long), end,
           notes (a part's notes, Note; for other kinds an empty list),
           add_note(pitch, beat, length=1.0, velocity=100), remove()
    Note:  pitch (MIDI number, 60 is middle C), name ("C 4"), beat (from
           the start of its part), length, velocity (1 to 127): all
           settable; remove()

Sona Studio's own loops are written as steps of the song's key: a script
reads their names and places but changes the notes of parts only (a loop
becomes a part once a note of it is changed in the Notes list, F2).
"""

from . import markers as _markers
from . import notes as _notes
from . import pan as _pan
from . import parts as _parts
from .song import TRACK_VOLUME, is_audio, loop_beats, place_words


class ScriptError(Exception):
    """A mistake a script made, said in plain words."""


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScriptError(f"{what} must be a number, not {value!r}.")
    return value


class Note:
    def __init__(self, clip, data):
        self._clip, self._d = clip, data

    def __repr__(self):
        return f"<Note {self.name} at beat {self.beat} for {self.length}>"

    pitch = property(lambda s: s._d["pitch"])

    @pitch.setter
    def pitch(self, v):
        self._d["pitch"] = max(0, min(127, int(_number(v, "A note's pitch"))))
        self._clip._touched()

    @property
    def name(self):
        return _notes.note_name(self._d["pitch"])

    beat = property(lambda s: s._d["beat"])

    @beat.setter
    def beat(self, v):
        self._d["beat"] = max(0.0, float(_number(v, "A note's beat")))
        self._clip._touched()

    length = property(lambda s: s._d["length"])

    @length.setter
    def length(self, v):
        self._d["length"] = max(_parts.SHORTEST, float(_number(v, "A note's length")))
        self._clip._touched()

    velocity = property(lambda s: s._d.get("velocity", 100))

    @velocity.setter
    def velocity(self, v):
        self._d["velocity"] = max(1, min(127, int(round(_number(v, "A note's velocity")))))
        self._clip._touched()

    def remove(self):
        notes = self._clip._loop["notes"]
        if self._d in notes:
            notes.remove(self._d)
        self._clip._touched()


class Clip:
    def __init__(self, track, item):
        self._track, self._item = track, item

    def __repr__(self):
        return f"<Clip {self.name!r} at bar {self.bar}>"

    @property
    def _loop(self):
        return self._item["loop"]

    def _touched(self):
        self._track._studio._parts.add(id(self._item))

    name = property(lambda s: s._loop.get("name", ""))

    @name.setter
    def name(self, v):
        self._loop["name"] = str(v)[:200] or self._loop.get("name", "")

    @property
    def kind(self):
        if _parts.is_part(self._loop):
            return "part"
        return "recording" if is_audio(self._loop) else "loop"

    start = property(lambda s: s._item["start"])

    @start.setter
    def start(self, v):
        self._item["start"] = max(0.0, float(_number(v, "A clip's start")))
        self._track._data["items"].sort(key=lambda i: i["start"])

    @property
    def bar(self):
        return self._track._studio.bar_of(self.start)

    @property
    def beats(self):
        return loop_beats(self._loop)

    @property
    def end(self):
        return self.start + self.beats

    @property
    def notes(self):
        if self.kind != "part":
            return []
        return [Note(self, n) for n in self._loop["notes"]]

    def add_note(self, pitch, beat, length=1.0, velocity=100):
        if self.kind != "part":
            raise ScriptError(f"{self.name} is not a part: only a part's notes can be changed.")
        d = {"pitch": int(_number(pitch, "A note's pitch")), "beat": float(_number(beat, "A note's beat")),
             "length": float(_number(length, "A note's length")),
             "velocity": int(_number(velocity, "A note's velocity"))}
        self._loop["notes"].append(d)
        self._touched()
        return Note(self, d)

    def remove(self):
        items = self._track._data["items"]
        if self._item in items:
            items.remove(self._item)


class Track:
    def __init__(self, studio, data):
        self._studio, self._data = studio, data

    def __repr__(self):
        return f"<Track {self.name!r}>"

    name = property(lambda s: s._data["name"])

    @name.setter
    def name(self, v):
        v = " ".join(str(v).split())[:80]
        if v:
            self._data["name"] = v

    @property
    def index(self):
        return self._studio._song.tracks.index(self._data)

    sound = property(lambda s: s._data.get("sound", ""))

    @property
    def kind(self):
        from . import library, mixing
        if mixing.is_bus(self._data):
            return "bus"
        return "recordings" if self._data.get("sound") in library.AUDIO_SOUNDS else "notes"

    volume = property(lambda s: int(s._data.get("volume", 0)))

    @volume.setter
    def volume(self, v):
        self._data["volume"] = max(TRACK_VOLUME[0], min(TRACK_VOLUME[1], int(round(_number(v, "A volume")))))

    mute = property(lambda s: bool(s._data.get("mute")))

    @mute.setter
    def mute(self, v):
        self._data["mute"] = bool(v)

    solo = property(lambda s: bool(s._data.get("solo")))

    @solo.setter
    def solo(self, v):
        self._data["solo"] = bool(v)

    pan = property(lambda s: _pan.of(s._data))

    @pan.setter
    def pan(self, v):
        new = _pan.read(_number(v, "A pan"))
        if new:
            self._data["pan"] = new
        else:
            self._data.pop("pan", None)

    @property
    def clips(self):
        return [Clip(self, i) for i in self._data.get("items", [])]

    def clip_at(self, beat):
        item = self._studio._song.item_at(self._data, float(beat))
        return Clip(self, item) if item else None

    def add_part(self, beat, beats, notes=(), name=None):
        if self.kind != "notes":
            raise ScriptError(f"{self.name} has no instrument for notes.")
        beats = float(_number(beats, "A part's length"))
        if beats <= 0:
            raise ScriptError("A part must be longer than nothing.")
        listed = []
        for n in notes:
            if isinstance(n, dict):
                listed.append({"pitch": n["pitch"], "beat": n["beat"], "length": n.get("length", 1.0),
                               "velocity": n.get("velocity", 100)})
            else:
                t = tuple(n)
                listed.append({"pitch": t[0], "beat": t[1] if len(t) > 1 else 0.0,
                               "length": t[2] if len(t) > 2 else 1.0, "velocity": t[3] if len(t) > 3 else 100})
        loop = _parts.make(name or _parts.next_name(self._studio._song), self._data["sound"], listed, beats)
        item = {"start": max(0.0, float(_number(beat, "A place"))), "loop": loop}
        self._data["items"].append(item)
        self._data["items"].sort(key=lambda i: i["start"])
        return Clip(self, item)


class Marker:
    def __init__(self, studio, data):
        self._studio, self._d = studio, data

    def __repr__(self):
        return f"<Marker {self.name!r} at bar {self.bar}>"

    name = property(lambda s: s._d["name"])
    beat = property(lambda s: s._d["beat"])

    @property
    def bar(self):
        return self._studio.bar_of(self.beat)


class Studio:
    def __init__(self, song, playhead=0.0, track_index=0, marked=None):
        self._song = song
        self._playhead = float(playhead)
        self._track = track_index
        self.marked = tuple(marked) if marked else None
        self._said = []
        self._parts = set()

    @property
    def tracks(self):
        return [Track(self, t) for t in self._song.tracks]

    @property
    def track(self):
        if 0 <= self._track < len(self._song.tracks):
            return Track(self, self._song.tracks[self._track])
        return None

    @track.setter
    def track(self, t):
        if isinstance(t, int):
            self._track = t
        elif isinstance(t, Track):
            self._track = t.index
        else:
            raise ScriptError("studio.track is given a track, or its number from 0.")

    playhead = property(lambda s: s._playhead)

    @playhead.setter
    def playhead(self, beat):
        self._playhead = max(0.0, float(_number(beat, "The playhead")))

    @property
    def bar(self):
        return self.bar_of(self._playhead)

    @bar.setter
    def bar(self, n):
        self._playhead = self.beat_of_bar(n)

    tempo = property(lambda s: s._song.tempo)

    @tempo.setter
    def tempo(self, bpm):
        bpm = _number(bpm, "The tempo")
        if not 20 <= bpm <= 400:
            raise ScriptError("The tempo goes from 20 to 400 beats a minute.")
        self._song.set_tempo(bpm)

    @property
    def key(self):
        return self._song.key_words()

    def beat_of_bar(self, bar):
        return float(self._song.meter.bar_start(max(1, int(_number(bar, "A bar")))))

    def bar_of(self, beat):
        return self._song.meter.bar_of(float(beat))

    def beats_per_bar(self, bar=None):
        bar = self.bar if bar is None else int(bar)
        return self._song.meter.bar_start(bar + 1) - self._song.meter.bar_start(bar)

    @property
    def markers(self):
        return [Marker(self, m) for m in self._song.markers]

    def add_marker(self, name, beat=None):
        beat = self._playhead if beat is None else float(_number(beat, "A place"))
        name = " ".join(str(name).split())[:200]
        if not name:
            raise ScriptError("A marker needs a name.")
        return Marker(self, _markers.put(self._song, beat, name))

    def remove_marker(self, marker):
        if isinstance(marker, Marker) and marker._d in self._song.markers:
            self._song.markers.remove(marker._d)

    def place_words(self, beat):
        return place_words(float(beat), m=self._song.meter)

    def say(self, text):
        self._said.append(str(text))

    # ----- after the script -----
    def tidy(self):
        """Parts whose notes were changed: in order, inside the part."""
        for t in self._song.tracks:
            for item in t.get("items", []):
                if id(item) in self._parts and _parts.is_part(item["loop"]):
                    item["loop"]["notes"] = _parts.clean(item["loop"]["notes"], loop_beats(item["loop"]))
