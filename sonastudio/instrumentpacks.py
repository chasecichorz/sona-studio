"""Packs of more instruments, and the sound sets of Real instruments: what
the window and the tests share.

Sona Studio comes with many instruments. More free ones can be added one
pack at a time (sona-studio/instrument-packs.nix): each is an optional
program, installed like any other with Sona Manager ("sona add
sona-studio-instruments-helm" and so on), the same way as the packs of
more effects (effectpacks.py, whose way of finding and installing a pack is
used here too). No window here (ui_effectpacks.py has it).

Two of the packs are "sound sets" for Real instruments: the General MIDI
Synth again, playing another General MIDI soundfont. Which set the Sounds
window offers is a choice kept for the person, not the song
(XDG_CONFIG_HOME/sona-studio/instruments.json, {"gm_set": ID}); a track
keeps the set it was given (its plugin), so changing the choice changes
no song. A song whose set is not on this computer plays GeneralUser GS,
the set that comes with Sona Studio, and is told so.
"""

import json
import os
import re

from . import effectpacks, sounds

# The packs, in the order they are offered. size_mb: what installing it
# adds at most (the whole of what it needs, "nix path-info -S"; on a Sona
# computer much of it is there already). The titles, sizes and words are
# also in sona-tools/popular.json; the programs check makes sure they
# agree. "instruments": how many it brings (the engine finds them).
PACKS = [
    {"id": "obxd-tal", "title": "Studio instruments: OB-Xd and TAL-NoiseMaker", "size_mb": 75,
     "about": "three analog-style synthesizers from DISTRHO Ports: OB-Xd (a copy of the Oberheim OB-X), "
              "TAL-NoiseMaker with about 350 sounds (basses, leads, pads, keys, arpeggios, drums, effects) "
              "and Wolpertinger",
     "licence": "GPL 3 or later", "instruments": 3},
    {"id": "string-machine", "title": "Studio instruments: String Machine", "size_mb": 50,
     "about": "the string ensemble keyboards of the 1970s, with 18 sounds",
     "licence": "Boost", "instruments": 1},
    {"id": "helm", "title": "Studio instruments: Helm", "size_mb": 150,
     "about": "Matt Tytel's Helm, a polyphonic synthesizer, with its 274 sounds: basses, leads, pads, keys, "
              "arpeggios, chiptune, drums and effects",
     "licence": "GPL 3 or later", "instruments": 1},
    {"id": "jc303", "title": "Studio instruments: JC303 acid bass", "size_mb": 80,
     "about": "JC303, a copy of the Roland TB-303 bass line synthesizer: the squelchy bass of acid house",
     "licence": "GPL 3 or later", "instruments": 1},
    {"id": "synthv1", "title": "Studio instruments: synthv1", "size_mb": 690,
     "about": "rncbc's synthv1, a classic two-oscillator synthesizer with many settings and one sound to start "
              "from; it brings Qt with it", "licence": "GPL 2 or later", "instruments": 1},
    {"id": "gm-fluidr3", "title": "Studio instruments: FluidR3 sound set", "size_mb": 220,
     "about": "another sound for every Real instrument: FluidR3 GM, Frank Wen's General MIDI soundfont, "
              "bright and full", "licence": "MIT (the sounds), GPL 2 or later (the player)", "instruments": 1,
     "gm": "fluidr3"},
    {"id": "gm-musescore", "title": "Studio instruments: MuseScore General sound set", "size_mb": 285,
     "about": "another sound for every Real instrument: MuseScore General, the soundfont of MuseScore, "
              "with better pianos, strings and drums", "licence": "MIT (the sounds), GPL 2 or later (the player)",
     "instruments": 1, "gm": "musescore"},
]
BY_ID = {p["id"]: p for p in PACKS}
LINE = "Get more instruments..."       # the last kind but one in the Sounds window
FOLDER = "instrument-packs"

# The sound sets of Real instruments: GeneralUser GS comes with Sona
# Studio; the others come with a pack.
GM_SETS = [
    {"id": "generaluser", "name": "GeneralUser GS", "key": sounds.GM_SYNTH, "pack": None,
     "about": "S. Christian Collins's soundfont, which comes with Sona Studio: even and clear"},
    {"id": "fluidr3", "name": "FluidR3", "key": "LV2:urn:sona-studio:gmsynth:fluidr3", "pack": "gm-fluidr3",
     "about": "Frank Wen's soundfont: bright and full"},
    {"id": "musescore", "name": "MuseScore General", "key": "LV2:urn:sona-studio:gmsynth:musescore",
     "pack": "gm-musescore", "about": "MuseScore's soundfont: better pianos, strings and drums"},
]
GM_BY_ID = {s["id"]: s for s in GM_SETS}
GM_BY_KEY = {s["key"]: s for s in GM_SETS}
GM_DEFAULT = "generaluser"


def package(pack):
    """The name a pack is installed by: sona add sona-studio-instruments-helm."""
    return "sona-studio-instruments-" + pack["id"]


def size_words(pack):
    return f"about {pack['size_mb']} MB"


def popular_words(pack):
    """Its words in Sona Manager's Popular Software (popular.json)."""
    return (f"more instruments for Sona Studio: {pack['about']}; {size_words(pack)}. "
            "In Sona Studio: O, then Get more instruments")


# ----- installed or not -----

def marker(prefix, pack_id):
    return os.path.join(prefix, "share", "sona-studio", FOLDER, pack_id + ".json")


def installed(environ=None):
    """{id: what its file says} for every pack that is installed (in the
    places the engine looks for plugins: effectpacks.prefixes)."""
    found = {}
    for prefix in effectpacks.prefixes(environ):
        for pack in PACKS:
            path = marker(prefix, pack["id"])
            if pack["id"] in found or not os.path.isfile(path):
                continue
            try:
                with open(path) as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
            found[pack["id"]] = data if isinstance(data, dict) else {}
    return found


def rows(have):
    """The lines of the window: [(id, words)]."""
    out = []
    for i, pack in enumerate(PACKS):
        state = "installed" if pack["id"] in have else f"not installed, {size_words(pack)}"
        out.append((pack["id"], f"{pack['title']}, {state}. {pack['about']}. {i + 1} of {len(PACKS)}"))
    return out


def install_command(pack, what="add", environ=None, sudo_ok=None, name=None):
    """As effectpacks.install_command, for an instrument pack (name: the
    packages, for several at once)."""
    return effectpacks.install_command(pack, what, environ, sudo_ok, name=name or package(pack))


# ----- the sound sets of Real instruments -----

def _config_file():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "instruments.json")


def chosen_set(plugins=None):
    """The sound set the Sounds window offers Real instruments from: the one
    chosen, when its plugin is here (plugins: what the engine found;
    None: not looked at), else GeneralUser GS."""
    try:
        with open(_config_file(), encoding="utf-8") as f:
            wanted = json.load(f).get("gm_set")
    except (OSError, ValueError, AttributeError):
        wanted = None
    s = GM_BY_ID.get(wanted) or GM_BY_ID[GM_DEFAULT]
    if plugins is not None and not sounds.has_plugin(plugins, s["key"]):
        return GM_BY_ID[GM_DEFAULT]
    return s


def choose_set(set_id):
    """Keeps the choice of sound set. Returns its words."""
    s = GM_BY_ID[set_id]
    path = _config_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"gm_set": set_id}, f)
    os.replace(tmp, path)
    return (f"Real instruments now come from {s['name']}. Tracks that have one already keep the sound set "
            "they were given; choose their instrument again to hear it from this one.")


def set_lines(plugins):
    """The lines of the choice of sound set: [(set, words)], each said with
    whether it is here."""
    now = chosen_set(plugins)
    out = []
    for s in GM_SETS:
        here = sounds.has_plugin(plugins, s["key"])
        state = ("chosen" if s is now else "here") if here else \
            f"not installed: Enter opens Get more instruments ({size_words(BY_ID[s['pack']])})"
        out.append((s, f"{s['name']}, {state}. {s['about']}"))
    return out


def set_of(instrument):
    """The sound set a track's Real instrument is played from, or None for
    any other instrument."""
    if not instrument or instrument.get("kind") != "plugin":
        return None
    return GM_BY_KEY.get(instrument.get("plugin"))


def gm_instrument(n, gm_set):
    """Real instrument number n (General MIDI, 0 to 127) from a set."""
    name = "General MIDI Synth" + ("" if gm_set["id"] == GM_DEFAULT else f", {gm_set['name']}")
    return {"kind": "plugin", "plugin": gm_set["key"], "name": sounds.GM_NAMES[n], "plugin_name": name,
            "midi_program": n}


def set_here(gm_set, environ=None):
    """Whether a sound set is on this computer (its pack is installed;
    GeneralUser GS always is)."""
    return gm_set["pack"] is None or gm_set["pack"] in installed(environ)


def missing_sets(song, environ=None):
    """The sound sets the song's tracks use that are not on this computer
    (they play GeneralUser GS instead): [set]."""
    gone = []
    for t in song.tracks:
        s = set_of(t.get("instrument"))
        if s and s not in gone and not set_here(s, environ):
            gone.append(s)
    return gone


def missing_sets_words(song, environ=None):
    """What is said when a song is opened whose sound sets are not here."""
    gone = missing_sets(song, environ)
    if not gone:
        return None
    names = " and ".join(s["name"] for s in gone)
    return (f"This song's Real instruments use the sound set {names}, which is not on this computer, so they "
            "play GeneralUser GS. Get it in the Sounds window (O), under Get more instruments. "
            "Nothing is lost when the song is saved.")


def engine_plugin(key, environ=None):
    """The plugin the engine is to load for a key: a sound set that is not
    here is played by the General MIDI Synth that comes with Sona Studio."""
    s = GM_BY_KEY.get(key)
    if s is not None and not set_here(s, environ):
        return sounds.GM_SYNTH
    return key


# ----- what came with a pack -----

def instrument_keys(plugins):
    return {p["key"] for p in plugins}


def new_instruments(before_keys, plugins):
    """The instruments found now that were not before (one of each format)."""
    return [p for p in sounds.usable(plugins) if p["key"] not in before_keys]


def found_words(pack, new):
    """What is said when the engine has looked again after installing."""
    if not new:
        return (f"{pack['title']} is installed, but Sona Studio found no new instruments in it. "
                "Press F5 in the Sounds window to look again; if they are still not there, restart "
                "Sona Studio.")
    if pack.get("many"):
        names = [plain_name(p) for p in new]
        return (f"{pack['title']} are installed. {len(new)} new instrument{'s' if len(new) != 1 else ''} in the Sounds "
                f"window: {', '.join(names[:6])}{', and more' if len(names) > 6 else ''}. The sound sets are chosen "
                "under Real instruments' sound set.")
    if pack.get("gm"):
        s = GM_BY_ID[pack["gm"]]
        return (f"{pack['title']} is installed. To hear Real instruments from it, choose it in the Sounds "
                f"window, under Real instruments' sound set. It is {s['name']}.")
    names = [plain_name(p) for p in new]
    some = ", ".join(names[:6]) + (", and more" if len(names) > 6 else "")
    n = len(new)
    return (f"{pack['title']} is installed. {n} new instrument{'s' if n != 1 else ''} in the Sounds "
            f"window: {some}.")


# ----- Helm's own sounds -----

# Helm keeps its sounds as files, which only its window opens. Each is the
# whole state of the plugin (JSON), so Sona Studio hands one to Helm as its
# state (as kits.py does for Geonkick), made anew each time from the file.
HELM = "LV2:http://tytel.org/helm"
HELM_KINDS = {"Arp": "arpeggio", "Bass": "bass", "Chip": "chiptune", "Harsh": "harsh", "Keys": "keys",
              "Lead": "lead", "Pad": "pad", "Percussion": "drums", "SFX": "effect"}


def helm_folder(environ=None):
    """Where Helm's sounds are: share/helm/patches of the pack (in the
    places the engine looks for plugins), or SONA_STUDIO_HELM_PATCHES."""
    environ = os.environ if environ is None else environ
    if environ.get("SONA_STUDIO_HELM_PATCHES"):
        return environ["SONA_STUDIO_HELM_PATCHES"]
    for prefix in effectpacks.prefixes(environ):
        path = os.path.join(prefix, "share", "helm", "patches")
        if os.path.isdir(path):
            return path
    return None


def helm_sounds(plugin, label, folder=None):
    """Helm's sounds as sounds of its kind: "Grit Bass, bass", by kind."""
    folder = folder or helm_folder()
    if plugin.get("key") != HELM or not folder:
        return []
    out = []
    for where, dirs, files in os.walk(folder):
        dirs.sort()
        group = HELM_KINDS.get(os.path.basename(where), "")
        for f in sorted(files):
            if not f.endswith(".helm"):
                continue
            name = re.sub(r"^(?:[A-Z]{2,4} )", "", f[:-5]).strip() or f[:-5]     # "CM Grit Bass": its maker's letters
            out.append({"label": name + (f", {group}" if group else ""), "kind_label": label,
                        "instrument": {"kind": "plugin", "plugin": HELM, "name": name, "plugin_name": plugin["name"],
                                       "helm": os.path.relpath(os.path.join(where, f), folder), "group": group}})
    return order_by_kind(out)


def helm_state(rel, folder=None):
    """Helm's whole state for one of its sounds, or None when the file is
    not on this computer (or the name tries to leave the folder)."""
    from . import kits
    folder = folder or helm_folder()
    if not folder or not isinstance(rel, str) or os.path.isabs(rel):
        return None
    base = os.path.realpath(folder)
    path = os.path.realpath(os.path.join(base, rel))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        return kits.lv2_state("http://tytel.org/helm", "urn:juce:stateBinary", f.read())


# ----- the names of the packs' sounds -----

# The packs' plugins whose own names say little, by the name they give
# themselves: the name the Sounds window gives them.
PLAIN_NAMES = {"Noize Mak3r": "TAL-NoiseMaker", "Obxd": "OB-Xd", "String machine": "String Machine",
               "helm": "Helm"}
# Sounds of theirs that are left out: a starting point to be changed in
# the plugin's window, silent as it is.
HIDDEN_PROGRAMS = {"String machine": {"003-Default [All in left]"}}


def plain_name(plugin):
    """A plugin's name in the Sounds window (one made for Windows keeps
    its own, with "(Windows)")."""
    if plugin.get("windows"):
        return sounds.offered_name(plugin)
    return PLAIN_NAMES.get(plugin["name"], plugin["name"])


# TAL-NoiseMaker names its sounds with a kind first: "BS Big Bass TAL".
TAL_KINDS = {"BS": "bass", "LD": "lead", "PD": "pad", "KB": "keys", "ARP": "arpeggio", "FX": "effect",
             "DR": "drums", "CH": "chord", "SY": "synth", "ORG": "organ", "PL": "pluck", "SQ": "sequence",
             "STR": "strings", "BR": "brass", "VOX": "voice", "BL": "bell"}
# Helm, String Machine and others: a kind from a word in the name.
KIND_WORDS = [("drum", "drums"), ("kick", "drums"), ("snare", "drums"), ("hat", "drums"), ("perc", "drums"),
              ("shaker", "drums"), ("bass", "bass"), ("sub", "bass"), ("lead", "lead"), ("pad", "pad"),
              ("string", "strings"), ("piano", "keys"), ("organ", "organ"), ("key", "keys"), ("pluck", "pluck"),
              ("bell", "bell"), ("arp", "arpeggio"), ("brass", "brass"), ("choir", "voice"), ("vox", "voice"),
              ("voice", "voice"), ("fx", "effect"), ("sweep", "effect"), ("noise", "effect"), ("chord", "chord"),
              ("seq", "sequence")]
KIND_ORDER = ["bass", "lead", "pad", "strings", "keys", "organ", "pluck", "bell", "brass", "voice", "chord",
              "arpeggio", "sequence", "synth", "chiptune", "harsh", "drums", "effect"]
# The plugins of the packs whose sounds are given kinds (by the name the
# plugin gives itself).
NAMED_PLUGINS = {"Noize Mak3r", "TAL-NoiseMaker", "Helm", "String machine"}
_TAL = re.compile(r"^(?P<kind>[A-Z]{2,3})\s+(?P<name>.+?)(?:\s+[A-Z]{2,3})?$")
_NUMBERED = re.compile(r"^\d{1,4}\s*-\s*")


def kind_of(name):
    words = name.lower()
    for word, kind in KIND_WORDS:
        if re.search(r"(?<![a-z])" + word, words):
            return kind
    return ""


def plain_program(plugin_name, text):
    """(name, kind) for a sound of a pack's plugin, or None to leave it to
    sounds.program_name: 'LD Dirty Snow AS' of TAL-NoiseMaker is
    ('Dirty Snow', 'lead'); "004-Plain 8' 1" of String Machine is
    ("Plain 8' 1", 'strings')."""
    if plugin_name not in NAMED_PLUGINS:
        return None
    text = str(text).strip().lstrip("!").strip()     # ("! Startup Juno Osc TAL": the first, which it starts with)
    m = _TAL.match(text)
    if m and m.group("kind") in TAL_KINDS:
        return m.group("name").strip(), TAL_KINDS[m.group("kind")]
    name = _NUMBERED.sub("", text).strip() or text
    kind = kind_of(name) or ("strings" if plugin_name == "String machine" else "")
    return name, kind


def order_by_kind(sound_lines):
    """Sounds with a kind ("group") sorted by it, in KIND_ORDER, then name."""
    def key(s):
        g = (s.get("instrument") or {}).get("group", "")
        return (KIND_ORDER.index(g) if g in KIND_ORDER else len(KIND_ORDER), s["label"].lower())
    return sorted(sound_lines, key=key)
