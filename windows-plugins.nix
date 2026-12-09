# Windows plugins for Sona Studio: yabridge, which lets Sona Studio (and
# any other music program) use instruments and effects made for Windows
# (VST3 and VST2). Each Windows plugin runs in Wine, beside the music
# program, and shows up as an ordinary plugin in the folder .vst3/yabridge
# or .vst/yabridge.
#
# Not installed by default and not on the install disc: with the Wine it
# needs it is about 1.9 GB (its own Wine, wine-wow64-yabridge; Sona's own
# Wine is another version, and the two never share a Wine folder). It is
# in Sona Manager's Popular Software (Making audio and video, "Windows
# plugins for Sona Studio"), or:  sona add sona-studio-windows-plugins
#
# What it brings:
#   bin/sona-studio-windows-plugins   what Sona Studio calls: see below
#   bin/yabridgectl                   yabridge's own tool
#   bin/yabridge-host.exe (and .so)   the part that runs in Wine
#   lib/libyabridge-*.so              the part that runs in the music program
# yabridge looks for its parts on the PATH and through NIX_PROFILES, which
# is where an installed program is. The Wine itself is not put in bin:
# Sona has a "wine" there already.
#
# Sona Studio (sona-studio/sonastudio/windows.py) keeps Windows plugins in
# a Wine folder of its own, ~/.local/share/sona-studio/wine, and only ever
# uses that folder with this Wine.

{ lib, symlinkJoin, writeShellScriptBin, yabridge, yabridgectl, wineWow64Packages }:

let
  wine = wineWow64Packages.yabridge;

  helper = writeShellScriptBin "sona-studio-windows-plugins" ''
    # sona-studio-windows-plugins: what Sona Studio uses for Windows plugins.
    #   info              one line of JSON: where yabridge is, and the versions
    #   ctl ARGS...       yabridgectl ARGS
    #   wine ARGS...      the Wine that goes with yabridge
    #   wineserver ARGS...   its wineserver (-w waits for it, -k ends it)
    #   wineboot ARGS...     its wineboot (makes a Wine folder ready)
    # WINEPREFIX says which Wine folder; Sona Studio always gives its own.
    cmd=''${1:-}
    [ $# -gt 0 ] && shift
    case "$cmd" in
      info)
        printf '%s\n' '{"yabridge": "${yabridge}", "yabridge_version": "${yabridge.version}", "wine_version": "${wine.version}"}'
        ;;
      ctl)
        # yabridgectl looks for yabridge through NIX_PROFILES, the last
        # one first.
        NIX_PROFILES="''${NIX_PROFILES:+$NIX_PROFILES }${yabridge}" exec ${yabridgectl}/bin/yabridgectl "$@"
        ;;
      wine|wineserver|wineboot)
        exec ${wine}/bin/"$cmd" "$@"
        ;;
      *)
        echo "sona-studio-windows-plugins: Sona Studio's helper for Windows plugins (yabridge ${yabridge.version}, Wine ${wine.version})." >&2
        echo "Use them from Sona Studio: in the Sounds or Effects window, Windows plugins." >&2
        exit 2
        ;;
    esac
  '';
in
symlinkJoin {
  name = "sona-studio-windows-plugins-${yabridge.version}";
  paths = [ helper yabridge yabridgectl ];

  meta = {
    description = "Windows instruments and effects (VST3 and VST2) in Sona Studio, through yabridge and Wine";
    homepage = "https://github.com/robbert-vdh/yabridge";
    license = lib.licenses.gpl3Plus;
    mainProgram = "sona-studio-windows-plugins";
    platforms = [ "x86_64-linux" ];
  };
}
