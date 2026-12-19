# Sona Studio

A music program made for listening and the keyboard. This early first
version makes songs from loops, the way Logic does: hear loops, copy one,
move the playhead to a bar, paste. The plan it follows is steps 1 to 3 of
the Sona music studio plan: the engine with a real instrument, the loop
browser with Sona's own loops, and the song with play, loop, undo, save and
export. The guide for users is `guide.html` (one HTML page in sections,
installed in share/doc/sona-studio, opened in the web browser by F1); the
short list of keys is the docstring of `sona-studio`, shown by Shift+F1
and `--help`. A new key goes in both, and in README.txt (section "Sona
Studio"). Every command also goes in `sonastudio/commands.py` (below):
the menu bar, Find a command, the commands part of Shift+F1 and the
guide's list of commands (written by `tools/commands-in-guide.py`) are
made from it, and `checks/studio-menus-test.py` fails when a key of the
docstring has no command, or a command no action.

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
  - `words.py`: the three word modes, producer (the default: exactly
    what Sona Studio always said), classical and jazz (View, Words; kept in
    `XDG_CONFIG_HOME/sona-studio/words.json` as `{"words": MODE}`; the
    first version's `{"musicians_words": true}` is read as classical).
    Classical: measure for bar, part for track, passage for part and clip,
    dynamics, tempo markings, notes as written. Jazz: bars and beats as
    counted, part for track, take for part, levels, jazz tempo words,
    "in F", chord symbols (`jazz_chord`), pushes, choruses. `text()`
    changes any text shown or said, keeping the names in the song; the
    window's `say`, `fill`, `set_row_text`, menus and questions go through
    it (`raw=True` for words a plugin owns, or already in the mode's
    words). Producer words say exactly what they always said
    (`checks/studio-words-test.py`, part of the programs check).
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
  - `sounds.py`: another sound for a track (Sona Studio's own, a Surge
    XT patch, any instrument plugin), effects, and what is said about
    them; the lists the Sounds window shows; how loud a chosen sound is
    played. No window. Its functions take the song and return words.
  - `ui_plugins.py`: the Sounds, Settings and Effects windows and a
    track's menu (GTK; only lists and keys, the rest is in `sounds.py`).
  - `guard.py`: what is done and said when a plugin crashed (below). No
    window. `ui_guard.py` is the window's side of it: starting the
    engine, and starting it again.
  - `windows.py`: Windows plugins through yabridge (below): the optional
    program's command, Sona Studio's own Wine folder, adding and removing
    a plugin, the words. No window. `ui_windows.py` is the Windows
    plugins window.
  - `pan.py`: a track's place between left and right, in words, with
    undo. No window.
  - `bars.py`: insert, delete, copy and paste bars of the whole song;
    pieces of loops; the names of a song's sections. No window.
  - `ui_arrange.py`: the window's side of those two: the keys, the
    questions, the lines of the track's menu for the whole song, and the
    list of sections.
  - `octave.py`: a track's octave (below). No window.
  - `controls.py`: the knobs and buttons of a MIDI controller that were
    given a job (below): what the song keeps, the program's own buttons
    and their file, the words. No window.
  - `ui_controls.py`: L in the Settings window, the MIDI controls window,
    and what happens when a knob is turned or a button pressed (GTK).
  - `midifile.py`: Standard MIDI Files (below): reading and writing them,
    a file into a song, a song into a file. No window.
  - `ui_midifile.py`: choosing a MIDI file to import or open, the
    question about the tempo, and writing the export (GTK).
  - `recordings.py`: recording from a microphone, what needs no window:
    the person's choice of input, the inputs there are, the words for a
    level, where takes go, a take as an item of the song.
  - `ui_mic.py`: the window's side of it: Control+R, Control+Shift+R and
    the "Check the microphone" window.
  - `ticks.py`: 960 ticks to a quarter note, the nudge amount (one
    setting for every nudge key, a beat to a tick) and positions as bars,
    beats and ticks, both kept in `XDG_CONFIG_HOME/sona-studio/positions.json`
    as `{"bbt": false, "nudge": "quarter"}`; `fine_words` says a place
    exactly, `parse` reads bar.beat.tick. No window.
  - `ui_nudge.py`: the keys of micro edits (Comma, Period, Slash, with
    Shift, Control, Alt), the lines of the track's menu for the whole song and the clip menu's, and G
    in the Notes window.
  - `clips.py`: the clip at the playhead: the next and previous one,
    moving it, splitting it, moving, slipping and trimming it by the nudge
    amount, and a clip of sound's own volume, normalizing
    and fades (kept in its loop as "clip": {"db", "fade_in", "fade_out"},
    fades in beats). No window.
  - `levels.py`: how loud the song or a track is, in words. No window.
  - `templates.py`: a song's tracks kept as a template, and a new song
    from one. No window.
  - `commands.py`: every command once: its menu, its line, its keys,
    where they work, and whether it is a command, a switch or a choice;
    the access keys of the menus and of the parts of the window; what
    View hides, kept in `XDG_CONFIG_HOME/sona-studio/view.json` as
    `{"hidden": [...]}`; the key list and the guide's list made from it;
    finding a command by words. No window.
  - `ui_menus.py`: the menu bar made from it (lines never greyed out; a
    switch is a check line, a choice a submenu, each line's key shown as
    its shortcut, which screen readers read), what each command does
    (the same as its key), View, the access keys, Alt pressed alone, and
    Find a command (F3).
  - `keys.py`: the person's own keys over the commands' own
    (`XDG_CONFIG_HOME/sona-studio/keys.json`), keys as pressed and as
    written, which command a key is where, clashes, and the keys no
    command may have (the screen reader's, the Sona desktop's from
    `/etc/sona/keys`, the window's). `macros.py`: macros
    (`macros.json`), recording them, their steps, one undo for a macro.
    `scripts.py`: the scripts folder (`XDG_DATA_HOME/sona-studio/scripts`
    and `example-scripts/`), running one in a Python of its own on a
    pickled copy of the song, checking and applying what it gave back;
    `scriptapi.py`: what a script sees (`studio`). `verbosity.py`: how
    much is said. `surface.py`: Mackie Control read and answered, with a
    host the window gives it. No window in any of them.
  - `ui_power.py`: the window's side of those: the person's keys first
    for every key, the Keys, Macros and Undo history windows, running
    macros and scripts, a control surface (the engine's "surface" news and
    "surface_send"), MPE on a track.
  - `ui_edit.py`: the window's side of those three: Page Down and Up,
    Shift and the arrows, Control+K, Shift+Enter (the clip's menu),
    Shift+Space, Control+L, and the whole song's lines in the track's menu for how loud,
    exporting the marked bars or each track, and templates.
- `sona-sound-editor` is a second program, Sona Sound Editor (below),
  with its own menu entry (`sona-sound-editor.desktop`), guide
  (`sound-editor-guide.html`, F1) and key list (its docstring, Shift+F1
  and `--help`). `sonastudio/sounddoc.py` is its sound, with no window;
  `sonastudio/soundeditor.py` its commands, keys and settings.
- `windows-plugins.nix` is the optional program "Windows plugins for Sona
  Studio" (yabridge and the Wine it needs).
- `engine/` is `sona-studio-engine`: Tracktion Engine (on JUCE) in C++,
  with no window. It reads one JSON object per line on standard input and
  answers each with one JSON line on standard output. Everything else it
  prints goes to standard error. `main.cpp` is the song, playing,
  rendering and the commands; `plugins.h` (which it includes) is looking
  for plugins, instruments, effects, their settings and their state;
  `midi.h` (which it includes too) is MIDI keyboards, playing a track
  live and recording; `pan.h` is a track's place between left and right
  and the Auto pan effect; `controls.h` is the knobs and buttons of a
  MIDI controller that were given a job (an endless knob's "mode": its
  clicks, counted from where the setting is); "surface" makes a MIDI
  device a control surface whose messages go to the window as they
  come, and "surface_send" answers it; a track's "mpe" keeps each note's
  channel (`midi.h`) and tells its instrument with the MPE Configuration
  Message, one controller a block apart (Vitalium: its own MPE Enabled
  and Pitch Bend Range); `audioin.h` is recording from a
  microphone; `guard.h` is what makes a plugin that crashes say its
  name; `levels.h` measures a sound file: its loudest sample and where it
  is, and its loudness in LUFS (ITU-R BS.1770), for "render" with
  "measure" and for "file_peak".

JUCE's own accessibility does not work on Linux, which is why the window
is ours and the engine has none.

## Sona Sound Editor

A second program in this package: one sound file, edited by ear, the
way a sound editor such as GoldWave works (not a copy of it: its own
name, layout and words). No tracks, bars, tempo or loops: places are
frames, said in minutes, seconds and milliseconds. Command
`sona-sound-editor [FILE]`, menu entry "Sona Sound Editor".

- The sound being edited is a working file in
  `XDG_CACHE_HOME/sona-sound-editor/PID/` (32-bit float WAV at the
  file's own rate and channels; a new file after each change, so the
  engine never plays a file that changed under it). Every change is one
  `replace(a, b, raw)`: frames a to b become a raw file's frames. What
  was there is kept in a raw file of its own for undo (100 steps), so
  undo is exact, sample for sample.
- ffmpeg (already in this package) reads the file, writes it back in its
  own kind (the same codec, bits and bit rate; Save asks once before it
  writes over the file) and makes the destructive effects: volume,
  normalize (astats, then volume), fades, reverse, mono (pan), pitch and
  tempo (its Rubber Band filter), speed (asetrate), mix paste (amix) and
  noise reduction (afftdn, its FFT denoiser, with the noise floor
  measured from noise the person selected, or from the quietest stretch).
  These are written into the file, so ffmpeg does them sample for sample
  rather than the engine, which plays them live in a song.
- The engine plays the working file (a song of one audio clip at 60 beats
  a minute, `soundeditor.engine_song`) and finds stretches of sound and
  silence (`file_scan`) for Alt+arrows and Strip silence (the thresholds
  and padding of Sona Studio's own Strip silence, `audioedit.py`).
- Recording (Control+R) is `parecord` (pulseaudio, in this package) into a
  raw file, stopped by its own process number, then inserted at the cursor.
- Settings: `XDG_CONFIG_HOME/sona-sound-editor/settings.json`
  (`{"hear-moves": true, "hear-edits": true, "folder": ...}`).
- The sound's list leaves its letters to the program (`a11y.own_letter_keys`),
  so S, [ and ] arrive with Linda running.
- Tests (in Sona): `checks/sound-editor-test.py` (the commands and keys
  with no engine, in the programs check; every edit and effect on real
  audio with ffmpeg and the engine, in the "studio" check) and
  `checks/sound-editor-keys-test.py` (the keys typed with Linda running in
  a virtual machine, `nix build -L .#sona-sound-editor-keys-test`).

## Sounds

Bass, keys and synths are Surge XT factory patches (Surge XT is GPL 3 and
comes with the package): the engine loads Surge XT as a VST3 and gives it
the patch file (`.fxp`) as its state. Drums are Tracktion's sampler with
the drum kit from `drums.py`, on the General MIDI drum notes. Each sound has
a gain in `loops.py` so they are about as loud as each other, and the
master is 6 dB down so a whole band does not clip.

More instruments and effects come with the package (`plugins` in
`package.nix`, on `SONA_STUDIO_PLUGIN_PATH`), for the Sounds and Effects
windows: x42-gmsynth (the General MIDI Synth, "Real instruments"),
x42-avldrums (five kits of real recorded drums), Dexed, the Dragonfly
reverbs and master_me (offered as "Automatic mastering",
`sounds.PLAIN_EFFECTS`). Their licences are under "Licences" below.

Since December 10, 2026 also (about 95 MB more):

- Odin 2, its VST3 plugin only (`odin2-vst3` in `package.nix`, copied out
  of nixpkgs' odin2, which has it in four forms, 160 MB). It has no
  programs; its 260 factory sounds (`assets/Soundbanks/Factory Presets`
  in its source, JUCE ValueTrees written as binary) are made into VST3
  presets when the package is built (`sonastudio/odin.py`: the tree as
  XML, `copyXmlToBinary`, as the "Comp" chunk), in
  `share/sona-studio/vst3-presets/TheWaveWarden/Odin2/GROUP/`, which the
  wrapper names in `SONA_STUDIO_VST3_PRESETS`; `sounds.vst3_preset_folders`
  looks there after the person's own folder. The makers' marks ("[RS]")
  are taken out of the names.
- Vitalium, the GPL build of Vital, VST3 only (`vitalium`, copied out of
  DISTRHO Ports, 430 MB with about forty plugins). It has no sounds of its
  own. DISTRHO Ports has 17 LV2 presets for it by unfa, with no licence of
  their own written anywhere (only the repository's GPL), so they are
  left out. No other free set with a clear licence was found.
- ZynAddSubFX, its LV2 instrument and its 1,150 LV2 presets
  (`zynaddsubfx-lv2`): without its window, whose library brings a second
  C compiler with it (about 280 MB); the plugin's own path to the banks
  folder (used by the window) is taken out with remove-references-to. JUCE
  gives the presets as programs, named "BANK: NNNN-NAME.xiz";
  `sounds.program_name` makes that "NAME, BANK", and the bank is kept as
  `"group"` (for the demo). LV2 presets have no fixed order, so a program
  is kept with its name too (`"program_name"`); the engine looks for the
  program by that name when the number names another (`ensureInstrument`).
- DrumGizmo (LV2), and its kits on request (`sonastudio/kits.py`; see
  Sampled instruments).
- Geonkick (GPL 3, a drum synthesizer, LV2), its plugin with sixteen
  drums and the kits and kicks of its own presets (`geonkick-lv2` in
  `package.nix`; `sonastudio/kits.py`). As it comes it was silent in the
  engine: its .ttl puts its outputs in port groups (Out1 to Out16 and
  Audition) but names no `pg:mainOutput`, and JUCE's LV2 host
  (`findStableBusOrder`) then makes the group whose URI sorts first the
  main bus: `#Audition`, which only plays what Geonkick's own screen tries
  out. The copy that comes with Sona Studio adds `pg:mainOutput multi:Out1`
  and nothing else; the drums then sound, measured and rendered. Its kits
  (Time kit, the Dark Side of Synth kit, Unfa's kit, the Digital samba
  kit) are drum kits on drum tracks, and its 44 single kicks (SP kick
  presets, Toni Link's techno kicks, Harald Revery's kicks) a kind of
  their own there. Like DrumGizmo, Geonkick chooses its kit only on its
  own screen, so a track keeps `"geonkick": "TimeKit/TimeKit.gkit"` (under
  `SONA_STUDIO_GEONKICK`, the presets folder) and the engine is given the
  kit's JSON as Geonkick's LV2 state (`#state`), made anew each time:
  every drum on output 1, on every MIDI channel, not "tuned" (a tuned drum
  sounds on every key), and moved to its General MIDI key
  (`GEONKICK_KITS`, the kit's own key to the General MIDI one; a drum with
  no place keeps its key, below the General MIDI drums). A single kick is
  a kit of two copies of it, on keys 36 and 35, so a drum loop on its
  track plays only its kicks. Left out: Geonkick Single (one drum), the
  AVL kit preset (16 MB of samples in one JSON file, and the real AVL kits
  come anyway) and the bells. Licences: Time kit, the Dark Side of Synth
  kit, Unfa's kit and Toni Link's kicks CC BY 4.0, the Digital samba kit
  CC BY-SA 4.0, the SP kicks and Harald Revery's kicks CC0; the credits
  file names them (`kits.geonkick_credits_text`).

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
update: `LV2:` and its URI, `VST3:Name:` and the number JUCE makes from
its class id, or `VST:Name:` and a VST2 plugin's own four-letter id (JUCE
calls VST2 "VST"; Name is the file's name there). (JUCE's own identifier
has the path in it.)

The Sounds window's kinds (`sounds.kinds`): Sona Studio's own sounds; the
General MIDI Synth's 128 instruments in their 16 families, as "Real
instruments", when that plugin (x42-gmsynth, which comes with the
package) is there: it has no presets, its instrument is chosen with a MIDI
program change; Surge XT's patches by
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
plain names (`sounds.BUILTIN_EFFECTS`), and Sona Studio's own Auto pan
("Pan, and Auto pan" below). When the engine ends, the whole song's
effects are let go before the song is (kept until after it, the engine
ended with "double free or corruption").

**With MIDI and recording** (`midi.h`, `ui_midi.py`). Live notes go into
the track in front of its plugins, so they pass the `ProgramSender` and
play the instrument the track was given, through its effects; they never
carry a program change, and the one set stays. A recorded part takes the
track's `sound` (not its instrument), so it lands on the same track and
is played by whatever the track has. The recording clock is a plugin of
the MIDI side on the master's plugin list, where the whole song's effects
are too: `setEffects` only ever touches the effects it made itself. The
track's menu (`ui_plugins.track_menu`) has both sides' actions. While Play
notes is on, its letters win (`MidiUI.key_press` sees every key first):
E, O and P play notes and open nothing; Enter and the Menu key still open
the track's menu, which leads to the three windows.

**Looking for plugins.** LV2 plugins are described by text files and are
read in the engine, all of them each time. VST3 and VST2 plugins must be
loaded to be asked what they are, which is done in a second process: the engine's
own program, started again by Tracktion's scanner
(`PluginManager::startChildProcessPluginScan` in `main()`), from a thread
of the engine, one plugin at a time. A plugin that crashes takes only that
process with it; one that does not answer within 40 seconds
(`SONA_STUDIO_SCAN_TIMEOUT`) has it stopped. Both are noted (JUCE's
blacklist, kept with the list in `~/.config/SonaStudio`) and not tried
again until `scan` is given `fresh` (Shift+F5). VST3 and VST2 plugins whose files are gone
from every folder (after an update, on NixOS) leave the list. The window
asks for a scan with F5 in the Sounds and Effects windows; the engine
also looks once by itself when a song first needs a plugin and none is
known. That is not enough in a new account, where a song with only a
drum track needs no plugin: the Sounds window then offered Sona Studio's
drum kit as the only one, and the Effects window only Sona Studio's own
effects. So `plugins` says `"unlooked": true` when nothing was looked for
in this run and either no plugin is known at all, or a VST3 that was
known is no longer where it was (after an update), or the folders plugins
are looked in are not what they were at the last look (`foldersChanged`:
each folder and the names in it, kept with the list as `sonaFolders`; an
update that brought new instruments while the old copy of Surge XT stayed
on the computer left a person with Surge XT alone), and the window
(`ui_plugins.with_plugins`) then asks for a look in the background,
says "Looking for plugins." if that takes more than a moment, and opens
the Sounds or Effects window when the engine is done. The list is kept between runs, so usually nothing is looked for at
the start; but JUCE finds an LV2 plugin by its URI among the bundles it
has read, and reads them only when looking, so before the first LV2
plugin of a run is loaded the LV2 folders are read once (or no LV2 plugin
outside the usual places, which is all of them on NixOS, would load). A plugin that is not there, or does not load, is said once when
the song is sent (not at every change), the rest plays, and it is tried
again after the next scan. A plugin that crashes while it plays, or
when it is loaded for a song, takes the engine with it: the next part
is about that.

The second process is always ended. JUCE only asks it to end, over the
pipe between the two, and a process that is stuck inside a plugin never
reads that (such processes used to stay for ever, one more with each
scan). So the engine ends every scan process it started by its process
number (`endScanProcesses` in `plugins.h`: its own children whose command
line has `--PluginScan:`): when it gives up on a plugin, when a scan is
over, and when it quits. And the scan process watches for the engine
(`endWithEngine`): if the engine is gone without having ended it, it
ends itself, even while its main thread is stuck.

**VST2.** JUCE hosts VST2 plugins only when it is built with the VST2
headers, which Steinberg no longer gives out and whose licence is not
free. The engine is built with FST instead ("Free Studio Technology",
IOhannes zmoelnig, GPL 3 or later, pinned by commit in `package.nix`), a
header written without Steinberg's, with the same names; GPL 3 goes with
the AGPL 3 of JUCE and the engine. `CMakeLists.txt` puts its files where
JUCE looks (`pluginterfaces/vst2.x/aeffect.h`) and changes one line:
FST leaves the size of a speaker arrangement's list of speakers open
(`speakers[]`), JUCE counts on room for eight there, as hosts give it,
and asked for less memory than it then wrote, so every VST2 plugin
crashed the scan; with `speakers[8]` the sizes are as JUCE thinks. The
build stops if that line ever changes. Plugins built with old JUCE (the
DISTRHO ports, such as Dexed's and TAL's VST2 builds) need an X display
to load: with no display (only ever in tests) they are named as failed.
Linux VST2 plugins are `.so` files, looked for in `~/.vst`, `~/.lxvst`,
`/usr/lib/vst`, `VST_PATH`, `LXVST_PATH`, and `lib/vst` and `lib/lxvst`
under the same folders as the other formats. JUCE names a VST2 plugin on
Linux after its file (`master_me-vst`); the lists use the plugin's own
name (`plainName` in `plugins.h`, and `GuardedPlugin::getName`), and add
`"file"`. A plugin there in several formats is offered once
(`sounds.usable`): VST3, else LV2, else VST2. A VST2 plugin's programs
are its own programs, like any plugin's (`programs`).

**CLAP (`engine/clap.h`).** Sona Studio includes a native `juce::AudioPluginFormat`
(`ClapPluginFormat`) and `juce::AudioPluginInstance` (`ClapPluginInstance`)
built against the official CLAP C headers (`nixpkgs#clap`, MIT). `.clap`
files are searched in `~/.clap`, `/usr/lib/clap`, `/usr/local/lib/clap`,
`CLAP_PATH`, and `lib/clap` under `SONA_STUDIO_PLUGIN_PATH` and Nix profiles.
Scanning runs out-of-process (`sona-studio-engine --ClapScan FILE`) with
the same scan timeout watchdog as VST3 and VST2 so crashing or hanging
plugins are skipped and blacklisted safely. Every CLAP plugin is wrapped
by `GuardedPlugin` (`guard.h`) and supports audio/note ports, CLAP note
and MIDI1 events both ways, parameters (`CLAP_EXT_PARAMS` with live
events and `flush`), state (`CLAP_EXT_STATE`), latency (`CLAP_EXT_LATENCY`),
tail (`CLAP_EXT_TAIL`), transport info, and thread-check/log host
extensions. Format priority (`sounds.usable` and `Plugins::find`) is
VST3, then CLAP, then LV2, then VST2.

## Hardware MIDI output and MIDI clock (`engine/midiout.h`, `hardware.py`, `ui_hardware.py`)

- **Track MIDI out (`Shift+O` in Song):** a track may carry `"midi_out":
  {"port", "channel", "program", "bank", "mute_internal"}` (omitted when
  off). `MidiOutPlugin` sits at the front of the track's plugin list,
  remaps channel messages to `channel` (1..16), sends Bank Select +
  Program Change when configured, tracks active notes to release them on
  stop, and clears the MIDI buffer when `mute_internal` is true. During
  offline render (`rc.isRendering`) it sends nothing to hardware.
- **MIDI clock (`Tools > MIDI clock to hardware`):** a song may carry
  `"midi_clock": {"ports": [...], "transport": true}` (omitted when
  default). `MidiClockPlugin` on the master plugin list emits 24 PPQN
  clock pulses (`0xF8`) derived from `edit.tempoSequence` (following
  tempo changes), plus `Start` (`0xFA`), `Song Position Pointer` (`0xF2`)
  + `Continue` (`0xFB`), and `Stop` (`0xFC`).
- **Real-time sender:** outgoing packets are pushed from the audio thread
  into a lock-free ring buffer drained by a dedicated sender thread.
- **Engine commands & events:** `midi_outputs` (lists outputs and clock
  state), `midi_clock` (`ports`, `transport`), `midi_panic` (All Notes Off
  + Sustain Off on all open ports), `midi_out_log` (tests only, with
  `SONA_STUDIO_TEST_MIDI=1` or `SONA_STUDIO_TEST_MIDI_OUT=1`, returning
  recorded events sent to stand-in ports `"Test Synth"` and `"Test Drum
  Machine"`). Event `{"event": "midi_outputs", "outputs": [...]}` when
  outputs are hot-plugged or unplugged.

## Packs of more effects

Seven optional packs (`effect-packs.nix`): LSP, Calf, x42, Airwindows, Chow,
ZamAudio and Guitar (Guitarix and GxPlugins), each only the LV2 or VST3
plugins the engine uses, without their own windows and without meters,
analyzers and side-chain plugins. Each is a Sona program,
`sona-studio-effects-ID` (`SONA_PROGRAMS` in `sona-tools/sona`,
`sona-tools/popular.json`, the overlay in `sona.nix`, the flake), installed
into `/run/current-system/sw/lib/lv2` or `lib/vst3`, where the engine looks.
Its file `share/sona-studio/effect-packs/ID.json` says it is there
(`effectpacks.installed`). The Effects window's "Get more effects..." opens
`ui_effectpacks.py`, which runs `sona --percent-lines add PACKAGE` as Sona
Manager does (`sudo -n`, else `pkexec`; `SONA_STUDIO_SONA` names a stand-in),
then has the engine look again and says how many effects are new.
`sounds.PACK_EFFECTS` gives the most useful ones plain names, offered
first; `sounds.HIDDEN_EFFECTS` are not offered. Tests:
`checks/studio-effects-test.py` (`--model` in the programs check; the
`studio-effects` check plays all 391 effects in the engine).

## Packs of more instruments, and sound sets

Five optional packs and two sound sets (`instrument-packs.nix`),
`sona-studio-instruments-ID`, wired like the effect packs (overlay,
flake, `SONA_PROGRAMS`, `popular.json`; marker
`share/sona-studio/instrument-packs/ID.json`; `instrumentpacks.py`;
`ui_instrumentpacks.py`, which is the Get more effects window with other
words). obxd-tal (OB-Xd, TAL-NoiseMaker, Wolpertinger: LV2 from
DISTRHO Ports), string-machine (its LV2 without the UI bundle), helm,
jc303 (VST3), synthv1 (LV2; Qt 6; the engine is started with
`QT_QPA_PLATFORM=offscreen` so a Qt plugin does not stop it with no
display). Helm's 274 patches only open in its window: `helm_sounds` lists
them and `engine_sound` hands one to Helm as its state
(`urn:juce:stateBinary`, the patch file as it is, as Geonkick's kits).
TAL-NoiseMaker's and String Machine's programs get plain names and kinds
(`plain_program`, `order_by_kind`); some plugins get plain names
(`PLAIN_NAMES`).

Sound sets: `gmsynthWith` builds x42's gmsynth.lv2 again with another
soundfont in place of GeneralUser_LV2.sf2 and the plugin URI
`urn:sona-studio:gmsynth:ID` (FluidR3 GM and MuseScore General, both MIT;
gmsynth reads only .sf2). The choice of set is the person's
(`instruments.json`); `kinds()` builds the Real instruments from it; a
track keeps its plugin; `engine_plugin` plays a set that is not here from
GeneralUser GS. "Install all packs" (Alt+A) runs one `sona add` with
every package. Tests: `checks/studio-instruments-test.py` (`--model` in
the programs check; the `studio-instruments` check plays every
instrument of every pack in the engine and compares them).

## Windows plugins

yabridge runs a VST3 or VST2 plugin made for Windows in Wine, in a process of its
own beside the engine, and gives the engine an ordinary Linux VST3 that
talks to it. It is not part of Sona Studio's package: with its Wine
(`wineWow64Packages.yabridge`, 9.21; Sona's own Wine is another version)
it is about 1.9 GB, so it is the optional program
`sona-studio-windows-plugins` (`windows-plugins.nix`; `SONA_PROGRAMS` in
`sona-tools/sona`, `sona-tools/popular.json`, the overlay in `sona.nix`).
That package is yabridge, yabridgectl and one command of the same name:
`info` (JSON: where yabridge is, the versions), `ctl ARGS` (yabridgectl,
which finds yabridge through `NIX_PROFILES`), and `wine`, `wineserver`,
`wineboot ARGS` (that Wine; it is not linked into `bin`, where Sona's own
`wine` is). `windows.helper()` finds the command on the PATH, or takes
`SONA_STUDIO_WINDOWS_PLUGINS`, which is how the tests give a stand-in.

Sona Studio keeps Windows plugins in a Wine folder of its own,
`~/.local/share/sona-studio/wine`, which is only ever used with that
Wine: `windows.Tools` sets `WINEPREFIX` on everything it runs, and
`WINEDLLOVERRIDES=mscoree,mshtml=`, so Wine never asks to install Mono or
Gecko (a window nobody could answer). The plugins are in the usual place
inside it, `drive_c/Program Files/Common Files/VST3`, where installers
put them too. VST2 plugins (`.dll` files) have no one usual place:
Sona Studio's is `drive_c/Program Files/VstPlugins`, which Wine's
registry names to installers (`HKLM\Software\VST`, `VSTPluginsPath`,
set once by `windows.tell_vst2_folder`), and `windows.VST2_FOLDERS` are
the other usual ones, looked in when they are there. A `.dll` is a VST2
plugin when it exports `VSTPluginMain` or `main` (`windows._pe_exports`
reads the program file's export table), so the libraries that come
beside a plugin are left alone.

Adding (`ui_windows.WindowsDialog.add`, on a thread): the Wine folder is
made the first time (`wineboot --init`, about 20 seconds); then either
the `.vst3` folders and files of a zip file or of a folder are copied in
(`add_from_zip` writes nothing else from the zip, and nothing outside the
VST3 folder; a plugin for Linux is refused with words, and so is a
32-bit one: nixpkgs builds yabridge without its 32-bit bridge), or an
installer
is run (`run_installer`): `.msi` through `msiexec /qn`, Inno Setup and
NSIS installers with their quiet arguments (told apart by what is in the
file, `installer_kind`), anything else with its window, and what is new
in the VST3 folder afterwards is the plugin. A VST2 `.dll` (chosen on its
own, or in a zip file or a folder) is copied into the VST2 folder. Then
`yabridgectl add` for the VST3 folder and the VST2 folders and
`yabridgectl sync` (`windows.sync`), which makes
`~/.vst3/yabridge/NAME.vst3` and `~/.vst/yabridge/NAME.so` (a small
library that loads yabridge, and a link to the Windows plugin). The
engine's ordinary scan finds them there.

The engine (`plugins.h`): a VST3 whose path has `/.vst3/yabridge/`, or a
VST2 whose path has `/.vst/yabridge/`, is a Windows plugin
(`isWindowsPlugin`). Its key is `VST3 Windows:Name:id` (or `VST
Windows:Name:id`), not `VST3:Name:id`, and it has `"windows": true` in the lists: the same
plugin may be there for Linux too, with the same name and class id (the
real test uses Surge XT's Windows build next to the Linux one). When a
song names a plugin only by name, the one for Linux wins. The window
shows "Name (Windows)" among the kinds of sound and "(a Windows plugin,
by ...)" among the effects.

The engine's environment (`windows.engine_env`, used by `ui_guard.start`
when the optional program is installed): yabridge's library in the
engine looks for `yabridge-host.exe` on the PATH and for its own other
half through `NIX_PROFILES`, so both get yabridge's folder added (an
installed program is in `/run/current-system/sw` anyway). And
`DBUS_SESSION_BUS_ADDRESS` is set to a socket that is not there: yabridge
sends a desktop notification, which Sona would say aloud, at every
plugin it loads on a computer whose memory locking limit is under 256 MB
(Sona's is 8 MB): "Low memory locking limit detected ...". The engine
uses no session bus itself. The advice still goes to the engine's
standard error.

After an update of the optional program the small libraries in
`~/.vst3/yabridge` may belong to another yabridge: `windows.needs_sync`
compares the command's real path with the one noted in
`~/.local/share/sona-studio/windows-plugins.json`, and
`ui_windows.sync_if_needed` runs `yabridgectl sync` again when Sona
Studio starts.

When the Windows side of a plugin dies while the song plays, yabridge
throws in the engine's sound thread; `GuardedPlugin` catches it and the
crash is reported with the plugin's name like any other (tried for real:
see the tests). When the Windows side does not start at all, yabridge
ends the engine from a thread of its own; `guard::loading` names the
plugin that was being loaded.

## When a plugin crashes

Plugins run inside the engine, so a crash in one is a crash of the
engine. The song lives in the window and is never lost; what the guard
adds is that the crash is survived without the person doing anything.

**The engine** (`guard.h`). Every VST3 and LV2 plugin is a
`GuardedPlugin`: Tracktion's `ExternalPlugin` under a type name of its
own, with a `CrashNote`: the start of a JSON line that names the plugin,
the track it is on and which effect it is, made ahead of time. Whenever
the engine hands the plugin something to do (a block of sound while
playing or exporting, getting ready, its settings read or changed, its
state given or asked for) the thread doing it points at that note
(`guard::running`, a `thread_local`) and stops pointing at it afterwards.
While a plugin is being made there is no `GuardedPlugin` yet, so
`Plugins::loadExternal` points at a note of its own. A handler for
SIGSEGV, SIGBUS, SIGILL, SIGFPE and SIGABRT (and for an exception nobody
caught) copies the note into a line, adds what was being done and the
signal, writes it to the window with `write()`, and ends the engine with
`_exit()`: nothing is used that could itself be broken after a crash (no
memory asked for, no lock). Each thread that runs plugins has a stack of
its own for the handler, so a plugin that ran out of stack is named too;
an alarm ends the engine two seconds later should even that get stuck.
The line starts on a new line, so it is whole even if another answer was
half written. If the thread that crashed was not running a plugin (a
thread a plugin made for itself, or the engine's own fault), `plugin` is
empty.

**The window** (`guard.py`, `ui_guard.py`). When the engine is gone and
Sona Studio is not being closed:

- The plugin is switched off in the song, as one thing to undo
  (`guard.switch_off`). An effect gets `"on": false` and `"crashed":
  true`. A track's instrument gets `"crashed": true` and is set aside
  with its settings; the track plays its own sound meanwhile (or the
  engine's plain synthesizer, when the track's own sound is Surge XT's and
  Surge XT is what crashed), and its line in Song says so. While
  `crashed` is there, neither is given to the engine at all
  (`sounds.engine_sound`, `sounds.engine_effects`): "off" for an effect is
  otherwise only Tracktion's bypass, and a plugin that crashes when it is
  loaded would crash again.
- The engine is started again (`ui_guard.start`), and when it is ready it
  gets what every engine gets when it starts (the window's own code for
  "ready": the song, the track to play, the knobs of a MIDI controller),
  and the click (`ui_guard.ready_again`); then one sentence is said
  (`Guard.said`): "The plugin NAME crashed. Sona Studio started its
  sound engine again and switched NAME off on Electric piano. Your song
  is safe." The song is left stopped. Answers that never came are not
  each said (`Engine(gone_error="")`).
- `Guard.gone` decides whether to start it again: not when it stopped
  again within `SOON` (30 seconds) of being started and no plugin is
  named, and not the third time in a row (each within `SOON` of the
  start before). Then the window says to save the song and open Sona
  Studio again.
- The knobs of a MIDI controller that turn settings of the plugin stay
  with the song, but are not given to the engine while it is switched
  off (`controls.switched_off`, `controls.engine_bindings`): for an
  instrument the track's own sound stands in, and a knob must not turn
  that instead. The MIDI controls window says of them "which is not
  there now". In the engine nothing of a plugin outlives it: a crash
  ends the whole engine, and a plugin made anew in a running engine
  goes through `Plugins::forget` as before.
- Switching it on again is the person's choice, and a change like any
  other: B in the Effects window, "Switch NAME on again" in the track's
  menu, or taking the same sound again in the Sounds window (the
  settings it had are kept).
- A plugin that crashes while it is only heard in the Sounds window (or
  loaded there to ask for its programs) changes nothing in the song; the
  window stays open and leaves that plugin alone until Sona Studio is
  opened again (`Guard.heard`). The Settings window closes when the
  engine stops (what it showed was in that engine); the Effects window
  stays and shows the effect as "switched off after it crashed".

**A plugin that never comes back** while it plays. Left alone, the
sound stops for good, the engine goes on answering (`state` says it is
playing, at a beat that no longer moves), and nothing would ever be
said. So each thread that plays plugins notes which plugin it handed a
block of sound to, and when (`guard::Watch`), and a thread of the guard's
looks four times a second: a plugin that has held a block for 15 seconds
(`SONA_STUDIO_HANG_SECONDS`; a block lasts a hundredth of a second) is
reported like a crash, with `"hung": true` and `"signal": 0`, and the
engine ends itself (exit code 75). The window does the same as for a
crash, and says "stopped answering" where it would say "crashed". The
watch only fires while no thread is doing anything else with a plugin
(loading one, getting one ready, giving it a state): those may rightly
take long, and may make the sound thread wait for them.

Not covered: a plugin that hangs while it is loaded, got ready or given
its state (the engine then does not answer, and the window waits). A
plugin's own threads and what a plugin does when it is destroyed are not
marked, so a crash there stops the engine without a name: it is started
again once all the same. (Except while a plugin is being loaded: then a
crash on any thread is put down to that plugin, `guard::loading`.)

## Pan, and Auto pan

A track has `"pan"`: a whole number from -100 (hard left) to 100 (hard
right), written in the song file only when it is not 0, the centre. Seven
places have names (`pan.PLACES`: hard left -100, left -60, a little left
-30, centre, and the same on the right), and Alt+Left and Alt+Right go
from one to the next; with Shift the step is 5 and the place is said as a
number ("45 percent left"). Steps on one track, one after another, are
one thing to undo: they use the same note of a run that the volume keys
use (`Song.volume_run`, with `("pan", track id)` as whose it is). The
whole song has no pan.

In the engine a track gets `pan::TrackPan` (`pan.h`), a small plugin of
ours, the first time it is given a `"pan"` that is not 0 (-1 to 1 in the
protocol). It is put in front of the track's own volume plugin, so after
the instrument and every effect: an echo moves with its track. A track
that was never moved has no such plugin, and in the centre the plugin
does nothing to the sound (the test compares two sound files sample for
sample), so songs made before sound exactly as they did. Tracktion's own
volume plugin can pan too and is not used for it: with its plain rule a
sound gets louder as it is moved (the near side comes up 6 dB), and its
other rules make everything in the centre quieter. `pan::gainsFor` keeps
a sound as loud as a whole: left is the square root of 2 times the
cosine, right times the sine, of an angle that goes from 0 (hard left) to
a quarter turn (hard right), so the centre is 1 and 1 and the near side
is 3 dB up when hard over. Changes are spread over 20 ms. Made while the
song plays, the plugin starts in the centre and glides to its place.

Auto pan is `pan::AutoPan`, offered with Tracktion's own effects (type
`autopan` in `sounds.BUILTIN_EFFECTS` and in the engine's `builtin`
list). Its place is -width times the sine of the place in the song: one
sweep (left, centre, right, centre) takes "How fast" beats (16, 8, 4, 2,
1 or half a beat, said as "once every 4 bars" to "twice a beat"), begins
at the start of the song and so always falls on the same beats, playing
or in a sound file. The song has one tempo, which the engine notes
whenever `song` gives it (`pan::songBpm`). While nothing plays it goes on
by itself at that speed. Its two settings are Tracktion parameters, so
the Settings window, typed values ("twice a bar", "50"), Backspace and
the state kept in the song (`t1:` and XML) work as for Tracktion's own.

## Pasting on the track you are on

`Song.takes(track, loop)`: a track takes a loop of its own family
(`sounds.family`: notes, drums, or recorded sound). So any loop of notes
goes on any track of notes and is played by that track's sound or
instrument, with the notes it has (a bass line stays down where a bass
plays); a drum loop goes on any drum track; a recorded loop on any track
of recorded loops. `Song.paste` puts a loop the track takes on that track
(after what is there, `first_room`); one it does not take goes on the
first track with the loop's own sound that has room there, else on a new
track, and the words end with why (`Song.why_not`). Every answer still
begins "Pasted NAME on TRACK" (other code reads that). With `new_track`
(Control+T, the track's menu) it is always a new track with the loop's
own sound.

## Bars and sections

All of it works in whole bars, from the first beat of the bar the
playhead is in (`bars.py`).

**A piece of a loop** (`bars.piece(loop, a, b, tempo)`) is a loop of its
own, so everything that handles loops handles it, an older Sona Studio
too. A piece of a loop written as notes (or of a part) has the notes that
begin in it, moved to count from its start; a note held across the cut
ends at it and is not struck again after it. When a piece is not a whole
number of bars it has `"beats"` besides `"bars"` (`loop_beats` already
looked at `"beats"` first). A piece of a recorded loop keeps its file and
has `"cut"`: `{"round": 8, "from": 4}` for a loop that follows the tempo
(8 beats once round, this piece begins 4 beats in), or `{"from_seconds":
1.5, "end": true}` for a sound played as it is (it begins 1.5 seconds
into the sound, and is cut off where its own `"seconds"` are over). Its
`"beats"` are its length in the song, as for every recorded loop.
`bars.engine_clip`, called last in `Song.engine_clip`, turns that into
what the engine is given (below). A sound file may begin a moment before
its place in the song (a loop's `"lead"`, in seconds): a piece cut from
further in counts it and has none of it.

**Insert bars** (`bars.insert`): on every track, a loop that ends by the
bar stays, one that starts at or after it moves later, and one across it
becomes two pieces, the second moved with the rest. So what is heard is
what was heard, with every note at or after the bar exactly so many bars
later (the model test compares every note), and nothing twice. Refused,
with words, when nothing is at or after the bar, or the song would pass
the last bar there is.

**Delete bars** (`bars.delete`): loops inside go, loops after move
earlier, loops partly inside lose that part. No more bars are taken than
the song has. Two pieces of one recorded loop that end up one after the
other, the second going on in the sound where the first stops, become one
piece again, and the loop itself when nothing is missing (`_joined`), so
bars inserted and deleted again leave a recorded loop as it was. Pieces
of loops written as notes stay pieces: they sound the same.

**Copy bars, paste bars** (`copy_bars`, `paste_bars`): what is copied is
`{"beats", "bars", "from_bar", "tracks": [{"id", "name", "sound",
"settings", "items"}], "sections"}`, kept by the window (not the system's
clipboard, and not the copied loop). Pasting makes room as Insert bars
does and puts each track's loops on the track they came from, found by
its id; a track that is gone is made again with what it had (`settings`:
volume, pan, instrument, effects with new numbers).

**Sections**: `song.sections`, a list of `{"beat", "name"}` in order,
each at the first beat of a bar; a section runs to the next one or to the
end of the song. They are in the snapshots, so they are undone with
everything else. They move with inserted and deleted bars; a name inside
deleted bars goes with them, unless its section runs on past them (then
the name is where what is left of it begins); bars pasted with names into
the middle of a section put that section's name again after them. The
window says a name when the playhead comes into a section
(`bars.entered`), also while the song plays (not while recording).

**What the window keeps.** The bars marked with [ and ] are the window's,
not the song's, and are not undone. So each of these changes notes how
places moved, `song.moved = ("insert" or "delete", beat, beats)`, and
keeps it with the undo entry; `Song.undo` and `Song.redo` set it for the
way they go (`bars.carry`), and the window moves its marks by it
(`ArrangeUI.follow`).

## Tempo changes, markers, quantize and humanize

`sonastudio/tempo.py` (no window): the song's first tempo (`Song.tempo`,
20 to 400, to a hundredth) and its changes, `Song.tempos.changes`:
`[{"beat", "bpm", "ramp"}]`, `ramp` (beats) only for a gradual change. A
gradual change goes in a straight line from the tempo before it to its
own; the next change cuts it short. Time is counted by `steps()`: a ramp
is a staircase of steps four to a beat, each at the tempo of the line in
its middle. `seconds_at`, `beat_at`, `bpm_at` and `pieces` use them, and
the engine is given the same steps (`engine()`, the `tempos` of `song`),
each a tempo setting of the Edit with the curve 1, so the window and the
engine agree to the sample. Everything in the model that turned beats
into seconds takes the map and where the thing is: pieces of sounds
played as they are (`bars.piece(..., at)`), recordings
(`recordings.engine_clip`), fades, how loud, pasting a loop that plays as
it is. A recorded loop that follows the tempo is cut where the tempo
changes (`tempo.split_clip`; in a ramp a beat at a time), each piece
stretched to its own tempo (`"song_bpm"` in its `audio`). Inserted and
deleted bars move the changes; a bar inserted inside a ramp lengthens
it; deleted bars keep the tempo after the gap. Copied bars keep their
tempo when pasted. `ui_time.py`: Shift+T (`TempoDialog`), Control+Shift+P
(`TemposWindow`), Minus and Plus (the change the playhead is in).

`sonastudio/markers.py`: `Song.markers`, `[{"beat", "name"}]` in order,
numbered from 1. Control+J adds "Marker N" at the playhead with no
question; J, Shift+J, Control+1 to 9 go to one; Control+Shift+J lists
them (`MarkersWindow`). Said as the song plays past (`markers.passed`).

`sonastudio/grid.py`: quantize (`GRIDS` quarter to thirty-second notes
and triplets, strength, swing 0 to 75 percent of a grid step for every
second line, counted from each bar's start) and humanize (up to N
milliseconds by the tempo where each note is, and up to N velocity, from
a seed made of the notes themselves: the same notes always change the
same way). `Song.grid` keeps the choices; with none Q is `parts.tidy`, as
always.

MIDI files: every step of the tempo is a tempo event, so a ramp is
written as steps; `midifile.changes_of` reads three or more evenly spaced
events in a straight line from the tempo before them back as one ramp.
Markers are FF 06 events (FF 07 cue points read as markers too).

Tests: `checks/studio-tempo-test.py` (programs check);
`tempo_engine_tests` and `tempo_click_tests` in `checks/studio-test.py`
(studio check) render a song with a change at once and a ramp and find
every kick, every beat of a stretched loop and every click where the
window says; the keys with Linda in `checks/studio-keys-test.py`.

## A track's octave

Shift+Up and Shift+Down in Song (`octave.step`) move the track the person
is on an octave higher or lower, three at most each way: `track["octave"]`,
-3 to 3, no key for "as it comes". Drum tracks have none (their notes are
drums) and tracks of recorded sound have none; `octave.why_not` says so in
plain words.

Nothing that is kept is changed by it. A loop keeps its steps of the
scale and a part keeps the keys that were played; the move is made each
time notes go to the engine (`Song.engine_clip`, which is given the track)
or into a MIDI file. Notes played live are moved by the engine: the track
is sent with `"transpose"` (semitones) and `MidiRig::deliver` moves each
note from a keyboard or the computer's keys by that much before the
instrument gets it, while recording keeps the key as it was played. So a
part recorded on a track that is an octave lower holds the keys that were
pressed, plays an octave lower, as it sounded while it was played, and
comes back up with the track. A key that is held while the octave changes
is let go as the note it began as (the engine remembers which note each
held key sounds). A note that would leave the range of MIDI notes stays in
the highest or lowest octave there is, the same way in `octave.shifted`
and in `MidiRig::soundingNote`.

When a recording can't go on the track it was played on (a loop is in the
way) and lands on another, it must still sound as it did: a track made for
it takes the octave, and on a track that was there already with another
octave the part's notes are moved by the difference (`octave.landed`).

Notes are named as they sound: the Notes window (`parts.Notes.sounding`),
"say notes" (F4) and what N says about the computer's keys all count the
track's octave in. (The engine's `note` event, like `record_stop`, gives
the key as it was played.) The Sounds window plays the track's notes in the
track's octave.

## The knobs and buttons of a MIDI controller ("MIDI learn")

A control is known by what it sends: `{"kind": "cc", "channel", "number",
"device"}` for a knob, a slider or a button that sends a controller
number, `{"kind": "note", ...}` for a key or a pad (buttons only).
`device` is the name of the controller it was learned on and is only
there for the words: the same number on the same channel does the job
whichever controller sends it. A control has one job, and a setting one
knob.

**Knobs for settings** are kept with the song, on what they turn:
`track["controls"]` for the track's instrument, `effect["controls"]` for
an effect of a track or of the whole song; each entry is the control with
`"param"` (the setting's own id, which the engine gives in `params` as
`id`: the VST3 parameter id, the LV2 symbol, Tracktion's own name for it;
it stays the same from one run to the next, which a setting's place in
the list need not) and `"name"` (for the words). They live in the track
and effect, so undo, deleting a track and removing an effect all carry
them along. In the Settings window L starts learning
(`ControlsUI.learn_setting`): the engine is asked to `learn`, the next
controller moved comes back as `learned`, and `controls.bind` gives it
the setting. A setting that has a knob says so in its line (", knob 74").

**Buttons for what the program does** (play and stop, record, the click,
go to the start) are the person's, not the song's: `controls.Program`
keeps them in `~/.config/sona-studio/midi-controls.json` (`{"format":
"sona-studio-midi-controls", "version": 1, "actions": {"play_stop":
{control}, ...}}`), so they work in every song. They are learned in the
MIDI controls window (Control+Shift+M), which also lists the song's
knobs; one whose setting the engine did not find (the track was given
another sound, or its plugin is not on the computer: `unresolved` in the
answer to `controls`) says "which is not there now", and works again when
the setting is back. A control that is one of these buttons is that in every song: it
is not taken for a setting, and a song's knob with the same number is
left to the button.

**In the engine** (`controls.h`). The window tells the engine the whole
list after every change (`controls`, sent right after `song`), the way it
tells it the whole song. `MidiRig::deliver` shows every message from a
keyboard to `Controls::incoming` first (its `intercept`); a control with
a job does it and is not passed on to the instrument. A knob sets its
setting at once, over the setting's whole range (a setting with places
goes to the nearest place), on the main thread, as the Settings window
does. Where the setting is (the plugin and its parameter) is looked for
once and remembered until that plugin goes away (`Plugins::forget` tells
it), since instruments are made anew when they are given another state.
When a knob has not moved for 350 ms (`SONA_STUDIO_CONTROL_SETTLE_MS`)
the engine sends one `control` event
with what the setting is now, so speech is not flooded; the window says
it, changes the line if that Settings window is open, and otherwise asks
for the plugin's state and keeps it with the song
(`controls.keep_knob_state`: knob after knob on the same instrument is
one thing to undo), so a song sounds the way the knobs left it when it is
opened again. A button's job is not done by the engine: it sends
`control_action` and the window does what its own key would
(`ControlsUI.do`). A button counts when it goes down (a value above 0;
its letting go, value 0, is passed over).

Controllers that send MIDI Machine Control for their transport buttons
(a system exclusive message, `F0 7F device 06 command F7`) work without
learning: play, stop, record and rewind come as `control_action` with
`play`, `stop`, `record` and `start`.

Not there: knobs that send relative steps instead of a position, and
recording a knob's moves over time.

For the tests of the window, with `SONA_STUDIO_TEST_MIDI` set, F6 to F8
stand in for a controller that is not there (`ControlsUI.test_key`): F7
turns its knob 74 up and Shift+F7 down, Shift+F8 turns knob 75, F8
presses and lets go its button 41, F6 and Shift+F6 are its Play and Stop
buttons, which send MIDI Machine Control. They work in the main window,
in Settings and in MIDI controls, next to F9 to F12 of the MIDI keyboard.

## MIDI files

`midifile.py`, in Python and with no window, so the tests read files made
by hand.

**Reading** (`read`, `parse`). Formats 0, 1 and 2, running status, a
note-on with no velocity as a note-off, times of any length, and the
tempo, time signature, key, track name and instrument name events; other
events are passed over, and a file inside a wrapper (RIFF) is found by its
header. A track that stops early gives the notes it has; a file that is
not one, or has no tracks, is `NotMidi`, whose words are said. `parse`
gives what a song needs: for each MIDI track, or for each channel when a
track holds several (a format 0 file always does), its notes with their
places in beats (quarter notes: ticks divided by the file's division; a
file that counts in parts of a second is taken at 120 beats a minute), its
General MIDI program (the first one, from its own track, else from
anywhere in the file), its volume (controller 7) and its name; the first
tempo and how often the file goes to another; every time signature; the
key. A note that is held by the pedal (controller 64) lasts until the
pedal comes up, as when notes are recorded.

**Into a song** (`into_song`; Control+Shift+O, and Control+O for a new
song). Each part of the file gets a new track with one part on it
(`parts.make`, named for the file), which begins with the bar of its
first note and ends with the bar of its last, counted from the bar the
playhead is in, so a track's line says "nothing here" until its
instrument comes in. Channel 10 is a drum track with Sona Studio's drum
kit; drums the kit has no sound for are played by the nearest it has
(`DRUM_NEAREST`). Every other track has the one of Sona Studio's own
sounds nearest to its program's family as its `sound`
(`sound_for`), and, when the General MIDI Synth is on the computer (the
window asks the engine), that synth with the file's program as its
instrument, at one gain for all (`GM_GAIN_DB`, 0: measured the way the
Sounds window measures, 25 of its instruments were in the middle as loud
as the sounds they stand in for, and one gain keeps the balance the
file's maker heard). The volumes the file gives its channels set the
tracks apart: the loudest is normal volume, the others as much quieter.
Tracks are named by the file, else for the instrument. The song takes
the file's first tempo and its key when it was empty; when it has notes
the window asks about the tempo. Everything is one thing to undo. At most
32 tracks are taken, and what goes past bar 999 is cut off; both are
said, as are a change of tempo in the file (all of it plays at the first)
and a time signature other than 4/4 (bars are counted in fours).

**Out of a song** (`from_song`; Control+Shift+E). A format 1 file at 480
ticks to the beat: a first track with the song's name, 4/4, its key and
its tempo, then one track for each track of the song that has notes and
can be heard, with its name, a General MIDI program (the one it plays on
the General MIDI Synth, else the nearest to its sound: `SOUND_PROGRAMS`),
its volume as controller 7, and its notes as they sound
(`track_notes`: loops in the song's key, each note cut off where its loop
ends and moved by the track's octave). Drum tracks go on channel 10, the
others get a channel each; a song with more than 15 of them shares
channels, which is said. Tracks of recorded sound have no notes and are
left out; so are tracks that are not heard (muted, or not solo), as in
the sound file. A song exported and imported again has the same notes at
the same places to within a tick (a 480th of a beat).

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

## Recording from a microphone

`audioin.h`, `recordings.py`, `ui_mic.py`. Control+Shift+R checks the
microphone (the inputs as a list, the level in words, "Hear yourself while
recording"); Control+R in Song records from the bar of the playhead after
a count-in, while the song plays along.

**Privacy.** The engine opens no sound input when it starts
(`Behaviour::shouldOpenAudioInputByDefault` is false, and Tracktion's own
input devices are never used). `AudioIn` opens one only for `input_check`
and `record_audio`, and closes it when the check is over or the recording
is stopped, given up (`play`, `stop`, `audition`, `render`) or the engine
ends. Nothing is recorded unless the person presses the key. In a private
PipeWire the sound system shows no recording stream of the engine before,
one during, none after (`mic-window/pipewire-test.py`).

**The input.** The engine opens it itself with ALSA (`AlsaInput`, a thread
of its own that reads short blocks), beside the sound device Tracktion
plays through, which is not touched: the song never stops for it and
sounds as before. On Sona ALSA leads to PipeWire: `"default"` for the
input the computer itself uses, `"pipewire:NODE='NAME'"` for a source by
its PipeWire name (`"alsa:NAME"` names an ALSA device directly, for a
computer without PipeWire; the window never offers that). The window gets
the names with `pactl -f json list sources` (`recordings.system_inputs`;
monitors are left out) and keeps the choice in
`$XDG_CONFIG_HOME/sona-studio/microphone.json` (`{"input", "name",
"hear"}`; `""` is the computer's own microphone). A named input must be
that one or none: PipeWire would hand a stream whose target is missing (or
is unplugged later) to the default source without a word, so the input is
opened with `node.dont-fallback` and `node.dont-move` (the second, because
with the first alone WirePlumber destroys a stream that names the default
source). PipeWire's ALSA plugin takes properties only from the
environment (`PIPEWIRE_ALSA`), read when a device is opened; the variable
is made in `main()` before any thread runs and given another value just
for that call. The window also looks whether the chosen input is still
there before it asks the engine (`recordings.gone_words`). An input that
gives no sound for a second after it gave some is taken to be unplugged
(PipeWire reports no error for that): the recording ends there and what
came before is kept.

**Timing.** Tracktion's own recording places an input block that arrives
while the song is at P at P less the output and input latency of the
device (`DeviceManager::getRecordAdjustmentSamples`,
`WaveInputDevice::getAdjustmentSeconds`, plus the playback graph's own
latency). `AudioIn` does the same with two clocks instead of two numbers,
because JUCE's ALSA device only guesses its latency (periods times block
size), and through PipeWire that guess is some tens of milliseconds out:

- Input: after each read, `snd_pcm_delay` says how many frames the input
  still holds; the block's last sample was at the microphone at "now less
  that". For PipeWire that number includes what the source device itself
  holds back.
- Output: while a recording runs, `snd_pcm_writei` and `snd_pcm_writen`
  are the engine's own (defined in `main.cpp`, so the linker gives them
  to JUCE's ALSA device in place of ALSA's; they call ALSA's through
  `dlsym(RTLD_NEXT)`), and after each block they ask `snd_pcm_delay` how
  long what was just written will wait (`OutputTap`). That is the block
  whose place in the song the song clock of `midi.h` was last set to, so
  the engine knows for each block when it is heard. Nothing about the
  sound is changed, and nothing is asked when no microphone is recorded.
- For every block that comes in: the place in the song heard when its
  last sample was played, less the samples so far. That is one number for
  the whole take (where its first sample belongs). What ALSA tells is
  exact when PipeWire's blocks (the quantum) are no larger than the sound
  device's 512 frames, which is how it is when Sona Studio runs (it asks
  for that): then all marks agree to 0.05 ms. With larger blocks (someone
  forced them) what it tells swings by some milliseconds, but only one
  way, so the 98th of a hundred marks is used, which is the same number
  in the first case.

Where the sound device is not ALSA's (the tests' stand-in, JACK) the song
clock and `MidiRig::outputDelaySeconds` are used, as for recording notes,
and the middle mark. `SONA_STUDIO_RECORD_SHIFT_MS` moves a recording
earlier, as it does notes; `SONA_STUDIO_DEBUG_MARKS=1` prints every mark.

Measured: with the stand-in device, claps played exactly when each click
is heard are 0.3 to 0.7 ms after the beats in the sound file (the click's
own attack), also with an input that is 37 ms late and says so. Through a
private PipeWire, with a made-up cable from the output back into a made-up
microphone, the song's own clicks land 1.8 to 2.1 ms after the beats, the
same in every take, at 120 and at 97 beats a minute, and with PipeWire's
blocks at 128, 256, 512 and 1024 (0.8 ms with PipeWire at the engine's
44,100 Hz: the rest is PipeWire's two rate converters, which it does not
count). Counting blocks, as recording notes still does, put them 7 ms out
there, and depended on how two threads happened to wake. Not measured: a
real sound card. What it holds back is asked for by the same calls
(PipeWire adds the device's own delay to what `snd_pcm_delay` says), but
the made-up devices have none. With PipeWire's blocks forced to 2048 the
sound device itself runs short of sound (JUCE's ALSA buffer is 2048
frames), playing stutters, and a recording lands about 10 ms early.

**The take.** While recording, the sound goes to `.NAME.PID.part.wav`
beside the file asked for (32-bit float, written by a thread of its own);
at the end the part from 0.15 seconds before the place on (so someone who
comes in early is not cut off; silence, if the input was not open that
early) is written as a 24-bit WAV at the sound device's rate, with 5 ms
fades at both ends, as one channel when both sides are the same or one of
them is silent (a microphone on one input of a sound interface belongs in
the middle). Silence (never above -60 dB) is not kept. A file that is
there is never written over.

**When the engine stops in the middle of a take** (a plugin crashed, or
it was killed). The part file's header is written again after each
second of sound (`ThreadedWriter::setFlushInterval`), so the part file is
a whole sound file up to the last second; and while recording, each
answer to `state` has `take_so_far` (`{"part", "path", "from", "lead",
"first"}`: where in the song the part file's first sample belongs, worked
out from the timing marks so far, at most once a second). When the engine
is gone, the window (`ui_guard.gone`, `ui_mic.engine_gone`,
`recordings.rescue`) makes the take from it the way the engine would
have, from `lead` before the place, with the two ends faded, but kept as
32-bit float and with both sides (Python, no conversion), puts it in the
song and says so in the one sentence about what happened. A part file
whose header says no sound yet (before the first second), more than it
holds, or that nothing places, is removed and the recording is said to be
lost; in the count-in, "had not reached its first bar yet". The part file
is removed in every case. The chosen input and "Hear yourself" are not
kept by the engine (each check and each recording sends them), so an
engine started again needs nothing more about the microphone.

**In the song** (`recordings.py`). The window asks for
`Music/Sona Studio/Recordings/SONG NAME/take N.wav`; a song that was
never saved gets a folder named for it and the moment (`New song,
2026-12-09 14.05`). Nothing is moved when the song is saved later (the
song remembers the path, also in its undo history), and nothing is ever
removed: deleting or undoing a recording leaves its sound file. The item
is like a recorded loop that plays once, as it is (see "Song files"). It
goes on the track the person is on if that is a track of their own sounds
(`audio-mine`) with room there; where that track is taken, on a new track
(Microphone, Microphone 2 ...); from a track of another kind, on the
first such track with room, as pasting does, else a new one. The engine
is given the clip 0.15 seconds before the bar (`recordings.engine_clip`),
or, at the very start of the song, from that much into the file
(`"offset"`), and always to the end of the file, whatever the tempo is
now.

With the other pieces: a track of recorded sound has no octave
(`octave.py`) and no instrument, so a new Microphone track takes nothing
over from the track the recording was made on. While the microphone
records, the Record, Stop and Play/stop buttons of a MIDI controller end
the recording, its click button works, and its other buttons do nothing
(`ControlsUI.do`); a controller's Record button never starts a recording
from the microphone. The two lines for the microphone end the track's
menu, after Delete, so the lines before them are where the earlier window
checks count them. R on a track of recorded sound says that Control+R is
the key meant (`MicUI.key_press`, which sees every key before the other
pieces do, and keeps them all while the microphone records).

**Hear yourself while recording** (`Monitor`): what comes in is handed to
the sound device beside the song, through a small queue, only when the
input runs at the sound device's rate. Off unless chosen: with speakers it
howls. It is heard late by the output and input delays (some tens of
milliseconds through PipeWire).

**The level** (`recordings.level_kind`): by the loudest moment. Below -60
dB nothing came in; below -30 it is too quiet; from -1 on, or with any
sample at full level, it is too loud.

## Several inputs at once, monitoring, punch, loop takes and comping

`recsetup.py` (no window): which tracks are armed and from which input
and channels (`track["rec"]`), monitoring (off, on, automatic), the song's
recording options (`song.recording`: punch points, pre-roll, post-roll,
count-in, loop takes) and `plan()`, how the next recording goes (plain,
punch or loop; where it is kept from; the count-in and pre-roll in beats;
where it stops by itself). `takes.py` (no window): takes and comps on a
clip, and `land_audio` / `land_notes`, which put what was recorded in the
song: over a clip that covers those bars (or a recording that begins at
the same place) a take of it, heard over the whole clip or, over part of
it, in a comp; else a new clip, or a new track when the armed one is
taken there. Notes are new takes, merged or replaced (the track's
`midi`). `ui_rec.py`: the keys (Shift+R, Shift+I, Shift+M, Shift+P,
Shift+W, Control+Shift+I, Y, Shift+Y, Control+Shift+Y), the input
window, the options and the Takes window. `ui_mic.py` records: one lane
for each armed track (or the microphone with none armed), and one change
to undo for all of them.

A clip of recorded sound with takes counts its takes and sections in
seconds from its origin (it is not stretched), so moving, cutting,
slipping and trimming it work as for one recording (`cut.from_seconds`);
`takes.engine_clips` gives the engine one clip for each section, from its
take's file, overlapping by the crossfade (fades of `xfade_ms`). A part
with takes keeps the notes heard at its top (`notes_heard`), so
everything that reads notes reads them. The song file keeps the active
take at the top of the loop, so an older Sona Studio plays that.

Engine (`audioin.h`, `main.cpp`, `midi.h`):

- `record_audio` takes `lanes`: [{`track`, `input`, `channels` (counted
  from 1; one or two), `path`, `paths` (loop recording: a file for each
  time round), `monitor` (heard through its track)}], and `preroll`,
  `loop` [a, b], `notes` (record MIDI as well). One `AudioIn` for each
  lane, each with its own input and timing marks; every lane's first
  sample is placed by its own input's delay, so they land together.
  `record_audio_stop` answers `lanes` (each as one recording answered
  before, with `track`; loop recording: `takes` [{`path`, `seconds`,
  `lead`, `pass`, `partial`}]), the first lane's answer at the top as
  before, and `notes` when asked. Without `lanes` it is as before.
- Loop recording: Tracktion jumps to a loop's start when it starts to
  play, so the count-in and pre-roll are played with looping off, and
  `armLoop` (from `tick`) turns the loop on once the song is in it,
  telling the play head at once. Places are counted on and on
  (`Unwrap`): each jump back adds the loop's length. Notes too
  (`MidiRig::unwrapped`); each recorded note has the `device` it came
  from ("" the computer's keys).
- Channels chosen by number are opened from PipeWire unmixed
  (`stream.dont-remix`), so channel 3 is the interface's third input.
  PipeWire hands over as many channels as are asked for, silent past the
  ones the input has: the window refuses a channel past the count pactl
  gives (`ui_mic.begin`).
- `record` takes `preroll` and `loop` too.
- `monitor` {`tracks`: [{`track`, `input`, `channels`}]}: those inputs are
  heard through their tracks: `InputMonitor`, a plugin first in the
  track's row (before its effects, volume and pan), adds what a
  `MonitorFeed` holds; silent in a render. `state` has `monitors`:
  [{`track`, `input_ms`, `ms`}], how late each is heard.
- `join_audio` {`path`, `pieces`, `seconds`}: pieces of sound files added
  into one 24-bit file (a comp flattened).
- `live` takes `also`: armed tracks of notes that play what their
  keyboard plays.
- Made-up inputs for the tests: `clicks-late` (25 ms later, and says so),
  `rising` (a tone 40 Hz higher every second: which time round a take is),
  `multi` (four channels: claps, 440 Hz, 660 Hz, silence); `inputs` gives
  each input's `channels`.

Tested in `checks/studio-recording-test.py` (the model in the programs
check, the engine in the studio check).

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

## The timing check of the loop library

`tools/loop-timing.py LIBRARY OUT.json` listens to every loop of a made
library (only reading it) and writes `sonastudio/loop-timing.json`, which
ships with Sona Studio. Needs numpy and ffmpeg (the command is in its
docstring); the same library gives the same file. On the real library it
takes under a minute on 12 threads.

How: each loop is decoded to mono at 22,050 Hz; the rise of loudness in
five bands, in frames of 256 samples every 64 (2.9 ms), is its onset
envelope (taken as going round, so a sound at its very start counts);
the peaks of that are its onsets, each placed to a fraction of a frame,
less 2.2 ms (measured on made-up loops of clicks and drum hits). The beat
is first found near the tempo it was given (up to 12 % either way) as the
period at which the envelope folds most sharply, then fitted to the
onsets near the grid by least squares. If a whole number of beats fills
the file at that tempo, the file's length gives the tempo exactly. The
tempo as Sona Studio plays it is kept unless the found one explains
clearly more (the onsets on its grid weigh more than 1/0.85 times as
much) and is either a whole number of bars filling the file or within 3 %
of it (a loop with a tail). Where the first beat falls (the grid's
phase, the one nearer the start when the grid between the beats fits as
well) is compared with the start of the file.

Each loop is then:

- `ok`: as Sona Studio plays it, every beat within 15 ms of the click over
  one time round;
- `late` / `early`: its first beat more than 15 ms after (before) the
  start of the file; corrected by `"start"`;
- `tempo`: its beats drift more than 15 ms within one time round;
  corrected by `"file_bpm"` and `"beats"`;
- `length`: on the beat, but not cut on one (a tail after its last bar),
  so it went round after an odd number of beats; it now goes round after
  its last whole bar;
- `uncertain`, and left as it is: no clear beat (the folded envelope's
  peak less than 2.2 times its mean, or fewer than 4 onsets on the grid),
  beats too loose (weighted spread over 25 ms, or the beat's place known
  to worse than 4 ms; and when it is off, any spread over 15 ms: rendered
  against the click, such loops were no better "corrected"), the two
  halves of the loop putting the beat more than 8 ms apart, a tempo that
  does not fit with no sure other, or a first beat more than 120 ms (or a
  fifth of a beat) from the start, which is a pickup or an off-beat
  start, not a moment of silence. Half or double time is counted, never
  changed.

On the library as it is made from FSL10K (8,049 loops): 3,420 ok, 243
late, 69 early, 204 tempo, 107 length, 4,006 uncertain (1,409 loose, 780
no clear beat, 746 unclear tempo, 623 first beat far from the start, 446
halves disagree, 2 too short). Starts moved: median 23 ms, 90 % under
84 ms. Tempos corrected: before, the median drift over one time round was
412 ms. 1,742 loops have off-beats as strong as their beats (the tempo
may be half or double; not changed).

`library.apply_timing` (in `_ready`, for library loops) gives a loop
`"timing"`: `"checked"`, `"fixed"` or `"uncertain"`; a fixed one gets
`"file_bpm"`, `"beats"`, `"clean_cut": true` and `"start"`, and when its
tempo was off, `"bpm"` becomes the found one and `"bpm_given"` keeps the
old. A song saved before (library loops without `"timing"`, not pieces)
gets the same on opening when its length in beats stays
(`song.checked_timing`). Hearing a loop in Loops starts at its first beat
(`"offset"`). `library.find(timing="checked")` is the Timing filter.

Measured with the engine (December 11, 2026), 60 corrected loops chosen
at random, each rendered at 90, 120 and 140 beats a minute before and
after, the strongest onset near each click compared with it: the median
error went from 40 ms to 5.5 ms, and the beats within 15 ms of the click
from 30 % to 68 %. By kind: tempo 55 to 3 ms, late 26 to 8 ms, early 37
to 16 ms. 135 of 179 renders were better, 33 more than 2 ms worse (loops
whose strongest sound near a beat is not on it: the measure, too, is
fooled by them). `checks/studio-timing-test.py --engine` keeps three
made-up ones (late, early, tempo off) within 4 ms of every click at three
tempos.

## Micro edits

`ticks.py` and the micro edits in `clips.py` (no window) and
`ui_nudge.py`. Places stay beats (quarter notes) and are kept to the
nearest tick. Moving a clip by the nudge amount changes its `"start"`.
Slipping changes what is inside it: a recorded loop that goes round gets
`"cut": {"round", "from"}` (as `bars.piece` makes it; `from` may be any
number of ticks); a sound played once gets `"cut": {"from_seconds"}` and
its `"seconds"` change; a loop of notes has its notes moved round. Trimming
a start or an end shorter is `bars.piece`; longer, a loop that goes round
gets `"cut"` with its `round` first, then a longer `"beats"`; notes move
with a start made earlier; a sound played once can begin earlier only back
to where its sound begins, and can't go past a cut end. Every one is a
`song.change`, so undone like the rest, and written in the song file as
before (an older Sona Studio plays a slipped or trimmed recorded loop as a
piece of it, which it already knew).

## Sampled instruments

`sonastudio/samples.py` (no window) and `ui_samples.py`. Real recorded
instruments in SFZ, played by sfizz (the VST3 one, `sfizz-ui` in
nixpkgs, which comes with the package). Nothing is shipped: "Get sampled
instruments" in the Sounds window downloads a collection on request,
into `~/.local/share/sona-studio/samples/COLLECTION/PACK`, with a
`COLLECTION/index.json` of its instruments (name, family, file,
licence). `SONA_STUDIO_SAMPLES` moves the folder, and
`SONA_STUDIO_SAMPLES_SOURCE` names a JSON list of collections instead of
the real ones (the tests).

- The collections (`COLLECTIONS`) are FreePats sets (CC0; the Salamander
  Grand Piano CC BY 3.0 by Alexander Holm; MuldjordKit CC BY 4.0 by Lars
  Muldjord), as `.7z` or `.tar.*` files pinned by size and sha256, and
  VSCO 2 Community Edition (CC0), 2,109 files fetched one by one from
  its git repository at a pinned commit, each checked the way git checks
  it (`vsco2-ce.txt`: size, git's sha1, path; only files the SFZ files
  use). Each pack names its licence, maker and the page where the
  licence was read. The GPL and CC BY-NC sets on FreePats are left out.
- More collections from git repositories at pinned commits, each file
  checked the git way (`manifests/*.txt`, made by
  `sona-studio/make-manifest.py`): two from the Versilian Community Sample
  Library (CC0; only the chosen SFZ files and the recordings they name,
  of a 6 GB repository), Karoryfer Samples' libraries and the Osiris
  piano (CC0, from the SFZ Instruments project's copies, all files but
  the sforzando pictures). `checks/studio-instruments-test.py --samples`
  plays every one of their 67 instruments in the engine once they are
  downloaded (by hand: gigabytes).
- The job: room check, download with resume (`library.download`, which
  now takes `check="sha256"` or `"git"`), unpack (`7zz` for 7z, which is
  on the wrapper's PATH; `tarfile` with the "data" filter), anything that
  is not a plain file inside the folder is refused, then the index. Four
  files at a time for VSCO. Several collections are got at the same time
  (`ui_samples.MAX_AT_ONCE`, 3; the others wait in a queue), each with
  its own state file (`download/state-ID.json`, "download" or "queued",
  so all go on after closing; the old single `state.json` is still read)
  and its own lock (`download/lock-ID`: one collection by one window at a
  time). Each job reports its percent (`on_percent`); `ui_samples` says
  it every 5 percent for one download, and one sentence for several
  every 20 seconds (`SONA_STUDIO_SAY_EVERY`), and refreshes the lines of
  the Sounds window every few seconds, not the focused one. "Get
  everything" (collection `*`) queues all that are not here after saying
  the size and the free room (it warns, never refuses; its jobs skip the
  room check, `force`). The loop library keeps its single download and
  lock (one file, one writer).
- Drum kits on other keys than General MIDI's (FreePats puts the kick on
  48): `gm_copy` writes "NAME (General MIDI).sfz" beside the original,
  with every key moved (`"gm"` in the pack).
- In a song: `{"kind": "plugin", "plugin": "sfizz", "sfz": RELATIVE,
  "pack": ID, "name": ...}`; `sounds.engine_sound` gives the engine the
  full path as `"sfz"`, or the track's own sound when the file is not on
  this computer (`samples.missing_words` says so on open). The engine
  (`applySfz` in `engine/plugins.h`) puts the file into sfizz's own VST3
  state (version, then the file as a length and letters, then the rest
  as it is), also after a whole state from the song, so a song opened
  on another computer plays the instrument from where that computer has
  it. CC BY packs go into the credits file on export
  (`samples.credits_text`).
- DrumGizmo kits (`kits.py`): six-figure megabytes to gigabytes each, so
  one collection each, `"dg-ID"`, a `.zip` from drumgizmo.org pinned by
  sha256 (unpacked with `zipfile`, every name checked to stay inside).
  `"drumgizmo"` in the pack names the kit file and key map used (a kit
  comes in several versions), and `"gm"` moves keys where the key map is
  not General MIDI's. A recorded kit has 8 to 16 channels, one per
  microphone, and DrumGizmo puts each on an output of its own; the
  engine's track hears only the first two (DrumGizmo maps each
  instrument channel to one kit channel, so they cannot be joined in the
  kit file). So `kits.drumgizmo_stereo` mixes every hit, once, with
  ffmpeg, into a 2-channel float WAV (pairs whose channel names end in L,
  R, Left, Right stay left and right; every other microphone at half in
  both), writes "KIT (Sona stereo).xml" and "INSTRUMENT.sona-stereo.xml"
  files that play those, and removes every other recording in the kit's
  folder. `"unpacked"` is the most room that takes, `"bytes"` what stays.
  In a song: `{"kind": "plugin", "plugin": kits.DRUMGIZMO, "drumgizmo":
  RELATIVE KIT, "midimap": RELATIVE MAP, "pack": ID}`; `sounds.engine_sound`
  gives DrumGizmo its LV2 state with the full paths (`kits.drumgizmo_state`:
  the Turtle JUCE's LV2 host keeps, as `"x1:-1:"` and JUCE's base 64),
  always anew (DrumGizmo has no settings a list could show). Each kit's
  loudness is measured on its own (`sounds.measure_key` keeps a hash of
  the state for DrumGizmo and Geonkick, whose kit is only in their
  state). The kits: DRS kit, MuldjordKit 3, Aasimonster, Shitty kit,
  Sommerhack kit and, since December 10, 2026, CrocellKit 1.1 (5.6 GB,
  its "full" kit file and key map, the second rack tom moved from key 47
  to 45; measured: 9.0 GB unpacked, 1.3 GB stays; CC BY 4.0, Lars
  Muldjord and the band Crocell). For a download of 2 GB or more the
  window's question also says it can take hours, and how much room it
  needs while it is got (`ui_samples.get_or_stop`).
- VST3 preset files: `sounds.vst3_presets` looks in `~/.vst3/presets`,
  `/usr/local/share/vst3/presets` and `/usr/share/vst3/presets`, under
  MAKER/PLUGIN NAME; they are sounds of the plugin's kind with
  `"preset": PATH`, given to the engine as `"patch"`, which reads the
  file's "Comp" and "Cont" chunks (`applyVstPreset`). LV2 presets need
  nothing: JUCE gives them as the plugin's programs.

## Played grooves

`sonastudio/playedgrooves.py` (no window): Magenta's Groove MIDI Dataset
(GMD), CC BY 4.0, https://magenta.tensorflow.org/datasets/groove (licence
read December 11, 2026): 1,150 MIDI files of ten drummers on a Roland
TD-11, with style, tempo, beat or fill and time signature in info.csv. It
is `samples.GROOVE_COLLECTIONS` ("kind": "grooves"), got by
`samples.Job` like the sampled instruments (the MIDI-only zip,
groove-v1.0.0-midionly.zip, 3,260,318 bytes, SHA-256 651cbc52...dcc1e as
Magenta gives it), but not offered in the Sounds window or Get everything
(`samples.instrument_collections`). After unpacking, `find_instruments`
calls `playedgrooves.build`, which writes
`samples_dir()/played-grooves/grooves.json`: each performance's file,
style, drummer, tempo, kind, time signature, bars and phrases (1 second
for the whole dataset). The real dataset gives 7,990 phrases (7,343 beats and 647 fills): beats cut
at bar lines into 1, 2, 4 and 8 bars (at most 4, 4, 8 and 4 of them from
one performance; those with fewer than two hits a bar are left out), and
647 fills whole.

The notes are read from the MIDI file when a phrase is heard or copied:
beats are ticks over 480, to a millionth of a beat (not `parts.clean`,
which rounds), velocities as played. A hit less than `EARLY` (an eighth
of a beat) before a bar line is the next bar's; the phrase's own early
first hit goes to its end, where it leads into the next time round.
`TD11` names the drum of each TD-11 key (the hi-hat's edges 22 and 26,
the snare rim 40, the toms' rims 50, 47, 58, the cymbals' edges), and
`grooves.drum_key` puts it on the kit's key; the part keeps the TD-11's
notes in `_td11` so `ui_grooves.paste` maps them to the kit of the track
it lands on. The part keeps `"credit": "gmd"`; `Song.credits` then adds
`playedgrooves.credits_text()` (dataset, makers, licence, what was
changed).

The Expanded Groove MIDI Dataset is not offered: its 45,537 MIDI files
are 1,060 of these performances, one identical copy for each of 43 drum
kits (its new part is their audio, 90 GB). Checked by md5 of the copies.

`ui_grooves.py` shows them as the last line of the genres: styles (two
lines at the top filter beats or fills, and one length), tempo ranges,
then phrases. Tests: `checks/studio-played-grooves-test.py` (a made-up
dataset in the dataset's form; with `--engine`, hits rendered on Sona
Studio's own kit and an AVL kit at 96 and 133 beats a minute within a
millisecond; the AVL kits start notes on their own 64-sample steps,
which the test allows for).

## Demos and Instruments

`sonastudio/demos.py` (no window): a two-bar demo for each kind of
instrument, written as notes in the song's key (chords, a bass line, a
tune, a General MIDI groove, or chords and a tune for what is not known).
The kind comes from the label of the kind the sound is listed under and
its name (`role_of`). The Sounds window plays the demo when the track has
fewer than `ENOUGH_NOTES` notes, or always when D chose it
(`~/.config/sona-studio/hearing.json`).

`ui_instruments.py`: "Instruments" in Library shows `sounds.kinds`
(drum kits first) in Loops, plays demos, and copies an instrument; the
window's `paste()` hands such a copy to `ui_instruments.paste`, which
sets the track's sound (`sounds.set_instrument`) or makes a new track,
each as loud as a track's own sound (`with_gain`) and undone in one. The
hearing, the programs of a plugin and the gain are the Sounds window's
own functions in `ui_plugins.py` (`with_gain`, `audition`,
`stop_hearing`, `ask_programs`, `demo_notes`).

## Mixing: automation, buses, sends, sidechain, export, autosave

The middle of a working studio (December 11, 2026). The models have no
window, so `checks/studio-mix-test.py` tries them (programs check) and
then the real engine with no sound card (studio check); the window side
is `sonastudio/ui_mix.py`, the engine's `engine/mix.h`.

- `automation.py`: lanes of points (`{"beat", "value", "shape"}`, shape
  `line`, `smooth` or `jump`) for a track's `volume` (decibels from
  normal), `pan` (-100 to 100), `mute` (1 muted), a `send` to a bus
  (decibels) and any `param` of its instrument or an effect (0 to 1,
  by the setting's id as "params" gives it), in `track["automation"]`;
  the whole song's volume and its effects' settings in `song.automation`.
  The engine is only given straight lines `[[beat, value]]`: a jump is
  two points 1/128 beat apart, a smooth curve 12 short lines, and a
  straight line of a volume or a send also 12 (Tracktion's lines are
  straight in fader position, not in decibels). Recording (`Recorder`):
  touch (let go after a second without a move, back to the lane as it
  was), latch (the last value to the stop) and write (everything from
  where playing began), thinned so a slow knob leaves few points.
  Points move with inserted and deleted bars (bars.py).
- `mixing.py`: a bus is a track with `"kind": "bus"`, `"sound": "bus"`,
  no items and a bus number 0 to 31. Sends `[{"to": BUS ID, "db", "pre"}]`
  and `"output": BUS ID`; no circles. Buses are solo-safe; a soloed bus
  brings the tracks that go into it. An effect's `"sidechain"` is the id
  of the track it listens to. Renaming and moving tracks.
- `exporting.py`: the export choices kept with the song (`"export"`),
  the engine's "render" arguments, the ffmpeg command for MP3 and Opus,
  the parts of the song (whole, marked bars, between markers).
- `autosave.py`: `~/.local/state/sona-studio/autosave/PID.sona-song` and
  `PID.json`; offered back when that PID no longer runs; backups in
  Music, Sona Studio, Backups, SONG; choices in
  `~/.config/sona-studio/autosave.json`.

In the engine (`mix.h`): a bus is an audio track with Tracktion's Aux
Return first; a send is an Aux Send before the track's pan, mute and
volume (pre) or after its volume (post); an output into a bus is the
track's output set to the bus's track; a sidechain sets the effect's
sidechain source and Tracktion's guess of its wiring (and switches the
built-in compressor's sidechain trigger on); automation goes on each
setting's own automation curve (the track's volume plugin, the
automatable `place` of pan.h's TrackPan, `TrackGate` for mute, the Aux
Send's level, a plugin's parameter), rebuilt only when its points or the
tempo change. "render" takes `format` (wav, flac, ogg), `bits`, `rate`,
`dither`, `quality`, `loudness` (Tracktion's LUFS normalising, true peak
kept under -1 dB) and `process_muted` (tracks that feed a bus without
being heard, for a bus's stem). "param_words" says a plugin's words for
values; "params" says whether a plugin can take a sidechain; while
automation is recorded, "controls" with `"moves": true` makes the engine
tell each knob move (`{"event": "control_move"}`, at most one per 40 ms).

Limits: a sidechain only works while the track it listens to plays (a
muted track sets nothing off); copying and pasting bars (Control+B) does
not copy automation; automation of tempo is not here (tempo changes are
their own, tempo.py).

## The mixing console: the Mixer, meters, own effects

The Mixer (December 11, 2026). `mixer.py` has no window, so
`checks/studio-mixer-test.py` tries it (programs check) and then the real
engine with no sound card (studio check); `ui_mixer.py` is the window
(F7, F8), `engine/mixer.h` and `engine/effects.h` the sound's side.

- A track or bus may have `"trim"` (whole decibels, -24 to 24, before its
  effects), `"invert"` (1 left, 2 right, 3 both sides) and `"width"`
  (percent, 0 mono to 200; 100 is not written). The song may have
  `"pan_law"` (0 to 3, `mixer.PAN_LAWS`; 0, Sona Studio's own, is not
  written). Steps of one setting, one after another, are one thing to
  undo (`song.volume_run`, as the volume keys).
- The Mixer's lines are `mixer.line_words`, in the chosen words
  (`words.text`), so its dialogs say them raw. Volume, pan and mute on a
  line go through the main window's own actions (`win.step_volume`,
  `win.arrange.pan_step`, `win.toggle`) with `win.track_index` pointed at
  the line, so undo and automation recording work as in Song.
- The engine puts `mixer::ChannelInput` (trim, phase) right after the
  instrument or a bus's return and before the effects, and
  `mixer::ChannelWidth` just before pan, mute and volume; each is only
  made the first time it is not neutral, so older songs sound the same,
  sample for sample. The pan law is `pan::law` (pan.h); with laws 1 and 2
  every track gets a TrackPan, since the centre is quieter there.
- Meters: `mixer::Meter`, the last plugin of every track and bus and of
  the song's master list (Tracktion's master volume comes after it and is
  counted in). Peak, true peak (4 times oversampled), momentary, short-
  term and integrated loudness (BS.1770 K-weighting and gates, the
  integrated from a histogram of 0.1 LU so the audio thread never
  allocates), overs (each time over 0 dB, counted once until it was under
  for 100 ms), the loudest 3 seconds and the highest peak by beat, and
  the correlation of left and right. Read with `meters` (below), reset at
  each `play`. Nothing is said unless asked (F8, Shift+F8, Control+F8),
  apart from the tracks that went over, once, when playing stops.
- Tracktion's limits of 16 plugins on a track and 4 on the master are
  raised to 64 and 32 (`Behaviour::getEditLimits`), for channel strips.
- Sona Studio's own effects (`engine/effects.h`, `fx::Fx`): each setting
  is a Tracktion parameter tied to the plugin's state, with a range that
  may be skewed (frequencies, times), words for its value ("120 hertz",
  "minus 3 decibels", "4 to 1") and typed values read ("2.5k", "minus
  3"). `plugins.h` now goes through the skewed range when a value is
  typed, said or reset. Equalizer (`sonaEq`: low cut and high cut with
  Butterworth slopes, two shelves, three peaks, RBJ biquads), Compressor
  (`sonaCompressor`: peak detector in decibels, soft knee), Limiter
  (`sonaLimiter`: a sliding minimum of the gain wanted over 5 ms, averaged
  over the same 5 ms, the sound delayed by 5 ms, so no sample comes out
  above the ceiling), Gate (`sonaGate`), De-esser (`sonaDeesser`: the
  treble taken away from the sound by as much as the S is over, so with
  nothing to do it is exact), Saturation, Stereo width (`sonaImager`, its
  side high-passed for the bass in mono), High-pass and Low-pass,
  Tremolo, Vibrato (a 5 ms delay swung), Flanger.
- Channel strips (`sounds.STRIPS`) are several of them added at once, each
  effect with `"settings"` (its settings by id, in their own units), which
  the engine gives it when it is made and has no state; the settings
  count as its state until it has one.
- Plugin delay compensation: the Limiter and the Vibrato tell Tracktion
  their delay (`getLatencySeconds`), and Tracktion lines every track up.
  Measured (studio check): two tracks of the same clicks, one through the
  Limiter, click for click on the same sample, and cancel to silence when
  one is inverted. How Tracktion does it: what comes before such a plugin
  is run ahead by its delay, and a render drops that much at its start
  (`NodeRenderContext::numLatencySamplesToDrop`). So the first 5 ms after
  where playing or a render begins are not heard on that track; the test
  starts its clicks after that.

Limits: the meters measure live playing only (a render measures itself,
levels.h); width and trim are not automated; gain reduction of the
compressors is not reported; saturation is not oversampled.

## MIDI tools, the scale, and events besides notes

- `miditools.py`: the hi-hat roll (rates, ratchets whose segments start
  on their own grid, velocity shapes, pitch ramps, presets), where notes
  go (`write_notes`: into the part or loop covering the stretch, a new
  part on an empty stretch, else a new track with the same sound), the
  pan sweep as pan automation points (a point a 128th of a beat before
  and after keep the track's pan as it was around the roll; with a sweep
  the roll goes on a copy of the drum track right after it, so the kit
  stays put), the generators (rhythm, Euclidean, arpeggio, chords of a
  mood voiced by `grooves.Voicer`, melody, bass), transformations
  (`transformed`: pure, on the notes in [a, b) of a part) and variations.
  Generators, randomise and variations take a seed ("take"): the same
  choices give the same notes, so undo and doing it again are exact.
- `ui_miditools.py`: the keys (D, Shift+D, G, Shift+G, X, V, Shift+K in
  Song) and the windows, each with Hear it: the change is made, the bars
  round it loop in the engine, and it is undone (with its redo dropped)
  unless applied. `COMMANDS` lists them for a menu bar's command
  registry.
- `scales.py`: the song's scale (`song.scale`, `{"name", "snap",
  "degrees"}`, only written when set; `None` follows the key's major or
  natural minor), snapping, scale steps and degrees. Choosing a scale sets
  the key's mode to the scale's third, so Sona Studio's own loops follow
  it; the Key box going the other way lets the song follow its key again.
- `events.py`: a part's `"events"` (`[{"kind": "cc" | "bend" |
  "program", "beat", "value", "number"}]`, only written when there are
  any): words, steps, what the engine is given (Tracktion's numbers:
  controller values and programs times 128, pitch 0 to 16383; the engine
  adds them with `addControllerEvent` in `setClips`), MIDI bytes, and
  slicing and shifting for pieces, slips and trims. MIDI files: read
  (controllers but bank select, the sustain pedal, which goes into the
  notes' lengths as before, the first volume and the first program of a
  channel, which are the track's; later program changes; pitch bend) and
  written. An older Sona Studio plays the notes and leaves the events out.
- `genres.py` grows every player's patterns at import (`_grow`): ten drum
  grooves (the genre's own, then each with one change, `DRUM_CHANGES`),
  three roll fills (`_roll_fill`, each line keeping its own steps), eight
  bass lines, eight chord patterns, six arpeggios, four held-chord
  patterns, six tunes (more rhythms in `grooves.RHYTHMS`), from pools in
  the genre's time. The genre's own patterns keep their places, so
  `PLAYS` and new songs are as before.

## Song files

`NAME.sona-song` in Music, Sona Studio: JSON with `"format":
"sona-studio-song"`, version 2, the name, tempo, key, `follow_key`,
`volume` (the whole song's, 0 when left out, as in songs made before it
was there), and the tracks, each with its sound, its `volume` and its
loops (where each starts, in beats, and
a copy of the loop's notes, so a song sounds the same when the loops that
come with Sona Studio change).

A track that is not in the centre has `"pan"` (-100 to 100). A song with
named sections has `"sections"`: `[{"bar": 17, "name": "Chorus"}]`. A
song whose tempo changes has `"tempo_changes"` (`[{"beat", "bpm",
"ramp"}]`, tempo.py; `"tempo"` stays the first, and may have decimals),
one with markers `"markers"` (`[{"beat", "name"}]`), one whose quantize
or humanize was chosen `"grid"` (grid.py). An older Sona Studio plays
such a song at its first tempo (cut to 40 to 240). A
piece of a loop that was cut by inserting or deleting bars is a loop like
any other; a piece of a recorded loop has `"cut"`, and a piece of notes
that is not whole bars has `"beats"` (all under "Bars and sections"
above). Each of these is only written when it is there, so other songs
are the same files as before. An older Sona Studio opens such a song:
tracks are in the centre, there are no section names, pieces of notes
play right, and a piece of a recorded loop plays the start of its loop
instead of its own part of it.

Mixing (only written when there is some, so other songs are the same
files as before): a bus is a track with `"kind": "bus"` and `"bus"` (its
number); `"sends"` (`[{"to", "db", "pre"}]`), `"output"` and an effect's
`"sidechain"` name a track by its place in the list (ids are made anew
when a song is opened); `"automation"` on a track and on the song
(`[{"what", "points", ...}]`, a send's `"to"` and a setting's `"effect"`
by place too); `"export"` the song's export choices. An older Sona Studio
opens such a song with a bus as an empty track, no sends and no
automation.

A track that was moved an octave or more has `"octave"` (-3 to 3; see "A
track's octave"). It is only written when it is not 0, so other songs are
the same files as before; an older Sona Studio does not know it and plays
the track as it comes.

A track whose instrument has MIDI knobs has `"controls"`, and so has an
effect (inside its entry in `"effects"`): `[{"kind": "cc", "channel",
"number", "device", "param", "name"}]`, as in "The knobs and buttons of a
MIDI controller". Only written when there are any; an older Sona Studio
leaves them out.

A track that was given another sound has `"instrument"`, and a track or
the song with effects has `"effects"` (both as in "Another sound for a
track, settings, effects" above; effects are written without their
`uid`, which is given anew when the song is opened). They are only written
when there are any, so a song without them is the same file as before,
and an older Sona Studio, which does not know them, opens the song with
each track's own sound and no effects. An instrument or an effect that
was switched off because it crashed has `"crashed": true` (only then; an
effect also `"on": false`). A plugin's state can be long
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

A recording from the microphone is kept the same way, with `"kind":
"audio"`, `"source": "recording"`, and `"file"` relative to Music, Sona
Studio, Recordings (`"New song, 2026-12-09 14.05/take 1.wav"`): `"id"`
(`"rec:"` and the file), `"name"` ("Take 1"), `"sound": "audio-mine"`,
`"seconds"` (from the bar it was recorded at), `"lead"` (seconds in the
file before that), `"beats"` (the whole beats it covers, at the tempo it
was recorded at), `"stretch": false`, `"gain_db": 0`, `"recorded"` (when)
and `"tempo"` (the song's, then). Its track has the sound `audio-mine`
(as tracks of My loops have) and the name Microphone. There are no new
keys outside such items, so a song without recordings is written as
before. The version is still 2: an older Sona Studio takes a recording
for a recorded loop whose file is missing, says so, plays the rest and
keeps it.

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
- `scan` (`fresh`: true also tries again those that failed before):
  looks for VST3, VST2 (`"format": "VST"`) and LV2 plugins; answers with
  `instruments` and `effects` (each `{"key", "name", "maker", "format",
  "category", "instrument", "id"}`, `"windows": true` for a plugin made
  for Windows that yabridge bridges, and `"file"` for a VST2 plugin: the
  name of its file), `failed` (names of those that crashed or did not answer) and
  `new` (what was not known before). With `background`: true it answers at
  once (`scanning`: true) and sends `{"event": "scanned", ...}` with the
  same lists when it is done. Looks in the usual places, VST3_PATH,
  LV2_PATH, VST_PATH, LXVST_PATH, and lib/vst3, lib/lv2, lib/vst and
  lib/lxvst under every folder in
  SONA_STUDIO_PLUGIN_PATH, ~/.nix-profile, /etc/profiles/per-user/USER and
  /run/current-system/sw. `instruments`: what the last scan found.
  `plugins`: the same lists without looking again, and `builtin`
  (Tracktion's effects, by type).
- `song`: `bpm`, `tempos` (`[[beat, bpm]]`, the tempo's steps from
  `tempo.py`; one tempo when left out), `master_db` (the level of everything together; -6 when
  never given), `effects` (the whole song's; they stay as they are when it
  is left out), and `tracks`, each `{"id", "sound", "gain_db", "audible",
  "effects", "transpose", "clips": [{"start", "length", "notes": [{"pitch", "beat" (from the
  clip's start), "length", "velocity"}]}]}`, and `"pan"` (-1 hard left to
  1 hard right) when the track is not in the centre. `transpose`
  (semitones, 0 when left out) moves the notes played live on the track,
  not its clips: their notes come moved already. A sound is
  `{"kind": "plugin", "plugin": "Surge XT", "patch": "/path.fxp"}`,
  `{"kind": "sampler", "samples": [{"path", "note", "gain_db"}]}`,
  `{"kind": "synth"}` (Tracktion's own, when Surge XT is missing) or
  `{"kind": "audio"}` (no instrument: recorded loops). A clip of a
  recorded loop is `{"start", "length", "name", "audio": {"file" (full
  path), "bpm" (its own tempo), "beats" (one time round, at that tempo),
  "stretch" (follow the song's tempo and go round; false: play once, as
  it is), "semitones", "gain_db", "song_bpm" (the tempo this piece is
  stretched to, when the song's tempo changes), "start" (the timing check,
  only when it is not 0: seconds into the file where one time round
  begins, because the loop's first beat is there; less than 0, that far
  before the end of one time round. The cycle is read round from there
  before it is stretched, and a loop at the song's own tempo that only
  needs moving is copied, not stretched)}}`. For a piece of a loop that was cut
  (`bars.py`), `audio` also has `"offset"` (seconds into the sound where
  the clip begins: into one time round the loop, at the song's tempo, for
  a loop that goes round; into the file for a sound played once) and
  `"fade_in"` or `"fade_out"` (true: it comes in, or goes out, over 4 ms,
  so that a cut does not click). A loop that must be stretched or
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
- `preview` (as `audition`, with `step` "bar" or "beat", `until` a beat,
  and for a recorded loop `audio` as it is pasted): while the song plays,
  the loop WITH the song, in time (sonastudio/preview.py, ui_preview.py).
  It is placed on the song's timeline as clips on a track of its own, from
  the next bar line (or counted beat) at least 0.25 s ahead, round and
  round from there, cut where the tempo changes and stretched to each
  tempo as pasted loops are, to `until` or, while the song goes round
  marked bars, all round them (the bars before where it began are filled
  once it has begun, `tickPreview`). A preview asked for while one plays
  takes over on its own next bar line; the one before is cut there, a
  recorded loop fading out over the last 8 ms, so the two never sound
  together. Answers the state with `at`, the beat it begins on; fails with
  `not_playing` when the song is not playing (the window then uses
  `audition`) and `too_late` at the very end of the song. `preview_stop`
  ends it (fading out within 30 ms); the song plays on. `play`, `stop`,
  recording, `audition`, `render` and a tempo change end it at once.
  `state` has `previewing`.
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
    plugin does not say), "steps" (0: it moves smoothly), "id" (the
    plugin's own name for the setting, the same in every run)}]`.
  - `param` `n` and one of `value` (0 to 1), `text` (typed), `step` (1,
    -1, 10, -10), `to` ("lowest", "highest", "default"): answers `text`,
    `value`, `changed`, `understood` (false: the text was not), `no_default`
    and `others` (settings whose name or text changed with it).
  - `plugin_state`: `state`, for the song.
- `meters` (`reset`: true starts them again after reading): `tracks`
  `{ID: {...}}` and `song` `{...}`, each with `peak_now`, `true_peak_now`
  (since the last time asked), `peak`, `true_peak`, `momentary`, `short`,
  `integrated`, `overs`, `over_db`, `loudest_short`, `loudest_beat`,
  `peak_beat`, `correlation`, `correlation_lowest`, `correlation_all` (in
  decibels and LUFS; -150 for nothing), and `latency_samples` (what
  Tracktion delays playing by, for plugins that look ahead). The `song`
  command also takes `pan_law` (0 to 3) and, on each track, `trim_db`,
  `invert` and `width` (percent).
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
  data, data], as if it had just arrived from a keyboard; more numbers for
  a system exclusive message; `from`: the keyboard it is said to come
  from, else the made-up one that is plugged in), and
  `play_on_clicks` (a note) `count` `ms`: a player who plays that note at
  the very moment each click is heard in the stand-in sound device.
- `controls` `bindings`: every knob and button that has a job, the whole
  list each time: `{"id", "kind": "cc", "channel", "number", "track" (a
  track's id), "effect" (an effect's uid; left out: the track's
  instrument; with no `track`: an effect of the whole song), "param" (a
  setting's `id`)}` for a knob, `{"id", "kind": "cc" or "note", "channel",
  "number", "action": "play_stop", "record", "click" or "start"}` for a
  button. The answer has `bound` and `unresolved` (the ids of knobs whose
  plugin or setting is not there now; they are looked for again when the
  knob moves, and the knob is still not passed on to the instrument).
- `learn` `on` `what` ("knob": a controller number; "button": that, when
  pressed, or a key or pad): the next such control is told in a `learned`
  event and not used for anything else, also not afterwards, until
  `controls` is sent again. Bank select, data entry and the channel's own
  commands (controllers 0, 6, 32, 38, 96 to 101, 120 to 127) are never
  learned.
- `inputs`: `inputs` (the sound inputs the engine itself can name, `[{"id",
  "name"}]`: only the tests' made-up ones, with the stand-in device),
  `system` (true with a real sound device: the window asks the computer's
  sound system for the names) and `open` (whether an input is open now).
- `input_check` `input` (an id: `""` for the computer's own microphone,
  else the PipeWire name of a source) `seconds` (3) `skip` (seconds let
  go by first, 0): opens the input and answers at once (an error in plain
  words if it can't be opened); when it has listened it closes the input
  and sends the event `input_level`. Stops what is playing first.
  `input_check_stop` ends it early, with no event.
- `record_audio` `input` `path` (the sound file to make, a full path that
  is not there yet) `from` (a beat) `count_in` (beats, 4) `monitor` (hear
  the input meanwhile): opens the input (an error, and nothing starts, if
  it can't be), then plays as `record` does, with the count-in's clicks.
  `record_audio_stop`: stops, closes the input, makes the file and answers
  with the state and `from`, `end`, `take` (`{"path", "seconds" (from the
  place on), "lead" (seconds in the file before it), "rate",
  "channels"}`), `level` (`{"peak_db", "rms_db", "clipped"}`), `gaps`,
  `lost`, `stopped` (why, when the input stopped by itself) and `timing`
  (`{"by": "sound system" or "count", "input_ms", "output_ms",
  "spread_ms"}`, for measuring); or `silent`: true and no `take` when
  nothing but silence came in; or `nothing`: true when it was stopped
  before the place. `state` has `recording_audio` and `input_open`, and
  while recording `input_peak_db` (since last asked), `input_error` and
  `take_so_far` (above: what the window needs to keep the take if the
  engine stops in the middle).
  `play`, `stop`, `audition`, `render` and `input_check` end a recording
  and throw it away.
- In a clip's `audio`, `"offset"` (seconds): where in the file a sound
  that plays once starts (a recording at the very start of the song).
- `quit`.

Besides answers the engine sends lines of its own, with `"event"`:
`ready`; `midi_connected` and `midi_disconnected` (`name`, and
`keyboards`: all that are connected now), once for each keyboard that is
there when the engine starts and whenever one is plugged in or taken out;
`note` (`on`, `pitch`, `velocity`) for each note a keyboard plays, while
`midi_echo` is on; `midi_unused` (`reason`: "no track" or "no
instrument"), once for a track, when a keyboard is played and there is
nothing to play; `learned` (`kind`, `channel`, `number`, `value`,
`device`: the keyboard's name) for the control that was moved while
`learn` was on (`kind` "mmc" for a button that sends MIDI Machine
Control); `control` (`id`, `track`, `effect`, `n`, `name`, `text`,
`value`) when a knob that turns a setting has stopped moving;
`control_action` (`action`: "play_stop", "record", "click", "start" for a
button that was given that job; "play", "stop", "record", "start" for
MIDI Machine Control) when a button was pressed;
`input_level` (`input`, `peak_db`, `rms_db`, `clipped`:
the share of samples at full level, `seconds` listened, `arrived`: whether
any sound came at all, `error`) when an `input_check` has ended; and,
as its last words when it crashes, `crashed`: `plugin` (the name of the
plugin it was running, or empty), `where` (the track's id, "the whole song", or "a
sound being heard"), `effect` (the effect's uid, when it was an effect),
`doing` ("loading", "playing", "starting", "settings" or "state") and
`signal`. It then ends with exit code 128 plus the signal. With `"hung":
true` and `"signal": 0` the plugin did not crash but never came back
with a block of sound while playing (exit code 75).

With `SONA_STUDIO_AUDIO=null` the engine uses no sound card: a stand-in
device runs in real time and throws the sound away, and `state` tells how
loud it was (`null_peak`, and each side on its own: `null_left` and
`null_right`). The tests use it. It has no sound inputs,
unless `SONA_STUDIO_TEST_INPUT` is set: then there are made-up ones, timed
against the stand-in device's own clock (`TestInputs` in `audioin.h`):
`test:clicks` (someone who claps at the very moment each click is heard),
`test:tone`, `test:quiet`, `test:loud`, `test:silence`, `test:left` (one
side only), `test:stereo`, `test:dead` (gives nothing) and `test:missing`
(can't be opened). The input `""` is then the one the variable names, or
the tone. `SONA_STUDIO_TEST_INPUT_LATENCY_MS` makes them late by that much,
and say so. `SONA_STUDIO_DEBUG=1` prints
each command (engine) on standard error. The window prints on standard
output (where the engine writes nothing, so the lines of the two never
run into each other): each key that reaches it (`key NAME ...`, with
`lag`: the milliseconds from the key going down to the window having it,
and `at`: the time of day in seconds) and each thing it has the screen
reader say (`say WORDS`).

Tracktion looks for new MIDI devices every few seconds and, when the list
changes, rebuilds its devices, which stops a playing song; on PipeWire the
list changes once just after starting. So the engine turns that looking
off, and finds MIDI keyboards itself (above).

The engine looks for the next command every 2 milliseconds (it was 10): a
note from the computer's keys waits there. Each line is given the moment
it arrived, which is when a `note` is taken to have been played.

## Tests

`checks/studio-mixer-test.py`: the mixing console. The Sona folder alone
is the model (programs check): the Mixer's lines in every word mode,
phase, width and trim with undo and their limits, the pan law, channel
strips, the song file and damaged values, the meters in words. `--engine
STUDIO` (studio check) plays and renders with no sound card: a track's
and the song's peak and loudness within half a decibel of what they are,
true peak 3 dB over the samples of a tone at a quarter of the rate, three
overs counted with their height, a phase-inverted copy cancelling, the
mono check at -1, width 0 exactly mono, trim, the four pan laws, the
equalizer's band and filters, compressor and limiter as set, the gate,
every own effect playing, settings said and typed, a channel strip's
settings given, and plugin delay compensation to the sample with the
Limiter and the Vibrato.

`checks/studio-miditools-test.py`: the MIDI tools. The Sona folder alone
is the model (programs check): the roll's hits, velocities and pan points
exact, a second roll on the same roll track, undo exact, a roll replacing
the hats of a groove, the marked bars, presets, a melodic roll; the
generators in D dorian, the same for the same take, chords voiced close,
Euclid; transformations that undo each other (transpose, scale steps,
invert, reverse, longer and shorter), legato, crescendo, strum,
randomise, snap, arpeggiate, the marked bars only; variations the same
for the same take, in the scale, undone exactly; the scale's snapping,
steps, degrees, the song file and the Key box; events in the Notes edit,
the song file, a piece of a part and MIDI files both ways. `--engine
STUDIO` (studio check): a roll's 8 hits within 3 ms and its pan sweep
from hard left into the centre, an arpeggio's notes within 1 ms of a
sixteenth apart, and a part's volume controller heard.

`checks/studio-timing-test.py`: the timing check and micro edits; no
argument but the Sona folder is the model (programs check), `--analysis`
(numpy) sorts made-up loops of known tempo and start, `--engine` renders
loops corrected late, early and for tempo at 90, 120 and 140 and a slipped
clip (both in the `studio` check).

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
x42-gmsynth, x42-avldrums and dexed, which come with the package, and
mda_lv2, which is there for the test only): the General MIDI Synth's piano dies away and its church organ does
not, also after the instrument was made anew; a drum track with an AVL
kit; two of Dexed's own programs are two sounds; an LV2 effect. With `cc`
on the PATH two made-up VST3 plugins are built, one that aborts when it is
loaded and one that never returns: a second engine must name both, go on
playing a song meanwhile and answer within a second, and not try them
again; and no second process of a scan may be left, not after the scan,
not when the engine quits or is killed while one is stuck in a plugin,
and not at the end of the whole run (`scan_processes` only ever counts
the run's own).

VST2 (`vst2_tests`; `--only-vst2` runs only these): with `cc` and `--fst`
(FST's source), a made-up VST2 instrument is built with FST (three
programs: a sine, a square, a saw; one setting), one that crashes while
it plays, and one in `~/.vst` that aborts when it is looked at. They must
be found with their keys, the one that aborts named; the programs must be
sounds (the square harsher than the sine), the setting a list that
changes, the state kept; the one that crashes named, switched off, and
the song playing on. `--vst2` gives packages with real VST2 plugins (the
flake check: ZynAddSubFX and master_me, which are there as LV2 or VST3
too): each is offered once, and ZynReverb's VST2 rings on after the
notes. Tried by hand, not in the check (they need an X display or Wine):
the DISTRHO ports of Dexed (32 programs) and TAL-NoiseMaker (256) on a
private Xvfb, and a Windows VST2 plugin (Airwindows Galactic, MIT,
64-bit) through yabridge in a private home: added from a zip file,
bridged into `~/.vst/yabridge`, found as a Windows plugin, and its reverb
heard in a rendered song.

A new account (`first_look_tests`): with a new `XDG_CONFIG_HOME` the
engine's lists are empty and it says `"unlooked": true`; asked to look in
the background it then has the plugins (with `--plugins`, five kits of
real drums and the sixteen families of real instruments for the Sounds
window); started again it knows them and does not look; and when a VST3
it knew has gone from where it was, it says `unlooked` again.

Plugins that crash (`guard_model_tests`, `crash_tests`). In `--model`:
what is switched off and how, the words, undo and redo, the song file,
and when the engine is and is not started again (with a clock of the
test's own). With the engine and `cc`: five made-up LV2 plugins are
built (`CRASH_PLUGIN`): an instrument that crashes 30 blocks after its
first note, an effect that aborts after 30 blocks of sound, an
instrument that aborts when it is made, an effect that crashes when it
is given a state, and an effect that never comes back after 30 blocks
of sound (noticed after the 2 seconds the test allows, while a long
export is left alone). `Keeper` does what the window does, with no
window.
Checked: the engine names each (plugin, track, effect, what it was
doing, the signal), while playing and while exporting; the engine is
started again; the song plays on and the track sounds as its own sound
did; the export works; the song file keeps the plugin switched off; a
knob of a made-up MIDI controller that turned a setting of the plugin
touches nothing after the engine was started again (not the sound that
stands in either) and turns the new plugin's setting once it is
switched on again; switched on again it crashes and is caught again; a plugin that is only
heard changes nothing; an engine that crashes with no plugin running is
started again once and not a second time right away.

Windows plugins (`windows_model_tests`, in `--model`): with a stand-in
for the optional program's command (`WINDOWS_STANDIN`, a shell script
that notes every call and the Wine folder it was given), what the window
says when the program is missing; the Wine folder made once and with no
Mono or Gecko questions; a zip file with a plugin, other files and a
path that tries to leave the folder; a folder with a Windows plugin, a
Linux one and a file that is neither; installers told apart and run
quietly or not; `yabridgectl add` and `sync`, and `sync --prune` after
removing; the lists and the words. No Wine and no network there. The
real thing is outside the flake check
(`~/Documents/claude-answers/sona-review-handoff/studio-test/safety-window/windows-real.sh`):
the optional program as built by Nix, a private home, Wine folder and
display, and the official Windows build of Surge XT, from its zip file
and with its installer.

The two together (`joined_tests`, in the MIDI tests' engine, which has
looked for no plugins itself and uses the list the first engine kept): a
part recorded on a track that was given a sound plays with that sound and
through the track's effects; the computer's keys play it; on the General
MIDI Synth a held key on the church organ holds and on the piano dies
away, and after live notes the recorded part is still the organ; a key
hits the snare of an AVL drum kit; and with the clock fed the way a real
sound card feeds it, recording stays on the beats with two effects on the
whole song, and after they were moved and taken away.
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

Pan, pasting, bars and sections (`arrange_model_tests`,
`arrange_engine_tests`): in `--model`, the words for a track's place,
runs of presses and undo, the song file; every kind of loop pasted on
every kind of track; pieces of every kind of loop; bars inserted, deleted,
copied and pasted, where every note of the song is compared with where it
was; sections. With the engine: a steady tone on a track moved to five
places, each side measured against `pan::gainsFor` and the two together
against the centre, hard left silent on the right, back in the centre the
same file sample for sample; a drum track with an echo hard right; a
track moved while the song plays, heard on the stand-in device, each side
on its own; Auto pan measured every twentieth of a second against where
it should be, at two tempos and two speeds, from a saved song, switched
off, and on the whole song; bars inserted into a drum track (the rest
compared sample by sample), into a recorded loop that follows the tempo
(a click every beat and a half, so a piece that began at the wrong place
in the loop would show), at another tempo, copied and pasted, deleted
again, and into a sound played as it is.
A track's octave (`octave_model_tests`, `octave_engine_tests`): in
`--model`, the words, the limits, undo, the song file, drum tracks and
tracks of recorded sound, and a recording that lands on another track.
With the engine: one long C 4 is rendered as it comes, an octave lower and
an octave higher, and its pitch measured in the sound file (261.2, 130.7
and 523.0 Hz); live notes on a moved track are told apart on the drum kit,
which has a sound on some notes only (a key that is silent as it comes
hits the snare an octave lower); a recording keeps the keys that were
played, and plays the snare on the beats when it is moved as the track is;
a key held while the octave changes stops when it is let go.

MIDI controls (`controls_model_tests`, `controls_engine_tests`): in
`--model`, the words, a knob moved from one setting to another, knobs of
effects, undo, the song file (and that a song without knobs is written as
before), the program's buttons and their file. With the engine (the MIDI
tests' engine and its made-up keyboard): learning passes over keys and
bank select and tells the first knob moved; the knob sets Surge XT's
Global Volume over its whole range and the rendered song is 24 dB quieter
with it half way down; fifteen moves in a row are told once; the song
saved and opened again sounds as the knob left it and the knob still
turns the setting on the new instrument; the pedal (controller 64) holds
a note as it comes and no longer does when it was given a setting, which
shows that a control with a job does not reach the instrument; a knob on
another channel turns a setting of one of Tracktion's effects; buttons
are told once for each press; MIDI Machine Control.

MIDI files (`midifile_model_tests`, `midifile_engine_tests`): two files
written by hand, byte for byte, are in the test (`MIDI_FORMAT_0`: one
track with two channels, running status, note-ons with no velocity, a
time of two bytes; `MIDI_FORMAT_1`: a track of tempo, 3/4 and key, a
flute with the pedal, and a track with two channels). In `--model`: what
is read from them, files that are damaged or not MIDI files, the import
into an empty song and into one with notes, the names, the volumes, undo,
a file that is too long, and a song written as a MIDI file and read back
(109 notes, the bass an octave lower, a part with notes off the beat: the
same notes at the same places). With the engine: the hand-made file's
piano plays C 4 at the start (261.6 Hz) and E 4 on the second beat
(329.6 Hz), its two bass drums are heard at 0.751 and 1.480 seconds (one
of them is a drum the kit has not), the General MIDI Synth's electric
piano is another sound than Sona Studio's own, and a song of Sona
Studio's loops written as a MIDI file and read back renders the same (the
beginnings of its sounds within 0.02 ms, the level within 0.01 dB).
The microphone (`mic_model_tests`, `mic_engine_tests`): in `--model`, the
choice and its file, the list made from what pactl prints (never run
there), the words for levels, where takes go, a take placed in a song,
undo, delete, copy and paste, the song file (and that a song without
recordings has no new keys), missing sound files, what the engine is
given, and what is said when a recording ends. With the engine (two more,
with `SONA_STUDIO_TEST_INPUT`): no input open at the start; someone who
claps on every click, at two tempos, once with a count-in before the
start of the song: the claps must be within 2 ms of the beats in the
sound file, and within 3 ms in the exported song (placed with
`recordings.place`, also after undo, redo, copy and paste, and with the
tempo changed); silence, an input that gives nothing, one that is not
there, stopping in the count-in; a quiet, a good and a too loud tone,
measured in a recording and by `input_check`; one side only becomes one
channel; hearing yourself; Stop and Play end a recording and leave
nothing behind; and an input 37 ms late with the clock fed as a real
sound card feeds it. No sound input of the computer is opened: the check
runs where there is no sound hardware.

Sampled instruments (`samples_model_tests`, in `--model`): the real
catalogue (every pack pinned, a licence that allows any music, the VSCO
list and its names); made-up collections from a local web server (a
tar.gz, a drum kit moved to the General MIDI keys, a pack of single files
checked the git way that is stopped and gone on with, and a 7z when
`7zz` is there); a damaged download and a file that tries to leave its
folder; one window at a time; the Sounds window's lists; a track given
one, the song file, credits, and a song whose instrument has gone. VST3
preset files are found where Steinberg's places say. With the engine
(`sfizz_engine_tests`, when sfizz is among `--plugins`): two made-up SFZ
files play their recordings at their pitch; a state that names another
file, and one from a folder that moved, play the file the song names; a
kit moved to the General MIDI keys plays a drum loop's kick, and as it
came does not; Dexed's sixth program written as a .vstpreset sounds as
that program, and a damaged preset file is named.

The loop library is tried on a tiny made-up dataset the test makes (with a
CC BY-NC and a Sampling+ loop that must be left out): choosing tempo, key,
kind and style; downloading from a local web server (stopped and gone on
with, a damaged file, a server error); finding loops; songs with recorded
loops, missing ones and credits (all in `--model`); and with the engine,
making the library with ffmpeg, a 2-bar loop at 90 lasting 2 bars in a
song at 120 with every beat within a few milliseconds, a loop in A minor
sounding in C in a C minor song, and loudness.

The keys, with the screen reader running (`checks/studio-keys-test.py`,
the flake output `sona-studio-keys-test`; several minutes, not run by
GitHub): a whole Sona in a virtual machine nobody sees, Linda running,
and every key typed on the machine's own keyboard, so that it goes the
way a person's key goes, through Linda first. Sona Studio runs with
`SONA_STUDIO_DEBUG=1` and `SONA_STUDIO_AUDIO=null`; for each key the test
looks in Sona Studio's own log for the key (it arrived) and for what was
said (it did what it is for), and in Linda's log for Linda speaking it.
The tests of the window on a private display read it with no screen
reader running, and so cannot see a key the screen reader keeps: Linda
searches a GTK 3 list box by first letter and takes every letter typed
on its rows, which is why the lists here have the plain role "list"
(`sonastudio/a11y.py`). The test also runs Sona Studio as it was before
that, where the letters must be lost, and measures how long a key takes
with and without Linda. Run it before a release and after any change to
keys or lists:

    nix build -L .#sona-studio-keys-test

A new key in a list belongs in that test.

## Licences

Tracktion Engine is GPL 3 or later (or commercial); JUCE is AGPL 3 (or
commercial). FST, the free VST2 header the engine is built with, is GPL 3
or later. Together the engine is under AGPL 3 terms, and so is the
package. Surge XT, which comes with it, is GPL 3. The loops and the drum
kit are Sona's own. Sona Sound Editor uses ffmpeg (here built
with GPL parts, GPL 2 or later) and the Rubber Band library inside it (GPL 2
or later), and pulseaudio's parecord (LGPL 2.1 or later), each as a program
of its own.

The other plugins that come with it: x42-gmsynth is GPL 2 or later, and
the GeneralUser GS soundfont inside it has its own licence, which allows
any use in music, private or commercial. x42-avldrums is GPL 2 or later;
the recordings in it are Glen MacArthur's AVL Drumkits, CC BY-SA 3.0, with
his statement that music made with them may be shared or sold freely and
without credit (share-alike is for changed or new sample sets). Dexed is
GPL 3; the Dragonfly reverbs and master_me are GPL 3 or later. sfizz is
BSD 2 (the library) and GPL 3 (its plugins). Odin 2 is GPL 3, its factory
sounds too (they are part of its source, under its licence). Vitalium is
GPL 3 (Vital's own presets and wavetables are not free and are not in
it). ZynAddSubFX is GPL 2 or later, with its banks of sounds, which come
with it. DrumGizmo is LGPL 3 or later; its kits are not part of the
package: each person downloads them, and each is CC BY 4.0 (credited in
the credits file on export). The sampled instruments are
not part of the package: each person downloads them, and each keeps its
own licence (CC0, CC BY 3.0 or CC BY 4.0; see Sampled instruments). The
played grooves (the Groove MIDI Dataset, CC BY 4.0) are not part of the
package either: each person downloads them. The recorded loops are not part of the package: each
person downloads them, and each keeps its own licence (CC0 or CC BY 3.0).
