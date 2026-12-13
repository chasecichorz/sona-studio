/*
    plugins.h: instruments, effects and their settings. Part of
    sona-studio-engine: main.cpp includes it once, inside its unnamed
    namespace, after Reply, fail() and sendLine().

    What is here:

    - Looking for plugins (VST3, VST2 and LV2, instruments and effects).
      VST3 and VST2 plugins are looked at in a second process (this same
      program, started again by Tracktion's scanner), so one that crashes
      or never answers is skipped and named, and the engine goes on.
      (VST2 is called "VST" here, as JUCE calls it; its header is FST, a
      free one: package.nix.)
    - A track's instrument: which plugin, and what it was last given (a
      Surge XT patch, one of the plugin's own programs, a whole state, a
      MIDI program for instruments that are chosen that way).
    - Effects on a track or on the whole song, in order, each of which can
      be switched off without being taken away.
    - A plugin's settings as a list: every parameter with its name and its
      value in the plugin's own words, and changing one.
    - A plugin's whole state as one line of text, for the song file.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

//==============================================================================
/* The name a song keeps for a plugin. JUCE's own identifier has the file's
   path in it, and on NixOS that path changes with every update, so a song
   would lose its instruments. An LV2 plugin's URI never changes; a VST3
   plugin is known by its name and the number made from its class id, a
   VST2 plugin by its name and its own four-letter number. */
inline bool isWindowsPlugin (const juce::PluginDescription& d);

inline juce::String pluginKey (const juce::PluginDescription& d)
{
    if (d.pluginFormatName == "LV2")
        return "LV2:" + d.fileOrIdentifier;

    // (A Windows plugin has a key of its own: the same plugin may be
    // there for Linux too, with the same name and class id.)
    return d.pluginFormatName + (isWindowsPlugin (d) ? " Windows:" : ":") + d.name + ":"
         + juce::String::toHexString (d.uniqueId);
}

/* A plugin made for Windows that yabridge makes look like a Linux one
   (the optional program "Windows plugins for Sona Studio";
   sonastudio/windows.py). yabridgectl puts the VST3 ones in
   ~/.vst3/yabridge and the VST2 ones in ~/.vst/yabridge. */
inline bool isWindowsPlugin (const juce::PluginDescription& d)
{
    return (d.pluginFormatName == "VST3" && d.fileOrIdentifier.contains ("/.vst3/yabridge/"))
        || (d.pluginFormatName == "VST" && d.fileOrIdentifier.contains ("/.vst/yabridge/"));
}

/* The formats whose plugins are programs, looked at in a second process
   (LV2 plugins are described by text files, read at once). */
inline bool scannedApart (const juce::String& format)
{
    return format == "VST3" || format == "VST" || format == "CLAP";
}

/* The name a plugin is called by. JUCE names a VST2 plugin on Linux after
   its file ("master_me-vst"); the plugin's own name ("master_me") is what
   it says it is, and is the same as its VST3 or LV2 one. */
inline juce::String plainName (const juce::PluginDescription& d)
{
    if (d.pluginFormatName == "VST" && d.descriptiveName.trim().isNotEmpty())
        return d.descriptiveName.trim();

    return d.name;
}

inline juce::var describePlugin (const juce::PluginDescription& d)
{
    auto reply = Reply().set ("id", d.createIdentifierString())
                        .set ("key", pluginKey (d))
                        .set ("name", plainName (d))
                        .set ("maker", d.manufacturerName)
                        .set ("format", d.pluginFormatName)
                        .set ("category", d.category)
                        .set ("instrument", d.isInstrument);

    if (isWindowsPlugin (d))
        reply.set ("windows", true);

    if (d.pluginFormatName == "VST")
        reply.set ("file", d.name);         // the file's name: a Windows VST2 plugin is known by it (windows.py)

    return reply.toVar();
}

inline juce::int64 hashOf (const juce::String& s)
{
    return s.isEmpty() ? 0 : (s.hashCode64() | 1);
}

//==============================================================================
/* The second process of a scan (this same program, started by Tracktion's
   scanner to look at VST3 and VST2 plugins) must never outlive what it was
   started for. JUCE only asks it to end, over the pipe between the two,
   and a process that is stuck inside a plugin never reads that: it stayed
   for ever, one more each time. So:

   - endScanProcesses() ends, by its process number, every scan process
     this engine started: its own children whose command line names a
     scan. The engine calls it when it gives up on a plugin that does not
     answer, when a scan is over, and when it quits.
   - endWithEngine() runs in the scan process itself: should the engine go
     without ending it (it crashed, or was stopped from outside), the scan
     process ends itself, even while its main thread is stuck. */
inline void endScanProcesses()
{
    const int me = (int) ::getpid();
    std::vector<int> found;

    if (auto* dir = ::opendir ("/proc"))
    {
        while (auto* entry = ::readdir (dir))
        {
            const int pid = atoi (entry->d_name);

            if (pid <= 0 || pid == me)
                continue;

            char path[64], text[4096];
            snprintf (path, sizeof (path), "/proc/%d/stat", pid);
            int parent = -1;

            if (auto* f = fopen (path, "r"))
            {
                const auto n = fread (text, 1, sizeof (text) - 1, f);
                fclose (f);
                text[n] = 0;

                // "pid (name) state parent ...": the name may have anything in it.
                if (auto* after = strrchr (text, ')'))
                {
                    char state = 0;
                    sscanf (after + 1, " %c %d", &state, &parent);
                }
            }

            if (parent != me)
                continue;

            snprintf (path, sizeof (path), "/proc/%d/cmdline", pid);

            if (auto* f = fopen (path, "r"))
            {
                const auto n = fread (text, 1, sizeof (text) - 1, f);
                fclose (f);

                for (size_t i = 0; i < n; ++i)
                    if (text[i] == 0)
                        text[i] = ' ';

                text[n] = 0;

                if (strstr (text, " --PluginScan:") != nullptr || strstr (text, " --ClapScan ") != nullptr)
                    found.push_back (pid);
            }
        }

        ::closedir (dir);
    }

    for (int pid : found)
        ::kill (pid, SIGKILL);

    // Not left behind as dead processes either (JUCE may collect them
    // first; then there is nothing here to collect).
    for (int pid : found)
        for (int i = 0; i < 40 && ::waitpid (pid, nullptr, WNOHANG) == 0; ++i)
            ::usleep (5000);
}

inline void endWithEngine (int engine)
{
    std::thread ([engine]
    {
        while ((int) ::getppid() == engine)
            ::usleep (250000);

        ::_exit (0);
    }).detach();
}

//==============================================================================
/* Some instruments (the General MIDI Synth) have no presets of their own:
   the sound is chosen with a MIDI program change. This sits in front of
   such an instrument and puts the program change at the head of the notes
   whenever the instrument may have forgotten it: when playing or rendering
   starts, after a jump, and when the program is set. */
class ProgramSender  : public te::Plugin
{
public:
    ProgramSender (te::PluginCreationInfo info) : te::Plugin (info) {}
    ~ProgramSender() override   { notifyListenersOfDeletion(); }

    static const char* getPluginName()      { return "Program sender"; }
    static inline const char* xmlTypeName = "sonaProgramSender";

    juce::String getName() const override                   { return "Program sender"; }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "Program"; }
    juce::String getSelectableDescription() override        { return "Program sender"; }
    BusLayout getBusses() const override                    { return {}; }
    void initialise (const te::PluginInitialisationInfo&) override   { pending = true; }
    void deinitialise() override                            {}
    void reset() override                                   { pending = true; }
    double getLatencySeconds() override                     { return 0.0; }
    int getNumOutputChannelsGivenInputs (int) override      { return 0; }
    void getChannelNames (juce::StringArray*, juce::StringArray*) override {}
    bool takesMidiInput() override                          { return true; }
    bool takesAudioInput() override                         { return false; }
    bool canBeAddedToClip() override                        { return false; }

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (fc.bufferForMidiMessages == nullptr || ! pending.exchange (false))
            return;

        const int p = program.load();
        const int b = bank.load();

        if (p < 0)
            return;

        auto& midi = *fc.bufferForMidiMessages;
        const int before = midi.size();

        if (b >= 0)
        {
            midi.addMidiMessage (juce::MidiMessage::controllerEvent (1, 0, (b >> 7) & 127), 0.0, source);
            midi.addMidiMessage (juce::MidiMessage::controllerEvent (1, 32, b & 127), 0.0, source);
        }

        midi.addMidiMessage (juce::MidiMessage::programChange (1, p), 0.0, source);

        // In front of the notes that start at the same moment.
        std::rotate (midi.begin(), midi.begin() + before, midi.end());
    }

    void set (int newProgram, int newBank)
    {
        program = juce::jlimit (-1, 127, newProgram);
        bank = juce::jlimit (-1, 16383, newBank);
        pending = true;
    }

    int getProgram() const  { return program.load(); }
    int getBank() const     { return bank.load(); }

private:
    std::atomic<int> program { -1 }, bank { -1 };
    std::atomic<bool> pending { true };
    te::MPESourceID source = te::createUniqueMPESourceID();

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (ProgramSender)
};

//==============================================================================
/* What a slot's instrument was last given, so it is only given again when
   it changed (a song is sent whole after every change). */
struct InstrumentState
{
    juce::String patch;             // the Surge XT patch file
    juce::String sfz;               // the SFZ file sfizz plays (a sampled instrument)
    int program = -1;               // the plugin's own program
    juce::int64 stateHash = 0;      // the whole state last given or handed out
    te::Plugin::Ptr sender;         // the ProgramSender, if a MIDI program is wanted
    juce::String failed;            // the instrument that could not be made (said once, not at every change)
    int failedWhen = -1;            // ... and after which scan; after another one it is tried again
};

/* One effect of a track or of the whole song. */
struct Effect
{
    juce::String uid, what;         // what: "builtin|reverb" or "plugin|KEY"
    te::Plugin::Ptr plugin;         // nothing if it could not be made
    juce::int64 stateHash = 0;
    int failedWhen = -1;            // after which scan it could not be made
};

struct EffectChain
{
    std::vector<Effect> effects;

    te::Plugin* find (const juce::String& uid) const
    {
        for (auto& e : effects)
            if (e.uid == uid)
                return e.plugin.get();

        return nullptr;
    }

    Effect* entry (const juce::String& uid)
    {
        for (auto& e : effects)
            if (e.uid == uid)
                return &e;

        return nullptr;
    }
};

//==============================================================================
/* One parameter of a plugin, whichever kind of plugin it is. Values are
   always 0 to 1 here (lowest to highest). */
struct Param
{
    juce::AudioProcessorParameter* outer = nullptr;     // of a VST3 or LV2 plugin
    te::AutomatableParameter* inner = nullptr;          // of one of Tracktion's own
    juce::String group;
    bool tellsDefault = true;       // false: the plugin gives 0 for every one, which says nothing

    /* What a value (0 to 1) is called, without its unit. */
    juce::String wordFor (float v) const
    {
        return (outer != nullptr ? outer->getText (v, 200) : inner->valueToString (toInner (v))).trim();
    }

    /* The next value, going up or down from "from" by at least "by", at
       which the setting is called something else. Many plugins say a
       setting moves smoothly when it has only a few places (a switch, a
       kind of wave): a small step would then change nothing that can be
       heard or read, press after press. */
    float nextThatDiffers (float from, float by) const
    {
        const auto now = wordFor (from);
        const float sign = by < 0 ? -1.0f : 1.0f;

        for (float v = from + by; v > -0.0001f && v < 1.0001f; v += sign * 0.01f)
        {
            const float clipped = juce::jlimit (0.0f, 1.0f, v);

            if (wordFor (clipped) != now)
                return clipped;
        }

        return sign > 0 ? 1.0f : 0.0f;
    }

    juce::String name() const
    {
        return outer != nullptr ? outer->getName (200) : inner->getParameterName();
    }

    /* What the plugin itself calls the setting, which stays the same from
       one run to the next (its name and its place in the list may not):
       a MIDI knob is tied to a setting by this (controls.h). */
    juce::String id() const
    {
        if (outer == nullptr)
            return inner->paramID;

        if (auto* hosted = dynamic_cast<juce::HostedAudioProcessorParameter*> (outer))
            return hosted->getParameterID();

        return "#" + juce::String (outer->getParameterIndex());
    }

    float value() const
    {
        return juce::jlimit (0.0f, 1.0f, outer != nullptr ? outer->getValue() : inner->getCurrentNormalisedValue());
    }

    /* The value in the plugin's own words, with its unit. */
    juce::String text() const
    {
        juce::String t, label;

        if (outer != nullptr)
        {
            t = outer->getCurrentValueAsText().trim();
            label = outer->getLabel().trim();
        }
        else
        {
            t = inner->getCurrentValueAsString().trim();
            label = inner->getLabel().trim();
        }

        if (label.isNotEmpty() && ! t.endsWithIgnoreCase (label))
            t << " " << label;

        return t;
    }

    /* How many places it can be in; 0 when it moves smoothly. */
    int steps() const
    {
        if (outer != nullptr)
        {
            if (outer->isBoolean())
                return 2;

            const int n = outer->getNumSteps();
            return (outer->isDiscrete() && n >= 2 && n <= 4096) ? n : 0;
        }

        const int n = inner->getNumberOfStates();
        return (inner->isDiscrete() && n >= 2 && n <= 4096) ? n : 0;
    }

    /* The value it starts at, or -1 if the plugin does not say. */
    float standard() const
    {
        if (! tellsDefault)
            return -1.0f;

        if (outer != nullptr)
            return juce::jlimit (0.0f, 1.0f, outer->getDefaultValue());

        if (auto d = inner->getDefaultValue())
        {
            const auto range = inner->getValueRange();

            if (range.getLength() > 0)
                return juce::jlimit (0.0f, 1.0f, inner->valueRange.convertTo0to1 (
                                                     juce::jlimit (range.getStart(), range.getEnd(), *d)));
        }

        return -1.0f;
    }

    void set (float v)
    {
        v = juce::jlimit (0.0f, 1.0f, v);

        if (outer != nullptr)
            outer->setValueNotifyingHost (v);
        else
            inner->setNormalisedParameter (v, juce::sendNotification);
    }

    /* What a typed value means, 0 to 1; -1 if it can't be understood. */
    float fromText (const juce::String& typed) const
    {
        const auto s = typed.trim();

        if (s.isEmpty())
            return -1.0f;

        // One of the places it can be in, by name ("Saw", "On").
        const int n = steps();

        if (n >= 2)
        {
            int startsWith = -1;

            for (int i = 0; i < n; ++i)
            {
                const float v = float (i) / float (n - 1);
                const auto word = wordFor (v);

                if (word.equalsIgnoreCase (s))
                    return v;

                if (startsWith < 0 && word.startsWithIgnoreCase (s))
                    startsWith = i;
            }

            if (startsWith >= 0)
                return float (startsWith) / float (n - 1);
        }

        if (s.endsWithChar ('%') && s.containsAnyOf ("0123456789"))
            return juce::jlimit (0.0f, 1.0f, (float) s.upToLastOccurrenceOf ("%", false, false).getDoubleValue() / 100.0f);

        if (! s.containsAnyOf ("0123456789"))
            return -1.0f;

        if (outer != nullptr)
            return juce::jlimit (0.0f, 1.0f, outer->getValueForText (s));

        const auto range = inner->getValueRange();

        if (range.getLength() <= 0)
            return -1.0f;

        return juce::jlimit (0.0f, 1.0f, inner->valueRange.convertTo0to1 (
                                             juce::jlimit (range.getStart(), range.getEnd(), inner->stringToValue (s))));
    }

private:
    float toInner (float v) const
    {
        // (By the parameter's own range, which may be skewed: frequencies
        // of Sona Studio's own effects, effects.h.)
        return inner->valueRange.convertFrom0to1 (juce::jlimit (0.0f, 1.0f, v));
    }
};

//==============================================================================
class Plugins
{
public:
    Plugins (te::Engine& e, te::Edit& ed)  : engine (e), edit (ed)
    {
        auto& pm = engine.getPluginManager();
        pm.pluginFormatManager.addFormat (std::make_unique<sona_clap::ClapPluginFormat>());
        pm.createBuiltInType<te::ExternalPlugin>();
        pm.createBuiltInType<ProgramSender>();
        pm.createBuiltInType<GuardedPlugin>();      // guard.h: every VST3, VST2, LV2 and CLAP plugin is one
        pm.setUsesSeparateProcessForScanning (true);
        pm.setNumberOfThreadsForScanning (1);

        scanTimeoutMs = juce::jlimit (1, 600, juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_SCAN_TIMEOUT", "40")
                                                  .getIntValue()) * 1000;
    }

    ~Plugins()
    {
        finishScan (false);
    }

    //==============================================================================
    // Looking for plugins

    /* {"fresh": true} also tries again the plugins that failed before.
       {"background": true} answers at once and sends an event
       {"event": "scanned", ...} when it is done; otherwise the answer
       waits for the end. */
    juce::var scan (const juce::var& msg)
    {
        const bool background = static_cast<bool> (msg.getProperty ("background", false));

        if (job == nullptr)
            startScan (static_cast<bool> (msg.getProperty ("fresh", false)));

        if (background && job != nullptr)
        {
            // The event comes from tick(), also when there was nothing
            // new to look at and it is over already.
            job->tellWhenDone = true;
            return Reply().set ("ok", true).set ("scanning", true).toVar();
        }

        waitForScan();
        return listing().set ("ok", true).set ("searched", lastSearched).toVar();
    }

    /* Called often from the main loop: ends a scan that has finished. */
    void tick()
    {
        if (job != nullptr && job->done)
        {
            const bool tell = job->tellWhenDone;
            finishScan (true);

            if (tell)
                sendLine (listing().set ("event", "scanned").toVar());
        }
    }

    bool scanning() const       { return job != nullptr; }

    /* Whether the lists of plugins mean nothing yet, because nothing was
       looked for in this run and either no plugin is known at all (a new
       account: the list that is kept between runs is empty), or a VST3
       or VST2 plugin that was known is no longer where it was (after an
       update every plugin has moved, on NixOS). Whoever wants the lists
       then asks for a look first ("scan"). True too while that first look
       is going on. */
    bool unlooked() const
    {
        if (scanned)
            return false;

        if (job != nullptr)
            return true;

        const auto known = engine.getPluginManager().knownPluginList.getTypes();

        for (auto& d : known)
            if (scannedApart (d.pluginFormatName) && ! juce::File (d.fileOrIdentifier).exists())
                return true;

        return known.isEmpty() || foldersChanged();
    }

    /* What is in the folders plugins are looked in: each folder, and the
       names of what is in it. An update that brings new instruments (on
       NixOS: new folders in SONA_STUDIO_PLUGIN_PATH) changes it, while the
       plugins already known may all still be where they were (an older
       copy of Surge XT stays on the computer until it is cleaned away).
       Kept with the list of plugins after each look. */
    juce::String folderPrint() const
    {
        juce::StringArray lines;

        for (auto* format : engine.getPluginManager().pluginFormatManager.getFormats())
        {
            if (format->getName() != "LV2" && ! scannedApart (format->getName()))
                continue;

            auto path = searchPathFor (*format);

            for (int i = 0; i < path.getNumPaths(); ++i)
            {
                juce::StringArray names;

                for (const auto& entry : juce::RangedDirectoryIterator (path[i], false, "*",
                                                                        juce::File::findFilesAndDirectories))
                    names.add (entry.getFile().getFileName());

                names.sort (false);
                lines.add (format->getName() + " " + path[i].getFullPathName() + ": " + names.joinIntoString ("|"));
            }
        }

        return juce::String::toHexString (lines.joinIntoString ("\n").hashCode64());
    }

    /* Whether the folders are not what they were at the last look (or the
       list was kept by a version that did not note them). Worked out once
       in a run: the folders do not change while it runs. */
    bool foldersChanged() const
    {
        if (folderCheck == 0)
        {
            const auto xml = engine.getPropertyStorage().getXmlProperty (te::SettingID::knownPluginList);
            const auto kept = xml != nullptr ? xml->getStringAttribute ("sonaFolders") : juce::String();
            folderCheck = kept == folderPrint() ? 1 : 2;
        }

        return folderCheck == 2;
    }

    void waitForScan()
    {
        while (job != nullptr && ! job->done)
            juce::MessageManager::getInstance()->runDispatchLoopUntil (20);

        if (job != nullptr)
            finishScan (true);
    }

    /* Everything known: instruments, effects, Tracktion's own effects, what
       failed (by name), and what the last scan found that was new. */
    static int formatRank (const juce::PluginDescription& p)
    {
        if (isWindowsPlugin (p))
            return p.pluginFormatName == "VST3" ? 1 : 0;

        return p.pluginFormatName == "VST3" ? 5
             : (p.pluginFormatName == "CLAP" ? 4
             : (p.pluginFormatName == "LV2" ? 3 : 2));
    }

    Reply listing()
    {
        juce::Array<juce::var> instruments, effects, failed, fresh;
        auto types = engine.getPluginManager().knownPluginList.getTypes();
        std::stable_sort (types.begin(), types.end(), [] (const juce::PluginDescription& a, const juce::PluginDescription& b)
        {
            const int cmp = plainName (a).compareIgnoreCase (plainName (b));
            if (cmp != 0)
                return cmp < 0;
            return formatRank (a) > formatRank (b);
        });

        for (auto& d : types)
            (d.isInstrument ? instruments : effects).add (describePlugin (d));

        for (auto& f : lastFailed)
            failed.add (f);

        for (auto& f : lastNew)
            fresh.add (f);

        return Reply().set ("instruments", instruments).set ("effects", effects)
                      .set ("failed", failed).set ("new", fresh);
    }

    /* The plugin a song means: by its key, by JUCE's identifier, or by
       name (VST3 before LV2 before VST2, and one made for Linux before the
       same one made for Windows). Looks for plugins once if none is known. */
    std::unique_ptr<juce::PluginDescription> find (const juce::String& name)
    {
        for (int attempt = 0; attempt < 2; ++attempt)
        {
            std::unique_ptr<juce::PluginDescription> found;

            for (auto& d : engine.getPluginManager().knownPluginList.getTypes())
            {
                if (pluginKey (d) == name || d.createIdentifierString() == name)
                    return std::make_unique<juce::PluginDescription> (d);

                const auto rank = [] (const juce::PluginDescription& p)
                {
                    if (isWindowsPlugin (p))
                        return p.pluginFormatName == "VST3" ? 1 : 0;

                    return p.pluginFormatName == "VST3" ? 5
                         : (p.pluginFormatName == "CLAP" ? 4
                         : (p.pluginFormatName == "LV2" ? 3 : 2));
                };

                if (d.name == name || plainName (d) == name)
                    if (found == nullptr || rank (d) > rank (*found))
                        found = std::make_unique<juce::PluginDescription> (d);
            }

            if (found != nullptr || scanned)
                return found;

            if (job == nullptr)
                startScan (false);

            waitForScan();
        }

        return {};
    }

    //==============================================================================
    // Instruments

    /* What makes a sound need another instrument (not: which patch,
       program or state it has; those are given to the one that is there). */
    static juce::String identityOf (const juce::var& sound)
    {
        const auto kind = sound["kind"].toString();

        if (kind == "plugin")   return "plugin|" + sound["plugin"].toString();
        if (kind == "sampler")  return "sampler|" + juce::JSON::toString (sound, true);
        if (kind == "audio")    return "audio";
        return "synth";
    }

    /* Makes the track's instrument what the sound asks for. Sounds:

         {"kind": "plugin", "plugin": KEY or name,
          "patch": "/path/to.fxp"     a Surge XT patch, or a .vstpreset
                                      for any VST3 plugin
          "sfz": "/path/to.sfz"       the file sfizz plays (also after a state)
          "program": 3                one of the plugin's own programs
          "program_name": "..."       its name, which counts if the number
                                      now names another
          "state": "..."              its whole state (see stateOf), which
                                      then counts instead of patch and program
          "midi_program": 0-127, "midi_bank": 0-16383
                                      sent to it as MIDI before it plays}
         {"kind": "sampler", "samples": [{"path", "note", "gain_db"}, ...]}
         {"kind": "synth"}            Tracktion's own, when nothing better
         {"kind": "audio"}            no instrument: recorded loops

       Returns a problem in plain words, or nothing. */
    juce::String ensureInstrument (te::AudioTrack& track, te::Plugin::Ptr& instrument, juce::String& soundKey,
                                   InstrumentState& given, const juce::var& sound)
    {
        const auto identity = identityOf (sound);
        const auto kind = sound["kind"].toString();
        juce::String problem;

        if (identity != soundKey)
        {
            // One that could not be made is not tried at every change of
            // the song (and said again each time): only when plugins were
            // looked for anew.
            if (given.failed == identity && given.failedWhen == scans)
                return {};

            removeInstrument (instrument, given);
            soundKey = {};
            problem = createInstrument (track, instrument, sound);

            if (problem.isNotEmpty())
            {
                given.failed = identity;
                given.failedWhen = scans;
                return problem;
            }

            soundKey = identity;
        }

        if (kind != "plugin" || instrument == nullptr)
            return {};

        // What the instrument is to be given: its whole state if there
        // is one, else a patch file or one of its own programs.
        const auto state = sound.getProperty ("state", juce::String()).toString();
        const auto patch = sound.getProperty ("patch", juce::String()).toString();
        const int program = sound.hasProperty ("program") ? static_cast<int> (sound["program"]) : -1;
        const auto sfz = sound.getProperty ("sfz", juce::String()).toString();
        const bool hadSomething = given.stateHash != 0 || given.patch.isNotEmpty() || given.program >= 0
                                   || given.sfz.isNotEmpty();
        const bool isNew = state.isNotEmpty() ? (hashOf (state) != given.stateHash || sfz != given.sfz)
                                              : (given.stateHash != 0 || patch != given.patch || program != given.program
                                                 || sfz != given.sfz);

        if (isNew)
        {
            // Never on top of what it was given before: a plugin does not
            // always let go of all of that (Surge XT, given a second patch,
            // came out about 2 dB louder than given that patch alone, and
            // a song must sound the same when it is opened again). So it
            // is made anew first; that takes a fraction of a second.
            if (hadSomething)
            {
                removeInstrument (instrument, given);
                soundKey = {};
                problem = createInstrument (track, instrument, sound);

                if (problem.isNotEmpty())
                    return problem;

                soundKey = identity;
            }

            if (state.isNotEmpty())
            {
                if (! applyState (*instrument, state))
                    problem = "The settings of " + instrument->getName() + " in this song could not be read, so it sounds as it comes.";

                given.stateHash = hashOf (state);
            }
            else
            {
                if (patch.isNotEmpty())
                    problem = applyPatch (*instrument, juce::File (patch));

                if (program >= 0)
                    if (auto* ext = dynamic_cast<te::ExternalPlugin*> (instrument.get()))
                    {
                        const guard::Scope scope (*instrument, "state");     // guard.h
                        int chosen = program;

                        // The program's name, when the song has it: a plugin
                        // whose programs are its LV2 presets (ZynAddSubFX)
                        // may list them in another order after an update, and
                        // the song is to keep its sound, not its number.
                        const auto wanted = sound.getProperty ("program_name", juce::String()).toString().trim();

                        if (wanted.isNotEmpty() && (chosen >= ext->getNumPrograms()
                                                     || ext->getProgramName (chosen).trim() != wanted))
                            for (int i = 0; i < ext->getNumPrograms(); ++i)
                                if (ext->getProgramName (i).trim() == wanted)
                                {
                                    chosen = i;
                                    break;
                                }

                        if (chosen < ext->getNumPrograms())
                            ext->setCurrentProgram (chosen, true);
                    }

                given.patch = patch;
                given.program = program;
            }

            // A sampled instrument: the SFZ file sfizz is to play. After a
            // whole state too, which has a file in it as well: the one
            // named here is where the instrument is on this computer.
            if (sfz.isNotEmpty())
            {
                const auto why = applySfz (*instrument, juce::File (sfz));

                if (problem.isEmpty())
                    problem = why;
            }

            given.sfz = sfz;
        }

        // A MIDI program, for instruments that are chosen that way.
        if (sound.hasProperty ("midi_program"))
        {
            const int midiProgram = juce::jlimit (0, 127, static_cast<int> (sound["midi_program"]));
            const int midiBank = sound.hasProperty ("midi_bank") ? static_cast<int> (sound["midi_bank"]) : -1;

            if (given.sender == nullptr)
            {
                given.sender = edit.getPluginCache().createNewPlugin (ProgramSender::xmlTypeName, {});

                if (given.sender != nullptr)
                    track.pluginList.insertPlugin (given.sender, juce::jmax (0, track.pluginList.indexOf (instrument.get())), nullptr);
            }

            if (auto* sender = dynamic_cast<ProgramSender*> (given.sender.get()))
                if (sender->getProgram() != midiProgram || sender->getBank() != midiBank)
                    sender->set (midiProgram, midiBank);
        }
        else if (given.sender != nullptr)
        {
            given.sender->deleteFromParent();
            given.sender = nullptr;
        }

        return problem;
    }

    void removeInstrument (te::Plugin::Ptr& instrument, InstrumentState& given)
    {
        if (instrument != nullptr)
        {
            forget (instrument.get());
            instrument->deleteFromParent();
            instrument = nullptr;
        }

        if (given.sender != nullptr)
            given.sender->deleteFromParent();

        given = {};
    }

    //==============================================================================
    // Effects

    /* Makes the effects of a track (after its instrument) or of the whole
       song what "specs" says, in that order:

         [{"uid": "e3", "kind": "builtin", "type": "reverb", "on": true,
           "state": "..."},
          {"uid": "e4", "kind": "plugin", "plugin": KEY, "on": false}]

       An effect that is already there (same uid, same kind of effect) is
       kept as it is, playing; only what changed is touched. */
    void setEffects (te::PluginList& list, te::Plugin* after, EffectChain& chain, const juce::var& specs,
                     juce::StringArray& problems)
    {
        juce::StringArray wanted;
        const auto* array = specs.getArray();

        if (array != nullptr)
            for (auto& s : *array)
                wanted.add (s["uid"].toString() + "\n" + whatOf (s));

        // Those no longer wanted (or wanted as another effect) go.
        for (auto it = chain.effects.begin(); it != chain.effects.end();)
        {
            if (wanted.contains (it->uid + "\n" + it->what))
            {
                ++it;
                continue;
            }

            if (it->plugin != nullptr)
            {
                forget (it->plugin.get());
                it->plugin->deleteFromParent();
            }

            it = chain.effects.erase (it);
        }

        if (array == nullptr)
            return;

        std::vector<Effect> ordered;
        int place = after != nullptr ? list.indexOf (after) + 1 : 0;

        for (auto& s : *array)
        {
            const auto uid = s["uid"].toString();

            if (uid.isEmpty())
                continue;

            Effect effect;

            if (auto* had = chain.entry (uid))
                effect = *had;

            // New, or one that could not be made before plugins were
            // looked for again.
            if (effect.uid.isEmpty() || (effect.plugin == nullptr && effect.failedWhen != scans))
            {
                effect.uid = uid;
                effect.what = whatOf (s);
                juce::String problem;
                effect.plugin = createEffect (list, s, problem);
                effect.failedWhen = scans;

                if (problem.isNotEmpty())
                    problems.add (problem);
            }

            if (effect.plugin != nullptr)
            {
                // Its place in the row.
                if (list.indexOf (effect.plugin.get()) != place)
                {
                    effect.plugin->removeFromParent();
                    list.insertPlugin (effect.plugin, place, nullptr);
                }

                ++place;

                const bool on = static_cast<bool> (s.getProperty ("on", true));

                if (effect.plugin->isEnabled() != on)
                    effect.plugin->setEnabled (on);

                const auto state = s.getProperty ("state", juce::String()).toString();
                // effects.h: a channel strip's settings count as its state
                // until it has one of its own.
                const auto kept = state.isNotEmpty() || ! s.hasProperty ("settings")
                                      ? state : "settings:" + juce::JSON::toString (s["settings"], true);

                if (hashOf (kept) != effect.stateHash)
                {
                    // Other settings than it has: on a new one, if it was
                    // given some before (see ensureInstrument).
                    if (effect.stateHash != 0)
                    {
                        const int index = list.indexOf (effect.plugin.get());
                        forget (effect.plugin.get());
                        effect.plugin->deleteFromParent();
                        juce::String problem;
                        effect.plugin = createEffect (list, s, problem);

                        if (effect.plugin != nullptr)
                        {
                            if (list.indexOf (effect.plugin.get()) != index)
                            {
                                effect.plugin->removeFromParent();
                                list.insertPlugin (effect.plugin, index, nullptr);
                            }

                            effect.plugin->setEnabled (on);
                        }
                    }

                    if (effect.plugin != nullptr && state.isNotEmpty() && ! applyState (*effect.plugin, state))
                        problems.add ("The settings of the effect " + effect.plugin->getName()
                                      + " in this song could not be read, so it is as it comes.");

                    effect.stateHash = hashOf (kept);
                }
            }

            ordered.push_back (effect);
        }

        chain.effects = std::move (ordered);
    }

    void clearEffects (EffectChain& chain)
    {
        for (auto& e : chain.effects)
            if (e.plugin != nullptr)
            {
                forget (e.plugin.get());
                e.plugin->deleteFromParent();
            }

        chain.effects.clear();
    }

    /* Tracktion's own effects that Sona Studio offers. */
    static juce::Array<juce::var> builtInEffects()
    {
        juce::Array<juce::var> list;

        for (auto* type : { te::ReverbPlugin::xmlTypeName, te::DelayPlugin::xmlTypeName, te::EqualiserPlugin::xmlTypeName,
                            te::CompressorPlugin::xmlTypeName, te::ChorusPlugin::xmlTypeName, te::PhaserPlugin::xmlTypeName,
                            te::LowPassPlugin::xmlTypeName,
                            pan::AutoPan::xmlTypeName,          // pan.h: Sona Studio's own
                            touchfx::TouchEffects::xmlTypeName })     // touchfx.h: Sona Studio's own
            list.add (juce::String (type));

        for (auto* type : fx::types())                      // effects.h: Sona Studio's own
            list.add (juce::String (type));

        return list;
    }

    //==============================================================================
    // A plugin's settings

    /* {"params": [{"n", "name", "group", "text", "value" (0 to 1),
       "default" (0 to 1, or -1), "steps" (0: it moves smoothly)}]}. */
    juce::var params (te::Plugin& plugin)
    {
        const guard::Scope scope (plugin, "settings");      // guard.h
        auto list = paramsOf (plugin);
        juce::Array<juce::var> out;
        auto& seen = snapshots[&plugin];
        seen.clear();

        for (int i = 0; i < (int) list.size(); ++i)
        {
            auto& p = list[(size_t) i];
            const auto name = p.name();
            const auto text = p.text();
            seen.push_back (name + "\n" + text);
            out.add (Reply().set ("n", i).set ("name", name).set ("group", p.group).set ("text", text)
                            .set ("value", p.value()).set ("default", p.standard()).set ("steps", p.steps())
                            .set ("id", p.id()).toVar());      // "id": see Param::id
        }

        return Reply().set ("ok", true).set ("name", plugin.getName()).set ("params", out).toVar();
    }

    /* Changes one setting: {"n": 12} and one of
         "value": 0 to 1
         "text": "440 Hz" or "Saw" or "50%"    what was typed
         "step": 1, -1 (a little), 10, -10 (more)
         "to": "lowest", "highest", "default".
       The answer has its new "text" and "value", "changed", and "others":
       the other settings whose name or value changed with it. */
    juce::var setParam (te::Plugin& plugin, const juce::var& msg)
    {
        const guard::Scope scope (plugin, "settings");      // guard.h
        auto list = paramsOf (plugin);
        const int n = static_cast<int> (msg.getProperty ("n", -1));

        if (n < 0 || n >= (int) list.size())
            return fail ("There is no such setting.");

        auto& p = list[(size_t) n];
        const float before = p.value();
        const auto textBefore = p.text();
        float v = before;
        const int steps = p.steps();

        if (msg.hasProperty ("value"))
        {
            v = static_cast<float> (static_cast<double> (msg["value"]));
        }
        else if (msg.hasProperty ("text"))
        {
            v = p.fromText (msg["text"].toString());

            if (v < 0.0f)
                return Reply().set ("ok", true).set ("n", n).set ("understood", false).set ("changed", false)
                              .set ("text", textBefore).set ("value", before).toVar();
        }
        else if (msg.hasProperty ("step"))
        {
            const int step = static_cast<int> (msg["step"]);
            const bool big = std::abs (step) >= 10;
            const int sign = step < 0 ? -1 : 1;

            if (steps >= 2)
            {
                const int now = juce::roundToInt (before * float (steps - 1));
                const int by = big ? juce::jmax (2, steps / 10) : 1;
                v = float (juce::jlimit (0, steps - 1, now + sign * by)) / float (steps - 1);
            }
            else
            {
                v = p.nextThatDiffers (before, float (sign) * (big ? 0.1f : 0.01f));
            }
        }
        else if (msg.hasProperty ("to"))
        {
            const auto to = msg["to"].toString();

            if (to == "lowest")         v = 0.0f;
            else if (to == "highest")   v = 1.0f;
            else if (to == "default")
            {
                v = p.standard();

                if (v < 0.0f)
                    return Reply().set ("ok", true).set ("n", n).set ("no_default", true).set ("changed", false)
                                  .set ("text", textBefore).set ("value", before).toVar();
            }
        }

        v = juce::jlimit (0.0f, 1.0f, v);

        if (v != before)
            p.set (v);

        // Some plugins take a moment (or a turn of the message loop) to
        // say what the new value is called.
        juce::MessageManager::getInstance()->runDispatchLoopUntil (5);

        juce::Array<juce::var> others;
        auto& seen = snapshots[&plugin];
        auto again = paramsOf (plugin);

        if (seen.size() == again.size())
        {
            for (int i = 0; i < (int) again.size() && others.size() < 200; ++i)
            {
                const auto now = again[(size_t) i].name() + "\n" + again[(size_t) i].text();

                if (now != seen[(size_t) i])
                {
                    seen[(size_t) i] = now;

                    if (i != n)
                        others.add (Reply().set ("n", i).set ("name", again[(size_t) i].name())
                                           .set ("text", again[(size_t) i].text())
                                           .set ("value", again[(size_t) i].value()).toVar());
                }
            }
        }

        const auto text = n < (int) again.size() ? again[(size_t) n].text() : p.text();
        const float after = n < (int) again.size() ? again[(size_t) n].value() : p.value();

        return Reply().set ("ok", true).set ("n", n).set ("text", text).set ("value", after)
                      .set ("changed", text != textBefore || std::abs (after - before) > 1.0e-6f)
                      .set ("understood", true).set ("others", others).toVar();
    }

    /* The plugin's own programs (presets), if it has more than one. */
    juce::var programs (te::Plugin& plugin)
    {
        const guard::Scope scope (plugin, "settings");      // guard.h
        juce::Array<juce::var> list;

        if (auto* ext = dynamic_cast<te::ExternalPlugin*> (&plugin))
        {
            const int n = ext->getNumPrograms();

            if (n > 1)
                for (int i = 0; i < juce::jmin (n, 4096); ++i)
                {
                    auto name = ext->getProgramName (i).trim();
                    list.add (Reply().set ("n", i).set ("name", name.isEmpty() ? "Program " + juce::String (i + 1) : name).toVar());
                }
        }

        return Reply().set ("ok", true).set ("name", plugin.getName()).set ("programs", list).toVar();
    }

    //==============================================================================
    // A plugin's whole state, as one line of text for the song file.
    //   "x1:PROGRAM:BASE64"   a VST3 or LV2 plugin: its own state, as it
    //                         gives it, and its program (-1: none)
    //   "t1:XML"              one of Tracktion's own: its settings

    juce::String stateOf (te::Plugin& plugin)
    {
        const guard::Scope scope (plugin, "state");         // guard.h

        if (auto* ext = dynamic_cast<te::ExternalPlugin*> (&plugin))
        {
            if (auto* pi = ext->getAudioPluginInstance())
            {
                juce::MemoryBlock chunk;
                pi->suspendProcessing (true);
                pi->getStateInformation (chunk);
                pi->suspendProcessing (false);
                return "x1:" + juce::String (pi->getNumPrograms() > 1 ? pi->getCurrentProgram() : -1) + ":"
                     + chunk.toBase64Encoding();
            }

            return {};
        }

        plugin.flushPluginStateToValueTree();
        return "t1:" + plugin.state.toXmlString (juce::XmlElement::TextFormat().singleLine().withoutHeader());
    }

    bool applyState (te::Plugin& plugin, const juce::String& state)
    {
        const guard::Scope scope (plugin, "state");         // guard.h

        if (state.startsWith ("x1:"))
        {
            auto* ext = dynamic_cast<te::ExternalPlugin*> (&plugin);
            auto* pi = ext != nullptr ? ext->getAudioPluginInstance() : nullptr;

            if (pi == nullptr)
                return false;

            const auto rest = state.substring (3);
            const int program = rest.upToFirstOccurrenceOf (":", false, false).getIntValue();
            juce::MemoryBlock chunk;

            if (! chunk.fromBase64Encoding (rest.fromFirstOccurrenceOf (":", false, false)) || chunk.getSize() == 0)
                return false;

            if (program >= 0 && program < pi->getNumPrograms())
                ext->setCurrentProgram (program, false);

            pi->setStateInformation (chunk.getData(), (int) chunk.getSize());
            return true;
        }

        if (state.startsWith ("t1:") && dynamic_cast<te::ExternalPlugin*> (&plugin) == nullptr)
        {
            auto tree = juce::ValueTree::fromXml (state.substring (3));

            if (! tree.isValid() || tree["type"].toString() != plugin.state["type"].toString())
                return false;

            static const juce::StringArray kept { "id", "type", "enabled" };

            for (int i = 0; i < tree.getNumProperties(); ++i)
            {
                const auto name = tree.getPropertyName (i);

                if (! kept.contains (name.toString()))
                    plugin.state.setProperty (name, tree[name], nullptr);
            }

            for (auto* p : plugin.getAutomatableParameters())
                p->updateFromAttachedValue();

            return true;
        }

        return false;
    }

    /* A plugin is about to go: nothing here may point to it any more. */
    void forget (te::Plugin* plugin)
    {
        snapshots.erase (plugin);

        if (onForget != nullptr)
            onForget (plugin);      // controls.h: knobs that turn its settings
    }

    /* For controls.h: the setting of a plugin with that id (Param::id),
       and its place in the list that "params" gives. */
    bool findParam (te::Plugin& plugin, const juce::String& id, Param& found, int& n)
    {
        const guard::Scope scope (plugin, "settings");      // guard.h
        auto list = paramsOf (plugin);

        for (int i = 0; i < (int) list.size(); ++i)
        {
            if (list[(size_t) i].id() == id)
            {
                found = list[(size_t) i];
                n = i;
                return true;
            }
        }

        return false;
    }

    /* An instrument that has its own switch for MPE (Vitalium: "MPE
       Enabled", and its "Pitch Bend Range", which MPE wants at 48
       semitones) is set for MPE, or back (the bend range to 2, as it
       comes). True if it had them. Instruments that take MPE's own
       message (Surge XT) need nothing here. */
    bool setMpeSettings (te::Plugin& plugin, bool on)
    {
        const guard::Scope scope (plugin, "settings");      // guard.h
        bool had = false;

        for (auto& p : paramsOf (plugin))
        {
            const auto name = p.name();

            if (name == "MPE Enabled")
            {
                p.set (on ? 1.0f : 0.0f);
                had = true;
            }
            else if (name == "Pitch Bend Range")
            {
                const juce::String want = on ? "48" : "2";

                for (int i = 0; i <= 480; ++i)
                {
                    const float v = (float) i / 480.0f;

                    if (p.wordFor (v).upToFirstOccurrenceOf (" ", false, false) == want)
                    {
                        p.set (v);
                        break;
                    }
                }

                had = true;
            }
        }

        return had;
    }

    std::function<void (te::Plugin*)> onForget;

private:
    te::Engine& engine;
    te::Edit& edit;
    bool scanned = false;
    bool lv2Read = false;           // the LV2 folders were read in this run (see loadExternal)
    mutable int folderCheck = 0;    // foldersChanged: 0 not worked out yet, 1 the same, 2 changed
    int scans = 0;                  // how many times plugins were looked for
    int scanTimeoutMs = 40000;
    juce::Array<juce::var> lastSearched;
    juce::StringArray lastFailed, lastNew;
    std::map<te::Plugin*, std::vector<juce::String>> snapshots;    // names and values last told, by plugin

    //==============================================================================
    static juce::StringArray splitPaths (const juce::String& s)
    {
        juce::StringArray a;
        a.addTokens (s, ":", {});
        a.removeEmptyStrings();
        return a;
    }

    /* Where plugins are looked for. On NixOS they are not in /usr/lib, so
       besides the usual places and VST3_PATH, LV2_PATH, VST_PATH and
       LXVST_PATH, every folder in SONA_STUDIO_PLUGIN_PATH and the usual Nix
       profiles is looked in for lib/vst3, lib/lv2, or lib/vst and
       lib/lxvst (VST2: both names are used for Linux VST2 plugins). */
    static juce::FileSearchPath searchPathFor (juce::AudioPluginFormat& format)
    {
        const auto name = format.getName();
        const bool vst2 = name == "VST";
        const bool clap = name == "CLAP";
        const juce::StringArray subs = name == "VST3" ? juce::StringArray ("lib/vst3")
                                     : clap ? juce::StringArray ("lib/clap")
                                     : vst2 ? juce::StringArray ("lib/vst", "lib/lxvst")
                                            : juce::StringArray ("lib/lv2");
        const juce::StringArray vars = name == "VST3" ? juce::StringArray ("VST3_PATH")
                                     : clap ? juce::StringArray ("CLAP_PATH")
                                     : vst2 ? juce::StringArray ("VST_PATH", "LXVST_PATH")
                                            : juce::StringArray ("LV2_PATH");
        auto path = format.getDefaultLocationsToSearch();
        const auto home = juce::File::getSpecialLocation (juce::File::userHomeDirectory);

        if (vst2)
            path.addIfNotAlreadyThere (home.getChildFile (".lxvst"));

        for (auto& var : vars)
            for (auto& p : splitPaths (juce::SystemStats::getEnvironmentVariable (var, {})))
                path.addIfNotAlreadyThere (juce::File (p));

        juce::StringArray prefixes = splitPaths (juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_PLUGIN_PATH", {}));
        const auto user = juce::SystemStats::getLogonName();
        prefixes.add (home.getChildFile (".nix-profile").getFullPathName());
        prefixes.add ("/etc/profiles/per-user/" + user);
        prefixes.add ("/run/current-system/sw");

        for (auto& prefix : prefixes)
            for (auto& sub : subs)
            {
                auto dir = juce::File (prefix).getChildFile (sub);

                if (dir.isDirectory())
                    path.addIfNotAlreadyThere (dir);
            }

        path.removeNonExistentPaths();
        return path;
    }

    /* A scan that is going on. LV2 plugins are described by text files,
       which are read here and now; VST3 and VST2 plugins are programs that
       must be loaded to be asked what they are, which Tracktion's scanner does in
       a second process, from a thread of ours, one plugin at a time. A
       watchdog gives each plugin so many seconds: then the second process
       is stopped, the plugin is noted as failed, and the rest goes on. */
    struct Job
    {
        std::thread worker, watchdog;
        std::atomic<bool> done { false }, hung { false };
        std::atomic<juce::int64> began { 0 };       // when the plugin being looked at was begun (ms), 0: none
        bool tellWhenDone = false;
        juce::StringArray files;                    // VST3 and VST2 files to look at
        juce::Array<juce::AudioPluginFormat*> formats;  // ... and the format of each
        juce::StringArray failed;                   // names; the worker's until done
        juce::StringArray knownBefore;
    };

    std::unique_ptr<Job> job;

    /* "Surge XT" for ".../lib/vst3/Surge XT.vst3". */
    static juce::String nameOfFile (const juce::String& file)
    {
        return juce::File (file).getFileNameWithoutExtension();
    }

    juce::AudioPluginFormat* formatNamed (const juce::String& name)
    {
        for (auto* format : engine.getPluginManager().pluginFormatManager.getFormats())
            if (format->getName() == name)
                return format;

        return nullptr;
    }

    void startScan (bool fresh)
    {
        auto& pm = engine.getPluginManager();
        auto& list = pm.knownPluginList;
        job = std::make_unique<Job>();
        lastSearched.clear();

        for (auto& d : list.getTypes())
            job->knownBefore.add (pluginKey (d));

        // Fresh: those that crashed or did not answer before are tried
        // again. (What is known stays known: a song may be playing.)
        if (fresh)
            list.clearBlacklistedFiles();

        // LV2: all of them again each time (it is quick, and one that was
        // taken away goes from the list).
        if (auto* lv2 = formatNamed ("LV2"))
        {
            auto path = searchPathFor (*lv2);
            lastSearched.add ("LV2: " + path.toString());
            lv2Read = true;

            for (auto& d : list.getTypes())
                if (d.pluginFormatName == "LV2")
                    list.removeType (d);

            for (auto& uri : lv2->searchPathsForPlugins (path, true, false))
            {
                juce::OwnedArray<juce::PluginDescription> found;
                list.removeFromBlacklist (uri);
                list.scanAndAddFile (uri, false, found, *lv2);
            }
        }

        // VST3, CLAP and VST2: those that are new. One that is no longer in any
        // folder goes from the list.
        juce::StringArray blacklistKept;

        for (auto* name : { "VST3", "CLAP", "VST" })
        {
            auto* format = formatNamed (name);

            if (format == nullptr)
                continue;

            auto path = searchPathFor (*format);
            lastSearched.add ((juce::String (name) == "VST" ? juce::String ("VST2") : juce::String (name)) + ": " + path.toString());
            const auto files = format->searchPathsForPlugins (path, true, false);
            blacklistKept.addArray (files);

            for (auto& d : list.getTypes())
                if (d.pluginFormatName == format->getName() && ! files.contains (d.fileOrIdentifier))
                    list.removeType (d);

            for (auto& file : files)
            {
                if (list.getBlacklistedFiles().contains (file))
                {
                    job->failed.add (nameOfFile (file));
                }
                else if (! list.isListingUpToDate (file, *format))
                {
                    job->files.add (file);
                    job->formats.add (format);
                }
            }
        }

        for (auto& gone : juce::StringArray (list.getBlacklistedFiles()))
            if (! blacklistKept.contains (gone))
                list.removeFromBlacklist (gone);

        if (! job->files.isEmpty())
        {
            auto* j = job.get();
            const int timeout = scanTimeoutMs;

            j->worker = std::thread ([j, &list, timeout]
            {
                for (int i = 0; i < j->files.size(); ++i)
                {
                    const auto& file = j->files[i];
                    auto* format = j->formats[i];
                    juce::OwnedArray<juce::PluginDescription> found;

                    if (format->getName() == "CLAP")
                    {
                        bool clapHung = false;
                        sona_clap::scanFileOutOfProcess (file, timeout, found, clapHung);

                        if (clapHung)
                        {
                            list.addToBlacklist (file);
                            j->failed.add (nameOfFile (file) + " (it did not answer)");
                        }
                        else if (found.isEmpty())
                        {
                            list.addToBlacklist (file);
                            j->failed.add (nameOfFile (file));
                        }
                        else
                        {
                            for (auto* pd : found)
                                list.addType (*pd);
                        }
                        continue;
                    }

                    j->began = juce::Time::currentTimeMillis();
                    list.scanAndAddFile (file, true, found, *format);
                    j->began = 0;

                    if (j->hung.exchange (false))
                    {
                        // The scanner was told to give up: it is put
                        // right for the next plugin, and the second
                        // process, still stuck in this one, is ended.
                        list.scanFinished();
                        endScanProcesses();
                        j->failed.add (nameOfFile (file) + " (it did not answer)");
                    }
                    else if (found.isEmpty())
                    {
                        j->failed.add (nameOfFile (file));
                    }
                }

                list.scanFinished();
                j->done = true;
            });

            j->watchdog = std::thread ([j, timeout, &pm]
            {
                while (! j->done)
                {
                    std::this_thread::sleep_for (std::chrono::milliseconds (100));
                    const auto began = j->began.load();

                    if (began != 0 && juce::Time::currentTimeMillis() - began > timeout && ! j->hung.exchange (true))
                        if (pm.abortCurrentPluginScan)
                            pm.abortCurrentPluginScan();
                }
            });

            return;
        }

        job->done = true;
    }

    void finishScan (bool keep)
    {
        if (job == nullptr)
            return;

        if (! job->done)
            if (auto& abort = engine.getPluginManager().abortCurrentPluginScan)
                abort();

        if (job->worker.joinable())
            job->worker.join();

        job->done = true;

        if (job->watchdog.joinable())
            job->watchdog.join();

        // No second process stays behind (see endScanProcesses).
        if (! job->files.isEmpty())
            endScanProcesses();

        if (keep)
        {
            auto& list = engine.getPluginManager().knownPluginList;

            if (auto xml = list.createXml())
            {
                xml->setAttribute ("sonaFolders", folderPrint());       // foldersChanged
                engine.getPropertyStorage().setXmlProperty (te::SettingID::knownPluginList, *xml);
            }

            lastFailed = job->failed;
            lastNew.clear();

            for (auto& d : list.getTypes())
                if (! job->knownBefore.contains (pluginKey (d)))
                    lastNew.add (plainName (d) + " (" + (d.pluginFormatName == "VST" ? juce::String ("VST2") : d.pluginFormatName) + ")");

            scanned = true;
            ++scans;
        }

        job.reset();
    }

    //==============================================================================
    juce::String createInstrument (te::AudioTrack& track, te::Plugin::Ptr& instrument, const juce::var& sound)
    {
        const auto kind = sound["kind"].toString();
        te::Plugin::Ptr plugin;

        if (kind == "plugin")
        {
            auto desc = find (sound["plugin"].toString());

            if (desc == nullptr)
                return "The instrument " + nameFor (sound) + " is not on this computer.";

            juce::String problem;
            plugin = loadExternal (track.pluginList, 0, *desc, problem, {});

            if (plugin == nullptr)
                return "The instrument " + plainName (*desc) + " did not load. " + problem;
        }
        else if (kind == "sampler")
        {
            plugin = edit.getPluginCache().createNewPlugin (te::SamplerPlugin::xmlTypeName, {});
            auto* sampler = dynamic_cast<te::SamplerPlugin*> (plugin.get());

            if (sampler == nullptr)
                return "The sampler could not be made.";

            track.pluginList.insertPlugin (plugin, 0, nullptr);

            if (auto* samples = sound["samples"].getArray())
            {
                for (auto& s : *samples)
                {
                    const juce::File file (s["path"].toString());
                    const int note = juce::jlimit (0, 127, static_cast<int> (s["note"]));

                    if (! file.existsAsFile())
                        continue;

                    double length = 0;

                    if (auto reader = std::unique_ptr<juce::AudioFormatReader> (
                            engine.getAudioFileFormatManager().readFormatManager.createReaderFor (file)))
                        length = double (reader->lengthInSamples) / reader->sampleRate;

                    auto error = sampler->addSound (file.getFullPathName(), file.getFileNameWithoutExtension(),
                                                    0.0, length, static_cast<float> (s.getProperty ("gain_db", 0.0)));

                    if (error.isNotEmpty())
                        continue;

                    const int index = sampler->getNumSounds() - 1;
                    sampler->setSoundParams (index, note, note, note);
                    sampler->setSoundOpenEnded (index, true);
                }
            }
        }
        else if (kind == "audio")
        {
            // Recorded loops need no instrument.
            return {};
        }
        else
        {
            plugin = edit.getPluginCache().createNewPlugin (te::FourOscPlugin::xmlTypeName, {});

            if (plugin == nullptr)
                return "The synthesizer could not be made.";

            track.pluginList.insertPlugin (plugin, 0, nullptr);
        }

        instrument = plugin;
        return {};
    }

    static juce::String nameFor (const juce::var& spec)
    {
        const auto name = spec.getProperty ("name", juce::String()).toString();

        if (name.isNotEmpty())
            return name;

        // A key is "FORMAT:Name:number" or "LV2:uri": the name is enough.
        const auto plugin = spec["plugin"].toString();

        if (plugin.startsWith ("VST3:") || plugin.startsWith ("VST3 Windows:")
             || plugin.startsWith ("CLAP:")
             || plugin.startsWith ("VST:") || plugin.startsWith ("VST Windows:"))
            return plugin.fromFirstOccurrenceOf (":", false, false).upToLastOccurrenceOf (":", false, false);

        return plugin;
    }

    /* Makes a VST3, VST2 or LV2 plugin and puts it in the list. Plugins can
       finish loading a moment later, on this thread: that is waited for. */
    te::Plugin::Ptr loadExternal (te::PluginList& list, int index, const juce::PluginDescription& desc, juce::String& problem,
                                  const juce::String& effectUid)
    {
        // An LV2 plugin is found by its name (a URI) among the bundles that
        // were read, and those are only read when plugins are looked for.
        // When the list of plugins was kept from last time and nothing was
        // looked for yet, the folders are read now, or a plugin outside
        // the usual places (all of them, on NixOS) would not load.
        if (desc.pluginFormatName == "LV2" && ! lv2Read)
        {
            if (auto* lv2 = formatNamed ("LV2"))
                lv2->searchPathsForPlugins (searchPathFor (*lv2), true, false);

            lv2Read = true;
        }

        // guard.h: from here on, should the engine crash, it was this
        // plugin being loaded; and the plugin keeps the note of who it is.
        CrashNote who;
        who.set (plainName (desc), list.getOwnerTrack() != nullptr ? list.getOwnerTrack()->getName() : juce::String(), effectUid);
        const guard::Loading scope (who);
        auto plugin = GuardedPlugin::create (edit, desc, who);

        if (plugin == nullptr)
        {
            problem = "It could not be made.";
            return {};
        }

        list.insertPlugin (plugin, index, nullptr);
        auto* ext = dynamic_cast<te::ExternalPlugin*> (plugin.get());

        for (int i = 0; i < 100 && ext != nullptr && ext->getAudioPluginInstance() == nullptr
                          && (ext->isInitialisingAsync() || i < 2); ++i)
            juce::MessageManager::getInstance()->runDispatchLoopUntil (50);

        if (ext == nullptr || ext->getAudioPluginInstance() == nullptr)
        {
            problem = ext != nullptr ? ext->getLoadError() : juce::String();
            plugin->deleteFromParent();
            return {};
        }

        return plugin;
    }

    /* Gives Surge XT one of its patch files. A VST3 plugin's state, the
       way JUCE keeps it: the plugin's own part, in base 64. */
    juce::String applyPatch (te::Plugin& plugin, const juce::File& patch)
    {
        const guard::Scope scope (plugin, "state");         // guard.h
        auto* ext = dynamic_cast<te::ExternalPlugin*> (&plugin);
        auto* pi = ext != nullptr ? ext->getAudioPluginInstance() : nullptr;

        if (pi == nullptr)
            return {};

        if (patch.hasFileExtension ("vstpreset"))
            return applyVstPreset (*pi, patch);

        auto chunk = readFxpChunk (patch);

        if (chunk.isEmpty())
            return "The sound " + patch.getFileNameWithoutExtension() + " could not be read.";

        juce::XmlElement state ("VST3PluginState");
        state.createNewChildElement ("IComponent")->addTextElement (chunk.toBase64Encoding());
        juce::MemoryBlock blob;
        juce::AudioProcessor::copyXmlToBinary (state, blob);
        pi->setStateInformation (blob.getData(), (int) blob.getSize());
        return {};
    }

    /* A VST3 preset file (.vstpreset, Steinberg's own format): "VST3", a
       version, the plugin's class (32 letters), where the list of chunks
       is; the list: "List", how many, then each chunk's name, place and
       size. "Comp" is the plugin's own state, "Cont" its controller's;
       they are given the way JUCE keeps a VST3 plugin's state. */
    static juce::String applyVstPreset (juce::AudioPluginInstance& pi, const juce::File& file)
    {
        const auto name = file.getFileNameWithoutExtension();
        juce::MemoryBlock data;

        if (! file.loadFileAsData (data) || data.getSize() < 48
             || juce::String::fromUTF8 (static_cast<const char*> (data.getData()), 4) != "VST3")
            return "The preset " + name + " could not be read.";

        juce::MemoryInputStream in (data, false);
        in.setPosition (40);
        const auto listAt = in.readInt64();

        if (listAt < 48 || listAt + 8 > (juce::int64) data.getSize())
            return "The preset " + name + " could not be read.";

        in.setPosition (listAt);
        char tag[4];
        in.read (tag, 4);
        const int count = in.readInt();

        if (juce::String::fromUTF8 (tag, 4) != "List" || count < 0 || count > 64)
            return "The preset " + name + " could not be read.";

        juce::XmlElement state ("VST3PluginState");

        for (int i = 0; i < count; ++i)
        {
            in.read (tag, 4);
            const auto at = in.readInt64();
            const auto size = in.readInt64();
            const auto id = juce::String::fromUTF8 (tag, 4);

            if (at < 0 || size < 0 || at + size > (juce::int64) data.getSize())
                return "The preset " + name + " could not be read.";

            const juce::MemoryBlock chunk (static_cast<const char*> (data.getData()) + at, (size_t) size);

            if (id == "Comp")
                state.createNewChildElement ("IComponent")->addTextElement (chunk.toBase64Encoding());
            else if (id == "Cont")
                state.createNewChildElement ("IEditController")->addTextElement (chunk.toBase64Encoding());
        }

        if (state.getChildByName ("IComponent") == nullptr)
            return "The preset " + name + " has no settings in it.";

        juce::MemoryBlock blob;
        juce::AudioProcessor::copyXmlToBinary (state, blob);
        pi.setStateInformation (blob.getData(), (int) blob.getSize());
        return {};
    }

    /* Gives sfizz (the VST3 one) the SFZ file it is to play: its own state,
       as sfizz keeps it, with the file put in. sfizz's state begins with
       its version (8 bytes) and the file (a 4-byte length counting the
       closing zero, then the letters); the rest (volume, voices, tuning
       ...) is kept as it is. sfizz loads the file there and then, before
       this returns. */
    juce::String applySfz (te::Plugin& plugin, const juce::File& file)
    {
        const guard::Scope scope (plugin, "state");         // guard.h
        auto* ext = dynamic_cast<te::ExternalPlugin*> (&plugin);
        auto* pi = ext != nullptr ? ext->getAudioPluginInstance() : nullptr;
        const auto name = file.getFileNameWithoutExtension();

        if (pi == nullptr)
            return {};

        if (! file.existsAsFile())
            return "The sampled instrument " + name + " is not on this computer, so it is not heard.";

        juce::MemoryBlock blob;
        pi->getStateInformation (blob);
        auto xml = juce::AudioProcessor::getXmlFromBinary (blob.getData(), (int) blob.getSize());
        auto* component = xml != nullptr && xml->hasTagName ("VST3PluginState") ? xml->getChildByName ("IComponent") : nullptr;
        juce::MemoryBlock chunk;

        if (component == nullptr || ! chunk.fromBase64Encoding (component->getAllSubText().trim()) || chunk.getSize() < 12)
            return "The sampled instrument " + name + " could not be given to sfizz.";

        juce::MemoryInputStream in (chunk, false);
        const auto version = in.readInt64();
        const int length = in.readInt();

        if (length < 0 || (size_t) length > chunk.getSize() - 12)
            return "The sampled instrument " + name + " could not be given to sfizz.";

        const auto path = file.getFullPathName();
        const auto before = juce::String::fromUTF8 (static_cast<const char*> (chunk.getData()) + 12, juce::jmax (0, length - 1));

        if (before == path)
            return {};

        juce::MemoryOutputStream out;
        out.writeInt64 (version);
        const auto utf8 = path.toUTF8();
        const auto bytes = (int) utf8.sizeInBytes();               // with the closing zero
        out.writeInt (bytes);
        out.write (utf8.getAddress(), (size_t) bytes);
        out.write (static_cast<const char*> (chunk.getData()) + 12 + length, chunk.getSize() - 12 - (size_t) length);

        component->deleteAllTextElements();
        component->addTextElement (out.getMemoryBlock().toBase64Encoding());
        juce::MemoryBlock again;
        juce::AudioProcessor::copyXmlToBinary (*xml, again);
        pi->setStateInformation (again.getData(), (int) again.getSize());
        return {};
    }

    static juce::String whatOf (const juce::var& spec)
    {
        return spec["kind"].toString() == "plugin" ? "plugin|" + spec["plugin"].toString()
                                                   : "builtin|" + spec["type"].toString();
    }

    te::Plugin::Ptr createEffect (te::PluginList& list, const juce::var& spec, juce::String& problem)
    {
        if (spec["kind"].toString() == "plugin")
        {
            auto desc = find (spec["plugin"].toString());

            if (desc == nullptr)
            {
                problem = "The effect " + nameFor (spec) + " is not on this computer, so it is left out.";
                return {};
            }

            juce::String why;
            auto plugin = loadExternal (list, 0, *desc, why, spec["uid"].toString());

            if (plugin == nullptr)
                problem = "The effect " + plainName (*desc) + " did not load, so it is left out. " + why;

            return plugin;
        }

        const auto type = spec["type"].toString();
        bool known = false;

        for (auto& t : builtInEffects())
            known = known || t.toString() == type;

        auto plugin = known ? edit.getPluginCache().createNewPlugin (type, {}) : te::Plugin::Ptr();

        if (plugin == nullptr)
        {
            problem = "There is no effect called " + type + ", so it is left out.";
            return {};
        }

        list.insertPlugin (plugin, 0, nullptr);

        // effects.h: a channel strip's settings, for one with no state yet.
        if (auto* own = dynamic_cast<fx::Fx*> (plugin.get()))
            if (spec.getProperty ("state", juce::String()).toString().isEmpty())
                own->setValues (spec["settings"]);

        return plugin;
    }

    //==============================================================================
    /* The settings of a plugin that are shown, in the plugin's own order. */
    std::vector<Param> paramsOf (te::Plugin& plugin)
    {
        std::vector<Param> list;

        if (auto* ext = dynamic_cast<te::ExternalPlugin*> (&plugin))
        {
            if (auto* pi = ext->getAudioPluginInstance())
            {
                auto& tree = pi->getParameterTree();

                for (auto* p : pi->getParameters())
                {
                    if (p == nullptr || ! p->isAutomatable())
                        continue;

                    const auto name = p->getName (200).trim();

                    // What is there for the host's sake, not the player's,
                    // and Surge XT's macros that are not set to anything.
                    if (name.isEmpty() || name.startsWith ("MIDI CC ") || name.startsWithIgnoreCase ("Unused")
                         || name.endsWith (": -"))
                        continue;

                    Param param;
                    param.outer = p;
                    juce::StringArray groups;

                    for (auto* g : tree.getGroupsForParameter (p))
                        if (g != nullptr && g->getName().isNotEmpty() && g->getName() != "Root")
                            groups.add (g->getName());

                    param.group = groups.joinIntoString (", ");
                    list.push_back (param);
                }
            }

            // Some plugins (Surge XT) give 0 as the starting value of
            // every setting. That is not where they start.
            bool anyDefault = false;

            for (auto& param : list)
                anyDefault = anyDefault || param.outer->getDefaultValue() > 0.0001f;

            for (auto& param : list)
                param.tellsDefault = anyDefault;

            return list;
        }

        for (auto* p : plugin.getAutomatableParameters())
        {
            if (p == nullptr)
                continue;

            Param param;
            param.inner = p;
            list.push_back (param);
        }

        return list;
    }
};
