#include "windows/host.h"
#include "renderer/render.h"
#include <Windows.h>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <string_view>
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
size_t positive(std::wstring_view text, size_t upper) {
    size_t n = 0;
    for (wchar_t c : text) {
        if (c < L'0' || c > L'9' || (n = 10 * n + (c - L'0')) > upper)
            throw std::runtime_error("Note number or velocity out of range");
    }
    if (!n) throw std::runtime_error("Expected a positive integer");
    return n;
}
void velocities(Score &score, const fs::path &dest, int count, wchar_t **changes) {
    // Numbers follow playback order. CCs and note-offs do not consume IDs.
    std::vector<size_t> attacks;
    for (size_t i = 0; i < score.events.size(); ++i)
        if (score.events[i].type == 1) attacks.push_back(i);
    std::vector<bool> edited(attacks.size());
    for (int i = 0; i < count; ++i) {
        std::wstring_view pair(changes[i]);
        const auto split = pair.find(L'=');
        if (split == pair.npos) throw std::runtime_error("Expected NOTE=VELOCITY");
        const size_t id = positive(pair.substr(0, split), attacks.size()) - 1;
        if (edited[id]) throw std::runtime_error("Duplicate note number");
        setNoteVelocity(score, attacks[id], int(positive(pair.substr(split + 1), 127)));
        edited[id] = true;
    }
    if (_wcsicmp(dest.extension().c_str(), L".piano") == 0)
        savePiano(score, dest);
    else
        saveMidi(score, dest);
}
} // namespace
int wmain(int argc, wchar_t **argv) {
    try {
        std::wstring cmd = argc > 1 ? argv[1] : L"";
        if (argc == 2 && cmd == L"--version") {
            std::cout << "Atelier " << ATELIER_VERSION_TEXT << "\n";
            return 0;
        }
        Params settings;
        if (cmd == L"render" || cmd == L"analyze" || cmd == L"play" || cmd == L"tone") {
            bool dynamics = false, plate = false, room = false;
            int required = cmd == L"tone" ? 6 : cmd == L"render" ? 4 : 3;
            while (argc >= required + 2) {
                std::wstring_view option(argv[argc - 2]);
                int percent = integer(argv[argc - 1]);
                if (option == L"--dynamics" && !dynamics && percent >= 60 && percent <= 140) {
                    settings.dynamics = percent / 100.f;
                    dynamics = true;
                } else if (option == L"--plate" && !plate && percent >= 0 && percent <= 100) {
                    settings.plate = percent / 100.f;
                    plate = true;
                } else if (option == L"--room" && !room && percent >= 0 && percent <= 200) {
                    settings.room = percent / 100.f;
                    room = true;
                } else {
                    throw std::runtime_error("Use --dynamics 60..140, --plate 0..100, --room 0..200 at most once each");
                }
                argc -= 2;
            }
        }
        if (cmd == L"tone" && argc == 6) {
            renderTone(integer(argv[2]), integer(argv[3]), number(argv[4]), local(argv[5], true), settings);
            return 0;
        }

        if (cmd == L"velocity" && argc >= 5) {
            auto score = loadScore(local(argv[2]));
            velocities(score, local(argv[3], true), argc - 4, argv + 4);
            return 0;
        }
        if (cmd == L"notes" && argc == 3) {
            const auto score = loadScore(local(argv[2]));
            std::cout.precision(12);
            int id = 0;
            for (const auto &e : score.events)
                if (e.type == 1)
                    std::cout << "[" << ++id << "," << e.seconds << "," << e.a << "," << e.b << "]\n";
            return 0;
        }
        if (argc == 3 && (cmd == L"check" || cmd == L"analyze" || cmd == L"play" || cmd == L"events")) {
            auto score = loadScore(local(argv[2]));
            if (cmd == L"check")
                std::cout << analyzeScore(score) << "\n";
            else if (cmd == L"analyze")
                std::cout << "{\"score\":" << analyzeScore(score) << ",\"audio\":" << reportAudio(score, settings)
                          << "}\n";
            else if (cmd == L"events") {
                std::cout.precision(12);
                for (auto e : score.events)
                    std::cout << "[" << e.seconds << "," << e.type << "," << e.a << "," << e.b << "]\n";
            } else {
                Host host;
                host.start();
                host.params(settings);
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
                renderWav(score, dest, settings);
            else
                saveMidi(score, dest);
            return 0;
        }

        std::cerr << "atelier --version\n"
                     "atelier check|analyze|events|notes|play score.piano|file.mid\n"
                     "atelier velocity input output.piano|output.mid NOTE=VELOCITY [NOTE=VELOCITY ...]\n"
                     "atelier render input output.wav\natelier midi input output.mid\n"
                     "atelier tone MIDI VELOCITY SECONDS output.wav\n"
                     "render/analyze/play/tone accept --dynamics 60..140, --plate 0..100, --room 0..200 (default 100)\n";
        return cmd == L"--help" ? 0 : 2;
    } catch (const std::exception &e) {
        std::cerr << "atelier: " << e.what() << "\n";
        return 1;
    }
}
