"""Packs of more effects: what the window and the tests share.

Sona Studio comes with a few effects. More free effect collections can be
added one pack at a time (sona-studio/effect-packs.nix): each is an
optional program, installed like any other with Sona Manager
("sona add sona-studio-effects-lsp" and so on). Here are their names, what
each holds, how big it is, whether it is installed, and how it is
installed from Sona Studio. No window here (ui_effectpacks.py).

A pack is installed when its file share/sona-studio/effect-packs/ID.json
is in one of the places the engine looks for plugins (the same places:
SONA_STUDIO_PLUGIN_PATH, ~/.nix-profile, /etc/profiles/per-user/USER and
/run/current-system/sw).

Installing: "sona add PACKAGE", run as root as Sona Manager runs it: with
"sudo -n" when no password is needed, else with pkexec, which asks for the
password in the desktop's password window. SONA_STUDIO_SONA names another
sona command, run as it is, without sudo or pkexec (the tests' stand-in).
"""

import json
import os
import shutil
import subprocess

from . import sounds

# The packs, in the order they are offered. size_mb: what installing it
# adds at most (the whole of what it needs, measured with
# "nix path-info -S"; on a Sona computer some of it is there already).
# The titles, sizes and words are also in sona-tools/popular.json (Sona
# Manager's Popular Software); the programs check makes sure they agree.
PACKS = [
    {"id": "lsp", "title": "Studio effects: LSP", "size_mb": 105,
     "about": "Linux Studio Plugins: compressors, limiters, gates, expanders, de-essers, equalizers, "
              "multiband dynamics, delays, chorus, flanger and phaser. 27 effects",
     "licence": "LGPL 3 or later"},
    {"id": "calf", "title": "Studio effects: Calf", "size_mb": 150,
     "about": "Calf Studio Gear: reverb, vintage delay, compressor, equalizers, chorus, rotary speaker, "
              "tape simulator, saturator, exciter, bass enhancer, vinyl. About 40 effects",
     "licence": "LGPL 2 or later"},
    {"id": "x42", "title": "Studio effects: x42", "size_mb": 110,
     "about": "Robin Gareus's x42 plugins: a precise equalizer, a peak limiter for the whole song, "
              "a simple compressor, autotune and stereo balance. 10 effects",
     "licence": "GPL 2 or later"},
    {"id": "airwindows", "title": "Studio effects: Airwindows", "size_mb": 45,
     "about": "Chris Johnson's Airwindows: about 180 small effects with few settings: tape, mixing desks, "
              "reverbs, saturation, compressors, filters",
     "licence": "MIT"},
    {"id": "chow", "title": "Studio effects: Chow", "size_mb": 95,
     "about": "Chow plugins: a reel-to-reel tape machine, a phaser and the Centaur overdrive. 3 effects",
     "licence": "GPL 3 (tape) and BSD (phaser, Centaur)"},
    {"id": "zam", "title": "Studio effects: ZamAudio", "size_mb": 70,
     "about": "ZamAudio: ZamVerb (a convolution reverb with real rooms built in), a maximizer, "
              "compressors, equalizers, a tube saturator, delay and gates. 18 effects",
     "licence": "GPL 2 or later"},
    {"id": "guitar", "title": "Studio effects: Guitar", "size_mb": 65,
     "about": "Guitarix and GxPlugins: guitar and bass amplifiers, cabinets, overdrive, distortion, fuzz, "
              "wah and other pedals. About 110 effects",
     "licence": "GPL 3 or later"},
]
BY_ID = {p["id"]: p for p in PACKS}
LINE = "Get more effects..."       # the line in the list of effects to add


def package(pack):
    """The name a pack is installed by: sona add sona-studio-effects-lsp."""
    return "sona-studio-effects-" + pack["id"]


def size_words(pack):
    return f"about {pack['size_mb']} MB"


def popular_words(pack):
    """Its words in Sona Manager's Popular Software (popular.json)."""
    return (f"more effects for Sona Studio: {pack['about']}; {size_words(pack)}. "
            "In Sona Studio: E, then A, then Get more effects")


# ----- installed or not -----

def prefixes(environ=None):
    """Where plugins are looked for: the engine's places
    (engine/plugins.h, searchPathFor)."""
    environ = os.environ if environ is None else environ
    out = [p for p in environ.get("SONA_STUDIO_PLUGIN_PATH", "").split(":") if p]
    home = environ.get("HOME") or os.path.expanduser("~")
    out += [os.path.join(home, ".nix-profile"), f"/etc/profiles/per-user/{environ.get('USER', '')}",
            "/run/current-system/sw"]
    return out


def marker(prefix, pack_id):
    return os.path.join(prefix, "share", "sona-studio", "effect-packs", pack_id + ".json")


def installed(environ=None):
    """{id: what its file says} for every pack that is installed."""
    found = {}
    for prefix in prefixes(environ):
        for pack in PACKS:
            path = marker(prefix, pack["id"])
            if pack["id"] in found or not os.path.isfile(path):
                continue
            try:
                with open(path) as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
            found[pack["id"]] = data if isinstance(data, dict) else {}
    return found


def rows(have):
    """The lines of the window: [(id, words)]."""
    out = []
    for i, pack in enumerate(PACKS):
        state = "installed" if pack["id"] in have else f"not installed, {size_words(pack)}"
        out.append((pack["id"], f"{pack['title']}, {state}. {pack['about']}. {i + 1} of {len(PACKS)}"))
    return out


# ----- installing -----

def sona_command(environ=None):
    """The sona command, as a full path (pkexec wants one), or None."""
    environ = os.environ if environ is None else environ
    named = environ.get("SONA_STUDIO_SONA")
    if named:
        return named if os.access(named, os.X_OK) else None
    found = shutil.which("sona", path=environ.get("PATH"))
    return os.path.realpath(found) if found else None


def no_password(environ=None):
    """Whether sudo works here without a password (as Sona Manager asks)."""
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=10,
                              env=environ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install_command(pack, what="add", environ=None, sudo_ok=None, name=None):
    """The command that installs (or with what="remove", removes) a pack,
    as Sona Manager runs it: [] when there is no sona command. name: the
    package, when it is not an effect pack's (instrumentpacks.py)."""
    environ = os.environ if environ is None else environ
    sona = sona_command(environ)
    if not sona:
        return []
    names = name if isinstance(name, list) else [name or package(pack)]     # (several: Install all packs)
    args = ["--percent-lines", what, *names]
    if environ.get("SONA_STUDIO_SONA"):
        return [sona, *args]
    if sudo_ok is None:
        sudo_ok = no_password(environ)
    if sudo_ok:
        return ["sudo", "-n", sona, *args]
    # The password window; Sona Manager says "Password accepted" after it.
    return ["pkexec", sona, "--password-accepted", *args]


def progress_words(line):
    """What a line of sona's output is worth saying, or None: its
    "Progress:" lines, without the word. "Percent:" lines are shown, not
    said (the window does that)."""
    line = line.strip()
    if line.startswith("Progress:"):
        return line.split(":", 1)[1].strip() or None
    return None


def percent(line):
    line = line.strip()
    if line.startswith("Percent:"):
        try:
            return max(0, min(100, int(line.split(":", 1)[1])))
        except ValueError:
            return None
    return None


# ----- what came with it -----

def effect_keys(plugins):
    return {p["key"] for p in sounds.effects_to_offer(plugins)}


def new_effects(before_keys, plugins):
    """The effects offered now that were not before, in the order they are
    offered."""
    return [p for p in sounds.effects_to_offer(plugins) if p["key"] not in before_keys]


def found_words(pack, new):
    """What is said when the engine has looked again after installing."""
    if not new:
        return (f"{pack['title']} is installed, but Sona Studio found no new effects in it. "
                "Press F5 in the Effects window to look again; if they are still not there, restart "
                "Sona Studio.")
    names = [(sounds.plain_effect(p) or (p["name"],))[0] for p in new]
    some = ", ".join(names[:6]) + (", and more" if len(names) > 6 else "")
    return (f"{pack['title']} {'are' if pack.get('many') else 'is'} installed. {len(new)} new effect{'s' if len(new) != 1 else ''} "
            f"in the list of effects to add: {some}.")
