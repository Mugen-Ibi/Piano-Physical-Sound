// Private experiment interface. Only one 48 kHz engine is used per thread.
// Work with individual string drives from the same run. No notes are removed.
#include "parameters/keyboard.h"
#if defined(_WIN32)
#define CARRY_API extern "C" __declspec(dllexport)
#else
#define CARRY_API extern "C" __attribute__((visibility("default")))
#endif

CARRY_API int carry_begin(const int *plan, float factor, float *courses, float *mix) {
    using piano::physics::carry::tape;
    if (!plan || !courses || !mix || tape.courses) return 0;
    if (plan[0] < 0 || plan[1] <= plan[0] || plan[1] > 48000 * 3600 ||
        plan[1] - plan[0] > 48000 * 30 || plan[2] < plan[0] || plan[3] < plan[0] ||
        plan[4] < plan[2] || plan[4] < plan[3] || plan[4] > plan[1] ||
        !(factor >= 0 && factor <= 1)) return 0;
    for (int j = 0; j < 5; ++j) {
        if (plan[5 + j] < 21 || plan[5 + j] > 108) return 0;
        for (int k = 0; k < j; ++k)
            if (plan[5 + k] == plan[5 + j]) return 0;
    }
    tape.first = plan[0];
    tape.stop = plan[1];
    tape.fromLoss = plan[2];
    tape.fromGap = plan[3];
    tape.until = plan[4];
    for (int j = 0; j < 5; ++j) tape.keys[j] = plan[5 + j];
    tape.lower = (plan[10] & 1) != 0;
    tape.weaker = (plan[10] & 2) != 0;
    tape.factor = factor;
    tape.courses = courses;
    tape.mix = mix;
    return 1;
}
CARRY_API int carry_end() {
    auto &tape = piano::physics::carry::tape;
    int n = tape.frame;
    tape = {};
    return n;
}

// With midi=0 read the summed, already dispersed active-string drive.
// A single key needs the identical eight all-pass sections before radiation.
CARRY_API int carry_project(int midi, const float *in, int n, float *out) try {
    using namespace piano;
    using namespace piano::physics;
    if (!in || !out || n < 1 || n > 48000 * 30 || (midi && (midi < 21 || midi > 108))) return 0;
    auto field = std::make_unique<acoustics::Field>(48000, 1.f / 48000);
    const Params params{};
    field->reset(params);
    const auto old = _mm_getcsr();
    _mm_setcsr(old | 0x8040u);
    __m128 delay[8]{};
    const auto pole = _mm_set1_ps(std::exp(-2 * pi * 160.f / 48000.f));
    for (int i = 0; i < n; ++i, in += midi ? 20 : 8) {
        float x[4];
        __m128 sample = _mm_loadu_ps(in);
        if (midi && midi < firstTrichord) {
            for (auto &d : delay) {
                auto next = _mm_sub_ps(d, _mm_mul_ps(sample, pole));
                d = _mm_add_ps(sample, _mm_mul_ps(next, pole));
                sample = next;
            }
        }
        _mm_storeu_ps(x, sample);
        auto z = field->project({x[0], x[1], x[2], x[3], in[4], 0, 0}, {}, params);
        *out++ = z.left * .70f;
        *out++ = z.right * .70f;
    }
    _mm_setcsr(old);
    return 1;
} catch (...) { return 0; }
