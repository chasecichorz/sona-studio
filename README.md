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
  - `sounds.py`: another sound for a track (Sona Studio's own, a Surge
    XT patch, any instrument plugin), effects, and what is said about
    them; the lists the Sounds window shows; how loud a chosen sound is
    played. No window. Its functions take the song and return words.
  - `ui_plugins.py`: the Sounds, Settings and Effects windows and a
    track's menu (GTK; only lists and keys, the rest is in `sounds.py`).
- `engine/` is `sona-studio-engine`: Tracktion Engine (on JUCE) in C++,
  with no window. It reads one JSON object per line on standard input and
  answers each with one JSON line on standard output. Everything else it
  prints goes to standard error. `main.cpp` is the song, playing and
  rendering; `plugins.h` (included by it) is looking for plugins,
  instruments, effects, their settings and their state.

JUCE's own accessibility does not work on Linux, which is why the window
is ours and the engine has none.

## Sounds

Bass, keys and synths are Surge XT factory patches (Surge XT is GPL 3 and
comes with the package): the engine loads Surge XT as a VST3 and gives it
the patch file (`.fxp`) as its state. Drums are Tracktion's sampler with
the drum kit from `drums.py`, on the General MIDI drum notes. Each sound has
a gain in `loops.py` so they are about as loud as each other, and the
master is 6 dB down so a whole band does not clip.

## Another sound for a track, settings, effects

**A track's sound.** `track["sound"]` stays what it was (it says which
loops belong on the track and which octave their notes sit in);
`track["instrument"]` is what plays instead, when someone chose a sound in
the Sounds window (O):

    {"kind": "sona", "sound": "warm-pad", "name": "Warm pad"}
    {"kind": "surge", "patch": "patches_factory/Pads/MKS-70 Warm Pad", "name": ...}
    {"kind": "plugin", "plugin": KEY, "name": ..., "plugin_name": ...,
     "program": 3 | "midi_program": 0, "midi_bank": 0}

with `gain_db` (the balance, below) and `state` (once its settings were
changed). The track takes the sound's name. A plugin is named by a key
that stays the same when its file moves, which on NixOS is at every
update: `LV2:` and its URI, or `VST3:Name:` and the number JUCE makes from
its class id. (JUCE's own identifier has the path in it.)

The Sounds window's kinds (`sounds.kinds`): Sona Studio's own sounds; the
General MIDI Synth's 128 instruments in their 16 families, as "Real
instruments", when that plugin (x42-gmsynth) is there: it has no presets,
its instrument is chosen with a MIDI program change; Surge XT's patches by
category, the factory's and other people's together (2,900 or so; folders
that hold no playable sounds are left out), and the person's own from
Documents, Surge XT, Patches; then each other instrument plugin, whose own
programs are asked for when its kind is first shown. On a drum track:
drum kits (Sona Studio's, and the AVL kits, x42-avldrums, which use the
same General MIDI drum notes), then the other plugins. Search looks in
every kind. A track of recorded loops has no instrument.

**Hearing and balance.** Up and Down play the sound with the track's own
notes (the loop at the playhead). First the engine measures it (`measure`:
a short phrase rendered to a file, 0.6 seconds or so, kept in
`~/.cache/sona-studio/loudness.json` so each sound is measured once), and
the window gives it the gain that makes it as loud as the track's own
sound was, but never so much that its loudest moment goes over full level
(`sounds.balance`). That gain is kept with the instrument.

**An instrument in the engine.** Tracks are still sent whole after every
change. What makes a new instrument is only which plugin it is
(`Plugins::identityOf`); a patch, a program or a state is given to the one
that is there, and only when it changed. But never on top of something
given before: then the instrument is made anew first. (Surge XT given a
second patch came out about 2 dB louder than given that patch alone, and
a song must sound the same when it is opened again.) Making Surge XT anew
takes a fraction of a second. Loops and sounds are heard on one track for
each plugin, not one for each sound, or going through Surge XT's library
would load it thousands of times; plugins loaded only to be heard go when
the Sounds window closes (`audition_stop` with `forget`).

A MIDI program is sent by `ProgramSender`, a small plugin of ours placed
in front of the instrument: it puts the program change (and bank) at the
head of the notes when playing or rendering starts, after a jump, and
when the program is set, so it is right in an exported file too.

**Settings** (P; Enter on an effect). The engine lists a plugin's
parameters (`params`): for VST3 and LV2 the plugin's own (JUCE's, those
it lets a host automate, without the "MIDI CC" ones and Surge XT's unset
macros), with the group the plugin puts each in; for Tracktion's own
effects, Tracktion's. Values are 0 to 1 in the protocol; what is shown and
said is the plugin's own text for the value, with its unit. A step is 1
or 10 hundredths, or one place for a setting with places; when the text
does not change with that (many plugins call a switch a smooth setting),
the step goes on to where it does, so every press changes something that
can be heard and read. A typed value is one of the setting's place names,
a percentage, or a number the plugin reads itself; text with no number in
it is refused rather than given to the plugin (which would answer 0).
Surge XT gives 0 as the default of every setting, which is not where they
start: a plugin whose defaults are all 0 is taken to give none, and
Backspace then puts a setting back to how it was when the window was
opened. When a setting changes others (their names or values), the answer
lists them and the window changes those lines too.

When the window closes after a change, the plugin's whole state is asked
for (`plugin_state`) and kept in the song (`sounds.keep_state`), as one
thing to undo: `x1:PROGRAM:BASE64` for a VST3 or LV2 plugin (what the
plugin itself gives; JUCE's own base 64), `t1:XML` for one of Tracktion's.
The engine remembers what it handed out or was given (a hash), so sending
it back in `song` changes nothing, and another state (after undo, or from
a song file) is given to a new instance.

**Effects** (E, Shift+E): lists on a track (`track["effects"]`) and on the
song (`song.effects`), each `{"uid", "kind": "builtin" | "plugin", "type"
or "plugin", "name", "on", "state"}`. The engine keeps them in that order
after the track's instrument, or in the master's plugin list, matches them
by `uid` and only touches what changed, so a song goes on playing. "Off"
is Tracktion's bypass. The built-in ones are Tracktion's reverb, delay,
4-band equaliser, compressor, chorus, phaser and low-pass filter, under
plain names (`sounds.BUILTIN_EFFECTS`).

**Looking for plugins.** LV2 plugins are described by text files and are
read in the engine, all of them each time. VST3 plugins must be loaded to
be asked what they are, which is done in a second process: the engine's
own program, started again by Tracktion's scanner
(`PluginManager::startChildProcessPluginScan` in `main()`), from a thread
of the engine, one plugin at a time. A plugin that crashes takes only that
process with it; one that does not answer within 40 seconds
(`SONA_STUDIO_SCAN_TIMEOUT`) has it stopped. Both are noted (JUCE's
blacklist, kept with the list in `~/.config/SonaStudio`) and not tried
again until `scan` is given `fresh` (Shift+F5). VST3 plugins whose files are gone
from every folder (after an update, on NixOS) leave the list. The window
asks for a scan with F5 in the Sounds and Effects windows; the engine
also looks once by itself when a song first needs a plugin and none is
known. A plugin that is not there, or does not load, is said once when
the song is sent (not at every change), the rest plays, and it is tried
again after the next scan. A plugin that crashes while it plays still
takes the engine with it: only looking at plugins is safe from that.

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

A track that was given another sound has `"instrument"`, and a track or
the song with effects has `"effects"` (both as in "Another sound for a
track, settings, effects" above; effects are written without their
`uid`, which is given anew when the song is opened). They are only written
when there are any, so a song without them is the same file as before,
and an older Sona Studio, which does not know them, opens the song with
each track's own sound and no effects. A plugin's state can be long
(Surge XT's is about 90,000 letters).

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
- `scan` (`fresh`: true also tries again those that failed before):
  looks for VST3 and LV2 plugins; answers with `instruments` and `effects`
  (each `{"key", "name", "maker", "format", "category", "instrument",
  "id"}`), `failed` (names of those that crashed or did not answer) and
  `new` (what was not known before). With `background`: true it answers at
  once (`scanning`: true) and sends `{"event": "scanned", ...}` with the
  same lists when it is done. Looks in the usual places, VST3_PATH,
  LV2_PATH, and lib/vst3 and lib/lv2 under every folder in
  SONA_STUDIO_PLUGIN_PATH, ~/.nix-profile, /etc/profiles/per-user/USER and
  /run/current-system/sw. `instruments`: what the last scan found.
  `plugins`: the same lists without looking again, and `builtin`
  (Tracktion's effects, by type).
- `song`: `bpm`, `master_db` (the level of everything together; -6 when
  never given), `effects` (the whole song's; they stay as they are when it
  is left out), and `tracks`, each `{"id", "sound", "gain_db", "audible",
  "effects", "clips": [{"start", "length", "notes": [{"pitch", "beat" (from the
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
  A plugin sound may also have `"program"` (one of the plugin's own),
  `"midi_program"` and `"midi_bank"` (sent to it as MIDI), and `"state"`
  (which then counts instead of patch and program); `"plugin"` is a key or
  a name. An effect is `{"uid", "kind": "builtin", "type"}` or `{"uid",
  "kind": "plugin", "plugin"}`, with `"on"` and `"state"`.
- `audition_stop` with `forget`: true also lets go of the instruments that
  were only loaded to be heard (not Surge XT and the drum kit).
- `measure` `sound` `notes` `length`: the sound alone, rendered with no
  effects and before the song's volume; answers `rms_db` (while the notes
  last) and `peak_db`. Stops what is playing.
- The plugin a command means: `{"track": ID}` that track's instrument,
  `{"track": ID, "effect": UID}` one of its effects, `{"effect": UID}` one
  of the whole song's, `{"sound": {...}}` the instrument a sound is heard
  with (loaded if it is not).
  - `programs`: the plugin's own programs, `[{"n", "name"}]`, if it has
    more than one.
  - `params`: `[{"n", "name", "group", "text", "value", "default" (-1: the
    plugin does not say), "steps" (0: it moves smoothly)}]`.
  - `param` `n` and one of `value` (0 to 1), `text` (typed), `step` (1,
    -1, 10, -10), `to` ("lowest", "highest", "default"): answers `text`,
    `value`, `changed`, `understood` (false: the text was not), `no_default`
    and `others` (settings whose name or text changed with it).
  - `plugin_state`: `state`, for the song.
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

Sounds, settings and effects: `--model` tries the lists the Sounds window
shows, the words, undo and the song file. With the engine: a track given
a Surge XT patch is another sound (brighter or duller, or ringing on
where the other dies away) and within a few decibels of the one before;
undo gives the first sound back exactly; a setting changes the sound file,
comes back from a saved song given to new instruments, and goes with
undo; an echo rings on after the notes, not when switched off or with its
mix at the lowest, and comes back from a saved song; a low-pass filter on
the whole song dulls the exported file; an instrument and an effect that
are not on the computer are said once and the rest plays. With `--plugins
A:B:C` (packages with `lib/vst3` or `lib/lv2`; the flake check gives
x42-gmsynth, x42-avldrums, mda_lv2 and dexed, which are there for the test
only): the General MIDI Synth's piano dies away and its church organ does
not, also after the instrument was made anew; a drum track with an AVL
kit; two of Dexed's own programs are two sounds; an LV2 effect. With `cc`
on the PATH two made-up VST3 plugins are built, one that aborts when it is
loaded and one that never returns: a second engine must name both, go on
playing a song meanwhile and answer within a second, and not try them
again.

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
