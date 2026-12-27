// R54c. Test the research path before any recordings are rendered.
#include "bend.h"
#include <algorithm>
#include <complex>
#include <cstdio>
#include <vector>

using namespace piano::path54;
static void require(bool condition, const char *why) {
    if (!condition)
        throw std::runtime_error(why);
}
static void confirm(int rate, double d, Shape shape, bool air) {
    constexpr double tau = 6.283185307179586476925;
    Path q;
    q.configure(rate, d, shape, air);
    std::vector<float> pulse(rate);
    double power = 0.;
    for (int i = 0; i < rate; i++) {
        float y = q.travel(i == 0 ? 1.f : 0.f);
        pulse[i] = y;
        require(std::isfinite(y) && (i >= q.first() || y == 0.f), "Anticipation");
        power += double(y) * y;
    }
    require(std::abs(power - 1.) < 2e-6, "Energy");
    q.reset();
    for (int i = 0; i < rate; i++)
        require(q.travel(0.f) == 0.f, "Reset");
    for (int i = 0; i < rate; i++)
        require(q.travel(i == 0 ? 1.f : 0.f) == pulse[i], "History");
    double low = 0., band = 0., gain = 0., sampled = 0.;
    auto target = [&](double f) {
        const double dt = air ? .19 / 343. : 0.;
        if (shape == Shape::Air)
            return dt;
        const double w = tau * (shape == Shape::Uniform ? 1000. : f);
        return dt + .40 / (2. * std::sqrt(std::sqrt(d / 3.6) * w));
    };
    for (int i = 0; i <= 4096; ++i) {
        const double w = tau * i / 8192;
        auto z = std::polar(1., -w), response = std::polar(1., -w * q.first());
        double delay = q.first();
        for (int j = 0; j < q.count(); ++j) {
            double a = q.coefficient(j);
            require(std::abs(a) < 1., "Pole");
            response *= (z - a) / (1. - a * z);
            delay += (1. - a * a) / std::norm(1. - a * z);
        }
        gain = std::max(gain, std::abs(std::abs(response) - 1.));
        double hz = rate * i / 8192.;
        if (hz >= 27.5 && hz <= 100)
            low = std::max(low, std::abs(delay / rate - target(hz)));
        if (hz >= 200 && hz <= 8500)
            band = std::max(band, std::abs(delay / rate - target(hz)));
        if (i == 0 || i == 41 || i == 271 || i == 631 || i == 2048 || i == 4096) {
            std::complex<double> u{1., 0.}, sum{0., 0.};
            for (float x : pulse) {
                sum += u * double(x);
                u *= z;
            }
            sampled = std::max(sampled, std::abs(sum - response));
        }
    }
    std::printf("%d %.0f %d %d N%d D%d gain %.2g impulse %.2g low_us %.3f band_us %.3f\n", rate, d,
                int(shape), int(air), q.count(), q.first(), gain, sampled, 1e6 * low, 1e6 * band);
    require(gain < 1.e-10 && sampled < 2.e-6 && band < .00015, "Response");
}
int main() try {
    for (int rate : {32000, 44100, 48000, 88200, 96000, 192000}) {
        confirm(rate, 32, Shape::Air, true);
        for (double d : {32., 505.}) {
            confirm(rate, d, Shape::Uniform, true);
            confirm(rate, d, Shape::Bending, true);
            confirm(rate, d, Shape::Bending, false);
        }
    }
} catch (const std::exception &e) {
    std::fprintf(stderr, "R54c %s\n", e.what());
    return 1;
}
