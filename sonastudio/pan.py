"""A track's place between left and right, its "pan". No window here, so
the tests can try it all.

A track has "pan": a whole number from -100 (hard left) to 100 (hard
right); no key (or 0) is the centre, where every track is until it is
moved. The whole song has no pan: it stays in the centre.

It is said in words. Seven places have names, and the keys in Song go from
one to the next:

    hard left, left, a little left, centre, a little right, right, hard right
       -100     -60       -30         0          30          60      100

Finer steps (5 at a time) are said as a number: "45 percent left".

Steps on the same track, one after another, are one thing to undo, as with
the volume. The engine is given a number from -1 to 1 with the track
("pan", left out for the centre) and moves the sound without making it
louder or softer as a whole (engine/pan.h).
"""

PLACES = [(-100, "hard left"), (-60, "left"), (-30, "a little left"), (0, "centre"),
          (30, "a little right"), (60, "right"), (100, "hard right")]
NAMES = dict(PLACES)
FINE = 5


def of(track):
    """Where a track is: -100 to 100; 0 for the centre, or no track."""
    if not track:
        return 0
    return read(track.get("pan"))


def read(value):
    """A pan from a song file: a whole number within the limits, 0 (the
    centre) for anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(-100, min(100, int(round(value))))


def words(pan):
    """'centre', 'a little left', 'hard right', or '45 percent left'."""
    pan = int(pan)
    if pan in NAMES:
        return NAMES[pan]
    return f"{abs(pan)} percent {'left' if pan < 0 else 'right'}"


def engine(track):
    """What the engine is given: -1 (hard left) to 1 (hard right)."""
    return of(track) / 100.0


def _next(pan, direction, fine):
    """The place a step leads to."""
    if fine:
        # The next multiple of 5 that way.
        if direction < 0:
            return max(-100, ((pan - 1) // FINE) * FINE)
        return min(100, (pan // FINE + 1) * FINE)
    if direction < 0:
        return max([p for p, _n in PLACES if p < pan], default=-100)
    return min([p for p, _n in PLACES if p > pan], default=100)


def _note(song, track, old, new):
    """Notes the change for undo. Steps on the same track, one after
    another, are undone as one: "pan of Drum kit, centre to left"."""
    whose = ("pan", track["id"])
    run = song.volume_run
    if run and run[0] == whose and song.undo_stack:
        first = run[1]
        if new == first:
            # Back where it began: there is nothing to undo.
            song.undo_stack.pop()
            song.volume_run = None
        else:
            song.undo_stack[-1] = (f"pan of {track['name']}, {words(first)} to {words(new)}",
                                   song.undo_stack[-1][1])
        song.changed = True
        return
    song.change(f"pan of {track['name']}, {words(old)} to {words(new)}")
    song.volume_run = (whose, old)


def _set(track, new):
    if new:
        track["pan"] = new
    else:
        track.pop("pan", None)      # the centre is not written down


def step(song, track_index, direction, fine=False):
    """This track a step to the left (direction -1) or to the right (1):
    to the next place with a name, or, with fine, 5 percent. Returns the
    words to say."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    old = of(track)
    new = _next(old, direction, fine)
    if new == old:
        return f"{track['name']} is {words(old)} already: it goes no further."
    _note(song, track, old, new)
    _set(song.tracks[track_index], new)
    return f"{track['name']}: {words(new)}."


def centre(song, track_index):
    """This track back in the centre."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    old = of(track)
    if not old:
        return f"{track['name']} is in the centre already."
    _note(song, track, old, 0)
    _set(song.tracks[track_index], 0)
    return f"{track['name']}: centre."


def set_to(song, track_index, pan):
    """This track at a place given as a number (the track's menu)."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    old, new = of(track), read(pan)
    if new == old:
        return f"{track['name']} is {words(old)} already."
    song.change(f"pan of {track['name']}, {words(old)} to {words(new)}")
    _set(song.tracks[track_index], new)
    return f"{track['name']}: {words(new)}."
