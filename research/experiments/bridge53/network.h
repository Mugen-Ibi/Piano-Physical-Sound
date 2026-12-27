// R53b. Shared mass-normalized soundboard with a power-conserving bridge step.
// The host provides the aggregate force and stiffness of each active course.
#pragma once
#include <array>
#include <cmath>
#include <stdexcept>

namespace piano::study53 {
namespace {
constexpr int keys = 88;
constexpr int capacity = 128;
constexpr double tau = 6.283185307179586476925286766559;
struct Port {
    int key; // 0 to 87
    double force, stiffness;
    double displacement{};
};

class Network {
    struct Mode {
        double a, b, c, hz;
    };
    using Column = std::array<double, capacity>;
    using Row = std::array<double, keys>;
    std::array<Column, keys> basis{};
    std::array<Row, keys> gram{}, lower{};
    std::array<Mode, capacity> mode{};
    Column position{}, velocity{};
    std::array<int, keys> membership{};
    Row stiffness{}, scale{};
    int modes{}, previous{};
    double step;

    // Work with sqrt(G) * displacement to keep the Schur complement symmetric.
    void factor(Port *port, int n) {
        bool same = previous == n;
        for (int i = 0; i < n; ++i)
            same = same && membership[i] == port[i].key && stiffness[i] == port[i].stiffness;
        if (same)
            return;
        for (int i = 0; i < n; ++i) {
            membership[i] = port[i].key;
            stiffness[i] = port[i].stiffness;
            scale[i] = std::sqrt(stiffness[i]);
            for (int j = 0; j <= i; ++j) {
                double a = (i == j ? 1. : 0.) +
                           .25 * step * step * scale[i] * scale[j] * gram[membership[i]][membership[j]];
                for (int k = 0; k < j; ++k)
                    a -= lower[i][k] * lower[j][k];
                lower[i][j] = (i == j) ? std::sqrt(a) : a / lower[j][j];
            }
        }
        previous = n;
    }

  public:
    explicit Network(double rate, double loss = .02, double spread = 1., double mass = 9.)
        : step(1. / rate) {
        constexpr double width = 1.39, height = .91;
        constexpr double asymptoticSpacing = 19.5;
        const double coefficient = spread * tau * width * height * asymptoticSpacing / 8.;
        // Upper bounds exceed the highest included pair even at 0.9x spacing.
        for (int m = 1; m <= 18; ++m)
            for (int n = 1; n <= 12; ++n) {
                const double hz = coefficient * (m * m / (width * width) + n * n / (height * height));
                if (hz > 2000.)
                    continue;
                if (modes == capacity)
                    throw std::length_error("Modal capacity exceeded");
                const double omega = tau * hz, a = loss * .5 * omega;
                const double d = std::sqrt(omega * omega - a * a);
                const double r = std::exp(-step * a);
                const double c = r * std::cos(d * step), s = r * std::sin(d * step) / d;
                mode[modes] = {c + a * s, omega * s, c - a * s, hz};
                for (int k = 0; k < keys; ++k) {
                    // Two source lines on the rectangle, no score-dependent geometry.
                    const bool bass = k < 20;
                    const double t = bass ? k / 19. : (k - 20) / 67.;
                    const double x = bass ? .17 + .22 * t : .23 + .65 * t;
                    const double y = bass ? .32 + .11 * t : .59 - .24 * t;
                    basis[k][modes] =
                        2. / std::sqrt(mass) * std::sin(tau * .5 * m * x) * std::sin(tau * .5 * n * y);
                }
                ++modes;
            }
        for (int i = 0; i < keys; ++i)
            for (int j = 0; j <= i; ++j) {
                double a = 0.;
                for (int h = 0; h < modes; ++h)
                    a += basis[i][h] * basis[j][h];
                gram[j][i] = gram[i][j] = a;
            }
    }
    int count() const { return modes; }
    double hz(int i) const { return mode[i].hz; }
    double shape(int key, int i) const { return basis[key][i]; }
    double energy() const {
        double e = 0.;
        for (int i = 0; i < modes; ++i)
            e += position[i] * position[i] + velocity[i] * velocity[i];
        return .5 * e;
    }
    void reset() {
        position.fill(0.);
        velocity.fill(0.);
        previous = 0;
    }
    void advance() {
        for (int i = 0; i < modes; ++i) {
            const double x = position[i], v = velocity[i];
            const auto &m = mode[i];
            position[i] = m.a * x + m.b * v;
            velocity[i] = m.c * v - m.b * x;
        }
    }
    // Each key occurs at most once. Omit ports with zero stiffness.
    void exchange(Port *port, int n) {
        if (!n)
            return;
        factor(port, n);
        Row answer;
        for (int i = 0; i < n; ++i) {
            const int k = membership[i];
            double local = 0.;
            for (int j = 0; j < modes; ++j)
                local += basis[k][j] * velocity[j];
            double drive = 0.;
            for (int j = 0; j < n; ++j)
                drive += gram[k][membership[j]] * port[j].force;
            double a = step * scale[i] * (local + .5 * step * drive);
            for (int j = 0; j < i; ++j)
                a -= lower[i][j] * answer[j];
            answer[i] = a / lower[i][i];
        }
        for (int i = n - 1; i >= 0; --i) {
            double a = answer[i];
            for (int j = i + 1; j < n; ++j)
                a -= lower[j][i] * answer[j];
            answer[i] = a / lower[i][i];
            const double dx = answer[i] / scale[i];
            port[i].displacement = dx;
            const double impulse = step * (port[i].force - .5 * stiffness[i] * dx);
            const auto &b = basis[membership[i]];
            for (int j = 0; j < modes; ++j)
                velocity[j] += b[j] * impulse;
        }
    }
};
} // namespace
} // namespace piano::study53
