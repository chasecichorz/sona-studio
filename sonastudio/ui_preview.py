"""The window's side of previews with the song (preview.py): a loop or a
groove chosen in Loops while the song plays is heard along with it, in
time, through the engine's "preview"; P in Loops switches that on and
off, Control+Up and Control+Down make the preview louder and quieter, and
the Song menu (F10) has the same, with "Previews follow the song's key".

Nothing more is said for each loop than before; only the settings say
what they became.
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import preview  # noqa: E402


def wanted(win):
    """True when a loop chosen now is heard with the song."""
    return (preview.with_song() and win.playing and win.engine is not None and win.engine_ok
            and not win.midi.recording and not win.mic.recording)


def hear(win, fields, alone):
    """Previews a loop with the song: "fields" are those of the engine's
    "audition" ("sound", "gain_db", "length", "notes", and "audio" and
    "name" for a recorded loop). alone() is how it is heard on its own,
    if the song turns out to have stopped. Returns False (nothing sent)
    when the song is not playing or previews with it are off."""
    if not wanted(win):
        return False
    send = dict(fields)
    send.update(preview.request(win.song, win.play_beat, float(fields["length"]), float(fields.get("gain_db", 0.0))))
    win.engine.send("preview", lambda msg: answered(win, msg, alone), **send)
    return True


def answered(win, msg, alone):
    if msg.get("ok"):
        win.auditioning = win.previewing = True
        return
    if msg.get("not_playing"):
        # The song stopped meanwhile: heard on its own, as before.
        win.previewing = False
        win.playing = False
        win.stop_polling()
        alone()
    elif not msg.get("too_late"):       # (at the very end of the song: nothing to hear it with)
        win.say(msg.get("error", "The loop could not be played."))


def polled(win, msg):
    """The engine's state while the song plays: a preview it ended (the
    tempo changed under it) is over here too."""
    if win.previewing and not msg.get("previewing"):
        win.previewing = win.auditioning = False


def key(win, event):
    """Keys of Loops: P, Control+Up, Control+Down. True if it was one."""
    name = Gdk.keyval_name(event.keyval)
    ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
    shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
    alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
    if alt:
        return False
    if ctrl and not shift and name in ("Up", "Down", "KP_Up", "KP_Down"):
        win.say(preview.step_level(1 if name.endswith("Up") else -1))
        if win.previewing:
            win.audition_now()      # heard again at the new level, from its next bar
        return True
    if not ctrl and name in ("p", "P"):
        toggle(win)
        return True
    return False


def toggle(win):
    words = preview.toggle_with_song()
    if not preview.with_song() and win.previewing:
        win.stop_audition()
    win.say(words)


def fill_song_menu(win, menu):
    """The lines of the Song menu (F10)."""
    def item(label, action):
        mi = Gtk.MenuItem(label=label)
        mi.connect("activate", lambda _m: action())
        menu.append(mi)

    menu.append(Gtk.SeparatorMenuItem())
    item(f"Preview loops with the song: {'on' if preview.with_song() else 'off'} (P in Loops)",
         lambda: toggle(win))
    item(f"Previews follow the song's key: {'on' if preview.follow_key() else 'off'}",
         lambda: win.say(preview.toggle_follow_key()))
    item(f"Preview louder (Control+Up in Loops), now {preview.level_words()}",
         lambda: win.say(preview.step_level(1)))
    item("Preview quieter (Control+Down in Loops)", lambda: win.say(preview.step_level(-1)))
