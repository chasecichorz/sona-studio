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
        hello, scan, instruments, load, params, param_set, param_step,
        preset, tempo, pattern, loop, play, stop, state, render, quit

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#include <tracktion_engine/tracktion_engine.h>

#include <atomic>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <iostream>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <unistd.h>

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

//==============================================================================
// The lines that arrive on standard input, read on their own thread and
// handled on the message thread, one at a time.
struct InputQueue
{
    std::mutex mutex;
    std::deque<std::string> lines;
    std::atomic<bool> finished { false };

    void start()
    {
        std::thread ([this]
        {
            std::string line;

            while (std::getline (std::cin, line))
            {
                const std::lock_guard<std::mutex> lock (mutex);
                lines.push_back (line);
            }

            finished = true;
        }).detach();
    }

    bool pop (std::string& line)
    {
        const std::lock_guard<std::mutex> lock (mutex);

        if (lines.empty())
            return false;

        line = std::move (lines.front());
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

        while (running)
        {
            buffer.clear();
            midi.clear();
            hosted.processBlock (buffer, midi);

            auto level = buffer.getMagnitude (0, blockSize);

            if (level > peak.load())
                peak = level;

            samples += blockSize;
            next += std::chrono::duration_cast<std::chrono::steady_clock::duration> (blockTime);
            std::this_thread::sleep_until (next);
        }
    }

    te::HostedAudioDeviceInterface& hosted;
    const double sampleRate = 44100.0;
    const int blockSize = 512;
    std::atomic<bool> running { true };
    std::atomic<float> peak { 0.0f };
    std::atomic<std::int64_t> samples { 0 };
    std::thread thread;
};

//==============================================================================
juce::String formatName (const juce::PluginDescription& d)
{
    return d.pluginFormatName;
}

juce::var describePlugin (const juce::PluginDescription& d)
{
    return Reply().set ("id", d.createIdentifierString())
                  .set ("name", d.name)
                  .set ("maker", d.manufacturerName)
                  .set ("format", formatName (d))
                  .set ("category", d.category)
                  .set ("instrument", d.isInstrument)
                  .toVar();
}

//==============================================================================
class Studio
{
public:
    Studio()
    {
        engine.getPluginManager().createBuiltInType<te::ExternalPlugin>();

        if (useNullAudio())
            nullAudio = std::make_unique<NullAudio> (engine);

        edit = te::Edit::createSingleTrackEdit (engine, te::Edit::EditRole::forEditing);
        edit->ensureNumberOfAudioTracks (1);
        edit->getMasterVolumePlugin()->setVolumeDb (0.0f);
        setTempo (110.0);
        edit->getTransport().ensureContextAllocated();
    }

    ~Studio()
    {
        if (edit != nullptr)
            edit->getTransport().stop (false, false);

        edit.reset();
        nullAudio.reset();
    }

    juce::var handle (const juce::var& msg)
    {
        const auto cmd = msg["cmd"].toString();

        if (cmd == "hello")         return hello();
        if (cmd == "scan")          return scan (msg);
        if (cmd == "instruments")   return instruments();
        if (cmd == "load")          return load (msg["plugin"].toString());
        if (cmd == "params")        return params();
        if (cmd == "param_set")     return paramSet (msg);
        if (cmd == "param_step")    return paramStep (msg);
        if (cmd == "preset")        return preset (msg);
        if (cmd == "tempo")         return tempo (msg);
        if (cmd == "pattern")       return pattern (msg);
        if (cmd == "loop")          return loop (msg);
        if (cmd == "play")          return play();
        if (cmd == "stop")          return stop();
        if (cmd == "state")         return state();
        if (cmd == "render")        return render (msg);

        return fail ("Unknown command: " + cmd);
    }

private:
    te::Engine engine { "SonaStudio", nullptr, std::make_unique<Behaviour>() };
    std::unique_ptr<NullAudio> nullAudio;
    std::unique_ptr<te::Edit> edit;
    te::Plugin::Ptr instrument;
    int loopBars = 4;

    te::AudioTrack& track()
    {
        return *te::getAudioTracks (*edit)[0];
    }

    te::TimePosition barToTime (double bar)
    {
        // Bars are counted from 0 here; 4/4 time.
        return edit->tempoSequence.toTime (te::BeatPosition::fromBeats (bar * 4.0));
    }

    //==============================================================================
    juce::var hello()
    {
        auto* dm = &engine.getDeviceManager();
        juce::String device = nullAudio != nullptr ? "null"
                            : (dm->deviceManager.getCurrentAudioDevice() != nullptr
                                 ? dm->deviceManager.getCurrentAudioDevice()->getName()
                                 : juce::String());

        return Reply().set ("ok", true)
                      .set ("engine", "Tracktion Engine " + te::Engine::getVersion())
                      .set ("juce", juce::SystemStats::getJUCEVersion())
                      .set ("audio_device", device)
                      .toVar();
    }

    //==============================================================================
    // Plugins

    static juce::StringArray splitPaths (const juce::String& s)
    {
        juce::StringArray a;
        a.addTokens (s, ":", {});
        a.removeEmptyStrings();
        return a;
    }

    /* Where plugins are looked for. On NixOS they are not in /usr/lib, so
       besides the usual places and VST3_PATH and LV2_PATH, every folder in
       SONA_STUDIO_PLUGIN_PATH and the usual Nix profiles is looked in for
       lib/vst3 and lib/lv2. */
    juce::FileSearchPath searchPathFor (juce::AudioPluginFormat& format)
    {
        const bool vst3 = format.getName() == "VST3";
        const juce::String sub = vst3 ? "lib/vst3" : "lib/lv2";
        auto path = format.getDefaultLocationsToSearch();

        for (auto& p : splitPaths (juce::SystemStats::getEnvironmentVariable (vst3 ? "VST3_PATH" : "LV2_PATH", {})))
            path.addIfNotAlreadyThere (juce::File (p));

        juce::StringArray prefixes = splitPaths (juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_PLUGIN_PATH", {}));
        const auto home = juce::File::getSpecialLocation (juce::File::userHomeDirectory);
        const auto user = juce::SystemStats::getLogonName();
        prefixes.add (home.getChildFile (".nix-profile").getFullPathName());
        prefixes.add ("/etc/profiles/per-user/" + user);
        prefixes.add ("/run/current-system/sw");

        for (auto& prefix : prefixes)
        {
            auto dir = juce::File (prefix).getChildFile (sub);

            if (dir.isDirectory())
                path.addIfNotAlreadyThere (dir);
        }

        path.removeNonExistentPaths();
        return path;
    }

    juce::var scan (const juce::var& msg)
    {
        auto& pm = engine.getPluginManager();
        auto& list = pm.knownPluginList;

        if (static_cast<bool> (msg["fresh"]))
            list.clear();

        juce::Array<juce::var> searched;
        // A plugin that crashes the engine while it is being looked at is
        // named in this file, and skipped the next time.
        auto deadMansPedal = engine.getPropertyStorage().getAppPrefsFolder().getChildFile ("scan-crashed.txt");

        for (auto* format : pm.pluginFormatManager.getFormats())
        {
            const auto name = format->getName();

            if (name != "VST3" && name != "LV2")
                continue;

            auto path = searchPathFor (*format);
            searched.add (name + ": " + path.toString());

            juce::PluginDirectoryScanner scanner (list, *format, path, true, deadMansPedal, false);
            juce::String plugin;

            while (scanner.scanNextFile (true, plugin))
            {}
        }

        auto xml = list.createXml();

        if (xml != nullptr)
            engine.getPropertyStorage().setXmlProperty (te::SettingID::knownPluginList, *xml);

        auto reply = Reply().set ("ok", true).set ("searched", searched);
        reply.set ("instruments", instrumentList());
        return reply.toVar();
    }

    juce::Array<juce::var> instrumentList()
    {
        juce::Array<juce::var> result;

        for (auto& d : engine.getPluginManager().knownPluginList.getTypes())
            if (d.isInstrument)
                result.add (describePlugin (d));

        return result;
    }

    juce::var instruments()
    {
        return Reply().set ("ok", true).set ("instruments", instrumentList()).toVar();
    }

    te::ExternalPlugin* external()
    {
        return dynamic_cast<te::ExternalPlugin*> (instrument.get());
    }

    juce::var load (const juce::String& id)
    {
        auto& list = engine.getPluginManager().knownPluginList;
        std::unique_ptr<juce::PluginDescription> desc;

        for (auto& d : list.getTypes())
            if (d.createIdentifierString() == id || d.name == id)
                desc = std::make_unique<juce::PluginDescription> (d);

        if (desc == nullptr)
            return fail ("No instrument called " + id + ". Scan for instruments first.");

        auto& transport = edit->getTransport();
        const bool wasPlaying = transport.isPlaying();

        if (instrument != nullptr)
        {
            processorParams.clear();
            instrument->deleteFromParent();
            instrument = nullptr;
        }

        auto plugin = edit->getPluginCache().createNewPlugin (te::ExternalPlugin::xmlTypeName, *desc);

        if (plugin == nullptr)
            return fail ("The instrument could not be made.");

        track().pluginList.insertPlugin (plugin, 0, nullptr);
        instrument = plugin;

        // Plugins can finish loading a moment later, on this thread.
        for (int i = 0; i < 100 && external() != nullptr && external()->getAudioPluginInstance() == nullptr; ++i)
            juce::MessageManager::getInstance()->runDispatchLoopUntil (50);

        auto* ext = external();

        if (ext == nullptr || ext->getAudioPluginInstance() == nullptr)
        {
            auto error = ext != nullptr ? ext->getLoadError() : juce::String();
            plugin->deleteFromParent();
            instrument = nullptr;
            return fail ("The instrument did not load. " + error);
        }

        transport.ensureContextAllocated (true);
        matchParameters();

        if (wasPlaying)
            transport.play (false);

        return Reply().set ("ok", true)
                      .set ("name", desc->name)
                      .set ("params", ext->getNumAutomatableParameters())
                      .set ("presets", ext->getNumPrograms())
                      .set ("preset", ext->getCurrentProgramName())
                      .toVar();
    }

    //==============================================================================
    // Parameters

    /* The plugin's own parameter behind a Tracktion one: it knows how many
       steps it has and how to say its value. Tracktion names each one by
       the plugin's parameter ID, or by its number if it has none (as
       ExternalPlugin does), so they are matched up the same way. */
    std::map<te::AutomatableParameter*, juce::AudioProcessorParameter*> processorParams;

    void matchParameters()
    {
        processorParams.clear();
        auto* ext = external();

        if (ext == nullptr || ext->getAudioPluginInstance() == nullptr)
            return;

        std::map<juce::String, te::AutomatableParameter*> byID;

        for (auto* p : ext->getAutomatableParameters())
            byID[p->paramID] = p;

        auto& all = ext->getAudioPluginInstance()->getParameters();

        for (int i = 0; i < all.size(); ++i)
        {
            juce::String id (i);

            if (auto* withID = dynamic_cast<juce::AudioProcessorParameterWithID*> (all[i]))
                id = withID->paramID;

            auto found = byID.find (id);

            if (found == byID.end())
                found = byID.find (juce::String (i));

            if (found != byID.end())
                processorParams[found->second] = all[i];
        }
    }

    juce::AudioProcessorParameter* processorParameter (te::AutomatableParameter& p)
    {
        auto found = processorParams.find (&p);
        return found != processorParams.end() ? found->second : nullptr;
    }

    juce::String valueText (te::AutomatableParameter& p)
    {
        if (auto* pp = processorParameter (p))
        {
            auto text = pp->getCurrentValueAsText().trim();
            auto label = pp->getLabel().trim();

            if (label.isNotEmpty() && ! text.endsWithIgnoreCase (label))
                text << " " << label;

            return text;
        }

        return p.getCurrentValueAsStringWithLabel();
    }

    int stepsOf (te::AutomatableParameter& p)
    {
        if (auto* pp = processorParameter (p))
        {
            const auto n = pp->getNumSteps();

            if (n >= 2 && n <= 1000)
                return n;
        }

        return 0;
    }

    juce::var describeParam (int index, te::AutomatableParameter& p)
    {
        return Reply().set ("index", index)
                      .set ("name", p.getParameterName())
                      .set ("value", valueText (p))
                      .set ("normalised", p.getCurrentNormalisedValue())
                      .set ("steps", stepsOf (p))
                      .toVar();
    }

    juce::var params()
    {
        if (instrument == nullptr)
            return fail ("No instrument is loaded.");

        juce::Array<juce::var> list;
        auto all = instrument->getAutomatableParameters();

        for (int i = 0; i < all.size(); ++i)
            list.add (describeParam (i, *all[i]));

        return Reply().set ("ok", true).set ("params", list).toVar();
    }

    te::AutomatableParameter* paramAt (const juce::var& msg)
    {
        if (instrument == nullptr)
            return nullptr;

        return instrument->getAutomatableParameters()[static_cast<int> (msg["index"])];
    }

    juce::var paramSet (const juce::var& msg)
    {
        auto* p = paramAt (msg);

        if (p == nullptr)
            return fail ("There is no such setting.");

        p->setNormalisedParameter (juce::jlimit (0.0f, 1.0f, static_cast<float> (msg["value"])),
                                   juce::sendNotificationSync);
        return Reply().set ("ok", true).set ("param", describeParam (msg["index"], *p)).toVar();
    }

    /* One step up or down. A setting with a few choices moves one choice;
       any other moves one hundredth of the way, or one tenth with
       "big": true. If the words the plugin gives for the value do not
       change, it keeps going a little, so every press is heard. */
    juce::var paramStep (const juce::var& msg)
    {
        auto* p = paramAt (msg);

        if (p == nullptr)
            return fail ("There is no such setting.");

        const int direction = static_cast<int> (msg["steps"]) < 0 ? -1 : 1;
        const int steps = stepsOf (*p);
        const float size = steps >= 2 ? 1.0f / float (steps - 1)
                                      : (static_cast<bool> (msg["big"]) ? 0.1f : 0.01f);
        const auto before = valueText (*p);
        float value = p->getCurrentNormalisedValue();

        for (int i = 0; i < 20; ++i)
        {
            value = juce::jlimit (0.0f, 1.0f, value + direction * size);
            p->setNormalisedParameter (value, juce::sendNotificationSync);

            if (valueText (*p) != before || value <= 0.0f || value >= 1.0f || steps >= 2)
                break;
        }

        return Reply().set ("ok", true).set ("param", describeParam (msg["index"], *p)).toVar();
    }

    juce::var preset (const juce::var& msg)
    {
        auto* ext = external();

        if (ext == nullptr)
            return fail ("No instrument is loaded.");

        const int count = ext->getNumPrograms();

        if (count < 2)
            return fail ("This instrument has no presets to step through.");

        int index = ext->getCurrentProgram();

        if (msg.hasProperty ("index"))
            index = static_cast<int> (msg["index"]);
        else
            index += static_cast<int> (msg["step"]) < 0 ? -1 : 1;

        index = (index % count + count) % count;
        ext->setCurrentProgram (index, true);

        return Reply().set ("ok", true)
                      .set ("index", index)
                      .set ("count", count)
                      .set ("name", ext->getProgramName (index))
                      .toVar();
    }

    //==============================================================================
    // Time and notes

    void setTempo (double bpm)
    {
        edit->tempoSequence.getTempo (0)->setBpm (bpm);
    }

    void updateLoopRange()
    {
        auto& transport = edit->getTransport();
        transport.setLoopRange ({ barToTime (0), barToTime (loopBars) });
        transport.looping = true;
    }

    juce::var tempo (const juce::var& msg)
    {
        const double bpm = juce::jlimit (30.0, 300.0, static_cast<double> (msg["bpm"]));
        setTempo (bpm);
        updateLoopRange();
        return Reply().set ("ok", true).set ("bpm", bpm).toVar();
    }

    /* A pattern: "bars" long (1 to 16), its notes repeated until "fill"
       bars are full (4 if left out). Each note is
       {"pitch": 36, "beat": 0, "length": 0.5, "velocity": 100},
       with "beat" counted in quarter notes from the start of the pattern.
       The pattern replaces whatever was on the track. */
    juce::var pattern (const juce::var& msg)
    {
        const int bars = juce::jlimit (1, 16, static_cast<int> (msg.getProperty ("bars", 1)));
        const int fill = juce::jlimit (bars, 64, static_cast<int> (msg.getProperty ("fill", 4)));
        auto* notes = msg["notes"].getArray();

        if (notes == nullptr)
            return fail ("A pattern needs a list of notes.");

        auto& t = track();

        for (auto* c : t.getClips())
            c->removeFromParent();

        auto clip = t.insertMIDIClip (msg.getProperty ("name", "Pattern").toString(),
                                      { barToTime (0), barToTime (fill) }, nullptr);

        if (clip == nullptr)
            return fail ("The pattern could not be made.");

        auto& seq = clip->getSequence();
        int added = 0;

        for (int rep = 0; rep < fill / bars; ++rep)
        {
            for (auto& n : *notes)
            {
                const double beat = static_cast<double> (n["beat"]);
                const double length = static_cast<double> (n.getProperty ("length", 0.5));

                if (beat < 0 || beat >= bars * 4.0 || length <= 0)
                    continue;

                seq.addNote (juce::jlimit (0, 127, static_cast<int> (n["pitch"])),
                             te::BeatPosition::fromBeats (rep * bars * 4.0 + beat),
                             te::BeatDuration::fromBeats (length),
                             juce::jlimit (1, 127, static_cast<int> (n.getProperty ("velocity", 100))),
                             0, nullptr);
                ++added;
            }
        }

        loopBars = fill;
        updateLoopRange();
        return Reply().set ("ok", true).set ("notes", added).set ("bars", fill).toVar();
    }

    juce::var loop (const juce::var& msg)
    {
        loopBars = juce::jlimit (1, 64, static_cast<int> (msg.getProperty ("bars", loopBars)));
        updateLoopRange();
        return Reply().set ("ok", true).set ("bars", loopBars).toVar();
    }

    juce::var play()
    {
        auto& transport = edit->getTransport();
        transport.ensureContextAllocated();
        updateLoopRange();

        if (! transport.isPlaying())
        {
            transport.setPosition (barToTime (0));
            transport.play (false);
        }

        return state();
    }

    juce::var stop()
    {
        edit->getTransport().stop (false, false);
        return state();
    }

    juce::var state()
    {
        auto& transport = edit->getTransport();
        const auto pos = transport.getPosition();
        const double beats = edit->tempoSequence.toBeats (pos).inBeats();

        auto reply = Reply().set ("ok", true)
                            .set ("playing", transport.isPlaying())
                            .set ("bpm", edit->tempoSequence.getTempo (0)->getBpm())
                            .set ("loop_bars", loopBars)
                            .set ("bar", int (beats / 4.0) + 1)
                            .set ("seconds", pos.inSeconds())
                            .set ("instrument", instrument != nullptr ? instrument->getName() : juce::String());

        if (nullAudio != nullptr)
        {
            reply.set ("null_peak", nullAudio->peak.exchange (0.0f));
            reply.set ("null_seconds", double (nullAudio->samples.load()) / nullAudio->sampleRate);
        }

        return reply.toVar();
    }

    //==============================================================================
    /* Renders "bars" bars (the loop if left out) to a WAV file at "path",
       44.1 kHz, 16 bits. Whatever a note leaves ringing at the end is
       folded back onto the start, so the file loops without a click. */
    juce::var render (const juce::var& msg)
    {
        const juce::File dest (msg["path"].toString());

        if (! juce::File::isAbsolutePath (msg["path"].toString()))
            return fail ("The file to render to needs a full path.");

        const int bars = juce::jlimit (1, 256, static_cast<int> (msg.getProperty ("bars", loopBars)));
        auto& transport = edit->getTransport();
        const bool wasPlaying = transport.isPlaying();

        if (wasPlaying)
            transport.stop (false, false);

        te::Renderer::Parameters p (*edit);
        p.destFile = dest;
        p.audioFormat = engine.getAudioFileFormatManager().getWavFormat();
        p.bitDepth = 16;
        p.sampleRateForAudio = 44100.0;
        p.blockSizeForAudio = 512;
        p.time = { barToTime (0), barToTime (bars) };
        p.endAllowance = te::TimeDuration::fromSeconds (2.0);
        p.wrapRemainder = static_cast<bool> (msg.getProperty ("wrap", true));
        p.useMasterPlugins = true;
        p.canRenderInMono = false;
        p.tracksToDo = te::toBitSet (te::getAllTracks (*edit));

        const auto start = juce::Time::getMillisecondCounterHiRes();
        auto result = te::Renderer::renderToFile ("Sona Studio", p);
        const auto took = (juce::Time::getMillisecondCounterHiRes() - start) / 1000.0;

        if (wasPlaying)
            transport.play (false);

        if (! result.existsAsFile())
            return fail ("The render did not make a file.");

        return Reply().set ("ok", true)
                      .set ("path", result.getFullPathName())
                      .set ("bars", bars)
                      .set ("expected_seconds", (barToTime (bars) - barToTime (0)).inSeconds())
                      .set ("render_seconds", took)
                      .toVar();
    }
};
} // namespace

//==============================================================================
int main (int argc, char* argv[])
{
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

    juce::ScopedJuceInitialiser_GUI juceInit;
    std::unique_ptr<Studio> studio;
    studio = std::make_unique<Studio>();
    sendLine (Reply().set ("event", "ready").toVar());

    InputQueue input;
    input.start();
    bool quit = false;

    while (! quit)
    {
        std::string line;

        while (! quit && input.pop (line))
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
                    reply = studio->handle (msg);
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

            if (! input.pop (rest))
                break;

            const std::lock_guard<std::mutex> lock (input.mutex);
            input.lines.push_front (rest);
            continue;
        }

        juce::MessageManager::getInstance()->runDispatchLoopUntil (10);
    }

    studio.reset();
    return 0;
}
