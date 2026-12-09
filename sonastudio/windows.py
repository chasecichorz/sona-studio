"""Windows plugins, through yabridge: what the window and the tests share.

yabridge runs an instrument or effect made for Windows (VST3 or VST2) in Wine,
beside the sound engine, and makes it look like an ordinary plugin. It
comes with the optional program "Windows plugins for Sona Studio"
(sona-studio/windows-plugins.nix), which brings one command,
sona-studio-windows-plugins:

    info              where yabridge is, and the versions (JSON)
    ctl ARGS...       yabridgectl
    wine, wineserver, wineboot ARGS...   the Wine that goes with yabridge

Everything here goes through that command (found on the PATH, or named by
SONA_STUDIO_WINDOWS_PLUGINS), so the tests give a stand-in.

Where things are:

    ~/.local/share/sona-studio/wine          Sona Studio's own Wine folder,
                                             only ever used with that Wine
    .../drive_c/Program Files/Common Files/VST3
                                             where Windows VST3 plugins go
                                             (the usual place: installers
                                             put them there too)
    .../drive_c/Program Files/VstPlugins     where Windows VST2 plugins (.dll)
                                             go; Wine is told so (the
                                             registry's VSTPluginsPath), and
                                             a few other usual VST2 folders
                                             are looked in too (VST2_FOLDERS)
    ~/.vst3/yabridge, ~/.vst/yabridge        what yabridgectl makes of them:
                                             the plugins the engine finds

Adding a plugin: from a folder or a .zip that holds a .vst3 or a VST2
.dll (it is copied into the VST3 or the VST2 folder), or with its
installer (.exe or .msi, run in the Wine folder: quietly when the
installer is of a kind that can be). Then "yabridgectl add" for the
folders, "yabridgectl sync", and the engine looks for new plugins. No
window here.
"""

import json
import os
import shutil
import subprocess
import zipfile

PROGRAM = "sona-studio-windows-plugins"
TITLE = "Windows plugins for Sona Studio"
SIZE = "about 1.9 GB"

NOT_INSTALLED = (
    "Windows plugins are instruments and effects made for Windows, in the VST3 or the VST2 format. Sona Studio can use "
    "many of them with an extra program, Windows plugins for Sona Studio: yabridge, and the Wine it needs. "
    f"It is not installed on this computer. It takes {SIZE}. To install it, open Sona Manager, go to "
    "Popular Software, and choose Windows plugins for Sona Studio, under Making audio and video. Then come "
    "back here. Not every Windows plugin works this way, and plugins with strong copy protection often do not.")

INSTALLER_WINDOW = ("The installer of {name} opens a window of its own now. It is a Windows window; the screen "
                    "reader reads it. Choose the 64-bit VST3 version if it asks (VST2 works too), and leave the folder as it suggests. "
                    "Sona Studio goes on when the installer has closed.")


# ----- the optional program -----

def helper(environ=None):
    """The command of the optional program, or None when it is not
    installed."""
    environ = os.environ if environ is None else environ
    named = environ.get("SONA_STUDIO_WINDOWS_PLUGINS")
    if named:
        return named if os.access(named, os.X_OK) else None
    return shutil.which(PROGRAM, path=environ.get("PATH"))


def info(program):
    """What the optional program says about itself: {"yabridge" (its
    folder), "yabridge_version", "wine_version"}; {} if it says nothing."""
    try:
        out = subprocess.run([program, "info"], capture_output=True, text=True, timeout=20).stdout
        data = json.loads(out.strip().splitlines()[-1])
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}


def data_home(environ=None):
    environ = os.environ if environ is None else environ
    return environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")


def prefix(environ=None):
    """Sona Studio's own Wine folder."""
    return os.path.join(data_home(environ), "sona-studio", "wine")


def vst3_folder(wine_prefix=None):
    return os.path.join(wine_prefix or prefix(), "drive_c", "Program Files", "Common Files", "VST3")


# Where Windows VST2 plugins are put: there is no one place. The first is
# Sona Studio's own (plugins it copies go there, and Wine's registry names
# it to installers that ask); the others are where installers often put
# them on their own.
VST2_FOLDERS = (
    ("Program Files", "VstPlugins"),
    ("Program Files", "Steinberg", "VstPlugins"),
    ("Program Files", "Common Files", "VST2"),
    ("Program Files", "Common Files", "Steinberg", "VST2"),
)
VST2_WINDOWS_PATH = r"C:\Program Files\VstPlugins"


def vst2_folder(wine_prefix=None):
    """Sona Studio's own folder for Windows VST2 plugins."""
    return os.path.join(wine_prefix or prefix(), "drive_c", *VST2_FOLDERS[0])


def vst2_folders(wine_prefix=None):
    """The VST2 folders that are there (Sona Studio's own always)."""
    drive = os.path.join(wine_prefix or prefix(), "drive_c")
    out = [os.path.join(drive, *VST2_FOLDERS[0])]
    out += [os.path.join(drive, *f) for f in VST2_FOLDERS[1:] if os.path.isdir(os.path.join(drive, *f))]
    return out


def state_file(environ=None):
    return os.path.join(data_home(environ), "sona-studio", "windows-plugins.json")


def engine_env(environ=None, program=None):
    """The environment the sound engine needs to load Windows plugins:
    yabridge's part in the engine looks for its other parts on the PATH
    and through NIX_PROFILES. The same environment when the optional
    program is not installed."""
    environ = dict(os.environ if environ is None else environ)
    program = program or helper(environ)
    if not program:
        return environ
    home = info(program).get("yabridge")
    if not home or not os.path.isdir(home):
        return environ
    paths = [p for p in environ.get("PATH", "").split(":") if p]
    if os.path.join(home, "bin") not in paths:
        environ["PATH"] = ":".join(paths + [os.path.join(home, "bin")])
    profiles = environ.get("NIX_PROFILES", "").split()
    if home not in profiles:
        environ["NIX_PROFILES"] = " ".join(profiles + [home])
    # Wine says a great deal on standard error; none of it is for anyone.
    environ.setdefault("WINEDEBUG", "-all")
    # yabridge sends a desktop notification, which Sona says aloud, each
    # time a plugin loads on a computer that lets programs lock less than
    # 256 MB of memory (every Sona computer: the limit is 8 MB): "Low
    # memory locking limit detected ...". It is advice for people who set
    # up real-time sound by hand, said again at every plugin. The engine
    # needs no session bus itself, so it is given none, and yabridge then
    # only writes its advice to the engine's log.
    environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nonexistent/sona-studio-engine-has-no-session-bus"
    return environ


# ----- what is there -----

def is_windows_vst3(path):
    """Whether a .vst3 (a folder, or a single file) is a Windows plugin:
    a bundle with a Windows part, or a Windows program file."""
    if os.path.isdir(path):
        contents = os.path.join(path, "Contents")
        return any(os.path.isdir(os.path.join(contents, arch)) for arch in ("x86_64-win", "x86-win", "arm64-win"))
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def is_32_bit_only(path):
    """Whether a Windows .vst3 has only a 32-bit part. The yabridge that
    Sona brings bridges 64-bit plugins only."""
    if os.path.isdir(path):
        contents = os.path.join(path, "Contents")
        return os.path.isdir(os.path.join(contents, "x86-win")) and not os.path.isdir(os.path.join(contents, "x86_64-win"))
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    # A Windows program file says which kind of processor it is for.
    if len(head) < 0x40 or head[:2] != b"MZ":
        return False
    at = int.from_bytes(head[0x3c:0x40], "little")
    if at + 6 > len(head) or head[at:at + 4] != b"PE\0\0":
        return False
    return int.from_bytes(head[at + 4:at + 6], "little") == 0x14c


def _pe_exports(head):
    """The names a Windows program file (its first bytes) exports, or None
    if it is not one, or they are not in those bytes."""
    if len(head) < 0x40 or head[:2] != b"MZ":
        return None
    at = int.from_bytes(head[0x3c:0x40], "little")
    if at + 24 > len(head) or head[at:at + 4] != b"PE\0\0":
        return None
    sections = int.from_bytes(head[at + 6:at + 8], "little")
    optional = int.from_bytes(head[at + 20:at + 22], "little")
    opt = at + 24
    magic = int.from_bytes(head[opt:opt + 2], "little")
    dirs = opt + (112 if magic == 0x20b else 96)
    if dirs + 8 > len(head):
        return None
    rva = int.from_bytes(head[dirs:dirs + 4], "little")
    if not rva:
        return []
    table = opt + optional

    def offset(r):
        for i in range(sections):
            sec = table + 40 * i
            if sec + 40 > len(head):
                return None
            vaddr = int.from_bytes(head[sec + 12:sec + 16], "little")
            vsize = max(int.from_bytes(head[sec + 8:sec + 12], "little"), int.from_bytes(head[sec + 16:sec + 20], "little"))
            raw = int.from_bytes(head[sec + 20:sec + 24], "little")
            if vaddr <= r < vaddr + vsize:
                return raw + r - vaddr
        return None

    exp = offset(rva)
    if exp is None or exp + 40 > len(head):
        return None
    count = int.from_bytes(head[exp + 24:exp + 28], "little")
    names_at = offset(int.from_bytes(head[exp + 32:exp + 36], "little"))
    if names_at is None:
        return None
    out = []
    for i in range(min(count, 4096)):
        if names_at + 4 * i + 4 > len(head):
            return None
        name_at = offset(int.from_bytes(head[names_at + 4 * i:names_at + 4 * i + 4], "little"))
        if name_at is None or name_at >= len(head):
            return None
        end = head.find(b"\0", name_at, name_at + 256)
        out.append(head[name_at:end if end >= 0 else name_at + 256].decode("latin-1"))
    return out


def is_windows_vst2(path):
    """Whether a file is a Windows VST2 plugin: a .dll that offers what a
    VST2 plugin offers (VSTPluginMain, or main in older ones)."""
    if not path.lower().endswith(".dll") or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as f:
            head = f.read(64 * 1024 * 1024)
    except OSError:
        return False
    exports = _pe_exports(head)
    if exports is None:
        # A file too odd to read the names from: the name is looked for.
        return head[:2] == b"MZ" and b"VSTPluginMain\0" in head
    return "VSTPluginMain" in exports or "main" in exports or "MAIN" in exports


def is_linux_vst2(path):
    if not path.lower().endswith(".so"):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def find_vst2(folder, depth=4):
    """Every Windows VST2 plugin (.dll) in a folder, by name."""
    found = []

    def look(path, left):
        try:
            names = sorted(os.listdir(path), key=str.lower)
        except OSError:
            return
        for name in names:
            full = os.path.join(path, name)
            if name.lower().endswith(".dll"):
                if is_windows_vst2(full):
                    found.append(full)
            elif (left > 0 and os.path.isdir(full) and not os.path.islink(full) and name != REPARSE
                  and not name.lower().endswith(".vst3")):
                look(full, left - 1)
    if os.path.isdir(folder):
        look(folder, depth)
    return found


def is_linux_vst3(path):
    return os.path.isdir(path) and any(
        os.path.isdir(os.path.join(path, "Contents", arch)) for arch in ("x86_64-linux", "aarch64-linux", "i386-linux"))


def find_vst3(folder, depth=4):
    """Every .vst3 in a folder (not looking inside one that was found),
    by name."""
    found = []

    def look(path, left):
        try:
            names = sorted(os.listdir(path), key=str.lower)
        except OSError:
            return
        for name in names:
            full = os.path.join(path, name)
            if name.lower().endswith(".vst3"):
                found.append(full)
            elif left > 0 and os.path.isdir(full) and not os.path.islink(full) and name != REPARSE:
                look(full, left - 1)
    look(folder, depth)
    return found


REPARSE = ".REPARSE_POINT"      # where Wine keeps what a Windows "junction" points to


def ways_out(folder, depth=4):
    """Folders under the VST3 folder that lead out of it: links, and Wine's
    stores for junctions. An installer may make a junction next to its
    plugin (Surge XT's does, to its sounds), and Wine keeps, beside it, a
    link to the whole Wine folder, in which drive Z is the whole computer.
    yabridgectl follows links, so it would read every file there is.
    Returns their real paths, for yabridgectl's list of what to pass over."""
    out = []

    def look(path, left):
        try:
            names = sorted(os.listdir(path))
        except OSError:
            return
        for name in names:
            full = os.path.join(path, name)
            if os.path.islink(full):
                if os.path.isdir(full):
                    out.append(os.path.realpath(full))
            elif os.path.isdir(full):
                if name == REPARSE:
                    out.append(os.path.realpath(full))
                elif left > 0 and not name.lower().endswith(".vst3"):
                    look(full, left - 1)
    look(folder, depth)
    return sorted(set(out))


def plugins(wine_prefix=None):
    """The Windows plugins in Sona Studio's Wine folder: [{"name", "path",
    "format" ("VST3" or "VST2")}], VST3 before VST2 of the same name."""
    out = [{"name": os.path.splitext(os.path.basename(p))[0], "path": p, "format": "VST3"}
           for p in find_vst3(vst3_folder(wine_prefix)) if is_windows_vst3(p)]
    seen = set()
    for folder in vst2_folders(wine_prefix):
        for p in find_vst2(folder):
            if os.path.realpath(p) not in seen:
                seen.add(os.path.realpath(p))
                out.append({"name": os.path.splitext(os.path.basename(p))[0], "path": p, "format": "VST2"})
    return sorted(out, key=lambda p: (p["name"].lower(), p["format"] != "VST3"))


def names(wine_prefix=None):
    return [p["name"] for p in plugins(wine_prefix)]


def list_words(found):
    """What the list in the Windows plugins window shows."""
    if not found:
        return [(None, "No Windows plugins yet. Press A to add one.")]
    return [(p["name"], f"{p['name']}{' (VST2)' if p.get('format') == 'VST2' else ''}, {i + 1} of {len(found)}")
            for i, p in enumerate(found)]


# ----- running the optional program -----

class Tools:
    """Runs the optional program's commands in Sona Studio's Wine folder.
    log: a list that gets every command and how it ended (the tests read
    it)."""

    def __init__(self, program, wine_prefix=None, environ=None):
        self.program = program
        self.prefix = wine_prefix or prefix(environ)
        self.environ = dict(os.environ if environ is None else environ)
        self.log = []
        self.running = None         # the installer that is running, to be stopped when Sona Studio closes

    def env(self, quiet_wine=True):
        env = dict(self.environ, WINEPREFIX=self.prefix)
        env.setdefault("WINEDEBUG", "-all")
        if quiet_wine:
            # No questions about installing Mono or Gecko: Sona's computers
            # have no window for them that makes sense, and plugins rarely
            # need either.
            env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
        return env

    def run(self, *args, timeout=600, quiet_wine=True):
        """(exit code, what it printed). 127 when it could not be run, 124
        when it took too long (and was stopped)."""
        cmd = [self.program, *args]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    env=self.env(quiet_wine), stdin=subprocess.DEVNULL)
        except OSError as e:
            self.log.append((list(args), 127))
            return 127, e.strerror or "could not be run"
        self.running = proc
        try:
            out, _ = proc.communicate(timeout=timeout)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
            code = 124
        finally:
            self.running = None
        self.log.append((list(args), code))
        return code, out or ""

    def stop(self):
        """Ends the installer that is running, and this Wine folder's
        wineserver (only this folder's: WINEPREFIX names it)."""
        proc = self.running
        if proc is not None and proc.poll() is None:
            proc.terminate()
        if os.path.isdir(self.prefix):
            self.run("wineserver", "-k", timeout=20)


def ensure_prefix(tools):
    """Makes Sona Studio's Wine folder ready, the first time. Returns a
    problem in plain words, or None."""
    if os.path.isfile(os.path.join(tools.prefix, "system.reg")):
        tell_vst2_folder(tools)
        return None
    os.makedirs(tools.prefix, exist_ok=True)
    code, out = tools.run("wineboot", "--init", timeout=600)
    tools.run("wineserver", "-w", timeout=120)
    if not os.path.isfile(os.path.join(tools.prefix, "system.reg")):
        last = out.strip().splitlines()[-1] if out.strip() else ""
        return f"Wine could not make its folder ready. {last}".strip()
    tell_vst2_folder(tools)
    return None


def tell_vst2_folder(tools):
    """Names Sona Studio's VST2 folder in Wine's registry, where installers
    of VST2 plugins look for where to put them (once: it is in system.reg
    after that)."""
    os.makedirs(vst2_folder(tools.prefix), exist_ok=True)
    try:
        with open(os.path.join(tools.prefix, "system.reg"), encoding="utf-8", errors="replace") as f:
            if "VSTPluginsPath" in f.read():
                return
    except OSError:
        return
    tools.run("wine", "reg", "add", r"HKLM\Software\VST", "/v", "VSTPluginsPath", "/t", "REG_SZ",
              "/d", VST2_WINDOWS_PATH, "/f", timeout=120)
    tools.run("wineserver", "-w", timeout=120)


def sync(tools, prune=False):
    """Has yabridge make the bridged plugins: the VST3 folder and the VST2
    folders are named to yabridgectl (it remembers), then "sync". Returns a
    problem, or None."""
    os.makedirs(vst3_folder(tools.prefix), exist_ok=True)
    os.makedirs(vst2_folder(tools.prefix), exist_ok=True)
    for folder in [vst3_folder(tools.prefix)] + vst2_folders(tools.prefix):
        code, out = tools.run("ctl", "add", folder, timeout=60)
        if code != 0:
            return f"yabridge could not take the folder of Windows plugins. {_last(out)}".strip()
        # What leads out of the folder is passed over (see ways_out).
        for path in ways_out(folder):
            tools.run("ctl", "blacklist", "add", path, timeout=60)
    args = ["ctl", "sync"] + (["--prune"] if prune else [])
    code, out = tools.run(*args, timeout=300)
    if code != 0:
        return f"yabridge could not make the plugins ready. {_last(out)}".strip()
    return None


def _last(out):
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def remember(tools):
    """Notes which yabridge the plugins were last made ready with."""
    try:
        os.makedirs(os.path.dirname(state_file(tools.environ)), exist_ok=True)
        with open(state_file(tools.environ), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "helper": os.path.realpath(tools.program)}, f)
    except OSError:
        pass


def needs_sync(program, environ=None):
    """Whether there are Windows plugins that were made ready with another
    yabridge than the one installed now (after an update): they are made
    ready again."""
    if not program or not plugins(prefix(environ)):
        return False
    try:
        with open(state_file(environ), encoding="utf-8") as f:
            return json.load(f).get("helper") != os.path.realpath(program)
    except (OSError, ValueError, AttributeError):
        return True


# ----- adding -----

def _unique(folder, name):
    """A name in the folder that is not taken."""
    return not os.path.lexists(os.path.join(folder, name))


def copy_vst2(source, tools):
    """Copies one Windows VST2 plugin (.dll) into Sona Studio's VST2
    folder. Returns (name, problem)."""
    name = os.path.basename(source)
    short = os.path.splitext(name)[0]
    folder = vst2_folder(tools.prefix)
    if not is_windows_vst2(source):
        return short, f"{short} is not a Windows VST2 plugin."
    if is_32_bit_only(source):
        return short, (f"{short} is a 32-bit plugin. Only 64-bit Windows plugins can be used; its maker may "
                       f"have a 64-bit version.")
    if any(p["name"] == short and p["format"] == "VST2" for p in plugins(tools.prefix)):
        return short, f"{short} is already among the Windows plugins. Remove it first to put another version in."
    try:
        os.makedirs(folder, exist_ok=True)
        shutil.copy2(source, os.path.join(folder, name))
    except OSError as e:
        return short, f"{short} could not be copied: {e.strerror or e}."
    return short, None


def copy_plugin(source, tools):
    """A .dll goes to the VST2 folder, anything else to the VST3 folder."""
    if source.lower().endswith(".dll"):
        return copy_vst2(source, tools)
    if is_linux_vst2(source):
        short = os.path.splitext(os.path.basename(source))[0]
        return short, (f"{short} is a VST2 plugin for Linux, not for Windows. Put it in the folder .vst in your "
                       f"home folder, and press F5 in the Sounds window.")
    return copy_vst3(source, tools)


def copy_vst3(source, tools):
    """Copies one Windows .vst3 (folder or file) into the VST3 folder.
    Returns (name, problem)."""
    name = os.path.basename(source.rstrip("/"))
    short = os.path.splitext(name)[0]
    folder = vst3_folder(tools.prefix)
    target = os.path.join(folder, name)
    if is_linux_vst3(source) and not is_windows_vst3(source):
        return short, (f"{short} is a plugin for Linux, not for Windows. Put it in the folder .vst3 in your "
                       f"home folder, and press F5 in the Sounds window.")
    if not is_windows_vst3(source):
        return short, f"{short} is not a Windows VST3 plugin."
    if is_32_bit_only(source):
        return short, (f"{short} is a 32-bit plugin. Only 64-bit Windows plugins can be used; its maker may "
                       f"have a 64-bit version.")
    if not _unique(folder, name):
        return short, f"{short} is already among the Windows plugins. Remove it first to put another version in."
    try:
        os.makedirs(folder, exist_ok=True)
        if os.path.isdir(source):
            shutil.copytree(source, target, symlinks=False)
        else:
            shutil.copy2(source, target)
    except (OSError, shutil.Error) as e:
        shutil.rmtree(target, ignore_errors=True)
        return short, f"{short} could not be copied: {getattr(e, 'strerror', None) or e}."
    return short, None


NO_PLUGIN = ("There is no plugin in that {where}. A VST3 plugin is a file or a folder whose name ends in "
             ".vst3; a VST2 plugin for Windows is a file whose name ends in .dll.")


def add_from_folder(folder, tools):
    """Copies every Windows .vst3 and VST2 .dll found in a folder (or the
    folder itself, if it is a .vst3; or the file itself, if it is a .dll).
    Returns (names added, problems)."""
    lower = folder.rstrip("/").lower()
    if lower.endswith(".vst3"):
        sources = [folder]
    elif lower.endswith(".dll") and os.path.isfile(folder):
        sources = [folder]
    else:
        sources = find_vst3(folder) + find_vst2(folder)
    if not sources:
        return [], [NO_PLUGIN.format(where="folder")]
    added, problems = [], []
    for source in sources:
        name, problem = copy_plugin(source, tools)
        (problems if problem else added).append(problem or name)
    return added, problems


def add_from_zip(path, tools):
    """Unpacks the .vst3 plugins in a zip file into the VST3 folder (only
    those: nothing else in the zip is written anywhere). Returns (names
    added, problems)."""
    folder = vst3_folder(tools.prefix)
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        return [], [f"{os.path.basename(path)} could not be read as a zip file."]
    with archive:
        # Each .vst3 in the zip: the part of a name up to and with the
        # first piece that ends in .vst3. Each .dll outside one: maybe a
        # VST2 plugin (looked at once it is unpacked).
        roots = {}
        for item in archive.infolist():
            parts = [p for p in item.filename.replace("\\", "/").split("/") if p]
            if any(p in ("..", ".") for p in parts):
                continue
            at = next((i for i, p in enumerate(parts) if p.lower().endswith(".vst3")), None)
            if at is None:
                if parts and parts[-1].lower().endswith(".dll") and not item.is_dir():
                    roots.setdefault(parts[-1], []).append((item, parts[-1:]))
                continue
            roots.setdefault(parts[at], []).append((item, parts[at:]))
        if not roots:
            return [], [NO_PLUGIN.format(where="zip file")]
        added, problems = [], []
        work = os.path.join(tools.prefix, ".sona-unpack")
        shutil.rmtree(work, ignore_errors=True)
        try:
            for name, items in sorted(roots.items(), key=lambda kv: os.path.splitext(kv[0])[0].lower()):
                short = os.path.splitext(name)[0]
                try:
                    for item, parts in items:
                        target = os.path.join(work, *parts)
                        if item.is_dir():
                            os.makedirs(target, exist_ok=True)
                            continue
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                        with archive.open(item) as src, open(target, "wb") as dst:
                            shutil.copyfileobj(src, dst)
                except (OSError, zipfile.BadZipFile, RuntimeError) as e:
                    problems.append(f"{short} could not be unpacked: {getattr(e, 'strerror', None) or e}.")
                    continue
                source = os.path.join(work, name)
                if name.lower().endswith(".dll") and not is_windows_vst2(source):
                    continue        # (a library beside the plugin, not a plugin)
                got, problem = copy_plugin(source, tools)
                (problems if problem else added).append(problem or got)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    os.makedirs(folder, exist_ok=True)
    if not added and not problems:
        problems = [NO_PLUGIN.format(where="zip file")]
    return added, problems


def installer_kind(path):
    """'msi', or for an .exe what made it: 'inno' (Inno Setup), 'nsis'
    (Nullsoft), or 'unknown'. The first two, and msi, can install without
    showing a window."""
    if path.lower().endswith(".msi"):
        return "msi"
    try:
        with open(path, "rb") as f:
            head = f.read(4 * 1024 * 1024)
    except OSError:
        return "unknown"
    if b"Inno Setup" in head:
        return "inno"
    if b"Nullsoft" in head or b"NSIS Error" in head:
        return "nsis"
    return "unknown"


def installer_command(path, kind, quiet):
    """The arguments for the optional program's "wine"."""
    if kind == "msi":
        return ["wine", "msiexec", "/i", path] + (["/qn", "/norestart"] if quiet else [])
    if quiet and kind == "inno":
        return ["wine", path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
    if quiet and kind == "nsis":
        return ["wine", path, "/S"]
    return ["wine", path]


def can_be_quiet(kind):
    return kind in ("msi", "inno", "nsis")


def run_installer(path, tools, quiet=True, timeout=1800):
    """Runs a Windows installer in Sona Studio's Wine folder and waits for
    it. Returns (names of the plugins that are new, problem or None)."""
    before = set(names(tools.prefix))
    kind = installer_kind(path)
    quiet = quiet and can_be_quiet(kind)
    code, out = tools.run(*installer_command(path, kind, quiet), timeout=timeout, quiet_wine=True)
    # Installers start other programs and return before those are done.
    tools.run("wineserver", "-w", timeout=300)
    new = [n for n in names(tools.prefix) if n not in before]
    if code == 124:
        return new, "The installer did not finish in half an hour, so it was stopped."
    if code == 127:
        return new, f"The installer could not be started. {out}".strip()
    return new, None


def remove(name, tools):
    """Takes a Windows plugin out of the VST3 folder. Returns a problem,
    or None."""
    for p in plugins(tools.prefix):
        if p["name"] == name:
            try:
                if os.path.isdir(p["path"]) and not os.path.islink(p["path"]):
                    shutil.rmtree(p["path"])
                else:
                    os.remove(p["path"])
            except OSError as e:
                return f"{name} could not be removed: {e.strerror}."
            return None
    return f"{name} is not among the Windows plugins."


# ----- words -----

def added_words(added, problems):
    """After plugins were copied or installed, before the engine looks."""
    said = []
    if added:
        said.append(f"Added {_and(added)}. Looking for {'it' if len(added) == 1 else 'them'} now.")
    said += problems
    return " ".join(said)


def installed_words(new, problem, quiet, kind):
    if problem:
        return problem
    if new:
        return f"The installer put {_and(new)} among the Windows plugins. Looking for {'it' if len(new) == 1 else 'them'} now."
    said = "The installer finished, but no new VST3 or VST2 plugin is among the Windows plugins."
    if quiet:
        said += (" It ran without showing its window. Add it again and choose \"With its window\" to go through "
                 "the installer yourself; choose the 64-bit VST3 or VST2 version there, and leave the folder as "
                 "it suggests.")
    else:
        said += (" If it asked what to install, choose the 64-bit VST3 or VST2 version, and leave the folder as "
                 "it suggests.")
    return said


def _and(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def found_words(msg, wanted):
    """After the engine looked: which of the Windows plugins that were
    just added it found. msg: the engine's "scanned" news; wanted: their
    names."""
    # (A VST2 plugin is also known by its file's name, which is the name it
    # has in the list of Windows plugins.)
    windows_found = [p for p in msg.get("instruments", []) + msg.get("effects", []) if p.get("windows")]
    known = {p["name"] for p in windows_found} | {p["file"] for p in windows_found if p.get("file")}
    failed = " ".join(msg.get("failed", []))
    found = [n for n in wanted if n in known]
    missing = [n for n in wanted if n not in known]
    said = []
    if found:
        kinds = {}
        for p in windows_found:
            for name in (p["name"], p.get("file")):
                if name:
                    kinds[name] = "an instrument" if p.get("instrument") else "an effect"
        said.append(" ".join(f"{n} is ready: {kinds[n]}." for n in found))
    for n in missing:
        if n in failed:
            said.append(f"{n} did not answer when Sona Studio looked at it, so it can't be used. Not every "
                        f"Windows plugin works this way.")
        else:
            said.append(f"{n} was not found as a plugin. Not every Windows plugin works this way.")
    return " ".join(said)
