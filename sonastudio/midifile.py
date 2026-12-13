"""Standard MIDI Files (.mid): reading one, writing one, and turning one
into tracks of a song and a song into one. No window here, so the tests
can try it all.

Reading. read() takes the file apart into its tracks and their events,
exactly as they are written (formats 0, 1 and 2; running status; a note-on
with no velocity as a note-off; tempo, time signature, key and name
events; the other events are passed over). parse() makes of that what a
song needs: the notes of each MIDI track, or of each channel when a track
holds several (format 0 always does), with their places in beats; the
instrument of each (its General MIDI program); the first tempo, and how
often the file changes it, and every change ("tempo_map"); the key; the
time signatures; the markers. A note held by the pedal lasts until the
pedal comes up, as when notes are recorded.

Tempo changes. A MIDI file has no gradual changes, only changes at once:
a song's gradual change is written as its steps, four to a beat
(tempo.py), and a run of three or more changes evenly apart, going in a
straight line from the tempo before them, is read back as one gradual
change. So a song written and read back has the same changes; a file
from elsewhere keeps its changes as they are. Markers are marker events
(FF 06) both ways; cue points (FF 07) are read as markers too.

Into a song. into_song() gives each of those a track of its own with one
part holding its notes: channel 10 a drum track with Sona Studio's drum
kit, the others the instrument the file asks for from the General MIDI
Synth when that plugin is there, else the nearest of Sona Studio's own
sounds. A part's notes are real notes, so they do not follow the song's
key; their places are beats, so they follow its tempo.

Out of a song. from_song() writes one MIDI track for each track of the
song that has notes and can be heard: Sona Studio's own loops as they
sound in the song's key, parts, each moved by its track's octave; the
tempo and the key; a General MIDI program for each track; drums on
channel 10. Tracks of recorded sound have no notes and are left out.
"""

import math
import os
import struct

from . import loops, markers as marks, meter as meters, octave, parts, sounds
from . import tempo as tempos
from . import words as musical
from .song import MAX_BARS, TRACK_VOLUME, bar_of, is_audio

DIVISION = 480              # ticks to a quarter note in the files written here
MAX_TRACKS = 32             # tracks taken from one file
DRUM_CHANNEL = 10

# How much louder or softer the General MIDI Synth is played. As it comes:
# measured in the engine the way the Sounds window measures a sound, 25 of
# its instruments were between 7 dB softer and 9 dB louder than the sounds
# of Sona Studio they stand in for, and in the middle the same (-0.2 dB).
# One gain for all of them keeps the balance the file's maker heard.
GM_GAIN_DB = 0.0

# The General MIDI families (eight programs each), and the one of Sona
# Studio's own sounds nearest to each: what plays a track when the General
# MIDI Synth is not on the computer, and which loops belong on the track.
FAMILY_SOUNDS = ["electric-piano", "bells", "organ", "pluck", "electric-bass", "warm-pad", "warm-pad", "lead",
                 "lead", "lead", "lead", "warm-pad", "warm-pad", "pluck", "bells", "pluck"]

# And back: the General MIDI program nearest to each of Sona Studio's own
# sounds, for a track that plays one of them (or a sound of another kind).
SOUND_PROGRAMS = {"electric-bass": 33, "synth-bass": 38, "electric-piano": 4, "organ": 16, "warm-pad": 89,
                  "pluck": 46, "lead": 80, "bells": 14}

# General MIDI drums that Sona Studio's drum kit has no sound for, and the
# drum of the kit nearest to each.
DRUM_NEAREST = {
    27: 37, 28: 39, 31: 37, 32: 37, 33: 37, 34: 51, 35: 36, 40: 38, 41: 45, 43: 45, 44: 42, 47: 45, 50: 48,
    52: 49, 53: 51, 54: 70, 55: 49, 56: 37, 57: 49, 58: 70, 59: 51, 60: 48, 61: 45, 62: 48, 63: 48, 64: 45,
    65: 48, 66: 45, 67: 37, 68: 37, 69: 70, 73: 70, 74: 70, 75: 37, 76: 37, 77: 37, 80: 42, 81: 46, 82: 70,
}


class NotMidi(ValueError):
    """The file is not a MIDI file Sona Studio can read; str() says why
    in plain words."""


# ----- reading the file as it is written -----

def _number(data, pos):
    """A number of variable length; returns (the number, where it ends)."""
    value = 0
    for _ in range(4):
        if pos >= len(data):
            raise NotMidi("It ends in the middle of something: it is damaged.")
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, pos
    raise NotMidi("It is damaged.")


def _text(raw):
    raw = raw.replace(b"\x00", b"")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return " ".join(text.split())


def _track(data):
    """The events of one track: [(tick, kind, ...)]. Kinds: "on" (channel
    1 to 16, pitch, velocity), "off" (channel, pitch), "program" (channel,
    program), "control" (channel, number, value), "tempo" (microseconds a
    quarter note), "time" (numerator, denominator), "key" (sharps: -7 to
    7, minor), "name" (text), "instrument" (text)."""
    events = []
    pos, tick, status = 0, 0, 0
    while pos < len(data):
        delta, pos = _number(data, pos)
        tick += delta
        if pos >= len(data):
            break
        byte = data[pos]
        if byte == 0xFF:                    # a meta event
            if pos + 1 >= len(data):
                break
            kind = data[pos + 1]
            length, pos = _number(data, pos + 2)
            body = data[pos:pos + length]
            pos += length
            if kind == 0x2F:
                break                       # the end of the track
            if kind == 0x51 and len(body) == 3:
                events.append((tick, "tempo", int.from_bytes(body, "big")))
            elif kind == 0x58 and len(body) >= 2:
                events.append((tick, "time", body[0], 2 ** min(body[1], 6)))
            elif kind == 0x59 and len(body) >= 2:
                sharps = body[0] - 256 if body[0] > 127 else body[0]
                events.append((tick, "key", max(-7, min(7, sharps)), body[1] == 1))
            elif kind == 0x03:
                events.append((tick, "name", _text(body)))
            elif kind == 0x04:
                events.append((tick, "instrument", _text(body)))
            elif kind in (0x06, 0x07):
                events.append((tick, "marker", _text(body)))
            continue
        if byte in (0xF0, 0xF7):            # system exclusive: passed over
            length, pos = _number(data, pos + 1)
            pos += length
            continue
        if byte & 0x80:
            status = byte
            pos += 1
        elif not status:
            raise NotMidi("It is damaged.")
        # (else: running status, the same kind of event as the one before)
        kind, channel = status & 0xF0, (status & 0x0F) + 1
        if kind == 0xF0:
            # System messages do not belong in a file; what they would hold is passed over.
            pos += {0xF1: 1, 0xF2: 2, 0xF3: 1}.get(status, 0)
            status = 0
            continue
        need = 1 if kind in (0xC0, 0xD0) else 2
        if pos + need > len(data):
            break
        a = data[pos] & 0x7F
        b = data[pos + 1] & 0x7F if need == 2 else 0
        pos += need
        if kind == 0x90 and b > 0:
            events.append((tick, "on", channel, a, b))
        elif kind in (0x80, 0x90):
            events.append((tick, "off", channel, a))
        elif kind == 0xC0:
            events.append((tick, "program", channel, a))
        elif kind == 0xB0:
            events.append((tick, "control", channel, a, b))
        elif kind == 0xE0:
            events.append((tick, "bend", channel, ((b << 7) | a) - 8192))
    return events


def _events_of(events, to_beat):
    """A track's controllers, pitch bends and program changes, by channel,
    as a part keeps them (events.py). The first program of a channel is
    its instrument and its first volume the track's volume, so neither is
    one; the sustain pedal is already in the lengths of the notes
    (_notes_of); bank changes and channel messages are passed over."""
    out, programmed, volumed = {}, set(), set()
    for event in events:
        tick, kind = event[0], event[1]
        if kind == "program":
            channel = event[2]
            if channel not in programmed:
                programmed.add(channel)
                continue
            out.setdefault(channel, []).append({"kind": "program", "beat": to_beat(tick), "value": event[3]})
        elif kind == "control":
            channel, number, value = event[2], event[3], event[4]
            if number in (0, 32, 64) or number >= 120:
                continue
            if number == 7 and channel not in volumed:
                volumed.add(channel)
                continue
            out.setdefault(channel, []).append({"kind": "cc", "beat": to_beat(tick), "number": number,
                                                "value": value})
        elif kind == "bend":
            out.setdefault(event[2], []).append({"kind": "bend", "beat": to_beat(tick), "value": event[3]})
    return out


def read(data):
    """A MIDI file's bytes as {"format", "division" (ticks to a quarter
    note; None when the file counts in parts of a second), "per_second"
    (ticks to a second, then), "tracks": [events]}. NotMidi when it is
    not one."""
    start = data.find(b"MThd", 0, 64)       # (some files have a wrapper around them)
    if start < 0 or len(data) < start + 14:
        raise NotMidi("It is not a MIDI file.")
    length, fmt, _count, division = struct.unpack(">IHHH", data[start + 4:start + 14])
    if fmt > 2 or length < 6:
        raise NotMidi("It is a kind of MIDI file Sona Studio does not read.")
    out = {"format": fmt, "division": division, "per_second": None, "tracks": []}
    if division & 0x8000:
        frames = 256 - (division >> 8)
        out["division"], out["per_second"] = None, max(1, frames * (division & 0xFF))
    elif division == 0:
        raise NotMidi("It is damaged.")
    pos = start + 8 + length
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], struct.unpack(">I", data[pos + 4:pos + 8])[0]
        pos += 8
        if tag == b"MTrk":
            out["tracks"].append(_track(data[pos:pos + size]))
        pos += size
    if not out["tracks"]:
        raise NotMidi("It has no tracks: it is damaged.")
    return out


# ----- what a song needs of it -----

def key_of(sharps, minor):
    """The key a key signature means, as the song has it: (root, mode)."""
    root = (sharps * 7) % 12
    return ((root + 9) % 12, "minor") if minor else (root, "major")


def _notes_of(events, to_beat):
    """The notes of one track, by channel: {channel: [note]}. A note held
    by the pedal lasts until the pedal comes up."""
    out, down, pedalled, pedal = {}, {}, {}, set()
    last = 0

    def keep(channel, pitch, began, velocity, end):
        start, stop = to_beat(began), to_beat(max(end, began))
        out.setdefault(channel, []).append({"pitch": pitch, "beat": start, "length": max(stop - start, 0.0),
                                            "velocity": velocity})

    for event in events:
        tick, kind = event[0], event[1]
        last = max(last, tick)
        if kind == "on":
            _t, _k, channel, pitch, velocity = event
            for began, vel in pedalled.pop((channel, pitch), []):
                keep(channel, pitch, began, vel, tick)      # struck again: the pedal's note ends here
            down.setdefault((channel, pitch), []).append((tick, velocity))
            out.setdefault(channel, [])
        elif kind == "off":
            _t, _k, channel, pitch = event
            held = down.get((channel, pitch))
            if held:
                began, velocity = held.pop(0)
                if channel in pedal:
                    pedalled.setdefault((channel, pitch), []).append((began, velocity))
                else:
                    keep(channel, pitch, began, velocity, tick)
        elif kind == "control" and event[3] == 64:
            channel = event[2]
            if event[4] >= 64:
                pedal.add(channel)
            elif channel in pedal:
                pedal.discard(channel)
                for (ch, pitch) in [k for k in pedalled if k[0] == channel]:
                    for began, velocity in pedalled.pop((ch, pitch)):
                        keep(ch, pitch, began, velocity, tick)
    # What was never let go ends with the track.
    for held in (down, pedalled):
        for (channel, pitch), notes in held.items():
            for began, velocity in notes:
                keep(channel, pitch, began, velocity, last)
    for notes in out.values():
        notes.sort(key=lambda n: (n["beat"], n["pitch"]))
    return out


def parse(data):
    """What a MIDI file holds, for a song:

        {"format", "name" (the piece's, or ""), "tempo" (its first, beats
         a minute, or None when it gives none), "tempo_changes" (how often
         it goes to another one after that), "signatures" (every time
         signature in it, [(4, 4)]), "key" ((root, mode) or None),
         "parts": [{"name", "channel", "program" (0 to 127, or None),
         "drums", "volume" (0 to 127 or None), "notes"}], "beats" (where
         its last note ends), "notes" (how many)}

    Places and lengths are in beats (quarter notes). NotMidi when the
    file can't be read."""
    if not isinstance(data, (bytes, bytearray)):
        raise NotMidi("It is not a MIDI file.")
    midi = read(bytes(data))
    if midi["division"]:
        division = midi["division"]

        def to_beat(tick):
            return tick / division
    else:
        per_beat = midi["per_second"] / 2.0     # counted in seconds: taken at 120 beats a minute

        def to_beat(tick):
            return tick / per_beat

    tempos, signatures, key, programs, volumes = [], [], None, {}, {}
    markers = []
    times = {}                  # tick -> the time signature that begins there
    for events in midi["tracks"]:
        for event in events:
            if event[1] == "tempo" and event[2] > 0:
                tempos.append((event[0], 60000000.0 / event[2]))
            elif event[1] == "marker" and event[2]:
                markers.append((to_beat(event[0]), event[2]))
            elif event[1] == "time":
                if (event[2], event[3]) not in signatures:
                    signatures.append((event[2], event[3]))
                times.setdefault(event[0], (event[2], event[3]))
            elif event[1] == "key" and key is None:
                key = key_of(event[2], event[3])
            elif event[1] == "program":
                programs.setdefault(event[2], event[3])
            elif event[1] == "control" and event[3] == 7:
                volumes.setdefault(event[2], event[4])
    tempos.sort(key=lambda t: t[0])
    tempo_map = []
    if midi["division"] is None:
        first, changes = 120.0, 0
    else:
        tempo_map = [(to_beat(t), bpm) for t, bpm in tempos]
        first, changes = (tempos[0][1] if tempos else None), 0
        now = first
        for _tick, bpm in tempos[1:]:
            if abs(bpm - now) > 0.01:
                changes += 1
                now = bpm

    out_parts, piece = [], ""
    for index, events in enumerate(midi["tracks"]):
        name = next((e[2] for e in events if e[1] == "name" and e[2]), "")
        by_channel = _notes_of(events, to_beat)
        by_channel = {ch: notes for ch, notes in by_channel.items() if notes}
        others = _events_of(events, to_beat)
        if not by_channel:
            if index == 0:
                piece = name                # a track of tempo and names: the piece's name
            continue
        if midi["format"] == 0:
            piece, name = name, ""          # (the one track's name is the piece's)
        own_programs = {}
        own_volumes = {}
        for event in events:
            if event[1] == "program":
                own_programs.setdefault(event[2], event[3])
            elif event[1] == "control" and event[3] == 7:
                own_volumes.setdefault(event[2], event[4])
        for channel in sorted(by_channel, key=lambda ch: by_channel[ch][0]["beat"]):
            out_parts.append({
                "name": name if len(by_channel) == 1 else "",
                "channel": channel,
                "program": own_programs.get(channel, programs.get(channel)),
                "drums": channel == DRUM_CHANNEL,
                "volume": own_volumes.get(channel, volumes.get(channel)),
                "notes": by_channel[channel],
                "events": others.get(channel, []),
            })
    end = max((n["beat"] + n["length"] for p in out_parts for n in p["notes"]), default=0.0)
    return {"format": midi["format"], "name": piece, "tempo": first, "tempo_changes": changes,
            "tempo_map": tempo_map, "markers": sorted(markers, key=lambda m: m[0]),
            "signatures": signatures or [(4, 4)], "meter": meter_of(times, to_beat), "key": key,
            "parts": out_parts, "beats": end, "notes": sum(len(p["notes"]) for p in out_parts)}


def meter_of(times, to_beat):
    """The file's time signatures as a song's: [(bar, (num, den))], from
    {tick: (num, den)}. A change the file puts in the middle of a bar
    begins with the next bar; one Sona Studio can't count (a bar of 17,
    or over 32) is left out."""
    m = meters.Meter()
    for tick in sorted(times):
        sig = meters.valid(times[tick])
        if sig is None:
            continue
        beat = to_beat(tick)
        bar = m.bar_of(beat)
        if not m.on_bar_line(beat):
            bar += 1
        m.set_from(bar, sig)
    return list(m.changes)


def load(path):
    """parse() of a file; NotMidi (with plain words) when it can't be
    read or is not a MIDI file."""
    try:
        with open(path, "rb") as f:
            data = f.read(64 * 1024 * 1024)
    except OSError as e:
        raise NotMidi(f"It could not be read: {e.strerror}.") from e
    try:
        return parse(data)
    except NotMidi:
        raise
    except (ValueError, IndexError, struct.error, OverflowError) as e:
        raise NotMidi("It is damaged.") from e


# ----- into a song -----

def song_tempo(midi):
    """The file's first tempo as a song can have it (20 to 400, to a
    hundredth); None when the file gives none."""
    if midi.get("tempo") is None:
        return None
    return tempos.tidy(midi["tempo"])


def changes_of(tempo_map):
    """The file's tempo events [(beat, bpm)] as a song's changes
    (tempo.py): the first is the song's tempo; a run of three or more
    evenly apart (a beat apart at most) that goes in a straight line from
    the tempo before it is one gradual change. Returns (first, changes)."""
    events = {}
    for beat, bpm in tempo_map:
        events[round(beat, 6)] = bpm            # two at one place: the last
    ordered = sorted(events.items())
    if not ordered:
        return None, []
    first = ordered[0][1] if ordered[0][0] < 1e-6 else None
    rest = ordered[1:] if first is not None else ordered
    now = first if first is not None else 120.0
    clean = []
    for beat, bpm in rest:
        if abs(bpm - now) > 0.005:
            clean.append((beat, bpm))
            now = bpm
    now = first if first is not None else 120.0
    out, i = [], 0
    tol = 0.02
    while i < len(clean):
        best = 0
        if i + 2 < len(clean):
            d = clean[i + 1][0] - clean[i][0]
            b = clean[i + 1][1] - clean[i][1]
            a = clean[i][1]
            if 0 < d <= 1.0 + 1e-6 and abs((a - b / 2) - now) < tol + abs(b) * 0.01:
                n = 2
                while (i + n < len(clean) and abs(clean[i + n][0] - (clean[i][0] + n * d)) < 1e-4
                       and abs(clean[i + n][1] - (a + b * n)) < tol):
                    n += 1
                if n >= 3:
                    best = n
        if best:
            d = clean[i + 1][0] - clean[i][0]
            a, b = clean[i][1], clean[i + 1][1] - clean[i][1]
            target = a + b * best - b / 2
            end = clean[i][0] + best * d
            out.append({"beat": clean[i][0], "bpm": tempos.tidy(target), "ramp": round(best * d, 6)})
            now = target
            i += best
            if i < len(clean) and abs(clean[i][0] - end) < 1e-4 and abs(clean[i][1] - target) < tol + abs(b):
                i += 1                  # where the gradual change is over: its own tempo, already said
            continue
        out.append({"beat": clean[i][0], "bpm": tempos.tidy(clean[i][1])})
        now = clean[i][1]
        i += 1
    return first, out


def sound_for(program, drums=False):
    """The one of Sona Studio's own sounds nearest to a General MIDI
    program."""
    if drums:
        return "drums"
    program = max(0, min(127, int(program or 0)))
    if program in (38, 39, 87):
        return "synth-bass"
    return FAMILY_SOUNDS[program // 8]


def drum_note(pitch):
    """The drum of Sona Studio's kit for a General MIDI drum note."""
    return DRUM_NEAREST.get(pitch, pitch)


def _volumes(found):
    """Each part's volume in the file (0 to 127, None: not given) as a
    track's volume: the loudest is normal volume, the others as much
    quieter as the file has them."""
    given = [v for v in found if v is not None]
    top = max(given, default=0)
    out = []
    for v in found:
        if v is None or top <= 0:
            out.append(0)
        elif v <= 0:
            out.append(TRACK_VOLUME[0])
        else:
            out.append(max(TRACK_VOLUME[0], min(0, int(round(40 * math.log10(v / top))))))
    return out


def into_song(song, midi, at_beat, file_name, gm=True, take_tempo=False, take_key=False, take_meter=None):
    """Puts what parse() gave into the song, from the bar "at_beat" is in:
    a new track for each part of the file, with one part on it. gm: the
    General MIDI Synth is on this computer. take_tempo, take_key,
    take_meter: the song takes the file's tempo, key and time signatures
    (as when it was empty; take_meter is take_key unless given). One thing
    to undo. Returns (the index of the first new track or None, the words
    to say)."""
    title = os.path.splitext(file_name)[0] or "MIDI file"
    if not midi["parts"]:
        return None, f"{file_name} has no notes, so nothing was imported."
    m = song.meter
    start = m.bar_start_of(at_beat)
    if m.bar_of(start) >= MAX_BARS:
        return None, "That is the last bar: there is no room to import anything."
    if take_meter is None:
        take_meter = take_key
    taken = midi["parts"][:MAX_TRACKS]
    said = []
    cut = False

    song.change(f"import {file_name}")
    tempo = song_tempo(midi)
    file_changes = changes_of(midi.get("tempo_map") or [])[1]
    if take_tempo and tempo is not None:
        song.tempos.set([c for c in song.tempos.changes if c["beat"] < start - 1e-6]
                        + [dict(c, beat=c["beat"] + start) for c in file_changes if start + c["beat"] < song.limit()],
                        first=tempo if start < 1e-6 else None)
        if start > 1e-6 and abs(song.tempos.bpm_at(start) - tempo) > 0.005:
            song.tempos.put(start, tempo)
        if abs(tempo - midi["tempo"]) >= 0.01:
            way = "faster" if midi["tempo"] > tempo else "slower"
            said.append(f"The file's tempo, {midi['tempo']:.0f}, is {way} than Sona Studio goes: it plays at "
                        f"{tempos.number(tempo)}.")
    if take_key and midi.get("key"):
        song.root, song.mode = midi["key"]
    file_meter = midi.get("meter") or [(1, meters.DEFAULT)]
    took_meter = False
    if take_meter and file_meter != [(1, meters.DEFAULT)]:
        first_bar_here = m.bar_of(start)
        for bar, sig in file_meter:
            m.set_from(first_bar_here + bar - 1, sig)
        start = m.bar_start(first_bar_here)
        took_meter = True
    limit = song.limit()
    first_index = len(song.tracks)
    volumes = _volumes([p["volume"] for p in taken])
    count, first_bar, last_bar = 0, None, None
    for part, volume in zip(taken, volumes):
        notes = []
        for n in part["notes"]:
            if start + n["beat"] >= limit - parts.SHORTEST:
                cut = True
                continue
            length = min(n["length"], limit - start - n["beat"])
            pitch = drum_note(n["pitch"]) if part["drums"] else n["pitch"]
            notes.append({"pitch": pitch, "beat": n["beat"], "length": length, "velocity": n["velocity"]})
        if not notes:
            continue
        program = max(0, min(127, int(part["program"] or 0)))
        sound = sound_for(program, part["drums"])
        track = song.new_track(sound)
        instrument_name = track["name"]
        if not part["drums"] and gm:
            instrument_name = sounds.GM_NAMES[program]
            track["instrument"] = {"kind": "plugin", "plugin": sounds.GM_SYNTH, "name": instrument_name,
                                   "plugin_name": "General MIDI Synth", "midi_program": program,
                                   "gain_db": GM_GAIN_DB}
        track["name"] = sounds.unique_name(song, part["name"] or instrument_name, track)
        track["volume"] = volume
        # The part begins with the bar of its first note and ends with
        # the bar of its last, so the track says where it plays.
        begin = m.bar_start_of(start + min(n["beat"] for n in notes)) - start
        end = max(n["beat"] + n["length"] for n in notes)
        end = max([end] + [e["beat"] + 0.001 for e in part.get("events") or [] if start + e["beat"] < limit])
        end = max(m.bars_from(start + begin, 1), m.ceil_bar(start + end - 0.02)) - start
        kept = [dict(e, beat=e["beat"] - begin) for e in part.get("events") or []
                if begin - 1e-9 <= e["beat"] < end - 1e-9]
        loop = parts.make(title, sound, [dict(n, beat=n["beat"] - begin) for n in notes], end - begin,
                          event_list=kept)
        track["items"].append({"start": float(start + begin), "loop": loop})
        count += len(loop["notes"])
        first_bar = bar_of(start + begin, m) if first_bar is None else min(first_bar, bar_of(start + begin, m))
        last_bar = max(last_bar or 0, bar_of(start + end - 0.001, m))
    made = len(song.tracks) - first_index
    if not made:
        song.undo()
        song.redo_stack.clear()
        return None, f"{file_name} has no notes before bar {MAX_BARS}, the end, so nothing was imported."

    where = f"bar {first_bar}" if first_bar == last_bar else f"bars {first_bar} to {last_bar}"
    words = (f"Imported {file_name}: {made} track{'s' if made != 1 else ''}, {count:,} note{'s' if count != 1 else ''}, "
             f"{where}.")
    if take_key and midi.get("key"):
        said.insert(0, f"The key is the file's, {loops.key_name(*midi['key'])}.")
    if take_tempo and tempo is not None:
        said.insert(0, f"The tempo is the file's, {tempos.number(tempo)} beats a minute.")
    if file_changes:
        n = len(file_changes)
        if take_tempo:
            said.append(f"The file changes its tempo {n} time{'s' if n != 1 else ''}, and so does the song now. "
                        f"Control+Shift+P lists the tempo changes.")
        else:
            said.append(f"The file changes its tempo {n} time{'s' if n != 1 else ''}; the song keeps its own tempo.")
    added = 0
    for beat, name in midi.get("markers") or []:
        if start + beat < song.limit() and not marks.at(song, start + beat):
            marks.put(song, start + beat, name)
            added += 1
    if added:
        said.append(f"{added} marker{'s' if added != 1 else ''} came with it. Control+Shift+J lists them.")
    if took_meter:
        said.append(f"The time is the file's: {_meter_words(file_meter)}.")
    elif any(m.sig_at_bar(m.bar_of(start) + bar - 1) != sig for bar, sig in file_meter):
        said.append(f"The file is in {_meter_words(file_meter)}, and the song is in "
                    f"{musical.time_signature(m.sig_at(start))} there, so the file's bars are not the song's. "
                    f"Control+Shift+T sets the song's time signature at a bar.")
    if len(midi["parts"]) > MAX_TRACKS:
        said.append(f"The file has {len(midi['parts'])} tracks; the first {MAX_TRACKS} were taken.")
    if cut:
        said.append(f"It goes on past bar {MAX_BARS}, the end, and was cut off there.")
    if not gm and any(not p["drums"] for p in taken):
        said.append("The General MIDI Synth is not on this computer, so the nearest of Sona Studio's own sounds "
                    "play it.")
    return first_index, " ".join([words] + said)


def _meter_words(changes):
    """'three-four time', 'four-four time, three-four time from bar 9'."""
    first = musical.time_signature(changes[0][1])
    rest = [f"{musical.time_signature(sig)} from bar {bar}" for bar, sig in changes[1:]]
    return ", ".join([first] + rest)


def time_event(sig):
    """A time signature meta event's body: numerator, the denominator as a
    power of two, MIDI clocks to a click (24 to a quarter note; a dotted
    quarter in six-eight), and 8 thirty-second notes to a quarter. Standard
    MIDI only writes powers of two (1 to 64); an irrational bottom number
    uses the nearest power of two."""
    import math
    pow2 = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6}
    dd = pow2.get(sig[1])
    if dd is None:
        dd = max(0, min(6, int(round(math.log2(max(1, sig[1]))))))
    clocks = max(1, min(255, int(round(24 * meters.pulse_length(sig)))))
    return bytes([max(1, min(255, sig[0])), dd, clocks, 8])


# ----- out of a song -----

def program_of(track):
    """The General MIDI program for a track: the one it plays, or the
    nearest to its sound."""
    inst = track.get("instrument") or {}
    if inst.get("kind") == "plugin" and inst.get("plugin") == sounds.GM_SYNTH and isinstance(inst.get("midi_program"), int):
        return max(0, min(127, inst["midi_program"]))
    sound = inst.get("sound") if inst.get("kind") == "sona" else track["sound"]
    return SOUND_PROGRAMS.get(sound, SOUND_PROGRAMS.get(track["sound"], 0))


def track_notes(song, track):
    """Every note of a track as it sounds: [(beat from the start of the
    song, length, pitch, velocity)], its loops in the song's key, each
    note moved by the track's octave and cut off where its loop ends."""
    out = []
    by = octave.semitones(track)
    for item in track["items"]:
        loop = item["loop"]
        if is_audio(loop):
            continue
        total = song.item_length(item)
        for n in loops.realise(loop, song.root, song.mode):
            if n["beat"] < 0 or n["beat"] >= total or n["length"] <= 0:
                continue
            out.append((item["start"] + n["beat"], min(n["length"], total - n["beat"]),
                        octave.shifted(n["pitch"], by), max(1, min(127, int(n["velocity"])))))
    out.sort()
    return out


def track_events(song, track):
    """Every controller, pitch bend and program change of a track's parts:
    [(beat from the start of the song, event)] (events.py)."""
    out = []
    for item in track["items"]:
        loop = item["loop"]
        if is_audio(loop) or not loop.get("events"):
            continue
        total = song.item_length(item)
        for e in loop["events"]:
            if 0 <= e["beat"] < total:
                out.append((item["start"] + e["beat"], e))
    out.sort(key=lambda x: x[0])
    return out


def _var(value):
    """A number as a MIDI file writes it."""
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(out))


def _chunk(events):
    """One track: events [(tick, order, bytes)] with the time between
    them, and its end."""
    body = bytearray()
    now = 0
    for tick, _order, data in sorted(events, key=lambda e: (e[0], e[1])):
        body += _var(max(0, tick - now)) + data
        now = max(now, tick)
    body += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _meta(kind, data):
    return bytes([0xFF, kind]) + _var(len(data)) + data


def from_song(song):
    """The song as a MIDI file: (the bytes, or None when it has no notes
    that can be heard; what it holds: {"tracks", "notes", "audio" (tracks
    of recorded sound left out), "muted" (names of tracks that are not
    heard and were left out), "shared" (more tracks than channels)})."""
    info = {"tracks": 0, "notes": 0, "audio": 0, "muted": [], "shared": False}
    wanted = []
    for track in song.tracks:
        if sounds.family(track["sound"]) == "audio":
            if track["items"]:
                info["audio"] += 1
            continue
        notes = track_notes(song, track)
        if not notes:
            continue
        if not song.audible(track):
            info["muted"].append(track["name"])
            continue
        wanted.append((track, notes))
    if not wanted:
        return None, info

    sharps = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 5: -1, 10: -2, 3: -3, 8: -4, 1: -5}
    major_root = (song.root + 3) % 12 if song.mode == "minor" else song.root
    first = [
        (0, 0, _meta(0x03, song.name.encode("utf-8"))),
        (0, 1, _meta(0x58, time_event(song.meter.changes[0][1]))),
        (0, 2, _meta(0x59, bytes([sharps[major_root] & 0xFF, 1 if song.mode == "minor" else 0]))),
    ]
    # The tempo and each of its steps (a gradual change is written as its
    # steps, four to a beat: tempo.py).
    for beat, bpm in song.tempos.engine():
        first.append((int(round(beat * DIVISION)), 3, _meta(0x51, int(round(60000000 / bpm)).to_bytes(3, "big"))))
    for mk in song.markers:
        first.append((int(round(mk["beat"] * DIVISION)), 6, _meta(0x06, mk["name"].encode("utf-8"))))
    for bar, sig in song.meter.changes[1:]:
        # Each change of time signature, at the start of its bar.
        first.append((int(round(song.meter.bar_start(bar) * DIVISION)), 1, _meta(0x58, time_event(sig))))
    chunks = [_chunk(first)]
    free = [c for c in range(1, 17) if c != DRUM_CHANNEL]
    used = {}                   # program -> the channel a track with it has
    turn = 0
    for track, notes in wanted:
        drums = sounds.family(track["sound"]) == "drums"
        program = program_of(track)
        if drums:
            channel = DRUM_CHANNEL
        elif free:
            channel = free.pop(0)
            used.setdefault(program, channel)
        else:
            # More tracks than a MIDI file has channels: one is shared, with
            # a track of the same instrument if there is one.
            info["shared"] = True
            channel = used.get(program)
            if channel is None:
                channel = [c for c in range(1, 17) if c != DRUM_CHANNEL][turn % 15]
                turn += 1
        status = channel - 1
        events = [(0, 0, _meta(0x03, track["name"].encode("utf-8")))]
        if not drums:
            events.append((0, 1, bytes([0xC0 | status, program])))
        volume = max(1, min(127, int(round(100 * 10 ** (int(track.get("volume", 0)) / 40)))))
        events.append((0, 2, bytes([0xB0 | status, 7, volume])))
        from . import events as more
        for beat, ev in track_events(song, track):
            if drums and ev["kind"] == "program":
                continue
            events.append((int(round(beat * DIVISION)), 3, more.midi_bytes(ev, status)))
        for beat, length, pitch, velocity in notes:
            on = int(round(beat * DIVISION))
            off = max(on + 1, int(round((beat + length) * DIVISION)))
            events.append((on, 5, bytes([0x90 | status, pitch, velocity])))
            events.append((off, 4, bytes([0x80 | status, pitch, 0])))      # (let go before the next is struck)
        chunks.append(_chunk(events))
        info["tracks"] += 1
        info["notes"] += len(notes)
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), DIVISION)
    return header + b"".join(chunks), info


def export_words(file_name, info):
    """What is said after a song was written as a MIDI file."""
    n = info["tracks"]
    words = [f"Exported {file_name}: {n} track{'s' if n != 1 else ''}."]
    if info["audio"]:
        a = info["audio"]
        words.append(f"{a} track{'s' if a != 1 else ''} of recorded sound {'were' if a != 1 else 'was'} left out: "
                     f"a MIDI file holds notes only.")
    if info["muted"]:
        names = ", ".join(info["muted"][:4]) + (", and more" if len(info["muted"]) > 4 else "")
        words.append(f"Left out because {'they are' if len(info['muted']) != 1 else 'it is'} not heard now: {names}.")
    if info["shared"]:
        words.append("The song has more tracks of notes than a MIDI file has channels, so some share one and may "
                     "play with another track's instrument.")
    return " ".join(words)


def nothing_words(info):
    """Why there is nothing to write."""
    if info["muted"]:
        return "Every track with notes is muted, so there is nothing to export as a MIDI file."
    if info["audio"]:
        return "The song has only recorded sound, and a MIDI file holds notes only: there is nothing to export."
    return "The song has no notes, so there is nothing to export as a MIDI file."
