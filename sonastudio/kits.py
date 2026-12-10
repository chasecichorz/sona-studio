"""Recorded drum kits, played by DrumGizmo.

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

No window here.
"""

import base64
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
