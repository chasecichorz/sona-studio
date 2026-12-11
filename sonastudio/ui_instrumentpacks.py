"""The Get more instruments window.

Opened from the Sounds window (the kind "Get more instruments..."). It is
the Get more effects window (ui_effectpacks.py) for the packs of more
instruments (instrumentpacks.py): it lists them, installed or not, with
their size and what is in them, and installs or removes one the way Sona
Manager does. After installing, the engine looks for plugins again, and
the window says how many new instruments came with the pack.
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402

from . import instrumentpacks, ui_effectpacks, ui_plugins  # noqa: E402

KEYS = """Get more instruments: packs of free instruments, added to this computer.
Up, Down      the packs, whether each is installed, how big, and what is in it
Enter         install the one that is chosen (the password is asked for)
Delete        remove it again
Alt+A         Install all packs: every one not installed, in one go (the
              whole size and the free room are said first)
Escape        close
After installing, Sona Studio looks for the new instruments by itself and
says how many there are. They are then in the Sounds window, each with a kind
of its own. A sound set for Real instruments is chosen in the Sounds window,
under Real instruments' sound set."""


class InstrumentPacksDialog(ui_effectpacks.EffectPacksDialog):
    KEYS = KEYS
    cat = instrumentpacks
    TITLE = "Get more instruments"
    LIST = "Packs of instruments"
    WORDS = {
        "there": "Its instruments are in the Sounds window.",
        "removed": "Tracks that used its instruments play their own sound until they are given another. "
                   "Its instruments leave the Sounds window when Sona Studio is opened again.",
        "unseen": "Restart Sona Studio, then look in the Sounds window.",
        "looking": "Looking for the new instruments.",
        "no_engine": "The sound engine is not running, so the new instruments could not be looked for. "
                     "Press F5 in the Sounds window when it runs.",
    }

    def known(self, plugins):
        return instrumentpacks.instrument_keys(plugins)

    def found(self, pack, before, msg):
        return instrumentpacks.found_words(pack, instrumentpacks.new_instruments(before, msg.get("instruments", [])))


def open_packs(win, parent=None, at=None):
    """Opens the Get more instruments window over the Sounds window (at: a
    pack to start on)."""
    dialog = InstrumentPacksDialog(win)
    if parent is not None:
        dialog.set_transient_for(parent)
    if at:
        dialog.show_packs(at)
    have = len(dialog.have)
    hint = "" if getattr(win, "instrument_packs_once", False) else \
        " Enter installs the one that is chosen. F1 says the other keys."
    win.instrument_packs_once = True
    win.say(f"Get more instruments: {len(instrumentpacks.PACKS)} packs, {have if have else 'none'} installed.{hint}",
            log=False)
    row = dialog.list.get_selected_row() or dialog.first
    if row is not None:
        GLib.idle_add(lambda: row.grab_focus() and False)
    ui_plugins.run(win, dialog)
