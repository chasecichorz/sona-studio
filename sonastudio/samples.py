"""Sampled instruments: real recorded instruments, played by sfizz.

An SFZ instrument is a text file (NAME.sfz) that says which recording to
play for which key and how hard it is struck; the recordings are sound
files beside it. sfizz (an SFZ player, a plugin that comes with Sona
Studio) plays them. Sona keeps no copy of the recordings: "Get sampled
instruments" in the Sounds window downloads a collection once, on the
person's own computer, from the people who made it, checks every file
against the check written here, and unpacks it:

    samples_dir()/COLLECTION/PACK/...        the instrument files, as they come
    samples_dir()/COLLECTION/index.json      the instruments in it: name,
                                             family, file, licence

The collections (COLLECTIONS) are only ones whose licence lets anyone use
them in music that may be shared or sold: CC0 (given to everyone), or
CC BY (credit the maker when the music is shared; the credits file written
on export does that). Each pack names its licence and where it was
checked.

A track given a sampled instrument keeps it in the song like any other
plugin's sound (sounds.py):

    {"kind": "plugin", "plugin": "sfizz", "plugin_name": "sfizz",
     "name": "Salamander grand piano", "sfz": "pianos/salamander/...sfz",
     "pack": "salamander"}

"sfz" is the file under samples_dir(), so a song opened on another
computer finds the instrument where that computer keeps it. When it is not
there, the track plays its own sound and the window says which are
missing.

No window here, so the tests try everything. The window runs Job on a
thread and shows what it says (ui_samples.py).
"""

import json
import os
import re
import shutil
import subprocess
import tarfile
import threading
import time
import urllib.parse
import zipfile

from . import kits, library
from .library import Cancelled, LibraryError, gigabytes

FORMAT = "sona-studio-samples"
VERSION = 1
SFIZZ = "sfizz"
MARGIN_BYTES = 200_000_000

FAMILIES = ["Pianos", "Keys and organs", "Guitars", "Basses", "Strings", "Brass", "Woodwinds",
            "Tuned percussion", "Drums and percussion", "World instruments", "Synthesizers"]

LICENSE_URLS = {
    "CC0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC BY 3.0": "https://creativecommons.org/licenses/by/3.0/",
    "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/",
}

FREEPATS = "FreePats (freepats.zenvoid.org)"


def _gh(repo, tag, name):
    return f"https://github.com/freepats/{repo}/releases/download/{tag}/{urllib.parse.quote(name)}"


_vcsl = "https://raw.githubusercontent.com/sgossner/VCSL/b6e6ac82d22248edee98a0bde185eb9ef6d439ad"


def _sfzi(repo, commit):
    """A repository of the SFZ Instruments project, at a commit."""
    return f"https://raw.githubusercontent.com/sfzinstruments/{repo}/{commit}"


def _fp(path):
    return "https://freepats.zenvoid.org/" + urllib.parse.quote(path)


# The orchestra's instruments: each articulation (how it is played) is a file
# of its own. The "-KS" files, which switch between them with keys below
# the instrument, are left out: those keys would sound in a loop.
_S, _B, _W, _T, _K = "Strings", "Brass", "Woodwinds", "Tuned percussion", "Keys and organs"
_O = "World instruments"
VSCO_FILES = {
    "SViolinVib": ["Solo violin, with vibrato", _S], "SViolinVib-Quiet": ["Solo violin, quiet, with vibrato", _S],
    "SViolinPizz": ["Solo violin, plucked", _S], "SViolinSpic": ["Solo violin, short bounced bow", _S],
    "SViolinTrem": ["Solo violin, tremolo", _S],
    "ViolinEnsSusVib": ["Violin section, held", _S], "ViolinEnsSusVib-Quiet": ["Violin section, held, quiet", _S],
    "ViolinEnsPizz": ["Violin section, plucked", _S], "ViolinEnsSpic": ["Violin section, short bounced bow", _S],
    "ViolinEnsTrem": ["Violin section, tremolo", _S],
    "ViolaEnsSusVib": ["Viola section, held", _S], "ViolaEnsSusVib-Quiet": ["Viola section, held, quiet", _S],
    "ViolaEnsPizz": ["Viola section, plucked", _S], "ViolaEnsSpic": ["Viola section, short bounced bow", _S],
    "ViolaEnsTrem": ["Viola section, tremolo", _S],
    "CelloEnsSusVib": ["Cello section, held", _S], "CelloEnsSusVib-Quiet": ["Cello section, held, quiet", _S],
    "CelloEnsPizz": ["Cello section, plucked", _S], "CelloEnsSpic": ["Cello section, short bounced bow", _S],
    "CelloEnsTrem": ["Cello section, tremolo", _S],
    "ContrabassSusVB": ["Double bass, held, with vibrato", _S],
    "ContrabassSusVB-Quiet": ["Double bass, held, quiet", _S],
    "ContrabassSusNV": ["Double bass, held, no vibrato", _S], "ContrabassPizz": ["Double bass, plucked", _S],
    "ContrabassSpic": ["Double bass, short bounced bow", _S], "ContrabassTrem": ["Double bass, tremolo", _S],
    "Harp": ["Harp", _S],
    "FHornSus": ["French horn, held", _B], "FHornStac": ["French horn, short notes", _B],
    "FHornMute": ["French horn, muted", _B],
    "TrumpetSus": ["Trumpet, held", _B], "TrumpetSusVib": ["Trumpet, held, with vibrato", _B],
    "TrumpetStac": ["Trumpet, short notes", _B],
    "TrumpetHarmonMuteSus": ["Trumpet, harmon mute", _B],
    "TrumpetStraightMuteSus": ["Trumpet, straight mute", _B],
    "TromboneSus": ["Trombone, held", _B], "TromboneVib": ["Trombone, with vibrato", _B],
    "TromboneStac": ["Trombone, short notes", _B],
    "TubaSus": ["Tuba, held", _B], "TubaStac": ["Tuba, short notes", _B],
    "FluteSusVib": ["Flute, held, with vibrato", _W], "FluteSusNV": ["Flute, held, no vibrato", _W],
    "FluteExpVib": ["Flute, expressive", _W], "FluteStac": ["Flute, short notes", _W],
    "PiccoloSus": ["Piccolo, held", _W], "PiccoloStac": ["Piccolo, short notes", _W],
    "OboeSusVib": ["Oboe, held, with vibrato", _W], "OboeSusNV": ["Oboe, held, no vibrato", _W],
    "OboeStac": ["Oboe, short notes", _W],
    "ClarinetSus": ["Clarinet, held", _W], "ClarinetStac": ["Clarinet, short notes", _W],
    "BassoonSus": ["Bassoon, held", _W], "BassoonVib": ["Bassoon, with vibrato", _W],
    "BassoonStac": ["Bassoon, short notes", _W],
    "Glockenspiel": ["Glockenspiel", _T], "Marimba": ["Marimba", _T], "Xylophone": ["Orchestral xylophone", _T],
    "TubularBells": ["Orchestral tubular bells", _T], "Timpani": ["Orchestral timpani", _T],
    "TimpaniRolls": ["Orchestral timpani, rolls", _T],
    "GM-StylePerc": ["Orchestral percussion kit", "Drums and percussion"],
    "OrganLoud": ["Pipe organ, loud", _K], "OrganQuiet": ["Pipe organ, quiet", _K],
    "OrganLoudPedal": ["Pipe organ pedals, loud", _K], "OrganQuietPedal": ["Pipe organ pedals, quiet", _K],
    "UprightPiano": ["Upright piano (orchestra)", "Pianos"],
    "VSUpright1": ["Upright piano number 1 (orchestra)", "Pianos"],
}


# What can be got. Each pack: where it comes from ("url", "size" in bytes,
# "sha256"), what is inside ("files": SFZ file name without ".sfz" -> the
# instrument's name, or None to leave it out; files not named are left
# out), its family, and its licence with who made it ("by") and where the
# licence was read ("page"). "drums": its instruments are drum kits (the
# General MIDI drum keys), offered on drum tracks. "bytes": what it takes
# once unpacked (measured), for the room needed.
COLLECTIONS = [
    {
        "id": "pianos",
        "name": "Pianos",
        "about": "a concert grand, an upright, an old honky-tonk piano and two electric pianos",
        "packs": [
        {"id": "salamander", "name": "Salamander Grand Piano", "family": "Pianos",
         "url": "https://freepats.zenvoid.org/Piano/SalamanderGrandPiano/SalamanderGrandPiano-SFZ+FLAC-V3+20200602.tar.gz",
         "ext": ".tar.gz", "size": 741757374,
         "sha256": "b7760e168494cf095344e217b0af013fc449ad033abbbdf1c65211cf11dc038b", "bytes": 746912846,
         "license": "CC BY 3.0", "by": "Alexander Holm",
         "page": "https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html",
         "files": {"SalamanderGrandPiano-V3+20200602": "Salamander grand piano", "SalamanderGrandPianoRetuned-V3+20200602": "Salamander grand piano, retuned"}},
        {"id": "upright-kw", "name": "Upright Piano KW", "family": "Pianos",
         "url": "https://freepats.zenvoid.org/Piano/UprightPianoKW/UprightPianoKW-SFZ+FLAC-20220221.7z",
         "ext": ".7z", "size": 33294287,
         "sha256": "3a66da3b25a2fd9499d90bcf09f1aee4431825796e249361b48af59b1201e703", "bytes": 33859795,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html",
         "files": {"UprightPianoKW-20220221": "Upright piano"}},
        {"id": "old-piano-fb", "name": "Old Piano FB", "family": "Pianos",
         "url": "https://github.com/freepats/old-piano-FB/releases/download/2020-04-01/PianoFB-SFZ+FLAC-20200401.7z",
         "ext": ".7z", "size": 35745634,
         "sha256": "da35c93967c421b17f7219c12a37830ffd2b19f54f8a0a71203fc6161b079b45", "bytes": 36599911,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Piano/honky-tonk-piano.html",
         "files": {"PianoFB 20200401": "Old piano, honky-tonk"}},
        {"id": "fm-piano-1", "name": "FM Synthesized Piano 1", "family": "Keys and organs",
         "url": "https://github.com/freepats/fm-piano1/releases/download/2019-09-16/FM-Piano1-SFZ+FLAC-20190916.7z",
         "ext": ".7z", "size": 24932509,
         "sha256": "fa308cead617211b29f500db2f962f34e18c9cd55a94ae9176e1d63babeab083", "bytes": 25322320,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricPiano/synthesized-piano.html",
         "files": {"FM-Piano1 20190916": "Electric piano 1"}},
        {"id": "fm-piano-2", "name": "FM Synthesized Piano 2", "family": "Keys and organs",
         "url": "https://github.com/freepats/fm-piano2/releases/download/2016-11-12/FM-Piano2-SFZ+FLAC-20161112.7z",
         "ext": ".7z", "size": 9080973,
         "sha256": "4e11a442fa9b6b5322e5dfa4eb24abdfc8713bb9a7ec33c99baab1f92967aaaa", "bytes": 9222062,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricPiano/synthesized-piano.html",
         "files": {"FM-Piano2 20161112": "Electric piano 2"}},
        ],
    },
    {
        "id": "band",
        "name": "Guitars, basses, organs and drums",
        "about": "acoustic and electric guitars, basses, four organs, an accordion, a saxophone, "
                 "a clarinet and a real drum kit",
        "packs": [
        {"id": "classical-guitar", "name": "Spanish Classical Guitar", "family": "Guitars",
         "url": "https://freepats.zenvoid.org/Guitar/SpanishClassicalGuitar/SpanishClassicalGuitar-SFZ+FLAC-20190618.7z",
         "ext": ".7z", "size": 4713892,
         "sha256": "903916921a21662d2237ade7f0e98e55de93cb7b86da219e4e10f4ad385b8f5e", "bytes": 5298024,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Guitar/acoustic-guitar.html",
         "files": {"SpanishClassicalGuitar-20190618": "Spanish classical guitar"}},
        {"id": "guitar-clean", "name": "FSBS Electric Guitar Clean", "family": "Guitars",
         "url": "https://github.com/freepats/electric-guitar-FSBS-clean/releases/download/2026-08-07/EGuitarFSBS-clean-SFZ+FLAC-20260807.7z",
         "ext": ".7z", "size": 123736791,
         "sha256": "a929a3cbfc8289e325be56dab49f5fd560bbc3995c40b69f8f05caee380e8be3", "bytes": 129448054,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricGuitar/clean-electric-guitar.html",
         "files": {"EGuitarFSBS-clean bridge 20260807": "Electric guitar, clean"}},
        {"id": "guitar-jazz", "name": "FSBS Electric Guitar Jazz", "family": "Guitars",
         "url": "https://github.com/freepats/electric-guitar-FSBS-jazz/releases/download/2026-08-07/EGuitarFSBS-jazz-SFZ+FLAC-20260807.7z",
         "ext": ".7z", "size": 65919794,
         "sha256": "c584f2e176575ba78c2ae8f45e04309badd0c912e654582880dba3146715c688", "bytes": 67702197,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricGuitar/clean-electric-guitar.html",
         "files": {"EGuitarFSBS-jazz bridge 20260807": "Electric guitar, jazz"}},
        {"id": "guitar-distorted", "name": "FSBS Electric Guitar Distorted 2", "family": "Guitars",
         "url": "https://github.com/freepats/electric-guitar-FSBS-dist2/releases/download/2022-09-11/EGuitarFSBS-dist2-SFZ+FLAC-20220911.7z",
         "ext": ".7z", "size": 135646700,
         "sha256": "fee513712e10b31c78e45c7263c2860882c8e462d1733a7876a0d97d14303f4c", "bytes": 137025486,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricGuitar/distorted-electric-guitar.html",
         "files": {"EGuitarFSBS-dist2 bridge 20220911": "Electric guitar, distorted"}},
        {"id": "ukulele", "name": "Ukulele", "family": "Guitars",
         "url": "https://github.com/freepats/ukulele1/releases/download/2026-08-11/Ukulele-SFZ+FLAC-20260811.7z",
         "ext": ".7z", "size": 2402413,
         "sha256": "d71b66382687175dca8aad53cad3290f6b418d48b6a2c0722af58b372f054bf4", "bytes": 2525769,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/GuitarFamily/ukulele.html",
         "files": {"Ukulele 20260811": "Ukulele"}},
        {"id": "bass-picked", "name": "Bass Guitar YR, picked", "family": "Basses",
         "url": "https://github.com/freepats/electric-bass-YR/releases/download/2019-09-30/PickedBassYR-SFZ+FLAC-20190930.7z",
         "ext": ".7z", "size": 2819607,
         "sha256": "aa7650fc206a7ed83ecafa36a24572e1f4ea041938182b981bf111b99e1b8e85", "bytes": 2930277,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricGuitar/clean-electric-bass.html",
         "files": {"PickedBassYR 20190930": "Electric bass, picked"}},
        {"id": "bass-finger", "name": "Bass Guitar YR, fingers", "family": "Basses",
         "url": "https://github.com/freepats/electric-bass-YR/releases/download/2019-09-30/FingerBassYR-SFZ+FLAC-20190930.7z",
         "ext": ".7z", "size": 3252347,
         "sha256": "36f87ec9eb086ef25050312522aacf71213c582f46989e0c5a12681304596587", "bytes": 3354603,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ElectricGuitar/clean-electric-bass.html",
         "files": {"FingerBassYR 20190930": "Electric bass, played with the fingers"}},
        {"id": "organ-drawbar", "name": "Drawbar Organ Emulation", "family": "Keys and organs",
         "url": "https://freepats.zenvoid.org/Organ/DrawbarOrganEmulation/DrawbarOrganEmulation-SFZ-20190712.tar.xz",
         "ext": ".tar.xz", "size": 6042972,
         "sha256": "e2da18b0a4d13be7020037e18e4a719387433357e7603d0773990e794dcf5d0f", "bytes": 6505808,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Organ/electric-organ.html",
         "files": {"DrawbarOrganEmulation-20190712": "Drawbar organ"}},
        {"id": "organ-percussive", "name": "Percussive Organ Emulation", "family": "Keys and organs",
         "url": "https://freepats.zenvoid.org/Organ/PercussiveOrganEmulation/PercussiveOrganEmulation-SFZ-20190715.tar.xz",
         "ext": ".tar.xz", "size": 12423412,
         "sha256": "c4841f2e7f352692cf14a85a96bd1f40a9ea7a9e2a9ce3512606885d000978c8", "bytes": 14548534,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Organ/electric-organ.html",
         "files": {"PercussiveOrganEmulation-20190715": "Percussive organ"}},
        {"id": "organ-rock", "name": "Rock Organ Emulation", "family": "Keys and organs",
         "url": "https://freepats.zenvoid.org/Organ/RockOrganEmulation/RockOrganEmulation-SFZ-20190715.tar.xz",
         "ext": ".tar.xz", "size": 12576272,
         "sha256": "07321d9498dc31982c44ea9483919df3f426e3d392a15bb2947b0e3fe247f718", "bytes": 13627800,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Organ/electric-organ.html",
         "files": {"RockOrganEmulation-20190715": "Rock organ"}},
        {"id": "organ-church", "name": "Church Organ Emulation", "family": "Keys and organs",
         "url": "https://freepats.zenvoid.org/Organ/ChurchOrganEmulation/ChurchOrganEmulation-SFZ-20190924.tar.xz",
         "ext": ".tar.xz", "size": 13033856,
         "sha256": "1f0b70a2c2af14cdf051ef2d256b3bb652e7d64c0fdc8bed06642ad2af916db9", "bytes": 14454042,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Organ/pipe-organ.html",
         "files": {"ChurchOrganEmulation-20190924": "Church organ"}},
        {"id": "accordion", "name": "Button Accordion HN", "family": "Keys and organs",
         "url": "https://github.com/freepats/button-accordion-HN/releases/download/2024-03-29/ButtonAccordionHN-SFZ+FLAC-20240329.7z",
         "ext": ".7z", "size": 5018321,
         "sha256": "e5326a8830f0358faa195609fd21d0c1dbab899e39bd7f44b1590ebf2ce5035e", "bytes": 5329931,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Organ/accordion.html",
         "files": {"PRESET Button Accordion HN tuned": "Button accordion"}},
        {"id": "tenor-sax", "name": "Tenor Saxophone", "family": "Woodwinds",
         "url": "https://freepats.zenvoid.org/Reed/TenorSaxophone/TenorSaxophone-SFZ+FLAC-20200717.tar.gz",
         "ext": ".tar.gz", "size": 32204648,
         "sha256": "ce3bac2d54ac964fc4b4d54cd20cc62135c9ccbedcf5954cd7e1046ad2a31066", "bytes": 32570297,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Reed/saxophone.html",
         "files": {"TenorSaxophone-20200717": "Tenor saxophone"}},
        {"id": "clarinet", "name": "Clarinet", "family": "Woodwinds",
         "url": "https://freepats.zenvoid.org/Reed/Clarinet1/Clarinet-SFZ-20190818.tar.xz", "ext": ".tar.xz",
         "size": 6963336, "sha256": "481fd688f003fc4930e49123199fd88e7430376cb80f3ecfa685d7f610d20a98",
         "bytes": 7394376, "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Reed/clarinet.html", "files": {"Clarinet-20190818": "Clarinet"}},
        {"id": "muldjordkit", "name": "MuldjordKit", "family": "Drums and percussion",
         "url": "https://github.com/freepats/muldjordkit/releases/download/2020-10-18/MuldjordKit-SFZ+FLAC-20201018.7z",
         "ext": ".7z", "size": 165026479,
         "sha256": "89261006296a9a4d93dfda2c1c5a3925215e24329f408c2c8bc1bcf6ea123c8f", "bytes": 168101834,
         "license": "CC BY 4.0", "by": "Lars Muldjord (FreePats version by Roberto)",
         "page": "https://freepats.zenvoid.org/Percussion/acoustic-drum-kit.html",
         "files": {"MuldjordKit 20201018": "MuldjordKit, a real drum kit"}, "drums": True,
         "gm": {48: 36, 49: 35, 50: 38, 51: 40, 52: 42, 53: 46, 54: 51, 55: 53, 56: 59, 57: 100, 58: 49, 59: 57, 60: 52, 61: 50, 62: 48, 63: 45, 64: 41, 65: 101, 66: 102}},
        ],
    },
    {
        "id": "more",
        "name": "Percussion, world instruments and synthesizers",
        "about": "bells, xylophone, timpani, hang, kalimba, bagpipe, recorder, ocarina, world percussion "
                 "and nineteen synthesizer sounds",
        "packs": [
        {"id": "glass", "name": "Glasses of Water", "family": "Tuned percussion",
         "url": "https://freepats.zenvoid.org/ChromaticPercussion/Glass/Glass-SFZ+FLAC-20191227.7z", "ext": ".7z",
         "size": 11024052, "sha256": "09e79458e42a435df93a554c90f61082270bb3baf5df7051f4dcaf09aaac9b9a",
         "bytes": 12501934, "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ChromaticPercussion/glass.html",
         "files": {"Glass-20191227": "Glasses of water"}},
        {"id": "hang", "name": "Hang in D minor", "family": "Tuned percussion",
         "url": "https://github.com/freepats/hang-D-minor/releases/download/2022-03-30/Hang-D-minor-SFZ+FLAC-20220330.7z",
         "ext": ".7z", "size": 13478020,
         "sha256": "dea56a898c88b838e37f92967fe0edfe41b1bd2aa16ed9a240e3f44efb525a5c", "bytes": 13927470,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ChromaticPercussion/hang.html",
         "files": {"Hang-D-minor 20220330": "Hang, in D minor"}},
        {"id": "tubular-bells", "name": "Tubular Bells", "family": "Tuned percussion",
         "url": "https://github.com/freepats/tubular-bells1/releases/download/2024-11-30/TubularBells-SFZ+FLAC-20241130.7z",
         "ext": ".7z", "size": 14042014,
         "sha256": "222d0cd92320525d4e3baafccfb37aa194ff71d8501b7fb878d6910abb8a25ec", "bytes": 14201489,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ChromaticPercussion/tubular-bells.html",
         "files": {"TubularBells 20241130": "Tubular bells"}},
        {"id": "xylophone", "name": "Xylophone", "family": "Tuned percussion",
         "url": "https://freepats.zenvoid.org/ChromaticPercussion/Xylophone1/Xylophone-MediumMallets-SFZ+FLAC-20200706.tar.gz",
         "ext": ".tar.gz", "size": 2450859,
         "sha256": "a64f674a460cf8119c177626f41ee72f762e9314e082381601e13c2eada4acc0", "bytes": 2595527,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/ChromaticPercussion/xylophone.html",
         "files": {"Xylophone-MediumMallets-20200706": "Xylophone"}},
        {"id": "timpani", "name": "Timpani", "family": "Tuned percussion",
         "url": "https://github.com/freepats/timpani/releases/download/2024-08-10/Timpani-SFZ+FLAC-20240810.7z",
         "ext": ".7z", "size": 9373264,
         "sha256": "c883b0db915232b4815418e9c6b18c5b4ed73f9f7d84de3ec25785f18b8dab85", "bytes": 9592285,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Percussion/orchestral-percussion.html",
         "files": {"Timpani 20240809": "Timpani"}},
        {"id": "world-percussion", "name": "World Percussion", "family": "Drums and percussion",
         "url": "https://github.com/freepats/world-percussion/releases/download/2020-09-05/WorldPercussion-SFZ+FLAC-20200905.7z",
         "ext": ".7z", "size": 6972087,
         "sha256": "6e103538dc729a52122911d9ed1006a7e156e62cc12f916a91fe18e5b891d2f6", "bytes": 8632588,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Percussion/world-and-rare-percussion.html",
         "files": {"WorldPercussion 20200905": "World percussion: cajón, bongos, congas, shakers"}, "drums": True,
         "gm": {48: 36, 49: 35, 50: 38, 51: 37, 52: 60, 53: 61, 54: 44, 55: 42, 56: 70, 57: 54, 58: 46, 59: 39, 60: 75, 61: 85, 62: 63, 63: 64, 64: 62, 65: 100, 66: 101, 67: 69, 68: 102, 69: 41, 70: 45, 71: 48}},
        {"id": "synth-percussion", "name": "FreePats Synthesizer Percussion", "family": "Drums and percussion",
         "url": "https://freepats.zenvoid.org/Percussion/SynthesizerPercussion/SynthesizerPercussion-SFZ-20220718.7z",
         "ext": ".7z", "size": 1853650,
         "sha256": "dbb2e5bb8268022fffa6dcc3d11a93368316038bf3ae81a965c58e9d490ed23b", "bytes": 2456849,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Percussion/electric-percussion.html",
         "files": {"SynthesizerPercussion-20220718": "Synthesizer drum kit"}, "drums": True,
         "gm": {48: 36, 49: 35, 50: 38, 51: 40, 52: 42, 53: 44, 54: 46, 55: 49, 56: 57, 57: 41, 58: 43, 59: 45, 60: 47, 61: 48, 62: 50, 63: 39, 64: 70, 65: 82, 66: 75}},
        {"id": "bagpipe", "name": "Bagpipe", "family": "World instruments",
         "url": "https://github.com/freepats/bagpipe/releases/download/2026-08-06/Bagpipe-SFZ+FLAC-20260806.7z",
         "ext": ".7z", "size": 16201625,
         "sha256": "0cd9771ba6f2d48603b9163d94b0bcb4ca718950e6eab76cd9142e6f9a14e378", "bytes": 16422159,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Ethnic/bagpipe.html", "files": {"Bagpipe 20260806": "Bagpipe"}},
        {"id": "jaw-harp", "name": "Jaw Harp", "family": "World instruments",
         "url": "https://freepats.zenvoid.org/Ethnic/JawHarp/JawHarp-SFZ-20200606.tar.bz2", "ext": ".tar.bz2",
         "size": 1913467, "sha256": "8f635c9bf279774cd34dd5a336b63a6e652015f3514253f7be53467d67e5b90c",
         "bytes": 3524406, "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Ethnic/jaw-harp.html", "files": {"JawHarp-20200606": "Jaw harp"}},
        {"id": "kalimba", "name": "Kalimba", "family": "World instruments",
         "url": "https://freepats.zenvoid.org/Ethnic/Kalimba/Kalimba-SFZ-20190723.tar.xz", "ext": ".tar.xz",
         "size": 10772472, "sha256": "e26a7346c37849f571d28cb97ece8e1e32b8bcddf93866294d1d41fa55014782",
         "bytes": 14802693, "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Ethnic/kalimba.html", "files": {"Kalimba-20190723": "Kalimba"}},
        {"id": "recorder", "name": "Wooden Recorder", "family": "Woodwinds",
         "url": "https://freepats.zenvoid.org/Wind/Recorder1/Recorder-SFZ+FLAC-20201205.7z", "ext": ".7z",
         "size": 9323066, "sha256": "871910afe843f90b604acb6acca99697afd0113d4cb0871a93c7660cebab30f1",
         "bytes": 9612706, "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Wind/recorder.html",
         "files": {"Recorder-20201205": "Wooden recorder", "RecorderN1-20201205": "Wooden recorder, soft breath", "RecorderN2-20201205": "Wooden recorder, more breath"}},
        {"id": "ocarina", "name": "Ocarina", "family": "Woodwinds",
         "url": "https://github.com/freepats/ocarina1/releases/download/2024-10-02/Ocarina-SFZ+FLAC-20241002.7z",
         "ext": ".7z", "size": 4363065,
         "sha256": "e70ff0904b605a39c8d620bdbb5497a988d7d7b36338d0fb796e5a242fb33521", "bytes": 4475181,
         "license": "CC0", "by": "the FreePats project", "page": "https://freepats.zenvoid.org/Wind/ocarina.html",
         "files": {"Ocarina 20241002": "Ocarina"}},
        {"id": "lately-bass", "name": "Lately Bass", "family": "Synthesizers",
         "url": "https://github.com/freepats/lately-bass/releases/download/2024-04-09/LatelyBass-SFZ+FLAC-20240409.7z",
         "ext": ".7z", "size": 1181315,
         "sha256": "3cb6d4081b39cea265011a21f05a424fc72845abfd17d7409ac16acc7122a3e0", "bytes": 1288966,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-bass.html",
         "files": {"LatelyBass 20240409": "Synth bass, Lately"}},
        {"id": "synth-bass-1", "name": "Synth Bass 1", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-bass-1/releases/download/2019-07-23/SynthBass1-SFZ+FLAC-20190723.7z",
         "ext": ".7z", "size": 748547,
         "sha256": "b3988a78286292200d7fa8d2bbe708a80bb02b28d519f8a7d0c66df7e894f07b", "bytes": 1005853,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-bass.html",
         "files": {"SynthBass1 20190723": "Synth bass 1"}},
        {"id": "synth-bass-2", "name": "Synth Bass 2", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-bass-2/releases/download/2021-04-05/SynthBass2-SFZ+FLAC-20210405.7z",
         "ext": ".7z", "size": 2682779,
         "sha256": "3a04fc728197b746d5e82a5ced27bddc57f52db5e5bb5426a07ef14771b2ee4f", "bytes": 2765274,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-bass.html",
         "files": {"SynthBass2 20210405": "Synth bass 2"}},
        {"id": "synth-brass-1", "name": "Synth Brass 1", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-brass-1/releases/download/2021-04-26/SynthBrass1-SFZ+FLAC-20210426.7z",
         "ext": ".7z", "size": 2727423,
         "sha256": "68f89ea24a67e0ce4db50549741cf723ff4fa8f8f8b41834e04b174e357124e1", "bytes": 3179650,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-brass.html",
         "files": {"SynthBrass1 20210426": "Synth brass 1"}},
        {"id": "synth-brass-2", "name": "Synth Brass 2", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-brass-2/releases/download/2024-06-10/SynthBrass2-SFZ+FLAC-20240610.7z",
         "ext": ".7z", "size": 1981856,
         "sha256": "abea7d1510f46001349ebec81b5a323ce12022d1f49604d0074597ba55d47878", "bytes": 2068456,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-brass.html",
         "files": {"SynthBrass2 20240610": "Synth brass 2"}},
        {"id": "synth-strings-1", "name": "Synth Strings 1", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-strings-1/releases/download/2020-05-28/SynthStrings1-SFZ+FLAC-20200528.7z",
         "ext": ".7z", "size": 3716857,
         "sha256": "0497a60183a86daed65c273dc1e5648f297b06714108a6aa63111f9790599418", "bytes": 3936504,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-strings.html",
         "files": {"SynthStrings1 20200528": "Synth strings 1"}},
        {"id": "synth-strings-2", "name": "Synth Strings 2", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-strings-2/releases/download/2020-05-28/SynthStrings2-SFZ+FLAC-20200528.7z",
         "ext": ".7z", "size": 5703244,
         "sha256": "ceec5966314d9ed7dbd0ba83850d5537096c8eab127422880dc8815766ded7c2", "bytes": 5854663,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-strings.html",
         "files": {"SynthStrings2 20200528": "Synth strings 2"}},
        {"id": "synth-bass-lead", "name": "Synth Bass and Lead", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-bass-lead/releases/download/2020-05-22/SynthBassLead-SFZ+FLAC-20200522.7z",
         "ext": ".7z", "size": 3996491,
         "sha256": "9fd3c113a49902d644167193f421e10fb0c4a35d20cdaa7d8d8d1aebdfd00e8d", "bytes": 4156997,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-lead.html",
         "files": {"SynthBassLead 20200522": "Synth bass and lead"}},
        {"id": "synth-fifths", "name": "Synth Fifths", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-fifths/releases/download/2020-05-19/SynthFifths-SFZ+FLAC-20200519.7z",
         "ext": ".7z", "size": 7928831,
         "sha256": "891660964a4450d32d54b1b96af8004b2a64627cb96598fd9e17d2152be53b10", "bytes": 8061294,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-lead.html",
         "files": {"SynthFifths 20200519": "Synth lead in fifths"}},
        {"id": "synth-square", "name": "Synth Lead Square", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-square/releases/download/2020-05-12/SynthSquare-SFZ+FLAC-20200512.7z",
         "ext": ".7z", "size": 7276902,
         "sha256": "0d9fba485b3f542d3730a242f213174febc791598fd62ddad144c05d5bb8aa4c", "bytes": 7436514,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-lead.html",
         "files": {"SynthSquare 20200512": "Square lead"}},
        {"id": "synth-calliope", "name": "Synth Lead Calliope", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-calliope/releases/download/2020-05-12/SynthCalliope-SFZ+FLAC-20200512.7z",
         "ext": ".7z", "size": 3673604,
         "sha256": "d2fcdee900cf0e19379180e70a1c86c670fdf406d8b4f099c601e3ace2938246", "bytes": 3812237,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-lead.html",
         "files": {"SynthCalliope 20200512": "Calliope lead"}},
        {"id": "synth-pad-choir", "name": "Synth Pad Choir", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-pad-choir/releases/download/2020-05-16/SynthPadChoir-SFZ+FLAC-20200516.7z",
         "ext": ".7z", "size": 6815491,
         "sha256": "703ef30fad4861f85b319f8d549fbeeb0af0860929165c7066410dcbb03da0a3", "bytes": 6918210,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-pad.html",
         "files": {"SynthPadChoir 20200516": "Choir pad"}},
        {"id": "sweep-pad", "name": "Sweep Pad", "family": "Synthesizers",
         "url": "https://github.com/freepats/sweep-pad/releases/download/2019-08-13/SweepPad-SFZ+FLAC-20190813.7z",
         "ext": ".7z", "size": 2990559,
         "sha256": "b0b3f334dd89d90507142da76f129a6e43369dda92c1a02f4fcdf7af13b05d49", "bytes": 3118336,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-pad.html",
         "files": {"SweepPad 20190813": "Sweep pad"}},
        {"id": "new-age", "name": "New Age", "family": "Synthesizers",
         "url": "https://github.com/freepats/new-age/releases/download/2019-07-30/NewAge-SFZ+FLAC-20190730.7z",
         "ext": ".7z", "size": 4480005,
         "sha256": "355c686eecaac4d9857a8aecf9962eee7bb6d69bd48c55608f47185da63f5d9e", "bytes": 4617009,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-pad.html",
         "files": {"NewAge 20190730": "New age pad"}},
        {"id": "synth-pad-bowed", "name": "Synth Pad Bowed", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-pad-bowed/releases/download/2019-07-19/SynthPadBowed-SFZ+FLAC-20190719.7z",
         "ext": ".7z", "size": 11906083,
         "sha256": "6e746986d3dbdcddd2f4ce711882fde1fa16de5a59902b3aec530302281b328c", "bytes": 12177067,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-pad.html",
         "files": {"SynthPadBowed 20190719": "Bowed pad"}},
        {"id": "synth-goblins", "name": "Synth Goblins", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-goblins/releases/download/2020-06-12/SynthGoblins-SFZ+FLAC-20200612.7z",
         "ext": ".7z", "size": 10995026,
         "sha256": "f55a2b1a33d5646e3b641d43cb2438239556ae15d793ebc0ca9aa0a1c19b7598", "bytes": 11146028,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-effects.html",
         "files": {"SynthGoblins 20200612": "Goblins, a synth effect"}},
        {"id": "synth-soundtrack", "name": "Synth Soundtrack", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-soundtrack/releases/download/20200521/SynthSoundtrack-SFZ+FLAC-20200521.7z",
         "ext": ".7z", "size": 10328277,
         "sha256": "5eee6843c3f83aab55d24476df087dc92c6d23ef23a4570d0af90371e07d18fe", "bytes": 10455497,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-effects.html",
         "files": {"SynthSoundtrack 20200521": "Soundtrack, a synth effect"}},
        {"id": "synth-scifi", "name": "Synth Sci-Fi", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-scifi/releases/download/2020-05-17/SynthSciFi-SFZ+FLAC-20200517.7z",
         "ext": ".7z", "size": 13906830,
         "sha256": "81e2924c21eca7802b007f58b49258b9645d9ec3d42dfc48152282063b1ab76c", "bytes": 14083292,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-effects.html",
         "files": {"SynthSciFi 20200517": "Sci-fi, a synth effect"}},
        {"id": "synth-crystal", "name": "Synth Crystal", "family": "Synthesizers",
         "url": "https://github.com/freepats/synth-crystal/releases/download/2019-08-12/SynthCrystal-SFZ+FLAC-20190812.7z",
         "ext": ".7z", "size": 2637086,
         "sha256": "f38a1025931bbe8cbc64d2ccfb6d1342790cc24fce0f5634115ec308a0f90b8b", "bytes": 2731476,
         "license": "CC0", "by": "the FreePats project",
         "page": "https://freepats.zenvoid.org/Synthesizer/synth-effects.html",
         "files": {"SynthCrystal 20190812": "Crystal, a synth effect"}},
        ],
    },
    {
        "id": "orchestra",
        "name": "Orchestra",
        "about": "the Versilian Community Sample Library (VSCO 2 Community Edition): strings, brass, "
                 "woodwinds, harp, orchestral percussion, organ and piano",
        "packs": [
        {"id": "vsco2", "name": "VSCO 2 Community Edition", "family": "Strings",
         "url": "https://raw.githubusercontent.com/sgossner/VSCO-2-CE/28092772094b2d9f1148d84cea97f4545b8c687d",
         "manifest": "vsco2-ce.txt", "size": 2235479274, "bytes": 2235479274, "license": "CC0",
         "by": "Versilian Studios (Sam Gossner, Simon Dalzell and Elan Hickler)",
         "page": "https://github.com/sgossner/VSCO-2-CE", "files": VSCO_FILES},
        ],
    },
    # The Versilian Community Sample Library (CC0, the same people as VSCO
    # 2 CE): only some of its instruments, each with its recordings, from
    # its repository at the commit of its SFZ release (v1.2.2), file by
    # file and each checked (manifests/vcsl-*.txt, made by
    # sona-studio/make-manifest.py). Left out: the "Keyswitch" files (their
    # switch keys would sound in a loop), the "Legacy" ones (older
    # recordings of the same), and the single drums.
    {
        "id": "vcsl-keys",
        "name": "Versilian keyboards",
        "about": "from the Versilian Community Sample Library: a Kawai grand piano, a Yamaha upright, five "
                 "harpsichords, a Renaissance organ and three FM pianos",
        "packs": [
        {"id": "vcsl-keys", "name": "Versilian Community Sample Library, keyboards", "family": "Pianos",
         "url": _vcsl, "manifest": "manifests/vcsl-keys.txt", "size": 1333478083, "bytes": 1333478083,
         "license": "CC0", "by": "Versilian Studios (Sam Gossner and the VCSL contributors)",
         "page": "https://github.com/sgossner/VCSL", "files": {
             "Grand Piano, Kawai": ["Grand piano, Kawai (Versilian)", "Pianos"],
             "Upright Piano, Yamaha": ["Upright piano, Yamaha (Versilian)", "Pianos"],
             "Harpsichord, English - Normal": ["Harpsichord, English", _K],
             "Harpsichord, English - Lute": ["Harpsichord, English, lute stop", _K],
             "Harpsichord, Flemish - Full": ["Harpsichord, Flemish, both sets of strings", _K],
             "Harpsichord, Flemish - 8'": ["Harpsichord, Flemish, eight foot", _K],
             "Harpsichord, French": ["Harpsichord, French", _K],
             "Harpsichord, Italian": ["Harpsichord, Italian", _K],
             "Renaissance Organ - 8'": ["Renaissance organ, eight foot", _K],
             "Renaissance Organ - Full": ["Renaissance organ, full", _K],
             "TX81Z - FM Piano": ["FM piano, Yamaha TX81Z", _K],
             "TX81Z - Piano 1": ["FM piano 2, Yamaha TX81Z", _K],
             "TX81Z - Clavisynth": ["Clavisynth, Yamaha TX81Z", _K]}},
        ],
    },
    {
        "id": "vcsl-world",
        "name": "Versilian folk and world instruments",
        "about": "from the Versilian Community Sample Library: recorders, ocarina, harmonicas, didgeridoo, "
                 "saxello, two harps, strumstick, dan tranh, psaltery, wine glasses, kalimbas, mbiras, "
                 "balafon, vibraphone, marimba and chimes",
        "packs": [
        {"id": "vcsl-world", "name": "Versilian Community Sample Library, folk and world",
         "family": "World instruments",
         "url": _vcsl, "manifest": "manifests/vcsl-world.txt", "size": 761634395, "bytes": 761634395,
         "license": "CC0", "by": "Versilian Studios (Sam Gossner and the VCSL contributors)",
         "page": "https://github.com/sgossner/VCSL", "files": {
             "Baroque Soprano Recorder - Sustain": ["Soprano recorder (Versilian)", _W],
             "Baroque Alto Recorder - Sustain": ["Alto recorder (Versilian)", _W],
             "Baroque Tenor Recorder - Sustain": ["Tenor recorder (Versilian)", _W],
             "Baroque Bass Recorder - Sustain": ["Bass recorder (Versilian)", _W],
             "Ocarina, Typical - Sus": ["Ocarina (Versilian)", _W],
             "Saxello - Vibrato": ["Saxello, a curved soprano saxophone", _W],
             "Harmonica-Hohner-Special20-C - Normal": ["Harmonica, Hohner Special 20", _O],
             "Harmonica-Hohner-Special20-C - Vib": ["Harmonica, Hohner Special 20, with vibrato", _O],
             "Harmonica-Hohner-Super64 - Normal": ["Chromatic harmonica, Hohner Super 64", _O],
             "Didgeridoo": ["Didgeridoo", _O],
             "Concert Harp": ["Concert harp (Versilian)", _S],
             "Folk Harp": ["Folk harp", _S],
             "Strumstick": ["Strumstick, a small three-string guitar", "Guitars"],
             "Dan Tranh - Normal": ["Dan tranh, Vietnamese zither", _O],
             "Psaltery, Bowed and Plucked - Pluck": ["Psaltery, plucked", _O],
             "Psaltery, Bowed and Plucked - LongBow": ["Psaltery, bowed", _O],
             "Wine Glasses - Slow": ["Wine glasses, rubbed", _T],
             "Kalimba, Kenya": ["Kalimba from Kenya", _O],
             "Kalimba, Tanzania": ["Kalimba from Tanzania", _O],
             "Mbira dzaVadzimu Nyamaropa, Zimbabwe, Low B": ["Mbira from Zimbabwe", _O],
             "Nyunga Nyunga, Mozambique, Low F": ["Nyunga nyunga, a mbira from Mozambique", _O],
             "Balafon - Soft Mallet": ["Balafon, a West African xylophone", _T],
             "Vibraphone - Soft Mallets": ["Vibraphone, soft mallets", _T],
             "Vibraphone - Bowed": ["Vibraphone, bowed", _T],
             "Marimba": ["Marimba (Versilian)", _T],
             "Hand Chimes": ["Hand chimes", _T],
             "Tubular Glockenspiel": ["Tubular glockenspiel", _T],
             "Hand Bells, Nepalese": ["Nepalese hand bells", _T]}},
        ],
    },
    # Karoryfer Samples' free libraries (CC0, each repository's LICENSE;
    # their readme: "Royalty-free for all commercial and non-commercial
    # use"), from the SFZ Instruments project's copies on GitHub, file by
    # file and each checked (manifests/karoryfer*.txt), without the
    # pictures of their sforzando window. Each comes with several
    # programs; the ones that play with velocity alone are offered.
    {
        "id": "karoryfer-band",
        "name": "Karoryfer guitars and basses",
        "about": "from Karoryfer Samples: a Squier Jazz bass (Growlybass), an Epiphone electric guitar "
                 "(Emilyguitar), and a Gretsch and a Hofner hollow-body guitar (Black and Green Guitars)",
        "packs": [
        {"id": "growlybass", "name": "Karoryfer Growlybass", "family": "Basses",
         "url": _sfzi("karoryfer.growlybass", "4f483268fc66b5a6d5781d421c0d11b8d08d3fc6"),
         "manifest": "manifests/karoryfer.growlybass.txt", "size": 190765200, "bytes": 190765200,
         "license": "CC0", "by": "Karoryfer Samples (D. Smolken)",
         "page": "https://github.com/sfzinstruments/karoryfer.growlybass", "files": {
             "growlybass_dirty": "Growlybass, a jazz bass", "growlybass_vicious": "Growlybass, short notes"}},
        {"id": "emilyguitar", "name": "Karoryfer Emilyguitar", "family": "Guitars",
         "url": _sfzi("karoryfer.emilyguitar", "b4920dc662fd9cad6dcaccdeecffdd91c8725d8c"),
         "manifest": "manifests/karoryfer.emilyguitar.txt", "size": 125538510, "bytes": 125538510,
         "license": "CC0", "by": "Karoryfer Samples (D. Smolken)",
         "page": "https://github.com/sfzinstruments/karoryfer.emilyguitar", "files": {
             "emily_basic": "Emilyguitar, an electric guitar", "emily_five_voice": "Emilyguitar, five guitars at once"}},
        {"id": "black-and-green", "name": "Karoryfer Black And Green Guitars", "family": "Guitars",
         "url": _sfzi("karoryfer.black-and-green-guitars", "b3b3249d37dc977a1a297bd2dc053e6d9b6b805c"),
         "manifest": "manifests/karoryfer.black-and-green-guitars.txt", "size": 579455274, "bytes": 579455274,
         "license": "CC0", "by": "Karoryfer Samples (Brian Wood)",
         "page": "https://github.com/sfzinstruments/karoryfer.black-and-green-guitars", "files": {
             "04-green_twang": "Green guitar, a Gretsch hollow-body", "05-green_staccato": "Green guitar, short notes",
             "07-black_twang": "Black guitar, a Hofner hollow-body", "08-black_staccato": "Black guitar, short notes",
             "10-combo_twang": "Black and green guitars together"}},
        ],
    },
    {
        "id": "karoryfer-acoustic",
        "name": "Karoryfer strings, brass and reeds",
        "about": "from Karoryfer Samples: a double bass (Meatbass), a cello, a tuba (War Tuba), an alto and "
                 "a baritone saxophone (Weresax, Bear Sax), bagpipes (Squidpipes) and three synthesizers "
                 "made of bowed strings (String Cyborgs)",
        "packs": [
        {"id": "meatbass", "name": "Karoryfer Meatbass", "family": "Strings",
         "url": _sfzi("karoryfer.meatbass", "ac9e859564bda286ab5ec672d00ff1aa2fef2895"),
         "manifest": "manifests/karoryfer.meatbass.txt", "size": 295510075, "bytes": 295510075,
         "license": "CC0", "by": "Karoryfer Samples (D. Smolken, recorded by Ludwik Zamenhof)",
         "page": "https://github.com/sfzinstruments/karoryfer.meatbass", "files": {
             "02_arco_3vel": "Double bass, bowed (Meatbass)", "04_pizz": "Double bass, plucked (Meatbass)"}},
        {"id": "karoryfer-cello", "name": "Karoryfer and Bigcat Cello", "family": "Strings",
         "url": _sfzi("karoryfer-bigcat.cello", "6fd75fbfc1dbb3109bf26220ba1adea46188a18b"),
         "manifest": "manifests/karoryfer-bigcat.cello.txt", "size": 142051728, "bytes": 142051728,
         "license": "CC0", "by": "Karoryfer Samples and Bigcat Instruments",
         "page": "https://github.com/sfzinstruments/karoryfer-bigcat.cello", "files": {
             "01- Bowed (velocity layer)": "Cello, bowed (Karoryfer)", "03- Plucked": "Cello, plucked (Karoryfer)"}},
        {"id": "war-tuba", "name": "Karoryfer War Tuba", "family": "Brass",
         "url": _sfzi("karoryfer.war-tuba", "5b62dd6ef6b00281bb734769e44a63f5e013018a"),
         "manifest": "manifests/karoryfer.war-tuba.txt", "size": 138532285, "bytes": 138532285,
         "license": "CC0", "by": "Karoryfer Samples (played by Jakub Lewicki, recorded by D. Smolken)",
         "page": "https://github.com/sfzinstruments/karoryfer.war-tuba", "files": {
             "2-solo-poly": "War Tuba", "4-duo-poly": "War Tuba, two tubas"}},
        {"id": "weresax", "name": "Karoryfer Weresax", "family": "Woodwinds",
         "url": _sfzi("karoryfer.weresax", "a4d756b21d2a573aca0d840cce7e71ba5effd4c6"),
         "manifest": "manifests/karoryfer.weresax.txt", "size": 202569054, "bytes": 202569054,
         "license": "CC0", "by": "Karoryfer Samples",
         "page": "https://github.com/sfzinstruments/karoryfer.weresax", "files": {
             "Sax": "Alto saxophone (Weresax)", "saxcordion": "Saxcordion, an accordion made of saxophones"}},
        {"id": "bear-sax", "name": "Karoryfer Bear Sax", "family": "Woodwinds",
         "url": _sfzi("karoryfer.bear-sax", "7abb3c652525a15dfac80e1b5dfbba9964ee568f"),
         "manifest": "manifests/karoryfer.bear-sax.txt", "size": 143855655, "bytes": 143855655,
         "license": "CC0", "by": "Karoryfer Samples",
         "page": "https://github.com/sfzinstruments/karoryfer.bear-sax", "files": {
             "2-solo-poly": "Baritone saxophone (Bear Sax)", "4-duo-poly": "Baritone saxophone, two of them"}},
        {"id": "squidpipes", "name": "Karoryfer Squidpipes", "family": "World instruments",
         "url": _sfzi("karoryfer.squidpipes", "b258528c8f49d6389ec2b4ec04a8b10013169dd9"),
         "manifest": "manifests/karoryfer.squidpipes.txt", "size": 51874784, "bytes": 51874784,
         "license": "CC0", "by": "Karoryfer Samples",
         "page": "https://github.com/sfzinstruments/karoryfer.squidpipes", "files": {
             "01-squidpipes": "Squidpipes, bagpipes", "02-squidotron": "Squidotron, bagpipes like a mellotron"}},
        {"id": "string-cyborgs", "name": "Karoryfer String Cyborgs", "family": "Synthesizers",
         "url": _sfzi("karoryfer.string-cyborgs", "f2238b3e36ae64c6383356221dc89c9c476c7b11"),
         "manifest": "manifests/karoryfer.string-cyborgs.txt", "size": 74502979, "bytes": 74502979,
         "license": "CC0", "by": "Karoryfer Samples",
         "page": "https://github.com/sfzinstruments/karoryfer.string-cyborgs", "files": {
             "Zinc": "Zinc, a synthesizer made of a bowed double bass",
             "Blackheart": "Blackheart, a synthesizer made of a bowed cello",
             "Ironface": "Ironface, a synthesizer made of a bowed double bass"}},
        ],
    },
    {
        "id": "osiris-piano",
        "name": "Osiris piano",
        "about": "a concert grand piano, natural and warm, by Versilian Studios and Karoryfer Samples",
        "packs": [
        {"id": "osiris", "name": "Osiris Piano", "family": "Pianos",
         "url": _sfzi("Osiris_Piano", "18c6afccb60cff458edbf7c394571783e074e1e9"),
         "manifest": "manifests/Osiris_Piano.txt", "size": 486466465, "bytes": 486466465,
         "license": "CC0", "by": "Versilian Studios and Karoryfer Samples",
         "page": "https://github.com/sfzinstruments/Osiris_Piano", "files": {
             "01-natural": "Osiris grand piano", "02-warm": "Osiris grand piano, warm"}},
        ],
    },
] + [
    # Recorded drum kits, played by DrumGizmo (kits.py), one collection
    # each: they are big. "drumgizmo": the kit file and key map used (a kit
    # comes in several versions), and, where its drums are not on the
    # General MIDI keys, "gm" (key -> key). "unpacked": the most room it
    # takes while it is made ready (unpacked and mixed into two channels);
    # "bytes": what stays. Measured on December 10, 2026.
    {"id": "dg-" + p["id"], "name": "DrumGizmo: " + p["name"], "about": p.pop("about"), "packs": [p]}
    for p in [
        {"id": "drskit", "name": "DRS kit", "about": "a real rock and pop drum kit, recorded with thirteen "
                                                    "microphones",
         "family": "Drums and percussion", "drums": True,
         "url": "https://drumgizmo.org/kits/DRSKit/DRSKit2_1.zip", "ext": ".zip", "size": 2803397710,
         "sha256": "529f2dcad836593167d0cab218f125f591cd71199748fa681e05e3866667f090",
         "unpacked": 4712600000, "bytes": 409948664, "license": "CC BY 4.0",
         "by": "the DrumGizmo team and Jes Eiler of DRSDrums",
         "page": "https://drumgizmo.org/wiki/doku.php?id=kits:drskit",
         "drumgizmo": {"kit": "DRSKit/DRSKit_basic.xml", "midimap": "DRSKit/Midimap_basic.xml",
                       "name": "DRS kit"}},
        {"id": "muldjordkit3", "name": "MuldjordKit", "about": "a metal and rock kit with two kick drums, four "
                                                            "toms and five cymbals, recorded with sixteen microphones",
         "family": "Drums and percussion", "drums": True,
         "url": "https://drumgizmo.org/kits/MuldjordKit/MuldjordKit3.zip", "ext": ".zip", "size": 2536576789,
         "sha256": "db94f910913185ee17c5abb77d285a27476dee979db0ccebdc7ed68404514c96", "unpacked": 4360143889, "bytes": 484911445, "license": "CC BY 4.0",
         "by": "Lars Muldjord", "page": "https://drumgizmo.org/wiki/doku.php?id=kits:muldjordkit",
         "drumgizmo": {"kit": "MuldjordKit3/MuldjordKit3.xml", "midimap": "MuldjordKit3/Midimap.xml",
                       "name": "MuldjordKit 3"}},
        {"id": "aasimonster", "name": "Aasimonster", "about": "a death metal kit, recorded with sixteen "
                                                            "microphones",
         "family": "Drums and percussion", "drums": True,
         "url": "https://drumgizmo.org/kits/Aasimonster/aasimonster2_1.zip", "ext": ".zip", "size": 2416291882,
         "sha256": "e0eb6337dae3602c8a4f735e6b5245cf35e1e4909242cfaf5517eb2d725207df", "unpacked": 3577142663, "bytes": 398311931, "license": "CC BY 4.0",
         "by": "Deva and Chaot4 of the DrumGizmo team, the kit of the band DIE",
         "page": "https://drumgizmo.org/wiki/doku.php?id=kits:the_aasimonster",
         "drumgizmo": {"kit": "aasimonster2/aasimonster.xml", "midimap": "aasimonster2/midimap.xml",
                       "name": "Aasimonster kit"}},
        # The CrocellKit, in its "full" version: with its key map, the snare's
        # rim (the side stick of the drum loops) and the hi-hat's other sounds
        # are there too. Its fifteen microphones are mixed into two. Measured
        # on December 10, 2026: unpacked 9.0 GB, 1.3 GB stays.
        {"id": "crocellkit", "name": "CrocellKit", "about": "a big metal and rock kit with a double kick pedal, "
                                                          "four toms, three crashes, two chinas, two splashes and "
                                                          "a ride, recorded with fifteen microphones",
         "family": "Drums and percussion", "drums": True,
         "url": "https://drumgizmo.org/kits/CrocellKit/CrocellKit1_1.zip", "ext": ".zip", "size": 5646502341,
         "sha256": "341d1f23e5867fd9d465bbcf3e4cd2f805bb7d7c4f519ba9ec73daae8161d5c6",
         "unpacked": 10308992601, "bytes": 1292416964, "license": "CC BY 4.0",
         "by": "Lars Muldjord of the DrumGizmo team, the kit of the band Crocell, recorded at JBOSound",
         "page": "https://drumgizmo.org/wiki/doku.php?id=kits:crocellkit",
         # (Its second rack tom goes on the low tom's key, which the drum
         # loops play, from the key beside it.)
         "drumgizmo": {"kit": "CrocellKit/CrocellKit_full.xml", "midimap": "CrocellKit/Midimap_full.xml",
                       "name": "CrocellKit", "gm": {47: 45}}},
        {"id": "shittykit", "name": "Shitty kit", "about": "a cheap, well-used drum kit with a raw, "
                                                          "garage sound",
         "family": "Drums and percussion", "drums": True,
         "url": "https://drumgizmo.org/kits/ShittyKit/ShittyKit1_2.zip", "ext": ".zip", "size": 369655148,
         "sha256": "acf7c4b0fb01b9c764dca176a3603c25cd9685e5e82a5f7119d16cec7e7af807",
         "unpacked": 726519931, "bytes": 183966728, "license": "CC BY 4.0", "by": "Sardonicus",
         "page": "https://drumgizmo.org/wiki/doku.php?id=kits:shittykit",
         "drumgizmo": {"kit": "ShittyKit/ShittyKit.xml", "midimap": "ShittyKit/midimap.xml",
                       "name": "Shitty kit"}},
        {"id": "sommerhack", "name": "Sommerhack kit", "about": "a playful kit of things that are not drums: "
                                                              "a log, a clap, a chair, cups, a glass, a camera",
         "family": "Drums and percussion", "drums": True,
         "url": "https://drumgizmo.org/kits/sommerhack-kit.zip", "ext": ".zip", "size": 12051095,
         "sha256": "7dbafc5502e800b8cd3b39c3317fae35261823eb9c4964cad84083700ae4a073",
         "unpacked": 25903277, "bytes": 12998303, "license": "CC BY 4.0",
         "by": "the DrumGizmo team, recorded at the Sommerhack 2016 camp",
         "page": "https://drumgizmo.org/wiki/doku.php?id=kits:sommerhack-kit",
         # The log is the kick, the clap the snare, the snap the closed
         # hi-hat, the mug the open one, the glass the crash, the chair and
         # the cup two toms, the camera the side stick.
         "drumgizmo": {"kit": "sommerhack-kit/sommerhack-kit.xml", "midimap": "sommerhack-kit/Midimap_lpd8.xml",
                       "name": "Sommerhack kit",
                       "gm": {36: 38, 37: 45, 38: 36, 39: 49, 40: 37, 41: 50, 42: 46, 43: 42}}},
    ]
]


# Played grooves (playedgrooves.py): drummers' performances kept as notes,
# not instruments. Got by the same jobs as the collections above (room,
# progress, going on, several at once), shown in Grooves, not in the
# Sounds window; "kind": "grooves".
GROOVE_COLLECTIONS = [
    {
        "id": "played-grooves",
        "kind": "grooves",
        "name": "Played grooves",
        "about": "about 1,150 drum grooves and fills by ten drummers, recorded as notes on an electronic drum kit "
                 "(Magenta's Groove MIDI Dataset)",
        "packs": [
        {"id": "gmd", "name": "Groove MIDI Dataset", "family": "Grooves", "grooves": True,
         "url": "https://storage.googleapis.com/magentadata/datasets/groove/groove-v1.0.0-midionly.zip",
         "ext": ".zip", "size": 3260318,
         "sha256": "651cbc524ffb891be1a3e46d89dc82a1cecb09a57c748c7b45b844c4841dcc1e", "bytes": 9200000,
         "license": "CC BY 4.0",
         "by": "Google LLC (Magenta): Jon Gillick, Adam Roberts, Jesse Engel, Douglas Eck and David Bamman",
         "page": "https://magenta.tensorflow.org/datasets/groove"}]},
]


def is_grooves(coll):
    return bool(coll) and coll.get("kind") == "grooves"


# ----- folders -----

def samples_dir():
    return os.environ.get("SONA_STUDIO_SAMPLES") or os.path.join(library.data_home(), "sona-studio", "samples")


def download_dir():
    return os.path.join(samples_dir(), "download")


def collections():
    """What can be got. SONA_STUDIO_SAMPLES_SOURCE may name a JSON file with
    a list like COLLECTIONS (the tests use small made-up ones)."""
    path = os.environ.get("SONA_STUDIO_SAMPLES_SOURCE")
    if path:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return COLLECTIONS + GROOVE_COLLECTIONS


def instrument_collections():
    """The collections of sampled instruments: what the Sounds window and
    Get everything offer (not the played grooves)."""
    return [c for c in collections() if not is_grooves(c)]


def collection(cid):
    return next((c for c in collections() if c["id"] == cid), None)


def pack_of(pack_id):
    for c in collections():
        for p in c["packs"]:
            if p["id"] == pack_id:
                return p
    return None


def download_bytes(coll):
    return sum(p["size"] for p in coll["packs"])


def kept_bytes(coll):
    return sum(p.get("bytes", p["size"]) for p in coll["packs"])


def size_words(n):
    return gigabytes(n) if n >= 1e9 else f"{max(1, round(n / 1e6))} MB"


# ----- what is here -----

def index_path(cid, folder=None):
    return os.path.join(folder or samples_dir(), cid, "index.json")


def load_index(cid, folder=None):
    try:
        with open(index_path(cid, folder), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("instruments"), list):
        return None
    return data


def installed(folder=None):
    """Every sampled instrument on this computer: [{"name", "family",
    "sfz", "pack", "license", "drums", "collection"}], in the order of
    the collections."""
    out = []
    for c in collections():
        data = load_index(c["id"], folder)
        if data:
            for inst in data["instruments"]:
                if isinstance(inst, dict) and (isinstance(inst.get("sfz"), str)
                                               or isinstance(inst.get("drumgizmo"), str)):
                    out.append(dict(inst, collection=c["id"]))
    return out


def has(cid, folder=None):
    return load_index(cid, folder) is not None


def full_path(rel, folder=None):
    """The file of an instrument ("sfz" in a song), or None when it is not
    on this computer (or the name tries to leave the folder)."""
    if not isinstance(rel, str) or not rel or os.path.isabs(rel):
        return None
    base = os.path.realpath(folder or samples_dir())
    path = os.path.realpath(os.path.join(base, rel))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        return None
    return path


def instrument(entry):
    """What a track is given for an instrument of installed()."""
    if isinstance(entry.get("drumgizmo"), str):
        return {"kind": "plugin", "plugin": kits.DRUMGIZMO, "plugin_name": "DrumGizmo", "name": entry["name"],
                "drumgizmo": entry["drumgizmo"], "midimap": entry.get("midimap", ""),
                "pack": entry.get("pack", "")}
    return {"kind": "plugin", "plugin": SFIZZ, "plugin_name": SFIZZ, "name": entry["name"],
            "sfz": entry["sfz"], "pack": entry.get("pack", "")}


def is_sampled(inst):
    """A sampled instrument (sfizz and an SFZ file) or a recorded drum kit
    (DrumGizmo and its kit): one whose recordings were downloaded."""
    return bool(inst) and inst.get("kind") == "plugin" and (isinstance(inst.get("sfz"), str)
                                                            or isinstance(inst.get("drumgizmo"), str))


def is_here(inst, folder=None):
    """Whether a sampled instrument's files are on this computer."""
    if isinstance(inst.get("drumgizmo"), str):
        return full_path(inst["drumgizmo"], folder) is not None and full_path(inst.get("midimap"), folder) is not None
    return full_path(inst.get("sfz"), folder) is not None


# ----- unpacking, and finding the instruments -----

def _words(stem):
    """'EGuitarFSBS-clean_bridge' -> 'e guitar fsbs clean bridge'."""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", stem)
    s = re.sub(r"[_\-+.]+", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def find_instruments(cid, pack, folder=None, progress=None, cancel=None):
    """The instruments of an unpacked pack, as the index keeps them.
    progress and cancel are for a DrumGizmo kit, which takes a while
    (drumgizmo_instruments)."""
    base = folder or samples_dir()
    top = os.path.join(base, cid, pack["id"])
    names = pack.get("files") or {}
    out = []
    if pack.get("drumgizmo"):
        return drumgizmo_instruments(cid, pack, base, progress, cancel)
    if pack.get("grooves"):
        # Not instruments: the index of played grooves (playedgrooves.py).
        from . import playedgrooves
        playedgrooves.build(top, base, progress, cancel)
        return []
    for where, dirs, files in os.walk(top):
        dirs.sort()
        for f in sorted(files):
            if not f.lower().endswith(".sfz"):
                continue
            stem = f[:-4]
            if stem not in names:
                continue
            name = names[stem]
            if not name:
                continue
            family = pack["family"]
            if isinstance(name, list):
                name, family = name
            path = os.path.join(where, f)
            if pack.get("gm"):
                path = gm_copy(path, pack["gm"])
            out.append({"name": name, "family": family,
                        "sfz": os.path.relpath(path, base),
                        "pack": pack["id"], "license": pack["license"],
                        "drums": bool(pack.get("drums")) or family == "Drums and percussion"})
    return out


_KEY = re.compile(r"(?<![\w])(key|lokey|hikey|pitch_keycenter)=(\d+)\b")


def gm_copy(path, mapping):
    """A drum kit whose drums are on other keys than General MIDI's (the
    kick on C 3, say, where Sona Studio's drum loops play it on C 2): a
    copy of its SFZ file beside it, with every drum moved to its General
    MIDI key (mapping: key -> key; keys json gives as strings too). The
    recordings are the same files. Returns the copy's path."""
    keys = {int(k): int(v) for k, v in mapping.items()}
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
    moved = _KEY.sub(lambda m: f"{m.group(1)}={keys.get(int(m.group(2)), int(m.group(2)))}", text)
    copy = path[:-4] + " (General MIDI).sfz"
    with open(copy, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write("// Made by Sona Studio from " + os.path.basename(path)
                + ": the same drums, on the General MIDI keys.\n" + moved)
    return copy


def drumgizmo_instruments(cid, pack, base, progress=None, cancel=None):
    """A DrumGizmo kit, once unpacked: its kit made into one with two
    channels (kits.drumgizmo_stereo), and its key map moved to the General
    MIDI drum keys where it needs that (kits.drumgizmo_midimap)."""
    top = os.path.join(base, cid, pack["id"])
    dg = pack["drumgizmo"]
    kit = os.path.join(top, dg["kit"])
    midimap = os.path.join(top, dg["midimap"])
    if not (os.path.isfile(kit) and os.path.isfile(midimap)):
        raise LibraryError(f"{pack['name']} came without its kit file, so it cannot be played.")
    done = os.path.splitext(kit)[0] + " (Sona stereo).xml"
    if os.path.isfile(done):
        stereo = done           # made ready before (the index was not written)
    else:
        try:
            stereo = kits.drumgizmo_stereo(kit, progress=progress, cancel=cancel)
        except InterruptedError:
            raise Cancelled() from None
        except (ValueError, OSError, SyntaxError) as e:
            raise LibraryError(f"{pack['name']} could not be made ready: {e}") from e
    gm = kits.drumgizmo_midimap(midimap, dg.get("gm") or {})
    return [{"name": dg.get("name") or pack["name"], "family": pack["family"],
             "drumgizmo": os.path.relpath(stereo, base), "midimap": os.path.relpath(gm, base),
             "pack": pack["id"], "license": pack["license"], "drums": True}]


def _inside(top):
    """Takes away anything an archive made that is not a plain file or
    folder inside top (links, devices)."""
    real = os.path.realpath(top)
    for where, dirs, files in os.walk(top):
        for name in dirs + files:
            p = os.path.join(where, name)
            if os.path.islink(p) or not (os.path.isdir(p) or os.path.isfile(p)):
                os.remove(p)
            elif not os.path.realpath(p).startswith(real + os.sep):
                raise LibraryError("A downloaded file tried to put something outside its folder, so it was "
                                   "not used.")


def unpack(archive, dest, sevenzip="7zz"):
    """Unpacks a .zip, .7z or .tar.* file into dest (made new)."""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    if archive.endswith(".zip"):
        try:
            with zipfile.ZipFile(archive) as z:
                real = os.path.realpath(dest)
                for info in z.infolist():
                    target = os.path.realpath(os.path.join(dest, info.filename))
                    if target != real and not target.startswith(real + os.sep):
                        raise LibraryError("A downloaded file tried to put something outside its folder, so it "
                                           "was not used.")
                z.extractall(dest)
        except (zipfile.BadZipFile, OSError) as e:
            raise LibraryError(f"A downloaded file could not be unpacked: {e}") from e
    elif archive.endswith(".7z"):
        try:
            r = subprocess.run([sevenzip, "x", "-y", "-bd", "-snl-", "-o" + dest, archive],
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        except OSError as e:
            raise LibraryError(f"The program that unpacks 7z files is missing ({e.strerror}).") from e
        if r.returncode != 0:
            raise LibraryError("A downloaded file could not be unpacked: " + (r.stderr.strip()[-200:] or "7z failed"))
    else:
        try:
            with tarfile.open(archive) as t:
                t.extractall(dest, filter="data")
        except (tarfile.TarError, OSError) as e:
            raise LibraryError(f"A downloaded file could not be unpacked: {e}") from e
    _inside(dest)


def write_index(coll, instruments, folder=None):
    path = index_path(coll["id"], folder)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"format": FORMAT, "version": VERSION, "collection": coll["id"], "name": coll["name"],
                   "made": time.strftime("%Y-%m-%d"), "instruments": instruments}, f, indent=1)
    os.replace(tmp, path)


def remove(cid, folder=None):
    """Takes a collection away again (its folder and index)."""
    top = os.path.join(folder or samples_dir(), cid)
    if os.path.isdir(top):
        shutil.rmtree(top)


def missing_words(song):
    """What is said when a song is opened whose sampled instruments are not
    on this computer, or None."""
    gone = song.missing_samples()
    if not gone:
        return None
    names = ", ".join(t["instrument"]["name"] for t in gone[:5]) + (", and more" if len(gone) > 5 else "")
    n = len(gone)
    return (f"{n} sampled instrument{'s are' if n != 1 else ' is'} not on this computer, so "
            f"{'those tracks play their' if n != 1 else 'that track plays its'} own sound: {names}. "
            f"Get {'them' if n != 1 else 'it'} in the Sounds window (O on the track), under Get sampled instruments. "
            "Nothing is lost when the song is saved.")


# ----- credits -----

def credits_text(instruments):
    """The credits for the sampled instruments a song uses: the CC BY ones
    must be credited when the song is shared; the CC0 ones are thanked."""
    seen, by, cc0 = set(), [], []
    for inst in instruments:
        pack = pack_of(inst.get("pack", "")) if is_sampled(inst) else None
        if pack is None or pack["id"] in seen:
            continue
        seen.add(pack["id"])
        (cc0 if pack["license"] == "CC0" else by).append(pack)
    if not by and not cc0:
        return None
    lines = ["Credits for the sampled instruments", ""]
    if by:
        lines += ["These recordings are under a Creative Commons Attribution licence. If you share or",
                  "publish this song, these credits must go with it (in the description, for example).", ""]
        for p in sorted(by, key=lambda x: x["name"].lower()):
            lines.append(f'{p["name"]} by {p["by"]}, {p["page"]}, licensed {p["license"]} '
                         f'({LICENSE_URLS.get(p["license"], "")}).')
        lines.append("")
    if cc0:
        lines += ["With thanks: these recordings were given to everyone (CC0, no credit needed).", ""]
        for p in sorted(cc0, key=lambda x: x["name"].lower()):
            lines.append(f'{p["name"]} by {p["by"]}, {p["page"]}')
        lines.append("")
    return "\n".join(lines)


def needs_credit(instruments):
    return any(is_sampled(i) and (pack_of(i.get("pack", "")) or {}).get("license", "CC0") != "CC0"
               for i in instruments)


# ----- the whole job, for the window -----

class Job:
    """Get one collection: check room, download every pack (or go on),
    check each, unpack it, find its instruments, write the index. Runs on
    a thread; say(words) every 5 percent of the download (or, given
    on_percent, on_percent(percent) instead, so that the window can say
    several downloads in one sentence), status(words) more often. A state
    file for each collection lets it go on after Sona Studio was closed.

    Several collections can be got at the same time, each by a Job of its
    own (December 11, 2026: one at a time was too slow for getting them
    all); each keeps its own files in the download folder, its own state
    file and its own lock, so one collection is never got twice at once.
    force: go on when the room looks too small (Get everything warned
    already; a full disk stops the download, which can go on later)."""

    WORKERS = 4         # files downloaded at once, for collections of many small files

    def __init__(self, cid, say, status=None, done=None, folder=None, sevenzip="7zz", on_percent=None,
                 force=False):
        self.on_percent = on_percent
        self.force = force
        self.percent = None         # how far the download is, once it has begun
        self.cid = cid
        self.coll = collection(cid)
        self.say = say
        self.status = status or (lambda words: None)
        self.done = done or (lambda ok: None)
        self.folder = folder or samples_dir()
        self.downloads = os.path.join(self.folder, "download")
        self.sevenzip = sevenzip
        self.cancel = threading.Event()
        self.closing = False
        self.thread = None

    @staticmethod
    def state_path(folder=None, cid=None):
        """The state file of a collection's getting. (Without cid: the one
        file of Sona Studio before December 11, 2026, still read.)"""
        name = f"state-{cid}.json" if cid else "state.json"
        return os.path.join(folder or samples_dir(), "download", name)

    @classmethod
    def unfinished(cls, folder=None):
        """The collections whose getting was started, or asked for (Get
        everything), and not finished or stopped, so they should go on:
        [id], the oldest first."""
        top = os.path.join(folder or samples_dir(), "download")
        try:
            names = os.listdir(top)
        except OSError:
            return []
        found = []
        for name in names:
            if not (name == "state.json" or (name.startswith("state-") and name.endswith(".json"))):
                continue
            try:
                with open(os.path.join(top, name), encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            cid = data.get("collection", "")
            if data.get("stage") in ("download", "queued") and collection(cid) and not has(cid, folder) \
                    and cid not in [c for _w, c in found]:
                found.append((str(data.get("when", "")), cid))
        return [c for _w, c in sorted(found)]

    def _stage(self, stage):
        os.makedirs(self.downloads, exist_ok=True)
        old = self.state_path(self.folder)
        try:
            with open(old, encoding="utf-8") as f:
                if json.load(f).get("collection") == self.cid:
                    os.remove(old)      # (the older single state file, now this one's own)
        except (OSError, ValueError, AttributeError):
            pass
        path = self.state_path(self.folder, self.cid)
        if stage == "done":
            if os.path.exists(path):
                os.remove(path)
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"collection": self.cid, "stage": stage, "when": time.strftime("%Y-%m-%d %H:%M:%S")}, f)

    def queued(self):
        """Asked for, waiting its turn (Get everything): goes on after a
        restart too."""
        self._stage("queued")

    def _pack_dir(self, pack):
        return os.path.join(self.folder, self.cid, pack["id"])

    def _done(self, pack):
        return os.path.isdir(self._pack_dir(pack))

    def _have(self, pack):
        """Bytes of a pack already downloaded."""
        if self._done(pack):
            return pack["size"]
        if pack.get("manifest"):
            return sum(min(os.path.getsize(p), size) for p, size in
                       ((os.path.join(self._pack_dir(pack) + ".part", rel), size)
                        for rel, size, _sha in self._manifest(pack)) if os.path.exists(p))
        name = os.path.join(self.downloads, pack["id"] + pack["ext"])
        for p in (name, name + ".part"):
            if os.path.exists(p):
                return min(pack["size"], os.path.getsize(p))
        return 0

    def space_needed(self):
        """(bytes needed free at the most, bytes kept at the end): what is
        left to download, and the unpacked instruments."""
        need = keep = 0
        for p in self.coll["packs"]:
            if self._done(p):
                continue
            left = p["size"] - self._have(p)
            if p.get("manifest"):
                need += left                    # the files are the instruments
                keep += p.get("bytes", p["size"])
            else:
                # (A DrumGizmo kit takes more while it is made ready:
                # "unpacked" is that.)
                need += left + p.get("unpacked", p.get("bytes", p["size"]))
                keep += p.get("bytes", p["size"])
        return need + MARGIN_BYTES, keep

    def check_space(self):
        need, keep = self.space_needed()
        free = library.free_bytes(self.folder)
        if free < need:
            return (f"There is not enough room for {self.coll['name']}. It needs {size_words(need)} free while it "
                    f"is got: {size_words(download_bytes(self.coll))} to download, and about {size_words(keep)} "
                    f"for the instruments, which stay. There are {size_words(free)} free.")
        return None

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self, closing=False):
        self.closing = closing
        self.cancel.set()

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def run(self):
        # One collection is got by one window at a time: two would write
        # into the same files. (Other collections may be got meanwhile.)
        import fcntl
        try:
            os.makedirs(self.downloads, exist_ok=True)
            self._lock = open(os.path.join(self.downloads, f"lock-{self.cid}"), "w")
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.say(f"{self.coll['name']} are already being got by another Sona Studio window. It goes on there.")
            self.done(False)
            return
        ok = False
        try:
            ok = self._run()
        except Cancelled:
            if not self.closing:
                self._stage("stopped")
                self.say(f"Getting {self.coll['name']} stopped. What was downloaded is kept; choose it again "
                         "to go on from there.")
        except LibraryError as e:
            self._stage("stopped")
            self.say(str(e))
        except Exception as e:  # noqa: BLE001 - the window must hear about anything
            self._stage("stopped")
            self.say(f"Getting {self.coll['name']} went wrong: {e}")
        finally:
            self._lock.close()
            if ok:
                try:
                    os.remove(os.path.join(self.downloads, f"lock-{self.cid}"))
                except OSError:
                    pass
        self.done(ok)

    @staticmethod
    def _manifest(pack):
        """A pack that is many files (from a git repository): [(path,
        size, git check)], from the list that comes with Sona Studio."""
        path = pack["manifest"]
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
        out = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                size, sha, rel = line.rstrip("\n").split(" ", 2)
                out.append((rel, int(size), sha))
        return out

    def _run(self):
        coll = self.coll
        problem = self.check_space()
        if problem and not self.force:
            self.say(problem)
            return False
        self._stage("download")
        total = download_bytes(coll)
        before = [sum(self._have(p) for p in coll["packs"])]
        lock = threading.Lock()
        last = [int(before[0] * 100 / max(1, total)), 0.0]

        def progress(add):
            with lock:
                before[0] += add
                pct = int(before[0] * 100 / max(1, total))
                now = time.monotonic()
                if pct != last[0] and now - last[1] > 1:
                    self.status(f"Downloading {coll['name']}: {pct} percent, {size_words(before[0])} "
                                f"of {size_words(total)}.")
                self.percent = pct
                if self.on_percent is not None:
                    if pct != last[0]:
                        self.on_percent(pct)
                elif pct // 5 != last[0] // 5:
                    self.say(f"{coll['name']}: {pct} percent downloaded.")
                if pct != last[0]:
                    last[0], last[1] = pct, now

        self.status(f"Downloading {coll['name']}.")
        for pack in coll["packs"]:
            if self._done(pack):
                continue
            if pack.get("manifest"):
                self._get_files(pack, progress)
            else:
                self._get_archive(pack, progress)
        instruments = []
        for pack in coll["packs"]:
            said = [-1]

            def mixing(done, total, pack=pack):
                pct = done * 100 // max(1, total)
                if pct != said[0]:
                    self.status(f"Making {pack['name']} ready: {pct} percent.")
                if pct // 25 != said[0] // 25:
                    self.say(f"Making {pack['name']} ready: {pct} percent.")
                said[0] = pct
            instruments += find_instruments(self.cid, pack, self.folder, mixing, self.cancel)
        write_index(coll, instruments, self.folder)
        self._stage("done")
        # Only this collection's own downloads go (others may be under way).
        for pack in coll["packs"]:
            if pack.get("ext"):
                for p in (os.path.join(self.downloads, pack["id"] + pack["ext"]),
                          os.path.join(self.downloads, pack["id"] + pack["ext"] + ".part")):
                    if os.path.exists(p):
                        os.remove(p)
        n = len(instruments)
        if is_grooves(coll):
            from . import playedgrooves
            got = playedgrooves.all_phrases(playedgrooves.load(self.folder))
            self.say(f"{coll['name']} are ready: {len(got):,} grooves and fills in {len(playedgrooves.styles(got))} "
                     "styles. They are in Grooves, in the Library: the last line of the genres, Played grooves.")
            return True
        if n and all(i.get("drumgizmo") for i in instruments):
            self.say(f"{coll['name']} is ready. It is a drum kit for drum tracks: in the Sounds window, under "
                     "Drum kits.")
        else:
            self.say(f"{coll['name']} are ready: {n} sampled instrument{'s' if n != 1 else ''}. They are in the "
                     "Sounds window, under Sampled instruments.")
        return True

    def _get_archive(self, pack, progress):
        path = os.path.join(self.downloads, pack["id"] + pack["ext"])
        had = [self._have(pack)]

        def step(have, _size):
            progress(have - had[0])
            had[0] = have
        library.download(pack["url"], path, pack["size"], pack["sha256"], step, self.cancel, check="sha256")
        if self.cancel.is_set():
            raise Cancelled()
        dest = self._pack_dir(pack)
        self.status(f"Unpacking {pack['name']}.")
        unpack(path, dest + ".part", self.sevenzip)
        os.replace(dest + ".part", dest)
        os.remove(path)

    def _get_files(self, pack, progress):
        """Every file of the list, from the repository at its commit; four at
        a time. Each is checked; one that is already there is passed over."""
        import concurrent.futures
        part = self._pack_dir(pack) + ".part"
        base = pack["url"].rstrip("/") + "/"
        files = self._manifest(pack)

        def one(item):
            rel, size, sha = item
            dest = os.path.realpath(os.path.join(part, rel))
            if not dest.startswith(os.path.realpath(part) + os.sep):
                raise LibraryError("The list of files tried to put something outside its folder.")
            if os.path.exists(dest) and os.path.getsize(dest) == size:
                return
            had = [os.path.getsize(dest + ".part") if os.path.exists(dest + ".part") else 0]

            def step(have, _size):
                progress(have - had[0])
                had[0] = have
            library.download(base + urllib.parse.quote(rel), dest, size, sha, step, self.cancel, check="git")

        with concurrent.futures.ThreadPoolExecutor(self.WORKERS) as pool:
            futures = [pool.submit(one, f) for f in files]
            try:
                for f in concurrent.futures.as_completed(futures):
                    f.result()
            except BaseException:
                self.cancel.set()       # the others stop too; what came is kept
                raise
        os.replace(part, self._pack_dir(pack))
