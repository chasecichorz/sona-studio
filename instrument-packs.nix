# More instruments for Sona Studio, as packs to add when they are wanted.
#
# Sona Studio comes with many instruments (Surge XT, the General MIDI
# Synth, Dexed, Odin 2, Vitalium, ZynAddSubFX, sfizz and the drum kits).
# Each pack here is another free instrument collection made ready for Sona
# Studio, the way the packs of more effects are (effect-packs.nix): only
# the part the sound engine uses (the LV2 or VST3 plugins), without
# programs of their own and, where they come apart, without their windows.
#
# Two kinds of pack:
#   - synthesizers (obxd-tal, string-machine, helm, jc303, synthv1);
#   - "sound sets" for Real instruments: the General MIDI Synth again, the
#     same program, playing another General MIDI soundfont (gm-fluidr3,
#     gm-musescore). Each is a plugin of its own, with its own name
#     ("urn:sona-studio:gmsynth:ID"), so a track keeps the set it was given
#     and two sets can play in one song. GeneralUser GS, which comes with
#     Sona Studio, stays the set a new person starts with.
#
# Not installed by default and not on the install disc. Each is in Sona
# Manager's Popular Software (Making audio and video, "Studio instruments:
# ..."), in Sona Studio's Sounds window ("Get more instruments..."), or:
#     sona add sona-studio-instruments-synthv1 (and -obxd-tal, -string-machine,
#                                                -helm, -jc303, -gm-fluidr3,
#                                                -gm-musescore)
# Once installed, a pack's plugins are in /run/current-system/sw/lib/lv2
# or lib/vst3, where the engine looks, and its file
# share/sona-studio/instrument-packs/ID.json tells Sona Studio that the pack
# is there (sonastudio/instrumentpacks.py). The names, sizes and words are
# in instrumentpacks.py and in sona-tools/popular.json, and the programs
# check makes sure the three agree.
#
# All of it is free software (each pack's licence below), and so are the
# two soundfonts (MIT). Every instrument of every pack was played in Sona
# Studio's engine with no display and no sound card: each makes a sound,
# and they differ from each other (checks/studio-instruments-test.py, the
# "studio-instruments" check).
#
# Not made, and why (tried in the engine on December 11, 2026):
#   - Yoshimi (the sister of ZynAddSubFX): as a plugin it plays one sound;
#     its 1,834 sounds are chosen in its window or through LV2's programs,
#     which the engine's host does not speak, and it would bring 736 MB.
#     ZynAddSubFX, with 1,150 of the same kind of sounds, comes with Sona
#     Studio already.
#   - padthv1 (rncbc's pad synthesizer): it is built with Qt 5, synthv1 with
#     Qt 6, and the engine cannot hold both; padthv1 stopped the engine when
#     it was loaded (Qt 5 found no way to draw nowhere).
#   - samplv1 and drumkv1 (rncbc's samplers): silent until a sound file is
#     given to them. samplv1 can be given one without its window (as its
#     state: tried, it plays), but Sona Studio has no place yet to choose
#     the recording, so neither is offered.
#   - Vex, DrumSynth and JuceOPL (DISTRHO Ports): Vex needs a fixed block
#     length the engine does not promise and does not load; DrumSynth is
#     silent without a kit file chosen in its window; JuceOPL is not marked
#     as an instrument.
#   - Cardinal (VCV Rack as a plugin): a whole modular rack that is patched
#     in its window, by dragging cables; as it comes it plays one plain
#     patch, and its settings are 24 numbered knobs. Nothing to offer
#     without the window.
#   - MuseScore General as .sf3 (38 MB): the General MIDI Synth reads only
#     .sf2; the .sf2 (206 MB) is used.

{ lib, runCommand, fetchurl, x42-gmsynth, soundfont-fluid
, synthv1, distrho-ports, string-machine, helm, jc303 }:

let
  # A pack: SCRIPT puts plugins in $out/lib/lv2 or $out/lib/vst3; then the
  # file that says the pack is installed.
  pack = { id, title, description, license, homepage, script }:
    runCommand "sona-studio-instruments-${id}" {
      passthru = { packId = id; inherit title; };
      meta = {
        inherit description license homepage;
        platforms = [ "x86_64-linux" ];
      };
    } ''
      mkdir -p $out/lib/lv2 $out/lib/vst3 $out/share/sona-studio/instrument-packs
      ${script}
      chmod -R u+w $out
      rmdir --ignore-fail-on-non-empty $out/lib/lv2 $out/lib/vst3
      # (Each plugin's own description says it is an instrument.)
      n=$( (find $out/lib -maxdepth 2 -name '*.vst3'; grep -sl 'lv2:InstrumentPlugin' $out/lib/lv2/*/*.ttl | grep -v '_ui\.ttl$' | xargs -r -n1 dirname | sort -u || true) | wc -l)
      [ "$n" -gt 0 ] || { echo "no instruments in ${id}"; exit 1; }
      printf '{"id": "%s", "title": "%s", "instruments": %s}\n' '${id}' '${title}' "$n" \
        > $out/share/sona-studio/instrument-packs/${id}.json
    '';

  # The General MIDI Synth (x42's gmsynth.lv2) built again around another
  # soundfont. It reads GeneralUser_LV2.sf2 from its own folder, so the
  # soundfont is put there under that name; its plugin name and bundle are
  # changed, so it is a plugin of its own beside the one Sona Studio has.
  gmsynthWith = { id, name, soundfont }:
    x42-gmsynth.overrideAttrs (old: {
      pname = "sona-gmsynth-${id}";
      postPatch = (old.postPatch or "") + ''
        cp ${soundfont} sf2/GeneralUser_LV2.sf2
        substituteInPlace src/gmsynth.c \
          --replace-fail '"http://gareus.org/oss/lv2/gmsynth"' '"urn:sona-studio:gmsynth:${id}"'
        substituteInPlace lv2ttl/manifest.ttl.in lv2ttl/gmsynth.ttl.in \
          --replace-fail 'http://gareus.org/oss/lv2/@LV2NAME@' 'urn:sona-studio:gmsynth:${id}'
        substituteInPlace lv2ttl/gmsynth.ttl.in \
          --replace-fail 'doap:name "General MIDI Synth"' 'doap:name "General MIDI Synth, ${name}"'
      '';
      makeFlags = (old.makeFlags or [ ]) ++ [ "BUNDLE=gmsynth-${id}.lv2" ];
    });

  # MuseScore General (MIT): FluidR3 made mono and lighter, with better
  # pianos, strings and drums, by S. Christian Collins for MuseScore.
  museScoreGeneral = fetchurl {
    url = "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf2";
    sha256 = "1wwvicyl3g56ypdqkyhms68nvqm2sx7rr425kbqp0pjjn72d4lgf";
  };

  copyBundles = from: names: lib.concatMapStringsSep "\n" (b: "cp -rL ${from}/lib/lv2/${b}.lv2 $out/lib/lv2/") names;
in
{
  # synthv1 (Rui Nuno Capela, rncbc): two oscillators, each with its own
  # filter and envelopes, many settings and no sounds of its own (rncbc's
  # plugins keep the person's own presets). Its window is in the same file
  # as the sound (Qt 6), so Qt comes along; Sona has Qt 6 already.
  synthv1 = pack {
    id = "synthv1";
    title = "Studio instruments: synthv1";
    description = "synthv1 for Sona Studio: a classic two-oscillator synthesizer with many settings";
    license = lib.licenses.gpl2Plus;
    homepage = "https://synthv1.sourceforge.io";
    script = copyBundles synthv1 [ "synthv1" ];
  };

  # From DISTRHO Ports (each GPL 3 or later): OB-Xd, a copy of the
  # Oberheim OB-X; TAL-NoiseMaker, a classic analog-style synthesizer with
  # 256 sounds and 91 more by Noise4U; Wolpertinger, a simple polyphonic
  # synthesizer. As LV2, the only way DISTRHO Ports has them.
  obxd-tal = pack {
    id = "obxd-tal";
    title = "Studio instruments: OB-Xd and TAL-NoiseMaker";
    description = "OB-Xd, TAL-NoiseMaker (with about 350 sounds) and Wolpertinger, from DISTRHO Ports, for Sona Studio";
    license = lib.licenses.gpl3Plus;
    homepage = "https://github.com/DISTRHO/DISTRHO-Ports";
    script = copyBundles distrho-ports [ "Obxd" "TAL-NoiseMaker" "TAL-NoiseMaker-Noise4U" "Wolpertinger" ];
  };

  # String Machine (Jean Pierre Cimalando, Boost licence): the string
  # ensemble keyboards of the seventies, with 18 sounds. Its window is a
  # file of its own and is left out; the VST2 copy is left out too.
  string-machine = pack {
    id = "string-machine";
    title = "Studio instruments: String Machine";
    description = "String Machine for Sona Studio: the string ensemble keyboards of the 1970s, with 18 sounds";
    license = lib.licenses.boost;
    homepage = "https://github.com/jpcima/string-machine";
    script = ''
      mkdir -p $out/lib/lv2/string-machine.lv2
      cd ${string-machine}/lib/lv2/string-machine.lv2
      cp string-machine_dsp.so string-machine_dsp.ttl presets.ttl $out/lib/lv2/string-machine.lv2/
      # The manifest without the window's part.
      sed '/#UI>$/,/^$/d' manifest.ttl > $out/lib/lv2/string-machine.lv2/manifest.ttl
      ! grep -q 'string-machine_ui' $out/lib/lv2/string-machine.lv2/manifest.ttl
      cd - >/dev/null
    '';
  };

  # Helm (Matt Tytel, GPL 3 or later): its LV2 plugin and its 274 sounds
  # (the patches are CC BY 4.0, by their makers; music made with them owes
  # nothing). Helm opens them only in its window, so Sona Studio hands one
  # to it as its state (sonastudio/instrumentpacks.py). Not its program or
  # its VST2 copy.
  helm = pack {
    id = "helm";
    title = "Studio instruments: Helm";
    description = "Helm for Sona Studio: a polyphonic synthesizer with 274 sounds";
    license = lib.licenses.gpl3Plus;
    homepage = "https://tytel.org/helm";
    script = ''
      ${copyBundles helm [ "helm" ]}
      mkdir -p $out/share/helm
      cp -r ${helm}/share/helm/patches $out/share/helm/
    '';
  };

  # JC303 (midilab, GPL 3 or later): a copy of the Roland TB-303 bass line
  # synthesizer, the sound of acid house. Its VST3 only (not its LV2 and
  # CLAP copies).
  jc303 = pack {
    id = "jc303";
    title = "Studio instruments: JC303 acid bass";
    description = "JC303 for Sona Studio: the squelchy TB-303 bass of acid house";
    license = lib.licenses.gpl3Plus;
    homepage = "https://github.com/midilab/jc303";
    script = "cp -rL ${jc303}/lib/vst3/JC303.vst3 $out/lib/vst3/";
  };

  gm-fluidr3 = pack {
    id = "gm-fluidr3";
    title = "Studio instruments: FluidR3 sound set";
    description = "Real instruments played from FluidR3 GM, Frank Wen's General MIDI soundfont, for Sona Studio";
    license = with lib.licenses; [ gpl2Plus mit ];
    homepage = "https://github.com/x42/gmsynth.lv2";
    script = copyBundles (gmsynthWith { id = "fluidr3"; name = "FluidR3"; soundfont = "${soundfont-fluid}/share/soundfonts/FluidR3_GM2-2.sf2"; }) [ "gmsynth-fluidr3" ];
  };

  gm-musescore = pack {
    id = "gm-musescore";
    title = "Studio instruments: MuseScore General sound set";
    description = "Real instruments played from MuseScore General, the General MIDI soundfont of MuseScore, for Sona Studio";
    license = with lib.licenses; [ gpl2Plus mit ];
    homepage = "https://github.com/x42/gmsynth.lv2";
    script = copyBundles (gmsynthWith { id = "musescore"; name = "MuseScore General"; soundfont = museScoreGeneral; }) [ "gmsynth-musescore" ];
  };
}
