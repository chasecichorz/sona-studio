"""Every command Sona Studio has, in one list: the menu bar, Find a command
(F3) and the key list (Shift+F1) are all made from it, so they can't
drift apart. No window here, so the tests can read it all; ui_menus.py
gives each command its action and builds the menus.

A command:
    id       a short name, the same in ui_menus.ACTIONS
    menu     the menu of the menu bar it is in
    label    its line in the menu, as it is said
    keys     its keys, as they are written in the guide ("Control+Shift+V");
             the first is shown in the menu as its shortcut
    where    where in the window its keys work: "" for anywhere, "Song"
             for the Song list, "Loops" for the list of loops
    kind     "do" (a command), "check" (on or off, a check line in the
             menu), "choose" (a choice among several: a submenu in the
             menu, a list to choose from in Find a command)
    group    lines of a menu with another group number have a line between

The access keys of the window (Alt and a letter):
    The menus           Alt+F File, Alt+E Edit, Alt+C Clip, Alt+N Song, Alt+T Track,
                        Alt+X Mix, Alt+O Tools, Alt+V View, Alt+H Help
    The parts           Alt+B Library (Alt+K too, as before), Alt+R Search,
                        Alt+L the list of loops, instruments or grooves
                        (Alt+I and Alt+G too, as before), Alt+S Song,
                        Alt+P Tempo, Alt+Y Key, Alt+M Time signature,
                        Alt+A Messages
No letter is on two things. F10, or Alt pressed and let go alone, opens
the menu bar at File.
"""

import json
import os
import re
from collections import namedtuple

Command = namedtuple("Command", "id menu label keys where kind group")

MENUS = [("File", "_File"), ("Edit", "_Edit"), ("Clip", "_Clip"), ("Song", "So_ng"), ("Track", "_Track"), ("Mix", "Mi_x"),
         ("Tools", "T_ools"), ("View", "_View"), ("Help", "_Help")]

# The parts of the window, and their access keys: (id, name, keys).
PARTS = [
    ("library", "Library", ("Alt+B", "Alt+K")),
    ("search", "Search and filters", ("Alt+R",)),
    ("loops", "The list of loops", ("Alt+L", "Alt+I", "Alt+G")),
    ("song", "Song", ("Alt+S",)),
    ("tempo", "Tempo", ("Alt+P",)),
    ("key", "Key", ("Alt+Y",)),
    ("meter", "Time signature", ("Alt+M",)),
    ("messages", "Messages", ("Alt+A",)),
]
# What View can hide (Song is always there: it is the song).
HIDEABLE = [
    ("library", "Library"),
    ("search", "Search and filters"),
    ("loops", "The list of loops"),
    ("boxes", "Tempo, key and time signature"),
    ("messages", "Messages"),
    ("status", "The status line"),
]


def _c(id, menu, label, keys=(), where="", kind="do", group=0):
    if isinstance(keys, str):
        keys = (keys,)
    return Command(id, menu, label, tuple(keys), where, kind, group)


COMMANDS = [
    # ----- File -----
    _c("new", "File", "New song", "Control+N"),
    _c("new-genre", "File", "New song from a genre...", "Control+Shift+N"),
    _c("new-template", "File", "New song from a template", kind="choose"),
    _c("open", "File", "Open...", "Control+O", group=1),
    _c("open-recent", "File", "Open recent", kind="choose", group=1),
    _c("open-backup", "File", "Open a backup of this song...", group=1),
    _c("recover", "File", "Bring back an autosaved song...", group=1),
    _c("save", "File", "Save", "Control+S", group=2),
    _c("save-as", "File", "Save as...", "Control+Shift+S", group=2),
    _c("save-template", "File", "Save as a template...", group=2),
    _c("autosave", "File", "Autosave", kind="choose", group=2),
    _c("backups", "File", "Backups kept", kind="choose", group=2),
    _c("import-midi", "File", "Import a MIDI file...", "Control+Shift+O", group=3),
    _c("import-video", "File", "Bring in the sound of a video...", group=3),
    _c("send-package", "File", "Send a song (one file with its sounds)", "Control+Shift+K", group=3),
    _c("export", "File", "Export the song", "Control+E", group=3),
    _c("export-choices", "File", "Export choices...", "Control+Shift+F", group=3),
    _c("export-marked", "File", "Export the marked bars", group=3),
    _c("export-stems", "File", "Export each track and bus on its own", group=3),
    _c("export-midi", "File", "Export the notes as a MIDI file...", "Control+Shift+E", group=3),
    _c("export-dawproject", "File", "Export as a DAWproject", group=3),
    _c("quit", "File", "Quit", "Control+Q", group=4),

    # ----- Edit -----
    _c("undo", "Edit", "Undo", "Control+Z"),
    _c("redo", "Edit", "Redo", ("Control+Y", "Control+Shift+Z")),
    _c("history", "Edit", "Undo history: go back to any step...", "Control+Alt+Z"),
    _c("cut", "Edit", "Cut the loop at the playhead", "Control+X", where="Song", group=1),
    _c("copy", "Edit", "Copy", "Control+C", group=1),
    _c("paste", "Edit", "Paste", "Control+V", group=1),
    _c("paste-many", "Edit", "Paste a number of times...", "Control+Shift+V", group=1),
    _c("paste-new", "Edit", "Paste on a new track", "Control+T", group=1),
    _c("delete", "Edit", "Delete the loop at the playhead", "Delete", where="Song", group=1),
    _c("clip-next", "Edit", "Next clip on this track", "Page Down", where="Song", group=2),
    _c("clip-previous", "Edit", "Previous clip on this track", "Page Up", where="Song", group=2),
    _c("clip-menu", "Edit", "The clip's menu: its volume, normalize, fades...", "Shift+Enter", where="Song", group=2),
    _c("split", "Edit", "Split the clip at the playhead", "Control+K", where="Song", group=2),
    _c("take-next", "Edit", "The next take of the clip at the playhead", "Y", where="Song", group=2),
    _c("take-previous", "Edit", "The take before", "Shift+Y", where="Song", group=2),
    _c("takes", "Edit", "Takes and comping...", "Control+Shift+Y", group=2),
    _c("where", "Edit", "Where exactly: the playhead and the clip there", "Slash", where="Song", group=2),
    _c("clip-beat-earlier", "Edit", "The clip a beat earlier", "Shift+Left", where="Song", group=3),
    _c("clip-beat-later", "Edit", "The clip a beat later", "Shift+Right", where="Song", group=3),
    _c("clip-bar-earlier", "Edit", "The clip a bar earlier", "Control+Shift+Left", where="Song", group=3),
    _c("clip-bar-later", "Edit", "The clip a bar later", "Control+Shift+Right", where="Song", group=3),
    _c("nudge-earlier", "Edit", "The clip earlier by the nudge amount", "Comma", where="Song", group=3),
    _c("nudge-later", "Edit", "The clip later by the nudge amount", "Period", where="Song", group=3),
    _c("slip-earlier", "Edit", "Slip: inside the clip earlier", "Shift+Comma", where="Song", group=3),
    _c("slip-later", "Edit", "Slip: inside the clip later", "Shift+Period", where="Song", group=3),
    _c("trim-start-earlier", "Edit", "The clip's start earlier", "Control+Comma", where="Song", group=3),
    _c("trim-start-later", "Edit", "The clip's start later", "Control+Period", where="Song", group=3),
    _c("trim-end-earlier", "Edit", "The clip's end earlier", "Control+Shift+Comma", where="Song", group=3),
    _c("trim-end-later", "Edit", "The clip's end later", "Control+Shift+Period", where="Song", group=3),
    _c("nudge-amount", "Edit", "Nudge amount", kind="choose", group=4),
    _c("nudge-coarser", "Edit", "Nudge amount coarser", "Alt+Comma", where="Song", group=4),
    _c("nudge-finer", "Edit", "Nudge amount finer", "Alt+Period", where="Song", group=4),
    _c("quantize", "Edit", "Quantize the part at the playhead", "Q", where="Song", group=5),
    _c("quantize-how", "Edit", "Quantize, choosing how...", "Shift+Q", where="Song", group=5),
    _c("humanize", "Edit", "Humanize the part at the playhead", "U", where="Song", group=5),
    _c("humanize-how", "Edit", "Humanize, choosing how much...", "Shift+U", where="Song", group=5),
    _c("midi-transform", "Edit", "Transform notes: transpose, invert, reverse, strum...", "X", where="Song", group=5),
    _c("midi-variation", "Edit", "A variation of the part at the playhead", "V", where="Song", group=5),
    _c("insert-bars", "Edit", "Insert bars...", "Control+I", group=6),
    _c("delete-bars", "Edit", "Delete bars...", "Control+D", group=6),
    _c("copy-bars", "Edit", "Copy bars...", "Control+B", group=6),
    _c("paste-bars", "Edit", "Paste bars", "Control+Shift+B", group=6),

    # ----- Clip: audio editing (audioedit.py, ui_audioedit.py) -----
    _c("ae-trim-start", "Clip", "Trim the clip's start to the playhead", "Alt+[", where="Song"),
    _c("ae-trim-end", "Clip", "Trim the clip's end to the playhead", "Alt+]", where="Song"),
    _c("ae-fade-in-shape", "Clip", "Shape of the fade in..."),
    _c("ae-fade-out-shape", "Clip", "Shape of the fade out..."),
    _c("ae-xfade", "Clip", "Crossfade with the clip before..."),
    _c("ae-gain", "Clip", "The clip's own volume in decibels..."),
    _c("ae-reverse", "Clip", "Reverse", kind="check", group=1),
    _c("ae-pitch", "Clip", "Pitch, in semitones and cents...", group=1),
    _c("ae-pitch-up", "Clip", "A semitone higher", group=1),
    _c("ae-pitch-down", "Clip", "A semitone lower", group=1),
    _c("ae-invert", "Clip", "Phase invert", kind="check", group=1),
    _c("ae-mono", "Clip", "Mono", kind="check", group=1),
    _c("ae-stretch-tempo", "Clip", "Stretch to the song's tempo", group=2),
    _c("ae-stretch-bars", "Clip", "Stretch to a length in bars...", group=2),
    _c("ae-strip", "Clip", "Strip silence...", group=2),
    _c("ae-peak-next", "Clip", "Next peak in the clip", "Alt+Page Down", where="Song", group=3),
    _c("ae-peak-previous", "Clip", "Previous peak in the clip", "Alt+Page Up", where="Song", group=3),
    _c("ae-peak-loudest", "Clip", "The clip's loudest moment", "Alt+Home", where="Song", group=3),
    _c("ae-import", "Clip", "Bring in sound files at the playhead...", group=4),
    _c("ae-bounce", "Clip", "Bounce this track in place", group=4),
    _c("ae-freeze", "Clip", "Freeze this track", "F", where="Song", kind="check", group=4),
    _c("sampler-slice", "Clip", "Slice this clip into drum pads...", group=4),
    _c("sampler-notes", "Clip", "Turn a clip or sound file into notes...", group=4),
    _c("ae-hear", "Clip", "Hear each edit", kind="check", group=5),

    # ----- Song -----
    _c("play", "Song", "Play or stop", "Space"),
    _c("stop-here", "Song", "Stop, and the playhead stays there", "Shift+Space"),
    _c("record-notes", "Song", "Record what you play on this track", "R", where="Song"),
    _c("record-mic", "Song", "Record the armed tracks, or the microphone on this track", "Control+R", where="Song"),
    _c("arm", "Song", "Arm this track for recording", "Shift+R", where="Song", kind="check"),
    _c("armed", "Song", "What is armed, and how recording goes", "Shift+W"),
    _c("punch", "Song", "Punch in and out", "Shift+P", where="Song", kind="check"),
    _c("rec-options", "Song", "Recording options: punch points, pre-roll, count-in...", "Control+Shift+I"),
    _c("loop", "Song", "Loop", "L", where="Song", kind="check", group=1),
    _c("loop-start", "Song", "The loop starts at this bar", "[", where="Song", group=1),
    _c("loop-end", "Song", "The loop ends after this bar", "]", where="Song", group=1),
    _c("loop-forget", "Song", "Forget the marked bars", "Shift+L", where="Song", group=1),
    _c("click", "Song", "Click on each beat", "C", kind="check", group=1),
    _c("go-bar", "Song", "Go to a bar...", "Control+G", group=2),
    _c("bar-next", "Song", "The playhead a bar on", "Right", where="Song", group=2),
    _c("bar-previous", "Song", "The playhead a bar back", "Left", where="Song", group=2),
    _c("beat-next", "Song", "The playhead a beat on", "Control+Right", where="Song", group=2),
    _c("beat-previous", "Song", "The playhead a beat back", "Control+Left", where="Song", group=2),
    _c("go-start", "Song", "The start of the song", "Home", where="Song", group=2),
    _c("go-end", "Song", "The end of the song", "End", where="Song", group=2),
    _c("what-here", "Song", "What is at the playhead, on every track", "W", group=2),
    _c("state", "Song", "Tempo, key, time signature and where the playhead is", "T", group=2),
    _c("video-timecode", "Song", "Video time code at the playhead", "Alt+Shift+T", group=2),
    _c("faster", "Song", "Tempo 5 faster", "Plus", group=3),
    _c("slower", "Song", "Tempo 5 slower", "Minus", group=3),
    _c("tempo-here", "Song", "Tempo change at the playhead...", "Shift+T", group=3),
    _c("tempos", "Song", "Tempo changes...", "Control+Shift+P", group=3),
    _c("meter-here", "Song", "Time signature from this bar...", "Control+Shift+T", group=3),
    _c("meter-grouped", "Song", "Grouped time signature from this bar...", group=3),
    _c("follow-key", "Song", "Recorded loops follow the song's key", "K", kind="check", group=3),
    _c("midi-scale", "Song", "Scale of the song...", "Shift+K", where="Song", group=3),
    _c("marker-add", "Song", "Add a marker at the playhead", "Control+J", group=4),
    _c("markers", "Song", "Markers...", "Control+Shift+J", group=4),
    _c("marker-next", "Song", "Next marker", "J", where="Song", group=4),
    _c("marker-previous", "Song", "Previous marker", "Shift+J", where="Song", group=4),
    _c("marker-number", "Song", "Go to marker 1 to 9", "Control+1 to Control+9", group=4),
    _c("video-chapters", "Song", "Markers from the video's chapters", group=4),
    _c("section-name", "Song", "Name the section that starts here...", "Control+H", group=5),
    _c("sections", "Song", "Sections...", "Control+Shift+H", group=5),
    _c("section-next", "Song", "Next section", "H", where="Song", group=5),
    _c("section-previous", "Song", "Previous section", "Shift+H", where="Song", group=5),
    _c("chords", "Song", "Chord track...", "Control+Shift+C", group=6),
    _c("chord-here", "Song", "The chord at the playhead", "Shift+C", group=6),
    _c("chord-add", "Song", "Add chords at the playhead...", group=6),
    _c("chord-guess", "Song", "Guess the chords from the parts", group=6),
    _c("chord-hear", "Song", "Hear the chords while playing", kind="check", group=6),
    _c("chord-sound", "Song", "Sound for hearing the chords", kind="choose", group=6),
    _c("chord-make-track", "Song", "Make a track from the chords", group=6),
    _c("chord-clear", "Song", "Delete the chords", group=6),
    _c("song-words", "Song", "This song's words", kind="choose", group=7),

    # ----- Track -----
    _c("track-menu", "Track", "The track's menu", ("Enter", "Menu", "Shift+F10"), where="Song"),
    _c("about-loop", "Track", "About the loop at the playhead", "I", where="Song"),
    _c("sound", "Track", "Sound...", "O", where="Song", group=1),
    _c("midi-out", "Track", "MIDI output to hardware...", "Shift+O", where="Song", group=1),
    _c("sound-settings", "Track", "Settings of the sound...", "P", where="Song", group=1),
    _c("effects", "Track", "Effects of this track...", "E", where="Song", group=1),
    _c("rec-input", "Track", "Input and monitoring...", "Shift+I", where="Song", group=1),
    _c("monitor", "Track", "Monitoring: off, on, automatic", "Shift+M", where="Song", group=1),
    _c("sends", "Track", "Sends and output...", "B", where="Song", group=1),
    _c("automation", "Track", "Automation...", "A", where="Song", group=1),
    _c("switch-on", "Track", "Switch a crashed sound on again", group=1),
    _c("mute", "Track", "Mute", "M", where="Song", kind="check", group=2),
    _c("solo", "Track", "Solo", "S", where="Song", kind="check", group=2),
    _c("louder", "Track", "Louder", "Control+Up", where="Song", group=2),
    _c("quieter", "Track", "Quieter", "Control+Down", where="Song", group=2),
    _c("pan-left", "Track", "To the left", "Alt+Left", where="Song", group=3),
    _c("pan-right", "Track", "To the right", "Alt+Right", where="Song", group=3),
    _c("pan-left-fine", "Track", "A little to the left", "Alt+Shift+Left", where="Song", group=3),
    _c("pan-right-fine", "Track", "A little to the right", "Alt+Shift+Right", where="Song", group=3),
    _c("pan-centre", "Track", "Back to the centre", "Alt+Down", where="Song", group=3),
    _c("octave-up", "Track", "An octave higher", "Shift+Up", where="Song", group=3),
    _c("octave-down", "Track", "An octave lower", "Shift+Down", where="Song", group=3),
    _c("follow-chords", "Track", "Follow the chord track", "Shift+F", where="Song", kind="check", group=3),
    _c("key-up", "Track", "Up to the next key: C, D, E, F", "Shift+Page Up", where="Song", group=3),
    _c("key-down", "Track", "Down to the next key", "Shift+Page Down", where="Song", group=3),
    _c("half-up", "Track", "A half step higher", "Control+Shift+Page Up", where="Song", group=3),
    _c("half-down", "Track", "A half step lower", "Control+Shift+Page Down", where="Song", group=3),
    _c("track-key", "Track", "Key of this track", where="Song", kind="choose", group=3),
    _c("rename", "Track", "Rename...", "Shift+F2", where="Song", group=4),
    _c("move-up", "Track", "Move up", "Alt+Shift+Up", where="Song", group=4),
    _c("move-down", "Track", "Move down", "Alt+Shift+Down", where="Song", group=4),
    _c("delete-track", "Track", "Delete this track", "Control+Delete", where="Song", group=4),
    _c("mpe", "Track", "MPE: each note its own bend, pressure and slide", where="Song", kind="check", group=5),

    # ----- Mix -----
    _c("song-louder", "Mix", "The whole song louder", "Control+Shift+Up"),
    _c("song-quieter", "Mix", "The whole song quieter", "Control+Shift+Down"),
    _c("loudness", "Mix", "How loud is the whole song", "Control+L"),
    _c("loudness-track", "Mix", "How loud is this track on its own", "Control+Shift+L"),
    _c("song-effects", "Mix", "Effects of the whole song...", "Shift+E", where="Song", group=1),
    _c("song-automation", "Mix", "Automation of the whole song...", "Shift+A", where="Song", group=1),
    _c("record-automation", "Mix", "Record automation", "Control+Shift+A", kind="check", group=1),
    _c("automation-mode", "Mix", "How recording writes", kind="choose", group=1),
    _c("new-bus", "Mix", "New bus...", "Shift+B", where="Song", group=2),
    _c("mixer", "Mix", "Mixer: every track, bus and the song, with channel strips...", "F7", group=3),
    _c("levels", "Mix", "Levels now: this track and the whole song", "F8", group=3),
    _c("levels-all", "Mix", "Levels now of every track and bus", "Shift+F8", group=3),
    _c("meter-report", "Mix", "Since playing began: loudness, true peak, loudest moment, mono check, overs",
       "Control+F8", group=3),
    _c("pan-law", "Mix", "Pan law", kind="choose", group=3),

    # ----- Tools -----
    _c("play-notes", "Tools", "Play notes", "N", where="Song", kind="check"),
    _c("notes", "Tools", "Notes list...", "F2", where="Song"),
    _c("midi-roll", "Tools", "Hi-hat roll...", "D", where="Song"),
    _c("midi-roll-again", "Tools", "The last roll again", "Shift+D", where="Song"),
    _c("midi-generate", "Tools", "Generate notes...", "G", where="Song"),
    _c("midi-generate-again", "Tools", "Another take of the generated notes", "Shift+G", where="Song"),
    _c("say-notes", "Tools", "Say each note as it is played", "F4", kind="check"),
    _c("touch-pads", "Tools", "Touch pads: drum pads, XY pad, notes pad...", "Control+Shift+D"),
    _c("keyboards", "Tools", "MIDI keyboards", "Control+M"),
    _c("midi-controls", "Tools", "MIDI controls...", "Control+Shift+M"),
    _c("midi-clock", "Tools", "MIDI clock to hardware..."),
    _c("midi-panic", "Tools", "All notes off (hardware MIDI panic)"),
    _c("mic-check", "Tools", "Check the microphone...", "Control+Shift+R", group=1),
    _c("sampler-make", "Tools", "Sampler: play a sound across the keys...", group=1),
    _c("sampler-kit", "Tools", "Drum sampler: a kit of your own sounds...", group=1),
    _c("sampler-edit", "Tools", "Edit this track's sampler or drum kit...", group=1),
    _c("sampler-save", "Tools", "Keep this track's sampler in My instruments...", group=1),
    _c("get-library", "Tools", "Get the loop library", group=2),
    _c("get-samples", "Tools", "Get sampled instruments", kind="choose", group=2),
    _c("get-everything", "Tools", "Get every collection of sampled instruments...", group=2),
    _c("get-instruments", "Tools", "Get more instruments...", group=2),
    _c("install-all-instruments", "Tools", "Install all packs of instruments...", group=2),
    _c("gm-set", "Tools", "Real instruments' sound set", kind="choose", group=2),
    _c("get-played-grooves", "Tools", "Get played grooves", group=2),
    _c("get-effects", "Tools", "Get more effects...", group=2),
    _c("windows-plugins", "Tools", "Windows plugins...", group=2),
    _c("look-plugins", "Tools", "Look for new plugins", group=2),
    _c("keys-window", "Tools", "Keys: change any command's key...", group=3),
    _c("macro-record", "Tools", "Record a macro", "Alt+Shift+M", kind="check", group=3),
    _c("macros", "Tools", "Macros...", group=3),
    _c("run-macro", "Tools", "Run a macro", kind="choose", group=3),
    _c("run-script", "Tools", "Run a script", kind="choose", group=3),
    _c("scripts-folder", "Tools", "Open the scripts folder", group=3),
    _c("surface", "Tools", "Control surface (Mackie Control)", kind="choose", group=3),

    # ----- View -----
    # (The lines that show and hide the parts of the window come first;
    # ui_menus.py makes them from HIDEABLE.)
    _c("go-library", "View", "Go to Library", ("Alt+B", "Alt+K"), group=1),
    _c("go-search", "View", "Go to Search", "Alt+R", group=1),
    _c("go-loops", "View", "Go to the list of loops", ("Alt+L", "Alt+I", "Alt+G"), group=1),
    _c("go-song", "View", "Go to Song", "Alt+S", group=1),
    _c("go-tempo", "View", "Go to Tempo", "Alt+P", group=1),
    _c("go-key", "View", "Go to Key", "Alt+Y", group=1),
    _c("go-meter", "View", "Go to Time signature", "Alt+M", group=1),
    _c("go-messages", "View", "Go to Messages", "Alt+A", group=1),
    _c("played-grooves", "View", "Go to Played grooves", group=1),
    _c("played-kind", "View", "Played grooves: beats or fills", kind="choose", group=1),
    _c("played-length", "View", "Played grooves: lengths", kind="choose", group=1),
    _c("bbt", "View", "Positions as bars, beats and ticks", "Alt+Slash", kind="check", group=2),
    _c("words", "View", "Words", kind="choose", group=2),
    _c("verbosity", "View", "How much is said", kind="choose", group=2),
    _c("verbosity-next", "View", "Say more or less: the next of everything, less, the least", "Alt+Shift+V", group=2),
    _c("preview", "View", "Preview loops with the song", "P", where="Loops", kind="check", group=3),
    _c("preview-key", "View", "Previews follow the song's key", kind="check", group=3),
    _c("preview-louder", "View", "Previews louder", "Control+Up", where="Loops", group=3),
    _c("preview-quieter", "View", "Previews quieter", "Control+Down", where="Loops", group=3),

    # ----- Help -----
    _c("guide", "Help", "Guide", "F1"),
    _c("keys", "Help", "Keys", "Shift+F1"),
    _c("find", "Help", "Find a command...", "F3"),
    _c("whats-new", "Help", "What's new in Sona Studio"),
    _c("about", "Help", "About Sona Studio"),
]

BY_ID = {c.id: c for c in COMMANDS}


def hide_id(part):
    """The id of the View line that shows or hides a part."""
    return "show-" + part


def view_lines():
    """The View lines that show and hide parts, as commands."""
    return [Command(hide_id(p), "View", f"Show {name}", (), "", "check", 0) for p, name in HIDEABLE]


def everything():
    """Every command, with the View lines for the parts, in menu order."""
    out = []
    for menu, _m in MENUS:
        if menu == "View":
            out += view_lines()
        out += [c for c in COMMANDS if c.menu == menu]
    return out


def in_menu(menu):
    return [c for c in everything() if c.menu == menu]


# ----- keys as words and as GTK accelerators -----

_NAMES = {"Comma": "comma", "Period": "period", "Slash": "slash", "Space": "space", "Delete": "Delete",
          "Page Down": "Page_Down", "Page Up": "Page_Up", "Enter": "Return", "Plus": "plus", "Minus": "minus",
          "[": "bracketleft", "]": "bracketright", "Menu": "Menu", "Home": "Home", "End": "End",
          "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right"}
_MODS = {"Control": "<Control>", "Shift": "<Shift>", "Alt": "<Alt>"}


def accelerator(keys):
    """A key as written ("Control+Shift+V") as GTK writes it
    ("<Control><Shift>v"); None when it is not one key (a range)."""
    if not keys or " to " in keys:
        return None
    parts = keys.split("+")
    if keys.endswith("+"):          # (no key is written so; "Plus" is)
        return None
    *mods, name = parts
    out = ""
    for m in mods:
        if m not in _MODS:
            return None
        out += _MODS[m]
    if name in _NAMES:
        name = _NAMES[name]
    elif re.fullmatch(r"F\d{1,2}", name):
        pass
    elif len(name) == 1 and name.isalnum():
        name = name.lower()
    else:
        return None
    return out + name


def keys_words(cmd):
    """Its keys, as said: "Control+Y or Control+Shift+Z"."""
    return " or ".join(cmd.keys)


def with_keys(cmd, keys_of=None):
    """The command with the person's own keys (keys.py), if they have any."""
    if keys_of is None:
        return cmd
    keys = tuple(keys_of(cmd))
    return cmd if keys == cmd.keys else cmd._replace(keys=keys)


def where_words(cmd):
    return f" in {cmd.where}" if cmd.where else ""


def path_words(cmd):
    """As Find a command shows it: "Track > Automation..., A in Song"."""
    label = cmd.label.rstrip(".")
    words = f"{cmd.menu} > {label}"
    if cmd.keys:
        words += f", {keys_words(cmd)}{where_words(cmd)}"
    return words


def find(words, commands=None):
    """The commands whose label, menu or keys have every word typed, in
    menu order."""
    commands = everything() if commands is None else commands
    wanted = [w for w in re.split(r"\s+", (words or "").lower().strip()) if w]
    if not wanted:
        return list(commands)
    found = []
    for c in commands:
        text = f"{c.menu} {c.label} {' '.join(c.keys)} {c.where}".lower()
        if all(w in text for w in wanted):
            found.append(c)
    return found


# ----- the key list (Shift+F1) and the guide -----

def key_list(keys_of=None, extra=()):
    """Every command by menu, as plain text for the key list; keys_of
    gives a command's keys as the person has them (keys.py); extra: their
    macros and scripts, which have menus of their own here."""
    lines = ["Every command, by menu (the menu bar: F10, or Alt and the menu's letter):"]
    if keys_of is not None:
        lines[0] += " Your own keys are shown: Tools, Keys changes them."
    groups = [(menu, f"Alt+{mnemonic[mnemonic.index('_') + 1].upper()}") for menu, mnemonic in MENUS]
    for menu in dict.fromkeys(c.menu for c in extra):
        groups.append((menu, "Find a command, F3"))
    for menu, letter in groups:
        lines.append("")
        lines.append(f"  {menu} ({letter})")
        listed = in_menu(menu) if letter.startswith("Alt+") else [c for c in extra if c.menu == menu]
        for c in [with_keys(c, keys_of) for c in listed]:
            if c.keys:
                lines.append(f"    {c.label.rstrip('.')}: {keys_words(c)}{where_words(c)}")
            else:
                lines.append(f"    {c.label.rstrip('.')}")
    return "\n".join(lines)


def _html(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def guide_html(keys_of=None):
    """The commands as the guide lists them (section 17, between its
    two markers); tools/commands-in-guide.py writes it there. With
    keys_of, the person's own keys (the guide Sona Studio opens is then a
    copy made with them: ui_power.py)."""
    out = []
    for menu, mnemonic in MENUS:
        letter = mnemonic[mnemonic.index("_") + 1].upper()
        out.append(f'<h4 id="menu-{menu.lower()}">{menu} (Alt+{letter})</h4>')
        out.append("<ul>")
        for c in [with_keys(c, keys_of) for c in in_menu(menu)]:
            line = _html(c.label.rstrip("."))
            if c.keys:
                line += ": " + " or ".join(f"<kbd>{_html(k)}</kbd>" for k in c.keys) + _html(where_words(c))
            out.append(f"<li>{line}</li>")
        out.append("</ul>")
    return "\n".join(out)


GUIDE_START = "<!-- commands: made from sonastudio/commands.py by tools/commands-in-guide.py -->"
GUIDE_END = "<!-- commands: end -->"


# ----- what is shown, kept for next time -----

def view_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sona-studio", "view.json")


def load_view(path=None):
    """The parts of the window the person hid (a set of HIDEABLE ids)."""
    try:
        with open(path or view_path(), encoding="utf-8") as f:
            hidden = json.load(f).get("hidden", [])
    except (OSError, ValueError, AttributeError):
        return set()
    known = {p for p, _n in HIDEABLE}
    return {p for p in hidden if p in known}


def save_view(hidden, path=None):
    path = path or view_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"hidden": sorted(hidden)}, f)
    os.replace(tmp, path)
