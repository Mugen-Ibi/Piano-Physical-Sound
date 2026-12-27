#include "probe.h"
#include <algorithm>
#include <bit>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <immintrin.h>
#include <iterator>
#include <cmath>

namespace {
constexpr int rate = 48000;
struct Trial {
    const char *name;
    int key;
    Probe &ref, &test, &splitRef, &splitTest;
    int samples{}, chunks{}, states{}, packed{}, damped{}, coverage{}, mismatches[2]{};
    int ended[3]{}, first[3]{}, blow = -1;
    bool synthetic{}, owner{};
    const char *phase = "init";
    State a{}, b{}, c{}, d{};

    void require(bool ok, const char *what) {
        if (!ok && ++coverage <= 4)
            std::fprintf(stderr, "%s key=%d sample=%d %s coverage=%s\n",
                         name, key+21, samples, phase, what);
    }

    template<class T>
    void match(const char *path, const char *field, const T *x, const T *y, int n) {
        if (std::memcmp(x, y, n * sizeof(T)) == 0)
            return;
        if (++mismatches[synthetic] > 8)
            return;
        int i = 0;
        while (!std::memcmp(x + i, y + i, sizeof(T))) ++i;
        unsigned long long u = 0, v = 0;
        std::memcpy(&u, x+i, sizeof(T));
        std::memcpy(&v, y+i, sizeof(T));
        std::fprintf(stderr, "%s key=%d sample=%d %s %s %s[%d] %llx vs %llx\n",
                     name, key+21, samples, phase, path, field, i, u, v);
    }

    void compare(const char *path, const State &s, const State &t) {
        match(path, "control", s.control, t.control, 12);
        match(path, "hammer", s.hammer, t.hammer, 9);
        match(path, "scalar", s.scalar, t.scalar, 32);
        match(path, "delay", s.delay, t.delay, 32);
        if (s.pairs != t.pairs || s.control[0] != t.control[0]) {
            require(false, "layout");
            return;
        }
        if (s.control[4] && t.control[4])
            match(path, "coordinate64", s.xy, t.xy, 2*s.pairs);
        match(path, "mirror32", s.mirror, t.mirror, 2*s.pairs);
        match(path, "color", s.color, t.color, 8*s.control[0]);
    }

    void single() {
        ref.read(key, a);
        test.read(key, b);
        compare("parent-candidate", a, b);
        require(b.packed == (owner && name[0] == 'V'), "single ownership");
        packed += b.packed;
        ++states;
    }

    void split() {
        splitRef.read(key, c);
        splitTest.read(key, d);
        compare("split-parent-candidate", c, d);
        compare("parent-split", a, c);
        compare("candidate-split", b, d);
        require(d.packed == b.packed, "split ownership");
    }

    void event(const char *label, Event op) {
        phase = label;
        float r = ref.event(key, op), t = test.event(key, op);
        float u = splitRef.event(key, op), v = splitTest.event(key, op);
        match("parent-candidate", "return", &r, &t, 1);
        match("split-parent-candidate", "return", &u, &v, 1);
        match("parent-split", "return", &r, &u, 1);
        match("candidate-split", "return", &t, &v, 1);
        if (op != Event::latch && op != Event::release)
            owner = false;
        single();
        split();
        if (op == Event::strike || op == Event::shift) {
            if (!synthetic) ++blow;
            require(a.control[2] > 0 && a.control[4], "strike");
            if (op == Event::shift && a.control[1] > 1)
                require(a.scalar[19] == 0.f && a.scalar[20] > 1.f, "shift");
        }
        if (op == Event::stop || op == Event::reset)
            require(a.control[3] == 0 && !a.control[4], "inactive");
    }

    void run(const char *label, int length, float rail) {
        phase = label;
        constexpr int pattern[] = {63, 1, 7, 64, 31, 9, 2, 48, 13, 8};
        float pedal[64];
        std::fill_n(pedal, 64, rail);
        Sample u[64], v[64];
        while (length) {
            int n = std::min(length, pattern[chunks % std::size(pattern)]);
            splitRef.block(key, n, pedal, u);
            splitTest.block(key, n, pedal, v);
            ++chunks;
            for (int i = 0; i < n; ++i) {
                const bool impact = a.control[2] > 0;
                Sample r, t;
                ref.block(key, 1, pedal, &r);
                test.block(key, 1, pedal, &t);
                ++samples;
                match("parent-candidate", "audio", r.value, t.value, 9);
                match("split-parent-candidate", "audio", u[i].value, v[i].value, 9);
                match("parent-split", "audio", r.value, u[i].value, 9);
                match("candidate-split", "audio", t.value, v[i].value, 9);
                for (float x : r.value) require(std::isfinite(x), "output finite");
                owner = !impact && a.control[3] > 1 && a.scalar[5] + 1.f / rate <= .12f;
                single();
                if (!synthetic) {
                    if (impact && !a.control[2])
                        ended[blow] = samples;
                    if (owner && !first[blow]) first[blow] = samples;
                }
            }
            split();
            length -= n;
        }
    }

    int execute() {
        event("reset", Event::reset);
        event("strike", Event::strike);
        run("held", 2103, 0.f);
        require(owner, "free at latch");
        event("latch", Event::latch);
        run("latched", 317, 0.f);
        event("release", Event::release);
        run("closed", 4103, 0.f);
        damped = a.scalar[0] > 0.f && a.scalar[1] > 0.f;
        require(damped == (key + 21 < 89), "damper response");
        const float closed = a.scalar[0];
        run("half", 1001, .42f);
        run("repedal", 104, 1.f);
        if (damped) require(a.scalar[0] < closed, "repedal");
        require(owner, "free before restrike");
        event("restrike", Event::shift);
        run("restruck", 3259, 1.f);
        require(owner, "free before stop");
        event("stop", Event::stop);
        run("stopped", 65, 0.f);
        event("new-shift", Event::shift);
        run("shifted", 1700, 0.f);
        require(owner, "free before reset");
        event("reset-tail", Event::reset);
        for (int j = 0; j < 3; ++j)
            require(ended[j] > 0 && first[j] == ended[j]+1, "end and first free");
        const int physical = samples;
        synthetic = true;
        event("zero", Event::zeroBoundary);
        int negatives = 0;
        for (int i = 0; i < 2*a.pairs; ++i)
            negatives += std::bit_cast<unsigned long long>(a.xy[i]) == 0x8000000000000000ULL;
        require(negatives == a.pairs, "signed zero seed");
        run("zero-expire", 11, 1.f);
        require(!a.control[3] && !a.control[4], "expired");
        event("restart", Event::strike);
        run("restart", 53, 0.f);
        std::printf("%s,%s,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n",
                    name, name[1] == '1' ? "D1" : "D3", key+21, a.control[1], physical, samples,
                    chunks, states, packed, damped, ended[0], first[0], ended[1], first[1],
                    ended[2], first[2], negatives, mismatches[0], mismatches[1], coverage, a.pairs);
        return coverage || mismatches[0] || mismatches[1];
    }
};

int matrix(const char *name, Factory &parent, Factory &candidate) {
    auto p = parent(rate), q = candidate(rate), u = parent(rate), v = candidate(rate);
    int errors = 0;
    for (int i = 0; i < 88; ++i) {
        Trial trial{name, i, *p, *q, *u, *v};
        errors += trial.execute();
    }
    std::fflush(stdout);
    return errors;
}
}

int main() {
    std::fprintf(stderr, "MSVC=%d MXCSR=0x%x rate=%d\n", _MSC_FULL_VER, _mm_getcsr(), rate);
    if (_mm_getcsr() & (_MM_ROUND_MASK | 0x8040)) return 2;
    std::puts("candidate,parent,midi,wires,physical_samples,samples,split_blocks,single_states,active_packed,damped,"
              "end1,free1,end2,free2,end3,free3,zero_negative,physical_mismatches,synthetic_mismatches,coverage_errors,pairs");
    int errors = matrix("L1", D1, L1);
    errors += matrix("V1", D1, V1);
    errors += matrix("V3", D3, V3);
    return errors != 0;
}
