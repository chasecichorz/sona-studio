/*
    mix.h: buses, sends, a track's output, sidechains and automation.
    Part of sona-studio-engine: main.cpp includes it once, inside its
    unnamed namespace, after pan.h and plugins.h.

    The window (sonastudio/mixing.py, automation.py) decides it all and
    sends it with the song; here it is made into Tracktion's own parts:

    - A bus is a track with Tracktion's Aux Return plugin first, on the
      bus's number (0 to 31), and no instrument. Its effects come after it.
    - A send is an Aux Send plugin on the sending track, on the bus's
      number, with its level: before the track's pan and volume ("pre",
      the send does not follow the track's volume) or after them.
    - A track's output into a bus: Tracktion's track output, set to the
      bus's track. The bus then plays it through its own effects, volume
      and pan, instead of it going straight to the whole song.
    - A sidechain: an effect that can listen to a second sound (Tracktion's
      compressor; an LV2 or VST3 plugin with a second input) is given the
      track it listens to; its wiring is Tracktion's guess (the track's
      own sound to the main input, the other track's to the second).
      Tracktion's own compressor is also switched to listen to it.
    - Automation: a setting that moves by itself. Each lane is a list of
      [beat, value] points joined by straight lines (the window makes
      jumps and smooth curves out of short lines), put on the setting's
      own automation curve, which Tracktion follows while playing and
      while making a sound file. The settings: the track's volume (its
      volume plugin), its pan (the TrackPan of pan.h), its mute (TrackGate
      here), a send's level, and any setting of its instrument or effects.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

namespace mix
{
constexpr int maxBuses = 32;

//==============================================================================
/* Mute that can be automated: silent when "heard" is under a half, heard
   when it is over. It changes over 5 ms, so it does not click. It is only
   there on a track whose mute is automated. */
class TrackGate  : public te::Plugin
{
public:
    TrackGate (te::PluginCreationInfo info) : te::Plugin (info)
    {
        heard = addParam ("heard", "Heard", { 0.0f, 1.0f },
                          [] (float v)               { return juce::String (v >= 0.5f ? "heard" : "muted"); },
                          [] (const juce::String& s) { return s.trim().equalsIgnoreCase ("muted") ? 0.0f : 1.0f; });
        heard->setParameter (1.0f, juce::dontSendNotification);
    }

    ~TrackGate() override   { notifyListenersOfDeletion(); }

    static const char* getPluginName()      { return "Track mute"; }
    static inline const char* xmlTypeName = "sonaTrackGate";

    juce::String getName() const override                   { return "Track mute"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Mute"; }
    juce::String getSelectableDescription() override        { return "Track mute"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}
    bool canBeAddedToClip() override                        { return false; }

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        gain.reset (info.sampleRate, 0.005);
        gain.setCurrentAndTargetValue (heard->getCurrentValue() >= 0.5f ? 1.0f : 0.0f);
    }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr)
            return;

        gain.setTargetValue (heard->getCurrentValue() >= 0.5f ? 1.0f : 0.0f);

        if (! gain.isSmoothing() && gain.getTargetValue() == 1.0f)
            return;

        const int n = fc.bufferNumSamples;
        const int channels = fc.destBuffer->getNumChannels();

        for (int i = 0; i < n; ++i)
        {
            const float g = gain.getNextValue();

            for (int c = 0; c < channels; ++c)
                fc.destBuffer->getWritePointer (c, fc.bufferStartSample)[i] *= g;
        }
    }

    te::AutomatableParameter::Ptr heard;

private:
    juce::SmoothedValue<float> gain { 1.0f };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (TrackGate)
};

inline void registerTypes (te::Engine& engine)
{
    engine.getPluginManager().createBuiltInType<TrackGate>();
}

//==============================================================================
/* The place in a track's plugin list just before its pan, mute and volume
   (where effects end and the mix begins). */
inline int mixStart (te::AudioTrack& track, te::Plugin* panner, te::Plugin* gate)
{
    int index = track.pluginList.size();

    for (auto* p : { panner, gate, (te::Plugin*) track.getVolumePlugin() })
        if (p != nullptr && track.pluginList.indexOf (p) >= 0)
            index = juce::jmin (index, track.pluginList.indexOf (p));

    return index;
}

/* A bus's Aux Return, first in its list; bus < 0: none (not a bus). */
inline void setReturn (te::Edit& edit, te::AudioTrack& track, te::Plugin::Ptr& ret, int bus)
{
    if (bus < 0)
    {
        if (ret != nullptr)
        {
            ret->deleteFromParent();
            ret = nullptr;
        }

        return;
    }

    if (ret == nullptr)
    {
        ret = edit.getPluginCache().createNewPlugin (te::AuxReturnPlugin::xmlTypeName, {});

        if (ret == nullptr)
            return;

        track.pluginList.insertPlugin (ret, 0, nullptr);
    }

    if (auto* r = dynamic_cast<te::AuxReturnPlugin*> (ret.get()))
        if (r->busNumber.get() != bus)
            r->busNumber = juce::jlimit (0, maxBuses - 1, bus);

    if (track.pluginList.indexOf (ret.get()) != 0)
    {
        ret->removeFromParent();
        track.pluginList.insertPlugin (ret, 0, nullptr);
    }
}

/* The track's mute that can be automated: made when wanted, just before
   the volume; taken away when not. */
inline void setGate (te::Edit& edit, te::AudioTrack& track, te::Plugin::Ptr& gate, bool wanted)
{
    if (! wanted)
    {
        if (gate != nullptr)
        {
            gate->deleteFromParent();
            gate = nullptr;
        }

        return;
    }

    if (gate != nullptr)
        return;

    gate = edit.getPluginCache().createNewPlugin (TrackGate::xmlTypeName, {});

    if (gate == nullptr)
        return;

    int index = -1;

    if (auto* volume = track.getVolumePlugin())
        index = track.pluginList.indexOf (volume);

    track.pluginList.insertPlugin (gate, index, nullptr);
}

//==============================================================================
/* One send of a track: its bus, level (decibels) and place. */
struct Send
{
    te::Plugin::Ptr plugin;
    int bus = 0;
    bool pre = false;
};

/* The track's sends, as "specs" says: [{"bus": 0, "db": -10, "pre": false}].
   The same sends in the same places are kept (only their levels change,
   so the song plays on); otherwise they are made anew. */
inline void setSends (te::Edit& edit, te::AudioTrack& track, std::vector<Send>& sends, const juce::var& specs,
                      te::Plugin* panner, te::Plugin* gate)
{
    std::vector<Send> wanted;

    if (auto* list = specs.getArray())
    {
        for (auto& s : *list)
        {
            Send send;
            send.bus = juce::jlimit (0, maxBuses - 1, static_cast<int> (s.getProperty ("bus", 0)));
            send.pre = static_cast<bool> (s.getProperty ("pre", false));
            wanted.push_back (send);
        }
    }

    bool same = wanted.size() == sends.size();

    for (size_t i = 0; same && i < wanted.size(); ++i)
        same = sends[i].plugin != nullptr && sends[i].bus == wanted[i].bus && sends[i].pre == wanted[i].pre
                && track.pluginList.indexOf (sends[i].plugin.get()) >= 0;

    // Pre sends must still be before the mix, post sends after the volume.
    if (same)
    {
        const int start = mixStart (track, panner, gate);
        auto* volume = track.getVolumePlugin();
        const int after = volume != nullptr ? track.pluginList.indexOf (volume) : track.pluginList.size();

        for (auto& s : sends)
        {
            const int at = track.pluginList.indexOf (s.plugin.get());
            same = same && (s.pre ? at < start : at > after);
        }
    }

    if (! same)
    {
        for (auto& s : sends)
            if (s.plugin != nullptr)
                s.plugin->deleteFromParent();

        sends.clear();

        for (auto& w : wanted)
        {
            w.plugin = edit.getPluginCache().createNewPlugin (te::AuxSendPlugin::xmlTypeName, {});

            if (auto* p = dynamic_cast<te::AuxSendPlugin*> (w.plugin.get()))
            {
                p->busNumber = w.bus;
                int index = -1;

                if (w.pre)
                {
                    index = mixStart (track, panner, gate);
                }
                else if (auto* volume = track.getVolumePlugin())
                {
                    index = track.pluginList.indexOf (volume) + 1;
                }

                track.pluginList.insertPlugin (w.plugin, index, nullptr);
            }

            sends.push_back (w);
        }
    }

    if (auto* list = specs.getArray())
        for (size_t i = 0; i < sends.size() && i < (size_t) list->size(); ++i)
            if (auto* p = dynamic_cast<te::AuxSendPlugin*> (sends[i].plugin.get()))
            {
                const float db = (float) juce::jlimit (-60.0, 6.0, static_cast<double> ((*list)[(int) i].getProperty ("db", -10.0)));

                if (std::abs (p->getGainDb() - db) > 0.001f)
                    p->setGainDb (db);
            }
}

/* Where the track's sound goes: into another track (a bus), or nothing for
   the whole song. */
inline void setOutput (te::AudioTrack& track, te::AudioTrack* into)
{
    auto& out = track.getOutput();

    if (into != nullptr)
    {
        if (! out.outputsToDestTrack (*into))
            out.setOutputToTrack (into);
    }
    else if (out.getDestinationTrack() != nullptr)
    {
        out.setOutputToDefaultDevice (false);
    }
}

/* The effect listens to the track "source" (or to its own track's sound
   only, when it is nothing). Returns false when the effect can't listen
   to a second sound. */
inline bool setSidechain (te::Plugin& effect, te::AudioTrack* source)
{
    if (source == nullptr)
    {
        if (effect.getSidechainSourceID().isValid())
        {
            effect.setSidechainSourceID ({});

            if (auto* c = dynamic_cast<te::CompressorPlugin*> (&effect))
                c->useSidechainTrigger = false;
        }

        return true;
    }

    if (! effect.canSidechain())
        return false;

    if (effect.getSidechainSourceID() != source->itemID)
    {
        effect.setSidechainSourceID (source->itemID);

        if (effect.getNumWires() == 0)
            effect.guessSidechainRouting();
    }

    if (auto* c = dynamic_cast<te::CompressorPlugin*> (&effect))
        if (! c->useSidechainTrigger.get())
            c->useSidechainTrigger = true;

    return true;
}

//==============================================================================
// Automation.

/* A setting with an automation curve, and what it was last given (so a
   curve is only made anew when it changed). */
struct Lane
{
    te::AutomatableParameter::Ptr param;
    juce::String given;
};

/* What a value of a lane is in the setting's own range. */
enum class Unit { decibels, place, heard, normalised };

inline float valueFor (te::AutomatableParameter& p, Unit unit, double v)
{
    switch (unit)
    {
        case Unit::decibels:    return te::decibelsToVolumeFaderPosition ((float) juce::jlimit (-100.0, 12.0, v));
        case Unit::place:       return (float) juce::jlimit (-1.0, 1.0, v);
        case Unit::heard:       return v >= 0.5 ? 1.0f : 0.0f;
        case Unit::normalised:
        default:                return p.valueRange.convertFrom0to1 ((float) juce::jlimit (0.0, 1.0, v));
    }
}

/* Puts the points ([[beat, value]]) on the setting's curve. key says
   everything the curve is made from (points and tempo), so nothing is
   done when it is the same as last time. */
inline void setCurve (Lane& lane, te::AutomatableParameter::Ptr param, Unit unit, const juce::var& points,
                      const juce::String& key, const std::function<te::TimePosition (double)>& toTime)
{
    if (lane.param == param && lane.given == key)
        return;

    if (lane.param != nullptr && lane.param != param)
        lane.param->getCurve().clear (nullptr);

    lane.param = param;
    lane.given = key;

    if (param == nullptr)
        return;

    auto& curve = param->getCurve();
    curve.clear (nullptr);

    if (auto* list = points.getArray())
    {
        double last = -1.0;

        for (auto& p : *list)
        {
            if (! p.isArray() || p.size() < 2)
                continue;

            const double beat = juce::jmax (0.0, static_cast<double> (p[0]));
            const double value = static_cast<double> (p[1]);

            if (beat < last)
                continue;

            last = beat;
            curve.addPoint (toTime (beat), valueFor (*param, unit, value), 0.0f, nullptr);
        }
    }

    // While nothing plays, the setting is at its value at the start.
    if (curve.getNumPoints() > 0)
        param->setParameter (curve.getPointValue (0), juce::dontSendNotification);
}

/* Takes away a curve that is not wanted any more. */
inline void dropCurve (Lane& lane)
{
    if (lane.param != nullptr)
        lane.param->getCurve().clear (nullptr);

    lane.param = nullptr;
    lane.given = {};
}
} // namespace mix
