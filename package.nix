# Sona Studio: a music program made for listening and the keyboard.
#
# Two parts:
#   sona-studio-engine  the sound: Tracktion Engine on JUCE, in C++, with
#                       no window. It hosts VST3, VST2, LV2 and CLAP
#                       instruments and effects, and is told what to do in JSON lines.
#   sona-studio         the window: Python and GTK 3, made for the screen
#                       reader, like Sona Media Center.
#
# Tracktion Engine (GPL 3 or later) and JUCE (AGPL 3) are pinned by commit
# below. Surge XT (GPL 3) comes with it and plays the loops; the drum kit is
# Sona Studio's own, worked out from numbers when this is built. ffmpeg makes
# the loop library ready (FLAC, loudness) once it is downloaded, and measures
# the person's own loops (sonastudio/library.py). pactl (from pulseaudio,
# which talks to PipeWire) names the computer's sound inputs for "Check the
# microphone" (sonastudio/recordings.py). 7zz unpacks the sampled
# instruments (sonastudio/samples.py), most of which come as 7z files.
#
# More instruments and effects come with it, so that nobody has to go
# looking for sounds before making music (the list "plugins" below, with
# what each is and its licence). All of them were tried in the engine with
# no display and no sound card: they are found, load, and change the sound.
# They add about 255 MB, and Odin 2, Vitalium, ZynAddSubFX and DrumGizmo
# (December 10, 2026) about 90 MB more, and Geonkick (a drum synthesizer,
# with its own kits and kicks, sonastudio/kits.py) a few MB more. Left out
# on purpose: setBfree (the tonewheel
# organ: JUCE's LV2 host does not find its synth, and the General MIDI
# Synth has organs) and the MDA set (seven more instruments and thirty
# small effects with names that say little: too much to wade through; the
# studio check still uses it, to try an LV2 effect).
{ lib, stdenv, fetchFromGitHub, fetchFromGitLab, applyPatches, cmake, pkg-config, python3, gtk3
, gobject-introspection, wrapGAppsHook3, speechd
, alsa-lib, libjack2, freetype, fontconfig, libx11, libxext, libxinerama
, libxrandr, libxcursor, libxcomposite, libxi, libGL, ladspa-sdk, surge-xt, ffmpeg-headless
, x42-gmsynth, x42-avldrums, dexed, dragonfly-reverb, master_me, sfizz-ui
, odin2, distrho-ports, zynaddsubfx, drumgizmo, geonkick, clap, runCommand, removeReferencesTo
, pulseaudio, _7zz, aubio }:

let
  # Tracktion Engine, the "develop" branch on December 5, 2026. Its own
  # copy of JUCE is a git submodule, so JUCE is fetched on its own at the
  # commit that submodule names.
  #
  # One change (engine/tracktion-click.patch): its click can follow a
  # pattern Sona Studio gives it, for time signatures. Tracktion counts the
  # beats of a bar in the time signature's bottom note (eighths in 6/8),
  # while Sona Studio counts every place in quarter notes; so the Edit stays
  # in four-four and the engine says where each click goes and how strong
  # it is (the first beat of a bar, a beat, an eighth between them).
  tracktion = applyPatches {
    name = "tracktion-engine-sona";
    src = fetchFromGitHub {
      owner = "Tracktion";
      repo = "tracktion_engine";
      rev = "a0d03c5d7f2c6c24c7c25f6e8ead39e7cccf2d99";
      hash = "sha256-LVitmW7Np6BRLUh15PWksnCuNDMWiQzbivIBr4EH/7Q=";
    };
    patches = [ ./engine/tracktion-click.patch ];
  };
  juce = fetchFromGitHub {
    owner = "juce-framework";
    repo = "JUCE";
    rev = "7ff644f65d7daa1428c34b9738ebb5c449dc9172";
    hash = "sha256-Dngi5SvvOv44GpbVEeTOkTW9NL0TgxX51Fi1s0U1CE8=";
  };

  # VST2: JUCE hosts VST2 plugins only with the VST2 headers, which
  # Steinberg no longer gives out and whose licence is not free. FST ("Free
  # Studio Technology", IOhannes zmoelnig, GPL 3 or later) is a free header
  # written without them, as Debian and others use; it has the same names.
  # JUCE looks for <pluginterfaces/vst2.x/aeffect.h>, so FST's files are put
  # there. GPL 3 and the AGPL 3 of JUCE and the engine go together.
  fst = fetchFromGitLab {
    domain = "git.iem.at";
    owner = "zmoelnig";
    repo = "FST";
    rev = "647af068765b75867e3a28b4dd8991ab9ed47f7c";      # v0.177.0 and one fix, April 2025
    hash = "sha256-rg/bPGxw3Hs6ZwdkIwCFJGRCJ1XAxlpliqvvEsE7qcg=";
  };

  engine = stdenv.mkDerivation {
    pname = "sona-studio-engine";
    version = "0.1";
    src = ./engine;

    nativeBuildInputs = [ cmake pkg-config ];
    buildInputs = [
      alsa-lib libjack2 freetype fontconfig libx11 libxext libxinerama
      libxrandr libxcursor libxcomposite libxi libGL ladspa-sdk
    ];

    cmakeFlags = [
      "-DJUCE_DIR=${juce}"
      "-DTRACKTION_DIR=${tracktion}"
      "-DFST_DIR=${fst}"
      "-DCLAP_DIR=${clap}"
      "-DCMAKE_BUILD_TYPE=Release"
    ];

    # JUCE opens these itself while running (dlopen), so they must be
    # findable: the sound system, and X for plugins that insist on it.
    postFixup = ''
      patchelf --add-rpath ${lib.makeLibraryPath [ alsa-lib libx11 libxext libxinerama libxrandr libxcursor freetype fontconfig ]} \
        $out/bin/sona-studio-engine
    '';

    meta = {
      description = "Sona Studio's sound engine (Tracktion Engine), driven by JSON lines";
      license = lib.licenses.agpl3Plus;
      platforms = lib.platforms.linux;
      mainProgram = "sona-studio-engine";
    };
  };

  python = python3.withPackages (ps: [ ps.pygobject3 ]);

  # Three instruments are taken out of bigger packages, so that only what
  # Sona Studio plays comes with it (nothing in them is changed):
  #
  # Odin 2 (GPL 3), the synthesizer: its VST3 plugin only. The package
  # has it three more times (LV2, CLAP, a program of its own), 160 MB in
  # all. Its own sounds are made into presets below (sonastudio/odin.py).
  odin2-vst3 = runCommand "odin2-vst3-${odin2.version}" { } ''
    mkdir -p $out/lib/vst3
    cp -r ${odin2}/lib/vst3/Odin2.vst3 $out/lib/vst3/
  '';
  # Vitalium (GPL 3): the free build of the synthesizer Vital, from DISTRHO
  # Ports, which has about forty plugins (430 MB). Vital itself, with its
  # sounds, is not free software and does not come with Sona.
  vitalium = runCommand "vitalium-${distrho-ports.version}" { } ''
    mkdir -p $out/lib/vst3
    cp -r ${distrho-ports}/lib/vst3/vitalium.vst3 $out/lib/vst3/
  '';
  # ZynAddSubFX (GPL 2 or later): its LV2 instrument and its 1,150 sounds
  # (LV2 presets), without its window (which would bring a second C
  # compiler with it, about 280 MB). The plugin names the folder of the
  # package's own sound banks, which its window uses; that name is taken
  # out, so the package does not come along.
  zynaddsubfx-lv2 = runCommand "zynaddsubfx-lv2-${zynaddsubfx.version}" {
    nativeBuildInputs = [ removeReferencesTo ];
  } ''
    mkdir -p $out/lib/lv2/ZynAddSubFX.lv2
    cd ${zynaddsubfx}/lib/lv2/ZynAddSubFX.lv2
    cp ZynAddSubFX.so ZynAddSubFX.ttl presets.ttl $out/lib/lv2/ZynAddSubFX.lv2/
    # The manifest without the window's part.
    sed '/DPF_UI/,/^$/d; /ui:ui/d' manifest.ttl > $out/lib/lv2/ZynAddSubFX.lv2/manifest.ttl
    cp -r ${zynaddsubfx}/lib/lv2/ZynAddSubFX.lv2presets $out/lib/lv2/
    chmod -R u+w $out
    remove-references-to -t ${zynaddsubfx} $out/lib/lv2/ZynAddSubFX.lv2/ZynAddSubFX.so
  '';

  # Geonkick (GPL 3), the drum synthesizer: its LV2 plugin, and the presets
  # Sona Studio offers (sonastudio/kits.py), without its program and its
  # window's own files. Its description is changed in one place: it now
  # says that its first output is the main one (pg:mainOutput). Without
  # that, JUCE's LV2 host takes the output whose name sorts first,
  # "Audition", which only plays what Geonkick's own screen tries out, and
  # every track with Geonkick was silent. Only the plugin with sixteen
  # drums (a kit) comes; "Geonkick Single" (one drum) is left out. The
  # plugin names the package's own presets folder, which its window looks
  # in; that name is taken out, so the package does not come along.
  geonkick-lv2 = runCommand "geonkick-lv2-${geonkick.version}" {
    nativeBuildInputs = [ removeReferencesTo ];
  } ''
    mkdir -p $out/lib/lv2/geonkick.lv2 $out/share/geonkick/presets
    cp ${geonkick}/lib/lv2/geonkick.lv2/geonkick_lv2.so $out/lib/lv2/geonkick.lv2/
    sed 's|^\(    doap:name "Geonkick";\)$|\1\n    pg:mainOutput multi:Out1 ;|' \
      ${geonkick}/lib/lv2/geonkick.lv2/geonkick.ttl > $out/lib/lv2/geonkick.lv2/geonkick.ttl
    grep -q 'pg:mainOutput multi:Out1' $out/lib/lv2/geonkick.lv2/geonkick.ttl
    cat > $out/lib/lv2/geonkick.lv2/manifest.ttl <<'EOF'
    @prefix lv2:  <http://lv2plug.in/ns/lv2core#> .
    @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

    <http://geonkick.org/geonkick>
      a lv2:Plugin;
      lv2:binary <geonkick_lv2.so>;
      rdfs:seeAlso <geonkick.ttl>.
    EOF
    for kit in TimeKit DSoS UnfaTutorial DigitalSamba SPKickPresetsVol1 ToniLinkTechnoKicks HaraldReveryKicks; do
      cp -r ${geonkick}/share/geonkick/presets/$kit $out/share/geonkick/presets/
    done
    chmod -R u+w $out
    remove-references-to -t ${geonkick} $out/lib/lv2/geonkick.lv2/geonkick_lv2.so
  '';

  # The instruments and effects that come with Sona Studio. The engine looks
  # in lib/vst3 and lib/lv2 of each (SONA_STUDIO_PLUGIN_PATH).
  plugins = [
    surge-xt          # synthesizer, GPL 3: the sounds of Sona Studio's own loops
    x42-gmsynth       # "General MIDI Synth" (LV2, GPL 2 or later): 128 real
                      # instruments (piano, guitars, strings, brass ...) from the
                      # GeneralUser GS soundfont inside it, whose licence allows
                      # any use in music, private or commercial
    x42-avldrums      # drum kits of real recorded drums (LV2, GPL 2 or later).
                      # The recordings are Glen MacArthur's AVL Drumkits, CC BY-SA
                      # 3.0 with his word that music made with them may be shared
                      # or sold freely; share-alike is for changed sample sets
    dexed             # the DX7 FM synthesizer (VST3, GPL 3)
    dragonfly-reverb  # hall, room and plate reverbs (GPL 3 or later)
    master_me         # makes a whole song even and loud enough, by itself (GPL 3 or later)
    sfizz-ui          # sfizz, the SFZ sampler (VST3 and LV2; the library BSD 2, the
                      # plugins GPL 3): plays the sampled instruments (sonastudio/
                      # samples.py), which each person downloads on request
    odin2-vst3        # Odin 2, a synthesizer (GPL 3), with its 260 sounds as presets
    vitalium          # Vitalium, the free build of Vital (GPL 3); no sounds of its own
    zynaddsubfx-lv2   # ZynAddSubFX, a synthesizer (GPL 2 or later), with 1,150 sounds
    drumgizmo         # DrumGizmo (LGPL 3 or later): plays recorded drum kits, which
                      # each person downloads on request (sonastudio/kits.py)
    geonkick-lv2      # Geonkick (GPL 3), a drum synthesizer, with its kits and kicks
                      # (CC BY 4.0, CC BY-SA 4.0 and CC0, kits.py)
  ];
in
stdenv.mkDerivation {
  pname = "sona-studio";
  version = "0.1";
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [ ./sona-studio ./sonastudio ./sona-studio.desktop ./README.md ./guide.html
      ./sona-sound-editor ./sona-sound-editor.desktop ./sound-editor-guide.html ];
  };

  nativeBuildInputs = [ gobject-introspection wrapGAppsHook3 ];
  buildInputs = [ gtk3 python ];
  dontWrapGApps = true;

  installPhase = ''
    runHook preInstall
    install -Dm755 sona-studio $out/bin/sona-studio
    substituteInPlace $out/bin/sona-studio \
      --replace-fail "#!/usr/bin/env python3" "#!${python}/bin/python3"
    # Sona Sound Editor: a program of its own, for editing one sound file,
    # with Sona Studio's engine and shared parts (sonastudio/sounddoc.py).
    install -Dm755 sona-sound-editor $out/bin/sona-sound-editor
    substituteInPlace $out/bin/sona-sound-editor \
      --replace-fail "#!/usr/bin/env python3" "#!${python}/bin/python3"
    mkdir -p $out/share/sona-studio
    cp -r sonastudio $out/share/sona-studio/
    rm -rf $out/share/sona-studio/sonastudio/__pycache__
    # The drum kit is worked out from numbers, once, here (sonastudio/drums.py).
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$out/share/sona-studio ${python}/bin/python3 -m sonastudio.drums \
      $out/share/sona-studio/drums
    # Odin 2's own sounds, as VST3 presets the Sounds window lists (sonastudio/odin.py).
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$out/share/sona-studio ${python}/bin/python3 -m sonastudio.odin \
      "${odin2.src}/assets/Soundbanks/Factory Presets" $out/share/sona-studio/vst3-presets
    install -Dm644 sona-studio.desktop $out/share/applications/sona-studio.desktop
    install -Dm644 sona-sound-editor.desktop $out/share/applications/sona-sound-editor.desktop
    install -Dm644 sound-editor-guide.html $out/share/doc/sona-studio/sound-editor-guide.html
    install -Dm644 README.md $out/share/doc/sona-studio/README.md
    install -Dm644 guide.html $out/share/doc/sona-studio/guide.html
    ln -s ${engine}/bin/sona-studio-engine $out/bin/sona-studio-engine
    runHook postInstall
  '';

  postFixup = ''
    wrapProgram $out/bin/sona-studio "''${gappsWrapperArgs[@]}" \
      --set-default SONA_STUDIO_ENGINE ${engine}/bin/sona-studio-engine \
      --prefix SONA_STUDIO_PLUGIN_PATH : ${lib.concatStringsSep ":" plugins} \
      --set-default SONA_STUDIO_SURGE_PATCHES ${surge-xt}/share/surge-xt/patches_factory \
      --set-default SONA_STUDIO_DRUMS $out/share/sona-studio/drums \
      --set-default SONA_STUDIO_GEONKICK ${geonkick-lv2}/share/geonkick/presets \
      --prefix SONA_STUDIO_VST3_PRESETS : $out/share/sona-studio/vst3-presets \
      --suffix PATH : ${lib.makeBinPath [ speechd ffmpeg-headless pulseaudio _7zz aubio ]}
    # (ffmpeg reads, writes and changes the sound; the engine plays it.)
    wrapProgram $out/bin/sona-sound-editor "''${gappsWrapperArgs[@]}" \
      --set-default SONA_STUDIO_ENGINE ${engine}/bin/sona-studio-engine \
      --suffix PATH : ${lib.makeBinPath [ speechd ffmpeg-headless ]}
  '';

  passthru = { inherit engine tracktion juce fst clap surge-xt ffmpeg-headless plugins odin2-vst3 vitalium zynaddsubfx-lv2 geonkick-lv2 aubio; };

  meta = {
    description = "Make songs from loops by ear and with the keyboard (an early first version)";
    homepage = "https://github.com/chasecichorz/Sona/tree/main/sona-studio";
    mainProgram = "sona-studio";
    license = lib.licenses.agpl3Plus;
    platforms = lib.platforms.linux;
  };
}
