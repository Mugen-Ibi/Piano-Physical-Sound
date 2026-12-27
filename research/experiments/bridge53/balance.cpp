// R53b. Exercise the actual double precision kernel without the piano or audio path.
#include "network.h"
#include <algorithm>
#include <cstdio>
#include <memory>
#include <stdexcept>

using namespace piano::study53;

static void check(bool ok, const char *text) {
    if (!ok)
        throw std::runtime_error(text);
}
static double sq(double x) {
    return x * x;
}

// Variable port count, varied stiffness even when membership is unchanged.
static void work(int rate) {
    Network a(rate), b(rate);
    std::array<Port, keys> p{}, rev{};
    double worst = 0., order = 0., sym = 0.;
    for (int iter = 0; iter < 4 * keys; ++iter) {
        const int n = 1 + (iter / 4) % keys;
        for (int i = 0; i < n; ++i) {
            int k = (17 * i + 5 * (iter / 2)) % keys;
            p[i] = rev[n - 1 - i] = {k, 13 * std::sin(.371 * i + iter), 10. + .11 * (k + 1) * (iter + 5)};
        }
        a.advance();
        b.advance();
        double before = a.energy();
        a.exchange(p.data(), n);
        b.exchange(rev.data(), n);
        double moved = 0., size = 0.;
        for (int i = 0; i < n; ++i) {
            auto &r = p[i];
            const double delta = r.displacement;
            const double w = delta * (r.force - .5 * r.stiffness * delta);
            moved += w;
            size += std::abs(w);
            order = std::max(order, std::abs(delta - rev[n - 1 - i].displacement));
        }
        // Iteration zero drives a silent board with sin(0). Demand exact silence.
        if (size + before == 0.) {
            check(a.energy() == 0. && b.energy() == 0. && moved == 0., "Spontaneous motion");
            continue;
        }
        const double error = std::abs(a.energy() - before - moved) / (size + before);
        check(std::isfinite(error) && error < 1e-11, "Unbalanced work");
        worst = std::max(worst, error);
    }
    for (int k = 1; k < keys; ++k) {
        a.reset();
        b.reset();
        Port in[2] = {{0, 1., 5000.}, {k, 0., 9000.}};
        Port out[2] = {{0, 0., 5000.}, {k, 1., 9000.}};
        for (int j = 0; j < 64; ++j) {
            a.advance();
            b.advance();
            a.exchange(in, 2);
            b.exchange(out, 2);
            sym = std::max(sym, std::abs(in[1].displacement - out[0].displacement));
            in[0].force = out[1].force = 0.;
        }
    }
    check(order < 1e-16 && sym < 1e-18, "Order or reciprocity");
    std::printf("rate %d modes %d work %.10g order %.10g reciprocal %.10g\n", rate, a.count(), worst, order,
                sym);
}

struct Wire {
    int k;
    double f, m, x, v;
    double energy() const { return .5 * m * (x * x + v * v); }
    double g() const { return 4. * f; }
    void turn(double dt) {
        const double a = f * tau * dt, c = std::cos(a), s = std::sin(a);
        double y = c * x + s * v;
        v = c * v - s * x;
        x = y;
    }
};

static double ring(int rate, double loss) {
    Network a(rate, loss);
    Wire wire[] = {{48, 440., .003, 0., 1.}, {47, 440.35, .0032, 0., 0.}};
    double e0 = wire[0].energy(), previous = e0, transfer = 0., increase = 0., drift = 0.;
    for (int frame = 0; frame < rate; ++frame) {
        Port port[2]{};
        a.advance();
        for (int j = 0; j < 2; ++j) {
            Wire &z = wire[j];
            z.turn(.5 / rate);
            port[j] = {z.k, z.m * z.g() * z.x, z.m * sq(z.g())};
        }
        a.exchange(port, 2);
        for (int j = 0; j < 2; ++j) {
            Wire &z = wire[j];
            z.x -= z.g() * port[j].displacement;
            z.turn(.5 / rate);
        }
        double e = wire[0].energy() + wire[1].energy() + a.energy();
        check(std::isfinite(e), "Energy");
        increase = std::max(increase, (e - previous) / e0);
        drift = std::max(drift, std::abs(e - e0) / e0);
        transfer = std::max(transfer, wire[1].energy() / e0);
        previous = e;
    }
    std::printf(
        "rate %d loss %.2g peak_transfer %.10g growth %.10g max_change %.10g remaining %.10g x %.10g\n",
        rate, loss, transfer, increase, drift, previous / e0, wire[0].x);
    check(transfer > 1.e-6 && increase < 1.e-11 && (loss > 0 ? previous < e0 : drift < 1.e-8),
          "Free motion");
    a.reset();
    check(a.energy() == 0., "Failed reset");
    return wire[0].x;
}

int main() try {
    for (int rate : {44100, 48000, 88200, 96000})
        work(rate);
    for (double eta : {0., .02}) {
        double a = ring(48000, eta), b = ring(96000, eta), c = ring(192000, eta);
        std::printf("convergence %.12g\n", std::abs((a - b) / (b - c)));
        check(std::abs(a - b) > std::abs(b - c), "Refinement");
    }
} catch (const std::exception &e) {
    std::fprintf(stderr, "R53b failed at %s\n", e.what());
    return 1;
}
