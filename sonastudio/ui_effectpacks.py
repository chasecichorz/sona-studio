"""The Get more effects window.

Opened from the last lines of the effects to add in the Effects window
("Get more effects..."). It lists the packs of more effects
(effectpacks.py), installed or not, with their size and what is in them,
and installs or removes one the way Sona Manager does (sona add, as root:
the password window asks first when one is needed). The work runs on a
thread; its progress is shown, and said now and then. After installing,
the engine looks for plugins again, and the window says how many new
effects came with the pack.
"""

import subprocess
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import effectpacks, library, ui_plugins  # noqa: E402

KEYS = """Get more effects: packs of free effects, added to this computer.
Up, Down      the packs, whether each is installed, how big, and what is in it
Enter         install the one that is chosen (the password is asked for)
Delete        remove it again
Alt+A         Install all packs: every one not installed, in one go (the
              whole size and the free room are said first)
Escape        close
After installing, Sona Studio looks for the new effects by itself and says
how many there are. They are then in the list of effects to add."""


class EffectPacksDialog(ui_plugins.Window):
    KEYS = KEYS
    # What differs in the Get more instruments window (ui_instrumentpacks.py).
    cat = effectpacks
    TITLE = "Get more effects"
    LIST = "Packs of effects"
    WORDS = {
        "there": "Its effects are in the list of effects to add.",
        "removed": "Songs that used its effects play on without them.",
        "unseen": "Restart Sona Studio, then look in the list of effects to add.",
        "looking": "Looking for the new effects.",
        "no_engine": "The sound engine is not running, so the new effects could not be looked for. "
                     "Press F5 in the Effects window when it runs.",
    }

    def known(self, plugins):
        """The plugins of the kind the packs bring, as keys (before installing)."""
        return effectpacks.effect_keys(plugins)

    def found(self, pack, before, msg):
        """What is said when the engine has looked again after installing."""
        return effectpacks.found_words(pack, effectpacks.new_effects(before, msg.get("effects", [])))

    def __init__(self, win):
        super().__init__(win, self.TITLE, 640, 420)
        self.working = False
        self.proc = None
        self.pack = None            # the pack being installed or removed
        self.before = None          # the effects there were before (keys), while the engine looks again
        self.last_said = 0          # the last percent said
        self.list = self.make_list(self.LIST, activated=lambda _r: self.install())
        self.list.connect("row-selected", lambda *_a: self.name_buttons())
        self.box.pack_start(self.titled("_" + self.LIST, self.list), True, True, 0)
        self.status = Gtk.Label(label="", xalign=0)
        self.status.set_line_wrap(True)
        self.box.pack_start(self.status, False, False, 0)
        buttons = Gtk.Box(spacing=6)
        self.install_button = self.button("_Install", self.install)
        self.all_button = self.button("Install _all packs", self.install_all)
        self.remove_button = self.button("_Remove", self.remove)
        self.close_button = self.button("_Close", self.close_window)
        for b in (self.install_button, self.all_button, self.remove_button, self.close_button):
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.stops = [self.list, self.install_button, self.all_button, self.remove_button, self.close_button]
        self.connect("delete-event", lambda *_a: self.close_window() or True)
        self.show_packs()
        self.first = self.list.get_row_at_index(0)

    # ----- the list -----
    def show_packs(self, at=None):
        self.have = self.cat.installed()
        rows = self.cat.rows(self.have)
        had_focus = self.inside(self.list)
        current = at or self.current_id()
        self.fill(self.list, rows)
        index = next((i for i, (pid, _t) in enumerate(rows) if pid == current), 0)
        self.select(self.list, index, focus=had_focus)
        self.name_buttons()

    def current_id(self):
        row = self.list.get_selected_row() if hasattr(self, "list") else None
        return row.item if row is not None else None

    def current(self):
        pid = self.current_id()
        return self.cat.BY_ID.get(pid) if pid else None

    def name_buttons(self):
        pack = self.current()
        there = pack is not None and pack["id"] in getattr(self, "have", {})
        self.install_button.set_sensitive(not self.working and pack is not None and not there)
        self.remove_button.set_sensitive(not self.working and there)

    def busy(self):
        if self.working:
            self.say("Still working on it.", log=False)
        return self.working

    def set_working(self, words):
        self.working = bool(words)
        self.status.set_text(words or "")
        self.name_buttons()

    # ----- installing and removing -----
    def install(self):
        self.change("add")

    def remove(self):
        self.change("remove")

    def install_all(self):
        """Every pack that is not installed, in one change (sona add takes
        several): the whole size and the room there is are said first, and
        a plain warning when it may not fit; it is not refused."""
        if self.busy():
            return
        left = [p for p in self.cat.PACKS if p["id"] not in self.have]
        if not left:
            self.say("Every pack is installed already.")
            return
        mb = sum(p["size_mb"] for p in left)
        free = library.free_bytes("/nix/store") / 1e6
        words = (f"Install all {len(left)} packs that are not installed? At most about {mb:,} MB in all; on a Sona "
                 f"computer some of it is there already. There are {free:,.0f} MB free. ")
        if free < mb * 1.2:
            words += ("That may not be enough room: if the disk fills up, nothing is changed, and the packs can be "
                      "installed one at a time. ")
        if self.win.ask_choice(words + "It takes a while.", [("Cancel", False), ("Install them all", True)]) is not True:
            return
        many = {"id": left[0]["id"], "title": f"{len(left)} packs", "size_mb": mb, "many": [p["id"] for p in left]}
        names = [self.cat.package(p) for p in left]
        self.start(many, "add", self.cat.install_command(left[0], "add", name=names))

    def change(self, what):
        if self.busy():
            return
        pack = self.current()
        if pack is None:
            return
        there = pack["id"] in self.have
        if what == "add" and there:
            self.say(f"{pack['title']} is installed already. " + self.WORDS["there"])
            return
        if what == "remove" and not there:
            self.say(f"{pack['title']} is not installed.")
            return
        self.start(pack, what, self.cat.install_command(pack, what))

    def start(self, pack, what, cmd):
        if not cmd:
            self.say("Sona Manager's command, sona, was not found, so nothing can be installed from here.")
            return
        self.pack, self.last_said = pack, 0
        if what == "add":
            self.before = self.known(self.win_plugins())
            doing = f"Installing {pack['title']}, about {pack['size_mb']:,} MB."
            self.say(doing + (" The password window asks for your password first." if cmd[0] == "pkexec" else "")
                     + " This takes a few minutes. The window can be closed when it is done.")
        else:
            doing = f"Removing {pack['title']}."
            self.say(doing)
        self.set_working(doing)
        threading.Thread(target=self.run_sona, args=(cmd, what), daemon=True).start()

    def win_plugins(self):
        """The effects the window knew of before (the Effects window under
        this one has the lists)."""
        under = getattr(self, "under", None)
        return list(getattr(under, "plugins", []) or [])

    def run_sona(self, cmd, what):
        """On a thread: runs sona, passing on its lines."""
        last = ""
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1)
            for line in self.proc.stdout:
                line = line.rstrip()
                if line.strip():
                    if not line.startswith(("Percent:", "Progress:")):
                        last = line
                    GLib.idle_add(self.got_line, line)
            code = self.proc.wait()
        except OSError as e:
            code, last = None, e.strerror or str(e)
        GLib.idle_add(self.finished, what, code, last)

    def got_line(self, line):
        p = effectpacks.percent(line)
        if p is not None:
            self.status.set_text(f"{self.status.get_text().split(' (')[0]} ({p} percent)")
            if p >= self.last_said + 25 and p < 100:
                self.last_said = p - p % 25
                self.say(f"{self.last_said} percent.", log=False)
            return False
        words = effectpacks.progress_words(line)
        if words:
            self.say(words, log=False)
        return False

    def finished(self, what, code, last):
        self.proc = None
        pack = self.pack
        if code != 0:
            self.set_working("")
            self.before = None
            if code in (126, 127) and not last:
                last = "The password was not given."
            self.say(f"{pack['title']} could not be {'installed' if what == 'add' else 'removed'}. "
                     + (last or "Sona Manager's Recent Changes and its log say why."))
            self.show_packs(pack["id"])
            return False
        self.show_packs(pack["id"])
        if what == "remove":
            self.set_working("")
            self.say(f"{pack['title']} is removed. " + self.WORDS["removed"])
            self.look()
            return False
        if any(pid not in self.have for pid in pack.get("many", [pack["id"]])):
            self.say(f"{pack['title']} was installed, but Sona Studio does not see it yet. " + self.WORDS["unseen"])
            self.set_working("")
            return False
        self.set_working(self.WORDS["looking"])
        self.say("Installed. " + self.WORDS["looking"])
        self.look()
        return False

    def look(self):
        win = self.win
        if win.engine is None or not win.engine_ok:
            self.set_working("")
            self.before = None
            self.say(self.WORDS["no_engine"])
            return
        win.engine.send("scan", background=True)

    def scanned(self, msg, say=True):
        """The engine finished looking (the main window passes it on)."""
        before, self.before = self.before, None
        pack = self.pack
        self.set_working("")
        if before is not None and pack is not None:
            self.say(self.found(pack, before, msg))
        elif say and pack is None:
            self.say(ui_plugins.scan_words(msg))
        # The Effects window under this one gets the new lists.
        under = getattr(self, "under", None)
        if under is not None and hasattr(under, "scanned"):
            under.scanned(msg, say=False)

    def engine_stopped(self, fact):
        if self.before is not None and self.proc is None:
            self.before = None
            self.set_working("")

    def close_window(self):
        if self.working:
            self.say("Still working on it. This window can be closed when that is done.", log=False)
            return
        self.response(Gtk.ResponseType.CLOSE)

    def on_key(self, key, ctrl, shift, alt, typing):
        if ctrl or alt:
            return False
        if key == "Escape":
            self.close_window()
            return True
        if not self.inside(self.list):
            return False
        actions = {"Return": self.install, "KP_Enter": self.install,
                   "Delete": self.remove, "KP_Delete": self.remove}
        if key in actions:
            actions[key]()
            return True
        return False


def open_packs(win, parent=None):
    """Opens the Get more effects window over the Effects window."""
    dialog = EffectPacksDialog(win)
    if parent is not None:
        dialog.set_transient_for(parent)
    have = len(dialog.have)
    hint = "" if getattr(win, "packs_once", False) else " Enter installs the one that is chosen. F1 says the other keys."
    win.packs_once = True
    win.say(f"Get more effects: {len(effectpacks.PACKS)} packs, {have if have else 'none'} installed.{hint}", log=False)
    first = dialog.first
    if first is not None:
        GLib.idle_add(lambda: first.grab_focus() and False)
    ui_plugins.run(win, dialog)
