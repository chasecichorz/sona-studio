/*
    midiout.h: MIDI output and MIDI clock to hardware synthesizers, drum
    machines and other external gear. Part of sona-studio-engine: main.cpp
    includes it once, inside its unnamed namespace, after Reply, fail(),
    sendLine() and midi.h, and the Studio class owns one MidiOutRig.

    How it works:

    - Outputs. JUCE lists the computer's MIDI outputs (ALSA sequencer ports
      on Linux) and tells MidiOutRig when one is plugged in or taken out,
      without stopping playback. Each port is opened only when a track or
      the clock actually uses it, and closed when nothing does.
      With SONA_STUDIO_TEST_MIDI=1 or SONA_STUDIO_TEST_MIDI_OUT=1 (tests),
      two stand-in ports ("Test Synth" and "Test Drum Machine") are offered
      instead of touching real hardware, and every byte sent to them is
      kept in memory so "midi_out_log" can check it.

    - Real-time safety. MidiOutPlugin (one per track that has MIDI out)
      and MidiClockPlugin (on the master list) run on the sound thread.
      They never call ALSA or allocate memory directly: they push tiny
      fixed-size packets into a ring buffer, and a dedicated sender thread
      wakes up and writes them to JUCE's MidiOutput (or to the test log).

    - Tracks. MidiOutPlugin sits at the front of a track's plugin list
      (before its instrument), so it receives every scheduled clip note,
      controller, pitch bend and live played note. It remaps channel
      messages to the chosen MIDI channel (1..16), sends Bank Select and
      Program Change when set, tracks sounding notes so stopping playback
      leaves no stuck notes, and optionally clears the MIDI buffer so the
      track's internal software sound stays quiet. During offline export
      (rc.isRendering) it sends nothing to hardware.

    - MIDI clock. MidiClockPlugin runs on the master plugin list and reads
      exact beat positions from edit.tempoSequence, so 24 PPQN clock pulses
      (0xF8) follow tempo changes and ramps without drift. Starting at
      bar 1 sends Start (0xFA); starting later sends Song Position Pointer
      (0xF2) and Continue (0xFB); stopping sends Stop (0xFC).

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

#include <atomic>
#include <array>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <thread>
#include <vector>

//==============================================================================
struct MidiOutPacket
{
    int portSlot = -1;
    uint8_t data[3] = { 0, 0, 0 };
    uint8_t size = 0;
    double beat = 0.0;
    double wallMs = 0.0;
};

/* Lock-free single-producer-friendly (spin-guarded for multi-track) ring
   buffer for outgoing MIDI bytes from the audio thread to the sender thread. */
class MidiOutQueue
{
public:
    static constexpr size_t kCapacity = 8192;

    void push (const MidiOutPacket& pkt) noexcept
    {
        while (lock.test_and_set (std::memory_order_acquire)) {}
        const auto next = (head + 1) % kCapacity;

        if (next != tail)
        {
            ring[head] = pkt;
            head = next;
        }

        lock.clear (std::memory_order_release);
        pending.fetch_add (1, std::memory_order_release);
    }

    bool pop (MidiOutPacket& out) noexcept
    {
        while (lock.test_and_set (std::memory_order_acquire)) {}

        if (tail == head)
        {
            lock.clear (std::memory_order_release);
            return false;
        }

        out = ring[tail];
        tail = (tail + 1) % kCapacity;
        lock.clear (std::memory_order_release);
        return true;
    }

    bool hasPending() const noexcept
    {
        return pending.load (std::memory_order_acquire) != 0;
    }

    void clearPending() noexcept
    {
        pending.store (0, std::memory_order_release);
    }

private:
    std::array<MidiOutPacket, kCapacity> ring;
    size_t head = 0, tail = 0;
    std::atomic_flag lock = ATOMIC_FLAG_INIT;
    std::atomic<uint64_t> pending { 0 };
};

//==============================================================================
class MidiOutRig;

/* Sits at the front of a track's plugin list when the track routes MIDI out
   to a hardware synthesizer or drum machine. */
class MidiOutPlugin  : public te::Plugin
{
public:
    MidiOutPlugin (te::PluginCreationInfo info)  : te::Plugin (info) {}
    ~MidiOutPlugin() override                    { notifyListenersOfDeletion(); }

    static const char* getPluginName()              { return "Sona Studio MIDI output"; }
    static inline const char* xmlTypeName = "sonaMidiOut";

    juce::String getName() const override                   { return getPluginName(); }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getShortName (int) override                { return "MIDI out"; }
    juce::String getSelectableDescription() override        { return getName(); }
    BusLayout getBusses() const override                    { return {}; }
    void initialise (const te::PluginInitialisationInfo&) override   { programPending.store (true, std::memory_order_release); }
    void deinitialise() override                            {}
    void reset() override                                   { programPending.store (true, std::memory_order_release); }
    double getLatencySeconds() override                     { return 0.0; }
    int getNumOutputChannelsGivenInputs (int) override      { return 0; }
    void getChannelNames (juce::StringArray*, juce::StringArray*) override {}
    bool takesMidiInput() override                          { return true; }
    bool takesAudioInput() override                         { return false; }
    bool canBeAddedToClip() override                        { return false; }
    bool canBeDisabled() override                           { return false; }
    bool shouldMeasureCpuUsage() const noexcept override    { return false; }

    void configure (MidiOutRig* rigPtr, int slot, int ch, int prog, int bnk, bool muteInt, bool isAudible)
    {
        const bool changed = (slot != portSlot.load() || ch != channel.load()
                              || prog != program.load() || bnk != bank.load());
        rig.store (rigPtr, std::memory_order_release);
        portSlot.store (slot, std::memory_order_release);
        channel.store (juce::jlimit (1, 16, ch), std::memory_order_release);
        program.store (juce::jlimit (-1, 127, prog), std::memory_order_release);
        bank.store (juce::jlimit (-1, 16383, bnk), std::memory_order_release);
        muteInternal.store (muteInt, std::memory_order_release);
        audible.store (isAudible, std::memory_order_release);

        if (changed)
            programPending.store (true, std::memory_order_release);
    }

    void applyToBuffer (const te::PluginRenderContext& fc) override;

private:
    std::atomic<MidiOutRig*> rig { nullptr };
    std::atomic<int> portSlot { -1 };
    std::atomic<int> channel { 1 };
    std::atomic<int> program { -1 };
    std::atomic<int> bank { -1 };
    std::atomic<bool> muteInternal { true };
    std::atomic<bool> audible { true };
    std::atomic<bool> programPending { true };
    bool wasPlaying = false;
    std::array<uint8_t, 128> activeNotes {};
    bool sustainDown = false;
};

/* Sits on the master plugin list and emits 24 PPQN MIDI clock (0xF8),
   Start (0xFA), Continue (0xFB), Song Position Pointer (0xF2) and
   Stop (0xFC) to every output port enabled for MIDI clock. */
class MidiClockPlugin  : public te::Plugin
{
public:
    MidiClockPlugin (te::PluginCreationInfo info)  : te::Plugin (info) {}
    ~MidiClockPlugin() override                    { notifyListenersOfDeletion(); }

    static const char* getPluginName()              { return "Sona Studio MIDI clock"; }
    static inline const char* xmlTypeName = "sonaMidiClock";

    juce::String getName() const override                   { return getPluginName(); }
    juce::String getPluginType() override                   { return xmlTypeName; }
    juce::String getSelectableDescription() override        { return getName(); }
    void initialise (const te::PluginInitialisationInfo&) override {}
    void deinitialise() override                            {}
    BusLayout getBusses() const override                    { return BusLayout::singlePassThrough(); }
    bool canBeDisabled() override                           { return false; }
    bool shouldMeasureCpuUsage() const noexcept override    { return false; }

    void applyToBuffer (const te::PluginRenderContext& fc) override;

    static inline std::atomic<MidiOutRig*> owner { nullptr };

private:
    bool wasPlaying = false;
    int64_t lastTick = -1;
    double lastBeat = 0.0;
};

//==============================================================================
class MidiOutRig
{
public:
    static constexpr int kMaxPorts = 64;

    struct TestEvent
    {
        juce::String port;
        uint8_t data[3] = { 0, 0, 0 };
        uint8_t size = 0;
        double beat = 0.0;
        double wallMs = 0.0;
    };

    MidiOutRig (te::Engine& e, te::Edit& ed)
        : engine (e), edit (ed)
    {
        engine.getPluginManager().createBuiltInType<MidiOutPlugin>();
        engine.getPluginManager().createBuiltInType<MidiClockPlugin>();
        MidiClockPlugin::owner.store (this, std::memory_order_release);
        ensureClockPlugin();

        testing = juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_MIDI", {}).isNotEmpty()
               || juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_TEST_MIDI_OUT", {}).isNotEmpty();

        if (testing)
        {
            testPorts.add ("Test Synth");
            testPorts.add ("Test Drum Machine");
        }

        refreshDevices (false);
        listWatch = juce::MidiDeviceListConnection::make ([this] { refreshDevices (true); });

        senderThread = std::thread ([this] { runSender(); });
    }

    ~MidiOutRig()
    {
        MidiClockPlugin::owner.store (nullptr, std::memory_order_release);
        listWatch = {};
        stopping.store (true, std::memory_order_release);
        if (senderThread.joinable())
            senderThread.join();

        std::lock_guard<std::mutex> lock (portMutex);
        for (auto& p : slots)
            p.output.reset();
    }

    void ensureClockPlugin()
    {
        for (auto* p : edit.getMasterPluginList().getPlugins())
            if (dynamic_cast<MidiClockPlugin*> (p) != nullptr)
                return;

        if (auto p = edit.getPluginCache().createNewPlugin (MidiClockPlugin::xmlTypeName, {}))
            edit.getMasterPluginList().insertPlugin (p, 0, nullptr);
    }

    /* Lists available MIDI outputs (refreshes first). */
    juce::var outputsCommand()
    {
        refreshDevices (false);
        juce::Array<juce::var> names;
        std::vector<juce::String> clockNames;
        bool transport = sendTransport.load (std::memory_order_acquire);

        {
            std::lock_guard<std::mutex> lock (portMutex);
            for (int i = 0; i < portCount; ++i)
                if (slots[i].present)
                    names.add (slots[i].name);

            for (auto& n : clockPortNames)
                clockNames.push_back (n);
        }

        juce::Array<juce::var> clockArr;
        for (auto& n : clockNames)
            clockArr.add (n);

        return Reply().set ("ok", true)
                      .set ("outputs", names)
                      .set ("clock_ports", clockArr)
                      .set ("send_transport", transport)
                      .toVar();
    }

    /* {"cmd": "midi_clock", "ports": ["Test Drum Machine"], "transport": true} */
    juce::var clockCommand (const juce::var& msg)
    {
        if (msg.hasProperty ("transport"))
            sendTransport.store (static_cast<bool> (msg["transport"]), std::memory_order_release);

        if (msg.hasProperty ("ports"))
        {
            std::set<juce::String> wanted;
            if (auto* arr = msg["ports"].getArray())
                for (auto& v : *arr)
                    if (v.isString() && v.toString().isNotEmpty())
                        wanted.insert (v.toString());

            setClockPorts (wanted);
        }

        return outputsCommand();
    }

    /* {"cmd": "midi_panic"}: All Notes Off + Sustain Off on every open or
       known output port, all 16 channels. */
    juce::var panicCommand()
    {
        sendAllNotesOffAllPorts();
        return okReply();
    }

    /* For tests (SONA_STUDIO_TEST_MIDI=1): returns every MIDI message sent
       to stand-in output ports, optionally clearing the log. */
    juce::var testLogCommand (const juce::var& msg)
    {
        const bool clear = static_cast<bool> (msg.getProperty ("clear", false));
        // Give the sender thread a brief moment to drain queued packets.
        for (int i = 0; i < 40 && queue.hasPending(); ++i)
            std::this_thread::sleep_for (std::chrono::milliseconds (2));

        juce::Array<juce::var> out;
        {
            std::lock_guard<std::mutex> lock (testLogMutex);
            for (auto& ev : testLog)
            {
                auto r = Reply().set ("port", ev.port)
                                .set ("beat", ev.beat)
                                .set ("ms", ev.wallMs);
                juce::Array<juce::var> bytes;
                for (int i = 0; i < ev.size; ++i)
                    bytes.add ((int) ev.data[i]);
                r.set ("bytes", bytes);

                const uint8_t st = ev.size > 0 ? ev.data[0] : 0;
                if (st == 0xF8)
                    r.set ("kind", "clock");
                else if (st == 0xFA)
                    r.set ("kind", "start");
                else if (st == 0xFB)
                    r.set ("kind", "continue");
                else if (st == 0xFC)
                    r.set ("kind", "stop");
                else if (st == 0xF2 && ev.size >= 3)
                {
                    r.set ("kind", "spp");
                    r.set ("spp", (int) ev.data[1] | ((int) ev.data[2] << 7));
                }
                else if ((st & 0xF0) == 0x90 && ev.size >= 3)
                {
                    r.set ("kind", ev.data[2] > 0 ? "note_on" : "note_off");
                    r.set ("channel", (int) (st & 0x0F) + 1);
                    r.set ("note", (int) ev.data[1]);
                    r.set ("velocity", (int) ev.data[2]);
                }
                else if ((st & 0xF0) == 0x80 && ev.size >= 3)
                {
                    r.set ("kind", "note_off");
                    r.set ("channel", (int) (st & 0x0F) + 1);
                    r.set ("note", (int) ev.data[1]);
                    r.set ("velocity", (int) ev.data[2]);
                }
                else if ((st & 0xF0) == 0xB0 && ev.size >= 3)
                {
                    r.set ("kind", "cc");
                    r.set ("channel", (int) (st & 0x0F) + 1);
                    r.set ("cc", (int) ev.data[1]);
                    r.set ("value", (int) ev.data[2]);
                }
                else if ((st & 0xF0) == 0xC0 && ev.size >= 2)
                {
                    r.set ("kind", "program");
                    r.set ("channel", (int) (st & 0x0F) + 1);
                    r.set ("program", (int) ev.data[1]);
                }
                else if ((st & 0xF0) == 0xE0 && ev.size >= 3)
                {
                    r.set ("kind", "pitch_bend");
                    r.set ("channel", (int) (st & 0x0F) + 1);
                    r.set ("value", ((int) ev.data[1] | ((int) ev.data[2] << 7)) - 8192);
                }
                else
                {
                    r.set ("kind", "other");
                }

                out.add (r.toVar());
            }

            if (clear)
                testLog.clear();
        }

        return Reply().set ("ok", true).set ("events", out).toVar();
    }

    /* Called from Studio::song() for each track. Installs, updates or removes
       the track's MidiOutPlugin. */
    void setTrackMidiOut (te::AudioTrack& track, te::Plugin::Ptr& holder,
                          const juce::var& spec, bool audible)
    {
        const bool enabled = spec.isObject() && spec["port"].isString() && spec["port"].toString().isNotEmpty();

        if (! enabled)
        {
            if (holder != nullptr)
            {
                holder->deleteFromParent();
                holder = nullptr;
            }
            return;
        }

        const auto portName = spec["port"].toString();
        const int ch = juce::jlimit (1, 16, static_cast<int> (spec.getProperty ("channel", 1)));
        const int prog = spec["program"].isVoid() || spec["program"].isUndefined()
                           ? -1 : juce::jlimit (0, 127, static_cast<int> (spec["program"]));
        const int bnk = spec["bank"].isVoid() || spec["bank"].isUndefined()
                          ? -1 : juce::jlimit (0, 16383, static_cast<int> (spec["bank"]));
        const bool muteInt = static_cast<bool> (spec.getProperty ("mute_internal", true));

        const int slot = ensurePortSlot (portName, true);

        if (holder == nullptr)
        {
            holder = edit.getPluginCache().createNewPlugin (MidiOutPlugin::xmlTypeName, {});
            if (holder == nullptr)
                return;

            // Place before the instrument (after InputMonitor if one is first).
            int index = 0;
            auto list = track.pluginList.getPlugins();
            if (! list.isEmpty() && list[0]->getPluginType() == "sonaInputMonitor")
                index = 1;
            track.pluginList.insertPlugin (holder, index, nullptr);
        }

        if (auto* p = dynamic_cast<MidiOutPlugin*> (holder.get()))
            p->configure (this, slot, ch, prog, bnk, muteInt, audible);
    }

    void setClockPorts (const std::set<juce::String>& wanted)
    {
        std::lock_guard<std::mutex> lock (portMutex);
        clockPortNames = wanted;
        uint64_t mask = 0;

        for (auto& name : wanted)
        {
            const int slot = ensurePortSlotLocked (name, true);
            if (slot >= 0 && slot < kMaxPorts)
                mask |= (uint64_t (1) << slot);
        }

        clockMask.store (mask, std::memory_order_release);
    }

    /* Called from the audio thread by MidiOutPlugin / MidiClockPlugin. */
    void enqueueFromAudio (int portSlot, const uint8_t* data, int size, double beat) noexcept
    {
        if (portSlot < 0 || portSlot >= kMaxPorts || size <= 0 || size > 3)
            return;

        MidiOutPacket pkt;
        pkt.portSlot = portSlot;
        pkt.size = (uint8_t) size;
        for (int i = 0; i < size; ++i)
            pkt.data[i] = data[i];
        pkt.beat = beat;
        pkt.wallMs = wallNow() * 1000.0;
        queue.push (pkt);
    }

    void enqueueClockFromAudio (const uint8_t* data, int size, double beat) noexcept
    {
        uint64_t mask = clockMask.load (std::memory_order_acquire);
        if (mask == 0)
            return;

        for (int slot = 0; mask != 0 && slot < kMaxPorts; ++slot, mask >>= 1)
            if ((mask & 1u) != 0)
                enqueueFromAudio (slot, data, size, beat);
    }

    bool wantsTransport() const noexcept
    {
        return sendTransport.load (std::memory_order_acquire);
    }

    uint64_t getClockMask() const noexcept
    {
        return clockMask.load (std::memory_order_acquire);
    }

    /* Sends All Notes Off + Sustain Off on every open port, all channels. */
    void sendAllNotesOffAllPorts()
    {
        std::lock_guard<std::mutex> lock (portMutex);
        for (int slot = 0; slot < portCount; ++slot)
        {
            if (! slots[slot].present)
                continue;

            if (! testing && slots[slot].output == nullptr)
                continue;

            for (int ch = 0; ch < 16; ++ch)
            {
                const uint8_t sustain[3] = { (uint8_t) (0xB0 | ch), 64, 0 };
                const uint8_t allOff[3]  = { (uint8_t) (0xB0 | ch), 123, 0 };
                enqueueFromAudio (slot, sustain, 3, 0.0);
                enqueueFromAudio (slot, allOff, 3, 0.0);
            }
        }
    }

    void refreshDevices (bool notify)
    {
        juce::Array<juce::var> currentNames;
        bool changed = false;

        {
            std::lock_guard<std::mutex> lock (portMutex);

            if (testing)
            {
                for (auto& name : testPorts)
                {
                    const int s = ensurePortSlotLocked (name, false);
                    if (s >= 0)
                    {
                        if (! slots[s].present)
                            changed = true;
                        slots[s].present = true;
                        currentNames.add (name);
                    }
                }
            }
            else
            {
                const auto devs = juce::MidiOutput::getAvailableDevices();
                std::set<juce::String> seen;

                for (auto& d : devs)
                {
                    if (d.name.isEmpty())
                        continue;

                    // Skip JUCE's own virtual input/through or Midi Through duplicates if needed;
                    // keep every real hardware/virtual output port.
                    seen.insert (d.name);
                    const int s = ensurePortSlotLocked (d.name, false);
                    if (s >= 0)
                    {
                        if (! slots[s].present || slots[s].identifier != d.identifier)
                            changed = true;
                        slots[s].present = true;
                        slots[s].identifier = d.identifier;
                        // Re-open if a track or clock wants it and it was previously unplugged.
                        if (slots[s].wanted && slots[s].output == nullptr)
                            slots[s].output = juce::MidiOutput::openDevice (d.identifier);
                        currentNames.add (d.name);
                    }
                }

                for (int i = 0; i < portCount; ++i)
                {
                    if (slots[i].present && seen.count (slots[i].name) == 0)
                    {
                        slots[i].present = false;
                        slots[i].output.reset();
                        changed = true;
                    }
                }
            }
        }

        if (notify && changed)
            sendLine (Reply().set ("event", "midi_outputs").set ("outputs", currentNames).toVar());
    }

private:
    struct PortSlot
    {
        juce::String name;
        juce::String identifier;
        bool present = false;
        bool wanted = false;
        std::unique_ptr<juce::MidiOutput> output;
    };

    int ensurePortSlot (const juce::String& name, bool openIfPresent)
    {
        std::lock_guard<std::mutex> lock (portMutex);
        return ensurePortSlotLocked (name, openIfPresent);
    }

    int ensurePortSlotLocked (const juce::String& name, bool openIfPresent)
    {
        for (int i = 0; i < portCount; ++i)
        {
            if (slots[i].name == name)
            {
                if (openIfPresent)
                {
                    slots[i].wanted = true;
                    if (! testing && slots[i].present && slots[i].output == nullptr && slots[i].identifier.isNotEmpty())
                        slots[i].output = juce::MidiOutput::openDevice (slots[i].identifier);
                }
                return i;
            }
        }

        if (portCount >= kMaxPorts)
            return -1;

        const int idx = portCount++;
        slots[idx].name = name;
        slots[idx].wanted = openIfPresent;
        return idx;
    }

    void runSender()
    {
        while (! stopping.load (std::memory_order_acquire))
        {
            MidiOutPacket pkt;
            bool any = false;

            while (queue.pop (pkt))
            {
                any = true;
                deliverPacket (pkt);
            }

            if (any)
                queue.clearPending();
            else
                std::this_thread::sleep_for (std::chrono::milliseconds (1));
        }

        // Drain anything remaining on shutdown.
        MidiOutPacket pkt;
        while (queue.pop (pkt))
            deliverPacket (pkt);
        queue.clearPending();
    }

    void deliverPacket (const MidiOutPacket& pkt)
    {
        if (pkt.portSlot < 0 || pkt.portSlot >= kMaxPorts || pkt.size == 0)
            return;

        if (testing)
        {
            juce::String portName;
            {
                std::lock_guard<std::mutex> lock (portMutex);
                if (pkt.portSlot < portCount)
                    portName = slots[pkt.portSlot].name;
            }

            if (portName.isNotEmpty())
            {
                std::lock_guard<std::mutex> lock (testLogMutex);
                if (testLog.size() < 20000)
                {
                    TestEvent ev;
                    ev.port = portName;
                    ev.size = pkt.size;
                    for (int i = 0; i < pkt.size; ++i)
                        ev.data[i] = pkt.data[i];
                    ev.beat = pkt.beat;
                    ev.wallMs = pkt.wallMs;
                    testLog.push_back (ev);
                }
            }
            return;
        }

        std::lock_guard<std::mutex> lock (portMutex);
        if (pkt.portSlot < portCount && slots[pkt.portSlot].output != nullptr)
        {
            juce::MidiMessage msg (pkt.data, pkt.size);
            slots[pkt.portSlot].output->sendMessageNow (msg);
        }
    }

    te::Engine& engine;
    te::Edit& edit;
    bool testing = false;
    juce::StringArray testPorts;
    juce::MidiDeviceListConnection listWatch;

    std::mutex portMutex;
    std::array<PortSlot, kMaxPorts> slots;
    int portCount = 0;
    std::set<juce::String> clockPortNames;
    std::atomic<uint64_t> clockMask { 0 };
    std::atomic<bool> sendTransport { true };

    MidiOutQueue queue;
    std::atomic<bool> stopping { false };
    std::thread senderThread;

    std::mutex testLogMutex;
    std::vector<TestEvent> testLog;
};

//==============================================================================
inline void MidiOutPlugin::applyToBuffer (const te::PluginRenderContext& fc)
{
    const bool muteInt = muteInternal.load (std::memory_order_acquire);

    if (fc.isRendering)
    {
        if (muteInt && fc.bufferForMidiMessages != nullptr)
            fc.bufferForMidiMessages->clear();
        return;
    }

    auto* r = rig.load (std::memory_order_acquire);
    const int slot = portSlot.load (std::memory_order_acquire);
    const int ch = channel.load (std::memory_order_acquire);
    const bool isAudible = audible.load (std::memory_order_acquire);
    const double beat = edit.tempoSequence.toBeats (fc.editTime.getStart()).inBeats();

    // Playback just stopped: release any held notes so hardware never hangs.
    if (wasPlaying && ! fc.isPlaying)
    {
        if (r != nullptr && slot >= 0)
        {
            const uint8_t chBits = (uint8_t) ((ch - 1) & 0x0F);
            for (int n = 0; n < 128; ++n)
            {
                if (activeNotes[n] != 0)
                {
                    const uint8_t off[3] = { (uint8_t) (0x80 | chBits), (uint8_t) n, 0 };
                    r->enqueueFromAudio (slot, off, 3, beat);
                    activeNotes[n] = 0;
                }
            }

            if (sustainDown)
            {
                const uint8_t sus[3] = { (uint8_t) (0xB0 | chBits), 64, 0 };
                r->enqueueFromAudio (slot, sus, 3, beat);
                sustainDown = false;
            }
        }
        programPending.store (true, std::memory_order_release);
    }

    wasPlaying = fc.isPlaying;

    if (fc.bufferForMidiMessages == nullptr || fc.bufferForMidiMessages->isEmpty())
        return;

    if (r != nullptr && slot >= 0 && isAudible)
    {
        const uint8_t chBits = (uint8_t) ((ch - 1) & 0x0F);

        if (programPending.exchange (false, std::memory_order_acq_rel))
        {
            const int prog = program.load (std::memory_order_acquire);
            const int bnk = bank.load (std::memory_order_acquire);

            if (bnk >= 0)
            {
                const uint8_t msb[3] = { (uint8_t) (0xB0 | chBits), 0, (uint8_t) ((bnk >> 7) & 127) };
                const uint8_t lsb[3] = { (uint8_t) (0xB0 | chBits), 32, (uint8_t) (bnk & 127) };
                r->enqueueFromAudio (slot, msb, 3, beat);
                r->enqueueFromAudio (slot, lsb, 3, beat);
            }

            if (prog >= 0)
            {
                const uint8_t pc[2] = { (uint8_t) (0xC0 | chBits), (uint8_t) (prog & 127) };
                r->enqueueFromAudio (slot, pc, 2, beat);
            }
        }

        for (auto& m : *fc.bufferForMidiMessages)
        {
            const int sz = m.getRawDataSize();
            if (sz <= 0 || sz > 3)
                continue;

            uint8_t bytes[3] = { 0, 0, 0 };
            const uint8_t* raw = m.getRawData();
            for (int i = 0; i < sz; ++i)
                bytes[i] = raw[i];

            const uint8_t status = bytes[0];
            if (status >= 0x80 && status < 0xF0)
            {
                bytes[0] = (uint8_t) ((status & 0xF0) | chBits);
                const uint8_t type = status & 0xF0;

                if (type == 0x90 && sz >= 3)
                {
                    if (bytes[2] > 0)
                        activeNotes[bytes[1] & 127] = 1;
                    else
                        activeNotes[bytes[1] & 127] = 0;
                }
                else if (type == 0x80 && sz >= 2)
                {
                    activeNotes[bytes[1] & 127] = 0;
                }
                else if (type == 0xB0 && sz >= 3 && bytes[1] == 64)
                {
                    sustainDown = bytes[2] >= 64;
                }
            }

            r->enqueueFromAudio (slot, bytes, sz, beat);
        }
    }

    if (muteInt)
        fc.bufferForMidiMessages->clear();
}

//==============================================================================
inline void MidiClockPlugin::applyToBuffer (const te::PluginRenderContext& fc)
{
    if (fc.isRendering)
        return;

    auto* r = owner.load (std::memory_order_acquire);
    if (r == nullptr || r->getClockMask() == 0)
    {
        wasPlaying = false;
        return;
    }

    if (fc.isPlaying)
    {
        const double startBeat = edit.tempoSequence.toBeats (fc.editTime.getStart()).inBeats();
        const double endBeat   = edit.tempoSequence.toBeats (fc.editTime.getEnd()).inBeats();

        if (endBeat <= 0.0)
            return;

        const double clampedStart = std::max (0.0, startBeat);

        if (! wasPlaying)
        {
            if (r->wantsTransport())
            {
                if (clampedStart < 0.001)
                {
                    const uint8_t startByte = 0xFA;
                    r->enqueueClockFromAudio (&startByte, 1, clampedStart);
                }
                else
                {
                    const int spp = juce::jlimit (0, 16383, (int) std::llround (clampedStart * 4.0));
                    const uint8_t sppBytes[3] = { 0xF2, (uint8_t) (spp & 0x7F), (uint8_t) ((spp >> 7) & 0x7F) };
                    const uint8_t contByte = 0xFB;
                    r->enqueueClockFromAudio (sppBytes, 3, clampedStart);
                    r->enqueueClockFromAudio (&contByte, 1, clampedStart);
                }
            }

            lastTick = (int64_t) std::floor (clampedStart * 24.0) - 1;
            lastBeat = clampedStart;
            wasPlaying = true;
        }
        else if (clampedStart < lastBeat - 0.01)
        {
            // Loop wrapped around: align ticks to the new start beat.
            lastTick = (int64_t) std::floor (clampedStart * 24.0) - 1;
        }

        if (endBeat > clampedStart)
        {
            const int64_t endTick = (int64_t) std::ceil (endBeat * 24.0 - 1e-9);
            const uint8_t clockByte = 0xF8;

            for (int64_t t = lastTick + 1; t < endTick; ++t)
            {
                if (t >= 0)
                {
                    r->enqueueClockFromAudio (&clockByte, 1, (double) t / 24.0);
                    lastTick = t;
                }
            }

            lastBeat = endBeat;
        }
    }
    else
    {
        if (wasPlaying)
        {
            wasPlaying = false;
            if (r->wantsTransport())
            {
                const uint8_t stopByte = 0xFC;
                r->enqueueClockFromAudio (&stopByte, 1, lastBeat);
            }
        }
    }
}
