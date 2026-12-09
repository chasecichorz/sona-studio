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
- `windows-plugins.nix` is the optional program "Windows plugins for Sona
  Studio" (yabridge and the Wine it needs).
- `engine/` is `sona-studio-engine`: Tracktion Engine (on JUCE) in C++,
  with no window. It reads one JSON object per line on standard input and
  answers each with one JSON line on standard output. Everything else it
  prints goes to standard error. `main.cpp` is the song, playing,
  rendering and the commands; `plugins.h` (which it includes) is looking
  for plugins, instruments, effects, their settings and their state;
  `midi.h` (which it includes too) is MIDI keyboards, playing a track
  live and recording; `guard.h` is what makes a plugin that crashes say
  its name.

JUCE's own accessibility does not work on Linux, which is why the window
is ours and the engine has none.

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
plain names (`sounds.BUILTIN_EFFECTS`).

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
known. The list is kept between runs, so usually nothing is looked for at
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

## Windows plugins

yabridge runs a VST3 plugin made for Windows in Wine, in a process of its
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
put them too.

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
in the VST3 folder afterwards is the plugin. Then `yabridgectl add` for
the VST3 folder and `yabridgectl sync` (`windows.sync`), which makes
`~/.vst3/yabridge/NAME.vst3` (a small library that loads yabridge, and a
link to the Windows plugin). The engine's ordinary scan finds it there.

The engine (`plugins.h`): a VST3 whose path has `/.vst3/yabridge/` is a
Windows plugin (`isWindowsPlugin`). Its key is `VST3 Windows:Name:id`,
not `VST3:Name:id`, and it has `"windows": true` in the lists: the same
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
  gets the song, the click and the track to play; then one sentence is
  said (`Guard.said`): "The plugin NAME crashed. Sona Studio started its
  sound engine again and switched NAME off on Electric piano. Your song
  is safe." The song is left stopped. Answers that never came are not
  each said (`Engine(gone_error="")`).
- `Guard.gone` decides whether to start it again: not when it stopped
  again within `SOON` (30 seconds) of being started and no plugin is
  named, and not the third time in a row (each within `SOON` of the
  start before). Then the window says to save the song and open Sona
  Studio again.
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
  looks for VST3 and LV2 plugins; answers with `instruments` and `effects`
  (each `{"key", "name", "maker", "format", "category", "instrument",
  "id"}`, and `"windows": true` for a plugin made for Windows that
  yabridge bridges), `failed` (names of those that crashed or did not answer) and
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
nothing to play; and, as its last words when it crashes, `crashed`:
`plugin` (the name of the plugin it was running, or empty), `where` (the
track's id, "the whole song", or "a sound being heard"), `effect` (the
effect's uid, when it was an effect), `doing` ("loading", "playing",
"starting", "settings" or "state") and `signal`. It then ends with exit
code 128 plus the signal. With `"hung": true` and `"signal": 0` the
plugin did not crash but never came back with a block of sound while
playing (exit code 75).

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
did; the export works; the song file keeps the plugin switched off;
switched on again it crashes and is caught again; a plugin that is only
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
kit are Sona's own.

The other plugins that come with it: x42-gmsynth is GPL 2 or later, and
the GeneralUser GS soundfont inside it has its own licence, which allows
any use in music, private or commercial. x42-avldrums is GPL 2 or later;
the recordings in it are Glen MacArthur's AVL Drumkits, CC BY-SA 3.0, with
his statement that music made with them may be shared or sold freely and
without credit (share-alike is for changed or new sample sets). Dexed is
GPL 3; the Dragonfly reverbs and master_me are GPL 3 or later. The recorded loops are not part of the package: each
person downloads them, and each keeps its own licence (CC0 or CC BY 3.0).
