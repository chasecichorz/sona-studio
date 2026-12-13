"""Song packages: a song and every sound it uses in one file, to send to
someone else ("Send a song", Control+Shift+K), and opening one (Control+O).
No window here, so the tests can try it all; ui_sharing.py is the window's
side.

A package is a ZIP file with its own ending, NAME.sona-song-package:

    package.json        what it is: {"format": "sona-song-package",
                        "version", "name", "made", "song", "files":
                        [{"path", "bytes", "sha256", "what"}], "needs"}
    song.sona-song      the song, as Sona Studio saves it (the settings of
                        every plugin are in it already: "state")
    files/recordings/   the sound files of the song kept in Recordings:
                        recordings from the microphone and their takes,
                        sound files brought in, the sound of a video,
                        frozen tracks; by the same names as there
    files/library/      the recorded loops of the loop library it uses
    files/mine/         the loops of My loops it uses
    files/sounds/       Surge XT sounds and VST3 presets of the person's own

What cannot travel is said when the package is made, and kept in
"needs": a plugin that is neither Sona Studio's own nor one of the packs
Sona can get (it may be paid: the other person needs their own copy), a
Windows plugin (it needs the optional program and the plugin installed on
the other computer), a sound file that is not on this computer. The
sampled instruments, the packs of more instruments and effects and the
sound sets of Real instruments are free downloads: they are named, and the
other person gets them with Sona Studio.

Opening a package. Nothing in it is ever run. Every name in it is checked
before anything is written: no name may leave its folder (no "..", no
absolute names, no links), only the files package.json lists are taken,
each must have the size and checksum it says, and the whole may not be
more than MOST_BYTES. The files go in Recordings, in a folder of their own
named for the song (a new name when that is taken), and the song in Music,
Sona Studio, where it opens like any song. A recorded loop of the library
or of My loops plays from the copy in the package's folder only when this
computer does not have it ("packed" in the loop: recordings.resolver).
"""

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
import zipfile

FORMAT = "sona-song-package"
VERSION = 1
EXTENSION = ".sona-song-package"
SONG_NAME = "song.sona-song"
MOST_FILES = 5000
MOST_BYTES = 16 * 1000 ** 3     # 16 GB unpacked, at most
MOST_RATIO = 1000               # a file may not grow more than this when unpacked (a "ZIP bomb")
STORED = (".flac", ".ogg", ".oga", ".mp3", ".opus", ".m4a", ".fxp")    # already small: not compressed again

# The plugins that come with Sona Studio itself (package.nix), by a piece
# of their key or name: every Sona computer has them.
COMES_WITH = ("surge xt", "gareus.org/oss/lv2/gmsynth", "gareus.org/oss/lv2/avldrums", "dexed", "dragonfly",
              "master_me", "sfizz", "odin2", "odin 2", "vitalium", "zynaddsubfx", "drumgizmo.org", "geonkick")

# The packs Sona can get, by a piece of a plugin's key or name: (kind, pack id).
PACK_HINTS = [
    ("lsp-plug.in", "effects", "lsp"), ("lsp ", "effects", "lsp"), ("calf", "effects", "calf"),
    ("gareus.org/oss/lv2/", "effects", "x42"), ("x42", "effects", "x42"), ("airwindows", "effects", "airwindows"),
    ("chow", "effects", "chow"), ("zamaudio", "effects", "zam"), ("zam", "effects", "zam"),
    ("guitarix", "effects", "guitar"), ("gxplugins", "effects", "guitar"),
    ("obxd", "instruments", "obxd-tal"), ("ob-xd", "instruments", "obxd-tal"), ("noizemak3r", "instruments", "obxd-tal"),
    ("noize mak3r", "instruments", "obxd-tal"), ("tal-noisemaker", "instruments", "obxd-tal"),
    ("wolpertinger", "instruments", "obxd-tal"), ("string machine", "instruments", "string-machine"),
    ("string-machine", "instruments", "string-machine"), ("tytel.org/helm", "instruments", "helm"),
    ("helm", "instruments", "helm"), ("jc303", "instruments", "jc303"), ("synthv1", "instruments", "synthv1"),
]

# Fields of an instrument that name a sound file of the person's own (the
# sampler's sounds, when there are such): packed in files/sounds and put
# back with the full path where they were unpacked.
OWN_FILE_FIELDS = ()


class PackageError(Exception):
    """A package that is not one, or is damaged: the words say why."""


# ----- what a song uses -----

def plugins_of(song_data):
    """Every plugin a song (as saved: Song.to_json()) uses, once each:
    [{"key", "name", "role" ("instrument" or "effect"), "where" (track
    names, or "the whole song")}]."""
    found = {}

    def note(key, name, role, where):
        if not key:
            return
        entry = found.setdefault(key, {"key": key, "name": name or key, "role": role, "where": []})
        if where not in entry["where"]:
            entry["where"].append(where)

    for t in song_data.get("tracks") or []:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "a track")
        inst = t.get("instrument") if isinstance(t.get("instrument"), dict) else {}
        if inst.get("kind") == "surge":
            note("Surge XT", "Surge XT", "instrument", name)
        elif inst.get("kind") == "plugin":
            note(str(inst.get("plugin") or ""), str(inst.get("plugin_name") or inst.get("name") or ""),
                 "instrument", name)
        for e in t.get("effects") or []:
            if isinstance(e, dict) and e.get("kind") == "plugin":
                note(str(e.get("plugin") or ""), str(e.get("name") or ""), "effect", name)
    for e in song_data.get("effects") or []:
        if isinstance(e, dict) and e.get("kind") == "plugin":
            note(str(e.get("plugin") or ""), str(e.get("name") or ""), "effect", "the whole song")
    return list(found.values())


def classify(plugin):
    """Where a plugin comes from: ("comes", None) with Sona Studio itself;
    ("pack", (kind, id)) in a pack Sona can get; ("gm-set", set) a sound
    set of Real instruments; ("windows", None) a Windows plugin; ("own",
    None) any other (the person's own, maybe paid)."""
    from . import instrumentpacks
    key = str(plugin.get("key") or "")
    hay = (key + " " + str(plugin.get("name") or "")).lower()
    if key in instrumentpacks.GM_BY_KEY:
        gm = instrumentpacks.GM_BY_KEY[key]
        return ("gm-set", gm) if gm.get("pack") else ("comes", None)
    if " Windows:" in key:
        return "windows", None
    for piece in COMES_WITH:
        if piece in hay:
            return "comes", None
    for piece, kind, pack in PACK_HINTS:
        if piece in hay:
            return "pack", (kind, pack)
    return "own", None


def pack_title(kind, pack_id):
    from . import effectpacks, instrumentpacks
    packs = instrumentpacks.BY_ID if kind == "instruments" else effectpacks.BY_ID
    return packs.get(pack_id, {}).get("title", pack_id)


def sampled_collections(song_data):
    """The collections of sampled instruments a song's tracks use (free
    downloads): [(collection id, its name, [instrument names])]."""
    from . import samples
    out = {}
    for t in song_data.get("tracks") or []:
        inst = t.get("instrument") if isinstance(t, dict) else None
        if not samples.is_sampled(inst):
            continue
        cid = None
        for c in samples.collections():
            if any(p.get("id") == inst.get("pack") for p in c.get("packs", [])):
                cid = c["id"]
                break
        if cid is None:
            rel = str(inst.get("sfz") or inst.get("drumgizmo") or "")
            cid = rel.split("/", 1)[0] if "/" in rel else None
        if cid is None:
            continue
        coll = samples.collection(cid)
        entry = out.setdefault(cid, (cid, coll["name"] if coll else cid, []))
        entry[2].append(str(inst.get("name") or "a sampled instrument"))
    return list(out.values())


def needs(song_data):
    """What the song needs besides its own files, for whoever opens it:
    [{"kind": "pack" | "gm-set" | "samples" | "windows" | "own", "name",
    "pack" (kind and id, or the set's or collection's id), "words"}]. The
    plugins that come with Sona Studio are left out."""
    out = []
    for p in plugins_of(song_data):
        kind, what = classify(p)
        where = ", ".join(p["where"][:3])
        if kind == "pack":
            out.append({"kind": "pack", "name": p["name"], "key": p["key"], "pack": list(what),
                        "words": f"{p['name']} ({where}), from {pack_title(*what)}"})
        elif kind == "gm-set":
            out.append({"kind": "gm-set", "name": what["name"], "key": p["key"], "pack": what["pack"],
                        "words": f"the sound set {what['name']} ({where})"})
        elif kind == "windows":
            out.append({"kind": "windows", "name": p["name"], "key": p["key"],
                        "words": f"{p['name']}, a Windows plugin ({where})"})
        elif kind == "own":
            out.append({"kind": "own", "name": p["name"], "key": p["key"],
                        "words": f"{p['name']} ({where})"})
    for cid, name, insts in sampled_collections(song_data):
        out.append({"kind": "samples", "name": name, "pack": cid,
                    "words": f"the sampled instruments {name} ({', '.join(insts[:3])})"})
    return out


# ----- the files -----

def _safe_rel(rel):
    """A name inside a folder: not absolute, no "..", no backslashes."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or "\0" in rel:
        return False
    parts = rel.split("/")
    return all(p not in ("", ".", "..") for p in parts)


def _in_store(path):
    """A file of the system (Nix's store, the system's profile): every
    Sona computer has it, so it is not packed."""
    real = os.path.realpath(path)
    return real.startswith("/nix/store/") or real.startswith("/run/current-system/")


def _audio_loops(song_data):
    """Every recorded sound of the song as saved: (loop, where) for each
    loop of recorded sound on a track, and its takes."""
    for t in song_data.get("tracks") or []:
        if not isinstance(t, dict):
            continue
        for item in t.get("items") or []:
            loop = item.get("loop") if isinstance(item, dict) else None
            if isinstance(loop, dict) and loop.get("kind") == "audio":
                yield t, loop


def collect(song_data, resolve, recordings_dir):
    """What goes into a package for a song (as saved, Song.to_json()):
    {"files": [{"src", "arc", "what", "name"}], "missing": [names of sounds
    that are not on this computer], "bytes"}. resolve(loop) is the window's:
    the full path of a recorded loop's sound, or None."""
    files, missing, seen = [], [], set()

    def add(src, arc, what, name):
        if arc in seen:
            return
        seen.add(arc)
        if src is None or not os.path.isfile(src):
            if name not in missing:
                missing.append(name)
            return
        files.append({"src": src, "arc": arc, "what": what, "name": name})

    def recording(rel, name):
        if not _safe_rel(rel):
            return
        path = os.path.join(recordings_dir, rel)
        add(path if os.path.isfile(path) else None, "files/recordings/" + rel, "recording", name)

    for t, loop in _audio_loops(song_data):
        name = str(loop.get("name") or "a sound")
        source = loop.get("source")
        rel = str(loop.get("file") or "")
        if source == "recording":
            recording(rel, name)
        elif source in ("library", "mine") and _safe_rel(rel):
            path = resolve(loop) if resolve else None
            if path is None and loop.get("packed") and _safe_rel(loop["packed"]):
                path = os.path.join(recordings_dir, loop["packed"])      # a package's copy, passed on
            add(path, f"files/{source}/{rel}", source, name)
        for take in loop.get("takes") or []:
            if isinstance(take, dict) and isinstance(take.get("file"), str) and take["file"] != rel:
                recording(take["file"], f"{name}, {take.get('name') or 'a take'}")
    for t in song_data.get("tracks") or []:
        if not isinstance(t, dict):
            continue
        frozen = t.get("frozen")
        if isinstance(frozen, dict) and isinstance(frozen.get("file"), str):
            recording(frozen["file"], f"{t.get('name', 'a track')}, frozen")
        inst = t.get("instrument") if isinstance(t.get("instrument"), dict) else {}
        own = []
        if inst.get("kind") == "surge" and os.path.isabs(str(inst.get("patch") or "")):
            own.append(("patch", str(inst["patch"]) + ".fxp"))
        if isinstance(inst.get("preset"), str) and os.path.isabs(inst["preset"]):
            own.append(("preset", inst["preset"]))
        for field in OWN_FILE_FIELDS:
            if isinstance(inst.get(field), str) and os.path.isabs(inst[field]):
                own.append((field, inst[field]))
        for field, path in own:
            if os.path.isfile(path) and _in_store(path):
                continue                    # comes with a program: every Sona computer has it
            add(path if os.path.isfile(path) else None, f"files/sounds/{t.get('name', 'track')}/"
                + os.path.basename(path), "sound", f"{inst.get('name', 'a sound')} ({t.get('name', 'a track')})")
    total = sum(os.path.getsize(f["src"]) for f in files)
    return {"files": files, "missing": missing, "bytes": total}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write(path, song_data, collected, cancel=None):
    """Writes the package. Returns its size in bytes. The file appears
    whole or not at all."""
    manifest = {"format": FORMAT, "version": VERSION, "name": song_data.get("name", "Song"),
                "made": time.strftime("%Y-%m-%d %H:%M"), "made_by": "Sona Studio", "song": SONG_NAME,
                "files": [], "needs": needs(song_data), "missing": list(collected["missing"])}
    tmp = path + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for f in collected["files"]:
                if cancel is not None and cancel():
                    raise PackageError("Stopped.")
                how = zipfile.ZIP_STORED if f["src"].lower().endswith(STORED) else zipfile.ZIP_DEFLATED
                z.write(f["src"], f["arc"], compress_type=how)
                manifest["files"].append({"path": f["arc"], "bytes": os.path.getsize(f["src"]),
                                          "sha256": _sha256(f["src"]), "what": f["what"]})
            z.writestr(SONG_NAME, json.dumps(song_data, indent=1) + "\n")
            z.writestr("package.json", json.dumps(manifest, indent=1) + "\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return os.path.getsize(path)


def size_words(n):
    """'12 MB', '800 KB', '1.4 GB'."""
    if n >= 1e9:
        return f"{n / 1e9:.1f} GB"
    if n >= 1e6:
        return f"{n / 1e6:.0f} MB" if n >= 1e7 else f"{n / 1e6:.1f} MB"
    return f"{max(1, round(n / 1e3))} KB"


def _count(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def contents_words(collected):
    """'2 recordings, 5 loops of the loop library and 1 sound of your own'."""
    kinds = {}
    for f in collected["files"]:
        kinds[f["what"]] = kinds.get(f["what"], 0) + 1
    parts = []
    names = [("recording", "sound file of the song's own", "sound files of the song's own"),
             ("library", "loop of the loop library", "loops of the loop library"),
             ("mine", "loop of My loops", "loops of My loops"),
             ("sound", "sound of your own", "sounds of your own")]
    for what, one, many in names:
        if kinds.get(what):
            parts.append(_count(kinds[what], one, many))
    if not parts:
        return "no sound files: everything it uses is written in the song or comes with Sona Studio"
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def send_words(file_name, size, collected, song_data):
    """What is said once a package is made."""
    words = [f"Packed the song in {file_name}, {size_words(size)}: the song and {contents_words(collected)}. "
             "It is in Music, Sona Studio: send that one file. Sona Studio opens it with Control+O."]
    if collected["missing"]:
        words.append("Not on this computer, so not in the package: " + ", ".join(collected["missing"][:6])
                     + (", and more" if len(collected["missing"]) > 6 else "") + ".")
    n = needs(song_data)
    cannot = [x["words"] for x in n if x["kind"] in ("windows", "own")]
    can_get = [x["words"] for x in n if x["kind"] in ("pack", "gm-set", "samples")]
    if cannot:
        words.append("Cannot travel in a package: " + "; ".join(cannot) + ". The other person needs "
                     + ("their own copy of it" if len(cannot) == 1 else "their own copies")
                     + "; a paid plugin they must buy, and a Windows plugin needs Windows plugins for Sona Studio "
                     "and the plugin installed there. Until then those tracks play their own sound.")
    if can_get:
        words.append("Free for the other person to get with Sona Studio, which offers it when the song is "
                     "opened: " + "; ".join(can_get) + ".")
    return " ".join(words)


# ----- opening a package -----

def _check_zip(z):
    """The members of a package that may be read: every name checked."""
    infos = z.infolist()
    if len(infos) > MOST_FILES + 2:
        raise PackageError(f"It holds more than {MOST_FILES} files, which a song package never does.")
    total = 0
    for info in infos:
        name = info.filename
        if info.is_dir():
            continue
        if not _safe_rel(name):
            raise PackageError("It names a file outside its own folder, so it was not opened.")
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise PackageError("It holds a link to somewhere else, so it was not opened.")
        if info.flag_bits & 0x1:
            raise PackageError("Part of it is locked with a password.")
        total += info.file_size
        if info.file_size > MOST_RATIO * max(info.compress_size, 1) and info.file_size > 10 ** 6:
            raise PackageError("A file in it would grow far too big when unpacked, so it was not opened.")
    if total > MOST_BYTES:
        raise PackageError(f"Unpacked it would take more than {size_words(MOST_BYTES)}.")
    return {i.filename: i for i in infos if not i.is_dir()}


def read(path):
    """(manifest, the song as saved) of a package; PackageError with plain
    words when it is not one, or is damaged."""
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        raise PackageError("It is not a song package: it is damaged or another kind of file.") from e
    with z:
        members = _check_zip(z)
        if "package.json" not in members or SONG_NAME not in members:
            raise PackageError("It is not a Sona Studio song package.")
        try:
            manifest = json.loads(z.read("package.json").decode("utf-8"))
            song_data = json.loads(z.read(SONG_NAME).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile) as e:
            raise PackageError("It is damaged: its song could not be read.") from e
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise PackageError("It is not a Sona Studio song package.")
    from .song import FORMAT as SONG_FORMAT
    if not isinstance(song_data, dict) or song_data.get("format") != SONG_FORMAT:
        raise PackageError("Its song is not a Sona Studio song.")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise PackageError("It is damaged: it does not say what it holds.")
    for f in files:
        if (not isinstance(f, dict) or not _safe_rel(f.get("path")) or not str(f["path"]).startswith("files/")
                or f["path"] not in members or not isinstance(f.get("sha256"), str)
                or members[f["path"]].file_size != f.get("bytes")):
            raise PackageError("It is damaged: a file in it is not as it says.")
    return manifest, song_data


def clean_name(name):
    name = re.sub(r"[/\\\0\n\r\t]", "-", str(name or "")).strip().lstrip(".")
    return name[:120] or "Song"


def free_name(name, studio_dir, recordings_dir):
    """A name for the song that no song in Music, Sona Studio and no folder
    in Recordings has yet: 'Name', 'Name 2'..."""
    from .song import EXTENSION as SONG_EXTENSION
    base = clean_name(name)
    candidate, n = base, 2
    while (os.path.exists(os.path.join(studio_dir, candidate + SONG_EXTENSION))
           or os.path.exists(os.path.join(recordings_dir, candidate))):
        candidate = f"{base} {n}"
        n += 1
    return candidate


def _place(song_data, folder, recordings_dir):
    """The song's names of files, pointed at where the package was
    unpacked: Recordings, folder."""
    def moved(rel):
        return f"{folder}/{rel}"

    for _t, loop in _audio_loops(song_data):
        source, rel = loop.get("source"), str(loop.get("file") or "")
        if source == "recording" and _safe_rel(rel):
            loop["file"] = moved(rel)
            if isinstance(loop.get("id"), str) and loop["id"].startswith("rec:"):
                loop["id"] = "rec:" + loop["file"]
        elif source in ("library", "mine") and _safe_rel(rel):
            loop["packed"] = moved(f"{source}/{rel}")
        else:
            loop.pop("packed", None)
        for take in loop.get("takes") or []:
            if isinstance(take, dict) and _safe_rel(take.get("file")):
                take["file"] = moved(take["file"])
    for t in song_data.get("tracks") or []:
        if not isinstance(t, dict):
            continue
        frozen = t.get("frozen")
        if isinstance(frozen, dict) and _safe_rel(frozen.get("file")):
            frozen["file"] = moved(frozen["file"])
        inst = t.get("instrument") if isinstance(t.get("instrument"), dict) else None
        if not inst:
            continue
        here = os.path.join(recordings_dir, folder, "sounds", str(t.get("name", "track")).replace("/", "-"))
        fields = [("patch", ".fxp")] if inst.get("kind") == "surge" else []
        fields += [("preset", "")] + [(f, "") for f in OWN_FILE_FIELDS]
        for field, ending in fields:
            value = inst.get(field)
            if not isinstance(value, str) or not os.path.isabs(value):
                continue
            if os.path.isfile(value + ending) and _in_store(value + ending):
                continue
            put = os.path.join(here, os.path.basename(value + ending))
            if os.path.isfile(put):
                inst[field] = put[:len(put) - len(ending)] if ending else put
            else:
                inst.pop(field, None)        # someone else's file: never read from elsewhere
                if field == "patch":
                    inst["patch"] = "patches_factory/Keys/Electric Piano 1"
                    inst.pop("state", None)
    return song_data


def unpack(path, studio_dir, recordings_dir, cancel=None):
    """Unpacks a package: its files into Recordings, a folder named for the
    song; the song into Music, Sona Studio. Returns (the song file's path,
    the manifest). PackageError when it is not one or is damaged; nothing
    is left behind then."""
    manifest, song_data = read(path)
    name = free_name(manifest.get("name") or song_data.get("name"), studio_dir, recordings_dir)
    os.makedirs(recordings_dir, exist_ok=True)
    os.makedirs(studio_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".unpacking-", dir=recordings_dir)
    try:
        with zipfile.ZipFile(path) as z:
            _check_zip(z)
            for f in manifest["files"]:
                if cancel is not None and cancel():
                    raise PackageError("Stopped.")
                rel = f["path"][len("files/"):]
                if rel.startswith("recordings/"):
                    rel = rel[len("recordings/"):]
                elif rel.startswith("sounds/"):
                    rel = "sounds/" + rel[len("sounds/"):]
                dest = os.path.join(work, rel)
                if not os.path.realpath(dest).startswith(os.path.realpath(work) + os.sep):
                    raise PackageError("It names a file outside its own folder, so it was not opened.")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                h, size = hashlib.sha256(), 0
                with z.open(f["path"]) as src, open(dest, "wb") as out:
                    for block in iter(lambda: src.read(1 << 20), b""):
                        size += len(block)
                        if size > f["bytes"]:
                            raise PackageError("It is damaged: a file in it is bigger than it says.")
                        h.update(block)
                        out.write(block)
                if size != f["bytes"] or h.hexdigest() != f["sha256"]:
                    raise PackageError("It is damaged: a file in it is not as it was packed.")
        folder = os.path.join(recordings_dir, name)
        os.rename(work, folder)
        work = None
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        raise PackageError(f"It could not be unpacked: {getattr(e, 'strerror', None) or e}.") from e
    finally:
        if work and os.path.isdir(work):
            shutil.rmtree(work, ignore_errors=True)
    song_data = _place(song_data, name, recordings_dir)
    song_data["name"] = name
    from .song import EXTENSION as SONG_EXTENSION
    song_path = os.path.join(studio_dir, name + SONG_EXTENSION)
    with open(song_path + ".part", "w", encoding="utf-8") as f:
        json.dump(song_data, f, indent=1)
        f.write("\n")
    os.replace(song_path + ".part", song_path)
    return song_path, manifest


def missing_here(song_data, plugin_keys, plugins_known=True):
    """What the song needs that this computer does not have:
    plugin_keys are the keys of the plugins the engine found here. Returns
    needs() without what is here."""
    from . import instrumentpacks, samples
    out = []
    for need in needs(song_data):
        if need["kind"] == "samples":
            if not samples.has(need["pack"]):
                out.append(need)
        elif need["kind"] == "gm-set":
            gm = instrumentpacks.GM_BY_KEY.get(need["key"])
            if gm and not instrumentpacks.set_here(gm):
                out.append(need)
        elif plugins_known and need.get("key") not in plugin_keys:
            out.append(need)
    return out


def open_words(name, manifest, missing):
    """What is said when a package was opened."""
    words = [f"Unpacked the song package as {name}: the song is in Music, Sona Studio, its sounds in "
             f"Recordings, {name}."]
    gone = manifest.get("missing") or []
    if gone:
        words.append("The person who sent it did not have every sound: "
                     + ", ".join(str(g) for g in gone[:5]) + (", and more" if len(gone) > 5 else "")
                     + ". Those parts are silent.")
    if missing:
        words.append("Not on this computer: " + "; ".join(m["words"] for m in missing[:8])
                     + (", and more" if len(missing) > 8 else "") + ". Those tracks play their own sound until "
                     "it is here.")
    return " ".join(words)
