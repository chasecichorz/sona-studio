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
    number of times), delete, undo and redo with words, mute and solo, the
    song file. No window, so the tests try it all.
  - `drums.py`: Sona Studio's own drum kit, worked out from numbers when
    the package is built (no samples of anyone else's).
  - `engine.py`: talks to the engine.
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

## Song files

`NAME.sona-song` in Music, Sona Studio: JSON with `"format":
"sona-studio-song"`, version 1, the name, tempo, key, and the tracks, each
with its sound and its loops (where each starts, in beats, and a copy of the
loop's notes, so a song sounds the same when the loops that come with Sona
Studio change).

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
- `song`: `bpm`, and `tracks`, each `{"id", "sound", "gain_db", "audible",
  "clips": [{"start", "length", "notes": [{"pitch", "beat" (from the
  clip's start), "length", "velocity"}]}]}`. A sound is
  `{"kind": "plugin", "plugin": "Surge XT", "patch": "/path.fxp"}`,
  `{"kind": "sampler", "samples": [{"path", "note", "gain_db"}]}` or
  `{"kind": "synth"}` (Tracktion's own, when Surge XT is missing). Tracks
  are matched by id and an instrument is only made again when its sound
  changed, so the whole song is sent after every change, even while it
  plays.
- `audition` `sound` `notes` `length` `gain_db`: plays one loop on its own,
  round and round, at the song's tempo. `audition_stop`.
- `play` `from` (a beat) `loop` ([start, end] or null); `stop`; `state`
  (playing, beat, bar, seconds, the sound device's state).
- `render` `path` (absolute) `start` `end` `tail` (seconds kept for notes
  ringing on, 2) `wrap` (fold that tail onto the start, for loops): a 44.1
  kHz 16-bit WAV of the tracks that can be heard.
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
looping, muting and stopping. `--demo FOLDER` leaves a 16-bar example song
made by pasting loops.

## Licences

Tracktion Engine is GPL 3 or later (or commercial); JUCE is AGPL 3 (or
commercial). Together the engine is under AGPL 3 terms, and so is the
package. Surge XT, which comes with it, is GPL 3. The loops and the drum
kit are Sona's own.
