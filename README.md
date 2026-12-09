# Sona Studio

A music program made for listening and the keyboard. This early first
version makes songs from loops, the way Logic does: hear loops, copy one,
move the playhead to a bar, paste. The plan it follows is steps 1 to 3 of
the Sona music studio plan: the engine with a real instrument, the loop
browser with Sona's own loops, and the song with play, loop, undo, save and
export. The keys are in README.txt (section "Sona Studio") and behind F1.

Build and try it with:

    nix build .#sona-studio
    ./result/bin/sona-studio

## The parts

- `sona-studio` is the window: Python and GTK 3, built like Sona Media
  Center. Every list and field has a name; what it has to say goes to the
  screen reader as an announcement (spd-say when the reader can't take
  those) and into Messages, apart from playhead moves, which are only
  said.
- `sonastudio/` holds what the window and the tests share:
  - `loops.py`: the 50 loops and the sounds that play them. Loops are
    written as notes: beats (so they keep the song's tempo) and, apart from
    drums, steps of the song's scale (so they keep its key). Loops that
    share a chord pattern ("Pop", "Ballad", ...) fit together.
  - `song.py`: tracks with loops at places in beats, paste (and paste a
    number of times), delete, undo and redo with words, mute and solo,
    the volume of each track and of the whole song, the song file. No
    window, so the tests try it all.
  - `drums.py`: Sona Studio's own drum kit, worked out from numbers when
    the package is built (no samples of anyone else's).
  - `engine.py`: talks to the engine.
  - `notes.py`: notes in words, the way musicians say them ("C 4", "C
    major", "a quarter note", "bar 2 beat 3 and a half", "loud"), and
    which note each key of the computer plays.
  - `parts.py`: parts (what someone recorded, or notes changed by hand):
    making one from a recording, tidying its timing, changing its notes.
  - `ui_midi.py`: the window's side of MIDI keyboards, Play notes,
    recording and the Notes window. The window makes one `MidiUI` and
    calls it from a few places (keys first, engine events, when the
    track or the song changes). GTK is handed to it, so the modules
    above load with no display.
  - `library.py`: the loop library of recorded loops (below), the
    person's own loops in Music, Sona Studio, My loops, finding loops,
    and the credits written next to an exported song.
- `engine/` is `sona-studio-engine`: Tracktion Engine (on JUCE) in C++,
  with no window. It reads one JSON object per line on standard input and
  answers each with one JSON line on standard output. Everything else it
  prints goes to standard error. `main.cpp` is the song, the sounds and
  the commands; `midi.h` (which it includes) is MIDI keyboards, playing a
  track live and recording.

JUCE's own accessibility does not work on Linux, which is why the window
is ours and the engine has none.

## Sounds

Bass, keys and synths are Surge XT factory patches (Surge XT is GPL 3 and
comes with the package): the engine loads Surge XT as a VST3 and gives it
the patch file (`.fxp`) as its state. Drums are Tracktion's sampler with
the drum kit from `drums.py`, on the General MIDI drum notes. Each sound has
a gain in `loops.py` so they are about as loud as each other, and the
master is 6 dB down so a whole band does not clip.

## Volume, the click, too loud

A track's volume and the whole song's are whole decibels away from
"normal" (0): for a track, the gain its sound comes with (-30 to +12); for
the song, the master at -6 dB (-30 to +6). The window never says a level,
only the distance: "3 decibels quieter". Presses on the same thing, one
after another, are one thing to undo (`Song._volume_step`). The engine is
given the sums: `gain_db` of each track, and `master_db`.

The click is Tracktion's own click track (a higher sound on the first beat
of a bar). Tracktion adds it where the sound leaves for the sound card,
after the master, so it is never in a rendered file and is not counted as
the song's loudness. The engine turns it off while a loop is heard on its
own. It is a choice for the session, not part of the song.

Too loud: Tracktion measures the level after the master
(`EditPlaybackContext::masterLevels`); the engine keeps the loudest since
it was last asked and gives it as `peak_db` in `state`. Above 0 the sound
card or a 16-bit file cuts the sound off. The window asks four times a
second while the song plays (`check_loudness`). From the first time it is
over, it listens on for two seconds and then says the bar where it began
and the most it was over, once; it may say it again only after a volume,
mute or solo changed. The first two answers after such a change are passed
over: they still hold sound from before it. `render` reads the file it
made and says how loud it got.

## MIDI keyboards, playing notes, recording

Keyboards. Tracktion's own search for MIDI devices stays off (it rebuilds
its devices when the list changes, which stops a playing song). `MidiRig`
in `midi.h` opens the keyboards itself with JUCE, which tells it when the
list changes (on Linux through the ALSA sequencer's announcements), so a
keyboard plugged in is found at once, nothing is polled, and the song
goes on. The kernel's "Midi Through" is not taken for a keyboard. Nothing
is ever sent to a MIDI output.

Playing live. A message from a keyboard is handed from JUCE's MIDI thread
to the main thread, with the moment it arrived, and given to the track
that `live` named with `AudioTrack::injectLiveMidiMessage`; it sounds
from the start of the next block of sound. Notes, pitch bend, aftertouch,
the pedals and the modulation wheel are passed on, all on channel 1 (as
the song's own notes are). Program changes, bank select (controllers 0
and 32), volume and pan (7 and 10), data entry and "reset all controllers"
are not passed on: which sound a track has and how loud it is are the
song's business, and whoever makes a track's instrument sets its program.
When the track changes, what was held on the one before is let go (note
offs, and the pedal up if it was down), nothing more. Notes from the
window (`note`) take the same way.

Recording. The window asks for `record` with the beat to start from (a
bar's first beat). The engine starts playing four and a half beats before
it (before the start of the song, for bar 1: Tracktion allows that once a
one-bar count-in is asked for) and sets Tracktion's click range, inside
which the click sounds even when it is off, to the four beats of the
count-in. While recording, each note is put where the song was heard when
it arrived: the place being made at that moment, less the time sound
takes to come out (`MidiRig::songBeatHeardAt`). For that the engine keeps
a clock (`SongClock`): when the newest block of sound began, and where in
the song it starts. Where it starts comes from `SongClockPlugin`, a plugin
that changes nothing and sits on the master, so Tracktion hands it every
block with its place in the song. When the block began comes from the
stand-in sound device itself in the tests (exactly), and with a real
sound card from the plugin: the time it is reached, less the share of
the block's time that making it took so far (which Tracktion measures).
`SONA_STUDIO_CLOCK=plugin` makes the stand-in device use that second way,
so the test can measure it too. Played exactly on the clicks of the
stand-in device, notes land within a millisecond of the beat, either way.

How long sound takes to come out (`outputDelaySeconds`, also in the
answer to `midi`): nothing for the stand-in device; for a real one what
the device reports, one block more for ALSA (which plays a block after
what it already holds), and the delay of plugins that need time. Through
PipeWire the real delay is longer than ALSA reports, and nobody has
measured it: `SONA_STUDIO_RECORD_SHIFT_MS` adds to it (notes land that
much earlier), for trying on a real sound card.

A note that begins up to a quarter of a beat before the place (someone
coming in early on the first beat) begins at the place; notes played
earlier, in the count-in, are left out. With the pedal down a note lasts
until the pedal comes up. Only notes and how hard they were struck are
kept: no pitch bend, no controllers.

In the window (`ui_midi.py`): N turns Play notes on for the track (GDK
reports a held key once, then only repeats of the press, so a key that is
already down is passed over and its release ends the note); R records
and Space or R ends it; while recording every other key but the piano's,
C and F4 is swallowed; what comes back from `record_stop` goes through
`parts.from_recording`, which places the part as pasting would (on the
track if there is room, else another with the same sound, else a new
one). The engine is told the track to play (`live`) whenever the track
or the song changes.

## The loop library

About 8,000 recorded loops from the Freesound Loop Dataset (FSL10K,
Zenodo record 3967852; the dataset is CC BY 4.0, each loop has its own
licence). Sona keeps no copy: "Get the loop library" (`library.Job`, on a
thread of the window) does this on the person's computer:

1. Checks the room: what is left to download, plus about 4.3 GB for the
   finished library, plus a margin (about 13 GB in all at the start).
2. Downloads `FSL10K.zip` (8,841,802,341 bytes) and `annotations.zip`
   from Zenodo into `~/.local/share/sona-studio/download/`, going on from
   `NAME.part` with an HTTP range request when it was stopped (also after
   Sona Studio was closed: `state.json` says it should go on), retrying a
   few times on errors, and checking each file's md5. A damaged download
   is removed.
3. `library.build`: keeps only the loops under CC0 and CC BY 3.0 (8,050
   of 9,486; CC BY-NC and Sampling+ are never unpacked), turns each into
   FLAC with ffmpeg and measures its loudness (EBU R128) in the same run,
   eight at a time, into `~/.local/share/sona-studio/loops/` (or
   `$XDG_DATA_HOME`, or `$SONA_STUDIO_LIBRARY`). On the real dataset this
   took 49 seconds on a 20-thread desktop and made 4.0 GB. What was made is
   noted in `.work/done.jsonl`, so a stopped build goes on.
4. Writes `index.json` and removes the download.

`index.json`: `{"format": "sona-studio-loop-library", "version": 1,
"loops": [...]}`, each loop `{"id": "fsl-NUMBER", "fs_id", "name" (cleaned
of file endings and tempo words), "creator", "license" ("CC0" or "CC BY
3.0"), "url" (its Freesound page), "bpm", "bpm_from" ("expert": the
dataset's annotators, when they heard a steady tempo; else "creator": what
its maker gave; else "analysis"), "key" ({"root": 0-11, "mode"} or null),
"key_from" ("expert" first: if most of them heard no key there is none;
else "analysis"), "key_sure" (experts, or analysis confidence 0.6 or
more), "category" (Drums, Bass, Keys, Guitar, Synths, Pads, Vocals, Other:
from words in its name, else what the experts heard, else its tags),
"styles", "tags", "pack", "downloads", "rating", "file", "seconds",
"lufs", "gain_db" (to about -20 LUFS, between -20 and +15 dB), "beats"
(whole beats at its tempo), "file_bpm" (the tempo that fits the file
exactly, when it is cut cleanly on a beat), "clean_cut"}`.

Tonal loops are moved to the song's key when the key is sure and the loop
is not drums, the nearer way round (never more than 6 semitones); a minor
loop in a major song goes to the relative minor. K turns this off for the
song.

`python3 checks/studio-test.py --library FOLDER --real FSL10K.zip
annotations.zip` makes the library from a downloaded copy and counts what
is in it.

## Song files

`NAME.sona-song` in Music, Sona Studio: JSON with `"format":
"sona-studio-song"`, version 2, the name, tempo, key, `follow_key`,
`volume` (the whole song's, 0 when left out, as in songs made before it
was there), and the tracks, each with its sound, its `volume` and its
loops (where each starts, in beats, and
a copy of the loop's notes, so a song sounds the same when the loops that
come with Sona Studio change).

A recorded loop is kept as a copy of its index entry with `"kind":
"audio"`, `"source"` (`"library"` or `"mine"`), and `"file"` relative to
the library folder or to My loops, with its tempo, length in beats, key and
gain. Tracks of recorded loops have the sounds `audio-drums`,
`audio-bass`, ... and `audio-mine`. A song whose loop files are missing
opens, says which, plays the rest, and keeps them when saved. Version 1
songs open as before; an older Sona Studio skips recorded loops.

Exporting a song with recorded loops also writes `NAME credits.txt`: the
CC BY loops (title, creator, Freesound page, licence), then the CC0 ones
with thanks.

A part (something recorded, or notes changed by hand) is kept like one of
the loops written as notes, with `"kind": "part"`: `"name"` ("Part 3"),
`"sound"`, `"bars"`, and `"notes"`, each `{"pitch" (the real MIDI note),
"beat" (from the part's start), "length", "velocity"}`. Its notes are not
steps of the scale, so a part does not follow the song's key; its places
are beats, so it follows the tempo. The version of the song file is still
2: an older Sona Studio opens a part as a loop written as notes and plays
it right (its drum loops already had real notes), it only has no keys to
record or change one.

## Engine commands

Every command may carry an "id", which comes back in its answer. Every
answer has "ok": true, or "ok": false and an "error" in plain words.
Places are beats from the start (beat 0 is bar 1; four beats a bar).

- `hello`: the versions, and the sound device in use.
- `scan` (`fresh`: true forgets what was found before): looks for VST3 and
  LV2 instruments; answers with `instruments`. Looks in the usual places,
  VST3_PATH, LV2_PATH, and lib/vst3 and lib/lv2 under every folder in
  SONA_STUDIO_PLUGIN_PATH, ~/.nix-profile, /etc/profiles/per-user/USER and
  /run/current-system/sw. `instruments`: what the last scan found.
- `song`: `bpm`, `master_db` (the level of everything together; -6 when
  never given), and `tracks`, each `{"id", "sound", "gain_db", "audible",
  "clips": [{"start", "length", "notes": [{"pitch", "beat" (from the
  clip's start), "length", "velocity"}]}]}`. A sound is
  `{"kind": "plugin", "plugin": "Surge XT", "patch": "/path.fxp"}`,
  `{"kind": "sampler", "samples": [{"path", "note", "gain_db"}]}`,
  `{"kind": "synth"}` (Tracktion's own, when Surge XT is missing) or
  `{"kind": "audio"}` (no instrument: recorded loops). A clip of a
  recorded loop is `{"start", "length", "name", "audio": {"file" (full
  path), "bpm" (its own tempo), "beats" (one time round, at that tempo),
  "stretch" (follow the song's tempo and go round; false: play once, as
  it is), "semitones", "gain_db"}}`. A loop that must be stretched or
  moved in key is stretched once, for the song's tempo, with Signalsmith
  Stretch's exact mode (the whole loop at once, with its end before it and
  its start after it, so every beat is on time to the sample and it joins
  up with itself), kept in `~/.cache/sona-studio/stretched/PID/` while the
  song or the loop being heard uses it, and played as it is. (Tracktion's
  real-time stretching at this version put stretched beats 10 to 100 ms
  out.) A missing file is a `problem`, and the clip is left out. Tracks
  are matched by id and an instrument is only made again when its sound
  changed, and a clip that is the same as last time (and at the same
  tempo) is left alone (`setClips`), so the whole song is sent after
  every change, even while it plays. (Making every clip again each time
  struck the notes that were sounding a second time.)
- `audition` `sound` `notes` `length` `gain_db`: plays one loop on its own,
  round and round, at the song's tempo. For a recorded loop, `sound` is
  `{"kind": "audio"}` and `audio` and `name` are as in a clip; a missing
  file is an error. `audition_stop`.
- `play` `from` (a beat) `loop` ([start, end] or null); `stop`; `state`
  (playing, beat, bar, seconds, `click`, `peak_db`: the loudest the song
  got since `state` was last asked, -100 for nothing, above 0 too loud;
  the sound device's state).
- `click` `on` (true or false; left out: the other way round): a click on
  each beat while the song plays.
- `render` `path` (absolute) `start` `end` `tail` (seconds kept for notes
  ringing on, 2) `wrap` (fold that tail onto the start, for loops): a 44.1
  kHz 16-bit WAV of the tracks that can be heard. The answer has `peak`
  (the loudest sample; 1 is full level) and `too_loud` (it reached full
  level, so the sound is cut off there). Tracktion does not write over a
  file that is already there (the old one stays, and it reports nothing),
  so the song is rendered to `.NAME.PID-N.part.wav` beside it, which then
  takes its place.
- `live` `track` (a track's id, or null): the track that keyboards and
  `note` play from now on. Keys still held on the track before are let
  go. The answer has `instrument`: whether that track has one.
- `note` `on` `pitch` `velocity`: a note from the window (the computer's
  keys), as if played on a keyboard. With `ms` it is let go by itself
  after that long (to hear one note). An error when there is no track to
  play or it has no instrument. `notes_off`: lets go of everything held
  live.
- `midi`: looks for keyboards again and answers with `keyboards` (their
  names), `track`, `recording` and `output_delay_ms`.
- `midi_echo` `on`: the window is told each note a keyboard plays (to
  say its name, or to add it to a list).
- `record` `from` (a beat) `count_in` (beats, 4): records what is played
  on the track `live` named, while the song plays along, after a count-in
  that clicks whether the click is on or not. `record_stop`: stops, and
  answers with `notes` (`[{"pitch", "beat" (from the start of the song),
  "length", "velocity"}]`), `from` and `end`. `state` has `recording`.
  `play`, `stop`, `audition` and `render` end a recording and throw its
  notes away.
- `midi_test`, only when `SONA_STUDIO_TEST_MIDI` is set (the tests):
  `connect`/`disconnect` a keyboard that is not there, `message` ([status,
  data, data], as if it had just arrived from a keyboard), and
  `play_on_clicks` (a note) `count` `ms`: a player who plays that note at
  the very moment each click is heard in the stand-in sound device.
- `quit`.

Besides answers the engine sends lines of its own, with `"event"`:
`ready`; `midi_connected` and `midi_disconnected` (`name`, and
`keyboards`: all that are connected now), once for each keyboard that is
there when the engine starts and whenever one is plugged in or taken out;
`note` (`on`, `pitch`, `velocity`) for each note a keyboard plays, while
`midi_echo` is on; `midi_unused` (`reason`: "no track" or "no
instrument"), once for a track, when a keyboard is played and there is
nothing to play.

With `SONA_STUDIO_AUDIO=null` the engine uses no sound card: a stand-in
device runs in real time and throws the sound away, and `state` tells how
loud it was (`null_peak`). The tests use it. `SONA_STUDIO_DEBUG=1` prints
each command (engine) and each key (window) on standard error.

Tracktion looks for new MIDI devices every few seconds and, when the list
changes, rebuilds its devices, which stops a playing song; on PipeWire the
list changes once just after starting. So the engine turns that looking
off, and finds MIDI keyboards itself (above).

The engine looks for the next command every 2 milliseconds (it was 10): a
note from the computer's keys waits there. Each line is given the moment
it arrived, which is when a `note` is taken to have been played.

## Tests

`checks/studio-test.py`: `--model` (the loops and songs, part of the
programs check) and the full test with the engine (the `studio` flake
check): a loop pasted at bar 3 must start at bar 3 to the millisecond,
every sound must be heard and not be too loud, hearing a loop, playing,
looping, muting and stopping; a track and the whole song 6 decibels down
and up, measured in the sound file, one of them exported a second time
under the same name; the click (heard when on, not when off, not with a
loop heard on its own, not in a sound file); and a song that is too loud,
told apart while it plays and in its sound file. `--demo FOLDER` leaves a 16-bar example song
made by pasting loops.

MIDI (`midi_model_tests`, `midi_engine_tests`): in `--model`, the words
for notes, chords, lengths, places and loudness, parts made from a
recording, copy and paste, tidying, and changing notes. With the engine
(a second one, started with `SONA_STUDIO_TEST_MIDI=1`): a made-up
keyboard plugged in and taken out while a song plays, which must go on;
live notes on a track, how soon they sound, and that it is that track
which plays them; the pedal; a track with no instrument; a player who
plays exactly on the clicks while recording, whose notes must be within
3 ms of the beats (with both ways of feeding the clock); the count-in
before the start of the song; and the recorded part played back and
exported. No MIDI device is needed or used, and the check runs where
there is no sound hardware at all.

The loop library is tried on a tiny made-up dataset the test makes (with a
CC BY-NC and a Sampling+ loop that must be left out): choosing tempo, key,
kind and style; downloading from a local web server (stopped and gone on
with, a damaged file, a server error); finding loops; songs with recorded
loops, missing ones and credits (all in `--model`); and with the engine,
making the library with ffmpeg, a 2-bar loop at 90 lasting 2 bars in a
song at 120 with every beat within a few milliseconds, a loop in A minor
sounding in C in a C minor song, and loudness.

## Licences

Tracktion Engine is GPL 3 or later (or commercial); JUCE is AGPL 3 (or
commercial). Together the engine is under AGPL 3 terms, and so is the
package. Surge XT, which comes with it, is GPL 3. The loops and the drum
kit are Sona's own. The recorded loops are not part of the package: each
person downloads them, and each keeps its own licence (CC0 or CC BY 3.0).
