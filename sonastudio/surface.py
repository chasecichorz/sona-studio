"""Control surfaces that speak Mackie Control (MCU): the faders, knobs and
buttons of a mixing desk play, stop and mix the song, and what changes is
said. No window here, so the tests can try it all with a made-up host; the
window's side is in ui_power.py, the engine's in engine/surface.h.

Mackie Control is a MIDI language most mixing desks for computers speak
(Behringer X-Touch, Icon Platform, PreSonus FaderPort 8/16 in its Mackie
mode, Mackie's own). The desk's eight strips are eight tracks of the song,
from the first track of the "bank":

    fader               the track's volume (the top is 12 decibels louder
                        than normal, the bottom 30 decibels quieter); a
                        motor fader follows the song
    touching a fader    says the track and its volume
    knob (V-Pot)        pan, 5 percent a click; pressed: back to the centre
    Mute, Solo          mute and solo, said
    Rec                 arm the track for recording
    Select              the keyboard to that track in Song
    master fader        the whole song's volume
    Play, Stop, Record  as Space, Escape and Control+R
    Rewind, Fast fwd    the start and the end of the song
    Cycle, Click        Loop on and off, the click on and off
    arrows Left, Right  the playhead a bar back or on; Up, Down the track
                        before and after
    the jog wheel       the playhead a beat back or on
    Bank, Channel       the strips eight tracks, or one, further or back

The desk is told what is so (the faders, the lights of Mute, Solo, Rec and
Select, the tracks' names on its display), so it looks right to someone
who can see it, and a motor fader is where the track's volume is.

Which MIDI device is the desk is chosen in Tools, Control surface; kept in
XDG_CONFIG_HOME/sona-studio/surface.json: {"device": "X-Touch MIDI 1"}.
"""

import json
import os
import time

from .song import SONG_VOLUME, TRACK_VOLUME

STRIPS = 8
SETTLE = 0.45           # seconds a fader rests before its volume is said

# Notes of the buttons.
REC, SOLO, MUTE, SELECT, VPOT_PUSH = 0, 8, 16, 24, 32
BANK_LEFT, BANK_RIGHT, CHANNEL_LEFT, CHANNEL_RIGHT = 46, 47, 48, 49
CYCLE, CLICK = 86, 89
REWIND, FFWD, STOP, PLAY, RECORD = 91, 92, 93, 94, 95
UP, DOWN, LEFT, RIGHT = 96, 97, 98, 99
TOUCH, MASTER_TOUCH = 104, 112
VPOT_CC, JOG_CC = 16, 60

BUTTONS = {BANK_LEFT: "bank-left", BANK_RIGHT: "bank-right", CHANNEL_LEFT: "channel-left",
           CHANNEL_RIGHT: "channel-right", CYCLE: "loop", CLICK: "click", REWIND: "start", FFWD: "end",
           STOP: "stop", PLAY: "play", RECORD: "record", UP: "track-previous", DOWN: "track-next",
           LEFT: "bar-previous", RIGHT: "bar-next"}


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "surface.json")


def load_device(file=None):
    try:
        with open(file or path(), encoding="utf-8") as f:
            d = json.load(f).get("device")
    except (OSError, ValueError, AttributeError):
        return None
    return d if isinstance(d, str) and d.strip() else None


def save_device(device, file=None):
    p = file or path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".new", "w", encoding="utf-8") as f:
        json.dump({"device": device}, f)
    os.replace(p + ".new", p)


# ----- the language -----

def relative(value):
    """A V-Pot's or the jog wheel's clicks: 1 to 63 one way, 65 to 127 (the
    sign bit and the clicks) the other."""
    value &= 0x7F
    return -(value & 0x3F) if value & 0x40 else value


def decode(data):
    """One MIDI message from the desk as what it means, or None:
    {"what": "fader", "strip": 0..7 or "master", "value": 0..1}
    {"what": "vpot", "strip", "clicks"}, {"what": "jog", "clicks"}
    {"what": "button", "strip" (or None), "name", "down": bool}
    {"what": "touch", "strip" or "master", "down": bool}"""
    if not data:
        return None
    status = data[0] & 0xF0
    channel = data[0] & 0x0F
    if status == 0xE0 and len(data) >= 3:
        value = ((data[2] & 0x7F) << 7 | (data[1] & 0x7F)) / 16383.0
        if channel < STRIPS:
            return {"what": "fader", "strip": channel, "value": value}
        if channel == STRIPS:
            return {"what": "fader", "strip": "master", "value": value}
        return None
    if status == 0xB0 and len(data) >= 3:
        number = data[1]
        if VPOT_CC <= number < VPOT_CC + STRIPS:
            return {"what": "vpot", "strip": number - VPOT_CC, "clicks": relative(data[2])}
        if number == JOG_CC:
            return {"what": "jog", "clicks": relative(data[2])}
        return None
    if status in (0x90, 0x80) and len(data) >= 3:
        note, down = data[1], status == 0x90 and data[2] > 0
        for base, name in ((REC, "rec"), (SOLO, "solo"), (MUTE, "mute"), (SELECT, "select"),
                           (VPOT_PUSH, "vpot-push")):
            if base <= note < base + STRIPS:
                return {"what": "button", "strip": note - base, "name": name, "down": down}
        if TOUCH <= note < TOUCH + STRIPS:
            return {"what": "touch", "strip": note - TOUCH, "down": down}
        if note == MASTER_TOUCH:
            return {"what": "touch", "strip": "master", "down": down}
        if note in BUTTONS:
            return {"what": "button", "strip": None, "name": BUTTONS[note], "down": down}
        return None
    return None


def fader_db(value, master=False):
    low, high = SONG_VOLUME if master else TRACK_VOLUME
    return int(round(low + max(0.0, min(1.0, value)) * (high - low)))


def db_fader(db, master=False):
    low, high = SONG_VOLUME if master else TRACK_VOLUME
    return max(0.0, min(1.0, (db - low) / float(high - low)))


def fader_message(strip, value):
    v = int(round(max(0.0, min(1.0, value)) * 16383))
    return [0xE0 | strip, v & 0x7F, (v >> 7) & 0x7F]


def light(note, on):
    return [0x90, note, 0x7F if on else 0x00]


def display(offset, text):
    """Text on the desk's display (its top row from offset 0, the bottom
    row from 56)."""
    chars = [max(0x20, min(0x7E, ord(c))) if ord(c) < 128 else 0x3F for c in text]
    return [0xF0, 0x00, 0x00, 0x66, 0x14, 0x12, offset] + chars + [0xF7]


def short_name(name, width=7):
    """A track's name in the 7 letters a strip shows."""
    name = " ".join(str(name).split())
    if len(name) <= width - 1:
        return name.ljust(width)
    words = name.split()
    if len(words) > 1:
        s = "".join(w[:3] for w in words)[: width - 1]
    else:
        s = name[: width - 1]
    return s.ljust(width)


class Surface:
    """A desk and the song. "host" does what the desk asks:
        tracks()            the song's tracks (dicts with name, mute, solo, volume, rec)
        current()           the index of the track the keyboard is on
        select(i)           the keyboard to track i in Song (it is read)
        set_volume(i, db)   words (i None: the whole song)
        song_volume()       the whole song's volume
        pan_by(i, amount)   words
        pan_centre(i)       words
        toggle(i, what)     "mute" or "solo": words
        arm(i)              words
        transport(name)     play, stop, record, start, end, bar-next ...: words or None
        playing()           whether the song plays
        say(words)          said, and kept in Messages
        send(message)       to the desk
    """

    def __init__(self, host, clock=time.monotonic):
        self.host = host
        self.clock = clock
        self.bank = 0
        self.pending = {}           # what -> (words, when it may be said)
        self.touched = set()
        self.sent = {}              # what the desk was last told, so only changes are sent

    # ----- from the desk -----
    def track_of(self, strip):
        i = self.bank + strip
        return i if 0 <= i < len(self.host.tracks()) else None

    def incoming(self, data):
        """A message from the desk; what was done is said (a fader's
        volume once it rests: due())."""
        ev = decode(data)
        if ev is None:
            return None
        h = self.host
        what = ev["what"]
        if what == "fader":
            master = ev["strip"] == "master"
            i = None if master else self.track_of(ev["strip"])
            if not master and i is None:
                self.sent.pop(("fader", ev["strip"]), None)       # (sent back to the bottom)
                self.refresh()
                return ev
            words = h.set_volume(i, fader_db(ev["value"], master))
            self.pending[("fader", ev["strip"])] = (words, self.clock() + SETTLE)
            self.sent[("fader", ev["strip"])] = round(ev["value"], 3)
        elif what == "touch":
            if ev["down"]:
                self.touched.add(ev["strip"])
                if ev["strip"] == "master":
                    h.say(f"The whole song, fader: {h.set_volume(None, h.song_volume())}")
                else:
                    i = self.track_of(ev["strip"])
                    if i is None:
                        h.say(f"Strip {ev['strip'] + 1}: no track.")
                    else:
                        t = h.tracks()[i]
                        h.say(f"{t['name']}, fader, {h.set_volume(i, t.get('volume', 0)).split(': ', 1)[-1]}")
            else:
                self.touched.discard(ev["strip"])
                self.refresh()
        elif what == "vpot":
            i = self.track_of(ev["strip"])
            if i is not None and ev["clicks"]:
                self.pending[("pan", ev["strip"])] = (h.pan_by(i, 5 * ev["clicks"]), self.clock() + SETTLE / 2)
        elif what == "jog":
            if ev["clicks"]:
                for _ in range(min(16, abs(ev["clicks"]))):
                    words = h.transport("beat-next" if ev["clicks"] > 0 else "beat-previous")
                if words:
                    h.say(words)
        elif what == "button" and ev["down"]:
            self.button(ev)
        return ev

    def button(self, ev):
        h, name = self.host, ev["name"]
        if ev["strip"] is not None:
            i = self.track_of(ev["strip"])
            if i is None:
                h.say(f"Strip {ev['strip'] + 1}: no track.")
                return
            if name in ("mute", "solo"):
                h.say(h.toggle(i, name))
            elif name == "rec":
                h.say(h.arm(i))
            elif name == "select":
                h.select(i)
            elif name == "vpot-push":
                h.say(h.pan_centre(i))
            self.refresh()
            return
        if name in ("bank-left", "bank-right", "channel-left", "channel-right"):
            step = STRIPS if name.startswith("bank") else 1
            self.move_bank(-step if name.endswith("left") else step)
            return
        if name in ("track-previous", "track-next"):
            n = len(h.tracks())
            if not n:
                h.say("The song is empty.")
                return
            i = max(0, min(n - 1, (h.current() or 0) + (1 if name == "track-next" else -1)))
            h.select(i)
            if not self.bank <= i < self.bank + STRIPS:
                self.bank = max(0, i - STRIPS + 1) if i >= self.bank + STRIPS else i
                self.refresh()
            return
        words = h.transport(name)
        if words:
            h.say(words)
        self.refresh()

    def move_bank(self, by):
        n = len(self.host.tracks())
        last = max(0, n - 1)
        new = max(0, min(last, self.bank + by))
        if new == self.bank:
            self.host.say("The strips are at the first track already." if by < 0 else
                          "The strips are at the last track already.")
            return
        self.bank = new
        self.host.say(self.bank_words())
        self.refresh()

    def bank_words(self):
        n = len(self.host.tracks())
        if not n:
            return "Strips: the song has no tracks yet."
        last = min(n, self.bank + STRIPS)
        return f"Strips: tracks {self.bank + 1} to {last}." if last > self.bank + 1 else \
            f"Strips: track {self.bank + 1}."

    def due(self):
        """The words of faders and knobs that have rested, to be said now."""
        now, out = self.clock(), []
        for key, (words, when) in list(self.pending.items()):
            if when <= now:
                del self.pending[key]
                if words:
                    out.append(words)
        return out

    # ----- to the desk -----
    def state(self):
        """What the desk should show now: {what: value}."""
        h, tracks = self.host, self.host.tracks()
        cur = h.current()
        out = {}
        names = ""
        for s in range(STRIPS):
            i = self.bank + s
            t = tracks[i] if 0 <= i < len(tracks) else None
            if s not in self.touched:
                out[("fader", s)] = round(db_fader(t.get("volume", 0)), 3) if t else 0.0
            out[("light", MUTE + s)] = bool(t and t.get("mute"))
            out[("light", SOLO + s)] = bool(t and t.get("solo"))
            out[("light", REC + s)] = bool(t and (t.get("rec") or {}).get("arm"))
            out[("light", SELECT + s)] = bool(t is not None and i == cur)
            names += short_name(t["name"]) if t else " " * 7
        if "master" not in self.touched:
            out[("fader", "master")] = round(db_fader(h.song_volume(), master=True), 3)
        out[("light", PLAY)] = bool(h.playing())
        out[("light", STOP)] = not h.playing()
        out[("display", 0)] = names
        return out

    def refresh(self, everything=False):
        """Tells the desk what changed since it was last told."""
        if everything:
            self.sent = {}
        for key, value in self.state().items():
            if self.sent.get(key) == value:
                continue
            self.sent[key] = value
            kind = key[0]
            if kind == "fader":
                self.host.send(fader_message(STRIPS if key[1] == "master" else key[1], value))
            elif kind == "light":
                self.host.send(light(key[1], value))
            elif kind == "display":
                self.host.send(display(key[1], value))
