"""A track's octave: everything on a track an octave or more higher or
lower. No window here, so the tests can try it all.

A track has "octave": how many octaves it is moved, -3 to 3, and
"semitones": how many half steps more, -11 to 11, with the same sign; no
key (or 0) is "as it comes". Together they are the track's shift (total):
12 times the octaves and the half steps, from -47 to 47. Songs from
before the half steps have "octave" only, and open as they were.

The shift is also told as a key: what the track plays "as it comes" is in
the song's key, so a track moved 4 half steps in a song in C plays in E.
Shift+Page Up and Shift+Page Down move it to the next note of the song's
scale (in C: C, D, E, F; in G: G, A, B, C), Control+Shift+Page Up and
Down by one half step, and the track's menu has a list of the twelve keys. It changes how everything on the track sounds: Sona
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
HALF_LIMIT = 11
TOTAL_LIMIT = 12 * LIMIT + HALF_LIMIT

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


def half_of(track):
    """The half steps a track is moved beyond its octaves; 0 for none."""
    if not track:
        return 0
    try:
        n = int(track.get("semitones") or 0)
    except (TypeError, ValueError):
        return 0
    return max(-HALF_LIMIT, min(HALF_LIMIT, n))


def semitones(track):
    """The track's whole shift in half steps: its octaves and half steps."""
    return max(-TOTAL_LIMIT, min(TOTAL_LIMIT, 12 * of(track) + half_of(track)))


def set_total(track, total):
    """Keeps a shift of so many half steps on the track: as octaves and
    half steps with one sign; nothing kept for none."""
    total = max(-TOTAL_LIMIT, min(TOTAL_LIMIT, int(total)))
    sign = 1 if total >= 0 else -1
    octs, half = divmod(abs(total), 12)
    track.pop("octave", None)
    track.pop("semitones", None)
    if octs:
        track["octave"] = sign * octs
    if half:
        track["semitones"] = sign * half


def shift_words(total):
    """'as it comes', 'a half step higher', '3 half steps lower', 'an
    octave and 2 half steps higher', 'two octaves lower'."""
    if not total:
        return "as it comes"
    octs, half = divmod(abs(total), 12)
    if not half:
        return words(octs if total > 0 else -octs)
    parts = []
    if octs:
        parts.append(_HOW_MANY.get(octs, f"{octs} octaves"))
    parts.append("a half step" if half == 1 else f"{half} half steps")
    return f"{' and '.join(parts)} {'higher' if total > 0 else 'lower'}"


def key_of(song, total):
    """The key a track plays in when it is moved by total: 'E', 'B flat'
    (named as that key is written, in the song's mode)."""
    from . import loops
    root = getattr(song, "root", 0) if song is not None else 0
    mode = getattr(song, "mode", "major") if song is not None else "major"
    return loops.KEY_NAMES["minor" if mode == "minor" else "major"][(root + total) % 12]


def state_words(song, track):
    """'Bass: in E, 4 half steps higher.' or 'Bass: as it comes, in C.'"""
    total = semitones(track)
    if not total:
        return f"{track['name']}: as it comes, in {key_of(song, 0)}."
    return f"{track['name']}: in {key_of(song, total)}, {shift_words(total)}."


def scale_steps(song):
    from . import loops
    return loops.MINOR if getattr(song, "mode", "major") == "minor" else loops.MAJOR


def next_key(song, total, up):
    """The shift that puts the track on the next note of the song's scale
    above (up) or below: in C, C to D to E to F; in G, G to A to B to C. A
    track between them (moved by half steps) goes to the nearest one that
    way."""
    steps = set(scale_steps(song))
    t = total
    for _ in range(12):
        t += 1 if up else -1
        if t % 12 in steps:
            return t
    return t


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


def why_not(track, what="octave"):
    """Why a track has no octave to change, in plain words; None when it
    has one."""
    fam = sounds.family(track["sound"])
    if fam == "drums":
        return (f"{track['name']} is a drum track: its notes are drums, not high or low notes, "
                f"so it has no {what} to change.")
    if fam == "audio":
        return (f"{track['name']} plays recorded sound, which has no notes to move "
                f"{'an octave' if what == 'octave' else 'to another key'}.")
    return None


def step(song, track_index, by):
    """Shift+Up and Shift+Down in Song: this track an octave higher (1)
    or lower (-1), its half steps kept. Returns the words to say."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    no = why_not(track)
    if no:
        return no
    old = semitones(track)
    new = old + (12 if by > 0 else -12)
    if abs(new) > TOTAL_LIMIT:
        return f"{track['name']} is as {'high' if by > 0 else 'low'} as it goes: {shift_words(old)}."
    song.change(f"move {track['name']} an octave {'higher' if by > 0 else 'lower'}")
    track = song.tracks[track_index]
    set_total(track, new)
    if not new % 12:
        return f"{track['name']}: {shift_words(new)}."
    return state_words(song, track)


def move_to(song, track_index, new, what):
    """The track moved to a shift of new half steps; what: the words of
    the change for Undo, with {name} for the track's. Returns the words to say."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    no = why_not(track, "key")
    if no:
        return no
    old = semitones(track)
    if abs(new) > TOTAL_LIMIT:
        return f"{track['name']} is as {'high' if new > old else 'low'} as it goes: {shift_words(old)}."
    if new == old:
        return state_words(song, track)
    song.change(what.replace("{name}", track["name"]))
    track = song.tracks[track_index]
    set_total(track, new)
    return state_words(song, track)


def step_key(song, track_index, up, half=False):
    """Shift+Page Up and Down in Song: the track to the next note of the
    song's scale; with half, by one half step (Control+Shift)."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    old = semitones(song.tracks[track_index])
    new = old + (1 if up else -1) if half else next_key(song, old, up)
    return move_to(song, track_index, new, "move {name} " + ("a half step " if half else "a key ") + ("higher" if up else "lower"))


def choose_key(song, track_index, pitch_class):
    """The track put in a key picked by name (0 C to 11 B): the nearest
    shift that gives it, within its octave (it keeps its octaves; the key
    is reached the shorter way, up to 6 half steps up or 5 down)."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    old = semitones(song.tracks[track_index])
    want = (pitch_class - getattr(song, "root", 0)) % 12
    diff = (want - old) % 12
    if diff > 6:
        diff -= 12
    return move_to(song, track_index, old + diff, "put {name} in another key")


def as_it_comes(song, track_index):
    """The track back as it comes: no octaves and no half steps."""
    return move_to(song, track_index, 0, "put {name} back as it comes")


def key_choices(song):
    """The twelve keys for the track's menu: (pitch class, name)."""
    from . import loops
    names = loops.KEY_NAMES["minor" if getattr(song, "mode", "major") == "minor" else "major"]
    return [(pc, names[pc]) for pc in range(12)]


def read(value, track_sound, limit=LIMIT):
    """An octave (or half steps, with limit HALF_LIMIT) from a song file:
    a whole number within the limits, 0 for anything else and for tracks
    that have none."""
    if isinstance(value, bool) or not isinstance(value, int) or sounds.family(track_sound) != "notes":
        return 0
    return max(-limit, min(limit, value))


def keys_words(track):
    """Added to what is said when the computer's keys become a piano, on
    a track that is moved."""
    n = semitones(track)
    if not n:
        return ""
    return f" This track is {shift_words(n)}, so the keys sound {shift_words(n)} than that."


def landed(recorded_on, landed_on, is_new, part):
    """After a recording was put on another track than the one it was
    played on (that one had no room): it must still sound as it did. A
    track made for it takes the octave of the one it was played on; on a
    track that was there already, with another octave, the part's notes
    are moved by the difference."""
    if landed_on is recorded_on:
        return
    if is_new:
        if semitones(recorded_on):
            set_total(landed_on, semitones(recorded_on))
        return
    by = semitones(recorded_on) - semitones(landed_on)
    if by:
        for n in part["notes"]:
            n["pitch"] = shifted(n["pitch"], by)
