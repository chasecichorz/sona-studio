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
  - `library.py`: the loop library of recorded loops (below), the
    person's own loops in Music, Sona Studio, My loops, finding loops,
    and the credits written next to an exported song.
- `engine/` is `sona-studio-engine`: Tracktion Engine (on JUCE) in C++,
  with no window. It reads one JSON object per line on standard input and
  answers each with one JSON line on standard output. Everything else it
  prints goes to standard error.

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
- `quit`.

With `SONA_STUDIO_AUDIO=null` the engine uses no sound card: a stand-in
device runs in real time and throws the sound away, and `state` tells how
loud it was (`null_peak`). The tests use it. `SONA_STUDIO_DEBUG=1` prints
each command (engine) and each key (window) on standard error.

Tracktion looks for new MIDI devices every few seconds and, when the list
changes, rebuilds its devices, which stops a playing song; on PipeWire the
list changes once just after starting. Sona Studio uses no MIDI devices
yet, so the engine turns that looking off.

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
