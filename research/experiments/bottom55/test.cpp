// Inspect the time, area and envelope controls in isolation from the instrument.
#include "touchdown.h"
#include <cstdio>

using namespace piano::study55;
static void check(bool ok, const char *text) {
    if (!ok)
        throw std::runtime_error(text);
}
static void testQueue(int rate) {
    Touchdown q;
    q.init(rate, true, 0.);
    const int maximum = q.wait(.01f);
    check(maximum == int(std::round(.039 * rate)) && q.wait(5.f) == 0 &&
              q.wait(1.f) == int(std::round(.00358 * rate)),
          "Physical delay");
    for (int frame = 0; frame < maximum; ++frame)
        q.advance([](int, Dose) { throw std::logic_error("Empty"); });
    // 88 coincident impulses, cancellation followed by a new impulse and a ring wrap.
    for (int k = 0; k < 88; k++) {
        q.later(k, maximum, {float(k + 1), .125f, .25f});
        q.later(k, maximum, {3, .125f, .25f});
        if (k % 3 == 1)
            q.cancel(k);
        if (k % 3 == 1 && k % 2 == 0)
            q.later(k, maximum, {1, .25f, .5f});
        if (k % 3 == 0)
            q.later(k, 1, {5, 0, 0});
    }
    int count = 0, early = 0;
    for (int frame = 0; frame < 2 * maximum + 5; ++frame) {
        q.advance([&](int key, Dose v) {
            if (frame == 1) {
                check(key % 3 == 0 && v.rail == 5 && v.hiss == 0 && v.knock == 0, "Early hit");
                ++early;
            } else {
                check(frame == maximum && (key % 3 != 1 || key % 2 == 0), "Cancel");
                check(v.rail == (key % 3 == 1 ? 1.f : float(key + 4)) && v.hiss == .25f && v.knock == .5f,
                      "Impulse");
                ++count;
            }
        });
    }
    check(count == 73 && early == 30, "Hit count");
    q.later(87, 1, {1, 1, 1});
    q.reset();
    for (int f = 0; f <= maximum; ++f)
        q.advance([](int, Dose) { throw std::logic_error("Residual"); });
    std::printf("%d Hz storage %zu delay @ 0.5 m/s %d frames\n", rate,
                q.line.size() * sizeof(Touchdown::Slot), q.wait(.5f));
}
static void checkPulse(int rate, double ms) {
    Touchdown q;
    q.init(rate, false, ms);
    check(q.line.empty(), "No queue required");
    double impulse = 0., energy = 0., old = 0.;
    q.rise = 1.f;
    float raw = 1.f;
    for (int i = 0; i < rate / 5; ++i) {
        float a = float(i == 0), b = -.5f * a;
        q.soften(a, b);
        check(a >= 0.f && b == -.5f * a && (i < q.span || a == 0.f), "FIR shape");
        impulse += a;
        float env = q.opening(raw);
        check((i == 0 ? env == 0 : env >= 0) && std::isfinite(env), "Envelope");
        energy += double(env) * env;
        old += double(raw) * raw;
        raw *= 1.f - 190 * (1.f / rate);
    }
    std::printf("%d Hz %.2f ms width %d impulse %.9g energy ratio %.9g\n", rate, ms, q.span, impulse,
                energy / old);
    check(std::abs(impulse - 1.) < 2e-7 && std::abs(energy / old - 1.) < 2e-5, "Area or energy");
    q.reset();
    float a = 0, b = 0;
    q.soften(a, b);
    check(a == 0 && b == 0 && q.opening(0) == 0, "Reset");
}
int main() try {
    for (int rate : {44100, 48000, 88200, 96000}) {
        testQueue(rate);
        for (double ms : {.25, .5, 1.})
            checkPulse(rate, ms);
    }
} catch (const std::exception &e) {
    std::fprintf(stderr, "R55a failed: %s\n", e.what());
    return 1;
}
