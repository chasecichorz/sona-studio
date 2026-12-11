/*
    Time signatures: where the click plays (Sona Studio's meter.py says
    where the bars are and what is clicked in them).

    The Edit stays in four-four, so that a beat is always a quarter note,
    as everywhere else in the engine and the window. Tracktion's click
    follows te::sonaClickPattern instead (engine/tracktion-click.patch):
    a ClickPattern made from what the window sends with "song":

        "meter": [{"beat": 0, "bar_beats": 3, "clicks": [[0, 2], [1, 1], [2, 1]]},
                  {"beat": 24, "bar_beats": 3, "clicks": [[0, 2], [0.5, 0], ...]}]

    each from where a time signature begins: how long its bars are, and
    where in a bar the click plays and how strongly (2 the first beat of a
    bar, 1 a beat, 0 a quieter eighth between beats in six-eight). A bar
    before beat 0 (a count-in before the song) is one of the first.

    While recording, the bar before the place recording begins is a
    count-in: it clicks as a bar of the time signature recording begins
    in, whatever the bar before it is.

    Patterns are never changed once Tracktion may be reading one: a new
    one takes the old one's place, and the old ones are kept until the
    engine ends (a few, each small).

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

struct ClickPattern  : public te::SonaClickPattern
{
    struct Segment
    {
        double start = 0, length = 4;
        std::vector<std::pair<double, int>> clicks { { 0.0, 2 }, { 1.0, 1 }, { 2.0, 1 }, { 3.0, 1 } };
    };

    std::vector<Segment> segments { Segment() };
    bool countIn = false;
    double countInStart = 0, countInEnd = 0;
    Segment countInBar;

    static constexpr double eps = 1.0e-6;

    /* From the window's "meter"; four-four for anything missing. */
    static std::vector<Segment> read (const juce::var& meter)
    {
        std::vector<Segment> out;

        if (auto* list = meter.getArray())
        {
            for (auto& m : *list)
            {
                Segment s;
                s.start = static_cast<double> (m.getProperty ("beat", 0.0));
                s.length = juce::jlimit (0.25, 64.0, static_cast<double> (m.getProperty ("bar_beats", 4.0)));
                s.clicks.clear();

                if (auto* clicks = m["clicks"].getArray())
                    for (auto& c : *clicks)
                        if (auto* pair = c.getArray(); pair != nullptr && pair->size() == 2)
                        {
                            const double at = static_cast<double> ((*pair)[0]);

                            if (at >= 0 && at < s.length - eps)
                                s.clicks.push_back ({ at, juce::jlimit (0, 2, static_cast<int> ((*pair)[1])) });
                        }

                std::sort (s.clicks.begin(), s.clicks.end());

                if (s.clicks.empty() || s.clicks.front().first > eps)
                    s.clicks.insert (s.clicks.begin(), { 0.0, 2 });

                if (out.empty() ? std::abs (s.start) < eps : s.start > out.back().start + eps)
                    out.push_back (s);
            }
        }

        if (out.empty())
            out.push_back (Segment());

        return out;
    }

    size_t segmentAt (double beat) const
    {
        size_t i = 0;

        for (size_t k = 0; k < segments.size(); ++k)
            if (segments[k].start <= beat + eps)
                i = k;

        return i;
    }

    /* The bar of a beat, 1 the first: for "state". */
    int barOf (double beat) const
    {
        int bar = 1;

        for (size_t k = 0; k < segments.size(); ++k)
        {
            const auto& s = segments[k];
            const bool last = k + 1 == segments.size();
            const double end = last ? 1.0e12 : segments[k + 1].start;

            if (beat < end - eps || last)
                return bar + (int) std::floor ((beat - s.start) / s.length + eps);

            bar += (int) std::llround ((end - s.start) / s.length);
        }

        return bar;
    }

    /* Within one segment whose bars start at "start": the click at or
       before the beat. */
    static double atOrBeforeIn (const Segment& s, double start, double beat, int& level)
    {
        const double bar = start + std::floor ((beat - start) / s.length + eps) * s.length;
        const double within = beat - bar;
        auto found = s.clicks.front();

        for (auto& c : s.clicks)
            if (c.first <= within + eps)
                found = c;

        level = found.second;
        return bar + found.first;
    }

    /* Within one segment: the click after the beat (maybe the next bar's
       first). */
    static double afterIn (const Segment& s, double start, double beat, int& level)
    {
        const double bar = start + std::floor ((beat - start) / s.length + eps) * s.length;
        const double within = beat - bar;

        for (auto& c : s.clicks)
            if (c.first > within + eps)
            {
                level = c.second;
                return bar + c.first;
            }

        level = s.clicks.front().second;
        return bar + s.length + s.clicks.front().first;
    }

    bool inCountIn (double beat) const
    {
        return countIn && beat >= countInStart - eps && beat < countInEnd - eps;
    }

    double clickAtOrBefore (double beat, int& level) const override
    {
        if (inCountIn (beat))
            return atOrBeforeIn (countInBar, countInStart, beat, level);

        const auto& s = segments[segmentAt (beat)];
        return atOrBeforeIn (s, s.start, beat, level);
    }

    double clickAfter (double beat, int& level) const override
    {
        if (inCountIn (beat))
        {
            const double next = afterIn (countInBar, countInStart, beat, level);

            if (next < countInEnd - eps)
                return next;

            return clickAtOrBefore (countInEnd, level);      // the bar recording begins on: a click on its one
        }

        const size_t i = segmentAt (beat);
        const auto& s = segments[i];
        double next = afterIn (s, s.start, beat, level);

        if (i + 1 < segments.size() && next >= segments[i + 1].start - eps)
        {
            next = segments[i + 1].start;
            level = segments[i + 1].clicks.front().second;
        }

        if (countIn && beat < countInStart - eps && next >= countInStart - eps)
        {
            level = countInBar.clicks.front().second;
            return countInStart;
        }

        return next > beat + eps ? next : beat + 1.0;     // (always on: never the same click again)
    }
};

/* The engine's side: the pattern in use, and the ones kept. */
struct Meter
{
    std::vector<std::unique_ptr<ClickPattern>> kept;
    const ClickPattern* now = nullptr;
    std::vector<ClickPattern::Segment> segments { ClickPattern::Segment() };

    Meter()                 { install (false, 0, 0); }
    ~Meter()                { te::sonaClickPattern = nullptr; }

    void install (bool countIn, double from, double beats)
    {
        auto p = std::make_unique<ClickPattern>();
        p->segments = segments;

        if (countIn && beats > 0)
        {
            const auto& s = p->segments[p->segmentAt (from)];
            p->countIn = true;
            p->countInStart = from - beats;
            p->countInEnd = from;
            p->countInBar = s;
            p->countInBar.length = std::max (beats, 0.25);
        }

        now = p.get();
        te::sonaClickPattern = now;
        kept.push_back (std::move (p));
    }

    /* "meter" of the song command. True if it changed. */
    bool set (const juce::var& meter)
    {
        auto read = ClickPattern::read (meter);
        bool same = read.size() == segments.size();

        for (size_t i = 0; same && i < read.size(); ++i)
            same = std::abs (read[i].start - segments[i].start) < 1.0e-9 && read[i].length == segments[i].length
                    && read[i].clicks == segments[i].clicks;

        if (same)
            return false;

        segments = std::move (read);
        install (now != nullptr && now->countIn, now != nullptr ? now->countInEnd : 0,
                 now != nullptr ? now->countInEnd - now->countInStart : 0);
        return true;
    }

    /* A count-in of "beats" before "from", clicked as a bar of the time
       signature at "from"; or none. */
    void countIn (double from, double beats)    { install (true, from, beats); }
    void noCountIn()                            { if (now == nullptr || now->countIn) install (false, 0, 0); }

    int barOf (double beat) const               { return now->barOf (beat); }

    /* For the tests: the clicks from "from" to "to", [[beat, level]]. */
    juce::var clicks (double from, double to) const
    {
        juce::Array<juce::var> out;
        int level = 1;
        double b = now->clickAtOrBefore (from, level);

        if (b < from - ClickPattern::eps)
            b = now->clickAfter (b, level);

        for (int n = 0; b < to - ClickPattern::eps && n < 10000; ++n)
        {
            juce::Array<juce::var> pair;
            pair.add (b);
            pair.add (level);
            out.add (juce::var (pair));
            b = now->clickAfter (b, level);
        }

        return out;
    }
};
