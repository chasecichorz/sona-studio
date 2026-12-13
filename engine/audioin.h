/*
    audioin.h: recording sound from a microphone, or from any other sound
    input (a USB interface, a line in). Part of sona-studio-engine: main.cpp
    includes it inside its own namespace, after midi.h, and the Studio class
    owns one AudioIn.

    Privacy. Nothing here is opened when the engine starts. A sound input
    is opened by "input_check" (to say how loud it is) and by
    "record_audio", and closed again when the check is over or the
    recording is stopped. In between no input is open, and no sound from a
    microphone is ever read, kept or played.

    The input is opened by the engine itself with ALSA, apart from the
    sound device Tracktion plays through, which stays as it is (so the song
    never stops because of it, and sounds as before). On Sona, ALSA leads
    to PipeWire: the input the computer itself uses ("default"), or one
    source named by its PipeWire name ("pipewire:NODE=..."). That way the
    engine can ask how old each block of sound is when it is read
    (snd_pcm_delay, which for PipeWire counts what the device itself
    holds back), which JUCE's own ALSA device does not tell.

    Timing. Tracktion's own recording puts a block that arrives while the
    song is at place P at P less the output and the input latency (the
    "record adjustment" of its DeviceManager and WaveInputDevice), because
    what a person plays to was heard one output latency after it was made,
    and reaches the program one input latency after it was played. This
    does the same, block by block, with clocks instead of two numbers:

      - each block that comes in is given the moment its last sample was at
        the microphone: the time it was read, less what the input says it
        still held (its latency);
      - for every block of the song that goes out, when it will be heard.
        JUCE's ALSA device only gives a guess for that (so many blocks),
        and through PipeWire the guess is some tens of milliseconds out.
        So while a recording runs, the sound device's own writes to ALSA
        pass through OutputTap, which asks ALSA at that very moment how
        long the block just written will wait (snd_pcm_delay again: what
        is queued in front of it, and what the output device holds back),
        and notes it with the place in the song the block starts at;
      - so for every block that comes in: the place in the song that was
        heard when its last sample was played. Less the samples so far,
        that is one number for the whole recording (where in the song its
        first sample belongs), measured a hundred times a second; the
        middle one of all of them is used, so one late block does not move
        the recording.

    Where the sound device is not ALSA's (the stand-in device of the
    tests, JACK), the song clock of midi.h and MidiRig::outputDelaySeconds
    say when a block is heard, as they do for recording notes.

    The sound file starts a moment (0.15 seconds) before the place the
    recording begins at, so that someone who comes in a little early is
    not cut off; the window places it that much before the bar.

    The file. While recording, the sound goes to a file beside the one
    asked for (".NAME.PID.part.wav", 32-bit); at the end the part from the
    place on is written as a 24-bit WAV, as one channel when both sides are
    the same or one of them is silent (a microphone on one input of a
    sound interface is put in the middle), and the first file is removed.

    For the tests: with the stand-in sound device and SONA_STUDIO_TEST_INPUT
    set there are made-up inputs, timed against the stand-in device's own
    clock: someone who claps exactly when each click is heard, tones that
    are quiet, good and too loud, silence, an input that gives nothing, and
    one that is not there. SONA_STUDIO_TEST_INPUT_LATENCY_MS makes them late
    by that much, and say so, as a real input does.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

//==============================================================================
/* Whoever is given the sound that comes in, a block at a time, with the
   moment its last sample was at the microphone. Called on the input's own
   thread. */
struct InputTaker
{
    virtual ~InputTaker() = default;
    virtual void take (const float* const* channels, int numChannels, int numSamples, double capturedEndWall) = 0;
};

//==============================================================================
/* A sound input opened with ALSA, read on a thread of its own. */
class AlsaInput
{
public:
    /* id: nothing for the input the computer itself uses; the name of a
       PipeWire source; or "alsa:NAME" for an ALSA device by its own name
       (a computer without PipeWire). wantedRate: the rate asked for. */
    static std::unique_ptr<AlsaInput> open (const juce::String& id, double wantedRate, InputTaker& taker, juce::String& problem,
                                            int wantChannels = 2, bool asTheyAre = false)
    {
        juce::String device = "default";

        if (id.startsWith ("alsa:"))
        {
            device = id.substring (5);
        }
        else if (id.isNotEmpty())
        {
            if (id.containsAnyOf ("'\\\n"))
            {
                problem = "That sound input has a name the sound system can't take.";
                return {};
            }

            device = "pipewire:NODE='" + id + "'";
        }

        // An input that was chosen by name must be that one or none: when
        // it is not there (or is unplugged later), PipeWire would give the
        // stream the computer's own microphone instead, and say nothing.
        // Two properties tell it not to ("dont-fallback", and "dont-move",
        // without which the first makes it refuse the computer's own
        // microphone when that is the one named). PipeWire's ALSA plugin
        // reads properties from PIPEWIRE_ALSA when a device is opened, so
        // they are there for just that moment. (main() made sure the
        // variable exists: giving it another value then only swaps a
        // pointer, which is safe beside the other threads.)
        const bool named = device.startsWith ("pipewire:");
        const char* was = getenv ("PIPEWIRE_ALSA");
        const std::string kept = was != nullptr ? was : "";

        // asTheyAre: channels were chosen by number (the third input of a
        // sound interface), so each channel is given as the input has it,
        // not mixed into left and right ("stream.dont-remix").
        if (named)
            setenv ("PIPEWIRE_ALSA", (kept + " node.dont-fallback=true node.dont-move=true"
                                      + (asTheyAre ? " stream.dont-remix=true" : "")).c_str(), 1);

        snd_pcm_t* handle = nullptr;
        int err = snd_pcm_open (&handle, device.toRawUTF8(), SND_PCM_STREAM_CAPTURE, SND_PCM_NONBLOCK);

        if (named)
            setenv ("PIPEWIRE_ALSA", kept.c_str(), 1);

        if (err < 0 || handle == nullptr)
        {
            problem = wordsFor (err);
            return {};
        }

        std::unique_ptr<AlsaInput> in (new AlsaInput (handle, taker));
        err = in->configure (wantedRate, juce::jlimit (2, 64, wantChannels));

        if (err < 0)
        {
            problem = wordsFor (err);
            return {};
        }

        // PipeWire says that a named input is not there only once the
        // stream exists: a moment for that, which ends as soon as sound
        // arrives.
        for (int waited = 0; waited < 250; waited += 10)
        {
            const auto there = snd_pcm_avail (handle);

            if (there > 0)
                break;

            if (there < 0 && there != -EAGAIN)
            {
                problem = wordsFor (named ? -ENOENT : (int) there);
                return {};
            }

            juce::Thread::sleep (10);
        }

        in->thread = std::thread ([p = in.get()] { p->run(); });
        return in;
    }

    ~AlsaInput()
    {
        running = false;

        if (thread.joinable())
            thread.join();

        if (handle != nullptr)
        {
            snd_pcm_drop (handle);
            snd_pcm_close (handle);
        }
    }

    double sampleRate() const       { return rate; }
    int channelCount() const        { return channels; }
    int gaps() const                { return overruns.load(); }
    bool failed() const             { return hasFailed.load(); }

    juce::String failure() const
    {
        const std::lock_guard<std::mutex> lock (errorMutex);
        return error;
    }

    static juce::String wordsFor (int err)
    {
        switch (-err)
        {
            case ENOENT: case ENODEV: case ENXIO:
                return "That sound input is not there. Is it plugged in?";
            case EBUSY:
                return "The sound input is in use by another program.";
            case EACCES: case EPERM:
                return "This program is not allowed to use the sound input.";
            case ECONNREFUSED: case EHOSTDOWN: case ENOTCONN:
                return "The computer's sound system is not running, so the sound input could not be opened.";
            default:
                return "The sound input could not be opened: " + juce::String (snd_strerror (err)) + ".";
        }
    }

private:
    AlsaInput (snd_pcm_t* h, InputTaker& t)  : handle (h), taker (t) {}

    int configure (double wantedRate, int wantChannels)
    {
        snd_pcm_hw_params_t* hw = nullptr;
        snd_pcm_hw_params_alloca (&hw);
        int err = snd_pcm_hw_params_any (handle, hw);

        if (err < 0)
            return err;

        if ((err = snd_pcm_hw_params_set_access (handle, hw, SND_PCM_ACCESS_RW_INTERLEAVED)) < 0)
            return err;

        format = SND_PCM_FORMAT_UNKNOWN;

        for (auto f : { SND_PCM_FORMAT_FLOAT_LE, SND_PCM_FORMAT_S32_LE, SND_PCM_FORMAT_S16_LE })
        {
            if (snd_pcm_hw_params_set_format (handle, hw, f) >= 0)
            {
                format = f;
                break;
            }
        }

        if (format == SND_PCM_FORMAT_UNKNOWN)
            return -EINVAL;

        // As many channels as were asked for (a sound interface's third
        // and fourth inputs, say), else as near to that as the device has.
        unsigned int ch = (unsigned int) wantChannels;

        if (snd_pcm_hw_params_set_channels (handle, hw, ch) < 0
             && snd_pcm_hw_params_set_channels_near (handle, hw, &ch) < 0)
        {
            ch = 1;

            if ((err = snd_pcm_hw_params_set_channels (handle, hw, 1)) < 0)
                return err;
        }

        unsigned int r = (unsigned int) juce::jlimit (8000.0, 192000.0, wantedRate);

        if ((err = snd_pcm_hw_params_set_rate_near (handle, hw, &r, nullptr)) < 0)
            return err;

        // Short blocks, so the sound is read soon after it is there, and
        // room for half a second, so a busy moment loses nothing.
        snd_pcm_uframes_t period = 512, buffer = r / 2;
        snd_pcm_hw_params_set_period_size_near (handle, hw, &period, nullptr);
        snd_pcm_hw_params_set_buffer_size_near (handle, hw, &buffer);

        if ((err = snd_pcm_hw_params (handle, hw)) < 0)
            return err;

        snd_pcm_hw_params_get_period_size (hw, &period, nullptr);
        snd_pcm_hw_params_get_channels (hw, &ch);
        snd_pcm_hw_params_get_rate (hw, &r, nullptr);
        channels = (int) ch;
        rate = (double) r;
        blockFrames = (int) juce::jlimit<snd_pcm_uframes_t> (64, 8192, period);

        if ((err = snd_pcm_prepare (handle)) < 0)
            return err;

        err = snd_pcm_start (handle);
        return err == -EBADFD ? 0 : err;
    }

    void failWith (const juce::String& words)
    {
        {
            const std::lock_guard<std::mutex> lock (errorMutex);
            error = words;
        }

        hasFailed = true;
    }

    void run()
    {
        const int bytes = format == SND_PCM_FORMAT_S16_LE ? 2 : 4;
        std::vector<char> raw ((size_t) (blockFrames * channels * bytes));
        std::vector<std::vector<float>> chans ((size_t) juce::jmax (2, channels), std::vector<float> ((size_t) blockFrames));
        std::vector<const float*> ptrs (chans.size());
        double lastEnd = 0, lastSound = 0;
        bool afterGap = false;

        while (running)
        {
            int ready = snd_pcm_wait (handle, 100);

            if (ready == 0)
            {
                // Sound was coming and for a whole second there is none:
                // the input is gone (PipeWire gives no error for that).
                if (lastSound > 0 && wallNow() - lastSound > 1.0)
                {
                    failWith ("The sound input gave no more sound: it may have been unplugged.");
                    return;
                }

                continue;
            }

            snd_pcm_sframes_t n = ready < 0 ? ready : snd_pcm_readi (handle, raw.data(), (snd_pcm_uframes_t) blockFrames);

            if (n == -EAGAIN)
                continue;

            if (n < 0)
            {
                // The computer was too busy to read in time (or was put to
                // sleep): what was lost is made up with silence below, so
                // the rest stays in its place.
                if (n == -ENODEV || snd_pcm_recover (handle, (int) n, 1) < 0)
                {
                    failWith (n == -ENODEV ? "The sound input was unplugged." : "The sound input stopped.");
                    return;
                }

                snd_pcm_start (handle);
                ++overruns;
                afterGap = true;
                continue;
            }

            if (n == 0)
                continue;

            const double now = wallNow();
            lastSound = now;
            snd_pcm_sframes_t held = 0;

            if (snd_pcm_delay (handle, &held) < 0 || held < 0)
                held = 0;

            const double end = now - (double) held / rate;

            for (int i = 0; i < (int) n; ++i)
            {
                for (int c = 0; c < channels; ++c)
                {
                    const char* at = raw.data() + (size_t) ((i * channels + c) * bytes);
                    float v = 0.0f;

                    if (format == SND_PCM_FORMAT_FLOAT_LE)      { memcpy (&v, at, 4); }
                    else if (format == SND_PCM_FORMAT_S32_LE)   { std::int32_t s; memcpy (&s, at, 4); v = (float) (s / 2147483648.0); }
                    else                                        { std::int16_t s; memcpy (&s, at, 2); v = (float) (s / 32768.0); }

                    chans[(size_t) c][(size_t) i] = v;
                }
            }

            // A device of one channel is given as two of the same.
            for (size_t c = 0; c < ptrs.size(); ++c)
                ptrs[c] = chans[(int) c < channels ? c : 0].data();

            if (afterGap && lastEnd > 0)
            {
                const double lost = (end - (double) n / rate) - lastEnd;

                if (lost > 0.002 && lost < 5.0)
                {
                    std::vector<float> silence ((size_t) blockFrames, 0.0f);
                    std::vector<const float*> quiet (ptrs.size(), silence.data());
                    auto left_ = (juce::int64) std::llround (lost * rate);

                    while (left_ > 0)
                    {
                        const int some = (int) std::min<juce::int64> (left_, blockFrames);
                        left_ -= some;
                        taker.take (quiet.data(), (int) quiet.size(), some, end - (double) n / rate - (double) left_ / rate);
                    }
                }
            }

            afterGap = false;
            lastEnd = end;
            taker.take (ptrs.data(), (int) ptrs.size(), (int) n, end);
        }
    }

    snd_pcm_t* handle = nullptr;
    InputTaker& taker;
    snd_pcm_format_t format = SND_PCM_FORMAT_UNKNOWN;
    int channels = 2, blockFrames = 512;
    double rate = 48000.0;
    std::atomic<bool> running { true }, hasFailed { false };
    std::atomic<int> overruns { 0 };
    mutable std::mutex errorMutex;
    juce::String error;
    std::thread thread;
};

//==============================================================================
/* The made-up inputs of the tests. The stand-in sound device calls
   deviceBlock after every block of sound it made, on its own thread, with
   the moment the block began: what is "played into the microphone" during
   that block is worked out here and handed on at once, with its time. */
class TestInputs
{
public:
    TestInputs()
    {
        lateSeconds = juce::jlimit (0.0, 1.0, juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_INPUT_LATENCY_MS", "0")
                                                  .getDoubleValue() / 1000.0);
    }

    static juce::StringPairArray kinds()
    {
        juce::StringPairArray k;
        k.set ("clicks", "Test claps on the clicks");
        k.set ("clicks-late", "Test claps, a later input");
        k.set ("tone", "Test tone");
        k.set ("quiet", "Test quiet tone");
        k.set ("loud", "Test loud tone");
        k.set ("silence", "Test silence");
        k.set ("left", "Test one side");
        k.set ("stereo", "Test two sides");
        k.set ("rising", "Test rising tone");
        k.set ("multi", "Test sound interface");
        k.set ("dead", "Test dead input");
        k.set ("missing", "Test unplugged input");
        return k;
    }

    /* How many channels a made-up input has: the sound interface has four
       (1 claps on the clicks, 2 a tone of 440 Hz, 3 a quieter one of 660
       Hz, 4 silence); the rest two. */
    static int channelsOf (const juce::String& kind)     { return kind == "multi" ? 4 : 2; }

    /* How much later than the others an input is, and says so (the second
       input of the tests of recording two at once). */
    static double extraLate (const juce::String& kind)   { return kind == "clicks-late" ? 0.025 : 0.0; }

    /* Several made-up inputs can be open at once, each handing its sound
       to its own taker. */
    bool start (const juce::String& kindWanted, InputTaker& t)
    {
        if (kindWanted == "missing" || ! kinds().containsKey (kindWanted))
            return false;

        const std::lock_guard<std::mutex> lock (mutex);
        sources.erase (std::remove_if (sources.begin(), sources.end(), [&t] (auto& s) { return s->taker == &t; }), sources.end());
        auto s = std::make_unique<Source>();
        s->kind = kindWanted;
        s->taker = &t;
        s->late = lateSeconds + extraLate (kindWanted);
        sources.push_back (std::move (s));
        return true;
    }

    void stop (InputTaker& t)
    {
        const std::lock_guard<std::mutex> lock (mutex);
        sources.erase (std::remove_if (sources.begin(), sources.end(), [&t] (auto& s) { return s->taker == &t; }), sources.end());
    }

    /* On the stand-in device's thread. "heard" is the block it just made,
       which is heard from "began" on. */
    void deviceBlock (double began, const juce::AudioBuffer<float>& heard, int numSamples, double sampleRate)
    {
        const std::lock_guard<std::mutex> lock (mutex);

        for (auto& s : sources)
            if (s->kind != "dead")
                make (*s, began, heard, numSamples, sampleRate);
    }

private:
    struct Source
    {
        juce::String kind;
        InputTaker* taker = nullptr;
        double phase = 0, phase2 = 0, late = 0, time = 0;
        int clapAt = -1, quietFor = 0;
        bool wasQuiet = false;
        std::vector<std::vector<float>> out;
        std::deque<std::vector<float>> line;
    };

    /* Someone who claps at the very moment a click is heard (after a
       moment of quiet, as the tests' MIDI player does). */
    static float clap (Source& s, const juce::AudioBuffer<float>& heard, int i, double sampleRate)
    {
        float level = 0.0f;

        for (int ch = 0; ch < heard.getNumChannels(); ++ch)
            level = juce::jmax (level, std::abs (heard.getSample (ch, i)));

        if (level < 0.003f)
        {
            if (++s.quietFor > (int) (0.05 * sampleRate))
                s.wasQuiet = true;
        }
        else
        {
            s.quietFor = 0;

            if (s.wasQuiet && level > 0.02f)
            {
                s.wasQuiet = false;
                s.clapAt = 0;
            }
        }

        if (s.clapAt < 0)
            return 0.0f;

        // A clap: loudest at its very start, gone in 30 ms.
        const double t = s.clapAt / sampleRate;
        const auto v = (float) (0.5 * std::cos (juce::MathConstants<double>::twoPi * 1500.0 * t) * std::exp (-t / 0.004));

        if (++s.clapAt > (int) (0.03 * sampleRate))
            s.clapAt = -1;

        return v;
    }

    void make (Source& s, double began, const juce::AudioBuffer<float>& heard, int numSamples, double sampleRate)
    {
        const int chans = channelsOf (s.kind);
        s.out.resize ((size_t) chans);

        for (auto& c : s.out)
            c.assign ((size_t) numSamples, 0.0f);

        const double step = juce::MathConstants<double>::twoPi * 440.0 / sampleRate;

        for (int i = 0; i < numSamples; ++i)
        {
            float l = 0.0f, r = 0.0f;

            if (s.kind == "clicks" || s.kind == "clicks-late")
            {
                l = r = clap (s, heard, i, sampleRate);
            }
            else if (s.kind == "multi")
            {
                s.out[0][(size_t) i] = clap (s, heard, i, sampleRate);
                s.out[1][(size_t) i] = (float) (0.25 * std::sin (s.phase));
                s.out[2][(size_t) i] = (float) (0.125 * std::sin (s.phase2));
                s.phase += step;
                s.phase2 += step * 1.5;
                continue;
            }
            else if (s.kind == "rising")
            {
                // From 300 Hz, 40 Hz higher every second: where in the
                // recording a moment was can be told by its pitch.
                s.time += 1.0 / sampleRate;
                s.phase += juce::MathConstants<double>::twoPi * (300.0 + 40.0 * s.time) / sampleRate;
                l = r = (float) (0.25 * std::sin (s.phase));
            }
            else if (s.kind != "silence")
            {
                const double v = std::sin (s.phase);
                s.phase += step;

                if (s.kind == "tone")         l = r = (float) (0.25 * v);                             // -12 dB
                else if (s.kind == "quiet")   l = r = (float) (0.005 * v);                            // -46 dB
                else if (s.kind == "loud")    l = r = (float) juce::jlimit (-1.0, 1.0, 2.0 * v);      // cut off
                else if (s.kind == "left")    l = (float) (0.25 * v);
                else if (s.kind == "stereo")  { l = (float) (0.25 * v); r = (float) (0.2 * std::sin (s.phase * 1.5)); }
            }

            s.out[0][(size_t) i] = l;
            s.out[1][(size_t) i] = r;
        }

        // A real input gives its sound late, and says by how much.
        const int late = (int) std::llround (s.late * sampleRate);

        if (late > 0)
        {
            for (int i = 0; i < numSamples; ++i)
            {
                std::vector<float> frame ((size_t) chans);

                for (int c = 0; c < chans; ++c)
                    frame[(size_t) c] = s.out[(size_t) c][(size_t) i];

                s.line.push_back (std::move (frame));

                if ((int) s.line.size() > late)
                {
                    for (int c = 0; c < chans; ++c)
                        s.out[(size_t) c][(size_t) i] = s.line.front()[(size_t) c];

                    s.line.pop_front();
                }
                else
                {
                    for (int c = 0; c < chans; ++c)
                        s.out[(size_t) c][(size_t) i] = 0.0f;
                }
            }
        }

        std::vector<const float*> ptrs;

        for (auto& c : s.out)
            ptrs.push_back (c.data());

        s.taker->take (ptrs.data(), chans, numSamples, began + numSamples / sampleRate - s.late);
    }

    std::mutex mutex;
    std::vector<std::unique_ptr<Source>> sources;
    double lateSeconds = 0;
};


//==============================================================================
/* When the sound that is written to ALSA will be heard. main.cpp defines
   snd_pcm_writei and snd_pcm_writen itself (the linker then gives JUCE's
   ALSA device those, in place of ALSA's own), and they come here: the
   real function is called, and, only while a recording from a microphone
   runs, ALSA is asked how long what was just written will wait. Nothing
   about the sound or its timing is changed. */
struct OutputTap
{
    static inline std::atomic<const SongClock*> clock { nullptr };  // set while recording
    static inline int users = 0;        // inputs recording now (on the main thread)
    static inline std::atomic<double> rate { 44100.0 };             // of the sound device
    static inline SongClock heard;      // when the newest block is heard, and where in the song it starts

    static snd_pcm_sframes_t writei (snd_pcm_t* pcm, const void* buffer, snd_pcm_uframes_t size)
    {
        using Real = snd_pcm_sframes_t (*) (snd_pcm_t*, const void*, snd_pcm_uframes_t);
        static const Real real = (Real) dlsym (RTLD_NEXT, "snd_pcm_writei");
        const auto done = real != nullptr ? real (pcm, buffer, size) : (snd_pcm_sframes_t) -ENOSYS;
        written (pcm, done);
        return done;
    }

    static snd_pcm_sframes_t writen (snd_pcm_t* pcm, void** buffers, snd_pcm_uframes_t size)
    {
        using Real = snd_pcm_sframes_t (*) (snd_pcm_t*, void**, snd_pcm_uframes_t);
        static const Real real = (Real) dlsym (RTLD_NEXT, "snd_pcm_writen");
        const auto done = real != nullptr ? real (pcm, buffers, size) : (snd_pcm_sframes_t) -ENOSYS;
        written (pcm, done);
        return done;
    }

private:
    /* On the sound device's thread, just after it wrote a block: that
       block is the one the song clock was last set for. */
    static void written (snd_pcm_t* pcm, snd_pcm_sframes_t frames)
    {
        auto* song = clock.load (std::memory_order_acquire);

        if (song == nullptr || frames <= 0)
            return;

        snd_pcm_sframes_t waiting = 0;      // until what is written next is heard

        if (snd_pcm_delay (pcm, &waiting) < 0)
            return;

        double blockWall = 0, blockSong = 0;
        bool playing = false;

        if (song->get (blockWall, blockSong, playing))
            heard.set (wallNow() + (double) (waiting - frames) / rate.load (std::memory_order_relaxed), blockSong, playing);
    }
};

//==============================================================================
/* What a sound input gives, handed to the track it is heard on (input
   monitoring): the input's thread puts it in, the sound device's thread
   takes it out in InputMonitor below, never further behind than a few
   blocks. */
struct MonitorFeed
{
    void push (const float* l, const float* r, int n)
    {
        const auto scope = fifo.write (juce::jmin (n, fifo.getFreeSpace()));

        for (int i = 0; i < scope.blockSize1; ++i)
        {
            left[(size_t) (scope.startIndex1 + i)] = l[i];
            right[(size_t) (scope.startIndex1 + i)] = r[i];
        }

        for (int i = 0; i < scope.blockSize2; ++i)
        {
            left[(size_t) (scope.startIndex2 + i)] = l[scope.blockSize1 + i];
            right[(size_t) (scope.startIndex2 + i)] = r[scope.blockSize1 + i];
        }
    }

    /* Adds what there is to the two channels (as much as n samples). */
    void addTo (float* l, float* r, int n)
    {
        if (fifo.getNumReady() > 4 * n + 2048)
            fifo.finishedRead (fifo.getNumReady() - n);

        const auto scope = fifo.read (juce::jmin (n, fifo.getNumReady()));

        for (int i = 0; i < scope.blockSize1; ++i)
        {
            l[i] += left[(size_t) (scope.startIndex1 + i)];
            r[i] += right[(size_t) (scope.startIndex1 + i)];
        }

        for (int i = 0; i < scope.blockSize2; ++i)
        {
            l[scope.blockSize1 + i] += left[(size_t) (scope.startIndex2 + i)];
            r[scope.blockSize1 + i] += right[(size_t) (scope.startIndex2 + i)];
        }
    }

    std::atomic<bool> sameRate { false };      // only then is it heard
    juce::AbstractFifo fifo { 1 << 15 };
    std::vector<float> left = std::vector<float> (1 << 15), right = std::vector<float> (1 << 15);
};

/* Input monitoring on a track: the first plugin of a track whose input is
   heard. It adds what the input gives to what the track's clips play, and
   the track's effects, volume and pan come after it, so a guitar is heard
   through the amplifier on its track. Silent in an exported file. */
class InputMonitor  : public te::Plugin
{
public:
    InputMonitor (te::PluginCreationInfo info) : te::Plugin (info) {}
    ~InputMonitor() override        { notifyListenersOfDeletion(); }

    static inline const char* xmlTypeName = "sonaInputMonitor";

    juce::String getName() const override                   { return "Input monitoring"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getSelectableDescription() override        { return getName(); }
    int getNumOutputChannelsGivenInputs (int) override      { return 2; }
    BusLayout getBusses() const override                    { return BusLayout::singleStereoInOut(); }
    bool producesAudioWhenNoAudioInput() override           { return true; }
    bool canBeAddedToClip() override                        { return false; }
    bool canBeDisabled() override                           { return false; }
    void initialise (const te::PluginInitialisationInfo&) override {}
    void deinitialise() override {}

    void setFeed (std::shared_ptr<MonitorFeed> f)
    {
        std::atomic_store (&feed, std::move (f));
    }

    void applyToBuffer (const te::PluginRenderContext& rc) override
    {
        if (rc.isRendering || rc.destBuffer == nullptr || rc.destBuffer->getNumChannels() < 1)
            return;

        auto f = std::atomic_load (&feed);

        if (f == nullptr || ! f->sameRate.load())
            return;

        auto& b = *rc.destBuffer;
        float* l = b.getWritePointer (0, rc.bufferStartSample);
        float* r = b.getNumChannels() > 1 ? b.getWritePointer (1, rc.bufferStartSample) : nullptr;

        if (r != nullptr)
        {
            f->addTo (l, r, rc.bufferNumSamples);
        }
        else
        {
            scratch.assign ((size_t) rc.bufferNumSamples, 0.0f);
            f->addTo (l, scratch.data(), rc.bufferNumSamples);
        }
    }

private:
    std::shared_ptr<MonitorFeed> feed;
    std::vector<float> scratch;
};

//==============================================================================
class AudioIn  : private InputTaker
{
public:
    static constexpr double leadSeconds = 0.15;     // kept before the place the recording begins at

    AudioIn (te::Engine& e, const SongClock& c, bool usesNullAudio, TestInputs& t)
        : engine (e), clock (c), nullAudio (usesNullAudio), tests (t)
    {
        const auto wanted = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_INPUT", {});
        testing = nullAudio && wanted.isNotEmpty();
        testDefault = TestInputs::kinds().containsKey (wanted) ? wanted : juce::String ("tone");
    }

    ~AudioIn() override
    {
        giveUp();
    }

    TestInputs* testInputs()        { return &tests; }
    bool isRecording() const        { return mode == Mode::recording; }
    bool isMonitoring() const       { return mode == Mode::monitoring; }
    bool isOpen() const             { return mode != Mode::idle; }

    /* Where what comes in is also heard: a track's InputMonitor (or none). */
    void setFeed (std::shared_ptr<MonitorFeed> f)
    {
        const std::lock_guard<std::mutex> lock (takeMutex);
        feed = std::move (f);

        if (feed != nullptr)
            feed->sameRate = std::abs (engine.getDeviceManager().getSampleRate() - rate) < 0.5;
    }

    /* How late what comes in is, on average, in seconds, as the input says
       (what it held, and what waited to be read); -1 before anything came. */
    double inputDelay()
    {
        const std::lock_guard<std::mutex> lock (takeMutex);
        return delayCount > 0 ? juce::jmax (0.0, delaySum / delayCount) : -1.0;
    }

    /* {"input": ID, "channels": [1-based]}: opens the input only to be heard
       (setFeed). A problem in plain words, or nothing. */
    juce::String startMonitoring (const juce::var& msg)
    {
        giveUp();
        auto problem = setPick (msg);

        if (problem.isEmpty())
            problem = openInput (msg.getProperty ("input", juce::String()).toString());

        if (problem.isNotEmpty())
            return problem;

        const std::lock_guard<std::mutex> lock (takeMutex);
        resetLevels();
        delaySum = 0;
        delayCount = 0;

        if (feed != nullptr)
            feed->sameRate = std::abs (engine.getDeviceManager().getSampleRate() - rate) < 0.5;

        mode = Mode::monitoring;
        return {};
    }

    //==============================================================================
    /* {"cmd": "inputs"}: the sound inputs the engine itself can name.
       With a real sound system that is none: "system" is true, and the
       window asks the computer's sound system for their names (the engine
       opens one by the name it is given). With the stand-in sound device
       there are only the tests' made-up inputs, if any. "open": whether an
       input is open at this moment. */
    juce::var inputs()
    {
        juce::Array<juce::var> list;

        if (testing)
        {
            auto kinds = TestInputs::kinds();

            for (auto& key : kinds.getAllKeys())
                list.add (Reply().set ("id", "test:" + key).set ("name", kinds[key])
                                 .set ("channels", TestInputs::channelsOf (key)).toVar());
        }

        return Reply().set ("ok", true).set ("inputs", list).set ("system", ! nullAudio)
                      .set ("open", isOpen()).toVar();
    }

    /* {"cmd": "input_check", "input": ID, "seconds": 3, "skip": 1}: opens
       the input, lets "skip" seconds go by (the screen reader is still
       talking), listens for "seconds", closes it, and then sends
       {"event": "input_level", "peak_db", "rms_db", "clipped" (the share of
       samples at full level), "seconds", "arrived"}. The answer comes at
       once and only says whether the input could be opened. */
    juce::var check (const juce::var& msg)
    {
        giveUp();
        const auto id = msg.getProperty ("input", juce::String()).toString();
        auto problem = setPick (msg);

        if (problem.isEmpty())
            problem = openInput (id);

        if (problem.isNotEmpty())
            return fail (problem);

        const double seconds = juce::jlimit (0.2, 30.0, static_cast<double> (msg.getProperty ("seconds", 3.0)));
        const double skip = juce::jlimit (0.0, 10.0, static_cast<double> (msg.getProperty ("skip", 0.0)));

        {
            const std::lock_guard<std::mutex> lock (takeMutex);
            resetLevels();
            skipFrames = (juce::int64) (skip * rate);
            wantFrames = (juce::int64) (seconds * rate);
            checkBegan = wallNow();
            checkLimit = skip + seconds + 2.0;
            checkId = id;
            mode = Mode::checking;
        }

        return Reply().set ("ok", true).set ("listening", true).set ("seconds", seconds).toVar();
    }

    /* {"cmd": "input_check_stop"}: ends a check early; nothing is sent. */
    juce::var checkStop()
    {
        if (mode == Mode::checking)
            closeInput();

        return okReply();
    }

    /* Called often from the main loop: a check that has heard enough (or
       waited long enough for sound that never came) is ended. */
    void tick()
    {
        if (mode != Mode::checking)
            return;

        bool done = false;
        const bool broken = alsa != nullptr && alsa->failed();

        {
            const std::lock_guard<std::mutex> lock (takeMutex);
            done = levelFrames >= wantFrames;
        }

        if (! done && ! broken && wallNow() - checkBegan < checkLimit)
            return;

        const auto failure = alsa != nullptr ? alsa->failure() : juce::String();
        closeInput();
        auto event = Reply().set ("event", "input_level").set ("input", checkId);
        addLevels (event);
        event.set ("arrived", frames > 0);

        if (failure.isNotEmpty())
            event.set ("error", failure);

        sendLine (event.toVar());
    }

    //==============================================================================
    /* Opens the input and begins to keep what comes in. {"input": ID,
       "path": the sound file to make (a full path), "monitor": hear the
       input while recording}. fromSeconds: where in the song the
       recording begins. Returns a problem in plain words, or nothing. */
    juce::String startRecording (const juce::var& msg, double fromSeconds)
    {
        giveUp();
        const juce::File dest (msg["path"].toString());

        if (! juce::File::isAbsolutePath (msg["path"].toString()))
            return "The sound file to record to needs a full path.";

        if (dest.exists())
            return "There is already a sound file called " + dest.getFileName() + ".";

        if (! dest.getParentDirectory().createDirectory())
            return "The folder for the recording could not be made: " + dest.getParentDirectory().getFullPathName() + ".";

        // What an engine that stopped half way left behind goes.
        for (auto& old : dest.getParentDirectory().findChildFiles (juce::File::findFiles, false, ".*.part.wav"))
        {
            const int pid = old.getFileNameWithoutExtension().upToLastOccurrenceOf (".part", false, false)
                               .fromLastOccurrenceOf (".", false, false).getIntValue();

            if (pid > 0 && pid != (int) getpid() && ::kill (pid, 0) != 0 && errno == ESRCH)
                old.deleteFile();
        }

        auto problem = setPick (msg);

        if (problem.isEmpty())
            problem = openInput (msg.getProperty ("input", juce::String()).toString());

        if (problem.isNotEmpty())
            return problem;

        // Loop recording: the song goes round [loopStart, loopStart +
        // loopLength) seconds, and each time round becomes a take of its
        // own, kept as "paths" says, in order.
        passPaths.clear();
        loopStart = loopLength = 0;

        if (auto* range = msg["loop_seconds"].getArray(); range != nullptr && range->size() == 2)
        {
            loopStart = static_cast<double> ((*range)[0]);
            loopLength = static_cast<double> ((*range)[1]) - loopStart;

            if (loopLength < 0.05)
                loopLength = 0;
        }

        if (auto* list = msg["paths"].getArray())
            for (auto& p : *list)
                if (juce::File::isAbsolutePath (p.toString()))
                    passPaths.add (p.toString());

        partFile = dest.getSiblingFile ("." + dest.getFileNameWithoutExtension() + "." + juce::String ((int) getpid()) + ".part.wav");
        partFile.deleteFile();
        auto stream = std::unique_ptr<juce::OutputStream> (partFile.createOutputStream());
        std::unique_ptr<juce::AudioFormatWriter> writer;

        if (stream != nullptr)
            writer = juce::WavAudioFormat().createWriterFor (stream, juce::AudioFormatWriterOptions()
                                                                         .withSampleRate (rate)
                                                                         .withNumChannels (2)
                                                                         .withBitsPerSample (32)
                                                                         .withSampleFormat (juce::AudioFormatWriterOptions::SampleFormat::floatingPoint));

        if (writer == nullptr)
        {
            closeInput();
            partFile.deleteFile();
            return "The recording can't be kept: " + dest.getParentDirectory().getFullPathName() + " can't be written.";
        }

        writerThread.startThread();

        {
            const std::lock_guard<std::mutex> lock (takeMutex);
            resetLevels();
            marks.clear();
            marks.reserve (100000);
            dropped = 0;
            file = dest;
            recordFrom = fromSeconds;
            threaded = std::make_unique<juce::AudioFormatWriter::ThreadedWriter> (writer.release(), writerThread, 1 << 17);
            // The file's header is written again after each second of
            // sound, so that the part file is a whole sound file up to
            // there if the engine stops in the middle (a plugin that
            // crashes): the window keeps what was recorded (ui_guard.py).
            threaded->setFlushInterval ((int) rate);
            firstSoFar = 0;
            firstKnown = false;
            firstAskedAt = 0;
            unwrapClock = unwrapHeard = Unwrap();
            delaySum = 0;
            delayCount = 0;
            mode = Mode::recording;
        }

        // From now on the sound device's writes are asked about (OutputTap).
        if (OutputTap::users++ == 0)
        {
            OutputTap::rate = engine.getDeviceManager().getSampleRate() > 0 ? engine.getDeviceManager().getSampleRate() : 44100.0;
            OutputTap::heard.set (0, 0, false);
            OutputTap::clock = &clock;
        }

        tapping = true;

        if (static_cast<bool> (msg.getProperty ("monitor", false)))
            startMonitor();

        return {};
    }

    /* Ends the recording, closes the input and makes the sound file.
       outputDelay: how long after a block is begun its sound is heard
       (MidiRig::outputDelaySeconds), for when the sound device does not
       say it itself; graphDelay: the part of that which plugins add.
       beatAt: seconds in the song to beats.
       The answer (ok, or an error in plain words):
         "take": {"path", "seconds" (from the place on), "lead" (seconds in
         the file before the place), "rate", "channels"},
         "level": {"peak_db", "rms_db", "clipped" (the share of samples at
         full level)}, "end" (the beat it was stopped at), "gaps" (times
         the computer was too busy, made up with silence), "lost" (seconds
         the disk could not take),
         "stopped" (why, when the input stopped by itself before the end:
         it was unplugged, say; what came before is kept), "timing" (for
         measuring: "by" ("sound system": the sound device said when each
         block is heard; "count": blocks were counted), "input_ms",
         "output_ms", "spread_ms");
       with "silent": true and no "take" when nothing but silence came in
       (no file is kept); or only "nothing": true when it was stopped
       before the place was reached. */
    juce::var finishRecording (double outputDelay, double graphDelay, const std::function<double (double)>& beatAt)
    {
        if (mode != Mode::recording)
            return fail ("Nothing is being recorded.");

        const auto failure = alsa != nullptr ? alsa->failure() : juce::String();
        const int gaps = alsa != nullptr ? alsa->gaps() : 0;
        closeInput();           // (no more sound arrives after this)
        threaded.reset();       // (and what did is all in the file)
        writerThread.stopThread (10000);
        const auto part = partFile;
        partFile = juce::File();

        if (frames <= 0)
        {
            part.deleteFile();
            return fail (failure.isNotEmpty() ? failure
                                              : juce::String ("No sound arrived from the sound input. Is it still plugged in?"));
        }

        if (juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_DEBUG_MARKS", {}).isNotEmpty())
            for (auto& m : marks)
                std::cerr << "mark " << m.framesEnd << " " << juce::String (m.capturedEnd, 6) << " " << juce::String (m.readAt, 6)
                          << " " << juce::String (m.refWall, 6) << " " << juce::String (m.refSong, 6) << " "
                          << juce::String (m.blockWall, 6) << " " << (int) m.told << std::endl;

        double first = 0, inputDelay = 0, outputWait = 0, spread = 0;
        bool bySystem = false;

        if (! firstSample (marks, outputDelay, graphDelay, first, bySystem, inputDelay, outputWait, spread))
        {
            part.deleteFile();
            return Reply().set ("ok", true).set ("nothing", true).toVar();
        }

        const auto fromFrame = (juce::int64) std::llround ((recordFrom - first) * rate);
        const auto leadFrames = (juce::int64) std::llround (leadSeconds * rate);
        const auto total = frames;

        if (total - fromFrame < (juce::int64) (0.05 * rate))
        {
            part.deleteFile();
            return Reply().set ("ok", true).set ("nothing", true).toVar();
        }

        std::unique_ptr<juce::AudioFormatReader> reader (
            engine.getAudioFileFormatManager().readFormatManager.createReaderFor (part));

        if (reader == nullptr)
        {
            part.deleteFile();
            return fail ("The recording could not be read back, so it is lost.");
        }

        const auto have = std::min<juce::int64> (total, reader->lengthInSamples);
        const int chunk = 32768;
        juce::AudioBuffer<float> buffer (2, chunk);

        // How loud it was, from the place on, and whether both sides differ.
        float peakL = 0, peakR = 0, peakDiff = 0;
        double sum = 0;
        juce::int64 full = 0, counted = 0;

        for (auto at = std::max<juce::int64> (0, fromFrame); at < have; at += chunk)
        {
            const int n = (int) std::min<juce::int64> (chunk, have - at);
            buffer.clear();
            reader->read (&buffer, 0, n, at, true, true);
            auto* l = buffer.getReadPointer (0);
            auto* r = buffer.getReadPointer (1);

            for (int i = 0; i < n; ++i)
            {
                const float a = std::abs (l[i]), b = std::abs (r[i]);
                peakL = std::max (peakL, a);
                peakR = std::max (peakR, b);
                peakDiff = std::max (peakDiff, std::abs (l[i] - r[i]));
                sum += 0.5 * ((double) l[i] * l[i] + (double) r[i] * r[i]);

                if (a >= fullLevel || b >= fullLevel)
                    ++full;
            }

            counted += n;
        }

        const float peak = std::max (peakL, peakR);
        const double rms = counted > 0 ? std::sqrt (sum / (double) counted) : 0.0;
        auto reply = Reply().set ("ok", true)
                            .set ("level", Reply().set ("peak_db", juce::Decibels::gainToDecibels ((double) peak, -100.0))
                                                  .set ("rms_db", juce::Decibels::gainToDecibels (rms, -100.0))
                                                  .set ("clipped", counted > 0 ? (double) full / (double) counted : 0.0)
                                                  .toVar())
                            .set ("gaps", gaps)
                            .set ("lost", (double) dropped / rate)
                            .set ("end", beatAt (first + (double) total / rate))
                            .set ("timing", Reply().set ("by", bySystem ? "sound system" : "count")
                                                   .set ("input_ms", inputDelay * 1000.0)
                                                   .set ("output_ms", outputWait * 1000.0)
                                                   .set ("spread_ms", spread * 1000.0).toVar());

        if (failure.isNotEmpty())
            reply.set ("stopped", failure);

        if (peak < silentLevel)
        {
            reader.reset();
            part.deleteFile();
            return reply.set ("silent", true).toVar();
        }

        // One channel when both sides are the same, or one of them is
        // silent: a microphone on one input of a sound interface belongs
        // in the middle, not on the left.
        const bool same = peakDiff < 0.001f * peak;
        const bool onlyLeft = peakR < 0.003f * peakL, onlyRight = peakL < 0.003f * peakR;
        const int outChannels = (same || onlyLeft || onlyRight) ? 1 : 2;
        const int source = onlyRight ? 1 : 0;

        // From frame "begin" (silence before the input was open) to "end",
        // as a 24-bit sound file, with the two ends faded over 5 ms.
        auto writeOut = [&] (const juce::File& to_, juce::int64 begin, juce::int64 end) -> juce::String
        {
            to_.deleteFile();
            auto stream = std::unique_ptr<juce::OutputStream> (to_.createOutputStream());
            std::unique_ptr<juce::AudioFormatWriter> writer;

            if (stream != nullptr)
                writer = juce::WavAudioFormat().createWriterFor (stream, juce::AudioFormatWriterOptions()
                                                                             .withSampleRate (rate)
                                                                             .withNumChannels (outChannels)
                                                                             .withBitsPerSample (24));

            if (writer == nullptr)
                return "The recording could not be kept: " + to_.getFullPathName() + " can't be written.";

            const auto length = end - begin;
            const auto fade = std::max<juce::int64> (1, (juce::int64) (0.005 * rate));
            juce::AudioBuffer<float> out (outChannels, chunk);
            bool written = true;

            for (juce::int64 done = 0; done < length && written; done += chunk)
            {
                const int n = (int) std::min<juce::int64> (chunk, length - done);
                const auto at = begin + done;
                buffer.clear();

                if (at + n > 0)
                {
                    const int skip = (int) std::max<juce::int64> (0, -at);
                    reader->read (&buffer, skip, n - skip, at + skip, true, true);
                }

                for (int ch = 0; ch < outChannels; ++ch)
                {
                    auto* from = buffer.getReadPointer (outChannels == 1 ? source : ch);
                    auto* into = out.getWritePointer (ch);

                    for (int i = 0; i < n; ++i)
                    {
                        const auto pos = done + i;
                        float gain = 1.0f;

                        if (pos < fade)                 gain = (float) pos / (float) fade;
                        else if (length - pos <= fade)  gain = (float) (length - pos - 1) / (float) fade;

                        into[i] = juce::jlimit (-1.0f, 1.0f, from[i]) * gain;
                    }
                }

                written = writer->writeFromAudioSampleBuffer (out, 0, n);
            }

            writer.reset();

            if (! written)
            {
                to_.deleteFile();
                return "The recording could not be kept: the disk may be full.";
            }

            return {};
        };

        if (loopLength > 0)
        {
            // Loop recording: each time round the loop, a take of its own,
            // from a moment before the loop's start (as any take) to a
            // moment after its end (for a crossfade). The last one is kept
            // if at least half of it was recorded.
            juce::Array<juce::var> passes;
            const auto loopFrames = (juce::int64) std::llround (loopLength * rate);
            const auto firstFrame = (juce::int64) std::llround ((loopStart - first) * rate);

            for (int k = 0; k < passPaths.size(); ++k)
            {
                const auto a = firstFrame + (juce::int64) k * loopFrames;
                const auto got = have - a;

                if (got < loopFrames / 2)
                    break;

                const auto end = std::min (have, a + loopFrames + leadFrames);
                const juce::File to_ (passPaths[k]);

                if (to_.exists())
                    break;

                const auto problem = writeOut (to_, a - leadFrames, end);

                if (problem.isNotEmpty())
                {
                    reader.reset();
                    part.deleteFile();
                    return fail (problem);
                }

                passes.add (Reply().set ("path", to_.getFullPathName())
                                   .set ("seconds", (double) std::min (got, loopFrames) / rate)
                                   .set ("lead", leadSeconds).set ("pass", k)
                                   .set ("partial", got < loopFrames)
                                   .set ("rate", rate).set ("channels", outChannels).toVar());
            }

            reader.reset();
            part.deleteFile();

            if (passes.isEmpty())
                return Reply().set ("ok", true).set ("nothing", true).toVar();

            return reply.set ("takes", passes).toVar();
        }

        const auto problem = writeOut (file, fromFrame - leadFrames, have);
        reader.reset();
        part.deleteFile();

        if (problem.isNotEmpty())
            return fail (problem);

        return reply.set ("take", Reply().set ("path", file.getFullPathName())
                                         .set ("seconds", (double) (have - fromFrame) / rate)
                                         .set ("lead", leadSeconds)
                                         .set ("rate", rate)
                                         .set ("channels", outChannels)
                                         .toVar())
                    .toVar();
    }

    /* Whatever is open is closed; a recording that was going is thrown away. */
    void giveUp()
    {
        if (mode == Mode::idle)
            return;

        closeInput();
        threaded.reset();
        writerThread.stopThread (10000);

        if (partFile != juce::File())
        {
            partFile.deleteFile();
            partFile = juce::File();
        }
    }

    /* "recording_audio", "input_open"; while recording, "input_peak_db",
       "input_error" and "take_so_far": what the window needs to keep what
       was recorded if this engine stops in the middle (ui_guard.py):
       {"part": the part file, "path": the sound file asked for, "from"
       and "lead" (seconds), "first" (where in the song the part file's
       first sample belongs, in seconds, once it is known; worked out
       again at most once a second)}. outputDelay and graphDelay as for
       finishRecording. */
    void addState (Reply& reply, double outputDelay = 0, double graphDelay = 0)
    {
        reply.set ("recording_audio", isRecording());
        reply.set ("input_open", isOpen());

        if (isRecording())
        {
            std::vector<Mark> copied;
            const double now = juce::Time::getMillisecondCounterHiRes() / 1000.0;
            const bool ask = now - firstAskedAt >= 1.0;
            juce::File part, dest;
            double from = 0;

            {
                const std::lock_guard<std::mutex> lock (takeMutex);
                reply.set ("input_peak_db", juce::Decibels::gainToDecibels ((double) recentPeak, -100.0));
                recentPeak = 0;

                if (alsa != nullptr && alsa->failed())
                    reply.set ("input_error", alsa->failure());

                if (ask)
                    copied = marks;     // (worked out below, outside the lock: the input waits for it)

                part = partFile;
                dest = file;
                from = recordFrom;
            }

            if (ask)
            {
                firstAskedAt = now;
                double first = 0, inputDelay = 0, outputWait = 0, spread = 0;
                bool bySystem = false;

                if (firstSample (copied, outputDelay, graphDelay, first, bySystem, inputDelay, outputWait, spread))
                {
                    firstSoFar = first;
                    firstKnown = true;
                }
            }

            auto soFar = Reply().set ("part", part.getFullPathName())
                                .set ("path", dest.getFullPathName())
                                .set ("from", from)
                                .set ("lead", leadSeconds);

            if (firstKnown)
                soFar.set ("first", firstSoFar);

            reply.set ("take_so_far", soFar.toVar());
        }
    }

private:
    //==============================================================================
    enum class Mode { idle, checking, recording, monitoring };

    /* The song's place, counted on and on while it goes round a loop: each
       time it jumps back by about the loop's length, that much more is
       added from then on. */
    struct Unwrap
    {
        double last = -1.0e9, added = 0;

        double operator() (double song, double length)
        {
            if (length > 0 && last > -1.0e8 && song < last - 0.5 * length)
                added += length;

            last = song;
            return song + added;
        }
    };

    /* {"channels": [1-based]}: which of the input's channels are recorded,
       one (mono) or two; none: the first two, as they come. */
    juce::String setPick (const juce::var& msg)
    {
        std::vector<int> wanted;

        if (auto* list = msg["channels"].getArray())
            for (auto& c : *list)
                wanted.push_back (static_cast<int> (c) - 1);

        if (wanted.size() > 2)
            return "Choose one channel, or two, to record from.";

        for (int c : wanted)
            if (c < 0 || c >= 64)
                return "There is no such channel.";

        pick = wanted;
        return {};
    }

    struct Mark;

    /* Where in the song the first sample of the recording belongs, in
       seconds, from these marks: for each block, the place that was heard
       when its last sample was played, less the samples up to there.
       False if no mark tells it. Also how it was found (bySystem), and
       for measuring the input's and the output's delays and how far the
       marks were spread. */
    bool firstSample (const std::vector<Mark>& from, double outputDelay, double graphDelay, double& first, bool& bySystem,
                      double& inputDelay, double& outputWait, double& spread) const
    {
        std::vector<double> starts;
        inputDelay = outputWait = spread = 0;
        starts.reserve (from.size());
        juce::int64 told = 0;

        for (auto& m : from)
            if (m.told)
                ++told;

        // When the sound device said when its blocks are heard (nearly
        // always, or never), that counts; otherwise blocks are counted.
        bySystem = told * 2 > (juce::int64) from.size();

        for (auto& m : from)
        {
            if (m.told != bySystem)
                continue;

            const double age = m.capturedEnd - m.refWall;

            if (age < -1.0 || age > 1.0)
                continue;       // the sound device had stopped asking

            starts.push_back (m.refSong + age - (bySystem ? graphDelay + shift : outputDelay) - (double) m.framesEnd / rate);
            inputDelay += m.readAt - m.capturedEnd;
            outputWait += bySystem ? m.refWall - m.blockWall + graphDelay + shift : outputDelay;
        }

        if (starts.empty())
            return false;

        inputDelay /= (double) starts.size();
        outputWait /= (double) starts.size();
        std::sort (starts.begin(), starts.end());

        // Counted blocks may be early or late: the middle one. What ALSA
        // tells is exact when the sound system's blocks are no larger than
        // the sound device's (it is, to 0.05 ms, as measured through
        // PipeWire); with larger ones it swings, but only ever one way
        // (the wait it tells is never too short), so there the latest but
        // a few is the right one, and with small blocks it is the same.
        first = bySystem ? starts[std::min (starts.size() - 1, starts.size() * 98 / 100)]
                         : starts[starts.size() / 2];
        spread = starts[starts.size() * 9 / 10] - starts[starts.size() / 10];
        return true;
    }

    static constexpr float fullLevel = 0.999f;      // at this, the sound is cut off
    static constexpr float silentLevel = 0.001f;    // -60 dB: below this, nothing came in

    te::Engine& engine;
    const SongClock& clock;
    const bool nullAudio;
    TestInputs& tests;
    bool testing = false;
    juce::String testDefault;

    std::unique_ptr<AlsaInput> alsa;
    bool testOpen = false;
    std::atomic<Mode> mode { Mode::idle };
    double rate = 44100.0;

    // Written on the input's thread, under takeMutex.
    std::mutex takeMutex;
    juce::int64 frames = 0, levelFrames = 0, skipFrames = 0, wantFrames = 0, clippedFrames = 0, dropped = 0;
    float peak = 0, recentPeak = 0;
    double squares = 0;

    struct Mark
    {
        juce::int64 framesEnd;      // samples up to the end of the block
        double capturedEnd;         // when its last sample was at the microphone
        double readAt;              // when it was read
        double refWall, refSong;    // a moment, and the place in the song heard then (told), or begun then
        double blockWall;           // when the newest block of the song was begun
        bool told;                  // the sound device said when it is heard (OutputTap)
    };

    // SONA_STUDIO_RECORD_SHIFT_MS, as for recording notes: the recording
    // lands that much earlier, for trying on a real sound card.
    const double shift = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_RECORD_SHIFT_MS", "0").getDoubleValue() / 1000.0;

    std::vector<Mark> marks;
    double checkBegan = 0, checkLimit = 0, recordFrom = 0;

    // Loop recording (startRecording), the channels chosen, input
    // monitoring, and how late the input is.
    double loopStart = 0, loopLength = 0;
    juce::StringArray passPaths;
    Unwrap unwrapClock, unwrapHeard;
    std::vector<int> pick;
    int available = 2;
    std::shared_ptr<MonitorFeed> feed;
    double delaySum = 0;
    int delayCount = 0;
    bool tapping = false;

    // take_so_far (addState): only on the engine's main thread.
    double firstSoFar = 0, firstAskedAt = 0;
    bool firstKnown = false;
    juce::String checkId;
    juce::File file, partFile;
    juce::TimeSliceThread writerThread { "recording to disk" };
    std::unique_ptr<juce::AudioFormatWriter::ThreadedWriter> threaded;

    //==============================================================================
    /* Hearing the input while recording: what comes in is handed to the
       sound device beside the song. Off unless asked for (with speakers
       instead of headphones the microphone hears itself, and it howls). */
    struct Monitor  : public juce::AudioIODeviceCallback
    {
        void push (const float* l, const float* r, int n)
        {
            const auto scope = fifo.write (n);

            for (int i = 0; i < scope.blockSize1; ++i)
            {
                left[(size_t) (scope.startIndex1 + i)] = l[i];
                right[(size_t) (scope.startIndex1 + i)] = r[i];
            }

            for (int i = 0; i < scope.blockSize2; ++i)
            {
                left[(size_t) (scope.startIndex2 + i)] = l[scope.blockSize1 + i];
                right[(size_t) (scope.startIndex2 + i)] = r[scope.blockSize1 + i];
            }
        }

        void audioDeviceIOCallbackWithContext (const float* const*, int, float* const* out, int numOut, int n,
                                               const juce::AudioIODeviceCallbackContext&) override
        {
            for (int ch = 0; ch < numOut; ++ch)
                if (out[ch] != nullptr)
                    juce::FloatVectorOperations::clear (out[ch], n);

            // Never far behind: what piled up is passed over.
            if (fifo.getNumReady() > 4 * n + 2048)
                fifo.finishedRead (fifo.getNumReady() - n);

            const auto scope = fifo.read (juce::jmin (n, fifo.getNumReady()));

            for (int ch = 0; ch < juce::jmin (2, numOut); ++ch)
            {
                if (out[ch] == nullptr)
                    continue;

                auto& from = ch == 0 ? left : right;

                for (int i = 0; i < scope.blockSize1; ++i)
                    out[ch][i] = from[(size_t) (scope.startIndex1 + i)];

                for (int i = 0; i < scope.blockSize2; ++i)
                    out[ch][scope.blockSize1 + i] = from[(size_t) (scope.startIndex2 + i)];
            }
        }

        void audioDeviceAboutToStart (juce::AudioIODevice*) override {}
        void audioDeviceStopped() override {}

        juce::AbstractFifo fifo { 1 << 15 };
        std::vector<float> left = std::vector<float> (1 << 15), right = std::vector<float> (1 << 15);
    };

    Monitor monitor;
    std::atomic<bool> monitoring { false };
    bool monitorAdded = false;

    void startMonitor()
    {
        auto& dm = engine.getDeviceManager();

        // Only when the input runs at the sound device's own rate.
        if (monitorAdded || std::abs (dm.getSampleRate() - rate) > 0.5)
            return;

        monitor.fifo.reset();
        dm.deviceManager.addAudioCallback (&monitor);
        monitorAdded = true;
        monitoring = true;
    }

    void stopMonitor()
    {
        monitoring = false;

        if (monitorAdded)
            engine.getDeviceManager().deviceManager.removeAudioCallback (&monitor);

        monitorAdded = false;
    }

    //==============================================================================
    void resetLevels()
    {
        frames = levelFrames = skipFrames = clippedFrames = 0;
        wantFrames = 0;
        peak = recentPeak = 0;
        squares = 0;
    }

    void addLevels (Reply& reply)
    {
        const std::lock_guard<std::mutex> lock (takeMutex);
        const double rms = levelFrames > 0 ? std::sqrt (squares / (double) levelFrames) : 0.0;
        reply.set ("peak_db", juce::Decibels::gainToDecibels ((double) peak, -100.0));
        reply.set ("rms_db", juce::Decibels::gainToDecibels (rms, -100.0));
        reply.set ("clipped", levelFrames > 0 ? (double) clippedFrames / (double) levelFrames : 0.0);
        reply.set ("seconds", (double) levelFrames / rate);
    }

    /* Opens the input with that id; a problem in plain words, or nothing. */
    juce::String openInput (const juce::String& id)
    {
        auto& dm = engine.getDeviceManager();
        const double deviceRate = dm.getSampleRate() > 0 ? dm.getSampleRate() : 44100.0;

        int most = 0;

        for (int c : pick)
            most = juce::jmax (most, c + 1);

        auto tooFew = [this, most] (int have) -> juce::String
        {
            if (most <= have)
                return {};

            closeInput();
            return "That sound input has " + juce::String (have) + " channel" + (have != 1 ? "s" : "")
                   + ", so it has no channel " + juce::String (most) + ".";
        };

        if (nullAudio)
        {
            if (! testing)
                return "There is no sound input on this computer.";

            const auto kind = id.isEmpty() ? testDefault : id.fromFirstOccurrenceOf ("test:", false, false);

            if (id.isNotEmpty() && ! id.startsWith ("test:"))
                return AlsaInput::wordsFor (-ENOENT);

            rate = deviceRate;
            available = TestInputs::channelsOf (kind);

            if (! tests.start (kind, *this))
                return AlsaInput::wordsFor (-ENOENT);

            testOpen = true;
            return tooFew (available);
        }

        juce::String problem;
        alsa = AlsaInput::open (id, deviceRate, *this, problem, juce::jmax (2, most), ! pick.empty());

        if (alsa == nullptr)
            return problem;

        rate = alsa->sampleRate();
        available = alsa->channelCount();
        return tooFew (available);
    }

    void closeInput()
    {
        if (tapping && --OutputTap::users <= 0)
        {
            OutputTap::users = 0;
            OutputTap::clock = nullptr;
        }

        tapping = false;
        stopMonitor();
        alsa.reset();           // (its thread has ended when this returns)

        if (testOpen)
            tests.stop (*this);

        testOpen = false;
        const std::lock_guard<std::mutex> lock (takeMutex);
        mode = Mode::idle;
    }

    //==============================================================================
    // On the input's thread.
    void take (const float* const* channels, int numChannels, int numSamples, double capturedEnd) override
    {
        const double readAt = wallNow();
        const std::lock_guard<std::mutex> lock (takeMutex);
        const auto now = mode.load();

        if (now == Mode::idle || numSamples <= 0 || numChannels < 1)
            return;

        // The channels chosen (pick), or the first two.
        const auto chan = [&] (int c) { return channels[juce::jlimit (0, numChannels - 1, c)]; };
        const float* l = pick.empty() ? chan (0) : chan (pick[0]);
        const float* r = pick.empty() ? chan (1) : (pick.size() > 1 ? chan (pick[1]) : l);
        frames += numSamples;
        delaySum += readAt - capturedEnd;
        ++delayCount;

        if (delayCount > 2000)
        {
            delaySum *= 0.5;
            delayCount /= 2;
        }

        if (feed != nullptr)
            feed->push (l, r, numSamples);

        if (now == Mode::monitoring)
            return;

        const auto skip = (int) juce::jlimit<juce::int64> (0, numSamples, skipFrames - (frames - numSamples));

        for (int i = skip; i < numSamples; ++i)
        {
            const float a = std::abs (l[i]), b = std::abs (r[i]);
            const float most = std::max (a, b);
            peak = std::max (peak, most);
            recentPeak = std::max (recentPeak, most);
            squares += 0.5 * ((double) l[i] * l[i] + (double) r[i] * r[i]);

            if (most >= fullLevel)
                ++clippedFrames;
        }

        levelFrames += numSamples - skip;

        if (now == Mode::recording && threaded != nullptr)
        {
            const float* both[2] = { l, r };

            if (! threaded->write (both, numSamples))
            {
                // The disk could not keep up: silence takes the place of
                // what is lost, so the rest stays where it belongs.
                dropped += numSamples;
                std::vector<float> silence ((size_t) numSamples, 0.0f);
                const float* quiet[2] = { silence.data(), silence.data() };

                for (int tries = 0; tries < 200 && ! threaded->write (quiet, numSamples); ++tries)
                    juce::Thread::sleep (5);
            }

            double wall = 0, song = 0, heardWall = 0, heardSong = 0;
            bool playing = false, heardPlaying = false;

            if (clock.get (wall, song, playing) && playing)
            {
                // Going round a loop, places are counted on and on.
                song = unwrapClock (song, loopLength);
                const bool told = OutputTap::heard.get (heardWall, heardSong, heardPlaying) && heardPlaying;

                if (told)
                    heardSong = unwrapHeard (heardSong, loopLength);

                // When the sound device told when its newest block is
                // heard, that; else when that block was begun.
                if (told && std::abs (heardSong - song) < 1.0)
                    marks.push_back ({ frames, capturedEnd, readAt, heardWall, heardSong, wall, true });
                else
                    marks.push_back ({ frames, capturedEnd, readAt, wall, song, wall, false });
            }
        }

        if (monitoring.load())
            monitor.push (l, r, numSamples);
    }

    JUCE_DECLARE_NON_COPYABLE (AudioIn)
};
