#include "host.h"
#include "render.h"
#include <Windows.h>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <thread>

namespace fs = std::filesystem;
using namespace piano;
namespace {
fs::path local(fs::path path, bool output = false) {
    auto reject = []() { throw std::runtime_error("Use ordinary files inside current directory"); };
    if (path.empty() || path.has_root_name() != path.has_root_directory() ||
        path.native().starts_with(L"\\\\") || path.relative_path().native().find(L':') != std::wstring::npos)
        reject();
    for (const auto &part : path.relative_path()) {
        auto s = part.native();
        if (s == L".") continue;
        if (s.empty() || s.ends_with(L'.') || s.ends_with(L' ')) reject();
    }
    auto root = fs::canonical(fs::current_path());
    auto full = fs::absolute(path).lexically_normal();
    auto rel = full.lexically_relative(root);
    if (rel.empty() || *rel.begin() == L"..") reject();
    auto current = root;
    for (const auto &part : rel) {
        current /= part;
        auto attr = GetFileAttributesW(current.c_str());
        if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_REPARSE_POINT)) reject();
    }
    if (fs::canonical(full.parent_path()) != full.parent_path()) reject();
    if (output ? fs::exists(full) : !fs::is_regular_file(full))
        throw std::runtime_error(output ? "Destination already exists" : "Input file not found");
    return full;
}
double number(std::wstring s) {
    size_t pos = 0;
    double d = std::stod(s, &pos);
    if (pos != s.size() || !std::isfinite(d) || std::abs(d) > 10000)
        throw std::runtime_error("Invalid numeric argument");
    return d;
}
int integer(const wchar_t *s) {
    double n = number(s);
    if (n != std::trunc(n)) throw std::runtime_error("Integer expected");
    return int(n);
}
} // namespace
int wmain(int argc, wchar_t **argv) {
    try {
        std::wstring cmd = argc > 1 ? argv[1] : L"";
        if (cmd == L"tone" && argc == 6) {
            renderTone(integer(argv[2]), integer(argv[3]), number(argv[4]), local(argv[5], true));
            return 0;
        }

        if (argc == 3 && (cmd == L"check" || cmd == L"analyze" || cmd == L"play" || cmd == L"events")) {
            auto score = loadScore(local(argv[2]));
            if (cmd == L"check")
                std::cout << analyzeScore(score) << "\n";
            else if (cmd == L"analyze")
                std::cout << "{\"score\":" << analyzeScore(score) << ",\"audio\":" << reportAudio(score)
                          << "}\n";
            else if (cmd == L"events") {
                std::cout.precision(12);
                for (auto e : score.events)
                    std::cout << "[" << e.seconds << "," << e.type << "," << e.a << "," << e.b << "]\n";
            } else {
                Host host;
                host.start();
                host.play(score);
                while (host.running() && host.playing())
                    std::this_thread::sleep_for(std::chrono::milliseconds(20));
                if (!host.running()) throw std::runtime_error(host.error());
                auto s = host.stats();
                host.stop();
                std::cout << "{\"rate\":" << s.rate << ",\"callbacks\":" << s.callbacks
                          << ",\"gaps\":" << s.gaps << ",\"drops\":" << s.drops
                          << ",\"overruns\":" << s.overruns << ",\"empty\":" << s.empty
                          << ",\"queued_ms\":" << s.queuedMs << ",\"nonfinite\":" << s.nonFinite
                          << ",\"above_knee_frames\":" << s.limited << "}\n";
                if (s.nonFinite || s.drops) throw std::runtime_error("Playback interrupted");
            }
            return 0;
        }
        if (argc == 4 && (cmd == L"render" || cmd == L"midi")) {
            auto score = loadScore(local(argv[2]));
            auto dest = local(argv[3], true);
            if (cmd == L"render")
                renderWav(score, dest);
            else
                saveMidi(score, dest);
            return 0;
        }

        std::cerr << "atelier check|analyze|events|play score.piano|file.mid\n"
                     "atelier render input output.wav\natelier midi input output.mid\n"
                     "atelier tone MIDI VELOCITY SECONDS output.wav\n";
        return cmd == L"--help" ? 0 : 2;
    } catch (const std::exception &e) {
        std::cerr << "atelier: " << e.what() << "\n";
        return 1;
    }
}
