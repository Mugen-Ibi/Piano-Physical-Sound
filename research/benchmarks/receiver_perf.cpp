// Synthetic receiver state and output check for isolated R24 builds.
// See tools/receiver_perf.py for the additional test-only instrumentation.
#include "piano.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

namespace {
std::vector<unsigned char> trace;
size_t used{};

bool save(const char *path, const void *data, size_t size) {
    FILE *out{};
    if (fopen_s(&out, path, "wb"))
        return false;
    bool ok = std::fwrite(data, 1, size, out) == size;
    return !std::fclose(out) && ok;
}
} // namespace

void receiverTrace(const void *data, size_t size) {
    if (size > trace.size() - used)
        std::abort();
    std::memcpy(trace.data() + used, data, size);
    used += size;
}

int main(int argc, char **argv) {
    if (argc != 5)
        return 2;
    const int rate = std::atoi(argv[1]), block = std::atoi(argv[2]);
    if (rate < 44100 || rate > 96000 || (block != 0 && (block < 7 || block > 192)))
        return 2;
    piano::Piano piano(rate);
    std::vector<float> out(2 * rate);
    trace.resize(64 * 1024 * 1024);
    int frame = 0, partition = 0;
    auto play = [&](int frames) {
        while (frames > 0) {
            // Zero selects a repeating permutation of all lengths 1..64.
            const int cap = block ? block : 1 + (37 * partition++ % 64);
            const int n = std::min(frames, cap);
            if (frame + n > rate)
                std::abort();
            piano.render(out.data() + 2 * frame, n);
            frame += n;
            frames -= n;
        }
    };
    auto key = [](int i) { return 21 + (37 * i % 88); };
    // One raised bass course and the always-open treble leave an odd last job.
    piano.noteOn(21, 127);
    play(2144);
    piano.control(66, 127);
    piano.noteOff(21);
    piano.noteOn(22, 2);
    play(65);
    piano.control(66, 0);
    piano.noteOff(22);
    play(rate / 25);
    piano.control(64, 127);
    for (int i = 0; i < 88; ++i)
        piano.noteOn(key(i), 1 + 59 * i % 127);
    play(rate / 50);
    piano.control(123, 0);
    play(113);
    piano.control(64, 0);
    play(rate / 14);
    // Traverse partial positions in both directions with overlapping releases.
    for (int j = 0; j < 256; ++j) {
        piano.control(64, j < 128 ? j : 255 - j);
        piano.control(67, 13 * j % 128);
        piano.control(66, j % 17 < 5 ? 127 : 0);
        piano.noteOn(key(j), 1 + 29 * j % 127);
        play(1 + (j * 7 % 37));
        piano.noteOff(key(j));
        if (j % 7 == 0)
            piano.stopCourse(key(j + 4));
        play(16);
    }
    piano.control(121, 0);
    play(rate / 9);
    piano.control(120, 0);
    play(67);
    piano.noteOn(108, 64);
    play(513);
    for (int i = 0; i < frame * 2; ++i)
        if (!std::isfinite(out[i]) || std::abs(out[i]) > .991f)
            return 3;
    if (!used || !save(argv[3], out.data(), size_t(frame) * 2 * sizeof(float)) ||
        !save(argv[4], trace.data(), used))
        return 4;
    std::printf("%d %zu\n", frame, used);
}
