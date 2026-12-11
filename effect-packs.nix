# More effects for Sona Studio, as packs to add when they are wanted.
#
# Sona Studio comes with a few effects (its own and Tracktion's, Dragonfly's
# reverbs, master_me). Many more free effect collections exist for Linux.
# Each pack here is one of them, made ready for Sona Studio: only the part
# the sound engine uses (the LV2 or the VST3 plugins), without their own
# windows (which Sona Studio never opens, and which would bring a toolkit
# along) and without the plugins that need a window to be any use (meters,
# scopes, analyzers) or that wait for a sound from another track (side
# chain), which Sona Studio cannot give them.
#
# Not installed by default and not on the install disc. Each is in Sona
# Manager's Popular Software (Making audio and video, "Studio effects:
# ..."), in Sona Studio's Effects window ("Get more effects..."), or:
#     sona add sona-studio-effects-lsp      (and -calf, -x42, -airwindows,
#                                            -chow, -zam, -guitar)
# Once installed, a pack's plugins are in /run/current-system/sw/lib/lv2 or
# lib/vst3, where the engine looks (engine/plugins.h, searchPathFor), and
# its file share/sona-studio/effect-packs/ID.json tells Sona Studio that
# the pack is there (sonastudio/effectpacks.py). The names, sizes and
# words are in effectpacks.py and in sona-tools/popular.json, and the
# programs check makes sure the three agree.
#
# All of it is free software (each pack's licence below). Every pack was
# tried in Sona Studio's engine with no display and no sound card: its
# plugins are found, load, and change the sound (checks/studio-effects-test.py,
# the "studio-effects" check).
#
# Not made, and why:
#   - A convolution reverb pack. ir.lv2 is marked broken in NixOS (it needs
#     GTK 2), and LSP's Impulse Reverb and x42's IR Convolver need a sound
#     file chosen in their own window, which Sona Studio's host cannot hand
#     them. ZamVerb (in the ZamAudio pack) is a convolution reverb with its
#     rooms built in, and works.
#   - Neural Amp Modeler: neural-amp-modeler-lv2 does not build in NixOS
#     now (and it needs a model file chosen in its window too).
#   - Airwindows as VST3: nixpkgs' "airwindows" is not free (it is built
#     with Steinberg's VST SDK); airwindows-lv2 is MIT and has 180 of them.

{ lib, runCommand, python3, lsp-plugins, calf, x42-plugins, airwindows-lv2
, chow-tape-model, chow-phaser, chow-centaur, zam-plugins, guitarix, gxplugins-lv2 }:

let
  # Keeps only some plugins of an LV2 bundle whose manifest.ttl lists each
  # plugin in a block of its own (as LSP's does): KEEP is the plugin names
  # after the prefix, one a line. The windows' blocks go too.
  keepInManifest = builtins.toFile "keep-in-manifest.py" ''
    import re, sys
    manifest, keep = sys.argv[1], set(open(sys.argv[2]).read().split())
    text = open(manifest).read()
    head, _, rest = text.partition("\n\n")
    blocks = [b for b in rest.split("\n\n") if b.strip()]
    kept = []
    for b in blocks:
        m = re.match(r"\s*plug:(\S+)\s", b)
        if m and m.group(1) in keep:
            kept.append(b.strip("\n"))
    missing = keep - {re.match(r"\s*plug:(\S+)", b).group(1) for b in kept}
    if missing:
        sys.exit(f"not in the manifest: {sorted(missing)}")
    open(manifest, "w").write(head + "\n\n" + "\n\n".join(kept) + "\n")
  '';

  # A pack: SCRIPT puts plugins in $out/lib/lv2 or $out/lib/vst3; the
  # files of their own windows are taken out; then the file that says the
  # pack is installed.
  pack = { id, title, description, license, homepage, script }:
    runCommand "sona-studio-effects-${id}" {
      nativeBuildInputs = [ python3 ];
      passthru = { packId = id; inherit title; };
      meta = {
        inherit description license homepage;
        platforms = [ "x86_64-linux" ];
      };
    } ''
      mkdir -p $out/lib/lv2 $out/lib/vst3 $out/share/sona-studio/effect-packs
      ${script}
      chmod -R u+w $out
      # Their own windows: never opened by Sona Studio.
      find $out/lib/lv2 -type f \( -name '*_ui.so' -o -name '*UI_gl.so' -o -name '*_glui.so' \
        -o -name '*_gui.so' -o -name '*gui*.so' -o -name '*-lv2ui.so' \) -delete
      rmdir --ignore-fail-on-non-empty $out/lib/lv2 $out/lib/vst3
      n=$( (find $out/lib -maxdepth 2 -name '*.vst3'; grep -sh 'a lv2:Plugin' $out/lib/lv2/*/manifest.ttl || true) | wc -l)
      [ "$n" -gt 0 ] || { echo "no plugins in ${id}"; exit 1; }
      printf '{"id": "%s", "title": "%s", "plugins": %s}\n' '${id}' '${title}' "$n" \
        > $out/share/sona-studio/effect-packs/${id}.json
    '';

  # LSP: the stereo ones of what changes a sound, without those that wait
  # for a side chain (sc_...), meters, analyzers, mixers, sends and returns,
  # testers, samplers and those that need a file (impulse reverb, room
  # builder, matcher, profiler).
  lspKeep = builtins.toFile "lsp-keep" ''
    art_delay_stereo autogain_stereo beat_breather_stereo chorus_stereo clipper_stereo
    compressor_stereo deesser_stereo dyna_processor_stereo expander_stereo filter_stereo
    flanger_stereo gate_stereo gott_compressor_stereo graph_equalizer_x16_stereo
    graph_equalizer_x32_stereo limiter_stereo loud_comp_stereo mb_clipper_stereo
    mb_compressor_stereo mb_expander_stereo mb_gate_stereo mb_limiter_stereo
    para_equalizer_x8_stereo para_equalizer_x16_stereo phaser_stereo slap_delay_stereo
    surge_filter_stereo
  '';
in
{
  lsp = pack {
    id = "lsp";
    title = "Studio effects: LSP";
    description = "LSP (Linux Studio Plugins) for Sona Studio: equalizers, compressors, gates, limiters, de-essers, delays";
    license = lib.licenses.lgpl3Plus;      # LSP: LGPL 3 or later (nixpkgs says GPL 2)
    homepage = "https://lsp-plug.in";
    script = ''
      cp -r ${lsp-plugins}/lib/lv2/lsp-plugins.lv2 $out/lib/lv2/
      chmod -R u+w $out/lib/lv2
      python3 ${keepInManifest} $out/lib/lv2/lsp-plugins.lv2/manifest.ttl ${lspKeep}
      # Only the descriptions of the plugins that are kept.
      cd $out/lib/lv2/lsp-plugins.lv2
      for f in *.ttl; do
        [ "$f" = manifest.ttl ] && continue
        grep -qw "''${f%.ttl}" ${lspKeep} || rm "$f"
      done
      cd - >/dev/null
    '';
  };

  calf = pack {
    id = "calf";
    title = "Studio effects: Calf";
    description = "Calf Studio Gear for Sona Studio: compressors, equalizers, reverb, delays, chorus, rotary speaker, saturation, vocoder";
    license = lib.licenses.lgpl2Plus;
    homepage = "https://calf-studio-gear.org";
    script = ''
      # (calf.so is a link to ../../calf/libcalf.so: the file itself is taken.)
      cp -rL ${calf}/lib/lv2/calf.lv2 $out/lib/lv2/
    '';
  };

  # x42: the equalizer, the limiter, the compressor, autotune and the
  # stereo balance. Not the meters, scopes and tuner (they show, and say
  # nothing), the MIDI tools, the test signal, or the convolvers (they
  # need a file chosen in their window).
  x42 = pack {
    id = "x42";
    title = "Studio effects: x42";
    description = "x42 plugins for Sona Studio: a parametric equalizer, a peak limiter, a compressor, autotune and stereo balance";
    license = lib.licenses.gpl2Plus;
    homepage = "https://x42-plugins.com";
    script = ''
      for b in fil4 dpl darc fat1 balance; do
        cp -r ${x42-plugins}/lib/lv2/$b.lv2 $out/lib/lv2/
      done
    '';
  };

  airwindows = pack {
    id = "airwindows";
    title = "Studio effects: Airwindows";
    description = "Airwindows for Sona Studio: about 180 small effects by Chris Johnson: tape, consoles, reverbs, saturation, filters";
    license = lib.licenses.mit;
    homepage = "https://www.airwindows.com";
    script = ''
      cp -r ${airwindows-lv2}/lib/lv2/Airwindows.lv2 $out/lib/lv2/
    '';
  };

  # Chow: JUCE plugins, used as VST3 (as Sona Studio's own JUCE host loads
  # them best). Chow Phaser comes only as VST3.
  chow = pack {
    id = "chow";
    title = "Studio effects: Chow";
    description = "Chow plugins for Sona Studio: a tape machine, a phaser and the Centaur overdrive";
    license = with lib.licenses; [ gpl3Only bsd3 ];
    homepage = "https://chowdsp.com";
    script = ''
      cp -r ${chow-tape-model}/lib/vst3/*.vst3 ${chow-phaser}/lib/vst3/ChowPhaserStereo.vst3 \
        ${chow-centaur}/lib/vst3/*.vst3 $out/lib/vst3/
    '';
  };

  zam = pack {
    id = "zam";
    title = "Studio effects: ZamAudio";
    description = "ZamAudio plugins for Sona Studio: compressors, a maximizer, equalizers, a tube saturator, delay and ZamVerb";
    license = lib.licenses.gpl2Plus;
    homepage = "https://www.zamaudio.com";
    script = ''
      for b in ${zam-plugins}/lib/lv2/*.lv2; do
        case "$(basename $b)" in
          ZamHeadX2.lv2) ;;     # headphone surround: needs files it does not have here
          *) cp -r $b $out/lib/lv2/ ;;
        esac
      done
    '';
  };

  # Guitar: Guitarix's amplifiers, cabinets and pedals, and the GxPlugins
  # (more pedals and amplifiers by the same people). Not the tuner (it
  # shows, and says nothing) or the live looper (it is played from its
  # window).
  guitar = pack {
    id = "guitar";
    title = "Studio effects: Guitar";
    description = "Guitarix and GxPlugins for Sona Studio: guitar and bass amplifiers, cabinets, overdrive, fuzz, wah and other pedals";
    license = lib.licenses.gpl3Plus;
    homepage = "https://guitarix.org";
    script = ''
      for b in ${guitarix}/lib/lv2/*.lv2 ${gxplugins-lv2}/lib/lv2/*.lv2; do
        case "$(basename $b)" in
          gxtuner.lv2|gx_livelooper.lv2) ;;
          *) cp -r $b $out/lib/lv2/ ;;
        esac
      done
    '';
  };
}
