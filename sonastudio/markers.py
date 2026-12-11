"""Markers: named places in a song, at any bar and beat ("Solo starts",
"Breath", "Hit"), apart from the song's sections (bars.py), which name
whole bars and run to the next one. No window here, so the tests try it
all (checks/studio-tempo-test.py).

song.markers is a list of {"beat", "name"}, in order of place. They are
numbered in that order, from 1: Control+1 to Control+9 go to the first
nine. Adding one at the playhead (Control+J) needs no question: it is
called "Marker 3" (the first number no marker has), and F2 in the list of
markers (Control+Shift+J) gives it a name. J and Shift+J go to the next
and the one before. They are kept in the song file as {"beat", "name"},
only when there are any; they move with inserted and deleted bars, go
with copied bars, and are written to MIDI files as marker events and
read back from them.
"""

EPS = 1e-4
MOST = 999


def read(data):
    """Markers from a song file (damaged ones left out)."""
    out = []
    for m in data if isinstance(data, list) else []:
        if not isinstance(m, dict) or isinstance(m.get("beat"), bool):
            continue
        try:
            beat = float(m.get("beat"))
        except (TypeError, ValueError):
            continue
        name = str(m.get("name") or "").strip()
        if beat < 0 or beat != beat or not name:
            continue
        out.append({"beat": _whole(beat), "name": name[:200]})
    out.sort(key=lambda m: m["beat"])
    return _no_doubles(out)[:MOST]


def write(markers):
    return [{"beat": m["beat"], "name": m["name"]} for m in markers]


def _whole(x):
    return int(round(x)) if abs(x - round(x)) < 1e-6 else round(float(x), 6)


def _no_doubles(markers):
    out = []
    for m in markers:
        if out and abs(out[-1]["beat"] - m["beat"]) < EPS:
            out[-1] = m
        else:
            out.append(m)
    return out


def at(song, beat):
    return next((m for m in song.markers if abs(m["beat"] - beat) < EPS), None)


def number_of(song, marker):
    return song.markers.index(marker) + 1


def free_name(song):
    names = {m["name"] for m in song.markers}
    n = 1
    while f"Marker {n}" in names:
        n += 1
    return f"Marker {n}"


def put(song, beat, name):
    """A marker at a beat (one there is renamed). No undo: callers do it."""
    beat = _whole(max(0.0, float(beat)))
    here = at(song, beat)
    if here is not None:
        here["name"] = name
        return here
    marker = {"beat": beat, "name": name}
    song.markers = sorted(song.markers + [marker], key=lambda m: m["beat"])[:MOST]
    return marker


def words(song, marker, place_words):
    """'Marker 2, Solo starts, bar 9 beat 3'."""
    return f"Marker {number_of(song, marker)}, {marker['name']}, {place_words(marker['beat'], False)}"


def add(song, beat, place_words, name=None):
    """Control+J: a marker at the playhead, named "Marker N" unless a name
    is given. One there already is said, not doubled (and None is given
    back for the marker: nothing was added)."""
    here = at(song, beat)
    if here is not None and name is None:
        return None, f"There is a marker here already: {words(song, here, place_words)}. F2 in the markers list renames it."
    if len(song.markers) >= MOST and here is None:
        return None, f"A song can have {MOST} markers; this one has them all."
    name = (name or "").strip() or free_name(song)
    song.change(f"add the marker {name} at {place_words(beat, False)}")
    marker = put(song, beat, name)
    return marker, f"Marker {number_of(song, marker)}, {name}, at {place_words(marker['beat'], False)}."


def rename(song, marker, name, place_words):
    name = (name or "").strip()
    if not name or name == marker["name"]:
        return "The marker's name is as it was."
    old = marker["name"]
    song.change(f"rename the marker {old} to {name}")
    marker["name"] = name
    return f"Renamed the marker {old} to {name}."


def remove(song, marker, place_words):
    song.change(f"delete the marker {marker['name']}")
    song.markers = [m for m in song.markers if m is not marker]
    return f"Deleted the marker {marker['name']}, {place_words(marker['beat'], False)}."


def next_one(song, beat, direction):
    """J and Shift+J: the next marker after a place, or the one before.
    Returns the marker, or None."""
    if direction > 0:
        return next((m for m in song.markers if m["beat"] > beat + EPS), None)
    earlier = [m for m in song.markers if m["beat"] < beat - EPS]
    return earlier[-1] if earlier else None


def by_number(song, n):
    return song.markers[n - 1] if 1 <= n <= len(song.markers) else None


def passed(song, old, new):
    """While playing: the markers passed going from one place to the next
    (said as they come)."""
    if new <= old:
        return []
    return [m for m in song.markers if old + EPS < m["beat"] <= new + EPS]


# ----- moving with bars (bars.py) -----

def insert(song, at_beat, beats):
    for m in song.markers:
        if m["beat"] >= at_beat - EPS:
            m["beat"] = _whole(m["beat"] + beats)


def delete(song, a, b):
    """Markers inside deleted bars go; those after move earlier."""
    kept = []
    for m in song.markers:
        if m["beat"] < a - EPS:
            kept.append(m)
        elif m["beat"] >= b - EPS:
            m["beat"] = _whole(m["beat"] - (b - a))
            kept.append(m)
    song.markers = _no_doubles(sorted(kept, key=lambda m: m["beat"]))
