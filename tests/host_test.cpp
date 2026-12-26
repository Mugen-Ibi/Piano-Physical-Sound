// Manual hardware diagnostics. This program opens the default output but releases
// SILENT buffers so it can measure even the pathological all-keys case safely.
#include "windows/host.h"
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
              << ",\"max_event_ms\":" << s.maxInputMs << ",\"peak\":" << s.peak << ",\"cpu_one_core\":" << cpu
              << ",\"working_set_mib\":" << double(mem.WorkingSetSize) / 1048576. << "}" << std::endl;
    if (!host.running()) throw std::runtime_error(host.error());
    expect(s.callbacks > 20 && s.drops == 0 && s.peak > 0 && s.peak < 1 && s.nonFinite == 0,
           "Invalid output statistics");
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
    host.start({}, !standard, true);
    auto midi = [&](unsigned type, unsigned a, unsigned b) { host.receiveMidi(type | (a << 8) | (b << 16)); };
    midi(0x96, 60, 80);
    midi(0xb0, 64, 43);
    midi(0xb2, 66, 100);
    midi(0xbf, 67, 72);
    std::this_thread::sleep_for(110ms);
    auto s = host.stats();
    expect(s.keys[60] == 80 && s.sustain == 43 && s.sostenuto == 100 && s.soft == 72, "WinMM short message");
    host.note(60, 74);
    midi(0x96, 60, 0);
    midi(0xb0, 123, 0);
    std::this_thread::sleep_for(80ms);
    expect(host.stats().keys[60] == 74 && !host.stats().sustain, "Independent live sources");
    host.play(score);
    std::this_thread::sleep_for(100ms);
    expect(host.playing() && host.stats().keys[45] == 84, "Start playback");
    host.play(score, .42);
    std::this_thread::sleep_for(100ms);
    expect(!host.stats().keys[45] && host.stats().keys[69] == 82, "Seek");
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
    // Simulate a burst from a malfunctioning device, including lost releases.
    for (int i = 0; i < 16384; ++i) midi(0x90, 64, 55);
    std::this_thread::sleep_for(180ms);
    midi(0x80, 64, 0);
    std::this_thread::sleep_for(80ms);
    expect(host.stats().drops && !host.stats().keys[64], "Queue overflow recovery");
    host.stop();
    expect(edited.expired(), "Release all snapshots at stop");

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
