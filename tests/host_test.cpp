// --queue-only is device independent. Manual hardware diagnostics open the
// default output but release SILENT buffers, including for the all-keys case.
#include "windows/host.h"
#include "windows/transport.h"
#include "windows/observation.h"
#include <windows.h>
#include <psapi.h>
#include <algorithm>
#include <iostream>
#include <chrono>
#include <memory>
#include <thread>
#include <string>
#include <cmath>
#include <stdexcept>

namespace {
using namespace std::chrono_literals;
void expect(bool value, const char* message) {
    if (!value) throw std::runtime_error(message);
}

void observations() {
    using namespace piano;
    host_detail::Observation feed;
    Mechanism result;
    KeyboardState inputs;
    ContactReadout traces;
    UnisonReadout unisons;
    feed.watchUnison(60);
    auto publish = [&](unsigned serial) {
        feed.publish(feed.token(), [&](Mechanism& m, KeyboardState& keyboard, ContactReadout& contacts,
                                       UnisonReadout& modes, int focus) {
            m.frame = serial;
            for (auto& c : m.courses) c.strike = serial;
            contacts.focus.midi = 60;
            contacts.focus.strike = serial;
            contacts.focus.force.front() = float(serial);
            modes.focus.midi = focus;
            modes.focus.strike = serial;
            modes.focus.x[0][0] = float(serial);
            if (serial & 1) {
                contacts.recent.midi = 21;
                contacts.recent.force.back() = float(serial);
                modes.recent.midi = 41;
                modes.recent.v[3][2] = -float(serial);
            }
            keyboard.transport = serial;
            keyboard.keys[60] = serial % 128;
        });
    };
    bool called = false;
    feed.publish(feed.token(), [&](auto&...) { called = true; });
    expect(!called, "closed inspector must skip acquisition");
    feed.enable(true);
    publish(1);
    publish(2);
    feed.read(result, inputs, traces, unisons);
    expect(result.frame == 2, "busy painter skips old frames");
    feed.enable(true);
    feed.read(result, inputs, traces, unisons);
    expect(result.frame == 2, "reader retains last frame");
    publish(3);
    auto old = feed.token();
    feed.enable(false);
    feed.enable(true);
    feed.publish(old, [](Mechanism& m, auto&...) { m.frame = 4; });
    feed.read(result, inputs, traces, unisons);
    expect(!unisons.focus.midi && !unisons.recent.midi, "invalidate old modal samples");
    expect(!traces.focus.midi && !traces.recent.midi, "invalidate old contacts");
    expect(result.frame == 0, "do not replay stale view on reopen");
    publish(4);
    feed.disconnect();
    feed.read(result, inputs, traces, unisons);
    expect(result.frame == 0, "device change");

    constexpr unsigned end = 50000;
    std::jthread producer([&] {
        for (unsigned stamp = 5; stamp <= end; ++stamp) publish(stamp);
    });
    auto limit = std::chrono::steady_clock::now() + 10s;
    while (result.frame != end) {
        expect(std::chrono::steady_clock::now() < limit, "observation timeout");
        auto last = result.frame;
        if (feed.read(result, inputs, traces, unisons)) {
            expect(inputs.transport == result.frame && inputs.keys[60] == int(result.frame % 128),
                   "keyboard and mechanics from different packets");
            expect(traces.focus.midi == 60 && traces.focus.strike == result.frame &&
                       traces.focus.force.front() == float(result.frame) &&
                       (result.frame & 1 ? traces.recent.midi == 21 &&
                                              traces.recent.force.back() == float(result.frame)
                                        : !traces.recent.midi), "incoherent hammer trace");
            expect(unisons.focus.midi == 60 && unisons.focus.strike == result.frame &&
                       unisons.focus.x[0][0] == float(result.frame) &&
                       (result.frame & 1 ? unisons.recent.midi == 41 &&
                                               unisons.recent.v[3][2] == -float(result.frame)
                                         : !unisons.recent.midi && !unisons.recent.v[3][2]),
                   "incoherent unison sample");
        }
        expect(result.frame >= last, "inspector went backward");
        for (const auto& c : result.courses)
            expect(c.strike == result.frame, "torn observation");
    }
}

void queueOnly() {
    using namespace piano::host_detail;
    // Reproduce a producer replacing every consumed slot, including panic
    // just *after* the initial batch. No dependence on scheduler timing.
    struct Refill {
        TransportQueue queue;
        unsigned sent{};
        unsigned pending() const noexcept { return queue.pending(); }
        bool read(Transport& command) noexcept {
            if (!queue.read(command)) return false;
            if (sent < 96) {
                ++sent;
                if (!queue.send({sent == 33 ? Panic : Begin, {}, sent})) return false;
            }
            return true;
        }
    } refill;
    auto& queue = refill.queue;
    Transport latest;
    bool panic{};
    expect(!readTransport(queue, latest, panic), "empty queue");
    Ring<unsigned, 4> gestures;
    unsigned event{};
    for (unsigned i = 0; i < 10; ++i)
        expect(gestures.send(i) && gestures.read(event) && event == i, "reuse input slots");
    expect(gestures.send(52) && gestures.send(53), "old gestures");
    const auto mark = gestures.published();
    expect(gestures.send(54) && gestures.send(55) && gestures.upTo(mark) == 2, "partial discard");
    expect(gestures.read(event) && gestures.upTo(mark) == 1, "partly consumed mark");
    expect(gestures.read(event) && gestures.upTo(mark) == 0, "reached mark");
    expect(gestures.read(event) && event == 54 && gestures.upTo(mark) == 0 && gestures.pending() == 1,
           "consumer already beyond mark");
    for (unsigned i = 1; i <= 32; ++i) expect(queue.send({Begin, {}, ++refill.sent}), "initial fill");
    expect(!queue.send({Halt}), "reject overflow");
    for (auto end : {32u, 64u, 96u}) {
        expect(readTransport(refill, latest, panic) && latest.generation == end && latest.action == Begin &&
                   panic == (end == 64) && queue.pending() == (end == 96 ? 0u : 32u),
               "bounded batch, panic and acknowledgement");
    }
    // A budget of 32 alone would incorrectly consume the next generation here.
    refill.sent = 32;
    expect(queue.send({Begin, {}, 32}) && readTransport(refill, latest, panic) && !panic &&
               latest.generation == 32 && queue.pending() == 1,
           "partial batch snapshot");
    expect(readTransport(queue, latest, panic) && panic && latest.action == Panic && latest.generation == 33,
           "deferred panic");
    expect(queue.send({Panic}) && queue.send({Halt}) && readTransport(queue, latest, panic) && panic &&
               latest.action == Halt && !latest.start.score,
           "panic before halt");
    expect(queue.send({Begin}) && queue.send({Halt}) && readTransport(queue, latest, panic) && !panic &&
               latest.action == Halt,
           "ordinary halt");
    expect(queue.send({Panic}), "queue before restart");
    queue.clear();
    expect(!readTransport(queue, latest, panic), "clear at restart");

    // Pause and resume can both occur before the next callback. A stale
    // cursor would resume the wrong passage or skip a shorter replacement.
    PlaybackRequest request;
    std::atomic<std::uint64_t> ack{};
    std::atomic<double> position{10.};
    auto begin = [&](double offset) {
        Transport command{Begin};
        command.start.offset = offset;
        return request.send(queue, command);
    };
    auto pause = [&] {
        const auto target = request.position(ack, position);
        Transport halt{Halt};
        expect(request.send(queue, halt) && !request.playing, "halt pending seek");
        return target;
    };
    expect(begin(80.) && pause() == 80., "immediate pause after seek");
    expect(begin(0.) && pause() == 0., "replace with shorter score");
    queue.clear();
    for (int i = 0; i < 32; ++i) expect(begin(i * .125), "queued seek");
    const auto before = request.generation;
    expect(!begin(60.) && request.generation == before && request.position(ack, position) == 3.875,
           "rejected offset cannot become visible");
    expect(readTransport(queue, latest, panic) && latest.generation == before, "last seek");
    position = latest.start.offset + .25;
    ack = before;
    expect(pause() == 4.125, "acknowledged playback follows cursor");
    queue.clear();

    // Exercise the actual SPSC handoff with mixed commands and full payloads.
    constexpr unsigned total = 8192;
    piano::Score score;
    std::jthread producer([&](std::stop_token stop) {
        for (unsigned i = 1; i <= total; ++i) {
            Transport command{i % 17 ? Begin : Panic, {}, i};
            if (command.action == Panic) command.discard = {i, i + 1};
            if (command.action == Begin) {
                command.start.score = &score;
                command.start.index = i;
                command.start.attackSoft.fill(static_cast<std::uint8_t>(i % 128));
            }
            while (!queue.send(command)) {
                if (stop.stop_requested()) return;
                std::this_thread::yield();
            }
        }
    });
    std::uint64_t seen{};
    const auto deadline = std::chrono::steady_clock::now() + 10s;
    while (seen < total) {
        if (!readTransport(queue, latest, panic)) {
            expect(std::chrono::steady_clock::now() < deadline, "queue timeout");
            std::this_thread::yield();
            continue;
        }
        const auto end = latest.generation;
        expect(seen < end && end <= seen + 32 && end <= total && panic == (end / 17 != seen / 17),
               "generation order and panic across batches");
        if (panic)
            expect(latest.discard.local == end / 17 * 17 && latest.discard.midi == end / 17 * 17 + 1,
                   "last panic mark survives coalescing");
        if (end % 17) {
            expect(latest.action == Begin && latest.start.score == &score && latest.start.index == end &&
                       latest.start.attackSoft.back() == end % 128,
                   "published command payload");
        } else {
            expect(latest.action == Panic && !latest.start.score, "panic supersedes start");
        }
        seen = end;
    }
    expect(!queue.pending(), "no backlog");
}

double processTime() {
    FILETIME a{}, b{}, kernel{}, user{};
    GetProcessTimes(GetCurrentProcess(), &a, &b, &kernel, &user);
    auto seconds = [](FILETIME x) {
        return (double(x.dwHighDateTime) * 4294967296. + x.dwLowDateTime) * 1.e-7;
    };
    return seconds(kernel) + seconds(user);
}
void report(piano::Host& host, int voices, double cpu) {
    auto s = host.stats();
    PROCESS_MEMORY_COUNTERS mem{};
    GetProcessMemoryInfo(GetCurrentProcess(), &mem, sizeof(mem));
    std::cout << "{\"keys\":" << voices << ",\"rate\":" << s.rate << ",\"channels\":" << s.channels
              << ",\"fast\":" << s.lowLatency
              << ",\"period\":" << s.period << ",\"buffer\":" << s.buffer << ",\"reported_ms\":" << s.latencyMs
              << ",\"mmcss\":" << s.mmcss << ",\"callbacks\":" << s.callbacks
              << ",\"mean_load\":" << s.averageLoad << ",\"max_load\":" << s.maxLoad
              << ",\"over_budget\":" << s.overruns << ",\"wake_gaps\":" << s.gaps
              << ",\"avg_queue_ms\":" << s.queuedMs << ",\"empty\":" << s.empty
              << ",\"nonfinite\":" << s.nonFinite
              << ",\"limited_ratio\":" << double(s.limited) / std::max(1., double(s.frames))
              << ",\"drops\":" << s.drops << ",\"event_ms\":" << s.inputMs
              << ",\"max_event_ms\":" << s.maxInputMs << ",\"midi_offset_ms\":" << s.midiOffsetMs
              << ",\"peak\":" << s.peak << ",\"cpu_one_core\":" << cpu
              << ",\"working_set_mib\":" << double(mem.WorkingSetSize) / 1048576. << "}" << std::endl;
    if (!host.running()) throw std::runtime_error(host.error());
    expect(s.callbacks > 20 && s.drops == 0 && s.peak > 0 && s.peak < 1 && s.nonFinite == 0,
           "Invalid output statistics");
}

// Simulate arrival at the WinMM parser, retaining OS wake-up jitter.
// The driver, key sensors and loudspeakers are outside this experiment.
void liveMidi(bool timed) {
    for (int held : {8, 32, 88}) {
        piano::Host host;
        host.preserveMidiTiming(timed);
        host.start({}, true, true);
        host.observe(true);
        auto send = [&](unsigned type, unsigned a, unsigned b) {
            host.receiveMidi(type | (a << 8) | (b << 16));
        };
        auto pitch = [](int i) { return 21 + 37 * i % 88; };
        for (int i = 0; i < held; ++i) send(0x90, pitch(i), 63);
        std::this_thread::sleep_for(120ms);
        auto t0 = std::chrono::steady_clock::now();
        const auto cpu = processTime();
        // 24 rolled chords against overlapping notes on channel 1.
        constexpr int rolls = 24;
        for (int i = 0; i < rolls; ++i) {
            const auto start = t0 + 100ms * i;
            std::this_thread::sleep_until(start);
            send(0xb1, 64, (i % 4) * 32);
            for (int j = 0; j < 4; ++j) {
                std::this_thread::sleep_until(start + 3200us * j);
                send(0x91, pitch((i + j) % held), 73 + j * 6);
            }
            std::this_thread::sleep_until(start + 55ms);
            for (int j = 0; j < 4; ++j) send(0x81, pitch((i + j) % held), 0);
        }
        std::this_thread::sleep_until(t0 + 100ms * rolls + 100ms);
        auto s = host.stats();
        expect(s.inputs == held + 9 * rolls && s.sustain == 96, "MIDI roll event count or pedal");
        for (int i = 0; i < 88; ++i)
            expect(bool(s.keys[pitch(i)]) == (i < held), "MIDI roll overlapping releases");
        expect(timed ? s.midiOffsetMs > 0 : s.midiOffsetMs == 0, "MIDI scheduling mode");
        double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        report(host, held, (processTime() - cpu) / elapsed);
        for (int i = 0; i < held; ++i) send(0x80, pitch(i), 0);
        send(0xb1, 64, 0);
        std::this_thread::sleep_for(100ms);
        s = host.stats();
        expect(!s.sustain && !s.drops && !s.nonFinite &&
                   std::none_of(s.keys.begin(), s.keys.end(), [](int v) { return v; }), "MIDI final release");
        host.stop();
    }
}

// Exercise the same transport as Piano.exe, at actual wall-clock speed.
// Opt in manually: the test needs a WASAPI endpoint and can take minutes.
void replay(const std::filesystem::path& path) {
    auto score = std::make_shared<piano::Score>(piano::loadScore(path));
    auto last = std::find_if(score->events.rbegin(), score->events.rend(),
                             [](const piano::Event& e) { return e.type == 1; });
    expect(last != score->events.rend(), "No notes to replay");
    piano::Host host;
    host.start({}, true, true);
    auto start = std::chrono::steady_clock::now();
    auto elapsed = [&] { return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count(); };
    const auto cpu = processTime();
    host.playSnapshot(score);
    while (host.playing()) {
        expect(elapsed() < score->duration + 15, "Transport timeout");
        std::this_thread::sleep_for(50ms);
    }
    const auto stats = host.stats();
    std::cout << "{\"events_in_score\":" << score->events.size() << ",\"position_s\":" << host.position()
              << ",\"last_pitch\":" << stats.lastPitch << "}" << std::endl;
    report(host, 0, (processTime() - cpu) / elapsed());
    expect(host.position() >= score->duration + 4 && stats.lastPitch == last->a, "Playback ended prematurely");
    expect(!stats.overruns && !stats.gaps && !stats.empty, "Real-time playback interruption");
    host.stop();
}
} // namespace

int main(int argc, char** argv) try {
    if (argc == 2 && (std::string(argv[1]) == "--timing" || std::string(argv[1]) == "--immediate")) {
        liveMidi(std::string(argv[1]) == "--timing");
        return 0;
    }
    if (argc > 1 && std::string(argv[1]) == "--queue-only") {
        expect(argc == 2, "Usage: host_test --queue-only");
        queueOnly();
        observations();
        return 0;
    }
    if (argc > 1 && std::string(argv[1]) == "--replay") {
        expect(argc == 3, "Usage: host_test --replay score.piano");
        replay(argv[2]);
        return 0;
    }
    bool standard = argc > 1 && std::string(argv[1]) == "--standard";
    bool soak = argc > 1 && std::string(argv[1]) == "--soak";
    bool hall = argc > 1 && std::string(argv[1]) == "--hall";
    bool partial = hall || (argc > 1 && std::string(argv[1]) == "--half-pedal");
    auto devices = piano::Host::devices();
    std::cout << "{\"outputs\":" << devices.size() - 1 << ",\"inputs\":" << piano::Host::midiInputs().size()
              << "}\n";
    if (argc > 1 && std::string(argv[1]) == "--midi-open") {
        piano::Host probe;
        probe.start({}, true, true);
        probe.midiInput(0);
        std::this_thread::sleep_for(1200ms);
        probe.midiInput(-1);
        std::cout << "{\"opened_midi_index\":0,\"received_events\":" << probe.stats().inputs << "}\n";
        return 0;
    }
    const piano::Score score{{{0., 1, 45, 84}, {.25, 0, 45, 0}, {.35, 1, 69, 82}, {.75, 0, 69, 0}}, .75};
    piano::Host host;
    host.observe(true);
    host.start({}, !standard, true);
    auto midi = [&](unsigned type, unsigned a, unsigned b) { host.receiveMidi(type | (a << 8) | (b << 16)); };
    midi(0x96, 60, 80);
    midi(0xb0, 64, 43);
    midi(0xb2, 66, 100);
    midi(0xbf, 67, 72);
    std::this_thread::sleep_for(110ms);
    auto s = host.stats();
    expect(s.keys[60] == 80 && s.sustain == 43 && s.sostenuto == 100 && s.soft == 72, "WinMM short message");
    const auto& key60 = s.mechanism.courses[60 - 21];
    expect(key60.held && key60.latched && key60.impact >= 0 && key60.vibration > 0 &&
           s.mechanism.rail > .33f && s.mechanism.rail < .35f, "WinMM action and rail");
    host.note(60, 74);
    midi(0x96, 60, 0);
    midi(0xb0, 123, 0);
    std::this_thread::sleep_for(80ms);
    expect(host.stats().keys[60] == 74 && !host.stats().sustain, "Independent live sources");
    expect(host.stats().mechanism.courses[60 - 21].strike == 2, "manual restrike over MIDI");
    host.play(score);
    std::this_thread::sleep_for(100ms);
    expect(host.playing() && host.stats().keys[45] == 84, "Start playback");
    const auto beforeSeek = host.stats();
    expect(beforeSeek.mechanism.courses[45 - 21].held, "song observation");
    host.play(score, .42);
    std::this_thread::sleep_for(100ms);
    expect(!host.stats().keys[45] && host.stats().keys[69] == 82, "Seek");
    const auto afterSeek = host.stats();
    expect(afterSeek.transport != beforeSeek.transport &&
           afterSeek.mechanism.generation == beforeSeek.mechanism.generation &&
           !afterSeek.mechanism.courses[45 - 21].held && afterSeek.mechanism.courses[69 - 21].held &&
           afterSeek.mechanism.courses[60 - 21].strike == beforeSeek.mechanism.courses[60 - 21].strike,
           "seek updates the score without resetting a live stroke");
    host.halt();
    std::this_thread::sleep_for(80ms);
    expect(!host.playing() && !host.stats().keys[69] && host.stats().keys[60], "Halt");
    // Edit one member of a held chord while a snapshot of the old score may
    // still be queued. The control thread owns the snapshots, including the
    // last one until the worker releases it and a newer request arrives.
    auto chord = std::make_shared<piano::Score>();
    chord->events = {{0., 1, 48, 37}, {0., 1, 52, 1}, {0., 1, 55, 62},
                     {1., 0, 48, 0}, {1., 0, 52, 0}, {1., 0, 55, 0}};
    chord->duration = 1.;
    std::weak_ptr<const piano::Score> original = chord;
    host.playSnapshot(chord);
    chord = std::make_shared<piano::Score>(*chord);
    chord->events[1].b = 127;
    std::this_thread::sleep_for(80ms);
    expect(!original.expired() && host.stats().keys[52] == 1, "Snapshot lifetime during edit");
    host.halt();
    host.playSnapshot(chord);
    std::this_thread::sleep_for(80ms);
    s = host.stats();
    expect(s.keys[48] == 37 && s.keys[52] == 127 && s.keys[55] == 62, "Edited chord playback");
    std::weak_ptr<const piano::Score> edited = chord;
    host.playSnapshot(std::move(chord), .2);
    expect(original.expired() && !edited.expired(), "Reclaim only acknowledged older snapshots");
    host.panic();
    std::this_thread::sleep_for(80ms);
    expect(!host.stats().keys[60], "Panic");
    expect(!host.stats().mechanism.courses[60 - 21].strike, "panic clears observation");
    // Simulate a burst from a malfunctioning device, including lost releases.
    for (int i = 0; i < 16384; ++i) midi(0x90, 64, 55);
    std::this_thread::sleep_for(180ms);
    midi(0x80, 64, 0);
    std::this_thread::sleep_for(80ms);
    expect(host.stats().drops && !host.stats().keys[64], "Queue overflow recovery");
    host.stop();
    expect(edited.expired(), "Release all snapshots at stop");
    expect(!host.stats().mechanism.frame, "no stale inspector after stopping");
    host.observe(argc > 1 && std::string(argv[1]) == "--observe");

    for (int count : {8, 32, 88}) {
        host.start({}, !standard, true);
        if (hall)
            host.params({1, 1, 1, 2});
        auto start = std::chrono::steady_clock::now();
        double cpu = processTime();
        host.cc(64, partial ? 64 : 127);
        for (int i = 0; i < count; ++i) host.note(21 + (37 * i) % 88, 82);
        if (partial) {
            std::this_thread::sleep_for(120ms);
            for (int i = 0; i < count; ++i) host.note(21 + (37 * i) % 88, 0);
        }
        for (int i = 0; i < (soak || partial ? 600 : 120); ++i) {
            if (partial) {
                // Keep at most four keys down while the other strings decay,
                // grazing the felt as the rail moves between CC64 60 and 84.
                host.cc(64, 60 + std::abs(i % 48 - 24));
                if (i >= 4) host.note(21 + (37 * ((i - 4) % count)) % 88, 0);
            }
            host.note(21 + (37 * (i % count)) % 88, 72 + i % 31);
            std::this_thread::sleep_for(16ms);
        }
        auto elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start);
        report(host, count, (processTime() - cpu) / elapsed.count());
        host.stop();
    }
    return 0;
} catch (const std::exception& ex) {
    std::cerr << ex.what() << '\n';
    return 1;
}
