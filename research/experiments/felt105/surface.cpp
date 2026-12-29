// R105. One Maxwell branch in compression, in parallel with the R103 core.
// Use a fixed-count double root for every condition, including the zero branch.
#define ATELIER_STRIKE_DRIVER
#include "../strike103/coupled.cpp"

namespace piano::physics {
namespace {
struct Memory {
    double y{}, stiffness, half;

    Memory(int midi, int rate, double fraction) {
        const auto s = scaleAt(midi);
        const double omega = 2*std::numbers::pi*s.f;
        stiffness = fraction * hammerDesign(midi, s.t, s.f).mass * omega*omega;
        half = std::exp(-.5*omega/rate);
    }

    float operator()(Key &k) {
        const double free = k.predict<3, false>();
        const double mean = .5*(free+k.compression);
        const double c = k.compliance;
        auto residual = [&](double f) {
            const double x = mean - .5*c*f;
            const double velocity = (free - k.compression - c*f)/k.dt;
            const double core = k.stiffnessN * std::pow(1000*std::max(x, 0.), k.felt.power) *
                                std::clamp(1 + k.felt.hysteresis * velocity, .18, 1.9);
            return core + stiffness * half * std::max(x-y, 0.) - f;
        };
        // Compression and its rate both decrease as f grows.
        double lo = 0, hi = mean > 0 ? std::min(950., 2*mean/c) : 0;
        if (hi > 0) {
            if (hi == 950. && residual(hi) >= 0)
                throw std::runtime_error("force cap");
            for (int i=0; i<40; ++i) {
                const double m = (lo+hi)/2;
                if (residual(m) > 0)
                    lo = m;
                else
                    hi = m;
            }
        }
        const float f = float((lo+hi)/2);
        const double error = residual(f);
        const double contact = std::max(mean - .5*c*f, 0.);
        y += (1-half*half)*(contact-y);
        if (!(y >= 0 && y < .1 && f >= 0 && std::abs(error) < 1.e-4 + 1.e-5*f))
            throw std::runtime_error("unexpected rounded contact");
        return f;
    }

};
}
}

int main(int argc, char **argv) try {
    using namespace piano::physics;
    if (argc != 2)
        throw std::runtime_error("expected R103 calibration file");
    std::ifstream in(argv[1]);
    std::cout << "fraction,";
    fields();
    for (int key=81; key<=108; ++key)
        for (char label : {'K', 'P', 'L'}) {
            int midi;
            char name;
            Law law;
            if (!(in >> midi >> name >> law.power >> law.loss >> law.factor >> law.exponent)
                    || midi != key || label != name || law.factor <= 0)
                throw std::runtime_error("calibration mismatch");
            if (name == 'K')
                continue;
            for (bool shorter : {false, true}) {
                closeToCapo = shorter;
                for (int rate : {48000, 96000})
                    for (double fraction : {0., .15, .30})
                        for (int v=key==96 ? 0 : 1; v<=127; ++v) {
                            Memory solve(key, rate, fraction);
                            std::cout << fraction << ',';
                            probe(key, name, law, v, rate, solve);
                        }
            }
        }
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R105: " << e.what() << '\n';
    return 1;
}
