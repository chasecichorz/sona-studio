"""MIDI events besides notes, in a part: controllers (the sustain pedal,
modulation, expression...), pitch bend and program changes. No window
here, so the tests can try it all; the Notes list (F2, ui_midi.py) shows
them as lines among the notes, as an event list does.

A part keeps them in "events", beats from the part's start like its
notes, only when it has any:

    {"kind": "cc", "beat": 2.0, "number": 64, "value": 127}
    {"kind": "bend", "beat": 3.5, "value": 4096}      # -8192 to 8191, 0 the centre
    {"kind": "program", "beat": 0.0, "value": 24}     # 0 to 127 (General MIDI numbers 1 to 128)

The engine plays them with the part's notes (engine/main.cpp, setClips);
MIDI files keep them both ways (midifile.py). An older Sona Studio plays
the notes and leaves the events out.
"""

KINDS = ("cc", "bend", "program")
LIMITS = {"cc": (0, 127), "bend": (-8192, 8191), "program": (0, 127)}

# The controllers musicians name, and the rest by number.
CC_NAMES = {
    1: "modulation", 2: "breath", 4: "foot pedal", 5: "portamento time", 7: "volume", 8: "balance",
    10: "pan", 11: "expression", 64: "sustain pedal", 65: "portamento", 66: "sostenuto pedal",
    67: "soft pedal", 68: "legato", 71: "resonance", 72: "release", 73: "attack", 74: "brightness",
    91: "reverb", 93: "chorus", 120: "all sound off", 121: "reset controllers", 123: "all notes off",
}
# What "add an event" offers first, in this order.
COMMON = [64, 1, 11, 7, 10, 74, 71, 91, 93, 66, 67]
PEDALS = {64, 65, 66, 67, 68}


def cc_name(number):
    return CC_NAMES.get(int(number), f"controller {int(number)}")


def tidy(event, beats=None):
    """An event with its numbers in range, or None when it is not one."""
    if not isinstance(event, dict) or event.get("kind") not in KINDS:
        return None
    try:
        beat = max(0.0, float(event.get("beat", 0)))
        value = int(round(float(event.get("value", 0))))
        number = int(event.get("number", 0)) if event["kind"] == "cc" else None
    except (TypeError, ValueError):
        return None
    if beats is not None and beat >= beats - 1e-9:
        return None
    low, high = LIMITS[event["kind"]]
    out = {"kind": event["kind"], "beat": round(beat, 6), "value": max(low, min(high, value))}
    if number is not None:
        if not 0 <= number <= 127:
            return None
        out["number"] = number
    return out


def clean(event_list, beats=None):
    """The events tidied and in order of time; those past the part's end go."""
    out = [e for e in (tidy(e, beats) for e in event_list or []) if e is not None]
    out.sort(key=lambda e: (e["beat"], KINDS.index(e["kind"]), e.get("number", 0)))
    return out


def of(loop):
    return list(loop.get("events") or []) if isinstance(loop, dict) else []


def put(loop, event_list):
    """Keeps the events in a part (none: the key goes)."""
    if event_list:
        loop["events"] = event_list
    else:
        loop.pop("events", None)


# ----- words -----

def value_words(event):
    kind, v = event["kind"], event["value"]
    if kind == "cc":
        n = event["number"]
        if n in PEDALS:
            return "down" if v >= 64 else "up"
        if n == 10:
            if v == 64:
                return "centre"
            return f"{abs(v - 64) * 100 // 64} percent {'left' if v < 64 else 'right'}"
        return f"{v}"
    if kind == "bend":
        if v == 0:
            return "centre"
        percent = round(abs(v) * 100 / (8192 if v < 0 else 8191))
        return f"{'up' if v > 0 else 'down'} {percent} percent"
    from . import sounds
    return f"{v + 1}, {sounds.GM_NAMES[v]}"


def what_words(event):
    if event["kind"] == "cc":
        return cc_name(event["number"]).capitalize()
    if event["kind"] == "bend":
        return "Pitch bend"
    return "Program"


def describe(event, part_start=0.0):
    """A line of the Notes list: 'Sustain pedal down, bar 2 beat 1'."""
    from . import notes as note_words
    return f"{what_words(event)} {value_words(event)}, {note_words.place_words(part_start + event['beat'])}"


def step(event, steps):
    """The value up or down: a pedal goes down or up, a program to the
    next, pitch bend by an eighth of its way, others by one (Shift: by
    ten). Returns the new value."""
    kind, v = event["kind"], event["value"]
    if kind == "cc" and event["number"] in PEDALS:
        return 127 if steps > 0 else 0
    if kind == "bend":
        by = 1024 * (1 if abs(steps) < 10 else 4)
        v = v + by * (1 if steps > 0 else -1)
        if v > 8191:
            v = 8191
        if -1 < v < 1:
            v = 0
        return max(-8192, min(8191, v))
    low, high = LIMITS[kind]
    return max(low, min(high, v + steps))


# ----- for the engine and MIDI files -----

def engine(event_list, length):
    """What the engine is given with a clip: [{"beat", "type", "value"}]
    in Tracktion's own numbers (a controller by its number, program
    0x1001, pitch wheel 0x1005; controller and program values times 128,
    pitch from 0 to 16383)."""
    out = []
    for e in event_list or []:
        if e["beat"] < 0 or e["beat"] >= length:
            continue
        if e["kind"] == "cc":
            out.append({"beat": e["beat"], "type": e["number"], "value": e["value"] << 7})
        elif e["kind"] == "program":
            out.append({"beat": e["beat"], "type": 0x1001, "value": e["value"] << 7})
        else:
            out.append({"beat": e["beat"], "type": 0x1005, "value": e["value"] + 8192})
    return out


def midi_bytes(event, status_channel):
    """The bytes of a MIDI message for an event (status_channel 0 to 15)."""
    if event["kind"] == "cc":
        return bytes([0xB0 | status_channel, event["number"], event["value"]])
    if event["kind"] == "program":
        return bytes([0xC0 | status_channel, event["value"]])
    v = event["value"] + 8192
    return bytes([0xE0 | status_channel, v & 0x7F, (v >> 7) & 0x7F])


# ----- moved with what holds them -----

def sliced(event_list, a, b):
    """The events in [a, b), from a (a piece cut from a part)."""
    return [dict(e, beat=round(e["beat"] - a, 6)) for e in event_list or [] if a - 1e-9 <= e["beat"] < b - 1e-9]


def shifted(event_list, by, length=None, wrap=False):
    """The events moved by so many beats (slip: round the part when wrap)."""
    out = []
    for e in event_list or []:
        beat = e["beat"] + by
        if wrap and length:
            beat %= length
        if beat < -1e-9 or (length is not None and beat >= length - 1e-9):
            continue
        out.append(dict(e, beat=round(max(0.0, beat), 6)))
    return clean(out)
