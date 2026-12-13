/*
    clap.h: native CLAP plugin host (juce::AudioPluginFormat and
    juce::AudioPluginInstance) against the official CLAP C headers (MIT).
    Part of sona-studio-engine: main.cpp includes it once, inside its
    unnamed namespace, before plugins.h.

    How it works:

    - Scanning. A .clap file is a shared library exporting "clap_entry"
      and may hold several plugins in its factory. Scanning runs in a
      second process (this same binary started with "--ClapScan FILE"),
      so a plugin that crashes or hangs never takes down the engine.

    - Hosting. ClapPluginFormat is registered on Tracktion's
      AudioPluginFormatManager, so every CLAP instrument and effect is
      wrapped by GuardedPlugin (guard.h) and gets the crash guard,
      automation, MIDI learn, latency compensation, parameters and state
      automatically.

    - Search paths: ~/.clap, /usr/lib/clap, /usr/local/lib/clap,
      CLAP_PATH, and lib/clap under SONA_STUDIO_PLUGIN_PATH and the Nix
      profiles.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

#include <clap/clap.h>
#include <dlfcn.h>
#include <sys/wait.h>
#include <unistd.h>
#include <signal.h>
#include <poll.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace sona_clap
{

// Stable 32-bit non-zero hash for a CLAP plugin ID string (used as
// PluginDescription::uniqueId so song keys never depend on Nix store paths).
inline int clapIdHash (const juce::String& id) noexcept
{
    uint32_t h = 2166136261u;
    const auto utf8 = id.toStdString();
    for (unsigned char c : utf8)
    {
        h ^= c;
        h *= 16777619u;
    }
    int v = (int) (h & 0x7FFFFFFFu);
    return v == 0 ? 1 : v;
}

inline bool featuresSayInstrument (const char* const* features) noexcept
{
    if (features == nullptr)
        return false;

    bool hasInstrument = false;
    bool hasEffect = false;

    for (const char* const* f = features; *f != nullptr; ++f)
    {
        if (std::strcmp (*f, CLAP_PLUGIN_FEATURE_INSTRUMENT) == 0
            || std::strcmp (*f, CLAP_PLUGIN_FEATURE_SYNTHESIZER) == 0
            || std::strcmp (*f, CLAP_PLUGIN_FEATURE_SAMPLER) == 0
            || std::strcmp (*f, CLAP_PLUGIN_FEATURE_DRUM) == 0
            || std::strcmp (*f, CLAP_PLUGIN_FEATURE_DRUM_MACHINE) == 0)
            hasInstrument = true;
        else if (std::strcmp (*f, CLAP_PLUGIN_FEATURE_AUDIO_EFFECT) == 0)
            hasEffect = true;
    }

    return hasInstrument && ! hasEffect;
}

//==============================================================================
/* Shared library handle for one .clap file. Multiple plugin instances from
   the same .clap file share one entry->init() and call entry->deinit() when
   the last instance goes away. */
class ClapModule
{
public:
    static std::shared_ptr<ClapModule> open (const juce::String& path, juce::String& error)
    {
        static std::mutex cacheMutex;
        static std::map<std::string, std::weak_ptr<ClapModule>> cache;

        const auto key = path.toStdString();
        std::lock_guard<std::mutex> lock (cacheMutex);

        if (auto it = cache.find (key); it != cache.end())
            if (auto existing = it->second.lock())
                return existing;

        void* lib = ::dlopen (key.c_str(), RTLD_LOCAL | RTLD_LAZY);
        if (lib == nullptr)
        {
            const char* err = ::dlerror();
            error = err != nullptr ? juce::String::fromUTF8 (err) : "Could not open CLAP library.";
            return nullptr;
        }

        auto* entry = reinterpret_cast<const clap_plugin_entry_t*> (::dlsym (lib, "clap_entry"));
        if (entry == nullptr)
        {
            ::dlclose (lib);
            error = "Not a CLAP plugin (missing clap_entry).";
            return nullptr;
        }

        if (! clap_version_is_compatible (entry->clap_version))
        {
            ::dlclose (lib);
            error = "Incompatible CLAP version.";
            return nullptr;
        }

        if (entry->init != nullptr && ! entry->init (key.c_str()))
        {
            ::dlclose (lib);
            error = "CLAP plugin entry failed to initialize.";
            return nullptr;
        }

        auto mod = std::shared_ptr<ClapModule> (new ClapModule (lib, entry, key));
        cache[key] = mod;
        return mod;
    }

    ~ClapModule()
    {
        if (entry != nullptr && entry->deinit != nullptr)
            entry->deinit();
        if (lib != nullptr)
            ::dlclose (lib);
    }

    const clap_plugin_factory_t* factory() const noexcept
    {
        if (entry == nullptr || entry->get_factory == nullptr)
            return nullptr;
        return static_cast<const clap_plugin_factory_t*> (entry->get_factory (CLAP_PLUGIN_FACTORY_ID));
    }

    const std::string path;

private:
    ClapModule (void* l, const clap_plugin_entry_t* e, std::string p)
        : path (std::move (p)), lib (l), entry (e) {}

    void* lib = nullptr;
    const clap_plugin_entry_t* entry = nullptr;
};

//==============================================================================
/* Scans one .clap file in the current process (used by the --ClapScan child
   process). Returns every plugin descriptor found in its factory. */
inline void scanFileInProcess (const juce::String& filePath, juce::OwnedArray<juce::PluginDescription>& out)
{
    juce::String error;
    auto mod = ClapModule::open (filePath, error);
    if (mod == nullptr)
        return;

    auto* fac = mod->factory();
    if (fac == nullptr || fac->get_plugin_count == nullptr || fac->get_plugin_descriptor == nullptr)
        return;

    const juce::File f (filePath);
    const auto modTime = f.getLastModificationTime();
    const uint32_t count = fac->get_plugin_count (fac);

    for (uint32_t i = 0; i < count; ++i)
    {
        const auto* desc = fac->get_plugin_descriptor (fac, i);
        if (desc == nullptr || desc->id == nullptr || desc->name == nullptr)
            continue;

        const juce::String cid = juce::String::fromUTF8 (desc->id);
        const juce::String cname = juce::String::fromUTF8 (desc->name).trim();
        if (cid.isEmpty() || cname.isEmpty())
            continue;

        auto pd = std::make_unique<juce::PluginDescription>();
        pd->name = cname;
        pd->descriptiveName = cid;      // keep exact CLAP id for lookup
        pd->pluginFormatName = "CLAP";
        pd->manufacturerName = desc->vendor != nullptr ? juce::String::fromUTF8 (desc->vendor).trim() : juce::String();
        pd->version = desc->version != nullptr ? juce::String::fromUTF8 (desc->version).trim() : juce::String();
        pd->fileOrIdentifier = filePath;
        pd->lastFileModTime = modTime;
        pd->uniqueId = clapIdHash (cid);
        pd->deprecatedUid = pd->uniqueId;
        pd->isInstrument = featuresSayInstrument (desc->features);
        pd->category = pd->isInstrument ? "Instrument" : "Effect";
        pd->numInputChannels = pd->isInstrument ? 0 : 2;
        pd->numOutputChannels = 2;
        pd->hasSharedContainer = (count > 1);
        out.add (pd.release());
    }
}

/* Entry point for "--ClapScan FILE" child process: scans one .clap file,
   prints a JSON array of plugin descriptions to outFd, and exits. */
inline int runChildScan (const juce::String& filePath, int outFd = STDOUT_FILENO)
{
    juce::OwnedArray<juce::PluginDescription> found;
    scanFileInProcess (filePath, found);

    juce::Array<juce::var> arr;
    for (auto* pd : found)
    {
        auto* o = new juce::DynamicObject();
        o->setProperty ("name", pd->name);
        o->setProperty ("clap_id", pd->descriptiveName);
        o->setProperty ("maker", pd->manufacturerName);
        o->setProperty ("version", pd->version);
        o->setProperty ("unique_id", pd->uniqueId);
        o->setProperty ("instrument", pd->isInstrument);
        o->setProperty ("category", pd->category);
        o->setProperty ("in_ch", pd->numInputChannels);
        o->setProperty ("out_ch", pd->numOutputChannels);
        o->setProperty ("shared", pd->hasSharedContainer);
        arr.add (juce::var (o));
    }

    const auto text = juce::JSON::toString (juce::var (arr), true) + "\n";
    auto utf8 = text.toStdString();
    size_t written = 0;
    while (written < utf8.size())
    {
        const ssize_t n = ::write (outFd, utf8.data() + written, utf8.size() - written);
        if (n <= 0)
            break;
        written += (size_t) n;
    }
    return 0;
}

/* Scans one .clap file in a separate child process with a timeout, so a
   crashing or hanging .clap plugin never hurts the engine. */
inline bool scanFileOutOfProcess (const juce::String& filePath, int timeoutMs,
                                  juce::OwnedArray<juce::PluginDescription>& out, bool& hung)
{
    hung = false;
    const auto self = juce::File::getSpecialLocation (juce::File::currentExecutableFile).getFullPathName();
    int pipefd[2];
    if (::pipe (pipefd) != 0)
        return false;

    const pid_t pid = ::fork();
    if (pid < 0)
    {
        ::close (pipefd[0]);
        ::close (pipefd[1]);
        return false;
    }

    if (pid == 0)
    {
        ::close (pipefd[0]);
        ::dup2 (pipefd[1], STDOUT_FILENO);
        ::close (pipefd[1]);
        const auto selfStr = self.toStdString();
        const auto fileStr = filePath.toStdString();
        const char* argv[] = { selfStr.c_str(), "--ClapScan", fileStr.c_str(), nullptr };
        ::execv (selfStr.c_str(), const_cast<char* const*> (argv));
        ::_exit (127);
    }

    ::close (pipefd[1]);
    std::string collected;
    const auto deadline = juce::Time::currentTimeMillis() + timeoutMs;
    char buf[4096];

    for (;;)
    {
        const auto left = deadline - juce::Time::currentTimeMillis();
        if (left <= 0)
        {
            hung = true;
            ::kill (pid, SIGKILL);
            break;
        }

        struct pollfd pfd { pipefd[0], POLLIN, 0 };
        const int pr = ::poll (&pfd, 1, (int) std::min<juce::int64> (left, 100));
        if (pr > 0 && (pfd.revents & (POLLIN | POLLHUP)))
        {
            const ssize_t n = ::read (pipefd[0], buf, sizeof (buf));
            if (n > 0)
                collected.append (buf, (size_t) n);
            else
                break;
        }
        else if (pr < 0 && errno != EINTR)
        {
            break;
        }
    }

    ::close (pipefd[0]);
    int status = 0;
    ::waitpid (pid, &status, 0);

    if (hung || ! WIFEXITED (status) || WEXITSTATUS (status) != 0)
        return false;

    juce::var parsed;
    if (juce::JSON::parse (juce::String::fromUTF8 (collected.data(), (int) collected.size()), parsed).failed()
        || ! parsed.isArray())
        return false;

    const juce::File f (filePath);
    const auto modTime = f.getLastModificationTime();

    for (auto& item : *parsed.getArray())
    {
        auto pd = std::make_unique<juce::PluginDescription>();
        pd->name = item["name"].toString();
        pd->descriptiveName = item["clap_id"].toString();
        pd->pluginFormatName = "CLAP";
        pd->manufacturerName = item["maker"].toString();
        pd->version = item["version"].toString();
        pd->fileOrIdentifier = filePath;
        pd->lastFileModTime = modTime;
        pd->uniqueId = static_cast<int> (item["unique_id"]);
        pd->deprecatedUid = pd->uniqueId;
        pd->isInstrument = static_cast<bool> (item["instrument"]);
        pd->category = item["category"].toString();
        pd->numInputChannels = static_cast<int> (item["in_ch"]);
        pd->numOutputChannels = static_cast<int> (item["out_ch"]);
        pd->hasSharedContainer = static_cast<bool> (item["shared"]);
        if (pd->name.isNotEmpty())
            out.add (pd.release());
    }

    return ! out.isEmpty();
}

//==============================================================================
class ClapPluginInstance;

class ClapParameter  : public juce::HostedAudioProcessorParameter
{
public:
    ClapParameter (ClapPluginInstance& ownerInstance, const clap_param_info_t& info)
        : owner (ownerInstance),
          paramId (info.id),
          cookie (info.cookie),
          minVal (info.min_value),
          maxVal (info.max_value),
          defaultVal (info.default_value),
          flags (info.flags),
          paramName (juce::String::fromUTF8 (info.name).trim()),
          moduleName (juce::String::fromUTF8 (info.module).trim()),
          currentRaw (info.default_value)
    {
    }

    juce::String getParameterID() const override { return juce::String (paramId); }

    clap_id getClapId() const noexcept      { return paramId; }
    void* getCookie() const noexcept        { return cookie; }
    double getRawValue() const noexcept     { return currentRaw.load (std::memory_order_acquire); }
    void setRawCached (double v) noexcept   { currentRaw.store (v, std::memory_order_release); }

    float toNormalised (double raw) const noexcept
    {
        const double span = maxVal - minVal;
        if (span <= 0.0)
            return 0.0f;
        return juce::jlimit (0.0f, 1.0f, (float) ((raw - minVal) / span));
    }

    double fromNormalised (float norm) const noexcept
    {
        double raw = minVal + (double) juce::jlimit (0.0f, 1.0f, norm) * (maxVal - minVal);
        if ((flags & CLAP_PARAM_IS_STEPPED) != 0)
            raw = std::round (raw);
        return juce::jlimit (minVal, maxVal, raw);
    }

    float getValue() const override
    {
        return toNormalised (currentRaw.load (std::memory_order_acquire));
    }

    void setValue (float newValue) override;

    float getDefaultValue() const override
    {
        return toNormalised (defaultVal);
    }

    juce::String getName (int maximumStringLength) const override
    {
        auto full = moduleName.isNotEmpty() ? (moduleName + " " + paramName) : paramName;
        return full.substring (0, maximumStringLength);
    }

    juce::String getLabel() const override  { return {}; }

    int getNumSteps() const override
    {
        if ((flags & CLAP_PARAM_IS_STEPPED) != 0)
        {
            const int steps = (int) std::llround (maxVal - minVal) + 1;
            if (steps >= 2 && steps <= 4096)
                return steps;
        }
        return AudioProcessorParameter::getNumSteps();
    }

    bool isDiscrete() const override
    {
        return (flags & CLAP_PARAM_IS_STEPPED) != 0;
    }

    bool isBoolean() const override
    {
        return (flags & CLAP_PARAM_IS_STEPPED) != 0 && std::abs ((maxVal - minVal) - 1.0) < 1e-6;
    }

    bool isAutomatable() const override
    {
        return (flags & CLAP_PARAM_IS_AUTOMATABLE) != 0
            && (flags & CLAP_PARAM_IS_READONLY) == 0;
    }

    juce::String getText (float normalisedValue, int maximumStringLength) const override;
    float getValueForText (const juce::String& text) const override;

private:
    ClapPluginInstance& owner;
    clap_id paramId;
    void* cookie;
    double minVal, maxVal, defaultVal;
    clap_param_info_flags flags;
    juce::String paramName, moduleName;
    std::atomic<double> currentRaw;
};

//==============================================================================
class ClapPluginInstance  : public juce::AudioPluginInstance
{
public:
    ClapPluginInstance (std::shared_ptr<ClapModule> mod, const juce::PluginDescription& description,
                        const std::string& clapId)
        : juce::AudioPluginInstance (makeBuses (description)),
          module (std::move (mod)),
          desc (description)
    {
        std::memset (&host, 0, sizeof (host));
        host.clap_version = CLAP_VERSION;
        host.host_data = this;
        host.name = "Sona Studio";
        host.vendor = "Sona";
        host.url = "https://sonalinux.com";
        host.version = "0.1";
        host.get_extension = &hostGetExtension;
        host.request_restart = &hostRequestRestart;
        host.request_process = &hostRequestProcess;
        host.request_callback = &hostRequestCallback;

        auto* fac = module->factory();
        if (fac == nullptr || fac->create_plugin == nullptr)
            return;

        plugin = fac->create_plugin (fac, &host, clapId.c_str());
        if (plugin == nullptr)
            return;

        if (! plugin->init (plugin))
        {
            plugin->destroy (plugin);
            plugin = nullptr;
            return;
        }

        extParams     = static_cast<const clap_plugin_params_t*> (plugin->get_extension (plugin, CLAP_EXT_PARAMS));
        extState      = static_cast<const clap_plugin_state_t*> (plugin->get_extension (plugin, CLAP_EXT_STATE));
        extLatency    = static_cast<const clap_plugin_latency_t*> (plugin->get_extension (plugin, CLAP_EXT_LATENCY));
        extTail       = static_cast<const clap_plugin_tail_t*> (plugin->get_extension (plugin, CLAP_EXT_TAIL));
        extAudioPorts = static_cast<const clap_plugin_audio_ports_t*> (plugin->get_extension (plugin, CLAP_EXT_AUDIO_PORTS));
        extNotePorts  = static_cast<const clap_plugin_note_ports_t*> (plugin->get_extension (plugin, CLAP_EXT_NOTE_PORTS));

        // Inspect audio ports so mono/stereo/instrument layouts match the plugin.
        if (extAudioPorts != nullptr && extAudioPorts->count != nullptr && extAudioPorts->get != nullptr)
        {
            if (extAudioPorts->count (plugin, true) > 0)
            {
                clap_audio_port_info_t info {};
                if (extAudioPorts->get (plugin, 0, true, &info))
                    pluginInputChannels = (int) info.channel_count;
            }
            else
            {
                pluginInputChannels = 0;
            }

            if (extAudioPorts->count (plugin, false) > 0)
            {
                clap_audio_port_info_t info {};
                if (extAudioPorts->get (plugin, 0, false, &info))
                    pluginOutputChannels = (int) info.channel_count;
            }
        }
        else
        {
            pluginInputChannels = desc.isInstrument ? 0 : 2;
            pluginOutputChannels = 2;
        }

        // Inspect note ports to choose CLAP native notes vs MIDI1 dialect.
        if (extNotePorts != nullptr && extNotePorts->count != nullptr && extNotePorts->get != nullptr
            && extNotePorts->count (plugin, true) > 0)
        {
            clap_note_port_info_t info {};
            if (extNotePorts->get (plugin, 0, true, &info))
            {
                supportsClapNotes = (info.supported_dialects & CLAP_NOTE_DIALECT_CLAP) != 0;
                supportsMidiNotes = (info.supported_dialects & CLAP_NOTE_DIALECT_MIDI) != 0;
            }
        }

        // Build JUCE parameter wrappers for every CLAP parameter.
        if (extParams != nullptr && extParams->count != nullptr && extParams->get_info != nullptr)
        {
            const uint32_t n = extParams->count (plugin);
            for (uint32_t i = 0; i < n; ++i)
            {
                clap_param_info_t info {};
                if (extParams->get_info (plugin, i, &info))
                {
                    if ((info.flags & CLAP_PARAM_IS_HIDDEN) != 0)
                        continue;

                    auto* p = new ClapParameter (*this, info);
                    double cur = info.default_value;
                    if (extParams->get_value != nullptr && extParams->get_value (plugin, info.id, &cur))
                        p->setRawCached (cur);
                    paramById[info.id] = p;
                    addHostedParameter (std::unique_ptr<juce::HostedAudioProcessorParameter> (p));
                }
            }
        }

        if (extLatency != nullptr && extLatency->get != nullptr)
            setLatencySamples ((int) extLatency->get (plugin));
    }

    ~ClapPluginInstance() override
    {
        *alive = false;
        deactivateIfNeeded();
        if (plugin != nullptr)
        {
            plugin->destroy (plugin);
            plugin = nullptr;
        }
    }

    bool isValid() const noexcept { return plugin != nullptr; }

    //==========================================================================
    // juce::AudioPluginInstance / AudioProcessor

    void fillInPluginDescription (juce::PluginDescription& d) const override
    {
        d = desc;
    }

    const juce::String getName() const override { return desc.name; }

    void prepareToPlay (double sampleRate, int maximumExpectedSamplesPerBlock) override
    {
        if (plugin == nullptr)
            return;

        std::lock_guard<std::mutex> lock (lifecycleMutex);
        deactivateLocked();

        currentSampleRate = sampleRate > 0.0 ? sampleRate : 44100.0;
        const uint32_t maxFrames = (uint32_t) std::max (64, maximumExpectedSamplesPerBlock);
        scratchIn.setSize (std::max (2, pluginInputChannels), (int) maxFrames, false, true, true);
        scratchOut.setSize (std::max (2, pluginOutputChannels), (int) maxFrames, false, true, true);

        if (plugin->activate (plugin, currentSampleRate, 1, maxFrames))
        {
            activated = true;
            if (extLatency != nullptr && extLatency->get != nullptr)
                setLatencySamples ((int) extLatency->get (plugin));
        }
    }

    void releaseResources() override
    {
        deactivateIfNeeded();
    }

    void reset() override
    {
        std::lock_guard<std::mutex> lock (lifecycleMutex);
        if (plugin != nullptr && activated && plugin->reset != nullptr)
            plugin->reset (plugin);
    }

    void processBlock (juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midiMessages) override
    {
        if (plugin == nullptr)
            return;

        std::unique_lock<std::mutex> lock (lifecycleMutex, std::try_to_lock);
        if (! lock.owns_lock() || ! activated)
        {
            if (desc.isInstrument)
                buffer.clear();
            return;
        }

        audioThreadId.store (std::this_thread::get_id(), std::memory_order_release);
        struct ClearAudioThread
        {
            std::atomic<std::thread::id>& slot;
            ~ClearAudioThread() { slot.store (std::thread::id(), std::memory_order_release); }
        } clearGuard { audioThreadId };

        if (! processing)
        {
            if (plugin->start_processing != nullptr && ! plugin->start_processing (plugin))
                return;
            processing = true;
        }

        const int numSamples = buffer.getNumSamples();
        if (numSamples <= 0)
            return;

        // Prepare input/output channel pointers matching the plugin's declared port widths.
        if (scratchIn.getNumSamples() < numSamples)
            scratchIn.setSize (std::max (2, pluginInputChannels), numSamples, false, true, true);
        if (scratchOut.getNumSamples() < numSamples)
            scratchOut.setSize (std::max (2, pluginOutputChannels), numSamples, false, true, true);

        const int inCh = std::max (0, pluginInputChannels);
        const int outCh = std::max (1, pluginOutputChannels);
        std::vector<float*> inPtrs ((size_t) std::max (1, inCh), nullptr);
        std::vector<float*> outPtrs ((size_t) outCh, nullptr);

        for (int c = 0; c < inCh; ++c)
        {
            if (c < buffer.getNumChannels())
                inPtrs[(size_t) c] = buffer.getWritePointer (c);
            else
            {
                scratchIn.clear (c, 0, numSamples);
                inPtrs[(size_t) c] = scratchIn.getWritePointer (c);
            }
        }

        for (int c = 0; c < outCh; ++c)
        {
            scratchOut.clear (c, 0, numSamples);
            outPtrs[(size_t) c] = scratchOut.getWritePointer (c);
        }

        clap_audio_buffer_t inBus {};
        inBus.data32 = inCh > 0 ? inPtrs.data() : nullptr;
        inBus.data64 = nullptr;
        inBus.channel_count = (uint32_t) inCh;
        inBus.latency = 0;
        inBus.constant_mask = 0;

        clap_audio_buffer_t outBus {};
        outBus.data32 = outPtrs.data();
        outBus.data64 = nullptr;
        outBus.channel_count = (uint32_t) outCh;
        outBus.latency = 0;
        outBus.constant_mask = 0;

        // Build input event list: pending parameter changes + MIDI/note events.
        InEventList inEvents;
        drainPendingParams (inEvents);
        appendMidiEvents (midiMessages, numSamples, inEvents);
        inEvents.sortByTime();

        OutEventList outEvents (*this);

        // Transport info from Tracktion/JUCE playhead.
        clap_event_transport_t transport {};
        bool hasTransport = false;
        if (auto* ph = getPlayHead())
        {
            if (auto pos = ph->getPosition())
            {
                hasTransport = true;
                transport.header.size = sizeof (transport);
                transport.header.time = 0;
                transport.header.space_id = CLAP_CORE_EVENT_SPACE_ID;
                transport.header.type = CLAP_EVENT_TRANSPORT;
                transport.header.flags = 0;

                if (pos->getIsPlaying())
                    transport.flags |= CLAP_TRANSPORT_IS_PLAYING;
                if (pos->getIsRecording())
                    transport.flags |= CLAP_TRANSPORT_IS_RECORDING;
                if (pos->getIsLooping())
                    transport.flags |= CLAP_TRANSPORT_IS_LOOP_ACTIVE;
                if (auto bpm = pos->getBpm())
                {
                    transport.flags |= CLAP_TRANSPORT_HAS_TEMPO;
                    transport.tempo = *bpm;
                }
                if (auto ppq = pos->getPpqPosition())
                {
                    transport.flags |= CLAP_TRANSPORT_HAS_BEATS_TIMELINE;
                    transport.song_pos_beats = (clap_beattime) std::llround (*ppq * (double) CLAP_BEATTIME_FACTOR);
                }
                if (auto sec = pos->getTimeInSeconds())
                {
                    transport.flags |= CLAP_TRANSPORT_HAS_SECONDS_TIMELINE;
                    transport.song_pos_seconds = (clap_sectime) std::llround (*sec * (double) CLAP_SECTIME_FACTOR);
                }
                if (auto sig = pos->getTimeSignature())
                {
                    transport.flags |= CLAP_TRANSPORT_HAS_TIME_SIGNATURE;
                    transport.tsig_num = (uint16_t) sig->numerator;
                    transport.tsig_denom = (uint16_t) sig->denominator;
                }
            }
        }

        clap_process_t proc {};
        proc.steady_time = steadyTime;
        steadyTime += numSamples;
        proc.frames_count = (uint32_t) numSamples;
        proc.transport = hasTransport ? &transport : nullptr;
        proc.audio_inputs = inCh > 0 ? &inBus : nullptr;
        proc.audio_inputs_count = inCh > 0 ? 1u : 0u;
        proc.audio_outputs = &outBus;
        proc.audio_outputs_count = 1u;
        proc.in_events = &inEvents.list;
        proc.out_events = &outEvents.list;

        plugin->process (plugin, &proc);

        // Copy plugin output back into JUCE buffer.
        const int dstCh = buffer.getNumChannels();
        for (int c = 0; c < dstCh; ++c)
        {
            const int src = c < outCh ? c : 0;
            buffer.copyFrom (c, 0, scratchOut, src, 0, numSamples);
        }

        // Replace outgoing MIDI if plugin emitted any.
        if (! outEvents.midiOut.isEmpty())
            midiMessages.swapWith (outEvents.midiOut);
    }

    double getTailLengthSeconds() const override
    {
        if (plugin != nullptr && extTail != nullptr && extTail->get != nullptr && currentSampleRate > 0.0)
        {
            const uint32_t samples = extTail->get (plugin);
            if (samples < UINT32_MAX)
                return (double) samples / currentSampleRate;
        }
        return 0.0;
    }

    bool acceptsMidi() const override   { return true; }
    bool producesMidi() const override  { return true; }
    bool hasEditor() const override     { return false; }
    juce::AudioProcessorEditor* createEditor() override { return nullptr; }
    int getNumPrograms() override       { return 1; }
    int getCurrentProgram() override    { return 0; }
    void setCurrentProgram (int) override {}
    const juce::String getProgramName (int) override { return {}; }
    void changeProgramName (int, const juce::String&) override {}

    void getStateInformation (juce::MemoryBlock& destData) override
    {
        destData.reset();
        if (plugin == nullptr || extState == nullptr || extState->save == nullptr)
            return;

        struct WriteCtx { juce::MemoryBlock* block; } ctx { &destData };
        clap_ostream_t stream {};
        stream.ctx = &ctx;
        stream.write = [] (const clap_ostream_t* s, const void* buffer, uint64_t size) -> int64_t
        {
            auto* c = static_cast<WriteCtx*> (s->ctx);
            c->block->append (buffer, (size_t) size);
            return (int64_t) size;
        };

        extState->save (plugin, &stream);
    }

    void setStateInformation (const void* data, int sizeInBytes) override
    {
        if (plugin == nullptr || extState == nullptr || extState->load == nullptr || data == nullptr || sizeInBytes <= 0)
            return;

        struct ReadCtx { const uint8_t* ptr; size_t total; size_t pos; } ctx {
            static_cast<const uint8_t*> (data), (size_t) sizeInBytes, 0
        };
        clap_istream_t stream {};
        stream.ctx = &ctx;
        stream.read = [] (const clap_istream_t* s, void* buffer, uint64_t size) -> int64_t
        {
            auto* c = static_cast<ReadCtx*> (s->ctx);
            const size_t avail = c->total - c->pos;
            const size_t take = std::min<size_t> (avail, (size_t) size);
            if (take > 0)
            {
                std::memcpy (buffer, c->ptr + c->pos, take);
                c->pos += take;
            }
            return (int64_t) take;
        };

        if (extState->load (plugin, &stream))
            refreshAllParamValues();
    }

    //==========================================================================
    // Parameter bridge helpers

    void queueParamChange (clap_id id, void* cookie, double rawValue)
    {
        {
            std::lock_guard<std::mutex> lock (pendingParamMutex);
            pendingParams.push_back ({ id, cookie, rawValue });
        }

        // If not currently processing audio, flush on the main thread so state
        // queries and value_to_text reflect the change right away.
        if (! processing && extParams != nullptr && extParams->flush != nullptr
            && juce::MessageManager::getInstance()->isThisTheMessageThread())
        {
            InEventList in;
            drainPendingParams (in);
            OutEventList out (*this);
            extParams->flush (plugin, &in.list, &out.list);
        }
    }

    juce::String formatParamValue (clap_id id, double rawValue) const
    {
        if (plugin != nullptr && extParams != nullptr && extParams->value_to_text != nullptr)
        {
            char buf[256] = {};
            if (extParams->value_to_text (plugin, id, rawValue, buf, sizeof (buf)))
                return juce::String::fromUTF8 (buf).trim();
        }
        return juce::String (rawValue, 3);
    }

    bool parseParamText (clap_id id, const juce::String& text, double& outRaw) const
    {
        if (plugin != nullptr && extParams != nullptr && extParams->text_to_value != nullptr)
            return extParams->text_to_value (plugin, id, text.toRawUTF8(), &outRaw);
        return false;
    }

    void updateParamFromPlugin (clap_id id, double rawValue)
    {
        if (auto it = paramById.find (id); it != paramById.end())
            it->second->setRawCached (rawValue);
    }

private:
    static BusesProperties makeBuses (const juce::PluginDescription& d)
    {
        auto b = BusesProperties().withOutput ("Output", juce::AudioChannelSet::stereo(), true);
        if (! d.isInstrument)
            b = b.withInput ("Input", juce::AudioChannelSet::stereo(), true);
        return b;
    }

    void deactivateIfNeeded()
    {
        std::lock_guard<std::mutex> lock (lifecycleMutex);
        deactivateLocked();
    }

    void deactivateLocked()
    {
        if (plugin == nullptr)
            return;
        if (processing && plugin->stop_processing != nullptr)
            plugin->stop_processing (plugin);
        processing = false;
        if (activated && plugin->deactivate != nullptr)
            plugin->deactivate (plugin);
        activated = false;
    }

    void refreshAllParamValues()
    {
        if (plugin == nullptr || extParams == nullptr || extParams->get_value == nullptr)
            return;
        for (auto& [id, p] : paramById)
        {
            double v = 0.0;
            if (extParams->get_value (plugin, id, &v))
                p->setRawCached (v);
        }
    }

    //==========================================================================
    // CLAP event lists

    struct StoredEvent
    {
        union
        {
            clap_event_header_t header;
            clap_event_note_t note;
            clap_event_midi_t midi;
            clap_event_param_value_t param;
        };
    };

    struct InEventList
    {
        std::vector<StoredEvent> events;
        clap_input_events_t list {};

        InEventList()
        {
            list.ctx = this;
            list.size = [] (const clap_input_events_t* l) -> uint32_t
            {
                return (uint32_t) static_cast<const InEventList*> (l->ctx)->events.size();
            };
            list.get = [] (const clap_input_events_t* l, uint32_t idx) -> const clap_event_header_t*
            {
                return &static_cast<const InEventList*> (l->ctx)->events[idx].header;
            };
        }

        void sortByTime()
        {
            std::stable_sort (events.begin(), events.end(),
                [] (const StoredEvent& a, const StoredEvent& b) { return a.header.time < b.header.time; });
        }
    };

    struct OutEventList
    {
        ClapPluginInstance& owner;
        juce::MidiBuffer midiOut;
        clap_output_events_t list {};

        explicit OutEventList (ClapPluginInstance& o) : owner (o)
        {
            list.ctx = this;
            list.try_push = [] (const clap_output_events_t* l, const clap_event_header_t* ev) -> bool
            {
                if (ev == nullptr || ev->space_id != CLAP_CORE_EVENT_SPACE_ID)
                    return true;
                auto* self = static_cast<OutEventList*> (l->ctx);
                if (ev->type == CLAP_EVENT_PARAM_VALUE)
                {
                    auto* pv = reinterpret_cast<const clap_event_param_value_t*> (ev);
                    self->owner.updateParamFromPlugin (pv->param_id, pv->value);
                }
                else if (ev->type == CLAP_EVENT_NOTE_ON)
                {
                    auto* ne = reinterpret_cast<const clap_event_note_t*> (ev);
                    const int ch = juce::jlimit (1, 16, (int) ne->channel + 1);
                    const int key = juce::jlimit (0, 127, (int) ne->key);
                    const auto vel = (juce::uint8) juce::jlimit (1, 127, (int) std::lround (ne->velocity * 127.0));
                    self->midiOut.addEvent (juce::MidiMessage::noteOn (ch, key, vel), (int) ev->time);
                }
                else if (ev->type == CLAP_EVENT_NOTE_OFF)
                {
                    auto* ne = reinterpret_cast<const clap_event_note_t*> (ev);
                    const int ch = juce::jlimit (1, 16, (int) ne->channel + 1);
                    const int key = juce::jlimit (0, 127, (int) ne->key);
                    self->midiOut.addEvent (juce::MidiMessage::noteOff (ch, key), (int) ev->time);
                }
                else if (ev->type == CLAP_EVENT_MIDI)
                {
                    auto* me = reinterpret_cast<const clap_event_midi_t*> (ev);
                    self->midiOut.addEvent (juce::MidiMessage (me->data, 3), (int) ev->time);
                }
                return true;
            };
        }
    };

    struct PendingParam { clap_id id; void* cookie; double raw; };

    void drainPendingParams (InEventList& in)
    {
        std::vector<PendingParam> local;
        {
            std::lock_guard<std::mutex> lock (pendingParamMutex);
            local.swap (pendingParams);
        }

        for (auto& pp : local)
        {
            StoredEvent ev {};
            ev.param.header.size = sizeof (clap_event_param_value_t);
            ev.param.header.time = 0;
            ev.param.header.space_id = CLAP_CORE_EVENT_SPACE_ID;
            ev.param.header.type = CLAP_EVENT_PARAM_VALUE;
            ev.param.header.flags = 0;
            ev.param.param_id = pp.id;
            ev.param.cookie = pp.cookie;
            ev.param.note_id = -1;
            ev.param.port_index = -1;
            ev.param.channel = -1;
            ev.param.key = -1;
            ev.param.value = pp.raw;
            in.events.push_back (ev);
        }
    }

    void appendMidiEvents (const juce::MidiBuffer& midi, int numSamples, InEventList& in) const
    {
        for (const auto meta : midi)
        {
            const auto msg = meta.getMessage();
            const uint32_t samplePos = (uint32_t) juce::jlimit (0, std::max (0, numSamples - 1), meta.samplePosition);

            if (supportsClapNotes && (msg.isNoteOn() || msg.isNoteOff()))
            {
                StoredEvent ev {};
                ev.note.header.size = sizeof (clap_event_note_t);
                ev.note.header.time = samplePos;
                ev.note.header.space_id = CLAP_CORE_EVENT_SPACE_ID;
                ev.note.header.type = msg.isNoteOn() ? CLAP_EVENT_NOTE_ON : CLAP_EVENT_NOTE_OFF;
                ev.note.header.flags = 0;
                ev.note.note_id = -1;
                ev.note.port_index = 0;
                ev.note.channel = (int16_t) juce::jlimit (0, 15, msg.getChannel() - 1);
                ev.note.key = (int16_t) juce::jlimit (0, 127, msg.getNoteNumber());
                ev.note.velocity = msg.isNoteOn() ? (double) msg.getFloatVelocity() : 0.0;
                in.events.push_back (ev);
            }
            else if (msg.getRawDataSize() > 0 && msg.getRawDataSize() <= 3)
            {
                StoredEvent ev {};
                ev.midi.header.size = sizeof (clap_event_midi_t);
                ev.midi.header.time = samplePos;
                ev.midi.header.space_id = CLAP_CORE_EVENT_SPACE_ID;
                ev.midi.header.type = CLAP_EVENT_MIDI;
                ev.midi.header.flags = 0;
                ev.midi.port_index = 0;
                const auto* raw = msg.getRawData();
                for (int i = 0; i < msg.getRawDataSize(); ++i)
                    ev.midi.data[i] = raw[i];
                in.events.push_back (ev);
            }
        }
    }

    //==========================================================================
    // CLAP host callbacks & extensions

    static const void* CLAP_ABI hostGetExtension (const clap_host_t*, const char* extensionId)
    {
        if (std::strcmp (extensionId, CLAP_EXT_LOG) == 0)
        {
            static const clap_host_log_t ext = {
                [] (const clap_host_t*, clap_log_severity, const char*) {}
            };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_THREAD_CHECK) == 0)
        {
            static const clap_host_thread_check_t ext = {
                [] (const clap_host_t*) -> bool
                {
                    auto* mm = juce::MessageManager::getInstanceWithoutCreating();
                    return mm == nullptr || mm->isThisTheMessageThread();
                },
                [] (const clap_host_t* h) -> bool
                {
                    auto* self = static_cast<ClapPluginInstance*> (h->host_data);
                    return self != nullptr && self->audioThreadId.load (std::memory_order_acquire) == std::this_thread::get_id();
                }
            };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_PARAMS) == 0)
        {
            static const clap_host_params_t ext = {
                [] (const clap_host_t* h, clap_param_rescan_flags flags)
                {
                    auto* self = static_cast<ClapPluginInstance*> (h->host_data);
                    if (self != nullptr && (flags & CLAP_PARAM_RESCAN_VALUES) != 0)
                        self->refreshAllParamValues();
                },
                [] (const clap_host_t*, clap_id, clap_param_clear_flags) {},
                [] (const clap_host_t* h)
                {
                    auto* self = static_cast<ClapPluginInstance*> (h->host_data);
                    if (self == nullptr)
                        return;
                    auto ok = self->alive;
                    juce::MessageManager::callAsync ([self, ok]
                    {
                        if (*ok && self->plugin != nullptr && self->extParams != nullptr
                            && self->extParams->flush != nullptr && ! self->processing)
                        {
                            InEventList in;
                            self->drainPendingParams (in);
                            OutEventList out (*self);
                            self->extParams->flush (self->plugin, &in.list, &out.list);
                        }
                    });
                }
            };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_LATENCY) == 0)
        {
            static const clap_host_latency_t ext = {
                [] (const clap_host_t* h)
                {
                    auto* self = static_cast<ClapPluginInstance*> (h->host_data);
                    if (self != nullptr && self->plugin != nullptr && self->extLatency != nullptr && self->extLatency->get != nullptr)
                        self->setLatencySamples ((int) self->extLatency->get (self->plugin));
                }
            };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_TAIL) == 0)
        {
            static const clap_host_tail_t ext = { [] (const clap_host_t*) {} };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_AUDIO_PORTS) == 0)
        {
            static const clap_host_audio_ports_t ext = {
                [] (const clap_host_t*, uint32_t) -> bool { return false; },
                [] (const clap_host_t*, uint32_t) {}
            };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_NOTE_PORTS) == 0)
        {
            static const clap_host_note_ports_t ext = {
                [] (const clap_host_t*) -> uint32_t { return CLAP_NOTE_DIALECT_CLAP | CLAP_NOTE_DIALECT_MIDI; },
                [] (const clap_host_t*, uint32_t) {}
            };
            return &ext;
        }
        if (std::strcmp (extensionId, CLAP_EXT_STATE) == 0)
        {
            static const clap_host_state_t ext = { [] (const clap_host_t*) {} };
            return &ext;
        }
        return nullptr;
    }

    static void CLAP_ABI hostRequestRestart (const clap_host_t*) {}
    static void CLAP_ABI hostRequestProcess (const clap_host_t*) {}
    static void CLAP_ABI hostRequestCallback (const clap_host_t* h)
    {
        auto* self = static_cast<ClapPluginInstance*> (h->host_data);
        if (self == nullptr)
            return;
        auto ok = self->alive;
        juce::MessageManager::callAsync ([self, ok]
        {
            if (*ok && self->plugin != nullptr && self->plugin->on_main_thread != nullptr)
                self->plugin->on_main_thread (self->plugin);
        });
    }

    std::shared_ptr<ClapModule> module;
    juce::PluginDescription desc;
    clap_host_t host {};
    const clap_plugin_t* plugin = nullptr;

    const clap_plugin_params_t* extParams = nullptr;
    const clap_plugin_state_t* extState = nullptr;
    const clap_plugin_latency_t* extLatency = nullptr;
    const clap_plugin_tail_t* extTail = nullptr;
    const clap_plugin_audio_ports_t* extAudioPorts = nullptr;
    const clap_plugin_note_ports_t* extNotePorts = nullptr;

    int pluginInputChannels = 0;
    int pluginOutputChannels = 2;
    bool supportsClapNotes = true;
    bool supportsMidiNotes = true;

    std::mutex lifecycleMutex;
    bool activated = false;
    bool processing = false;
    double currentSampleRate = 44100.0;
    int64_t steadyTime = 0;
    juce::AudioBuffer<float> scratchIn, scratchOut;

    std::atomic<std::thread::id> audioThreadId {};
    std::shared_ptr<std::atomic<bool>> alive = std::make_shared<std::atomic<bool>> (true);

    std::mutex pendingParamMutex;
    std::vector<PendingParam> pendingParams;
    std::map<clap_id, ClapParameter*> paramById;
};

//==============================================================================
inline void ClapParameter::setValue (float newValue)
{
    const double raw = fromNormalised (newValue);
    currentRaw.store (raw, std::memory_order_release);
    owner.queueParamChange (paramId, cookie, raw);
}

inline juce::String ClapParameter::getText (float normalisedValue, int maximumStringLength) const
{
    return owner.formatParamValue (paramId, fromNormalised (normalisedValue)).substring (0, maximumStringLength);
}

inline float ClapParameter::getValueForText (const juce::String& text) const
{
    double raw = 0.0;
    if (owner.parseParamText (paramId, text, raw))
        return toNormalised (raw);
    return toNormalised (text.getDoubleValue());
}

//==============================================================================
class ClapPluginFormat  : public juce::AudioPluginFormat
{
public:
    juce::String getName() const override { return "CLAP"; }

    void findAllTypesForFile (juce::OwnedArray<juce::PluginDescription>& results,
                              const juce::String& fileOrIdentifier) override
    {
        scanFileInProcess (fileOrIdentifier, results);
    }

    bool fileMightContainThisPluginType (const juce::String& fileOrIdentifier) override
    {
        const juce::File f (fileOrIdentifier);
        return f.existsAsFile() && f.hasFileExtension (".clap");
    }

    juce::String getNameOfPluginFromIdentifier (const juce::String& fileOrIdentifier) override
    {
        return juce::File (fileOrIdentifier).getFileNameWithoutExtension();
    }

    bool pluginNeedsRescanning (const juce::PluginDescription& d) override
    {
        return juce::File (d.fileOrIdentifier).getLastModificationTime() != d.lastFileModTime;
    }

    bool doesPluginStillExist (const juce::PluginDescription& d) override
    {
        return juce::File (d.fileOrIdentifier).existsAsFile();
    }

    bool canScanForPlugins() const override { return true; }
    bool isTrivialToScan() const override   { return false; }

    juce::StringArray searchPathsForPlugins (const juce::FileSearchPath& directoriesToSearch,
                                             bool recursive, bool) override
    {
        juce::StringArray found;
        for (int i = 0; i < directoriesToSearch.getNumPaths(); ++i)
        {
            const auto dir = directoriesToSearch[i];
            if (! dir.isDirectory())
                continue;

            const auto flags = juce::File::findFiles | juce::File::ignoreHiddenFiles;
            for (auto& f : dir.findChildFiles (flags, recursive, "*.clap"))
                found.addIfNotAlreadyThere (f.getFullPathName());
        }
        return found;
    }

    juce::FileSearchPath getDefaultLocationsToSearch() override
    {
        juce::FileSearchPath path;
        path.add (juce::File::getSpecialLocation (juce::File::userHomeDirectory).getChildFile (".clap"));
        path.add (juce::File ("/usr/lib/clap"));
        path.add (juce::File ("/usr/local/lib/clap"));
        return path;
    }

    void createPluginInstance (const juce::PluginDescription& desc,
                               double initialSampleRate, int initialBufferSize,
                               PluginCreationCallback callback) override
    {
        juce::String error;
        auto mod = ClapModule::open (desc.fileOrIdentifier, error);
        if (mod == nullptr)
        {
            callback (nullptr, error);
            return;
        }

        auto* fac = mod->factory();
        if (fac == nullptr || fac->get_plugin_count == nullptr || fac->get_plugin_descriptor == nullptr)
        {
            callback (nullptr, "CLAP plugin has no factory.");
            return;
        }

        // Resolve the exact CLAP plugin id inside the .clap file.
        std::string clapId;
        const uint32_t count = fac->get_plugin_count (fac);
        for (uint32_t i = 0; i < count; ++i)
        {
            const auto* d = fac->get_plugin_descriptor (fac, i);
            if (d == nullptr || d->id == nullptr)
                continue;
            const juce::String cid = juce::String::fromUTF8 (d->id);
            if (cid == desc.descriptiveName || clapIdHash (cid) == desc.uniqueId)
            {
                clapId = d->id;
                break;
            }
        }

        if (clapId.empty() && count > 0)
        {
            const auto* d = fac->get_plugin_descriptor (fac, 0);
            if (d != nullptr && d->id != nullptr)
                clapId = d->id;
        }

        if (clapId.empty())
        {
            callback (nullptr, "CLAP plugin id was not found in " + desc.fileOrIdentifier);
            return;
        }

        auto instance = std::make_unique<ClapPluginInstance> (std::move (mod), desc, clapId);
        if (! instance->isValid())
        {
            callback (nullptr, "CLAP plugin " + desc.name + " failed to initialize.");
            return;
        }

        instance->prepareToPlay (initialSampleRate > 0.0 ? initialSampleRate : 44100.0,
                                 initialBufferSize > 0 ? initialBufferSize : 512);
        callback (std::move (instance), {});
    }

    bool requiresUnblockedMessageThreadDuringCreation (const juce::PluginDescription&) const override
    {
        return false;
    }
};

} // namespace sona_clap
