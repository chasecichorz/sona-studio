"""Recorded drum kits, played by DrumGizmo, and synthesized ones, played
by Geonkick.

DrumGizmo (LGPL 3 or later) plays drum kits recorded with a microphone on
each drum and more around the kit. It comes with Sona Studio; the kits are
big, so each person downloads the ones they want (samples.py, "Get sampled
instruments": DrumGizmo kits). When one is got, its recordings are mixed
into two channels (drumgizmo_stereo) and its key map is moved to the
General MIDI drum keys where it needs that (drumgizmo_midimap), which
Sona Studio's drum loops use.

DrumGizmo has no programs, and chooses its kit on its own screen, which
the screen reader cannot use. So Sona Studio gives it its kit the way a
song gives a plugin its whole state: an LV2 state, made here, with the
kit's files in it. A track keeps only which kit it is:

    {"kind": "plugin", "plugin": DRUMGIZMO, "plugin_name": "DrumGizmo",
     "name": "DRS kit", "drumgizmo": "dg-drskit/drskit/.../DRSKit (Sona stereo).xml",
     "midimap": "dg-drskit/drskit/.../Midimap.xml", "pack": "drskit"}

(paths under the samples folder), so a song opened on another computer
finds the kit where that computer keeps it. DrumGizmo has no settings
Sona Studio can show, so its state is always made anew from the kit.

Geonkick (GPL 3) makes its drums from numbers, as a synthesizer does, and
comes with Sona Studio with the kits and kicks of its own presets (made by
the people named in GEONKICK_KITS and GEONKICK_KICKS). It too chooses its
kit on its own screen, so it too is given its kit as its LV2 state: the
kit's own file (JSON), with every drum moved to the General MIDI key it
belongs on and to Geonkick's first output, which is the one a track hears.
A track keeps only which kit or kick it is ("geonkick": its file under
Geonkick's presets folder), and its state is made anew each time.

No window here.
"""

import base64
import json
import os
from xml.sax.saxutils import escape, quoteattr

DRUMGIZMO = "LV2:http://drumgizmo.org/lv2"

_B64 = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"


def juce_b64(data):
    """JUCE's own base 64 (MemoryBlock::toBase64Encoding): "SIZE." and six
    bits a letter, the lowest first."""
    out = []
    for at in range(0, len(data), 3):          # three bytes are four letters
        n = int.from_bytes(data[at:at + 3], "little")
        out += [_B64[(n >> s) & 63] for s in (0, 6, 12, 18)]
    letters = (len(data) * 8 + 5) // 6
    return f"{len(data)}." + "".join(out[:letters])


def lv2_state(uri, key, payload, ports=None):
    """A plugin's whole state as the engine keeps it ("x1:-1:" and what
    JUCE's LV2 host gives: the state written as Turtle, with one value)."""
    text = base64.encodebytes(payload).decode("ascii").strip()
    lines = [f"<{uri}/savedState>", "\ta pset:Preset ;", f"\tlv2:appliesTo <{uri}> ;"]
    for symbol, value in (ports or {}).items():
        lines += ["\tlv2:port [", f'\t\tlv2:symbol "{symbol}" ;', f"\t\tpset:value {value}", "\t] ;"]
    lines += ["\tstate:state [", f'\t\t<{key}> """{text}"""^^xsd:base64Binary', "\t] .", ""]
    return "x1:-1:" + juce_b64(("\n".join(lines)).encode("utf-8") + b"\0")


# ----- DrumGizmo -----

DRUMGIZMO_CONFIG = {
    "enable_velocity_modifier": "true", "velocity_modifier_falloff": "0.500000",
    "velocity_modifier_weight": "0.250000", "velocity_stddev": "0.450000",
    "sample_selection_f_close": "0.850000", "sample_selection_f_diverse": "0.160000",
    "sample_selection_f_random": "0.070000", "enable_velocity_randomiser": "false",
    "velocity_randomiser_weight": "0.100000", "enable_resampling": "true", "resampling_quality": "0.700000",
    "disk_cache_upper_limit": "1073741824", "disk_cache_chunk_size": "1048576", "disk_cache_enable": "true",
    "enable_bleed_control": "false", "master_bleed": "1.000000", "enable_latency_modifier": "false",
    "latency_laid_back_ms": "0.000000", "latency_stddev": "2.000000", "latency_regain": "0.900000",
    "enable_powermap": "false", "enable_voice_limit": "false", "voice_limit_max": "15",
    "voice_limit_rampdown": "0.500000",
}


def drumgizmo_state(kit_file, midimap_file):
    """DrumGizmo's state with a kit and its key map: the files are named
    with their whole path, as DrumGizmo keeps them."""
    values = {"drumkitfile": kit_file, "midimapfile": midimap_file}
    values.update(DRUMGIZMO_CONFIG)
    xml = '<config version="1.0">\n' + "".join(
        f'  <value name={quoteattr(k)}>{escape(v)}</value>\n' for k, v in values.items()) + "</config>"
    return lv2_state("http://drumgizmo.org/lv2", "http://drumgizmo.org/lv2/atom#config", xml.encode("utf-8"),
                     ports={"lv2_freewheel": "0.0"})


def _side(name):
    """'L' or 'R' for a channel of a stereo pair (overheads, room), None
    for one microphone on one drum."""
    n = name.lower().replace("_", "-").replace(" ", "-").strip()
    for side, word in (("L", "left"), ("R", "right")):
        if n == side.lower() or n.endswith(word) or n.endswith("-" + side.lower()):
            return side
    for side in ("l", "r"):
        for pair in ("amb", "oh", "room", "overhead", "overheads", "ambience", "ambient", "pzm", "far", "close"):
            if n.endswith(pair + side) or n.endswith(pair + "s" + side):
                return side.upper()
    return None


def wav_channels(path):
    """How many channels a WAV file has (from its header), or 0."""
    import struct
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return 0
            while True:
                chunk = f.read(8)
                if len(chunk) < 8:
                    return 0
                tag, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
                if tag == b"fmt ":
                    return struct.unpack("<HH", f.read(4))[1]
                f.seek(size + (size & 1), 1)
    except OSError:
        return 0


def _mix_command(ffmpeg, parts, out):
    """ffmpeg's command that mixes a sample's microphones into two
    channels: parts are (file, channel in it counted from 1, side), side
    'L', 'R' or None (in the middle: half in each)."""
    files = []
    for f, _c, _s in parts:
        if f not in files:
            files.append(f)
    counts = [max(1, wav_channels(f)) for f in files]
    first = {f: sum(counts[:i]) for i, f in enumerate(files)}
    left, right = [], []
    for f, c, side in parts:
        n = first[f] + c - 1
        if side == "L":
            left.append(f"c{n}")
        elif side == "R":
            right.append(f"c{n}")
        else:
            left.append(f"0.5*c{n}")
            right.append(f"0.5*c{n}")
    pan = "pan=stereo|c0=" + ("+".join(left) or "0*c0") + "|c1=" + ("+".join(right) or "0*c0")
    cmd = [ffmpeg, "-nostdin", "-loglevel", "error", "-y"]
    for f in files:
        cmd += ["-i", f]
    graph = (("".join(f"[{i}:a]" for i in range(len(files))) + f"amerge=inputs={len(files)},")
             if len(files) > 1 else "") + pan
    return cmd + ["-filter_complex", graph, "-c:a", "pcm_f32le", out]


def drumgizmo_stereo(kit_path, ffmpeg="ffmpeg", progress=None, cancel=None):
    """A recorded kit has a microphone on each drum and pairs over and
    around the kit, each its own channel (8 to 16 of them). DrumGizmo puts
    each on an output of its own, and Sona Studio's track hears only the
    first two (the kick and snare microphones, say). So each recording is
    mixed, once, into two channels, as a sound engineer's first rough mix
    would: the pairs stay left and right, each drum's own microphone is in
    the middle. A copy of the kit, beside it, plays those; the
    multi-channel recordings are then removed (they are not needed, and
    the mixed ones take far less room). Returns the copy's path.
    progress(done, total) now and then; cancel: a threading.Event."""
    import subprocess
    import xml.etree.ElementTree as ET
    folder = os.path.dirname(kit_path)
    kit = ET.parse(kit_path).getroot()
    kit_channels = [c.get("name", "") for c in kit.iter("channel")]
    channels = kit.find("channels")
    for c in list(channels):
        channels.remove(c)
    for side in ("L", "R"):
        ET.SubElement(channels, "channel", name=side)
    jobs, trees = [], []
    for inst in kit.iter("instrument"):
        if not inst.get("file"):
            continue
        maps = {m.get("in"): m.get("out", m.get("in")) for m in inst.findall("channelmap")}
        main = any(m.get("main") == "true" for m in inst.findall("channelmap"))
        inst_path = os.path.join(folder, inst.get("file"))
        tree = ET.parse(inst_path)
        root = tree.getroot()
        here = os.path.dirname(inst_path)
        stem = os.path.splitext(os.path.basename(inst_path))[0]
        mixed_dir = os.path.join(here, "sona-stereo")
        for n, sample in enumerate(root.iter("sample")):
            parts = []
            for af in list(sample.findall("audiofile")):
                ch = af.get("channel", "")
                out = maps.get(ch, ch)
                # (A trigger's channel is the pulse that drove a drum module,
                # not a sound to hear.)
                if out in kit_channels and "trigger" not in out.lower():
                    src = os.path.realpath(os.path.join(here, af.get("file", "")))
                    if not src.startswith(os.path.realpath(folder) + os.sep):
                        raise ValueError("a kit file names a recording outside the kit")
                    parts.append((src, int(af.get("filechannel", "1")), _side(out)))
                sample.remove(af)
            if not parts:
                continue
            out_file = os.path.join(mixed_dir, f"{stem}-{n + 1}.wav")
            jobs.append((parts, out_file))
            for c, side in ((1, "L"), (2, "R")):
                ET.SubElement(sample, "audiofile", channel=side, file=os.path.relpath(out_file, here),
                              filechannel=str(c))
        own = root.find("channels")
        if own is not None:
            for c in list(own):
                own.remove(c)
            for side in ("L", "R"):
                ET.SubElement(own, "channel", name=side)
        copy = os.path.join(here, stem + ".sona-stereo.xml")
        trees.append((tree, copy))
        inst.set("file", os.path.relpath(copy, folder))
        for m in list(inst.findall("channelmap")):
            inst.remove(m)
        for side in ("L", "R"):
            ET.SubElement(inst, "channelmap", {"in": side, "out": side, **({"main": "true"} if main else {})})
    for i, (parts, out_file) in enumerate(jobs):
        if cancel is not None and cancel.is_set():
            raise InterruptedError()
        os.makedirs(os.path.dirname(out_file), exist_ok=True)
        r = subprocess.run(_mix_command(ffmpeg, parts, out_file), stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            raise ValueError("a recording of the kit could not be mixed: " + r.stderr.strip()[-200:])
        if progress:
            progress(i + 1, len(jobs))
    for tree, copy in trees:
        tree.write(copy, encoding="utf-8", xml_declaration=True)
    copy = os.path.splitext(kit_path)[0] + " (Sona stereo).xml"
    ET.ElementTree(kit).write(copy, encoding="utf-8", xml_declaration=True)
    # The recordings no longer needed: every one the mixed kit does not
    # play (those of the kit's other versions too).
    keep = {os.path.realpath(out_file) for _parts, out_file in jobs}
    for where, _dirs, files in os.walk(folder):
        for f in files:
            path = os.path.realpath(os.path.join(where, f))
            if f.lower().endswith((".wav", ".flac", ".ogg")) and path not in keep:
                try:
                    os.remove(path)
                except OSError:
                    pass
    return copy


def drumgizmo_midimap(path, gm):
    """The kit's key map, or, when its drums are not on the General MIDI
    keys, a copy beside it with them moved (gm: key -> key; 0 leaves one
    out). Returns the path to use."""
    if not gm:
        return path
    import xml.etree.ElementTree as ET
    keys = {int(k): int(v) for k, v in gm.items()}
    tree = ET.parse(path)
    root = tree.getroot()
    for m in list(root.iter("map")):
        note = int(m.get("note", "-1"))
        new = keys.get(note, note)
        if not new:
            root.remove(m)
        else:
            m.set("note", str(new))
    copy = os.path.splitext(path)[0] + " (General MIDI).xml"
    tree.write(copy, encoding="utf-8", xml_declaration=True)
    return copy


# ----- Geonkick -----
#
# Geonkick's LV2 plugin, as it comes, does not say which of its outputs is
# the main one, and JUCE's LV2 host then takes the one whose name sorts
# first: "Audition", where Geonkick plays only what its own screen tries
# out. So every track with Geonkick was silent. The copy that comes with
# Sona Studio says its first output is the main one (package.nix).

GEONKICK = "LV2:http://geonkick.org/geonkick"
GEONKICK_STATE_KEY = "http://geonkick.org/geonkick#state"

# Geonkick's kits that are drum kits, and where their drums go: the kit's
# own key -> the General MIDI key, which Sona Studio's drum loops play. A
# drum with no place there keeps its own key (below the General MIDI drums,
# where no loop plays it; a MIDI keyboard still can). Left out: the AVL
# kit (16 MB of recordings in one file; the real AVL drum kits come with
# Sona Studio anyway) and the bells (not drums).
GEONKICK_KITS = [
    {"id": "timekit", "file": "TimeKit/TimeKit.gkit", "name": "Time kit",
     "about": "an electronic kit: kick, snares, clap, hi-hats and a shaker",
     "by": "Iurie Nistor", "license": "CC BY 4.0",
     # Kick, snare, the second snare, clap, closed, pedal and open hi-hat, shaker.
     "keys": {24: 36, 26: 38, 28: 40, 27: 39, 30: 42, 32: 44, 34: 46, 58: 70}},
    {"id": "dsos", "file": "DSoS/DSoS.gkit", "name": "Dark Side of Synth kit",
     "about": "an electronic kit: kick, snare and hi-hat, and two tuned synth hits",
     "by": "Dark Side of Synth", "license": "CC BY 4.0",
     "keys": {24: 36, 26: 38, 30: 42}},
    {"id": "unfa", "file": "UnfaTutorial/UnfaTutorial.gkit", "name": "Unfa's kit",
     "about": "kicks for many styles (808, hardstyle, drum and bass, psytrance), snares, hi-hats and a crash",
     "by": "Unfa", "license": "CC BY 4.0",
     # The acoustic kick, the simple snare, the clap snare, two hi-hats, the
     # crash; the other kicks and snares stay on their own keys.
     "keys": {24: 36, 33: 38, 27: 39, 32: 42, 34: 46, 37: 49}},
    {"id": "samba", "file": "DigitalSamba/DigitalSamba.gkit", "name": "Digital samba kit",
     "about": "synthesized samba drums: kicks, surdos, snares, hi-hats, a cowbell and a ride",
     "by": "Bart Brouns", "license": "CC BY-SA 4.0",
     # The kick (two layers), the metal snare, the gunshot snare, the thump
     # snare (left and right), the soft high snare as the clap, the closed
     # and open hi-hats, the high surdo as a tom, the low surdo's second
     # hit, the cowbell and the ride.
     "keys": {24: 36, 28: 38, 30: 40, 31: 37, 35: 39, 32: 42, 34: 46, 38: 45, 40: 43, 44: 56, 39: 51}},
]

# Geonkick's collections of single kicks. Each kick is a sound of its own,
# played on the two kick keys only (35 and 36), so a drum loop on its track
# plays just its kicks: a kick of its own under the drums.
GEONKICK_KICKS = [
    {"id": "sp", "folder": "SPKickPresetsVol1", "name": "SP kick presets", "by": "Oleh Bardiuk",
     "license": "CC0"},
    {"id": "toni", "folder": "ToniLinkTechnoKicks", "name": "Techno kicks", "by": "Toni Link",
     "license": "CC BY 4.0", "inner_names": True},
    {"id": "harald", "folder": "HaraldReveryKicks", "name": "Harald Revery kicks", "by": "Harald Revery",
     "license": "CC0"},
]

GEONKICK_PAGE = "https://geonkick.org"


def geonkick_folder():
    """Geonkick's presets that come with Sona Studio (package.nix)."""
    return os.environ.get("SONA_STUDIO_GEONKICK", "")


def _geonkick_file(rel, folder=None):
    """The file of a kit or kick, or None (not there, or a name that tries
    to leave the folder)."""
    base = folder if folder is not None else geonkick_folder()
    if not base or not isinstance(rel, str) or not rel or os.path.isabs(rel):
        return None
    base = os.path.realpath(base)
    path = os.path.realpath(os.path.join(base, rel))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        return None
    return path


def _kick_name(path, collection):
    """A kick's name as it is said: "Techno kick 1", "B kick", "Kick 17"."""
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        with open(path, encoding="utf-8") as f:
            inner = (json.load(f).get("kick") or {}).get("name", "")
    except (OSError, ValueError, AttributeError):
        inner = ""
    # (The names inside are not to be trusted everywhere: the SP kicks are
    # called "Default" and "kick-0". Toni Link's are "Techno Kick 01".)
    name = inner if collection.get("inner_names") and inner and inner != "Default" else stem
    if name.isdigit():
        name = "Kick " + name
    words = name.replace("-", " ").replace("_", " ").split()
    words = [str(int(w)) if w.isdigit() else w for w in words]
    text = " ".join(words)
    return text[:1].upper() + text[1:].lower() if text else collection["name"]


def geonkick_sounds(folder=None):
    """What Geonkick offers on drum tracks: (kits, kicks), each a list of
    {"label", "instrument"}, the kits as drum kits, the kicks in a kind of
    their own."""
    base = folder if folder is not None else geonkick_folder()
    kits_out, kicks_out = [], []
    if not base or not os.path.isdir(base):
        return kits_out, kicks_out
    for k in GEONKICK_KITS:
        if _geonkick_file(k["file"], base):
            kits_out.append({"label": f"{k['name']}, synthesized drums, made by Geonkick",
                             "instrument": {"kind": "plugin", "plugin": GEONKICK, "plugin_name": "Geonkick",
                                            "name": k["name"], "geonkick": k["file"]}})
    for c in GEONKICK_KICKS:
        try:
            files = sorted(f for f in os.listdir(os.path.join(base, c["folder"])) if f.endswith(".gkick"))
        except OSError:
            continue
        for f in files:
            rel = c["folder"] + "/" + f
            name = _kick_name(os.path.join(base, rel), c)
            kicks_out.append({"label": f"{name}, by {c['by']}",
                              "instrument": {"kind": "plugin", "plugin": GEONKICK, "plugin_name": "Geonkick",
                                             "name": name, "geonkick": rel}})
    return kits_out, kicks_out


def _geonkick_kit_json(rel, path):
    """The kit as Geonkick is to have it: every drum on its General MIDI
    key and on the first output. A single kick (.gkick) becomes a kit of
    two copies of it, on the two kick keys."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if path.endswith(".gkick"):
        drums = []
        for i, key in enumerate((36, 35)):
            d = json.loads(json.dumps(data))
            d.setdefault("kick", {}).update({"id": i, "playing_key": key})
            drums.append(d)
        kit = {"KitAppVersion": (data.get("kick") or {}).get("PercussionAppVersion", 197632),
               "name": "Kick", "author": "", "url": "", "percussions": drums}
    else:
        keys = next((k["keys"] for k in GEONKICK_KITS if k["file"] == rel), {})
        kit = data
        for i, d in enumerate(kit.get("percussions", [])):
            kick = d.setdefault("kick", {})
            kick["id"] = i
            old = kick.get("playing_key", -1)
            kick["playing_key"] = keys.get(old, old)
    for d in kit.get("percussions", []):
        d["kick"]["channel"] = 0            # the first output: the one the track hears
        d["kick"]["midiChannel"] = -1       # every MIDI channel
        d["kick"]["mute"] = d["kick"]["solo"] = False
        # A "tuned" drum plays on every key, at the key's pitch, as a
        # synthesizer would: in a drum kit it would sound on every hit.
        d["kick"]["tuned_output"] = False
    return kit


def geonkick_state(rel, folder=None):
    """Geonkick's state with a kit or a kick (its file under Geonkick's
    presets folder), or None when that is not on this computer."""
    path = _geonkick_file(rel, folder)
    if path is None:
        return None
    try:
        kit = _geonkick_kit_json(rel, path)
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    payload = json.dumps(kit, separators=(",", ":")).encode("utf-8")
    return lv2_state("http://geonkick.org/geonkick", GEONKICK_STATE_KEY, payload)


GEONKICK_LICENSE_URLS = {
    "CC0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
}


def geonkick_credits(instruments):
    """The Geonkick kits and kicks a song uses, or None: [(name, by,
    licence)], the CC BY ones first."""
    seen = []
    for inst in instruments:
        rel = inst.get("geonkick") if isinstance(inst, dict) else None
        if not isinstance(rel, str):
            continue
        for k in GEONKICK_KITS:
            if k["file"] == rel and (k["name"] + " (Geonkick)", k["by"], k["license"]) not in seen:
                seen.append((k["name"] + " (Geonkick)", k["by"], k["license"]))
        for c in GEONKICK_KICKS:
            if rel.startswith(c["folder"] + "/") and (c["name"] + " (Geonkick)", c["by"], c["license"]) not in seen:
                seen.append((c["name"] + " (Geonkick)", c["by"], c["license"]))
    return sorted(seen, key=lambda x: (x[2] == "CC0", x[0].lower())) or None


def geonkick_credits_text(instruments):
    """The credits file's part for Geonkick's kits and kicks, or None."""
    found = geonkick_credits(instruments)
    if not found:
        return None
    by = [f for f in found if f[2] != "CC0"]
    cc0 = [f for f in found if f[2] == "CC0"]
    lines = ["Credits for the synthesized drums (Geonkick's presets)", ""]
    if by:
        lines += ["These sounds are under a Creative Commons Attribution licence. If you share or",
                  "publish this song, these credits must go with it (in the description, for example).", ""]
        lines += [f"{n} by {b}, {GEONKICK_PAGE}, licensed {lic} ({GEONKICK_LICENSE_URLS.get(lic, '')})."
                  for n, b, lic in by] + [""]
    if cc0:
        lines += ["With thanks: these sounds were given to everyone (CC0, no credit needed).", ""]
        lines += [f"{n} by {b}, {GEONKICK_PAGE}" for n, b, _lic in cc0] + [""]
    return "\n".join(lines)


def geonkick_needs_credit(instruments):
    return any(lic != "CC0" for _n, _b, lic in geonkick_credits(instruments) or [])
