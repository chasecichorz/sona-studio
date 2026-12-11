"""How a song is exported: the kind of sound file, its quality, how loud,
and what part of the song. No window here, so the tests can try it all;
ui_mix.py asks (Control+Shift+F, or File, Export choices) and exports.

The choices are kept with the song ("export" in its file), so the next
Control+E exports the same way. A song that never chose exports as Sona
Studio always did: a WAV file, 16 bits, 44.1 kHz, with nothing changed.

    {"format": "wav" | "flac" | "mp3" | "ogg" | "opus",
     "rate": 44100 | 48000 | 96000,
     "bits": 16 | 24 | 32          (WAV and FLAC; 32 is floating point, WAV only)
     "dither": true                (when going down to 16 or 24 bits)
     "quality": "high" | "medium" | "small"   (MP3, Ogg and Opus)
     "loudness": null | -14 | -16 | -9 | -23  (LUFS to bring it to, or as it is)}

WAV, FLAC and Ogg Vorbis are written by the engine itself (Tracktion's
renderer, with its dither and its loudness normalising, which keeps the
loudest moment a decibel under the top). MP3 and Opus: the engine writes a
32-bit WAV at the chosen loudness, and ffmpeg (which comes with Sona
Studio) makes the MP3 or Opus file from it.
"""

FORMATS = ("wav", "flac", "mp3", "ogg", "opus")
FORMAT_WORDS = {
    "wav": "WAV, uncompressed, works everywhere",
    "flac": "FLAC, lossless and about half the size of WAV",
    "mp3": "MP3, small, plays everywhere",
    "ogg": "Ogg Vorbis, small and free",
    "opus": "Opus, the smallest for its quality",
}
SHORT = {"wav": "WAV", "flac": "FLAC", "mp3": "MP3", "ogg": "Ogg Vorbis", "opus": "Opus"}
EXTENSIONS = {"wav": ".wav", "flac": ".flac", "mp3": ".mp3", "ogg": ".ogg", "opus": ".opus"}
RATES = (44100, 48000, 96000)
RATE_WORDS = {44100: "44.1 kHz, as on a CD", 48000: "48 kHz, as for video", 96000: "96 kHz, the most detail"}
BITS = (16, 24, 32)
BIT_WORDS = {16: "16-bit, as on a CD", 24: "24-bit, for more mixing or mastering",
             32: "32-bit floating point, never cut off (WAV only)"}
QUALITIES = ("high", "medium", "small")
QUALITY_WORDS = {"high": "high quality, bigger file", "medium": "medium quality", "small": "smallest file"}
# MP3 (ffmpeg's -q:a, 0 best), Ogg (the engine's quality index, JUCE's
# list for Vorbis: 0 to 10, 10 best), Opus (bits a second).
MP3_Q = {"high": 0, "medium": 4, "small": 7}
OGG_Q = {"high": 9, "medium": 6, "small": 3}
OPUS_RATE = {"high": "192k", "medium": "128k", "small": "64k"}
LOUDNESS = (None, -14, -16, -9, -23)
LOUDNESS_WORDS = {
    None: "as it is, nothing changed",
    -14: "minus 14 LUFS, for streaming services",
    -16: "minus 16 LUFS, for podcasts and Apple Music",
    -9: "minus 9 LUFS, loud, as on many CDs",
    -23: "minus 23 LUFS, for broadcast",
}
DEFAULT = {"format": "wav", "rate": 44100, "bits": 16, "dither": False, "quality": "high", "loudness": None}
TAIL = 2.0


def read(data):
    """Choices from a song file; None if there are none (or they are not
    choices): the song exports as it always did."""
    if not isinstance(data, dict):
        return None
    out = dict(DEFAULT)
    if data.get("format") in FORMATS:
        out["format"] = data["format"]
    if data.get("rate") in RATES:
        out["rate"] = data["rate"]
    if data.get("bits") in BITS:
        out["bits"] = data["bits"]
    if isinstance(data.get("dither"), bool):
        out["dither"] = data["dither"]
    if data.get("quality") in QUALITIES:
        out["quality"] = data["quality"]
    if data.get("loudness") in LOUDNESS:
        out["loudness"] = data["loudness"]
    return tidy(out)


def tidy(options):
    """What can go together: FLAC has no 32 bits, Opus is always 48 kHz
    (the engine writes it at that rate), MP3 at most 48 kHz."""
    o = dict(DEFAULT)
    o.update(options or {})
    if o["format"] == "flac" and o["bits"] == 32:
        o["bits"] = 24
    if o["format"] == "opus":
        o["rate"] = 48000
    if o["format"] == "mp3" and o["rate"] > 48000:
        o["rate"] = 48000
    return o


def of(song):
    return tidy(song.export or {})


def lossy(o):
    return o["format"] in ("mp3", "ogg", "opus")


def words(o):
    """'FLAC, 24-bit, 48 kHz, brought to minus 14 LUFS'."""
    o = tidy(o)
    parts = [SHORT[o["format"]]]
    if o["format"] in ("wav", "flac"):
        parts.append("32-bit floating point" if o["bits"] == 32 else f"{o['bits']}-bit")
    else:
        parts.append(QUALITY_WORDS[o["quality"]])
    parts.append(f"{o['rate'] / 1000:g} kHz")
    if o["loudness"] is not None:
        parts.append(f"brought to minus {abs(o['loudness'])} LUFS")
    return ", ".join(parts)


def extension(o):
    return EXTENSIONS[tidy(o)["format"]]


def engine_render(o, path):
    """The engine's "render" arguments for these choices, writing to path
    (for MP3 and Opus, a WAV file ffmpeg then reads: path is that WAV)."""
    o = tidy(o)
    args = {"path": path, "rate": o["rate"], "tail": TAIL}
    if o["format"] in ("wav", "flac", "ogg"):
        args["format"] = o["format"]
        if o["format"] != "ogg":
            args["bits"] = o["bits"]
            args["dither"] = bool(o["dither"]) and o["bits"] < 32
        else:
            args["quality"] = OGG_Q[o["quality"]]
    else:
        args["format"] = "wav"
        args["bits"] = 32           # kept whole until ffmpeg makes the small file
    if o["loudness"] is not None:
        args["loudness"] = float(o["loudness"])
    return args


def ffmpeg_args(o, source, dest, title=None):
    """The ffmpeg command that makes an MP3 or Opus file from the engine's
    WAV; None for the formats the engine writes itself."""
    o = tidy(o)
    if o["format"] not in ("mp3", "opus"):
        return None
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", source]
    if o["format"] == "mp3":
        cmd += ["-codec:a", "libmp3lame", "-q:a", str(MP3_Q[o["quality"]]), "-ar", str(o["rate"])]
    else:
        cmd += ["-codec:a", "libopus", "-b:a", OPUS_RATE[o["quality"]]]
    if title:
        cmd += ["-metadata", f"title={title}"]
    cmd += [dest]
    return cmd


def file_name(song_name, o, what=None):
    """'My song.flac', or 'My song, bars 9 to 16.flac'."""
    base = song_name.replace("/", "-")
    if what:
        base += f", {what}"
    return base + extension(o)


def ranges(song, marked=None):
    """What part of the song can be exported: [(key, words, start, end)].
    The whole song, the marked bars, and between each two markers (and
    from the start to the first, the last to the end)."""
    from .song import bars_words
    end = song.end()
    out = [("song", "The whole song", 0.0, end)]
    if marked is not None:
        a, b = marked
        out.append(("marked", f"The marked bars, {bars_words(a, b, song.meter)}", a, b))
    marks = sorted(song.markers, key=lambda m: m["beat"])
    edges = [(0.0, "the start")] + [(m["beat"], m["name"]) for m in marks] + [(end, "the end")]
    for (a, an), (b, bn) in zip(edges, edges[1:]):
        if b - a > 1e-6 and marks:
            out.append((f"markers:{a}:{b}", f"From {an} to {bn}, {bars_words(a, b, song.meter)}", a, b))
    return out


def loudness_words(target, lufs):
    """After an export with a loudness target: how close it came."""
    if target is None or not isinstance(lufs, (int, float)):
        return ""
    diff = round(lufs - target, 1)
    if abs(diff) <= 0.5:
        return f" Its loudness is minus {abs(round(lufs, 1)):g} LUFS, as chosen."
    return (f" Its loudness is minus {abs(round(lufs, 1)):g} LUFS, {abs(diff):g} below the minus {abs(target)} chosen: "
            "it could not be made louder without its loudest moment going over the top.")
