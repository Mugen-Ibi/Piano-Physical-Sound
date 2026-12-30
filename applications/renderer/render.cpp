#include "renderer/render.h"
#include "score/score.h"
#include <Windows.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace piano {
namespace {
constexpr int rate = 48000;
constexpr int chunk = 1024;
struct Writer {
    HANDLE h = INVALID_HANDLE_VALUE;
    bool complete = false;
    unsigned rng = 13579;
    explicit Writer(const std::filesystem::path &file) {
        if (_wcsicmp(file.extension().c_str(), L".wav") ||
            file.relative_path().native().find(L':') != std::wstring::npos ||
            file.native().starts_with(L"\\\\.\\"))
            throw std::runtime_error("Expected a regular .wav file");
        h = CreateFileW(file.c_str(), GENERIC_WRITE | DELETE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL,
                        nullptr);
        if (h == INVALID_HANDLE_VALUE) throw std::runtime_error("Cannot create WAV (exists or inaccessible)");
    }
    ~Writer() {
        if (!complete) {
            FILE_DISPOSITION_INFO drop{TRUE};
            SetFileInformationByHandle(h, FileDispositionInfo, &drop, sizeof(drop));
        }
        CloseHandle(h);
    }
    void write(const void *buf, DWORD n) {
        DWORD written = 0;
        if (!WriteFile(h, buf, n, &written, nullptr) || written != n)
            throw std::runtime_error("WAV write failed");
    }
    void header(int frames) {
        int size = frames * 6, total = size + 36;
        write("RIFF", 4);
        write(&total, 4);
        write("WAVEfmt ", 8);
        int fmt[] = {16, 0x20001, rate, rate * 6, 24 * 65536 + 6};
        write(fmt, sizeof(fmt));
        write("data", 4);
        write(&size, 4);
    }
    float random() {
        rng = rng * 1664525 + 1013904223;
        return (rng >> 8) * (1.f / 16777216);
    }
    void samples(float *x, int count) {
        unsigned char bytes[chunk * 6];
        for (int i = 0; i < count * 2; ++i) {
            if (!std::isfinite(x[i])) throw std::runtime_error("Non-finite sample");
            float d = random();
            d -= random();
            int s = int(std::nearbyint(x[i] * 8388607.f + d));
            for (int j = 0; j < 3; ++j)
                bytes[i * 3 + j] = static_cast<unsigned char>(s >> (8 * j));
        }
        write(bytes, count * 6);
    }
    void finish() {
        if (!FlushFileBuffers(h)) throw std::runtime_error("Cannot flush WAV");
        complete = true;
    }
};
double db(double power) { return 10 * std::log10(std::max(1.e-15, power)); }
struct Meter {
    double peak{}, sum{}, side{}, dc{}, delta{}, last{}, segment{}, band[3]{}, low{}, mid{};
    int count{}, hot{};
    std::vector<double> levels;
    // Empty or coincident markers yield null instead of inventing a level.
    struct Section {
        int start, end, frames = 0;
        double energy = 0;
    };
    std::vector<Section> sections;
    size_t current = 0;
    int frame = 0;
    explicit Meter(const Score &score) {
        auto times = sectionTimes(score);
        times.push_back(score.duration); // keep the 4 second release outside the last section
        for (size_t i = 1; i < times.size(); ++i)
            sections.push_back({int(std::lround(rate * times[i - 1])), int(std::lround(rate * times[i]))});
    }
    void feed(const float *x, int n) {
        for (int i = 0; i < n; ++i) {
            double l = x[2 * i], r = x[2 * i + 1];
            if (!std::isfinite(l + r)) throw std::runtime_error("Non-finite model state");
            double p = std::max(std::abs(l), std::abs(r)), a = .5 * (l + r);
            peak = std::max(peak, p);
            hot += p > .68;
            sum += l * l + r * r;
            side += (l - r) * (l - r);
            dc += a;
            low += .0322 * (a - low);
            mid += .2791 * (a - mid);
            band[0] += low * low;
            band[1] += (mid - low) * (mid - low);
            band[2] += (a - mid) * (a - mid);
            delta = std::max(delta, std::abs(a - last));
            last = a;
            segment += .5 * (l * l + r * r);
            while (current < sections.size() && frame >= sections[current].end) ++current;
            if (current < sections.size() && frame >= sections[current].start) {
                sections[current].energy += .5 * (l * l + r * r);
                ++sections[current].frames;
            }
            ++frame;
            if (++count == rate) {
                levels.push_back(db(segment / count));
                segment = count = 0;
            }
        }
    }
    std::string report(int frames) {
        std::ostringstream o;
        o << "{\"sample_rate\":" << rate << ",\"frames\":" << frames << ",\"peak_dbfs\":" << db(peak * peak)
          << ",\"rms_dbfs\":" << db(sum / (2 * frames)) << ",\"dc\":" << dc / frames
          << ",\"max_step\":" << delta << ",\"above_knee_frames\":" << hot
          << ",\"side_dbfs\":" << db(side / (4 * frames)) << ",\"approx_band_rms_dbfs\":["
          << db(band[0] / frames) << "," << db(band[1] / frames) << "," << db(band[2] / frames)
          << "],\"second_rms_dbfs\":[";
        if (count) levels.push_back(db(segment / count));
        for (size_t i = 0; i < levels.size(); ++i)
            o << (i ? "," : "") << levels[i];
        o << "],\"section_rms_dbfs\":[";
        for (size_t i = 0; i < sections.size(); ++i) {
            if (i) o << ',';
            auto &s = sections[i];
            if (s.frames)
                o << db(s.energy / s.frames);
            else
                o << "null";
        }
        return o.str() + "]}";
    }
};
int generate(const Score &score, double tail, Params params, Writer *writer, Meter *meter) {
    if (!(score.duration >= 0 && score.duration <= 3600)) throw std::runtime_error("Invalid duration");
    int frames = int(std::ceil((score.duration + tail) * rate));
    Piano piano(rate);
    piano.setParams(params);
    piano.reset();
    if (writer) writer->header(frames);
    float data[chunk * 2];
    auto next = score.events.begin();
    int fade = tail > 0 ? rate / 4 : 0;
    for (int i = 0; i < frames;) {
        auto time = [&] {
            return next == score.events.end() ? frames : int(std::lround(next->seconds * rate));
        };
        while (next != score.events.end() && time() <= i) {
            const auto &e = *next++;
            if (e.type == 1)
                piano.noteOn(e.a, e.b);
            else if (e.type == 0)
                piano.releaseKey(e.a, e.b);
            else
                piano.control(e.a, e.b);
        }
        int n = std::min({chunk, frames - i, time() - i});
        piano.render(data, n);
        for (int j = std::max(0, frames - i - fade); j < n; ++j) {
            float a = float(frames - 1 - i - j) / fade;
            data[2 * j] *= a;
            data[2 * j + 1] *= a;
        }
        if (meter) meter->feed(data, n);
        if (writer) writer->samples(data, n);
        i += n;
    }
    if (writer) writer->finish();
    return frames;
}
} // namespace
void renderWav(const Score &score, const std::filesystem::path &path, Params p) {
    Writer w(path);
    generate(score, 4, p, &w, nullptr);
}
void renderTone(int key, int velocity, double seconds, const std::filesystem::path &path, Params params) {
    if (key < 21 || key > 108 || velocity < 1 || velocity > 127 || !(seconds >= .05 && seconds <= 60))
        throw std::runtime_error("Expected key 21..108 velocity 1..127 seconds 0.05..60");
    Score score;
    score.events.push_back({0, 1, key, velocity});
    score.duration = seconds;
    Writer w(path);
    generate(score, 0, params, &w, nullptr);
}
std::string reportAudio(const Score &score, Params p) {
    Meter meter(score);
    int n = generate(score, 4, p, nullptr, &meter);
    return meter.report(n);
}
} // namespace piano
