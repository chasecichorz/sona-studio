"""The Windows plugins window.

Opened from the last line of the kinds in the Sounds window, and of the
effects to add in the Effects window ("Windows plugins..."). When the
optional program is not installed it says what it is and how to get it;
when it is, it lists the Windows plugins there are, adds one (from its
installer, a zip file or a folder) and removes one. What it does is in
windows.py, which has no window; work that takes time (Wine, an
installer, yabridge) runs on a thread, and the window says how it went.
"""

import os
import shutil
import subprocess
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import ui_plugins, windows  # noqa: E402

KEYS = """Windows plugins: instruments and effects made for Windows (VST3 or VST2).
Up, Down      the Windows plugins there are
A, Insert     add one: with its installer (.exe or .msi), from a zip file, a .dll, or a folder
Delete        remove the one that is chosen
F5            make them ready again and look for them
Escape        close"""

AGAIN = 77      # the answer of the window when it is to be opened anew (the program was installed meanwhile)

SOURCES = [
    ("file", "An installer (.exe or .msi), a zip file with the plugin in it, or a VST2 plugin (.dll)"),
    ("window", "An installer, going through its own window (when the first way found nothing)"),
    ("folder", "A folder with the plugin in it"),
]


class WindowsDialog(ui_plugins.Window):
    KEYS = KEYS
    RAW = True      # a technical window: its words stay as they are (words.py)

    def __init__(self, win, program):
        super().__init__(win, "Windows plugins", 640, 420)
        self.program = program
        self.tools = windows.Tools(program) if program else None
        self.working = False
        self.threads = 0            # work going on in the background
        self.wanted = []            # plugins just added: whether the engine finds them is said
        self.after_scan = None
        self.connect("delete-event", lambda *_a: self.close_window() or True)
        if program:
            self.build_list()
        else:
            self.build_missing()

    # ----- when the optional program is not installed -----
    def build_missing(self):
        view = Gtk.TextView(editable=False, cursor_visible=True, wrap_mode=Gtk.WrapMode.WORD)
        view.get_buffer().set_text(windows.NOT_INSTALLED)
        view.get_buffer().place_cursor(view.get_buffer().get_start_iter())
        view.get_accessible().set_name("About Windows plugins")
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_can_focus(False)         # (never a stop of its own, with no name)
        sc.get_accessible().set_name("About Windows plugins")
        sc.add(view)
        self.box.pack_start(sc, True, True, 0)
        buttons = Gtk.Box(spacing=6)
        self.stops = [view]
        if shutil.which("sona"):
            self.manager_button = self.button("Open _Sona Manager", self.open_manager)
            buttons.pack_start(self.manager_button, False, False, 0)
            self.stops.append(self.manager_button)
        self.look_button = self.button("_Look again", self.look_again)
        self.close_button = self.button("_Close", self.close_window)
        for b in (self.look_button, self.close_button):
            buttons.pack_start(b, False, False, 0)
            self.stops.append(b)
        self.box.pack_start(buttons, False, False, 0)
        self.first = self.stops[1]

    def open_manager(self):
        try:
            subprocess.Popen(["sona", "gui", "--tab", "popular"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.say(f"Sona Manager could not be opened: {e.strerror}.")
            return
        self.say(f"Sona Manager is opening, on Popular Software. {windows.TITLE} is under Making audio and video. "
                 "When it is installed, come back here and press Look again.")

    def look_again(self):
        if windows.helper():
            self.say(f"{windows.TITLE} is installed now.")
            self.response(AGAIN)
        else:
            self.say(f"{windows.TITLE} is not installed yet.")

    # ----- when it is -----
    def build_list(self):
        self.list = self.make_list("Windows plugins")
        self.box.pack_start(self.titled("_Windows plugins", self.list), True, True, 0)
        self.status = Gtk.Label(label="", xalign=0)
        self.status.set_line_wrap(True)
        self.box.pack_start(self.status, False, False, 0)
        buttons = Gtk.Box(spacing=6)
        self.add_button = self.button("_Add a Windows plugin", self.add)
        self.remove_button = self.button("_Remove", self.remove)
        self.close_button = self.button("_Close", self.close_window)
        for b in (self.add_button, self.remove_button, self.close_button):
            buttons.pack_start(b, False, False, 0)
        self.box.pack_start(buttons, False, False, 0)
        self.stops = [self.list, self.add_button, self.remove_button, self.close_button]
        self.show_plugins()
        self.first = self.list.get_row_at_index(0)

    def show_plugins(self, at=None):
        found = windows.plugins(self.tools.prefix)
        rows = windows.list_words(found)
        had_focus = self.inside(self.list)
        self.fill(self.list, rows)
        index = next((i for i, (name, _t) in enumerate(rows) if name == at), 0)
        self.select(self.list, index, focus=had_focus)
        self.remove_button.set_sensitive(bool(found))
        return found

    def current(self):
        row = self.list.get_selected_row()
        return row.item if row is not None else None

    def set_working(self, words):
        """While something that takes time runs: the buttons wait."""
        self.working = bool(words)
        self.status.set_text(words or "")
        for b in (self.add_button, self.remove_button):
            b.set_sensitive(not self.working)
        if not self.working:
            self.remove_button.set_sensitive(bool(windows.plugins(self.tools.prefix)))

    def busy(self):
        if self.working:
            self.say("Still working on it.", log=False)
        return self.working

    def in_background(self, work, done):
        """work() runs on a thread; done(what it returned) in the window.
        (The window stays open meanwhile: see close_window.)"""
        self.threads += 1

        def finish(result):
            self.threads -= 1
            done(result)
            return False

        def run():
            try:
                result = work()
            except Exception as e:  # noqa: BLE001
                result = e
            GLib.idle_add(finish, result)
        threading.Thread(target=run, daemon=True).start()

    def get_ready(self):
        """On the thread, before anything is added: Wine's folder."""
        return windows.ensure_prefix(self.tools)

    # ----- adding -----
    def add(self):
        if self.busy():
            return
        how = ui_plugins.choose(self.win, self, "Add a Windows plugin", "Where the plugin comes from", SOURCES)
        if how is None:
            return
        path = self.ask_path(folder=how == "folder")
        if not path:
            return
        name = os.path.basename(path.rstrip("/"))
        lower = name.lower()
        first_time = not os.path.isfile(os.path.join(self.tools.prefix, "system.reg"))
        if how == "folder" or lower.endswith((".zip", ".vst3", ".dll")):
            if how == "window":
                self.say("That is not an installer. Choose a file whose name ends in .exe or .msi.")
                return
            self.set_working(f"Adding {name}.")
            self.say((f"Getting Wine ready for the first time, which takes a minute. Then adding {name}."
                      if first_time else f"Adding {name}."))

            def work():
                problem = self.get_ready()
                if problem:
                    return [], [problem], None
                if lower.endswith(".zip"):
                    added, problems = windows.add_from_zip(path, self.tools)
                else:
                    added, problems = windows.add_from_folder(path, self.tools)
                return added, problems, (windows.sync(self.tools) if added else None)
            self.in_background(work, self.copied)
            return
        if not lower.endswith((".exe", ".msi")):
            self.say(f"{name} is not something Sona Studio can add: it takes an installer (.exe or .msi), a zip "
                     "file, a VST2 plugin (.dll), or a folder with a .vst3 or a VST2 .dll in it.")
            return
        kind = windows.installer_kind(path)
        quiet = how == "file" and windows.can_be_quiet(kind)
        self.set_working(f"The installer of {name} is running.")
        if quiet:
            self.say(("Getting Wine ready for the first time, which takes a minute. Then running" if first_time
                      else "Running") + f" the installer of {name} without its window. This can take a few minutes.")
        else:
            self.say(("Getting Wine ready for the first time, which takes a minute. " if first_time else "")
                     + windows.INSTALLER_WINDOW.format(name=name))

        def work():
            problem = self.get_ready()
            if problem:
                return [], problem, None
            new, problem = windows.run_installer(path, self.tools, quiet=quiet)
            return new, problem, (windows.sync(self.tools) if new else None)
        self.in_background(work, lambda result: self.installed(result, quiet, kind))

    def ask_path(self, folder):
        dialog = Gtk.FileChooserDialog(
            title="Choose the folder with the plugin" if folder else "Choose the installer or the zip file",
            transient_for=self, action=Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Choose", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        if os.path.isdir(downloads):
            dialog.set_current_folder(downloads)
        if not folder:
            wanted = Gtk.FileFilter()
            wanted.set_name("Installers, zip files, VST3 plugins and VST2 plugins")
            for pattern in ("*.exe", "*.msi", "*.zip", "*.vst3", "*.dll", "*.EXE", "*.MSI", "*.ZIP", "*.VST3", "*.DLL"):
                wanted.add_pattern(pattern)
            dialog.add_filter(wanted)
        answer = dialog.run()
        path = dialog.get_filename()
        dialog.destroy()
        return path if answer == Gtk.ResponseType.OK and path else None

    def copied(self, result):
        if isinstance(result, Exception):
            self.failed(result)
            return
        added, problems, sync_problem = result
        self.show_plugins(added[0] if added else None)
        if sync_problem:
            problems = problems + [sync_problem]
        self.say(windows.added_words(added if not sync_problem else [], problems) or "Nothing was added.")
        self.look(added if not sync_problem else [])

    def installed(self, result, quiet, kind):
        if isinstance(result, Exception):
            self.failed(result)
            return
        new, problem, sync_problem = result
        self.show_plugins(new[0] if new else None)
        self.say(sync_problem or windows.installed_words(new, problem, quiet, kind))
        self.look(new if not sync_problem else [])

    def failed(self, error):
        self.set_working("")
        self.say(f"That did not work: {error}.")

    def look(self, wanted, then=None, always=False):
        """Has the engine look for new plugins; scanned() says what came
        of it: whether the plugins in "wanted" were found, or "then", or
        (always) what the engine found."""
        win = self.win
        if not wanted and then is None and not always:
            self.set_working("")
            return
        if win.engine is None or not win.engine_ok:
            self.set_working("")
            self.say("The sound engine is not running, so the plugins could not be looked for.")
            return
        windows.remember(self.tools)
        self.wanted, self.after_scan = list(wanted), then
        self.set_working("Looking for the plugins.")
        win.engine.send("scan", background=True)

    def scanned(self, msg, say=True):
        """The engine finished looking (the main window passes it on)."""
        wanted, self.wanted = self.wanted, []
        then, self.after_scan = self.after_scan, None
        self.set_working("")
        if then:
            self.say(then)
        elif wanted:
            self.say(windows.found_words(msg, wanted))
        else:
            self.say(ui_plugins.scan_words(msg))
        # The Sounds or Effects window under this one gets the new lists.
        under = getattr(self, "under", None)
        if under is not None and hasattr(under, "scanned"):
            under.scanned(msg, say=False)

    def engine_stopped(self, fact):
        # It was looking for plugins, perhaps: that is over.
        self.wanted, self.after_scan = [], None
        if self.tools is not None and self.tools.running is None:
            self.set_working("")

    # ----- removing, and making ready again -----
    def remove(self):
        if self.busy():
            return
        name = self.current()
        if not name:
            self.say("There is no Windows plugin here. Press A to add one.")
            return
        if self.win.ask_choice(f"Remove the Windows plugin {name}? Songs that use it will play without it.",
                               [("Cancel", False), ("Remove", True)]) is not True:
            return
        self.set_working(f"Removing {name}.")

        def work():
            return windows.remove(name, self.tools) or windows.sync(self.tools, prune=True)

        def done(problem):
            if isinstance(problem, Exception):
                self.failed(problem)
                return
            self.show_plugins()
            if problem:
                self.set_working("")
                self.say(problem)
                return
            self.look([], then=f"{name} removed.")
        self.in_background(work, done)

    def refresh(self):
        if self.busy():
            return
        self.set_working("Making the Windows plugins ready again.")
        self.say("Making the Windows plugins ready again, and looking for them.")

        def done(problem):
            if isinstance(problem, Exception):
                self.failed(problem)
                return
            self.show_plugins(self.current())
            if problem:
                self.set_working("")
                self.say(problem)
                return
            self.look([], always=True)
        self.in_background(lambda: windows.sync(self.tools), done)

    def close_window(self):
        if self.threads and self.tools is not None and self.tools.running is not None \
                and self.tools.running.args[1:2] == ["wine"]:
            self.say("The installer is still running. Close its window first, or wait for it to finish.")
            return
        if self.threads:
            self.say("Still working on it. This window can be closed when that is done.", log=False)
            return
        self.response(Gtk.ResponseType.CLOSE)

    def on_key(self, key, ctrl, shift, alt, typing):
        if ctrl or alt:
            return False
        if key == "Escape":
            self.close_window()
            return True
        if self.program is None:
            if key == "F5":
                self.look_again()
                return True
            return False
        if key == "F5":
            self.refresh()
            return True
        if not self.inside(self.list):
            return False
        actions = {"a": self.add, "A": self.add, "Insert": self.add, "KP_Insert": self.add,
                   "Delete": self.remove, "KP_Delete": self.remove}
        if key in actions:
            actions[key]()
            return True
        return False


def open_windows(win, parent=None):
    """Opens the Windows plugins window, over the Sounds or Effects window
    it was asked for in."""
    while True:
        program = windows.helper()
        dialog = WindowsDialog(win, program)
        if parent is not None:
            dialog.set_transient_for(parent)
        if program:
            n = len(windows.plugins(dialog.tools.prefix))
            hint = "" if getattr(win, "windows_once", False) else " A adds one. F1 says the other keys."
            win.windows_once = True
            win.say(f"Windows plugins: {n if n else 'none yet'}.{hint}", log=False)
        else:
            win.say(windows.NOT_INSTALLED)
        first = dialog.first
        if first is not None:
            GLib.idle_add(lambda: first.grab_focus() and False)
        answer = ui_plugins.run(win, dialog)
        if dialog.tools is not None and dialog.tools.running is not None:
            dialog.tools.stop()
        if answer != AGAIN:
            return


def sync_if_needed(win):
    """When Sona Studio starts: Windows plugins that were made ready with
    another yabridge than the one installed now (after an update) are made
    ready again, quietly."""
    program = windows.helper()
    if not windows.needs_sync(program):
        return

    def work():
        tools = windows.Tools(program)
        if windows.sync(tools) is None:
            windows.remember(tools)
    threading.Thread(target=work, daemon=True).start()
