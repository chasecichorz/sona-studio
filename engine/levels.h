#pragma once
/* How loud a sound file is: its loudest sample and where it is, and its
   loudness as streaming services measure it (integrated loudness in LUFS,
   ITU-R BS.1770-4: K-weighting, 400 ms blocks every 100 ms, the absolute
   gate at -70 LUFS and the relative gate 10 LU below). Used by "render"
   (what the window says after "How loud is the song") and "file_peak"
   (normalizing a clip). No Tracktion here, only JUCE's file readers. */

#include <cmath>
#include <vector>

namespace levels
{
/* One biquad (Direct Form I), for the two stages of the K-weighting. */
struct Biquad
{
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double x1 = 0, x2 = 0, y1 = 0, y2 = 0;

    double run (double x)
    {
        const double y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
        x2 = x1; x1 = x; y2 = y1; y1 = y;
        return y;
    }
};

/* The K-weighting for any sample rate: a high shelf of +4 dB from about
   1.5 kHz (the head), then a high pass at 38 Hz (as pyloudnorm and
   libebur128 make them; within a tenth of a decibel of the standard's
   48 kHz numbers). */
inline void kWeighting (double rate, Biquad& shelf, Biquad& highPass)
{
    {
        const double gain = 4.0, q = 1.0 / std::sqrt (2.0), fc = 1500.0;
        const double A = std::pow (10.0, gain / 40.0);
        const double w0 = 2.0 * juce::MathConstants<double>::pi * fc / rate;
        const double alpha = std::sin (w0) / (2.0 * q), c = std::cos (w0), s = 2.0 * std::sqrt (A) * alpha;
        const double a0 = (A + 1) - (A - 1) * c + s;
        shelf.b0 = A * ((A + 1) + (A - 1) * c + s) / a0;
        shelf.b1 = -2 * A * ((A - 1) + (A + 1) * c) / a0;
        shelf.b2 = A * ((A + 1) + (A - 1) * c - s) / a0;
        shelf.a1 = 2 * ((A - 1) - (A + 1) * c) / a0;
        shelf.a2 = ((A + 1) - (A - 1) * c - s) / a0;
    }
    {
        const double q = 0.5, fc = 38.0;
        const double w0 = 2.0 * juce::MathConstants<double>::pi * fc / rate;
        const double alpha = std::sin (w0) / (2.0 * q), c = std::cos (w0);
        const double a0 = 1 + alpha;
        highPass.b0 = (1 + c) / 2 / a0;
        highPass.b1 = -(1 + c) / a0;
        highPass.b2 = (1 + c) / 2 / a0;
        highPass.a1 = -2 * c / a0;
        highPass.a2 = (1 - alpha) / a0;
    }
}

struct Result
{
    bool ok = false;
    double peak = 0;            // the loudest sample, 1 is full level
    double peakSeconds = 0;     // where it is, from the start of what was read
    double lufs = -100;         // integrated loudness; -100 when it is silent
};

/* Reads "frames" frames from "first" on (all of it when frames < 0). */
inline Result measure (juce::AudioFormatReader& reader, juce::int64 first = 0, juce::int64 frames = -1)
{
    Result r;
    const double rate = reader.sampleRate;

    if (rate <= 0 || reader.lengthInSamples <= 0)
        return r;

    first = juce::jlimit<juce::int64> (0, reader.lengthInSamples, first);
    const auto last = frames < 0 ? reader.lengthInSamples : std::min (reader.lengthInSamples, first + frames);
    const int channels = (int) juce::jlimit<unsigned int> (1, 8, reader.numChannels);

    std::vector<Biquad> shelf ((size_t) channels), highPass ((size_t) channels);

    for (int ch = 0; ch < channels; ++ch)
        kWeighting (rate, shelf[(size_t) ch], highPass[(size_t) ch]);

    const auto step = std::max<juce::int64> (1, (juce::int64) std::llround (rate * 0.1));    // 100 ms
    std::vector<double> sums;          // the K-weighted energy of each 100 ms, all channels together
    double sum = 0;
    juce::int64 inStep = 0;
    juce::int64 peakAt = 0;
    float peak = 0;

    const int chunk = 65536;
    juce::AudioBuffer<float> buffer (channels, chunk);

    for (auto pos = first; pos < last; pos += chunk)
    {
        const int n = (int) std::min<juce::int64> (chunk, last - pos);
        buffer.clear();

        if (! reader.read (&buffer, 0, n, pos, true, channels > 1))
            return r;

        for (int i = 0; i < n; ++i)
        {
            for (int ch = 0; ch < channels; ++ch)
            {
                const float x = buffer.getSample (ch, i);

                if (std::abs (x) > peak)
                {
                    peak = std::abs (x);
                    peakAt = pos + i - first;
                }

                const double k = highPass[(size_t) ch].run (shelf[(size_t) ch].run (x));
                sum += k * k;
            }

            if (++inStep == step)
            {
                sums.push_back (sum);
                sum = 0;
                inStep = 0;
            }
        }
    }

    r.ok = true;
    r.peak = peak;
    r.peakSeconds = double (peakAt) / rate;

    // Blocks of 400 ms (four steps), one every 100 ms.
    std::vector<double> blocks;

    for (size_t i = 0; i + 4 <= sums.size(); ++i)
        blocks.push_back ((sums[i] + sums[i + 1] + sums[i + 2] + sums[i + 3]) / double (4 * step));

    if (blocks.empty() && ! sums.empty())
    {
        // Shorter than 400 ms: one block of what there is.
        double all = 0;

        for (auto s : sums)
            all += s;

        blocks.push_back (all / double (sums.size() * (size_t) step));
    }

    auto loudness = [] (double z) { return -0.691 + 10.0 * std::log10 (std::max (z, 1e-20)); };
    double gated = 0;
    int count = 0;

    for (auto z : blocks)
        if (loudness (z) > -70.0)
        {
            gated += z;
            ++count;
        }

    if (count == 0)
        return r;       // silent

    const double relative = loudness (gated / count) - 10.0;
    double kept = 0;
    int keptCount = 0;

    for (auto z : blocks)
        if (loudness (z) > -70.0 && loudness (z) > relative)
        {
            kept += z;
            ++keptCount;
        }

    r.lufs = keptCount > 0 ? loudness (kept / keptCount) : -100.0;
    return r;
}
} // namespace levels
