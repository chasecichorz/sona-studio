/*
    sona-studio-engine: Sona Studio's sound engine.

    Tracktion Engine with no window of its own. It reads one JSON object
    per line on standard input and answers each with one JSON object per
    line on standard output:

        {"id": 1, "cmd": "tempo", "bpm": 120}
        {"id": 1, "ok": true, "bpm": 120}

    Anything that is not an answer (log lines from plugins and so on) goes
    to standard error, so standard output stays clean JSON.

    Sound goes out through the computer's sound system (ALSA or JACK,
    which PipeWire provides), or, with SONA_STUDIO_AUDIO=null, through a
    stand-in device that runs in real time and throws the sound away
    while measuring how loud it was. Tests use the stand-in; a render to
    a WAV file never needs a sound device at all.

    Commands (see the README for the full list and answers):
        hello, scan, instruments, plugins, song, audition, audition_stop,
        preview, preview_stop, play, stop, click, click_beats, state, render, measure, programs, params,
        param, plugin_state, quit,
        midi, live, note, notes_off, midi_echo, record, record_stop,
        controls, learn,
        inputs, input_check, input_check_stop, record_audio,
        record_audio_stop

    Instruments, effects and their settings are in plugins.h; MIDI
    keyboards, playing live and recording in midi.h; the knobs and
    buttons of a MIDI controller in controls.h; recording from a
    microphone in audioin.h; what happens when a plugin crashes in
    guard.h.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#include <tracktion_engine/tracktion_engine.h>
#include <tracktion_graph/tracktion_graph/tracktion_PlayHead.h>     // a loop recording's loop at once (armLoop)
#include <tracktion_engine/3rd_party/signalsmith-stretch/signalsmith-stretch.h>

#include <array>
#include <atomic>
#include <cerrno>
#include <condition_variable>
#include <csignal>
#include <cstdio>
#include <deque>
#include <exception>
#include <iostream>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>
#include <dirent.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
#include <alsa/asoundlib.h>     // audioin.h: the microphone is opened with ALSA
#include <dlfcn.h>              // audioin.h: OutputTap

namespace te = tracktion;
using namespace tracktion::literals;

namespace
{
//==============================================================================
// Talking to the window.
std::mutex outMutex;
int answerFd = 1;

void sendLine (const juce::var& v)
{
    const std::lock_guard<std::mutex> lock (outMutex);
    auto text = juce::JSON::toString (v, true).toStdString() + "\n";
    const char* p = text.data();
    auto left = text.size();

    while (left > 0)
    {
        auto n = ::write (answerFd, p, left);

        if (n <= 0)
            return;

        p += n;
        left -= (size_t) n;
    }
}

struct Reply
{
    juce::DynamicObject::Ptr obj { new juce::DynamicObject() };

    Reply& set (const juce::Identifier& name, const juce::var& value)
    {
        obj->setProperty (name, value);
        return *this;
    }

    juce::var toVar() const    { return juce::var (obj.get()); }
};

juce::var fail (const juce::String& message)
{
    return Reply().set ("ok", false).set ("error", message).toVar();
}

juce::var okReply()
{
    return Reply().set ("ok", true).toVar();
}

#include "midi.h"
#include "midiout.h"        // MIDI output and MIDI clock to hardware synths
#include "audioin.h"        // recording from a microphone
#include "levels.h"         // how loud a sound file is (render, file_peak)
#include "meter.h"          // time signatures: where the click plays

//==============================================================================
// The lines that arrive on standard input, read on their own thread and
// handled on the message thread, one at a time.
struct InputQueue
{
    std::mutex mutex;
    std::deque<std::pair<std::string, double>> lines;   // each with the moment it arrived
    std::atomic<bool> finished { false };

    void start()
    {
        std::thread ([this]
        {
            std::string line;

            while (std::getline (std::cin, line))
            {
                const std::lock_guard<std::mutex> lock (mutex);
                lines.emplace_back (line, wallNow());
            }

            finished = true;
        }).detach();
    }

    bool pop (std::string& line, double& arrived)
    {
        const std::lock_guard<std::mutex> lock (mutex);

        if (lines.empty())
            return false;

        line = std::move (lines.front().first);
        arrived = lines.front().second;
        lines.pop_front();
        return true;
    }
};

//==============================================================================
bool useNullAudio()
{
    return juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_AUDIO", {}) == "null";
}

struct Behaviour  : public te::EngineBehaviour
{
    bool autoInitialiseDeviceManager() override     { return ! useNullAudio(); }
    bool addSystemAudioIODeviceTypes() override     { return ! useNullAudio(); }
    bool shouldOpenAudioInputByDefault() override   { return false; }
    bool canScanPluginsOutOfProcess() override      { return true; }      // plugins.h

    /* Room for a whole channel strip on a track and on the whole song
       (Tracktion's own limits are 16 and 4): the mixer's parts (mixer.h)
       and the song's meter take places too. */
    te::EditLimits getEditLimits() override
    {
        te::EditLimits limits;
        limits.maxPluginsOnTrack = 64;
        limits.maxNumMasterPlugins = 32;
        return limits;
    }
};

//==============================================================================
/* The stand-in sound device: a thread that asks the engine for one block of
   sound every 512 samples' worth of time, like a sound card would, and
   keeps the loudest level it heard. Nothing reaches a speaker. */
struct NullAudio
{
    NullAudio (te::Engine& e)
        : hosted (e.getDeviceManager().getHostedAudioDeviceInterface())
    {
        te::HostedAudioDeviceInterface::Parameters p;
        p.sampleRate = sampleRate;
        p.blockSize = blockSize;
        p.inputChannels = 0;
        p.outputChannels = 2;
        hosted.initialise (p);
        hosted.prepareToPlay (sampleRate, blockSize);

        thread = std::thread ([this] { run(); });
    }

    ~NullAudio()
    {
        running = false;
        thread.join();
    }

    void run()
    {
        juce::AudioBuffer<float> buffer (2, blockSize);
        juce::MidiBuffer midi;
        const auto blockTime = std::chrono::duration<double> (blockSize / sampleRate);
        auto next = std::chrono::steady_clock::now();

        // Tests only: what the stand-in device "plays" is also added to
        // this file (stereo, 32-bit float, 44100 Hz, no header) while
        // the file is there, so a test can hear what really went out while
        // playing, not only a render. The test makes the file to start and
        // removes it to stop.
        const auto capturePath = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_CAPTURE", {}).toStdString();
        std::FILE* capture = nullptr;
        std::vector<float> interleaved ((size_t) blockSize * 2);

        while (running)
        {
            buffer.clear();
            midi.clear();
            const double began = wallNow();
            hosted.processBlock (buffer, midi);

            if (auto* t = tap.load())
                t->blockDone (began, &buffer, blockSize, sampleRate);

            if (! capturePath.empty())
            {
                const bool wanted = ::access (capturePath.c_str(), F_OK) == 0;

                if (wanted && capture == nullptr)
                    capture = std::fopen (capturePath.c_str(), "ab");
                else if (! wanted && capture != nullptr)
                {
                    std::fclose (capture);
                    capture = nullptr;
                }
            }

            if (capture != nullptr)
            {
                for (int i = 0; i < blockSize; ++i)
                {
                    interleaved[(size_t) i * 2] = buffer.getSample (0, i);
                    interleaved[(size_t) i * 2 + 1] = buffer.getSample (1, i);
                }

                std::fwrite (interleaved.data(), sizeof (float), interleaved.size(), capture);
                std::fflush (capture);
            }

            // audioin.h: the tests' made-up microphones "hear" this block.
            if (auto* in = input.load())
                in->deviceBlock (began, buffer, blockSize, sampleRate);

            auto level = buffer.getMagnitude (0, blockSize);

            if (level > peak.load())
                peak = level;

            // Each side on its own too (pan.h: the tests hear a track move).
            const auto levelLeft = buffer.getMagnitude (0, 0, blockSize);
            const auto levelRight = buffer.getMagnitude (1, 0, blockSize);

            if (levelLeft > peakLeft.load())
                peakLeft = levelLeft;

            if (levelRight > peakRight.load())
                peakRight = levelRight;

            samples += blockSize;
            next += std::chrono::duration_cast<std::chrono::steady_clock::duration> (blockTime);
            std::this_thread::sleep_until (next);
        }

        if (capture != nullptr)
            std::fclose (capture);
    }

    te::HostedAudioDeviceInterface& hosted;
    const double sampleRate = 44100.0;
    const int blockSize = 512;
    std::atomic<bool> running { true };
    std::atomic<BlockTap*> tap { nullptr };     // told about every block (midi.h)
    std::atomic<TestInputs*> input { nullptr }; // the tests' made-up microphones (audioin.h)
    std::atomic<float> peak { 0.0f };
    std::atomic<float> peakLeft { 0.0f }, peakRight { 0.0f };
    std::atomic<std::int64_t> samples { 0 };
    std::thread thread;
};

//==============================================================================
/* Tracktion asks the program to run long jobs (rendering a song to a file)
   "with a progress bar". There is no bar here: the job runs on a thread of
   its own while this thread keeps handling the messages plugins need. */
struct UI  : public te::UIBehaviour
{
    void runTaskWithProgressBar (te::ThreadPoolJobWithProgress& task) override
    {
        struct Runner  : public juce::Thread
        {
            Runner (te::ThreadPoolJobWithProgress& t) : juce::Thread ("render"), job (t)   { startThread(); }
            ~Runner() override  { stopThread (10000); }

            void run() override
            {
                while (! threadShouldExit())
                    if (job.runJob() != juce::ThreadPoolJob::jobNeedsRunningAgain)
                        break;
            }

            te::ThreadPoolJobWithProgress& job;
        };

        Runner runner (task);

        while (runner.isThreadRunning())
            if (! juce::MessageManager::getInstance()->runDispatchLoopUntil (10))
                break;
    }
};

//==============================================================================
/* A Surge XT patch file (.fxp) is a 60-byte header and then the patch
   itself, which is what Surge XT keeps as its state. Returns the patch, or
   nothing if the file is not one. */
juce::MemoryBlock readFxpChunk (const juce::File& file)
{
    juce::MemoryBlock data;

    if (! file.loadFileAsData (data) || data.getSize() < 60)
        return {};

    auto* bytes = static_cast<const unsigned char*> (data.getData());

    if (memcmp (bytes, "CcnK", 4) != 0 || memcmp (bytes + 8, "FPCh", 4) != 0)
        return {};

    const size_t size = (size_t (bytes[56]) << 24) | (size_t (bytes[57]) << 16)
                      | (size_t (bytes[58]) << 8) | size_t (bytes[59]);

    if (size == 0 || 60 + size > data.getSize())
        return {};

    return juce::MemoryBlock (bytes + 60, size);
}

//==============================================================================
// A plugin that crashes says its name before the engine goes.
#include "guard.h"
// A track's place between left and right, and the Auto pan effect.
#include "pan.h"
// Sona Studio's own effects: equalizer, compressor, limiter and the rest.
#include "effects.h"
// Touch effects: the filter, echo, beat repeat and gate of the XY pad.
#include "touchfx.h"

//==============================================================================
// Instruments, effects and their settings.
#include "clap.h"
#include "plugins.h"

// The knobs and buttons of a MIDI controller that were given a job.
#include "controls.h"

// Buses, sends, a track's output, sidechains and automation.
#include "mix.h"

// The mixing console: input trim, phase, width, and the meters.
#include "mixer.h"

//==============================================================================
class Studio
{
public:
    Studio()
    {

        if (useNullAudio())
            nullAudio = std::make_unique<NullAudio> (engine);

        // Tracktion looks for new MIDI devices every few seconds, and when
        // the list changes it rebuilds its devices, which stops a song that
        // is playing (on PipeWire it changes once, just after starting).
        // Sona Studio uses no MIDI devices yet, so it does not look.
        engine.getDeviceManager().setMidiDeviceScanIntervalSeconds (0);

        edit = te::Edit::createSingleTrackEdit (engine, te::Edit::EditRole::forEditing);
        // Samples are named by their full path.
        edit->filePathResolver = [] (const juce::String& path) { return juce::File (path); };

        // The one track an edit starts with is not used: tracks come and go
        // with the song.
        for (auto* t : te::getAudioTracks (*edit))
            edit->deleteTrack (t);

        // Room for a whole band: each sound is about as loud on its own as
        // the others, and six of them together must still not clip.
        edit->getMasterVolumePlugin()->setVolumeDb (-6.0f);
        edit->tempoSequence.getTempo (0)->setBpm (110.0);

        // The click on each beat (Tracktion's own, a higher one on the
        // first beat of a bar): off until asked for. It is added after the
        // song's own sound, so it is never in an exported file and is not
        // counted when the song's loudness is measured.
        edit->clickTrackEnabled = false;
        edit->clickTrackRecordingOnly = false;
        edit->clickTrackEmphasiseBars = true;
        edit->clickTrackGain = clickGain;
        plugins = std::make_unique<Plugins> (engine, *edit);      // plugins.h
        pan::registerTypes (engine);                              // pan.h
        touchfx::registerTypes (engine);                          // touchfx.h
        mix::registerTypes (engine);                              // mix.h
        fx::registerTypes (engine);                               // effects.h
        mixer::registerTypes (engine);                            // mixer.h
        engine.getPluginManager().createBuiltInType<InputMonitor>();     // audioin.h: input monitoring

        midi = std::make_unique<MidiRig> (engine, *edit, nullAudio != nullptr,
            [this] (const juce::String& id) -> te::AudioTrack*
            {
                auto found = slots.find (id);
                return found != slots.end() && ! found->second.audition ? found->second.track.get() : nullptr;
            },
            [this] (const juce::String& id)
            {
                auto found = slots.find (id);
                return found != slots.end() && (found->second.instrument != nullptr || found->second.midiOut != nullptr);
            });

        midiOut = std::make_unique<MidiOutRig> (engine, *edit);   // midiout.h

        if (nullAudio != nullptr)
            nullAudio->tap = midi.get();

        // meter.h: the click follows the song's time signatures; the Edit
        // stays in four-four. Its first bar is made as long as a bar can be
        // (16 beats), so that Tracktion allows a count-in of up to two of
        // them before the start of the song: a bar of 12/8 is 6 beats, of
        // 16/2 is 32.
        meter = std::make_unique<Meter>();
        edit->tempoSequence.getTimeSig (0)->numerator = 16;
        edit->setCountInMode (te::Edit::CountIn::twoBar);

        // audioin.h: the microphone. Nothing is opened here.
        testInputs = std::make_unique<TestInputs>();
        audioIn = makeAudioIn();

        if (nullAudio != nullptr)
            nullAudio->input = testInputs.get();

        // controls.h: knobs and buttons with a job are dealt with before
        // a message is played, and a knob's setting is looked for again
        // when its plugin went away.
        controls = std::make_unique<Controls> (*plugins, [this] (const juce::var& target) -> te::Plugin*
        {
            juce::String problem;
            return pluginFor (target, problem);
        });
        midi->intercept = [this] (const juce::MidiMessage& m, double arrived, const juce::String& device)
        {
            // A control surface (Mackie Control): everything it sends is
            // the window's to understand (sonastudio/surface.py), and
            // nothing of it is played.
            if (surfaceDevice.isNotEmpty() && device == surfaceDevice)
            {
                juce::Array<juce::var> bytes;

                for (int i = 0; i < m.getRawDataSize(); ++i)
                    bytes.add ((int) m.getRawData()[i]);

                sendLine (Reply().set ("event", "surface").set ("data", bytes).toVar());
                return true;
            }

            return controls != nullptr && controls->incoming (m, arrived, device);
        };
        plugins->onForget = [this] (te::Plugin* plugin)
        {
            if (controls != nullptr)
                controls->forget (plugin);
        };

        // MPE: a track whose switch is on keeps each note's own channel.
        midi->mpeFor = [this] (const juce::String& id)
        {
            auto found = slots.find (id);
            return found != slots.end() && found->second.mpe;
        };

        midi->onMpeTarget = [this] (const juce::String& id)
        {
            if (auto found = slots.find (id); found != slots.end())
                tellMpe (found->second, true);
        };

        // A track's octave: live notes are moved as its loops and parts are.
        midi->transposeFor = [this] (const juce::String& id)
        {
            auto found = slots.find (id);
            return found != slots.end() ? found->second.transpose : 0;
        };

        edit->getTransport().ensureContextAllocated();
    }

    ~Studio()
    {
        *alive = false;
        if (edit != nullptr)
            edit->getTransport().stop (false, false);

        if (auto* m = metered.get())
            m->removeClient (meterClient);

        // The stand-in sound device stops asking for sound before the song
        // and its instruments go away.
        nullAudio.reset();
        audioIn.reset();        // audioin.h
        midi.reset();
        controls.reset();
        songLanes.clear();
        slots.clear();
        // The effects of the whole song are let go while the song is still
        // there. (Kept until after it, the engine ended with "double free
        // or corruption" when it was closed with such an effect in place.)
        songEffects.effects.clear();
        songMeter = nullptr;
        plugins.reset();
        edit.reset();

        if (stretchFolder != juce::File())
            stretchFolder.deleteRecursively();
    }

    juce::var handle (const juce::var& msg, double arrived)
    {
        const auto cmd = msg["cmd"].toString();

        // SONA_STUDIO_DEBUG=1: each command, and whether the song was
        // playing before it, on standard error.
        if (debug)
            std::cerr << "command " << cmd << " (playing: " << edit->getTransport().isPlaying() << ")" << std::endl;

        if (cmd == "hello")          return hello();
        if (cmd == "scan")           return scan (msg);
        if (cmd == "instruments")    return instruments();
        // plugins.h
        if (cmd == "plugins")        return pluginList();
        if (cmd == "measure")        return measure (msg);
        if (cmd == "programs")       return programs (msg);
        if (cmd == "params")         return params (msg);
        if (cmd == "param")          return param (msg);
        if (cmd == "plugin_state")   return pluginState (msg);
        if (cmd == "param_words")    return paramWords (msg);
        if (cmd == "song")           return song (msg);
        if (cmd == "audition")       return audition (msg);
        if (cmd == "audition_stop")  return auditionStop (msg);
        if (cmd == "preview")        return preview (msg);
        if (cmd == "preview_stop")   return previewStop();
        if (cmd == "play")           return play (msg);
        if (cmd == "stop")           return stop();
        if (cmd == "click")          return click (msg);
        if (cmd == "click_beats")    return clickBeats (msg);
        if (cmd == "state")          return state();
        if (cmd == "meters")         return meters (msg);
        if (cmd == "render")         return render (msg);
        if (cmd == "file_peak")      return filePeak (msg);
        if (cmd == "file_scan")      return fileScan (msg);
        if (cmd == "note")           return midi->note (msg, arrived);
        if (cmd == "notes_off")      return midi->notesOff();
        if (cmd == "live")           return midi->live (msg);
        if (cmd == "midi")           return midi->midi (msg);
        if (cmd == "midi_echo")      return midi->echo (msg);
        if (cmd == "midi_test")      return midi->test (msg);
        // midiout.h: hardware synths and MIDI clock
        if (cmd == "midi_outputs")   return midiOut->outputsCommand();
        if (cmd == "midi_clock")     return midiOut->clockCommand (msg);
        if (cmd == "midi_panic")     return midiOut->panicCommand();
        if (cmd == "midi_out_log")   return midiOut->testLogCommand (msg);
        if (cmd == "record")         return record (msg);
        if (cmd == "record_stop")    return recordStop();
        // audioin.h: the microphone
        if (cmd == "inputs")             return audioIn->inputs();
        if (cmd == "input_check")        return inputCheck (msg);
        if (cmd == "input_check_stop")   return audioIn->checkStop();
        if (cmd == "record_audio")       return recordAudio (msg);
        if (cmd == "record_audio_stop")  return recordAudioStop();
        if (cmd == "monitor")            return monitor (msg);
        if (cmd == "join_audio")         return joinAudio (msg);
        // controls.h
        if (cmd == "controls")       return controls->set (msg);
        if (cmd == "learn")          return controls->learn (msg);
        // a control surface (Mackie Control)
        if (cmd == "surface")        return surface (msg);
        if (cmd == "surface_send")   return surfaceSend (msg);

        return fail ("Unknown command: " + cmd);
    }

    /* Called often from the main loop, between commands. */
    void tick()
    {
        plugins->tick();      // plugins.h: a scan in the background that has ended
        audioIn->tick();      // audioin.h: a check of the microphone that has ended
        armLoop();            // a loop recording's loop, once the song is in it
        controls->tick();     // controls.h: a knob that has stopped moving
        tickPreview();        // a preview round marked bars: the bars before it
    }

    /* {"cmd": "surface", "device": "X-Touch"}: the MIDI device that is a
       control surface speaking Mackie Control; "" for none. What it sends
       is told to the window ({"event": "surface", "data": [bytes]}), and
       the MIDI output of the same name is opened to answer it. With
       {"sent": true} (tests only): what was sent to it, and forgotten. */
    juce::var surface (const juce::var& msg)
    {
        if (static_cast<bool> (msg.getProperty ("sent", false)))
        {
            if (! testingMidi)
                return fail ("That is for tests only.");

            auto out = Reply().set ("ok", true).set ("sent", surfaceSent).toVar();
            surfaceSent.clear();
            return out;
        }

        surfaceDevice = msg.getProperty ("device", juce::String()).toString();
        surfaceOut.reset();

        if (surfaceDevice.isNotEmpty())
            for (auto& d : juce::MidiOutput::getAvailableDevices())
                if (d.name == surfaceDevice)
                {
                    surfaceOut = juce::MidiOutput::openDevice (d.identifier);
                    break;
                }

        return Reply().set ("ok", true).set ("device", surfaceDevice)
                      .set ("output", surfaceOut != nullptr || (testingMidi && surfaceDevice.isNotEmpty())).toVar();
    }

    /* {"cmd": "surface_send", "messages": [[0x90, 16, 127], [0xF0, ...]]}:
       lights, motor faders and the display of the control surface. */
    juce::var surfaceSend (const juce::var& msg)
    {
        int sent = 0;

        if (auto* list = msg["messages"].getArray())
        {
            for (auto& one : *list)
            {
                auto* bytes = one.getArray();

                if (bytes == nullptr || bytes->isEmpty())
                    continue;

                juce::MemoryBlock data;

                for (auto& b : *bytes)
                {
                    const auto byte = (juce::uint8) juce::jlimit (0, 255, static_cast<int> (b));
                    data.append (&byte, 1);
                }

                const auto* d = static_cast<const juce::uint8*> (data.getData());
                const bool sysex = d[0] == 0xF0;

                if (! sysex && (data.getSize() > 3 || (d[0] & 0x80) == 0))
                    continue;

                const juce::MidiMessage m = sysex ? juce::MidiMessage (data.getData(), (int) data.getSize())
                                                  : juce::MidiMessage (data.getData(), (int) data.getSize(), 0.0);

                if (surfaceOut != nullptr)
                    surfaceOut->sendMessageNow (m);

                if (testingMidi && surfaceSent.size() < 4096)
                    surfaceSent.add (one);

                ++sent;
            }
        }

        return Reply().set ("ok", true).set ("sent", sent).toVar();
    }

private:
    juce::String surfaceDevice;
    std::unique_ptr<juce::MidiOutput> surfaceOut;
    juce::Array<juce::var> surfaceSent;
    const bool testingMidi = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_MIDI", {}).isNotEmpty();


    const bool debug = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_DEBUG", {}).isNotEmpty();
    te::Engine engine { "SonaStudio", std::make_unique<UI>(), std::make_unique<Behaviour>() };
    std::unique_ptr<NullAudio> nullAudio;
    std::unique_ptr<Meter> meter;           // meter.h (before the Edit: it goes after it)
    std::unique_ptr<te::Edit> edit;
    std::unique_ptr<Plugins> plugins;       // plugins.h
    EffectChain songEffects;                // plugins.h: the effects of the whole song
    std::unique_ptr<MidiRig> midi;      // MIDI keyboards, playing live, recording
    std::unique_ptr<MidiOutRig> midiOut; // midiout.h: MIDI output and clock to hardware synths
    std::unique_ptr<TestInputs> testInputs;     // audioin.h: the tests' made-up inputs, for every AudioIn
    std::unique_ptr<AudioIn> audioIn;   // audioin.h: checking a microphone
    // audioin.h: the inputs being recorded, one for each armed track (or
    // the one of Control+R with none armed), and those only heard.
    struct RecLane
    {
        juce::String track;
        std::unique_ptr<AudioIn> in;
    };
    std::vector<RecLane> recLanes;
    std::map<juce::String, std::unique_ptr<AudioIn>> monitorIns;
    std::unique_ptr<AudioIn> makeAudioIn()
    {
        return std::make_unique<AudioIn> (engine, midi->songClock(), nullAudio != nullptr, *testInputs);
    }
    std::unique_ptr<Controls> controls; // controls.h: knobs and buttons with a job

    /* One track of the song, or one used to hear a loop on its own ("audition"
       tracks, one for each sound, kept so moving through loops is quick). */
    struct Placed
    {
        te::Clip::Ptr clip;
        int count = 0;            // its notes (1 for a recorded loop)
        juce::String stretch;     // the stretched file it plays, if any
    };

    struct Slot
    {
        te::AudioTrack::Ptr track;
        juce::String soundKey;
        te::Plugin::Ptr instrument;
        InstrumentState given;      // plugins.h: what the instrument was last given
        EffectChain chain;          // plugins.h: the track's effects
        te::Plugin::Ptr panner;     // pan.h: there once the track was moved out of the centre
        te::Plugin::Ptr midiOut;    // midiout.h: MIDI output to external hardware
        te::Plugin::Ptr inputMonitor;               // audioin.h: its input is heard, first in its row
        std::shared_ptr<MonitorFeed> feed;          // and what feeds it
        bool audible = true;
        bool audition = false;
        int transpose = 0;          // semitones live notes are moved by: the track's octave ("transpose")
        bool mpe = false;           // an MPE controller plays it as MPE ("mpe"; midi.h)
        te::Plugin* mpeTold = nullptr;              // the instrument last told to play MPE
        // mix.h: a bus's return, the mute that can be automated, the
        // sends, where the sound goes, and the automated settings.
        te::Plugin::Ptr ret, gate;
        // mixer.h: input trim and phase, width, and the meter.
        te::Plugin::Ptr input, width, meter;
        std::vector<mix::Send> sends;
        juce::String outputTo;
        std::map<juce::String, mix::Lane> lanes;
        // The clips on the track, by what they were made from, so that a
        // clip that has not changed is left alone (see setClips).
        std::map<juce::String, Placed> placed;
    };

    std::map<juce::String, Slot> slots;

    /* MPE on or off for a track: its instrument is told with the MPE
       Configuration Message (a lower zone, all fifteen other channels) and
       a pitch bend range of 48 semitones on them, as MPE controllers send
       it. Surge XT and Vitalium switch to MPE when told so. */
    void setMpe (Slot& slot, bool on)
    {
        auto* instrument = slot.instrument.get();
        const bool was = slot.mpe;
        slot.mpe = on;

        if (slot.track == nullptr || instrument == nullptr)
            return;

        if (on == was && (! on || slot.mpeTold == instrument))
            return;

        tellMpe (slot, on);
    }

    void tellMpe (Slot& slot, bool on)
    {
        auto* instrument = slot.instrument.get();

        if (slot.track == nullptr || instrument == nullptr)
            return;

        // RPN 6 on the zone's first channel: how many channels its notes
        // use (15: all the others; 0: MPE off). One message at a time, a
        // block of sound apart: a VST3 instrument gets controllers as
        // settings, and those of one block come in the order of their
        // numbers, not as sent, which would break the message apart.
        // (The pitch bend of a note's channel is left at MPE's own 48
        // semitones, which MPE controllers send and instruments expect.)
        plugins->setMpeSettings (*instrument, on);        // Vitalium's own switch for it (plugins.h)

        const int counts[] = { 0, 6, on ? 15 : 0, 127, 127 };
        const int numbers[] = { 101, 100, 6, 101, 100 };
        te::AudioTrack::Ptr track = slot.track;
        auto ok = alive;

        for (int i = 0; i < 5; ++i)
        {
            auto m = juce::MidiMessage::controllerEvent (1, numbers[i], counts[i]);
            juce::Timer::callAfterDelay (1 + 25 * i, [track, m, ok, src = mpeSource]
            {
                if (*ok)
                    track->injectLiveMidiMessage (m, src);
            });
        }

        slot.mpeTold = on ? instrument : nullptr;
    }

    const te::MPESourceID mpeSource = te::createUniqueMPESourceID();
    std::shared_ptr<bool> alive = std::make_shared<bool> (true);    // false once the Studio is going
    std::map<juce::String, mix::Lane> songLanes;      // mix.h: the whole song's automation
    te::Plugin::Ptr songMeter;                        // mixer.h: the whole song's meter
    juce::String auditioning;     // the audition slot playing now, if any
    juce::var songLoop;           // [start, end] in beats, or nothing
    bool clickWanted = false;     // a click on each beat while the song plays
    int renders = 0;              // sound files made, for their names while they are made
    static constexpr float clickGain = 0.4f;     // of the click sound's full level

    /* How loud the whole song is, after its own volume and before the
       click: Tracktion measures it where the sound leaves for the sound
       card. The loudest level since it was last asked for is kept. */
    te::LevelMeasurer::Client meterClient;
    juce::WeakReference<te::LevelMeasurer> metered;

    void attachMeter()
    {
        auto* context = edit->getTransport().getCurrentPlaybackContext();
        auto* now = context != nullptr ? &context->masterLevels : nullptr;

        if (now == metered.get())
            return;

        if (auto* m = metered.get())
            m->removeClient (meterClient);

        metered = now;

        if (now != nullptr)
            now->addClient (meterClient);
    }

    /* The loudest level since the last time, in decibels; 0 is the most a
       sound file or a sound card can hold, and above it the sound distorts.
       -100 when there was nothing. */
    float takePeakDb()
    {
        attachMeter();
        float peak = -100.0f;

        for (int i = 0; i < meterClient.getNumChannelsUsed(); ++i)
            peak = std::max (peak, meterClient.getAndClearAudioLevel (i).dB);

        return peak;
    }

    te::TimePosition beatToTime (double beat)
    {
        return edit->tempoSequence.toTime (te::BeatPosition::fromBeats (beat));
    }

    double timeToBeat (te::TimePosition t)
    {
        return edit->tempoSequence.toBeats (t).inBeats();
    }

    //==============================================================================
    juce::var hello()
    {
        auto* dm = &engine.getDeviceManager();
        juce::String device = nullAudio != nullptr ? "null"
                            : (dm->deviceManager.getCurrentAudioDevice() != nullptr
                                 ? dm->deviceManager.getCurrentAudioDevice()->getTypeName() + ": "
                                     + dm->deviceManager.getCurrentAudioDevice()->getName()
                                 : juce::String());

        return Reply().set ("ok", true)
                      .set ("engine", "Tracktion Engine " + te::Engine::getVersion())
                      .set ("juce", juce::SystemStats::getJUCEVersion())
                      .set ("audio_device", device)
                      .toVar();
    }

    //==============================================================================
    // Plugins (plugins.h does the work)

    juce::var scan (const juce::var& msg)
    {
        return plugins->scan (msg);
    }

    juce::var instruments()
    {
        return Reply().set ("ok", true).set ("instruments", plugins->listing().obj->getProperty ("instruments")).toVar();
    }

    /* Everything that was found: "instruments" and "effects" (each with
       "key", "name", "maker", "format"), "builtin" (Tracktion's own
       effects, by type), "failed" (names), "scanning", and "unlooked":
       nothing was looked for yet, in a new account or after an update,
       so the lists are empty or out of date (Plugins::unlooked). */
    juce::var pluginList()
    {
        return plugins->listing().set ("ok", true).set ("builtin", Plugins::builtInEffects())
                                 .set ("scanning", plugins->scanning())
                                 .set ("unlooked", plugins->unlooked()).toVar();
    }

    /* Makes the slot's instrument what the sound asks for (see
       Plugins::ensureInstrument for the kinds of sound). Returns a problem
       in plain words, or nothing. */
    juce::String makeInstrument (Slot& slot, const juce::var& sound)
    {
        return plugins->ensureInstrument (*slot.track, slot.instrument, slot.soundKey, slot.given, sound);
    }

    /* The plugin a command is about:
         {"track": "t1"}                    that track's instrument
         {"track": "t1", "effect": "e3"}    one of its effects
         {"effect": "e3"}                   one of the whole song's effects
         {"sound": {...}}                   the instrument a sound is heard
                                            with in the Sounds window (made
                                            if it is not there yet) */
    te::Plugin* pluginFor (const juce::var& msg, juce::String& problem)
    {
        const auto effect = msg.getProperty ("effect", juce::String()).toString();

        if (msg.hasProperty ("sound"))
        {
            auto& slot = slotFor ("audition:" + Plugins::identityOf (msg["sound"]), true);
            problem = makeInstrument (slot, msg["sound"]);

            if (slot.instrument == nullptr && problem.isEmpty())
                problem = "This sound has no instrument.";

            return slot.instrument.get();
        }

        if (msg.hasProperty ("track"))
        {
            auto found = slots.find (msg["track"].toString());

            if (found == slots.end())
            {
                problem = "There is no such track.";
                return nullptr;
            }

            auto* plugin = effect.isNotEmpty() ? found->second.chain.find (effect) : found->second.instrument.get();

            if (plugin == nullptr)
                problem = effect.isNotEmpty() ? "That effect is not there." : "This track has no instrument.";

            return plugin;
        }

        auto* plugin = songEffects.find (effect);

        if (plugin == nullptr)
            problem = "That effect is not there.";

        return plugin;
    }

    juce::var params (const juce::var& msg)
    {
        juce::String problem;

        if (auto* plugin = pluginFor (msg, problem))
        {
            // mix.h: whether it can listen to another track (a sidechain).
            auto reply = plugins->params (*plugin);

            if (auto* o = reply.getDynamicObject())
                o->setProperty ("sidechain", plugin != slotInstrument (msg) && plugin->canSidechain());

            return reply;
        }

        return fail (problem);
    }

    /* The instrument of the track a message names, if it names one. */
    te::Plugin* slotInstrument (const juce::var& msg)
    {
        auto found = slots.find (msg.getProperty ("track", juce::String()).toString());
        return found != slots.end() ? found->second.instrument.get() : nullptr;
    }

    juce::var param (const juce::var& msg)
    {
        juce::String problem;

        if (auto* plugin = pluginFor (msg, problem))
            return plugins->setParam (*plugin, msg);

        return fail (problem);
    }

    juce::var programs (const juce::var& msg)
    {
        juce::String problem;

        if (auto* plugin = pluginFor (msg, problem))
            return plugins->programs (*plugin);

        return fail (problem);
    }

    /* The plugin's whole state, to be kept in the song and given back in
       "song" as the sound's or the effect's "state". What is handed out
       here counts as given, so sending it back changes nothing. */
    juce::var pluginState (const juce::var& msg)
    {
        juce::String problem;
        auto* plugin = pluginFor (msg, problem);

        if (plugin == nullptr)
            return fail (problem);

        const auto state = plugins->stateOf (*plugin);
        const auto effect = msg.getProperty ("effect", juce::String()).toString();

        if (msg.hasProperty ("track"))
        {
            auto& slot = slots[msg["track"].toString()];

            if (effect.isNotEmpty())
            {
                if (auto* e = slot.chain.entry (effect))
                    e->stateHash = hashOf (state);
            }
            else
            {
                slot.given.stateHash = hashOf (state);
                slot.given.patch = {};
                slot.given.program = -1;
            }
        }
        else if (auto* e = songEffects.entry (effect))
        {
            e->stateHash = hashOf (state);
        }

        return Reply().set ("ok", true).set ("state", state).set ("name", plugin->getName()).toVar();
    }

    Slot& slotFor (const juce::String& id, bool audition)
    {
        auto found = slots.find (id);

        if (found != slots.end())
            return found->second;

        auto& slot = slots[id];
        slot.track = edit->insertNewAudioTrack (te::TrackInsertPoint (nullptr, te::getAllTracks (*edit).getLast()), nullptr);
        slot.track->setName (id);
        slot.audition = audition;
        return slot;
    }

    //==============================================================================
    // Recorded loops.
    //
    // A loop that follows the song's tempo (or is moved to its key) is
    // stretched once, for the song's tempo, with Signalsmith Stretch's
    // "exact" mode: the whole loop at once, so every beat lands where it
    // should to the sample (Tracktion's own real-time stretching, at this
    // version, put the beats of a stretched loop 10 to 100 ms out and
    // could lose the first one). The loop is stretched with a piece of its
    // end before it and a piece of its start after it, as if it went round,
    // and only the middle is kept, so it joins up with itself without a
    // click. The result is kept in a file in the cache folder until the
    // song no longer uses it, and played as it is.

    struct Stretch
    {
        juce::File source, result;
        double bpm = 0, beats = 0, songBpm = 0, semitones = 0;
        double start = 0;       // seconds into the file where one time round begins (library.py, the timing check)
        // clips.py and audioedit.py, the clip's own changes of its sound:
        // played backwards, upside down (phase), both sides as one, and
        // for a sound played once, stretched to so many times its length.
        bool reverse = false, invert = false, mono = false;
        double ratio = 1.0;
        juce::String error;
    };

    std::map<juce::String, juce::File> stretched;   // key -> file made
    std::set<juce::String> stretchedInUse, songStretches, auditionStretches;
    juce::File stretchFolder;

    /* The tempo a recorded loop is stretched to: its own piece's tempo
       ("song_bpm", when the song's tempo changes: tempo.py cuts the clip
       where it does), else the song's one tempo. */
    static double bpmFor (const juce::var& a, double songBpm)
    {
        const double own = static_cast<double> (a.getProperty ("song_bpm", 0.0));
        return own >= 5.0 && own <= 1000.0 ? own : songBpm;
    }

    static juce::String stretchKey (const juce::var& a, double songBpm)
    {
        songBpm = bpmFor (a, songBpm);
        return a["file"].toString() + "|" + juce::String (static_cast<double> (a["bpm"]), 4) + "|"
             + juce::String (static_cast<double> (a["beats"]), 3) + "|" + juce::String (songBpm, 4) + "|"
             + juce::String (static_cast<double> (a.getProperty ("semitones", 0.0)), 2)
             + (startOf (a) != 0.0 ? "|" + juce::String (startOf (a), 5) : juce::String())
             + (static_cast<bool> (a.getProperty ("reverse", false)) ? "|reverse" : "")
             + (static_cast<bool> (a.getProperty ("invert", false)) ? "|invert" : "")
             + (static_cast<bool> (a.getProperty ("mono", false)) ? "|mono" : "")
             + (ratioOf (a) != 1.0 ? "|x" + juce::String (ratioOf (a), 6) : juce::String());
    }

    /* audioedit.py: a sound played once, stretched to so many times its
       length ("ratio"; 1 for as it is). A loop that follows the tempo is
       stretched by the tempo instead. */
    static double ratioOf (const juce::var& a)
    {
        if (isLoopStretch (a))
            return 1.0;

        const double r = static_cast<double> (a.getProperty ("ratio", 1.0));
        return r >= 0.25 && r <= 4.0 && std::abs (r - 1.0) > 1.0e-6 ? r : 1.0;
    }

    static bool isLoopStretch (const juce::var& a)
    {
        const double bpm = static_cast<double> (a.getProperty ("bpm", 0.0));
        return static_cast<bool> (a.getProperty ("stretch", true)) && bpm >= 20.0 && bpm <= 400.0
               && static_cast<double> (a.getProperty ("beats", 0.0)) > 0;
    }

    /* Changes of the sound itself, made into a file of its own like a
       stretch (see runStretch). */
    static bool soundChanged (const juce::var& a)
    {
        return static_cast<bool> (a.getProperty ("reverse", false)) || static_cast<bool> (a.getProperty ("invert", false))
            || static_cast<bool> (a.getProperty ("mono", false)) || ratioOf (a) != 1.0;
    }

    /* Where one time round of a loop that follows the tempo begins in its
       file, in seconds: the timing check (library.py, apply_timing) found
       its first beat there. Less than 0: that far before the end of one
       time round (a loop that came in early). */
    static double startOf (const juce::var& a)
    {
        if (! static_cast<bool> (a.getProperty ("stretch", true)))
            return 0.0;

        return juce::jlimit (-1.0, 1.0, static_cast<double> (a.getProperty ("start", 0.0)));
    }

    static bool needsStretch (const juce::var& a, double songBpm)
    {
        songBpm = bpmFor (a, songBpm);
        const bool stretch = static_cast<bool> (a.getProperty ("stretch", true));
        const double bpm = static_cast<double> (a.getProperty ("bpm", 0.0));
        const double semitones = static_cast<double> (a.getProperty ("semitones", 0.0));

        if (! stretch || bpm < 20.0 || bpm > 400.0 || static_cast<double> (a.getProperty ("beats", 0.0)) <= 0)
            return semitones != 0.0 || soundChanged (a);

        return std::abs (bpm - songBpm) > 1.0e-6 || semitones != 0.0 || startOf (a) != 0.0 || soundChanged (a);
    }

    juce::File folderForStretches()
    {
        if (stretchFolder == juce::File())
        {
            auto cache = juce::SystemStats::getEnvironmentVariable ("XDG_CACHE_HOME", {});
            auto base = cache.isNotEmpty() ? juce::File (cache)
                                           : juce::File::getSpecialLocation (juce::File::userHomeDirectory).getChildFile (".cache");
            auto all = base.getChildFile ("sona-studio").getChildFile ("stretched");

            // Folders left by engines that are no longer running go.
            for (auto& f : all.findChildFiles (juce::File::findDirectories, false))
            {
                const int pid = f.getFileName().getIntValue();

                if (pid > 0 && pid != (int) getpid() && ::kill (pid, 0) != 0 && errno == ESRCH)
                    f.deleteRecursively();
            }

            stretchFolder = all.getChildFile (juce::String ((int) getpid()));
            stretchFolder.createDirectory();
        }

        return stretchFolder;
    }

    /* Stretches one loop (see above). Runs on a thread of its own. */
    static void runStretch (te::Engine& eng, Stretch& job)
    {
        std::unique_ptr<juce::AudioFormatReader> reader (
            eng.getAudioFileFormatManager().readFormatManager.createReaderFor (job.source));

        if (reader == nullptr || reader->sampleRate <= 0 || reader->lengthInSamples <= 0)
        {
            job.error = "could not be read";
            return;
        }

        const double rate = reader->sampleRate;
        const int channels = juce::jlimit (1, 2, (int) reader->numChannels);
        const bool stretch = job.bpm >= 20.0 && job.beats > 0;
        // One time round the loop, at its own tempo; the whole file for a
        // sound that is only moved in pitch.
        const int cycleIn = stretch ? (int) std::llround (job.beats * 60.0 / job.bpm * rate)
                                    : (int) reader->lengthInSamples;
        const double factor = stretch ? job.bpm / job.songBpm : job.ratio;     // output length / input length
        const int cycleOut = (int) std::llround (cycleIn * factor);

        if (cycleIn < 64 || cycleOut < 64 || cycleIn > (int) (rate * 600) || cycleOut > (int) (rate * 1200))
        {
            job.error = "is too short or too long";
            return;
        }

        juce::AudioBuffer<float> cycle (channels, cycleIn);
        cycle.clear();
        const int startIn = stretch ? (int) std::llround (job.start * rate) : 0;

        if (startIn == 0)
        {
            reader->read (&cycle, 0, (int) std::min<juce::int64> (cycleIn, reader->lengthInSamples), 0, true, channels > 1);
        }
        else
        {
            // The timing check: one time round begins at the loop's first
            // beat. What is before it (or, for a loop that came in early,
            // the end of the time round) goes round to the other end.
            const int fileLen = (int) std::min<juce::int64> (reader->lengthInSamples, (juce::int64) rate * 600);
            juce::AudioBuffer<float> whole (channels, fileLen);
            whole.clear();
            reader->read (&whole, 0, fileLen, 0, true, channels > 1);

            for (int i = 0; i < cycleIn; ++i)
            {
                int pos = startIn + i;

                if (pos >= fileLen)
                    pos -= cycleIn;
                else if (pos < 0)
                    pos += cycleIn;

                if (pos < 0 || pos >= fileLen)
                    continue;

                for (int ch = 0; ch < channels; ++ch)
                    cycle.setSample (ch, i, whole.getSample (ch, pos));
            }
        }

        changeSound (job, cycle);

        // A loop goes round: a piece of its end before it and of its start
        // after it. A sound played once gets silence there instead.
        const int pad = std::min (cycleIn, (int) (rate * 0.5));
        const int totalIn = cycleIn + 2 * pad;
        juce::AudioBuffer<float> in (channels, totalIn);
        in.clear();

        for (int ch = 0; ch < channels; ++ch)
        {
            if (stretch)
                in.copyFrom (ch, 0, cycle, ch, cycleIn - pad, pad);

            in.copyFrom (ch, pad, cycle, ch, 0, cycleIn);

            if (stretch)
                in.copyFrom (ch, pad + cycleIn, cycle, ch, 0, pad);
        }

        juce::AudioBuffer<float> result (channels, cycleOut);

        if (std::abs (factor - 1.0) < 1.0e-9 && job.semitones == 0.0)
        {
            // Only moved to its first beat: nothing to stretch.
            for (int ch = 0; ch < channels; ++ch)
                result.copyFrom (ch, 0, cycle, ch, 0, std::min (cycleIn, cycleOut));

            return writeStretch (job, result, rate, channels);
        }

        const int totalOut = (int) std::llround (totalIn * factor);
        juce::AudioBuffer<float> out (channels, totalOut);
        out.clear();

        signalsmith::stretch::SignalsmithStretch<float> stretcher (42);
        stretcher.presetDefault (channels, (float) rate);
        stretcher.setTransposeSemitones ((float) job.semitones);

        if (! stretcher.exact (in.getArrayOfReadPointers(), totalIn, out.getArrayOfWritePointers(), totalOut))
        {
            job.error = "is too short to stretch";
            return;
        }

        const int startOut = (int) std::llround (pad * factor);

        for (int ch = 0; ch < channels; ++ch)
            result.copyFrom (ch, 0, out, ch, startOut, std::min (cycleOut, totalOut - startOut));

        writeStretch (job, result, rate, channels);
    }

    /* The clip's own changes of its sound (audioedit.py), on one time round
       a loop (or the whole of a sound played once), before it is
       stretched: backwards, upside down, both sides as one. */
    static void changeSound (const Stretch& job, juce::AudioBuffer<float>& buf)
    {
        const int n = buf.getNumSamples();

        if (job.reverse)
            for (int ch = 0; ch < buf.getNumChannels(); ++ch)
                buf.reverse (ch, 0, n);

        if (job.invert)
            buf.applyGain (-1.0f);

        if (job.mono && buf.getNumChannels() == 2)
        {
            auto* l = buf.getWritePointer (0);
            auto* r = buf.getWritePointer (1);

            for (int i = 0; i < n; ++i)
                l[i] = r[i] = 0.5f * (l[i] + r[i]);
        }
    }

    /* Keeps a stretched loop in its file. */
    static void writeStretch (Stretch& job, const juce::AudioBuffer<float>& result, double rate, int channels)
    {
        job.result.deleteFile();
        auto stream = std::unique_ptr<juce::OutputStream> (job.result.createOutputStream());

        if (stream == nullptr)
        {
            job.error = "could not be kept: the cache folder can't be written";
            return;
        }

        auto writer = juce::WavAudioFormat().createWriterFor (stream, juce::AudioFormatWriterOptions()
                                                                          .withSampleRate (rate)
                                                                          .withNumChannels (channels)
                                                                          .withBitsPerSample (32)
                                                                          .withSampleFormat (juce::AudioFormatWriterOptions::SampleFormat::floatingPoint));

        if (writer == nullptr || ! writer->writeFromAudioSampleBuffer (result, 0, result.getNumSamples()))
            job.error = "could not be kept";
    }

    /* Makes every stretched loop the clips need that is not made yet, a
       few at a time on threads. clips: the "audio" objects. */
    void prepareStretches (const juce::Array<juce::var>& audios, double songBpm)
    {
        std::vector<Stretch> jobs;
        std::vector<juce::String> keys;
        std::set<juce::String> wanted;

        for (auto& a : audios)
        {
            if (! needsStretch (a, songBpm))
                continue;

            const auto key = stretchKey (a, songBpm);

            if (stretched.count (key) != 0 || wanted.count (key) != 0)
                continue;

            const juce::File file (a["file"].toString());

            if (! file.existsAsFile())
                continue;

            wanted.insert (key);
            Stretch job;
            job.source = file;
            job.bpm = static_cast<bool> (a.getProperty ("stretch", true)) ? static_cast<double> (a["bpm"]) : 0.0;
            job.beats = static_cast<double> (a.getProperty ("beats", 0.0));
            job.songBpm = bpmFor (a, songBpm);
            job.semitones = juce::jlimit (-36.0, 36.0, static_cast<double> (a.getProperty ("semitones", 0.0)));
            job.start = startOf (a);
            job.reverse = static_cast<bool> (a.getProperty ("reverse", false));
            job.invert = static_cast<bool> (a.getProperty ("invert", false));
            job.mono = static_cast<bool> (a.getProperty ("mono", false));
            job.ratio = ratioOf (a);
            job.result = folderForStretches().getChildFile (juce::String::toHexString (key.hashCode64()) + ".wav");
            jobs.push_back (job);
            keys.push_back (key);
        }

        if (jobs.empty())
            return;

        const auto began = juce::Time::getMillisecondCounterHiRes();
        std::atomic<size_t> next { 0 };
        std::vector<std::thread> threads;
        const auto n = std::min<size_t> (jobs.size(), std::max (1u, std::thread::hardware_concurrency()) );

        for (size_t t = 0; t < std::min<size_t> (n, 8); ++t)
            threads.emplace_back ([&]
            {
                for (size_t i = next++; i < jobs.size(); i = next++)
                    runStretch (engine, jobs[i]);
            });

        for (auto& t : threads)
            t.join();

        for (size_t i = 0; i < jobs.size(); ++i)
            if (jobs[i].error.isEmpty())
                stretched[keys[i]] = jobs[i].result;
            else if (debug)
                std::cerr << jobs[i].source.getFullPathName() << " " << jobs[i].error << std::endl;

        if (debug)
            std::cerr << "stretched " << jobs.size() << " loops in "
                      << (juce::Time::getMillisecondCounterHiRes() - began) / 1000.0 << " s" << std::endl;
    }

    /* What the song, a loop heard on its own and a preview with the song
       play; the rest is deleted. */
    void recountStretches()
    {
        stretchedInUse = songStretches;
        stretchedInUse.insert (auditionStretches.begin(), auditionStretches.end());

        for (auto& [gen, keys] : previewStretches)
            stretchedInUse.insert (keys.begin(), keys.end());

        dropUnusedStretches();
    }

    /* Forgets (and deletes) stretched loops nothing uses any more. */
    void dropUnusedStretches()
    {
        for (auto it = stretched.begin(); it != stretched.end();)
        {
            if (stretchedInUse.count (it->first) == 0)
            {
                it->second.deleteFile();
                it = stretched.erase (it);
            }
            else
            {
                ++it;
            }
        }
    }

    static void collectAudio (const juce::var& clips, juce::Array<juce::var>& into)
    {
        if (auto* list = clips.getArray())
            for (auto& c : *list)
                if (c["audio"].isObject())
                    into.add (c["audio"]);
    }

    /* A recorded loop: an audio clip from "start" for "length" beats.
       "audio" is {"file" (full path), "bpm" (the loop's own tempo),
       "beats" (how many beats one time round the loop lasts at that
       tempo), "semitones" (up or down to the song's key), "gain_db",
       "stretch"}. With stretch on, the loop follows the song's tempo and
       goes round to fill the clip; with it off, the sound plays once, as
       it is. Returns the clip, or nothing, with a problem in plain
       words, if it could not be made. "stretchUsed" gets the stretched
       file's key when it plays one. */
    te::Clip::Ptr addAudioClip (te::AudioTrack& track, const juce::var& c, double start, double length,
                                juce::StringArray& problems, juce::String& stretchUsed)
    {
        const auto& a = c["audio"];
        const auto name = c.getProperty ("name", "Loop").toString();
        const juce::File file (a["file"].toString());

        if (! juce::File::isAbsolutePath (a["file"].toString()) || ! file.existsAsFile())
        {
            problems.add ("The loop " + name + " is missing, so it is silent.");
            return {};
        }

        const double songBpm = bpmFor (a, edit->tempoSequence.getTempo (0)->getBpm());
        const bool stretch = static_cast<bool> (a.getProperty ("stretch", true))
                             && static_cast<double> (a.getProperty ("bpm", 0.0)) >= 20.0
                             && static_cast<double> (a.getProperty ("beats", 0.0)) > 0;
        juce::File play = file;

        if (needsStretch (a, songBpm))
        {
            const auto key = stretchKey (a, songBpm);

            if (stretched.count (key) == 0)
            {
                juce::Array<juce::var> one;
                one.add (a);
                prepareStretches (one, songBpm);
            }

            if (stretched.count (key) == 0)
            {
                problems.add ("The loop " + name + " could not be made to fit the song.");
                return {};
            }

            play = stretched[key];
            stretchUsed = key;
        }

        const auto clipStart = beatToTime (start);
        const auto clipEnd = beatToTime (start + length);
        auto clip = te::insertWaveClip (track, name, play, te::ClipPosition { { clipStart, clipEnd } },
                                        te::DeleteExistingClips::no);

        if (clip == nullptr)
        {
            problems.add ("The loop " + name + " could not be read.");
            return {};
        }

        auto info = clip->getWaveInfo();

        if (info.sampleRate <= 0 || info.lengthInSamples <= 0)
        {
            clip->removeFromParent();
            problems.add ("The loop " + name + " could not be read.");
            return {};
        }

        clip->setUsesProxy (false);
        clip->setAutoTempo (false);
        clip->setGainDB (static_cast<float> (juce::jlimit (-40.0, 24.0, static_cast<double> (a.getProperty ("gain_db", 0.0)))));
        const auto fileLength = te::TimeDuration::fromSeconds (double (info.lengthInSamples) / info.sampleRate);

        if (stretch)
        {
            // One time round the loop, at the song's tempo, over and over.
            const auto cycle = play == file
                             ? te::TimeDuration::fromSeconds (static_cast<double> (a["beats"]) * 60.0 / songBpm)
                             : fileLength;
            clip->setLoopRange ({ te::TimePosition(), te::TimePosition() + cycle });

            // bars.py: a piece of a loop that was cut in two begins
            // "offset" seconds into one time round the loop.
            const double into = static_cast<double> (a.getProperty ("offset", 0.0));

            if (into > 0 && cycle.inSeconds() > 0)
                clip->setOffset (te::TimeDuration::fromSeconds (std::fmod (into, cycle.inSeconds())));
        }
        else
        {
            // Played once, as it is: the clip ends where the sound ends.
            clip->setPosition (te::ClipPosition { { clipStart, std::min (clipEnd, clipStart + fileLength) } });

            // audioin.h: a recording begins a moment before its place.
            // When that would be before the start of the song, it is
            // played from "offset" seconds into its file instead. And
            // bars.py: a piece of a sound that was cut in two is played
            // from "offset" seconds into its file.
            const double offset = static_cast<double> (a.getProperty ("offset", 0.0));

            if (offset > 0)
            {
                const auto into = te::TimeDuration::fromSeconds (std::min (offset, fileLength.inSeconds()));
                clip->setPosition (te::ClipPosition { { clipStart, std::min (clipEnd, clipStart + (fileLength - into)) }, into });
            }
        }

        // bars.py: where a sound was cut, it comes in or goes out over a
        // few thousandths of a second, so that the cut does not click.
        // clips.py: a fade the person chose is a number, in seconds (a
        // cut's own fade, "true", is the few thousandths above).
        if (const auto in = fadeSeconds (a.getProperty ("fade_in", false)); in > 0)
            clip->setFadeIn (te::TimeDuration::fromSeconds (in));

        if (const auto out = fadeSeconds (a.getProperty ("fade_out", false)); out > 0)
            clip->setFadeOut (te::TimeDuration::fromSeconds (out));

        // audioedit.py: the shape of a fade or a crossfade.
        clip->setFadeInType (fadeShape (a.getProperty ("fade_in_shape", "")));
        clip->setFadeOutType (fadeShape (a.getProperty ("fade_out_shape", "")));
        return clip;
    }

    static te::AudioFadeCurve::Type fadeShape (const juce::var& v)
    {
        const auto name = v.toString();
        return name == "convex"  ? te::AudioFadeCurve::convex
             : name == "concave" ? te::AudioFadeCurve::concave
             : name == "s"       ? te::AudioFadeCurve::sCurve
                                 : te::AudioFadeCurve::linear;
    }

    /* A clip's fade: true is a cut's quick one (4 ms), a number is
       seconds (clips.py), up to a minute. */
    static double fadeSeconds (const juce::var& v)
    {
        if (v.isBool())
            return static_cast<bool> (v) ? 0.004 : 0.0;

        if (v.isDouble() || v.isInt() || v.isInt64())
            return juce::jlimit (0.0, 60.0, static_cast<double> (v));

        return 0.0;
    }

    /* The notes of a track, as one MIDI clip for each item of the song.
       Each clip is {"start": beat, "length": beats, "notes": [{"pitch",
       "beat" (from the clip's start), "length", "velocity"}]}, or, for a
       recorded loop, {"start", "length", "name", "audio": {...}} (see
       addAudioClip).

       Only what changed is touched: a clip that is the same as last time
       (and at the same tempo) stays as it is, so the song can be sent
       again while it plays, after a volume changed or a loop was pasted
       somewhere else, without the notes that are sounding being struck
       again. Clips that are no longer wanted go first, then new ones are
       made. */
    int setClips (Slot& slot, const juce::var& clips, juce::StringArray& problems, std::set<juce::String>& inUse)
    {
        auto& track = *slot.track;
        const auto tempo = tempoKey + "|";      // (with tempo changes, every clip is placed anew)
        juce::StringArray keys;
        juce::Array<juce::var> wanted;

        if (auto* list = clips.getArray())
        {
            for (auto& c : *list)
            {
                if (static_cast<double> (c["start"]) < 0 || static_cast<double> (c["length"]) <= 0)
                    continue;

                const auto key = tempo + juce::JSON::toString (c, true);

                if (keys.contains (key))
                    continue;

                keys.add (key);
                wanted.add (c);
            }
        }

        for (auto it = slot.placed.begin(); it != slot.placed.end();)
        {
            if (keys.contains (it->first))
            {
                ++it;
                continue;
            }

            if (it->second.clip != nullptr)
                it->second.clip->removeFromParent();

            it = slot.placed.erase (it);
        }

        int added = 0;

        for (int i = 0; i < wanted.size(); ++i)
        {
            const auto& c = wanted.getReference (i);
            const auto& key = keys[i];
            auto had = slot.placed.find (key);

            if (had != slot.placed.end())
            {
                if (had->second.stretch.isNotEmpty())
                    inUse.insert (had->second.stretch);

                added += had->second.count;
                continue;
            }

            const double start = static_cast<double> (c["start"]);
            const double length = static_cast<double> (c["length"]);
            Placed placed;

            if (c["audio"].isObject())
            {
                placed.clip = addAudioClip (track, c, start, length, problems, placed.stretch);

                if (placed.clip == nullptr)
                    continue;       // tried again the next time the song is sent

                placed.count = 1;

                if (placed.stretch.isNotEmpty())
                    inUse.insert (placed.stretch);
            }
            else
            {
                auto clip = track.insertMIDIClip (c.getProperty ("name", "Loop").toString(),
                                                  { beatToTime (start), beatToTime (start + length) }, nullptr);

                if (clip == nullptr)
                    continue;

                auto& seq = clip->getSequence();

                if (auto* notes = c["notes"].getArray())
                {
                    for (auto& n : *notes)
                    {
                        const double beat = static_cast<double> (n["beat"]);
                        const double len = static_cast<double> (n.getProperty ("length", 0.5));

                        if (beat < 0 || beat >= length || len <= 0)
                            continue;

                        seq.addNote (juce::jlimit (0, 127, static_cast<int> (n["pitch"])),
                                     te::BeatPosition::fromBeats (beat),
                                     te::BeatDuration::fromBeats (std::min (len, length - beat)),
                                     juce::jlimit (1, 127, static_cast<int> (n.getProperty ("velocity", 100))),
                                     0, nullptr);
                        ++placed.count;
                    }
                }

                // Controllers, pitch bend and program changes of a part
                // (sonastudio/events.py): {"beat", "type" (a controller's
                // number, 0x1001 program, 0x1005 pitch wheel), "value"
                // (as Tracktion keeps it)}.
                if (auto* events = c["events"].getArray())
                {
                    for (auto& e : *events)
                    {
                        const double beat = static_cast<double> (e["beat"]);
                        const int type = static_cast<int> (e["type"]);

                        if (beat < 0 || beat >= length)
                            continue;

                        if (! ((type >= 0 && type < 128) || type == te::MidiControllerEvent::programChangeType
                               || type == te::MidiControllerEvent::pitchWheelType))
                            continue;

                        const int top = type == te::MidiControllerEvent::pitchWheelType ? 16383 : 127 << 7;
                        seq.addControllerEvent (te::BeatPosition::fromBeats (beat), type,
                                                juce::jlimit (0, top, static_cast<int> (e["value"])), nullptr);
                    }
                }

                placed.clip = clip;
            }

            added += placed.count;
            slot.placed[key] = placed;
        }

        return added;
    }

    /* Removing a clip changes the track's list of clips, so the list is
       copied first (and each clip kept alive until it is out). */
    static void clearClips (te::ClipTrack& track)
    {
        juce::Array<te::Clip::Ptr> clips;

        for (auto* c : track.getClips())
            clips.add (c);

        for (auto& c : clips)
            c->removeFromParent();
    }

    static void clearSlot (Slot& slot)
    {
        clearClips (*slot.track);
        slot.placed.clear();
    }

    void setGain (Slot& slot, double db)
    {
        if (auto* vp = slot.track->getVolumePlugin())
            vp->setVolumeDb (static_cast<float> (juce::jlimit (-60.0, 18.0, db)));
    }

    /* Who is heard: while a loop is being heard on its own, only its
       audition track; otherwise the song's tracks that are not muted
       (the window works out mute and solo, and sends "audible"), and the
       tracks a loop is previewed on with the song ("preview"). */
    /* Before playing starts, from where the transport now is (set the
       position first). Two things were not ready when playing began, and
       a loop heard on its own lost its first hit
       (checks/studio-preview-test.py):

       - Tracktion builds its playing anew a moment after clips, tracks
         or mutes change (Edit::restartPlayback, on a timer), not at once.
         Started before that, the old playing was heard for a block or
         two (the song's first beat, muted a moment before) and the new
         one came in where the playhead had got to by then. Built now.
       - Sound files are read through Tracktion's file cache, which while
         playing never waits: a part of a file not yet in the cache plays
         as silence. A file just placed is brought in a few thousandths
         of a second later, by a thread of the cache's own. So for each
         sound file that begins to play at once, this waits until its
         first sample is there, a tenth of a second at most. */
    void readyToPlay()
    {
        edit->dispatchPendingUpdatesSynchronously();
        auto& transport = edit->getTransport();
        transport.ensureContextAllocated();

        const auto now = transport.getPosition();
        std::vector<std::pair<te::AudioFile, te::SampleCount>> wanted;

        for (auto* track : te::getAudioTracks (*edit))
        {
            if (track->isMuted (true))
                continue;

            for (auto* c : track->getClips())
            {
                auto* clip = dynamic_cast<te::WaveAudioClip*> (c);

                if (clip == nullptr)
                    continue;

                const auto pos = clip->getPosition();

                if (now < pos.getStart() || now >= pos.getEnd())
                    continue;

                auto file = clip->getPlaybackFile();
                const double rate = file.getInfo().sampleRate;

                if (rate <= 0)
                    continue;

                double into = (now - pos.getStart()).inSeconds() + pos.getOffset().inSeconds();

                if (clip->isLooping() && clip->getLoopLength().inSeconds() > 0)
                    into = std::fmod (into, clip->getLoopLength().inSeconds()) + clip->getLoopRange().getStart().inSeconds();

                const auto sample = (te::SampleCount) (into * rate);

                // A new reader begins at the start of its file; further in,
                // the cache only reads ahead once playing is under way.
                if (sample < 32768)
                    wanted.push_back ({ file, sample });
            }
        }

        auto& cache = engine.getAudioFileManager().cache;
        const auto until = juce::Time::getMillisecondCounter() + 100;

        for (auto& [file, sample] : wanted)
            while (! cache.hasMappedReader (file, sample) && juce::Time::getMillisecondCounter() < until)
                juce::Thread::sleep (1);
    }

    void applyMutes()
    {
        for (auto& [id, slot] : slots)
        {
            const bool on = auditioning.isNotEmpty() ? id == auditioning
                          : slot.audition            ? previewSlots.count (id) != 0
                                                     : slot.audible;
            slot.track->setMute (! on);
        }
    }

    //==============================================================================
    /* The song's tempo: "bpm", its first, and "tempos", [[beat, bpm]], the
       steps it goes in when it changes (tempo.py: a change at once is one
       step, a gradual one a step every quarter of a beat). Without
       "tempos", one tempo for the whole song. Each step is a tempo of the
       Edit's tempo sequence with the curve 1 (a step, not a slope of
       Tracktion's own), so the engine counts time exactly as the window
       does. The values are written straight into the tempo settings:
       Tracktion's setBpm would stop at 300 and move the clips, which are
       placed anew after this anyway. Nothing is touched when nothing
       changed. */
    juce::String tempoKey { "110" };
    std::vector<std::pair<double, double>> tempoSteps { { 0.0, 110.0 } };     // [beat, bpm], as set last

    void setTempos (const juce::var& msg)
    {
        std::vector<std::pair<double, double>> steps;
        const double first = juce::jlimit (20.0, 400.0, static_cast<double> (msg.getProperty ("bpm", 110.0)));
        steps.push_back ({ 0.0, first });

        if (auto* list = msg["tempos"].getArray())
        {
            for (auto& step : *list)
            {
                if (! step.isArray() || step.size() < 2)
                    continue;

                const double beat = static_cast<double> (step[0]);
                const double bpm = juce::jlimit (20.0, 400.0, static_cast<double> (step[1]));

                if (beat <= 1.0e-9)
                    steps[0].second = bpm;
                else if (beat > steps.back().first + 1.0e-9 && steps.size() < 20000)
                    steps.push_back ({ beat, bpm });
            }
        }

        juce::String key;

        for (auto& [beat, bpm] : steps)
            key << juce::String (beat, 6) << ":" << juce::String (bpm, 6) << ";";

        if (key == tempoKey && edit->tempoSequence.getNumTempos() == (int) steps.size())
            return;

        tempoKey = key;
        tempoSteps = steps;
        auto& ts = edit->tempoSequence;

        for (int i = ts.getNumTempos(); --i > 0;)
            ts.removeTempo (i, false);

        auto setOne = [] (te::TempoSetting& t, double bpm)
        {
            t.state.setProperty (te::IDs::bpm, bpm, nullptr);
            t.state.setProperty (te::IDs::curve, 1.0f, nullptr);
        };

        setOne (*ts.getTempo (0), steps[0].second);

        for (size_t i = 1; i < steps.size(); ++i)
            if (auto t = ts.insertTempo (te::BeatPosition::fromBeats (steps[i].first), steps[i].second, 1.0f))
                setOne (*t, steps[i].second);

        (void) ts.toTime (te::BeatPosition());       // (the sequence is made again now, not later)
    }

    //==============================================================================
    /* The whole song: {"bpm": 120, "tempos": [[beat, bpm]], "master_db": -6, "effects": [...],
       "tracks": [{"id", "sound", "gain_db", "audible", "effects", "clips",
       "transpose"}]}. "transpose" is how many semitones the notes played
       live on the track are moved (its octave; the clips' notes come moved
       already).
       "master_db" is the level of everything together (-6 if never given:
       room for a whole band). "effects" are the effects of the whole song
       or of a track (Plugins::setEffects); left out for the song, they stay
       as they are.
       Tracks are matched by id: an instrument is only
       made again when the track's sound changed, so this can be sent after
       every change, even while the song plays. */
    juce::var song (const juce::var& msg)
    {
        if (msg.hasProperty ("bpm") || msg.hasProperty ("tempos"))
        {
            const auto before = tempoKey;
            setTempos (msg);

            // A loop previewed with the song was placed for the old tempo.
            if (tempoKey != before && ! previewClips.empty())
                forgetPreview();
        }

        pan::songBpm = edit->tempoSequence.getTempo (0)->getBpm();     // pan.h: Auto pan keeps time with it

        if (msg.hasProperty ("meter"))
            meter->set (msg["meter"]);      // meter.h: where the click plays

        if (msg.hasProperty ("pan_law"))
            pan::law = juce::jlimit (0, 3, static_cast<int> (msg["pan_law"]));      // mixer.py

        if (msg.hasProperty ("master_db"))
            edit->getMasterVolumePlugin()->setVolumeDb (static_cast<float> (
                juce::jlimit (-60.0, 6.0, static_cast<double> (msg["master_db"]))));

        std::set<juce::String> wanted;
        juce::StringArray problems;
        int notes = 0;
        std::set<juce::String> inUse;

        // Every recorded loop that must be stretched, all at once, first.
        if (auto* tracks = msg["tracks"].getArray())
        {
            juce::Array<juce::var> audios;

            for (auto& t : *tracks)
                collectAudio (t["clips"], audios);

            prepareStretches (audios, edit->tempoSequence.getTempo (0)->getBpm());
        }

        if (auto* tracks = msg["tracks"].getArray())
        {
            for (auto& t : *tracks)
            {
                const auto id = t["id"].toString();

                if (id.isEmpty() || id.startsWith ("audition:"))
                    continue;

                wanted.insert (id);
                auto& slot = slotFor (id, false);
                // mix.h: a bus has no instrument; its return comes first.
                const bool isBus = t["sound"]["kind"].toString() == "bus";
                juce::var sound = t["sound"];

                if (isBus)
                {
                    juce::DynamicObject::Ptr none (new juce::DynamicObject());
                    none->setProperty ("kind", "audio");
                    sound = juce::var (none.get());
                }

                // Made anew only if it is another instrument; given a
                // patch, program or state only if that changed (plugins.h).
                auto error = makeInstrument (slot, sound);

                if (error.isNotEmpty())
                    problems.add (error);

                mix::setReturn (*edit, *slot.track, slot.ret, isBus ? static_cast<int> (t.getProperty ("bus", 0)) : -1);
                // mixer.h: input trim and phase, right after the instrument, bus return or input monitor.
                auto* first = slot.instrument != nullptr ? slot.instrument.get()
                            : (slot.ret != nullptr ? slot.ret.get() : slot.inputMonitor.get());
                mixer::setInput (*edit, slot.track->pluginList, slot.input, first,
                                 static_cast<float> (static_cast<double> (t.getProperty ("trim_db", 0.0))),
                                 static_cast<int> (t.getProperty ("invert", 0)));
                plugins->setEffects (slot.track->pluginList, slot.input != nullptr ? slot.input.get() : first,
                                     slot.chain, t["effects"], problems);
                setGain (slot, static_cast<double> (t.getProperty ("gain_db", 0.0)));
                // pan.h: left or right of the centre, -1 to 1 (left out: the
                // centre); there to be moved when its place is automated.
                pan::setTrackPan (*edit, *slot.track, slot.panner, static_cast<double> (t.getProperty ("pan", 0.0)),
                                  hasLane (t["automation"], "pan") || pan::law == 1 || pan::law == 2);
                mix::setGate (*edit, *slot.track, slot.gate, hasLane (t["automation"], "mute"));
                mixer::setWidth (*edit, *slot.track, slot.width,
                                 static_cast<float> (static_cast<double> (t.getProperty ("width", 100.0)) / 100.0),
                                 slot.panner.get(), slot.gate.get());
                mix::setSends (*edit, *slot.track, slot.sends, t["sends"], slot.panner.get(), slot.gate.get());
                if (auto* m = mixer::ensureMeter (*edit, slot.track->pluginList, slot.meter))
                    m->toBeats = [this] (double seconds) { return timeToBeat (te::TimePosition::fromSeconds (seconds)); };
                slot.audible = static_cast<bool> (t.getProperty ("audible", true));
                midiOut->setTrackMidiOut (*slot.track, slot.midiOut, t["midi_out"], slot.audible);
                slot.transpose = juce::jlimit (-48, 48, static_cast<int> (t.getProperty ("transpose", 0)));
                setMpe (slot, static_cast<bool> (t.getProperty ("mpe", false)));
                notes += setClips (slot, t["clips"], problems, inUse);
            }
        }

        songStretches = inUse;
        recountStretches();

        if (msg.hasProperty ("effects"))
            plugins->setEffects (edit->getMasterPluginList(), nullptr, songEffects, msg["effects"], problems);

        if (msg.hasProperty ("midi_clock") && msg["midi_clock"].isObject())
            midiOut->clockCommand (msg["midi_clock"]);

        for (auto it = slots.begin(); it != slots.end();)
        {
            if (! it->second.audition && wanted.count (it->first) == 0)
            {
                for (auto& [k, lane] : it->second.lanes)
                    mix::dropCurve (lane);

                monitorIns.erase (it->first);       // audioin.h: its input is no longer heard
                plugins->removeInstrument (it->second.instrument, it->second.given);
                plugins->clearEffects (it->second.chain);
                edit->deleteTrack (it->second.track.get());
                it = slots.erase (it);
            }
            else
            {
                ++it;
            }
        }

        // mix.h: now that every track is there, where each goes, what each
        // effect listens to, and what moves by itself.
        if (auto* tracks = msg["tracks"].getArray())
        {
            for (auto& t : *tracks)
            {
                auto found = slots.find (t["id"].toString());

                if (found == slots.end() || found->second.audition)
                    continue;

                auto& slot = found->second;
                const auto into = t.getProperty ("output", juce::String()).toString();

                if (into != slot.outputTo)
                {
                    auto dest = slots.find (into);
                    mix::setOutput (*slot.track, into.isNotEmpty() && dest != slots.end() ? dest->second.track.get() : nullptr);
                    slot.outputTo = into;
                }

                setSidechains (slot.chain, t["effects"], problems);
                setLanes (slot, t["automation"]);
            }
        }

        if (msg.hasProperty ("effects"))
            setSidechains (songEffects, msg["effects"], problems);

        // mixer.h: the whole song's meter, after its effects; Tracktion's
        // master volume comes after it, and is counted in.
        if (auto* m = mixer::ensureMeter (*edit, edit->getMasterPluginList(), songMeter))
        {
            m->masterVolume = edit->getMasterVolumePlugin().get();
            m->toBeats = [this] (double seconds) { return timeToBeat (te::TimePosition::fromSeconds (seconds)); };
        }

        if (msg.hasProperty ("automation") || ! songLanes.empty())
            setSongLanes (msg["automation"]);

        applyMutes();
        midi->songChanged();
        auto reply = Reply().set ("ok", true).set ("tracks", (int) wanted.size()).set ("notes", notes);

        if (! problems.isEmpty())
            reply.set ("problems", problems.joinIntoString (" "));

        return reply.toVar();
    }

    //==============================================================================
    // mix.h: sidechains and automation.

    static bool hasLane (const juce::var& lanes, const juce::String& name)
    {
        if (auto* list = lanes.getArray())
            for (auto& l : *list)
                if (l["param"].toString() == name && l["points"].size() > 0)
                    return true;

        return false;
    }

    /* Each effect that listens to another track ("sidechain": its id). */
    void setSidechains (EffectChain& chain, const juce::var& specs, juce::StringArray& problems)
    {
        auto* list = specs.getArray();

        for (auto& e : chain.effects)
        {
            if (e.plugin == nullptr)
                continue;

            juce::String from;

            if (list != nullptr)
                for (auto& s : *list)
                    if (s["uid"].toString() == e.uid)
                        from = s.getProperty ("sidechain", juce::String()).toString();

            auto src = from.isNotEmpty() ? slots.find (from) : slots.end();
            auto* source = src != slots.end() ? src->second.track.get() : nullptr;

            if (! mix::setSidechain (*e.plugin, source) && source != nullptr)
                problems.add (e.plugin->getName() + " can't listen to another track, so it listens to its own.");
        }
    }

    /* The setting a lane of automation is about, and its unit. */
    te::AutomatableParameter::Ptr laneParam (Slot* slot, const juce::var& name, mix::Unit& unit)
    {
        if (name.isObject())
        {
            unit = mix::Unit::normalised;
            const auto effect = name["effect"].toString();
            te::Plugin* plugin = nullptr;

            if (slot == nullptr)
                plugin = songEffects.find (effect);
            else
                plugin = effect.isEmpty() ? slot->instrument.get() : slot->chain.find (effect);

            if (plugin == nullptr)
                return {};

            Param p;
            int n = 0;

            if (! plugins->findParam (*plugin, name["id"].toString(), p, n))
                return {};

            if (p.inner != nullptr)
                return p.inner;

            // A VST3, VST2 or LV2 plugin's setting: Tracktion's own handle
            // on it is known by its place (or its id, for some).
            juce::StringArray ids { juce::String (p.outer->getParameterIndex()) };

            if (auto* withId = dynamic_cast<juce::AudioProcessorParameterWithID*> (p.outer))
                ids.add (withId->paramID);

            for (auto& id : ids)
                if (auto found = plugin->getAutomatableParameterByID (id))
                    return found;

            return {};
        }

        const auto what = name.toString();

        if (slot == nullptr)
        {
            unit = mix::Unit::decibels;
            return what == "volume" ? edit->getMasterVolumePlugin()->volParam : nullptr;
        }

        if (what == "volume")
        {
            unit = mix::Unit::decibels;
            auto* vp = slot->track->getVolumePlugin();
            return vp != nullptr ? vp->volParam : nullptr;
        }

        if (what == "pan")
        {
            unit = mix::Unit::place;
            auto* p = dynamic_cast<pan::TrackPan*> (slot->panner.get());
            return p != nullptr ? p->place : nullptr;
        }

        if (what == "mute")
        {
            unit = mix::Unit::heard;
            auto* g = dynamic_cast<mix::TrackGate*> (slot->gate.get());
            return g != nullptr ? g->heard : nullptr;
        }

        if (what.startsWith ("send:"))
        {
            unit = mix::Unit::decibels;
            const int bus = what.fromFirstOccurrenceOf (":", false, false).getIntValue();

            for (auto& s : slot->sends)
                if (s.bus == bus)
                    if (auto* p = dynamic_cast<te::AuxSendPlugin*> (s.plugin.get()))
                        return p->gain;
        }

        return {};
    }

    void applyLanes (std::map<juce::String, mix::Lane>& lanes, Slot* slot, const juce::var& specs)
    {
        std::set<juce::String> seen;

        if (auto* list = specs.getArray())
        {
            for (auto& l : *list)
            {
                const auto& name = l["param"];
                const auto key = name.isObject() ? "param:" + name["effect"].toString() + "/" + name["id"].toString()
                                                 : name.toString();
                mix::Unit unit = mix::Unit::normalised;
                auto param = laneParam (slot, name, unit);
                seen.insert (key);
                mix::setCurve (lanes[key], param, unit, l["points"],
                               juce::JSON::toString (l["points"], true) + "|" + tempoKey,
                               [this] (double beat) { return beatToTime (beat); });
            }
        }

        for (auto it = lanes.begin(); it != lanes.end();)
        {
            if (seen.count (it->first) == 0)
            {
                mix::dropCurve (it->second);
                it = lanes.erase (it);
            }
            else
            {
                ++it;
            }
        }
    }

    void setLanes (Slot& slot, const juce::var& specs)     { applyLanes (slot.lanes, &slot, specs); }
    void setSongLanes (const juce::var& specs)             { applyLanes (songLanes, nullptr, specs); }

    /* {"track" or "effect" as for "params", "param": its id, "values":
       [0 to 1, ...]}: what the plugin calls each value ("texts"), for the
       points of a setting's automation. */
    juce::var paramWords (const juce::var& msg)
    {
        juce::String problem;
        auto* plugin = pluginFor (msg, problem);

        if (plugin == nullptr)
            return fail (problem);

        Param p;
        int n = 0;

        if (! plugins->findParam (*plugin, msg["param"].toString(), p, n))
            return fail ("That setting is not there.");

        juce::Array<juce::var> texts;

        if (auto* values = msg["values"].getArray())
            for (auto& v : *values)
                texts.add (p.wordFor ((float) juce::jlimit (0.0, 1.0, static_cast<double> (v))));

        return Reply().set ("ok", true).set ("texts", texts).set ("name", p.name()).set ("value", p.value())
                      .set ("text", p.text()).toVar();
    }

    //==============================================================================
    /* Hears one loop on its own, over and over, at the song's tempo:
       {"sound", "length" (beats), "notes"}, or for a recorded loop
       {"sound": {"kind": "audio"}, "length", "name", "audio": {...}}.
       Stops the song first. */
    juce::var audition (const juce::var& msg)
    {
        auto& transport = edit->getTransport();
        transport.stop (false, false);
        giveUpRecording();
        forgetPreview();

        // One track for each instrument, kept so moving through loops and
        // sounds is quick; the patch or program is given to the one there.
        const auto id = "audition:" + Plugins::identityOf (msg["sound"]);
        auto& slot = slotFor (id, true);
        auto error = makeInstrument (slot, msg["sound"]);

        if (error.isNotEmpty())
            return fail (error);

        // Only one audition track holds notes at a time.
        for (auto& [otherId, other] : slots)
            if (other.audition && otherId != id)
                clearSlot (other);

        const double length = juce::jlimit (1.0, 256.0, static_cast<double> (msg.getProperty ("length", 4.0)));
        juce::DynamicObject::Ptr clip (new juce::DynamicObject());
        clip->setProperty ("start", 0.0);
        clip->setProperty ("length", length);
        clip->setProperty ("notes", msg["notes"]);

        if (msg["audio"].isObject())
        {
            clip->setProperty ("audio", msg["audio"]);
            clip->setProperty ("name", msg.getProperty ("name", "Loop"));
        }

        juce::Array<juce::var> clips;
        clips.add (juce::var (clip.get()));
        juce::StringArray problems;
        std::set<juce::String> inUse;
        const bool ok = setClips (slot, clips, problems, inUse) > 0 || ! msg["audio"].isObject();
        auditionStretches = inUse;
        recountStretches();

        if (! ok)
            return fail (problems.joinIntoString (" "));
        setGain (slot, static_cast<double> (msg.getProperty ("gain_db", 0.0)));

        auditioning = id;
        applyMutes();
        edit->clickTrackEnabled = false;     // the click is for the song
        transport.setLoopRange ({ beatToTime (0), beatToTime (length) });
        transport.looping = true;
        transport.setPosition (beatToTime (0));
        readyToPlay();
        transport.play (false);
        return state();
    }

    /* Stops the loop or sound being heard. With "forget": true (the Sounds
       window, when it closes) the instruments that were only loaded to be
       heard go too; Surge XT and the drum kit stay, so moving through the
       loops stays quick. */
    juce::var auditionStop (const juce::var& msg = {})
    {
        auto& transport = edit->getTransport();

        if (auditioning.isNotEmpty())
            transport.stop (false, false);

        forgetPreview();

        for (auto& [id, slot] : slots)
            if (slot.audition)
                clearSlot (slot);

        auditioning = {};

        if (static_cast<bool> (msg.getProperty ("forget", false)))
        {
            for (auto it = slots.begin(); it != slots.end();)
            {
                auto& slot = it->second;

                if (slot.audition && slot.soundKey != "plugin|Surge XT" && ! slot.soundKey.startsWith ("sampler|")
                     && slot.soundKey != "audio")
                {
                    plugins->removeInstrument (slot.instrument, slot.given);
                    edit->deleteTrack (slot.track.get());
                    it = slots.erase (it);
                }
                else
                {
                    ++it;
                }
            }
        }

        applyMutes();
        return state();
    }

    //==============================================================================
    /* A loop previewed WITH the song, in time (the Loops list while the
       song plays): {"sound", "length" (beats one time round), "notes", or
       for a recorded loop "audio" as it is pasted (it follows the song's
       tempo, its timing corrections and, if asked, its key), "name",
       "gain_db" (the preview's level), "step" ("bar": it begins on the
       next bar line; "beat": on the next counted beat), "until" (the beat
       it plays to when the song is not going round marked bars)}.

       It is placed in the song's own time, as clips on a track of its
       own, so it keeps time with the song through every tempo change,
       the same way a pasted loop does: from the next bar line or beat
       that is far enough ahead to be ready (previewLead), round and
       round, to the end of the song or, while the song goes round marked
       bars, all round them. The loop previewed before goes on until that
       moment and stops there (a recorded loop fades out over the last few
       thousandths of a second before it, so the change does not click and
       the two are never heard together). The song goes on as it is. The answer is the
       state, with "at": the beat the preview begins on.

       Fails, with "not_playing", when the song is not playing (the window
       then lets the loop be heard on its own, with "audition"). */
    static constexpr double previewLead = 0.25;     // seconds: placing clips makes Tracktion build its playing anew
    static constexpr double previewFade = 0.008;    // seconds: a recorded loop fades out (or in, begun inside it)

    struct PreviewClip
    {
        te::Clip::Ptr clip;
        bool audio = false;
        int gen = 0;
    };

    struct PreviewFill
    {
        bool pending = false;
        double from = 0, to = 0, anchor = 0;
        juce::var msg;
        juce::String slot;
        int gen = 0;
    };

    std::vector<PreviewClip> previewClips;
    std::map<int, std::set<juce::String>> previewStretches;     // the stretched loops of each preview
    std::set<juce::String> previewSlots;                        // the tracks previews are heard on
    PreviewFill previewFill;
    int previewGen = 0;
    double previewAt = -1;

    /* The next line of the grid at or after a beat: the first beat of a
       bar, or any counted beat (meter.h). */
    double nextGridLine (double beat, bool bar)
    {
        int level = 1;
        const auto* p = meter->now;
        double b = p->clickAtOrBefore (beat, level);

        if (b < beat - 1.0e-6)
            b = p->clickAfter (b, level);

        for (int n = 0; n < 4096 && level < (bar ? 2 : 1); ++n)
            b = p->clickAfter (b, level);

        return b;
    }

    /* The song's tempo between two beats, in its steps: [from, to, bpm]. */
    std::vector<std::array<double, 3>> tempoPieces (double from, double to)
    {
        std::vector<std::array<double, 3>> out;

        for (size_t i = 0; i < tempoSteps.size(); ++i)
        {
            const double a = std::max (from, i == 0 ? -1.0e9 : tempoSteps[i].first);
            const double b = std::min (to, i + 1 < tempoSteps.size() ? tempoSteps[i + 1].first : 1.0e9);

            if (b > a + 1.0e-9)
                out.push_back ({ a, b, tempoSteps[i].second });
        }

        return out;
    }

    static double positiveMod (double x, double m)
    {
        if (m <= 0)
            return 0;

        const double r = std::fmod (x, m);
        return r < 0 ? r + m : r;
    }

    /* Each piece of a recorded loop that follows the tempo, from "from" to
       "to": one for each of the song's tempos there, round and round from
       "anchor" (where it begins once round). Not placed, only described:
       {"start", "length", "name", "audio" (with "song_bpm", "offset")}. */
    juce::Array<juce::var> previewPieces (const juce::var& msg, double from, double to, double anchor, bool fadeIn)
    {
        juce::Array<juce::var> out;
        const auto& a = msg["audio"];
        const double cycle = static_cast<double> (a.getProperty ("beats", 0.0));
        bool first = true;

        for (auto& piece : tempoPieces (from, to))
        {
            juce::DynamicObject::Ptr au (a.getDynamicObject()->clone().release());
            au->setProperty ("song_bpm", piece[2]);
            au->removeProperty ("offset");
            au->removeProperty ("fade_in");
            au->removeProperty ("fade_out");
            const double into = positiveMod (piece[0] - anchor, cycle);

            if (into > 1.0e-9 && cycle - into > 1.0e-9)
                au->setProperty ("offset", into * 60.0 / piece[2]);

            // Begun inside the loop (not at its start, which is a beat):
            // it comes in over a few thousandths of a second.
            if (first && fadeIn && into > 1.0e-9 && cycle - into > 1.0e-9)
                au->setProperty ("fade_in", previewFade);

            juce::DynamicObject::Ptr c (new juce::DynamicObject());
            c->setProperty ("start", piece[0]);
            c->setProperty ("length", piece[1] - piece[0]);
            c->setProperty ("name", msg.getProperty ("name", "Loop"));
            c->setProperty ("audio", juce::var (au.get()));
            out.add (juce::var (c.get()));
            first = false;
        }

        return out;
    }

    static bool followsTempo (const juce::var& a)
    {
        return static_cast<bool> (a.getProperty ("stretch", true)) && static_cast<double> (a.getProperty ("bpm", 0.0)) >= 20.0
                && static_cast<double> (a.getProperty ("beats", 0.0)) > 0;
    }

    /* Places the loop of a "preview" from beat "from" to "to", round and
       round from "anchor". */
    void placePreview (Slot& slot, const juce::var& msg, double from, double to, double anchor, bool fadeIn, int gen,
                       juce::StringArray& problems)
    {
        if (to <= from + 1.0e-6)
            return;

        auto& track = *slot.track;
        const double length = juce::jlimit (0.25, 256.0, static_cast<double> (msg.getProperty ("length", 4.0)));

        if (msg["audio"].isObject())
        {
            const auto& a = msg["audio"];
            juce::Array<juce::var> pieces;

            if (followsTempo (a))
            {
                pieces = previewPieces (msg, from, to, anchor, fadeIn);
            }
            else
            {
                // A sound that keeps its own speed: played from its start
                // every "length" beats.
                const double k0 = std::floor ((from - anchor) / length);

                for (double k = k0; anchor + k * length < to - 1.0e-9 && pieces.size() < 4096; k += 1.0)
                {
                    const double s = anchor + k * length;
                    const double cs = std::max (s, from), ce = std::min (s + length, to);

                    if (ce <= cs + 1.0e-9)
                        continue;

                    juce::DynamicObject::Ptr au (a.getDynamicObject()->clone().release());
                    au->removeProperty ("fade_out");
                    au->removeProperty ("fade_in");
                    au->setProperty ("offset", static_cast<double> (a.getProperty ("offset", 0.0))
                                                 + (beatToTime (cs) - beatToTime (s)).inSeconds());

                    if (cs > s + 1.0e-9)
                        au->setProperty ("fade_in", previewFade);

                    juce::DynamicObject::Ptr c (new juce::DynamicObject());
                    c->setProperty ("start", cs);
                    c->setProperty ("length", ce - cs);
                    c->setProperty ("name", msg.getProperty ("name", "Loop"));
                    c->setProperty ("audio", juce::var (au.get()));
                    pieces.add (juce::var (c.get()));
                }
            }

            for (auto& c : pieces)
            {
                juce::String used;
                auto clip = addAudioClip (track, c, static_cast<double> (c["start"]), static_cast<double> (c["length"]),
                                          problems, used);

                if (clip == nullptr)
                    continue;

                previewClips.push_back ({ clip, true, gen });

                if (used.isNotEmpty())
                    previewStretches[gen].insert (used);
            }

            return;
        }

        // Notes: written out, time round after time round, in one clip.
        auto clip = track.insertMIDIClip (msg.getProperty ("name", "Loop").toString(),
                                          { beatToTime (from), beatToTime (to) }, nullptr);

        if (clip == nullptr)
            return;

        auto& seq = clip->getSequence();
        int count = 0;

        if (auto* notes = msg["notes"].getArray())
        {
            for (double k = std::floor ((from - anchor) / length); anchor + k * length < to && count < 20000; k += 1.0)
            {
                for (auto& n : *notes)
                {
                    const double beat = static_cast<double> (n["beat"]);
                    const double pos = anchor + k * length + beat;

                    if (beat < 0 || beat >= length || pos < from - 1.0e-9 || pos >= to)
                        continue;

                    const double len = std::min ({ static_cast<double> (n.getProperty ("length", 0.5)), length - beat, to - pos });

                    if (len <= 0)
                        continue;

                    seq.addNote (juce::jlimit (0, 127, static_cast<int> (n["pitch"])),
                                 te::BeatPosition::fromBeats (std::max (0.0, pos - from)),
                                 te::BeatDuration::fromBeats (len),
                                 juce::jlimit (1, 127, static_cast<int> (n.getProperty ("velocity", 100))), 0, nullptr);
                    ++count;
                }
            }
        }

        previewClips.push_back ({ clip, false, gen });
    }

    /* The previews placed before end at "cut" (a time): what is not heard
       before then goes, what is heard then stops there, a recorded loop
       fading out over the last previewFade before it, so that the next,
       which begins there on a beat, is never heard over it. Only what is
       heard from "now" on counts. */
    void endPreviewsAt (te::TimePosition now, te::TimePosition cut)
    {
        std::vector<PreviewClip> kept;

        for (auto& p : previewClips)
        {
            if (p.clip == nullptr)
                continue;

            const auto range = p.clip->getPosition().time;
            const auto end = cut;

            if (range.getStart() >= end || range.getEnd() <= now)
            {
                p.clip->removeFromParent();
                continue;
            }

            if (range.getEnd() > end)
            {
                p.clip->setEnd (end, true);

                if (auto* wave = dynamic_cast<te::AudioClipBase*> (p.clip.get()))
                    wave->setFadeOut (te::TimeDuration::fromSeconds (
                        std::min (previewFade, (end - range.getStart()).inSeconds() * 0.5)));
            }

            kept.push_back (p);
        }

        previewClips = std::move (kept);
        previewFill = {};

        // The stretched loops of previews that are over.
        std::set<int> live;

        for (auto& p : previewClips)
            live.insert (p.gen);

        for (auto it = previewStretches.begin(); it != previewStretches.end();)
            it = live.count (it->first) != 0 ? std::next (it) : previewStretches.erase (it);
    }

    /* Every preview goes at once (the song stopped, or plays anew). */
    void forgetPreview()
    {
        for (auto& p : previewClips)
            if (p.clip != nullptr)
                p.clip->removeFromParent();

        const bool had = ! previewClips.empty() || ! previewSlots.empty();
        previewClips.clear();
        previewStretches.clear();
        previewFill = {};
        previewAt = -1;

        if (had)
        {
            previewSlots.clear();
            applyMutes();
            recountStretches();
        }
    }

    juce::var preview (const juce::var& msg)
    {
        auto& transport = edit->getTransport();

        if (! transport.isPlaying() || auditioning.isNotEmpty() || (midi != nullptr && midi->isRecording())
             || ! recLanes.empty())
            return Reply().set ("ok", false).set ("not_playing", true).set ("error", "The song is not playing.").toVar();

        const bool isAudio = msg["audio"].isObject();
        const double length = juce::jlimit (0.25, 256.0, static_cast<double> (msg.getProperty ("length", 4.0)));
        const bool byBar = msg.getProperty ("step", "bar").toString() != "beat";

        // Recorded loops are heard on two tracks in turn, so that one can
        // fade out while the next fades in; notes on their instrument's.
        auto id = "audition:" + Plugins::identityOf (msg["sound"]);

        if (isAudio && (previewGen % 2) == 1)
            id += "|2";

        auto& slot = slotFor (id, true);
        auto error = makeInstrument (slot, msg["sound"]);

        if (error.isNotEmpty())
            return fail (error);

        const bool looping = transport.looping;
        const auto loopRange = transport.getLoopRange();
        const double loopA = looping ? timeToBeat (loopRange.getStart()) : 0.0;
        const double loopB = looping ? timeToBeat (loopRange.getEnd()) : 0.0;
        const double until = looping ? loopB : static_cast<double> (msg.getProperty ("until", 1.0e6));

        // A recorded loop is stretched for every tempo it meets first (it
        // takes a moment), and only then is the time to begin chosen.
        if (isAudio && followsTempo (msg["audio"]))
        {
            const double from = looping ? loopA : timeToBeat (transport.getPosition());
            juce::Array<juce::var> audios;
            collectAudio (juce::var (previewPieces (msg, from, until, from, false)), audios);
            prepareStretches (audios, edit->tempoSequence.getTempo (0)->getBpm());
        }

        // The next bar line (or beat) far enough ahead; while the song goes
        // round marked bars, the start of them once it would be past their end.
        const auto now = transport.getPosition();
        auto ahead = now + te::TimeDuration::fromSeconds (previewLead);
        bool wraps = false;

        if (looping && ahead >= loopRange.getEnd())
            wraps = true;

        double at = wraps ? loopA : nextGridLine (timeToBeat (ahead), byBar);

        if (looping && at >= loopB - 1.0e-6)
        {
            at = loopA;
            wraps = true;
        }

        if (! looping && at >= until - 1.0e-6)
            return Reply().set ("ok", false).set ("too_late", true).set ("error", "The song is about to end.").toVar();

        // What was previewed before stops there.
        endPreviewsAt (now, wraps ? loopRange.getEnd() : beatToTime (at));

        ++previewGen;
        setGain (slot, static_cast<double> (msg.getProperty ("gain_db", 0.0)));
        juce::StringArray problems;

        if (wraps)
        {
            // It begins when the song comes round: what is still to be
            // heard before then is filled once it has.
            const double here = timeToBeat (now);
            placePreview (slot, msg, loopA, here, loopA, true, previewGen, problems);
            previewFill = { true, here, loopB, loopA, msg, id, previewGen };
        }
        else
        {
            placePreview (slot, msg, at, until, at, true, previewGen, problems);

            // Round marked bars: the bars before it are filled once it has begun.
            if (looping && at > loopA + 1.0e-6)
                previewFill = { true, loopA, at, at, msg, id, previewGen };
        }

        previewAt = at;
        previewSlots.insert (id);
        applyMutes();
        recountStretches();

        if (previewClips.empty() || (! problems.isEmpty() && isAudio
                                     && std::none_of (previewClips.begin(), previewClips.end(),
                                                      [&] (auto& p) { return p.gen == previewGen; })))
            return fail (problems.isEmpty() ? juce::String ("The loop could not be previewed.") : problems.joinIntoString (" "));

        auto reply = state();
        reply.getDynamicObject()->setProperty ("at", at);
        return reply;
    }

    /* The loop previewed with the song stops, at once (fading out); the
       song goes on. */
    juce::var previewStop()
    {
        auto& transport = edit->getTransport();

        if (transport.isPlaying())
        {
            const auto now = transport.getPosition();
            endPreviewsAt (now, now + te::TimeDuration::fromSeconds (0.03));
            previewAt = -1;
            recountStretches();
        }
        else
        {
            forgetPreview();
        }

        return state();
    }

    /* Called often: once a preview round marked bars has begun, the bars
       before it (or, when it began as the song came round, the end of
       them) are filled, for when the song comes round again: once the
       song is no longer in them. */
    void tickPreview()
    {
        if (! previewFill.pending)
            return;

        auto& transport = edit->getTransport();

        if (! transport.isPlaying())
        {
            previewFill = {};
            return;
        }

        const double beat = timeToBeat (transport.getPosition());

        if (beat >= previewFill.from - 1.0e-6 && beat < previewFill.to - 1.0e-6)
            return;

        auto fill = previewFill;
        previewFill = {};
        auto found = slots.find (fill.slot);

        if (found == slots.end())
            return;

        juce::StringArray problems;
        placePreview (found->second, fill.msg, fill.from, fill.to, fill.anchor, false, fill.gen, problems);
        recountStretches();
    }

    //==============================================================================
    /* Plays the song from "from" (a beat; 0 is the start of bar 1). With
       "loop": [start, end] in beats, it goes round that part. */
    juce::var play (const juce::var& msg)
    {
        auto& transport = edit->getTransport();
        transport.stop (false, false);
        giveUpRecording();
        forgetPreview();
        auditioning = {};

        for (auto& [id, slot] : slots)
            if (slot.audition)
                clearSlot (slot);

        applyMutes();
        double from = juce::jmax (0.0, static_cast<double> (msg.getProperty ("from", 0.0)));
        auto* loop = msg["loop"].getArray();

        if (loop != nullptr && loop->size() == 2 && static_cast<double> ((*loop)[1]) > static_cast<double> ((*loop)[0]))
        {
            const double a = juce::jmax (0.0, static_cast<double> ((*loop)[0]));
            const double b = static_cast<double> ((*loop)[1]);
            transport.setLoopRange ({ beatToTime (a), beatToTime (b) });
            transport.looping = true;

            if (from < a || from >= b)
                from = a;
        }
        else
        {
            transport.looping = false;
        }

        transport.setPosition (beatToTime (from));
        readyToPlay();
        edit->clickTrackEnabled = clickWanted;
        takePeakDb();     // what was loud before does not count
        resetMeters();    // mixer.h: each playing is measured on its own
        transport.play (false);
        return state();
    }

    juce::var stop()
    {
        edit->getTransport().stop (false, false);
        giveUpRecording();
        forgetPreview();
        return state();
    }

    //==============================================================================
    /* Starts the song for a recording from beat "from": {"count_in": beats
       (4 if left out) with a click on each whether the click is on or not,
       "preroll": beats the song plays before "from" (not before the start
       of the song), "loop": [a, b] the song goes round once it is there}.
       It starts the longer of the count-in and the pre-roll before "from",
       and half a beat more, as Tracktion's own count-in has: a click right
       at the place playing starts from is not always heard. */
    void startForRecording (const juce::var& msg, double from)
    {
        auto& transport = edit->getTransport();
        const double countIn = juce::jlimit (0.0, 64.0, static_cast<double> (msg.getProperty ("count_in", 4.0)));
        const double preroll = juce::jlimit (0.0, from, static_cast<double> (msg.getProperty ("preroll", 0.0)));
        const double lead = juce::jmax (countIn, preroll);
        transport.looping = false;
        loopToArm = {};

        if (auto* loop = msg["loop"].getArray(); loop != nullptr && loop->size() == 2
             && static_cast<double> ((*loop)[1]) > static_cast<double> ((*loop)[0]) + 0.01)
        {
            // Tracktion would go straight to the loop's start and play no
            // pre-roll: the loop is turned on once the song is in it (tick).
            loopToArm = { static_cast<double> ((*loop)[0]), static_cast<double> ((*loop)[1]) };
            transport.setLoopRange ({ beatToTime (loopToArm.getStart()), beatToTime (loopToArm.getEnd()) });
        }

        edit->clickTrackEnabled = clickWanted;
        meter->countIn (from, countIn);     // meter.h: a bar of the time recording begins in
        readyToPlay();
        transport.setPosition (beatToTime (from - lead - (lead > 0 ? 0.5 : 0.0)));
        takePeakDb();
        transport.play (false);

        // Tracktion's click sounds inside this range even when it is off,
        // and never before it. (Starting to play clears the range, so it
        // is set afterwards.)
        if (countIn > 0)
            edit->setClickTrackRange ({ beatToTime (from - countIn - 0.25), beatToTime (from - 0.25) });
    }

    juce::Range<double> loopToArm;      // the loop of a loop recording, until the song is in it

    /* From tick(): a loop recording's loop is turned on once the song has
       come to it (after the count-in and pre-roll). */
    void armLoop()
    {
        if (loopToArm.isEmpty())
            return;

        auto& transport = edit->getTransport();

        if (! transport.isPlaying())
        {
            loopToArm = {};
            return;
        }

        if (timeToBeat (transport.getPosition()) < loopToArm.getStart() - 1.0e-3)
            return;

        const te::TimeRange range { beatToTime (loopToArm.getStart()), beatToTime (loopToArm.getEnd()) };
        loopToArm = {};
        transport.setLoopRange (range);
        transport.looping = true;

        // At once, not when the transport next looks (a fifth of a second).
        if (auto* context = transport.getCurrentPlaybackContext())
            if (auto* head = context->getNodePlayHead(); head != nullptr && engine.getDeviceManager().getSampleRate() > 0)
                head->setLoopRange (true, te::toSamples (range, engine.getDeviceManager().getSampleRate()));
    }

    /* What a loop recording's {"loop": [a, b]} is in beats: b - a, or 0. */
    static double loopLengthOf (const juce::var& msg)
    {
        if (auto* loop = msg["loop"].getArray(); loop != nullptr && loop->size() == 2)
            return juce::jmax (0.0, static_cast<double> ((*loop)[1]) - static_cast<double> ((*loop)[0]));

        return 0.0;
    }

    void stopAfterRecording()
    {
        auto& transport = edit->getTransport();
        transport.stop (false, false);
        transport.looping = false;
        loopToArm = {};
        edit->setClickTrackRange ({});
        meter->noCountIn();
    }

    //==============================================================================
    /* Records what is played, on the track that "live" named (and any armed
       track of notes, "also"), while the song plays along: {"from": beat,
       "count_in", "preroll", "loop"} as startForRecording says. Notes are
       kept from "from" on (midi.h), until "record_stop"; with a loop, their
       beats are counted on and on, each time round the loop's length more. */
    juce::var record (const juce::var& msg)
    {
        auto& transport = edit->getTransport();
        transport.stop (false, false);
        giveUpRecording();
        forgetPreview();
        auditioning = {};

        for (auto& [id, slot] : slots)
            if (slot.audition)
                clearSlot (slot);

        applyMutes();
        const double from = juce::jmax (0.0, static_cast<double> (msg.getProperty ("from", 0.0)));
        midi->startRecording (from, loopLengthOf (msg));
        startForRecording (msg, from);
        return state();
    }

    /* Ends the recording and stops the song. The answer has "notes":
       [{"pitch", "beat" (from the start of the song), "length",
       "velocity", "device" (the keyboard's name; "" the computer's keys)}],
       "from" and "end" (the beat it was stopped at). */
    juce::var recordStop()
    {
        if (! midi->isRecording())
            return fail ("Nothing is being recorded.");

        double end = 0;
        const double from = midi->recordingFrom();
        auto notes = midi->finishRecording (end);
        stopAfterRecording();

        auto reply = state();
        reply.getDynamicObject()->setProperty ("notes", notes);
        reply.getDynamicObject()->setProperty ("from", from);
        reply.getDynamicObject()->setProperty ("end", end);
        return reply;
    }

    void giveUpRecording()
    {
        if (midi != nullptr && midi->isRecording())
        {
            double end = 0;
            midi->finishRecording (end);
        }

        if (audioIn != nullptr)
            audioIn->giveUp();      // audioin.h: the microphone is closed, what it recorded thrown away

        for (auto& lane : recLanes)
            lane.in->giveUp();

        recLanes.clear();
        loopToArm = {};
        edit->setClickTrackRange ({});

        if (meter != nullptr)
            meter->noCountIn();
    }

    //==============================================================================
    // audioin.h: the microphone.

    /* Listens to a sound input for a few seconds, to say how loud it is
       (AudioIn::check). Whatever plays is stopped first: it would be heard
       by the microphone too. */
    juce::var inputCheck (const juce::var& msg)
    {
        edit->getTransport().stop (false, false);
        giveUpRecording();
        forgetPreview();
        return audioIn->check (msg);
    }

    /* Input monitoring: the track's first plugin hears its input. */
    void ensureMonitorPlugin (Slot& slot)
    {
        if (slot.feed == nullptr)
            slot.feed = std::make_shared<MonitorFeed>();

        if (slot.inputMonitor == nullptr)
        {
            slot.inputMonitor = edit->getPluginCache().createNewPlugin (InputMonitor::xmlTypeName, {});

            if (slot.inputMonitor == nullptr)
                return;

            slot.track->pluginList.insertPlugin (slot.inputMonitor, 0, nullptr);
        }

        if (auto* m = dynamic_cast<InputMonitor*> (slot.inputMonitor.get()))
            m->setFeed (slot.feed);
    }

    void dropMonitorPlugin (Slot& slot)
    {
        if (slot.inputMonitor != nullptr)
            slot.inputMonitor->deleteFromParent();

        slot.inputMonitor = nullptr;
    }

    bool beingRecorded (const juce::String& track) const
    {
        for (auto& lane : recLanes)
            if (lane.track == track && lane.track.isNotEmpty())
                return true;

        return false;
    }

    std::map<juce::String, juce::String> monitorSpecs;     // what each monitor was opened with

    /* {"tracks": [{"track", "input", "channels"}]}: those tracks' inputs are
       heard through the tracks (their effects, volume and pan), all others'
       not. Answers {"monitoring": [{"track", "ok" or "error"}],
       "output_ms"}; how late each input is comes in "state" ("monitors"),
       once some sound came. A track being recorded hears its input through
       the recording (record_audio's "monitor"). */
    juce::var monitor (const juce::var& msg)
    {
        std::set<juce::String> wanted;
        juce::Array<juce::var> results;

        if (auto* list = msg["tracks"].getArray())
        {
            for (auto& spec : *list)
            {
                const auto id = spec["track"].toString();
                auto found = slots.find (id);

                if (id.isEmpty() || found == slots.end() || found->second.audition)
                {
                    results.add (Reply().set ("track", id).set ("ok", false).set ("error", "There is no such track.").toVar());
                    continue;
                }

                wanted.insert (id);
                auto& slot = found->second;
                ensureMonitorPlugin (slot);

                if (beingRecorded (id))
                {
                    results.add (Reply().set ("track", id).set ("ok", true).toVar());
                    continue;
                }

                const auto key = juce::JSON::toString (spec, true);
                auto& in = monitorIns[id];

                if (in != nullptr && in->isMonitoring() && monitorSpecs[id] == key)
                {
                    results.add (Reply().set ("track", id).set ("ok", true).toVar());
                    continue;
                }

                in = makeAudioIn();
                in->setFeed (slot.feed);
                const auto problem = in->startMonitoring (spec);

                if (problem.isNotEmpty())
                {
                    monitorIns.erase (id);
                    monitorSpecs.erase (id);
                    dropMonitorPlugin (slot);
                    wanted.erase (id);
                    results.add (Reply().set ("track", id).set ("ok", false).set ("error", problem).toVar());
                    continue;
                }

                monitorSpecs[id] = key;
                results.add (Reply().set ("track", id).set ("ok", true).toVar());
            }
        }

        for (auto it = monitorIns.begin(); it != monitorIns.end();)
        {
            if (wanted.count (it->first) == 0)
            {
                monitorSpecs.erase (it->first);
                it = monitorIns.erase (it);
            }
            else
            {
                ++it;
            }
        }

        for (auto& [id, slot] : slots)
            if (! slot.audition && wanted.count (id) == 0 && ! beingRecorded (id))
                dropMonitorPlugin (slot);

        return Reply().set ("ok", true).set ("monitoring", results)
                      .set ("output_ms", (midi->outputDelaySeconds() + graphDelaySeconds()) * 1000.0).toVar();
    }

    /* Records from sound inputs while the song plays along: {"lanes":
       [{"track", "input": ID, "channels": [1-based], "path": the sound file
       to make, "paths": for loop recording, a file for each time round,
       "monitor": heard through its track}], "from": beat, "count_in",
       "preroll", "loop": as startForRecording says, "notes": true to record
       what MIDI keyboards play as well}. Without "lanes", the one input
       named in the message itself ("input", "path", "monitor": heard as it
       is, beside the song), as before. Every input is opened first (if one
       can't be, nothing starts: the answer names its track). */
    juce::var recordAudio (const juce::var& msg)
    {
        auto& transport = edit->getTransport();
        transport.stop (false, false);
        giveUpRecording();
        forgetPreview();
        auditioning = {};

        for (auto& [id, slot] : slots)
            if (slot.audition)
                clearSlot (slot);

        applyMutes();
        const double from = juce::jmax (0.0, static_cast<double> (msg.getProperty ("from", 0.0)));
        juce::Array<juce::var> specs;

        if (auto* list = msg["lanes"].getArray())
            specs = *list;
        else
            specs.add (msg);

        if (specs.isEmpty())
            return fail ("No sound input was given to record from.");

        juce::Array<juce::var> loopSeconds;

        if (auto* loop = msg["loop"].getArray(); loop != nullptr && loop->size() == 2)
        {
            loopSeconds.add (beatToTime (static_cast<double> ((*loop)[0])).inSeconds());
            loopSeconds.add (beatToTime (static_cast<double> ((*loop)[1])).inSeconds());
        }

        for (auto& spec : specs)
        {
            const auto track = spec.getProperty ("track", juce::String()).toString();
            juce::DynamicObject::Ptr given (new juce::DynamicObject());

            if (auto* o = spec.getDynamicObject())
                for (auto& p : o->getProperties())
                    given->setProperty (p.name, p.value);

            if (! loopSeconds.isEmpty())
                given->setProperty ("loop_seconds", loopSeconds);

            auto in = makeAudioIn();

            // Heard through its track: the track's first plugin hears it.
            if (track.isNotEmpty())
            {
                const bool hear = static_cast<bool> (spec.getProperty ("monitor", false));
                given->setProperty ("monitor", false);
                monitorIns.erase (track);
                monitorSpecs.erase (track);
                auto found = slots.find (track);

                if (hear && found != slots.end() && ! found->second.audition)
                {
                    ensureMonitorPlugin (found->second);
                    in->setFeed (found->second.feed);
                }
            }

            const auto problem = in->startRecording (juce::var (given.get()), beatToTime (from).inSeconds());

            if (problem.isNotEmpty())
            {
                giveUpRecording();
                return Reply().set ("ok", false).set ("error", problem).set ("track", track).toVar();
            }

            recLanes.push_back ({ track, std::move (in) });
        }

        if (static_cast<bool> (msg.getProperty ("notes", false)))
            midi->startRecording (from, loopLengthOf (msg));

        audioFrom = from;
        startForRecording (msg, from);
        return state();
    }

    /* Ends it, closes the inputs and stops the song. The answer is the
       state, with "lanes": what AudioIn::finishRecording says of each input
       (with its "track"), and "from"; the first one's also at the top, as
       before; and "notes" (as record_stop has them) when notes were
       recorded too. */
    juce::var recordAudioStop()
    {
        if (recLanes.empty())
            return fail ("Nothing is being recorded.");

        juce::Array<juce::var> results;

        for (auto& lane : recLanes)
        {
            auto result = lane.in->finishRecording (midi->outputDelaySeconds(), graphDelaySeconds(),
                                                    [this] (double seconds) { return timeToBeat (te::TimePosition::fromSeconds (seconds)); });

            if (auto* o = result.getDynamicObject())
                o->setProperty ("track", lane.track);

            results.add (result);
        }

        juce::var notes;
        double end = 0;

        if (midi->isRecording())
            notes = juce::var (midi->finishRecording (end));

        recLanes.clear();
        stopAfterRecording();

        if (results.size() == 1 && ! static_cast<bool> (results[0]["ok"]) && notes.isVoid())
            return results[0];

        auto reply = state();

        if (static_cast<bool> (results[0]["ok"]))
            if (auto* o = results[0].getDynamicObject())
                for (auto& p : o->getProperties())
                    reply.getDynamicObject()->setProperty (p.name, p.value);

        reply.getDynamicObject()->setProperty ("ok", true);
        reply.getDynamicObject()->setProperty ("lanes", results);
        reply.getDynamicObject()->setProperty ("from", audioFrom);

        if (! notes.isVoid())
        {
            reply.getDynamicObject()->setProperty ("notes", notes);
            reply.getDynamicObject()->setProperty ("notes_end", end);
        }

        return reply;
    }

    /* {"path": the sound file to make, "pieces": [{"file", "offset" (seconds
       into it), "at" (seconds into the new file), "length", "fade_in",
       "fade_out" (seconds)}], "seconds": its length}: the pieces added
       together into one 24-bit sound file (takes.py: a comp made into one
       clip). Answers {"path", "seconds", "rate", "channels"}. */
    juce::var joinAudio (const juce::var& msg)
    {
        const juce::File dest (msg["path"].toString());

        if (! juce::File::isAbsolutePath (msg["path"].toString()))
            return fail ("The sound file to make needs a full path.");

        if (dest.exists())
            return fail ("There is already a sound file called " + dest.getFileName() + ".");

        auto* pieces = msg["pieces"].getArray();

        if (pieces == nullptr || pieces->isEmpty())
            return fail ("There is nothing to join.");

        auto& formats = engine.getAudioFileFormatManager().readFormatManager;
        std::vector<std::unique_ptr<juce::AudioFormatReader>> readers;
        double rate = 0;
        int channels = 1;

        for (auto& p : *pieces)
        {
            std::unique_ptr<juce::AudioFormatReader> r (formats.createReaderFor (juce::File (p["file"].toString())));

            if (r == nullptr)
                return fail ("The sound file " + juce::File (p["file"].toString()).getFileName() + " could not be read.");

            if (rate == 0)
                rate = r->sampleRate;
            else if (std::abs (r->sampleRate - rate) > 0.5)
                return fail ("The takes were recorded at different sample rates, so they can't be joined.");

            channels = juce::jmax (channels, juce::jmin (2, (int) r->numChannels));
            readers.push_back (std::move (r));
        }

        const auto total = (juce::int64) std::llround (juce::jlimit (0.01, 7200.0, static_cast<double> (msg.getProperty ("seconds", 1.0))) * rate);
        juce::AudioBuffer<float> mix (channels, (int) std::min<juce::int64> (total, 1 << 30));
        mix.clear();
        juce::AudioBuffer<float> piece;

        for (int i = 0; i < pieces->size(); ++i)
        {
            const auto& p = (*pieces)[i];
            auto& r = *readers[(size_t) i];
            const auto at = (juce::int64) std::llround (static_cast<double> (p["at"]) * rate);
            const auto from = (juce::int64) std::llround (static_cast<double> (p["offset"]) * rate);
            auto n = (juce::int64) std::llround (static_cast<double> (p["length"]) * rate);
            n = std::min (n, total - at);

            if (at < 0 || n <= 0)
                continue;

            piece.setSize (2, (int) n, false, false, true);
            piece.clear();
            r.read (&piece, 0, (int) n, from, true, true);

            if (r.numChannels == 1)
                piece.copyFrom (1, 0, piece, 0, 0, (int) n);

            const auto fadeIn = (juce::int64) (static_cast<double> (p.getProperty ("fade_in", 0.0)) * rate);
            const auto fadeOut = (juce::int64) (static_cast<double> (p.getProperty ("fade_out", 0.0)) * rate);

            for (int ch = 0; ch < channels; ++ch)
            {
                const float* src = piece.getReadPointer (ch);
                float* dst = mix.getWritePointer (ch, (int) at);

                for (juce::int64 k = 0; k < n; ++k)
                {
                    float g = 1.0f;

                    if (fadeIn > 0 && k < fadeIn)           g = (float) k / (float) fadeIn;
                    if (fadeOut > 0 && n - k <= fadeOut)    g = juce::jmin (g, (float) (n - k - 1) / (float) fadeOut);

                    dst[k] += src[k] * g;
                }
            }
        }

        if (! dest.getParentDirectory().createDirectory())
            return fail ("The folder " + dest.getParentDirectory().getFullPathName() + " could not be made.");

        auto stream = std::unique_ptr<juce::OutputStream> (dest.createOutputStream());
        std::unique_ptr<juce::AudioFormatWriter> writer;

        if (stream != nullptr)
            writer = juce::WavAudioFormat().createWriterFor (stream, juce::AudioFormatWriterOptions()
                                                                         .withSampleRate (rate)
                                                                         .withNumChannels (channels)
                                                                         .withBitsPerSample (24));

        if (writer == nullptr || ! writer->writeFromAudioSampleBuffer (mix, 0, mix.getNumSamples()))
        {
            writer.reset();
            dest.deleteFile();
            return fail ("The joined sound file could not be written: the disk may be full.");
        }

        writer.reset();
        return Reply().set ("ok", true).set ("path", dest.getFullPathName())
                      .set ("seconds", (double) total / rate).set ("rate", rate).set ("channels", channels).toVar();
    }

    double audioFrom = 0;       // the beat the recording from the microphone begins at

    /* audioin.h: the part of the output's delay that plugins add. */
    double graphDelaySeconds()
    {
        if (auto* context = edit->getTransport().getCurrentPlaybackContext())
            if (engine.getDeviceManager().getSampleRate() > 0)
                return context->getLatencySamples() / engine.getDeviceManager().getSampleRate();

        return 0;
    }

    /* {"on": true}: a click on each beat while the song plays, a higher
       one on the first beat of each bar. Not while a loop is heard on its
       own, and never in an exported file. */
    juce::var click (const juce::var& msg)
    {
        clickWanted = static_cast<bool> (msg.getProperty ("on", ! clickWanted));

        if (auditioning.isEmpty())
            edit->clickTrackEnabled = clickWanted;

        return Reply().set ("ok", true).set ("click", clickWanted).toVar();
    }

    /* {"from": beat, "to": beat}: where the click plays between them, by
       the song's time signatures (and the count-in while recording):
       {"clicks": [[beat, level]]}, level 2 the first beat of a bar, 1 a
       beat, 0 a quieter eighth. For the tests. */
    juce::var clickBeats (const juce::var& msg)
    {
        const double from = static_cast<double> (msg.getProperty ("from", 0.0));
        const double to = juce::jmin (from + 512.0, static_cast<double> (msg.getProperty ("to", from + 16.0)));
        return Reply().set ("ok", true).set ("clicks", meter->clicks (from, to)).toVar();
    }

    /* mixer.h: the meters of every track and bus, and of the whole song:
       {"tracks": {ID: {...}}, "song": {...}} (Meter::report). "reset":
       true starts them all again after they were read. */
    juce::var meters (const juce::var& msg)
    {
        juce::DynamicObject::Ptr tracks (new juce::DynamicObject());

        for (auto& [id, slot] : slots)
            if (! slot.audition)
                if (auto* m = dynamic_cast<mixer::Meter*> (slot.meter.get()))
                    tracks->setProperty (id, m->report());

        auto reply = Reply().set ("ok", true).set ("tracks", juce::var (tracks.get()));

        if (auto* m = dynamic_cast<mixer::Meter*> (songMeter.get()))
            reply.set ("song", m->report());

        reply.set ("latency_samples", [this]
        {
            auto* context = edit->getTransport().getCurrentPlaybackContext();
            return context != nullptr ? context->getLatencySamples() : 0;
        }());

        if (static_cast<bool> (msg.getProperty ("reset", false)))
            resetMeters();

        return reply.toVar();
    }

    void resetMeters()
    {
        for (auto& [id, slot] : slots)
            if (auto* m = dynamic_cast<mixer::Meter*> (slot.meter.get()))
                m->reset();

        if (auto* m = dynamic_cast<mixer::Meter*> (songMeter.get()))
            m->reset();
    }

    juce::var state()
    {
        auto& transport = edit->getTransport();
        const auto pos = transport.getPosition();
        const double beats = timeToBeat (pos);

        auto reply = Reply().set ("ok", true)
                            .set ("playing", transport.isPlaying())
                            .set ("auditioning", auditioning.isNotEmpty() && transport.isPlaying())
                            .set ("previewing", previewAt >= 0 && transport.isPlaying())
                            .set ("bpm", edit->tempoSequence.getInternalSequence().getBpmAt (pos))
                            .set ("beat", beats)
                            .set ("bar", meter->barOf (beats))
                            .set ("seconds", pos.inSeconds())
                            .set ("click", clickWanted)
                            .set ("recording", midi != nullptr && midi->isRecording())
                            .set ("peak_db", takePeakDb());

        // audioin.h: "recording_audio", "input_open", "take_so_far" (the
        // first input being recorded, or the one checked); and for every
        // input being recorded, "lanes": [{"track", "input_peak_db",
        // "input_error", "take_so_far"}]; for every input heard,
        // "monitors": [{"track", "input_ms", "ms" (how late it is heard)}].
        {
            const double out = midi != nullptr ? midi->outputDelaySeconds() : 0.0;
            const double graph = graphDelaySeconds();

            if (! recLanes.empty())
            {
                recLanes.front().in->addState (reply, out, graph);
                juce::Array<juce::var> lanes;

                for (auto& lane : recLanes)
                {
                    Reply one;
                    lane.in->addState (one, out, graph);
                    one.set ("track", lane.track);
                    lanes.add (one.toVar());
                }

                reply.set ("lanes", lanes);
            }
            else if (audioIn != nullptr)
            {
                audioIn->addState (reply, out, graph);
            }

            juce::Array<juce::var> heard;

            for (auto& [id, in] : monitorIns)
            {
                const double d = in->inputDelay();
                auto one = Reply().set ("track", id);

                if (d >= 0)
                    one.set ("input_ms", d * 1000.0).set ("ms", (d + out + graph) * 1000.0);

                heard.add (one.toVar());
            }

            for (auto& lane : recLanes)
                if (lane.track.isNotEmpty())
                {
                    const double d = lane.in->inputDelay();
                    auto one = Reply().set ("track", lane.track);

                    if (d >= 0)
                        one.set ("input_ms", d * 1000.0).set ("ms", (d + out + graph) * 1000.0);

                    heard.add (one.toVar());
                }

            if (! heard.isEmpty())
                reply.set ("monitors", heard);
        }

        if (auto* device = engine.getDeviceManager().deviceManager.getCurrentAudioDevice())
        {
            reply.set ("device_running", device->isPlaying());
            reply.set ("xruns", device->getXRunCount());
            reply.set ("device_error", device->getLastError());
        }

        if (nullAudio != nullptr)
        {
            reply.set ("null_peak", nullAudio->peak.exchange (0.0f));
            reply.set ("null_left", nullAudio->peakLeft.exchange (0.0f));
            reply.set ("null_right", nullAudio->peakRight.exchange (0.0f));
            reply.set ("null_seconds", double (nullAudio->samples.load()) / nullAudio->sampleRate);
        }

        return reply.toVar();
    }

    //==============================================================================
    /* How loud a sound is: {"sound", "notes", "length" (beats)} is played
       on its own into a file, at the song's tempo, with no effects and
       before the whole song's volume, and measured: "rms_db" (while the
       notes last) and "peak_db" (with what rings on). The window uses it
       to make a sound someone chose about as loud as the others. Stops
       whatever is playing. */
    juce::var measure (const juce::var& msg)
    {
        auto& transport = edit->getTransport();
        transport.stop (false, false);
        forgetPreview();

        const auto id = "audition:" + Plugins::identityOf (msg["sound"]);
        auto& slot = slotFor (id, true);
        auto error = makeInstrument (slot, msg["sound"]);

        if (error.isNotEmpty())
            return fail (error);

        for (auto& [otherId, other] : slots)
            if (other.audition && otherId != id)
                clearSlot (other);

        const double length = juce::jlimit (1.0, 64.0, static_cast<double> (msg.getProperty ("length", 8.0)));
        juce::DynamicObject::Ptr clip (new juce::DynamicObject());
        clip->setProperty ("start", 0.0);
        clip->setProperty ("length", length);
        clip->setProperty ("notes", msg["notes"]);
        juce::Array<juce::var> clips;
        clips.add (juce::var (clip.get()));
        juce::StringArray problems;
        std::set<juce::String> inUse;
        setClips (slot, clips, problems, inUse);
        setGain (slot, 0.0);

        const auto file = folderForStretches().getChildFile ("measure-" + juce::String (++renders) + ".wav");
        file.deleteFile();

        juce::BigInteger tracks;
        tracks.setBit (te::getAllTracks (*edit).indexOf (slot.track.get()));
        auditioning = id;
        applyMutes();

        te::Renderer::Parameters p (*edit);
        p.destFile = file;
        p.audioFormat = engine.getAudioFileFormatManager().getWavFormat();
        p.bitDepth = 32;
        p.sampleRateForAudio = 44100.0;
        p.blockSizeForAudio = 512;
        p.time = { beatToTime (0), beatToTime (length) };
        p.endAllowance = te::TimeDuration::fromSeconds (1.5);
        p.usePlugins = true;
        p.useMasterPlugins = false;
        p.canRenderInMono = false;
        p.mustRenderInMono = false;
        p.tracksToDo = tracks;

        auto result = te::Renderer::renderToFile ("Sona Studio", p);
        clearSlot (slot);
        auditioning = {};
        applyMutes();

        double sum = 0;
        float peak = 0;
        juce::int64 counted = 0;

        if (auto reader = std::unique_ptr<juce::AudioFormatReader> (
                engine.getAudioFileFormatManager().readFormatManager.createReaderFor (result)))
        {
            const auto frames = (int) std::min<juce::int64> (reader->lengthInSamples, 44100 * 120);
            const auto body = (int) std::min<juce::int64> (frames, (juce::int64) ((beatToTime (length) - beatToTime (0)).inSeconds()
                                                                                  * reader->sampleRate));
            juce::AudioBuffer<float> buffer (2, juce::jmax (1, frames));
            buffer.clear();
            reader->read (&buffer, 0, frames, 0, true, true);
            peak = buffer.getMagnitude (0, frames);

            for (int ch = 0; ch < 2; ++ch)
            {
                auto* d = buffer.getReadPointer (ch);

                for (int i = 0; i < body; ++i)
                    sum += double (d[i]) * double (d[i]);
            }

            counted = (juce::int64) body * 2;
        }

        result.deleteFile();
        file.deleteFile();

        if (counted <= 0)
            return fail ("The sound could not be measured.");

        const double rms = std::sqrt (sum / double (counted));
        return Reply().set ("ok", true)
                      .set ("rms_db", juce::Decibels::gainToDecibels (rms, -100.0))
                      .set ("peak_db", juce::Decibels::gainToDecibels ((double) peak, -100.0))
                      .toVar();
    }

    //==============================================================================
    /* {"file", "from", "seconds"}: the loudest sample of a sound file, in
       decibels below full level ("peak_db"), from "from" seconds for
       "seconds" (all of it when left out). clips.py uses it to
       normalize a clip. */
    juce::var filePeak (const juce::var& msg)
    {
        const juce::File file (msg["file"].toString());

        if (! juce::File::isAbsolutePath (msg["file"].toString()) || ! file.existsAsFile())
            return fail ("The sound file is missing.");

        auto reader = std::unique_ptr<juce::AudioFormatReader> (
            engine.getAudioFileFormatManager().readFormatManager.createReaderFor (file));

        if (reader == nullptr || reader->sampleRate <= 0)
            return fail ("The sound file could not be read.");

        const double rate = reader->sampleRate;
        const auto first = (juce::int64) std::llround (juce::jmax (0.0, static_cast<double> (msg.getProperty ("from", 0.0))) * rate);
        const double seconds = static_cast<double> (msg.getProperty ("seconds", -1.0));
        const auto frames = seconds > 0 ? (juce::int64) std::llround (seconds * rate) : (juce::int64) -1;
        const auto r = levels::measure (*reader, first, frames);

        if (! r.ok)
            return fail ("The sound file could not be read.");

        return Reply().set ("ok", true)
                      .set ("peak_db", juce::Decibels::gainToDecibels (r.peak, -100.0))
                      .set ("peak_seconds", r.peakSeconds)
                      .set ("lufs", r.lufs)
                      .toVar();
    }

    /* audioedit.py: where a sound file has sound and where it is quiet, and
       its peaks (the hits), for Strip silence and for going from peak to
       peak. {"file", "threshold_db" (quieter than this is silence, -45 if
       left out), "min_silence" (seconds: a quiet stretch shorter than this
       is not a gap, 0.3), "spacing" (seconds: two peaks are at least this
       far apart, 0.1), "below_db" (a peak this far below the loudest is
       left out, 30)}. The answer: "seconds" (the file's length), "peak_db"
       and "peak_seconds" (its loudest moment), "sounds" ([[from, to]] in
       seconds, each a stretch of sound between gaps), "peaks" ([[seconds,
       decibels]], in order, at most 4,000). */
    juce::var fileScan (const juce::var& msg)
    {
        const juce::File file (msg["file"].toString());

        if (! juce::File::isAbsolutePath (msg["file"].toString()) || ! file.existsAsFile())
            return fail ("The sound file is missing.");

        auto reader = std::unique_ptr<juce::AudioFormatReader> (
            engine.getAudioFileFormatManager().readFormatManager.createReaderFor (file));

        if (reader == nullptr || reader->sampleRate <= 0 || reader->lengthInSamples <= 0)
            return fail ("The sound file could not be read.");

        const double rate = reader->sampleRate;
        const auto total = std::min<juce::int64> (reader->lengthInSamples, (juce::int64) (rate * 3600));
        const int block = juce::jmax (1, (int) std::llround (rate * 0.005));     // 5 ms
        const int channels = juce::jlimit (1, 8, (int) reader->numChannels);
        std::vector<float> env;
        std::vector<juce::int64> where;
        env.reserve ((size_t) (total / block + 1));
        juce::AudioBuffer<float> buf (channels, block * 200);

        for (juce::int64 pos = 0; pos < total; pos += buf.getNumSamples())
        {
            const int n = (int) std::min<juce::int64> (buf.getNumSamples(), total - pos);
            buf.clear();

            if (! reader->read (&buf, 0, n, pos, true, true))
                return fail ("The sound file could not be read.");

            for (int b = 0; b < n; b += block)
            {
                const int m = std::min (block, n - b);
                float top = 0.0f;
                int at = b;

                for (int ch = 0; ch < channels; ++ch)
                {
                    const auto* d = buf.getReadPointer (ch);

                    for (int i = b; i < b + m; ++i)
                        if (std::abs (d[i]) > top)
                        {
                            top = std::abs (d[i]);
                            at = i;
                        }
                }

                env.push_back (top);
                where.push_back (pos + at);
            }
        }

        const auto dbOf = [] (float g) { return juce::Decibels::gainToDecibels (g, -100.0f); };
        const float threshold = juce::Decibels::decibelsToGain ((float) juce::jlimit (-90.0, 0.0,
                                    static_cast<double> (msg.getProperty ("threshold_db", -45.0))));
        const double minSilence = juce::jlimit (0.01, 60.0, static_cast<double> (msg.getProperty ("min_silence", 0.3)));
        const int gapBlocks = juce::jmax (1, (int) std::llround (minSilence / 0.005));
        const double blockSeconds = block / rate;

        // Stretches of sound, split where it is quiet for long enough.
        juce::Array<juce::var> sounds;
        int first = -1, last = -1;

        for (int i = 0; i < (int) env.size(); ++i)
        {
            if (env[(size_t) i] < threshold)
                continue;

            if (first >= 0 && i - last - 1 >= gapBlocks)
            {
                sounds.add (juce::Array<juce::var> { first * blockSeconds, (last + 1) * blockSeconds });
                first = -1;
            }

            if (first < 0)
                first = i;

            last = i;
        }

        if (first >= 0)
            sounds.add (juce::Array<juce::var> { first * blockSeconds, std::min ((last + 1) * blockSeconds, total / rate) });

        // Peaks: the loudest block within "spacing" either side, not too far
        // below the loudest of all.
        float loudest = 0.0f;
        size_t loudestAt = 0;

        for (size_t i = 0; i < env.size(); ++i)
            if (env[i] > loudest)
            {
                loudest = env[i];
                loudestAt = i;
            }

        const int spread = juce::jmax (1, (int) std::llround (juce::jlimit (0.01, 5.0,
                               static_cast<double> (msg.getProperty ("spacing", 0.1))) / 0.005));
        const float floor = std::max (juce::Decibels::decibelsToGain (-60.0f),
                                      loudest * juce::Decibels::decibelsToGain ((float) -juce::jlimit (1.0, 90.0,
                                          static_cast<double> (msg.getProperty ("below_db", 30.0)))));
        juce::Array<juce::var> peaks;

        for (int i = 0; i < (int) env.size() && peaks.size() < 4000; ++i)
        {
            const float v = env[(size_t) i];

            if (v < floor)
                continue;

            bool top = true;

            for (int j = std::max (0, i - spread); j <= std::min ((int) env.size() - 1, i + spread) && top; ++j)
                if (j != i && (env[(size_t) j] > v || (j < i && env[(size_t) j] == v)))
                    top = false;

            if (top)
                peaks.add (juce::Array<juce::var> { where[(size_t) i] / rate, (double) dbOf (v) });
        }

        return Reply().set ("ok", true)
                      .set ("seconds", total / rate)
                      .set ("rate", rate)
                      .set ("peak_db", (double) dbOf (loudest))
                      .set ("peak_seconds", env.empty() ? 0.0 : where[loudestAt] / rate)
                      .set ("sounds", sounds)
                      .set ("peaks", peaks)
                      .toVar();
    }

    /* Renders the song's audible tracks from "start" to "end" (beats) to a
       WAV file at "path", 44.1 kHz, 16 bits; or as asked (sonastudio/
       exporting.py): "format" "wav", "flac" or "ogg", "bits" 16, 24 or 32
       (32: floating point, WAV only), "rate" (44100, 48000, 96000),
       "dither" (true: when going down to 16 or 24 bits), "quality" (Ogg:
       0 to 10), "loudness" (LUFS: the whole file is brought to it, its
       loudest moment kept a decibel under the top; "lufs" in the answer
       is what it came to). "process_muted": ids of tracks that are not
       heard themselves but still feed the buses (a bus on its own, for
       exporting it as a stem). The answer has "peak" (the
       loudest sample, 1 is full level) and "too_loud" (the file reached
       full level, so it is cut off there). "tail" seconds more are kept
       for notes that ring on (2 if left out); with "wrap": true that tail
       is folded onto the start instead, so a loop repeats without a click. */
    juce::var render (const juce::var& msg)
    {
        const juce::File dest (msg["path"].toString());

        if (! juce::File::isAbsolutePath (msg["path"].toString()))
            return fail ("The file to render to needs a full path.");

        const double start = juce::jmax (0.0, static_cast<double> (msg.getProperty ("start", 0.0)));
        const double end = static_cast<double> (msg.getProperty ("end", start + 16.0));

        if (end <= start)
            return fail ("There is nothing between the start and the end.");

        auto& transport = edit->getTransport();
        transport.stop (false, false);
        giveUpRecording();
        forgetPreview();
        auditioning = {};
        applyMutes();

        juce::BigInteger tracks;
        auto all = te::getAllTracks (*edit);

        for (auto& [id, slot] : slots)
            if (! slot.audition && slot.audible)
                tracks.setBit (all.indexOf (slot.track.get()));

        if (tracks.isZero())
            return fail ("No track can be heard, so there is nothing to export.");

        // mix.h: tracks that only feed a bus (a bus exported on its own).
        juce::Array<te::EditItemID> feeding;

        if (auto* list = msg["process_muted"].getArray())
            for (auto& id : *list)
            {
                auto found = slots.find (id.toString());

                if (found != slots.end() && ! found->second.audition)
                {
                    feeding.add (found->second.track->itemID);
                    tracks.setBit (all.indexOf (found->second.track.get()));
                }
            }

        const auto format = msg.getProperty ("format", "wav").toString();
        auto& formats = engine.getAudioFileFormatManager();
        auto* audioFormat = format == "flac" ? formats.getFlacFormat()
                          : format == "ogg"  ? formats.getOggFormat()
                                             : formats.getWavFormat();

        if (audioFormat == nullptr)
            return fail ("Sound files of that kind can't be made here.");

        int bits = static_cast<int> (msg.getProperty ("bits", 16));
        bits = bits == 24 ? 24 : bits == 32 && format == "wav" ? 32 : 16;
        const double rate = juce::jlimit (8000.0, 192000.0, static_cast<double> (msg.getProperty ("rate", 44100.0)));
        const bool loudness = msg.hasProperty ("loudness");

        dest.getParentDirectory().createDirectory();

        // Tracktion does not write over a sound file that is already there:
        // the old one stays, and nothing says so. So the song is rendered
        // to a new file beside it, which then takes its place (and if it
        // can't be made, the old one is still there).
        const auto fresh = dest.getSiblingFile ("." + dest.getFileNameWithoutExtension() + "."
                                                + juce::String ((int) getpid()) + "-" + juce::String (++renders)
                                                + ".part" + (dest.getFileExtension().isNotEmpty() ? dest.getFileExtension()
                                                                                                    : juce::String (".wav")));
        fresh.deleteFile();

        te::Renderer::Parameters p (*edit);
        p.destFile = fresh;
        p.audioFormat = audioFormat;
        p.bitDepth = bits;
        p.sampleRateForAudio = rate;
        p.ditheringEnabled = static_cast<bool> (msg.getProperty ("dither", false)) && bits < 32;
        p.quality = juce::jlimit (0, 10, static_cast<int> (msg.getProperty ("quality", 0)));
        p.tracksToProcessWhileMuted = feeding;

        if (loudness)
        {
            p.shouldNormaliseByLUFS = true;
            p.normaliseToLevelDb = (float) juce::jlimit (-40.0, 0.0, static_cast<double> (msg["loudness"]));
            p.limitTruePeak = true;
            p.truePeakCeilingDb = -1.0f;
        }

        p.blockSizeForAudio = 512;
        p.time = { beatToTime (start), beatToTime (end) };
        p.endAllowance = te::TimeDuration::fromSeconds (juce::jlimit (0.0, 10.0, static_cast<double> (msg.getProperty ("tail", 2.0))));
        p.wrapRemainder = static_cast<bool> (msg.getProperty ("wrap", false));
        p.usePlugins = true;
        p.useMasterPlugins = true;
        p.canRenderInMono = false;
        p.mustRenderInMono = false;
        p.tracksToDo = tracks;

        const auto began = juce::Time::getMillisecondCounterHiRes();
        auto result = te::Renderer::renderToFile ("Sona Studio", p);
        const auto took = (juce::Time::getMillisecondCounterHiRes() - began) / 1000.0;

        if (! result.existsAsFile())
        {
            fresh.deleteFile();
            return fail ("The sound file could not be made.");
        }

        // How loud the file got. A 16-bit file holds nothing above full
        // level: a song that is too loud is cut off there, and distorts.
        // levels.h: and where its loudest moment is, and its loudness.
        float filePeak = 0.0f;
        levels::Result measured;

        if (auto reader = std::unique_ptr<juce::AudioFormatReader> (
                engine.getAudioFileFormatManager().readFormatManager.createReaderFor (result)))
        {
            float lowL = 0, highL = 0, lowR = 0, highR = 0;
            reader->readMaxLevels (0, reader->lengthInSamples, lowL, highL, lowR, highR);
            filePeak = std::max (std::max (std::abs (lowL), std::abs (highL)),
                                 std::max (std::abs (lowR), std::abs (highR)));

            if (static_cast<bool> (msg.getProperty ("measure", false)) || loudness)
                measured = levels::measure (*reader);
        }

        if (! result.moveFileTo (dest))
        {
            result.deleteFile();
            return fail ("The sound file was made, but could not be put in its place: "
                         + dest.getFileName() + " can't be written.");
        }

        auto reply = Reply();

        if (measured.ok)
            reply.set ("peak_seconds", measured.peakSeconds).set ("lufs", measured.lufs);

        return reply.set ("ok", true)
                      .set ("path", dest.getFullPathName())
                      .set ("rate", rate)
                      .set ("bits", bits)
                      .set ("format", format)
                      .set ("peak", filePeak)
                      .set ("too_loud", filePeak >= 0.9995f)
                      .set ("expected_seconds", (beatToTime (end) - beatToTime (start)).inSeconds())
                      .set ("render_seconds", took)
                      .toVar();
    }
};
} // namespace

//==============================================================================
// audioin.h, OutputTap: these two take the place of ALSA's own for JUCE's
// sound device (the program's own definition wins over the library's), call
// ALSA's, and while a microphone is recorded ask ALSA when what was written
// will be heard. They change nothing.
extern "C" snd_pcm_sframes_t snd_pcm_writei (snd_pcm_t* pcm, const void* buffer, snd_pcm_uframes_t size)
{
    return OutputTap::writei (pcm, buffer, size);
}

extern "C" snd_pcm_sframes_t snd_pcm_writen (snd_pcm_t* pcm, void** buffers, snd_pcm_uframes_t size)
{
    return OutputTap::writen (pcm, buffers, size);
}

//==============================================================================
int main (int argc, char* argv[])
{
    const int startedBy = (int) getppid();

    for (int i = 1; i < argc; ++i)
    {
        const juce::String arg (argv[i]);

        if (arg == "--version")
        {
            std::cout << "sona-studio-engine 0.1 (Tracktion Engine " << te::Engine::getVersion() << ")\n";
            return 0;
        }

        if (arg == "--help")
        {
            std::cout << "sona-studio-engine: reads JSON commands, one per line, on standard input.\n"
                         "Sona Studio's window starts it; see sona-studio/README.md.\n";
            return 0;
        }
    }

    // Plugins and the engine sometimes print to standard output. Keep that
    // for the answers only: everything else is moved to standard error.
    answerFd = dup (STDOUT_FILENO);
    dup2 (STDERR_FILENO, STDOUT_FILENO);

    // audioin.h (AlsaInput::open) gives this variable another value for a
    // moment while it opens a microphone. It is made here, before any
    // thread runs, so that doing so later only swaps its value.
    setenv ("PIPEWIRE_ALSA", "", 0);

    // With no display named, JUCE would try display :0 by itself. The
    // engine has no window, so it is given a display that is not there.
    if (juce::SystemStats::getEnvironmentVariable ("DISPLAY", {}).isEmpty())
        setenv ("DISPLAY", ":nowhere", 1);

    juce::ScopedJuceInitialiser_GUI juceInit;

    // Started a second time by the scanner, to look at one plugin after
    // another away from the engine (plugins.h, clap.h): then that is all it does.
    if (argc >= 3 && std::strcmp (argv[1], "--ClapScan") == 0)
    {
        endWithEngine (startedBy);
        return sona_clap::runChildScan (juce::String::fromUTF8 (argv[2]), answerFd);
    }

    {
        juce::StringArray args;

        for (int i = 1; i < argc; ++i)
            args.add (argv[i]);

        if (te::PluginManager::startChildProcessPluginScan (args.joinIntoString (" ")))
        {
            // Should the engine go without ending this process, it ends
            // itself (plugins.h).
            endWithEngine (startedBy);
            juce::MessageManager::getInstance()->runDispatchLoop();
            return 0;
        }
    }

    // From here on a crash is told to the window, with the name of the
    // plugin that was running if one was (guard.h).
    guard::install (answerFd);

    std::unique_ptr<Studio> studio;
    studio = std::make_unique<Studio>();
    sendLine (Reply().set ("event", "ready").toVar());

    InputQueue input;
    input.start();
    bool quit = false;

    while (! quit)
    {
        std::string line;
        double arrived = 0;

        while (! quit && input.pop (line, arrived))
        {
            if (juce::String (line).trim().isEmpty())
                continue;

            juce::var msg;
            auto parsed = juce::JSON::parse (juce::String (line), msg);
            juce::var reply;

            if (parsed.failed() || ! msg.isObject())
                reply = fail ("That was not a JSON object: " + parsed.getErrorMessage());
            else if (msg["cmd"].toString() == "quit")
            {
                reply = okReply();
                quit = true;
            }
            else
            {
                try
                {
                    reply = studio->handle (msg, arrived);
                }
                catch (const std::exception& e)
                {
                    reply = fail (juce::String ("The engine ran into a problem: ") + e.what());
                }
            }

            if (auto* o = reply.getDynamicObject(); o != nullptr && msg.isObject() && msg.hasProperty ("id"))
                o->setProperty ("id", msg["id"]);

            sendLine (reply);
        }

        if (input.finished && ! quit)
        {
            std::string rest;
            double when = 0;

            if (! input.pop (rest, when))
                break;

            const std::lock_guard<std::mutex> lock (input.mutex);
            input.lines.emplace_front (rest, when);
            continue;
        }

        // Not long: a note from the computer's keys waits here.
        juce::MessageManager::getInstance()->runDispatchLoopUntil (2);
        studio->tick();
    }

    studio.reset();
    return 0;
}
