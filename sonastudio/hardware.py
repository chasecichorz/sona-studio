"""Hardware MIDI output and MIDI clock: model and plain-English words (no GTK).

A track may carry an optional "midi_out" dictionary:

    {"port": "Moog Grandmother", "channel": 1, "program": 42,
     "bank": 0, "mute_internal": True}

"program" (0..127) and "bank" (0..16383) are omitted when not set.
When a track has no MIDI output, the "midi_out" key is omitted so older
songs save byte for byte as before.

A song may carry an optional "midi_clock" dictionary:

    {"ports": ["TR-8S"], "transport": True}

When no ports are enabled and transport is its default True, "midi_clock"
is omitted from the song file.
"""

import json
import os

from . import sounds


def normalize_midi_out(spec):
    """Returns a clean midi_out dict, or None when off / invalid."""
    if not isinstance(spec, dict):
        return None
    port = str(spec.get("port") or "").strip()
    if not port:
        return None
    try:
        channel = max(1, min(16, int(spec.get("channel", 1))))
    except (TypeError, ValueError):
        channel = 1
    out = {
        "port": port,
        "channel": channel,
        "mute_internal": bool(spec.get("mute_internal", True)),
    }
    if spec.get("program") is not None:
        try:
            out["program"] = max(0, min(127, int(spec["program"])))
        except (TypeError, ValueError):
            pass
    if spec.get("bank") is not None:
        try:
            out["bank"] = max(0, min(16383, int(spec["bank"])))
        except (TypeError, ValueError):
            pass
    return out


def normalize_clock(spec):
    """Returns a clean midi_clock dict."""
    if not isinstance(spec, dict):
        return {"ports": [], "transport": True}
    ports = []
    seen = set()
    for p in spec.get("ports") or ():
        name = str(p or "").strip()
        if name and name not in seen:
            seen.add(name)
            ports.append(name)
    return {
        "ports": ports,
        "transport": bool(spec.get("transport", True)),
    }


def is_default_clock(clock):
    c = normalize_clock(clock)
    return not c["ports"] and c["transport"]


def program_words(program):
    """Human-facing 1-based program number with General MIDI name hint."""
    if program is None:
        return "None"
    n = max(0, min(127, int(program)))
    gm = sounds.GM_NAMES[n] if 0 <= n < len(sounds.GM_NAMES) else ""
    return f"{n + 1} ({gm})" if gm else str(n + 1)


def midi_out_words(spec):
    """Short spoken description of a track's hardware MIDI output."""
    clean = normalize_midi_out(spec)
    if clean is None:
        return "off"
    parts = [f"{clean['port']}, channel {clean['channel']}"]
    if "program" in clean:
        parts.append(f"program {clean['program'] + 1}")
    if "bank" in clean:
        parts.append(f"bank {clean['bank']}")
    if not clean["mute_internal"]:
        parts.append("with own sound")
    return ", ".join(parts)


def track_row_note(track):
    """Tag added to a track's line in Song when it sends MIDI out."""
    clean = normalize_midi_out(track.get("midi_out"))
    if clean is None:
        return ""
    return f"MIDI out to {clean['port']} channel {clean['channel']}"


def clock_words(clock):
    """Short spoken description of the song's MIDI clock setting."""
    c = normalize_clock(clock)
    if not c["ports"]:
        return "MIDI clock is off."
    names = ", ".join(c["ports"])
    tr = "Start and Stop on" if c["transport"] else "Start and Stop off"
    return f"MIDI clock to {names} ({tr})."


def set_track_midi_out(song, track_index, spec):
    """Sets or clears a track's hardware MIDI output, with undo."""
    if track_index < 0 or track_index >= len(song.tracks):
        return "There is no track."
    track = song.tracks[track_index]
    clean = normalize_midi_out(spec)
    old = normalize_midi_out(track.get("midi_out"))
    name = song.track_words(track)
    if clean == old:
        if clean is None:
            return f"{name}: MIDI output is already off."
        return f"{name}: MIDI output stays {midi_out_words(clean)}."
    if clean is None:
        song.change(f"Turn off MIDI output on {name}")
        track.pop("midi_out", None)
        return f"{name}: MIDI output off."
    song.change(f"MIDI output on {name} to {clean['port']} channel {clean['channel']}")
    track["midi_out"] = clean
    return f"{name}: MIDI output to {midi_out_words(clean)}."


def clear_track_midi_out(song, track_index):
    return set_track_midi_out(song, track_index, None)


def set_midi_clock(song, ports, transport=True):
    """Sets the song's MIDI clock ports and transport flag, with undo."""
    new_clock = normalize_clock({"ports": list(ports), "transport": bool(transport)})
    old_clock = normalize_clock(getattr(song, "midi_clock", None))
    if new_clock == old_clock:
        return clock_words(new_clock)
    song.change("Change MIDI clock")
    song.midi_clock = new_clock
    return clock_words(new_clock)


def toggle_clock_port(song, port):
    """Turns MIDI clock on or off for one output port, with undo."""
    port = str(port or "").strip()
    if not port:
        return "No MIDI output chosen."
    cur = normalize_clock(getattr(song, "midi_clock", None))
    ports = list(cur["ports"])
    if port in ports:
        ports.remove(port)
        song.change(f"Turn off MIDI clock to {port}")
        song.midi_clock = {"ports": ports, "transport": cur["transport"]}
        return f"MIDI clock off for {port}."
    ports.append(port)
    song.change(f"Turn on MIDI clock to {port}")
    song.midi_clock = {"ports": ports, "transport": cur["transport"]}
    return f"MIDI clock on for {port}."


def toggle_clock_transport(song):
    """Toggles sending MIDI Start, Stop and Continue with MIDI clock."""
    cur = normalize_clock(getattr(song, "midi_clock", None))
    new_val = not cur["transport"]
    song.change("MIDI clock Start and Stop " + ("on" if new_val else "off"))
    song.midi_clock = {"ports": cur["ports"], "transport": new_val}
    return "MIDI clock Start and Stop " + ("on." if new_val else "off.")


def to_engine_midi_out(track):
    """The midi_out object sent to the engine for a track, or None."""
    return normalize_midi_out(track.get("midi_out"))


def to_engine_clock(song):
    """The midi_clock object sent to the engine for the song."""
    return normalize_clock(getattr(song, "midi_clock", None))


# ----- Saved MIDI clock preference (remembered across sessions) -----

def clock_prefs_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "midi-clock.json")


def load_clock_prefs(path=None):
    try:
        with open(path or clock_prefs_path(), encoding="utf-8") as f:
            return normalize_clock(json.load(f))
    except (OSError, ValueError):
        return {"ports": [], "transport": True}


def save_clock_prefs(clock, path=None):
    path = path or clock_prefs_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(normalize_clock(clock), f)
    os.replace(tmp, path)
