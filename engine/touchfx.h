/*
    touchfx.h: Touch effects, Sona Studio's own effect for the XY pad of
    the Touch pads window (sonastudio/ui_touch.py). Part of
    sona-studio-engine: main.cpp includes it once, inside its unnamed
    namespace.

    Four effects in one, each played by a finger moving on a square:

    - a filter: "Filter" (how open, 100 percent: wide open) and
      "Resonance" (how much it rings at the edge);
    - an echo in time with the song: "Echo" (how much goes into it) and
      "Echo time" (a quarter note down to a sixteenth); the echoes ring
      out after the finger lifts;
    - a beat repeat (a stutter): "Beat repeat" (how much of the repeat is
      heard) and "Repeat length" (a beat down to a thirty-second note);
      from the moment it is turned up, that much of the sound is caught
      and played over and over until it is turned down again;
    - a gate: "Gate" (how deep) and "Gate speed" (quarter notes down to
      thirty-second notes), in time with the song.

    At its neutral settings (filter open, no resonance, no echo, no repeat,
    no gate) and once the last echo has died away, it leaves the sound
    alone, sample for sample: it can sit on a track or on the whole song,
    waiting for a finger, without changing anything.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

namespace touchfx
{
class TouchEffects  : public te::Plugin
{
public:
    static inline const char* xmlTypeName = "touchfx";
    static const char* getPluginName()      { return "Touch effects"; }

    static const juce::StringArray& echoNames()
    {
        static const juce::StringArray names { "a quarter note", "a dotted eighth note", "an eighth note",
                                               "a sixteenth note" };
        return names;
    }

    static const juce::StringArray& repeatNames()
    {
        static const juce::StringArray names { "a beat", "half a beat", "a sixteenth note", "a thirty-second note" };
        return names;
    }

    static const juce::StringArray& gateNames()
    {
        static const juce::StringArray names { "quarter notes", "eighth notes", "sixteenth notes",
                                               "thirty-second notes" };
        return names;
    }

    /* Beats, for each of the names above (the same for the three lists
       but the echo's dotted eighth). */
    static double echoBeats (int i) noexcept
    {
        static constexpr double beats[] = { 1.0, 0.75, 0.5, 0.25 };
        return beats[juce::jlimit (0, 3, i)];
    }

    static double plainBeats (int i) noexcept
    {
        static constexpr double beats[] = { 1.0, 0.5, 0.25, 0.125 };
        return beats[juce::jlimit (0, 3, i)];
    }

    TouchEffects (te::PluginCreationInfo info) : te::Plugin (info)
    {
        auto um = getUndoManager();
        cutoffValue.referTo (state, "cutoff", um, 100.0f);
        resonanceValue.referTo (state, "resonance", um, 0.0f);
        echoValue.referTo (state, "echo", um, 0.0f);
        echoTimeValue.referTo (state, "echotime", um, 2.0f);
        repeatValue.referTo (state, "repeat", um, 0.0f);
        repeatLengthValue.referTo (state, "repeatlength", um, 1.0f);
        gateValue.referTo (state, "gate", um, 0.0f);
        gateRateValue.referTo (state, "gaterate", um, 1.0f);

        // In this order in the Settings window: each effect's "how much"
        // with its "how" after it.
        cutoff = percent ("cutoff", "Filter", cutoffValue);
        resonance = percent ("resonance", "Resonance", resonanceValue);
        echo = percent ("echo", "Echo", echoValue);
        echoTime = choice ("echotime", "Echo time", echoNames(), echoTimeValue);
        repeat = percent ("repeat", "Beat repeat", repeatValue);
        repeatLength = choice ("repeatlength", "Repeat length", repeatNames(), repeatLengthValue);
        gate = percent ("gate", "Gate", gateValue);
        gateRate = choice ("gaterate", "Gate speed", gateNames(), gateRateValue);
    }

    ~TouchEffects() override
    {
        notifyListenersOfDeletion();

        for (auto* p : { cutoff.get(), resonance.get(), echo.get(), echoTime.get(), repeat.get(), repeatLength.get(),
                         gate.get(), gateRate.get() })
            p->detachFromCurrentValue();
    }

    juce::String getName() const override                   { return "Touch effects"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Touch"; }
    juce::String getSelectableDescription() override        { return "Touch effects"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        sampleRate = info.sampleRate;
        // An echo of a quarter note at 20 beats a minute is 3 seconds; a
        // beat repeated at 20 beats a minute too.
        echoBuffer.setSize (2, (int) (sampleRate * 3.2) + 8, false, true, false);
        repeatBuffer.setSize (2, (int) (sampleRate * 3.2) + 8, false, true, false);
        clearAll();
    }

    void reset() override       { clearAll(); }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr || fc.destBuffer->getNumChannels() < 1 || sampleRate <= 0
            || echoBuffer.getNumSamples() == 0)
            return;

        const float cutTarget = juce::jlimit (0.0f, 1.0f, cutoff->getCurrentValue() / 100.0f);
        const float resTarget = juce::jlimit (0.0f, 1.0f, resonance->getCurrentValue() / 100.0f);
        const float echoTarget = juce::jlimit (0.0f, 1.0f, echo->getCurrentValue() / 100.0f);
        const float repeatTarget = juce::jlimit (0.0f, 1.0f, repeat->getCurrentValue() / 100.0f);
        const float gateTarget = juce::jlimit (0.0f, 1.0f, gate->getCurrentValue() / 100.0f);

        const bool filterNeutral = cutTarget >= 0.999f && resTarget <= 0.001f && cut >= 0.999f && res <= 0.001f;
        const bool echoNeutral = echoTarget <= 0.0f && send <= 0.0f && echoSilent;
        const bool repeatNeutral = repeatTarget <= 0.0f && ! repeating;
        const bool gateNeutral = gateTarget <= 0.0f && depth <= 0.0f && gateGain >= 1.0f;

        const bool going = fc.isPlaying || fc.isRendering;
        const auto& sequence = edit.tempoSequence.getInternalSequence();
        const double bpm = juce::jlimit (20.0, 400.0, going ? sequence.getBpmAt (fc.editTime.getStart())
                                                            : pan::songBpm.load());
        const double beatsPerSample = bpm / 60.0 / sampleRate;
        const double beat = going ? sequence.toBeats (fc.editTime.getStart()).inBeats() : freeBeat;
        freeBeat = std::fmod (beat + fc.bufferNumSamples * beatsPerSample, 64.0);

        if (filterNeutral && echoNeutral && repeatNeutral && gateNeutral)
        {
            // Nothing to do: the sound is left as it is.
            filterRunning = false;
            return;
        }

        const int channels = juce::jmin (2, fc.destBuffer->getNumChannels());
        float* data[2] = { fc.destBuffer->getWritePointer (0, fc.bufferStartSample),
                           fc.destBuffer->getWritePointer (channels > 1 ? 1 : 0, fc.bufferStartSample) };
        const int n = fc.bufferNumSamples;

        // Settings glide to where they are wanted (about 20 ms), so a
        // finger moving makes no clicks.
        const float glide = (float) (1.0 - std::exp (-1.0 / (0.02 * sampleRate)));
        const float fastGlide = (float) (1.0 - std::exp (-1.0 / (0.002 * sampleRate)));

        // The beat repeat: the length wanted now, in samples.
        const int repeatIndex = juce::roundToInt (repeatLength->getCurrentValue());
        const int wantedLength = juce::jlimit (16, repeatBuffer.getNumSamples() - 1,
                                               (int) std::lround (plainBeats (repeatIndex) * 60.0 / bpm * sampleRate));

        if (repeatTarget > 0.0f && (! repeating || repeatIndexNow != repeatIndex))
        {
            // Turned up, or another length chosen: what comes now is caught.
            repeating = true;
            repeatIndexNow = repeatIndex;
            repeatLengthNow = wantedLength;
            caught = 0;
            playAt = 0;
        }

        const int echoIndex = juce::roundToInt (echoTime->getCurrentValue());
        const float echoWanted = (float) juce::jlimit (16.0, (double) echoBuffer.getNumSamples() - 4.0,
                                                       echoBeats (echoIndex) * 60.0 / bpm * sampleRate);

        if (echoDelay <= 0.0f)
            echoDelay = echoWanted;

        const double gateBeats = plainBeats (juce::roundToInt (gateRate->getCurrentValue()));
        const int echoSize = echoBuffer.getNumSamples();
        float tailPeak = 0.0f;

        for (int i = 0; i < n; ++i)
        {
            cut += (cutTarget - cut) * glide;
            res += (resTarget - res) * glide;
            send += (echoTarget - send) * glide;
            mix += (repeatTarget - mix) * fastGlide * 0.25f;
            depth += (gateTarget - depth) * glide;
            echoDelay += (echoWanted - echoDelay) * glide * 0.25f;

            if (std::abs (cut - cutTarget) < 1.0e-5f)        cut = cutTarget;
            if (std::abs (res - resTarget) < 1.0e-5f)        res = resTarget;
            if (std::abs (send - echoTarget) < 1.0e-5f)      send = echoTarget;
            if (std::abs (mix - repeatTarget) < 1.0e-5f)     mix = repeatTarget;
            if (std::abs (depth - gateTarget) < 1.0e-5f)     depth = gateTarget;

            // ----- the beat repeat -----
            float wet[2] = { data[0][i], data[1][i] };

            if (repeating)
            {
                const int len = repeatLengthNow;
                const int fade = juce::jmax (1, juce::jmin (64, len / 4));
                int pos;

                if (caught < len)
                {
                    for (int c = 0; c < 2; ++c)
                        repeatBuffer.setSample (c, caught, data[c][i]);

                    pos = caught++;
                }
                else
                {
                    for (int c = 0; c < 2; ++c)
                        wet[c] = repeatBuffer.getSample (c, playAt);

                    pos = playAt;
                    playAt = (playAt + 1) % len;
                }

                // Each time round starts and ends softly: no click at the seam.
                const float edge = juce::jmin (1.0f, (float) pos / (float) fade, (float) (len - 1 - pos) / (float) fade);

                for (int c = 0; c < 2; ++c)
                    data[c][i] = data[c][i] * (1.0f - mix) + wet[c] * edge * mix;

                if (repeatTarget <= 0.0f && mix <= 0.0f)
                    repeating = false;
            }

            // ----- the filter (a state-variable low-pass) -----
            if (! (cut >= 0.999f && res <= 0.001f && cutTarget >= 0.999f && resTarget <= 0.001f))
            {
                if (! filterRunning)
                {
                    for (int c = 0; c < 2; ++c)
                        ic1[c] = ic2[c] = 0.0f;

                    filterRunning = true;
                }

                if ((i & 15) == 0)
                {
                    const double hz = juce::jmin (0.45 * sampleRate, 40.0 * std::pow (500.0, (double) cut));
                    g = (float) std::tan (juce::MathConstants<double>::pi * hz / sampleRate);
                    k = 1.0f / (0.7071f + res * 11.0f);
                    a1 = 1.0f / (1.0f + g * (g + k));
                    a2 = g * a1;
                    a3 = g * a2;
                }

                for (int c = 0; c < 2; ++c)
                {
                    const float v0 = data[c][i];
                    const float v3 = v0 - ic2[c];
                    const float v1 = a1 * ic1[c] + a2 * v3;
                    const float v2 = ic2[c] + a2 * ic1[c] + a3 * v3;
                    ic1[c] = 2.0f * v1 - ic1[c];
                    ic2[c] = 2.0f * v2 - ic2[c];
                    data[c][i] = v2;
                }
            }
            else
            {
                filterRunning = false;
            }

            // ----- the gate, in time with the song -----
            if (! (depth <= 0.0f && gateTarget <= 0.0f && gateGain >= 1.0f))
            {
                const double phase = std::fmod (beat + i * beatsPerSample, gateBeats) / gateBeats;
                const float wanted = phase < 0.5 ? 1.0f : 1.0f - depth;
                gateGain += (wanted - gateGain) * fastGlide;

                if (gateGain > 0.99999f && wanted >= 1.0f)
                    gateGain = 1.0f;

                for (int c = 0; c < 2; ++c)
                    data[c][i] *= gateGain;
            }

            // ----- the echo, in time with the song -----
            if (! (send <= 0.0f && echoTarget <= 0.0f && echoSilent))
            {
                echoSilent = false;
                const float feedback = 0.35f + 0.3f * send;
                float readAt = (float) echoWrite - echoDelay;

                while (readAt < 0.0f)
                    readAt += (float) echoSize;

                const int r0 = (int) readAt;
                const int r1 = (r0 + 1) % echoSize;
                const float frac = readAt - (float) r0;

                for (int c = 0; c < 2; ++c)
                {
                    const float delayed = echoBuffer.getSample (c, r0) * (1.0f - frac) + echoBuffer.getSample (c, r1) * frac;
                    echoBuffer.setSample (c, echoWrite, data[c][i] * send + delayed * feedback);
                    data[c][i] += delayed;
                    tailPeak = juce::jmax (tailPeak, std::abs (delayed));
                }

                echoWrite = (echoWrite + 1) % echoSize;
            }
        }

        // The last echo has died away: the echo is quiet until turned up again.
        if (send <= 0.0f && echoTarget <= 0.0f && ! echoSilent && tailPeak < 1.0e-5f)
        {
            echoBuffer.clear();
            echoSilent = true;
        }
    }

    juce::CachedValue<float> cutoffValue, resonanceValue, echoValue, echoTimeValue, repeatValue, repeatLengthValue,
                             gateValue, gateRateValue;
    te::AutomatableParameter::Ptr cutoff, resonance, echo, echoTime, repeat, repeatLength, gate, gateRate;

private:
    te::AutomatableParameter::Ptr percent (const char* id, const char* name, juce::CachedValue<float>& value)
    {
        auto p = addParam (id, name, { 0.0f, 100.0f },
                           [] (float v)                  { return juce::String (juce::roundToInt (v)) + " percent"; },
                           [] (const juce::String& s)    { return juce::jlimit (0.0f, 100.0f, s.getFloatValue()); });
        p->attachToCurrentValue (value);
        return p;
    }

    te::AutomatableParameter::Ptr choice (const char* id, const char* name, const juce::StringArray& names,
                                          juce::CachedValue<float>& value)
    {
        auto* p = new te::DiscreteLabelledParameter (id, name, *this, { 0.0f, float (names.size() - 1) },
                                                     names.size(), names);
        p->valueToStringFunction = [names] (float v)
        {
            return names[juce::jlimit (0, names.size() - 1, juce::roundToInt (v))];
        };
        p->stringToValueFunction = [names] (const juce::String& s)
        {
            return (float) juce::jmax (0, names.indexOf (s.trim(), true));
        };
        addAutomatableParameter (p);
        p->attachToCurrentValue (value);
        return p;
    }

    void clearAll()
    {
        echoBuffer.clear();
        repeatBuffer.clear();
        echoWrite = 0;
        echoDelay = 0.0f;
        echoSilent = true;
        repeating = false;
        caught = playAt = 0;
        for (int c = 0; c < 2; ++c)
            ic1[c] = ic2[c] = 0.0f;
        filterRunning = false;
        // The settings start where they are, not gliding there.
        cut = juce::jlimit (0.0f, 1.0f, cutoff->getCurrentValue() / 100.0f);
        res = juce::jlimit (0.0f, 1.0f, resonance->getCurrentValue() / 100.0f);
        send = juce::jlimit (0.0f, 1.0f, echo->getCurrentValue() / 100.0f);
        mix = 0.0f;
        depth = juce::jlimit (0.0f, 1.0f, gate->getCurrentValue() / 100.0f);
        gateGain = 1.0f;
    }

    juce::AudioBuffer<float> echoBuffer, repeatBuffer;
    int echoWrite = 0;
    float echoDelay = 0.0f;
    bool echoSilent = true;

    bool repeating = false;
    int repeatIndexNow = -1, repeatLengthNow = 0, caught = 0, playAt = 0;

    bool filterRunning = false;
    float ic1[2] {}, ic2[2] {};
    float g = 0.0f, k = 1.0f, a1 = 0.0f, a2 = 0.0f, a3 = 0.0f;

    float cut = 1.0f, res = 0.0f, send = 0.0f, mix = 0.0f, depth = 0.0f, gateGain = 1.0f;
    double freeBeat = 0.0;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (TouchEffects)
};

inline void registerTypes (te::Engine& engine)
{
    engine.getPluginManager().createBuiltInType<TouchEffects>();
}
} // namespace touchfx
