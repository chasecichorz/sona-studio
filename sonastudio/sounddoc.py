"""Sona Sound Editor's sound: one sound file being edited, with no window,
so the tests can try every edit (the window is the program
sona-sound-editor; its commands and keys are in soundeditor.py).

The sound is kept while it is edited as a working file: a WAV file of
32-bit floating point samples at the file's own rate, with the file's own
channels, in a folder of its own (a new file after each change, so the
sound engine never plays a file that changed under it). Every change is
"these frames are replaced by those": cutting, deleting, pasting,
inserting silence, and each effect on a part. What was there is kept in a
small file of its own, so undo and redo put it back exactly, sample for
sample, without a copy of the whole sound for each step.

Places are frames (one sample of every channel); they are said in
minutes, seconds and milliseconds (time_words).

ffmpeg (which comes with Sona Studio) reads the file at first, writes it
back when it is saved, and makes the effects that change the sound itself:
volume, fades, reverse, pitch and tempo (Rubber Band), speed, mono, and
noise reduction (its FFT denoiser, afftdn). Sona Studio's sound engine
plays the sound and finds its stretches of sound and silence (file_scan);
the window asks it, and gives what it found to the functions here.
"""

import json
import math
import os
import shutil
import struct
import subprocess
import tempfile

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
BYTES = 4                   # a 32-bit float sample
HEADER = 44                 # the working file's WAV header
READS = (".wav", ".flac", ".mp3", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".aif", ".aiff", ".wma")
# What Save can write back, by the file's ending.
WRITES = {".wav": "WAV", ".flac": "FLAC", ".mp3": "MP3", ".ogg": "Ogg Vorbis", ".oga": "Ogg Vorbis",
          ".opus": "Opus", ".m4a": "AAC", ".aac": "AAC", ".aif": "AIFF", ".aiff": "AIFF"}
UNDO_STEPS = 100
NOISE = [("light", "Light", 6), ("medium", "Medium", 12), ("strong", "Strong", 30)]
NOISE_WORDS = {k: w for k, w, _nr in NOISE}
NORMAL_DB = -1.0            # Normalize: the loudest moment a decibel under full level


class EditError(Exception):
    """What can't be done, in words to say."""


# ----- words -----

def _num(x, places=3):
    text = f"{x:.{places}f}".rstrip("0").rstrip(".")
    return text or "0"


def time_words(seconds):
    """'0 seconds', '250 milliseconds', '3.25 seconds', '1 minute 3.25
    seconds', '1 hour 2 minutes 0.5 seconds': minutes, seconds and
    milliseconds, as they are said."""
    ms = int(round(max(0.0, seconds) * 1000))
    if ms == 0:
        return "0 seconds"
    hours, rest = divmod(ms, 3600_000)
    minutes, rest = divmod(rest, 60_000)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if rest:
        if not parts and rest < 1000:
            parts.append(f"{rest} millisecond{'s' if rest != 1 else ''}")
        else:
            s = _num(rest / 1000)
            parts.append(f"{s} second{'s' if s != '1' else ''}")
    return " ".join(parts)


def clock(seconds):
    """'1:03.250', for the window's line (said as words: time_words)."""
    ms = int(round(max(0.0, seconds) * 1000))
    m, rest = divmod(ms, 60_000)
    return f"{m}:{rest // 1000:02d}.{rest % 1000:03d}"


def parse_time(text):
    """A time typed: '83.5', '1:23.5', '1:02:03', '90s', '2m'. Seconds,
    or None."""
    t = (text or "").strip().lower().replace(",", ".")
    if not t:
        return None
    try:
        if t.endswith("ms"):
            return float(t[:-2]) / 1000
        if t.endswith("s"):
            return float(t[:-1])
        if t.endswith("m"):
            return float(t[:-1]) * 60
        parts = [float(p) for p in t.split(":")]
    except ValueError:
        return None
    if len(parts) > 3 or any(p < 0 for p in parts):
        return None
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def db_words(db):
    db = round(db, 1)
    if not db:
        return "no change"
    return f"{_num(abs(db), 1)} decibel{'s' if abs(db) != 1 else ''} {'louder' if db > 0 else 'quieter'}"


def channels_words(n):
    return {1: "mono", 2: "stereo"}.get(n, f"{n} channels")


# ----- the working file -----

def wav_header(rate, channels, frames):
    data = frames * channels * BYTES
    return (b"RIFF" + struct.pack("<I", 36 + data) + b"WAVE"
            + b"fmt " + struct.pack("<IHHIIHH", 16, 3, channels, rate, rate * channels * BYTES, channels * BYTES, 32)
            + b"data" + struct.pack("<I", data))


def _copy(src, dst, start, length):
    """length bytes of src from start, onto the end of dst (open files)."""
    src.seek(start)
    left = length
    while left > 0:
        chunk = src.read(min(left, 1 << 22))
        if not chunk:
            break
        dst.write(chunk)
        left -= len(chunk)


def run(cmd, what="The sound"):
    """Runs ffmpeg; EditError with its own words if it fails."""
    try:
        done = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        raise EditError("ffmpeg, which reads, writes and changes sound files, is not there.") from None
    if done.returncode != 0:
        err = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise EditError(f"{what} could not be made. {err[-1][:200] if err else ''}".strip())
    return done


def probe(path):
    """What a sound file is: {"rate", "channels", "codec", "bits",
    "bit_rate", "seconds"}; EditError when it is not a sound file."""
    try:
        done = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_streams", "-show_format",
                               "-of", "json", path], capture_output=True, text=True)
    except OSError:
        raise EditError("ffprobe, which reads sound files, is not there.") from None
    try:
        info = json.loads(done.stdout or "{}")
    except ValueError:
        info = {}
    streams = info.get("streams") or []
    if done.returncode != 0 or not streams:
        raise EditError(f"{os.path.basename(path)} is not a sound file that can be read.")
    st = streams[0]
    fmt = st.get("sample_fmt") or ""
    bits = int(st.get("bits_per_raw_sample") or st.get("bits_per_sample") or 0)
    if not bits:
        bits = {"s16": 16, "s16p": 16, "s32": 32, "s32p": 32, "flt": 32, "fltp": 32, "u8": 8}.get(fmt, 16)
    return {"rate": int(st.get("sample_rate") or 0), "channels": int(st.get("channels") or 0),
            "codec": st.get("codec_name") or "", "bits": bits, "float": fmt.startswith("flt") or fmt.startswith("dbl"),
            "bit_rate": int(st.get("bit_rate") or info.get("format", {}).get("bit_rate") or 0),
            "seconds": float(st.get("duration") or info.get("format", {}).get("duration") or 0)}


def write_args(ext, info):
    """ffmpeg's arguments to write a file ending in ext, like the one it
    came from (info: probe()): the same kind, bits and quality."""
    ext = ext.lower()
    bits = info.get("bits", 16)
    if ext == ".wav":
        codec = "pcm_f32le" if info.get("float") else "pcm_s24le" if bits > 16 else "pcm_s16le"
        return ["-c:a", codec]
    if ext in (".aif", ".aiff"):
        return ["-c:a", "pcm_s24be" if bits > 16 else "pcm_s16be"]
    if ext == ".flac":
        return ["-c:a", "flac", "-sample_fmt", "s32" if bits > 16 else "s16"]
    rate = info.get("bit_rate") or 0
    if ext == ".mp3":
        return ["-c:a", "libmp3lame"] + (["-b:a", str(rate)] if rate >= 32000 else ["-q:a", "2"])
    if ext in (".ogg", ".oga"):
        return ["-c:a", "libvorbis"] + (["-b:a", str(rate)] if rate >= 32000 else ["-q:a", "6"])
    if ext == ".opus":
        return ["-c:a", "libopus", "-b:a", str(rate if rate >= 16000 else 128000)]
    if ext in (".m4a", ".aac"):
        return ["-c:a", "aac", "-b:a", str(rate if rate >= 32000 else 192000)]
    return None


class Step:
    """One change: at frame "at", "length" frames now stand where the
    frames kept in "kept" (a raw file) were. Undo swaps them back."""

    def __init__(self, words, at, kept, length, before):
        self.words, self.at, self.kept, self.length, self.before = words, at, kept, length, before


class SoundDoc:
    def __init__(self, folder=None):
        self.folder = folder or tempfile.mkdtemp(prefix="sona-sound-editor-")
        os.makedirs(self.folder, exist_ok=True)
        self.serial = 0
        self.rate, self.channels, self.frames = 48000, 2, 0
        self.path = None            # the file it came from, and is saved to
        self.info = {"bits": 16, "float": False, "bit_rate": 0}
        self.name = "New sound"
        self.work = None
        self.cursor = 0
        self.start = None           # the selection's marks (frames), each None until marked
        self.end = None
        self.undo_stack, self.redo_stack = [], []
        self.changed = False
        self.confirmed = False      # Save was confirmed once for this file
        self.noise = None           # (raw file, frames, from words): background noise learned
        self._write_empty()

    # ----- files of its own -----
    def _new(self, ext=".raw"):
        self.serial += 1
        return os.path.join(self.folder, f"{self.serial}{ext}")

    def _write_empty(self):
        path = self._new(".wav")
        with open(path, "wb") as f:
            f.write(wav_header(self.rate, self.channels, 0))
        self._use(path, 0)

    def _use(self, path, frames):
        old = self.work
        self.work, self.frames = path, frames
        if old and old != path:
            try:
                os.remove(old)
            except OSError:
                pass

    def close(self):
        """Lets go of the working files."""
        shutil.rmtree(self.folder, ignore_errors=True)

    @property
    def frame_bytes(self):
        return self.channels * BYTES

    def seconds(self, frames=None):
        return (self.frames if frames is None else frames) / float(self.rate)

    def frame_at(self, seconds):
        return max(0, min(self.frames, int(round(seconds * self.rate))))

    def words_at(self, frames):
        return time_words(self.seconds(frames))

    # ----- opening -----
    def new(self, rate=48000, channels=2):
        self.rate, self.channels = int(rate), int(channels)
        self.path, self.info, self.name = None, {"bits": 16, "float": False, "bit_rate": 0}, "New sound"
        self._reset()
        self._write_empty()

    def _reset(self):
        for st in self.undo_stack + self.redo_stack:
            self._drop(st.kept)
        self.undo_stack, self.redo_stack = [], []
        self.cursor, self.start, self.end = 0, None, None
        self.changed, self.confirmed = False, False

    def open(self, path):
        """Reads a sound file to edit: words to say. EditError if it can't."""
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            raise EditError(f"{os.path.basename(path)} is not there.")
        info = probe(path)
        if info["rate"] <= 0 or info["channels"] <= 0:
            raise EditError(f"{os.path.basename(path)} has no sound that can be read.")
        rate, channels = info["rate"], info["channels"]
        work = self._new(".wav")
        with open(work, "wb") as f:
            f.write(wav_header(rate, channels, 0))
            f.flush()
            try:
                done = subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", path,
                                       "-map", "0:a:0", "-vn", "-f", "f32le", "-acodec", "pcm_f32le", "-ar", str(rate),
                                       "-ac", str(channels), "-"], stdout=f, stderr=subprocess.PIPE)
            except OSError:
                raise EditError("ffmpeg, which reads sound files, is not there.") from None
        if done.returncode != 0:
            os.remove(work)
            raise EditError(f"{os.path.basename(path)} could not be read.")
        size = os.path.getsize(work) - HEADER
        frames = size // (channels * BYTES)
        if size >= 2 ** 32 - 64:
            os.remove(work)
            raise EditError(f"{os.path.basename(path)} is too long to edit here.")
        with open(work, "r+b") as f:
            f.write(wav_header(rate, channels, frames))
            f.truncate(HEADER + frames * channels * BYTES)
        self._reset()
        self.rate, self.channels, self.info = rate, channels, info
        self.path, self.name = path, os.path.basename(path)
        self._use(work, frames)
        return (f"Opened {self.name}: {time_words(self.seconds())}, {channels_words(channels)}, "
                f"{_num(rate / 1000, 2)} kilohertz.")

    # ----- reading and writing frames -----
    def read(self, a, b):
        """The frames from a to b, as bytes."""
        a, b = max(0, a), min(self.frames, b)
        if b <= a:
            return b""
        with open(self.work, "rb") as f:
            f.seek(HEADER + a * self.frame_bytes)
            return f.read((b - a) * self.frame_bytes)

    def region(self, a, b, wav=False):
        """The frames from a to b as a file of their own (raw, or a WAV)."""
        path = self._new(".wav" if wav else ".raw")
        a, b = max(0, a), min(self.frames, max(a, b))
        with open(self.work, "rb") as src, open(path, "wb") as dst:
            if wav:
                dst.write(wav_header(self.rate, self.channels, b - a))
            _copy(src, dst, HEADER + a * self.frame_bytes, (b - a) * self.frame_bytes)
        return path

    def _drop(self, path):
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

    def _raw_frames(self, raw):
        return os.path.getsize(raw) // self.frame_bytes

    def _splice(self, a, b, raw):
        """Frames a to b are replaced by the raw file's: a new working
        file. Returns the raw file of what was there."""
        kept = self.region(a, b)
        new_len = self._raw_frames(raw) if raw else 0
        total = self.frames - (b - a) + new_len
        if total * self.frame_bytes >= 2 ** 32 - 64:
            self._drop(kept)
            raise EditError("The sound would be too long.")
        path = self._new(".wav")
        fb = self.frame_bytes
        with open(self.work, "rb") as src, open(path, "wb") as dst:
            dst.write(wav_header(self.rate, self.channels, total))
            _copy(src, dst, HEADER, a * fb)
            if raw:
                with open(raw, "rb") as r:
                    _copy(r, dst, 0, new_len * fb)
            _copy(src, dst, HEADER + b * fb, (self.frames - b) * fb)
        self._use(path, total)
        return kept

    def replace(self, a, b, raw, words):
        """The one way the sound changes: frames a to b become the raw
        file's frames (None: nothing), kept for undo as "words"."""
        before = (self.cursor, self.start, self.end)
        kept = self._splice(a, b, raw)
        new_len = self._raw_frames(raw) if raw else 0
        self.undo_stack.append(Step(words, a, kept, new_len, before))
        while len(self.undo_stack) > UNDO_STEPS:
            self._drop(self.undo_stack.pop(0).kept)
        for st in self.redo_stack:
            self._drop(st.kept)
        self.redo_stack = []
        self.changed = True
        return new_len

    def _swap(self, st, into):
        here = (self.cursor, self.start, self.end)
        kept = self._splice(st.at, st.at + st.length, st.kept)
        length = self._raw_frames(st.kept)
        self._drop(st.kept)
        into.append(Step(st.words, st.at, kept, length, here))
        self.cursor, self.start, self.end = st.before
        self.cursor = min(self.cursor, self.frames)
        self.changed = True

    def undo(self):
        if not self.undo_stack:
            return "Nothing to undo."
        st = self.undo_stack.pop()
        self._swap(st, self.redo_stack)
        return f"Undid: {st.words}."

    def redo(self):
        if not self.redo_stack:
            return "Nothing to redo."
        st = self.redo_stack.pop()
        self._swap(st, self.undo_stack)
        return f"Redid: {st.words}."

    # ----- the cursor and the selection -----
    def selection(self):
        """(a, b) frames when both marks are set, the end after the start."""
        if self.start is not None and self.end is not None and self.end > self.start:
            return self.start, min(self.end, self.frames)
        return None

    def part(self):
        """What an effect changes: the selection, or the whole sound.
        (a, b, words)."""
        sel = self.selection()
        if sel:
            return sel[0], sel[1], "the selection"
        return 0, self.frames, "the whole sound"

    def move(self, frames):
        self.cursor = max(0, min(self.frames, int(frames)))
        return self.cursor

    def mark_start(self):
        self.start = self.cursor
        words = f"Start of the selection at {self.words_at(self.cursor)}."
        if self.end is not None and self.end <= self.start:
            self.end = None
            words += " The end mark was before it, so it is taken away: mark the end again."
        elif self.selection():
            words += " " + self.selection_words(short=True)
        return words

    def mark_end(self):
        self.end = self.cursor
        words = f"End of the selection at {self.words_at(self.cursor)}."
        if self.start is None:
            self.start = 0
            words += " " + self.selection_words(short=True)
        elif self.end <= self.start:
            self.start = None
            words += " The start mark was after it, so it is taken away: mark the start again."
        else:
            words += " " + self.selection_words(short=True)
        return words

    def select_all(self):
        if not self.frames:
            return "The sound is empty."
        self.start, self.end = 0, self.frames
        return f"Selected all of it, {time_words(self.seconds())}."

    def select_to_start(self):
        if not self.cursor:
            return "The cursor is at the start: nothing before it to select."
        self.start, self.end = 0, self.cursor
        return "Selected from the start to the cursor. " + self.selection_words(short=True)

    def select_to_end(self):
        if self.cursor >= self.frames:
            return "The cursor is at the end: nothing after it to select."
        self.start, self.end = self.cursor, self.frames
        return "Selected from the cursor to the end. " + self.selection_words(short=True)

    def clear_selection(self):
        if self.start is None and self.end is None:
            return "Nothing is selected."
        self.start = self.end = None
        return "Selection cleared."

    def selection_words(self, short=False):
        sel = self.selection()
        if not sel:
            if self.start is not None:
                return f"Only the start is marked, at {self.words_at(self.start)}. ] marks the end."
            return "Nothing is selected. [ marks the start at the cursor, ] the end."
        a, b = sel
        if short:
            return f"Selected {self.words_at(b - a)}."
        return f"Selected {self.words_at(b - a)}, from {self.words_at(a)} to {self.words_at(b)}."

    def where_words(self):
        words = f"{self.words_at(self.cursor)} of {self.words_at(self.frames)}"
        if self.cursor >= self.frames and self.frames:
            words += ", the end"
        return words + "."

    def _need_selection(self, verb):
        sel = self.selection()
        if sel is None:
            raise EditError(f"Nothing is selected to {verb}. [ marks the start of a selection at the cursor, "
                            f"] its end; Control+A selects everything.")
        return sel

    # ----- cut, copy, paste, delete -----
    def delete(self):
        a, b = self._need_selection("delete")
        self.replace(a, b, None, f"delete {self.words_at(b - a)} at {self.words_at(a)}")
        self.cursor, self.start, self.end = a, None, None
        return f"Deleted {self.words_at(b - a)}; what came after it moved up. The cursor is at {self.words_at(a)}."

    def copy(self):
        """A Clip of the selection, or EditError."""
        a, b = self._need_selection("copy")
        return Clip(self.region(a, b), self.rate, self.channels, b - a)

    def cut(self):
        clip = self.copy()
        a, b = self.selection()
        self.replace(a, b, None, f"cut {self.words_at(b - a)} at {self.words_at(a)}")
        self.cursor, self.start, self.end = a, None, None
        return clip, f"Cut {self.words_at(b - a)}; what came after it moved up. Control+V pastes it."

    def _fit(self, clip):
        """The clip's frames in this sound's rate and channels: a raw file."""
        if clip.rate == self.rate and clip.channels == self.channels:
            path = self._new()
            shutil.copyfile(clip.path, path)
            return path
        out = self._new()
        run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(clip.rate),
             "-ac", str(clip.channels), "-i", clip.path, "-f", "f32le", "-ar", str(self.rate), "-ac",
             str(self.channels), out], "The pasted sound")
        return out

    def paste(self, clip):
        """Puts the clip in at the cursor, what is after it moving on; the
        pasted part is selected."""
        if clip is None or not os.path.exists(clip.path):
            raise EditError("Nothing is copied yet. Select a part and press Control+C.")
        raw = self._fit(clip)
        at = self.cursor
        n = self.replace(at, at, raw, f"paste {self.words_at(n_frames(raw, self))} at {self.words_at(at)}")
        self._drop(raw)
        self.start, self.end = at, at + n
        return (f"Pasted {self.words_at(n)} at {self.words_at(at)}, and it is selected; what came after it "
                f"moved on.")

    def mix_paste(self, clip):
        """The clip mixed into what is there from the cursor on (the sound
        gets longer if it goes past the end)."""
        if clip is None or not os.path.exists(clip.path):
            raise EditError("Nothing is copied yet. Select a part and press Control+C.")
        raw = self._fit(clip)
        n = n_frames(raw, self)
        at = self.cursor
        b = min(self.frames, at + n)
        under = self.region(at, b)
        out = self._new()
        args = ["-f", "f32le", "-ar", str(self.rate), "-ac", str(self.channels)]
        run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + args + ["-i", under] + args
            + ["-i", raw, "-filter_complex", "[0][1]amix=inputs=2:duration=longest:normalize=0:dropout_transition=0",
               "-f", "f32le", "-ar", str(self.rate), "-ac", str(self.channels), out], "The mixed sound")
        self._drop(under)
        self._drop(raw)
        out = self._exact(out, max(n, b - at))
        self.replace(at, b, out, f"mix paste {self.words_at(n)} at {self.words_at(at)}")
        self._drop(out)
        self.start, self.end = at, at + n
        return f"Mixed {self.words_at(n)} into the sound at {self.words_at(at)}; it is selected."

    def trim(self):
        """Keeps only the selection."""
        a, b = self._need_selection("keep")
        if a == 0 and b >= self.frames:
            raise EditError("Everything is selected, so there is nothing to take away.")
        raw = self.region(a, b)
        self.replace(0, self.frames, raw, f"keep only {self.words_at(b - a)}")
        self._drop(raw)
        self.cursor, self.start, self.end = 0, 0, b - a
        return (f"Kept only the selection: the sound is now {self.words_at(b - a)} long, and all of it is "
                f"selected.")

    def insert_silence(self, seconds):
        n = int(round(seconds * self.rate))
        if n <= 0:
            raise EditError("That is no time at all.")
        raw = self._new()
        with open(raw, "wb") as f:
            left = n * self.frame_bytes
            zero = bytes(min(left, 1 << 22))
            while left > 0:
                f.write(zero[:min(left, len(zero))])
                left -= min(left, len(zero))
        at = self.cursor
        self.replace(at, at, raw, f"insert {self.words_at(n)} of silence at {self.words_at(at)}")
        self._drop(raw)
        self.start, self.end = at, at + n
        return f"Inserted {self.words_at(n)} of silence at {self.words_at(at)}; it is selected."

    # ----- recording from the microphone -----
    def record_file(self):
        """A new raw file in the working folder, for a recording."""
        return self._new()

    def record_command(self, raw):
        """What records from the microphone (the sound system's default
        input) into the raw file, in this sound's rate and channels, until
        it is stopped (SIGTERM, to the number of the process started)."""
        return ["parecord", "--raw", "--format=float32le", f"--rate={self.rate}", f"--channels={self.channels}",
                "--latency-msec=50", raw]

    def insert_recording(self, raw):
        """What was recorded into raw goes in at the cursor, what is after
        it moving on; it is selected. The raw file is taken away."""
        try:
            n = self._raw_frames(raw) if os.path.exists(raw) else 0
        except OSError:
            n = 0
        if n <= 0:
            self._drop(raw)
            raise EditError("Nothing was recorded. Is a microphone plugged in, and turned on in the sound settings?")
        self._exact(raw, n)     # (whole frames only)
        at = self.cursor
        self.replace(at, at, raw, f"record {self.words_at(n)} at {self.words_at(at)}")
        self._drop(raw)
        self.start, self.end = at, at + n
        return f"Recorded {self.words_at(n)} at {self.words_at(at)}; it is selected."

    # ----- effects (ffmpeg) -----
    def _exact(self, raw, n):
        """The raw file cut or padded with silence to n frames exactly."""
        have = self._raw_frames(raw)
        if have == n:
            return raw
        with open(raw, "r+b") as f:
            if have > n:
                f.truncate(n * self.frame_bytes)
            else:
                f.seek(0, 2)
                f.write(bytes((n - have) * self.frame_bytes))
        return raw

    def _ffmpeg_region(self, a, b, graph, what, same_length=True):
        """The frames a to b through an ffmpeg filter: a raw file."""
        src = self.region(a, b)
        out = self._new()
        fmt = ["-f", "f32le", "-ar", str(self.rate), "-ac", str(self.channels)]
        try:
            run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + fmt + ["-i", src, "-af", graph]
                + fmt + [out], what)
        finally:
            self._drop(src)
        if same_length:
            self._exact(out, b - a)
        return out

    def _effect(self, graph, words_do, said, same_length=True):
        a, b, which = self.part()
        if b <= a:
            raise EditError("The sound is empty.")
        out = self._ffmpeg_region(a, b, graph, "The changed sound", same_length)
        n = self.replace(a, b, out, f"{words_do} {which}")
        self._drop(out)
        if which == "the selection":
            self.start, self.end = a, a + n
        self.cursor = min(self.cursor, self.frames)
        longer = ""
        if n != b - a:
            longer = f" It is now {self.words_at(n)} long, {'longer' if n > b - a else 'shorter'} than before."
        return f"{which[0].upper() + which[1:]}: {said}.{longer}"

    def volume(self, db):
        if abs(db) < 0.05:
            raise EditError("That is no change of volume.")
        if not -60 <= db <= 40:
            raise EditError("A volume change goes from 60 decibels quieter to 40 louder.")
        return self._effect(f"volume={db:.2f}dB", f"volume {db_words(db)} of", db_words(db))

    def peak_db(self, a=None, b=None):
        """The loudest sample of a part, in decibels (None when silent)."""
        a = 0 if a is None else a
        b = self.frames if b is None else b
        src = self.region(a, b)
        try:
            done = run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "info", "-f", "f32le", "-ar", str(self.rate),
                        "-ac", str(self.channels), "-i", src, "-af",
                        "astats=measure_perchannel=none:measure_overall=Peak_level", "-f", "null", "-"], "The measuring")
        finally:
            self._drop(src)
        for line in done.stderr.decode("utf-8", "replace").splitlines():
            if "Peak level dB:" in line:
                try:
                    v = float(line.rsplit(":", 1)[1])
                except ValueError:
                    return None
                return None if math.isinf(v) or v < -150 else v
        return None

    def normalize(self):
        a, b, which = self.part()
        peak = self.peak_db(a, b)
        if peak is None:
            raise EditError(f"{which[0].upper() + which[1:]} is silent, so it can't be normalized.")
        gain = NORMAL_DB - peak
        if abs(gain) < 0.05:
            raise EditError(f"{which[0].upper() + which[1:]} is normalized already: its loudest moment is a decibel "
                            f"under full level.")
        return self._effect(f"volume={gain:.4f}dB", "normalize",
                            f"normalized, {db_words(gain)}; its loudest moment is now a decibel under full level")

    def fade(self, which):
        """which "in" or "out", over the selection."""
        sel = self.selection()
        if sel is None:
            raise EditError(f"Select the part to fade {which} over first: [ and ] mark it.")
        a, b = sel
        d = (b - a) / self.rate
        return self._effect(f"afade=t={which}:st=0:d={d:.6f}:curve=tri", f"fade {which}", f"faded {which}")

    def reverse(self):
        return self._effect("areverse", "reverse", "reversed, it plays backwards")

    def mono(self):
        if self.channels < 2:
            raise EditError("The sound is mono already: it has one channel.")
        mix = "+".join(f"{1.0 / self.channels:.6f}*c{i}" for i in range(self.channels))
        graph = "pan=" + {2: "stereo"}.get(self.channels, f"{self.channels}c") + "|" + "|".join(
            f"c{i}={mix}" for i in range(self.channels))
        return self._effect(graph, "both sides as one in", "mono, both sides the same")

    def pitch(self, semitones):
        if abs(semitones) < 0.005:
            raise EditError("That is no change of pitch.")
        if not -24 <= semitones <= 24:
            raise EditError("Pitch goes from 24 semitones lower to 24 higher.")
        f = 2 ** (semitones / 12.0)
        word = f"{_num(abs(semitones), 2)} semitone{'s' if abs(semitones) != 1 else ''} {'higher' if semitones > 0 else 'lower'}"
        return self._effect(f"rubberband=pitch={f:.8f}:pitchq=quality", f"pitch {word} of", f"{word}, the speed kept")

    def tempo(self, percent):
        """Faster or slower, the pitch kept: percent of the speed now."""
        if abs(percent - 100) < 0.05:
            raise EditError("100 percent is the speed it has.")
        if not 25 <= percent <= 400:
            raise EditError("The tempo goes from 25 to 400 percent.")
        return self._effect(f"rubberband=tempo={percent / 100.0:.6f}", f"tempo {_num(percent, 1)} percent of",
                            f"tempo {_num(percent, 1)} percent, the pitch kept", same_length=False)

    def speed(self, percent):
        """Faster and higher, or slower and lower, as a tape."""
        if abs(percent - 100) < 0.05:
            raise EditError("100 percent is the speed it has.")
        if not 25 <= percent <= 400:
            raise EditError("The speed goes from 25 to 400 percent.")
        r = self.rate * percent / 100.0
        return self._effect(f"asetrate={r:.4f},aresample={self.rate}", f"speed {_num(percent, 1)} percent of",
                            f"speed {_num(percent, 1)} percent, the pitch with it", same_length=False)

    # ----- noise -----
    def rms_db(self, raw_or_range):
        """How loud, on average (RMS), a raw file or a range of frames is."""
        if isinstance(raw_or_range, tuple):
            src, drop = self.region(*raw_or_range), True
        else:
            src, drop = raw_or_range, False
        try:
            done = run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "info", "-f", "f32le", "-ar", str(self.rate),
                        "-ac", str(self.channels), "-i", src, "-af",
                        "astats=measure_perchannel=none:measure_overall=RMS_level", "-f", "null", "-"], "The measuring")
        finally:
            if drop:
                self._drop(src)
        for line in done.stderr.decode("utf-8", "replace").splitlines():
            if "RMS level dB:" in line:
                try:
                    v = float(line.rsplit(":", 1)[1])
                except ValueError:
                    return None
                return None if math.isinf(v) or v < -150 else v
        return None

    def learn_noise(self):
        """The selection is background noise only: kept, to reduce it."""
        a, b = self._need_selection("learn the background noise from")
        if b - a < self.rate // 10:
            raise EditError("Select at least a tenth of a second of background noise.")
        db = self.rms_db((a, b))
        if db is None:
            raise EditError("The selection is silent: there is no noise in it to learn.")
        if self.noise:
            self._drop(self.noise[0])
        self.noise = (self.region(a, b), b - a, db)
        return (f"Learned the background noise from {self.words_at(b - a)} of the selection, about "
                f"{_num(-db, 0)} decibels under full level. Reduce background noise now uses it.")

    def quietest(self, a, b, window=0.25):
        """The quietest stretch of the part that is not digital silence:
        (from, to, db) in frames, from up to two seconds of quiet."""
        step = max(1, int(self.rate * window))
        src = self.region(a, b)
        try:
            done = run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ar", str(self.rate),
                        "-ac", str(self.channels), "-i", src, "-af",
                        f"asetnsamples=n={step}:p=0,astats=metadata=1:reset=1:measure_perchannel=none:"
                        "measure_overall=RMS_level,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
                        "-f", "null", "-"], "The measuring")
        finally:
            self._drop(src)
        levels = []
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            if "RMS_level=" in line:
                try:
                    v = float(line.split("=", 1)[1])
                except ValueError:
                    v = float("-inf")
                levels.append(v)
        usable = [(v, i) for i, v in enumerate(levels) if not math.isinf(v) and v > -120
                  and (i + 1) * step <= b - a + step // 2]
        if not usable:
            return None
        low, k = min(usable)
        first = last = k
        while first > 0 and levels[first - 1] - low < 3 and last - first + 1 < 8 and not math.isinf(levels[first - 1]):
            first -= 1
        while last + 1 < len(levels) and levels[last + 1] - low < 3 and last - first + 1 < 8 \
                and not math.isinf(levels[last + 1]):
            last += 1
        return a + first * step, min(b, a + (last + 1) * step), low

    def reduce_noise(self, strength):
        """Reduces steady background noise (hiss, hum, a fan) in the
        selection or the whole sound: learned from the noise taught
        (learn_noise), or from the quietest stretch of the part."""
        nr = {k: v for k, _w, v in NOISE}.get(strength)
        if nr is None:
            raise EditError("Light, medium or strong.")
        a, b, which = self.part()
        if b <= a:
            raise EditError("The sound is empty.")
        if self.noise:
            db, source = self.noise[2], "the noise you taught it"
        else:
            found = self.quietest(a, b)
            if found is None:
                raise EditError(f"{which[0].upper() + which[1:]} is silent: there is no noise to reduce.")
            qa, qb, db = found
            source = f"its quietest stretch, at {self.words_at(qa)}"
        floor = max(-80.0, min(-20.0, db + 2.0))
        return self._effect(f"afftdn=nr={nr}:nf={floor:.1f}", f"reduce background noise ({strength}) in",
                            f"background noise reduced, {NOISE_WORDS[strength].lower()}, learned from {source}")

    # ----- silence and sound -----
    def strip_silence(self, sounds, pad_before=0.010, pad_after=0.060):
        """Takes out the silences of the part: sounds [(from, to)] in
        seconds from the part's start (the engine's scan of it), a little
        kept before and after each sound."""
        a, b, which = self.part()
        total = b - a
        spans = []
        for s0, s1 in sounds:
            x = max(0, int(round((s0 - pad_before) * self.rate)))
            y = min(total, int(round((s1 + pad_after) * self.rate)))
            if y - x < 1:
                continue
            if spans and x <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], y)
            else:
                spans.append([x, y])
        if not spans:
            raise EditError(f"{which[0].upper() + which[1:]} is silent throughout at that level, so it is kept.")
        kept = sum(y - x for x, y in spans)
        if kept >= total:
            raise EditError(f"{which[0].upper() + which[1:]} has no silence that long, so it is kept as it is.")
        out = self._new()
        fb = self.frame_bytes
        with open(self.work, "rb") as src, open(out, "wb") as dst:
            for x, y in spans:
                _copy(src, dst, HEADER + (a + x) * fb, (y - x) * fb)
        self.replace(a, b, out, f"strip silence from {which}")
        self._drop(out)
        if which == "the selection":
            self.start, self.end = a, a + kept
        self.cursor = min(self.cursor, self.frames)
        places = len(spans) - 1 + int(spans[0][0] > 0) + int(spans[-1][1] < total)
        return (f"Took {self.words_at(total - kept)} of silence out of {which}, in {places} "
                f"place{'s' if places != 1 else ''}. It is now {self.words_at(self.frames)} long.")

    # ----- saving -----
    def save_to(self, path):
        """Writes the sound to path, in the kind its ending says, like the
        file it came from. Words to say; EditError if it can't."""
        path = os.path.abspath(path)
        ext = os.path.splitext(path)[1].lower()
        info = dict(self.info)
        if self.path is None or os.path.splitext(self.path)[1].lower() != ext:
            info = {"bits": 24 if ext in (".wav", ".flac", ".aif", ".aiff") and self.info.get("bits", 16) > 16 else 16,
                    "float": False, "bit_rate": 0}
        args = write_args(ext, info)
        if args is None:
            raise EditError(f"Sound files ending in {ext or 'nothing'} can't be written. Use .wav, .flac, .mp3, .ogg, "
                            f".opus or .m4a.")
        rate = self.rate
        if ext == ".opus" and rate not in (8000, 12000, 16000, 24000, 48000):
            rate = 48000
        folder = os.path.dirname(path) or "."
        tmp = os.path.join(folder, f".{os.path.basename(path)}.{os.getpid()}.part{ext}")
        try:
            run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", self.work, "-ar", str(rate)]
                + args + [tmp], f"{os.path.basename(path)}")
            os.replace(tmp, path)
        except (OSError, EditError) as e:
            self._drop(tmp)
            if isinstance(e, EditError):
                raise
            raise EditError(f"{os.path.basename(path)} could not be written: {e.strerror}.") from None
        if self.path is None or os.path.abspath(self.path) != path:
            self.info = info
        self.path, self.name = path, os.path.basename(path)
        self.changed = False
        return f"Saved {self.name}, {WRITES.get(ext, ext)}, {time_words(self.seconds())}."


class Clip:
    """Copied sound: a raw file of frames, its rate and channels."""

    def __init__(self, path, rate, channels, frames):
        self.path, self.rate, self.channels, self.frames = path, rate, channels, frames

    def seconds(self):
        return self.frames / float(self.rate)


def n_frames(raw, doc):
    return os.path.getsize(raw) // doc.frame_bytes


# ----- going by ear: the engine's stretches of sound -----

def silences(sounds, total):
    """The silences between the stretches of sound [(from, to)] (seconds)
    of a sound total seconds long: [(from, to)]."""
    out, at = [], 0.0
    for a, b in sorted(sounds):
        if a - at > 1e-3:
            out.append((at, a))
        at = max(at, b)
    if total - at > 1e-3:
        out.append((at, total))
    return out


def next_of(stretches, t, direction):
    """The next stretch beginning after t (direction 1), or the last
    beginning before it (-1): (from, to) or None."""
    if direction > 0:
        return next(((a, b) for a, b in sorted(stretches) if a > t + 1e-3), None)
    before = [(a, b) for a, b in sorted(stretches) if a < t - 1e-3]
    return before[-1] if before else None
