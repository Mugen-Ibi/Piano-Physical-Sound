// A12. Compare named fields only, never serialized C++ objects or their padding.
#include "physics/action.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <stdexcept>

namespace {
using namespace piano::physics;
using piano::dsp::Vec4;
using piano::simd::get;

class Record {
    std::ofstream file;
    std::size_t words{};

  public:
    explicit Record(const char *path) : file(path, std::ios::binary) {
        file.exceptions(std::ios::failbit | std::ios::badbit);
    }
    void add(float v) {
        if (!std::isfinite(v))
            throw std::runtime_error("non-finite mechanism output");
        file.write(reinterpret_cast<const char *>(&v), sizeof v);
        ++words;
    }
    void lanes(Vec4 v) {
        for (int j = 0; j < 4; ++j)
            add(get(v, j));
    }
    void mark(int rate, const char *test) const {
        std::printf("%d %s %zu\n", rate, test, words);
    }
    void close() { file.close(); }
};

template<class Modes> void response(Record &log, Modes m) {
    log.lanes(m.c);
    log.lanes(m.s);
    log.lanes(m.level);
    log.lanes(m.side);
    m.x = _mm_set1_ps(1.f);
    m.v = _mm_setzero_ps();
    for (int i = 0; i < 1024; ++i) {
        log.lanes(m.next());
        log.lanes(m.x);
        log.lanes(m.v);
    }
}

void banks(Record &log, const Action &a) {
    for (const auto &b : a.frame)
        response(log, b);
    for (const auto &b : a.impact) {
        response(log, b.ring);
        response(log, b.rise);
    }
    response(log, a.returns.ring);
    response(log, a.returns.transfer);
    response(log, a.returns.rise);
    response(log, a.bed.ring);
    response(log, a.bed.rise);
}

void keys(Record &log, Action &a) {
    for (int k = 21; k <= 108; ++k) {
        const auto &projection = a.projection[k - 21];
#ifdef ATELIER_SEPARATED_DRIVE
        const auto &d = projection.drive;
#else
        const auto &d = projection;
#endif
        for (float v : {d.kick, d.kickExponent, d.flex, d.flexExponent,
                        d.tail, d.tailExponent, d.actionGain, d.frameGain})
            log.add(v);
        for (auto &q : projection.action)
            log.lanes(q);
        for (auto &q : projection.frame)
            log.lanes(q);
        for (float speed : {0.f, .18f, 1.47f, 5.2f}) {
            a.reset();
            a.strike(k, speed);
            for (auto &q : a.actionModes)
                log.lanes(q.v);
            for (auto &q : a.frame) {
                log.lanes(q.x);
                log.lanes(q.v);
            }
        }
    }
}

void history(Record &log, Action &a, int rate) {
    std::array<Damper, 88> keys{};
    a.reset();
    auto play = [&](int frames, float support) {
        constexpr int chunks[] = {1, 2, 63, 64, 17};
        for (int block = 0; frames; ++block) {
            const int n = std::min(frames, chunks[block % 5]);
            Keybed::Mask events[64]{};
            float lift[64];
            std::fill_n(lift, n, support);
            a.bed.collect(events, n);
            a.returns.collect(keys, lift, n);
            for (int i = 0; i < n; ++i) {
                const auto sample = a.next(0, events[i], i);
                float l = 0, r = 0;
                a.addNearField(l, r);
                for (float v : {sample.pressure, sample.railSide, sample.caseMid, sample.caseSide, l, r})
                    log.add(v);
            }
            frames -= n;
        }
    };
    for (int k = 21; k <= 108; ++k) {
        keys[k - 21].held = true;
        a.strike(k, .3f + .048f * (k - 21));
    }
    play(rate / 25, 0);
    for (int k = 21; k <= 108; ++k) {
        keys[k - 21].held = false;
        a.release(k, .5f);
    }
    play(rate / 100, .5f);
    for (int k = 21; k <= 108; k += 3) {
        keys[k - 21].held = true;
        a.strike(k, 2.4f);
    }
    play(rate / 20, .5f);
    for (int k = 21; k <= 108; k += 3) {
        keys[k - 21].held = false;
        a.release(k, 0);
    }
    play(rate / 2, 0);
    a.reset();
    play(64, 0);
}
} // namespace

int main(int argc, char **argv) {
    static_assert(sizeof(float) == 4);
    if (argc != 2)
        return 2;
    Record out(argv[1]);
    for (int rate : {44100, 48000, 88200, 96000}) {
        Action a(rate, 1.f / rate);
        a.reset();
        out.mark(rate, "start");
        banks(out, a);
        out.mark(rate, "poles");
        keys(out, a);
        out.mark(rate, "keys");
        history(out, a, rate);
        out.mark(rate, "history");
    }
    out.close();
}
