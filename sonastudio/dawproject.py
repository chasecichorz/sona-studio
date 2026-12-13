"""DAWproject (.dawproject): exchange songs with other music programs
(Bitwig Studio, Studio One, Cubase, REAPER, Waveform). No window here, so
the tests can try it all; ui_sharing.py is the window's side.

A DAWproject file is a ZIP file holding:
    metadata.xml    the song's title and a short note
    project.xml     tracks, buses, volume, pan, mute, solo, tempo changes,
                    time signatures, markers, note clips, audio clips and
                    volume/pan/mute automation
    audio/...       every sound file the song uses

What travels: tracks, names, volume, pan, mute, solo, buses and sends,
tempo and tempo changes, time signatures, markers and sections, note
clips (with their notes and velocities), audio clips (with their sound
files, fades and trim), and volume, pan and mute automation.
What does not travel: plugin settings (each studio keeps them in its own
way). On import, Sona Studio says which plugins the other program used,
and plays each track with a matching sound of its own.

Opening a DAWproject checks every name in the ZIP before anything is
written (no "..", no absolute names, no links, no password, size and
growth limits) and refuses XML with DOCTYPE or ENTITY declarations.
"""

import io
import json
import math
import os
import re
import shutil
import stat
import tempfile
import wave
import xml.etree.ElementTree as ET
import zipfile

EXTENSION = ".dawproject"
MOST_FILES = 5000
MOST_BYTES = 16 * 1000 ** 3
MOST_RATIO = 1000
STORED = (".flac", ".ogg", ".oga", ".mp3", ".opus", ".m4a")


class DawProjectError(Exception):
    """Plain words for why a DAWproject could not be read or written."""


def is_dawproject(path):
    return str(path).lower().endswith(EXTENSION)


def _safe_rel(rel):
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or "\0" in rel:
        return False
    parts = rel.split("/")
    return all(p not in ("", ".", "..") for p in parts)


def _db_to_linear(db):
    return round(10.0 ** (float(db) / 20.0), 6)


def _linear_to_db(val, lo=-60.0, hi=12.0):
    val = float(val)
    if val <= 1e-6:
        return lo
    return max(lo, min(hi, 20.0 * math.log10(val)))


def _pan_to_norm(pan_pct):
    """Sona Studio pan (-100..100) -> DAWproject normalized (0..1, 0.5 centre)."""
    return round(max(0.0, min(1.0, (float(pan_pct) / 100.0 + 1.0) / 2.0)), 6)


def _norm_to_pan(val, unit="normalized"):
    """DAWproject pan -> Sona Studio pan (-100..100)."""
    val = float(val)
    if unit == "percent":
        return max(-100, min(100, int(round(val))))
    if 0.0 <= val <= 1.0 and unit in ("normalized", "", None):
        return max(-100, min(100, int(round((val - 0.5) * 200.0))))
    if -1.0 <= val <= 1.0:
        return max(-100, min(100, int(round(val * 100.0))))
    return 0


def _clean_arc(name, used):
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name)).strip().lstrip(".") or "audio.wav"
    stem, ext = os.path.splitext(base)
    cand, n = base, 2
    while cand.lower() in used:
        cand = f"{stem}_{n}{ext}"
        n += 1
    used.add(cand.lower())
    return "audio/" + cand


def _wav_info(path):
    """(sample_rate, channels, seconds) for a WAV file, or (48000, 2, None)."""
    try:
        with wave.open(path, "rb") as w:
            rate = w.getframerate() or 48000
            ch = w.getnchannels() or 2
            secs = w.getnframes() / float(rate)
            return rate, ch, round(secs, 6)
    except (OSError, wave.Error, EOFError):
        return 48000, 2, None


def _indent(elem, level=0):
    i = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for child in elem:
            _indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = i
    elif level and (not elem.tail or not elem.tail.strip()):
        elem.tail = i


def _xml_bytes(root):
    _indent(root)
    buf = io.BytesIO()
    ET.ElementTree(root).write(buf, encoding="utf-8", xml_declaration=True)
    buf.write(b"\n")
    return buf.getvalue()


# ----- export -----

def export(song, path, resolve=None, cancel=None):
    """Writes a song as a .dawproject file. Returns
    {"tracks", "buses", "midi_clips", "audio_clips", "notes", "missing", "bytes"}."""
    from . import automation, clips, loops, mixing, octave, pan, parts
    from .song import is_audio, loop_beats

    project = ET.Element("Project", {"version": "1.0"})
    ET.SubElement(project, "Application", {"name": "Sona Studio", "version": "0.1"})

    transport = ET.SubElement(project, "Transport")
    ET.SubElement(transport, "Tempo", {"id": "tempo", "value": f"{float(song.tempo):g}", "unit": "bpm"})
    sig0 = song.meter.sig_at_bar(1)
    ET.SubElement(transport, "TimeSignature", {"id": "ts", "numerator": str(sig0[0]), "denominator": str(sig0[1])})

    structure = ET.SubElement(project, "Structure")
    bus_ch_by_id = {}
    for idx, t in enumerate(song.tracks):
        if mixing.is_bus(t):
            bus_ch_by_id[t["id"]] = f"ch_bus_{idx + 1}"

    track_ids = {}          # track["id"] -> (xml_track_id, vol_id, pan_id, mute_id)
    regular_count, bus_count = 0, 0

    for idx, t in enumerate(song.tracks):
        is_b = mixing.is_bus(t)
        if is_b:
            bus_count += 1
            tid = f"bus_{idx + 1}"
            cid = bus_ch_by_id[t["id"]]
            content = "audio"
            role = "effect"
        else:
            regular_count += 1
            tid = f"t_{idx + 1}"
            cid = f"ch_{idx + 1}"
            has_audio = any(is_audio(i["loop"]) for i in t["items"])
            has_notes = any(not is_audio(i["loop"]) for i in t["items"])
            content = "audio notes" if (has_audio and has_notes) else ("audio" if has_audio else "notes")
            role = "regular"

        dest = bus_ch_by_id.get(t.get("output")) or "master"
        te = ET.SubElement(structure, "Track", {"id": tid, "name": str(t["name"]), "contentType": content,
                                                "loaded": "true"})
        ch = ET.SubElement(te, "Channel", {"id": cid, "role": role, "audioChannels": "2", "destination": dest})
        vol_id, pan_id, mute_id = f"vol_{tid}", f"pan_{tid}", f"mute_{tid}"
        ET.SubElement(ch, "Volume", {"id": vol_id, "value": f"{_db_to_linear(t.get('volume', 0)):g}",
                                     "unit": "linear"})
        ET.SubElement(ch, "Pan", {"id": pan_id, "value": f"{_pan_to_norm(pan.of(t)):g}", "unit": "normalized"})
        ET.SubElement(ch, "Mute", {"id": mute_id, "value": "true" if t.get("mute") else "false"})
        if t.get("solo"):
            ET.SubElement(ch, "Solo", {"id": f"solo_{tid}", "value": "true"})
        sends = [s for s in (t.get("sends") or []) if s.get("to") in bus_ch_by_id]
        if sends:
            se = ET.SubElement(ch, "Sends")
            for sk, s in enumerate(sends):
                sn = ET.SubElement(se, "Send", {"id": f"send_{tid}_{sk + 1}",
                                                "destination": bus_ch_by_id[s["to"]],
                                                "type": "pre" if s.get("pre") else "post"})
                ET.SubElement(sn, "Volume", {"value": f"{_db_to_linear(s.get('db', 0)):g}", "unit": "linear"})
        track_ids[t["id"]] = (tid, vol_id, pan_id, mute_id)

    # Master track
    mt = ET.SubElement(structure, "Track", {"id": "master_t", "name": "Master", "contentType": "audio notes",
                                            "loaded": "true"})
    mch = ET.SubElement(mt, "Channel", {"id": "master", "role": "master", "audioChannels": "2"})
    ET.SubElement(mch, "Volume", {"id": "vol_master", "value": f"{_db_to_linear(song.volume):g}", "unit": "linear"})
    ET.SubElement(mch, "Pan", {"id": "pan_master", "value": "0.5", "unit": "normalized"})
    ET.SubElement(mch, "Mute", {"id": "mute_master", "value": "false"})

    # Arrangement
    arr = ET.SubElement(project, "Arrangement", {"id": "arr"})

    # Tempo automation
    if song.tempos.changes:
        ta = ET.SubElement(arr, "TempoAutomation", {"target": "tempo"})
        ET.SubElement(ta, "RealPoint", {"time": "0", "value": f"{float(song.tempo):g}", "interpolation": "hold"})
        for c in song.tempos.changes:
            b = float(c["beat"])
            ramp = float(c.get("ramp") or 0)
            if ramp > 1e-6:
                start_bpm = song.tempos.bpm_at(max(0.0, b - 1e-5)) if b > 0 else float(song.tempo)
                ET.SubElement(ta, "RealPoint", {"time": f"{b:g}", "value": f"{start_bpm:g}",
                                                "interpolation": "linear"})
                ET.SubElement(ta, "RealPoint", {"time": f"{b + ramp:g}", "value": f"{float(c['bpm']):g}",
                                                "interpolation": "hold"})
            else:
                ET.SubElement(ta, "RealPoint", {"time": f"{b:g}", "value": f"{float(c['bpm']):g}",
                                                "interpolation": "hold"})

    # Time signature automation
    if not song.meter.plain():
        tsa = ET.SubElement(arr, "TimeSignatureAutomation", {"target": "ts"})
        for bar, (num, den) in song.meter.changes:
            b = song.meter.bar_start(bar)
            ET.SubElement(tsa, "TimeSignaturePoint", {"time": f"{b:g}", "numerator": str(num),
                                                      "denominator": str(den)})

    # Markers (markers + sections)
    marks = [(float(m["beat"]), str(m["name"])) for m in song.markers]
    seen_beats = {round(b, 4) for b, _ in marks}
    for s in song.sections:
        b = float(s["beat"])
        if round(b, 4) not in seen_beats:
            marks.append((b, str(s["name"])))
            seen_beats.add(round(b, 4))
    if marks:
        marks.sort(key=lambda x: x[0])
        me = ET.SubElement(arr, "Markers")
        for b, name in marks:
            ET.SubElement(me, "Marker", {"time": f"{b:g}", "name": name})

    # Lanes
    lanes_root = ET.SubElement(arr, "Lanes", {"timeUnit": "beats"})
    audio_files = []        # [(src_path, arc_name)]
    arc_by_src = {}
    used_arcs = set()
    missing = []
    midi_clips, audio_clips, total_notes = 0, 0, 0

    def add_automation(lane_parent, owner, vol_id, pan_id, mute_id):
        for lane in automation.lanes_of(song, owner):
            what = lane.get("what")
            pts = lane.get("points") or []
            if not pts or what not in ("volume", "pan", "mute"):
                continue
            target = {"volume": vol_id, "pan": pan_id, "mute": mute_id}[what]
            if not target:
                continue
            unit = {"volume": "linear", "pan": "normalized", "mute": "bool"}[what]
            pe = ET.SubElement(lane_parent, "Points", {"target": target, "unit": unit})
            for p in pts:
                interp = "hold" if p.get("shape") == "jump" or what == "mute" else "linear"
                if what == "volume":
                    val = f"{_db_to_linear(p['value']):g}"
                    ET.SubElement(pe, "RealPoint", {"time": f"{float(p['beat']):g}", "value": val,
                                                    "interpolation": interp})
                elif what == "pan":
                    val = f"{_pan_to_norm(p['value']):g}"
                    ET.SubElement(pe, "RealPoint", {"time": f"{float(p['beat']):g}", "value": val,
                                                    "interpolation": interp})
                elif what == "mute":
                    ET.SubElement(pe, "BoolPoint", {"time": f"{float(p['beat']):g}",
                                                    "value": "true" if float(p["value"]) >= 0.5 else "false"})

    for t in song.tracks:
        tid, vol_id, pan_id, mute_id = track_ids[t["id"]]
        tl = ET.SubElement(lanes_root, "Lanes", {"track": tid, "timeUnit": "beats"})
        if t["items"]:
            ce = ET.SubElement(tl, "Clips")
            shift = octave.semitones(t)
            for item in t["items"]:
                loop = item["loop"]
                start = float(item["start"])
                dur = float(loop_beats(loop))
                name = str(loop.get("name") or "Clip")
                if is_audio(loop):
                    src = resolve(loop) if resolve else None
                    if not src or not os.path.isfile(src):
                        if name not in missing:
                            missing.append(name)
                        continue
                    arc = arc_by_src.get(src)
                    if arc is None:
                        arc = _clean_arc(src, used_arcs)
                        arc_by_src[src] = arc
                        audio_files.append((src, arc))
                    rate, ch_n, wav_secs = _wav_info(src)
                    secs = float(loop.get("seconds") or wav_secs or song.tempos.seconds_at(start + dur)
                                 - song.tempos.seconds_at(start))
                    cut = loop.get("cut") if isinstance(loop.get("cut"), dict) else {}
                    play_start = float(cut.get("from_seconds") or 0.0)
                    cs = clips.settings(loop)
                    fade_in, fade_out = cs["fade_in"], cs["fade_out"]
                    attrs = {"time": f"{start:g}", "duration": f"{dur:g}", "name": name,
                             "playStart": f"{play_start:g}", "contentTimeUnit": "seconds"}
                    if fade_in > 0:
                        attrs["fadeInTime"] = f"{fade_in:g}"
                    if fade_out > 0:
                        attrs["fadeOutTime"] = f"{fade_out:g}"
                    clip_el = ET.SubElement(ce, "Clip", attrs)
                    aud_el = ET.SubElement(clip_el, "Audio", {"sampleRate": str(rate), "channels": str(ch_n),
                                                              "duration": f"{secs:g}"})
                    ET.SubElement(aud_el, "File", {"path": arc, "external": "false"})
                    audio_clips += 1
                else:
                    if parts.is_part(loop):
                        notes = loop.get("notes") or []
                    else:
                        notes = loops.realise(loop, song.root, song.mode)
                    clip_el = ET.SubElement(ce, "Clip", {"time": f"{start:g}", "duration": f"{dur:g}",
                                                         "name": name, "playStart": "0"})
                    ne = ET.SubElement(clip_el, "Notes")
                    for n in notes:
                        pitch = max(0, min(127, int(n["pitch"]) + (0 if t["sound"] == "drums" else shift)))
                        vel = round(max(1, min(127, int(n.get("velocity", 100)))) / 127.0, 4)
                        ET.SubElement(ne, "Note", {"time": f"{float(n['beat']):g}",
                                                   "duration": f"{max(0.01, float(n['length'])):g}",
                                                   "key": str(pitch), "vel": f"{vel:g}", "channel": "0"})
                        total_notes += 1
                    midi_clips += 1
        add_automation(tl, t, vol_id, pan_id, mute_id)

    if song.automation:
        ml = ET.SubElement(lanes_root, "Lanes", {"track": "master_t", "timeUnit": "beats"})
        add_automation(ml, None, "vol_master", None, None)

    meta = ET.Element("MetaData")
    ET.SubElement(meta, "Title").text = str(song.name or "Song")
    ET.SubElement(meta, "Comment").text = "Made in Sona Studio"

    tmp = path + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            z.writestr("metadata.xml", _xml_bytes(meta))
            z.writestr("project.xml", _xml_bytes(project))
            for src, arc in audio_files:
                if cancel is not None and cancel():
                    raise DawProjectError("Stopped.")
                how = zipfile.ZIP_STORED if src.lower().endswith(STORED) else zipfile.ZIP_DEFLATED
                z.write(src, arc, compress_type=how)
        os.replace(tmp, path)
    except OSError as e:
        raise DawProjectError(f"The DAWproject file could not be written: {e.strerror or e}.") from e
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

    return {"tracks": regular_count, "buses": bus_count, "midi_clips": midi_clips,
            "audio_clips": audio_clips, "notes": total_notes, "missing": missing,
            "bytes": os.path.getsize(path)}


def export_words(file_name, info):
    from .songpackage import size_words
    parts_ = []
    if info["tracks"]:
        parts_.append(f"{info['tracks']} track{'s' if info['tracks'] != 1 else ''}")
    if info["buses"]:
        parts_.append(f"{info['buses']} bus{'es' if info['buses'] != 1 else ''}")
    if info["midi_clips"]:
        parts_.append(f"{info['midi_clips']} note clip{'s' if info['midi_clips'] != 1 else ''}")
    if info["audio_clips"]:
        parts_.append(f"{info['audio_clips']} sound clip{'s' if info['audio_clips'] != 1 else ''}")
    summary = ", ".join(parts_) if parts_ else "an empty song"
    words = [f"Exported {file_name} ({size_words(info['bytes'])}): {summary}. "
             "It is in Music, Sona Studio, and opens in Bitwig, Studio One, Cubase, REAPER and Sona Studio."]
    if info["missing"]:
        words.append("Not on this computer, so left out: " + ", ".join(info["missing"][:6])
                     + (", and more" if len(info["missing"]) > 6 else "") + ".")
    return " ".join(words)


# ----- import -----

def _check_zip(z):
    infos = z.infolist()
    if len(infos) > MOST_FILES + 2:
        raise DawProjectError(f"It holds more than {MOST_FILES} files, which a DAWproject never does.")
    total = 0
    for info in infos:
        if info.is_dir():
            continue
        if not _safe_rel(info.filename):
            raise DawProjectError("It names a file outside its own folder, so it was not opened.")
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise DawProjectError("It holds a link to somewhere else, so it was not opened.")
        if info.flag_bits & 0x1:
            raise DawProjectError("Part of it is locked with a password.")
        total += info.file_size
        if info.file_size > MOST_RATIO * max(info.compress_size, 1) and info.file_size > 10 ** 6:
            raise DawProjectError("A file in it would grow far too big when unpacked, so it was not opened.")
    if total > MOST_BYTES:
        from .songpackage import size_words
        raise DawProjectError(f"Unpacked it would take more than {size_words(MOST_BYTES)}.")
    return {i.filename: i for i in infos if not i.is_dir()}


def _parse_xml(raw, label):
    head = raw[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise DawProjectError(f"Its {label} uses unsafe XML declarations, so it was not opened.")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise DawProjectError(f"It is damaged: its {label} could not be read.") from e


def _tag(el):
    return el.tag.split("}", 1)[-1]


def _f(val, default=0.0):
    try:
        v = float(val)
        return default if (math.isnan(v) or math.isinf(v)) else v
    except (TypeError, ValueError):
        return default


def _guess_sound(name, has_audio, has_notes):
    if has_audio and not has_notes:
        return "recordings"
    low = str(name or "").lower()
    for words, sound in [
        (("drum", "kit", "perc", "kick", "snare", "hat", "beat"), "drums"),
        (("bass", "808", "sub"), "electric-bass"),
        (("guitar", "gtr", "strum"), "acoustic-guitar"),
        (("string", "violin", "cello", "viola", "orch"), "strings"),
        (("pad", "synth", "lead", "arp"), "synth-pad"),
        (("organ", "hammond"), "organ"),
        (("brass", "horn", "trumpet", "sax"), "brass"),
    ]:
        if any(w in low for w in words):
            return sound
    return "electric-piano"


def _read_volume_db(el, lo=-30, hi=12):
    if el is None:
        return 0
    val = _f(el.get("value"), None)
    if val is None:
        return 0
    unit = (el.get("unit") or "linear").lower()
    db = val if unit in ("decibel", "db", "decibels") else _linear_to_db(val, lo, hi)
    return max(lo, min(hi, int(round(db))))


def _read_bool(el, default=False):
    if el is None:
        return default
    v = str(el.get("value", "")).strip().lower()
    if v in ("true", "1", "yes"):
        return True
    if v in ("false", "0", "no"):
        return False
    return default


def _collect_tracks(parent, out):
    for child in parent:
        if _tag(child) == "Track":
            out.append(child)
            _collect_tracks(child, out)


def _to_beats(val, unit, tm):
    val = max(0.0, float(val))
    if unit == "seconds":
        return tm.beat_at(val)
    return val


def _dur_to_beats(start_beats, dur, unit, tm):
    dur = max(0.0, float(dur))
    if unit == "seconds":
        return max(1e-3, tm.beats_after(start_beats, dur) if hasattr(tm, "beats_after")
                   else tm.beat_at(tm.seconds_at(start_beats) + dur) - start_beats)
    return max(1e-3, dur)


def unpack(path, studio_dir, recordings_dir, cancel=None):
    """Unpacks a .dawproject into Music, Sona Studio (and Recordings when it
    has audio files). Returns (song_path, info). DawProjectError when it is
    not one or is damaged."""
    from . import audioedit, clips, markers as marks, meter, mixing, parts
    from . import songpackage, tempo as tempos
    from .song import Song, EXTENSION as SONG_EXTENSION

    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        raise DawProjectError("It is not a DAWproject file: it is damaged or another kind of file.") from e

    with z:
        members = _check_zip(z)
        if "project.xml" not in members:
            raise DawProjectError("It is not a DAWproject file: project.xml is missing.")
        project = _parse_xml(z.read("project.xml"), "project.xml")
        if _tag(project) != "Project":
            raise DawProjectError("It is not a DAWproject file.")
        meta = _parse_xml(z.read("metadata.xml"), "metadata.xml") if "metadata.xml" in members else None

        app_el = next((c for c in project if _tag(c) == "Application"), None)
        app_name = app_el.get("name", "") if app_el is not None else ""

        title = None
        if meta is not None:
            t_el = next((c for c in meta if _tag(c) == "Title"), None)
            if t_el is not None and (t_el.text or "").strip():
                title = t_el.text.strip()
        if not title:
            title = os.path.splitext(os.path.basename(path))[0] or "Song"

        name = songpackage.free_name(title, studio_dir, recordings_dir)
        song = Song(name)

        # Transport: tempo and time signature
        transport = next((c for c in project if _tag(c) == "Transport"), None)
        first_bpm = 110
        first_sig = (4, 4)
        if transport is not None:
            for c in transport:
                t = _tag(c)
                if t == "Tempo":
                    first_bpm = tempos.tidy(_f(c.get("value"), 110)) or 110
                elif t == "TimeSignature":
                    sig = meter.valid((c.get("numerator"), c.get("denominator")))
                    if sig:
                        first_sig = sig
        song.tempo = first_bpm
        if first_sig != (4, 4):
            song.meter.set([(1, first_sig)])

        arr = next((c for c in project if _tag(c) == "Arrangement"), None)

        # Tempo automation
        if arr is not None:
            ta = next((c for c in arr if _tag(c) == "TempoAutomation"), None)
            if ta is not None:
                raw_pts = []
                for p in ta:
                    if _tag(p) == "RealPoint":
                        b = max(0.0, _f(p.get("time"), 0.0))
                        bpm = tempos.tidy(_f(p.get("value"), first_bpm))
                        interp = (p.get("interpolation") or "hold").lower()
                        if bpm is not None:
                            raw_pts.append((b, bpm, interp))
                raw_pts.sort(key=lambda x: x[0])
                changes = []
                for k, (b, bpm, interp) in enumerate(raw_pts):
                    if k == 0 and b < 1e-6:
                        song.tempo = bpm
                        if interp == "linear" and len(raw_pts) > 1:
                            nb, nbpm, _ = raw_pts[1]
                            if nb > b + 1e-6:
                                changes.append({"beat": 0.0, "bpm": nbpm, "ramp": round(nb - b, 6)})
                        continue
                    if k > 0 and raw_pts[k - 1][2] == "linear" and b > raw_pts[k - 1][0] + 1e-6:
                        continue        # already emitted as the end of the ramp
                    if interp == "linear" and k + 1 < len(raw_pts) and raw_pts[k + 1][0] > b + 1e-6:
                        nb, nbpm, _ = raw_pts[k + 1]
                        changes.append({"beat": b, "bpm": nbpm, "ramp": round(nb - b, 6)})
                    else:
                        changes.append({"beat": b, "bpm": bpm})
                if changes:
                    song.tempos.set(changes, first=song.tempo)

            # Time signature automation
            tsa = next((c for c in arr if _tag(c) == "TimeSignatureAutomation"), None)
            if tsa is not None:
                ts_pts = []
                for p in tsa:
                    if _tag(p) == "TimeSignaturePoint":
                        b = max(0.0, _f(p.get("time"), 0.0))
                        sig = meter.valid((p.get("numerator"), p.get("denominator")))
                        if sig:
                            ts_pts.append((b, sig))
                ts_pts.sort(key=lambda x: x[0])
                m = meter.Meter([(1, first_sig)])
                for b, sig in ts_pts:
                    bar = max(1, m.bar_of(b + 1e-4))
                    m.set_from(bar, sig)
                song.meter.set(m.changes)

            # Markers
            me = next((c for c in arr if _tag(c) == "Markers"), None)
            if me is not None:
                for m_el in me:
                    if _tag(m_el) == "Marker":
                        b = max(0.0, _f(m_el.get("time"), 0.0))
                        mname = (m_el.get("name") or "").strip() or marks.free_name(song)
                        marks.put(song, b, mname[:200])

        tm = tempos.as_map(song.tempos)

        # Structure: tracks, channels, devices
        structure = next((c for c in project if _tag(c) == "Structure"), None)
        xml_tracks = []
        if structure is not None:
            _collect_tracks(structure, xml_tracks)

        devices = []
        param_map = {}          # param_id -> (owner_key, what)
        track_meta = {}         # xml_track_id -> dict of parsed channel info
        ch_to_tid = {}

        for xt in xml_tracks:
            tid = xt.get("id") or f"t_{len(track_meta) + 1}"
            tname = (xt.get("name") or "").strip() or f"Track {len(track_meta) + 1}"
            ch = next((c for c in xt if _tag(c) == "Channel"), None)
            role = (ch.get("role") or "regular").lower() if ch is not None else "regular"
            if role == "master":
                if ch is not None:
                    vol_el = next((c for c in ch if _tag(c) == "Volume"), None)
                    song.volume = _read_volume_db(vol_el, -30, 6)
                    if vol_el is not None and vol_el.get("id"):
                        param_map[vol_el.get("id")] = (None, "volume")
                continue
            if ch is None:
                continue        # folder/group container without its own channel
            cid = ch.get("id") or f"ch_{tid}"
            ch_to_tid[cid] = tid
            vol_el = next((c for c in ch if _tag(c) == "Volume"), None)
            pan_el = next((c for c in ch if _tag(c) == "Pan"), None)
            mute_el = next((c for c in ch if _tag(c) == "Mute"), None)
            solo_el = next((c for c in ch if _tag(c) == "Solo"), None)
            vol_db = _read_volume_db(vol_el, -30, 12)
            pan_pct = _norm_to_pan(_f(pan_el.get("value"), 0.5), pan_el.get("unit", "normalized")) if pan_el is not None else 0
            muted = _read_bool(mute_el, False)
            soloed = _read_bool(solo_el, str(ch.get("solo", "")).lower() == "true")
            sends = []
            se = next((c for c in ch if _tag(c) == "Sends"), None)
            if se is not None:
                for s_el in se:
                    if _tag(s_el) == "Send" and s_el.get("destination"):
                        sv = next((c for c in s_el if _tag(c) == "Volume"), None)
                        sends.append({"dest_ch": s_el.get("destination"),
                                      "db": _read_volume_db(sv, -60, 6),
                                      "pre": (s_el.get("type") or "post").lower() == "pre"})
            dev_el = next((c for c in ch if _tag(c) == "Devices"), None)
            if dev_el is not None:
                for d in dev_el:
                    dname = (d.get("deviceName") or d.get("name") or "").strip()
                    if dname and dname not in devices:
                        devices.append(dname)
            track_meta[tid] = {
                "id": tid, "name": tname, "role": role, "content": (xt.get("contentType") or "").lower(),
                "vol": vol_db, "pan": pan_pct, "mute": muted, "solo": soloed, "sends": sends,
                "dest_ch": ch.get("destination"), "clips_midi": [], "clips_audio": [], "auto": [],
            }
            if vol_el is not None and vol_el.get("id"):
                param_map[vol_el.get("id")] = (tid, "volume")
            if pan_el is not None and pan_el.get("id"):
                param_map[pan_el.get("id")] = (tid, "pan")
            if mute_el is not None and mute_el.get("id"):
                param_map[mute_el.get("id")] = (tid, "mute")

        # Parse Arrangement Lanes (recursively)
        master_auto = []
        audio_to_extract = {}       # zip_member -> (rel_name, ext)
        missing_audio = []

        def read_clips(clips_el, tid, time_unit):
            meta_t = track_meta.get(tid)
            if meta_t is None:
                return
            for c_el in clips_el:
                if _tag(c_el) != "Clip":
                    continue
                c_unit = (c_el.get("timeUnit") or time_unit or "beats").lower()
                start_b = _to_beats(_f(c_el.get("time"), 0.0), c_unit, tm)
                dur_b = _dur_to_beats(start_b, _f(c_el.get("duration"), 4.0), c_unit, tm)
                cname = (c_el.get("name") or "").strip() or meta_t["name"]
                notes_el = next((x for x in c_el if _tag(x) == "Notes"), None)
                if notes_el is not None:
                    note_list = []
                    for n_el in notes_el:
                        if _tag(n_el) != "Note":
                            continue
                        nb = max(0.0, _f(n_el.get("time"), 0.0))
                        nd = max(0.05, _f(n_el.get("duration"), 0.25))
                        pitch = max(0, min(127, int(round(_f(n_el.get("key"), 60)))))
                        v_raw = _f(n_el.get("vel"), 0.8)
                        vel = max(1, min(127, int(round(v_raw * 127.0 if v_raw <= 1.0 else v_raw))))
                        note_list.append({"pitch": pitch, "beat": nb, "length": nd, "velocity": vel})
                    if note_list:
                        meta_t["clips_midi"].append({"start": start_b, "dur": dur_b, "name": cname,
                                                     "notes": note_list})
                    continue

                # Audio clip (direct <Audio> or inside <Warps> / <Clips>)
                aud_el = next((x for x in c_el if _tag(x) == "Audio"), None)
                if aud_el is None:
                    warps = next((x for x in c_el if _tag(x) == "Warps"), None)
                    if warps is not None:
                        aud_el = next((x for x in warps if _tag(x) == "Audio"), None)
                if aud_el is not None:
                    file_el = next((x for x in aud_el if _tag(x) == "File"), None)
                    arc = file_el.get("path", "") if file_el is not None else ""
                    if not arc or not _safe_rel(arc) or arc not in members:
                        if cname not in missing_audio:
                            missing_audio.append(cname)
                        continue
                    secs = _f(aud_el.get("duration"), 0.0)
                    fade_in = max(0.0, _f(c_el.get("fadeInTime"), 0.0))
                    fade_out = max(0.0, _f(c_el.get("fadeOutTime"), 0.0))
                    play_start = max(0.0, _f(c_el.get("playStart"), 0.0))
                    if arc not in audio_to_extract:
                        audio_to_extract[arc] = os.path.basename(arc)
                    meta_t["clips_audio"].append({
                        "start": start_b, "dur": dur_b, "name": cname, "arc": arc,
                        "seconds": secs, "fade_in": fade_in, "fade_out": fade_out, "play_start": play_start,
                    })

        def read_points(pts_el, time_unit):
            target = pts_el.get("target")
            if target not in param_map:
                return
            owner_tid, what = param_map[target]
            unit = (pts_el.get("unit") or ("linear" if what == "volume" else "normalized")).lower()
            out_pts = []
            for p_el in pts_el:
                pt = _tag(p_el)
                if pt not in ("RealPoint", "BoolPoint"):
                    continue
                b = _to_beats(_f(p_el.get("time"), 0.0), time_unit, tm)
                interp = (p_el.get("interpolation") or "linear").lower()
                shape = "jump" if interp == "hold" or what == "mute" else "line"
                if what == "volume":
                    v = _f(p_el.get("value"), 1.0)
                    db = v if unit in ("decibel", "db", "decibels") else _linear_to_db(v, -60.0, 12.0)
                    out_pts.append({"beat": round(b, 6), "value": round(db, 2), "shape": shape})
                elif what == "pan":
                    v = _norm_to_pan(_f(p_el.get("value"), 0.5), unit)
                    out_pts.append({"beat": round(b, 6), "value": float(v), "shape": shape})
                elif what == "mute":
                    v = 1.0 if _read_bool(p_el, False) else 0.0
                    out_pts.append({"beat": round(b, 6), "value": v, "shape": "jump"})
            if out_pts:
                lane = {"what": what, "points": out_pts}
                if owner_tid is None:
                    master_auto.append(lane)
                elif owner_tid in track_meta:
                    track_meta[owner_tid]["auto"].append(lane)

        def walk_lanes(el, cur_tid, cur_unit):
            tid = el.get("track") or cur_tid
            unit = (el.get("timeUnit") or cur_unit or "beats").lower()
            for child in el:
                t = _tag(child)
                if t == "Lanes":
                    walk_lanes(child, tid, unit)
                elif t == "Clips" and tid:
                    read_clips(child, tid, unit)
                elif t == "Points":
                    read_points(child, unit)

        if arr is not None:
            for child in arr:
                if _tag(child) == "Lanes":
                    walk_lanes(child, None, child.get("timeUnit", "beats"))

        # Unpack referenced audio files into Recordings/<name>
        extracted = {}          # arc -> (rel_file, measured_seconds)
        work = None
        if audio_to_extract:
            os.makedirs(recordings_dir, exist_ok=True)
            work = tempfile.mkdtemp(prefix=".dawproject-", dir=recordings_dir)
            try:
                used_names = set()
                for arc, base_name in audio_to_extract.items():
                    if cancel is not None and cancel():
                        raise DawProjectError("Stopped.")
                    stem, ext = os.path.splitext(base_name)
                    clean_base = re.sub(r"[/\\\0\n\r\t]", "-", stem).strip().lstrip(".") or "Audio"
                    cand, n = clean_base + (ext.lower() or ".wav"), 2
                    while cand.lower() in used_names:
                        cand = f"{clean_base} {n}{ext.lower() or '.wav'}"
                        n += 1
                    used_names.add(cand.lower())
                    dest = os.path.join(work, cand)
                    if not os.path.realpath(dest).startswith(os.path.realpath(work) + os.sep):
                        raise DawProjectError("It names a file outside its own folder, so it was not opened.")
                    info = members[arc]
                    size = 0
                    with z.open(arc) as src, open(dest, "wb") as out_f:
                        for block in iter(lambda: src.read(1 << 20), b""):
                            size += len(block)
                            if size > info.file_size + 1024:
                                raise DawProjectError("It is damaged: a file in it is bigger than it says.")
                            out_f.write(block)
                    _r, _c, wav_secs = _wav_info(dest)
                    extracted[arc] = (f"{name}/{cand}", wav_secs)
                folder = os.path.join(recordings_dir, name)
                os.rename(work, folder)
                work = None
            except (OSError, zipfile.BadZipFile, KeyError) as e:
                raise DawProjectError(f"It could not be unpacked: {getattr(e, 'strerror', None) or e}.") from e
            finally:
                if work and os.path.isdir(work):
                    shutil.rmtree(work, ignore_errors=True)

    # Build Sona Studio tracks and buses
    midi_clips_n, audio_clips_n = 0, 0
    sona_by_tid = {}

    # Create buses first so sends/outputs can link to them
    for tid, m in track_meta.items():
        if m["role"] in ("effect", "submix"):
            bidx, _w = mixing.new_bus(song, m["name"])
            if bidx < 0:
                bidx, _w = mixing.new_bus(song, None)
            if bidx < 0:
                continue
            bus = song.tracks[bidx]
            bus["volume"] = m["vol"]
            if m["pan"]:
                bus["pan"] = m["pan"]
            bus["mute"], bus["solo"] = m["mute"], m["solo"]
            if m["auto"]:
                bus["automation"] = m["auto"]
            sona_by_tid[tid] = bus

    for tid, m in track_meta.items():
        if m["role"] in ("effect", "submix"):
            continue
        has_a, has_n = bool(m["clips_audio"]), bool(m["clips_midi"])
        sound = _guess_sound(m["name"], has_a, has_n)
        tr = song.new_track(sound)
        tr["name"] = m["name"]
        tr["volume"] = m["vol"]
        if m["pan"]:
            tr["pan"] = m["pan"]
        tr["mute"], tr["solo"] = m["mute"], m["solo"]
        if m["auto"]:
            tr["automation"] = m["auto"]
        for c in m["clips_midi"]:
            part = parts.make(c["name"], sound, c["notes"], c["dur"])
            tr["items"].append({"start": round(c["start"], 6), "loop": part})
            midi_clips_n += 1
        for c in m["clips_audio"]:
            if c["arc"] not in extracted:
                continue
            rel_file, wav_secs = extracted[c["arc"]]
            secs = c["seconds"] or wav_secs or max(0.1, tm.seconds_at(c["start"] + c["dur"]) - tm.seconds_at(c["start"]))
            lp = audioedit.file_loop(c["name"], rel_file, secs, song.tempos, c["start"], kind="Imported")
            if c["play_start"] > 1e-6:
                lp["cut"] = {"from_seconds": round(c["play_start"], 6)}
            if c["fade_in"] > 0 or c["fade_out"] > 0:
                clips._store(lp, {"db": 0.0, "fade_in": round(c["fade_in"], 4), "fade_out": round(c["fade_out"], 4)})
            tr["items"].append({"start": round(c["start"], 6), "loop": lp})
            audio_clips_n += 1
        tr["items"].sort(key=lambda i: i["start"])
        sona_by_tid[tid] = tr

    # Link sends and outputs to buses
    for tid, m in track_meta.items():
        tr = sona_by_tid.get(tid)
        if tr is None:
            continue
        dest_tid = ch_to_tid.get(m.get("dest_ch"))
        dest_tr = sona_by_tid.get(dest_tid) if dest_tid else None
        if dest_tr is not None and mixing.is_bus(dest_tr) and dest_tr is not tr:
            tr["output"] = dest_tr["id"]
        for s in m["sends"]:
            st_tid = ch_to_tid.get(s["dest_ch"])
            st_tr = sona_by_tid.get(st_tid) if st_tid else None
            if st_tr is not None and mixing.is_bus(st_tr) and st_tr is not tr:
                tr.setdefault("sends", []).append({"to": st_tr["id"], "db": s["db"], "pre": s["pre"]})

    if master_auto:
        song.automation = master_auto

    os.makedirs(studio_dir, exist_ok=True)
    song_path = os.path.join(studio_dir, name + SONG_EXTENSION)
    with open(song_path + ".part", "w", encoding="utf-8") as f:
        json.dump(song.to_json(), f, indent=1)
        f.write("\n")
    os.replace(song_path + ".part", song_path)

    return song_path, {
        "name": name, "tracks": len(song.tracks), "midi_clips": midi_clips_n,
        "audio_clips": audio_clips_n, "missing_audio": missing_audio,
        "devices": devices, "app": app_name,
    }


def open_words(name, info):
    bits = [f"Opened the DAWproject as {name}: {info['tracks']} track{'s' if info['tracks'] != 1 else ''}"]
    if info["midi_clips"]:
        bits.append(f"{info['midi_clips']} note clip{'s' if info['midi_clips'] != 1 else ''}")
    if info["audio_clips"]:
        bits.append(f"{info['audio_clips']} sound clip{'s' if info['audio_clips'] != 1 else ''}")
    line = ", ".join(bits) + "."
    words = [line]
    if info["app"]:
        words.append(f"Made in {info['app']}.")
    if info["audio_clips"]:
        words.append(f"The song is in Music, Sona Studio, and its sounds in Recordings, {name}.")
    else:
        words.append("The song is in Music, Sona Studio.")
    if info["missing_audio"]:
        words.append("Sound files not in the DAWproject, so left out: "
                     + ", ".join(info["missing_audio"][:5])
                     + (", and more" if len(info["missing_audio"]) > 5 else "") + ".")
    if info["devices"]:
        words.append("Plugins from the other studio cannot travel in a DAWproject ("
                     + ", ".join(info["devices"][:5])
                     + (", and more" if len(info["devices"]) > 5 else "")
                     + "), so those tracks play Sona Studio's own sounds.")
    return " ".join(words)
