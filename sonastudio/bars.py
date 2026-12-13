"""Bars and sections: room for a new part in the middle of a song, bars
taken out, bars of the whole song copied and pasted, and names for the
parts of a song ("Verse", "Chorus"). No window here, so the tests try it
all. Every function that changes the song returns the words to say, and
every change can be undone.

Places are beats from the start of the song (song.py); all of this works
in whole bars, from the first beat of the bar the playhead is in.

Insert bars. Everything from that bar on moves later, on every track, and
the song carries on as before, only later. A loop that began before the
bar and runs across it is cut in two there: what was heard before the bar
stays, what was heard from the bar on moves with the rest. Nothing is lost
and nothing is heard twice.

Delete bars. The bars are taken out on every track and what came after
moves earlier to close the gap. A loop that is only partly inside loses
that part.

Copy bars and Paste bars. So many bars of every track are kept; pasting
makes room at the playhead (as Insert bars does) and puts them there, each
on the track it came from.

A piece of a loop (piece()) is a loop of its own, so everything that
handles loops handles it: it can be copied, pasted and deleted, and an
older Sona Studio plays it. A piece of a loop written as notes has the
notes that begin in it; one that is not a whole number of bars has
"beats" besides "bars". A piece of a recorded loop keeps its file and has
"cut", which says where in the sound it begins:

    {"round": 8, "from": 4}         a loop that follows the tempo: it is 8
                                    beats once round, and this piece
                                    begins 4 beats in
    {"from_seconds": 1.5, "end": true}
                                    a sound played as it is: this piece
                                    begins 1.5 seconds in, and ("end") is
                                    cut off where its "seconds" are over

Sections. song.sections is a list of {"beat", "name"}, in order: each
names the bar it is at, and its section runs to the next one (or to the
end of the song). They are kept in the song file as {"bar", "name"}, only
when there are any. They move with inserted and deleted bars.

What moved. The window keeps things of its own that are places in the
song (the bars marked with [ and ]). After a change here, and after it is
undone or redone, song.moved says how places moved: ("insert", beat,
beats) or ("delete", beat, beats); moved_place() gives a place its new
value.
"""

import copy
import math

from . import automation, chords, markers as marks, meter as meters
from . import tempo as tempos

BEATS_PER_BAR = 4       # a loop's own bars (four-four); the song's follow its time signatures
EPS = 1e-6
DEFAULT_BARS = 8
MOST_BARS = 256         # asked for at a time


def _song():
    from . import song      # (song.py brings this module in: not at the top)
    return song


def loop_beats(loop):
    return loop.get("beats") or loop["bars"] * BEATS_PER_BAR


def is_audio(loop):
    return loop.get("kind") == "audio"


def _m(m):
    return m if m is not None else meters.current()


def bar_start(beat, m=None):
    """The first beat of the bar a beat is in (by the time signatures m,
    or those of the song the window shows)."""
    return float(_m(m).bar_start_of(beat))


def bar_number(beat, m=None):
    return _m(m).bar_of(beat)


def end_bar(song):
    """The number of the song's last bar (0 for an empty song)."""
    return song.meter.bar_of(song.end() - 1e-3) if song.end() > EPS else 0


def bars_of(n):
    return f"{n} bar{'s' if n != 1 else ''}"


def _whole(x):
    """4.0 as 4, so song files stay tidy."""
    return int(round(x)) if abs(x - round(x)) < EPS else x


# ----- a piece of a loop -----

def _follows_tempo(loop):
    """Whether a recorded loop is stretched to the song's tempo and goes
    round (as library.engine_audio decides)."""
    return bool(loop.get("stretch", True) and loop.get("file_bpm") and loop.get("beats"))


def piece(loop, a, b, tempo, at=0.0):
    """The part of a loop from beat a to beat b, counted from the loop's
    start, as a loop of its own. None when nothing is left of it. tempo:
    the song's tempos (tempo.py) or one tempo; at: the beat the loop
    starts on in the song (with tempo changes, how many seconds a beat
    lasts depends on where it is)."""
    total = float(loop_beats(loop))
    a, b = max(0.0, float(a)), min(total, float(b))
    if b - a < EPS:
        return None
    new = copy.deepcopy(loop)
    if a < EPS and b > total - EPS:
        return new
    length = b - a
    if is_audio(loop):
        cut = dict(new.get("cut") or {})
        if _follows_tempo(loop):
            cut.setdefault("round", _whole(total))
            cut["from"] = _whole(float(cut.get("from", 0)) + a)
        else:
            # Played as it is: its place in the sound is counted in
            # seconds, which a change of tempo does not move.
            seconds = float(new.get("seconds") or tempos.span(tempo, at, 0, total))
            first = min(seconds, tempos.span(tempo, at, 0, a))
            last = seconds if b > total - EPS else min(seconds, tempos.span(tempo, at, 0, b))
            if last - first < 0.001:
                return None         # the sound was over before this piece
            cut["from_seconds"] = round(float(cut.get("from_seconds", 0.0)) + first, 6)
            if b <= total - EPS:
                cut["end"] = True
            new["seconds"] = round(last - first, 6)
        new["cut"] = cut
        new["beats"] = _whole(length)
        _keep_fades(new, a > EPS, b <= total - EPS)
        if "bars" in new:
            new["bars"] = length / BEATS_PER_BAR
        return new
    notes = []
    for n in loop.get("notes", []):
        if a - EPS <= n["beat"] < b - EPS:
            m = dict(n)
            m["beat"] = max(0.0, n["beat"] - a)
            m["length"] = min(n["length"], b - n["beat"])     # a note held across the cut ends at it
            notes.append(m)
    new["notes"] = notes
    if loop.get("events"):
        from . import events
        events.put(new, events.sliced(loop["events"], a, b))
    bars = length / BEATS_PER_BAR
    if abs(bars - round(bars)) < EPS and round(bars) >= 1:
        new["bars"] = int(round(bars))
        new.pop("beats", None)
    else:
        new["bars"] = max(1, math.ceil(bars - EPS))
        new["beats"] = _whole(length)
    return new


def _keep_fades(loop, cut_before, cut_after):
    """A piece keeps the fades the person gave the clip (clips.py) only at
    the ends that were the clip's own: the fade in stays with the first
    piece, the fade out with the last."""
    own = loop.get("clip")
    if not isinstance(own, dict):
        return
    if cut_before:
        own.pop("fade_in", None)
        own.pop("fade_in_shape", None)
        own.pop("xfade", None)          # (a crossfade belongs to the clip's start: audioedit.py)
    if cut_after:
        own.pop("fade_out", None)
        own.pop("fade_out_shape", None)
    if not own:
        loop.pop("clip", None)


def engine_clip(clip, item, tempo):
    """What the engine is given for a piece of a recorded loop: where in
    the sound it begins ("offset", in seconds), and that it comes in or
    goes out quickly where it was cut, not at once, so a cut does not
    click. Called last in Song.engine_clip. A sound file may begin a
    moment before its place in the song (the loop's "lead", in seconds):
    a piece cut from further in has none of that."""
    if not clip or "audio" not in clip:
        return clip
    loop = item["loop"]
    cut = loop.get("cut")
    if not isinstance(cut, dict):
        return clip
    audio = clip["audio"]
    length = float(loop_beats(loop))
    if "round" in cut:
        once_round = float(cut["round"])
        begin = float(cut.get("from", 0))
        audio["beats"] = cut["round"]
        if begin > EPS:
            audio["offset"] = begin * 60.0 / tempos.bpm_at(tempo, item["start"])
            audio["into_beats"] = begin         # tempo.split_clip: where each piece begins in the loop
            audio["fade_in"] = True
        if begin + length < once_round - EPS:
            audio["fade_out"] = True
        return clip
    begin = float(cut.get("from_seconds", 0.0))
    end = float(clip["start"]) + float(clip["length"])
    if begin > EPS:
        clip["start"] = item["start"]
        audio["offset"] = float(loop.get("lead") or 0.0) + begin
        audio["fade_in"] = True
    if cut.get("end"):
        end = min(end, item["start"] + min(length, tempos.beats_for(tempo, item["start"], float(loop.get("seconds") or 0.0))))
        audio["fade_out"] = True
    clip["length"] = max(EPS, end - float(clip["start"]))
    return clip


# ----- moving what is in the song -----

def _cut(track, a, b, tempo):
    """The loops of a track between beats a and b: [{"start" (from a),
    "loop"}], pieces where a loop is only partly inside. The track is not
    changed. Also how many were only partly inside."""
    found, partly = [], 0
    for item in track["items"]:
        start, end = item["start"], item["start"] + loop_beats(item["loop"])
        if end <= a + EPS or start >= b - EPS:
            continue
        part = piece(item["loop"], a - start, b - start, tempo, start)
        if part is None:
            continue
        if start < a - EPS or end > b + EPS:
            partly += 1
        found.append(dict(item, start=_whole(max(start, a) - a), loop=part))
    return found, partly


def _make_room(song, at, beats):
    """Everything from beat "at" on moves later by "beats"; a loop that
    runs across "at" is cut in two there. Returns the loops that were cut:
    [(track's name, loop's name)], and whether anything moved."""
    split, moved = [], False
    for track in song.tracks:
        items = []
        for item in track["items"]:
            start, end = item["start"], item["start"] + loop_beats(item["loop"])
            if end <= at + EPS:
                items.append(item)
            elif start >= at - EPS:
                item["start"] = _whole(start + beats)
                items.append(item)
                moved = True
            else:
                first = piece(item["loop"], 0, at - start, song.tempos, start)
                second = piece(item["loop"], at - start, end - start, song.tempos, start)
                if first is not None:
                    items.append(dict(item, loop=first))
                if second is not None:
                    items.append(dict(item, start=_whole(at + beats), loop=second))
                split.append((track["name"], item["loop"]["name"]))
                moved = True
        track["items"] = sorted(items, key=lambda i: i["start"])
    for section in song.sections:
        if section["beat"] >= at - EPS:
            section["beat"] += beats
            moved = True
    # Tempo changes and markers move with what they are at.
    song.tempos.insert(at, beats)
    marks.insert(song, at, beats)
    chords.insert(song, at, beats)          # and the chord track (chords.py)
    automation.shift(song, at, beats)       # automation's points move with the song (automation.py)
    return split, moved


def _joined(items):
    """After bars were taken out: two pieces of one recorded loop that
    now lie one after the other, the second going on in the sound exactly
    where the first stops, are one piece again (and the whole loop, when
    nothing of it is missing). Pieces of loops written as notes are left
    as they are: they play the same either way."""
    out = []
    for item in items:
        last = out[-1] if out else None
        one = _one_piece(last, item) if last is not None else None
        if one is not None:
            out[-1] = one
        else:
            out.append(item)
    return out


def _one_piece(first, second):
    a, b = first["loop"], second["loop"]
    ca, cb = a.get("cut"), b.get("cut")
    if not (is_audio(a) and is_audio(b) and isinstance(ca, dict) and isinstance(cb, dict)):
        return None
    if abs(first["start"] + loop_beats(a) - second["start"]) > EPS:
        return None
    same = all(a.get(k) == b.get(k) for k in ("id", "file", "source", "name", "sound", "stretch"))
    if not same or ("round" in ca) != ("round" in cb):
        return None
    loop = copy.deepcopy(a)
    cut = dict(ca)
    if "round" in ca:
        if ca["round"] != cb["round"] or abs(float(ca.get("from", 0)) + loop_beats(a) - float(cb.get("from", 0))) > EPS:
            return None
        loop["beats"] = _whole(loop_beats(a) + loop_beats(b))
        whole = float(cut.get("from", 0)) < EPS and abs(loop["beats"] - float(cut["round"])) < EPS
    else:
        if not ca.get("end") or abs(float(ca.get("from_seconds", 0)) + float(a.get("seconds") or 0)
                                    - float(cb.get("from_seconds", 0))) > 0.0005:
            return None
        loop["beats"] = _whole(loop_beats(a) + loop_beats(b))
        loop["seconds"] = round(float(a.get("seconds") or 0) + float(b.get("seconds") or 0), 6)
        cut.pop("end", None)
        if cb.get("end"):
            cut["end"] = True
        whole = float(cut.get("from_seconds", 0)) < 0.0005 and not cut.get("end")
    if whole:
        loop.pop("cut", None)
    else:
        loop["cut"] = cut
    if "bars" in loop:
        loop["bars"] = loop["beats"] / BEATS_PER_BAR
    return dict(first, loop=loop)


def _loops_words(count, partly, tracks):
    """'6 loops on 2 tracks'; 'or parts of loops' when some were only
    partly inside."""
    loops = f"{count} loop{'s' if count != 1 else ''}"
    if partly:
        loops += " or parts of loops" if count != 1 else ", a part of it"
    return f"{loops} on {tracks} track{'s' if tracks != 1 else ''}"


def _split_words(split, bar):
    if not split:
        return ""
    if len(split) == 1:
        return f" {split[0][1]} on {split[0][0]} ran across bar {bar} and was cut in two there."
    return f" {len(split)} loops ran across bar {bar} and were cut in two there."


def _note_moved(song, kind, at, beats):
    """Says how places moved with the change just made, for the window and
    for undo and redo (Song.undo)."""
    song.moved = (kind, at, beats)
    if song.undo_stack:
        song.undo_stack[-1][1]["moved"] = (kind, at, beats)


def last_place(song):
    """Where the song ends, counting a section's name after the last loop."""
    return max([song.end()] + [song.meter.bars_from(s["beat"], 1) for s in song.sections])


def insert(song, beat, bars):
    """So many empty bars at the bar of "beat": what was there, on every
    track, moves later."""
    S = _song()
    bars = max(1, min(MOST_BARS, int(bars)))
    m = song.meter
    at = bar_start(beat, m)
    bar = bar_number(at, m)
    sig = m.sig_at_bar(bar)         # the new bars are in the time of the bar they go before
    shift = bars * meters.bar_length(sig)
    if at >= last_place(song) - EPS:
        if not song.end():
            return "The song is empty, so there is nothing to move. Paste a loop first."
        return (f"Bar {bar} is after the end of the song, which ends with bar {end_bar(song)}: there is nothing "
                f"to move. Just paste here.")
    if m.bar_of(last_place(song) - 1e-3) + bars > S.MAX_BARS:
        return f"That would move the end of the song past bar {S.MAX_BARS}, the last there is."
    song.change(f"insert {bars_of(bars)} at bar {bar}")
    split, _moved = _make_room(song, at, shift)
    m.insert(bar, [sig] * bars)
    _note_moved(song, "insert", at, shift)
    return (f"Inserted {bars} empty bar{'s' if bars != 1 else ''} at bar {bar}. What was there now starts at "
            f"bar {bar + bars}.{_split_words(split, bar)}")


def delete(song, beat, bars):
    """So many bars taken out at the bar of "beat", on every track; what
    came after moves earlier."""
    bars = max(1, min(MOST_BARS, int(bars)))
    m = song.meter
    a = bar_start(beat, m)
    bar = bar_number(a, m)
    b = m.bar_start(bar + bars)
    end = last_place(song)
    if a >= end - EPS:
        if not song.end():
            return "The song is empty, so there are no bars to delete."
        return f"There is nothing at bar {bar} to delete: the song ends with bar {end_bar(song)}."
    # No more than there is: the bars after the end are not counted.
    b = min(b, m.ceil_bar(end))
    shift = b - a
    count = m.bar_of(b - 1e-3) - bar + 1
    which = f"bar {bar}" if count == 1 else f"bars {bar} to {bar + count - 1}"
    song.change(f"delete {which}")
    gone, partly, tracks_hit, after = 0, 0, 0, False
    for track in song.tracks:
        items, hit = [], False
        for item in track["items"]:
            start, end_ = item["start"], item["start"] + loop_beats(item["loop"])
            if end_ <= a + EPS:
                items.append(item)
            elif start >= b - EPS:
                item["start"] = _whole(start - shift)
                items.append(item)
                after = True
            else:
                gone += 1
                hit = True
                first = piece(item["loop"], 0, a - start, song.tempos, start) if start < a - EPS else None
                rest = piece(item["loop"], b - start, end_ - start, song.tempos, start) if end_ > b + EPS else None
                if first is not None:
                    items.append(dict(item, loop=first))
                if rest is not None:
                    items.append(dict(item, start=_whole(a), loop=rest))
                    after = True
                partly += 1 if (first is not None or rest is not None) else 0
        track["items"] = _joined(sorted(items, key=lambda i: i["start"]))
        tracks_hit += 1 if hit else 0
    names = _delete_sections(song, a, b, end)
    song.tempos.delete(a, b)        # the tempo after the gap stays as it was (tempo.py)
    marks.delete(song, a, b)
    chords.delete(song, a, b)
    automation.shift(song, a, -shift)       # and automation's points (automation.py)
    m.delete(bar, count)            # the bars after keep their own time signatures
    _note_moved(song, "delete", a, shift)
    them = "them" if count != 1 else "it"
    if gone:
        what = f" with what was in {them}: {_loops_words(gone, partly, tracks_hit)}"
    else:
        what = ", which were empty" if count != 1 else ", which was empty"
    words = f"Deleted {which}{what}."
    if names:
        words += (f" The section {names[0]} went with {them}." if len(names) == 1
                  else f" The sections {', '.join(names[:-1])} and {names[-1]} went with {them}.")
    if after:
        words += f" What came after now starts at bar {bar}."
    return words


def _delete_sections(song, a, b, old_end):
    """Section names when the beats from a to b are taken out of a song
    that ended at old_end. Those after move earlier. One inside goes,
    unless its section runs on past b: then its name moves to a, where
    what is left of it begins now. Returns the names that went."""
    inside = [s for s in song.sections if a - EPS <= s["beat"] < b - EPS]
    at_b = any(abs(s["beat"] - b) < EPS for s in song.sections)
    runs_on = bool(inside) and not at_b and old_end > b + EPS
    kept, gone = [], []
    for s in song.sections:
        if s["beat"] < a - EPS:
            kept.append(s)
        elif s["beat"] >= b - EPS:
            s["beat"] -= b - a
            kept.append(s)
        elif runs_on and s is inside[-1]:
            s["beat"] = a
            kept.append(s)
        else:
            gone.append(s["name"])
    kept.sort(key=lambda s: s["beat"])
    # Where the song closes up: a section that goes on there under the
    # name of the one before it is that section going on, not a new one.
    here = next((s for s in kept if abs(s["beat"] - a) < EPS), None)
    before = [s for s in kept if s["beat"] < a - EPS]
    if here is not None and before and before[-1]["name"] == here["name"]:
        kept.remove(here)
    song.sections = kept
    return gone


# ----- copying bars of the whole song -----

def copy_bars(song, beat, bars):
    """So many bars of every track, from the bar of "beat". Returns (what
    was copied, or None when the bars are empty; words to say)."""
    bars = max(1, min(MOST_BARS, int(bars)))
    m = song.meter
    a = bar_start(beat, m)
    bar = bar_number(a, m)
    b = m.bar_start(bar + bars)
    which = f"bar {bar}" if bars == 1 else f"bars {bar} to {bar + bars - 1}"
    tracks, loops_n, partly = [], 0, 0
    for track in song.tracks:
        items, cut_n = _cut(track, a, b, song.tempos)
        if items:
            loops_n += len(items)
            partly += cut_n
            # (What the track is like goes along: if it is gone when the
            # bars are pasted, it is made again as it was.)
            tracks.append({"id": track["id"], "name": track["name"], "sound": track["sound"], "items": items,
                           "settings": {k: copy.deepcopy(v) for k, v in track.items()
                                        if k not in ("id", "name", "sound", "items", "mute", "solo")}})
    sections = [{"beat": s["beat"] - a, "name": s["name"]} for s in song.sections if a - EPS <= s["beat"] < b - EPS]
    if not tracks:
        return None, f"{which[0].upper() + which[1:]} {'is' if bars == 1 else 'are'} empty, so nothing was copied."
    clip = {"beats": b - a, "bars": bars, "from_bar": bar, "tracks": tracks, "sections": sections,
            "meter": [meters.as_list(sig) for sig in m.sigs(bar, bars)]}      # each bar keeps its time signature
    # The tempo they were played at, and its changes, and the markers in them.
    clip["tempo"], clip["tempo_changes"] = song.tempos.cut(a, b)
    clip["markers"] = [{"beat": mk["beat"] - a, "name": mk["name"]} for mk in song.markers
                       if a - EPS <= mk["beat"] < b - EPS]
    clip["chords"] = chords.cut(song, a, b)          # the chords sounding in them (chords.py)
    return clip, f"Copied {which}: {_loops_words(loops_n, partly, len(tracks))}."


def clip_words(clip):
    """'8 bars, copied from bar 17'."""
    return f"{bars_of(clip['bars'])}, copied from bar {clip['from_bar']}"


def paste_bars(song, clip, beat):
    """Puts copied bars in at the bar of "beat": what was there moves
    later to make room, and each track's bars go on the track they came
    from (a track that is gone is made again)."""
    S = _song()
    m = song.meter
    at, shift = bar_start(beat, m), clip["beats"]
    bar, bars = bar_number(at, m), clip["bars"]
    if m.bar_of(max(last_place(song), at) - 1e-3) + bars > S.MAX_BARS:
        return f"That would move the end of the song past bar {S.MAX_BARS}, the last there is."
    which = f"bar {bar}" if bars == 1 else f"bars {bar} to {bar + bars - 1}"
    # The section these bars interrupt goes on after them under its name.
    before = section_at(song, at - EPS) if at > 0 else None
    cuts_section = (before is not None and bool(clip["sections"]) and at < last_place(song) - EPS
                    and not any(abs(s["beat"] - at) < EPS for s in song.sections)
                    and clip["sections"][-1]["name"] != before["name"])
    song.change(f"paste {bars_of(bars)} at bar {bar}")
    tempo_here = song.tempos.bpm_at(at)
    split, moved = _make_room(song, at, shift)
    _paste_tempo(song, clip, at, shift, tempo_here, at + shift < last_place(song) - EPS)
    for mk in clip.get("markers") or []:
        marks.put(song, at + mk["beat"], mk["name"])
    chords.paste(song, clip.get("chords"), at, shift)
    sigs = [meters.valid(s) for s in clip.get("meter") or []]
    if len(sigs) != bars or None in sigs:
        sigs = [meters.DEFAULT] * bars            # (copied by a Sona Studio before time signatures)
    m.insert(bar, sigs)
    _note_moved(song, "insert", at, shift)
    made = []
    for source in clip["tracks"]:
        track = next((t for t in song.tracks if t["id"] == source["id"]), None)
        if track is None:
            # As it was when the bars were copied: its sound, its volume,
            # its place between left and right, its effects.
            track = song.new_track(source["sound"])
            track.update(copy.deepcopy(source.get("settings") or {}))
            for effect in track.get("effects") or []:
                effect["uid"] = f"e{song.next_effect}"
                song.next_effect += 1
            names = {t["name"] for t in song.tracks if t is not track}
            name, n = source["name"], 2
            while name in names:
                name = f"{source['name']} {n}"
                n += 1
            track["name"] = name
            made.append(name)
        for item in source["items"]:
            track["items"].append(dict(copy.deepcopy(item), start=_whole(at + item["start"])))
        track["items"].sort(key=lambda i: i["start"])
    for s in clip["sections"]:
        song.sections.append({"beat": at + s["beat"], "name": s["name"]})
    if cuts_section:
        song.sections.append({"beat": at + shift, "name": before["name"]})
    song.sections.sort(key=lambda s: s["beat"])
    words = f"Pasted {bars_of(bars)} at bar {bar}: {which}."
    if moved:
        words += f" What was there now starts at bar {bar + bars}."
    words += _split_words(split, bar)
    if made:
        words += (f" {made[0]} is a new track: the one these bars came from is gone." if len(made) == 1
                  else f" {len(made)} new tracks were made: the ones these bars came from are gone.")
    return words


def _paste_tempo(song, clip, at, shift, tempo_here, more_after):
    """Pasted bars keep the tempo they had: a change to it where they
    begin (when it is not the tempo there), their own changes, and after
    them a change back to the tempo that was at the playhead, when the
    song goes on there."""
    own = clip.get("tempo")
    changes = clip.get("tempo_changes") or []
    if own is None or (not changes and abs(float(own) - tempo_here) < 0.005):
        return
    ramp = song.tempos.ramp_at(at - EPS) if at > EPS else None
    if abs(float(own) - song.tempos.bpm_at(at)) > 0.005 or ramp is not None:
        song.tempos.put(at, own)
    for c in changes:
        song.tempos.put(at + c["beat"], c["bpm"], c.get("ramp") or 0)
    if more_after and abs(song.tempos.bpm_at(at + shift) - tempo_here) > 0.005 \
            and song.tempos.change_at(at + shift) is None:
        song.tempos.put(at + shift, tempo_here)


# ----- how places moved -----

def moved_place(moved, beat):
    """Where a place in the song is after bars were inserted or deleted.
    A place inside deleted bars is where they were."""
    kind, at, beats = moved
    if kind == "insert":
        return beat + beats if beat >= at - EPS else beat
    if beat <= at + EPS:
        return beat
    return max(at, beat - beats)


def moved_range(moved, a, b):
    """A range of bars (the ones marked with [ and ]) after bars were
    inserted or deleted; None when nothing is left of it. A range that
    bars were inserted into grows by them."""
    kind, at, beats = moved
    if kind == "insert":
        new_a = a + beats if a >= at - EPS else a
        new_b = b + beats if b > at + EPS else b
    else:
        new_a, new_b = moved_place(moved, a), moved_place(moved, b)
    return (new_a, new_b) if new_b - new_a > EPS else None


def undone(moved):
    """The move that puts things back."""
    kind, at, beats = moved
    return ("delete" if kind == "insert" else "insert", at, beats)


def carry(song, snap, now, back):
    """Song.undo and Song.redo: "snap" is what the song goes back (or on)
    to, "now" what is kept to come back from. The note of how places moved
    goes along, and song.moved says how they move this time."""
    moved = snap.get("moved")
    if moved is None:
        song.moved = None
        return
    now["moved"] = moved
    song.moved = undone(tuple(moved)) if back else tuple(moved)


# ----- sections -----

def section_at(song, beat):
    """The section a place is in: the last name at or before it."""
    found = None
    for s in song.sections:
        if s["beat"] <= beat + EPS:
            found = s
    return found


def section_end(song, section):
    """Where a section ends: where the next one starts, or the end of the
    song."""
    later = [s["beat"] for s in song.sections if s["beat"] > section["beat"] + EPS]
    return min(later) if later else max(song.end(), song.meter.bars_from(section["beat"], 1))


def section_words(song, section):
    """'Chorus: bars 17 to 24'."""
    S = _song()
    end = song.meter.ceil_bar(section_end(song, section))
    return f"{section['name']}: {S.bars_words(section['beat'], end, song.meter)}"


def name_section(song, beat, name):
    """Names the bar of "beat": a section starts there. No name takes the
    name away."""
    at = bar_start(beat, song.meter)
    bar = bar_number(at, song.meter)
    name = " ".join(str(name or "").split())[:60]
    had = next((s for s in song.sections if abs(s["beat"] - at) < EPS), None)
    if not name:
        if had is None:
            return f"Bar {bar} has no name."
        song.change(f"take the name {had['name']} from bar {bar}")
        song.sections = [s for s in song.sections if abs(s["beat"] - at) >= EPS]
        return f"Bar {bar} is no longer the start of {had['name']}."
    if had is not None and had["name"] == name:
        return f"Bar {bar} is already the start of {name}."
    if had is not None:
        song.change(f"name bar {bar} {name}, not {had['name']}")
        old = had["name"]
        song.sections = [dict(s, name=name) if abs(s["beat"] - at) < EPS else s for s in song.sections]
        return f"{old}, from bar {bar}, is now called {name}."
    song.change(f"name bar {bar} {name}")
    song.sections = sorted(song.sections + [{"beat": at, "name": name}], key=lambda s: s["beat"])
    return f"{name} starts at bar {bar}."


def next_section(song, beat, direction):
    """The section after the place (direction 1) or the one whose start is
    before it (-1): (its beat, its words), or (None, why not)."""
    if not song.sections:
        return None, "No sections are named yet. Control+H names the bar at the playhead."
    if direction > 0:
        later = [s for s in song.sections if s["beat"] > beat + EPS]
        if not later:
            return None, "There is no section after this one."
        section = later[0]
    else:
        earlier = [s for s in song.sections if s["beat"] < beat - EPS]
        if not earlier:
            return None, "There is no section before this one."
        section = earlier[-1]
    return section["beat"], f"{section['name']}, bar {bar_number(section['beat'], song.meter)}"


def entered(song, old_beat, new_beat):
    """The name of the section the playhead came into, going from one
    place to another; None when it is still in the same one (or in none)."""
    now = section_at(song, new_beat)
    if now is None:
        return None
    was = section_at(song, old_beat) if old_beat is not None else None
    if was is not None and abs(was["beat"] - now["beat"]) < EPS:
        return None
    return now["name"]


def read_sections(data, m=None):
    """Sections from a song file: [{"bar", "name"}], placed by the song's
    time signatures m (read first)."""
    S = _song()
    out, seen = [], set()
    for s in data if isinstance(data, list) else []:
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not s["name"].strip():
            continue
        bar = s.get("bar")
        if isinstance(bar, bool) or not isinstance(bar, int) or not 1 <= bar <= S.MAX_BARS or bar in seen:
            continue
        seen.add(bar)
        out.append({"beat": float(_m(m).bar_start(bar)) if m is not None else float((bar - 1) * BEATS_PER_BAR),
                    "name": " ".join(s["name"].split())[:60]})
    return sorted(out, key=lambda s: s["beat"])


def write_sections(sections, m=None):
    return [{"bar": bar_number(s["beat"], m) if m is not None else int(math.floor(s["beat"] / BEATS_PER_BAR + EPS)) + 1,
             "name": s["name"]} for s in sections]
