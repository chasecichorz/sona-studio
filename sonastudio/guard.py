"""When a plugin crashes: what is done about it, and what is said.

Plugins run inside the sound engine, so a plugin that crashes takes the
engine with it. Before it goes, the engine says which plugin it was
running (engine/guard.h):

    {"event": "crashed", "plugin": "Name", "where": "t3", "effect": "e2",
     "doing": "playing", "signal": 11}

"where" is a track's id, "the whole song", or "a sound being heard" (the
Sounds window); "effect" is there for an effect, and not for a track's
instrument; "plugin" is empty when the engine was not running a plugin.
With "hung": true the plugin did not crash: it never came back with its
block of sound while playing, and the engine ended itself (then the words
are "stopped answering", and all the rest is the same).

The song lives in the window, so nothing of it is lost. What follows is
here, with no window, so the tests try it all:

- The plugin is switched off in the song, as one thing to undo. An effect
  gets "on": False and "crashed": True; a track's instrument gets
  "crashed": True and is set aside, and the track plays Sona Studio's own
  sound for its kind meanwhile. Neither is given to the engine while
  "crashed" is there (sounds.py), so a plugin that crashes as soon as it
  is loaded is not loaded again. Both are kept in the song file.
- Switching it on again is the person's choice: B in the Effects window,
  the track's menu, or taking the sound again in the Sounds window.
- The engine is started again, unless it keeps stopping (Guard.gone).
- One calm sentence says what happened (Guard.said).
"""

import time

from . import sounds

SOON = 30.0     # seconds: an engine that stops this soon after it was started has "stopped again"
ROW = 3         # so many times in a row, and it is not started again
HEARD = "a sound being heard"
WHOLE_SONG = "the whole song"


def is_off(thing):
    """Whether an instrument or an effect is switched off because it crashed."""
    return bool(thing) and bool(thing.get("crashed"))


def plugin_name(instrument):
    """What the plugin behind a track's instrument is called."""
    if instrument.get("kind") == "plugin":
        return str(instrument.get("plugin_name") or instrument.get("name") or "the plugin")
    return sounds.SURGE


def stands_in(instrument, track_sound):
    """What a track plays while its instrument is set aside, in words."""
    if instrument.get("kind") == "plugin" or sounds.family(track_sound) == "drums":
        return "Sona Studio's own " + sounds.instrument_name(None, track_sound).lower()
    return "a plain synthesizer"       # Sona Studio's own sounds are Surge XT's, and that is what crashed


def row_note(track):
    """What a track's line in Song adds while its sound is switched off."""
    inst = track.get("instrument")
    if not is_off(inst):
        return ""
    return f", its sound {plugin_name(inst)} crashed and is switched off"


def _track(song, track_id):
    for i, t in enumerate(song.tracks):
        if t["id"] == track_id:
            return i
    return None


def switch_off(song, crash):
    """Switches off, in the song, the plugin the engine named. Returns what
    was done: {"plugin", "kind": "effect" | "instrument" | "heard" |
    "nothing" | "unknown", "name", "track", "plays"}."""
    plugin = str((crash or {}).get("plugin") or "")
    # (how: it crashed, or, "hung", it never came back with its sound.)
    fact = {"plugin": plugin, "kind": "unknown" if not plugin else "nothing",
            "how": "stopped answering" if (crash or {}).get("hung") else "crashed"}
    if not plugin:
        return fact
    where = crash.get("where")
    if where == HEARD:
        fact["kind"] = "heard"
        return fact
    index = None if where == WHOLE_SONG else _track(song, where)
    if where != WHOLE_SONG and index is None:
        return fact
    uid = crash.get("effect")
    if uid:
        effects = song.effects if index is None else song.tracks[index].get("effects") or []
        if not any(e["uid"] == uid and not is_off(e) for e in effects):
            return fact
        owner = sounds.owner_words(song, index)
        name = next(e["name"] for e in effects if e["uid"] == uid)
        song.change(f"switch off {name} on {owner}, which crashed")
        effect = next(e for e in sounds.effects_of(song, index) if e["uid"] == uid)
        effect["on"] = False
        effect["crashed"] = True
        fact.update(kind="effect", name=name, track=owner)
        return fact
    if index is None:
        return fact
    track = song.tracks[index]
    if sounds.family(track["sound"]) == "audio" or is_off(track.get("instrument")):
        return fact
    inst = dict(track.get("instrument") or {"kind": "sona", "sound": track["sound"],
                                            "name": sounds.instrument_name(None, track["sound"])})
    if inst.get("kind") != "plugin" and sounds.family(track["sound"]) == "drums":
        return fact         # Sona Studio's drum kit is no plugin
    song.change(f"switch off the sound {plugin_name(inst)} on {track['name']}, which crashed")
    inst["crashed"] = True
    track["instrument"] = inst
    fact.update(kind="instrument", name=plugin_name(inst), track=track["name"],
                plays=stands_in(inst, track["sound"]))
    return fact


def switch_on(song, track_index):
    """Gives a track the instrument back that was set aside when it crashed
    (with the settings it had). Returns the words."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    inst = track.get("instrument")
    if not is_off(inst):
        return f"{track['name']} has its sound."
    name = plugin_name(inst)
    song.change(f"switch on the sound {name} on {track['name']} again")
    inst = {k: v for k, v in inst.items() if k != "crashed"}
    if inst.get("kind") == "sona" and inst.get("sound") == track["sound"] and not inst.get("state") \
            and "gain_db" not in inst:
        inst = None         # it was the track's own sound all along
    track["instrument"] = inst
    return f"{name} is switched on again on {track['name']}."


def _short(fact):
    kind, plugin, how = fact["kind"], fact["plugin"], fact.get("how", "crashed")
    if kind == "unknown":
        return "The sound engine stopped."
    if kind == "effect":
        return f"The plugin {plugin} {how}, and {fact['name']} is switched off on {fact['track']}."
    if kind == "instrument":
        return (f"The plugin {plugin} {how}, and it is switched off on the track {fact['track']}, "
                f"which plays {fact['plays']} for now.")
    if kind == "heard":
        return f"The plugin {plugin} {how} while it was being heard."
    return f"The plugin {plugin} {how}."


def words(news, restarted, row=1, lost_recording=False, cannot=False, recording_words=""):
    """What is said after the engine stopped by itself. news: what
    switch_off returned, once for each time since something was last said.
    cannot: the engine was to be started again, and could not be.
    lost_recording: notes were being recorded. recording_words: what
    became of a recording from the microphone (ui_mic.py), said last."""
    if restarted and len(news) == 1:
        fact = news[0]
        kind, plugin, how = fact["kind"], fact["plugin"], fact.get("how", "crashed")
        if kind == "unknown":
            said = "The sound engine stopped. Sona Studio started it again."
        elif kind == "effect":
            said = (f"The plugin {plugin} {how}. Sona Studio started its sound engine again and switched "
                    f"{fact['name']} off on {fact['track']}.")
        elif kind == "instrument":
            said = (f"The plugin {plugin} {how}. Sona Studio started its sound engine again and switched "
                    f"{fact['name']} off on the track {fact['track']}, which plays {fact['plays']} for now.")
        elif kind == "heard":
            said = (f"The plugin {plugin} {how} while it was being heard. Sona Studio started its sound "
                    f"engine again.")
        else:
            said = f"The plugin {plugin} {how}. Sona Studio started its sound engine again."
        said += " Your song is safe."
    elif restarted:
        said = " ".join(_short(f) for f in news) + " Sona Studio started its sound engine again. Your song is safe."
    else:
        said = " ".join(_short(f) for f in news if f["kind"] != "unknown" or cannot)
        if cannot:
            said += " Sona Studio could not start its sound engine again. Your song is safe: "
        else:
            said += (" " if said else "") + ("The sound engine stopped three times in a row" if row >= ROW
                                             else "The sound engine stopped again")
            said += ", so Sona Studio is not starting it once more by itself. Your song is safe: "
        said += "save it with Control+S, then close Sona Studio and open it again."
    if lost_recording:
        said += " What you were recording is lost."
    if recording_words:
        said += " " + recording_words
    return said


class Guard:
    """Decides, each time the engine stops by itself, whether it is started
    again, and keeps what is to be said about it.

        again = guard.gone(song, crash)     # the plugin is switched off in the song
        ...start the engine if again; when it is ready, or at once if not:
        say(guard.said())
    """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.started = None     # when the engine was last started again
        self.row = 0            # times in a row it stopped soon after being started
        self.news = []          # what happened and has not been said yet
        self.lost = False       # a recording of notes was lost
        self.recording_words = []   # what became of a recording from the microphone
        self.restarting = False
        self.gave_up = False
        self.cannot = False     # it was to be started again, and could not be
        self.heard = set()      # plugins that crashed while being heard: the Sounds window leaves them alone

    def gone(self, song, crash=None, lost_recording=False, recording_words=""):
        """The engine stopped by itself. crash: its "crashed" line, if it
        sent one. lost_recording: notes were being recorded, and are lost.
        recording_words: what became of a recording from the microphone
        that was going. True if the engine is to be started again."""
        now = self.clock()
        soon = self.started is not None and now - self.started < SOON
        self.row = self.row + 1 if soon else 1
        fact = switch_off(song, crash)
        self.news.append(fact)
        self.lost = self.lost or bool(lost_recording)
        if recording_words:
            self.recording_words.append(recording_words)
        # Started again, unless it stopped again within a short time and
        # nobody knows why, or for the third time in a row.
        self.gave_up = (soon and not fact["plugin"]) or self.row >= ROW
        self.restarting = not self.gave_up
        if self.restarting:
            self.started = now
        return self.restarting

    def could_not_start(self):
        self.restarting, self.cannot = False, True

    def changed_song(self):
        """Whether what has not been said yet changed the song."""
        return any(f["kind"] in ("effect", "instrument") for f in self.news)

    def said(self):
        """The words for what happened since the last time, once."""
        if not self.news:
            return ""
        text = words(self.news, self.restarting, self.row, self.lost, self.cannot, " ".join(self.recording_words))
        self.news, self.lost, self.restarting, self.cannot = [], False, False, False
        self.recording_words = []
        return text


def heard_key(instrument):
    """What the Sounds window remembers a plugin by that crashed while one
    of its sounds was being heard (Guard.heard), so that it is not loaded
    again and again: None for Sona Studio's own sounds."""
    if not instrument or instrument.get("kind") == "sona":
        return None
    if instrument.get("kind") == "plugin":
        return instrument.get("plugin")
    return sounds.SURGE
