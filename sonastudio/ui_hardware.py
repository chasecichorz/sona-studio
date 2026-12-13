"""The window's side of hardware MIDI output and MIDI clock (ui_hardware.py).

Two calm, keyboard-first list windows:
- Track MIDI output (Shift+O in Song, Track menu, track's context menu):
  route a track's notes and live playing to a hardware synth or drum
  machine, choose its MIDI channel (1 to 16), optional program and bank,
  and whether the track's own software sound also plays.
- MIDI clock (Tools menu): choose which MIDI outputs receive 24 PPQN
  MIDI clock, and whether Start, Stop and Continue are sent.

Plus MIDI panic (All Notes Off) in Tools and inside both windows.
"""

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import a11y, hardware, mixing  # noqa: E402

TRACK_OUT_KEYS = """MIDI output to hardware.
Up and Down          move through the settings
Left and Right       change the chosen setting
Page Up, Page Down   bigger step on channel, program or bank
Home and End         first or last value
Space or Enter       toggle a switch, choose a port, or send All Notes Off
Backspace            turn off or clear the chosen setting
F5                   look again for MIDI outputs
Escape               close"""

CLOCK_KEYS = """MIDI clock to hardware.
Up and Down          move through the MIDI outputs and choices
Space or Enter       turn MIDI clock on or off for a port, or toggle Start and Stop
F5                   look again for MIDI outputs
Escape               close"""


def _set_name(widget, name):
    widget.get_accessible().set_name(name)


def _row_label(text):
    row = Gtk.ListBoxRow()
    label = Gtk.Label(label=text, xalign=0)
    label.set_margin_top(4)
    label.set_margin_bottom(4)
    label.set_margin_start(8)
    label.set_margin_end(8)
    row.add(label)
    _set_name(row, text)
    row.show_all()
    return row


class HardwareUI:
    def __init__(self, win):
        self.win = win
        self.outputs = []       # connected MIDI output port names

    def engine(self):
        win = self.win
        engine = getattr(win, "engine", None)
        return engine if engine is not None and win.engine_ok else None

    def refresh_outputs(self, done=None):
        eng = self.engine()
        if eng is None:
            if done:
                done(list(self.outputs))
            return

        def got(msg):
            if msg.get("ok"):
                self.outputs = list(msg.get("outputs") or [])
            if done:
                done(list(self.outputs))

        eng.send("midi_outputs", got)

    def on_event(self, msg):
        if msg.get("event") == "midi_outputs":
            old = set(self.outputs)
            new = list(msg.get("outputs") or [])
            self.outputs = new
            added = [p for p in new if p not in old]
            removed = [p for p in old if p not in new]
            if added:
                self.win.say("MIDI output connected: " + ", ".join(added) + ".")
            elif removed:
                self.win.say("MIDI output disconnected: " + ", ".join(removed) + ".")
            return True
        return False

    def sync_clock(self):
        eng = self.engine()
        if eng is None:
            return
        clk = hardware.to_engine_clock(self.win.song)
        eng.send("midi_clock", lambda _m: None, ports=clk["ports"], transport=clk["transport"])

    def panic(self):
        eng = self.engine()
        if eng is None:
            self.win.say("The sound engine is not running.")
            return
        eng.send("midi_panic", lambda _m: self.win.say("Sent All Notes Off to hardware MIDI outputs."))

    def open_track_midi_out(self):
        win = self.win
        index = win.track_index if win.song.tracks else None
        if index is None or index < 0 or index >= len(win.song.tracks):
            win.say("There is no track.")
            return
        track = win.song.tracks[index]
        if mixing.is_bus(track):
            win.say("A bus does not have MIDI output.")
            return

        def open_with(outputs):
            dlg = TrackMidiOutDialog(self, index, outputs)
            dlg.run()
            dlg.destroy()

        self.refresh_outputs(open_with)

    def open_midi_clock(self):
        def open_with(outputs):
            dlg = MidiClockDialog(self, outputs)
            dlg.run()
            dlg.destroy()

        self.refresh_outputs(open_with)


class TrackMidiOutDialog(Gtk.Dialog):
    """Accessible list dialog for one track's hardware MIDI output."""

    FIELDS = ("port", "channel", "program", "bank", "own_sound", "panic")

    def __init__(self, ui, track_index, outputs):
        win = ui.win
        track = win.song.tracks[track_index]
        title = f"MIDI output for {win.song.track_words(track)}"
        super().__init__(title=title, transient_for=win, modal=True)
        self.ui = ui
        self.win = win
        self.track_index = track_index
        self.outputs = list(outputs)
        self.set_default_size(520, 320)

        self.add_button("Close", Gtk.ResponseType.CLOSE)
        box = self.get_content_area()
        box.set_spacing(8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)

        hint = Gtk.Label(
            label="Up and Down choose a setting. Left and Right change it. F5 looks again for MIDI outputs. F1 for keys.",
            xalign=0,
        )
        hint.set_line_wrap(True)
        box.pack_start(hint, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = a11y.own_letter_keys(Gtk.ListBox())
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        _set_name(self.listbox, "MIDI output settings")
        scroller.add(self.listbox)
        box.pack_start(scroller, True, True, 0)

        self.listbox.connect("key-press-event", self.on_key)
        self.listbox.connect("row-activated", self.on_activate)
        self.connect("key-press-event", self.on_dialog_key)

        self.rebuild(select=0)
        self.show_all()
        row = self.listbox.get_row_at_index(0)
        if row is not None:
            row.grab_focus()
        self.win.say(title + ".")

    def _spec(self):
        track = self.win.song.tracks[self.track_index]
        return hardware.normalize_midi_out(track.get("midi_out"))

    def _port_choices(self):
        choices = [""] + list(self.outputs)
        spec = self._spec()
        if spec and spec["port"] not in choices:
            choices.append(spec["port"])
        return choices

    def _line_text(self, field):
        spec = self._spec()
        if field == "port":
            if spec is None:
                if not self.outputs:
                    return "MIDI output port: None (no MIDI outputs connected)"
                return "MIDI output port: None"
            suffix = "" if spec["port"] in self.outputs else " (not connected)"
            return f"MIDI output port: {spec['port']}{suffix}"
        if field == "channel":
            ch = spec["channel"] if spec else 1
            return f"MIDI channel: {ch}"
        if field == "program":
            prog = spec.get("program") if spec else None
            return f"Program: {hardware.program_words(prog)}"
        if field == "bank":
            bnk = spec.get("bank") if spec else None
            return f"Bank: {'None' if bnk is None else bnk}"
        if field == "own_sound":
            on = (not spec["mute_internal"]) if spec else False
            return f"Play this track's own sound too: {'on' if on else 'off'}"
        return "Send All Notes Off now"

    def rebuild(self, select=None):
        if select is None:
            r = self.listbox.get_selected_row()
            select = r.get_index() if r is not None else 0
        for child in list(self.listbox.get_children()):
            self.listbox.remove(child)
        for field in self.FIELDS:
            self.listbox.add(_row_label(self._line_text(field)))
        idx = max(0, min(len(self.FIELDS) - 1, select))
        row = self.listbox.get_row_at_index(idx)
        if row is not None:
            self.listbox.select_row(row)
            row.grab_focus()

    def _apply(self, new_spec):
        words = hardware.set_track_midi_out(self.win.song, self.track_index, new_spec)
        self.win.changed(words)
        self.rebuild()

    def _step(self, field, delta):
        spec = self._spec()
        if field == "port":
            choices = self._port_choices()
            if len(choices) <= 1:
                self.win.say("No MIDI outputs are connected.")
                return
            cur = spec["port"] if spec else ""
            idx = choices.index(cur) if cur in choices else 0
            nxt = choices[(idx + delta) % len(choices)]
            if not nxt:
                self._apply(None)
            else:
                updated = dict(spec) if spec else {"channel": 1, "mute_internal": True}
                updated["port"] = nxt
                self._apply(updated)
            return

        if spec is None:
            self.win.say("Choose a MIDI output port first.")
            return

        updated = dict(spec)
        if field == "channel":
            updated["channel"] = max(1, min(16, spec["channel"] + delta))
        elif field == "program":
            cur = spec.get("program")
            if cur is None:
                nxt = 0 if delta > 0 else 127
            else:
                nxt = cur + delta
                if nxt < 0:
                    nxt = None
                elif nxt > 127:
                    nxt = 127
            if nxt is None:
                updated.pop("program", None)
            else:
                updated["program"] = nxt
        elif field == "bank":
            cur = spec.get("bank")
            if cur is None:
                nxt = 0 if delta > 0 else None
            else:
                nxt = cur + delta
                if nxt < 0:
                    nxt = None
                elif nxt > 16383:
                    nxt = 16383
            if nxt is None:
                updated.pop("bank", None)
            else:
                updated["bank"] = nxt
        elif field == "own_sound":
            updated["mute_internal"] = not spec["mute_internal"]
        elif field == "panic":
            self.ui.panic()
            return
        self._apply(updated)

    def _reset_field(self, field):
        spec = self._spec()
        if field == "port":
            self._apply(None)
            return
        if spec is None:
            return
        updated = dict(spec)
        if field == "channel":
            updated["channel"] = 1
        elif field == "program":
            updated.pop("program", None)
        elif field == "bank":
            updated.pop("bank", None)
        elif field == "own_sound":
            updated["mute_internal"] = True
        else:
            return
        self._apply(updated)

    def on_activate(self, _box, row):
        idx = row.get_index()
        if 0 <= idx < len(self.FIELDS):
            field = self.FIELDS[idx]
            if field == "panic":
                self.ui.panic()
            else:
                self._step(field, 1)

    def on_dialog_key(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            self.response(Gtk.ResponseType.CLOSE)
            return True
        if event.keyval == Gdk.KEY_F1:
            self.win.say(TRACK_OUT_KEYS)
            return True
        if event.keyval == Gdk.KEY_F5:
            def got(outputs):
                self.outputs = list(outputs)
                self.rebuild()
                if outputs:
                    self.win.say(f"MIDI outputs: {', '.join(outputs)}.")
                else:
                    self.win.say("No MIDI outputs are connected.")
            self.ui.refresh_outputs(got)
            return True
        return False

    def on_key(self, _widget, event):
        row = self.listbox.get_selected_row()
        if row is None:
            return False
        idx = row.get_index()
        if idx < 0 or idx >= len(self.FIELDS):
            return False
        field = self.FIELDS[idx]
        kv = event.keyval
        if kv == Gdk.KEY_Right:
            self._step(field, 1)
            return True
        if kv == Gdk.KEY_Left:
            self._step(field, -1)
            return True
        if kv == Gdk.KEY_Page_Up:
            step = 4 if field == "channel" else (10 if field == "program" else 100)
            self._step(field, step)
            return True
        if kv == Gdk.KEY_Page_Down:
            step = 4 if field == "channel" else (10 if field == "program" else 100)
            self._step(field, -step)
            return True
        if kv == Gdk.KEY_space:
            if field == "panic":
                self.ui.panic()
            else:
                self._step(field, 1)
            return True
        if kv == Gdk.KEY_BackSpace:
            self._reset_field(field)
            return True
        return False


class MidiClockDialog(Gtk.Dialog):
    """Accessible list dialog for MIDI clock to external hardware."""

    def __init__(self, ui, outputs):
        win = ui.win
        super().__init__(title="MIDI clock to hardware", transient_for=win, modal=True)
        self.ui = ui
        self.win = win
        self.outputs = list(outputs)
        self.items = []         # list of ("port", name) | ("transport", None) | ("panic", None)
        self.set_default_size(520, 320)

        self.add_button("Close", Gtk.ResponseType.CLOSE)
        box = self.get_content_area()
        box.set_spacing(8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)

        hint = Gtk.Label(
            label="Space or Enter turns MIDI clock on or off for a port. F5 looks again for MIDI outputs. F1 for keys.",
            xalign=0,
        )
        hint.set_line_wrap(True)
        box.pack_start(hint, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = a11y.own_letter_keys(Gtk.ListBox())
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        _set_name(self.listbox, "MIDI clock outputs")
        scroller.add(self.listbox)
        box.pack_start(scroller, True, True, 0)

        self.listbox.connect("key-press-event", self.on_key)
        self.listbox.connect("row-activated", self.on_activate)
        self.connect("key-press-event", self.on_dialog_key)

        self.rebuild(select=0)
        self.show_all()
        row = self.listbox.get_row_at_index(0)
        if row is not None:
            row.grab_focus()
        self.win.say("MIDI clock to hardware.")

    def rebuild(self, select=None):
        if select is None:
            r = self.listbox.get_selected_row()
            select = r.get_index() if r is not None else 0
        for child in list(self.listbox.get_children()):
            self.listbox.remove(child)

        clk = hardware.normalize_clock(self.win.song.midi_clock)
        enabled = set(clk["ports"])
        all_ports = list(self.outputs)
        for p in clk["ports"]:
            if p not in all_ports:
                all_ports.append(p)

        self.items = []
        if not all_ports:
            self.items.append(("none", None))
            self.listbox.add(_row_label("No MIDI outputs are connected"))
        else:
            for p in all_ports:
                self.items.append(("port", p))
                state = "MIDI clock on" if p in enabled else "off"
                missing = "" if p in self.outputs else " (not connected)"
                self.listbox.add(_row_label(f"{p}{missing}: {state}"))

        self.items.append(("transport", None))
        tr = "on" if clk["transport"] else "off"
        self.listbox.add(_row_label(f"Send Start, Stop and Continue: {tr}"))

        self.items.append(("panic", None))
        self.listbox.add(_row_label("Send All Notes Off (MIDI panic)"))

        idx = max(0, min(len(self.items) - 1, select))
        row = self.listbox.get_row_at_index(idx)
        if row is not None:
            self.listbox.select_row(row)
            row.grab_focus()

    def _activate_index(self, idx):
        if idx < 0 or idx >= len(self.items):
            return
        kind, value = self.items[idx]
        if kind == "none":
            self.win.say("No MIDI outputs are connected. Connect a hardware synth or drum machine and press F5.")
            return
        if kind == "port":
            words = hardware.toggle_clock_port(self.win.song, value)
            hardware.save_clock_prefs(self.win.song.midi_clock)
            self.ui.sync_clock()
            self.rebuild(select=idx)
            self.win.say(words)
        elif kind == "transport":
            words = hardware.toggle_clock_transport(self.win.song)
            hardware.save_clock_prefs(self.win.song.midi_clock)
            self.ui.sync_clock()
            self.rebuild(select=idx)
            self.win.say(words)
        elif kind == "panic":
            self.ui.panic()

    def on_activate(self, _box, row):
        self._activate_index(row.get_index())

    def on_dialog_key(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            self.response(Gtk.ResponseType.CLOSE)
            return True
        if event.keyval == Gdk.KEY_F1:
            self.win.say(CLOCK_KEYS)
            return True
        if event.keyval == Gdk.KEY_F5:
            def got(outputs):
                self.outputs = list(outputs)
                self.rebuild()
                if outputs:
                    self.win.say(f"MIDI outputs: {', '.join(outputs)}.")
                else:
                    self.win.say("No MIDI outputs are connected.")
            self.ui.refresh_outputs(got)
            return True
        return False

    def on_key(self, _widget, event):
        row = self.listbox.get_selected_row()
        if row is None:
            return False
        if event.keyval in (Gdk.KEY_space, Gdk.KEY_Left, Gdk.KEY_Right):
            self._activate_index(row.get_index())
            return True
        return False
