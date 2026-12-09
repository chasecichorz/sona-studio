"""A track's octave: everything on a track an octave or more higher or
lower. No window here, so the tests can try it all.

A track has "octave": how many octaves it is moved, -3 to 3; no key (or
0) is "as it comes". It changes how everything on the track sounds: Sona
Studio's own loops, parts, and the notes played live on it (a MIDI
keyboard, the computer's keys), which the engine moves by as much (the
track's "transpose", in semitones).

What is kept is never moved: a loop keeps its steps of the scale and a
part keeps the keys that were played. The move is made each time the
notes are sent to the engine (song.Song.engine_clip) or written to a MIDI
file. So a part recorded on a track that is an octave lower holds the
keys as they were pressed, sounds an octave lower when it plays, as it
did while it was played, and comes back up with the track when the track
is put back. A note that would leave the range of notes there are (0 to
127) stays in the highest or the lowest octave it can.

Drum tracks have no octave (their notes are drums, not pitches), and
tracks of recorded sound have no notes.
"""

from . import sounds

LIMIT = 3

_HOW_MANY = {1: "an octave", 2: "two octaves", 3: "three octaves"}


def of(track):
    """How many octaves a track is moved; 0 for none, or no track."""
    if not track:
        return 0
    try:
        n = int(track.get("octave") or 0)
    except (TypeError, ValueError):
        return 0
    return max(-LIMIT, min(LIMIT, n))


def semitones(track):
    return 12 * of(track)


def words(n):
    """'as it comes', 'an octave lower', 'two octaves higher'."""
    if not n:
        return "as it comes"
    return f"{_HOW_MANY.get(abs(n), f'{abs(n)} octaves')} {'higher' if n > 0 else 'lower'}"


def shifted(pitch, by):
    """The note that sounds for a note moved by so many semitones."""
    p = int(pitch) + int(by)
    while p > 127:
        p -= 12
    while p < 0:
        p += 12
    return p


def notes(note_list, by):
    """The notes as they sound on a track moved by so many semitones."""
    if not by:
        return note_list
    return [dict(n, pitch=shifted(n["pitch"], by)) for n in note_list]


def why_not(track):
    """Why a track has no octave to change, in plain words; None when it
    has one."""
    fam = sounds.family(track["sound"])
    if fam == "drums":
        return (f"{track['name']} is a drum track: its notes are drums, not high or low notes, "
                f"so it has no octave to change.")
    if fam == "audio":
        return f"{track['name']} plays recorded sound, which has no notes to move an octave."
    return None


def step(song, track_index, by):
    """Shift+Up and Shift+Down in Song: this track an octave higher (1)
    or lower (-1). Returns the words to say."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    no = why_not(track)
    if no:
        return no
    old = of(track)
    new = max(-LIMIT, min(LIMIT, old + (1 if by > 0 else -1)))
    if new == old:
        return f"{track['name']} is as {'high' if by > 0 else 'low'} as it goes: {words(old)}."
    song.change(f"move {track['name']} an octave {'higher' if by > 0 else 'lower'}")
    track = song.tracks[track_index]
    if new:
        track["octave"] = new
    else:
        track.pop("octave", None)
    return f"{track['name']}: {words(new)}."


def read(value, track_sound):
    """An octave from a song file: a whole number within the limits, 0 for
    anything else and for tracks that have none."""
    if isinstance(value, bool) or not isinstance(value, int) or sounds.family(track_sound) != "notes":
        return 0
    return max(-LIMIT, min(LIMIT, value))


def keys_words(track):
    """Added to what is said when the computer's keys become a piano, on
    a track that is moved."""
    n = of(track)
    if not n:
        return ""
    return f" This track is {words(n)}, so the keys sound {words(n)} than that."


def landed(recorded_on, landed_on, is_new, part):
    """After a recording was put on another track than the one it was
    played on (that one had no room): it must still sound as it did. A
    track made for it takes the octave of the one it was played on; on a
    track that was there already, with another octave, the part's notes
    are moved by the difference."""
    if landed_on is recorded_on:
        return
    if is_new:
        if of(recorded_on):
            landed_on["octave"] = of(recorded_on)
        return
    by = semitones(recorded_on) - semitones(landed_on)
    if by:
        for n in part["notes"]:
            n["pitch"] = shifted(n["pitch"], by)
