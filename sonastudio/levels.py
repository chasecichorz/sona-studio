"""How loud a song or a track is, in words: what the engine measured
("render" with "measure": the loudest sample and where it is, and the
loudness as streaming services measure it, in LUFS; engine/levels.h).
No window here, so the tests try it; ui_edit.py asks and says it.

The person hears levels, not meters: so the loudest moment is said with
its bar and how far below the top it is, and the loudness with what a
streaming service would do with it.
"""

import math

BEATS_PER_BAR = 4
STREAMING_LUFS = -14     # what Spotify, YouTube and Apple Music turn songs to (about)
TOP_DB = -0.05           # from here on a 16-bit file is cut off: it distorts


def peak_db(peak):
    return 20 * math.log10(peak) if peak and peak > 0 else -100.0


def _number(x):
    """'1.5', '3', 'minus 14'."""
    x = round(x, 1)
    text = f"{abs(x):.1f}".rstrip("0").rstrip(".")
    return f"minus {text}" if x < 0 else text


def words(what, msg, start_beat, tempo):
    """What to say about a measurement. what: 'The whole song' or a
    track's name; msg: the engine's answer to "render"; start_beat: where
    the rendering began, to say where the loudest moment is."""
    from .song import place_words
    peak = float(msg.get("peak") or 0)
    lufs = msg.get("lufs")
    if peak <= 0.00001 or not isinstance(lufs, (int, float)) or lufs <= -70:
        return f"{what} makes no sound."
    db = peak_db(peak)
    from . import tempo as tempos
    where = place_words(start_beat + tempos.beats_for(tempo, start_beat, float(msg.get("peak_seconds") or 0)), False)
    if db >= TOP_DB:
        loudest = f"it reaches the top at {where}, so it distorts there"
    else:
        below = max(0.1, round(-db, 1))
        loudest = f"loudest at {where}, {_number(below)} decibel{'s' if below != 1 else ''} below the top"
    out = f"{what}: {loudest}. Loudness {_number(lufs)} LUFS"
    diff = round(lufs - STREAMING_LUFS)
    if what == "The whole song":
        if diff >= 1:
            out += (f": streaming services play songs at about minus 14, so they would turn it down by "
                    f"{diff} decibel{'s' if diff != 1 else ''}")
        elif diff <= -1:
            out += (f": streaming services play songs at about minus 14, so it would sound "
                    f"{-diff} decibel{'s' if diff != -1 else ''} quieter than most songs there")
            if diff <= -3:
                out += ". Control+Shift+Up turns the whole song up"
        else:
            out += ": about what streaming services play songs at"
    return out + "."
