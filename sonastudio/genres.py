"""Genre starter kits: for each style of music, its usual tempo, feel,
time and key, the band that plays it, and patterns for each player,
written as notes by grooves.py. No window here, so the tests try it all.

Sona Studio's loop library is almost all electronic music. These kits
make the rest possible too: a new song from a genre gets the band's
tracks, with real instruments (the General MIDI Synth's, the AVL drum
kits, Buskman's Holiday percussion; Sona Studio's own sounds for
electronic styles), and a calm, simple start: an arrangement of parts
written for the song's key and tempo. Every pattern can also be pasted on
its own, from Grooves in Loop kinds (ui_grooves.py).

Each style is written in its own time, and a new song from it is in that
time signature (meter.py): a waltz in three-four, six-eight in bars of two
dotted quarters, twelve-eight in bars of four dotted quarters (six quarter
notes). Twelve-eight patterns are written below as four beats a bar, each
in three (a triplet), which is the same music: write() stretches them by
one and a half into real twelve-eight, and the tempos of those styles are
given in quarter notes, as every tempo in Sona Studio is (the dotted
quarter is two thirds of it). A pattern copied on its own says its time,
so pasting it into a song in another time says so.

Everything here is original: the patterns are the common building blocks
of each style (a backbeat, a walking bass, a clave), not anyone's song.
"""

from . import grooves, loops, meter as meters, sounds
from . import words as musical

GM_SYNTH = sounds.GM_SYNTH
AVL = sounds.AVL_KITS

# How much louder or softer each sound of a band is played, so that the
# band is balanced: measured with the sound engine (checks/studio-genres-test.py
# --measure), General MIDI programs by number, AVL kits by name.
GAINS = {
    "BlackPearl": 0.7, "RedZeppelin": 1.0, "BlondeBop": 1.2, "BlondeBopHR": 2.3, "BuskmansHoliday": 4.5,
    0: 3.4, 3: 5.4, 4: 1.3, 7: 1.1, 11: 0.9, 16: 1.3, 18: 1.4, 21: 5.6, 22: 0.7, 24: -0.8, 25: 2.5, 26: -0.2,
    27: 3.2, 28: 6.5, 29: -4.3, 30: -1.2, 32: 1.0, 33: 1.6, 34: 3.9, 36: 1.4, 40: -2.5, 41: -0.4, 42: 2.2,
    46: 5.8, 47: 6.4, 48: -2.4, 49: -1.9, 52: -1.2, 53: -3.0, 56: 0.1, 57: -1.5, 60: -6.1, 61: -0.2, 65: -1.6,
    66: 0.4, 68: -4.9, 73: -6.9, 80: -0.4, 105: 1.9, 110: -2.6,
}

# ----- written patterns shared by several styles -----

# Bass lines (grooves.write_line): tone:beat:length[:loud].
B_ROOTS = "R:0:*:o"
B_HALF = "R:0:2:o 5:2:2:-"
B_EIGHTHS = "R:0:0.5:x R:0.5:0.5:- R:1:0.5:o R:1.5:0.5:- R:2:0.5:x R:2.5:0.5:- R:3:0.5:o R:3.5:0.5:-"
B_POP = "R:0:1.5:x R:1.5:0.5:- R:2:1:o 5:3:0.5:- 8:3.5:0.5:-"
B_POP_PUSH = "R:0:0.75:x R:0.75:0.75:o R:1.5:1:- 5:2.5:0.5:o R:3:0.5:o A:3.5:0.5:-"
B_ROOT_FIFTH = "R:0:1:x 5_:2:1:o"
B_BOOGIE = "R:0:0.5:x 3:0.5:0.5:o 5:1:0.5:o 6:1.5:0.5:o b7:2:0.5:x 6:2.5:0.5:o 5:3:0.5:o 3:3.5:0.5:o"
B_SHUFFLE_ROOT = "R:0:0.5:x R:0.5:0.5:- 5:1:0.5:o 5:1.5:0.5:- 6:2:0.5:o 6:2.5:0.5:- 5:3:0.5:o 5:3.5:0.5:-"
B_OCTAVES = "R:0:0.5:x 8:0.5:0.5:o R:1:0.5:x 8:1.5:0.5:o R:2:0.5:x 8:2.5:0.5:o R:3:0.5:x 8:3.5:0.5:o"
B_OFFBEAT = "R:0.5:0.5:x R:1.5:0.5:x R:2.5:0.5:x R:3.5:0.5:x"
B_ROLLING = ("R:0.25:0.25:o R:0.5:0.25:x R:0.75:0.25:- R:1.25:0.25:o R:1.5:0.25:x R:1.75:0.25:- "
             "R:2.25:0.25:o R:2.5:0.25:x R:2.75:0.25:- R:3.25:0.25:o R:3.5:0.25:x R:3.75:0.25:-")
B_FUNK = "R:0:0.25:x R:0.75:0.25:g 8:1:0.25:x b7:1.5:0.25:o R:2.25:0.5:o 5:3:0.25:o 8:3.5:0.25:x R:3.75:0.25:g"
B_FUNK2 = "R:0:0.5:x R:0.75:0.25:o 5:1.5:0.25:- 8:2:0.25:x R:2.5:0.5:o b7:3.25:0.25:o 8:3.5:0.5:x"
B_SOUL = "R:0:1:x R:1.5:0.5:o 5:2:0.75:o 6:2.75:0.25:- R:3:0.5:o A:3.5:0.5:-"
B_TUMBAO = "N5:1.5:1:x NR:3:1:x"
B_TUMBAO2 = "R:0:0.5:o N5:1.5:1:x NR:3:1:x"
B_BOSSA = "R:0:1.5:x 5_:1.5:0.5:o 5_:2:1.5:o R:3.5:0.5:-"
B_CUMBIA = "R:0:1:x 5_:1:1:o R:2:1:x 3:3:0.5:o 5:3.5:0.5:o"
B_REGGAE = "R:0.5:0.5:o R:1:0.75:x 3:2:0.5:o 5:2.5:0.5:o 8:3:0.5:o 5:3.5:0.5:-"
B_REGGAE2 = "R:1:1:x 5:2:0.5:o 3:2.5:0.5:o R:3:1:o"
B_STEPPER = "R:0:0.5:x R:1:0.5:x R:2:0.5:x 5:3:0.5:x"
B_808 = "R:0:1.5:x R:1.75:0.75:o R:2.5:1.5:x"
B_808_SLIDE = "R:0:2.5:x 8:2.75:0.5:o R:3.5:0.5:o"
B_DEMBOW = "R:0:0.75:x R:0.75:0.75:o R:1.5:0.5:o R:2:0.75:x R:2.75:0.75:o 5_:3.5:0.5:o"
B_DNB = "R:0:1.5:x R:2.5:1.5:o"
B_DNB2 = "R:0:0.75:x 8:0.75:0.25:o R:2.5:0.5:x 5:3:1:o"
B_METAL = ("R:0:0.25:x R:0.25:0.25:o R:0.5:0.25:o R:0.75:0.25:o R:1:0.25:x R:1.25:0.25:o R:1.5:0.25:o "
           "R:1.75:0.25:o R:2:0.25:x R:2.25:0.25:o R:2.5:0.25:o R:2.75:0.25:o R:3:0.25:x R:3.25:0.25:o "
           "R:3.5:0.25:o R:3.75:0.25:o")
B_GALLOP = "R:0:0.5:x R:0.5:0.25:o R:0.75:0.25:o R:1:0.5:x R:1.5:0.25:o R:1.75:0.25:o R:2:0.5:x R:2.5:0.25:o R:2.75:0.25:o R:3:1:x"
B_GOSPEL = "R:0:1:x R:1.5:0.5:o 3:2:0.5:o 5:2.5:0.5:o 6:3:0.5:o A:3.5:0.5:o"
B_WALTZ = "R:0:1:x"
B_WALTZ_FIFTH = "R:0:1:x|5_:0:1:o"
B_68 = "R:0:1.5:x 5:1.5:1.5:o"
B_DRONE = "R:0:*:-"
B_PULSE = "R:0:0.5:o R:1:0.5:- R:2:0.5:o R:3:0.5:-"

# Chords (grooves.write_chords): voicing:beat:length[:loud].
C_HELD = "C:0:*:o"
C_HALF = "C:0:2:o C:2:2:-"
C_QUARTERS = "C:0:1:o C:1:1:- C:2:1:o C:3:1:-"
C_EIGHTHS = "C:0:0.5:o C:0.5:0.5:- C:1:0.5:o C:1.5:0.5:- C:2:0.5:o C:2.5:0.5:- C:3:0.5:o C:3.5:0.5:-"
C_POP_PUSH = "C:0:1.5:o C:1.5:1:- C:2.5:1.5:o"
C_BACKBEAT = "C:1:0.5:o C:3:0.5:o"
C_CHARLESTON = "Q:0:0.75:o Q:1.5:0.5:-"
C_COMP = "Q:0.5:0.5:- Q:2:0.5:o|Q:1.5:1:o Q:3.5:0.5:-"
C_FREDDIE = "S:0:0.5:o S:1:0.5:- S:2:0.5:o S:3:0.5:-"
C_SKANK = "T:1:0.25:o T:3:0.25:o"
C_SKANK_8 = "T:0.5:0.25:o T:1.5:0.25:o T:2.5:0.25:o T:3.5:0.25:o"
C_BUBBLE = "T:0.5:0.25:- T:0.75:0.25:g T:1.5:0.25:- T:2.5:0.25:- T:2.75:0.25:g T:3.5:0.25:-"
C_FUNK_STAB = "T:0:0.25:x T:0.75:0.25:o T:1.5:0.25:- T:2.25:0.25:x T:3:0.25:o T:3.75:0.25:-"
C_FUNK_16 = ("T:0:0.2:o T:0.25:0.2:g T:0.5:0.2:- T:0.75:0.2:g T:1:0.2:x T:1.25:0.2:g T:1.5:0.2:- "
             "T:1.75:0.2:g T:2:0.2:o T:2.25:0.2:g T:2.5:0.2:- T:2.75:0.2:g T:3:0.2:x T:3.25:0.2:g "
             "T:3.5:0.2:- T:3.75:0.2:g")
C_POWER_8 = ("P:0:0.5:x P:0.5:0.5:o P:1:0.5:o P:1.5:0.5:o P:2:0.5:x P:2.5:0.5:o P:3:0.5:o P:3.5:0.5:o")
C_POWER_HELD = "P:0:*:x"
C_POWER_PUSH = "P:0:1.5:x P:1.5:2.5:o"
C_CHUG = ("P:0:0.2:x P:0.25:0.2:o P:0.5:0.2:o P:0.75:0.2:o P:1:0.4:x P:1.5:0.2:o P:1.75:0.2:o "
          "P:2:0.2:x P:2.25:0.2:o P:2.5:0.2:o P:2.75:0.2:o P:3:0.9:x")
C_SHUFFLE = "C:0:0.5:o C:0.5:0.5:- C:1:0.5:o C:1.5:0.5:- C:2:0.5:o C:2.5:0.5:- C:3:0.5:o C:3.5:0.5:-"
C_BOSSA = "C:0:0.75:o C:1.5:0.5:- C:2.5:0.75:o|C:0.5:0.75:- C:2:0.5:o C:3:0.75:-"
C_BOOM_CHICK = "T:1:0.5:o T:1.5:0.5:- T:3:0.5:o T:3.5:0.5:-"
C_STRUM = "C:0:0.5:o C:1:0.5:- C:1.5:0.5:o C:2.5:0.5:- C:3:0.5:o C:3.5:0.5:-"
C_GOSPEL = "C:0:1:x C:1.5:0.5:o C:2:1:o C:3.5:0.5:-"
C_SOUL_EP = "C:0:1.5:o C:1.5:0.5:- C:2.5:1.5:o"
C_OOM_PAH = "T:1:1:- T:2:1:-"
C_WALTZ_HELD = "C:0:3:o"
C_68 = "C:0:1.5:o C:1.5:1.5:-"
C_68_PULSE = "C:0:0.5:o C:0.5:0.5:- C:1:0.5:- C:1.5:0.5:o C:2:0.5:- C:2.5:0.5:-"
C_STABS = "C:0:0.5:x C:1.5:0.25:o C:3:0.5:o"
C_HOUSE = "C:0.5:0.25:o C:1.5:0.25:- C:2.5:0.25:o C:3.25:0.25:- C:3.75:0.25:-"
C_REGGAETON = "C:0:0.75:o C:0.75:0.75:- C:1.5:0.5:o C:2:0.75:o C:2.75:0.75:- C:3.5:0.5:o"
C_TRAP = "C:0:4:-"
C_DEEP = "C:0:0.5:o C:0.75:0.25:- C:1.5:0.5:o C:2.5:0.25:- C:3:0.5:o"

# Arpeggios and picking (a line on the voiced chord: [0] its lowest note).
A_UP_8 = "[0]:0:0.5 [1]:0.5:0.5 [2]:1:0.5 [3]:1.5:0.5 [4]:2:0.5 [3]:2.5:0.5 [2]:3:0.5 [1]:3.5:0.5"
A_BALLAD = "[0]:0:1 [2]:1:1 [3]:2:1 [2]:3:1"
A_TRAVIS = "[0]:0:0.5:x [3]:0.5:0.5:- [1]:1:0.5:o [4]:1.5:0.5:- [0]:2:0.5:x [3]:2.5:0.5:- [1]:3:0.5:o [4]:3.5:0.5:-"
A_ROLL = ("[2]:0:0.5:o [3]:0.5:0.5:- [5]:1:0.5:o [2]:1.5:0.5:- [3]:2:0.5:o [5]:2.5:0.5:- [2]:3:0.5:o "
          "[3]:3.5:0.5:-")
A_ROLL2 = ("[3]:0:0.5:o [2]:0.5:0.5:- [0]:1:0.5:o [3]:1.5:0.5:- [2]:2:0.5:o [0]:2.5:0.5:- [3]:3:0.5:o "
           "[5]:3.5:0.5:-")
A_MONTUNO = ("[0]:0:0.5:x [3]:0:0.5:x [1]:1:0.5:o [2]:1.5:0.5:o [0]:2:0.5:o [3]:2:0.5:o [1]:2.5:0.5:o "
             "[2]:3.5:0.5:x|[1]:0.5:0.5:o [0]:1:0.5:o [3]:1:0.5:o [2]:2:0.5:o [1]:3:0.5:x [0]:3.5:0.5:o "
             "[3]:3.5:0.5:o")
A_ALBERTI = "[0]:0:0.5 [2]:0.5:0.5 [1]:1:0.5 [2]:1.5:0.5 [0]:2:0.5 [2]:2.5:0.5 [1]:3:0.5 [2]:3.5:0.5"
A_HARP = "[0]:0:0.5:- [1]:0.5:0.5:- [2]:1:0.5:- [3]:1.5:0.5:- [4]:2:0.5:- [5]:2.5:0.5:- [6]:3:1:-"
A_SIXTEENTHS = ("[0]:0:0.25 [1]:0.25:0.25 [2]:0.5:0.25 [1]:0.75:0.25 [0]:1:0.25 [1]:1.25:0.25 [2]:1.5:0.25 "
                "[1]:1.75:0.25 [0]:2:0.25 [1]:2.25:0.25 [2]:2.5:0.25 [1]:2.75:0.25 [0]:3:0.25 [1]:3.25:0.25 "
                "[2]:3.5:0.25 [1]:3.75:0.25")
A_WALTZ = "[0]:0:1 [1]:1:1 [2]:2:1"
A_68 = "[0]:0:0.5 [1]:0.5:0.5 [2]:1:0.5 [3]:1.5:0.5 [2]:2:0.5 [1]:2.5:0.5"
A_BELLS = "[2]:0:2:- [4]:2.5:1.5:-|[3]:1:3:-"
A_PLUCK = "[0]:0:0.5:o [2]:0.75:0.5:- [1]:1.5:0.5:o [3]:2.25:0.5:- [2]:3:0.5:o"


def drums(name, about, groove):
    return {"name": name, "about": about, "groove": groove}


def fill(name, about, groove):
    return {"name": name, "about": about, "groove": groove, "fill": True}


def line(name, about, text):
    return {"name": name, "about": about, "line": text}


def walk(name, about):
    return {"name": name, "about": about, "walk": True}


def chords(name, about, text):
    return {"name": name, "about": about, "chords": text}


def arp(name, about, text):
    return {"name": name, "about": about, "arp": text}


def tune(name, about, rhythm):
    return {"name": name, "about": about, "melody": rhythm}


def track(role, name, patterns, gm=None, own=None, kit=None, rng=(48, 79), volume=0, pan=0, plays=None,
          sampled=()):
    """A player of the band. role: drums, bass, chords, pad, lead, arp
    (what it plays); gm: its General MIDI program; own: the one of Sona
    Studio's own sounds it is (or falls back to); kit: an AVL drum kit's
    name, or "busk" for Buskman's Holiday percussion, or None for Sona
    Studio's own kit; plays: which pattern it plays in each section
    (None: it rests there)."""
    return {"role": role, "name": name, "patterns": patterns, "gm": gm, "own": own, "kit": kit,
            "range": rng, "volume": volume, "pan": pan, "plays": plays or {}, "sampled": list(sampled)}


# Who plays what, where, when a genre's track says nothing: the pattern's
# number in each section, None to rest. "Calm and simple" at first.
PLAYS = {
    "drums": {"Intro": None, "Verse": 0, "Chorus": 1, "Outro": 2},
    "bass": {"Intro": None, "Verse": 0, "Chorus": 1, "Outro": 0},
    "chords": {"Intro": 0, "Verse": 0, "Chorus": 1, "Outro": 0},
    "arp": {"Intro": 0, "Verse": 0, "Chorus": 0, "Outro": 0},
    "pad": {"Intro": 0, "Verse": None, "Chorus": 0, "Outro": 0},
    "lead": {"Intro": None, "Verse": None, "Chorus": 0, "Outro": None},
}

# The usual ranges of instruments, MIDI notes.
R_BASS = (28, 55)
R_GUITAR = (45, 76)
R_POWER = (40, 64)
R_KEYS = (52, 79)
R_PAD = (48, 79)
R_LEAD = (62, 86)
R_BRASS = (52, 79)
R_STRINGS = (50, 84)

GENRES = []


def genre(gid, name, about, tempo, meter, progressions, band, key=(0, "major"), swing=None, scale=None,
          lengths=(8, 16, 32), names=None, group=None, feel="straight"):
    """tempo: (slowest, usual, fastest); meter: "4/4", "3/4", "6/8",
    "12/8"; progressions: {"major": [...], "minor": [...]}, the first of
    each is the verse's and the second the chorus's; swing: (ratio,
    unit); scale: the melody's scale in each mode; names: other names for
    the sections ("Verse": "Head")."""
    sig = meters.parse(meter)
    bar_beats = meters.bar_length(sig)
    bar_beats = int(bar_beats) if float(bar_beats).is_integer() else bar_beats
    # Twelve-eight is written in fours of triplets, and stretched (write()).
    write_beats, stretch = (4, 1.5) if sig == (12, 8) else (bar_beats, 1.0)
    GENRES.append({
        "id": gid, "name": name, "about": about, "tempo": tempo, "meter": meter, "bar_beats": bar_beats,
        "sig": sig, "write_beats": write_beats, "stretch": stretch,
        "progressions": progressions, "band": band, "key": key, "swing": swing,
        "scale": scale or {"major": "major", "minor": "minor"}, "lengths": list(lengths),
        "names": names or {}, "group": group or name, "feel": feel,
    })


# =====================================================================
# Pop, rock, metal
# =====================================================================

genre("pop", "Pop", "a backbeat, a bass that follows the kick, piano chords, a pad, a simple tune",
      (90, 112, 130), "4/4",
      {"major": ["I V vi IV", "vi IV I V", "I vi IV V"], "minor": ["i bVI bIII bVII", "i iv bVI bVII", "bVI bVII i i"]},
      [
          track("drums", "Drums", [
              drums("Pop backbeat", "kick on one and three, snare on two and four, eighth hi-hats",
                    {"kick": "x.......x.x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o.o."}),
              drums("Pop with sixteenths", "a busier kick and sixteenth note hi-hats",
                    {"kick": "x.....x...x.....", "snare": "....x.......x...", "hat": "o-o-o-o-o-o-o-o-"}),
              drums("Soft, side stick", "kick on one and three, side stick on two and four",
                    {"kick": "x.......x.......", "rim": "....o.......o...", "hat": "-.-.-.-.-.-.-.-."}),
              fill("Pop fill", "snare and toms on the last two beats",
                   {"kick": "x.......x.......", "snare": "....x...oxo.....", "tomhi": "...........xo...",
                    "tomlo": ".............xo.", "hat": "o.o.o.o........."}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Following the kick", "the root, with the kick", B_POP),
              line("Pushing eighths", "the root in eighth notes, leaning into the next chord", B_POP_PUSH),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-3),
          track("chords", "Piano", [
              chords("Half notes", "the chord on beats one and three", C_HALF),
              chords("Pulsing eighths", "the chord in eighth notes", C_EIGHTHS),
              arp("Broken chords", "the chord one note at a time", A_UP_8),
          ], gm=0, own="electric-piano", rng=R_KEYS, volume=-7, pan=-20, sampled=["Salamander Grand Piano"]),
          track("pad", "Strings", [
              chords("Held chords", "long chords under everything", C_HELD),
          ], gm=48, own="warm-pad", rng=R_PAD, volume=-8, pan=25),
          track("lead", "Lead", [
              tune("Simple tune", "long notes, two-bar phrases", "long"),
              tune("Busier tune", "eighth notes", "busy"),
              tune("Call and answer", "a short call, then an answer", "answer"),
          ], gm=80, own="lead", rng=R_LEAD, volume=-1),
      ], key=(0, "major"))

genre("rock", "Rock", "a straight rock beat, power chords on an overdriven guitar, an organ, a guitar lead",
      (100, 124, 160), "4/4",
      {"major": ["I bVII IV I", "I IV V IV", "vi IV I V"], "minor": ["i bVII bVI bVII", "i iv bVII i", "bVI bVII i i"]},
      [
          track("drums", "Drums", [
              drums("Straight rock", "kick on one and the and of two, snare on two and four",
                    {"kick": "x.....x.x.......", "snare": "....x.......x...", "hat": "x.o.x.o.x.o.x.o."}),
              drums("Driving, on the ride", "the ride cymbal in eighths, a busier kick",
                    {"kick": "x.x.....x.x.....", "snare": "....x.......x...", "ride": "x.o.x.o.x.o.x.o."}),
              drums("Half time, heavy", "snare only on three, a washy hi-hat",
                    {"kick": "x.........x.....", "snare": "........x.......", "open": "o...o...o...o..."}),
              fill("Rock fill", "sixteenths down the toms",
                   {"kick": "x.......x.......", "snare": "....x...xxoo....", "tomhi": "............xo..",
                    "floor": "..............xx"}),
          ], kit="RedZeppelin"),
          track("bass", "Bass", [
              line("Root eighths", "the root in straight eighth notes", B_EIGHTHS),
              line("With the kick", "the root, with a push into the next chord", B_POP_PUSH),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=34, own="electric-bass", rng=R_BASS, volume=1),
          track("chords", "Rhythm guitar", [
              chords("Held power chords", "a power chord for each chord, left to ring", C_POWER_HELD),
              chords("Power chord eighths", "power chords in driving eighth notes", C_POWER_8),
              chords("Pushed power chords", "on one and the and of two", C_POWER_PUSH),
          ], gm=29, own="pluck", rng=R_POWER, volume=-2, pan=-35),
          track("pad", "Organ", [
              chords("Held organ", "long organ chords", C_HELD),
          ], gm=18, own="organ", rng=R_PAD, volume=-9, pan=30),
          track("lead", "Lead guitar", [
              tune("Simple riff", "long notes, two-bar phrases", "long"),
              tune("Busier lead", "eighth notes", "busy"),
              tune("Call and answer", "a short call, then an answer", "answer"),
          ], gm=30, own="lead", rng=(55, 84), volume=-2, pan=20),
      ], key=(4, "major"), scale={"major": "mixolydian", "minor": "minor pentatonic"})

genre("metal", "Metal", "double kick, palm-muted chugs on a distorted guitar, minor and dark",
      (110, 150, 200), "4/4",
      {"minor": ["i bVI bVII i", "i bII i bVII", "i iv bVI V"], "major": ["I bVII bVI bVII", "I bIII IV I"]},
      [
          track("drums", "Drums", [
              drums("Double kick", "sixteenth notes on the kick, snare on two and four",
                    {"kick": "xoxoxoxoxoxoxoxo", "snare": "....X.......X...", "hat": "x.x.x.x.x.x.x.x."}),
              drums("Thrash beat", "kick on the beat, snare between",
                    {"kick": "x...x...x...x...", "snare": "..x...x...x...x.", "ride": "x.x.x.x.x.x.x.x."}),
              drums("Half-time breakdown", "a slow, heavy snare on three",
                    {"kick": "x..x..x.x..x....", "snare": "........X.......", "crash": "o.......o......."}),
              fill("Metal fill", "toms in sixteenths with the double kick",
                   {"kick": "x.x.x.x.x.x.x.x.", "snare": "xxoo........xx..", "tomhi": "....xxoo........",
                    "floor": "........xxoo..xx"}),
          ], kit="RedZeppelin"),
          track("bass", "Bass", [
              line("Gallop", "eighth and two sixteenths, the gallop", B_GALLOP),
              line("Sixteenth chugs", "the root in sixteenths, with the guitar", B_METAL),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=34, own="electric-bass", rng=(28, 52), volume=1),
          track("chords", "Rhythm guitar", [
              chords("Palm-muted chugs", "short power chords, the last held", C_CHUG),
              chords("Power chord eighths", "power chords in eighth notes", C_POWER_8),
              chords("Held power chords", "one power chord for each chord", C_POWER_HELD),
          ], gm=30, own="pluck", rng=(40, 60), volume=-1, pan=-40),
          track("lead", "Lead guitar", [
              tune("Dark melody", "long notes, two-bar phrases", "long"),
              tune("Fast lead", "eighth notes", "busy"),
              tune("Call and answer", "a short call, then an answer", "answer"),
          ], gm=30, own="lead", rng=(57, 86), volume=1, pan=25),
      ], key=(4, "minor"), scale={"minor": "harmonic minor", "major": "mixolydian"})

# =====================================================================
# Blues, jazz, swing
# =====================================================================

TWELVE = "I7 IV7 I7 I7 IV7 IV7 I7 I7 V7 IV7 I7 V7"
TWELVE_QUICK = "I7 IV7 I7 I7 IV7 IV7 I7 VI7 ii7 V7 I7 V7"
TWELVE_MINOR = "i7 iv7 i7 i7 iv7 iv7 i7 i7 bVI7 V7 i7 V7"

genre("blues", "Blues", "the twelve-bar blues with a shuffle: boogie bass, piano, a harmonica",
      (70, 96, 130), "4/4", {"major": [TWELVE, TWELVE_QUICK], "minor": [TWELVE_MINOR, TWELVE_MINOR]},
      [
          track("drums", "Drums", [
              drums("Shuffle", "the hi-hat in a shuffle, snare on two and four",
                    {"kick": "x.....x.....", "snare": "...x.....x..", "hat": "x.ox.ox.ox.o"}),
              drums("Texas shuffle, on the ride", "the ride shuffles, the kick on every beat",
                    {"kick": "o..o..o..o..", "snare": "...x.....x.g", "ride": "x.ox.ox.ox.o"}),
              drums("Soft, side stick", "side stick on two and four",
                    {"kick": "o.....o.....", "rim": "...o.....o..", "hat": "-.--.--.--.-"}),
              fill("Shuffle fill", "triplets on the snare and toms",
                   {"kick": "x.....x.....", "snare": "...x..xoo...", "tomhi": ".........xo.", "floor": "...........x"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Boogie", "up the chord and down: root, third, fifth, sixth, seventh", B_BOOGIE),
              line("Shuffle on the root", "root, fifth and sixth", B_SHUFFLE_ROOT),
              walk("Walking", "a note on every beat"),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-4),
          track("chords", "Piano", [
              chords("Shuffle chords", "the chord in a shuffle", C_SHUFFLE),
              chords("On two and four", "chords on the backbeat", C_BACKBEAT),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=0, own="electric-piano", rng=R_KEYS, volume=-9, pan=-20, sampled=["Salamander Grand Piano"],
              plays={"Verse": 1, "Chorus": 0}),
          track("lead", "Harmonica", [
              tune("Blues phrase", "long notes on the blues scale", "long"),
              tune("Answer", "a call, then an answer", "answer"),
              tune("Busy", "eighth notes on the blues scale", "busy"),
          ], gm=22, own="lead", rng=(60, 84), volume=-1, pan=20, plays={"Chorus": 0, "Verse": 1}),
      ], key=(9, "major"), swing=(2 / 3, 0.5), scale={"major": "blues", "minor": "blues"},
      lengths=(12, 24, 36), names={"Verse": "Verse", "Chorus": "Solo"}, feel="shuffle")

genre("slow-blues", "Blues: slow, twelve eight", "a slow blues in twelve eight: every beat in three",
      (72, 90, 114), "12/8", {"major": [TWELVE, TWELVE_QUICK], "minor": [TWELVE_MINOR, TWELVE_MINOR]},
      [
          track("drums", "Drums", [
              drums("Twelve eight, hi-hat", "the hi-hat on every triplet",
                    {"kick": "x.....x..o..", "snare": "...x.....x..", "hat": "xooxooxooxoo"}),
              drums("Twelve eight, ride", "the ride on every triplet",
                    {"kick": "x..o..x..o..", "snare": "...x.....x..", "ride": "xooxooxooxoo"}),
              drums("Side stick", "quiet, side stick on two and four",
                    {"kick": "o.....o.....", "rim": "...o.....o..", "hat": "-..-..-..-.."}),
              fill("Slow fill", "triplets down the toms",
                   {"kick": "x.....x.....", "snare": "...x..xxx...", "tomhi": ".........xx.", "floor": "...........x"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Root and fifth", "in long notes", "R:0:1:x 5:1:1:o 6:2:1:o 5:3:1:o"),
              line("Triplet walk", "root, third, fifth in triplets",
                   "R:0:0.66:x 3:0.667:0.33:- 5:1:1:o 6:2:0.66:o 5:2.667:0.33:- 3:3:1:o"),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-4),
          track("chords", "Organ", [
              chords("Held organ", "long chords", C_HELD),
              chords("Triplet chords", "the chord on every triplet, softly",
                     "C:0:0.3:o C:0.333:0.3:- C:0.667:0.3:- C:1:0.3:o C:1.333:0.3:- C:1.667:0.3:- C:2:0.3:o "
                     "C:2.333:0.3:- C:2.667:0.3:- C:3:0.3:o C:3.333:0.3:- C:3.667:0.3:-"),
              chords("On two and four", "chords on the backbeat", C_BACKBEAT),
          ], gm=16, own="organ", rng=R_KEYS, volume=-7, pan=-20),
          track("lead", "Guitar", [
              tune("Slow phrase", "long notes on the blues scale", "long"),
              tune("Answer", "a call, then an answer", "answer"),
              tune("Sparse", "a few long notes", "sparse"),
          ], gm=29, own="lead", rng=(55, 84), volume=0, pan=20),
      ], key=(7, "major"), scale={"major": "blues", "minor": "blues"}, lengths=(12, 24, 36),
      names={"Chorus": "Solo"}, group="Blues", feel="twelve eight")

JAZZ_MAJOR = "ii7 V7 Imaj7 Imaj7 ii7 V7 Imaj7 VI7"
JAZZ_TURN = "I6:2 vi7:2 ii7:2 V7:2 I6:2 vi7:2 ii7:2 V7:2 I6:2 I7:2 IV6:2 iv6:2 iii7:2 VI7:2 ii7:2 V7:2"
JAZZ_MINOR = "iiø V7 i7 i7 iv7 bVII7 bIIImaj7 V7"

genre("jazz", "Jazz", "swing: the ride cymbal, a walking bass, piano comping, a tenor saxophone",
      (100, 140, 220), "4/4", {"major": [JAZZ_MAJOR, JAZZ_TURN], "minor": [JAZZ_MINOR, "i7 iv7 iiø V7"]},
      [
          track("drums", "Drums", [
              drums("Swing ride", "the ride's swing, the hi-hat closed on two and four",
                    {"ride": "x..x.ox..x.o", "pedal": "...x.....x..", "kick": "g..g..g..g.."}),
              drums("Comping", "the ride's swing, with snare and kick answering",
                    {"ride": "x..x.ox..x.o", "pedal": "...x.....x..", "snare": "..g.....g..o", "kick": "g.....g..go."}),
              drums("Two feel", "quieter, the kick on one and three",
                    {"ride": "x..x.ox..x.o", "pedal": "...x.....x..", "kick": "o.....o....."}),
              fill("Jazz fill", "a triplet figure on snare and toms",
                   {"ride": "x...........", "snare": "..ox.ox.....", "tomhi": "......x.o...", "floor": ".........x.o"}),
          ], kit="BlondeBop"),
          track("bass", "Bass", [
              walk("Walking bass", "a note on every beat, leading into each chord"),
              line("Two feel", "root and fifth on one and three", B_HALF),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=32, own="electric-bass", rng=(28, 55), volume=-5, plays={"Verse": 1, "Chorus": 0}),
          track("chords", "Piano", [
              chords("Charleston", "rootless chords on one and the and of two", C_CHARLESTON),
              chords("Comping", "rootless chords, a different place each bar", C_COMP),
              chords("Held", "a long rootless chord for each", "Q:0:*:-"),
          ], gm=0, own="electric-piano", rng=(50, 76), volume=-8, pan=-25, sampled=["Salamander Grand Piano"]),
          track("lead", "Tenor saxophone", [
              tune("Head melody", "long notes, two-bar phrases", "long"),
              tune("Bebop line", "eighth notes", "busy"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=66, own="lead", rng=(52, 76), volume=-7, pan=20, plays={"Verse": 0, "Chorus": 1}),
      ], key=(5, "major"), swing=(0.62, 0.5), scale={"major": "major", "minor": "dorian"},
      names={"Verse": "Head", "Chorus": "Solos"}, feel="swing")

genre("jazz-waltz", "Jazz: waltz, three four", "a jazz waltz: three beats a bar, the ride swinging",
      (100, 132, 180), "3/4",
      {"major": ["ii7 V7 Imaj7 Imaj7 iii7 VI7 ii7 V7", "Imaj7 vi7 ii7 V7"],
       "minor": ["iiø V7 i7 i7 iv7 bVII7 bIIImaj7 V7", "i7 iv7 iiø V7"]},
      [
          track("drums", "Drums", [
              drums("Jazz waltz ride", "the ride's triplets, the hi-hat on two",
                    {"ride": "x..x.ox..", "pedal": "...x.....", "kick": "g........"}),
              drums("Waltz with comping", "snare answers on the third beat",
                    {"ride": "x..x.ox.o", "pedal": "...x..x..", "snare": "......g..", "kick": "o........"}),
              drums("Light", "only the ride and the hi-hat",
                    {"ride": "x..x..x..", "pedal": "...x..x.."}),
              fill("Waltz fill", "snare and toms on the last two beats",
                   {"ride": "x........", "snare": "...x.ox..", "tomhi": "......x..", "floor": ".......xo"}),
          ], kit="BlondeBop"),
          track("bass", "Bass", [
              line("One a bar", "a dotted half note on the root", "R:0:3:o"),
              line("Three beats", "root, fifth, and a step into the next chord", "R:0:1:x 5:1:1:o A:2:1:-"),
              line("Root and fifth", "root on one, fifth on three", "R:0:2:x 5:2:1:o"),
          ], gm=32, own="electric-bass", rng=(28, 55), volume=-5),
          track("chords", "Piano", [
              chords("On two and three", "rootless chords after the bass", "Q:1:1:- Q:2:1:-"),
              chords("Held", "a rootless chord for each bar", "Q:0:3:-"),
              chords("Comping", "a push on the and of two", "Q:0:1:o Q:1.5:1.5:-"),
          ], gm=0, own="electric-piano", rng=(50, 76), volume=-4, pan=-25),
          track("lead", "Flute", [
              tune("Waltz melody", "long notes, two-bar phrases", "waltz"),
              tune("Busier", "more notes", "waltz busy"),
              tune("Call and answer", "a call, then an answer", "waltz"),
          ], gm=73, own="lead", rng=(62, 88), volume=-5, pan=20),
      ], key=(2, "minor"), swing=(0.62, 0.5), scale={"major": "major", "minor": "dorian"},
      names={"Verse": "Head", "Chorus": "Solos"}, group="Jazz", feel="swing, in three")

genre("big-band", "Swing and big band", "a big band: walking bass, guitar on every beat, saxophones and brass",
      (130, 168, 220), "4/4", {"major": [JAZZ_TURN, "I6 I6 IV7 IV7 I6 VI7 ii7 V7"],
                               "minor": [JAZZ_MINOR, "i6 i6 iv7 iv7 i6 VI7 iiø V7"]},
      [
          track("drums", "Drums", [
              drums("Big band ride", "the ride's swing, feathered kick on every beat",
                    {"ride": "x..x.ox..x.o", "pedal": "...x.....x..", "kick": "-..-..-..-..", "snare": "..........g."}),
              drums("Backbeat swing", "snare on two and four",
                    {"ride": "x..x.ox..x.o", "snare": "...x.....x..", "kick": "o..o..o..o.."}),
              drums("Hi-hat swing", "quiet: the closed hi-hat swings",
                    {"hat": "x..x.ox..x.o", "kick": "-..-..-..-..", "rim": "...o.....o.."}),
              fill("Big band fill", "a setup for the band on snare and toms",
                   {"snare": "...x.ox.ox..", "tomlo": "..........xo", "kick": "x.....x....."}),
          ], kit="BlondeBop"),
          track("bass", "Bass", [
              walk("Walking bass", "a note on every beat"),
              line("Two feel", "root and fifth", B_HALF),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=32, own="electric-bass", rng=(28, 55), volume=1),
          track("chords", "Guitar", [
              chords("Four to the bar", "short chords on every beat", C_FREDDIE),
              chords("Charleston", "on one and the and of two", C_CHARLESTON),
              chords("Held", "a long chord for each", "S:0:*:-"),
          ], gm=26, own="pluck", rng=(48, 72), volume=-2, pan=-30),
          track("pad", "Saxophones", [
              chords("Held section chords", "the saxophones hold the chords", C_HELD),
              chords("Swell and push", "a chord on one, pushed on the and of three", "C:0:2:- C:2.5:1.5:o"),
              chords("Stabs", "short chords", C_STABS),
          ], gm=65, own="warm-pad", rng=(52, 76), volume=-8, pan=30),
          track("lead", "Trumpet", [
              tune("Shout melody", "long notes, two-bar phrases", "long"),
              tune("Swing line", "eighth notes", "busy"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=56, own="lead", rng=(58, 82), volume=-3, pan=10),
      ], key=(10, "major"), swing=(0.64, 0.5), names={"Verse": "Head", "Chorus": "Shout chorus"},
      group="Jazz", feel="swing")

# =====================================================================
# Funk, soul, gospel
# =====================================================================

genre("funk", "Funk", "sixteenth notes: a busy bass, scratching guitar, clavinet, brass stabs",
      (90, 104, 120), "4/4",
      {"minor": ["i9 i9 IV9 IV9", "i7 i7 i7 i7 iv7 iv7 bVII7 V7"],
       "major": ["I9 I9 IV9 I9", "I7 IV7 I7 V7"]},
      [
          track("drums", "Drums", [
              drums("Funk sixteenths", "ghost notes on the snare, sixteenth hi-hats",
                    {"kick": "x..x..x...x.....", "snare": "....x..g.g..x..g", "hat": "o-o-o-o-o-o-o-o-"}),
              drums("Open hat funk", "the hi-hat opens before the last beat",
                    {"kick": "x.x....x..x..x..", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o...",
                     "open": "..............o."}),
              drums("Syncopated", "kick off the beat, many ghost notes",
                    {"kick": "x......x.x......", "snare": "..g.x.gg.g.gx.g.", "hat": "o.o.o.o.o.o.o.o."}),
              fill("Funk fill", "sixteenths on the snare",
                   {"kick": "x..x..x.........", "snare": "....x..gxxoxxoxx", "hat": "o.o.o.o........."}),
          ], kit="BlondeBopHR"),
          track("bass", "Bass", [
              line("Funk line", "root, octave and seventh, with ghost notes", B_FUNK),
              line("Popping octaves", "the root and its octave", B_FUNK2),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=36, own="electric-bass", rng=(28, 57), volume=0),
          track("chords", "Guitar", [
              chords("Stabs", "short chords off the beat", C_FUNK_STAB),
              chords("Sixteenth scratch", "the chord in sixteenths, most of them ghosted", C_FUNK_16),
              chords("On two and four", "chords on the backbeat", C_BACKBEAT),
          ], gm=27, own="pluck", rng=(55, 76), volume=-2, pan=-35),
          track("pad", "Brass", [
              chords("Brass stabs", "short chords for the horns", C_STABS),
              chords("Held", "long brass chords", C_HELD),
              chords("Pushes", "a chord pushed on the and of four", "C:3.5:0.5:x"),
          ], gm=61, own="warm-pad", rng=R_BRASS, volume=-6, pan=30),
          track("lead", "Clavinet", [
              tune("Funky line", "syncopated notes", "syncopated"),
              tune("Busy", "eighth notes", "busy"),
              tune("Answer", "a call, then an answer", "answer"),
          ], gm=7, own="pluck", rng=(55, 79), volume=4, pan=15),
      ], key=(4, "minor"), swing=(0.54, 0.25), scale={"minor": "dorian", "major": "mixolydian"})

genre("soul", "Soul and R and B", "a laid-back groove, electric piano, strings, a soft alto saxophone",
      (66, 88, 110), "4/4",
      {"major": ["Imaj7 vi7 ii7 V7", "IVmaj7 iii7 vi7 V7", "I iii IV V"],
       "minor": ["i7 iv7 bVImaj7 V7", "i7 bVII7 bVImaj7 V7"]},
      [
          track("drums", "Drums", [
              drums("Soul groove", "a relaxed backbeat",
                    {"kick": "x......xx.......", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o.o."}),
              drums("Snare on every beat", "a sixties soul beat, with tambourine",
                    {"kick": "x.x.....x.x.....", "snare": "x...x...x...x...", "tamb": "....x.......x...",
                     "hat": "o.o.o.o.o.o.o.o."}),
              drums("Slow jam", "a spacious kick and sixteenth hi-hats",
                    {"kick": "x.........x..x..", "snare": "....x.......x...", "hat": "o-o-o-o-o-o-o-o-"}),
              fill("Soul fill", "snare and toms",
                   {"kick": "x.......x.......", "snare": "....x...g.x.x...", "tomhi": "............xo..",
                    "tomlo": "..............xo"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Soul line", "root, with a step into the next chord", B_SOUL),
              line("Pushing", "the root, leaning into the next chord", B_POP_PUSH),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-1),
          track("chords", "Electric piano", [
              chords("Laid back", "the chord on one, pushed on the and of two", C_SOUL_EP),
              chords("Quarter notes", "the chord on every beat", C_QUARTERS),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=4, own="electric-piano", rng=R_KEYS, volume=-3, pan=-20),
          track("pad", "Strings", [
              chords("Held strings", "long chords", C_HELD),
          ], gm=48, own="warm-pad", rng=R_STRINGS, volume=-7, pan=25),
          track("lead", "Alto saxophone", [
              tune("Soulful melody", "long notes", "long"),
              tune("Answer", "a call, then an answer", "answer"),
              tune("Busier", "eighth notes", "busy"),
          ], gm=65, own="lead", rng=(56, 80), volume=2, pan=10),
      ], key=(3, "major"), swing=(0.56, 0.25), scale={"major": "pentatonic", "minor": "minor pentatonic"})

genre("soul-68", "Soul: ballad, six eight", "a slow ballad in six eight, as in the fifties and sixties",
      (60, 72, 90), "6/8", {"major": ["I vi IV V", "I iii IV V"], "minor": ["i bVI iv V", "i iv bVI V"]},
      [
          track("drums", "Drums", [
              drums("Six eight", "the hi-hat on every eighth note, snare on the fourth",
                    {"hat": "xooxoo", "kick": "x.....", "snare": "...x.."}),
              drums("Six eight, ride", "the ride on every eighth",
                    {"ride": "xooxoo", "kick": "x..o..", "snare": "...x.."}),
              drums("Soft", "side stick and a quiet hi-hat",
                    {"rim": "...o..", "hat": "-.--.-", "kick": "o....."}),
              fill("Ballad fill", "sixteenths on the snare and toms",
                   {"snare": "x.....xx.x..", "tomhi": "..........x.", "floor": "...........x"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Root and fifth", "in dotted quarter notes", B_68),
              line("Held roots", "one long note for each chord", B_ROOTS),
              line("Walking up", "root, third, fifth", "R:0:1:x 3:1:0.5:- 5:1.5:1.5:o"),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-2),
          track("chords", "Piano", [
              chords("Six eight chords", "the chord on every eighth note", C_68_PULSE),
              arp("Broken chords", "the chord one note at a time", A_68),
              chords("Held", "a long chord for each", C_68),
          ], gm=0, own="electric-piano", rng=R_KEYS, volume=-6, pan=-20, sampled=["Salamander Grand Piano"]),
          track("pad", "Choir", [
              chords("Oohs", "a choir holding the chords", C_HELD),
          ], gm=53, own="warm-pad", rng=(55, 76), volume=-9, pan=25),
          track("lead", "Saxophone", [
              tune("Ballad melody", "long notes", "six eight"),
              tune("Answer", "a call, then an answer", "waltz"),
              tune("Busier", "more notes", "waltz busy"),
          ], gm=66, own="lead", rng=(52, 76), volume=-4, pan=10),
      ], key=(7, "major"), group="Soul and R and B", feel="six eight")

genre("gospel", "Gospel", "a church shuffle: piano, Hammond organ, choir, tambourine",
      (76, 100, 130), "4/4",
      {"major": ["I IV:2 I:2 vi ii7:2 V7:2", "IV V iii vi ii7 V7 I I7", "I I7 IV iv I vi ii7 V7"],
       "minor": ["i iv bVII bIII bVI iiø V7 i", "i7 iv7 i7 V7"]},
      [
          track("drums", "Drums", [
              drums("Gospel shuffle", "a shuffle with a strong backbeat",
                    {"kick": "x.....x..x..", "snare": "...x.....x..", "hat": "x.ox.ox.ox.o"}),
              drums("Tambourine shuffle", "the tambourine shuffles",
                    {"kick": "x.....x.....", "snare": "...x.....x..", "tamb": "x.ox.ox.ox.o"}),
              drums("Praise", "the kick on every beat, ghost notes on the snare",
                    {"kick": "x..x..x..x..", "snare": "..gx.g..gx.g", "hat": "x.ox.ox.ox.o"}),
              fill("Gospel fill", "triplets down the toms",
                   {"kick": "x.....", "snare": "...x........", "tomhi": "......xox...", "floor": ".........xox"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Walking up", "root, then a walk into the next chord", B_GOSPEL),
              line("Shuffle", "root and fifth in a shuffle", B_SHUFFLE_ROOT),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-2),
          track("chords", "Piano", [
              chords("Church chords", "full chords with a push", C_GOSPEL),
              chords("Shuffle chords", "the chord in a shuffle", C_SHUFFLE),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=0, own="electric-piano", rng=R_KEYS, volume=-6, pan=-20, sampled=["Salamander Grand Piano"]),
          track("pad", "Organ", [
              chords("Held organ", "long organ chords", C_HELD),
          ], gm=16, own="organ", rng=R_PAD, volume=-11, pan=25),
          track("lead", "Choir", [
              tune("Choir melody", "long notes", "long"),
              tune("Call and answer", "a call, then an answer", "answer"),
              tune("Busier", "more notes", "busy"),
          ], gm=52, own="warm-pad", rng=(57, 77), volume=2),
      ], key=(8, "major"), swing=(2 / 3, 0.5), scale={"major": "pentatonic", "minor": "minor pentatonic"},
      feel="shuffle")

genre("gospel-128", "Gospel: ballad, twelve eight", "a slow gospel ballad: every beat in three",
      (75, 96, 120), "12/8", {"major": ["I IV I V", "IV V iii vi ii7 V7 I I"], "minor": ["i iv i V7", "bVI bVII i i"]},
      [
          track("drums", "Drums", [
              drums("Twelve eight", "the hi-hat on every triplet",
                    {"kick": "x.....x.....", "snare": "...x.....x..", "hat": "xooxooxooxoo"}),
              drums("With tambourine", "the tambourine on every triplet",
                    {"kick": "x.....x.....", "snare": "...x.....x..", "tamb": "x-ox-ox-ox-o"}),
              drums("Soft", "side stick, the ride on the beat",
                    {"kick": "o.....o.....", "rim": "...o.....o..", "ride": "o..o..o..o.."}),
              fill("Ballad fill", "triplets down the toms",
                   {"snare": "...x..xxx...", "tomhi": ".........xx.", "floor": "...........x", "kick": "x....."}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Root and fifth", "long notes", "R:0:2:x 5:2:2:o"),
              line("Triplet walk", "root, third, fifth",
                   "R:0:1:x 3:1:0.667:o 5:1.667:0.333:- 6:2:1:o A:3:1:-"),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-2),
          track("chords", "Piano", [
              chords("Triplet chords", "the chord on every triplet",
                     "C:0:0.3:o C:0.333:0.3:- C:0.667:0.3:- C:1:0.3:o C:1.333:0.3:- C:1.667:0.3:- C:2:0.3:o "
                     "C:2.333:0.3:- C:2.667:0.3:- C:3:0.3:o C:3.333:0.3:- C:3.667:0.3:-"),
              chords("Held", "a long chord for each", C_HELD),
              chords("On the beat", "the chord on every beat", C_QUARTERS),
          ], gm=0, own="electric-piano", rng=R_KEYS, volume=-1, pan=-20, sampled=["Salamander Grand Piano"]),
          track("pad", "Organ", [
              chords("Held organ", "long organ chords", C_HELD),
          ], gm=16, own="organ", rng=R_PAD, volume=-11, pan=25),
          track("lead", "Choir", [
              tune("Choir melody", "long notes", "sparse"),
              tune("Call and answer", "a call, then an answer", "answer"),
              tune("Busier", "more notes", "long"),
          ], gm=52, own="warm-pad", rng=(57, 77), volume=0),
      ], key=(3, "major"), scale={"major": "pentatonic", "minor": "minor pentatonic"}, group="Gospel",
      feel="twelve eight")

# =====================================================================
# Country, bluegrass, folk
# =====================================================================

genre("country", "Country", "a train beat or two-beat, acoustic guitar strumming, fiddle",
      (96, 120, 160), "4/4", {"major": ["I I IV I V V I I", "I V vi IV", "IV I V I"], "minor": ["i bVII bVI V", "i iv bVII bIII"]},
      [
          track("drums", "Drums", [
              drums("Two-beat", "kick on one and three, side stick on two and four",
                    {"kick": "x.......x.......", "rim": "....x.......x..."}),
              drums("Train beat", "eighth notes on the snare, accents on two and four",
                    {"kick": "x.......x.......", "snare": "g.g.x.g.g.g.x.g."}),
              drums("Country rock", "a backbeat on the snare",
                    {"kick": "x.......x.x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o.o."}),
              fill("Country fill", "snare sixteenths",
                   {"kick": "x.......x.......", "snare": "....x...x.xxoxxx"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Root and fifth", "root on one, the fifth below on three", B_ROOT_FIFTH),
              line("Walk-ups", "root and fifth, a step into the next chord", "R:0:1:x 5_:2:1:o A:3:1:-"),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-3),
          track("chords", "Acoustic guitar", [
              chords("Boom-chick", "the chord on two and four, after the bass", C_BOOM_CHICK),
              chords("Strumming", "down and up strokes", C_STRUM),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=25, own="pluck", rng=R_GUITAR, volume=-3, pan=-30),
          track("pad", "Piano", [
              chords("Held piano", "long chords", C_HALF),
          ], gm=3, own="electric-piano", rng=R_KEYS, volume=-10, pan=20),
          track("lead", "Fiddle", [
              tune("Fiddle melody", "long notes", "long"),
              tune("Fiddle tune", "eighth notes", "busy"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=110, own="lead", rng=(62, 88), volume=-4, pan=25),
      ], key=(7, "major"), scale={"major": "pentatonic", "minor": "minor pentatonic"})

genre("country-waltz", "Country: waltz, three four", "a country waltz: bass on one, chords on two and three",
      (84, 104, 132), "3/4", {"major": ["I I IV IV V V I I", "I IV I V"], "minor": ["i i iv iv V V i i", "i iv V i"]},
      [
          track("drums", "Drums", [
              drums("Waltz", "kick on one, snare softly on two and three",
                    {"kick": "x.....", "snare": "..-.-.", "hat": "o.o.o."}),
              drums("Side stick waltz", "side stick on two and three",
                    {"kick": "x.....", "rim": "..o.o."}),
              drums("On the ride", "the ride on every beat",
                    {"kick": "x.....", "ride": "o.o.o.", "snare": "....-."}),
              fill("Waltz fill", "snare and toms", {"snare": "x.xx..", "tomhi": "....x.", "floor": ".....x"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Oom", "the root on one", B_WALTZ),
              line("Root, then fifth", "root one bar, the fifth below the next", B_WALTZ_FIFTH),
              line("Walking", "root, third, fifth", "R:0:1:x 3:1:1:- 5:2:1:-"),
          ], gm=32, own="electric-bass", rng=R_BASS, volume=-6),
          track("chords", "Acoustic guitar", [
              chords("Pah-pah", "the chord on two and three", C_OOM_PAH),
              arp("Picking", "the chord one note at a time", A_WALTZ),
              chords("Held", "a chord for each bar", C_WALTZ_HELD),
          ], gm=25, own="pluck", rng=R_GUITAR, volume=-4, pan=-30),
          track("lead", "Fiddle", [
              tune("Waltz melody", "long notes", "waltz"),
              tune("Busier", "more notes", "waltz busy"),
              tune("Call and answer", "a call, then an answer", "waltz"),
          ], gm=110, own="lead", rng=(62, 88), volume=-9, pan=25),
      ], key=(2, "major"), scale={"major": "major", "minor": "harmonic minor"}, group="Country")

genre("bluegrass", "Bluegrass", "no drums, as bluegrass has none: upright bass, guitar, banjo rolls, fiddle",
      (130, 160, 200), "4/4", {"major": ["I I IV I I I V I", "I IV I V"], "minor": ["i i bVII bVII i i V i", "i bVII bVI V"]},
      [
          track("bass", "Upright bass", [
              line("Root and fifth", "root on one, the fifth below on three", B_ROOT_FIFTH),
              line("Walk-ups", "with a step into the next chord", "R:0:1:x 5_:2:1:o A:3:1:-"),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=32, own="electric-bass", rng=R_BASS, volume=-1),
          track("chords", "Guitar", [
              chords("Boom-chick", "the chord on two and four", C_BOOM_CHICK),
              chords("Strumming", "down and up strokes", C_STRUM),
              chords("Chop", "short chords on two and four", C_BACKBEAT),
          ], gm=25, own="pluck", rng=R_GUITAR, volume=-3, pan=-25),
          track("arp", "Banjo", [
              arp("Forward roll", "three fingers rolling over the strings", A_ROLL),
              arp("Backward roll", "the roll the other way", A_ROLL2),
              arp("Picking", "the chord one note at a time", A_TRAVIS),
          ], gm=105, own="pluck", rng=(55, 79), volume=-2, pan=30),
          track("lead", "Fiddle", [
              tune("Fiddle tune", "eighth notes", "busy"),
              tune("Slower melody", "long notes", "long"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=110, own="lead", rng=(62, 88), volume=0, pan=10),
      ], key=(7, "major"), scale={"major": "pentatonic", "minor": "minor pentatonic"},
      group="Bluegrass and folk", feel="two-beat, cut time")

genre("folk", "Folk", "cajon and shakers, fingerpicked guitar, a flute",
      (76, 96, 120), "4/4", {"major": ["I IV I V", "vi IV I V", "I V vi IV"], "minor": ["i bVII bVI bVII", "i iv bVI V"]},
      [
          track("drums", "Percussion", [
              drums("Cajon and shaker", "cajon low on one and three, slap on two and four",
                    {"kick": "x.......x.......", "snare": "....o.......o...", "shaker": "-.-.-.-.-.-.-.-."}),
              drums("Stomp and clap", "a foot on every beat, claps on two and four",
                    {"stomp": "x...x...x...x...", "clap": "....x.......x..."}),
              drums("Tambourine", "the tambourine off the beat",
                    {"kick": "x.......x.......", "tamb": "..o...o...o...o."}),
              fill("Folk fill", "the cajon rolling", {"kick": "x.......x.x.....", "snare": "....o.....o.oooo"}),
          ], kit="busk", plays={"Verse": 0, "Chorus": 1}),
          track("bass", "Bass", [
              line("Held roots", "one long note for each chord", B_ROOTS),
              line("Root and fifth", "root on one, fifth on three", B_HALF),
              line("Walk-ups", "with a step into the next chord", "R:0:2:o 5_:2:1:- A:3:1:-"),
          ], gm=32, own="electric-bass", rng=R_BASS, volume=3),
          track("chords", "Guitar", [
              arp("Fingerpicking", "the thumb on the bass, fingers above", A_TRAVIS),
              chords("Strumming", "down and up strokes", C_STRUM),
              arp("Slow picking", "one note a beat", A_BALLAD),
          ], gm=25, own="pluck", rng=(45, 79), volume=-2, pan=-20),
          track("lead", "Flute", [
              tune("Folk melody", "long notes", "long"),
              tune("Dance tune", "eighth notes", "busy"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=73, own="lead", rng=(62, 88), volume=1, pan=20),
      ], key=(2, "major"), scale={"major": "major", "minor": "dorian"}, group="Bluegrass and folk")

# =====================================================================
# Latin, reggae
# =====================================================================

genre("salsa", "Latin: salsa", "the clave, congas and cowbell, the tumbao bass, a piano montuno, brass",
      (160, 184, 210), "4/4", {"major": ["I IV V7 IV", "ii7 V7 ii7 V7"], "minor": ["i iv V7 i", "i bVII bVI V7"]},
      [
          track("drums", "Percussion", [
              drums("Two-three clave and congas", "the son clave starting on its two side, the conga tumbao",
                    {"claves": "..x.x...|x..x..x.", "conga_mute": "..o.....", "conga_lo": "......oo",
                     "cowbell": "x.o.x.o."}),
              drums("Three-two clave and cowbell", "the clave starting on its three side, the bongo bell",
                    {"claves": "x..x..x.|..x.x...", "conga_mute": "..o.....", "conga_lo": "......oo",
                     "cowbell": "x.ooo.oo", "shaker": "oooooooo"}),
              drums("Shaker and congas", "lighter: congas and shakers",
                    {"conga_mute": "..o.....", "conga_lo": "......oo", "shaker": "x-o-x-o-",
                     "claves": "..x.x...|x..x..x."}),
              fill("Conga fill", "the congas rolling into the next part",
                   {"conga_hi": "....xoxo", "conga_lo": "x.x.....", "claves": "..x.x..."}),
          ], kit="busk"),
          track("bass", "Bass", [
              line("Tumbao", "the bass pushes ahead: the fifth on the and of two, the root on four", B_TUMBAO),
              line("Tumbao with a root", "the root on one as well", B_TUMBAO2),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=32, own="electric-bass", rng=R_BASS, volume=-1),
          track("chords", "Piano", [
              arp("Montuno", "the piano's repeating two-bar pattern, in octaves", A_MONTUNO),
              chords("On the clave", "chords where the clave plays", "C:1:0.5:o C:2:0.5:o|C:0:0.5:o C:1.5:0.5:o C:3:0.5:o"),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=0, own="electric-piano", rng=(55, 84), volume=-3, pan=-25, sampled=["Salamander Grand Piano"]),
          track("pad", "Brass", [
              chords("Mambo stabs", "short brass chords", C_STABS),
              chords("Held", "long brass chords", C_HELD),
              chords("Pushes", "pushed on the and of four", "C:3.5:0.5:x"),
          ], gm=61, own="warm-pad", rng=R_BRASS, volume=-5, pan=30),
          track("lead", "Trumpet", [
              tune("Trumpet melody", "long notes", "long"),
              tune("Busier", "eighth notes", "busy"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=56, own="lead", rng=(60, 82), volume=-2, pan=10),
      ], key=(9, "minor"), scale={"major": "major", "minor": "harmonic minor"}, group="Latin", feel="clave")

genre("bossa", "Latin: bossa nova", "soft and straight: side stick, nylon guitar, a flute, rich chords",
      (110, 132, 150), "4/4",
      {"major": ["Imaj7 Imaj7 II7 II7 ii7 V7 Imaj7 Imaj7", "Imaj7 vi7 ii7 V7", "ii7 V7 Imaj7 VI7"],
       "minor": ["i7 i7 iv7 iv7 iiø V7 i7 i7", "i7 iv7 bVII7 bIIImaj7"]},
      [
          track("drums", "Drums", [
              drums("Bossa nova", "the side stick's two-bar pattern, a soft kick, eighth hi-hats",
                    {"rim": "x..x..x.|..x..x..", "kick": "x..xx..x", "hat": "--------"}),
              drums("Bossa with shaker", "a shaker instead of the hi-hat",
                    {"rim": "x..x..x.|..x..x..", "kick": "x..xx..x", "shaker": "o-o-o-o-o-o-o-o-"}),
              drums("Samba feel", "busier, sixteenth hi-hats",
                    {"kick": "x..xx..xx..xx..x", "hat": "o-o-o-o-o-o-o-o-", "rim": "x.x..x.x..x.x..x"}),
              fill("Bossa fill", "soft toms", {"kick": "x..x....", "tomhi": "....o.o.", "tomlo": ".....o.o"}),
          ], kit="BlondeBop"),
          track("bass", "Bass", [
              line("Bossa bass", "root and the fifth below, long and short", B_BOSSA),
              line("Root and fifth", "root on one, fifth on three", B_HALF),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=32, own="electric-bass", rng=R_BASS, volume=2),
          track("chords", "Nylon guitar", [
              chords("Bossa comping", "the guitar's two-bar pattern", C_BOSSA),
              chords("Half notes", "the chord on one and three", C_HALF),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=24, own="pluck", rng=(48, 74), volume=0, pan=-25),
          track("pad", "Strings", [
              chords("Held strings", "soft long chords", C_HELD),
          ], gm=49, own="warm-pad", rng=R_STRINGS, volume=-10, pan=25),
          track("lead", "Flute", [
              tune("Bossa melody", "long notes", "long"),
              tune("Syncopated", "notes off the beat", "syncopated"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=73, own="lead", rng=(62, 88), volume=-1, pan=15),
      ], key=(2, "major"), group="Latin")

genre("cumbia", "Latin: cumbia", "the guiro scraping, congas, a bass on one and three, accordion",
      (80, 92, 110), "4/4", {"minor": ["i i V7 V7", "i iv V7 i"], "major": ["I I V7 V7", "I IV V7 I"]},
      [
          track("drums", "Percussion", [
              drums("Cumbia", "the guiro's long-short-short, congas, cajon on one and three",
                    {"guiro": "x.xxx.xxx.xxx.xx", "conga_mute": "..o.......o.....", "conga_lo": "......o.......o.",
                     "kick": "x.......x......."}),
              drums("With cowbell", "a cowbell off the beat",
                    {"guiro": "x.xxx.xxx.xxx.xx", "cowbell": "..o...o...o...o.", "kick": "x.......x.......",
                     "conga_lo": "......o.......o."}),
              drums("Four on the floor", "the cajon on every beat",
                    {"guiro": "x.xxx.xxx.xxx.xx", "kick": "x...x...x...x...", "conga_mute": "..o...o...o...o."}),
              fill("Cumbia fill", "congas rolling",
                   {"conga_hi": "........xoxoxoxo", "conga_lo": "x...x...........", "guiro": "x.xxx.xx........"}),
          ], kit="busk"),
          track("bass", "Bass", [
              line("Cumbia bass", "root and the fifth below, a turn at the end", B_CUMBIA),
              line("Root and fifth", "on one and three", "R:0:1:x 5_:2:1:x"),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=33, own="electric-bass", rng=R_BASS, volume=-2),
          track("chords", "Guitar", [
              chords("Off the beat", "short chords on the and of each beat", C_SKANK_8),
              chords("Strumming", "down and up strokes", C_STRUM),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=25, own="pluck", rng=R_GUITAR, volume=-1, pan=-25),
          track("lead", "Accordion", [
              tune("Accordion melody", "eighth notes", "busy"),
              tune("Slower", "long notes", "long"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], gm=21, own="organ", rng=(60, 84), volume=-5, pan=20, plays={"Verse": 1, "Chorus": 0}),
      ], key=(9, "minor"), scale={"major": "major", "minor": "harmonic minor"}, group="Latin")

genre("reggaeton", "Latin: reggaeton", "the dembow beat, a deep synth bass, plucked chords",
      (84, 94, 104), "4/4", {"minor": ["i bVI bIII bVII", "i iv bVI bVII"], "major": ["vi IV I V", "I V vi IV"]},
      [
          track("drums", "Drums", [
              drums("Dembow", "the kick on every beat, the snare's boom-ch-boom-chick",
                    {"kick": "x...x...x...x...", "snare": "...x..x....x..x.", "hat": "o.o.o.o.o.o.o.o."}),
              drums("Dembow with claps", "claps with the snare, an open hi-hat",
                    {"kick": "x...x...x...x...", "clap": "...x..x....x..x.", "open": "..o...o...o...o."}),
              drums("Half-time", "sparse, for a quiet part",
                    {"kick": "x.......x.......", "snare": "...x..x.........", "hat": "o.o.o.o.o.o.o.o."}),
              fill("Dembow roll", "the snare rolling", {"kick": "x...x...x.......", "snare": "...x..x.xxxxxxxx"}),
          ], kit=None),
          track("bass", "Synth bass", [
              line("Dembow bass", "with the kick", B_DEMBOW),
              line("Long notes", "held, sliding", B_808),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], own="synth-bass", rng=(28, 52), volume=1),
          track("chords", "Pluck", [
              chords("Dembow chords", "the chord with the beat", C_REGGAETON),
              chords("Half notes", "the chord on one and three", C_HALF),
              chords("Held", "a long chord for each", C_HELD),
          ], own="pluck", rng=R_KEYS, volume=2, pan=-20),
          track("pad", "Pad", [chords("Held pad", "long chords", C_HELD)], own="warm-pad", rng=R_PAD, volume=-8, pan=20),
          track("lead", "Lead", [
              tune("Hook", "syncopated", "syncopated"),
              tune("Simple", "long notes", "long"),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], own="lead", rng=R_LEAD, volume=-5),
      ], key=(1, "minor"), scale={"minor": "minor", "major": "major"}, group="Latin", feel="dembow")

genre("reggae", "Reggae", "the one drop, a deep bass, guitar skank on two and four, organ bubble",
      (64, 76, 92), "4/4", {"major": ["I IV I IV", "I V vi IV", "IV V I I"], "minor": ["i iv i iv", "i bVII i bVII", "i bVI bVII i"]},
      [
          track("drums", "Drums", [
              drums("One drop", "kick and side stick together on three, nothing on one",
                    {"kick": "......x.....", "rim": "......x.....", "hat": "x.ox.ox.ox.o"}),
              drums("Rockers", "kick on one and three, snare on three",
                    {"kick": "x.....x.....", "snare": "......x.....", "hat": "x.ox.ox.ox.o"}),
              drums("Steppers", "the kick on every beat",
                    {"kick": "x..x..x..x..", "snare": "......x.....", "hat": "..o..o..o..o"}),
              fill("Reggae fill", "toms in triplets",
                   {"kick": "......x.....", "tomhi": "......xo....", "floor": ".........xox"}),
          ], kit="BlackPearl"),
          track("bass", "Bass", [
              line("Reggae bass", "a melodic line that leaves beat one open", B_REGGAE),
              line("Heavy", "fewer notes, deep", B_REGGAE2),
              line("Steppers", "on every beat", B_STEPPER),
          ], gm=33, own="electric-bass", rng=(28, 52), volume=-6),
          track("chords", "Guitar", [
              chords("Skank", "short chords on two and four", C_SKANK),
              chords("Skank on every and", "short chords off the beat", C_SKANK_8),
              chords("Held", "a long chord for each", C_HELD),
          ], gm=28, own="pluck", rng=(55, 76), volume=-4, pan=-30),
          track("pad", "Organ", [
              chords("Bubble", "the organ's bouncing off-beat chords", C_BUBBLE),
              chords("Held organ", "long chords", C_HELD),
          ], gm=16, own="organ", rng=(52, 76), volume=-3, pan=30, plays={"Verse": 0, "Chorus": 0, "Intro": 1, "Outro": 1}),
          track("lead", "Trombone", [
              tune("Horn line", "long notes", "long"),
              tune("Call and answer", "a call, then an answer", "answer"),
              tune("Busier", "eighth notes", "busy"),
          ], gm=57, own="lead", rng=(48, 72), volume=-4, pan=15),
      ], key=(9, "minor"), swing=(0.6, 0.5), scale={"major": "pentatonic", "minor": "minor pentatonic"},
      feel="one drop")

# =====================================================================
# Hip hop, electronic, ambient
# =====================================================================

genre("hip-hop", "Hip hop", "boom bap: a swung beat, electric piano chords, a deep bass",
      (78, 90, 100), "4/4", {"minor": ["i7 iv7", "i7 bVImaj7 iv7 V7", "i9 bVII7 bVImaj7 V7"],
                             "major": ["IVmaj7 iii7 ii7 Imaj7", "Imaj7 vi7 ii7 V7"]},
      [
          track("drums", "Drums", [
              drums("Boom bap", "kick, snare on two and four, swung hi-hats",
                    {"kick": "x......x..x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o.o."}),
              drums("Laid back", "an open hi-hat before the last beat",
                    {"kick": "x..x......x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o...",
                     "open": "..............o."}),
              drums("Sparse", "side stick, few notes",
                    {"kick": "x.........xx....", "rim": "....x.......x...", "hat": "-.-.-.-.-.-.-.-."}),
              fill("Hip hop fill", "a quick snare at the end",
                   {"kick": "x......x..x.....", "snare": "....x.......x.xx", "hat": "o.o.o.o.o.o....."}),
          ], kit=None),
          track("bass", "Bass", [
              line("Deep bass", "long notes with the kick", B_808),
              line("Following the kick", "root with the kick", B_POP),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], gm=32, own="synth-bass", rng=(28, 52), volume=-1),
          track("chords", "Electric piano", [
              chords("Laid back chords", "pushed, with space", C_DEEP),
              chords("Held", "a long chord for each", C_HELD),
              chords("Half notes", "on one and three", C_HALF),
          ], gm=4, own="electric-piano", rng=(52, 76), volume=-5, pan=-15),
          track("lead", "Vibraphone", [
              tune("Sample-like phrase", "a short phrase, again and again", "answer"),
              tune("Long notes", "long notes", "long"),
              tune("Busier", "eighth notes", "busy"),
          ], gm=11, own="bells", rng=(60, 84), volume=-4, pan=20),
      ], key=(5, "minor"), swing=(0.6, 0.25), scale={"minor": "minor pentatonic", "major": "pentatonic"})

genre("trap", "Hip hop: trap", "half time: rolling hi-hats, a long deep bass, dark pads",
      (130, 140, 160), "4/4", {"minor": ["i bVI bVII i", "i iv bVI V"], "major": ["vi IV I V"]},
      [
          track("drums", "Drums", [
              drums("Trap", "snare on three, hi-hats with rolls",
                    {"kick": "x......x..x.....", "snare": "........x.......",
                     "hat": "x.x.x.x.x.x.xxxxx.x.x.x.x.x.x.x."}),
              drums("Trap with claps", "claps on three, faster hi-hat rolls",
                    {"kick": "x.....x...x...x.", "clap": "........x.......",
                     "hat": "x.x.x.x.x.x.x.x.x.x.x.x.xxxxxxxx"}),
              drums("Sparse", "the hi-hat on the beat",
                    {"kick": "x..........x....", "snare": "........x.......", "hat": "x...x...x...x..."}),
              fill("Trap roll", "the hi-hats and snare rolling",
                   {"kick": "x...............", "snare": "........x...x.xx", "hat": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}),
          ], kit=None),
          track("bass", "Bass", [
              line("Long bass", "long, deep notes", B_808_SLIDE),
              line("With the kick", "deep notes with the kick", B_808),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], own="synth-bass", rng=(24, 48), volume=3),
          track("pad", "Pad", [
              chords("Dark pad", "long chords", C_TRAP),
          ], own="warm-pad", rng=(48, 72), volume=-5, pan=-15, plays={"Intro": 0, "Verse": 0, "Chorus": 0, "Outro": 0}),
          track("lead", "Bells", [
              tune("Bell melody", "a short phrase", "answer"),
              tune("Long notes", "long notes", "long"),
              tune("Busier", "eighth notes", "busy"),
          ], own="bells", rng=(60, 88), volume=-6, pan=20, plays={"Intro": 0, "Verse": 0, "Chorus": 2}),
      ], key=(11, "minor"), scale={"minor": "harmonic minor", "major": "major"}, group="Hip hop", feel="half time")

genre("house", "Electronic: house", "four on the floor, off-beat bass and hi-hats, stabbed chords",
      (118, 124, 130), "4/4", {"minor": ["i9 iv9", "i bVII bVI bVII", "i7 i7 iv7 iv7"], "major": ["IVmaj7 V7 iii7 vi7", "ii7 V7 Imaj7 Imaj7"]},
      [
          track("drums", "Drums", [
              drums("Four on the floor", "kick on every beat, claps on two and four, open hi-hat off the beat",
                    {"kick": "x...x...x...x...", "clap": "....x.......x...", "open": "..o...o...o...o."}),
              drums("With sixteenths", "a sixteenth hi-hat as well",
                    {"kick": "x...x...x...x...", "clap": "....x.......x...", "open": "..o...o...o...o.",
                     "hat": "-.-.-.-.-.-.-.-."}),
              drums("Shaker groove", "a shaker and side stick",
                    {"kick": "x...x...x...x...", "shaker": "o-xoo-xoo-xoo-xo", "rim": "......x....x...."}),
              fill("Build-up", "the snare rolling louder",
                   {"kick": "x...x...x.......", "snare": "gg--oo--xxxxXXXX"}),
          ], kit=None),
          track("bass", "Synth bass", [
              line("Off-beat bass", "on the and of every beat", B_OFFBEAT),
              line("Octaves", "root and octave in eighths", B_OCTAVES),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], own="synth-bass", rng=(28, 52), volume=0),
          track("chords", "Chord stabs", [
              chords("Stabs", "short chords off the beat", C_HOUSE),
              chords("Held", "long chords", C_HELD),
              chords("Pulsing", "eighth notes", C_EIGHTHS),
          ], own="electric-piano", rng=R_KEYS, volume=-3, pan=-15),
          track("pad", "Pad", [chords("Held pad", "long chords", C_HELD)], own="warm-pad", rng=R_PAD, volume=-7, pan=20),
          track("lead", "Pluck", [
              arp("Arpeggio", "the chord in sixteenths", A_SIXTEENTHS),
              tune("Hook", "syncopated", "syncopated"),
              arp("Plucked pattern", "a few notes of the chord", A_PLUCK),
          ], own="pluck", rng=(60, 84), volume=-4, pan=15),
      ], key=(9, "minor"), group="Electronic and dance")

genre("techno", "Electronic: techno", "driving and minimal: a kick on every beat, a rolling bass",
      (124, 132, 145), "4/4", {"minor": ["i i i i", "i i bVII bVII"], "major": ["I I bVII bVII"]},
      [
          track("drums", "Drums", [
              drums("Driving", "kick on every beat, closed hi-hat off the beat",
                    {"kick": "x...x...x...x...", "hat": "..x...x...x...x.", "rim": "......x.......x."}),
              drums("Rolling", "sixteenth hi-hats, claps on two and four",
                    {"kick": "x...x...x...x...", "hat": "-o-x-o-x-o-x-o-x", "clap": "....x.......x..."}),
              drums("Minimal", "a side stick off the beat and a shaker",
                    {"kick": "x...x...x...x...", "rim": "...x......x..x..", "shaker": "o-o-o-o-o-o-o-o-"}),
              fill("Break", "the kick stops, the snare rolls",
                   {"kick": "x...x...x.......", "snare": "........xxxxxxxx"}),
          ], kit=None),
          track("bass", "Synth bass", [
              line("Rolling bass", "three sixteenths after each kick", B_ROLLING),
              line("Off-beat bass", "on the and of every beat", B_OFFBEAT),
              line("Pulse", "short notes on the beat", B_PULSE),
          ], own="synth-bass", rng=(28, 50), volume=5),
          track("pad", "Pad", [chords("Held pad", "long chords", C_HELD)], own="warm-pad", rng=R_PAD, volume=-6, pan=-20),
          track("lead", "Lead", [
              arp("Sequence", "the chord in sixteenths", A_SIXTEENTHS),
              arp("Plucked pattern", "a few notes of the chord", A_PLUCK),
              tune("Hook", "syncopated", "syncopated"),
          ], own="lead", rng=(60, 84), volume=-3, pan=15),
      ], key=(4, "minor"), group="Electronic and dance")

genre("dnb", "Electronic: drum and bass", "fast breakbeats, a deep long bass, a pad",
      (160, 174, 180), "4/4", {"minor": ["i i bVI bVII", "i9 iv9", "i bIII bVII iv"], "major": ["vi IV I V"]},
      [
          track("drums", "Drums", [
              drums("Two-step", "kick on one and the and of three, snare on two and four",
                    {"kick": "x.........x.....", "snare": "....x.......x...", "hat": "o.o.o.o.o.o.o.o."}),
              drums("Breakbeat", "a busy break with ghost notes, on the ride",
                    {"kick": "x.x.......xx....", "snare": "....x..g.g..x..g", "ride": "o.o.o.o.o.o.o.o."}),
              drums("Half-time", "snare only on three",
                    {"kick": "x.........x.....", "snare": "........x.......", "hat": "o-o-o-o-o-o-o-o-"}),
              fill("Drum and bass fill", "snare sixteenths",
                   {"kick": "x.........x.....", "snare": "....x...x.xxoxxx"}),
          ], kit=None),
          track("bass", "Synth bass", [
              line("Deep bass", "long notes", B_DNB),
              line("Moving bass", "with the kick", B_DNB2),
              line("Held roots", "one long note for each chord", B_ROOTS),
          ], own="synth-bass", rng=(24, 48), volume=5),
          track("pad", "Pad", [chords("Held pad", "long chords", C_HELD)], own="warm-pad", rng=R_PAD, volume=-5, pan=-20),
          track("lead", "Bells", [
              tune("Melody", "long notes", "long"),
              arp("Arpeggio", "the chord in sixteenths", A_SIXTEENTHS),
              tune("Call and answer", "a call, then an answer", "answer"),
          ], own="bells", rng=(64, 88), volume=-3, pan=20),
      ], key=(5, "minor"), group="Electronic and dance")

genre("ambient", "Ambient", "slow and spacious: pads, a drone, a few bell notes, almost no drums",
      (60, 72, 90), "4/4", {"major": ["Imaj7 IVmaj7", "I iii IV IV", "vi IV I V"], "minor": ["i7 bVImaj7", "i bIII bVII iv"]},
      [
          track("drums", "Soft pulse", [
              drums("Soft pulse", "a quiet kick and a shaker",
                    {"kick": "o.......o.......", "shaker": "-.-.-.-.-.-.-.-."}),
              drums("Heartbeat", "two soft beats",
                    {"kick": "o.-.............", "rim": "........-......."}),
              drums("Shaker only", "a gentle shaker", {"shaker": "-.--.-.--.-.--.-"}),
              fill("Swell", "the ride swelling into the next part", {"ride": "-.-.-.o.o.o.x.x."}),
          ], kit=None, plays={"Verse": 2, "Chorus": 0, "Outro": None}),
          track("bass", "Drone", [
              line("Drone", "the root held for each chord", B_DRONE),
              line("Slow pulse", "the root on one and three", "R:0:2:- R:2:2:-"),
              line("Root and fifth", "long notes", "R:0:2:- 5:2:2:-"),
          ], own="synth-bass", rng=(28, 52), volume=-6, plays={"Intro": 0}),
          track("pad", "Pad", [
              chords("Held pad", "long chords", C_HELD),
          ], own="warm-pad", rng=R_PAD, volume=-3, plays={"Intro": 0, "Verse": 0, "Chorus": 0, "Outro": 0}),
          track("arp", "Bells", [
              arp("Far-off bells", "a few notes of each chord", A_BELLS),
              arp("Slow arpeggio", "the chord, slowly", A_BALLAD),
              arp("Plucked pattern", "a few notes of the chord", A_PLUCK),
          ], own="bells", rng=(60, 91), volume=-10, pan=25, plays={"Intro": None, "Verse": 0, "Chorus": 1, "Outro": 0}),
          track("lead", "Strings", [
              tune("Long melody", "very long notes", "sparse"),
              tune("Answer", "a call, then an answer", "answer"),
              tune("Slow melody", "long notes", "long"),
          ], gm=49, own="warm-pad", rng=(60, 84), volume=-5, pan=-25),
      ], key=(2, "major"), scale={"major": "lydian", "minor": "dorian"})

# =====================================================================
# Orchestral, film, classical
# =====================================================================

genre("orchestral", "Orchestral and film", "strings, low strings, French horns, a woodwind melody, timpani, harp",
      (70, 92, 130), "4/4",
      {"minor": ["i bVI bIII bVII", "i iv bVI V", "i bVII bVI V"], "major": ["I V vi IV", "I iii IV V", "IV V I vi"]},
      [
          track("bass", "Timpani", [
              line("On the downbeat", "a timpani stroke on each bar", "R:0:1:x"),
              line("Pulse", "eighth notes, the first loud", "R:0:0.5:x R:0.5:0.5:- R:1:0.5:- R:1.5:0.5:- R:2:0.5:o R:2.5:0.5:- R:3:0.5:- R:3.5:0.5:-"),
              line("Root and fifth", "the root and the fifth below", "R:0:1:x 5_:2:1:o"),
              line("Roll", "a roll into the next bar", "R:2:0.25:g R:2.25:0.25:- R:2.5:0.25:- R:2.75:0.25:o R:3:0.25:o R:3.25:0.25:o R:3.5:0.25:x R:3.75:0.25:x"),
          ], gm=47, own="synth-bass", rng=(40, 55), volume=-5, plays={"Intro": None, "Verse": 0, "Chorus": 1, "Outro": 0}),
          track("bass", "Low strings", [
              line("Held", "cellos and basses hold the root", B_ROOTS),
              line("Ostinato", "driving eighth notes", B_EIGHTHS),
              line("Root and fifth", "half notes", B_HALF),
          ], gm=42, own="synth-bass", rng=(36, 60), volume=-1),
          track("chords", "Strings", [
              chords("Held strings", "long chords", C_HELD),
              chords("Pulsing", "eighth notes, the strings driving", C_EIGHTHS),
              chords("Half notes", "the chord on one and three", C_HALF),
          ], gm=48, own="warm-pad", rng=(55, 84), volume=0, pan=-25, sampled=["Violin section, held"]),
          track("pad", "French horns", [
              chords("Held horns", "the horns hold the chords", C_HELD),
              chords("Swells", "a chord on one, again on three", C_HALF),
          ], gm=60, own="warm-pad", rng=(46, 72), volume=-6, pan=20, sampled=["French horn, held"]),
          track("lead", "Woodwinds", [
              tune("Theme", "long notes, two-bar phrases", "long"),
              tune("Answer", "a call, then an answer", "answer"),
              tune("Flowing", "eighth notes", "busy"),
          ], gm=68, own="lead", rng=(60, 86), volume=-3, pan=10, sampled=["Oboe, held, with vibrato"]),
          track("arp", "Harp", [
              arp("Rising harp", "the chord rising", A_HARP),
              arp("Broken chords", "the chord one note at a time", A_UP_8),
              arp("Slow", "one note a beat", A_BALLAD),
          ], gm=46, own="bells", rng=(48, 91), volume=-8, pan=30, plays={"Intro": 0, "Verse": None, "Chorus": 0, "Outro": 0}),
      ], key=(2, "minor"), scale={"minor": "harmonic minor", "major": "major"}, names={"Verse": "Theme", "Chorus": "Climax"})

genre("chamber", "Classical: string quartet", "no drums: two violins, a viola and a cello",
      (60, 84, 132), "4/4", {"major": ["I IV V I", "I vi ii V", "I V vi iii IV I IV V"], "minor": ["i iv V i", "i bVI iiø V"]},
      [
          track("lead", "First violin", [
              tune("Melody", "long notes, two-bar phrases", "long"),
              tune("Flowing", "eighth notes", "busy"),
              tune("Question and answer", "a call, then an answer", "answer"),
          ], gm=40, own="lead", rng=(62, 91), volume=-3, pan=-35, plays={"Intro": None, "Verse": 0, "Chorus": 1, "Outro": 0},
              sampled=["Solo violin, with vibrato"]),
          track("chords", "Second violin and viola", [
              chords("Held", "the inner voices hold the chords", "T:0:*:-"),
              chords("Pulsing", "repeated eighth notes", "T:0:0.5:- T:0.5:0.5:g T:1:0.5:- T:1.5:0.5:g T:2:0.5:- T:2.5:0.5:g T:3:0.5:- T:3.5:0.5:g"),
              arp("Broken chords", "the Alberti pattern", A_ALBERTI),
          ], gm=41, own="warm-pad", rng=(53, 79), volume=5, pan=0, sampled=["Viola section, held"]),
          track("bass", "Cello", [
              line("Held", "the root for each chord", B_ROOTS),
              line("Half notes", "root and fifth", B_HALF),
              line("Walking quarters", "a note on every beat", "R:0:1:o 3:1:1:- 5:2:1:- 3:3:1:-"),
          ], gm=42, own="electric-bass", rng=(36, 60), volume=-4, pan=30, plays={"Intro": 0},
              sampled=["Cello section, held"]),
      ], key=(7, "major"), names={"Verse": "First theme", "Chorus": "Second theme"}, group="Classical")

genre("minuet", "Classical: minuet, three four", "a minuet: three beats a bar, strings",
      (88, 108, 130), "3/4", {"major": ["I IV V I", "I V I V"], "minor": ["i iv V i", "i V i V"]},
      [
          track("lead", "First violin", [
              tune("Minuet melody", "two-bar phrases", "waltz"),
              tune("Busier", "more notes", "waltz busy"),
              tune("Question and answer", "a call, then an answer", "waltz"),
          ], gm=40, own="lead", rng=(62, 91), volume=-3, pan=-35, plays={"Intro": None, "Verse": 0, "Chorus": 1, "Outro": 0}),
          track("chords", "Viola", [
              chords("On two and three", "chords after the bass", C_OOM_PAH),
              arp("Broken chords", "one note a beat", A_WALTZ),
              chords("Held", "a chord for each bar", C_WALTZ_HELD),
          ], gm=41, own="warm-pad", rng=(53, 79), volume=1),
          track("bass", "Cello", [
              line("On one", "the root on one", B_WALTZ),
              line("Root, then fifth", "root one bar, the fifth below the next", B_WALTZ_FIFTH),
              line("Three beats", "root, third, fifth", "R:0:1:o 3:1:1:- 5:2:1:-"),
          ], gm=42, own="electric-bass", rng=(36, 60), volume=-4, pan=30, plays={"Intro": 0}),
      ], key=(2, "major"), group="Classical", names={"Verse": "Minuet", "Chorus": "Trio"})


# =====================================================================
# More patterns for every player (December 11, 2026)
# =====================================================================
#
# Each player gets more to choose from: ten drum grooves and three more
# fills (a hi-hat roll among them), eight bass lines, eight chord
# patterns, six arpeggios, four held-chord patterns and six tunes. The
# genre's own patterns stay first, in their places, so a new song from a
# genre is as it was; the rest come after them. Drum grooves are the
# genre's own with one thing changed (open hi-hats, ghost notes on the
# snare, the ride, a shaker...), so they keep the style's feel; the
# others are common building blocks in the genre's time.

GROW = {"drums": 10, "bass": 8, "chords": 8, "pad": 4, "arp": 6, "lead": 6}
ROLL_LEVELS = "--oooxxX"         # how hard each hit of a roll is struck, rising

POOL_BASS = {
    4: [("Root and fifth", "the root, then the fifth below", B_ROOT_FIFTH),
        ("Half notes", "the root, then the fifth, two to a bar", B_HALF),
        ("Root eighths", "the root in straight eighth notes", B_EIGHTHS),
        ("Octaves", "the root and its octave in eighths", B_OCTAVES),
        ("Pushing eighths", "leaning into the next chord", B_POP_PUSH),
        ("Soul line", "a root, a fifth and a walk up", B_SOUL),
        ("Staccato roots", "short roots on each beat", "R:0:0.4:x R:1:0.4:o R:2:0.4:x R:3:0.4:o"),
        ("Syncopated", "the root pushed off the beat",
         "R:0:0.75:x R:0.75:0.75:o 5:1.5:0.5:- R:2.5:0.5:o 8:3:0.5:x 5:3.5:0.5:o"),
        ("Walking up", "root, third, fifth, sixth", "R:0:1:x 3:1:1:o 5:2:1:o 6:3:1:o"),
        ("Off the beat", "the root between the beats", B_OFFBEAT),
        ("Pulse", "the root on one and three, short", B_PULSE),
        ("Held roots", "one long note for each chord", B_ROOTS)],
    3: [("Held roots", "one long note for each chord", B_ROOTS),
        ("On one", "the root on one", B_WALTZ),
        ("Root, then fifth", "the root one bar, the fifth below the next", B_WALTZ_FIFTH),
        ("Root, fifth, octave", "up through the chord, a note a beat", "R:0:1:x 5:1:1:o 8:2:1:o"),
        ("Root and fifth", "the root held, the fifth on three", "R:0:2:x 5:2:1:o"),
        ("Three beats", "root, third, fifth", "R:0:1:o 3:1:1:- 5:2:1:-"),
        ("Pulse", "the root, short, on each beat", "R:0:0.5:x R:1:0.5:o R:2:0.5:o"),
        ("Rocking", "the root, then the fifth, in two halves", B_68),
        ("Down and up", "root, the fifth below, the third", "R:0:1:x 5_:1:1:o 3:2:1:o"),
        ("Eighths", "the root in eighth notes",
         "R:0:0.5:x R:0.5:0.5:- R:1:0.5:o R:1.5:0.5:- R:2:0.5:o R:2.5:0.5:-")],
}
POOL_CHORDS = {
    4: [("chords", "Held", "a chord for each chord, held", C_HELD),
        ("chords", "Half notes", "the chord on one and three", C_HALF),
        ("chords", "On each beat", "the chord on every beat", C_QUARTERS),
        ("chords", "Pulsing eighths", "the chord in eighth notes", C_EIGHTHS),
        ("chords", "Pushed", "on one and the and of two", C_POP_PUSH),
        ("chords", "Stabs", "short stabs", C_STABS),
        ("chords", "On the backbeat", "on two and four", C_BACKBEAT),
        ("chords", "Long and short", "a long chord, a short one", C_SOUL_EP),
        ("chords", "Strummed", "a strumming rhythm", C_STRUM),
        ("chords", "Off-beat skank", "short chords between the beats", C_SKANK_8),
        ("arp", "Broken chords", "the chord one note at a time, in eighths", A_UP_8),
        ("arp", "Alberti", "low, high, middle, high", A_ALBERTI),
        ("arp", "Sixteenth arpeggio", "the chord in sixteenths", A_SIXTEENTHS),
        ("arp", "Slow arpeggio", "a note a beat", A_BALLAD),
        ("arp", "Plucked", "a plucked, uneven pattern", A_PLUCK),
        ("arp", "Harp", "up the chord, held at the top", A_HARP)],
    3: [("chords", "Held", "a chord for each bar", C_WALTZ_HELD),
        ("chords", "On two and three", "chords after the bass", C_OOM_PAH),
        ("chords", "Every beat", "the chord on each beat", "C:0:1:o C:1:1:- C:2:1:-"),
        ("chords", "Two halves", "the chord twice a bar", C_68),
        ("chords", "Pulsing", "the chord in eighth notes", C_68_PULSE),
        ("chords", "On one and three", "the chord on one, again on three", "C:0:1:o C:2:1:-"),
        ("chords", "Swaying", "long on one, short on three", "C:0:2:o C:2:1:-"),
        ("arp", "Broken chords", "one note a beat", A_WALTZ),
        ("arp", "Rolling", "the chord in eighths, up and back", A_68),
        ("arp", "Waltz arpeggio", "low, then the chord's notes on two and three",
         "[0]:0:1:x [2]:1:0.5 [3]:1.5:0.5 [1]:2:1")],
}
POOL_TUNES = {
    4: [("Simple tune", "long notes, two-bar phrases", "long"), ("Busier tune", "eighth notes", "busy"),
        ("Call and answer", "a short call, then an answer", "answer"), ("Sparse", "few, long notes", "sparse"),
        ("Syncopated", "notes pushed off the beat", "syncopated"), ("Dotted rhythm", "long, short, long", "dotted"),
        ("With a pickup", "starting before the bar", "pickup"), ("Short riff", "a short figure, again", "riff"),
        ("Flowing eighths", "a line of eighth notes", "flowing"), ("Long high notes", "held notes", "held high")],
    3: [("Waltz tune", "two-bar phrases", "waltz"), ("Busier", "more notes", "waltz busy"),
        ("Long notes", "a held note a bar", "waltz long"), ("Question and answer", "a call, then an answer",
                                                             "waltz answer"),
        ("Flowing eighths", "a line of eighth notes", "waltz flowing"), ("Dotted rhythm", "long, short", "waltz dotted"),
        ("Rocking", "in two halves", "six eight")],
}


def _steps_per_beat(text, beats):
    return len(grooves._steps(text)) / float(beats)


def _set(text, i, c):
    steps = grooves._steps(text)
    if 0 <= i < len(steps):
        steps[i] = c
    return "".join(steps)


def _each_page(groove, name, fn):
    """Changes one line of a groove, page by page."""
    if name not in groove:
        return groove
    out = dict(groove)
    out[name] = "|".join(fn(p) for p in groove[name].split("|"))
    return out


def _pages(text):
    return text.split("|")


def _derive_drums(groove, beats, how):
    """The groove with one thing changed, or None when it does not apply."""
    g = {k: v for k, v in groove.items() if not k.startswith("_")}
    lines = [k for k in g]
    first = _pages(next(iter(g.values())))[0]
    spb = _steps_per_beat(first, beats)
    whole = abs(spb - round(spb)) < 1e-6 and spb >= 1
    hat = "hat" if "hat" in g else None
    if how == "open" and hat and whole and spb >= 2 and int(beats) >= 2:
        n = int(round(spb))
        spots = [b * n + n // 2 for b in range(1, int(beats), 2)]
        g = _each_page(g, "hat", lambda t: "".join("." if i in spots else c for i, c in enumerate(grooves._steps(t))))
        g["open"] = "|".join("".join("o" if i in spots else "." for i in range(len(grooves._steps(t))))
                             for t in _pages(g["hat"]))
        return g
    if how == "ghost" and "snare" in g and whole and spb >= 2:
        n = int(round(spb))

        def ghosts(t):
            steps = grooves._steps(t)
            for b in range(1, int(beats)):
                i = b * n - 1
                if 0 <= i < len(steps) and steps[i] == ".":
                    steps[i] = "g"
            return "".join(steps)
        new = _each_page(g, "snare", ghosts)
        return new if new != g else None
    if how == "kick" and "kick" in g and whole and spb >= 2:
        n = int(round(spb))
        spots = [n + n // 2, int(beats) * n - 1]
        new = _each_page(g, "kick", lambda t: "".join("o" if i in spots and c == "." else c
                                                       for i, c in enumerate(grooves._steps(t))))
        return new if new != g else None
    if how == "ride":
        if hat and "ride" not in g:
            g["ride"] = g.pop("hat")
            return g
        if "ride" in g and "hat" not in g:
            g["hat"] = g.pop("ride")
            return g
        return None
    if how == "sparse" and whole and ("kick" in g or "snare" in g):
        n = int(round(spb))
        out = {}
        for k in lines:
            if k == "kick":
                out[k] = "|".join("".join(c if i == 0 or (i == 2 * n and beats >= 4) else "."
                                          for i, c in enumerate(grooves._steps(t))) for t in _pages(g[k]))
            elif k in ("snare", "rim", "clap"):
                out[k] = g[k]
            elif k in ("hat", "ride", "pedal"):
                out[k] = "|".join("".join("x" if i % n == 0 else "." for i in range(len(grooves._steps(t))))
                                  for t in _pages(g[k]))
        return out if out and out != g else None
    if how == "busy-hats" and hat and whole and spb >= 2:
        n = int(round(spb))
        busy = all(c != "." for c in grooves._steps(_pages(g[hat])[0]))
        if busy:
            g[hat] = "|".join("".join(("x" if i % n == 0 else "o") if i % max(1, n // 2) == 0 else "."
                                      for i in range(len(grooves._steps(t)))) for t in _pages(g[hat]))
        else:
            g[hat] = "|".join("".join("x" if i % n == 0 else ("o" if i % 2 == 0 else "-")
                                      for i in range(len(grooves._steps(t)))) for t in _pages(g[hat]))
        return g
    if how == "shaker" and "shaker" not in g:
        g["shaker"] = "".join("o" if i % 2 else "-" for i in range(len(grooves._steps(first))))
        return g
    if how == "tamb" and "snare" in g and "tamb" not in g:
        g["tamb"] = g["snare"].replace("g", ".").replace("X", "o").replace("x", "o")
        return g
    if how == "clap" and "snare" in g and "clap" not in g:
        g["clap"] = g["snare"].replace("g", ".")
        return g
    if how == "half" and abs(beats - 4) < 1e-6 and "snare" in g and whole:
        n = int(round(spb))
        g = _each_page(g, "snare", lambda t: "".join(("x" if i == 2 * n else ".") for i in range(len(grooves._steps(t)))))
        return g
    if how == "four" and "kick" in g and whole:
        n = int(round(spb))
        new = _each_page(g, "kick", lambda t: "".join("x" if i % n == 0 else c for i, c in enumerate(grooves._steps(t))))
        return new if new != g else None
    if how == "claves" and "claves" not in g and whole and abs(beats - 4) < 1e-6 and len(grooves._steps(first)) == 16:
        g["claves"] = "x..x..x...x.x..."            # the son clave, three-two
        return g
    if how == "crash" and "crash" not in g:
        g["crash"] = "x" + "." * (len(grooves._steps(first)) - 1)
        return g
    if how == "softer":
        soft = {"X": "x", "x": "o", "o": "-", "-": "g"}
        return {k: "".join(soft.get(c, c) for c in v) for k, v in g.items()}
    if how == "accents" and whole:
        n = int(round(spb))
        return {k: "|".join("".join("X" if c in "xo" and i % n == 0 else c for i, c in enumerate(grooves._steps(t)))
                            for t in _pages(v)) for k, v in g.items()}
    if how == "cowbell" and "cowbell" not in g and whole:
        n = int(round(spb))
        g["cowbell"] = "".join("o" if i % n == 0 else "." for i in range(len(grooves._steps(first))))
        return g
    return None


DRUM_CHANGES = [
    ("open", "open hi-hats", "the hi-hat opens on the and of two and four"),
    ("ghost", "ghost notes", "soft snare notes before the backbeat"),
    ("kick", "busier kick", "two more kicks, pushing"),
    ("ride", "on the ride", "the ride cymbal takes the hi-hat's part"),
    ("busy-hats", "other hi-hats", "the hi-hat busier, or calmer"),
    ("sparse", "sparse", "kick, snare and a cymbal on each beat only"),
    ("shaker", "with a shaker", "a shaker in sixteenths over it"),
    ("tamb", "tambourine on the backbeat", "a tambourine with the snare"),
    ("clap", "with claps", "a clap with the snare"),
    ("half", "half time", "the snare only on three"),
    ("cowbell", "with a cowbell", "a cowbell on each beat"),
    ("four", "kick on every beat", "the kick four on the floor"),
    ("claves", "with claves", "the son clave over it"),
    ("crash", "crash on one", "a crash cymbal at the start of each bar"),
    ("softer", "softer", "everything played lighter"),
    ("accents", "accented", "the hits on the beat played hard"),
]


def _roll_fill(groove, beats, which):
    """A fill on the last beat: a hi-hat roll in thirty-seconds, a snare
    roll, or a build-up of snare sixteenths over the last two beats. Each
    line keeps its own steps; the rolling one is made finer."""
    g = {k: v for k, v in groove.items() if not k.startswith("_")}
    drum = "hat" if which == "hat" else "snare"
    clear = ("hat", "open", "pedal", "ride") if which == "hat" else ("snare", "rim", "clap")
    span_beats = 2 if which == "buildup" else 1
    if beats < span_beats + 1:
        return None

    def cleared(t):
        steps = grooves._steps(t)
        n = len(steps) / float(beats)
        start = int(round(len(steps) - n * span_beats))
        return "".join("." if i >= start else c for i, c in enumerate(steps))
    for k in list(g):
        if k in clear and k != drum:
            g[k] = "|".join(cleared(t) for t in _pages(g[k]))
    base = _pages(g.get(drum) or next(iter(g.values())))
    out = []
    for t in base:
        steps = grooves._steps(t) if drum in g else ["."] * len(grooves._steps(t))
        n = len(steps) / float(beats)
        if abs(n - round(n)) > 1e-6 or n < 1:
            return None
        n = int(round(n))
        fine = 8 if which != "buildup" else 4          # thirty-seconds, or sixteenths
        per = max(1, fine // n) if fine >= n else 1
        steps = [c for x in steps for c in [x] + ["."] * (per - 1)]
        n *= per
        span = n * span_beats
        start = len(steps) - span
        for k in range(span):
            steps[start + k] = ROLL_LEVELS[min(len(ROLL_LEVELS) - 1, k * len(ROLL_LEVELS) // span)]
        out.append("".join(steps))
    g[drum] = "|".join(out)
    return g


ROLL_FILLS = [
    ("hat", "Hi-hat roll fill", "a hi-hat roll in thirty-seconds on the last beat, rising"),
    ("snare", "Snare roll fill", "a snare roll in thirty-seconds on the last beat, rising"),
    ("buildup", "Build-up fill", "the snare in sixteenths over the last two beats, rising"),
]


def _grow(g):
    beats = g["write_beats"]
    family = 3 if abs(beats - 3) < 1e-6 else 4
    for spec in g["band"]:
        role = spec["role"]
        pats = spec["patterns"]
        names = {p["name"] for p in pats}
        want = GROW.get(role, 0)

        def add(p):
            if p["name"] not in names:
                pats.append(p)
                names.add(p["name"])

        if role == "drums" and any("groove" in p for p in pats):
            bases = [p for p in pats if "groove" in p and not p.get("fill")]
            texts = {repr(sorted(p["groove"].items())) for p in pats if "groove" in p}
            for rnd in range(len(bases)):
                for how, words, about in DRUM_CHANGES:
                    for base in bases[rnd:] + bases[:rnd]:
                        if len([p for p in pats if not p.get("fill")]) >= want:
                            break
                        new = _derive_drums(base["groove"], beats, how)
                        if new is None or repr(sorted(new.items())) in texts \
                                or f"{base['name']}, {words}" in names:
                            continue
                        texts.add(repr(sorted(new.items())))
                        add(drums(f"{base['name']}, {words}", f"{base['about']}; {about}", new))
                        break
            for which, name, about in ROLL_FILLS:
                new = _roll_fill(bases[0]["groove"], beats, which)
                if new is not None:
                    add(fill(name, about, new))
        elif role == "bass":
            have = {p.get("line") for p in pats}
            for name, about, text in POOL_BASS[family]:
                if len(pats) >= want:
                    break
                if text not in have:
                    add(line(name, about, text))
        elif role in ("chords", "pad", "arp"):
            have = {p.get("chords") or p.get("arp") for p in pats}
            for kind, name, about, text in POOL_CHORDS[family]:
                if len(pats) >= want:
                    break
                if text in have or (role == "arp" and kind != "arp") or (role == "pad" and kind != "chords"):
                    continue
                add(arp(name, about, text) if kind == "arp" else chords(name, about, text))
        elif role == "lead":
            have = {p.get("melody") for p in pats}
            for name, about, rhythm in POOL_TUNES[family]:
                if len(pats) >= want:
                    break
                if rhythm not in have:
                    add(tune(name, about, rhythm))


for _g in GENRES:
    _grow(_g)


BY_ID = {g["id"]: g for g in GENRES}

ROLE_WORDS = {"drums": "Drums", "bass": "Bass", "chords": "Chords", "pad": "Held chords", "lead": "Melody",
              "arp": "Picking and arpeggios"}


def kit_family(spec, have=None):
    """What kind of kit a drum track of a genre is played by: "avl",
    "busk" or "sona" (Sona Studio's own); have: the plugins there are
    (None: all of them)."""
    if spec["role"] != "drums":
        return None
    if spec["kit"] == "busk":
        return "busk" if have is None or (AVL + "BuskmansHoliday") in have else "sona"
    if spec["kit"]:
        return "avl" if have is None or (AVL + spec["kit"]) in have else "sona"
    return "sona"


def is_drums(spec):
    return spec["role"] == "drums"


def modes_of(g):
    return list(g["progressions"])


def default_key(g):
    return g["key"]


def key_choices(g):
    """The keys a genre can be in: its modes, each in all twelve keys,
    its own key first."""
    out = [g["key"]]
    for mode in modes_of(g):
        for root in range(12):
            if (root, mode) not in out:
                out.append((root, mode))
    return out


def meter_words(g):
    """'three-four time: three beats a bar'."""
    return {"4/4": "four-four time: four beats a bar", "3/4": "three-four time: three beats a bar",
            "6/8": "six-eight time: two beats a bar, each a dotted quarter in three",
            "12/8": "twelve-eight time: four beats a bar, each a dotted quarter in three"}[g["meter"]]


def pulse_words(g, bpm):
    """', the dotted quarter at 60' for a style counted in dotted quarters
    (the tempo is quarter notes); '' for the others."""
    plen = meters.pulse_length(g["sig"])
    return "" if plen == 1 else f", the {meters.pulse_name(g['sig'])} at {round(bpm / plen, 1):g}"


def describe(g):
    """What is said about a genre: 'Rock: ..., 100 to 160 beats a minute,
    usually 124; four beats a bar, straight; E major.'"""
    lo, usual, hi = g["tempo"]
    feel = g["feel"]
    band = ", ".join(t["name"].lower() for t in g["band"])
    return (f"{g['name']}: {g['about']}. {lo} to {hi} beats a minute, usually {usual}{pulse_words(g, usual)}; "
            f"{meter_words(g)}, "
            f"{feel}. Usually in {loops.key_name(*g['key'])}. The band: {band}.")


# ----- writing a player's part -----

def seed_of(*things):
    """A number from words, the same on every computer and every run."""
    text = "/".join(str(t) for t in things)
    n = 0
    for ch in text:
        n = (n * 131 + ord(ch)) % 2147483647
    return n


def scale_of(g, mode):
    return g["scale"].get(mode) or ("minor" if mode == "minor" else "major")


def progressions_of(g, mode):
    return g["progressions"].get(mode) or next(iter(g["progressions"].values()))


def form_bars(g, mode, index=0):
    progs = progressions_of(g, mode)
    prog = grooves.progression(progs[index % len(progs)], g["write_beats"])
    return int(round(grooves.form_beats(prog) / g["write_beats"]))


def write(g, spec, pattern, prog_text, root, mode, bars, family=None, fill=None, crash=False, salt=""):
    """The notes of one pattern of one player for "bars" bars, beats from
    0, in the key (root, mode), following the chords of prog_text from
    its start. Drums: family is the kind of kit; fill is a fill pattern
    for the last bar; crash puts a crash cymbal on the first beat.
    Twelve-eight is written in fours of triplets and stretched by one and
    a half."""
    bar_beats = g["write_beats"]
    prog = grooves.progression(prog_text, bar_beats)
    low, high = spec["range"]
    if "groove" in pattern:
        notes = grooves.write_drums(pattern["groove"], bars, bar_beats, family or "gm",
                                    fill=fill["groove"] if fill else None, crash_first=crash)
    elif "line" in pattern:
        voicer = grooves.Voicer(root, max(low, 40), high)
        notes = grooves.write_line(pattern["line"], prog, root, 0, bars, bar_beats, low, high, voicer)
    elif "walk" in pattern:
        notes = grooves.walking(prog, root, 0, bars, bar_beats, low, high, seed_of(g["id"], spec["name"], salt))
    elif "chords" in pattern:
        notes = grooves.write_chords(pattern["chords"], prog, root, 0, bars, bar_beats, low, high)
    elif "arp" in pattern:
        voicer = grooves.Voicer(root, low, min(high, low + 19))
        notes = grooves.write_line(pattern["arp"], prog, root, 0, bars, bar_beats, low, high, voicer)
    elif "melody" in pattern:
        notes = grooves.melody(prog, root, scale_of(g, mode), pattern["melody"], 0, bars, bar_beats, low, high,
                               seed_of(g["id"], spec["name"], pattern["name"], salt))
    else:
        raise ValueError(f"a pattern of nothing: {pattern}")
    if g["swing"]:
        notes = grooves.apply_swing(notes, *g["swing"])
    if g["stretch"] != 1.0:
        notes = [dict(n, beat=n["beat"] * g["stretch"], length=n["length"] * g["stretch"]) for n in notes]
        bar_beats = g["bar_beats"]
    end = bars * bar_beats
    notes = [n for n in notes if n["beat"] < end - 1e-6]
    for n in notes:
        n["length"] = round(min(n["length"], end - n["beat"]), 4)
        n["beat"] = round(n["beat"], 4)
    notes.sort(key=lambda n: (n["beat"], n["pitch"]))
    return notes


def ending(g, spec, prog_text, root, family=None):
    """The last bar of a song: everyone on the first chord, held; the
    drums with one crash."""
    bar_beats = g["bar_beats"]
    chord = grooves.progression(prog_text, g["write_beats"])[0][2]
    low, high = spec["range"]
    if spec["role"] == "drums":
        return [{"pitch": grooves.drum_key("crash", family or "gm"), "beat": 0.0, "length": 0.25, "velocity": 110},
                {"pitch": grooves.drum_key("kick", family or "gm"), "beat": 0.0, "length": 0.25, "velocity": 100}]
    if spec["role"] == "bass":
        return [{"pitch": grooves.bass_root(root, chord, low), "beat": 0.0, "length": float(bar_beats), "velocity": 90}]
    if spec["role"] == "lead":
        pitch = grooves.fit(root + chord[0] + 12 * 5, low, high)
        return [{"pitch": pitch, "beat": 0.0, "length": float(bar_beats), "velocity": 86}]
    voicer = grooves.Voicer(root, low, min(high, low + 24))
    return [{"pitch": p, "beat": 0.0, "length": float(bar_beats), "velocity": 80} for p in voicer(chord)]


# ----- a new song from a genre -----

def plan(g, bars, mode):
    """The sections of a new song of so many of the genre's bars:
    [(kind, name, bars)]. kind is Intro, Verse, Chorus or Outro (what the
    players do); name is what the section is called."""
    names = g["names"]

    def name(kind, n=""):
        return names.get(kind, kind) + n
    form = form_bars(g, mode)
    if bars <= 12:
        return [("Verse", name("Verse"), bars)]
    if bars <= 24:
        half = bars // 2
        return [("Verse", name("Verse"), half), ("Chorus", name("Chorus"), bars - half)]
    if form == 12:
        third = bars // 3
        return [("Verse", name("Verse"), third), ("Chorus", name("Chorus"), third),
                ("Verse", name("Verse", " 2"), bars - 2 * third)]
    edge = 4
    middle = (bars - 2 * edge) // 3
    return [("Intro", name("Intro"), edge), ("Verse", name("Verse"), middle), ("Chorus", name("Chorus"), middle),
            ("Verse", name("Verse", " 2"), bars - 2 * edge - 2 * middle), ("Outro", name("Outro"), edge)]


def plays(spec, kind):
    """The number of the pattern a player plays in a kind of section, or
    None when it rests there."""
    table = dict(PLAYS.get(spec["role"], {}))
    table.update(spec["plays"])
    index = table.get(kind)
    if index is None:
        return None
    grooves_ = [p for p in spec["patterns"] if not p.get("fill")]
    return min(index, len(grooves_) - 1)


def fill_of(spec):
    return next((p for p in spec["patterns"] if p.get("fill")), None)


def grooves_of(spec):
    """A player's patterns, the fill last."""
    return [p for p in spec["patterns"] if not p.get("fill")] + [p for p in spec["patterns"] if p.get("fill")]


def gm_instrument(program):
    return {"kind": "plugin", "plugin": GM_SYNTH, "name": sounds.GM_NAMES[program],
            "plugin_name": "General MIDI Synth", "midi_program": program, "gain_db": GAINS.get(program, 0.0)}


KIT_NAMES = {"BlackPearl": "Black Pearl drum kit", "RedZeppelin": "Red Zeppelin drum kit",
             "BlondeBop": "Blonde Bop drum kit", "BlondeBopHR": "Blonde Bop HotRod drum kit",
             "BuskmansHoliday": "Buskman's Holiday percussion"}


def instrument_for(spec, have=None, sampled=None):
    """What plays a player: (the track's own sound, its instrument or
    None, the kind of kit for drums). have: the plugins there are (None:
    all); sampled: the sampled instruments on this computer
    (samples.installed())."""
    if spec["role"] == "drums":
        family = kit_family(spec, have)
        if family == "avl":
            return "drums", {"kind": "plugin", "plugin": AVL + spec["kit"], "name": KIT_NAMES[spec["kit"]],
                             "plugin_name": "AVL Drumkits", "gain_db": GAINS.get(spec["kit"], 0.0)}, family
        if family == "busk":
            return "drums", {"kind": "plugin", "plugin": AVL + "BuskmansHoliday",
                             "name": KIT_NAMES["BuskmansHoliday"], "plugin_name": "AVL Drumkits",
                             "gain_db": GAINS["BuskmansHoliday"]}, family
        return "drums", None, "sona"
    own = spec["own"] or "electric-piano"
    for want in spec["sampled"]:
        entry = next((s for s in sampled or [] if s.get("name") == want and not s.get("drums")), None)
        if entry is not None:
            from . import samples
            return own, samples.instrument(entry), None
    if spec["gm"] is not None and (have is None or GM_SYNTH in have):
        return own, gm_instrument(spec["gm"]), None
    return own, None, None


def new_song(gid, tempo=None, key=None, bars=None, have=None, sampled=None):
    """A new song of a genre: the band's tracks, and a calm, simple first
    arrangement on them, with its sections named. Returns (song, words);
    the tracks whose sampled instrument must still be measured for how
    loud it is have no "gain_db" in their instrument."""
    from . import parts, song as song_mod
    g = BY_ID[gid]
    root, mode = key or g["key"]
    if mode not in g["progressions"]:
        mode = modes_of(g)[0]
    tempo = int(tempo or g["tempo"][1])
    bars = int(bars or g["lengths"][1])
    bar_beats = g["bar_beats"]
    progs = progressions_of(g, mode)
    song = song_mod.Song()
    song.meter.set([(1, g["sig"])])         # the style's own time signature
    song.tempo = max(40, min(240, tempo))
    song.root, song.mode = root % 12, mode
    sections = plan(g, bars, mode)
    starts, at = [], 0
    for kind, name, n in sections:
        starts.append(at)
        at += n
    song.sections = [{"beat": float(s * bar_beats), "name": name} for s, (_k, name, _n) in zip(starts, sections)]
    for spec in g["band"]:
        base, inst, family = instrument_for(spec, have, sampled)
        track = song.new_track(base)
        track["instrument"] = dict(inst) if inst else None
        track["name"] = sounds.unique_name(song, spec["name"], track)
        track["volume"] = int(spec["volume"])
        if spec["pan"]:
            track["pan"] = int(spec["pan"])
        pats = [p for p in spec["patterns"] if not p.get("fill")]
        for si, ((kind, name, n), start) in enumerate(zip(sections, starts)):
            index = plays(spec, kind)
            last_section = si == len(sections) - 1
            if index is None and not last_section:
                continue
            pattern = pats[index] if index is not None else None
            prog_text = progs[1 % len(progs)] if kind == "Chorus" else progs[0]
            fill = fill_of(spec) if (not last_section and kind in ("Verse", "Chorus")) else None
            crash = kind in ("Chorus", "Outro") or (kind == "Verse" and si > 0)
            body = n - 1 if last_section else n
            notes = []
            if pattern is not None and body > 0:
                notes = write(g, spec, pattern, prog_text, root, mode, body, family=family, fill=fill,
                              crash=crash, salt=f"{name}")
            if last_section:
                # Everyone plays the last chord, those who rested too.
                notes += [dict(x, beat=x["beat"] + body * bar_beats)
                          for x in ending(g, spec, prog_text, root, family)]
            if not notes:
                continue
            if pattern is None:
                what = "the ending"
            else:
                what = pattern["name"] + (", with a fill" if fill else "") + (", and the ending" if last_section else "")
            part = parts.make(f"{name}: {what}", base, notes, n * bar_beats)
            track["items"].append({"start": float(start * bar_beats), "loop": part})
    song.name = "New song"
    song.changed = False        # as a new song from a template: nothing of the person's to lose yet
    song.undo_stack.clear()
    song.redo_stack.clear()
    n = len(song.tracks)
    names = ", ".join(t["name"] for t in song.tracks)
    shape = ", ".join(name for _k, name, _n in sections)
    counted = f"{bars} bars"
    # The song's own words (words.py): its genre's. With automatic words
    # it says itself in them, and says so once.
    song.set_words(musical.family_of_genre(gid), "genre")
    with musical.using(song.words):
        words = (f"A new song, {g['name']}: {n} track{'s' if n != 1 else ''} ({names}), {musical.tempo(song.tempo)}"
                 f"{pulse_words(g, song.tempo)}, {musical.key(loops.key_name(song.root, song.mode))}, "
                 f"{'' if g['sig'] == meters.DEFAULT else musical.time_signature(*g['sig']) + ', '}{counted}: {shape}. "
                 f"Space plays it.")
    if musical.automatic():
        words += " " + musical.decided_words(song.words, "genre")
    return song, words


# ----- one pattern, to paste on its own -----

def groove_bars(g, spec, pattern, prog_text=None):
    """How many of the genre's bars a pattern is when copied on its own:
    a drum groove two, a fill one, anything else its chords' form; bars of
    the genre's own time."""
    if "groove" in pattern:
        n = 1 if pattern.get("fill") else max(2, max(len(t.split("|")) for t in pattern["groove"].values()))
    else:
        prog = grooves.progression(prog_text, g["write_beats"])
        n = int(round(grooves.form_beats(prog) / g["write_beats"]))
    return n


def groove_part(gid, track_index, pattern_index, prog_index, root, mode, have=None):
    """One pattern as a part, for Grooves (ui_grooves.py): (part, words).
    The part says what made it in keys starting with "_" (a song keeps
    none of them): its genre, the kind of kit, and the instrument a new
    track for it gets."""
    from . import parts
    g = BY_ID[gid]
    spec = g["band"][track_index]
    pats = grooves_of(spec)
    pattern = pats[pattern_index]
    if mode not in g["progressions"]:
        mode = modes_of(g)[0]
    progs = progressions_of(g, mode)
    prog_text = progs[prog_index % len(progs)]
    base, inst, family = instrument_for(spec, have)
    bars = groove_bars(g, spec, pattern, prog_text)
    if pattern.get("fill"):
        before = [p for p in pats if not p.get("fill")][0]
        notes = write(g, spec, before, prog_text, root, mode, bars, family=family, fill=pattern)
    else:
        notes = write(g, spec, pattern, prog_text, root, mode, bars, family=family)
    name = f"{g['name']}, {spec['name']}: {pattern['name']}"
    part = parts.make(name, base, notes, bars * g["bar_beats"], g["sig"])
    part["_genre"] = gid
    part["_family"] = family
    part["_instrument"] = inst
    part["_track_name"] = spec["name"]
    part["_volume"] = spec["volume"]
    return part


def pattern_words(g, spec, pattern, prog_text, root, mode):
    """A line of Grooves: 'Root eighths: the root in straight eighth
    notes. Over E, D, A, E.'"""
    from . import notes as note_words
    words = f"{pattern['name']}: {pattern['about']}"
    if pattern.get("fill"):
        return words + ". A fill, for the last bar before a new part"
    if "groove" in pattern:
        return words
    flats = note_words.uses_flats(root, mode)
    return words + ". Over " + grooves.progression_words(grooves.progression(prog_text, g["write_beats"]), root, flats)
