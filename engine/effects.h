/*
    effects.h: Sona Studio's own effects, there without any pack: an
    equalizer with named bands, a compressor with a knee and makeup, a
    limiter for the whole song, a gate and expander, a de-esser,
    saturation, stereo width, high-pass and low-pass filters with slopes,
    tremolo, vibrato and a flanger. Part of sona-studio-engine: main.cpp
    includes it once, inside its unnamed namespace, after pan.h.

    Each is a Tracktion plugin whose settings are Tracktion parameters, so
    the Settings window, typed values, Backspace, automation and the state
    kept in the song work as for Tracktion's own effects. Every setting
    says its value in words a screen reader reads well ("120 hertz",
    "minus 3 decibels", "4 to 1", "10 milliseconds") and understands
    what is typed ("2.5k", "-3", "minus 3", "4:1").

    The limiter looks 5 milliseconds ahead and the vibrato's delay is 5
    milliseconds; both tell Tracktion so (getLatencySeconds), which delays
    every other track by as much, so they all stay in time (the studio
    check measures it).

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

namespace fx
{
//==============================================================================
// Words for values, and what typed words mean.

inline juce::String trimmed (double v, int places)
{
    auto t = juce::String (v, places);

    if (t.containsChar ('.'))
        t = t.trimCharactersAtEnd ("0").trimCharactersAtEnd (".");

    return t == "-0" ? juce::String ("0") : t;
}

inline juce::String signedWords (double v, int places)
{
    const auto t = trimmed (std::abs (v), places);

    if (t == "0")
        return "0";

    return (v < 0 ? "minus " : "plus ") + t;
}

/* A number out of what was typed: "minus 3" "-3" "+2" "2.5k" "4:1". */
inline float numberIn (const juce::String& typed, bool& ok)
{
    auto s = typed.trim().toLowerCase();
    bool negative = false;

    if (s.startsWith ("minus"))     { negative = true; s = s.substring (5).trim(); }
    else if (s.startsWith ("plus")) { s = s.substring (4).trim(); }

    s = s.replace (",", ".");
    const auto digits = s.initialSectionContainingOnly ("+-.0123456789");
    ok = digits.containsAnyOf ("0123456789");
    double v = digits.getDoubleValue();
    const auto rest = s.substring (digits.length()).trim();

    if (rest.startsWith ("k"))
        v *= 1000.0;

    return (float) (negative ? -v : v);
}

inline juce::String hzWords (float v)
{
    if (v >= 1000.0f)
        return trimmed (v / 1000.0, v >= 10000.0f ? 1 : 2) + " kilohertz";

    return trimmed (v, v < 10.0f ? 2 : 0) + " hertz";
}

inline juce::String dbWords (float v)  { return signedWords (v, 1) + " decibels"; }

inline juce::String msWords (float v)
{
    if (v >= 1000.0f)
        return trimmed (v / 1000.0, 2) + " seconds";

    return trimmed (v, v < 10.0f ? 1 : 0) + " milliseconds";
}

inline juce::String percentWords (float v)  { return trimmed (v, 0) + " percent"; }
inline juce::String ratioWords (float v)    { return v >= 19.95f ? juce::String ("infinity to 1, a hard limit")
                                                                 : trimmed (v, 1) + " to 1"; }
inline juce::String qWords (float v)        { return "Q " + trimmed (v, 2); }

enum class Unit { hz, db, ms, percent, ratio, q, choice, number };

//==============================================================================
/* A setting: its id (kept in the song), its name, range, start, and how
   it is said. centre: the value halfway along (frequencies and times
   move evenly to the ear, not in hertz); 0 for a straight range. */
struct Spec
{
    const char* id;
    const char* name;
    float low, high, start, centre;
    Unit unit;
    juce::StringArray choices = {};
};

class Fx  : public te::Plugin
{
public:
    Fx (te::PluginCreationInfo info, const char* type, const char* name, std::vector<Spec> specs)
        : te::Plugin (info), typeName (type), plainName (name)
    {
        auto um = getUndoManager();

        for (auto& s : specs)
        {
            auto value = std::make_unique<juce::CachedValue<float>>();
            value->referTo (state, s.id, um, s.start);
            te::AutomatableParameter::Ptr p;

            if (s.unit == Unit::choice)
            {
                auto choices = s.choices;
                auto* d = new te::DiscreteLabelledParameter (s.id, s.name, *this, { 0.0f, float (choices.size() - 1) },
                                                             choices.size(), choices);
                d->valueToStringFunction = [choices] (float v)
                {
                    return choices[juce::jlimit (0, choices.size() - 1, juce::roundToInt (v))];
                };
                d->stringToValueFunction = [choices] (const juce::String& t)
                {
                    for (int i = 0; i < choices.size(); ++i)
                        if (choices[i].equalsIgnoreCase (t.trim()) || choices[i].startsWithIgnoreCase (t.trim()))
                            return (float) i;

                    return (float) juce::jlimit (0, choices.size() - 1, t.getIntValue());
                };
                addAutomatableParameter (d);
                p = d;
            }
            else
            {
                juce::NormalisableRange<float> range (s.low, s.high);

                if (s.centre > s.low && s.centre < s.high)
                    range.setSkewForCentre (s.centre);

                const auto unit = s.unit;
                const float low = s.low, high = s.high;
                p = addParam (s.id, s.name, range,
                              [unit] (float v) -> juce::String
                              {
                                  switch (unit)
                                  {
                                      case Unit::hz:      return hzWords (v);
                                      case Unit::db:      return dbWords (v);
                                      case Unit::ms:      return msWords (v);
                                      case Unit::percent: return percentWords (v);
                                      case Unit::ratio:   return ratioWords (v);
                                      case Unit::q:       return qWords (v);
                                      default:            return trimmed (v, 2);
                                  }
                              },
                              [unit, low, high] (const juce::String& t) -> float
                              {
                                  bool ok = false;
                                  float v = numberIn (t.toLowerCase().replace ("q", ""), ok);

                                  if (unit == Unit::hz && t.containsIgnoreCase ("kilo"))
                                      v *= 1000.0f;

                                  if (unit == Unit::ms && t.containsIgnoreCase ("sec") && ! t.containsIgnoreCase ("milli"))
                                      v *= 1000.0f;

                                  return juce::jlimit (low, high, v);
                              });
            }

            p->attachToCurrentValue (*value);
            params.push_back (p);
            values.push_back (std::move (value));
            ids.add (s.id);
        }
    }

    ~Fx() override
    {
        notifyListenersOfDeletion();

        for (auto& p : params)
            p->detachFromCurrentValue();
    }

    juce::String getName() const override                   { return plainName; }
    juce::String getPluginType() override                   { return typeName; }
    juce::String getShortName (int) override                { return plainName; }
    juce::String getSelectableDescription() override        { return plainName; }
    int getNumOutputChannelsGivenInputs (int) override      { return 2; }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    void deinitialise() override                            {}

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        sampleRate = info.sampleRate > 0 ? info.sampleRate : 44100.0;
        prepare();
    }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.destBuffer == nullptr || fc.bufferNumSamples <= 0)
            return;

        auto& buf = *fc.destBuffer;
        float* l = buf.getWritePointer (0, fc.bufferStartSample);
        float* r = buf.getNumChannels() > 1 ? buf.getWritePointer (1, fc.bufferStartSample) : nullptr;

        if (r == nullptr)
        {
            // One channel: worked on as two of the same, the left kept.
            mono.resize ((size_t) fc.bufferNumSamples);
            std::copy (l, l + fc.bufferNumSamples, mono.begin());
            process (l, mono.data(), fc.bufferNumSamples, fc);
            return;
        }

        process (l, r, fc.bufferNumSamples, fc);
    }

    /* A setting by its id, in its own units. */
    float get (int index) const     { return params[(size_t) index]->getCurrentValue(); }

    /* Settings given by id in their own units (a channel strip's preset,
       sounds.py), for an effect that has no state of its own yet. */
    void setValues (const juce::var& values)
    {
        if (auto* obj = values.getDynamicObject())
            for (auto& [name, v] : obj->getProperties())
            {
                const int i = ids.indexOf (name.toString());

                if (i >= 0)
                    params[(size_t) i]->setParameter ((float) static_cast<double> (v), juce::sendNotificationSync);
            }
    }

protected:
    double sampleRate = 44100.0;

    virtual void prepare() {}
    virtual void process (float* l, float* r, int n, const te::PluginRenderContext& fc) = 0;

private:
    juce::String typeName, plainName;
    std::vector<te::AutomatableParameter::Ptr> params;
    std::vector<std::unique_ptr<juce::CachedValue<float>>> values;
    juce::StringArray ids;
    std::vector<float> mono;
};

//==============================================================================
// Filters: RBJ's cookbook biquads, in doubles.

struct Bq
{
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double z1[2] {}, z2[2] {};

    inline float run (int c, float xf) noexcept
    {
        const double x = xf;
        const double y = b0 * x + z1[c];
        z1[c] = b1 * x - a1 * y + z2[c];
        z2[c] = b2 * x - a2 * y;
        return (float) y;
    }

    void clear()    { z1[0] = z1[1] = z2[0] = z2[1] = 0; }

    void set (double nb0, double nb1, double nb2, double na0, double na1, double na2)
    {
        b0 = nb0 / na0; b1 = nb1 / na0; b2 = nb2 / na0; a1 = na1 / na0; a2 = na2 / na0;
    }

    enum Kind { lowPass, highPass, peak, lowShelf, highShelf, bandPass };

    void design (Kind kind, double fs, double f, double q, double gainDb = 0)
    {
        f = juce::jlimit (5.0, fs * 0.49, f);
        const double A = std::pow (10.0, gainDb / 40.0);
        const double w = juce::MathConstants<double>::twoPi * f / fs;
        const double cw = std::cos (w), sw = std::sin (w);
        const double alpha = sw / (2.0 * q);

        switch (kind)
        {
            case lowPass:   set ((1 - cw) / 2, 1 - cw, (1 - cw) / 2, 1 + alpha, -2 * cw, 1 - alpha); break;
            case highPass:  set ((1 + cw) / 2, -(1 + cw), (1 + cw) / 2, 1 + alpha, -2 * cw, 1 - alpha); break;
            case bandPass:  set (alpha, 0, -alpha, 1 + alpha, -2 * cw, 1 - alpha); break;
            case peak:      set (1 + alpha * A, -2 * cw, 1 - alpha * A, 1 + alpha / A, -2 * cw, 1 - alpha / A); break;
            case lowShelf:
            {
                const double s = 2 * std::sqrt (A) * alpha;
                set (A * ((A + 1) - (A - 1) * cw + s), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - s),
                     (A + 1) + (A - 1) * cw + s, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - s);
                break;
            }
            case highShelf:
            {
                const double s = 2 * std::sqrt (A) * alpha;
                set (A * ((A + 1) + (A - 1) * cw + s), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - s),
                     (A + 1) - (A - 1) * cw + s, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - s);
                break;
            }
        }
    }
};

/* Butterworth filters of 12 to 48 dB an octave, as one to four biquads. */
struct Slope
{
    Bq stages[4];
    int count = 0;
    double lastF = -1;
    int lastSlope = -1;

    /* slope: 0 off, 1 12 dB, 2 24 dB, 3 36 dB, 4 48 dB an octave. */
    void design (bool high, double fs, double f, int slope)
    {
        if (std::abs (f - lastF) < 0.01 && slope == lastSlope)
            return;

        static const double qs[5][4] = { {}, { 0.70710678 }, { 0.54119610, 1.30656296 },
                                         { 0.51763809, 0.70710678, 1.93185165 },
                                         { 0.50979558, 0.60134489, 0.89997622, 2.56291545 } };
        slope = juce::jlimit (0, 4, slope);

        if (slope != lastSlope)
            for (auto& s : stages)
                s.clear();

        count = slope;

        for (int i = 0; i < count; ++i)
            stages[i].design (high ? Bq::highPass : Bq::lowPass, fs, f, qs[slope][i]);

        lastF = f;
        lastSlope = slope;
    }

    inline float run (int c, float x) noexcept
    {
        for (int i = 0; i < count; ++i)
            x = stages[i].run (c, x);

        return x;
    }
};

inline const juce::StringArray& slopeNames()
{
    static const juce::StringArray names { "off", "12 decibels an octave", "24 decibels an octave",
                                           "36 decibels an octave", "48 decibels an octave" };
    return names;
}

inline const juce::StringArray& onOff()
{
    static const juce::StringArray names { "off", "on" };
    return names;
}

//==============================================================================
/* The equalizer: low cut, low shelf, three bands in the middle, high
   shelf, high cut, and the level that comes out. */
class Equalizer  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaEq";
    static const char* getPluginName()      { return "Equalizer"; }

    Equalizer (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Equalizer", {
              { "lowcut_slope", "Low cut: slope", 0, 4, 0, 0, Unit::choice, slopeNames() },
              { "lowcut_freq", "Low cut: frequency", 20, 1000, 80, 120, Unit::hz },
              { "lowshelf_freq", "Low shelf: frequency", 30, 1000, 100, 150, Unit::hz },
              { "lowshelf_gain", "Low shelf: boost or cut", -18, 18, 0, 0, Unit::db },
              { "lowmid_freq", "Low middle: frequency", 60, 2000, 300, 350, Unit::hz },
              { "lowmid_gain", "Low middle: boost or cut", -18, 18, 0, 0, Unit::db },
              { "lowmid_q", "Low middle: how narrow", 0.3f, 8, 1, 1.5f, Unit::q },
              { "mid_freq", "Middle: frequency", 200, 8000, 1000, 1200, Unit::hz },
              { "mid_gain", "Middle: boost or cut", -18, 18, 0, 0, Unit::db },
              { "mid_q", "Middle: how narrow", 0.3f, 8, 1, 1.5f, Unit::q },
              { "highmid_freq", "High middle: frequency", 1000, 16000, 3000, 3500, Unit::hz },
              { "highmid_gain", "High middle: boost or cut", -18, 18, 0, 0, Unit::db },
              { "highmid_q", "High middle: how narrow", 0.3f, 8, 1, 1.5f, Unit::q },
              { "highshelf_freq", "High shelf: frequency", 1000, 20000, 8000, 6000, Unit::hz },
              { "highshelf_gain", "High shelf: boost or cut", -18, 18, 0, 0, Unit::db },
              { "highcut_slope", "High cut: slope", 0, 4, 0, 0, Unit::choice, slopeNames() },
              { "highcut_freq", "High cut: frequency", 1000, 20000, 16000, 6000, Unit::hz },
              { "output", "Output level", -18, 18, 0, 0, Unit::db } })
    {}

protected:
    Slope lowCut, highCut;
    Bq bands[5];
    float last[18] {};

    void prepare() override
    {
        lowCut.lastF = highCut.lastF = -1;

        for (auto& b : bands)
            b.clear();

        std::fill (std::begin (last), std::end (last), -12345.0f);
    }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        lowCut.design (true, sampleRate, get (1), juce::roundToInt (get (0)));
        highCut.design (false, sampleRate, get (16), juce::roundToInt (get (15)));

        struct B { int f, g, q; Bq::Kind kind; };
        static const B layout[5] = { { 2, 3, -1, Bq::lowShelf }, { 4, 5, 6, Bq::peak }, { 7, 8, 9, Bq::peak },
                                     { 10, 11, 12, Bq::peak }, { 13, 14, -1, Bq::highShelf } };
        bool on[5];

        for (int b = 0; b < 5; ++b)
        {
            const float f = get (layout[b].f), g = get (layout[b].g), q = layout[b].q >= 0 ? get (layout[b].q) : 0.7071f;
            on[b] = std::abs (g) > 0.01f;

            if (f != last[layout[b].f] || g != last[layout[b].g] || (layout[b].q >= 0 && q != last[layout[b].q]))
            {
                bands[b].design (layout[b].kind, sampleRate, f, q, g);
                last[layout[b].f] = f;
                last[layout[b].g] = g;

                if (layout[b].q >= 0)
                    last[layout[b].q] = q;
            }
        }

        const float out = juce::Decibels::decibelsToGain (get (17));

        for (int i = 0; i < n; ++i)
        {
            float x[2] = { l[i], r[i] };

            for (int c = 0; c < 2; ++c)
            {
                float v = lowCut.run (c, x[c]);

                for (int b = 0; b < 5; ++b)
                    if (on[b])
                        v = bands[b].run (c, v);

                x[c] = highCut.run (c, v) * out;
            }

            l[i] = x[0];
            r[i] = x[1];
        }
    }
};

//==============================================================================
/* The gain a compressor or expander wants, in decibels, for a level. */
inline float compressGain (float levelDb, float threshold, float ratio, float knee) noexcept
{
    const float over = levelDb - threshold;
    const float slope = 1.0f - 1.0f / juce::jmax (1.0f, ratio);

    if (knee > 0.01f && std::abs (over) <= knee * 0.5f)
    {
        const float x = over + knee * 0.5f;
        return -slope * x * x / (2.0f * knee);
    }

    return over > 0 ? -slope * over : 0.0f;
}

inline float coefFor (double ms, double fs)
{
    return (float) std::exp (-1.0 / juce::jmax (1.0, ms * 0.001 * fs));
}

class Compressor  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaCompressor";
    static const char* getPluginName()      { return "Compressor"; }

    Compressor (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Compressor", {
              { "threshold", "Threshold", -60, 0, -18, 0, Unit::db },
              { "ratio", "Ratio", 1, 20, 4, 4, Unit::ratio },
              { "attack", "Attack", 0.1f, 200, 10, 15, Unit::ms },
              { "release", "Release", 10, 2000, 150, 200, Unit::ms },
              { "knee", "Knee", 0, 24, 6, 0, Unit::db },
              { "makeup", "Makeup gain", -12, 24, 0, 0, Unit::db } })
    {}

protected:
    float env = 0;

    void prepare() override     { env = 0; }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        const float threshold = get (0), ratio = get (1), knee = get (4);
        const float att = coefFor (get (2), sampleRate), rel = coefFor (get (3), sampleRate);
        const float makeup = juce::Decibels::decibelsToGain (get (5));

        for (int i = 0; i < n; ++i)
        {
            const float level = juce::Decibels::gainToDecibels (std::max (std::abs (l[i]), std::abs (r[i])), -120.0f);
            const float want = compressGain (level, threshold, ratio, knee);      // <= 0
            env = want < env ? att * env + (1 - att) * want : rel * env + (1 - rel) * want;
            const float g = juce::Decibels::decibelsToGain (env) * makeup;
            l[i] *= g;
            r[i] *= g;
        }
    }
};

//==============================================================================
/* A limiter that looks 5 ms ahead: no sample comes out above the ceiling. */
class Limiter  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaLimiter";
    static const char* getPluginName()      { return "Limiter"; }
    static constexpr double lookaheadMs = 5.0;

    Limiter (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Limiter", {
              { "ceiling", "Ceiling", -12, 0, -1, 0, Unit::db },
              { "gain", "Input gain", 0, 24, 0, 0, Unit::db },
              { "release", "Release", 1, 1000, 100, 100, Unit::ms } })
    {}

    double getLatencySeconds() override     { return lookaheadMs / 1000.0; }

protected:
    int L = 220;
    std::vector<float> dl, dr, need, held;
    int pos = 0, apos = 0;
    double boxSum = 0;
    float gain = 1;

    void prepare() override
    {
        L = juce::jmax (1, juce::roundToInt (lookaheadMs * 0.001 * sampleRate));
        dl.assign ((size_t) L, 0.0f);
        dr.assign ((size_t) L, 0.0f);
        need.assign ((size_t) L + 1, 1.0f);
        held.assign ((size_t) L + 1, 1.0f);
        boxSum = L + 1;
        pos = apos = 0;
        gain = 1;
    }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        const float ceiling = juce::Decibels::decibelsToGain (get (0));
        const float in = juce::Decibels::decibelsToGain (get (1));
        const float rel = 1.0f - coefFor (get (2), sampleRate);
        const int size = L + 1;

        for (int i = 0; i < n; ++i)
        {
            const float xl = l[i] * in, xr = r[i] * in;
            const float a = std::max (std::abs (xl), std::abs (xr));
            need[(size_t) pos] = a > ceiling ? ceiling / a : 1.0f;

            // The lowest gain wanted over the last L + 1 samples...
            float h = 1.0f;

            for (float v : need)
                h = std::min (h, v);

            // ...averaged over L + 1 samples: it has come down all the way
            // by the time the loud sample comes out of the delay, L later.
            boxSum += h - held[(size_t) pos];
            held[(size_t) pos] = h;
            const float smooth = (float) juce::jmin (1.0, boxSum / size);
            gain = smooth < gain ? smooth : gain + (smooth - gain) * rel;
            gain = std::min (gain, smooth);
            pos = (pos + 1) % size;

            const float ol = dl[(size_t) apos], or_ = dr[(size_t) apos];
            dl[(size_t) apos] = xl;
            dr[(size_t) apos] = xr;
            apos = (apos + 1) % L;
            l[i] = ol * gain;
            r[i] = or_ * gain;
        }
    }
};

//==============================================================================
class Gate  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaGate";
    static const char* getPluginName()      { return "Gate"; }

    Gate (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Gate", {
              { "threshold", "Threshold", -80, 0, -40, 0, Unit::db },
              { "range", "How much quieter", 0, 80, 80, 0, Unit::db },
              { "ratio", "Ratio (highest: a gate, lower: an expander)", 1, 20, 20, 4, Unit::ratio },
              { "attack", "Attack", 0.1f, 50, 1, 5, Unit::ms },
              { "hold", "Hold", 0, 500, 50, 50, Unit::ms },
              { "release", "Release", 5, 2000, 150, 200, Unit::ms } })
    {}

protected:
    float env = 0;
    int holdLeft = 0;

    void prepare() override     { env = 0; holdLeft = 0; }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        const float threshold = get (0), range = get (1), ratio = get (2);
        const float att = coefFor (get (3), sampleRate), rel = coefFor (get (5), sampleRate);
        const int hold = juce::roundToInt (get (4) * 0.001f * (float) sampleRate);

        for (int i = 0; i < n; ++i)
        {
            const float level = juce::Decibels::gainToDecibels (std::max (std::abs (l[i]), std::abs (r[i])), -150.0f);
            float want = 0;

            if (level >= threshold)
                holdLeft = hold;
            else if (holdLeft > 0)
                --holdLeft;
            else
                want = ratio >= 19.95f ? -range : juce::jmax (-range, (level - threshold) * (ratio - 1.0f));

            env = want > env ? att * env + (1 - att) * want : rel * env + (1 - rel) * want;
            const float g = juce::Decibels::decibelsToGain (env, -150.0f);
            l[i] *= g;
            r[i] *= g;
        }
    }
};

//==============================================================================
/* The de-esser listens around its frequency and turns the treble down
   while an S is there: out = sound - (1 - g) x its treble, so with
   nothing to do the sound is exactly as it was. */
class DeEsser  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaDeesser";
    static const char* getPluginName()      { return "De-esser"; }

    DeEsser (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "De-esser", {
              { "freq", "Frequency of the S sounds", 2000, 12000, 6500, 6000, Unit::hz },
              { "threshold", "Threshold", -60, 0, -30, 0, Unit::db },
              { "amount", "Most it turns down", 0, 24, 6, 0, Unit::db } })
    {}

protected:
    Bq listen, treble;
    float lastF = -1, env = 0, gr = 0;

    void prepare() override     { lastF = -1; env = 0; gr = 0; listen.clear(); treble.clear(); }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        const float f = get (0), threshold = get (1), amount = get (2);

        if (f != lastF)
        {
            listen.design (Bq::bandPass, sampleRate, f, 2.0);
            treble.design (Bq::highPass, sampleRate, f * 0.7, 0.7071);
            lastF = f;
        }

        const float att = coefFor (1.0, sampleRate), rel = coefFor (60.0, sampleRate);

        for (int i = 0; i < n; ++i)
        {
            const float s = std::abs (listen.run (0, 0.5f * (l[i] + r[i])));
            env = s > env ? att * env + (1 - att) * s : rel * env + (1 - rel) * s;
            const float over = juce::Decibels::gainToDecibels (env, -150.0f) - threshold;
            const float want = over > 0 ? -juce::jmin (amount, over * 0.75f) : 0.0f;
            gr = want < gr ? want : gr + (want - gr) * (1 - rel);
            const float keep = juce::Decibels::decibelsToGain (gr);
            const float hl = treble.run (0, l[i]), hr = treble.run (1, r[i]);
            l[i] -= (1 - keep) * hl;
            r[i] -= (1 - keep) * hr;
        }
    }
};

//==============================================================================
class Saturation  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaSaturation";
    static const char* getPluginName()      { return "Saturation"; }

    static const juce::StringArray& kinds()
    {
        static const juce::StringArray names { "soft, like tape", "hard, like clipping", "warm, like a valve" };
        return names;
    }

    Saturation (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Saturation", {
              { "drive", "Drive", 0, 36, 6, 0, Unit::db },
              { "kind", "Kind", 0, 2, 0, 0, Unit::choice, kinds() },
              { "mix", "How much of it is heard", 0, 100, 100, 0, Unit::percent },
              { "output", "Output level", -24, 12, 0, 0, Unit::db } })
    {}

protected:
    static float shape (int kind, float x) noexcept
    {
        switch (kind)
        {
            case 1:  return juce::jlimit (-1.0f, 1.0f, x);
            case 2:  return x >= 0 ? std::tanh (x) : std::tanh (x * 0.7f) / 0.7f * 0.8f;
            default: return std::tanh (x);
        }
    }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        const float drive = juce::Decibels::decibelsToGain (get (0));
        const int kind = juce::roundToInt (get (1));
        const float wet = get (2) / 100.0f;
        // Louder drive, about the same loudness out.
        const float out = juce::Decibels::decibelsToGain (get (3)) / std::sqrt (drive);

        for (int i = 0; i < n; ++i)
        {
            l[i] = (1 - wet) * l[i] + wet * shape (kind, l[i] * drive) * out;
            r[i] = (1 - wet) * r[i] + wet * shape (kind, r[i] * drive) * out;
        }
    }
};

//==============================================================================
class Imager  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaImager";
    static const char* getPluginName()      { return "Stereo width"; }

    static const juce::StringArray& bassNames()
    {
        static const juce::StringArray names { "off", "below 60 hertz", "below 100 hertz", "below 150 hertz",
                                               "below 200 hertz", "below 300 hertz" };
        return names;
    }

    Imager (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Stereo width", {
              { "width", "Width (0 mono, 100 as it is, 200 twice as wide)", 0, 200, 100, 0, Unit::percent },
              { "bass_mono", "Bass in mono", 0, 5, 0, 0, Unit::choice, bassNames() } })
    {}

protected:
    Bq side;
    int lastBass = -1;

    void prepare() override     { lastBass = -1; side.clear(); }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        static const double freqs[] = { 0, 60, 100, 150, 200, 300 };
        const float w = get (0) / 100.0f;
        const int bass = juce::jlimit (0, 5, juce::roundToInt (get (1)));

        if (bass != lastBass)
        {
            if (bass > 0)
                side.design (Bq::highPass, sampleRate, freqs[bass], 0.7071);

            side.clear();
            lastBass = bass;
        }

        if (bass == 0 && std::abs (w - 1.0f) < 0.0001f)
            return;

        for (int i = 0; i < n; ++i)
        {
            const float m = 0.5f * (l[i] + r[i]);
            float s = 0.5f * (l[i] - r[i]);

            if (bass > 0)
                s = side.run (0, s);

            s *= w;
            l[i] = m + s;
            r[i] = m - s;
        }
    }
};

//==============================================================================
template <bool high>
class Filter  : public Fx
{
public:
    static inline const char* xmlTypeName = high ? "sonaHighPass" : "sonaLowPass";
    static const char* getPluginName()      { return high ? "High-pass filter" : "Low-pass filter"; }

    static const juce::StringArray& slopes()
    {
        static const juce::StringArray names { "12 decibels an octave", "24 decibels an octave",
                                               "36 decibels an octave", "48 decibels an octave" };
        return names;
    }

    Filter (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, getPluginName(), {
              { "freq", "Frequency", high ? 20.0f : 200.0f, high ? 2000.0f : 20000.0f, high ? 80.0f : 8000.0f,
                high ? 150.0f : 3000.0f, Unit::hz },
              { "slope", "Slope", 0, 3, 1, 0, Unit::choice, slopes() } })
    {}

protected:
    Slope filter;

    void prepare() override     { filter.lastF = -1; filter.lastSlope = -1; }

    void process (float* l, float* r, int n, const te::PluginRenderContext&) override
    {
        filter.design (high, sampleRate, get (0), juce::roundToInt (get (1)) + 1);

        for (int i = 0; i < n; ++i)
        {
            l[i] = filter.run (0, l[i]);
            r[i] = filter.run (1, r[i]);
        }
    }
};

using HighPass = Filter<true>;
using LowPass = Filter<false>;

//==============================================================================
/* Where a sweep is: by the song's place while it plays, by itself
   otherwise (as pan.h's Auto pan). In time with the song, "per" beats
   make one cycle; otherwise "hz" cycles a second. */
struct Sweep
{
    double free = 0;

    double phase (const te::PluginRenderContext& fc, te::Edit& edit, double sampleRate, double hz, double perBeats,
                  int n)
    {
        const bool going = fc.isPlaying || fc.isRendering;
        double p;

        if (perBeats > 0 && going)
        {
            const auto& sequence = edit.tempoSequence.getInternalSequence();
            p = sequence.toBeats (fc.editTime.getStart()).inBeats() / perBeats;
            const double bpm = sequence.getBpmAt (fc.editTime.getStart());
            hz = bpm / 60.0 / perBeats;
        }
        else
        {
            if (perBeats > 0)
                hz = pan::songBpm.load() / 60.0 / perBeats;

            p = free;
        }

        free = std::fmod (p + hz * n / sampleRate, 1.0);
        return p - std::floor (p);
    }

    static double rate (const te::PluginRenderContext& fc, te::Edit& edit, double hz, double perBeats)
    {
        if (perBeats > 0)
        {
            const double bpm = (fc.isPlaying || fc.isRendering)
                                   ? edit.tempoSequence.getInternalSequence().getBpmAt (fc.editTime.getStart())
                                   : pan::songBpm.load();
            return bpm / 60.0 / perBeats;
        }

        return hz;
    }
};

inline const juce::StringArray& syncNames()
{
    static const juce::StringArray names { "off, by its speed", "once a bar", "twice a bar", "once a beat",
                                           "twice a beat", "four times a beat" };
    return names;
}

inline double beatsOfSync (int s)
{
    static const double beats[] = { 0, 4, 2, 1, 0.5, 0.25 };
    return beats[juce::jlimit (0, 5, s)];
}

class Tremolo  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaTremolo";
    static const char* getPluginName()      { return "Tremolo"; }

    static const juce::StringArray& shapes()
    {
        static const juce::StringArray names { "smooth", "square, on and off" };
        return names;
    }

    Tremolo (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Tremolo", {
              { "speed", "Speed", 0.1f, 20, 5, 4, Unit::hz },
              { "sync", "In time with the song", 0, 5, 0, 0, Unit::choice, syncNames() },
              { "depth", "Depth", 0, 100, 50, 0, Unit::percent },
              { "shape", "Shape", 0, 1, 0, 0, Unit::choice, shapes() },
              { "stereo", "Left and right in turn", 0, 1, 0, 0, Unit::choice, onOff() } })
    {}

protected:
    Sweep sweep;

    void process (float* l, float* r, int n, const te::PluginRenderContext& fc) override
    {
        const double per = beatsOfSync (juce::roundToInt (get (1)));
        const double hz = Sweep::rate (fc, edit, get (0), per);
        double p = sweep.phase (fc, edit, sampleRate, get (0), per, n);
        const float depth = get (2) / 100.0f;
        const bool square = get (3) >= 0.5f, stereo = get (4) >= 0.5f;

        auto amp = [square] (double ph)
        {
            const double s = std::sin (juce::MathConstants<double>::twoPi * ph);
            return (float) (square ? (s >= 0 ? 1.0 : 0.0) : 0.5 + 0.5 * s);
        };

        for (int i = 0; i < n; ++i)
        {
            const double ph = p + hz * i / sampleRate;
            l[i] *= 1.0f - depth * (1.0f - amp (ph));
            r[i] *= 1.0f - depth * (1.0f - amp (stereo ? ph + 0.5 : ph));
        }
    }
};

/* A delay line read between samples. */
struct Delay
{
    std::vector<float> buf[2];
    int pos = 0;

    void prepare (int size)
    {
        for (auto& b : buf)
            b.assign ((size_t) size, 0.0f);

        pos = 0;
    }

    void write (float a, float b)
    {
        buf[0][(size_t) pos] = a;
        buf[1][(size_t) pos] = b;
        pos = (pos + 1) % (int) buf[0].size();
    }

    /* "back" samples before the last one written. */
    float read (int c, double back) const
    {
        const int size = (int) buf[c].size();
        const double at = pos - 1 - back;
        const int i = (int) std::floor (at);
        const float frac = (float) (at - i);
        const float a = buf[c][(size_t) ((i % size + size) % size)];
        const float b = buf[c][(size_t) (((i + 1) % size + size) % size)];
        return a + (b - a) * frac;
    }
};

class Vibrato  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaVibrato";
    static const char* getPluginName()      { return "Vibrato"; }
    static constexpr double centreMs = 5.0;

    Vibrato (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Vibrato", {
              { "speed", "Speed", 0.1f, 12, 5, 4, Unit::hz },
              { "sync", "In time with the song", 0, 5, 0, 0, Unit::choice, syncNames() },
              { "depth", "Depth", 0, 100, 30, 0, Unit::percent } })
    {}

    double getLatencySeconds() override     { return centreMs / 1000.0; }

protected:
    Delay delay;
    Sweep sweep;

    void prepare() override     { delay.prepare (juce::roundToInt (sampleRate * 0.012) + 4); }

    void process (float* l, float* r, int n, const te::PluginRenderContext& fc) override
    {
        const double per = beatsOfSync (juce::roundToInt (get (1)));
        const double hz = Sweep::rate (fc, edit, get (0), per);
        const double p = sweep.phase (fc, edit, sampleRate, get (0), per, n);
        const double centre = centreMs * 0.001 * sampleRate;
        const double swing = (get (2) / 100.0) * (centre - 2.0);

        for (int i = 0; i < n; ++i)
        {
            delay.write (l[i], r[i]);
            const double back = centre + swing * std::sin (juce::MathConstants<double>::twoPi * (p + hz * i / sampleRate));
            l[i] = delay.read (0, back);
            r[i] = delay.read (1, back);
        }
    }
};

class Flanger  : public Fx
{
public:
    static inline const char* xmlTypeName = "sonaFlanger";
    static const char* getPluginName()      { return "Flanger"; }

    Flanger (te::PluginCreationInfo info)
        : Fx (info, xmlTypeName, "Flanger", {
              { "speed", "Speed", 0.05f, 5, 0.3f, 0.5f, Unit::hz },
              { "sync", "In time with the song", 0, 5, 0, 0, Unit::choice, syncNames() },
              { "depth", "Depth", 0, 100, 70, 0, Unit::percent },
              { "delay", "Delay", 0.5f, 10, 2, 3, Unit::ms },
              { "feedback", "Feedback", -95, 95, 50, 0, Unit::percent },
              { "mix", "How much of it is heard", 0, 100, 50, 0, Unit::percent } })
    {}

protected:
    Delay delay;
    Sweep sweep;
    float fb[2] {};

    void prepare() override     { delay.prepare (juce::roundToInt (sampleRate * 0.025) + 4); fb[0] = fb[1] = 0; }

    void process (float* l, float* r, int n, const te::PluginRenderContext& fc) override
    {
        const double per = beatsOfSync (juce::roundToInt (get (1)));
        const double hz = Sweep::rate (fc, edit, get (0), per);
        const double p = sweep.phase (fc, edit, sampleRate, get (0), per, n);
        const double base = get (3) * 0.001 * sampleRate;
        const double depth = get (2) / 100.0;
        const float feedback = get (4) / 100.0f, wet = get (5) / 100.0f;

        for (int i = 0; i < n; ++i)
        {
            const double sweepNow = 0.5 + 0.5 * std::sin (juce::MathConstants<double>::twoPi * (p + hz * i / sampleRate));
            const double back = 1.0 + base * (1.0 + depth * sweepNow);
            const float a = delay.read (0, back), b = delay.read (1, back);
            delay.write (l[i] + a * feedback, r[i] + b * feedback);
            l[i] = (1 - wet) * l[i] + wet * a;
            r[i] = (1 - wet) * r[i] + wet * b;
        }
    }
};

//==============================================================================
/* The types, in the order the Effects window offers them (sounds.py). */
inline const std::vector<const char*>& types()
{
    static const std::vector<const char*> list { Equalizer::xmlTypeName, Compressor::xmlTypeName,
                                                 Limiter::xmlTypeName, Gate::xmlTypeName, DeEsser::xmlTypeName,
                                                 Saturation::xmlTypeName, Imager::xmlTypeName,
                                                 HighPass::xmlTypeName, LowPass::xmlTypeName,
                                                 Tremolo::xmlTypeName, Vibrato::xmlTypeName,
                                                 Flanger::xmlTypeName };
    return list;
}

inline void registerTypes (te::Engine& engine)
{
    auto& pm = engine.getPluginManager();
    pm.createBuiltInType<Equalizer>();
    pm.createBuiltInType<Compressor>();
    pm.createBuiltInType<Limiter>();
    pm.createBuiltInType<Gate>();
    pm.createBuiltInType<DeEsser>();
    pm.createBuiltInType<Saturation>();
    pm.createBuiltInType<Imager>();
    pm.createBuiltInType<HighPass>();
    pm.createBuiltInType<LowPass>();
    pm.createBuiltInType<Tremolo>();
    pm.createBuiltInType<Vibrato>();
    pm.createBuiltInType<Flanger>();
}
} // namespace fx
