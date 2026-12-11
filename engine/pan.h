/*
    pan.h: a track's place between left and right, and the Auto pan effect.
    Part of sona-studio-engine: main.cpp includes it once, inside its
    unnamed namespace.

    What is here:

    - TrackPan: a small plugin a track gets the first time it is moved out
      of the centre. It sits after the track's instrument and effects. A
      track that was never moved has none, so it sounds exactly as it did
      before there was any of this; and in the centre the plugin leaves
      the sound alone, sample for sample.
    - AutoPan: an effect for the Effects window that moves the sound left
      and right by itself, in time with the song: "How fast" (once every
      4 bars ... twice a beat) and "How wide".

    Both use the same rule for how loud each side is (gainsFor): moved to
    one side, a sound stays as loud as a whole. Tracktion's own volume
    plugin can pan too, but with its plain rule a sound gets louder as it
    is moved (6 dB on the near side when hard over), and with its other
    rules everything in the centre gets quieter, which would change songs
    that are already made.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

namespace pan
{
/* The song's first tempo, for Auto pan while nothing plays (while the
   song plays it follows the Edit's tempo sequence, tempo changes and
   all). Set whenever "song" gives one. */
inline std::atomic<double> songBpm { 110.0 };

/* How loud left and right are, for a place from -1 (hard left) to 1 (hard
   right). In the centre both are as they come. To one side, that side
   comes up (by 3 dB when hard over) and the other goes down to nothing,
   so that the two together stay as loud ("equal power"). */
/* The song's pan law (mixer.py): how loud the two sides are as a track
   moves. 0 is the rule below, Sona Studio's own from the start; 1 the
   classic equal-power law, 3 decibels down in the centre; 2 the straight
   line, 6 decibels down in the centre; 3 balance: the centre as it is,
   the far side fades and the near side stays. */
inline std::atomic<int> law { 0 };

inline void gainsForLaw (int which, float place, float& left, float& right) noexcept;

inline void gainsFor (float place, float& left, float& right) noexcept
{
    place = juce::jlimit (-1.0f, 1.0f, place);

    if (std::abs (place) < 0.0005f)
    {
        left = right = 1.0f;
        return;
    }

    // Hard over, the other side is silent, not nearly silent.
    if (place <= -0.9995f)
    {
        left = juce::MathConstants<float>::sqrt2;
        right = 0.0f;
        return;
    }

    if (place >= 0.9995f)
    {
        left = 0.0f;
        right = juce::MathConstants<float>::sqrt2;
        return;
    }

    const float angle = (place + 1.0f) * juce::MathConstants<float>::pi * 0.25f;
    left  = juce::MathConstants<float>::sqrt2 * std::cos (angle);
    right = juce::MathConstants<float>::sqrt2 * std::sin (angle);
}

inline void gainsForLaw (int which, float place, float& left, float& right) noexcept
{
    place = juce::jlimit (-1.0f, 1.0f, place);

    switch (which)
    {
        case 1:     // equal power, -3 dB in the centre, 0 dB hard over
        {
            gainsFor (place, left, right);
            left *= juce::MathConstants<float>::sqrt2 * 0.5f;
            right *= juce::MathConstants<float>::sqrt2 * 0.5f;
            return;
        }
        case 2:     // a straight line: -6 dB in the centre
            left = 0.5f * (1.0f - place);
            right = 0.5f * (1.0f + place);
            return;
        case 3:     // balance
            left = place > 0 ? 1.0f - place : 1.0f;
            right = place < 0 ? 1.0f + place : 1.0f;
            return;
        default:
            gainsFor (place, left, right);
    }
}

//==============================================================================
class TrackPan  : public te::Plugin
{
public:
    TrackPan (te::PluginCreationInfo info) : te::Plugin (info)
    {
        // mix.h: the place can be automated. Its curve, when it has one,
        // counts instead of the place set with set().
        place = addParam ("place", "Pan", { -1.0f, 1.0f },
                          [] (float v)               { return juce::String (juce::roundToInt (v * 100.0f)); },
                          [] (const juce::String& s) { return s.getFloatValue() / 100.0f; });
    }

    ~TrackPan() override   { notifyListenersOfDeletion(); }

    te::AutomatableParameter::Ptr place;

    static const char* getPluginName()      { return "Track pan"; }
    static inline const char* xmlTypeName = "sonaTrackPan";

    juce::String getName() const override                   { return "Track pan"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Pan"; }
    juce::String getSelectableDescription() override        { return "Track pan"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}
    bool canBeAddedToClip() override                        { return false; }

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        sampleRate = info.sampleRate;
        float l = 1.0f, r = 1.0f;

        // Made while the song plays, it starts in the centre and glides
        // to its place, once. Every other time (a song that is opened,
        // a sound file being made) it is at its place from the start.
        if (! glideIn.exchange (false))
            gainsForLaw (law.load(), where(), l, r);

        left.reset (sampleRate, 0.02);
        right.reset (sampleRate, 0.02);
        left.setCurrentAndTargetValue (l);
        right.setCurrentAndTargetValue (r);
    }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr || fc.destBuffer->getNumChannels() < 2)
            return;

        float l = 1.0f, r = 1.0f;
        gainsForLaw (law.load(), where(), l, r);
        left.setTargetValue (l);
        right.setTargetValue (r);

        // In the centre, and settled there: the sound is left as it is.
        if (l == 1.0f && r == 1.0f && ! left.isSmoothing() && ! right.isSmoothing())
            return;

        left.applyGain (fc.destBuffer->getWritePointer (0, fc.bufferStartSample), fc.bufferNumSamples);
        right.applyGain (fc.destBuffer->getWritePointer (1, fc.bufferStartSample), fc.bufferNumSamples);
    }

    /* -1 (hard left) to 1 (hard right); 0 is the centre. */
    void set (float place)          { target = juce::jlimit (-1.0f, 1.0f, place); }
    float get() const               { return target.load(); }
    void glideFromCentre()          { glideIn = true; }

    /* Where it is now: by its automation while it has some (mix.h). */
    float where() const
    {
        return place != nullptr && place->getCurve().getNumPoints() > 0 ? place->getCurrentValue() : target.load();
    }

private:
    std::atomic<float> target { 0.0f };
    std::atomic<bool> glideIn { false };
    juce::SmoothedValue<float> left { 1.0f }, right { 1.0f };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (TrackPan)
};

/* Makes a track's place what "place" says (-1 to 1). "panner" is the
   track's TrackPan, made here the first time the track leaves the centre
   and kept from then on: after that only a number changes, so a song goes
   on playing while someone moves a track about. */
inline void setTrackPan (te::Edit& edit, te::AudioTrack& track, te::Plugin::Ptr& panner, double place,
                         bool needed = false)
{
    const float wanted = (float) juce::jlimit (-1.0, 1.0, place);

    if (panner == nullptr)
    {
        // (needed: its place is automated, mix.h)
        if (std::abs (wanted) < 0.0005f && ! needed)
            return;

        panner = edit.getPluginCache().createNewPlugin (TrackPan::xmlTypeName, {});
        auto* made = dynamic_cast<TrackPan*> (panner.get());

        if (made == nullptr)
        {
            panner = nullptr;
            return;
        }

        made->set (wanted);

        if (edit.getTransport().isPlaying())
            made->glideFromCentre();

        // After the instrument and every effect; in front of the track's
        // own volume and its meter, which are the last two.
        int index = -1;

        if (auto* volume = track.getVolumePlugin())
            index = track.pluginList.indexOf (volume);

        track.pluginList.insertPlugin (panner, index, nullptr);
        return;
    }

    if (auto* p = dynamic_cast<TrackPan*> (panner.get()))
        p->set (wanted);
}

//==============================================================================
/* Auto pan: the sound moves left, back through the centre, right and back,
   over and over, in time with the song.

   Where it is depends only on the place in the song: bar 9 always sounds
   the same, playing or in a sound file, however often it is played. One
   sweep begins at the start of the song, in the centre, going left. While
   nothing plays (someone trying the sound on a keyboard) it goes on by
   itself at the same speed. */
class AutoPan  : public te::Plugin
{
public:
    static inline const char* xmlTypeName = "autopan";
    static const char* getPluginName()      { return "Auto pan"; }

    /* The speeds, slowest first: what each is called, and how many beats
       one sweep there and back takes. */
    static const juce::StringArray& speedNames()
    {
        static const juce::StringArray names { "once every 4 bars", "once every 2 bars", "once a bar",
                                               "twice a bar", "once a beat", "twice a beat" };
        return names;
    }

    static double beatsFor (int speed) noexcept
    {
        static constexpr double beats[] = { 16.0, 8.0, 4.0, 2.0, 1.0, 0.5 };
        return beats[juce::jlimit (0, 5, speed)];
    }

    AutoPan (te::PluginCreationInfo info) : te::Plugin (info)
    {
        auto um = getUndoManager();
        speedValue.referTo (state, "speed", um, 2.0f);
        widthValue.referTo (state, "width", um, 80.0f);

        const auto& names = speedNames();
        speed = new te::DiscreteLabelledParameter ("speed", "How fast", *this, { 0.0f, float (names.size() - 1) },
                                                   names.size(), names);
        speed->valueToStringFunction = [] (float v)
        {
            return speedNames()[juce::jlimit (0, speedNames().size() - 1, juce::roundToInt (v))];
        };
        speed->stringToValueFunction = [] (const juce::String& s)
        {
            return (float) juce::jmax (0, speedNames().indexOf (s.trim(), true));
        };
        addAutomatableParameter (speed);
        speed->attachToCurrentValue (speedValue);

        width = addParam ("width", "How wide", { 0.0f, 100.0f },
                          [] (float v)                  { return juce::String (juce::roundToInt (v)) + " percent"; },
                          [] (const juce::String& s)    { return s.getFloatValue(); });
        width->attachToCurrentValue (widthValue);
    }

    ~AutoPan() override
    {
        notifyListenersOfDeletion();
        speed->detachFromCurrentValue();
        width->detachFromCurrentValue();
    }

    juce::String getName() const override                   { return "Auto pan"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Auto pan"; }
    juce::String getSelectableDescription() override        { return "Auto pan"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        sampleRate = info.sampleRate;
    }

    /* Where the sound is at a place in the song (in beats), -1 to 1. */
    static float placeAt (double beat, double sweepBeats, float widthNow) noexcept
    {
        return -widthNow * (float) std::sin (juce::MathConstants<double>::twoPi * (beat / sweepBeats));
    }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr || fc.destBuffer->getNumChannels() < 2 || sampleRate <= 0)
            return;

        const bool going = fc.isPlaying || fc.isRendering;
        // The song's tempo where it is now (it may change: tempo.py), and
        // the beat it is on, from the Edit's own tempo sequence.
        const auto& sequence = edit.tempoSequence.getInternalSequence();
        const double bpm = juce::jlimit (20.0, 400.0, going ? sequence.getBpmAt (fc.editTime.getStart())
                                                            : songBpm.load());
        const double sweepBeats = beatsFor (juce::roundToInt (speed->getCurrentValue()));
        const float widthNow = juce::jlimit (0.0f, 1.0f, width->getCurrentValue() / 100.0f);
        const double beatsPerSample = bpm / 60.0 / sampleRate;

        // By the place in the song while it plays (or is made into a sound
        // file); by itself, from where it was, while nothing plays.
        double beat = going ? sequence.toBeats (fc.editTime.getStart()).inBeats() : freeBeat;

        auto* l = fc.destBuffer->getWritePointer (0, fc.bufferStartSample);
        auto* r = fc.destBuffer->getWritePointer (1, fc.bufferStartSample);

        for (int i = 0; i < fc.bufferNumSamples; ++i)
        {
            float gl = 1.0f, gr = 1.0f;
            gainsFor (placeAt (beat + i * beatsPerSample, sweepBeats, widthNow), gl, gr);
            l[i] *= gl;
            r[i] *= gr;
        }

        freeBeat = std::fmod (beat + fc.bufferNumSamples * beatsPerSample, 64.0);
    }

    juce::CachedValue<float> speedValue, widthValue;
    te::AutomatableParameter::Ptr speed, width;

private:
    double freeBeat = 0.0;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (AutoPan)
};

/* Tracktion is told about the two plugins, once. */
inline void registerTypes (te::Engine& engine)
{
    auto& pm = engine.getPluginManager();
    pm.createBuiltInType<TrackPan>();
    pm.createBuiltInType<AutoPan>();
}
} // namespace pan
