/*
    mixer.h: the mixing console's parts in the engine: a channel's input
    trim and phase, its stereo width, and the meters of every track, bus
    and the whole song. Part of sona-studio-engine: main.cpp includes it
    once, inside its unnamed namespace, after mix.h.

    - ChannelInput ("sonaChannelInput"): input trim (decibels) and phase
      invert (left, right or both), right after a track's instrument (or a
      bus's return), before its effects. Made the first time a track has a
      trim or an invert, as pan.h's TrackPan is, so a track that never had
      one sounds exactly as before.
    - ChannelWidth ("sonaChannelWidth"): the stereo width, 0 (mono) to 200
      percent, after the effects and before the pan, mute and volume. Made
      the first time the width is not 100.
    - Meter ("sonaMeter"): the last plugin of every track and bus, and of
      the whole song (there it counts the master volume that comes after
      it, Tracktion's master volume being applied after the song's own
      plugins). It measures without changing the sound: the loudest
      sample, the true peak (four times oversampled, ITU-R BS.1770 annex
      2), loudness as streaming services measure it (momentary 400 ms,
      short-term 3 s, integrated with its gates), how many times the sound
      went over 0 dB and by how much, the loudest moment and where, and
      how alike left and right are (correlation: 1 the same, 0 unrelated,
      below 0 opposite, which cancels when heard in mono).

    The window asks for them only when someone presses a key, and after
    playing ("meters"); nothing is said by itself.

    The meters are written on the audio thread and read on the message
    thread: each figure is an atomic, the integrated loudness is a
    histogram of atomic counts, and "reset" is a flag the audio thread
    acts on at its next block.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

namespace mixer
{
inline float dbOf (double gain, float floorDb = -150.0f)
{
    return gain > 0.0 ? (float) juce::jmax ((double) floorDb, 20.0 * std::log10 (gain)) : floorDb;
}

//==============================================================================
/* Input trim and phase invert. */
class ChannelInput  : public te::Plugin
{
public:
    ChannelInput (te::PluginCreationInfo info) : te::Plugin (info) {}
    ~ChannelInput() override   { notifyListenersOfDeletion(); }

    static const char* getPluginName()      { return "Channel input"; }
    static inline const char* xmlTypeName = "sonaChannelInput";

    juce::String getName() const override                   { return "Channel input"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Input"; }
    juce::String getSelectableDescription() override        { return "Channel input"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}
    bool canBeAddedToClip() override                        { return false; }

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        gain.reset (info.sampleRate, 0.02);
        gain.setCurrentAndTargetValue (juce::Decibels::decibelsToGain (trimDb.load()));
    }

    /* trim: decibels; invert: 0 none, 1 left, 2 right, 3 both. */
    void set (float trim, int inv)
    {
        trimDb = juce::jlimit (-24.0f, 24.0f, trim);
        invert = juce::jlimit (0, 3, inv);
    }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr)
            return;

        gain.setTargetValue (juce::Decibels::decibelsToGain (trimDb.load()));
        const int inv = invert.load();
        const int channels = juce::jmin (2, fc.destBuffer->getNumChannels());

        if (inv == 0 && gain.getTargetValue() == 1.0f && ! gain.isSmoothing())
            return;

        for (int i = 0; i < fc.bufferNumSamples; ++i)
        {
            const float g = gain.getNextValue();

            for (int c = 0; c < channels; ++c)
            {
                const bool flip = (c == 0 && (inv & 1)) || (c == 1 && (inv & 2)) || (channels == 1 && inv != 0);
                fc.destBuffer->getWritePointer (c, fc.bufferStartSample)[i] *= flip ? -g : g;
            }
        }
    }

private:
    std::atomic<float> trimDb { 0.0f };
    std::atomic<int> invert { 0 };
    juce::SmoothedValue<float> gain { 1.0f };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (ChannelInput)
};

//==============================================================================
/* Mid and side: width 0 is mono, 1 as it is, 2 twice as wide. */
inline void applyWidth (float* l, float* r, int n, float width) noexcept
{
    for (int i = 0; i < n; ++i)
    {
        const float m = 0.5f * (l[i] + r[i]);
        const float s = 0.5f * (l[i] - r[i]) * width;
        l[i] = m + s;
        r[i] = m - s;
    }
}

class ChannelWidth  : public te::Plugin
{
public:
    ChannelWidth (te::PluginCreationInfo info) : te::Plugin (info) {}
    ~ChannelWidth() override   { notifyListenersOfDeletion(); }

    static const char* getPluginName()      { return "Channel width"; }
    static inline const char* xmlTypeName = "sonaChannelWidth";

    juce::String getName() const override                   { return "Channel width"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Width"; }
    juce::String getSelectableDescription() override        { return "Channel width"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}
    bool canBeAddedToClip() override                        { return false; }
    void initialise (const te::PluginInitialisationInfo&) override {}

    void set (float w)      { width = juce::jlimit (0.0f, 2.0f, w); }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr || fc.destBuffer->getNumChannels() < 2)
            return;

        const float w = width.load();

        if (std::abs (w - 1.0f) < 0.0001f)
            return;

        applyWidth (fc.destBuffer->getWritePointer (0, fc.bufferStartSample),
                    fc.destBuffer->getWritePointer (1, fc.bufferStartSample), fc.bufferNumSamples, w);
    }

private:
    std::atomic<float> width { 1.0f };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (ChannelWidth)
};

//==============================================================================
/* A biquad, direct form 1 in doubles (the K-weighting needs the
   precision at low frequencies). */
struct Biquad
{
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double x1 = 0, x2 = 0, y1 = 0, y2 = 0;

    double process (double x) noexcept
    {
        const double y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
        x2 = x1; x1 = x; y2 = y1; y1 = y;
        return y;
    }

    void clear() noexcept    { x1 = x2 = y1 = y2 = 0; }
};

/* The two filters of ITU-R BS.1770's K-weighting, for any sample rate
   (the formulas libebur128 uses). */
inline void kWeighting (double fs, Biquad& shelf, Biquad& highPass)
{
    double f0 = 1681.974450955533, G = 3.999843853973347, Q = 0.7071752369554196;
    double K = std::tan (juce::MathConstants<double>::pi * f0 / fs);
    const double Vh = std::pow (10.0, G / 20.0);
    const double Vb = std::pow (Vh, 0.4996667741545416);
    double a0 = 1.0 + K / Q + K * K;
    shelf.b0 = (Vh + Vb * K / Q + K * K) / a0;
    shelf.b1 = 2.0 * (K * K - Vh) / a0;
    shelf.b2 = (Vh - Vb * K / Q + K * K) / a0;
    shelf.a1 = 2.0 * (K * K - 1.0) / a0;
    shelf.a2 = (1.0 - K / Q + K * K) / a0;

    f0 = 38.13547087602444; Q = 0.5003270373238773;
    K = std::tan (juce::MathConstants<double>::pi * f0 / fs);
    a0 = 1.0 + K / Q + K * K;
    highPass.b0 = 1.0; highPass.b1 = -2.0; highPass.b2 = 1.0;
    highPass.a1 = 2.0 * (K * K - 1.0) / a0;
    highPass.a2 = (1.0 - K / Q + K * K) / a0;
}

/* Four times oversampling for the true peak: a windowed sinc in four
   phases of 12 taps. */
struct TruePeak
{
    static constexpr int factor = 4, taps = 12;
    float h[factor][taps] {};
    float hist[taps] {};
    int pos = 0;

    void prepare()
    {
        const int n = factor * taps;

        for (int k = 0; k < n; ++k)
        {
            const double t = (k - (n - 1) / 2.0) / factor;
            const double sinc = std::abs (t) < 1e-9 ? 1.0 : std::sin (juce::MathConstants<double>::pi * t)
                                                                / (juce::MathConstants<double>::pi * t);
            const double w = 0.5 - 0.5 * std::cos (juce::MathConstants<double>::twoPi * (k + 0.5) / n);
            h[k % factor][k / factor] = (float) (sinc * w);
        }

        // Each phase passes a steady level as it is.
        for (auto& phase : h)
        {
            float sum = 0;

            for (float v : phase)
                sum += v;

            if (sum > 0.0001f)
                for (float& v : phase)
                    v /= sum;
        }

        clear();
    }

    void clear()    { std::fill (std::begin (hist), std::end (hist), 0.0f); pos = 0; }

    /* The loudest of the four points between this sample and the last. */
    float push (float x) noexcept
    {
        hist[pos] = x;
        float most = 0;

        for (int p = 0; p < factor; ++p)
        {
            float acc = 0;

            for (int k = 0; k < taps; ++k)
                acc += h[p][k] * hist[(pos - k + taps) % taps];

            most = std::max (most, std::abs (acc));
        }

        pos = (pos + 1) % taps;
        return std::max (most, std::abs (x));
    }
};

//==============================================================================
/* The meter. Everything is measured after whatever is before it in the
   plugin list; "masterVolume", when given, is a gain applied after it
   that is counted in (the whole song's). */
class Meter  : public te::Plugin
{
public:
    Meter (te::PluginCreationInfo info) : te::Plugin (info)
    {
        for (auto& b : histogram)
            b = 0;
    }

    ~Meter() override   { notifyListenersOfDeletion(); }

    static const char* getPluginName()      { return "Meter"; }
    static inline const char* xmlTypeName = "sonaMeter";

    juce::String getName() const override                   { return "Meter"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Meter"; }
    juce::String getSelectableDescription() override        { return "Meter"; }
    int getNumOutputChannelsGivenInputs (int n) override    { return juce::jmin (n, 2); }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}
    bool canBeAddedToClip() override                        { return false; }

    te::VolumeAndPanPlugin* masterVolume = nullptr;
    std::function<double (double)> toBeats;     // edit time in seconds to beats (main.cpp)

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        rate = info.sampleRate > 0 ? info.sampleRate : 44100.0;

        for (int c = 0; c < 2; ++c)
        {
            kWeighting (rate, shelf[c], highPass[c]);
            peaks[c].prepare();
        }

        subBlock = juce::jmax (1, juce::roundToInt (rate / 10.0));     // 100 ms
        resetNow();
    }

    /* Asked from the message thread: everything starts again at the next
       block. */
    void reset()    { resetWanted = true; }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr || fc.bufferNumSamples <= 0)
            return;

        if (resetWanted.exchange (false))
            resetNow();

        const int channels = fc.destBuffer->getNumChannels();

        if (channels < 1)
            return;

        const float* l = fc.destBuffer->getReadPointer (0, fc.bufferStartSample);
        const float* r = fc.destBuffer->getReadPointer (juce::jmin (1, channels - 1), fc.bufferStartSample);
        const float g = masterVolume != nullptr ? juce::Decibels::decibelsToGain (masterVolume->getVolumeDb(), -100.0f)
                                                : 1.0f;
        const bool playing = fc.isPlaying;
        const double blockStart = fc.editTime.getStart().inSeconds();
        float blockPeak = 0, blockTrue = 0;

        for (int i = 0; i < fc.bufferNumSamples; ++i)
        {
            const float xl = l[i] * g, xr = r[i] * g;
            const float a = std::max (std::abs (xl), std::abs (xr));
            const float tp = std::max (peaks[0].push (xl), peaks[1].push (xr));
            blockPeak = std::max (blockPeak, a);
            blockTrue = std::max (blockTrue, tp);

            if (a > peakMaxNow)
            {
                peakMaxNow = a;

                if (playing)
                    peakSeconds = blockStart + i / rate;
            }

            // Over 0 dB: counted once for each time it goes over (it must
            // stay under for a tenth of a second before the next counts).
            if (a > 1.0f)
            {
                if (! inOver)
                {
                    inOver = true;
                    overs.store (overs.load() + 1);
                }

                underFor = 0;
                overMax = std::max (overMax, a);
            }
            else if (inOver && ++underFor > subBlock)
            {
                inOver = false;
            }

            const double kl = highPass[0].process (shelf[0].process (xl));
            const double kr = highPass[1].process (shelf[1].process (xr));
            sumK += kl * kl + (channels > 1 ? kr * kr : 0.0);
            sumLL += (double) xl * xl;
            sumRR += (double) xr * xr;
            sumLR += (double) xl * xr;

            if (++inSub >= subBlock)
                endSubBlock (playing, blockStart + (i + 1) / rate);
        }

        peakNow.store (std::max (peakNow.load(), blockPeak));
        truePeakNow.store (std::max (truePeakNow.load(), blockTrue));
        peakMax.store (peakMaxNow);
        peakAt.store (peakSeconds);
        truePeakMax.store (std::max (truePeakMax.load(), blockTrue));
        overMaxOut.store (overMax);
    }

    /* What the window is told: {"peak_now", "peak", "true_peak",
       "true_peak_now", "momentary", "short", "integrated", "overs",
       "over_db", "loudest_short", "loudest_beat", "peak_beat",
       "correlation", "correlation_lowest"} in decibels and LUFS; -150
       for nothing. "*_now" since the last time it was asked. */
    juce::var report()
    {
        auto reply = Reply();
        reply.set ("peak_now", dbOf (peakNow.exchange (0.0f)))
             .set ("true_peak_now", dbOf (truePeakNow.exchange (0.0f)))
             .set ("peak", dbOf (peakMax.load()))
             .set ("true_peak", dbOf (truePeakMax.load()))
             .set ("momentary", momentary.load())
             .set ("short", shortTerm.load())
             .set ("integrated", integrated())
             .set ("overs", overs.load())
             .set ("over_db", dbOf (overMaxOut.load()))
             .set ("loudest_short", loudestShort.load());

        if (toBeats && loudestAt.load() >= 0)
            reply.set ("loudest_beat", toBeats (loudestAt.load()));

        if (toBeats && peakAt.load() >= 0)
            reply.set ("peak_beat", toBeats (peakAt.load()));

        if (correlationNow.load() > -2.0f)
            reply.set ("correlation", correlationNow.load());

        if (correlationLowest.load() < 2.0f)
            reply.set ("correlation_lowest", correlationLowest.load());

        if (correlationAll.load() > -2.0f)
            reply.set ("correlation_all", correlationAll.load());

        return reply.toVar();
    }

private:
    static constexpr int bins = 800;       // 0.1 LU each, from -70 to +10
    static constexpr float floorLufs = -70.0f;

    double rate = 44100.0;
    int subBlock = 4410, inSub = 0;
    Biquad shelf[2], highPass[2];
    TruePeak peaks[2];
    double sumK = 0, sumLL = 0, sumRR = 0, sumLR = 0;
    double ring[30] {};                    // the last 3 seconds, in sub-blocks of 100 ms (mean squares)
    double ringLL[4] {}, ringRR[4] {}, ringLR[4] {};
    int ringCount = 0, ringPos = 0;
    double allLL = 0, allRR = 0, allLR = 0;
    float peakMaxNow = 0, overMax = 0;
    double peakSeconds = -1;
    bool inOver = false;
    int underFor = 0;

    std::atomic<bool> resetWanted { false };
    std::atomic<float> peakNow { 0 }, truePeakNow { 0 }, peakMax { 0 }, truePeakMax { 0 }, overMaxOut { 0 };
    std::atomic<double> peakAt { -1 }, loudestAt { -1 };
    std::atomic<int> overs { 0 };
    std::atomic<float> momentary { -150 }, shortTerm { -150 }, loudestShort { -150 };
    std::atomic<float> correlationNow { -3 }, correlationLowest { 3 }, correlationAll { -3 };
    std::atomic<uint32_t> histogram[bins];

    void resetNow()
    {
        for (int c = 0; c < 2; ++c)
        {
            shelf[c].clear();
            highPass[c].clear();
            peaks[c].clear();
        }

        sumK = sumLL = sumRR = sumLR = 0;
        allLL = allRR = allLR = 0;
        std::fill (std::begin (ring), std::end (ring), 0.0);
        std::fill (std::begin (ringLL), std::end (ringLL), 0.0);
        std::fill (std::begin (ringRR), std::end (ringRR), 0.0);
        std::fill (std::begin (ringLR), std::end (ringLR), 0.0);
        ringCount = ringPos = inSub = 0;
        peakMaxNow = overMax = 0;
        peakSeconds = -1;
        inOver = false;
        underFor = 0;
        peakNow = truePeakNow = peakMax = truePeakMax = overMaxOut = 0;
        peakAt = loudestAt = -1;
        overs = 0;
        momentary = shortTerm = loudestShort = -150;
        correlationNow = -3;
        correlationLowest = 3;
        correlationAll = -3;

        for (auto& b : histogram)
            b = 0;
    }

    static float lufsOf (double meanSquare)
    {
        return meanSquare > 1e-15 ? (float) (-0.691 + 10.0 * std::log10 (meanSquare)) : -150.0f;
    }

    static float correlationOf (double ll, double rr, double lr)
    {
        if (ll < 1e-12 || rr < 1e-12)
            return ll < 1e-12 && rr < 1e-12 ? -3.0f : 0.0f;       // one side silent: unrelated

        return (float) juce::jlimit (-1.0, 1.0, lr / std::sqrt (ll * rr));
    }

    void endSubBlock (bool playing, double atSeconds)
    {
        ring[ringPos % 30] = sumK / inSub;
        ringLL[ringPos % 4] = sumLL;
        ringRR[ringPos % 4] = sumRR;
        ringLR[ringPos % 4] = sumLR;
        allLL += sumLL; allRR += sumRR; allLR += sumLR;
        ++ringPos;
        ringCount = std::min (ringCount + 1, 30);
        sumK = sumLL = sumRR = sumLR = 0;
        inSub = 0;

        // Momentary: the last 400 ms; short-term: the last 3 s.
        double m = 0, s = 0;
        const int nm = std::min (ringCount, 4);

        for (int k = 1; k <= nm; ++k)
            m += ring[(ringPos - k + 30) % 30];

        for (int k = 1; k <= ringCount; ++k)
            s += ring[(ringPos - k + 30) % 30];

        const float mom = lufsOf (m / nm);
        const float st = lufsOf (s / ringCount);
        momentary = mom;
        shortTerm = st;

        // Integrated: every 400 ms block (a new one each 100 ms), gated.
        if (ringCount >= 4 && mom > floorLufs)
        {
            const int bin = juce::jlimit (0, bins - 1, (int) ((mom - floorLufs) * 10.0f));
            histogram[bin].store (histogram[bin].load() + 1);
        }

        if (playing && ringCount >= 30 && st > loudestShort.load())
        {
            loudestShort = st;
            loudestAt = atSeconds - 3.0;      // where those three seconds began
        }

        double ll = 0, rr = 0, lr = 0;

        for (int k = 0; k < std::min (ringCount, 4); ++k)
        {
            ll += ringLL[k]; rr += ringRR[k]; lr += ringLR[k];
        }

        const float c = correlationOf (ll, rr, lr);
        correlationNow = c;

        // The lowest of the moments loud enough to matter (above -40 dB).
        const double samples = std::min (ringCount, 4) * (double) subBlock;

        if (c > -2.0f && samples > 0 && (ll + rr) / (2.0 * samples) > 1e-4)
            correlationLowest = std::min (correlationLowest.load(), c);

        correlationAll = correlationOf (allLL, allRR, allLR);
    }

    float integrated()
    {
        uint32_t counts[bins];
        double total = 0, n = 0;

        for (int b = 0; b < bins; ++b)
        {
            counts[b] = histogram[b].load();

            if (counts[b] > 0)
            {
                total += counts[b] * std::pow (10.0, (floorLufs + (b + 0.5) / 10.0 + 0.691) / 10.0);
                n += counts[b];
            }
        }

        if (n <= 0)
            return -150.0f;

        const float relative = lufsOf (total / n) - 10.0f;
        total = n = 0;

        for (int b = 0; b < bins; ++b)
        {
            const float at = floorLufs + (b + 0.5f) / 10.0f;

            if (counts[b] > 0 && at > relative)
            {
                total += counts[b] * std::pow (10.0, (at + 0.691) / 10.0);
                n += counts[b];
            }
        }

        return n > 0 ? lufsOf (total / n) : -150.0f;
    }

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (Meter)
};

inline void registerTypes (te::Engine& engine)
{
    auto& pm = engine.getPluginManager();
    pm.createBuiltInType<ChannelInput>();
    pm.createBuiltInType<ChannelWidth>();
    pm.createBuiltInType<Meter>();
}

//==============================================================================
/* A track's input trim and phase: made when first needed, then kept (and
   set back to nothing when no longer wanted). Right after "first" (the
   instrument or a bus's return), or first of all. */
inline void setInput (te::Edit& edit, te::PluginList& list, te::Plugin::Ptr& input, te::Plugin* first,
                      float trimDb, int invert)
{
    const bool wanted = std::abs (trimDb) > 0.0001f || invert != 0;

    if (input == nullptr && ! wanted)
        return;

    if (input == nullptr)
    {
        input = edit.getPluginCache().createNewPlugin (ChannelInput::xmlTypeName, {});

        if (input == nullptr)
            return;
    }

    if (auto* p = dynamic_cast<ChannelInput*> (input.get()))
        p->set (trimDb, invert);

    const int at = first != nullptr && list.indexOf (first) >= 0 ? list.indexOf (first) + 1 : 0;

    if (list.indexOf (input.get()) != at)
    {
        if (list.indexOf (input.get()) >= 0)
            input->removeFromParent();

        list.insertPlugin (input, at, nullptr);
    }
}

/* A track's width (0 to 2): just before its pan, mute and volume. */
inline void setWidth (te::Edit& edit, te::AudioTrack& track, te::Plugin::Ptr& width, float w,
                      te::Plugin* panner, te::Plugin* gate)
{
    if (width == nullptr && std::abs (w - 1.0f) < 0.0001f)
        return;

    if (width == nullptr)
    {
        width = edit.getPluginCache().createNewPlugin (ChannelWidth::xmlTypeName, {});

        if (width == nullptr)
            return;

        track.pluginList.insertPlugin (width, mix::mixStart (track, panner, gate), nullptr);
    }

    if (auto* p = dynamic_cast<ChannelWidth*> (width.get()))
        p->set (w);
}

/* The meter, last of all in the list. */
inline Meter* ensureMeter (te::Edit& edit, te::PluginList& list, te::Plugin::Ptr& meter)
{
    if (meter == nullptr)
        meter = edit.getPluginCache().createNewPlugin (Meter::xmlTypeName, {});

    if (meter == nullptr)
        return nullptr;

    if (list.indexOf (meter.get()) != list.size() - 1 || list.indexOf (meter.get()) < 0)
    {
        if (list.indexOf (meter.get()) >= 0)
            meter->removeFromParent();

        list.insertPlugin (meter, -1, nullptr);
    }

    return dynamic_cast<Meter*> (meter.get());
}
} // namespace mixer
