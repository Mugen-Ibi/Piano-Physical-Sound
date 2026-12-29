// R128, only in the R122 worktree. Use the R103 normal-point path as a control.
#define ATELIER_STRIKE_DRIVER
#include "../strike103/coupled.cpp"
#include <string_view>

namespace piano::physics {
namespace {
void triangle(Key &k, const Scale &s, bool inria) {
    constexpr float a = .003f; // Half support. Unit integral over [-a,a].
    if (scaleTrial() != 'D' || std::min(s.point, 1 - s.point) * s.length <= a)
        throw std::runtime_error("invalid triangle support");
    if (inria) {
        const float mass = float(.0112 - .000062348 * (s.k - 20));
        k.felt.hardness *= mass / k.felt.mass;
        k.felt.mass = mass; // Unchanged periodRatio. L uses mass * factor below.
    }
    // Replace both sides of the contact projection and rebuild the same
    // end-of-step compliance as Key::init. No pressure outputs are observed.
    const Regulation r(s.k);
    float total = k.dt * k.dt / k.felt.mass;
    for (auto &c : k.normalCompliance)
        c = 0;
    for (int n = 1; n <= lanes * k.count; ++n) {
        const float fn = partial(s.f, s.b, n);
        if (fn > 16000.f)
            break;
        Group &z = k.g[(n-1) / lanes];
        const int i = (n-1) % lanes;
        const double u = std::numbers::pi * n * a / (2 * s.length);
        const double sinc = std::sin(u) / u;
        const float shape = float(std::sin(pi * n * s.point) * sinc * sinc);
        const float cross = partition(r, n, fn).beta;
        const float fraction = lateralPair(r, n, fn).fraction;
        const float proj = shape / (2 * pi * fn * k.strings);
        const float impulse = shape * k.dtInvMass;
        simd::set(z.impulse, i, impulse);
        simd::set(z.shape, i, proj * (1 - cross));
        simd::set(z.hProjection, i, proj * k.strings * cross * (1 - fraction));
        if (n == 1) {
            k.bShape = proj * k.strings * cross * fraction;
            total += k.bs * impulse * k.bShape;
        }
        total += simd::get(z.hs, i) * impulse * simd::get(z.hProjection, i);
        for (int j = 0; j < k.strings; ++j) {
            const float c = simd::get(z.s[j], i) * impulse * simd::get(z.shape, i);
            total += c;
            k.normalCompliance[j] += c;
        }
    }
    k.compliance = k.fullCompliance = total;
}

void testBlow(int midi, char geometry, char law, const Law &l, int command, int rate) {
    const Scale s = diagnosticScale(midi);
    Key k{};
    Damper damper{};
    k.damperState = &damper;
    k.init(midi, float(rate));
    if (geometry == 'H' || geometry == 'I')
        triangle(k, s, geometry == 'I');
    const float launch = k.strike(float(command), 0, 1.f);
    if (law == 'L') {
        k.felt.power = l.power;
        k.felt.hysteresis = l.loss / launch;
        k.stiffnessN = k.felt.mass * l.factor; // L exponent is zero.
    }
    if (k.strings != 3 || k.axial.groups || !damper.raised() || closeToCapo)
        throw std::runtime_error("unsupported contact");
    double peak = 0, impulse = 0;
    std::complex<double> fundamental{}, sum1{};
    for (int i = 0; i < 12 * rate / 1000; ++i) {
        float load = 0, upper = 0;
        const float loss = k.extraLoss;
        k.extraLoss = loss < 3.e-8f ? 0.f : loss*k.lossRetention;
        if (!k.contact) {
            k.step<3, false>(loss, load, upper);
            continue;
        }
        const float f = k.hammer<3, false>();
        k.step<3, true>(loss, load, upper, f);
        if (!std::isfinite(f) || f < 0)
            throw std::runtime_error("invalid pressure");
        if (f > 0) {
            peak = std::max(peak, double(f));
            impulse += double(f) * k.dt;
            fundamental += std::polar(double(f) * k.dt, -2 * std::numbers::pi * s.f * i * k.dt);
        }
    }
    if (std::abs(impulse - (double(launch)-k.vh)*k.felt.mass) > .001*impulse)
        throw std::runtime_error("impulse mismatch");
    const Group &z = k.g[0];
    for (int j = 0; j < 3; ++j)
        sum1 += std::complex<double>(simd::get(z.x[j], 0), simd::get(z.v[j], 0));
    const double phi = simd::get(z.impulse, 0) / k.dtInvMass;
    const double impedance = s.tension / (2. * s.f * s.length);
    std::cout << midi << ',' << law << ',' << geometry << ',' << rate << ',' << command << ','
              << launch << ',' << k.felt.power << ',' << k.stiffnessN << ',' << s.point << ','
              << peak << ',' << k.contact << ',' << -k.vh << ',' << impulse << ','
              << std::abs(fundamental) << ',' << phi << ',' << radius(k) << ','
              << impedance * std::abs(sum1) << ',' << impedance << ',' << s.modalMass() << ','
              << k.felt.mass << ',' << s.length << '\n';
}
}
}

int main(int argc, char **argv) try {
    using namespace piano::physics;
    const char trial = scaleTrial();
    const bool ref = argc == 3 && std::string_view(argv[2]) == "ref" && trial == 'J';
    if ((!ref && argc != 2) || (trial != 'J' && trial != 'M' && trial != 'D'))
        throw std::runtime_error("expected calibration file [ref] and R122_SCALE=J/M/D");
    std::ifstream in(argv[1]);
    if (ref)
        fields();
    else {
        std::cout.exceptions(std::ios::badbit | std::ios::failbit);
        std::cout << std::setprecision(17)
                  << "midi,law,geometry,rate,command,launch,power,K,point,peak,remaining,rebound,"
                     "impulse,F1,phi,at_12ms,bridge,Z,modal,hammer,length\n";
    }
    auto solve = [](Key &k){ return k.hammer<3, false>(); };
    for (int key = 81; key <= 108; ++key) {
        Law l;
        for (char expected : std::string_view("KPL")) {
            int midi;
            char name;
            if (!(in >> midi >> name >> l.power >> l.loss >> l.factor >> l.exponent)
                || midi != key || name != expected || !(l.factor > 0))
                throw std::runtime_error("invalid R103 calibration");
        }
        if (l.exponent != 0 || l.loss != .9f)
            throw std::runtime_error("unexpected L law");
        for (char g : std::string_view(trial == 'D' ? "DHI" : trial == 'M' ? "M" : "J"))
            for (char law : {'J', 'L'})
                for (int rate : {48000, 96000})
                    for (int v = 1; v <= 127; ++v)
                        if (ref)
                            probe(key, law, l, v, rate, solve);
                        else
                            testBlow(key, g, law, l, v, rate);
    }
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R128: " << e.what() << '\n';
    return 1;
}
