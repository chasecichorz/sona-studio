/*
    guard.h: a plugin that crashes says its name before the engine goes.
    Part of sona-studio-engine: main.cpp includes it once, inside its
    unnamed namespace, before plugins.h.

    Plugins run inside the engine, so one that crashes takes the engine
    with it. That can't be prevented here; what can be done is to know
    which plugin it was, so that the window can start the engine again,
    switch that plugin off in the song and say so (sonastudio/guard.py).

    How it is known. Every VST3, VST2 and LV2 plugin is a GuardedPlugin:
    Tracktion's ExternalPlugin, with a note of who it is (its name, the
    track it is on, which effect it is). Whenever the engine hands the
    plugin something to do (a block of sound to make, while playing or
    while a song is exported; getting ready; its settings read or changed;
    its state given or asked for), the thread doing it points at that note
    first and stops pointing at it afterwards. While a plugin is being
    made there is no GuardedPlugin yet, so the code that makes it
    (Plugins::loadExternal) points at a note of its own.

    When the engine crashes (SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT, or
    an exception nobody caught), the handler writes one line to the window

        {"event": "crashed", "plugin": "Name", "where": "t3",
         "effect": "e2", "doing": "playing", "signal": 11}

    and ends the engine. "where" is the track's id, "the whole song" for
    one of the song's own effects, or "a sound being heard" (the Sounds
    window); "effect" is only there for an effect; "doing" is "loading",
    "playing", "starting", "settings" or "state". If the thread that
    crashed was not running a plugin, "plugin" is empty; unless a plugin is
    being loaded just then: plugins start threads of their own while they
    load (yabridge ends the engine from one, when the Wine side of a
    Windows plugin does not start), and only one plugin is loaded at a
    time, so that one is named.

    The line is put together ahead of time (CrashNote), because after a
    crash nothing may be used that could itself be broken: no memory is
    asked for, no lock is taken. The handler only copies bytes, calls
    write() and _exit(). Should even that get stuck, an alarm ends the
    engine two seconds later.

    A plugin that never comes back. Each thread that plays plugins notes
    when it handed a plugin a block of sound (guard::Watch). A thread of
    the guard's own looks four times a second: a block takes a hundredth
    of a second, so a plugin that has held one for 15 seconds
    (SONA_STUDIO_HANG_SECONDS) is not coming back, the sound has stopped
    for good, and the same line is written, with "hung": true and
    "signal": 0, and the engine ends. It only does this while no thread is
    doing anything else with a plugin (loading one, getting one ready,
    its state): those may take long, and may make the sound wait for them.
    A plugin that hangs while it is loaded or got ready is not noticed.

    Copyright (C) 2026 the Sona authors. GPL-3.0-or-later.
*/

#pragma once

//==============================================================================
/* Who a plugin is, as the start of the line that is written if the engine
   crashes while it runs. */
struct CrashNote
{
    char text[640] = {};
    size_t length = 0;

    /* track: the name the engine gave the plugin's track (the track's id
       in the song, or "audition:..." for a sound that is only heard);
       empty for the whole song. effect: the effect's uid, or empty for an
       instrument. */
    void set (const juce::String& plugin, const juce::String& track, const juce::String& effect)
    {
        const auto where = track.startsWith ("audition:") ? juce::String ("a sound being heard")
                         : (track.isEmpty() ? juce::String ("the whole song") : track);
        // A line of its own even if another line was half written.
        auto line = "\n{\"event\": \"crashed\", \"plugin\": " + juce::JSON::toString (juce::var (plugin.substring (0, 120)), true)
                  + ", \"where\": " + juce::JSON::toString (juce::var (where.substring (0, 120)), true);

        if (effect.isNotEmpty())
            line << ", \"effect\": " << juce::JSON::toString (juce::var (effect.substring (0, 60)), true);

        const auto utf8 = line.toStdString();
        length = std::min (utf8.size(), sizeof (text) - 1);
        memcpy (text, utf8.data(), length);
        text[length] = 0;
    }
};

namespace guard
{
    // What this thread is running now, if it is a plugin.
    inline thread_local const CrashNote* running = nullptr;
    inline thread_local const char* doing = "";
    // The plugin that is being loaded now, on whichever thread it crashes.
    inline std::atomic<const CrashNote*> loading { nullptr };
    inline int answerTo = 1;
    inline std::atomic_flag reporting = ATOMIC_FLAG_INIT;
    inline const int signals[] = { SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT };
    inline const char* const playing = "playing";

    /* Writes the line and ends the engine. Only what is safe after a
       crash: bytes copied on the stack, write(), _exit(). "stuck": the
       plugin that never came back with its block of sound (then there was
       no crash, and sig is 0). */
    [[noreturn]] inline void report (int sig, const CrashNote* stuck = nullptr) noexcept
    {
        // Another thread is already saying so: it ends the engine.
        if (reporting.test_and_set())
            for (;;)
                ::pause();

        // A second crash in here ends the engine at once, and so does
        // taking more than two seconds.
        for (int s : signals)
            ::signal (s, SIG_DFL);

        ::alarm (2);

        char line[800];
        size_t n = 0;
        const auto add = [&line, &n] (const char* s)
        {
            while (*s != 0 && n < sizeof (line) - 2)
                line[n++] = *s++;
        };

        const CrashNote* note = stuck != nullptr ? stuck : running;
        const char* what = stuck != nullptr ? playing : (note != nullptr ? doing : "");

        if (note == nullptr)
            if ((note = loading.load()) != nullptr)
                what = "loading";

        if (note != nullptr && note->length > 0 && note->length < sizeof (note->text))
        {
            memcpy (line, note->text, note->length);
            n = note->length;
        }
        else
        {
            add ("\n{\"event\": \"crashed\", \"plugin\": \"\", \"where\": \"\"");
        }

        add (", \"doing\": \"");
        add (what);
        add (stuck != nullptr ? "\", \"hung\": true, \"signal\": " : "\", \"signal\": ");
        char digits[4] = { char ('0' + (sig / 100) % 10), char ('0' + (sig / 10) % 10), char ('0' + sig % 10), 0 };
        add (sig >= 100 ? digits : (sig >= 10 ? digits + 1 : digits + 2));
        add ("}");
        line[n++] = '\n';

        // The window first, then the same line for whoever reads the log.
        auto unused = ::write (answerTo, line, n);
        unused = ::write (STDERR_FILENO, "sona-studio-engine crashed:", 27);
        unused = ::write (STDERR_FILENO, line, n);
        (void) unused;
        ::_exit (stuck != nullptr ? 75 : 128 + sig);
    }

    //==========================================================================
    // A plugin that never comes back with its block of sound.

    /* One for each thread that plays plugins: which plugin it handed a
       block to, and when. */
    struct Watch
    {
        std::atomic<bool> taken { false };
        std::atomic<const CrashNote*> note { nullptr };
        std::atomic<std::int64_t> since { 0 };
    };

    inline constexpr int maxWatches = 128;
    inline Watch watches[maxWatches];
    // Threads that are doing something else with a plugin than playing it,
    // and when the last of them was done.
    inline std::atomic<int> otherWork { 0 };
    inline std::atomic<std::int64_t> otherWorkEnded { 0 };

    inline std::int64_t nowMs() noexcept
    {
        timespec t {};
        ::clock_gettime (CLOCK_MONOTONIC_COARSE, &t);
        return std::int64_t (t.tv_sec) * 1000 + t.tv_nsec / 1000000;
    }

    /* This thread's watch (given back when the thread ends: each export
       runs on a thread of its own). */
    inline Watch* myWatch() noexcept
    {
        struct Holder
        {
            Holder() noexcept
            {
                for (auto& w : watches)
                {
                    bool free = false;

                    if (w.taken.compare_exchange_strong (free, true))
                    {
                        watch = &w;
                        break;
                    }
                }
            }

            ~Holder() noexcept
            {
                if (watch != nullptr)
                {
                    watch->note = nullptr;
                    watch->taken = false;
                }
            }

            Watch* watch = nullptr;
        };

        static thread_local Holder holder;
        return holder.watch;
    }

    inline void watchForStuckPlugins (int seconds)
    {
        std::thread ([limit = std::int64_t (seconds) * 1000]
        {
            for (;;)
            {
                ::usleep (250000);

                if (otherWork.load() != 0)
                    continue;

                const auto now = nowMs();

                for (auto& w : watches)
                {
                    const auto since = w.since.load();
                    const auto* note = w.note.load();

                    if (note == nullptr || now - std::max (since, otherWorkEnded.load()) <= limit)
                        continue;

                    // Still the same block, and nothing else going on?
                    if (w.since.load() == since && w.note.load() == note && otherWork.load() == 0)
                        report (0, note);
                }
            }
        }).detach();
    }

    inline void onSignal (int sig, siginfo_t*, void*)
    {
        report (sig);
    }

    /* A stack for the handler, on each thread that runs plugins: a plugin
       that ran out of stack leaves none to report on. */
    inline void ownStack() noexcept
    {
        static thread_local bool made = false;
        static thread_local char stack[64 * 1024];

        if (! std::exchange (made, true))
        {
            stack_t s {};
            s.ss_sp = stack;
            s.ss_size = sizeof (stack);
            ::sigaltstack (&s, nullptr);
        }
    }

    /* Called once, when the engine starts (not in the second process that
       only looks at plugins). */
    inline void install (int answerFd)
    {
        answerTo = answerFd;
        ownStack();

        struct sigaction action {};
        action.sa_sigaction = onSignal;
        action.sa_flags = SA_SIGINFO | SA_ONSTACK;
        sigemptyset (&action.sa_mask);

        for (int s : signals)
            ::sigaction (s, &action, nullptr);

        // An exception nobody caught, thrown on a thread of the engine's.
        std::set_terminate ([] { report (SIGABRT); });

        // And a plugin that never comes back while it plays.
        watchForStuckPlugins (juce::jlimit (1, 3600, juce::SystemStats::getEnvironmentVariable ("SONA_STUDIO_HANG_SECONDS", "15")
                                                           .getIntValue()));
    }

    /* While one of these lives, the thread is running that plugin. */
    struct Scope
    {
        Scope (const CrashNote& note, const char* what) noexcept
            : before (running), beforeDoing (doing)
        {
            begin (note, what);
        }

        Scope (te::Plugin&, const char* what) noexcept;     // below: a GuardedPlugin's own note

        ~Scope() noexcept
        {
            if (watch != nullptr)
            {
                watch->note = watchBefore;
            }
            else if (other)
            {
                otherWorkEnded = nowMs();
                --otherWork;
            }

            running = before;
            doing = beforeDoing;
        }

        void begin (const CrashNote& note, const char* what) noexcept
        {
            ownStack();
            running = &note;
            doing = what;

            if (what != playing)
            {
                // (Something that may take long, and may make the sound
                // wait: no plugin counts as stuck meanwhile.)
                other = true;
                ++otherWork;
            }
            else if ((watch = myWatch()) != nullptr)
            {
                watchBefore = watch->note.load();
                watch->since = nowMs();
                watch->note = &note;
            }
        }

        const CrashNote* before;
        const char* beforeDoing;
        Watch* watch = nullptr;
        const CrashNote* watchBefore = nullptr;
        bool other = false;

        JUCE_DECLARE_NON_COPYABLE (Scope)
    };

    /* While a plugin is being made (Plugins::loadExternal): it is named
       whichever thread crashes. */
    struct Loading
    {
        Loading (const CrashNote& note) noexcept  : scope (note, "loading"), before (loading.exchange (&note)) {}
        ~Loading() noexcept     { loading = before; }

        const Scope scope;
        const CrashNote* before;

        JUCE_DECLARE_NON_COPYABLE (Loading)
    };

    /* Runs something of a plugin's. An exception that comes out of the
       plugin is a crash like any other: it is reported here, while it is
       still known whose it was. */
    template <typename Function>
    void run (const CrashNote& note, const char* what, Function&& function)
    {
        const Scope scope (note, what);

        try
        {
            function();
        }
        catch (...)
        {
            report (SIGABRT);
        }
    }
}

//==============================================================================
inline juce::String plainName (const juce::PluginDescription& d);      // plugins.h

/* A VST3, VST2 or LV2 plugin, with its note. Tracktion makes its own
   ExternalPlugin for the type "vst"; this one is made under a type of its
   own (Plugins registers it), from the same description. */
class GuardedPlugin  : public te::ExternalPlugin
{
public:
    GuardedPlugin (te::PluginCreationInfo info)  : te::ExternalPlugin (info) {}

    static inline const char* xmlTypeName = "sonaGuardedPlugin";

    /* Makes the plugin (loading it, which is where many crash: the caller
       holds a Scope meanwhile). */
    static te::Plugin::Ptr create (te::Edit& edit, const juce::PluginDescription& desc, const CrashNote& who)
    {
        auto state = te::ExternalPlugin::create (edit.engine, desc);
        state.setProperty (te::IDs::type, xmlTypeName, nullptr);
        auto plugin = edit.getPluginCache().createNewPlugin (state);

        if (auto* guarded = dynamic_cast<GuardedPlugin*> (plugin.get()))
            guarded->note = who;

        return plugin;
    }

    juce::String getPluginType() override   { return xmlTypeName; }

    /* A VST2 plugin by its own name, not its file's (plugins.h). */
    juce::String getName() const override   { return plainName (desc); }

    void applyToBuffer (const te::PluginRenderContext& context) override
    {
        guard::run (note, guard::playing, [&] { te::ExternalPlugin::applyToBuffer (context); });
    }

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        guard::run (note, "starting", [&] { te::ExternalPlugin::initialise (info); });
    }

    void deinitialise() override
    {
        guard::run (note, "starting", [&] { te::ExternalPlugin::deinitialise(); });
    }

    void reset() override
    {
        guard::run (note, "starting", [&] { te::ExternalPlugin::reset(); });
    }

    void flushPluginStateToValueTree() override
    {
        const guard::Scope scope (note, "state");
        te::ExternalPlugin::flushPluginStateToValueTree();
    }

    void restorePluginStateFromValueTree (const juce::ValueTree& v) override
    {
        const guard::Scope scope (note, "state");
        te::ExternalPlugin::restorePluginStateFromValueTree (v);
    }

    CrashNote note;

private:
    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (GuardedPlugin)
};

inline guard::Scope::Scope (te::Plugin& plugin, const char* what) noexcept
    : before (running), beforeDoing (doing)
{
    if (auto* guarded = dynamic_cast<GuardedPlugin*> (&plugin))
        begin (guarded->note, what);
}
