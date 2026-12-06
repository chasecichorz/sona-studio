# Sona Studio (first proof)

A music program made for listening and the keyboard. This folder is step 1
of the plan: prove that the sound engine runs on Sona, hosts a real
instrument, plays a looping pattern, and is driven from a window that says
everything.

It is not yet part of the installed system. Build and try it with:

    nix build .#sona-studio
    ./result/bin/sona-studio

## The two parts

- `engine/` is `sona-studio-engine`: Tracktion Engine (on JUCE) in C++,
  with no window. It reads one JSON object per line on standard input and
  answers each with one JSON line on standard output. Everything else it
  prints goes to standard error.
- `sona-studio` is the window: Python and GTK 3, built like Sona Media
  Center. It starts the engine and speaks through the screen reader
  (or spd-say when the reader can't take announcements).

JUCE's own accessibility does not work on Linux, which is why the window
is ours and the engine has none.

## Keys

Tab moves between Instruments, Tempo, Settings and Log. Enter loads an
instrument. Space plays and stops the loop. P changes the pattern (drums,
bass, chords). Minus and Plus change the tempo by 5 (Up and Down in the
Tempo field too). In Settings, Left and Right change the setting, with
Shift by more. [ and ] step through the instrument's presets. Control+E
saves the loop as a WAV file in Music, Sona Studio. T says where things
are. F1 says the keys.

## Engine commands

Every command may carry an "id", which comes back in its answer. Every
answer has "ok": true, or "ok": false and an "error" in plain words.

- `hello`: the versions, and the sound device in use.
- `scan` (`fresh`: true forgets what was found before): looks for VST3 and
  LV2 instruments; answers with `instruments`. Looks in the usual places,
  VST3_PATH, LV2_PATH, and lib/vst3 and lib/lv2 under every folder in
  SONA_STUDIO_PLUGIN_PATH, ~/.nix-profile, /etc/profiles/per-user/USER and
  /run/current-system/sw. What was found is kept for next time.
- `instruments`: what the last scan found.
- `load` `plugin`: an id (or name) from the list; it goes on track 1 in
  place of the one before.
- `params`: the instrument's settings: index, name, value in words,
  normalised (0 to 1), steps (0 for a smooth one).
- `param_set` `index` `value` (0 to 1); `param_step` `index` `steps` (+1
  or -1) `big` (true for a tenth instead of a hundredth).
- `preset` `step` (+1 or -1) or `index`: the instrument's programs.
- `tempo` `bpm` (30 to 300).
- `pattern` `bars` (1 to 16), `fill` (bars to fill, 4 if left out),
  `notes` (each `pitch`, `beat` in quarter notes, `length`, `velocity`).
  The loop is set to the filled bars.
- `loop` `bars`; `play`; `stop`; `state` (playing, bar, seconds, bpm).
- `render` `path` (absolute) `bars`: a 44.1 kHz 16-bit WAV of the loop;
  sound left ringing at the end is folded onto the start so it loops.
- `quit`.

With `SONA_STUDIO_AUDIO=null` the engine uses no sound card: a stand-in
device runs in real time and throws the sound away, and `state` tells how
loud it was (`null_peak`). The tests use it.

## Licences

Tracktion Engine is GPL 3 or later (or commercial); JUCE is AGPL 3 (or
commercial). Together the engine is under AGPL 3 terms. Surge XT, which
comes with it, is GPL 3.
