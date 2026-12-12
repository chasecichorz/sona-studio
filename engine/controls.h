/*
    controls.h: the knobs, sliders and buttons of a MIDI controller that
    were given a job ("MIDI learn"). Part of sona-studio-engine: main.cpp
    includes it inside its own namespace, after midi.h and plugins.h, and
    the Studio class owns one Controls.

    The window decides what every control does and tells the engine the
    whole list after each change ("controls"), the way it tells it the
    whole song. A control is known by what it sends: a controller number
    on a channel ("cc"), or, for buttons, a key or pad ("note"). Its job
    is one of:

    - a setting of an instrument or an effect. Turning the knob sets it
      at once, over its whole range, on the main thread, as the Settings
      window does. When the knob has not moved for a moment the window is
      told what the setting is now ({"event": "control", ...}), once, so
      speech is not flooded.
    - something the program does (play and stop, record, the click, go to
      the start). The engine does not do these itself: it tells the
      window ({"event": "control_action", ...}), which does what its own
      key would.

    A control with a job is not passed on to the instrument (MidiRig asks
    here first: its "intercept").

    Learning ("learn"): the next control that is moved is told to the
    window ({"event": "learned", ...}) and nothing else is done with it.

    The Play, Stop and Record buttons of controllers that send MIDI
    Machine Control (a system exclusive message: F0 7F device 06 command
    F7) work without learning.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

//==============================================================================
class Controls
{
public:
    /* pluginForTarget: the plugin that {"track": id}, {"track": id,
       "effect": uid} or {"effect": uid} means now, or nothing. */
    Controls (Plugins& p, std::function<te::Plugin* (const juce::var&)> pluginForTarget)
        : plugins (p), pluginFor (std::move (pluginForTarget))
    {
        settle = juce::jlimit (50, 5000, juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_CONTROL_SETTLE_MS", "350")
                                             .getIntValue()) / 1000.0;
        learnWait = juce::jlimit (0, 3000, juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_LEARN_WAIT_MS", "300")
                                               .getIntValue()) / 1000.0;
    }

    //==============================================================================
    /* {"cmd": "controls", "bindings": [
         {"id": "t1//cutoff", "kind": "cc", "channel": 1, "number": 74,
          "track": "t1", "effect": "e3" (left out: the track's
          instrument; with no "track": an effect of the whole song),
          "param": the setting's id (as "params" gives it)},
         {"id": "action:play_stop", "kind": "cc" or "note", "channel",
          "number", "action": "play_stop", "record", "click" or "start"}]}
       The whole list, each time. The answer has "bound" (how many) and
       "unresolved": the ids of those whose plugin or setting is not there
       now (they are looked for again each time their knob moves). */
    juce::var set (const juce::var& msg)
    {
        std::vector<Binding> next;

        if (auto* list = msg["bindings"].getArray())
        {
            for (auto& b : *list)
            {
                Binding n;
                n.id = b["id"].toString();
                n.source = sourceFrom (b);
                n.action = b.getProperty ("action", juce::String()).toString();
                n.track = b.getProperty ("track", juce::String()).toString();
                n.effect = b.getProperty ("effect", juce::String()).toString();
                n.paramId = b.getProperty ("param", juce::String()).toString();
                n.mode = b.getProperty ("mode", juce::String()).toString();

                if (n.id.isEmpty() || n.source.kind.isEmpty() || (n.action.isEmpty() && n.paramId.isEmpty()))
                    continue;

                // One that is as it was keeps what it knows (where its
                // setting is, and what it still has to tell).
                for (auto& old : bindings)
                    if (old.sameAs (n))
                    {
                        n = old;
                        break;
                    }

                next.push_back (n);
            }
        }

        bindings = std::move (next);
        swallow = {};
        // While automation is recorded (sonastudio/automation.py), every
        // move of a knob is told ("control_move"), not only where it
        // stopped.
        moves = static_cast<bool> (msg.getProperty ("moves", false));
        juce::Array<juce::var> unresolved;

        for (auto& b : bindings)
            if (b.action.isEmpty() && ! resolve (b))
                unresolved.add (b.id);

        return Reply().set ("ok", true).set ("bound", (int) bindings.size()).set ("unresolved", unresolved).toVar();
    }

    /* {"cmd": "learn", "on": true, "what": "knob" or "button"}: the next
       control moved (a knob or slider), or pressed (a button, a key, a
       pad), is told to the window and not used for anything else:
       {"event": "learned", "kind", "channel", "number", "value",
       "device" (the keyboard's name)}. Learning ends with it, or with
       "on": false. */
    juce::var learn (const juce::var& msg)
    {
        learning = static_cast<bool> (msg.getProperty ("on", true));
        pending = false;
        learnButton = msg.getProperty ("what", "knob").toString() == "button";
        return Reply().set ("ok", true).set ("learning", learning).toVar();
    }

    //==============================================================================
    /* A message from a keyboard, on the main thread (MidiRig::deliver).
       True when it was a control with a job, or the one being learned. */
    bool incoming (const juce::MidiMessage& m, double, const juce::String& device)
    {
        Source s;
        int value = 0;

        if (m.isController())
        {
            s = { "cc", m.getChannel(), m.getControllerNumber() };
            value = m.getControllerValue();
        }
        else if (m.isNoteOnOrOff())
        {
            s = { "note", m.getChannel(), m.getNoteNumber() };
            value = m.isNoteOn() ? juce::jmax (1, (int) m.getVelocity()) : 0;
        }
        else if (int command = 0; isMachineControl (m, command))
        {
            s = { "mmc", 0, command };
            value = 127;
        }
        else
        {
            return false;
        }

        if (learning && canLearn (s, value))
        {
            learning = false;
            swallow = s;        // until the window has said what it is for

            if (s.kind == "cc" && ! learnButton && learnWait > 0)
            {
                // A knob: what it sends for a moment more is kept with
                // it, so the window can tell an endless knob (it sends
                // the same small numbers again and again) from one that
                // turns to a place.
                pending = true;
                pendingDevice = device;
                pendingValues.clear();
                pendingValues.add (value);
                pendingUntil = wallNow() + learnWait;
                return true;
            }

            sendLine (Reply().set ("event", "learned").set ("kind", s.kind).set ("channel", s.channel)
                             .set ("number", s.number).set ("value", value).set ("device", device).toVar());
            return true;
        }

        if (pending && swallow == s)
        {
            if (pendingValues.size() < 64)
                pendingValues.add (value);

            return true;
        }

        if (swallow == s)
            return true;

        for (auto& b : bindings)
        {
            if (b.source == s)
            {
                use (b, value);
                return true;
            }
        }

        if (s.kind == "mmc")
        {
            if (auto* action = machineControlAction (s.number))
                sendLine (Reply().set ("event", "control_action").set ("action", action).set ("device", device).toVar());

            return true;
        }

        return false;
    }

    /* Called often from the main loop: tells the window where a setting
       is, once its knob has stopped moving for a moment. */
    void tick()
    {
        if (pending && wallNow() >= pendingUntil)
        {
            pending = false;
            sendLine (Reply().set ("event", "learned").set ("kind", swallow.kind).set ("channel", swallow.channel)
                             .set ("number", swallow.number).set ("value", pendingValues[0])
                             .set ("values", pendingValues).set ("device", pendingDevice).toVar());
        }

        if (! anyToTell)
            return;

        const double now = wallNow();
        bool left = false;

        for (auto& b : bindings)
        {
            if (! b.tell)
                continue;

            if (now - b.lastMoved < settle)
            {
                left = true;
                continue;
            }

            b.tell = false;

            if (b.plugin == nullptr)
                continue;

            const guard::Scope scope (*b.plugin, "settings");       // guard.h: the plugin is asked its words
            sendLine (Reply().set ("event", "control").set ("id", b.id).set ("track", b.track).set ("effect", b.effect)
                             .set ("n", b.n).set ("name", b.param.name()).set ("text", b.param.text())
                             .set ("value", b.param.value()).toVar());
        }

        anyToTell = left;
    }

    /* A plugin is about to go (Plugins::forget): its settings are looked
       for again, on whatever takes its place, when a knob next moves. */
    void forget (te::Plugin* plugin)
    {
        for (auto& b : bindings)
        {
            if (b.plugin == plugin || b.missingOn == plugin)
            {
                b.plugin = nullptr;
                b.missingOn = nullptr;
                b.param = {};
                b.n = -1;
                b.tell = false;
            }
        }
    }

private:
    //==============================================================================
    struct Source
    {
        juce::String kind;          // "cc", "note", or "mmc" (never learned)
        int channel = 0, number = 0;

        bool operator== (const Source& o) const
        {
            return kind.isNotEmpty() && kind == o.kind && channel == o.channel && number == o.number;
        }
    };

    struct Binding
    {
        juce::String id;
        Source source;
        juce::String action;                // what the program does; or nothing, and then:
        juce::String track, effect, paramId;
        juce::String mode;                  // "" turns to a place; "endless" or "endless-64": see relative()

        te::Plugin* plugin = nullptr;       // where the setting was found
        te::Plugin* missingOn = nullptr;    // a plugin that was looked at and has no such setting
        Param param;
        int n = -1;                         // its place in the list "params" gives

        int lastValue = -1;
        double lastMoved = 0;
        double lastSent = 0;                // the last "control_move" (while automation is recorded)
        bool tell = false;

        bool sameAs (const Binding& o) const
        {
            return id == o.id && source == o.source && action == o.action && track == o.track
                && effect == o.effect && paramId == o.paramId && mode == o.mode;
        }
    };

    Plugins& plugins;
    std::function<te::Plugin* (const juce::var&)> pluginFor;
    std::vector<Binding> bindings;
    Source swallow;
    bool learning = false, learnButton = false, anyToTell = false;
    double settle = 0.35;
    // A knob being learned: what it sends for learnWait seconds more.
    bool pending = false;
    double pendingUntil = 0, learnWait = 0.3;
    juce::Array<juce::var> pendingValues;
    juce::String pendingDevice;
    bool moves = false;             // tell every move (automation is being recorded)

    //==============================================================================
    static Source sourceFrom (const juce::var& b)
    {
        Source s;
        const auto kind = b["kind"].toString();

        if (kind == "cc" || kind == "note")
        {
            s.kind = kind;
            s.channel = juce::jlimit (1, 16, static_cast<int> (b.getProperty ("channel", 1)));
            s.number = juce::jlimit (0, 127, static_cast<int> (b.getProperty ("number", 0)));
        }

        return s;
    }

    /* Controller numbers that are not knobs: bank select, data entry and
       the numbers that go with it, and the channel's own commands. */
    static bool isKnob (int number)
    {
        switch (number)
        {
            case 0: case 32: case 6: case 38:
            case 96: case 97: case 98: case 99: case 100: case 101:
                return false;
            default:
                return number < 120;
        }
    }

    bool canLearn (const Source& s, int value) const
    {
        if (s.kind == "cc")
            return isKnob (s.number) && (! learnButton || value > 0);

        // A key, a pad, or a button that already says what it is for.
        return learnButton && value > 0;
    }

    /* How many clicks an endless knob was turned (less than 0: back).
       "endless-64": 64 is still, more is on, less is back. "endless": 1 to
       63 are on; back is either 127 down (two's complement: 127 is one
       back) or 65 up (the sign bit: 65 is one back), told apart by how
       far from each it is (no one turns 30 clicks at once). */
    static int relative (int value, bool centred)
    {
        if (centred)
            return value - 64;

        if (value == 0 || value == 64)
            return 0;

        if (value < 64)
            return value;

        return value >= 96 ? value - 128 : -(value - 64);
    }

    static bool isMachineControl (const juce::MidiMessage& m, int& command)
    {
        if (! m.isSysEx())
            return false;

        const auto* d = m.getSysExData();

        if (m.getSysExDataSize() < 4 || d[0] != 0x7f || d[2] != 0x06)
            return false;

        command = d[3];
        return true;
    }

    static const char* machineControlAction (int command)
    {
        switch (command)
        {
            case 1: case 7: case 9:     return "stop";      // stop, record exit, pause
            case 2: case 3:             return "play";      // play, deferred play
            case 5:                     return "start";     // rewind
            case 6:                     return "record";    // record strobe
            default:                    return nullptr;
        }
    }

    bool resolve (Binding& b)
    {
        if (b.plugin != nullptr)
            return true;

        juce::DynamicObject::Ptr target (new juce::DynamicObject());

        if (b.track.isNotEmpty())
            target->setProperty ("track", b.track);

        if (b.effect.isNotEmpty())
            target->setProperty ("effect", b.effect);

        auto* plugin = pluginFor (juce::var (target.get()));

        if (plugin == nullptr || plugin == b.missingOn)
            return false;

        if (! plugins.findParam (*plugin, b.paramId, b.param, b.n))
        {
            b.missingOn = plugin;
            return false;
        }

        b.plugin = plugin;
        b.missingOn = nullptr;
        return true;
    }

    void use (Binding& b, int value)
    {
        const double now = wallNow();

        if (b.action.isNotEmpty())
        {
            // A button: when it goes down. (Most send a value when
            // pressed and 0 when let go; some only the first.)
            const bool fire = b.source.kind == "note" ? value > 0
                                                      : value > 0 && (b.lastValue <= 0 || now - b.lastMoved > 0.25);
            b.lastValue = value;
            b.lastMoved = now;

            if (fire)
                sendLine (Reply().set ("event", "control_action").set ("action", b.action).toVar());

            return;
        }

        if (b.source.kind != "cc" || ! resolve (b))
            return;

        const int steps = b.param.steps();
        float v = 0;

        if (b.mode.startsWith ("endless"))
        {
            // An endless knob says how far it was turned, not where it is:
            // each click is a step of the setting (of a hundred, for one
            // with no steps of its own).
            const int clicks = relative (value, b.mode == "endless-64");

            if (clicks == 0)
                return;

            const float step = steps >= 2 ? 1.0f / float (steps - 1) : 0.01f;
            v = juce::jlimit (0.0f, 1.0f, b.param.value() + step * (float) clicks);

            if (steps >= 2)
                v = std::round (v * float (steps - 1)) / float (steps - 1);
        }
        else
        {
            // The whole way round the knob is the whole range of the setting.
            v = (float) value / 127.0f;

            if (steps >= 2)
                v = std::round (v * float (steps - 1)) / float (steps - 1);
        }

        const guard::Scope scope (*b.plugin, "settings");           // guard.h: should the plugin crash here, it is named

        if (std::abs (v - b.param.value()) > 1.0e-6f)
            b.param.set (v);

        b.lastValue = value;
        b.lastMoved = now;
        b.tell = true;
        anyToTell = true;

        // At most one a 40 ms: enough points for automation, few lines.
        if (moves && now - b.lastSent >= 0.04)
        {
            b.lastSent = now;
            sendLine (Reply().set ("event", "control_move").set ("track", b.track).set ("effect", b.effect)
                             .set ("param", b.paramId).set ("name", b.param.name()).set ("value", b.param.value())
                             .toVar());
        }
    }

    JUCE_DECLARE_NON_COPYABLE (Controls)
};
