/*
    midi.h: MIDI keyboards, playing a track live, and recording what is
    played. Part of sona-studio-engine: main.cpp includes it inside its own
    namespace, after Reply and sendLine, and the Studio class owns one
    MidiRig.

    Keyboards. Tracktion's own search for MIDI devices is left off (it
    rebuilds its devices when the list changes, which stops a song that is
    playing). The rig opens the keyboards itself with JUCE, which tells it
    when one is plugged in or taken out, so nothing has to be looked for
    again and again and the song never stops.

    Playing live. Every note, from a keyboard or from the window (the
    computer's keys), is given to the track the person is on, through that
    track's instrument, at the start of the next block of sound. Notes,
    pitch bend, the pedals and the modulation wheel are passed on. Program
    changes, bank select, volume, pan and "reset all controllers" are not:
    which sound a track has, and how loud it is, is decided in the song.
    Everything goes out on channel 1, as the notes of the song do.

    Recording. While the song plays, the engine knows where in the song
    each block of sound starts and when that block began (SongClock). A
    note that arrives at a moment is put where the song was heard at that
    moment: the place being made, less the time sound takes to come out.
    So a note played on the click lands on the beat.

    The clock is fed in one of two ways. With the stand-in sound device
    (the tests) the device itself says when each block began, exactly.
    With a real sound card the clock plugin notes the time when the block
    reaches it and takes off how long making the block took so far (the
    share of the block's time that Tracktion measures), which is right to
    within the time it takes to make a block. SONA_STUDIO_CLOCK=plugin
    makes the stand-in device use the second way, so a test can measure
    it.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

//==============================================================================
inline double wallNow()
{
    return juce::Time::getMillisecondCounterHiRes() * 0.001;
}

/* When the newest block of sound began, and where in the song it starts.
   Written by the sound thread, read by any other. */
struct SongClock
{
    void set (double wall, double songSeconds, bool playing) noexcept
    {
        const auto s = seq.load (std::memory_order_relaxed);
        seq.store (s + 1, std::memory_order_release);       // odd: being written
        wallAtBlock.store (wall, std::memory_order_relaxed);
        songAtBlock.store (songSeconds, std::memory_order_relaxed);
        isPlaying.store (playing, std::memory_order_relaxed);
        seq.store (s + 2, std::memory_order_release);
    }

    bool get (double& wall, double& songSeconds, bool& playing) const noexcept
    {
        for (int tries = 0; tries < 10000; ++tries)
        {
            const auto s1 = seq.load (std::memory_order_acquire);

            if (s1 == 0)
                return false;

            if ((s1 & 1u) != 0)
                continue;

            wall = wallAtBlock.load (std::memory_order_relaxed);
            songSeconds = songAtBlock.load (std::memory_order_relaxed);
            playing = isPlaying.load (std::memory_order_relaxed);

            if (seq.load (std::memory_order_acquire) == s1)
                return true;
        }

        return false;
    }

    std::atomic<std::uint32_t> seq { 0 };
    std::atomic<double> wallAtBlock { 0 }, songAtBlock { 0 };
    std::atomic<bool> isPlaying { false };
};

/* A plugin that changes nothing. It sits where the whole song's sound
   goes by, so Tracktion hands it every block with the place in the song
   that the block starts at, which is what the clock needs. (Asking the
   playback context from the sound thread instead would not be safe: it
   goes away while a song is exported.) */
class SongClockPlugin  : public te::Plugin
{
public:
    SongClockPlugin (te::PluginCreationInfo info)  : te::Plugin (info) {}
    ~SongClockPlugin() override                     { notifyListenersOfDeletion(); }

    static const char* getPluginName()              { return "Sona Studio song clock"; }
    static const char* xmlTypeName;

    juce::String getName() const override           { return getPluginName(); }
    juce::String getPluginType() override           { return xmlTypeName; }
    juce::String getSelectableDescription() override { return getName(); }
    void initialise (const te::PluginInitialisationInfo&) override {}
    void deinitialise() override {}
    BusLayout getBusses() const override            { return BusLayout::singlePassThrough(); }
    bool canBeDisabled() override                   { return false; }
    bool shouldMeasureCpuUsage() const noexcept override { return false; }

    void applyToBuffer (const te::PluginRenderContext& rc) override
    {
        if (rc.isRendering)
            return;

        // Tracktion sometimes makes a block in two pieces (where the song
        // starts, or where a loop of bars goes round): the first piece is
        // the one that starts where the block does.
        const double song = rc.editTime.getStart().inSeconds();

        if (auto* clock = direct.load (std::memory_order_acquire))
        {
            // No one says when the block began, so this works it out.
            const double now = wallNow();
            const double block = sampleRate > 0 ? rc.bufferNumSamples / sampleRate : 0.0;
            const double making = juce::jlimit (0.0, 1.0, (double) engine.getDeviceManager().getCpuUsage()) * block;
            const double sinceLast = now - lastWall, songSinceLast = song - lastSong;

            // The second piece of a block comes at once after the first
            // and starts later in the song: it is not a new block.
            const bool secondPiece = rc.isPlaying && lastPlaying && songSinceLast > 0
                                       && songSinceLast < 1.0 && sinceLast < 0.5 * songSinceLast;

            if (! secondPiece)
            {
                lastWall = now;
                lastSong = song;
                lastPlaying = rc.isPlaying;
                clock->set (now - making, song, rc.isPlaying);
            }

            return;
        }

        if (! firstPiece.exchange (false, std::memory_order_acq_rel))
            return;

        songSeconds.store (song, std::memory_order_relaxed);
        playing.store (rc.isPlaying, std::memory_order_relaxed);
        blocks.fetch_add (1, std::memory_order_release);
    }

    // One engine, one song. With "direct" set the plugin feeds that clock
    // itself; otherwise it leaves the newest block for MidiRig::blockDone.
    static inline std::atomic<SongClock*> direct { nullptr };
    static inline std::atomic<double> songSeconds { 0 };
    static inline std::atomic<bool> playing { false };
    static inline std::atomic<bool> firstPiece { true };
    static inline std::atomic<std::uint64_t> blocks { 0 };

private:
    double lastWall = 0, lastSong = 0;
    bool lastPlaying = false;
};

const char* SongClockPlugin::xmlTypeName = "sonaSongClock";

/* Something told about every block the stand-in sound device made. */
struct BlockTap
{
    virtual ~BlockTap() = default;
    virtual void blockDone (double wallAtStart, const juce::AudioBuffer<float>* sound, int numSamples, double sampleRate) = 0;
};

//==============================================================================
class MidiRig  : public BlockTap,
                 private juce::MidiInputCallback
{
public:
    /* trackFor: the track with that id in the song, or nothing.
       hasInstrument: whether that track has an instrument to play. */
    MidiRig (te::Engine& e, te::Edit& ed, bool usesNullAudio,
             std::function<te::AudioTrack* (const juce::String&)> trackForId,
             std::function<bool (const juce::String&)> hasInstrumentForId)
        : engine (e), edit (ed), nullAudio (usesNullAudio),
          trackFor (std::move (trackForId)), hasInstrument (std::move (hasInstrumentForId))
    {
        engine.getPluginManager().createBuiltInType<SongClockPlugin>();
        ensureClock();

        // A count-in starts a bar before the place, which for bar 1 is
        // before the start of the song: Tracktion allows that much when a
        // one-bar count-in is asked for.
        edit.setCountInMode (te::Edit::CountIn::oneBar);

        if (! nullAudio || juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_CLOCK", {}) == "plugin")
            SongClockPlugin::direct = &clock;

        recordShift = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_RECORD_SHIFT_MS", "0").getDoubleValue() / 1000.0;
        testing = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_MIDI", {}).isNotEmpty();

        listWatch = juce::MidiDeviceListConnection::make ([this] { refreshDevices(); });

        // The keyboards that are there already are told to the window
        // once it has been told that the engine is ready.
        juce::MessageManager::callAsync ([this, ok = alive] { if (*ok) refreshDevices(); });
    }

    ~MidiRig() override
    {
        *alive = false;
        listWatch.reset();
        SongClockPlugin::direct = nullptr;

        for (auto& [id, device] : devices)
            if (device.input != nullptr)
                device.input->stop();

        devices.clear();
    }

    //==============================================================================
    // Commands.

    /* {"cmd": "midi"}: the keyboards that are connected (looked for again
       first), the track that is played, and how long sound takes to come
       out, as recording counts it. */
    juce::var midi (const juce::var&)
    {
        refreshDevices();
        juce::Array<juce::var> names;

        for (auto& [id, device] : devices)
            names.add (device.name);

        return Reply().set ("ok", true)
                      .set ("keyboards", names)
                      .set ("track", target)
                      .set ("recording", recording)
                      .set ("output_delay_ms", outputDelaySeconds() * 1000.0)
                      .toVar();
    }

    /* {"cmd": "live", "track": "t3"}: the track that keyboards and "note"
       play from now on; no track, or null, for none. Notes still held on
       the track before are let go. */
    juce::var live (const juce::var& msg)
    {
        const auto id = msg["track"].isString() ? msg["track"].toString() : juce::String();

        if (id != target)
        {
            releaseAll();
            target = id;
            toldNoInstrument = false;

            // MPE: the instrument is told again that it plays MPE (it may
            // not have been ready to hear it when the song was sent).
            if (target.isNotEmpty() && mpeFor != nullptr && mpeFor (target) && onMpeTarget != nullptr)
                onMpeTarget (target);
        }

        // Armed tracks of notes (other than this one) play along.
        if (msg.hasProperty ("also"))
        {
            releaseAlso();
            also.clear();

            if (auto* list = msg["also"].getArray())
                for (auto& a : *list)
                    if (a["track"].toString().isNotEmpty() && a["track"].toString() != target)
                        also.push_back ({ a["track"].toString(), a.getProperty ("keyboard", juce::String()).toString() });
        }

        return Reply().set ("ok", true)
                      .set ("track", target)
                      .set ("instrument", target.isNotEmpty() && hasInstrument (target))
                      .toVar();
    }

    /* {"cmd": "note", "on": true, "pitch": 60, "velocity": 100}: a note
       from the window, as if played on a keyboard. With "ms" it is let go
       by itself after that long (for hearing one note). "arrived" is when
       the line reached the engine. */
    juce::var note (const juce::var& msg, double arrived)
    {
        const int pitch = juce::jlimit (0, 127, static_cast<int> (msg["pitch"]));
        const bool on = static_cast<bool> (msg.getProperty ("on", true));
        const int velocity = juce::jlimit (1, 127, static_cast<int> (msg.getProperty ("velocity", 100)));

        if (target.isEmpty() || trackFor (target) == nullptr)
            return fail ("There is no track to play.");

        if (! hasInstrument (target))
            return fail ("This track has no instrument.");

        if (on)
            deliver (juce::MidiMessage::noteOn (1, pitch, (juce::uint8) velocity), arrived, false);
        else
            deliver (juce::MidiMessage::noteOff (1, pitch), arrived, false);

        const int ms = static_cast<int> (msg.getProperty ("ms", 0));

        if (on && ms > 0)
            juce::Timer::callAfterDelay (juce::jlimit (20, 10000, ms), [this, pitch, ok = alive]
            {
                if (*ok)
                    deliver (juce::MidiMessage::noteOff (1, pitch), wallNow(), false);
            });

        return okReply();
    }

    /* {"cmd": "notes_off"}: lets go of every note held live. */
    juce::var notesOff()
    {
        releaseAll();
        return okReply();
    }

    /* {"cmd": "midi_echo", "on": true}: the window is told each note a
       keyboard plays ({"event": "note", ...}), to say its name or to put
       it in a list. Off unless asked for. */
    juce::var echo (const juce::var& msg)
    {
        echoNotes = static_cast<bool> (msg.getProperty ("on", ! echoNotes));
        return Reply().set ("ok", true).set ("echo", echoNotes).toVar();
    }

    /* For the tests only (SONA_STUDIO_TEST_MIDI=1): a keyboard that is not
       there. {"connect": "Name"}, {"disconnect": "Name"}, {"message": [144,
       60, 100]} (as if it had just arrived from a keyboard), and
       {"play_on_clicks": 60, "count": 8, "ms": 120}: plays that note at the
       very moment each of the next clicks is heard in the stand-in sound
       device, the way someone with perfect timing would. */
    juce::var test (const juce::var& msg)
    {
        if (! testing)
            return fail ("That is for tests only.");

        if (msg.hasProperty ("connect"))
        {
            fakeDevices.addIfNotAlreadyThere (msg["connect"].toString());
            refreshDevices();
        }

        if (msg.hasProperty ("disconnect"))
        {
            fakeDevices.removeString (msg["disconnect"].toString());
            refreshDevices();
        }

        if (auto* bytes = msg["message"].getArray())
        {
            // Which keyboard it is said to come from ("from"), or the
            // made-up one that is plugged in (controls.h names it).
            const auto from = msg.hasProperty ("from") ? msg["from"].toString()
                                                       : (fakeDevices.isEmpty() ? juce::String() : fakeDevices[0]);

            if (bytes->size() > 3)
            {
                // A longer message (system exclusive: a controller's
                // Play, Stop and Record buttons).
                juce::MemoryBlock all;

                for (auto& b : *bytes)
                {
                    const auto byte = (juce::uint8) juce::jlimit (0, 255, static_cast<int> (b));
                    all.append (&byte, 1);
                }

                incoming (juce::MidiMessage (all.getData(), (int) all.getSize()), wallNow(), from);
            }
            else
            {
                juce::uint8 data[3] = { 0, 0, 0 };

                for (int i = 0; i < juce::jmin (3, bytes->size()); ++i)
                    data[i] = (juce::uint8) juce::jlimit (0, 255, static_cast<int> ((*bytes)[i]));

                incoming (juce::MidiMessage (data, juce::jmax (1, juce::jmin (3, bytes->size()))), wallNow(), from);
            }
        }

        if (msg.hasProperty ("heard"))
        {
            // The loudest moment of each click the player played on, in
            // order (meter.h: the first beat of a bar is louder than the
            // others, and an eighth between beats quieter).
            juce::Array<juce::var> levels;
            const int n = juce::jmin ((int) heardCount.load(), (int) heardPeaks.size());

            for (int i = 0; i < n; ++i)
                levels.add (heardPeaks[(size_t) i]);

            if (static_cast<bool> (msg["heard"]))
                heardCount = 0;

            return Reply().set ("ok", true).set ("levels", levels).toVar();
        }

        if (msg.hasProperty ("play_on_clicks"))
        {
            clickPitch = juce::jlimit (0, 127, static_cast<int> (msg["play_on_clicks"]));
            playerDevice = fakeDevices.isEmpty() ? juce::String() : fakeDevices[0];     // (set before it plays)
            clickNoteSeconds = juce::jlimit (10, 2000, static_cast<int> (msg.getProperty ("ms", 120))) / 1000.0;
            clicksToPlay = juce::jlimit (0, 1000, static_cast<int> (msg.getProperty ("count", 4)));
        }

        return Reply().set ("ok", true).set ("clicks_left", clicksToPlay.load()).toVar();
    }

    //==============================================================================
    // Recording.

    bool isRecording() const    { return recording; }
    double recordingFrom() const { return recordFrom; }

    /* From now on notes are kept, with where in the song they were heard.
       "fromBeat" is where the recording begins (the count-in is before
       it). */
    void startRecording (double fromBeat, double loopLength = 0)
    {
        loopBeats = juce::jmax (0.0, loopLength);
        lastRawBeat = -1.0e9;
        wrapAdded = 0;
        recorded.clear();
        open.clear();
        pedalHeld.clear();
        pedalDown = false;
        recordFrom = fromBeat;
        recording = true;
    }

    /* Ends the recording: notes still held end here. The notes as
       [{"pitch", "beat" (from the start of the song), "length",
       "velocity"}], in the order they began. */
    juce::Array<juce::var> finishRecording (double& endBeat)
    {
        double now = recordFrom;

        if (songBeatHeardAt (wallNow(), now))
            now = unwrapped (now);
        else
            now = lastHeardBeat + wrapAdded;

        endBeat = juce::jmax (recordFrom, now);
        recording = false;
        clicksToPlay = 0;       // (the tests' player stops with the recording)

        for (auto& [pitch, o] : open)
            keep (pitch, o, endBeat);

        for (auto& [pitch, o] : pedalHeld)
            keep (pitch, o, endBeat);

        open.clear();
        pedalHeld.clear();
        std::stable_sort (recorded.begin(), recorded.end(), [] (const Kept& a, const Kept& b) { return a.beat < b.beat; });

        juce::Array<juce::var> notes;

        for (auto& n : recorded)
            notes.add (Reply().set ("pitch", n.pitch).set ("beat", n.beat).set ("length", n.length)
                              .set ("velocity", n.velocity).set ("device", n.device).toVar());

        recorded.clear();
        return notes;
    }

    /* The engine made the song anew: a track that is gone is not played. */
    void songChanged()
    {
        ensureClock();

        if (target.isNotEmpty() && trackFor (target) == nullptr)
        {
            held.clear();
            sustained = false;
            target = {};
        }
    }

    /* The clock's plugin sits with whatever else is on the whole song
       (effects, say). Should those ever be made anew and it be gone with
       them, it is put back: without it nothing can be recorded. */
    void ensureClock()
    {
        auto& master = edit.getMasterPluginList();

        for (auto* p : master.getPlugins())
            if (dynamic_cast<SongClockPlugin*> (p) != nullptr)
                return;

        if (auto plugin = edit.getPluginCache().createNewPlugin (SongClockPlugin::xmlTypeName, {}))
            master.insertPlugin (plugin, -1, nullptr);
    }

    //==============================================================================
    /* Two hooks, set by the Studio.
       intercept (controls.h): every message from a keyboard is shown to it
       first, on the main thread, with the name of the keyboard it came
       from; when it answers true the message was a knob or a button that
       has a job, and goes no further.
       transposeFor: how many semitones a track is moved (its octave).
       Live notes on that track are moved by as much, so they sound as the
       track's loops and parts do; what is recorded stays the key that was
       played, and the window moves it again when it plays the part. */
    std::function<bool (const juce::MidiMessage&, double, const juce::String&)> intercept;
    std::function<int (const juce::String&)> transposeFor;
    /* Whether a track plays an MPE controller as MPE (the window's switch,
       "mpe" in the song): its notes keep their own channels, with each
       note's own pitch bend, pressure and slide (controller 74), instead
       of all coming on channel 1. */
    std::function<bool (const juce::String&)> mpeFor;
    std::function<void (const juce::String&)> onMpeTarget;

    /* The note that sounds for a key on a track moved by so many
       semitones. One that would leave the range stays in the highest (or
       lowest) octave there is; sonastudio/octave.py does the same. */
    static int soundingNote (int pitch, int semitones)
    {
        int p = pitch + semitones;

        while (p > 127)
            p -= 12;

        while (p < 0)
            p += 12;

        return p;
    }

    //==============================================================================
    /* Called after every block of sound, on the sound thread, with the
       moment the block began. */
    void blockDone (double wallAtStart, const juce::AudioBuffer<float>* sound, int numSamples, double sampleRate) override
    {
        const auto count = SongClockPlugin::blocks.load (std::memory_order_acquire);

        if (count != lastBlockCount && SongClockPlugin::direct.load (std::memory_order_relaxed) == nullptr)
        {
            lastBlockCount = count;
            clock.set (wallAtStart, SongClockPlugin::songSeconds.load (std::memory_order_relaxed),
                       SongClockPlugin::playing.load (std::memory_order_relaxed));
        }

        SongClockPlugin::firstPiece.store (true, std::memory_order_release);

        if (sound != nullptr && testing)
            playOnClicks (wallAtStart, *sound, numSamples, sampleRate);
    }

    /* audioin.h: recording from a microphone reads the same clock. */
    const SongClock& songClock() const      { return clock; }

    /* How long after a block is begun its sound is heard, as recording
       counts it. */
    double outputDelaySeconds() const
    {
        double delay = recordShift;
        auto& dm = engine.getDeviceManager();

        if (! nullAudio)
        {
            delay += dm.getOutputLatencySeconds();

            // An ALSA device takes the block when it is finished and plays
            // it after what it already holds, which is what it calls its
            // latency: one block more than that, counted from the start.
            if (auto* device = dm.deviceManager.getCurrentAudioDevice())
                if (device->getTypeName() == "ALSA" && dm.getSampleRate() > 0)
                    delay += dm.getBlockSize() / dm.getSampleRate();
        }

        if (auto* context = edit.getTransport().getCurrentPlaybackContext())
            if (dm.getSampleRate() > 0)
                delay += context->getLatencySamples() / dm.getSampleRate();

        return delay;
    }

private:
    //==============================================================================
    te::Engine& engine;
    te::Edit& edit;
    const bool nullAudio;
    std::function<te::AudioTrack* (const juce::String&)> trackFor;
    std::function<bool (const juce::String&)> hasInstrument;
    std::shared_ptr<bool> alive { std::make_shared<bool> (true) };

    struct Device
    {
        juce::String name;
        std::unique_ptr<juce::MidiInput> input;     // nothing for a test's keyboard
    };

    std::map<juce::String, Device> devices;         // by identifier
    juce::MidiDeviceListConnection listWatch;
    juce::StringArray fakeDevices;
    bool testing = false;

    juce::String target;                            // the id of the track that is played
    const te::MPESourceID sourceID = te::createUniqueMPESourceID();
    std::map<int, std::vector<int>> held;           // the key played -> the note it sounds, once for each time it is held
    bool sustained = false;                         // the pedal is down, on the instrument
    bool toldNoInstrument = false;
    bool echoNotes = false;

    SongClock clock;
    std::uint64_t lastBlockCount = 0;
    double recordShift = 0;

    struct Open   { double beat = 0; int velocity = 100; juce::String device; };
    struct Kept   { int pitch = 60; double beat = 0, length = 0; int velocity = 100; juce::String device; };

    bool recording = false;
    double recordFrom = 0, lastHeardBeat = 0;
    // Loop recording: the song goes round from loopFrom for loopBeats, and
    // places are counted on and on (each time round, loopBeats more).
    double loopBeats = 0, lastRawBeat = -1.0e9, wrapAdded = 0;

    double unwrapped (double beat)
    {
        if (loopBeats > 0 && lastRawBeat > -1.0e8 && beat < lastRawBeat - 0.5 * loopBeats)
            wrapAdded += loopBeats;

        lastRawBeat = beat;
        return beat + wrapAdded;
    }

    // Armed tracks of notes besides the one played (live "also"): each
    // plays what comes from its keyboard ("" any), moved by its octave.
    struct Also { juce::String track, keyboard; };
    std::vector<Also> also;
    std::map<int, Open> open, pedalHeld;
    bool pedalDown = false;
    std::vector<Kept> recorded;

    //==============================================================================
    static bool isWanted (const juce::MidiDeviceInfo& d)
    {
        // The kernel's "Midi Through" is a pipe, not a keyboard.
        return d.name.isNotEmpty() && ! d.name.startsWithIgnoreCase ("Midi Through");
    }

    void tell (const char* event, const juce::String& name)
    {
        juce::Array<juce::var> names;

        for (auto& [id, device] : devices)
            names.add (device.name);

        sendLine (Reply().set ("event", event).set ("name", name).set ("keyboards", names).toVar());
    }

    /* Opens keyboards that are new and lets go of those that are gone,
       telling the window of each. */
    void refreshDevices()
    {
        std::map<juce::String, juce::String> there;     // identifier -> name

        for (auto& d : juce::MidiInput::getAvailableDevices())
            if (isWanted (d))
                there[d.identifier] = d.name;

        for (auto& name : fakeDevices)
            there["test:" + name] = name;

        for (auto it = devices.begin(); it != devices.end();)
        {
            if (there.count (it->first) != 0)
            {
                ++it;
                continue;
            }

            const auto name = it->second.name;

            if (it->second.input != nullptr)
                it->second.input->stop();

            it = devices.erase (it);
            tell ("midi_disconnected", name);
        }

        for (auto& [id, name] : there)
        {
            if (devices.count (id) != 0)
                continue;

            Device device;
            device.name = name;

            if (! id.startsWith ("test:"))
            {
                device.input = juce::MidiInput::openDevice (id, this);

                if (device.input == nullptr)
                    continue;       // in use by something else, or gone again

                device.input->start();
            }

            devices[id] = std::move (device);
            tell ("midi_connected", name);
        }
    }

    //==============================================================================
    // From the keyboards' own thread.
    void handleIncomingMidiMessage (juce::MidiInput* source, const juce::MidiMessage& m) override
    {
        incoming (m, wallNow(), source != nullptr ? source->getName() : juce::String());
    }

    /* A message from a keyboard, from any thread: it is handled on the
       main thread, with the moment it arrived and the keyboard's name. */
    void incoming (const juce::MidiMessage& m, double arrived, const juce::String& device = {})
    {
        juce::MessageManager::callAsync ([this, m, arrived, device, ok = alive]
        {
            if (*ok)
                deliver (m, arrived, true, device);
        });
    }

    static bool passesOn (const juce::MidiMessage& m)
    {
        if (m.isNoteOnOrOff() || m.isPitchWheel() || m.isChannelPressure() || m.isAftertouch())
            return true;

        if (m.isController())
        {
            switch (m.getControllerNumber())
            {
                case 0: case 32:                // bank select
                case 6: case 38:                // data entry
                case 7: case 10:                // volume, pan
                case 96: case 97: case 98: case 99: case 100: case 101:
                case 121: case 122: case 124: case 125: case 126: case 127:
                    return false;
                default:
                    return true;
            }
        }

        return false;       // program changes, system messages, clocks
    }

    /* On the main thread: plays the message on the track, and keeps it
       when recording. */
    void deliver (juce::MidiMessage m, double arrived, bool fromKeyboard, const juce::String& device = {})
    {
        // A knob or a button that was given a job (controls.h) does it,
        // and is not passed on to the instrument.
        if (fromKeyboard && intercept != nullptr && intercept (m, arrived, device))
            return;

        if (! passesOn (m))
            return;

        const bool mpe = target.isNotEmpty() && mpeFor != nullptr && mpeFor (target);

        if (! mpe)
            m.setChannel (1);

        const bool noteOn = m.isNoteOn();           // (a note-on with no velocity is a note-off)
        const bool noteOff = m.isNoteOff();
        const int pitch = m.isNoteOnOrOff() ? m.getNoteNumber() : -1;

        if (fromKeyboard && echoNotes && (noteOn || noteOff))
            sendLine (Reply().set ("event", "note").set ("on", noteOn).set ("pitch", pitch)
                             .set ("velocity", noteOn ? (int) m.getVelocity() : 0).toVar());

        auto* track = target.isNotEmpty() ? trackFor (target) : nullptr;

        if (track == nullptr || ! hasInstrument (target))
        {
            // Armed tracks of notes still record and play it.
            if (! also.empty())
            {
                if (recording)
                    record (m, arrived, device);

                playOnAlso (m, device);
                return;
            }

            if (noteOn && ! toldNoInstrument)
            {
                toldNoInstrument = true;
                sendLine (Reply().set ("event", "midi_unused").set ("track", target)
                                 .set ("reason", track == nullptr ? "no track" : "no instrument").toVar());
            }

            return;
        }

        // The note that sounds: the key played, moved by the track's
        // octave. A key is let go as the note it began as, even when the
        // octave was changed while it was held.
        int sounding = pitch;

        if (noteOn)
        {
            sounding = soundingNote (pitch, transposeFor != nullptr ? transposeFor (target) : 0);
            held[pitch].push_back (sounding);
        }
        else if (noteOff)
        {
            auto found = held.find (pitch);

            if (found == held.end())
                return;         // let go already (the track changed meanwhile)

            sounding = found->second.back();
            found->second.pop_back();

            if (found->second.empty())
                held.erase (found);
        }
        else if (m.isSustainPedalOn())
            sustained = true;
        else if (m.isSustainPedalOff())
            sustained = false;

        // Kept as the key that was played (see transposeFor).
        if (recording)
            record (m, arrived, device);

        playOnAlso (m, device);

        if (sounding != pitch)
        {
            m.setNoteNumber (sounding);
        }
        else if (m.isAftertouch())
        {
            if (auto found = held.find (m.getNoteNumber()); found != held.end())
                m = juce::MidiMessage::aftertouchChange (mpe ? m.getChannel() : 1, found->second.back(),
                                                         m.getAfterTouchValue());
        }

        track->injectLiveMidiMessage (m, sourceID);
    }

    /* An armed track of notes plays what comes from its keyboard too
       (only notes and the pedal; "" any keyboard, or the computer's keys). */
    void playOnAlso (const juce::MidiMessage& m, const juce::String& device)
    {
        if (also.empty() || ! (m.isNoteOnOrOff() || m.isSustainPedalOn() || m.isSustainPedalOff()))
            return;

        for (auto& a : also)
        {
            if (a.keyboard.isNotEmpty() && a.keyboard != device)
                continue;

            auto* track = trackFor (a.track);

            if (track == nullptr || ! hasInstrument (a.track))
                continue;

            auto copy = m;

            if (m.isNoteOnOrOff())
                copy.setNoteNumber (juce::jlimit (0, 127, m.getNoteNumber() + (transposeFor != nullptr ? transposeFor (a.track) : 0)));

            track->injectLiveMidiMessage (copy, sourceID);
        }
    }

    void releaseAlso()
    {
        for (auto& a : also)
            if (auto* track = trackFor (a.track))
            {
                track->injectLiveMidiMessage (juce::MidiMessage::allNotesOff (1), sourceID);
                track->injectLiveMidiMessage (juce::MidiMessage::controllerEvent (1, 64, 0), sourceID);
            }
    }

    /* Lets go of everything held on the track that is played. */
    void releaseAll()
    {
        releaseAlso();

        auto* track = target.isNotEmpty() ? trackFor (target) : nullptr;

        if (track != nullptr)
        {
            for (auto& [pitch, notes] : held)
                for (int note : notes)
                    track->injectLiveMidiMessage (juce::MidiMessage::noteOff (1, note), sourceID);

            if (sustained)
                track->injectLiveMidiMessage (juce::MidiMessage::controllerEvent (1, 64, 0), sourceID);

            // MPE: notes were on channels of their own, each let go there.
            if (mpeFor != nullptr && mpeFor (target))
                for (int ch = 2; ch <= 16; ++ch)
                    track->injectLiveMidiMessage (juce::MidiMessage::allNotesOff (ch), sourceID);
        }

        held.clear();
        sustained = false;
    }

    //==============================================================================
    /* Where in the song (in beats) the sound was that was heard at that
       moment. False when the song is not playing. */
    bool songBeatHeardAt (double wall, double& beat)
    {
        double blockWall = 0, blockSong = 0;
        bool playing = false;

        if (! clock.get (blockWall, blockSong, playing) || ! playing)
            return false;

        const double age = wall - blockWall;

        if (age < -1.0 || age > 1.0)
            return false;       // the sound device has stopped asking

        const double heard = blockSong + age - outputDelaySeconds();
        beat = edit.tempoSequence.toBeats (te::TimePosition::fromSeconds (heard)).inBeats();
        lastHeardBeat = beat;
        return true;
    }

    void keep (int pitch, const Open& o, double endBeat)
    {
        // A note that began a little before the place (someone coming in
        // early on the first beat) begins at the place; one that ended
        // before it was part of the count-in.
        const double start = juce::jmax (recordFrom, o.beat);
        const double end = juce::jmax (endBeat, o.beat + 0.02);

        if (o.beat < recordFrom - 0.25 || end <= recordFrom)
            return;

        recorded.push_back ({ pitch, start, juce::jmax (0.02, end - start), o.velocity, o.device });
    }

    void record (const juce::MidiMessage& m, double arrived, const juce::String& device = {})
    {
        double beat = 0;

        if (! songBeatHeardAt (arrived, beat))
            return;

        beat = unwrapped (beat);

        if (m.isNoteOn())
        {
            // The same key again while the pedal still holds it: the
            // first one ends here.
            if (auto was = pedalHeld.find (m.getNoteNumber()); was != pedalHeld.end())
            {
                keep (was->first, was->second, beat);
                pedalHeld.erase (was);
            }

            if (auto was = open.find (m.getNoteNumber()); was != open.end())
                keep (was->first, was->second, beat);

            open[m.getNoteNumber()] = { beat, juce::jlimit (1, 127, (int) m.getVelocity()), device };
        }
        else if (m.isNoteOff())
        {
            auto was = open.find (m.getNoteNumber());

            if (was == open.end())
                return;

            // With the pedal down the note sounds on until the pedal
            // comes up, and that is its length.
            if (pedalDown)
                pedalHeld[was->first] = was->second;
            else
                keep (was->first, was->second, beat);

            open.erase (was);
        }
        else if (m.isSustainPedalOn())
        {
            pedalDown = true;
        }
        else if (m.isSustainPedalOff())
        {
            pedalDown = false;

            for (auto& [pitch, o] : pedalHeld)
                keep (pitch, o, beat);

            pedalHeld.clear();
        }
    }

    //==============================================================================
    // For the tests: a player who plays a note exactly when each click is
    // heard. Runs on the stand-in sound device's thread.
    std::atomic<int> clicksToPlay { 0 };
    juce::String playerDevice;      // the made-up keyboard the player plays on
    std::atomic<int> clickPitch { 60 };
    std::atomic<double> clickNoteSeconds { 0.12 };
    double quietSince = 0, noteOffAt = 0;
    bool wasQuiet = true;
    // How loud each click was, for "heard": its peak over 20 ms.
    std::array<float, 512> heardPeaks {};
    std::atomic<int> heardCount { 0 };
    int measuring = 0;
    float measurePeak = 0;

    void playOnClicks (double wallAtStart, const juce::AudioBuffer<float>& sound, int numSamples, double sampleRate)
    {
        const double blockEnd = wallAtStart + numSamples / sampleRate;

        if (noteOffAt > 0 && noteOffAt <= blockEnd)
        {
            incoming (juce::MidiMessage::noteOff (1, clickPitch.load()), noteOffAt, playerDevice);
            noteOffAt = 0;
        }

        if (clicksToPlay.load() <= 0)
        {
            wasQuiet = false;
            quietSince = 0;
            return;
        }

        for (int i = 0; i < numSamples; ++i)
        {
            float level = 0.0f;

            for (int ch = 0; ch < sound.getNumChannels(); ++ch)
                level = juce::jmax (level, std::abs (sound.getSample (ch, i)));

            const double now = wallAtStart + i / sampleRate;

            if (measuring > 0)
            {
                measurePeak = juce::jmax (measurePeak, level);

                if (--measuring == 0 && heardCount.load() < (int) heardPeaks.size())
                {
                    heardPeaks[(size_t) heardCount.load()] = measurePeak;
                    heardCount.fetch_add (1);
                }
            }

            if (level < 0.003f)
            {
                if (quietSince == 0)
                    quietSince = now;

                if (now - quietSince > 0.05)
                    wasQuiet = true;

                continue;
            }

            quietSince = 0;

            if (wasQuiet && level > 0.02f)
            {
                wasQuiet = false;

                if (clicksToPlay.fetch_sub (1) > 0)
                {
                    measuring = juce::jmax (1, (int) (0.02 * sampleRate));
                    measurePeak = level;
                    incoming (juce::MidiMessage::noteOn (1, clickPitch.load(), (juce::uint8) 100), now, playerDevice);
                    noteOffAt = now + clickNoteSeconds.load();
                }
            }
        }
    }

    JUCE_DECLARE_NON_COPYABLE (MidiRig)
};
