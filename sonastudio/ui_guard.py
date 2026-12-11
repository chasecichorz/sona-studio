"""The window's side of the guard for plugins that crash.

What is decided and said is in guard.py (no window there). Here: starting
the sound engine, noticing that it stopped by itself, starting it again,
giving it the song again, and telling the windows that are open.

The window (sona-studio) calls start() where it used to start the engine,
hands every piece of news from the engine to on_event() first, and asks
ready_again() when an engine says it is ready, after doing what it does
for every engine that starts (the song, the track to play, the knobs).
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # noqa: E402

from . import guard, ui_plugins, windows  # noqa: E402
from .engine import Engine  # noqa: E402


def start(win):
    """Starts the sound engine: when Sona Studio opens, and again after
    the engine stopped by itself. False if it could not be started."""
    win.engine_serial = getattr(win, "engine_serial", 0) + 1
    serial = win.engine_serial

    def news(msg):
        if serial == win.engine_serial:     # not from an engine that was replaced
            win.on_event(msg)
    try:
        # (gone_error: answers that never came are not each said; one
        # sentence says what happened, from here.)
        # (windows.engine_env: what the engine needs to load Windows
        # plugins, when the optional program for them is installed.)
        win.engine = Engine(on_main=lambda f, m: GLib.idle_add(lambda: f(m) and False), on_event=news,
                            gone_error="", env=windows.engine_env())
    except OSError as e:
        win.engine = None
        win.say(f"The sound engine could not start: {e.strerror}. Loops can't be heard.")
        return False
    return True


def on_event(win, msg):
    """News from the engine, before the window looks at it. True if it was
    about a crash and is dealt with."""
    event = msg.get("event")
    if event == "crashed":
        win.crash = msg         # which plugin it was; "gone" follows
        return True
    if event == "gone":
        gone(win)
        return True
    return False


def open_windows(win):
    """The Sounds, Settings and Effects windows that are open, the one on
    top first."""
    dialog = getattr(win, "plugin_window", None)
    while dialog is not None:
        yield dialog
        dialog = getattr(dialog, "under", None)


def gone(win):
    """The engine stopped."""
    crash, win.crash = getattr(win, "crash", None), None
    win.engine_ok = False
    lost = bool(win.midi.recording)
    mic_recording = win.mic.recording
    win.mic.recording = win.mic.starting = False
    win.playing = win.auditioning = win.previewing = False
    win.stop_polling()
    win.midi.recording = False
    win.midi.down.clear()
    win.midi.sounding.clear()
    if getattr(win, "closing", False):
        return                  # Sona Studio is being closed: the engine was told to stop
    ui_plugins.looked_first(win)    # (it was looking for plugins for a window, perhaps: that is over)
    again = win.guard.gone(win.song, crash, lost_recording=lost)
    fact = win.guard.news[-1]
    # A recording from the microphone that was going: kept up to there if
    # its sound file can be, else lost; either way said last, in the one
    # sentence (ui_mic.py). After the plugin was switched off, so that
    # Control+Z first takes out the take, the last thing said. This also
    # ends a check of the microphone that was listening.
    mic_words = win.mic.engine_gone(mic_recording)
    if mic_words:
        win.guard.recording_words.append(mic_words)
    if win.guard.changed_song() or win.mic.rescued:
        win.refresh_tracks()
        if win.mic.rescued:
            win.select_track(win.track_index)
    else:
        win.update_status()
    for dialog in list(open_windows(win)):
        if hasattr(dialog, "engine_stopped"):
            dialog.engine_stopped(fact)
    if again and start(win):
        return                  # the words come when it is ready (ready_again)
    if again:
        win.guard.could_not_start()
    win.say(win.guard.said())


def ready_again(win):
    """An engine is ready, and the window gave it the song (and with the
    song everything else it sends each time). False if this is the first
    engine. For one that was started again: what was set for the session
    and is not part of the song (the click), and then the one sentence."""
    if not win.guard.restarting:
        return False
    if win.click:
        win.engine.send("click", on=True)
    # (The microphone: the chosen input and "Hear yourself" are not kept by
    # the engine; they go with each check and each recording
    # (recordings.load_choice), so nothing about them is sent again here.)
    win.update_status()
    win.say(win.guard.said())
    return True


def switch_on(win):
    """The track's menu: the instrument that crashed is tried again."""
    win.volume_changed()
    win.changed(guard.switch_on(win.song, win.track_index))
