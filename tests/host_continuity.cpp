// Compile the actual callback in this test only. No WASAPI endpoint,
// worker thread, wall clock scheduling or public offline device API.
#include "score/notation.h"
#include "../applications/desktop/app.cpp"
#include "../applications/windows/host.cpp"

namespace piano {
void expect(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

struct HostTest {
    desktop::app::Window window;
    Host& host = window.host;
    explicit HostTest(int rate) {
        auto& s = *host.state;
        s.info.rate = rate;
        s.instrument = std::make_unique<Piano>(rate);
        s.alive = true;
    }
    ~HostTest() {
        if (window.wnd) DestroyWindow(window.wnd);
    }
    void prepareWindow() {
        window.wnd = CreateWindowW(L"STATIC", L"", 0, 0, 0, 1, 1, HWND_MESSAGE, nullptr, GetModuleHandle(nullptr), nullptr);
        expect(window.wnd != nullptr, "message window");
        window.editor = ScoreEditor(Score{{{0., 1, 43, 122}, {0., 1, 60, 119}, {.3, 0, 43, 0}, {.3, 0, 60, 0}},
                                          .3, {}, std::make_shared<Notation>()});
    }
    // Deliver a control message after the final callback sampled its queues.
    void finishDuringPause(bool resume) {
        auto& s = *host.state;
        s.applyInputs(480, ticks());
        window.playPause();
        if (resume) window.playPause();
        float block[960];
        s.render(block, 480);
        s.transition.apply(block, 480);
    }
    std::vector<float> process(int frames, u64 start = ticks()) {
        std::vector<float> audio(2 * frames);
        host.state->synthesize(audio.data(), frames, start);
        host.state->publishObservation();
        return audio;
    }
    Mechanism action() const {
        Mechanism result;
        host.state->instrument->inspect(result);
        return result;
    }
    void disconnectMidi() {
        expect(host.state->midi.send({Release, Midi}), "queue MIDI disconnect");
    }
    // Synthetic QPC with 100 ticks per sample. Messages have the same
    // representation as those queued by receiveMidi.
    static u64 stamp(int sample) { return 1000000 + 100 * sample; }
    void arrive(Action action, int number, int value, int sample, int channel = 0) {
        expect(host.state->midi.send({action, number, value, stamp(sample), {}, channel}), "queue MIDI input");
    }
    std::vector<float> processAt(int frames, int end) {
        host.state->secondsPerTick = 1. / (100 * host.state->info.rate);
        return process(frames, stamp(end));
    }
    void saturateKey() { host.state->midiHeld[60][0] = UINT16_MAX; }

    // Optional offline probe. Time the callback's synthesis and observation
    // only. Exceeding a period here is not a measured device underrun.
    void midiBurst(int frames, int held, int cc, bool timed) {
        auto& s = *host.state;
        if (timed) host.preserveMidiTiming(true);
        for (int i = 0; i < held; ++i) host.note(21 + (37 * i) % 88, 82);
        processAt(frames, frames); // Keep setup and the initial attack out of the burst.
        LARGE_INTEGER frequency;
        QueryPerformanceFrequency(&frequency);
        const double budget = 1.e6 * frames / s.info.rate;
        constexpr int warmup = 16, runs = 201;
        std::array<double, runs> us{};
        std::vector<float> audio(frames * 2);
        int late = 0, missed = 0, splits = 0;
        for (int pass = 0; pass < warmup + runs; ++pass) {
            const int begin = (pass + 1) * frames;
            // CC67 changes future attacks without disturbing held notes.
            // Fill interior positions first. At 512, hit every frame, with ties.
            int final = 0;
            for (int i = 0; i < cc; ++i) {
                final = (pass + i + 1) % 128;
                arrive(Pedal, 67, final, begin + (i + 1) * frames / (cc + 1));
            }
            const auto before = s.inputSamples;
            const auto start = ticks();
            s.synthesize(audio.data(), frames, stamp(begin + frames));
            s.publishObservation();
            const auto elapsed = ticks() - start;

            // Count actual interior boundaries, not messages. A change in
            // the last pedal value tags each batch, including across wraps.
            int boundaries = 0;
            UINT32 previous = 0;
            for (unsigned i = 0; i < s.scheduledCount; ++i) {
                const auto offset = s.scheduled[i].offset;
                if (offset != previous) ++boundaries;
                previous = offset;
            }
            if (!pass) splits = boundaries;
            expect(splits == boundaries, "unstable MIDI split count");
            const auto d = s.instrument->diagnostics();
            expect(int(d.held) == held && std::all_of(audio.begin(), audio.end(),
                   [](float v) { return std::isfinite(v); }), "MIDI burst output");
            const bool dispatched = s.inputSamples - before == u64(cc) && !s.midi.pending() &&
                                    !s.drops && std::lround(d.soft * 127) == final;
            if (pass < warmup) {
                expect(dispatched, "MIDI burst warmup dispatch");
                continue;
            }
            const double cost = elapsed * 1.e6 / frequency.QuadPart;
            us[pass - warmup] = cost;
            late += cost > budget;
            missed += !dispatched;
        }
        std::sort(us.begin(), us.end());
        std::printf("%d,%d,%d,%d,%d,%d,%d,%.2f,%.2f,%.2f,%.2f,%.2f,%d,%d\n",
                    s.info.rate, frames, held, cc, int(timed), splits, runs, budget, us[runs / 2],
                    us[runs * 95 / 100], us[runs * 99 / 100], us.back(), late, missed);
        std::fflush(stdout);
        expect(!missed, "MIDI burst dispatch");
    }
};

void midiStagger() {
    HostTest live(48000), reference(48000);
    live.host.preserveMidiTiming(true);
    live.arrive(Note, 60, 90, 0);
    live.arrive(Note, 67, 90, 240);
    reference.host.note(60, 90);
    auto first = reference.process(240);
    reference.host.note(67, 90);
    auto second = reference.process(240);
    first.insert(first.end(), second.begin(), second.end());
    expect(live.processAt(480, 480) == first, "preserve 5 ms MIDI stagger in 10 ms block");
    expect(live.host.stats().midiOffsetMs == 2.5, "mean extra MIDI offset");
    live.host.preserveMidiTiming(false);
    live.arrive(Note, 72, 88, 950);
    reference.host.note(72, 88);
    expect(live.processAt(480, 960) == reference.process(480) && !live.host.stats().midiOffsetMs,
           "disable timing at next block, do not delay lone note");
}

void midiIntervals(int rate) {
    HostTest live(rate), reference(rate);
    struct Input {
        int stamp, offset;
        Action action;
        int a, b, channel{};
    };
    // Split an immediate reference exactly at the expected positions.
    auto compare = [&](int frames, int end, std::initializer_list<Input> inputs) {
        std::vector<float> wanted;
        int position = 0;
        auto advance = [&](int to) {
            if (position == to) return;
            auto audio = reference.process(to - position);
            wanted.insert(wanted.end(), audio.begin(), audio.end());
            position = to;
        };
        for (const auto& e : inputs) {
            live.arrive(e.action, e.a, e.b, e.stamp, e.channel);
            advance(e.offset);
            const int status = e.action == Pedal ? 0xb0 : 0x90;
            reference.host.receiveMidi(status | e.channel | (e.a << 8) | (e.b << 16));
        }
        advance(frames);
        expect(live.processAt(frames, end) == wanted, "MIDI split-block PCM");
    };
    compare(64, 64, {{63, 0, Note, 43, 84}}); // Default, isolated attack.
    live.host.preserveMidiTiming(true);
    compare(127, 191, {{-30, 0, Note, 43, 0}, {185, 121, Note, 60, 89}});
    compare(353, 544, {{196, 5, Pedal, 67, 105}, {196, 5, Note, 64, 107},
                       {201, 10, Note, 67, 93}, {220, 29, Pedal, 66, 127},
                       {236, 45, Note, 67, 0}, {237, 46, Note, 67, 105, 3},
                       {245, 54, Note, 67, 0, 3}, {240, 54, Pedal, 67, 0},
                       {544, 352, Pedal, 64, 117}, {549, 352, Note, 60, 0}});
    expect(live.action().courses[67 - 21].strike == 2 && !live.host.stats().keys[67], "quick off/on/off");
    compare(1, 545, {{545, 0, Pedal, 66, 0}});
    compare(480, 1037, {{546, 0, Note, 64, 0}, {596, 39, Pedal, 64, 0}}); // 12 samples late.
    compare(1500, 2537, {});
    expect(!live.host.stats().drops, "timed input retained");
}

void midiWithSong() {
    const Score score{{{.015, 1, 60, 97}, {.018, 2, 64, 48}, {.03, 0, 60, 0}}, .1};
    HostTest live(48000), reference(48000);
    live.host.preserveMidiTiming(true);
    live.host.play(score);
    reference.host.play(score);
    expect(live.process(480) == reference.process(480), "score prefix");
    live.arrive(Note, 60, 73, 720);
    live.arrive(Note, 60, 0, 810);
    auto expected = reference.process(240);
    reference.host.receiveMidi(0x00493c90);
    auto attack = reference.process(90);
    reference.host.receiveMidi(0x00003c80);
    auto tail = reference.process(150);
    expected.insert(expected.end(), attack.begin(), attack.end());
    expected.insert(expected.end(), tail.begin(), tail.end());
    expect(live.processAt(480, 960) == expected && live.host.position() == .02 &&
               live.host.stats().keys[60] == 97 && live.host.stats().sustain == 48,
           "interleave with score, MIDI first on tie, song keeps key");
}

void midiInterruptions() {
    const Score score{{{0., 1, 60, 84}, {.03, 0, 60, 0}}, .1};
    HostTest test(48000);
    auto& host = test.host;
    host.preserveMidiTiming(true);
    host.play(score);
    test.process(480);
    host.pause();
    test.arrive(Note, 64, 99, 770);
    test.processAt(480, 960);
    expect(host.paused() && host.stats().keys[64] && !host.stats().keys[60], "pause with MIDI takeover");
    host.play(score, .05);
    test.arrive(Note, 64, 0, 1290);
    test.processAt(480, 1440);
    expect(host.playing() && !host.stats().keys[64] && !host.stats().keys[60] &&
               std::abs(host.position() - .06) < 1.e-8, "seek after MIDI release");
    host.pause();
    test.processAt(480, 1920);
    test.arrive(Note, 65, 96, 2300);
    test.processAt(480, 2400);
    expect(host.paused() && host.stats().keys[65], "MIDI takeover from frozen transport");
    host.note(65, 85);
    test.arrive(Note, 65, 0, 2700);
    test.processAt(480, 2880);
    expect(host.stats().keys[65] == 85 && !host.stats().midiOffsetMs, "local ownership, no deferred control");
}

void midiRecovery() {
    HostTest test(48000);
    auto& host = test.host;
    host.preserveMidiTiming(true);
    auto silent = [&] {
        auto audio = test.processAt(480, 480);
        expect(std::all_of(audio.begin(), audio.end(), [](float x) { return x == 0; }) &&
                   !host.stats().lastPitch && !host.stats().sustain, "pending MIDI survived recovery");
    };
    test.arrive(Note, 60, 97, 240);
    host.panic();
    silent();
    test.arrive(Pedal, 64, 100, 240);
    test.saturateKey();
    test.arrive(Note, 60, 97, 300);
    silent();
    for (int i = 0; i < 512; ++i) test.arrive(Pedal, 64, 89, i);
    host.receiveMidi(0x00643c90);
    silent();
    silent();
    expect(host.stats().drops == 2 && !host.stats().midiOffsetMs, "counter and ring overflow reset");
    for (int i = 0; i < 512; ++i) test.arrive(Pedal, 64, i % 128, i);
    test.processAt(512, 512);
    expect(host.stats().sustain == 127 && host.stats().drops == 2 && host.stats().midiOffsetMs > 0,
           "full queue without overflow");
}

void midiOverlap(int channel) {
    HostTest live(48000), reference(48000);
    auto send = [&](int status, int value) {
        live.host.receiveMidi(status | (60 << 8) | (value << 16));
    };
    live.host.observe(true);
    reference.host.observe(true);
    // Reference is the event sequence produced by the SMF reader when a
    // second Note On interrupts an earlier note of the same pitch.
    send(0x90, 71);
    reference.host.note(60, 71);
    expect(live.process(4800) == reference.process(4800), "initial MIDI note");
    send(0x90 + channel, 108);
    reference.host.note(60, 0);
    reference.host.note(60, 108);
    auto attack = live.process(480);
    auto canonical = reference.process(480);
    send(0x80, 42);
    auto tail = live.process(1920);
    const auto c = live.action().courses[60 - 21];
    expect(c.held && c.strike == 2 && c.lift > .99f && live.host.stats().keys[60] == 108,
           "earlier MIDI note-off cut off a later strike");
    expect(attack == canonical && tail == reference.process(1920), "MIDI retrigger differs from SMF events");
    send(0x8e, 0); // stray release from an unrelated channel
    expect(live.process(2400) == reference.process(2400), "unmatched MIDI release");
    send(0x90 + channel, 0);
    reference.host.note(60, 0);
    expect(live.process(4800) == reference.process(4800) && !live.host.stats().keys[60] &&
               !live.action().courses[60 - 21].held, "last matching release lowers the damper");
}

void midiOwnership(bool timed) {
    HostTest t(48000);
    t.host.preserveMidiTiming(timed);
    auto send = [&](int status, int number, int value) {
        t.host.receiveMidi(status | (number << 8) | (value << 16));
    };
    t.host.observe(true);
    t.host.note(47, 55);
    send(0x92, 47, 63);
    send(0x92, 60, 84);
    send(0x96, 60, 90);
    send(0x96, 60, 93);
    send(0x96, 72, 81);
    send(0xb6, 64, 113);
    send(0xb2, 64, 42);
    send(0xb6, 67, 127);
    send(0xb6, 123, 0);
    t.process(960);
    auto s = t.host.stats();
    expect(s.keys[60] && !s.keys[72] && s.sustain == 42 && !s.soft &&
               s.mechanism.courses[39].strike == 3, "CC123 keeps other channels without an extra strike");
    send(0x82, 60, 0);
    send(0xb2, 121, 0);
    t.process(240);
    s = t.host.stats();
    expect(s.keys[47] == 63 && !s.keys[60] && !s.sustain, "controller reset keeps live notes");
    send(0x9f, 108, 127);
    send(0xb2, 120, 0);
    t.process(240);
    s = t.host.stats();
    expect(s.keys[47] == 55 && s.keys[108], "CC120 respects local and other channel ownership");
    send(0x90, 21, 32);
    send(0xbf, 66, 127);
    t.disconnectMidi();
    t.process(480);
    s = t.host.stats();
    expect(s.keys[47] && !s.keys[108] && !s.keys[21] && !s.sostenuto, "disconnect releases all MIDI channels");
    expect(!s.midiOffsetMs, "mixed UI, resets and disconnect preserve immediate ordering");
    for (int reset : {0, 1, 2}) {
        if (reset == 1) {
            send(0x9f, 108, 71);
            t.process(480);
            t.host.panic();
        } else if (reset == 2) {
            for (int i = 0; i < 513; ++i) send(0x9f, 108, 71);
        }
        t.process(480);
        send(0x90, 108, 69);
        send(0x80, 108, 0);
        t.process(480);
        expect(!t.host.stats().keys[108], "MIDI holds survived reset");
    }
    expect(t.host.stats().drops, "MIDI overflow exercised");
}

void traceDelivery() {
    HostTest test(48000);
    auto& host = test.host;
    host.observe(true);
    host.note(21, 1);
    test.process(960);
    auto s = host.stats();
    expect(s.mechanism.courses[0].strike && !s.contact(21), "overview omits sample transfer");
    host.watchContact(21);
    host.receiveMidi(0x00643c90);
    test.process(960);
    s = host.stats();
    expect(s.contact(21) && s.contact(21)->complete && s.contact(21)->truncated &&
               s.contact(21)->count == 384 && s.contact(60) && s.contact(60)->peak > 1 &&
               !s.contact(61) && !s.contact(0), "inspect the previous blow and a new MIDI strike");
    const auto strike = s.contact(21)->strike;
    host.note(21, 0);
    host.note(21, 115);
    test.process(1);
    s = host.stats();
    expect(s.contact(21) && s.contact(21)->strike != strike && !s.contact(21)->complete &&
               !s.contact(60), "never combine two strikes");
    host.observe(false);
    host.observe(true);
    test.process(960);
    s = host.stats();
    expect(!s.contact(21) && s.mechanism.courses[0].strike, "rapid resubscribe drops old traces");
    host.panic();
    test.process(1);
    Score score{{{0., 1, 21, 99}, {.2, 0, 21, 0}}, .4};
    host.play(score);
    test.process(1920);
    host.pause();
    test.process(192);
    s = host.stats();
    expect(host.paused() && s.contact(21) && s.contact(21)->complete, "inspect score on pause");
    host.watchContact(0);
    test.process(192);
    s = host.stats();
    expect(!s.contact(21) && !s.contacts.recent.midi, "hide plot");
    host.watchContact(21);
    test.process(192);
    s = host.stats();
    expect(s.contact(21) && s.contact(21)->complete, "inspect a frozen blow");
    host.play(score, .3);
    test.process(192);
    s = host.stats();
    expect(!s.contact(21) && !s.contacts.recent.midi, "seek clears previous blow");
    host.halt();
    test.process(192);
}

void guidedTransport() {
    using namespace desktop;
    HostTest t(48000);
    t.prepareWindow();
    auto& w = t.window;
    w.editor = ScoreEditor(notation::decode(
        "tempo 0 60\nsection 0 first\nn 0 C4 0.05 38\nsection 1 second\nn 1.1 C4 0.05 97\nend 2",
        notation::Format::Piano));
    static constexpr GuideCue cues[] = {{0, Panel::Force, 60, false, L"test"}};
    w.ui.tour.cues = cues;
    w.activate(Guide);
    w.playPause();
    t.process(1440);
    w.update();
    auto& first = w.ui.tour.first;
    expect(first.trace.midi == 60 && !w.stats.pendingTransport, "guide sees initial blow");
    const float soft = first.speed;
    w.playPause();
    t.process(480);
    w.update();
    expect(t.host.paused() && first.speed == soft, "guide retains reference while paused");
    w.playPause();
    t.process(96);
    w.update();
    w.activate(NextSection);
    w.update(); // No callback has consumed Begin. The old strike is still readable.
    expect(w.stats.pendingTransport && !first.trace.midi, "old blow at new position");
    t.process(2400);
    w.update();
    expect(!w.stats.pendingTransport && !first.trace.midi, "silent start of second section");
    t.process(4200);
    w.update();
    expect(first.trace.midi == 60 && first.speed > soft, "new reference after seek");
    for (int i = 0; i < 500; ++i) t.process(480); // Include the four-second acoustic tail.
    w.update();
    expect(!t.host.playing() && !w.ui.tour.start && !first.trace.midi, "end clears section threshold");
    w.playPause();
    t.process(1440);
    w.update();
    expect(first.trace.midi == 60 && first.speed == soft, "guide captures again on replay");
    w.editor.editVelocity(0, 64);
    w.activate(Undo);
    expect(!first.trace.midi && w.ui.tour.enabled, "undo clears reference");
    w.activate(HigherKey);
    expect(!w.ui.tour.enabled && !w.ui.follow && w.ui.focusKey == 61, "manual override");
}

void guidedHeldKey() {
    using namespace desktop;
    HostTest t(48000);
    t.prepareWindow();
    auto& w = t.window;
    auto advance = [&](int ms) {
        t.process(48 * ms);
        w.update();
    };
    // Inside's force comparison. Seek during the first C4.
    w.editor = ScoreEditor(notation::decode(
        "tempo 0 60\nn 8.25 C4 0.55 90\nsweep soft 9.25 9.82 0 127\nn 10.25 C4 0.55 90\nend 12",
        notation::Format::Piano));
    static constexpr GuideCue cues[] = {{240, Panel::Force, 60, false, L"Inside"}};
    w.ui.tour.cues = cues;
    w.activate(Guide);
    w.offset = 8.5;
    w.playPause();
    advance(30);
    const auto& first = w.ui.tour.first;
    const auto* trace = w.stats.contact(60);
    expect(trace && trace->complete && trace->count && !w.stats.pendingTransport &&
               w.stats.contacts.restored(60) && !first.trace.midi, "restored C4 visible but not a reference");
    const auto restored = trace->strike;
    t.host.watchContact(62);
    advance(300); // The last strike remains C4 after its release at 8.80.
    expect(!w.stats.keys[60] && w.stats.contacts.recent.midi == 60 && w.stats.contacts.restored(60) &&
               !first.trace.midi, "released restored blow in the recent slot");
    t.host.note(62, 71);
    advance(30);
    expect(w.stats.contact(62) && !w.stats.contacts.restored(62) && w.stats.contacts.restored(60) &&
               !first.trace.midi, "another pitch cannot relabel a restored blow");
    t.host.note(62, 0);
    advance(1430); // 10.29, after the second C4.
    expect(first.trace.midi == 60 && first.trace.strike != restored && first.shift == 1 &&
               !w.stats.contacts.restored(60), "real soft-pedal strike becomes the reference");
    w.offset = 8.5;
    w.seek();
    advance(30);
    expect(!first.trace.midi && w.stats.contacts.restored(60), "repeat seek clears the reference");
    w.offset = 8.25;
    w.seek();
    advance(30);
    expect(first.trace.midi == 60 && first.shift == 0 && !w.stats.contacts.restored(60),
           "an actual onset exactly at the seek position remains eligible");
}

void traceFollow() {
    Score score{{{0., 1, 60, 90}, {.2, 1, 62, 89}, {.23, 1, 64, 76},
                 {.3, 0, 60, 0}, {.3, 0, 62, 0}, {.3, 0, 64, 0}}, .4};
    HostTest test(48000);
    test.prepareWindow();
    auto& window = test.window;
    window.activate(desktop::Inside);
    window.activate(desktop::ForcePanel);
    test.host.play(score);
    test.process(8000);
    window.update();
    expect(window.ui.focusKey == 60 && window.stats.contact(60), "starting trace");
    test.process(2112);
    window.update();
    expect(window.ui.focusKey == 62 && window.stats.contact(62), "follow next blow");
    test.process(1440);
    window.update();
    expect(window.ui.focusKey == 62 && window.stats.lastPitch == 64 &&
               window.stats.contact(62) && window.stats.contact(64),
           "keep focused trace after a fast following blow");
    test.host.pause();
    test.process(192);
    window.update();
    window.activate(desktop::Follow);
    expect(!window.ui.follow && window.ui.focusKey == 62, "pause and pin");
    window.activate(desktop::Follow);
    expect(window.ui.follow && window.ui.focusKey == 64, "follow most recent attack while paused");
}

Score passage() {
    return {{{0., 2, 67, 100}, {0., 1, 43, 89}, {.02, 2, 66, 127}, {.04, 0, 43, 0},
             {.05, 2, 67, 0}, {.06, 2, 64, 118}, {.07, 1, 60, 83}, {.08, 1, 72, 91},
             {.10, 0, 72, 0}, {.30, 0, 60, 0}, {.35, 2, 66, 0}, {.45, 2, 64, 0},
             {.60, 1, 46, 92}, {.7, 0, 46, 0}}, .7};
}

void continuous(int rate, int at) {
    const auto score = passage();
    HostTest reference(rate), test(rate);
    auto& host = test.host;
    reference.host.play(score);
    host.play(score);
    const auto before = test.process(at);
    expect(before == reference.process(at), "uninterrupted prefix");
    const auto initial = test.action();
    const auto position = host.position();
    host.pause();
    const auto edge = test.process(1);
    expect(edge[0] == before[before.size() - 2] && edge[1] == before.back(), "pause edge");
    test.process(rate / 250);
    host.receiveMidi(0x80 | (60 << 8)); // unmatched live release
    const auto silence = test.process(rate / 2);
    expect(std::all_of(silence.begin(), silence.end(), [](float x) { return x == 0; }), "pause silence");
    const auto held = test.action();
    expect(host.paused() && !host.playing() && host.position() == position &&
               held.frame == initial.frame && held.generation == initial.generation &&
               held.rail == initial.rail && held.soft == initial.soft, "frozen clock and pedals");
    if (at == rate / 5)
        expect(held.courses[43 - 21].latched && held.courses[60 - 21].held &&
                   !held.courses[72 - 21].held && held.courses[72 - 21].vibration > 0 &&
                   host.stats().sustain == 118 && host.stats().sostenuto == 127, "three different holds");
    host.resume();
    int total = 0;
    float peak = 0;
    for (int block : {1, 71, 127, 59, 343, 113, rate / 4}) {
        auto audio = test.process(block);
        auto control = reference.process(block);
        if (!total) expect(!audio[0] && !audio[1], "resume edge");
        for (int i = 0; i < block * 2; ++i) {
            if (total + i / 2 >= rate / 250) {
                expect(std::memcmp(&audio[i], &control[i], sizeof(float)) == 0, "waveform after ramp");
                peak = std::max(peak, std::abs(audio[i]));
            } else
                expect(std::abs(audio[i]) <= std::abs(control[i]), "bounded fade-in");
        }
        total += block;
        const auto actual = test.action(), wanted = reference.action();
        expect(host.playing() && !host.paused() && host.position() == reference.host.position() &&
                   actual.frame == wanted.frame && actual.generation == wanted.generation, "resume clock");
        for (int k = 0; k < 88; ++k) {
            const auto &a = actual.courses[k], &b = wanted.courses[k];
            expect(a.strike == b.strike && a.elapsed == b.elapsed && a.impact == b.impact &&
                       a.vibration == b.vibration && a.lift == b.lift && a.latched == b.latched, "no restrike");
        }
    }
    expect(peak > 1.e-7f, "nontrivial reference tail");
    std::printf("%d Hz pause=%d matched=%d stereo frames peak=%g\n", rate, at, total - rate / 250, peak);
}

void terminalBlock(int race, bool paint) {
    HostTest test(48000);
    test.prepareWindow();
    auto& w = test.window;
    w.offset = 4.29;
    w.playPause();
    test.process(240);
    w.update();
    if (race) {
        test.finishDuringPause(race == 2);
        test.process(480);
    } else {
        w.playPause();
        test.process(480);
        w.update();
        expect(test.host.paused() && w.offset == 4.295, "five milliseconds from end");
        w.playPause();
        test.process(480);
    }
    expect(!test.host.playing() && !test.host.paused() && test.host.position() >= 4.3, "natural end wins");
    if (paint) {
        w.update();
        expect(w.offset == 0, "rewind even if resume completed before timer");
    }
    w.playPause();
    test.process(480);
    expect(test.host.playing() && test.host.position() == .01 && test.host.stats().keys[43], "restart from zero");
}

void discontinuity(int mode) {
    HostTest test(48000);
    test.prepareWindow();
    auto& w = test.window;
    w.playPause();
    const auto prefix = test.process(4800);
    switch (mode) {
    case 0: w.pauseForEdit(); break;
    case 1: test.host.playSnapshot(w.editor.snapshot(), 1.); break;
    case 2: w.playPause(); test.host.note(71, 90); break;
    case 3: test.host.note(71, 90); w.playPause(); break;
    case 4: test.host.panic(); break;
    }
    const auto out = test.process(480);
    if (mode == 4) {
        expect(std::all_of(out.begin(), out.end(), [](float x) { return x == 0; }), "immediate panic");
        return;
    }
    expect(std::abs(prefix.back()) > .01f && prefix.back() == out[1] && prefix[prefix.size() - 2] == out[0],
           "smooth transport edge on both channels");
    if (mode < 2)
        expect(std::all_of(out.begin() + 384, out.end(), [](float x) { return x == 0; }), "bounded transition");
    else
        expect(test.host.stats().keys[71] == 90, "same-block takeover keeps live attack");
}

void seekAfterLive(bool rewind, bool held) {
    HostTest test(48000);
    test.prepareWindow();
    auto& w = test.window;
    w.playPause();
    test.process(4800);
    test.host.note(71, 90);
    test.process(480);
    w.playPause();
    test.process(480);
    if (!held) test.host.note(71, 0);
    test.process(480);
    if (rewind) {
        w.activate(desktop::Rewind);
        test.process(480);
    }
    w.layout.resize(1400, 900, false);
    const auto p = w.layout.progress();
    w.ui.mx = (p.left + p.right) / 2;
    w.ui.my = (p.top + p.bottom) / 2;
    w.activate(desktop::Timeline);
    test.process(480);
    w.update();
    w.playPause();
    const auto out = test.process(480);
    expect(std::abs(test.host.position() - 2.16) < .001, "seek survived GUI timer");
    if (held)
        expect(test.host.stats().keys[71] && test.action().courses[71 - 21].strike == 1, "held live note preserved");
    else
        expect(!test.host.stats().lastPitch && std::all_of(out.begin(), out.end(), [](float x) { return x == 0; }),
               "released mixed tail discarded before rest");
}

void commands() {
    HostTest test(48000);
    auto& host = test.host;
    auto score = std::make_shared<Score>(passage());
    std::weak_ptr<const Score> old = score;
    host.playSnapshot(std::move(score));
    test.process(9600);
    host.pause();
    host.resume();
    test.process(48);
    expect(test.action().frame == 9648 && !old.expired(), "coalesced pair");
    for (int i = 0; i < 16; ++i) {
        host.pause();
        host.resume();
    }
    bool rejected = false;
    try {
        host.pause();
    } catch (const std::runtime_error&) {
        rejected = true;
    }
    test.process(48);
    expect(rejected && host.playing() && !host.paused() && !old.expired(), "queue full retains score");
    host.pause();
    test.process(500);
    host.note(61, 88);
    host.receiveMidi(0x90 | (72 << 8) | (92 << 16));
    host.receiveMidi(0xb0 | (64 << 8) | (87 << 16));
    test.process(2400);
    auto keys = host.stats();
    expect(!keys.keys[60] && keys.keys[61] == 88 && keys.keys[72] == 92 &&
               keys.sustain == 87 && !keys.sostenuto && !test.action().courses[43 - 21].strike,
           "live takeover without stale sustain");
    host.resume();
    test.process(48);
    keys = host.stats();
    expect(!old.expired() && keys.keys[60] == 83 && keys.keys[61] && keys.keys[72] && keys.sustain == 118,
           "seek fallback preserves live keys");
    host.pause();
    test.process(100);
    keys = host.stats();
    expect(!keys.keys[60] && keys.keys[61] && keys.keys[72] && keys.sustain == 87, "live input never frozen");
    host.note(61, 0);
    host.receiveMidi(0xb0 | (123 << 8));
    test.process(100);
    host.resume();
    test.process(200);
    host.pause();
    test.process(200);
    auto replacement = std::make_shared<Score>(Score{{{.3, 1, 84, 78}, {.4, 0, 84, 0}}, .4});
    host.playSnapshot(replacement, .1);
    host.pause();
    expect(host.position() == .1, "pending seek position");
    test.process(200);
    host.resume();
    const auto clean = test.process(512);
    expect(std::all_of(clean.begin(), clean.end(), [](float x) { return x == 0; }) &&
               !host.stats().lastVelocity && host.position() > .1, "no previous score");
    host.playSnapshot(replacement, .32);
    test.process(100);
    expect(old.expired() && host.stats().keys[84], "release older snapshots");
    host.playSnapshot(replacement, .1);
    host.pause();
    host.resume();
    test.process(100);
    expect(host.position() < .11 && !host.stats().keys[84], "same snapshot, new seek");
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.pause();
    test.process(100);
    host.halt();
    host.resume();
    test.process(100);
    expect(!host.paused() && !host.playing() && !host.stats().keys[84], "halt discards pause");
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.halt();
    host.note(55, 87);
    test.process(100);
    expect(host.stats().keys[55] && !test.action().courses[84 - 21].strike, "same-buffer edit preview");
    host.note(55, 0);
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.pause();
    host.panic();
    host.resume();
    test.process(100);
    expect(!host.stats().lastVelocity && !host.playing(), "panic cancels pause");
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.pause();
    test.process(100);
    for (int i = 0; i < 513; ++i) host.note(60, 80);
    test.process(100);
    expect(host.stats().drops && !host.stats().lastVelocity && !host.stats().keys[60], "overflow recovery");
    host.resume();
    test.process(100);
    expect(host.stats().keys[84] && !host.stats().keys[60], "overflow discarded previous instrument");
}
} // namespace piano

int main(int argc, char** argv) try {
    if (argc == 2 && std::strcmp(argv[1], "--midi-burst") == 0) {
        std::puts("rate,frames,held,cc67,timed,splits,blocks,budget_us,p50_us,p95_us,p99_us,max_us,"
                  "over_budget_blocks,missed_dispatch_blocks");
        for (int frames : {480, 128})
            for (int held : {0, 8, 32, 88})
                for (int cc : {0, 8, 64, 512})
                    for (bool timed : {false, true}) piano::HostTest(48000).midiBurst(frames, held, cc, timed);
        return 0;
    }
    piano::midiStagger();
    for (int rate : {44100, 48000, 96000}) piano::midiIntervals(rate);
    piano::midiWithSong();
    piano::midiInterruptions();
    piano::midiRecovery();
    for (int ch : {1, 0, 15}) piano::midiOverlap(ch);
    for (bool timed : {false, true}) piano::midiOwnership(timed);
    piano::traceDelivery();
    piano::traceFollow();
    piano::guidedTransport();
    piano::guidedHeldKey();
    for (int rate : {44100, 48000, 96000})
        for (int frame : {rate / 5, rate * 3 / 5, rate * 4 / 5}) piano::continuous(rate, frame);
    for (int race : {0, 1, 2})
        for (bool paint : {false, true}) piano::terminalBlock(race, paint);
    for (int mode = 0; mode < 5; ++mode) piano::discontinuity(mode);
    for (bool rewind : {false, true})
        for (bool held : {false, true}) piano::seekAfterLive(rewind, held);
    piano::commands();
    return 0;
} catch (const std::exception& e) {
    std::fprintf(stderr, "%s\n", e.what());
    return 1;
}
