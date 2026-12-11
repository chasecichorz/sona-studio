"""Buses, sends and routing, and naming and ordering tracks. No window
here, so the tests can try it all; ui_mix.py is the window's side and
engine/mix.h the sound's.

A bus is a track of its own kind in Song: it plays no loops, it mixes what
is sent to it. It is said with the word "bus" ("Reverb bus, bus, 2 tracks
send here"), and it has what a track has for the mix: effects (E), volume,
pan, mute and solo, automation, and sends of its own. In the song a bus is
a track with

    "kind": "bus", "sound": "bus", "items": [], "bus": n

where n (0 to MAX_BUSES - 1) is the number the engine joins its sends and
its return by. Two ways lead into a bus:

  - A send: a track keeps its own sound going to the whole song, and also
    sends some of it to the bus (one reverb for many tracks). Each track
    has a list of sends, track["sends"] = [{"to": BUS TRACK ID, "db": -10,
    "pre": False}]: how loud (decibels, -60 to 6) and whether the send is
    taken before the track's volume and pan ("pre-fader": the send stays
    as loud when the track is turned down) or after them (the default).
  - The track's output: track["output"] = BUS TRACK ID sends all of a
    track's sound into the bus instead of to the whole song (a "Drums bus"
    that turns every drum track up or down at once, with effects on all of
    them together). A bus may go into another bus, never round in a circle.

Buses are "solo-safe": soloing a track never silences a bus, so the reverb
of a soloed track is still heard. A bus that is soloed brings with it the
tracks that go into it.

In a song file, sends and outputs name the bus by its place in the list
of tracks (track ids are made anew when a song is opened).
"""

MAX_BUSES = 32
SEND_LIMITS = (-60.0, 6.0)
SEND_DEFAULT = -10.0
BUS_NAMES = ["Reverb bus", "Echo bus", "Drums bus", "Vocals bus", "Bus"]


def is_bus(track):
    return isinstance(track, dict) and track.get("kind") == "bus"


def buses(song):
    return [t for t in song.tracks if is_bus(t)]


def by_id(song, tid):
    for t in song.tracks:
        if t["id"] == tid:
            return t
    return None


def index_of(song, tid):
    for i, t in enumerate(song.tracks):
        if t["id"] == tid:
            return i
    return -1


def db_words(db):
    """'minus 10 decibels', '0 decibels', 'plus 3 decibels'."""
    db = round(float(db), 1)
    text = f"{abs(db):.1f}".rstrip("0").rstrip(".")
    if db == 0:
        return "0 decibels"
    return f"{'minus' if db < 0 else 'plus'} {text} decibel{'s' if text != '1' else ''}"


def tidy_db(value, limits=SEND_LIMITS):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    return max(limits[0], min(limits[1], round(v, 1)))


# ----- naming and order -----

def rename(song, index, name):
    """Another name for a track or a bus. Returns the words to say."""
    if not 0 <= index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[index]
    name = " ".join(str(name or "").split())
    if not name:
        return f"{track['name']} keeps its name: a name can't be empty."
    if name == track["name"]:
        return f"It is called {name} already."
    if any(t["name"] == name for t in song.tracks if t is not track):
        return f"There is already a track called {name}. Choose another name."
    old = track["name"]
    song.change(f"rename {old} to {name}")
    song.tracks[index]["name"] = name
    return f"{old} is called {name} now."


def move(song, index, direction):
    """A track one place up (direction -1) or down (1) in Song. Returns
    (its index now, words)."""
    if not 0 <= index < len(song.tracks):
        return index, "There is no track here."
    j = index + (1 if direction > 0 else -1)
    name = song.tracks[index]["name"]
    if not 0 <= j < len(song.tracks):
        return index, f"{name} is already the {'last' if direction > 0 else 'first'} track."
    song.change(f"move {name} {'down' if direction > 0 else 'up'}")
    song.tracks[index], song.tracks[j] = song.tracks[j], song.tracks[index]
    other = song.tracks[index]["name"]
    return j, f"{name} moved {'down, after' if direction > 0 else 'up, before'} {other}: track {j + 1} of {len(song.tracks)}."


# ----- buses -----

def free_number(song):
    used = {t.get("bus") for t in buses(song)}
    for n in range(MAX_BUSES):
        if n not in used:
            return n
    return None


def default_bus_name(song):
    """'Reverb bus', then 'Echo bus' and so on, then 'Bus 1', 'Bus 2'."""
    names = {t["name"] for t in song.tracks}
    name = next((b for b in BUS_NAMES[:-1] if b not in names), None)
    if name is None:
        k = 1
        while f"Bus {k}" in names:
            k += 1
        name = f"Bus {k}"
    return name


def new_bus(song, name=None, at=None):
    """Adds a bus (after the track at "at", or last). Returns (its index,
    words); index -1 when there is no room for another."""
    n = free_number(song)
    if n is None:
        return -1, f"A song can have {MAX_BUSES} buses, and this one has them all."
    names = {t["name"] for t in song.tracks}
    name = " ".join(str(name or "").split())
    if not name:
        name = default_bus_name(song)
    elif name in names:
        return -1, f"There is already a track called {name}. Choose another name."
    song.change(f"add the bus {name}")
    track = {"id": f"t{song.next_track}", "name": name, "kind": "bus", "sound": "bus", "bus": n,
             "mute": False, "solo": False, "volume": 0, "instrument": None, "effects": [], "items": []}
    song.next_track += 1
    index = len(song.tracks) if at is None else max(0, min(len(song.tracks), at + 1))
    song.tracks.insert(index, track)
    return index, (f"Added {name}, a bus, track {index + 1} of {len(song.tracks)}. "
                   f"Send tracks to it with B on a track; E gives it effects.")


def feeders(song, bus):
    """The tracks that send to a bus or go into it: [(track, how)], how
    being 'send' or 'output'."""
    out = []
    for t in song.tracks:
        if t is bus:
            continue
        if t.get("output") == bus["id"]:
            out.append((t, "output"))
        elif any(s.get("to") == bus["id"] for s in t.get("sends") or []):
            out.append((t, "send"))
    return out


def bus_words(song, bus):
    """', bus, 2 tracks send here' for the bus's line in Song."""
    n = len(feeders(song, bus))
    if not n:
        return ", bus, nothing sent here yet"
    return f", bus, {n} track{'s' if n != 1 else ''} send{'s' if n == 1 else ''} here"


def forget(song, tid):
    """A track or bus is gone: nothing may send to it, go into it, or take
    its sound for a sidechain any more."""
    for t in song.tracks:
        if t.get("output") == tid:
            t.pop("output", None)
        if t.get("sends"):
            t["sends"] = [s for s in t["sends"] if s.get("to") != tid]
            if not t["sends"]:
                t.pop("sends", None)
        for e in t.get("effects") or []:
            if e.get("sidechain") == tid:
                e.pop("sidechain", None)
        if t.get("automation"):
            t["automation"] = [lane for lane in t["automation"]
                               if not (lane.get("what") == "send" and lane.get("to") == tid)]
            if not t["automation"]:
                t.pop("automation", None)
    for e in song.effects:
        if e.get("sidechain") == tid:
            e.pop("sidechain", None)


def destinations(song, track):
    """The buses a track's output may go into: not itself, and not one
    that comes back to it (no circles)."""
    out = []
    for b in buses(song):
        if b is track:
            continue
        if is_bus(track) and leads_to(song, b, track["id"]):
            continue
        out.append(b)
    return out


def leads_to(song, track, tid, seen=None):
    """Whether a track's output, followed bus by bus, comes to tid."""
    seen = seen or set()
    while track is not None and track["id"] not in seen:
        seen.add(track["id"])
        nxt = track.get("output")
        if nxt == tid:
            return True
        track = by_id(song, nxt) if nxt else None
    return False


def set_output(song, index, bus_id):
    """The track's whole sound into a bus (bus_id), or to the whole song
    (None). Returns the words to say."""
    if not 0 <= index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[index]
    if bus_id is None:
        if not track.get("output"):
            return f"{track['name']} goes to the whole song already."
        song.change(f"{track['name']} to the whole song")
        song.tracks[index].pop("output", None)
        return f"{track['name']} goes to the whole song again."
    bus = by_id(song, bus_id)
    if bus is None or not is_bus(bus):
        return "There is no such bus."
    if bus not in destinations(song, track):
        return f"{track['name']} can't go into {bus['name']}: {bus['name']} goes into {track['name']} already."
    if track.get("output") == bus_id:
        return f"{track['name']} goes into {bus['name']} already."
    song.change(f"{track['name']} into {bus['name']}")
    track = song.tracks[index]
    track["output"] = bus_id
    # A send to the bus it goes into would play it twice.
    if track.get("sends"):
        track["sends"] = [s for s in track["sends"] if s.get("to") != bus_id]
        if not track["sends"]:
            track.pop("sends", None)
    return f"{track['name']} goes into {bus['name']} now, not straight to the whole song."


def output_words(song, track):
    bus = by_id(song, track.get("output")) if track.get("output") else None
    return f"into {bus['name']}" if bus else "to the whole song"


# ----- sends -----

def sends_of(track):
    return track.get("sends") or []


def send_words(song, send):
    bus = by_id(song, send.get("to"))
    name = bus["name"] if bus else "a bus that is gone"
    return f"Send to {name}, {db_words(send.get('db', SEND_DEFAULT))}, " \
           f"{'before the volume (pre-fader)' if send.get('pre') else 'after the volume'}"


def add_send(song, index, bus_id, db=SEND_DEFAULT, pre=False):
    """A send from the track to a bus. Returns (place of the send in the
    track's list or -1, words)."""
    if not 0 <= index < len(song.tracks):
        return -1, "There is no track here."
    track = song.tracks[index]
    bus = by_id(song, bus_id)
    if bus is None or not is_bus(bus):
        return -1, "There is no such bus. Shift+B adds one."
    if bus is track:
        return -1, "A bus can't send to itself."
    if is_bus(track) and leads_to(song, bus, track["id"]):
        return -1, f"{bus['name']} goes into {track['name']}, so {track['name']} can't send to it."
    if track.get("output") == bus_id:
        return -1, f"{track['name']} goes into {bus['name']} already, all of it."
    if any(s.get("to") == bus_id for s in sends_of(track)):
        return -1, f"{track['name']} sends to {bus['name']} already."
    song.change(f"send {track['name']} to {bus['name']}")
    track = song.tracks[index]
    track.setdefault("sends", []).append({"to": bus_id, "db": tidy_db(db), "pre": bool(pre)})
    n = len(track["sends"])
    return n - 1, f"{track['name']} sends to {bus['name']}, {db_words(tidy_db(db))}. Send {n} of {n}."


def set_send(song, index, k, db=None, pre=None):
    """The level (db) or the place (pre) of a track's send k."""
    if not 0 <= index < len(song.tracks) or not 0 <= k < len(sends_of(song.tracks[index])):
        return "There is no send here."
    track = song.tracks[index]
    send = track["sends"][k]
    bus = by_id(song, send["to"])
    name = bus["name"] if bus else "the bus"
    if db is not None:
        new = tidy_db(db)
        if new is None:
            return f"{db} is not a number of decibels."
        if new == send["db"]:
            return f"The send to {name} is {db_words(new)} already."
        song.change(f"send of {track['name']} to {name}, {db_words(send['db'])} to {db_words(new)}")
        song.tracks[index]["sends"][k]["db"] = new
        return f"Send to {name}: {db_words(new)}."
    if pre is not None and bool(pre) != bool(send.get("pre")):
        song.change(f"send of {track['name']} to {name} {'before' if pre else 'after'} the volume")
        song.tracks[index]["sends"][k]["pre"] = bool(pre)
        return (f"The send to {name} is taken before the track's volume now: turning {track['name']} down "
                "does not turn the send down." if pre else
                f"The send to {name} is taken after the track's volume now: it follows {track['name']}'s volume.")
    return "Nothing changed."


def step_send(song, index, k, step):
    if not 0 <= index < len(song.tracks) or not 0 <= k < len(sends_of(song.tracks[index])):
        return "There is no send here."
    send = song.tracks[index]["sends"][k]
    new = tidy_db(round(send["db"]) + step)
    if new == send["db"]:
        return f"The send is as {'loud' if step > 0 else 'quiet'} as it goes: {db_words(new)}."
    # Steps one after another are one thing to undo, as volume is.
    track = song.tracks[index]
    whose = ("send", track["id"], k)
    run = song.volume_run
    bus = by_id(song, send["to"])
    name = bus["name"] if bus else "the bus"
    if run and run[0] == whose and song.undo_stack:
        first = run[1]
        song.undo_stack[-1] = (f"send of {track['name']} to {name}, {db_words(first)} to {db_words(new)}",
                               song.undo_stack[-1][1])
        song.changed = True
    else:
        song.change(f"send of {track['name']} to {name}, {db_words(send['db'])} to {db_words(new)}")
        song.volume_run = (whose, send["db"])
    song.tracks[index]["sends"][k]["db"] = new
    return f"Send to {name}: {db_words(new)}."


def remove_send(song, index, k):
    if not 0 <= index < len(song.tracks) or not 0 <= k < len(sends_of(song.tracks[index])):
        return "There is no send here."
    track = song.tracks[index]
    bus = by_id(song, track["sends"][k]["to"])
    name = bus["name"] if bus else "the bus"
    song.change(f"remove the send of {track['name']} to {name}")
    track = song.tracks[index]
    del track["sends"][k]
    if not track["sends"]:
        track.pop("sends", None)
    if track.get("automation"):
        bus_id = bus["id"] if bus else None
        track["automation"] = [lane for lane in track["automation"]
                               if not (lane.get("what") == "send" and lane.get("to") == bus_id)]
        if not track["automation"]:
            track.pop("automation", None)
    return f"{track['name']} no longer sends to {name}."


# ----- sidechain -----

def sidechain_sources(song, owner_index):
    """The tracks an effect may listen to: every other track and bus."""
    return [t for i, t in enumerate(song.tracks) if i != owner_index]


def set_sidechain(song, track_index, uid, source_id):
    """What the effect uid (of a track, or of the whole song when
    track_index is None) listens to: a track's id, or None (its own
    sound). Returns the words to say."""
    from . import sounds
    effects = sounds.effects_of(song, track_index)
    effect = next((e for e in effects if e["uid"] == uid), None)
    if effect is None:
        return "There is no effect here."
    owner = sounds.owner_words(song, track_index)
    if source_id is None:
        if not effect.get("sidechain"):
            return f"{effect['name']} listens to {owner} already."
        song.change(f"{effect['name']} on {owner} listens to its own sound")
        effect = next(e for e in sounds.effects_of(song, track_index) if e["uid"] == uid)
        effect.pop("sidechain", None)
        return f"{effect['name']} listens to {owner}'s own sound again."
    source = by_id(song, source_id)
    if source is None:
        return "There is no such track."
    if track_index is not None and song.tracks[track_index] is source:
        return f"{effect['name']} listens to {owner} itself already. Choose another track."
    if effect.get("sidechain") == source_id:
        return f"{effect['name']} listens to {source['name']} already."
    song.change(f"{effect['name']} on {owner} listens to {source['name']}")
    effect = next(e for e in sounds.effects_of(song, track_index) if e["uid"] == uid)
    effect["sidechain"] = source_id
    return (f"{effect['name']} on {owner} listens to {source['name']} now: {source['name']} sets when it works "
            f"(a compressor turns {owner} down while {source['name']} plays).")


def sidechain_words(song, effect):
    src = by_id(song, effect.get("sidechain")) if effect.get("sidechain") else None
    return f", listens to {src['name']}" if src else ""


# ----- who is heard -----

def audible(song, track):
    """Mute and solo, with buses solo-safe: a soloed track's reverb bus
    stays on; a soloed bus brings the tracks that go into it."""
    if track.get("mute"):
        return False
    soloed = [t for t in song.tracks if t.get("solo")]
    if not soloed:
        return True
    if track.get("solo"):
        return True
    if is_bus(track):
        return True             # solo-safe
    # A track that goes (bus by bus) into a soloed bus is heard with it.
    return any(is_bus(b) and leads_to(song, track, b["id"]) for b in soloed)


# ----- the engine -----

def engine_fields(song, track, out):
    """Adds to a track as the engine is given it: its bus number, its
    sends, where its sound goes. A send or an output to a bus that is gone
    is left out."""
    if is_bus(track):
        out["bus"] = int(track.get("bus", 0))
        out["sound"] = {"kind": "bus"}
    sends = []
    for s in sends_of(track):
        bus = by_id(song, s.get("to"))
        if bus is not None and is_bus(bus):
            sends.append({"bus": int(bus.get("bus", 0)), "db": float(s.get("db", SEND_DEFAULT)),
                          "pre": bool(s.get("pre"))})
    if sends:
        out["sends"] = sends
    dest = by_id(song, track.get("output")) if track.get("output") else None
    if dest is not None and is_bus(dest):
        out["output"] = dest["id"]
    return out


def engine_effect_fields(song, effects, engine_specs):
    """The sidechain of each effect (the id of the track it listens to)."""
    by_uid = {e["uid"]: e for e in effects or []}
    for spec in engine_specs:
        e = by_uid.get(spec.get("uid"))
        if e and e.get("sidechain") and by_id(song, e["sidechain"]) is not None:
            spec["sidechain"] = e["sidechain"]
    return engine_specs


# ----- song files -----

def write_track(song, track, out):
    """What a track's mixing adds to its line in a song file: references by
    the place of the track in the list."""
    if is_bus(track):
        out["kind"] = "bus"
        out["bus"] = int(track.get("bus", 0))
    ids = [t["id"] for t in song.tracks]
    sends = [{"to": ids.index(s["to"]), "db": s.get("db", SEND_DEFAULT), "pre": bool(s.get("pre"))}
             for s in sends_of(track) if s.get("to") in ids]
    if sends:
        out["sends"] = sends
    if track.get("output") in ids:
        out["output"] = ids.index(track["output"])
    if out.get("effects"):
        write_sidechains(song, track.get("effects"), out["effects"])
    return out


def write_sidechains(song, effects, written):
    ids = [t["id"] for t in song.tracks]
    for e, w in zip(effects or [], written):
        w.pop("sidechain", None)
        if e.get("sidechain") in ids:
            w["sidechain"] = ids.index(e["sidechain"])


def read_bus(data, song):
    """A bus from a song file, or None if the line is not one."""
    if not isinstance(data, dict) or data.get("kind") != "bus":
        return None
    n = data.get("bus")
    used = {t.get("bus") for t in buses(song)}
    if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < MAX_BUSES or n in used:
        n = free_number(song)
        if n is None:
            return None
    track = {"id": f"t{song.next_track}", "name": str(data.get("name") or "Bus"), "kind": "bus", "sound": "bus",
             "bus": n, "mute": bool(data.get("mute")), "solo": bool(data.get("solo")), "volume": 0,
             "instrument": None, "effects": [], "items": []}
    song.next_track += 1
    song.tracks.append(track)
    return track


def read_links(song, raw_tracks, raw_song_effects):
    """After every track of a song file is read: sends, outputs and
    sidechains, which name tracks by their place in the file. raw_tracks
    is [(track, its line in the file)] in file order."""
    ids = [t["id"] for t, _raw in raw_tracks]

    def target(value):
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < len(ids):
            return ids[value]
        return None

    for track, raw in raw_tracks:
        sends = []
        for s in raw.get("sends") or [] if isinstance(raw.get("sends"), list) else []:
            if not isinstance(s, dict):
                continue
            to = target(s.get("to"))
            bus = by_id(song, to)
            db = tidy_db(s.get("db", SEND_DEFAULT))
            if bus is None or not is_bus(bus) or bus is track or db is None \
                    or any(x["to"] == to for x in sends):
                continue
            sends.append({"to": to, "db": db, "pre": bool(s.get("pre"))})
        if sends:
            track["sends"] = sends
        to = target(raw.get("output"))
        bus = by_id(song, to)
        if bus is not None and is_bus(bus) and bus is not track and not leads_to(song, bus, track["id"]):
            track["output"] = to
        read_sidechains(track.get("effects"), raw.get("effects"), target, track)
    read_sidechains(song.effects, raw_song_effects, target, None)


def read_sidechains(effects, raw, target, owner):
    if not isinstance(raw, list) or len(raw) != len(effects or []):
        return
    for e, r in zip(effects, raw):
        to = target(r.get("sidechain")) if isinstance(r, dict) else None
        if to and (owner is None or to != owner["id"]):
            e["sidechain"] = to
