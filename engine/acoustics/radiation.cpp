#include "acoustics/radiation.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <immintrin.h>
#include <limits>
#include <numbers>
#include <numeric>
#include <stdexcept>
#include <vector>

namespace piano {
namespace {
constexpr size_t head = 64, tail = 1024;
constexpr double pi = std::numbers::pi;

// Resample discrete impulse weights, preserving their sum even at the
// boundaries. All taps with the same fractional position share one window.
std::vector<float> resample(const float *ir, size_t frames, int rate, int irRate) {
    const int gcd = std::gcd(rate, irRate);
    const size_t up = rate / gcd, down = irRate / gcd;
    if (frames > (std::numeric_limits<size_t>::max() - (down - 1)) / up)
        throw std::length_error("Radiation impulse response too long");
    const size_t count = (frames * up + down - 1) / down;
    if (count > std::vector<float>().max_size() / 4)
        throw std::length_error("Resampled radiation impulse response too long");
    const double scale = std::min(1., double(down) / up);
    constexpr double lobes = 16;
    const size_t radius = size_t(std::ceil(lobes / scale));
    std::vector<double> weights(2 * radius + 1);
    std::vector<float> result(4 * count);
    for (size_t phase = 0; phase < std::min(frames, down); ++phase) {
        const double fraction = double(phase * up % down) / down;
        for (size_t i = 0; i < weights.size(); ++i) {
            const double x = (double(i) - radius - fraction) * scale;
            const double a = pi * x;
            const double sinc = x == 0 ? 1 : std::sin(a) / a;
            const double window = .42 + .5 * std::cos(a / lobes) + .08 * std::cos(2 * a / lobes);
            weights[i] = std::abs(x) >= lobes ? 0 : sinc * window;
        }
        for (size_t k = phase; k < frames; k += down) {
            const size_t center = k * up / down;
            const size_t start = center - std::min(radius, center);
            const size_t end = std::min(count, center + radius + 1);
            const double *w = weights.data() + (start + radius - center);
            const double norm = 1 / std::accumulate(w, w + (end - start), 0.);
            for (size_t j = start; j < end; ++j) {
                const float gain = float(*w++ * norm);
                for (int ch = 0; ch < 4; ++ch)
                    result[4 * j + ch] += ir[4 * k + ch] * gain;
            }
        }
    }
    return result;
}

// One complex FFT carries two real signals. Its real and imaginary time
// channels are bass/treble on input and left/right on output.
template <size_t N> struct Transform {
    static_assert(N >= 4 && (N & (N - 1)) == 0);
    std::array<size_t, N> reverse{};
    float wr[N]{}, wi[N]{};
    float re[N]{}, im[N]{};

    Transform() {
        for (size_t k = 1; k < N; ++k)
            reverse[k] = reverse[k / 2] / 2 + (k & 1) * (N / 2);
        for (size_t step = 1; step < N; step *= 2)
            for (size_t k = 0; k < step; ++k) {
                wr[step + k] = float(std::cos(pi * k / step));
                wi[step + k] = float(-std::sin(pi * k / step));
            }
    }

    // Swapping the arrays before and after the FFT gives an unscaled inverse.
    void run(float *r, float *i) const noexcept {
        for (size_t k = 0; k < N; ++k) {
            const size_t j = reverse[k];
            if (k < j) {
                std::swap(r[k], r[j]);
                std::swap(i[k], i[j]);
            }
        }
        for (size_t step = 1; step < 4; step *= 2)
            for (size_t base = 0; base < N; base += 2 * step)
                for (size_t k = 0; k < step; ++k) {
                    const size_t p = base + k, q = p + step;
                    const float a = wr[step + k] * r[q] - wi[step + k] * i[q];
                    const float b = wi[step + k] * r[q] + wr[step + k] * i[q];
                    r[q] = r[p] - a;
                    i[q] = i[p] - b;
                    r[p] += a;
                    i[p] += b;
                }
        // Four independent butterflies at a time. Keep the same twiddle
        // factors and operation order as the scalar stages above.
        for (size_t step = 4; step < N; step *= 2)
            for (size_t base = 0; base < N; base += 2 * step)
                for (size_t k = 0; k < step; k += 4) {
                    const size_t p = base + k, q = p + step;
                    const __m128 c = _mm_loadu_ps(wr + step + k), s = _mm_loadu_ps(wi + step + k);
                    const __m128 x = _mm_loadu_ps(r + q), y = _mm_loadu_ps(i + q);
                    const __m128 a = _mm_sub_ps(_mm_mul_ps(c, x), _mm_mul_ps(s, y));
                    const __m128 b = _mm_add_ps(_mm_mul_ps(s, x), _mm_mul_ps(c, y));
                    const __m128 u = _mm_loadu_ps(r + p), v = _mm_loadu_ps(i + p);
                    _mm_storeu_ps(r + q, _mm_sub_ps(u, a));
                    _mm_storeu_ps(i + q, _mm_sub_ps(v, b));
                    _mm_storeu_ps(r + p, _mm_add_ps(u, a));
                    _mm_storeu_ps(i + p, _mm_add_ps(v, b));
                }
    }
};

// Overlap-add stage with a one-block delay. Partition zero starts at tap B,
// so the completed output is due exactly on the next call, even for B = 1024.
template <size_t B> struct Stage {
    static constexpr size_t n = B * 2;
    // The last vector includes Nyquist followed by three zero lanes.
    struct Spectrum {
        alignas(16) float r[B + 4]{}, i[B + 4]{};
    };
    struct Pair {
        Spectrum a, b;
    };
    struct Matrix {
        Pair bass, treble;
    };
    Transform<n> fft;
    std::vector<Matrix> filter;
    std::vector<Pair> history;
    Pair sum;
    std::array<float, B> left{}, right{}, overlapL{}, overlapR{};
    size_t pos = 0, write = 0, valid = 0;

    void forward(Pair &out, float scale) noexcept {
        fft.run(fft.re, fft.im);
        // Split X = FFT(a + ib) using X[k] and conj(X[-k]).
        for (size_t k = 0; k <= B; ++k) {
            const size_t j = (n - k) & (n - 1);
            out.a.r[k] = scale * (fft.re[k] + fft.re[j]);
            out.a.i[k] = scale * (fft.im[k] - fft.im[j]);
            out.b.r[k] = scale * (fft.im[k] + fft.im[j]);
            out.b.i[k] = scale * (fft.re[j] - fft.re[k]);
        }
    }

    void prepare(const float *ir, size_t frames) {
        if (frames <= B)
            return;
        const size_t blocks = (frames - 1) / B;
        filter.resize(blocks);
        history.resize(blocks);
        for (size_t p = 0; p < blocks; ++p) {
            for (int ch : {0, 2}) {
                const size_t first = (p + 1) * B;
                const size_t length = std::min(B, frames - first);
                for (size_t i = 0; i < length; ++i) {
                    fft.re[i] = ir[(first + i) * 4 + ch];
                    fft.im[i] = ir[(first + i) * 4 + ch + 1];
                }
                std::fill(fft.re + length, fft.re + n, 0.f);
                std::fill(fft.im + length, fft.im + n, 0.f);
                // Fold the inverse FFT normalization into the IR at setup.
                forward(ch == 0 ? filter[p].bass : filter[p].treble, .5f / n);
            }
        }
    }

    static void multiplyAdd(Spectrum &dest, const Spectrum &x, const Spectrum &h) noexcept {
        for (size_t k = 0; k <= B; k += 4) {
            const __m128 xr = _mm_load_ps(x.r + k), xi = _mm_load_ps(x.i + k);
            const __m128 hr = _mm_load_ps(h.r + k), hi = _mm_load_ps(h.i + k);
            const __m128 r = _mm_sub_ps(_mm_mul_ps(xr, hr), _mm_mul_ps(xi, hi));
            const __m128 i = _mm_add_ps(_mm_mul_ps(xr, hi), _mm_mul_ps(xi, hr));
            _mm_store_ps(dest.r + k, _mm_add_ps(_mm_load_ps(dest.r + k), r));
            _mm_store_ps(dest.i + k, _mm_add_ps(_mm_load_ps(dest.i + k), i));
        }
    }

    void process() noexcept {
        std::fill(fft.re + B, fft.re + n, 0.f);
        std::fill(fft.im + B, fft.im + n, 0.f);
        forward(history[write], .5f);
        valid = std::min(valid + 1, history.size());
        sum = {};
        size_t read = write;
        for (size_t p = 0; p < valid; ++p) {
            const auto &x = history[read];
            const auto &h = filter[p];
            multiplyAdd(sum.a, x.a, h.bass.a);
            multiplyAdd(sum.b, x.a, h.bass.b);
            multiplyAdd(sum.a, x.b, h.treble.a);
            multiplyAdd(sum.b, x.b, h.treble.b);
            read = read == 0 ? history.size() - 1 : read - 1;
        }
        if (++write == history.size())
            write = 0;
        for (size_t k = 0; k <= B; ++k) {
            const size_t j = (n - k) & (n - 1);
            fft.re[k] = sum.a.r[k] - sum.b.i[k];
            fft.im[k] = sum.b.r[k] + sum.a.i[k];
            fft.re[j] = sum.a.r[k] + sum.b.i[k];
            fft.im[j] = sum.b.r[k] - sum.a.i[k];
        }
        fft.run(fft.im, fft.re);
        for (size_t i = 0; i < B; ++i) {
            left[i] = fft.re[i] + overlapL[i];
            right[i] = fft.im[i] + overlapR[i];
            overlapL[i] = fft.re[B + i];
            overlapR[i] = fft.im[B + i];
        }
    }

    void tick(float bass, float treble, float &l, float &r) noexcept {
        if (history.empty())
            return;
        l += left[pos];
        r += right[pos];
        fft.re[pos] = bass;
        fft.im[pos] = treble;
        if (++pos == B) {
            process();
            pos = 0;
        }
    }

    void reset() noexcept {
        // No need to clear the full spectral delay line. Only freshly
        // written blocks count towards valid, including after a partial block.
        pos = write = valid = 0;
        left.fill(0);
        right.fill(0);
        overlapL.fill(0);
        overlapR.fill(0);
    }
};

float horizontalSum(__m128 v) noexcept {
    v = _mm_add_ps(v, _mm_movehl_ps(v, v));
    return _mm_cvtss_f32(_mm_add_ss(v, _mm_shuffle_ps(v, v, 1)));
}
} // namespace

struct Radiation::State {
    alignas(16) float h[4][head]{};
    float low[2 * head]{}, high[2 * head]{};
    size_t pos = 0, remaining = 0, length = 0;
    Stage<head> early;
    Stage<tail> late;

    void prepare(const float *ir, size_t frames) {
        length = frames;
        for (size_t i = 0; i < std::min(head, frames); ++i)
            for (int ch = 0; ch < 4; ++ch)
                h[ch][i] = ir[i * 4 + ch];
        early.prepare(ir, std::min(tail, frames));
        late.prepare(ir, frames);
    }

    void reset() noexcept {
        std::fill_n(low, 2 * head, 0.f);
        std::fill_n(high, 2 * head, 0.f);
        pos = remaining = 0;
        early.reset();
        late.reset();
    }

    void tick(float bass, float treble, float &l, float &r) noexcept {
        if (std::abs(bass) < 1.e-30f)
            bass = 0;
        if (std::abs(treble) < 1.e-30f)
            treble = 0;
        if (bass != 0 || treble != 0)
            remaining = length;
        if (remaining == 0) {
            l = r = 0;
            return;
        }
        // Mirrored input history keeps the 64 most recent samples contiguous.
        pos = (pos + head - 1) & (head - 1);
        low[pos] = low[pos + head] = bass;
        high[pos] = high[pos + head] = treble;
        __m128 bl{}, br{}, tl{}, tr{};
        for (size_t i = 0; i < head; i += 4) {
            const __m128 b = _mm_loadu_ps(low + pos + i);
            const __m128 t = _mm_loadu_ps(high + pos + i);
            bl = _mm_add_ps(bl, _mm_mul_ps(b, _mm_load_ps(h[0] + i)));
            br = _mm_add_ps(br, _mm_mul_ps(b, _mm_load_ps(h[1] + i)));
            tl = _mm_add_ps(tl, _mm_mul_ps(t, _mm_load_ps(h[2] + i)));
            tr = _mm_add_ps(tr, _mm_mul_ps(t, _mm_load_ps(h[3] + i)));
        }
        l = horizontalSum(_mm_add_ps(bl, tl));
        r = horizontalSum(_mm_add_ps(br, tr));
        early.tick(bass, treble, l, r);
        late.tick(bass, treble, l, r);
        if (--remaining == 0)
            reset();
    }
};

Radiation::Radiation(int sampleRate, const float *ir, size_t frames, int irRate) {
    if (!ir || !frames || sampleRate <= 0 || irRate <= 0)
        throw std::invalid_argument("Invalid radiation impulse response");
    if (frames > std::vector<float>().max_size() / 4)
        throw std::length_error("Radiation impulse response too long");
    state = std::make_unique<State>();
    if (sampleRate == irRate)
        state->prepare(ir, frames);
    else {
        auto converted = resample(ir, frames, sampleRate, irRate);
        state->prepare(converted.data(), converted.size() / 4);
    }
}
Radiation::~Radiation() = default;
void Radiation::reset() noexcept {
    state->reset();
}
void Radiation::tick(float bass, float treble, float &outL, float &outR) noexcept {
    state->tick(bass, treble, outL, outR);
}
} // namespace piano
