// Compile the actual callback in this test only. No WASAPI endpoint,
// worker thread, wall clock scheduling or public offline device API.
#include "score/notation.h"
#include <fstream>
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
    // Last control-side check succeeds. WinMM then delivers both edges
    // while the worker consumes a packet that cannot see Begin yet.
    void deliverAcrossTap() {
        auto& s = *host.state;
        auto job = std::move(s.loading);
        auto ready = job->result.get();
        expect(ready && s.midiAttacks == job->input, "unexpected gesture before handoff");
        host.receiveMidi(0x91 | (74 << 8) | (89 << 16));
        host.receiveMidi(0x81 | (74 << 8));
        process(480);
        s.submit(std::move(job->score), job->target, ready.get());
        s.sent = s.request.generation;
        s.exchange = std::move(ready);
    }
    // Synthetic QPC with 100 ticks per sample. Messages have the same
    // representation as those queued by receiveMidi.
    static u64 stamp(int sample) { return 1000000 + 100 * sample; }
    void arriveLocal(int sample, std::uint8_t off) {
        expect(host.state->ui.send({Note, 60, 0, stamp(sample), {}, -1, off}), "queue local release");
    }
    void arrive(Action action, int number, int value, int sample, int channel = 0, std::uint8_t off = 0) {
        expect(host.state->midi.send({action, number, value, stamp(sample), {}, channel, off}), "queue MIDI input");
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

void releaseGesture(bool timed) {
    HostTest t(48000);
    t.host.observe(true);
    t.host.preserveMidiTiming(timed);
    auto send = [&](int status, int value) { t.host.receiveMidi(status | (60 << 8) | (value << 16)); };
    auto key = [&] { return t.action().courses[39]; };
    send(0x91, 80);
    t.process(480);
    send(0x81, 1); // Still opt-out at receipt.
    t.window.setMidiRelease(true);
    t.process(480);
    expect(!key().held && !key().releaseVelocity, "fixed low 8n unsafe by default");
    send(0x91, 80);
    send(0x92, 82);
    send(0x81, 32);
    t.process(480);
    expect(key().held && !key().releaseVelocity, "first owner's release leaked");
    send(0x82, 1);
    t.window.setMidiRelease(false);
    t.process(480);
    expect(!key().held && key().releaseVelocity == 1 && key().returnDelay == .045f &&
               t.host.stats().mechanism.courses[39].releaseVelocity == 1, "last owner lost measured 8n");
    t.window.setMidiRelease(true);
    for (int status : {0x90, 0xb0, -1}) {
        send(0x90, 75);
        t.process(480);
        if (status == 0x90) send(0x90, 0);
        else if (status == 0xb0) t.host.receiveMidi(0xb0 | (123 << 8));
        else t.disconnectMidi();
        t.process(480);
        expect(!key().held && !key().releaseVelocity && key().returnDelay == 0, "invented release velocity");
    }
    t.host.note(60, 78);
    send(0x90, 85);
    send(0x80, 5);
    t.process(480);
    expect(key().held && !key().releaseVelocity, "live 8n overrode held local key");
    t.host.note(60, 0);
    t.process(480);
    expect(!key().held && !key().releaseVelocity, "live 8n carried to final local release");
    // Either order within a single write must agree with the same
    // releases separated by a callback. MIDI remains the tie breaker.
    for (int order : {-1, 1, 0}) {
        for (bool split : {false, true}) {
            if (!order && split) continue;
            t.host.note(60, 78);
            send(0x90, 85);
            t.process(480);
            if (order < 0) {
                t.arrive(Note, 60, 0, 100, 0, 1);
                if (split) t.processAt(160, 160);
                t.arriveLocal(200, 0);
            } else {
                t.arriveLocal(100, 0);
                if (split) t.processAt(160, 160);
                t.arrive(Note, 60, 0, order ? 200 : 100, 0, 1);
            }
            t.processAt(split ? 320 : 480, 480);
            expect(!key().held && key().releaseVelocity == int(order >= 0),
                   "source order overrode the last finger to leave the key");
        }
    }
}

void localRelease() {
    HostTest t(48000);
    auto& w = t.window;
    auto key = [&] { return t.action().courses[39]; };
    w.key('N', true);
    w.pianoKey('A', true);
    t.process(480);
    w.pianoKey('A', false);
    t.process(480);
    expect(key().releaseVelocity == 1 && !key().held, "N and PC key up");
    w.pianoKey('A', true);
    w.key('N', false);
    w.pianoKey('A', false);
    t.process(480);
    expect(!key().releaseVelocity && !key().held, "N released before finger");
    for (bool play : {true, false}) {
        w.key('N', true);
        w.mouseNote = 60;
        t.host.note(60, 90);
        w.endDrag(play);
        t.process(480);
        expect(key().releaseVelocity == int(play) && !key().held, "mouse-up versus cancellation");
    }
    w.pianoKey('A', true);
    w.releaseLocal();
    t.process(480);
    expect(!w.ui.slowRelease && !key().held && !key().releaseVelocity, "releaseLocal cleared N");
}

void compareReleases(int rate) {
    HostTest live(rate), song(rate), local(rate), old(rate);
    live.host.preserveMidiTiming(true);
    const int at = rate / 5, split = 173, block = 471;
    Score score{{{0., 1, 60, 82}, {double(at + split)/rate, 0, 60, 1}}, .5};
    song.host.play(score);
    live.arrive(Note, 60, 82, 0);
    local.host.note(60, 82);
    old.host.note(60, 82);
    auto first = live.processAt(at, at);
    expect(first == local.process(at) && old.process(at) == first, "release changed earlier sound");
    song.process(at); // startup transition
    live.arrive(Note, 60, 0, at + split, 0, 1);
    auto part = live.processAt(block, at + block);
    auto direct = local.process(split);
    local.host.note(60, 0, 1);
    auto rest = local.process(block - split);
    direct.insert(direct.end(), rest.begin(), rest.end());
    old.process(split);
    old.host.note(60, 0);
    old.process(block - split);
    expect(part == direct && song.process(block) == part, "sample offset on guided return");
    auto tail = live.process(rate / 10);
    expect(local.process(rate / 10) == tail && song.process(rate / 10) == tail &&
               old.process(rate / 10) != tail, "guided return lost between playback routes");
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
    expect(s.mechanism.courses[0].strike && !s.contact(21) && !s.unison(21), "overview omits sample transfer");
    host.watchUnison(21);
    test.process(1);
    s = host.stats();
    expect(s.unison(21) && s.unison(21)->wires == 1 && !s.contact(21), "sample wires without trace transfer");
    host.watchContact(21);
    host.receiveMidi(0x00643c90);
    test.process(960);
    s = host.stats();
    expect(s.contact(21) && s.contact(21)->complete && s.contact(21)->truncated &&
               s.contact(21)->count == 384 && s.contact(60) && s.contact(60)->peak > 1 &&
               !s.contact(61) && !s.contact(0), "inspect the previous blow and a new MIDI strike");
    expect(s.unison(21) && s.unison(60) && s.unison(60)->strike == s.contact(60)->strike &&
               !s.unison(61) && !s.unison(109) && !s.unison(0), "unison focus and recent MIDI strike");
    host.watchUnison(0);
    host.watchUnison(21);
    s = host.stats();
    expect(!s.measured(21) && !s.measured(60) && !s.unison(21) && !s.unison(60) && s.contact(21),
           "reopening waits for the next modal frame");
    const auto strike = s.contact(21)->strike;
    host.note(21, 0);
    host.note(21, 115);
    test.process(1);
    s = host.stats();
    expect(s.contact(21) && s.contact(21)->strike != strike && !s.contact(21)->complete &&
               !s.contact(60), "never combine two strikes");
    expect(s.unison(21) && s.unison(21)->strike == s.contact(21)->strike && !s.unison(60),
           "modal restrike or stale recent wire");
    host.observe(false);
    s = host.stats();
    expect(!s.unison(21), "closed inspector retained a wire");
    host.observe(true);
    test.process(960);
    s = host.stats();
    expect(!s.contact(21) && s.unison(21), "rapid resubscribe drops old traces but sees live wires");
    host.panic();
    s = host.stats();
    expect(s.pendingTransport && !s.unison(21), "old wire during pending panic");
    test.process(1);
    s = host.stats();
    expect(s.measured(21) && !s.unison(21), "panic should report a silent, observed wire");
    Score score{{{0., 1, 21, 99}, {.2, 0, 21, 0}}, .4};
    host.play(score);
    test.process(1920);
    host.pause();
    test.process(192);
    s = host.stats();
    expect(host.paused() && s.contact(21) && s.contact(21)->complete && s.unison(21), "inspect score on pause");
    const auto frozen = *s.unison(21);
    host.watchContact(0);
    test.process(192);
    s = host.stats();
    expect(!s.contact(21) && !s.contacts.recent.midi, "hide plot");
    expect(s.unison(21) && s.unison(21)->x[0][0] == frozen.x[0][0] && s.unison(21)->v[0][0] == frozen.v[0][0],
           "hiding trace changed frozen wire");
    host.watchUnison(109);
    host.watchContact(21);
    test.process(192);
    s = host.stats();
    expect(s.contact(21) && s.contact(21)->complete && !s.unison(21), "inspect a frozen blow without wires");
    host.watchUnison(21);
    host.play(score, .3);
    test.process(192);
    s = host.stats();
    expect(!s.contact(21) && !s.contacts.recent.midi && !s.unison(21), "seek clears previous blow");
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

// The preparer runs on a normal worker. Control publication remains explicit,
// so all the callback/queue races below can be exercised without a sound card.
void finishPickup(Host& host) {
    const auto limit = GetTickCount64() + 10000;
    for (;;) {
        const auto status = host.pollPickup();
        if (status == Pickup::Started) return;
        expect(status == Pickup::Preparing && GetTickCount64() < limit, "pickup did not publish");
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
}

// Optional comparison of the real callback with continuous playback. Store
// only short stereo excerpts. No device, WAV encoder or reference recordings.
void entrances(int argc, char** argv) {
    constexpr int rate = 48000;
    constexpr int block = rate/100;
    using clock = std::chrono::steady_clock;
    const ScoreEditor editor(loadScore(argv[2]));
    const auto score = editor.snapshot();
    std::vector<double> starts;
    for (const auto& mark : editor.sections()) starts.push_back(mark.seconds);
    for (int i = 4; i < argc; ++i) starts.push_back(std::stod(argv[i]));
    expect(!starts.empty() && starts.size() <= 256, "provide 1..256 positions");
    for (double s : starts)
        expect(s >= 0 && s <= score->duration + 3.5, "position must allow a half-second window");
    std::sort(starts.begin(), starts.end());
    starts.erase(std::unique(starts.begin(), starts.end()), starts.end());
    const std::filesystem::path folder(argv[3]);
    expect(std::filesystem::create_directory(folder), "provide a new output directory");
    HostTest run(rate);
    run.host.observe(true);
    run.host.playSnapshot(score);
    std::puts("index,seconds,mode,prep_ms,first_ms,frames,held,latched,cc64,cc66,cc67,lead");
    std::vector<float> history;
    long long end = 0;
    for (std::size_t i = 0; i < starts.size(); ++i) {
        const double seconds = starts[i];
        const auto at = std::llround(seconds * rate);
        const auto lead = int(std::min<long long>(rate/250, at));
        const auto from = at - lead;
        const int width = int(std::min<long long>(2 * rate, std::llround((score->duration + 4)*rate) - at));
        // Discard the previous window except the overlap. Render gaps once.
        history.erase(history.begin(), history.begin() +
                      std::clamp<long long>(2 * (from - end) + int(history.size()), 0, int(history.size())));
        for (; end < from;) {
            const int n = int(std::min<long long>(block, from - end));
            run.process(n);
            end += n;
        }
        for (; end < at + width;) {
            const int n = int(std::min<long long>(block, at + width - end));
            auto b = run.process(n);
            history.insert(history.end(), b.begin(), b.end());
            end += n;
        }
        expect(history.size() == 2 * std::size_t(width + lead), "reference history");
        auto write = [&](const char* label, const std::vector<float>& data) {
            expect(std::all_of(data.begin(), data.end(), [](float x) { return std::isfinite(x); }),
                   "nonfinite comparison");
            std::ofstream out(folder / (std::to_string(i) + "-" + label + ".f32"), std::ios::binary);
            out.exceptions(std::ios::failbit | std::ios::badbit);
            out.write(reinterpret_cast<const char*>(data.data()), data.size() * sizeof(float));
            out.close();
        };
        if (lead) write("before", {history.begin(), history.begin() + 2*lead});
        write("through", {history.begin() + 2*lead, history.end()});
        for (const bool warm : {false, true}) {
            HostTest test(rate);
            test.host.observe(true);
            const auto before = clock::now();
            if (warm) {
                test.host.startPickup(score, seconds, {});
                finishPickup(test.host);
            } else {
                test.host.playSnapshot(score, seconds);
            }
            const auto queued = clock::now();
            auto audio = test.process(block);
            const auto after = clock::now();
            const auto state = test.host.stats();
            expect(test.host.playing() && !state.pendingTransport, "entrance publication");
            int held = 0, latched = 0;
            for (const auto& c : state.mechanism.courses) {
                held += c.held;
                latched += c.latched;
            }
            const auto label = warm ? "pickup" : "immediate";
            const int extra = warm ? lead : 0;
            expect(test.host.position() == double(at - extra + block)/rate, "unexpected entrance position");
            std::printf("%zu,%.12f,%s,%.6f,%.6f,%d,%d,%d,%d,%d,%d,%d\n", i, seconds, label,
                        std::chrono::duration<double, std::milli>(queued - before).count(),
                        std::chrono::duration<double, std::milli>(after - queued).count(),
                        width, held, latched, state.sustain, state.sostenuto, state.soft, extra);
            std::fflush(stdout);
            for (int pos = block; pos < width + extra; pos += block) {
                const auto b = test.process(std::min(block, width + extra - pos));
                audio.insert(audio.end(), b.begin(), b.end());
            }
            if (extra) write("lead", {audio.begin(), audio.begin() + 2*extra});
            write(label, {audio.begin() + 2*extra, audio.end()});
        }
    }
}

void pickupSound(int rate, int mode) {
    HostTest reference(rate), test(rate);
    auto score = std::make_shared<Score>(passage());
    // The prepared state can be partway through a guided descent.
    if (!mode) {
        score->events[8].seconds = .18;
        score->events[8].b = 1;
    }
    auto& host = test.host;
    const double offset = mode ? .6 : .2;
    // Even before the cursor in seconds, a rounded event can belong to the
    // first audible frame. A precomputed key map by itself is insufficient.
    if (mode == 2) score->events[12].seconds -= .25 / rate;
    const int at = int(std::llround(rate * offset)) - rate/250;
    Params settings{.84f, .92f, 1.f, .74f, .9f, 1.1f};
    for (auto* h : {&host, &reference.host}) {
        h->params(settings);
        h->observe(true);
        h->watchContact(43);
        h->watchUnison(43);
    }
    reference.host.panic(); // Apply the knob values at reset, as in the offline renderer.
    reference.host.play(*score);
    reference.process(at);
    host.startPickup(score, offset, settings);
    expect(host.preparing() && !host.playing(), "pickup should not advance the cursor");
    if (mode == 1) test.process(120); // Consume the halt before publication.
    finishPickup(host);
    expect(!host.preparing() && host.playing() && host.position() == offset, "new pickup command");
    if (mode) {
        host.pause(); // The audio thread has not seen the prepared Begin.
        if (mode == 2) {
            test.process(200);
            expect(host.paused() && test.action().frame == u64(at) && !host.stats().keys[46],
                   "pause carried the prepared state before a rounded attack");
        }
        host.resume();
    }
    int frames = 0;
    for (int block : {1, 18, 269, 42, 241, rate/8}) {
        const auto actual = test.process(block), wanted = reference.process(block);
        if (!frames) expect(!actual[0] && !actual[1], "pickup starts at zero");
        for (int i = 0; i < 2 * block; ++i)
            if (frames + i/2 >= rate/250)
                expect(actual[i] == wanted[i], "pickup differs after the four-ms ramp");
        frames += block;
        const auto a = host.stats(), b = reference.host.stats();
        expect(host.position() == std::max(offset, reference.host.position()) && !a.pendingTransport &&
                   a.keys == b.keys && a.lastPitch == b.lastPitch && a.lastVelocity == b.lastVelocity &&
                   a.sostenuto == b.sostenuto && a.soft == b.soft && a.sustain == b.sustain &&
                   a.mechanism.frame == u64(at + frames), "pickup controls, stamps and position");
        for (int j = 0; j < 88; ++j) {
            const auto& x = a.mechanism.courses[j];
            const auto& y = b.mechanism.courses[j];
            expect(x.strike == y.strike && x.elapsed == y.elapsed && x.released == y.released &&
                       x.releaseVelocity == y.releaseVelocity && x.returnDelay == y.returnDelay && x.lift == y.lift &&
                       x.held == y.held && x.latched == y.latched && x.vibration == y.vibration,
                   "pickup stroke or vibration");
        }
        if (!mode) expect(a.contact(43) && a.contact(43)->complete && a.contacts.restored(43) &&
                          a.mechanism.courses[43-21].latched, "prepared sostenuto and earlier trace");
        if (!mode) expect(a.unison(43) && b.unison(43) &&
                          a.unison(43)->x[0][0] == b.unison(43)->x[0][0] &&
                          a.unison(43)->v[3][2] == b.unison(43)->v[3][2], "pickup changed modal state");
        if (mode) expect(a.mechanism.courses[46-21].strike == unsigned(frames > rate/250),
                         "duplicate or missing first attack");
        expect(host.pollPickup() == Pickup::Idle, "pickup delivered more than once");
    }
}

// No omitted notes or pedal motion. Silence still advances the noise
// generator. A pedal alone isolates this path from the struck strings.
void pickupAfterSilence(int rate, double offset, bool pedal) {
    const auto mark = int(std::llround(offset * rate));
    const auto origin = int(std::llround((offset - 4.) * rate));
    const int lead = rate/250;
    auto score = std::make_shared<Score>();
    score->duration = offset + .5;
    score->events = {pedal ? Event{offset, 2, 64, 127} : Event{offset, 1, 60, 98}};
    HostTest through(rate), test(rate);
    through.host.play(*score);
    through.process(mark);
    auto& host = test.host;
    host.observe(true);
    host.watchContact(60);
    test.process(137); // Device idle time must not enter the prepared clock.
    host.startPickup(score, offset, {});
    finishPickup(host);
    test.process(lead);
    expect(host.position() == offset && test.action().frame == u64(mark - origin) &&
               !host.stats().keys[60] && !host.stats().sustain, "local clock before pickup attack");

    const int width = rate/50;
    const auto reference = through.process(width);
    expect(std::any_of(reference.begin(), reference.end(), [](float v) { return std::abs(v) > 1.e-7f; }),
           "silent action noise fixture");
    int pos = 0;
    for (int block : {1, 257, width - 258}) {
        const auto actual = test.process(block);
        expect(std::equal(actual.begin(), actual.end(), reference.begin() + 2*pos),
               "pickup action noise differs from uninterrupted playback");
        pos += block;
    }
    const auto s = host.stats();
    expect(host.position() == through.host.position() && s.mechanism.frame == u64(mark + width - origin) &&
               (pedal ? s.sustain == 127 && !s.keys[60]
                      : s.keys[60] == 98 && s.contact(60) && !s.contacts.restored(60)),
           "pickup lost the marker event or changed its clock");

    host.pause();
    test.process(lead + 1);
    expect(test.action().frame == s.mechanism.frame, "pause advanced prepared instrument");
    host.resume();
    const auto resumed = test.process(width);
    const auto next = through.process(width);
    expect(std::equal(resumed.begin() + 2*lead, resumed.end(), next.begin() + 2*lead),
           "resume restarted prepared action noise");
}

void pickupBoundary(int rate) {
    const auto music = std::make_shared<Score>(passage());
    for (int target : {0, 1, 37, rate/250 - 1, rate/250, rate/250 + 1}) {
        HostTest test(rate), through(rate);
        const auto offset = double(target)/rate;
        through.host.play(*music);
        const auto reference = through.process(target + 321);
        test.host.startPickup(music, offset, {});
        finishPickup(test.host);
        const int lead = std::min(target, rate/250);
        if (lead) {
            const auto intro = test.process(lead);
            expect(intro.front() == 0 && test.host.position() == offset && test.action().frame == u64(target),
                   "lead-in never moves the cursor back or underflows");
        }
        const auto actual = test.process(321);
        expect(std::equal(actual.begin(), actual.end(), reference.begin() + 2*target),
               "preserve the first requested sample near the start");
    }
    // A pause one sample before the marker deliberately re-applies the
    // normal four-ms transition. No time or attack may be lost or replayed.
    HostTest test(rate), through(rate);
    const int target = 3*rate/5;
    through.host.play(*music);
    through.process(target - 1);
    test.host.startPickup(music, .6, {});
    finishPickup(test.host);
    test.process(rate/250 - 1);
    test.host.pause();
    test.process(rate/100);
    expect(test.host.paused() && test.host.position() == .6 && !test.host.stats().keys[46],
           "pause on the last lead-in sample");
    test.host.resume();
    const auto actual = test.process(rate/100);
    const auto reference = through.process(rate/100);
    expect(!actual[0] && !actual[1] && test.host.stats().keys[46] == 92 &&
               std::equal(actual.begin() + 2*(rate/250), actual.end(), reference.begin() + 2*(rate/250)),
           "restarting during the lead-in preserves the strike and resumes smoothly");
}

void pickupCommands() {
    HostTest test(48000);
    auto& host = test.host;
    auto score = std::make_shared<Score>(passage());
    host.observe(true);
    host.watchContact(43);
    std::weak_ptr<const Score> old = score;
    host.startPickup(score, .55, {});
    host.startPickup(score, .25, {});
    const auto replacement = std::make_shared<Score>(passage());
    host.startPickup(replacement, .2, {});
    score.reset();
    expect(!old.expired(), "worker must retain its old score");
    host.observe(false);
    host.observe(true);
    finishPickup(host);
    expect(old.expired() && host.position() == .2, "rapid pickup replacement");
    host.watchContact(60);
    test.process(512);
    const auto a = host.stats();
    expect(a.keys[60] && a.mechanism.courses[43-21].latched && !a.contact(60),
           "new subscription must not inherit an earlier trace");
    host.startPickup(replacement, .6, {});
    test.process(240);
    finishPickup(host);
    host.halt();
    test.process(240);
    expect(!host.playing() && !host.stats().lastPitch && host.pollPickup() == Pickup::Idle,
           "queued pickup superseded by halt");

    for (int cancel = 0; cancel < 7; ++cancel) {
        host.startPickup(replacement, .2, {});
        switch (cancel) {
        case 0: host.panic(); break;
        case 1: host.cancelPickup(); break;
        case 2: host.params({}); break;
        case 3: host.note(56, 91); break;
        case 4: host.cc(67, 54); break;
        case 5:
            host.receiveMidi(0x90 | (67 << 8) | (91 << 16));
            host.receiveMidi(0x80 | (67 << 8));
            break;
        case 6: host.playSnapshot(replacement, .6); break;
        }
        const auto why = cancel >= 3 && cancel <= 5 ? Pickup::Interrupted : Pickup::Cancelled;
        expect(host.pollPickup() == why && !host.preparing(), "pickup cancellation");
        test.process(480);
        expect(host.playing() == (cancel == 6) && !host.stats().sostenuto, "obsolete pickup played");
        if (cancel == 3) expect(host.stats().keys[56] == 91, "new live attack suppressed");
        if (cancel == 4) expect(host.stats().soft == 54, "new live pedal suppressed");
        if (cancel == 5) expect(host.stats().lastPitch == 67, "new MIDI tap suppressed");
        host.panic();
        test.process(480);
    }
    host.startPickup(replacement, .2, {});
    finishPickup(host);
    host.receiveMidi(0x91 | (77 << 8) | (111 << 16)); // Between publication and consumption
    test.process(512);
    expect(host.stats().keys[77] == 111 && !host.stats().keys[60] && !host.stats().sostenuto &&
               !host.playing() && host.pollPickup() == Pickup::Interrupted, "keep live MIDI at handoff");
    host.receiveMidi(0x81 | (77 << 8));
    test.process(512);
    expect(!host.stats().keys[77] && !host.stats().keys[60], "preserve MIDI release ownership");
    host.startPickup(replacement, .2, {});
    finishPickup(host);
    host.receiveMidi(0x91 | (74 << 8) | (89 << 16));
    host.receiveMidi(0x81 | (74 << 8));
    test.process(512);
    expect(!host.playing() && host.stats().lastPitch == 74 && !host.stats().keys[74] &&
               host.pollPickup() == Pickup::Interrupted, "keep an entire tap in the handoff block");
    host.cc(64, 52);
    test.process(512);
    host.startPickup(replacement, .2, {});
    finishPickup(host);
    test.process(512);
    expect(host.pollPickup() == Pickup::Interrupted && !host.playing() && host.stats().sustain == 52,
           "never replace a held pedal");
    host.cc(64, 0);
    for (int i = 0; i < 64; ++i) host.startPickup(replacement, .2, {});
    host.panic();
    test.process(480);
    expect(!host.preparing() && !host.playing(), "panic cancels rapid pickup");
    for (int i = 0; i < 32; ++i) host.playSnapshot(replacement, .6);
    host.panic();
    host.panic();
    test.process(480);
    expect(!host.playing() && !host.stats().lastPitch, "panic reserved at queue saturation");
    host.startPickup(replacement, .2, {});
    host.stop();
    expect(!host.preparing() && host.pollPickup() == Pickup::Idle, "join pending pickup on close");
}

void panicGesture() {
    const auto score = std::make_shared<Score>(passage());
    for (bool timed : {false, true})
        for (int next = 0; next < 5; ++next) {
            HostTest test(48000), control(48000);
            auto& h = test.host;
            h.preserveMidiTiming(timed);
            h.note(51, 110);
            h.receiveMidi(0x91 | (61 << 8) | (85 << 16));
            h.cc(66, 127);
            test.process(64);
            h.panic();
            h.receiveMidi(0xb1 | (64 << 8) | (54 << 16));
            h.note(52, 121);
            h.panic();
            if (next == 1) h.halt();
            if (next == 2 || next == 3) {
                h.startPickup(score, .2, {});
                finishPickup(h);
            }
            if (next == 4) h.playSnapshot(score, .2);
            if (next != 3) {
                for (Host* input : {&h, &control.host}) {
                    input->note(77, 90);
                    input->receiveMidi(0x93 | (49 << 8) | (83 << 16));
                    input->receiveMidi(0xb3 | (67 << 8) | (43 << 16));
                }
            }
            const auto audio = test.process(480);
            const auto s = h.stats();
            expect(!s.keys[51] && !s.keys[52] && !s.keys[61], "pre-panic keys leaked");
            if (next == 3) {
                expect(h.playing() && s.sostenuto && s.keys[60], "new pickup after panic");
                continue;
            }
            expect(s.keys[77] == 90 && s.keys[49] == 83 && s.soft == 43, "panic silenced later gestures");
            if (next == 4) {
                expect(h.playing() && s.keys[60], "new score and later gestures");
                continue;
            }
            expect(!s.sustain && !s.sostenuto && !h.playing() &&
                       audio == control.process(480), "post-panic live piano must start clean");
            if (next == 2) expect(h.pollPickup() == Pickup::Interrupted, "live tap beats the new pickup");
            h.note(77, 0);
            h.receiveMidi(0x83 | (49 << 8));
            test.process(480);
            expect(!h.stats().keys[77] && !h.stats().keys[49], "post-panic release ownership");
        }
}

void pickupHandoff() {
    for (int timing = 0; timing < 3; ++timing) {
        HostTest t(48000);
        t.prepareWindow();
        auto& w = t.window;
        auto& host = t.host;
        // The saved serial can also be nonzero.
        host.receiveMidi(0x90 | (64 << 8) | (71 << 16));
        host.receiveMidi(0x80 | (64 << 8));
        t.process(480);
        w.offset = .2;
        w.playPause(true);
        if (timing == 0) t.deliverAcrossTap();
        else {
            finishPickup(host);
            host.receiveMidi(0x91 | (74 << 8) | (89 << 16));
            host.receiveMidi(0x81 | (74 << 8));
        }
        w.wasPlaying = true;
        t.process(480);
        expect(host.pickupInterrupted() && !host.playing() && host.stats().lastPitch == 74 &&
                   !host.stats().keys[74], "a completed MIDI tap wins across callback boundaries");
        // Interrupted can be delivered this tick, delayed until the next
        // poll, or superseded by Enter before the window timer runs.
        if (timing == 1) expect(host.pollPickup() == Pickup::Interrupted, "expected interrupted handoff");
        if (timing != 2) w.update();
        w.playPause();
        expect(host.playing() && !host.pickupInterrupted() && host.position() == .2 && w.offset == .2,
               "interrupted pickup must not rewind a fresh start");
        t.process(480);
        w.update();
        expect(host.playing() && w.wasPlaying && host.position() == .21, "retry survived old notice");
    }
}

void pickupWindow() {
    using namespace desktop;
    HostTest t(48000);
    t.prepareWindow();
    auto& w = t.window;
    w.editor = ScoreEditor(notation::decode(
        "tempo 0 60\nsection 0 A\nn 0.099 C4 0.15 91\nsection 0.1 B\nn 0.3 C4 0.2 63\nend 1",
        notation::Format::Piano));
    static constexpr GuideCue cues[] = {{0, Panel::Force, 60, false, L"test"}};
    w.ui.tour.cues = cues;
    w.activate(Guide);
    w.jumpTo(1, true);
    expect(w.host.preparing() && !w.wasPlaying && w.offset == .1, "prepare section from stopped");
    w.playPause();
    w.update();
    expect(!w.host.preparing() && !w.host.playing() && w.offset == .1, "Enter cancels, keeps offset");
    w.playPause(true);
    t.process(64);
    w.update();
    w.jumpTo(0);
    expect(!w.host.preparing() && !w.offset && !w.host.playing(), "normal jump supersedes pending pickup");
    w.jumpTo(1, true);
    const auto limit = GetTickCount64() + 10000;
    while (w.host.preparing() && GetTickCount64() < limit) {
        w.update();
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    t.process(1440);
    w.update();
    expect(w.host.playing() && w.wasPlaying && w.host.position() == .126 && w.stats.keys[60],
           "window delivers requested pickup");
    expect(w.stats.contact(60) && w.stats.contacts.restored(60) && !w.ui.tour.first.trace.midi,
           "pre-roll strike one ms before the marker cannot be a reference");
    t.process(9600);
    w.update();
    expect(w.ui.tour.first.trace.midi == 60 && !w.stats.contacts.restored(60),
           "first post-marker blow can be a reference");
    w.playPause();
    t.process(1440);
    w.update();
    w.playPause(true);
    expect(w.host.playing() && !w.host.preparing(), "pause must still resume exact state");
    w.jumpTo(1, true);
    w.panic();
    t.process(64);
    w.update();
    expect(!w.host.playing() && !w.host.preparing() && !w.offset, "panic during preparation");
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
    if (argc >= 4 && std::strcmp(argv[1], "--entrances") == 0) {
        piano::entrances(argc, argv);
        return 0;
    }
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
    piano::localRelease();
    for (bool timed : {false, true}) piano::releaseGesture(timed);
    for (int rate : {44100, 48000, 96000}) piano::compareReleases(rate);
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
        for (int mode : {0, 1, 2}) piano::pickupSound(rate, mode);
    piano::pickupCommands();
    piano::pickupHandoff();
    piano::panicGesture();
    piano::pickupAfterSilence(44100, 4. + 1./44100, true);
    // Rounding after subtracting four seconds gives 2 frames, not 3.
    piano::pickupAfterSilence(48000, 4. + 2.5/48000, false);
    piano::pickupAfterSilence(96000, 5. + 257./96000, true);
    for (int rate : {44100, 48000, 96000}) piano::pickupBoundary(rate);
    piano::pickupWindow();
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
