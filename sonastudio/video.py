"""The sound of a video in a song: for scoring a film or a clip by ear. No
window here, so the tests can try it all; ui_sharing.py is the window's
side.

The video's sound is taken out of it with ffmpeg (which comes with Sona
Studio) as a WAV file in the song's folder in Recordings, and put on a
track at the playhead like a sound file brought in (audioedit.py): it
plays as it is, in seconds, so it stays with the picture whatever the
song's tempo does. Its loop has "video" besides:

    "video": {"file": "Trailer.mp4", "seconds": 92.4, "fps": 25.0,
              "chapters": [{"start": 0.0, "title": "Opening"}, ...]}

The picture is not shown (a screen reader has no use of it), but the
time code of the playhead in the video is said, as a film editor gives
it: hours, minutes, seconds and frames (Control+Shift+C, and with T).
"Markers from the video's chapters" puts a marker at each chapter, where
it falls in the song.
"""

import json
import math
import os
import subprocess

EXTENSIONS = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mpg", ".mpeg", ".wmv", ".flv", ".ts", ".mts",
              ".m2ts", ".ogv", ".3gp", ".vob")
RATE = 48000                # the sound of a film, as it is usually made


class VideoError(Exception):
    """Plain words for why a video could not be used."""


def is_video(path):
    return str(path).lower().endswith(EXTENSIONS)


def ffprobe_next_to(ffmpeg):
    """ffprobe, from the same place as ffmpeg."""
    if os.path.isabs(ffmpeg):
        there = os.path.join(os.path.dirname(ffmpeg), "ffprobe")
        if os.path.exists(there):
            return there
    return "ffprobe"


def _fraction(text):
    try:
        a, _, b = str(text).partition("/")
        value = float(a) / float(b or 1)
    except (ValueError, ZeroDivisionError):
        return None
    return value if 1 <= value <= 300 else None


def probe(path, ffprobe="ffprobe", timeout=60):
    """What a video holds: {"seconds", "fps" (None when it has no picture),
    "audio" (it has sound), "chapters": [{"start", "end", "title"}]}.
    VideoError when it cannot be read."""
    cmd = [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-show_chapters", path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError as e:
        raise VideoError("ffprobe, which reads videos, is not there.") from e
    except subprocess.TimeoutExpired as e:
        raise VideoError("Reading it took too long.") from e
    try:
        data = json.loads(r.stdout or "{}")
    except ValueError:
        data = {}
    streams = data.get("streams") or []
    if r.returncode != 0 or not streams:
        raise VideoError("It could not be read as a video.")
    pictures = [s for s in streams if s.get("codec_type") == "video"
                and not (s.get("disposition") or {}).get("attached_pic")]
    sounds = [s for s in streams if s.get("codec_type") == "audio"]
    fps = None
    if pictures:
        fps = _fraction(pictures[0].get("avg_frame_rate")) or _fraction(pictures[0].get("r_frame_rate"))
    try:
        seconds = float((data.get("format") or {}).get("duration") or 0)
    except ValueError:
        seconds = 0.0
    if seconds <= 0:
        seconds = max([float(s.get("duration") or 0) for s in streams] + [0.0])
    chapters = []
    for c in data.get("chapters") or []:
        try:
            start, end = float(c.get("start_time")), float(c.get("end_time"))
        except (TypeError, ValueError):
            continue
        title = str((c.get("tags") or {}).get("title") or "").strip()
        chapters.append({"start": round(max(0.0, start), 4), "end": round(end, 4), "title": title[:200]})
    chapters.sort(key=lambda c: c["start"])
    return {"seconds": round(seconds, 4), "fps": fps, "audio": bool(sounds), "chapters": chapters}


def extract(path, dest, ffmpeg="ffmpeg", timeout=3600):
    """The video's first sound as a WAV file (24 bits, 48 kHz), starting
    where the picture starts: a sound that begins later is preceded by
    silence, so it stays in step. VideoError when ffmpeg fails."""
    tmp = dest + ".part.wav"
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-map", "0:a:0", "-vn",
           "-af", "aresample=async=1:first_pts=0", "-ar", str(RATE), "-c:a", "pcm_s24le", tmp]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError as e:
        raise VideoError("ffmpeg, which takes the sound out of videos, is not there.") from e
    except subprocess.TimeoutExpired as e:
        raise VideoError("Taking its sound out took too long.") from e
    finally:
        pass
    if r.returncode != 0 or not os.path.isfile(tmp) or os.path.getsize(tmp) < 100:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise VideoError("Its sound could not be taken out: " + (r.stderr.strip()[-200:] or "ffmpeg failed") + ".")
    os.replace(tmp, dest)
    return dest


# ----- time code -----

def frames_per_second(fps):
    """The frames counted in a second of time code: 24, 25, 30, 50, 60
    (29.97 is counted as 30, without dropped frames)."""
    return max(1, int(round(fps or 25)))


def timecode(seconds, fps):
    """(hours, minutes, seconds, frames) of a time in a video."""
    base = frames_per_second(fps)
    seconds = max(0.0, float(seconds))
    total = int(math.floor(seconds * (fps or base) + 1e-6))
    frames = total % base if fps and abs(fps - base) < 0.01 else int((seconds - math.floor(seconds)) * base)
    whole = int(math.floor(seconds + 1e-9)) if not (fps and abs(fps - base) < 0.01) else total // base
    return whole // 3600, (whole // 60) % 60, whole % 60, min(frames, base - 1)


def timecode_text(seconds, fps):
    """'00:01:23:12'."""
    return "%02d:%02d:%02d:%02d" % timecode(seconds, fps)


def _unit(n, one):
    return f"{n} {one}{'' if n == 1 else 's'}"


def timecode_words(seconds, fps):
    """'00:01:23:12, that is 1 minute, 23 seconds and frame 12'."""
    h, m, s, f = timecode(seconds, fps)
    parts = ([_unit(h, "hour")] if h else []) + ([_unit(m, "minute")] if m or h else []) + [_unit(s, "second")]
    return f"{timecode_text(seconds, fps)}, that is {', '.join(parts)} and frame {f}"


def fps_words(fps):
    if not fps:
        return "no picture"
    shown = f"{fps:.3f}".rstrip("0").rstrip(".")
    return f"{shown} frames a second"


# ----- in the song -----

def videos(song):
    """Every video's sound in the song: [(track, item)], by where they
    start."""
    out = [(t, i) for t in song.tracks for i in t["items"] if isinstance(i["loop"].get("video"), dict)]
    out.sort(key=lambda ti: ti[1]["start"])
    return out


def _offset(loop):
    cut = loop.get("cut")
    return float(cut.get("from_seconds", 0.0)) if isinstance(cut, dict) else 0.0


def seconds_in(song, item, beat):
    """The time in the video at a beat of the song (its sound begins at the
    item's start, from "cut" seconds in, if it was trimmed)."""
    from . import tempo as tempos
    tm = tempos.as_map(song.tempos)
    return tm.seconds_at(beat) - tm.seconds_at(item["start"]) + _offset(item["loop"])


def which(song, beat):
    """The video the playhead is in, or the last that began before it, or
    the first: (track, item), or None when the song has none."""
    found = videos(song)
    if not found:
        return None
    before = [ti for ti in found if ti[1]["start"] <= beat + 1e-6]
    return before[-1] if before else found[0]


def here_words(song, beat):
    """'Video time code 00:01:23:12, that is ..., in Trailer.' or None."""
    found = which(song, beat)
    if found is None:
        return None
    _track, item = found
    v = item["loop"]["video"]
    name = item["loop"].get("name", "the video")
    at = seconds_in(song, item, beat)
    if at < -1e-6:
        from .song import place_words
        return (f"{name} begins at {place_words(item['start'], False, song.meter)}, "
                f"{at * -1:.1f} seconds after the playhead.")
    if at > float(v.get("seconds") or 0) + 1e-6:
        return f"Past the end of {name}, which ends at {timecode_text(float(v.get('seconds') or 0), v.get('fps'))}."
    return f"Video time code {timecode_words(at, v.get('fps'))}, in {name}."


def put(song, track_index, beat, name, rel_file, info):
    """The video's sound into the song at the beat (audioedit.import_files):
    (track index, words). info: probe()'s."""
    from . import audioedit, recordings
    index, words = audioedit.import_files(song, track_index, beat, [(name, rel_file, info["seconds"])])
    if index is None:
        return None, words
    track = song.tracks[index]
    item = next(i for i in track["items"] if i["loop"].get("file") == rel_file and abs(i["start"] - beat) < 1e-6)
    item["loop"]["video"] = {"file": name, "seconds": info["seconds"], "fps": info.get("fps"),
                             "chapters": [{"start": c["start"], "title": c["title"]} for c in info.get("chapters", [])]}
    item["loop"]["made"] = "video"
    words = words.replace("Brought in", "Brought in the sound of the video", 1)
    words += (f" It is {recordings.seconds_words(info['seconds'])} long"
              + (f", at {fps_words(info['fps'])}" if info.get("fps") else "")
              + ": it plays as it is, so it stays with the picture whatever the tempo does.")
    if info.get("chapters"):
        n = len(info["chapters"])
        words += f" It has {n} chapter{'s' if n != 1 else ''}."
    return index, words


def chapter_markers(song, beat=None):
    """A marker at each chapter of the video at the beat (or the song's
    first), where it falls in the song. One thing to undo. Returns words."""
    from . import markers as marks
    from . import tempo as tempos
    found = which(song, beat if beat is not None else 0.0)
    if found is None:
        return "The song has no video in it. Bring in the sound of a video first, from the File menu."
    _t, item = found
    v = item["loop"]["video"]
    chapters = v.get("chapters") or []
    name = item["loop"].get("name", "the video")
    if not chapters:
        return f"{name} has no chapters, so no markers were made."
    tm = tempos.as_map(song.tempos)
    origin = tm.seconds_at(item["start"]) - _offset(item["loop"])
    song.change(f"markers from the chapters of {name}")
    made = 0
    for k, c in enumerate(chapters):
        at = origin + float(c.get("start") or 0)
        if at < 0:
            continue
        b = tm.beat_at(at)
        if b >= song.limit():
            continue
        marks.put(song, round(b, 6), c.get("title") or f"Chapter {k + 1}")
        made += 1
    if not made:
        song.undo()
        song.redo_stack.clear()
        return f"The chapters of {name} all fall outside the song, so no markers were made."
    return (f"Made {made} marker{'s' if made != 1 else ''} from the chapters of {name}. J and Shift+J go from "
            "one to the next; Control+Shift+J lists them.")
