"""Sounds, plugins and effects: what the window and the tests share.

A track starts with the sound of the first loop pasted on it (one of Sona
Studio's own, loops.SOUNDS). Here a track can be given another one, its
"instrument":

    {"kind": "sona", "sound": "warm-pad", "name": "Warm pad"}
        another of Sona Studio's own sounds
    {"kind": "surge", "patch": "patches_factory/Pads/MKS-70 Warm Pad",
     "name": "MKS-70 Warm Pad"}
        one of Surge XT's patches (the path under Surge XT's folder,
        without ".fxp"; a full path for one of the person's own)
    {"kind": "plugin", "plugin": KEY, "name": "Dexed"}
        any instrument plugin; with "program": 3 one of its own programs,
        with "midi_program": 0 (and "midi_bank") a sound chosen the MIDI
        way, as the General MIDI Synth wants it
    {"kind": "plugin", "plugin": "sfizz", "sfz": "pianos/...sfz",
     "pack": "salamander", "name": "Salamander grand piano"}
        a sampled instrument (samples.py): sfizz playing an SFZ file of
        a downloaded collection, named by where it is in the samples folder
    {"kind": "plugin", "plugin": kits.GEONKICK, "geonkick": "TimeKit/TimeKit.gkit",
     "plugin_name": "Geonkick", "name": "Time kit"}
        a synthesized drum kit or kick that comes with Geonkick (kits.py)

and each may have "gain_db" (what makes it about as loud as the sound it
took the place of) and "state" (the plugin's whole state, from the engine,
once its settings were changed). A track with no "instrument" plays its
own sound, as before.

Effects are lists on a track ("effects") and on the song:

    {"uid": "e3", "kind": "builtin", "type": "reverb", "name": "Reverb",
     "on": True}
    {"uid": "e4", "kind": "plugin", "plugin": KEY, "name": "MDA Delay",
     "on": True, "state": "..."}

No window here: the functions that change a song take the song (song.Song)
and return the words to say, and every change can be undone.
"""

import hashlib
import json
import re
import os

from . import drums, kits, library, loops, samples

# The plugins Sona Studio knows by name.
GM_SYNTH = "LV2:http://gareus.org/oss/lv2/gmsynth"
AVL_KITS = "LV2:http://gareus.org/oss/lv2/avldrums#"
# The General MIDI Synth playing another soundfont (instrumentpacks.py).
GM_SETS_PREFIX = "LV2:urn:sona-studio:gmsynth:"
SURGE = "Surge XT"

GM_FAMILIES = ["Piano", "Chromatic percussion", "Organ", "Guitar", "Bass", "Strings", "Ensemble", "Brass",
               "Reed", "Pipe", "Synth lead", "Synth pad", "Synth effects", "Ethnic", "Percussive",
               "Sound effects"]

GM_NAMES = [
    "Acoustic grand piano", "Bright acoustic piano", "Electric grand piano", "Honky-tonk piano",
    "Electric piano 1", "Electric piano 2", "Harpsichord", "Clavinet",
    "Celesta", "Glockenspiel", "Music box", "Vibraphone", "Marimba", "Xylophone", "Tubular bells", "Dulcimer",
    "Drawbar organ", "Percussive organ", "Rock organ", "Church organ", "Reed organ", "Accordion", "Harmonica",
    "Tango accordion",
    "Nylon string guitar", "Steel string guitar", "Jazz guitar", "Clean electric guitar", "Muted electric guitar",
    "Overdriven guitar", "Distortion guitar", "Guitar harmonics",
    "Acoustic bass", "Fingered electric bass", "Picked electric bass", "Fretless bass", "Slap bass 1",
    "Slap bass 2", "Synth bass 1", "Synth bass 2",
    "Violin", "Viola", "Cello", "Contrabass", "Tremolo strings", "Pizzicato strings", "Orchestral harp", "Timpani",
    "String ensemble 1", "String ensemble 2", "Synth strings 1", "Synth strings 2", "Choir aahs", "Voice oohs",
    "Synth voice", "Orchestra hit",
    "Trumpet", "Trombone", "Tuba", "Muted trumpet", "French horn", "Brass section", "Synth brass 1",
    "Synth brass 2",
    "Soprano sax", "Alto sax", "Tenor sax", "Baritone sax", "Oboe", "English horn", "Bassoon", "Clarinet",
    "Piccolo", "Flute", "Recorder", "Pan flute", "Blown bottle", "Shakuhachi", "Whistle", "Ocarina",
    "Square lead", "Sawtooth lead", "Calliope lead", "Chiff lead", "Charang lead", "Voice lead", "Fifths lead",
    "Bass and lead",
    "New age pad", "Warm pad", "Polysynth pad", "Choir pad", "Bowed pad", "Metallic pad", "Halo pad",
    "Sweep pad",
    "Rain", "Soundtrack", "Crystal", "Atmosphere", "Brightness", "Goblins", "Echoes", "Sci-fi",
    "Sitar", "Banjo", "Shamisen", "Koto", "Kalimba", "Bagpipe", "Fiddle", "Shanai",
    "Tinkle bell", "Agogo", "Steel drums", "Woodblock", "Taiko drum", "Melodic tom", "Synth drum",
    "Reverse cymbal",
    "Guitar fret noise", "Breath noise", "Seashore", "Bird tweet", "Telephone ring", "Helicopter", "Applause",
    "Gunshot",
]

# The effects that are always there (Tracktion's own, and Sona Studio's
# Auto pan), by the names they are offered under.
BUILTIN_EFFECTS = [
    # Sona Studio's own (engine/effects.h), the tools of mixing first.
    ("sonaEq", "Equalizer (low cut, bass, three middle bands, treble, high cut, each where you choose)"),
    ("sonaCompressor", "Compressor (evens out loud and quiet; threshold, ratio, knee and makeup)"),
    ("sonaLimiter", "Limiter (keeps the loudest moments under a ceiling; the last effect of the whole song)"),
    ("sonaGate", "Gate and expander (silences or softens the quiet parts between notes)"),
    ("sonaDeesser", "De-esser (softens sharp S sounds in a voice)"),
    ("sonaSaturation", "Saturation (warm distortion: tape, clipping or valve)"),
    ("sonaImager", "Stereo width (wider or narrower, the bass in mono)"),
    ("sonaHighPass", "High-pass filter (takes away the bass, 12 to 48 decibels an octave)"),
    ("sonaLowPass", "Low-pass filter (takes away the treble, 12 to 48 decibels an octave)"),
    ("reverb", "Reverb (the sound of a room)"),
    ("delay", "Echo"),
    ("chorus", "Chorus"),
    ("sonaFlanger", "Flanger (a sweeping, jet plane sound)"),
    ("phaser", "Phaser"),
    ("sonaTremolo", "Tremolo (the sound pulses louder and softer)"),
    ("sonaVibrato", "Vibrato (the pitch wavers)"),
    ("autopan", "Auto pan (moves the sound left and right by itself)"),     # Sona Studio's own (engine/pan.h)
    ("touchfx", "Touch effects (filter, echo, beat repeat and gate, played on the XY pad)"),   # engine/touchfx.h
    # Tracktion's own, as they always were.
    ("4bandEq", "Tone (bass, middle, treble)"),
    ("compressor", "Simple compressor (evens out loud and quiet)"),
    ("lowpass", "Simple low-pass filter"),
]

# Channel strips: several of Sona Studio's own effects at once, set for a
# kind of track (their settings by id, in their own units; engine/effects.h).
# Each is added as the effects it is made of, so each can be changed,
# switched off or taken away on its own.
STRIPS = [
    ("vocal", "Channel strip: vocal (low cut, equalizer, compressor, de-esser)", [
        ("sonaHighPass", "High-pass filter", {"freq": 90, "slope": 1}),
        ("sonaEq", "Equalizer", {"lowmid_freq": 300, "lowmid_gain": -2, "highmid_freq": 3000, "highmid_gain": 2,
                                 "highshelf_freq": 10000, "highshelf_gain": 2}),
        ("sonaCompressor", "Compressor", {"threshold": -20, "ratio": 3, "attack": 5, "release": 100, "knee": 6,
                                          "makeup": 4}),
        ("sonaDeesser", "De-esser", {"freq": 6500, "threshold": -28, "amount": 6}),
    ]),
    ("drums", "Channel strip: drums (low cut, equalizer, compressor, a little saturation)", [
        ("sonaHighPass", "High-pass filter", {"freq": 30, "slope": 0}),
        ("sonaEq", "Equalizer", {"lowshelf_freq": 80, "lowshelf_gain": 2, "lowmid_freq": 400, "lowmid_gain": -3,
                                 "highshelf_freq": 10000, "highshelf_gain": 2}),
        ("sonaCompressor", "Compressor", {"threshold": -16, "ratio": 4, "attack": 15, "release": 120, "knee": 3,
                                          "makeup": 3}),
        ("sonaSaturation", "Saturation", {"drive": 3, "kind": 0, "mix": 50}),
    ]),
    ("bass", "Channel strip: bass (low cut, equalizer, compressor, warmth, the bass in mono)", [
        ("sonaHighPass", "High-pass filter", {"freq": 30, "slope": 1}),
        ("sonaEq", "Equalizer", {"lowshelf_freq": 80, "lowshelf_gain": 2, "lowmid_freq": 250, "lowmid_gain": -2,
                                 "mid_freq": 800, "mid_gain": 1.5}),
        ("sonaCompressor", "Compressor", {"threshold": -18, "ratio": 4, "attack": 20, "release": 150, "knee": 6,
                                          "makeup": 3}),
        ("sonaSaturation", "Saturation", {"drive": 4, "kind": 2, "mix": 30}),
        ("sonaImager", "Stereo width", {"width": 60, "bass_mono": 3}),
    ]),
    ("master", "Channel strip: master, for the whole song (low cut, gentle compressor, the bass in mono, limiter)", [
        ("sonaHighPass", "High-pass filter", {"freq": 25, "slope": 0}),
        ("sonaCompressor", "Compressor", {"threshold": -12, "ratio": 2, "attack": 30, "release": 200, "knee": 12,
                                          "makeup": 1.5}),
        ("sonaImager", "Stereo width", {"width": 100, "bass_mono": 2}),
        ("sonaLimiter", "Limiter", {"ceiling": -1, "gain": 3, "release": 100}),
    ]),
]
STRIP_NAMES = {k: name for k, name, _parts in STRIPS}
BUILTIN_NAMES = dict(BUILTIN_EFFECTS)

# Effect plugins that come with Sona Studio and whose own names say
# little: the name they are offered and kept under, and what they do.
PLAIN_EFFECTS = {
    "master_me": ("Automatic mastering", "makes the whole song even and loud enough, by itself"),
}

# The most useful effects of the packs of more effects (effectpacks.py),
# by the name the plugin gives itself: the name they are offered and kept
# under, and what they do. They are offered before the others, so that
# what most people want is near the top of a long list.
PACK_EFFECTS = {
    # Studio effects: LSP
    "LSP Compressor Stereo": ("LSP Compressor", "evens out loud and quiet"),
    "LSP Limiter Stereo": ("LSP Limiter", "keeps the loudest moments under a ceiling, so nothing is too loud"),
    "LSP Gate Stereo": ("LSP Gate", "silences the quiet parts between notes, such as hiss or hum"),
    "LSP Expander Stereo": ("LSP Expander", "makes the quiet parts quieter"),
    "LSP Deesser Stereo": ("LSP De-esser", "softens sharp S sounds in a voice"),
    "LSP Parametric Equalizer x8 Stereo": ("LSP Equalizer, 8 bands", "turns up or down the bass, middle or treble, exactly where you choose"),
    "LSP Parametric Equalizer x16 Stereo": ("LSP Equalizer, 16 bands", "the same with 16 bands"),
    "LSP Graphic Equalizer x16 Stereo": ("LSP Graphic equalizer", "16 fixed bands of the sound, each turned up or down"),
    "LSP Multiband Compressor Stereo x8": ("LSP Multiband compressor", "evens out loud and quiet in the bass, middle and treble separately"),
    "LSP Multiband Limiter Stereo": ("LSP Multiband limiter", "a limiter for the bass, middle and treble separately"),
    "LSP Clipper Stereo": ("LSP Clipper", "cuts off the sharpest peaks, so the song can be louder"),
    "LSP Autogain Stereo": ("LSP Autogain", "keeps the sound at the same loudness by itself"),
    "LSP Loudness Compensator Stereo": ("LSP Loudness compensator", "keeps the bass and treble full when the sound is turned down"),
    "LSP Beat Breather Stereo": ("LSP Beat breather", "brings out or softens the hits of drums"),
    "LSP Slapback Delay Stereo": ("LSP Slapback delay", "one or two short echoes, as on old rock and roll records"),
    "LSP Artistic Delay Stereo": ("LSP Artistic delay", "echoes with many repeats, each set on its own"),
    "LSP Chorus Stereo": ("LSP Chorus", "makes one sound into several, slightly apart"),
    "LSP Flanger Stereo": ("LSP Flanger", "a sweeping, jet plane sound"),
    "LSP Phaser Stereo": ("LSP Phaser", "a slow swirling sound"),
    "LSP Filter Stereo": ("LSP Filter", "takes away the bass or the treble"),
    # Studio effects: Calf
    "Calf Reverb": ("Calf Reverb", "the sound of a room or a hall"),
    "Calf Vintage Delay": ("Calf Vintage delay", "echoes that repeat in time with the song"),
    "Calf Compressor": ("Calf Compressor", "evens out loud and quiet"),
    "Calf Limiter": ("Calf Limiter", "keeps the loudest moments under a ceiling"),
    "Calf Equalizer 8 Band": ("Calf Equalizer, 8 bands", "turns up or down the bass, middle or treble"),
    "Calf Multi Chorus": ("Calf Chorus", "makes one sound into several, slightly apart"),
    "Calf Rotary Speaker": ("Calf Rotary speaker", "the spinning speaker of an organ"),
    "Calf Saturator": ("Calf Saturator", "warm, gentle distortion"),
    "Calf Tape Simulator": ("Calf Tape simulator", "the sound of an old tape recorder"),
    "Calf Exciter": ("Calf Exciter", "adds sparkle to the treble"),
    "Calf Bass Enhancer": ("Calf Bass enhancer", "makes the bass sound fuller"),
    "Calf Deesser": ("Calf De-esser", "softens sharp S sounds in a voice"),
    "Calf Gate": ("Calf Gate", "silences the quiet parts between notes"),
    "Calf Transient Designer": ("Calf Transient designer", "makes the start of each note harder or softer"),
    "Calf Vinyl": ("Calf Vinyl", "the crackle and wobble of a record player"),
    "Calf Crusher": ("Calf Bit crusher", "a rough, low-fi digital sound"),
    "Calf Pulsator": ("Calf Tremolo", "the sound pulses louder and softer"),
    "Calf Phaser": ("Calf Phaser", "a slow swirling sound"),
    "Calf Flanger": ("Calf Flanger", "a sweeping, jet plane sound"),
    "Calf Envelope Filter": ("Calf Auto wah", "a filter that opens the harder you play"),
    # Effects that listen to another track (a sidechain, mixing.py): in
    # their Effects window, "Listens to" chooses the track.
    "Calf Sidechain Compressor": ("Calf Sidechain compressor", "turns this track down while another track plays (choose it with Listens to)"),
    "Calf Sidechain Gate": ("Calf Sidechain gate", "lets this track through only while another track plays"),
    "Calf Sidechain Limiter": ("Calf Sidechain limiter", "a limiter that another track sets off"),
    # Studio effects: x42
    "x42-eq - Parametric Equalizer Stereo": ("x42 Equalizer", "turns up or down the bass, middle or treble, exactly where you choose"),
    "x42-dpl - Digital Peak Limiter Stereo": ("x42 Peak limiter", "keeps the song under a ceiling; good as the last effect of the whole song"),
    "x42-comp - Dynamic Compressor Stereo": ("x42 Compressor", "evens out loud and quiet, with few settings"),
    "x42-Autotune": ("x42 Autotune", "pulls a sung or played note to the nearest right one"),
    "Stereo Balance Control": ("x42 Stereo balance", "moves the sound left or right, and can swap the sides"),
    # Studio effects: Airwindows
    "ToTape6": ("Airwindows Tape", "the warmth of a tape machine"),
    "Verbity": ("Airwindows Verbity", "a smooth reverb with four settings"),
    "Galactic": ("Airwindows Galactic", "a huge, spacey reverb"),
    "kPlateA": ("Airwindows Plate reverb", "the bright ring of a metal plate reverb"),
    "Mastering": ("Airwindows Mastering", "finishing touches for the whole song"),
    "Console7Channel": ("Airwindows Console", "the sound of a mixing desk on a track"),
    "Drive": ("Airwindows Drive", "overdrive, gentle to strong"),
    "DeBess": ("Airwindows De-esser", "softens sharp S sounds in a voice"),
    "Pressure6": ("Airwindows Compressor", "evens out loud and quiet, musically"),
    "Baxandall": ("Airwindows Tone", "simple bass and treble"),
    "Air4": ("Airwindows Air", "a breath of high treble"),
    "PurestDrive": ("Airwindows Purest drive", "the faintest warmth"),
    "DrumSlam": ("Airwindows Drum slam", "makes drums punch harder"),
    "BassDrive": ("Airwindows Bass drive", "overdrive for a bass"),
    # Studio effects: Chow
    "CHOWTapeModel": ("Chow Tape", "a reel-to-reel tape machine: warmth, wobble and hiss"),
    "ChowPhaserStereo": ("Chow Phaser", "a phaser with a rich sweep"),
    "ChowCentaur": ("Chow Centaur", "the famous Klon Centaur overdrive pedal"),
    # Studio effects: ZamAudio
    "ZamVerb": ("ZamVerb, convolution reverb", "the sound of a real room, recorded"),
    "ZaMaximX2": ("Zam Maximizer", "makes the whole song louder without going over"),
    "ZamCompX2": ("Zam Compressor", "evens out loud and quiet"),
    "ZaMultiCompX2": ("Zam Multiband compressor", "evens out loud and quiet in three bands"),
    "ZamTube": ("Zam Tube", "the warmth of a valve amplifier"),
    "ZamEQ2": ("Zam Equalizer", "two bands and bass and treble"),
    "ZamGEQ31": ("Zam Graphic equalizer", "31 fixed bands of the sound, each turned up or down"),
    "ZamDelay": ("Zam Delay", "echoes in time with the song"),
    "ZamGateX2": ("Zam Gate", "silences the quiet parts between notes"),
    "ZamAutoSat": ("Zam Auto saturation", "soft saturation with no settings"),
    # Studio effects: Guitar
    "GxAmplifier-Stereo-X": ("Guitarix Amplifier", "a guitar amplifier with its cabinet, from clean to heavy"),
    "GxCabinet": ("Guitarix Cabinet", "the speaker box of a guitar amplifier"),
    "GxTubeScreamer": ("Guitarix Tube Screamer", "the classic green overdrive pedal"),
    "GxBoss DS1": ("Guitarix DS-1 distortion", "a classic orange distortion pedal"),
    "GxRat": ("Guitarix Rat", "a classic distortion pedal"),
    "GxBigMuffPi": ("Guitarix Big Muff", "thick fuzz"),
    "GxFuzzFaceJH2": ("Guitarix Fuzz Face", "sixties fuzz"),
    "GxWahwah": ("Guitarix Wah", "a wah pedal"),
    "GxAutoWah": ("Guitarix Auto wah", "a wah that follows how hard you play"),
    "GxCompressor": ("Guitarix Compressor", "evens out how hard each note is played"),
    "GxChorus-Stereo": ("Guitarix Chorus", "makes one guitar sound like several"),
    "GxTremolo": ("Guitarix Tremolo", "the sound pulses louder and softer"),
    "GxEchoCat": ("Guitarix Tape echo", "an old tape echo"),
    "GxZita_rev1-Stereo": ("Guitarix Zita reverb", "a natural room or hall reverb"),
    "GxSVT": ("Guitarix Bass amplifier", "a big bass amplifier"),
    "GxPlexi": ("Guitarix Plexi", "a classic British amplifier sound"),
}

# Effects that are found, but that do nothing useful in Sona Studio: they
# show something in a window of their own, or they need more outputs than
# a track has. Not offered. (Those that need a second sound, a sidechain,
# are offered since a track can give them one: PACK_EFFECTS.)
HIDDEN_EFFECTS = {
    "Calf Analyzer", "Calf Vocoder", "Calf X-Over 2 Band", "Calf X-Over 3 Band", "Calf X-Over 4 Band",
    "Calf Compensation Delay Line",
}

# Surge XT folders that hold no sounds to play from loops.
# (Vocoder: those patches play a microphone through Surge XT, so as an
# instrument they are silent.)
SURGE_SKIP = {"Templates", "Tutorials", "MPE", "Audio In", "Vocoder"}
SURGE_SKIP_AUTHORS = {"LinnStrument MPE"}
SURGE_SAME = {"Bass": "Basses", "Vox": "Voices"}

GAIN_LIMITS = (-30.0, 24.0)


# ----- what kind of track -----

def family(track_sound):
    """'drums', 'audio' (recorded loops), 'bus' (mixing.py) or 'notes'."""
    if track_sound == "drums":
        return "drums"
    if track_sound == "bus":
        return "bus"
    if track_sound in library.AUDIO_SOUNDS:
        return "audio"
    return "notes"


def instrument_name(instrument, track_sound):
    if instrument and instrument.get("name"):
        return str(instrument["name"])
    return (loops.SOUNDS.get(track_sound) or library.AUDIO_SOUNDS.get(track_sound) or {}).get("name", "Track")


def plugin_of(track):
    """The words for what plays a track, for the Settings window's name:
    'Warm pad (Surge XT)'."""
    inst = track.get("instrument") or {}
    name = instrument_name(inst, track["sound"])
    kind = inst.get("kind")
    if kind == "plugin":
        from . import sampler
        if sampler.is_sampler(inst):
            return f"{name} (Sampler)"
        maker = inst.get("plugin_name") or ""
        return f"{name} ({maker})" if maker and maker != name else name
    if track["sound"] == "drums" and kind in (None, "sona"):
        return name
    return f"{name} ({SURGE})"


# ----- for the engine -----

def _is_sampler(instrument):
    from . import sampler
    return sampler.is_sampler(instrument)


def engine_sound(instrument, track_sound, drums_dir, surge_patches):
    """The sound the engine is to make for a track: its own (loops), or
    the instrument it was given."""
    if not instrument:
        return loops.engine_sound(track_sound, drums_dir, surge_patches)
    kind = instrument.get("kind")
    state = instrument.get("state")
    if instrument.get("crashed"):
        # Set aside after it crashed (guard.py), and not loaded: the track
        # plays its own sound, or, when that is Surge XT's and Surge XT is
        # what crashed, the engine's plain synthesizer.
        if kind == "plugin" or family(track_sound) == "drums":
            return loops.engine_sound(track_sound, drums_dir, surge_patches)
        return {"kind": "synth"}
    if kind == "sona":
        sound = loops.engine_sound(instrument.get("sound") or track_sound, drums_dir, surge_patches)
    elif kind == "surge":
        sound = {"kind": "plugin", "plugin": SURGE, "name": SURGE,
                 "patch": surge_patch_path(instrument.get("patch", ""), surge_patches)}
    elif kind == "plugin" and isinstance(instrument.get("drumgizmo"), str):
        # A recorded drum kit (kits.py): DrumGizmo, given the kit as its
        # state, made anew each time from where the kit is on this computer.
        kit = samples.full_path(instrument["drumgizmo"])
        midimap = samples.full_path(instrument.get("midimap"))
        if kit is None or midimap is None:
            return loops.engine_sound(track_sound, drums_dir, surge_patches)
        return {"kind": "plugin", "plugin": kits.DRUMGIZMO, "name": "DrumGizmo",
                "state": kits.drumgizmo_state(kit, midimap)}
    elif kind == "plugin" and isinstance(instrument.get("geonkick"), str):
        # A kit or kick of Geonkick's (kits.py): given as its state, made
        # anew each time from the kit's file.
        state = kits.geonkick_state(instrument["geonkick"])
        if state is None:
            return loops.engine_sound(track_sound, drums_dir, surge_patches)
        return {"kind": "plugin", "plugin": kits.GEONKICK, "name": "Geonkick", "state": state}
    elif kind == "plugin" and isinstance(instrument.get("helm"), str):
        # One of Helm's own sounds (instrumentpacks.py): given as its state,
        # made anew each time from its file.
        from . import instrumentpacks
        state = instrumentpacks.helm_state(instrument["helm"])
        if state is None:
            return loops.engine_sound(track_sound, drums_dir, surge_patches)
        return {"kind": "plugin", "plugin": instrumentpacks.HELM, "name": "Helm", "state": state}
    elif kind == "plugin" and _is_sampler(instrument):
        from . import sampler
        sound = sampler.engine_sound(instrument)
        if sound is None:
            return loops.engine_sound(track_sound, drums_dir, surge_patches)
    elif kind == "plugin" and samples.is_sampled(instrument):
        path = samples.full_path(instrument["sfz"])
        if path is None:
            # Not on this computer (the window says so): its own sound.
            return loops.engine_sound(track_sound, drums_dir, surge_patches)
        sound = {"kind": "plugin", "plugin": samples.SFIZZ, "name": samples.SFIZZ, "sfz": path}
    elif kind == "plugin":
        # (A Real instruments' sound set that is not on this computer is
        # played by the General MIDI Synth that comes with Sona Studio:
        # instrumentpacks.py.)
        from . import instrumentpacks
        sound = {"kind": "plugin", "plugin": instrumentpacks.engine_plugin(instrument.get("plugin", "")),
                 "name": instrument.get("plugin_name") or instrument.get("name") or ""}
        for key in ("program", "midi_program", "midi_bank"):
            if isinstance(instrument.get(key), int):
                sound[key] = instrument[key]
        if isinstance(instrument.get("program"), int) and isinstance(instrument.get("program_name"), str):
            sound["program_name"] = instrument["program_name"]
        if isinstance(instrument.get("preset"), str):
            sound["patch"] = instrument["preset"]       # a .vstpreset file (vst3_presets)
    else:
        return loops.engine_sound(track_sound, drums_dir, surge_patches)
    if state and sound.get("kind") == "plugin":
        sound = dict(sound, state=state)
    return sound


def gain_of(instrument, track_sound):
    """How much louder or softer the track's sound is played, so it is
    about as loud as the others (before the track's own volume)."""
    if instrument and not instrument.get("crashed"):
        if isinstance(instrument.get("gain_db"), (int, float)):
            return float(instrument["gain_db"])
        if instrument.get("kind") == "sona":
            return loops.SOUNDS.get(instrument.get("sound"), {}).get("gain_db", 0.0)
    return loops.SOUNDS.get(track_sound, {}).get("gain_db", 0.0)


def engine_effects(effects):
    out = []
    for e in effects or []:
        if e.get("crashed"):
            continue        # switched off after it crashed (guard.py): not loaded at all
        spec = {"uid": e["uid"], "kind": e["kind"], "on": bool(e.get("on", True)), "name": e.get("name", "")}
        if e["kind"] == "plugin":
            spec["plugin"] = e.get("plugin", "")
        else:
            spec["type"] = e.get("type", "")
        if e.get("state"):
            spec["state"] = e["state"]
        elif e.get("settings"):
            spec["settings"] = dict(e["settings"])      # a channel strip's, until it has a state of its own
        out.append(spec)
    return out


# ----- Surge XT's library -----

def surge_root(surge_patches):
    return os.path.dirname(surge_patches.rstrip("/")) if surge_patches else ""


def surge_patch_path(patch, surge_patches):
    """The file of a patch: under Surge XT's folder, or one of the
    person's own (a full path)."""
    if os.path.isabs(patch):
        return patch if patch.endswith(".fxp") else patch + ".fxp"
    return os.path.join(surge_root(surge_patches), patch + ".fxp")


def surge_user_folder():
    return os.path.join(os.path.expanduser("~"), "Documents", "Surge XT", "Patches")


def surge_library(surge_patches, user_folder=None):
    """Every Surge XT patch there is: [{"name", "category", "author",
    "patch"}], the factory's first, then other people's, then the person's
    own. Folders of things that are not sounds to play are left out."""
    root = surge_root(surge_patches)
    out = []

    def walk(base, depth):
        top = os.path.join(root, base)
        found = []
        for folder, dirs, files in os.walk(top):
            dirs.sort()
            parts = os.path.relpath(folder, top).split(os.sep)
            if parts == ["."] or len(parts) < depth:
                continue
            author = parts[0] if depth == 2 else ""
            category = parts[depth - 1]
            if category in SURGE_SKIP or author in SURGE_SKIP_AUTHORS:
                continue
            for name in sorted(files):
                if name.endswith(".fxp"):
                    rel = os.path.join(base, os.path.relpath(folder, top), name[:-4])
                    found.append({"name": name[:-4], "category": SURGE_SAME.get(category, category),
                                  "author": author, "patch": rel})
        return found

    if root and os.path.isdir(root):
        out += walk("patches_factory", 1)
        out += walk("patches_3rdparty", 2)
    user = user_folder if user_folder is not None else surge_user_folder()
    if user and os.path.isdir(user):
        for folder, dirs, files in os.walk(user):
            dirs.sort()
            for name in sorted(files):
                if name.endswith(".fxp"):
                    out.append({"name": name[:-4], "category": "Your own patches", "author": "",
                                "patch": os.path.join(folder, name[:-4])})
    return out


def surge_categories(patches):
    """The categories in the order they are shown: the factory's own
    order first, then the rest by name, the person's own last."""
    seen = []
    for p in patches:
        if not p["author"] and p["category"] not in seen and p["category"] != "Your own patches":
            seen.append(p["category"])
    rest = sorted({p["category"] for p in patches} - set(seen) - {"Your own patches"})
    last = ["Your own patches"] if any(p["category"] == "Your own patches" for p in patches) else []
    return seen + rest + last


# ----- the plugins that were found -----

def usable(plugins):
    """The plugins as they are offered: when a plugin is there in more than
    one format, only one of them: VST3, else CLAP, else LV2, else VST2 (which
    JUCE calls "VST"). (A plugin made for Windows, windows.py, is always
    offered, and said to be one: it may be there for Linux too.)"""
    linux = [p for p in plugins if not p.get("windows")]
    vst3 = {p["name"] for p in linux if p.get("format") == "VST3"}
    clap = {p["name"] for p in linux if p.get("format") == "CLAP"}
    lv2 = {p["name"] for p in linux if p.get("format") == "LV2"}
    return [p for p in plugins
            if not (p.get("format") == "CLAP" and not p.get("windows") and p["name"] in vst3)
            and not (p.get("format") == "LV2" and (p["name"] in vst3 or p["name"] in clap))
            and not (p.get("format") == "VST" and not p.get("windows") and (p["name"] in vst3 or p["name"] in clap or p["name"] in lv2))]


def format_words(plugin):
    """A plugin's format as it is said: "VST2" for what JUCE calls "VST"."""
    fmt = plugin.get("format") or "plugin"
    return "VST2" if fmt == "VST" else fmt


def offered_name(plugin):
    """A plugin's name as lists show it: "Surge XT (Windows)" for one made
    for Windows."""
    return plugin["name"] + (" (Windows)" if plugin.get("windows") else "")


def plain_effect(plugin):
    """(plain name, what it does) for an effect Sona Studio has words for,
    else None. (Not for a Windows plugin with the same name.)"""
    if plugin.get("windows"):
        return None
    return PLAIN_EFFECTS.get(plugin["name"]) or PACK_EFFECTS.get(plugin["name"])


def effects_to_offer(plugins):
    """The effect plugins as the list of effects to add has them: one of
    each (usable), without those that do nothing useful here
    (HIDDEN_EFFECTS); those with plain words first, by their plain name,
    then the rest by name."""
    shown = [p for p in usable(plugins) if p.get("windows") or p["name"] not in HIDDEN_EFFECTS]

    def order(p):
        plain = plain_effect(p)
        return (plain is None, (plain[0] if plain else p["name"]).lower())
    return sorted(shown, key=order)


def effect_offer(plugin):
    """An effect plugin as the list of effects to add has it: (the name it
    is kept under in the song, its line in the list)."""
    maker = plugin.get("maker") or "someone unknown"
    plain = plain_effect(plugin)
    if plain:
        return plain[0], f"{plain[0]} ({plain[1]}; the plugin {plugin['name']}, by {maker})"
    if plugin.get("windows"):
        return plugin["name"], f"{plugin['name']} (a Windows plugin, by {maker})"
    return plugin["name"], f"{plugin['name']} ({format_words(plugin)}, by {maker})"


def has_plugin(plugins, key):
    return any(p.get("key") == key for p in plugins)


def drum_kits(plugins):
    """The drum kits of real recorded drums (AVL), the plain ones."""
    kits = [p for p in plugins if p.get("key", "").startswith(AVL_KITS) and not p["key"].endswith("Multi")]
    return sorted(kits, key=lambda p: p["name"])


def other_instruments(plugins, track_family):
    """Instrument plugins that have no place of their own in the list."""
    out = []
    for p in usable(plugins):
        key = p.get("key", "")
        if (p["name"] == SURGE and not p.get("windows")) or key == GM_SYNTH:
            continue
        if key.startswith(GM_SETS_PREFIX):
            continue    # another sound set of Real instruments (instrumentpacks.py)
        if p["name"].lower() in (samples.SFIZZ, samples.SFIZZ + "-multi") and not p.get("windows"):
            continue    # under "Sampled instruments", each with its file
        if key.startswith(AVL_KITS):
            continue    # under "Drum kits" on drum tracks; not for notes
        if key == kits.DRUMGIZMO:
            continue    # silent with no kit: its kits are under "Drum kits"
        if key == kits.GEONKICK:
            continue    # its kits are under "Drum kits", its kicks have a kind of their own
        out.append(p)
    # (By name; the one for Linux before the same one for Windows.)
    return sorted(out, key=lambda p: (p["name"].lower(), bool(p.get("windows"))))


# ----- VST3 presets -----

def vst3_preset_folders():
    """Where VST3 presets are kept on Linux (Steinberg's own places): the
    person's own first."""
    home = os.path.expanduser("~")
    # (SONA_STUDIO_VST3_PRESETS: the presets that come with Sona Studio,
    # such as Odin 2's own sounds, odin.py.)
    shipped = [p for p in os.environ.get("SONA_STUDIO_VST3_PRESETS", "").split(":") if p]
    return [os.path.join(home, ".vst3", "presets")] + shipped + ["/usr/local/share/vst3/presets",
                                                                  "/usr/share/vst3/presets"]


def vst3_presets(plugin_name, folders=None):
    """The .vstpreset files of a plugin: in PLACE/MAKER/PLUGIN NAME/ and the
    folders under it, [{"name", "path", "group"}], by group and name."""
    out = []
    want = plugin_name.lower()
    for top in folders if folders is not None else vst3_preset_folders():
        try:
            makers = sorted(os.listdir(top))
        except OSError:
            continue
        for maker in makers:
            try:
                names = os.listdir(os.path.join(top, maker))
            except OSError:
                continue
            for name in names:
                if name.lower() != want:
                    continue
                root = os.path.join(top, maker, name)
                for where, dirs, files in os.walk(root):
                    dirs.sort()
                    group = os.path.relpath(where, root)
                    for f in sorted(files):
                        if f.lower().endswith(".vstpreset"):
                            out.append({"name": f[:-10], "path": os.path.join(where, f),
                                        "group": "" if group == "." else group.replace(os.sep, ", ")})
    return out


def preset_sounds(plugin, label, folders=None):
    """A VST3 plugin's preset files as sounds of its kind."""
    if plugin.get("format") != "VST3":
        return []
    return [{"label": (f"{pr['name']}, preset" + (f" in {pr['group']}" if pr["group"] else "")),
             "kind_label": label,
             "instrument": {"kind": "plugin", "plugin": plugin["key"], "name": pr["name"],
                            "plugin_name": plugin["name"], "preset": pr["path"]}}
            for pr in vst3_presets(plugin["name"], folders)]


# ----- the list of sounds to choose from -----

def kinds(track_sound, plugins, surge_patches, user_folder=None, sampled=None, getting=None, preset_folders=None):
    """What the Sounds window shows for a track: [{"label", "sounds",
    "plugin" (for a plugin whose programs are asked for when it is
    chosen)}]; each sound is {"label", "instrument", "kind_label"}.
    instrument None means the track's own sound. sampled: the sampled
    instruments there are (samples.installed()); getting: the collection
    being got now, if one is. The last kind gets the collections that are
    not here yet: its lines have "action": "samples" and "collection"."""
    if sampled is None:
        sampled = samples.installed()
    fam = family(track_sound)
    out = []

    def add(label, sounds, plugin=None):
        for s in sounds:
            s["kind_label"] = label
        out.append({"label": label, "sounds": sounds, "plugin": plugin})

    if fam == "audio":
        return out
    if fam == "drums":
        from . import sampler
        my_kits = [{"label": e["name"], "instrument": sampler.mine_instrument(e)}
                   for e in sampler.my_list() if e.get("drums")]
        if my_kits:
            add("My instruments", my_kits)
        kit_lines = [{"label": "Sona Studio's drum kit", "instrument": None}]
        for p in drum_kits(plugins):
            name = p["name"].replace(" Drumkit", " drum kit")
            kit_lines.append({"label": name + ", real recorded drums",
                              "instrument": {"kind": "plugin", "plugin": p["key"], "name": name,
                                             "plugin_name": "AVL Drumkits"}})
        for s in sampled:
            if s.get("drums"):
                kind = ", recorded drums, played by DrumGizmo" if s.get("drumgizmo") else ", sampled"
                kit_lines.append({"label": s["name"] + kind, "instrument": samples.instrument(s)})
        geonkick_kits, geonkick_kicks = ([], [])
        if has_plugin(plugins, kits.GEONKICK):
            geonkick_kits, geonkick_kicks = kits.geonkick_sounds()
        add("Drum kits", kit_lines + geonkick_kits)
        add(GEONKICK_KICKS, geonkick_kicks)
    else:
        from . import sampler
        my_insts = [{"label": e["name"], "instrument": sampler.mine_instrument(e)}
                    for e in sampler.my_list() if not e.get("drums")]
        if my_insts:
            add("My instruments", my_insts)
        own = []
        for sound_id, sound in loops.SOUNDS.items():
            if sound_id == "drums":
                continue
            inst = None if sound_id == track_sound else {"kind": "sona", "sound": sound_id, "name": sound["name"]}
            own.append({"label": sound["name"] + (", this track's own sound" if inst is None else ""),
                        "instrument": inst})
        add("Sona Studio's own sounds", own)
        if has_plugin(plugins, GM_SYNTH):
            # From the sound set chosen (instrumentpacks.py): GeneralUser GS,
            # which comes with Sona Studio, unless another was chosen.
            from . import instrumentpacks
            gm_set = instrumentpacks.chosen_set(plugins)
            for i, fam_name in enumerate(GM_FAMILIES):
                add(f"Real instruments: {fam_name}",
                    [{"label": GM_NAMES[n], "instrument": instrumentpacks.gm_instrument(n, gm_set)}
                     for n in range(i * 8, i * 8 + 8)])
        for fam_name in samples.FAMILIES:
            here = [s for s in sampled if s["family"] == fam_name and not s.get("drums")]
            if here:
                add(f"Sampled instruments: {fam_name}",
                    [{"label": s["name"], "instrument": samples.instrument(s)} for s in here])
        if any(p["name"] == SURGE and not p.get("windows") for p in plugins) or not plugins:
            patches = surge_library(surge_patches, user_folder)
            for category in surge_categories(patches):
                add(f"{SURGE}: {category}",
                    [{"label": p["name"] + (f", by {p['author']}" if p["author"] else ""),
                      "instrument": {"kind": "surge", "patch": p["patch"], "name": p["name"]}}
                     for p in patches if p["category"] == category])
    from . import instrumentpacks
    for p in other_instruments(plugins, fam):
        label = instrumentpacks.plain_name(p)       # "TAL-NoiseMaker" for "Noize Mak3r"
        add(label,
            [{"label": f"{label}, as it comes",
              "instrument": {"kind": "plugin", "plugin": p["key"], "plugin_name": p["name"],
                             "name": p["name"] if p.get("windows") else label}}]
            + preset_sounds(p, label, preset_folders)
            + instrumentpacks.helm_sounds(p, label),        # Helm's own sounds (instrumentpacks.py)
            plugin=p)
    if fam != "audio":
        add(GET_SAMPLES, get_lines(sampled, getting))
        out[-1]["action"] = "samples"
    return [k for k in out if k["sounds"]]


GET_SAMPLES = "Get sampled instruments"
# Geonkick's kicks, each on its own (kits.py): on drum tracks.
GEONKICK_KICKS = "Synthesized kicks, made by Geonkick (play only the kick drum)"


def get_lines(sampled, getting=None):
    """The collections of sampled instruments that are not here, one line
    each, with what it is and how big; Enter gets it (or stops it).
    getting: the collection being got, or {collection: percent, None
    before its download has begun, or "waiting" for its turn}
    (ui_samples.getting). With two or more not here, a last line gets
    them all ("Get everything")."""
    if isinstance(getting, str):
        getting = {getting: None}
    getting = getting or {}
    here = {s["collection"] for s in sampled if s.get("collection")}
    lines = []
    left = []
    for c in samples.instrument_collections():      # (played grooves are got in Grooves)
        if c["id"] in here:
            continue
        pct = getting.get(c["id"], "no")
        if pct == "waiting":
            label = f"{c['name']}: waiting its turn to be got. Enter to take it off the list."
        elif pct is None:
            label = f"{c['name']}: being got now. Enter to stop."
        elif pct != "no":
            label = f"{c['name']}: being got now, {pct} percent. Enter to stop."
        else:
            left.append(c)
            label = (f"{c['name']}: {c['about']}. A {samples.size_words(samples.download_bytes(c))} download; "
                     f"about {samples.size_words(samples.kept_bytes(c))} stays. Enter to get it.")
        lines.append({"label": label, "instrument": None, "action": "samples", "collection": c["id"]})
    if len(left) >= 2:
        size = samples.size_words(sum(samples.download_bytes(c) for c in left))
        lines.append({"label": f"Get everything: the {len(left)} collections above that are not here yet, "
                               f"{size} to download in all. Enter says how much room they need, then gets them all.",
                      "instrument": None, "action": "samples", "collection": "*"})
    return lines


def with_programs(kind, programs):
    """Adds a plugin's own programs to its kind (once the engine has said
    what they are)."""
    p = kind["plugin"]
    first = kind["sounds"][:1]
    presets = [s for s in kind["sounds"] if s["instrument"] and (s["instrument"].get("preset")
                                                                 or s["instrument"].get("helm"))]
    # (Names end up in sentences: "Brassy is now Say Again.")
    more = []
    from . import instrumentpacks
    hidden = instrumentpacks.HIDDEN_PROGRAMS.get(p["name"], set())
    for pr in programs:
        if str(pr["name"]).strip() in hidden:
            continue
        plain = instrumentpacks.plain_program(p["name"], pr["name"])
        name, group = plain or program_name(pr["name"])
        inst = {"kind": "plugin", "plugin": p["key"], "name": name.rstrip("."), "plugin_name": p["name"],
                "program": int(pr["n"]), "program_name": str(pr["name"]).strip()}
        if group:
            inst["group"] = group
        more.append({"label": name + (f", {group}" if group else ""), "kind_label": kind["label"],
                     "instrument": inst})
    if any(instrumentpacks.plain_program(p["name"], pr["name"]) for pr in programs[:1]):
        more = instrumentpacks.order_by_kind(more)      # basses together, then leads, pads...
    kind["sounds"] = first + more + presets
    kind["loaded"] = True
    return kind


_BANKED = re.compile(r"^(?P<bank>[^:]{1,60}):\s*(?:(?P<number>\d{1,4})\s*-\s*)?(?P<name>.*?)(?:\.xiz)?$")


def program_name(text):
    """A plugin's name for one of its programs, as it is said: (name,
    group). ZynAddSubFX names its programs from its banks' files,
    'Arpeggios: 0006-Aporggio6.xiz': that is ('Aporggio6', 'Arpeggios')."""
    text = str(text).strip()
    m = _BANKED.match(text)
    if not m:
        return text, ""
    bank = m.group("bank").replace("_", " ").strip()
    name = m.group("name").replace("_", " ").strip()
    if not name:
        # (One has no name in its file: 'the_mysterious_bank: 0032-.xiz'.)
        if not m.group("number"):
            return text, ""
        name = f"Sound {int(m.group('number'))}"
    return name, bank


def kind_label(kind):
    n = len(kind["sounds"])
    if kind.get("action"):
        return kind["label"]
    if kind.get("plugin") and not kind.get("loaded"):
        return kind["label"]
    return f"{kind['label']}, {n:,}"


def search(all_kinds, words):
    """Sounds whose name or kind has every word, from all kinds."""
    wanted = [w for w in words.lower().split() if w]
    if not wanted:
        return []
    found = []
    for kind in all_kinds:
        for s in kind["sounds"]:
            text = (s["label"] + " " + kind["label"]).lower()
            if all(w in text for w in wanted):
                found.append(s)
    return found


def same_instrument(a, b):
    """Whether two instruments are the same sound (not looking at gain,
    state or names)."""
    def core(i):
        if not i:
            return None
        return {k: i.get(k) for k in ("kind", "sound", "patch", "plugin", "program", "midi_program", "midi_bank",
                                      "sfz", "preset", "drumgizmo", "geonkick", "helm")}
    return core(a) == core(b)


# ----- how loud -----

def phrase(track_sound):
    """A few notes to hear and measure a sound with, where the track's own
    notes sit: (notes, beats)."""
    if family(track_sound) == "drums":
        loop = loops.BY_ID["drums-basic"]
        notes = loops.realise(loop, 0, "major")
        return notes + [dict(n, beat=n["beat"] + 4) for n in notes], 8
    octave = loops.SOUNDS.get(track_sound, {}).get("octave", 4)
    base = 12 * (octave + 1)
    notes = [{"pitch": base + p, "beat": 0, "length": 1.9, "velocity": 92} for p in (0, 4, 7)]
    for i, p in enumerate((0, 4, 7, 12, 7, 4)):
        notes.append({"pitch": base + p, "beat": 2 + i * 0.5, "length": 0.45, "velocity": 96})
    notes += [{"pitch": base + p, "beat": 5, "length": 2.9, "velocity": 88} for p in (0, 7)]
    return notes, 8


def balance(target_rms_db, rms_db, peak_db):
    """The gain that makes a sound as loud as the one it takes the place
    of, without its loudest moment going over full level."""
    if rms_db <= -90:
        return 0.0
    gain = min(target_rms_db - rms_db, 0.0 - peak_db)
    return round(max(GAIN_LIMITS[0], min(GAIN_LIMITS[1], gain)), 1)


def measure_key(sound, track_sound):
    """What a measurement is kept under: the sound, and the notes it was
    measured with."""
    core = {k: v for k, v in sound.items() if k != "state"}
    if sound.get("plugin") in (kits.DRUMGIZMO, kits.GEONKICK, "LV2:http://tytel.org/helm") and sound.get("state"):
        # Their kit is in their state, made anew from the kit (kits.py), so
        # one kit's state is always the same: without it every kit would
        # share one measurement.
        core["kit"] = hashlib.sha1(sound["state"].encode("utf-8")).hexdigest()
    if sound.get("kind") == "sampler":
        core = {"kind": "sampler", "samples": len(sound.get("samples", []))}
    return json.dumps([core, family(track_sound), loops.SOUNDS.get(track_sound, {}).get("octave", 4)], sort_keys=True)


class Loudness:
    """Measurements already made, kept between runs (a sound is measured
    once: it takes a moment and stops what is playing)."""

    def __init__(self, path=None):
        self.path = path
        self.known = {}
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("version") == 1:
                    self.known = dict(data.get("sounds", {}))
            except (OSError, ValueError):
                pass

    def get(self, key):
        got = self.known.get(key)
        return tuple(got) if isinstance(got, list) and len(got) == 2 else None

    def put(self, key, rms_db, peak_db):
        self.known[key] = [round(rms_db, 2), round(peak_db, 2)]
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "sounds": self.known}, f)
            os.replace(tmp, self.path)
        except OSError:
            pass


# ----- changing a song -----

def unique_name(song, name, track):
    names = {t["name"] for t in song.tracks if t is not track}
    if name not in names:
        return name
    n = 2
    while f"{name} {n}" in names:
        n += 1
    return f"{name} {n}"


def set_instrument(song, track_index, instrument):
    """Gives a track another sound (None: its own again). The track takes
    the sound's name."""
    if not 0 <= track_index < len(song.tracks):
        return "There is no track here."
    track = song.tracks[track_index]
    fam = family(track["sound"])
    if fam == "audio":
        return f"{track['name']} plays recorded loops, which have their own sound."
    old = track["name"]
    new = unique_name(song, instrument_name(instrument, track["sound"]), track)
    song.change(f"sound of {old} to {new}")
    track["instrument"] = dict(instrument) if instrument else None
    track["name"] = new
    if old == new:
        return f"{new} has its sound."
    return f"{old} is now {new}."


def keep_state(song, where, state):
    """After a visit to a plugin's settings: its whole state is kept with
    the song, as one thing to undo. where: ("track", index) for a track's
    instrument, ("effect", index or None, uid) for an effect."""
    if where[0] == "track":
        track = song.tracks[where[1]]
        inst = dict(track.get("instrument") or {"kind": "sona", "sound": track["sound"],
                                                "name": instrument_name(None, track["sound"])})
        if inst.get("state") == state:
            return None
        song.change(f"settings of {track['name']}")
        inst["state"] = state
        track["instrument"] = inst
        return f"The settings of {track['name']} are kept with the song."
    effects = effects_of(song, where[1])
    for e in effects:
        if e["uid"] == where[2]:
            if e.get("state") == state:
                return None
            song.change(f"settings of {e['name']} on {owner_words(song, where[1])}")
            e["state"] = state
            return f"The settings of {e['name']} are kept with the song."
    return None


def effects_of(song, track_index):
    """The list of effects of a track, or of the whole song (None)."""
    if track_index is None:
        return song.effects
    return song.tracks[track_index].setdefault("effects", [])


def owner_words(song, track_index):
    return "the whole song" if track_index is None else song.tracks[track_index]["name"]


def effect_words(effect):
    if effect.get("crashed"):
        return effect["name"] + ", switched off after it crashed"
    return effect["name"] + ("" if effect.get("on", True) else ", switched off")


def short_name(name):
    """'Reverb (the sound of a room)' is 'Reverb' once it is there."""
    return name.split(" (")[0]


def add_effect(song, track_index, effect):
    """effect: {"kind": "builtin", "type": ...} or {"kind": "plugin",
    "plugin": KEY}, with "name". It goes last. Returns (uid, words)."""
    effects_of(song, track_index)       # so a track has its list before the song is kept for undo
    name = short_name(effect["name"])
    song.change(f"add {name} to {owner_words(song, track_index)}")
    uid = f"e{song.next_effect}"
    song.next_effect += 1
    new = {"uid": uid, "kind": effect["kind"], "name": name, "on": True}
    if effect["kind"] == "plugin":
        new["plugin"] = effect["plugin"]
    else:
        new["type"] = effect["type"]
    if effect.get("settings"):
        new["settings"] = dict(effect["settings"])      # a channel strip's (STRIPS)
    effects_of(song, track_index).append(new)
    n = len(effects_of(song, track_index))
    return uid, f"{name} added to {owner_words(song, track_index)}, effect {n} of {n}."


def add_strip(song, track_index, key):
    """A channel strip (STRIPS): its effects added after the others, one
    thing to undo. Returns (the first one's uid, words)."""
    found = next((s for s in STRIPS if s[0] == key), None)
    if found is None:
        return None, "There is no such channel strip."
    _key, name, parts = found
    effects_of(song, track_index)
    short = short_name(name)
    song.change(f"add {short} to {owner_words(song, track_index)}")
    first = None
    for etype, ename, settings in parts:
        uid = f"e{song.next_effect}"
        song.next_effect += 1
        effects_of(song, track_index).append({"uid": uid, "kind": "builtin", "type": etype, "name": ename, "on": True,
                                              "settings": dict(settings)})
        first = first or uid
    names = ", ".join(p[1] for p in parts)
    return first, f"{short} added to {owner_words(song, track_index)}: {names}, each with its settings for it."


def _find(effects, uid):
    for i, e in enumerate(effects):
        if e["uid"] == uid:
            return i
    return -1


def remove_effect(song, track_index, uid):
    i = _find(effects_of(song, track_index), uid)
    if i < 0:
        return "There is no effect here."
    name = effects_of(song, track_index)[i]["name"]
    song.change(f"remove {name} from {owner_words(song, track_index)}")
    del effects_of(song, track_index)[i]
    return f"{name} removed from {owner_words(song, track_index)}."


def toggle_effect(song, track_index, uid):
    i = _find(effects_of(song, track_index), uid)
    if i < 0:
        return "There is no effect here."
    e = effects_of(song, track_index)[i]
    on = not e.get("on", True)
    song.change(f"switch {'on' if on else 'off'} {e['name']} on {owner_words(song, track_index)}")
    effects_of(song, track_index)[i]["on"] = on
    if effects_of(song, track_index)[i].pop("crashed", None) and on:
        return f"{e['name']} switched on again."       # it had crashed (guard.py)
    return f"{e['name']} switched {'on' if on else 'off'}."


def move_effect(song, track_index, uid, step):
    """Earlier (step -1) or later (1) in the row: effects work one after
    another, on what the one before made of the sound."""
    effects = effects_of(song, track_index)
    i = _find(effects, uid)
    if i < 0:
        return "There is no effect here."
    j = i + (1 if step > 0 else -1)
    name = effects[i]["name"]
    if not 0 <= j < len(effects):
        return f"{name} is already the {'last' if step > 0 else 'first'}."
    song.change(f"move {name} {'later' if step > 0 else 'earlier'} on {owner_words(song, track_index)}")
    effects = effects_of(song, track_index)
    effects[i], effects[j] = effects[j], effects[i]
    return f"{name} moved {'later' if step > 0 else 'earlier'}: effect {j + 1} of {len(effects)}."


# ----- song files -----

INSTRUMENT_KINDS = ("sona", "surge", "plugin")


def read_instrument(data):
    """An instrument from a song file, or None if it is not one."""
    if not isinstance(data, dict) or data.get("kind") not in INSTRUMENT_KINDS:
        return None
    inst = {"kind": data["kind"], "name": str(data.get("name") or "Sound")}
    if data["kind"] == "sona":
        if data.get("sound") not in loops.SOUNDS:
            return None
        inst["sound"] = data["sound"]
    elif data["kind"] == "surge":
        if not isinstance(data.get("patch"), str) or not data["patch"]:
            return None
        inst["patch"] = data["patch"]
    else:
        if not isinstance(data.get("plugin"), str) or not data["plugin"]:
            return None
        inst["plugin"] = data["plugin"]
        if isinstance(data.get("plugin_name"), str):
            inst["plugin_name"] = data["plugin_name"]
        for key in ("program", "midi_program", "midi_bank"):
            if isinstance(data.get(key), int) and not isinstance(data.get(key), bool):
                inst[key] = data[key]
        # A sampled instrument (samples.py), a recorded or synthesized drum
        # kit (kits.py), a .vstpreset; the group a program is in (for its
        # demo, demos.py).
        for key in ("sfz", "pack", "preset", "drumgizmo", "midimap", "geonkick", "helm", "group", "program_name"):
            if isinstance(data.get(key), str) and data[key]:
                inst[key] = data[key]
    if isinstance(data.get("gain_db"), (int, float)) and not isinstance(data.get("gain_db"), bool):
        inst["gain_db"] = max(GAIN_LIMITS[0], min(GAIN_LIMITS[1], float(data["gain_db"])))
    if isinstance(data.get("state"), str) and data["state"]:
        inst["state"] = data["state"]
    if data.get("crashed") is True:
        inst["crashed"] = True      # set aside after it crashed (guard.py)
    return inst


def read_effects(data, song):
    """Effects from a song file; each gets a number of its own."""
    out = []
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict) or e.get("kind") not in ("builtin", "plugin"):
            continue
        new = {"uid": f"e{song.next_effect}", "kind": e["kind"], "on": bool(e.get("on", True))}
        if e["kind"] == "builtin":
            if e.get("type") not in BUILTIN_NAMES:
                continue
            new["type"] = e["type"]
            new["name"] = str(e.get("name") or short_name(BUILTIN_NAMES[e["type"]]))
        else:
            if not isinstance(e.get("plugin"), str) or not e["plugin"]:
                continue
            new["plugin"] = e["plugin"]
            new["name"] = str(e.get("name") or "Effect")
        if isinstance(e.get("state"), str) and e["state"]:
            new["state"] = e["state"]
        if isinstance(e.get("settings"), dict):
            new["settings"] = {str(k): float(v) for k, v in e["settings"].items()
                               if isinstance(v, (int, float)) and not isinstance(v, bool)}
        if e.get("crashed") is True:
            new["crashed"], new["on"] = True, False     # switched off after it crashed (guard.py)
        song.next_effect += 1
        out.append(new)
    return out


def write_effects(effects):
    return [{k: v for k, v in e.items() if k != "uid"} for e in effects or []]


def drum_kit_sound(drums_dir):
    return drums.sound(drums_dir)
