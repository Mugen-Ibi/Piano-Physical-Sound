// R98. Standalone SSE2 probe. Compile this translation unit alone.
#include "physics/strings.cpp"
#include <complex>
#include <iomanip>
#include <iostream>
#include <numbers>
#include <stdexcept>
#include <vector>

namespace piano::physics {
namespace {
static_assert(lanes == 4);
constexpr int audible = 16000;

// Extend only the contact path of Key::init. The original 16 kHz modes
// and transferUpper stay in place. No pickup or axial output for the tail.
struct Modes {
    int original{}, total{};
    double tailCompliance{}; // Static diagnostic, not added to the solver.
};
Modes extend(Key &key, const Scale &scale, int cutoff) {
    const Regulation r(key.midi);
    const float width = (.004f + .004f * key.felt.treble) / scale.length;
    Modes modes;
    for (int n = 1; n <= 96; ++n) {
        const float fn = partial(scale.f, scale.b, n);
        if (fn > cutoff)
            break;
        modes.total = n;
        if (fn <= audible) {
            modes.original = n;
            continue;
        }
        auto &z = key.g[(n - 1) / lanes];
        const int i = (n - 1) % lanes;
        const auto part = partition(r, n, fn);
        const auto loss = lossRates(r, scale, part, n, fn);
        const auto pair = lateralPair(r, n, fn);
        if (pair.fraction != 0 || simd::get(z.impulse, i) != 0 || simd::get(z.basePickup, i) != 0 ||
            simd::get(z.baseHPickup, i) != 0 || simd::get(z.baseSide, i) != 0)
            throw std::runtime_error("unexpected tail lane");

        const float shape = std::sin(pi * n * scale.point) * std::exp(-.5f * std::pow(pi * width * n, 2.f));
        const float proj = shape / (2 * pi * fn * key.strings);
        const float impulse = shape * key.dtInvMass;
        simd::set(z.shape, i, proj * (1 - part.beta));
        simd::set(z.impulse, i, impulse);
        simd::set(z.commonLoss, i, (1 - std::exp(-key.dt * loss.bridge)) / key.strings);
        const float hr = std::exp(-key.dt * loss.lateral);
        const float hw = 2 * pi * (fn + pair.split) * key.dt;
        simd::set(z.hc, i, hr * std::cos(hw));
        simd::set(z.hs, i, hr * std::sin(hw));
        simd::set(z.hProjection, i, proj * key.strings * part.beta);
        key.compliance += simd::get(z.hs, i) * impulse * simd::get(z.hProjection, i);
        const float decay = std::exp(-key.dt * loss.wire);
        for (int j = 0; j < key.strings; ++j) {
            const float d = r.offsetCents(j, n, fn, scale.b, key.strings);
            const float w = 2 * pi * fn * std::exp2(d / 1200.f) * key.dt;
            simd::set(z.c[j], i, decay * std::cos(w));
            simd::set(z.s[j], i, decay * std::sin(w));
            const float term = simd::get(z.s[j], i) * impulse * simd::get(z.shape, i);
            key.normalCompliance[j] += term;
            key.compliance += term;
        }
        const double a = shape / (2 * std::numbers::pi * fn);
        modes.tailCompliance += a * a / (key.strings * double(scale.modalMass()));
    }
    if (modes.original < 3 || (modes.original + lanes - 1) / lanes != key.count ||
        partial(scale.f, scale.b, modes.total + 1) <= cutoff)
        throw std::runtime_error("mode range");
    key.count = (modes.total + lanes - 1) / lanes;
    key.fullCompliance = key.compliance;
    return modes;
}

void strike(int midi, int velocity, int rate, int cutoff) {
    const auto scale = scaleAt(midi);
    Damper damper{};
    Key key{};
    key.damperState = &damper;
    key.init(midi, float(rate));
    const float upper = key.transferUpper;
    const Modes modes = extend(key, scale, cutoff);
    const float speed = key.strike(float(velocity), 0.f, 1.f);
    if (key.strings != 3 || key.axial.groups || !damper.raised() || key.transferUpper != upper ||
        cutoff > .38 * rate)
        throw std::runtime_error("unsupported condition");

    // Keep the accumulated totals (including loaded) when reusing the
    // bounded trace buffer. Every blow must load on the first sample.
    ForceHistory history{};
    constexpr int frames = BridgeField::frames;
    history.window = frames;
    key.history = &history;
    BridgeField field{};
    std::vector<float> force;
    const int horizon = key.contact;
    while (key.contact) {
        BridgeField::Buffer l{}, r{}, lift{}, bass{}, treble{};
        field.reset(frames);
        history.totals.count = 0;
        key.run<3>(l.data(), r.data(), frames, lift.data(), bass.data(), treble.data(), field);
        if (key.impactDelay != 0 || history.totals.truncated || key.pedalLoss != 0 || key.slideLoss != 0)
            throw std::runtime_error("unexpected contact or damper state");
        force.insert(force.end(), history.force.begin(), history.force.begin() + history.totals.count);
        if (int(force.size()) != horizon - key.contact && key.contact)
            throw std::runtime_error("incomplete block");
    }

    int bursts = 0, loaded = 0, last = 0;
    double sum = 0;
    for (int i = 0; i < int(force.size()); ++i) {
        const double f = force[i];
        if (!std::isfinite(f) || f < 0 || f >= 950)
            throw std::runtime_error("invalid or capped force");
        sum += f;
        if (f > 0) {
            bursts += i == 0 || force[i - 1] == 0;
            ++loaded;
            last = i + 1;
        }
    }
    const double impulse = sum * key.dt;
    const double momentum = key.felt.mass * (double(speed) - key.vh);
    if (int(force.size()) >= horizon || last >= int(force.size()) || loaded != history.totals.loaded ||
        sum != history.totals.sum || !(key.vh < 0) || !(std::abs(impulse - momentum) <= .001 * impulse))
        throw std::runtime_error("unresolved blow or impulse mismatch");

    std::cout << midi << ',' << velocity << ',' << rate << ',' << cutoff << ',' << modes.original << ','
              << modes.total << ',' << upper << ',' << modes.tailCompliance << ',' << speed << ','
              << key.felt.mass << ',' << key.stiffnessN << ',' << history.totals.peak << ',' << impulse << ','
              << loaded * double(key.dt) << ',' << last * double(key.dt) << ',' << bursts << ',' << -key.vh;
    for (int n = 1; n <= 3; ++n) {
        const double hz = partial(scale.f, scale.b, n);
        std::complex<double> integral{};
        for (int i = 0; i < last; ++i)
            integral += std::polar(double(force[i]) * key.dt, -2 * std::numbers::pi * hz * i * key.dt);
        if (!std::isfinite(std::abs(integral)))
            throw std::runtime_error("nonfinite force spectrum");
        std::cout << ',' << hz << ',' << integral.real() << ',' << integral.imag() << ',' << std::abs(integral);
    }
    std::cout << '\n';
}
} // namespace
} // namespace piano::physics

void header() {
    std::cout.exceptions(std::ios::badbit | std::ios::failbit);
    std::cout << std::setprecision(17)
              << "midi,velocity,rate_hz,cutoff_hz,n16,n,transfer_upper,tail_static_m_per_n,launch_m_s,"
                 "mass_kg,stiffness_n,peak_n,impulse_ns,positive_s,span_s,bursts,rebound_m_s";
    for (int n = 1; n <= 3; ++n)
        std::cout << ",f" << n << "_hz,f" << n << "_re_ns,f" << n << "_im_ns,f" << n << "_abs_ns";
    std::cout << '\n';
}

#ifndef ATELIER_CLOSURE_DRIVER
int main() try {
    header();
    for (int midi = 88; midi <= 108; ++midi)
        for (int velocity : {34, 78, 100, 111})
            for (int rate : {48000, 96000, 384000, 768000, 1536000})
                for (int cutoff : {16000, 64000, 96000})
                    if (rate >= 384000 || cutoff == 16000)
                        piano::physics::strike(midi, velocity, rate, cutoff);
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R98: " << e.what() << '\n';
    return 1;
}
#endif
