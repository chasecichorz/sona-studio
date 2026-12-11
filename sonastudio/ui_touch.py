"""Sona Studio's Touch pads window (Control+Shift+D, Tools, Touch pads):
drum pads, the XY pad and the notes pad, played with the fingers on a
touchscreen (several at once), with the mouse, or with the keys. What is
played goes to the track you were on in Song; the XY pad moves the Touch
effects (engine/touchfx.h) of that track or of the whole song, or any two
settings chosen. Control+R records what is played into the track, and the
XY pad's moves as automation.

What is played and said is worked out in touchpads.py, which has no
window, so the tests can try it; this file is the window.
"""

import os
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Atk, GLib, Gdk, Gtk  # noqa: E402

from . import notes as note_words, parts, sounds, touchpads as T  # noqa: E402
from .ui_plugins import Window, run  # noqa: E402

FLUSH_MS = 20           # the XY pad's settings are sent at most this often
KEEP_ALIVE_S = 0.4      # while a finger rests, its place is written again (touch automation lets go after 1 s)
SYNC_EVERY_S = 0.25     # a setting with automation already: the song is sent again at most this often
# With SONA_STUDIO_DEBUG set, what is played is written on standard output
# (the touch test in the virtual machine reads it: checks/touch-test.py).
DEBUG = bool(os.environ.get("SONA_STUDIO_DEBUG"))


def from_touchscreen(event):
    """A mouse event made up from a finger (the finger was dealt with)."""
    try:
        if event.get_pointer_emulated():
            return True
    except AttributeError:
        pass
    dev = event.get_source_device()
    return dev is not None and dev.get_source() == Gdk.InputSource.TOUCHSCREEN


def pressure_of(event):
    """How hard a finger presses (0 to 1), if the touchscreen tells."""
    try:
        ok, value = event.get_axis(Gdk.AxisUse.PRESSURE)
    except (TypeError, AttributeError):
        return None
    return value if ok and value > 0 else None


class TouchUI:
    """The main window's side: the key, the menu command, and what is
    remembered between two visits (the effect, lifting, where)."""

    def __init__(self, win):
        self.win = win
        self.effect = "filter"
        self.lift = "return"
        self.whole_song = True
        self.window = None

    def window_key(self, key, lower, ctrl, shift, alt, typing):
        if ctrl and shift and not alt and lower == "d" and not typing:
            self.open()
            return True
        return False

    def open(self):
        win = self.win
        if self.window is not None:
            return
        if win.engine is None or not win.engine_ok:
            win.say("The sound engine is not running.")
            return
        win.midi.leave_mode(say=False)
        win.stop_audition()
        track = win.midi.ensure_track() if not win.song.tracks else win.current_track()

        dialog = TouchWindow(win, self, win.track_index if track is not None else None)
        self.window = dialog
        try:
            run(win, dialog)
        finally:
            self.window = None
            dialog.finish()


# ----- the pads -----

class PadView(Gtk.DrawingArea):
    """One pad, drawn; read by the screen reader as a button."""

    def __init__(self, surface, k):
        super().__init__()
        self.surface, self.k = surface, k
        self.set_can_focus(True)
        self.set_size_request(70, 60)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.BUTTON_MOTION_MASK | Gdk.EventMask.TOUCH_MASK
                        | Gdk.EventMask.FOCUS_CHANGE_MASK)
        acc = self.get_accessible()
        acc.set_role(Atk.Role.PUSH_BUTTON)
        self.connect("draw", self.on_draw)
        self.connect("touch-event", surface.on_touch)
        self.connect("button-press-event", surface.on_press)
        self.connect("button-release-event", surface.on_release)
        self.connect("motion-notify-event", surface.on_motion)
        self.connect("focus-in-event", lambda *_a: self.queue_draw())
        self.connect("focus-out-event", lambda *_a: self.queue_draw())
        self.name()

    def name(self):
        pitch, words = self.surface.pads[self.k]
        text = T.pad_words(self.k, words) if self.surface.numbered else words
        key = self.surface.keys[self.k] if self.k < len(self.surface.keys) else ""
        self.get_accessible().set_name(text)
        self.get_accessible().set_description(f"Key {key.upper()}" if key else "")
        self.text = text

    def on_draw(self, _w, cr):
        alloc = self.get_allocation()
        w, h = alloc.width, alloc.height
        lit = self.surface.lit.get(self.k, 0) > 0
        cr.set_source_rgb(0.95, 0.55, 0.1) if lit else cr.set_source_rgb(0.22, 0.24, 0.3)
        cr.rectangle(3, 3, w - 6, h - 6)
        cr.fill()
        if self.has_focus():
            cr.set_source_rgb(1, 0.85, 0.2)
            cr.set_line_width(5)
            cr.rectangle(5.5, 5.5, w - 11, h - 11)
            cr.stroke()
        cr.set_source_rgb(1, 1, 1)
        words = self.surface.pads[self.k][1].split(" (")[0]
        if self.surface.numbered:
            cr.set_font_size(11)
            cr.move_to(8, 18)
            cr.show_text(str(self.k + 1))
        size = max(9.0, min(16.0, h / 5))
        cr.set_font_size(size)
        ext = cr.text_extents(words)
        if ext.width > w - 10:          # smaller, to fit across the pad
            size = max(7.0, size * (w - 10) / ext.width)
            cr.set_font_size(size)
            ext = cr.text_extents(words)
        cr.move_to(max(4, (w - ext.width) / 2), h / 2 + ext.height / 2)
        cr.show_text(words)
        return False


class PadSurface:
    """A grid of pads that play notes: the drum pads, or the notes pad.
    Several fingers at once each play their own pad; with glide (the
    notes pad), a finger sliding on plays each pad it comes to."""

    def __init__(self, tw, pads, columns, rows, keys, glide=False, numbered=True):
        self.tw = tw
        self.pads, self.columns, self.rows, self.keys = pads, columns, rows, keys
        self.glide, self.numbered = glide, numbered
        self.lit = {}               # pad -> how many fingers or keys hold it
        self.held = {}              # finger (or "mouse", or a key) -> (pad, pitch)
        self.views = []             # (grid, [PadView])

    def build(self):
        grid = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, row_spacing=4, column_spacing=4)
        views = []
        for k in range(len(self.pads)):
            col, row = T.grid_place(k, self.columns, self.rows)
            v = PadView(self, k)
            grid.attach(v, col, row, 1, 1)
            views.append(v)
        self.views.append((grid, views))
        return grid

    def set_pads(self, pads):
        self.all_up()
        self.pads = pads
        for _grid, views in self.views:
            for v in views:
                v.name()
                v.queue_draw()

    def redraw(self, k):
        for _grid, views in self.views:
            if k < len(views):
                views[k].queue_draw()

    def pad_under(self, view, x, y):
        """The pad under a point given in a pad's own coordinates (a finger
        may have slid onto another pad)."""
        for grid, views in self.views:
            if view in views:
                got = view.translate_coordinates(grid, int(x), int(y))
                if got is None:
                    return view.k
                gx, gy = got
                for v in views:
                    a = v.get_allocation()
                    if a.x <= gx < a.x + a.width and a.y <= gy < a.y + a.height:
                        return v.k
                return None
        return view.k

    def strike(self, who, k, velocity):
        if k is None or not 0 <= k < len(self.pads):
            return
        pitch = self.pads[k][0]
        self.held[who] = (k, pitch)
        self.lit[k] = self.lit.get(k, 0) + 1
        self.redraw(k)
        self.tw.note_on(pitch, velocity)

    def let_go(self, who):
        got = self.held.pop(who, None)
        if got is None:
            return
        k, pitch = got
        self.lit[k] = max(0, self.lit.get(k, 0) - 1)
        self.redraw(k)
        self.tw.note_off(pitch)

    def all_up(self):
        for who in list(self.held):
            self.let_go(who)

    def where_velocity(self, view, y, pressure=None):
        h = max(1, view.get_allocated_height())
        return T.velocity_at(y / h, pressure)

    # fingers
    def on_touch(self, view, event):
        seq = event.get_event_sequence()
        who = ("finger", hash(seq))
        ok, x, y = event.get_coords()
        kind = event.type
        if kind == Gdk.EventType.TOUCH_BEGIN:
            self.strike(who, view.k, self.where_velocity(view, y, pressure_of(event)))
        elif kind == Gdk.EventType.TOUCH_UPDATE and self.glide and who in self.held:
            k = self.pad_under(view, x, y)
            if k is not None and k != self.held[who][0]:
                self.let_go(who)
                self.strike(who, k, T.velocity_at(0.4, pressure_of(event)))
        elif kind in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            self.let_go(who)
        return True

    # the mouse
    def on_press(self, view, event):
        if from_touchscreen(event) or event.button != 1 or event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        view.grab_focus()
        self.let_go("mouse")
        self.strike("mouse", view.k, self.where_velocity(view, event.y))
        return True

    def on_motion(self, view, event):
        if from_touchscreen(event) or not self.glide or "mouse" not in self.held:
            return False
        k = self.pad_under(view, event.x, event.y)
        if k is not None and k != self.held["mouse"][0]:
            self.let_go("mouse")
            self.strike("mouse", k, T.velocity_at(0.4))
        return True

    def on_release(self, _view, event):
        if from_touchscreen(event) or event.button != 1:
            return True
        self.let_go("mouse")
        return True

    # keys
    def key_down(self, key, velocity):
        k = T.key_pad(key, self.keys)
        if k is None or k >= len(self.pads):
            return False
        if ("key", key) not in self.held:          # (a key held repeats)
            self.strike(("key", key), k, velocity)
        return True

    def key_up(self, key):
        if ("key", key) in self.held:
            self.let_go(("key", key))
            return True
        return False

    def focused_pad(self):
        for _grid, views in self.views:
            for v in views:
                if v.has_focus():
                    return v.k
        return None


# ----- the XY pad -----

class XYView(Gtk.DrawingArea):
    def __init__(self, xy):
        super().__init__()
        self.xy = xy
        self.set_can_focus(True)
        self.set_size_request(260, 260)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.BUTTON_MOTION_MASK | Gdk.EventMask.TOUCH_MASK
                        | Gdk.EventMask.FOCUS_CHANGE_MASK)
        self.connect("draw", self.on_draw)
        self.connect("touch-event", xy.on_touch)
        self.connect("button-press-event", xy.on_press)
        self.connect("button-release-event", xy.on_release)
        self.connect("motion-notify-event", xy.on_motion)
        self.connect("focus-in-event", lambda *_a: self.queue_draw())
        self.connect("focus-out-event", lambda *_a: self.queue_draw())

    def square(self):
        a = self.get_allocation()
        side = min(a.width, a.height) - 8
        return (a.width - side) / 2, (a.height - side) / 2, side

    def on_draw(self, _w, cr):
        x0, y0, side = self.square()
        cr.set_source_rgb(0.12, 0.14, 0.2)
        cr.rectangle(x0, y0, side, side)
        cr.fill()
        cr.set_source_rgb(0.3, 0.32, 0.4)
        cr.set_line_width(1)
        for k in range(1, 4):
            cr.move_to(x0 + side * k / 4, y0)
            cr.line_to(x0 + side * k / 4, y0 + side)
            cr.move_to(x0, y0 + side * k / 4)
            cr.line_to(x0 + side, y0 + side * k / 4)
        cr.stroke()
        if self.has_focus():
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(3)
            cr.rectangle(x0 + 1.5, y0 + 1.5, side - 3, side - 3)
            cr.stroke()
        px, py = x0 + self.xy.x * side, y0 + (1 - self.xy.y) * side
        cr.set_source_rgb(0.95, 0.55, 0.1) if self.xy.down else cr.set_source_rgb(0.7, 0.7, 0.75)
        cr.arc(px, py, 12 if self.xy.down else 8, 0, 6.2832)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.set_font_size(13)
        cr.move_to(x0 + 8, y0 + side - 8)
        cr.show_text(self.xy.words())
        return False


class XYPad:
    """The XY pad: where the point is, what X and Y move, and sending it."""

    def __init__(self, tw):
        self.tw = tw
        self.win = tw.win
        self.views = []
        self.x, self.y = 1.0, 0.0
        self.down = False           # a finger, the mouse or an arrow key holds the point
        self.finger = None          # the finger that moves it
        self.arrows = set()         # arrow keys held
        self.axes = None            # [X axis, Y axis]: {"where", "target", "n", "id", "name", "touchfx", "param"}
        self.rest = (1.0, 0.0)
        self.ready = False          # the settings' numbers are known
        self.preparing = False
        self.dirty = False
        self.flush_timer = 0
        self.alive_timer = 0
        self.moved = False          # moved at all (for keeping the settings when holding)
        self.last_sync = 0.0
        self.custom = None          # [X, Y] chosen by hand: (where, param) each

    def build(self):
        v = XYView(self)
        self.views.append(v)
        self.name_views()
        return v

    # ----- what it moves -----
    def owner_index(self):
        return None if self.tw.ui.whole_song or self.tw.track_index is None else self.tw.track_index

    def effect_words(self):
        if self.custom:
            return f"{self.custom[0]['name']} and {self.custom[1]['name']}"
        return T.EFFECT_WORDS[self.tw.ui.effect]

    def name_views(self):
        where = sounds.owner_words(self.win.song, self.owner_index())
        if self.custom:
            text = f"XY pad: across {self.custom[0]['name']}, up {self.custom[1]['name']}"
        else:
            text = f"XY pad: {self.effect_words()}, on {where}"
        for v in self.views:
            v.get_accessible().set_name(text)
            v.get_accessible().set_description(
                "Arrow keys move the point while held; letting go is lifting the finger. Slash says where it is.")
            v.queue_draw()

    def words(self):
        if self.axes:
            return T.values_words(self.axes[0], self.axes[1], self.x, self.y)
        if self.custom:
            return T.values_words(self.custom[0], self.custom[1], self.x, self.y)
        xa, ya, _rest = T.effect_axes(self.tw.ui.effect)
        return T.values_words(xa, ya, self.x, self.y)

    def say_values(self):
        self.tw.say(self.words() + ".", log=False)

    def changed_choice(self):
        """The effect, where, or the settings chosen changed."""
        self.back_to_rest(send=True)
        self.axes = None
        self.ready = False
        if self.custom:
            self.rest = (self.custom[0]["value"], self.custom[1]["value"])
        else:
            self.rest = T.effect_axes(self.tw.ui.effect)[2]
        self.x, self.y = self.rest
        self.name_views()

    def prepare(self):
        """Before the first move: the Touch effects added where they are
        wanted (if not there yet), and the numbers of the two settings
        asked of the engine."""
        win = self.win
        if self.ready or self.preparing:
            return
        if win.engine is None or not win.engine_ok:
            self.tw.say("The sound engine is not running.")
            return
        if self.custom:
            self.axes = [dict(a) for a in self.custom]
            self.ready = True
            return
        index = self.owner_index()
        effect, words = T.ensure_touchfx(win.song, index)
        if words:
            win.volume_changed()
            win.changed(words + " The XY pad plays it.")
        target = {"effect": effect["uid"]}
        if index is not None:
            target["track"] = win.song.tracks[index]["id"]
        where = ("effect", index, effect["uid"])
        xa, ya, _rest = T.effect_axes(self.tw.ui.effect)
        self.preparing = True

        def got(msg):
            self.preparing = False
            if not msg.get("ok"):
                self.tw.say(msg.get("error", "The Touch effects could not be reached."))
                return
            by_id = {p.get("id"): p for p in msg.get("params", [])}
            axes = []
            for a in (xa, ya):
                p = by_id.get(a["param"])
                if p is None:
                    self.tw.say("The Touch effects in the sound engine are too old for this.")
                    return
                axes.append(dict(a, where=where, target=target, n=p["n"], id=p["id"],
                                 name=a["name"], pname=p.get("name", a["name"])))
            self.axes = axes
            self.ready = True
            self.dirty = True
            self.flush()
        win.engine.send("params", got, **target)

    # ----- moving -----
    def set_point(self, x, y):
        self.x, self.y = T.clamp(x), T.clamp(y)
        self.moved = True
        for v in self.views:
            v.queue_draw()
        self.prepare()
        self.dirty = True
        if not self.flush_timer:
            self.flush_timer = GLib.timeout_add(FLUSH_MS, self.flush)

    def press(self):
        self.down = True
        if not self.alive_timer:
            self.alive_timer = GLib.timeout_add(int(KEEP_ALIVE_S * 1000), self.keep_alive)
        for v in self.views:
            v.queue_draw()

    def lift(self):
        self.down = False
        self.finger = None
        if self.alive_timer:
            GLib.source_remove(self.alive_timer)
            self.alive_timer = 0
        if self.tw.ui.lift == "return":
            self.back_to_rest(send=True)
        for v in self.views:
            v.queue_draw()

    def back_to_rest(self, send=True):
        if (self.x, self.y) == tuple(self.rest):
            return
        self.x, self.y = self.rest
        if send and self.ready:
            self.dirty = True
            self.flush()

    def keep_alive(self):
        if not self.down:
            self.alive_timer = 0
            return False
        self.dirty = True
        self.flush()
        return True

    def flush(self):
        self.flush_timer = 0
        if not self.dirty or not self.ready or not self.axes:
            return False
        self.dirty = False
        win = self.win
        if win.engine is None or not win.engine_ok:
            return False
        recording = win.mix.recording()
        need_sync = False
        if DEBUG:
            print(f"xy {self.x:.3f} {self.y:.3f}", flush=True)
        for axis, value in zip(self.axes, (self.x, self.y)):
            win.engine.send("param", None, n=axis["n"], value=float(value), **axis["target"])
            if recording:
                from . import automation
                owner, wanted = win.mix.param_lane(axis["where"], {"id": axis["id"], "name": axis.get("pname")
                                                                   or axis["name"]})
                if wanted is None:
                    continue
                win.mix.recorder.touch(win.song, owner, wanted, win.mix.beat_now(), float(value), time.monotonic())
                lane = automation.find(win.song, owner, wanted)
                need_sync = need_sync or bool(lane and lane.get("points"))
        if need_sync and time.monotonic() - self.last_sync >= SYNC_EVERY_S:
            self.last_sync = time.monotonic()
            win.sync()
        return False

    def keep_settings(self):
        """Holding: what the pad was left at is kept with the song."""
        win = self.win
        if not self.moved or not self.axes or win.engine is None or not win.engine_ok:
            return
        if (self.x, self.y) == tuple(self.rest):
            return
        done = set()
        for axis in self.axes:
            key = tuple(axis["where"])
            if key in done:
                continue
            done.add(key)

            def keep(st, where=axis["where"]):
                if st.get("ok") and st.get("state"):
                    said = sounds.keep_state(win.song, where, st["state"])
                    if said:
                        win.changed(said)
            win.engine.send("plugin_state", keep, **axis["target"])

    # ----- fingers, mouse, keys -----
    def point_of(self, view, px, py):
        x0, y0, side = view.square()
        return T.point_from(px - x0, py - y0, side, side)

    def on_touch(self, view, event):
        seq = hash(event.get_event_sequence())
        ok, px, py = event.get_coords()
        kind = event.type
        if kind == Gdk.EventType.TOUCH_BEGIN:
            if self.finger is not None and self.finger != seq:
                self.say_values()          # a second finger: a tap that asks where the point is
                return True
            self.finger = seq
            view.grab_focus()
            self.press()
            self.set_point(*self.point_of(view, px, py))
        elif kind == Gdk.EventType.TOUCH_UPDATE and seq == self.finger:
            self.set_point(*self.point_of(view, px, py))
        elif kind in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL) and seq == self.finger:
            self.lift()
        return True

    def on_press(self, view, event):
        if from_touchscreen(event) or event.button != 1 or event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        view.grab_focus()
        self.finger = "mouse"
        self.press()
        self.set_point(*self.point_of(view, event.x, event.y))
        return True

    def on_motion(self, view, event):
        if from_touchscreen(event) or self.finger != "mouse":
            return False
        self.set_point(*self.point_of(view, event.x, event.y))
        return True

    def on_release(self, _view, event):
        if from_touchscreen(event) or event.button != 1 or self.finger != "mouse":
            return True
        self.lift()
        return True

    def arrow_down(self, key, shift, ctrl):
        self.arrows.add(key)
        if not self.down:
            self.finger = "keys"
            self.press()
        self.set_point(*T.key_move(self.x, self.y, key, shift, ctrl))

    def arrow_up(self, key):
        if key not in self.arrows:
            return False
        self.arrows.discard(key)
        if not self.arrows and self.finger == "keys":
            self.lift()
        return True

    def focused(self):
        return any(v.has_focus() for v in self.views)


# ----- the window -----

ARROWS = ("Left", "Right", "Up", "Down", "KP_Left", "KP_Right", "KP_Up", "KP_Down")


class TouchWindow(Window):
    KEYS = T.HELP

    def __init__(self, win, ui, track_index):
        super().__init__(win, "Touch pads", 980, 640)
        self.ui = ui
        self.track_index = track_index
        self.level = note_words.DEFAULT_LEVEL + 1      # "loud": pads are struck
        self.recording = False
        self.armed_here = False
        self.notes_octave = 4
        self.down = set()           # notes held, as sent to the engine (pitch -> count)
        self.counts = {}
        self.pending = {}           # settings chosen for X and Y, while the other is still to come
        track = self.track()
        if track is not None:
            self.set_title(f"Touch pads: {track['name']}")
        song = win.song
        self.drums = PadSurface(self, T.pads_for(song, track), T.COLUMNS, T.ROWS, T.DRUM_KEYS)
        self.notes = PadSurface(self, T.notes_pad(song, self.notes_octave), T.NOTE_COLUMNS, 2, T.NOTE_KEYS,
                                glide=True, numbered=False)
        self.xy = XYPad(self)

        self.book = Gtk.Notebook()
        self.book.get_accessible().set_name("Touch pads")
        self.book.set_scrollable(False)
        self.pages = []
        self.add_page("_Drum pads", self.drums.build(), "drums")
        self.add_page("_XY pad", self.xy.build(), "xy")
        self.add_page("_Notes pad", self.notes.build(), "notes")
        both = Gtk.Box(spacing=12)
        both.pack_start(self.drums.build(), True, True, 0)
        both.pack_start(self.xy.build(), True, True, 0)
        self.add_page("_Both: pads and XY pad", both, "both")
        self.book.connect("switch-page", self.on_page)
        self.box.pack_start(self.book, True, True, 0)

        # The XY pad's choices, and recording.
        row = Gtk.Box(spacing=8)
        self.effect_combo = self.combo(row, "_Effect:", "Effect",
                                       [(e, w) for e, w in T.EFFECT_WORDS.items()] + [("custom", "Settings you choose")],
                                       ui.effect, self.on_effect)
        self.x_button = self.button("Choose _across (X)...", lambda: self.choose_axis(0))
        self.y_button = self.button("Choose u_p (Y)...", lambda: self.choose_axis(1))
        row.pack_start(self.x_button, False, False, 0)
        row.pack_start(self.y_button, False, False, 0)
        self.lift_combo = self.combo(row, "_Lifting the finger:", "Lifting the finger",
                                     [("return", "goes back to the start"), ("hold", "holds")], ui.lift, self.on_lift)
        self.on_combo = self.combo(row, "_On:", "The XY pad works on",
                                   [("song", "the whole song"), ("track", "this track")],
                                   "song" if ui.whole_song or track_index is None else "track", self.on_where)
        self.box.pack_start(row, False, False, 0)
        row2 = Gtk.Box(spacing=8)
        self.record_button = self.button("_Record", self.toggle_record)
        self.close_button = self.button("_Close", lambda: self.response(Gtk.ResponseType.CLOSE))
        row2.pack_start(self.record_button, False, False, 0)
        row2.pack_end(self.close_button, False, False, 0)
        self.box.pack_start(row2, False, False, 0)
        self.name_axis_buttons()
        self.xy.changed_choice()
        self.stops = [self.book, self.effect_combo, self.x_button, self.y_button, self.lift_combo, self.on_combo,
                      self.record_button, self.close_button]
        self.connect("key-release-event", self.on_key_release)
        self.connect("focus-out-event", lambda *_a: self.all_up())
        self.fullscreened = False
        GLib.idle_add(self.first_focus)
        what = "a drum track" if track and parts.is_drums(track["sound"]) else (track["name"] if track else "no track")
        self.say(f"Touch pads, playing {what}. Drum pads. F1 says the keys.", log=False)

    # ----- building -----
    def add_page(self, title, child, pid):
        lab = Gtk.Label.new_with_mnemonic(title)
        frame = Gtk.Box()
        frame.set_border_width(6)
        frame.pack_start(child, True, True, 0)
        self.book.append_page(frame, lab)
        self.pages.append(pid)

    def combo(self, row, label, name, choices, active, changed):
        lab = Gtk.Label.new_with_mnemonic(label)
        c = Gtk.ComboBoxText()
        for cid, words in choices:
            c.append(cid, words)
        c.set_active_id(active)
        c.get_accessible().set_name(name)
        lab.set_mnemonic_widget(c)
        c.connect("changed", lambda combo: changed(combo.get_active_id()))

        def name_button(*_a):
            # The button inside the drop-down is what takes the focus: it
            # gets the name and what is chosen, so the screen reader says both.
            found = []

            def look(w):
                if isinstance(w, Gtk.ToggleButton):
                    found.append(w)
                elif isinstance(w, Gtk.Container):
                    w.forall(look)
            c.forall(look)
            for b in found:
                b.get_accessible().set_name(f"{name}: {c.get_active_text()}")
        c.connect("realize", name_button)
        c.connect("changed", name_button)
        row.pack_start(lab, False, False, 0)
        row.pack_start(c, False, False, 0)
        return c

    def first_focus(self):
        self.focus_page()
        return False

    def page(self):
        n = self.book.get_current_page()
        return self.pages[n] if 0 <= n < len(self.pages) else "drums"

    def focus_page(self):
        pid = self.page()
        if pid == "xy":
            self.xy.views[0].grab_focus()
        elif pid == "notes":
            self.notes.views[0][1][0].grab_focus()
        elif pid == "both":
            self.drums.views[1][1][0].grab_focus()
        else:
            self.drums.views[0][1][0].grab_focus()

    def on_page(self, _book, _child, n):
        self.all_up()
        GLib.idle_add(self.first_focus)

    def track(self):
        if self.track_index is None or not 0 <= self.track_index < len(self.win.song.tracks):
            return None
        return self.win.song.tracks[self.track_index]

    # ----- notes -----
    def can_play(self):
        track = self.track()
        if track is None:
            return False
        return parts.has_instrument(track["sound"])

    def note_on(self, pitch, velocity):
        win = self.win
        if not self.can_play():
            track = self.track()
            self.say(win.midi.no_instrument_words(track) if track else "The song has no track to play.", log=False)
            return
        if win.engine is None or not win.engine_ok:
            return
        if self.counts.get(pitch, 0) > 0:
            win.engine.send("note", None, on=False, pitch=pitch)     # struck again while held
        self.counts[pitch] = self.counts.get(pitch, 0) + 1
        win.engine.send("note", None, on=True, pitch=pitch, velocity=int(velocity))
        win.midi.heard(True, pitch)
        if DEBUG:
            print(f"pad on {pitch} {int(velocity)}", flush=True)

    def note_off(self, pitch):
        win = self.win
        n = self.counts.get(pitch, 0)
        if n <= 0:
            return
        self.counts[pitch] = n - 1
        if n - 1 == 0 and win.engine is not None and win.engine_ok:
            win.engine.send("note", None, on=False, pitch=pitch)
            win.midi.heard(False, pitch)
            if DEBUG:
                print(f"pad off {pitch}", flush=True)

    def all_up(self):
        self.drums.all_up()
        self.notes.all_up()
        if self.xy.down:
            self.xy.arrows.clear()
            self.xy.lift()
        return False

    def key_velocity(self):
        return note_words.LEVELS[self.level][1]

    # ----- the XY pad's choices -----
    def on_effect(self, eid):
        if eid == "custom":
            if not self.xy.custom:
                self.say("Choose X and Choose Y pick the two settings.", log=False)
                self.choose_axis(0)
            return
        self.xy.custom = None
        self.ui.effect = eid
        self.xy.changed_choice()
        self.name_axis_buttons()
        self.say(f"{T.EFFECT_WORDS[eid]}: {self.xy.words()}.", log=False)

    def on_lift(self, lid):
        self.ui.lift = lid
        if lid == "return" and not self.xy.down:
            self.xy.back_to_rest()
            self.xy.name_views()

    def on_where(self, wid):
        if wid == "track" and self.track_index is None:
            self.say("The song has no track yet: the XY pad works on the whole song.", log=False)
            self.on_combo.set_active_id("song")
            return
        self.ui.whole_song = wid == "song"
        if not self.xy.custom:
            self.xy.changed_choice()

    def name_axis_buttons(self):
        c = self.xy.custom
        self.x_button.get_accessible().set_name(f"Choose across (X): {c[0]['name']}" if c else "Choose across (X)")
        self.y_button.get_accessible().set_name(f"Choose up (Y): {c[1]['name']}" if c else "Choose up (Y)")

    def choose_axis(self, which):
        """Any setting of the track's sound, of its effects or of the whole
        song's effects, for X or for Y."""
        win = self.win
        if win.engine is None or not win.engine_ok:
            self.say("The sound engine is not running.")
            return
        places = []
        track = self.track()
        if track is not None and parts.has_instrument(track["sound"]) and sounds.family(track["sound"]) != "bus":
            places.append((("track", self.track_index), {"track": track["id"]}, sounds.plugin_of(track)))
        for index in ([self.track_index] if track is not None else []) + [None]:
            for e in sounds.effects_of(win.song, index):
                target = {"effect": e["uid"]}
                if index is not None:
                    target["track"] = win.song.tracks[index]["id"]
                places.append((("effect", index, e["uid"]), target,
                               f"{e['name']} on {sounds.owner_words(win.song, index)}"))
        if not places:
            self.say("This track has no sound or effects with settings. Add an effect first (E in Song).")
            return
        found = []
        left = [len(places)]

        def got(msg, where, target, owner):
            if msg.get("ok"):
                for p in msg.get("params", []):
                    found.append((where, target, owner, p))
            left[0] -= 1
            if left[0] == 0:
                self.pick_setting(which, found)
        for where, target, owner in places:
            win.engine.send("params", lambda m, w=where, t=target, o=owner: got(m, w, t, o), **target)

    def pick_setting(self, which, found):
        from .ui_plugins import choose
        if not found:
            self.say("No settings were found.")
            return
        choices = [(i, f"{p.get('name', '')}: {p.get('text', '')}, {owner}") for i, (_w, _t, owner, p) in enumerate(found)]
        picked = choose(self.win, self, f"A setting for {'X, across' if which == 0 else 'Y, up'}",
                        "Settings", choices, ok="Choose")
        if picked is None:
            self.pending = {}
            if not self.xy.custom:
                self.effect_combo.set_active_id(self.ui.effect)
            return
        where, target, owner, p = found[picked]
        axis = {"where": where, "target": target, "n": p["n"], "id": p.get("id", ""), "name": p.get("name", "setting"),
                "pname": p.get("name", ""), "touchfx": False, "value": float(p.get("value", 0.0))}
        self.pending[which] = axis
        other = 1 - which
        if other not in self.pending:
            if self.xy.custom:
                self.pending[other] = self.xy.custom[other]
            else:
                self.say(f"{'X' if which == 0 else 'Y'}: {axis['name']}, of {owner}. Now the setting for "
                         f"{'Y' if which == 0 else 'X'}.", log=False)
                self.choose_axis(other)
                return
        self.xy.custom = [self.pending[0], self.pending[1]]
        self.pending = {}
        if self.effect_combo.get_active_id() != "custom":
            self.effect_combo.set_active_id("custom")
        self.xy.changed_choice()
        self.name_axis_buttons()
        self.say(f"{'X' if which == 0 else 'Y'}: {axis['name']}, of {owner}. {self.xy.effect_words()} on the XY pad.")

    # ----- recording -----
    def toggle_record(self):
        win = self.win
        if self.recording:
            self.stop_record()
            return
        if not self.can_play():
            track = self.track()
            self.say(win.midi.no_instrument_words(track) if track else "The song has no track to record on.")
            return
        self.all_up()
        if not win.mix.recorder.armed:
            win.mix.recorder.armed = True
            self.armed_here = True
        win.midi.on_stop = self.recording_stopped
        win.midi.start_recording()
        if not win.midi.recording:
            win.midi.on_stop = None
            self.disarm()
            return
        self.recording = True
        win.mix.play_started(win.midi.record_from)
        self.record_button.set_label("Stop _recording")

    def stop_record(self):
        self.all_up()
        self.win.midi.stop_recording()

    def recording_stopped(self):
        """From MidiUI.stop_recording, however it stopped: the XY pad's moves
        become automation."""
        win = self.win
        self.recording = False
        self.all_up()
        if win.mix.recorder.recording():
            win.mix.stopped(win.mix.beat_now())
        self.disarm()
        self.record_button.set_label("_Record")

    def disarm(self):
        if self.armed_here:
            self.win.mix.recorder.armed = False
            self.win.mix.recorder.started = None
            self.armed_here = False

    # ----- keys -----
    def on_surface(self):
        """The focus is on a pad, the XY pad or a page's tab (not on a
        button or a drop-down, where Space and Enter are their own)."""
        w = self.get_focus()
        return w is None or isinstance(w, (PadView, XYView, Gtk.Notebook))

    def on_key(self, key, ctrl, shift, alt, typing):
        lower = key.lower() if len(key) == 1 else key
        if alt and not ctrl and lower in ("d", "x", "n", "b"):
            # The pages' own keys, which also bring the focus back to the
            # page when it is already showing.
            n = self.pages.index({"d": "drums", "x": "xy", "n": "notes", "b": "both"}[lower])
            if self.book.get_current_page() == n:
                self.focus_page()
            else:
                self.book.set_current_page(n)
            return True
        if alt:
            return False
        if ctrl and lower == "r":
            self.toggle_record()
            return True
        if ctrl:
            return False
        if key == "Escape":
            self.response(Gtk.ResponseType.CLOSE)
            return True
        if key == "space" and self.on_surface():
            if self.recording:
                self.stop_record()
            else:
                self.play_or_stop()
            return True
        if key == "F11":
            if self.fullscreened:
                self.unfullscreen()
            else:
                self.fullscreen()
            self.fullscreened = not self.fullscreened
            self.say("Filling the screen." if self.fullscreened else "Not filling the screen.", log=False)
            return True
        if key == "slash":
            self.xy.say_values()
            return True
        pid = self.page()
        if key in ARROWS and pid in ("xy", "both") and self.xy.focused():
            self.xy.arrow_down(key.replace("KP_", ""), shift, False)
            return True
        if lower in ("comma", "period"):
            level = self.level + (1 if lower == "period" else -1)
            if 0 <= level < len(note_words.LEVELS):
                self.level = level
            self.say(note_words.LEVELS[self.level][0].capitalize() + ".", log=False)
            return True
        if key in ("Return", "KP_Enter"):
            surface = self.notes if pid == "notes" else self.drums
            k = surface.focused_pad()
            if k is not None:
                pitch = surface.pads[k][0]
                if self.can_play() and self.win.engine is not None:
                    self.win.engine.send("note", None, on=True, pitch=pitch, velocity=self.key_velocity(), ms=300)
                return True
            return False
        if pid == "notes":
            if lower in ("z", "x"):
                octave = self.notes_octave + (1 if lower == "x" else -1)
                if 1 <= octave <= 7:
                    self.notes_octave = octave
                    self.notes.set_pads(T.notes_pad(self.win.song, octave))
                    self.say(f"Notes from {self.notes.pads[0][1]}.", log=False)
                return True
            return self.notes.key_down(lower, self.key_velocity())
        if pid in ("drums", "both"):
            return self.drums.key_down(lower, self.key_velocity())
        return False

    def on_key_release(self, _w, event):
        key = Gdk.keyval_name(event.keyval) or ""
        lower = key.lower() if len(key) == 1 else key
        if key in ARROWS:
            return self.xy.arrow_up(key.replace("KP_", ""))
        return self.drums.key_up(lower) or self.notes.key_up(lower)

    # ----- closing -----
    def finish(self):
        win = self.win
        if self.recording:
            win.midi.stop_recording()
        self.all_up()
        if win.engine is not None and win.engine_ok:
            win.engine.send("notes_off")
        if self.ui.lift == "hold":
            self.xy.keep_settings()
        else:
            self.xy.back_to_rest()
        if self.xy.flush_timer:
            GLib.source_remove(self.xy.flush_timer)
            self.xy.flush_timer = 0
        self.xy.flush()
        self.disarm()
