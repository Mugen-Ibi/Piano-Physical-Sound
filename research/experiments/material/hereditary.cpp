// R36. Feed a table of trials on stdin and write a binary64 trace. The
// continuous calculation and the reconstruction of each row are separate.
#include "hereditary.h"
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace {
using namespace atelier::material;

template<class... Values> void row(std::ofstream &out, Values... xs) {
    const double data[]{double(xs)...};
    for (double v : data)
        if (!std::isfinite(v))
            throw std::runtime_error("Invalid material state");
    out.write(reinterpret_cast<const char *>(data), sizeof(data));
}

void motion(std::ofstream &out, int id, const Hereditary &law, double memory, double x, double end) {
    const auto load = law.begin(x, memory);
    const auto v = load.evaluate(end);
    const double next = law.commit(memory, end);
    row(out, id, v.force, v.slope, next, law.energy(x, memory), law.energy(end, next), load.gap);
}

void strike(std::ofstream &out, int id, const Hereditary &law, int rate, double kg, double speed, double gamma) {
    const double dt = 1. / rate, compliance = 1000 * gamma * dt * dt / kg;
    double x = 0, m = 0, v = speed;
    for (int i = 0; i < rate/20; ++i) {
        const auto load = law.begin(x, m);
        const double free = x + 1000 * dt * v;
        const auto z = solveLoad(load, free, compliance);
        x = free - compliance * z.force;
        m = law.commit(m, x);
        v -= dt * z.force / kg;
        // Observe all the way to geometric separation even if an
        // intermediate interval receives zero force.
        row(out, id, i, x, v, m, z.force, z.residual, z.iterations, z.limited, law.energy(x, m),
            law.s(x) - law.epsilon * m, load.gap);
        if (x <= 0 && v < 0)
            return;
    }
    throw std::runtime_error("No geometric separation in 50 ms");
}
} // namespace

int main(int argc, char **argv) try {
    if (argc != 2)
        return 1;
    std::ofstream out(argv[1], std::ios::binary);
    out.exceptions(std::ios_base::failbit | std::ios_base::badbit);
    int count = 0;
    for (;;) {
        int id{}, rate{}, half{};
        double p{}, k{}, e{}, h{}, a{}, b{}, c{};
        if (!(std::cin >> id)) {
            if (!std::cin.eof() || count == 0)
                return 2;
            break;
        }
        if (!(std::cin >> p >> k >> e >> h >> half >> rate >> a >> b >> c) ||
            id != count || p < 1 || k <= 0 || e < 0 || e >= 1 || h <= 0 || half < 0 || half > 1)
            return 3;
        const Hereditary law(p, k, e, h, half != 0);
        if (rate == 0 && a >= 0)
            motion(out, id, law, a, b, c);
        else if (rate >= 44100 && rate <= 192000 && a > 0 && b > 0 && (c == .5 || c == 1.))
            strike(out, id, law, rate, a, b, c);
        else
            return 4;
        ++count;
    }
    out.close();
    std::cout << count << '\n';
    return 0;
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 5;
}
