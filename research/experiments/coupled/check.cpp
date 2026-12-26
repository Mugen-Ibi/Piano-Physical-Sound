// Independent affine and energy checks on synthetic nonzero states.
#include "course.h"
#include "felt.h"
#include <iostream>

namespace {
using namespace coupled;
void near(double x, double y) {
    if (!(std::abs(x - y) < 5.e-13 * std::max({1., std::abs(x), std::abs(y)})))
        throw std::logic_error("response or balance error");
}
void damp(Partial &group, double d, bool velocityOnly) {
    double x = 0, v = 0;
    for (int j = 0; j < group.strings; ++j) {
        x += group.modes[j].x;
        v += group.modes[j].v;
    }
    for (int j = 0; j < group.count; ++j) {
        auto &u = group.modes[j];
        const double link = j < group.strings ? group.loss : 0;
        if (!velocityOnly)
            u.x = d * (u.x - link * x);
        u.v = d * (u.v - link * v);
    }
}

template<Wire model>
void verify(int count, double w, double force, double d) {
    Partial a;
    a.strings = count;
    a.count = count + 2;
    a.loss = .017;
    double initial = 0, pos = 0;
    for (int j = 0; j < a.count; ++j) {
        const double angle = .19 * (j + 1);
        const double r = .973 - .001 * j;
        const double impulse = (j % 2 ? -1 : 1) * .0025;
        // Small unison mass differences and one key with zero weight.
        auto &m = a.modes[j] = Mode(r * std::cos(angle), r * std::sin(angle),
                                    impulse * (.017 + j * .00001) / angle, impulse, j == 0 ? w : 1.);
        m.x = 1. + j / 4.;
        m.v = -1.75 + j / 8.;
        pos += m.x * m.p;
        initial += .5 * m.twiceEnergy();
    }
    auto ref = a;
    constexpr bool before = model == Wire::velocity;
    if (before) {
        for (int j = 0; j < a.count; ++j)
            ref.modes[j].v *= ref.modes[j].radius;
        damp(ref, d, true);
    }
    for (int j = 0; j < a.count; ++j) {
        auto &m = ref.modes[j];
        const double scale = before ? 1 / m.radius : 1.;
        const double offset = m.p * force / m.mass;
        const double x = m.x - offset;
        m.x = (m.c * x + m.s * m.v) * scale;
        m.v = (m.c * m.v - m.s * x) * scale;
        if (before) {
            m.x += offset;
            m.v *= m.radius;
        }
    }
    damp(ref, d, before);
    Estimate e;
    Stored z;
    a.prepare<model>(d, e);
    a.advance<model>(d, force, z);
    near(e.position + force * e.compliance, z.position);
    if (!(e.compliance > 0 && z.energy - initial <= force * (z.position - pos) + 1.e-12))
        throw std::logic_error("nonpassive string");
    for (int j = 0; j < a.count; ++j) {
        auto &m = ref.modes[j];
        if (!before)
            m.x += m.p * force / m.mass;
        near(a.modes[j].x, m.x);
        near(a.modes[j].v, m.v);
    }
}
void checkSpring() {
    const Design p{1./44100, 1., .005, 800., 2.5, .1};
    for (auto model : {Model::midpoint, Model::secant, Model::half, Model::corrected}) {
        for (double x0 : {-.12, 0., .05, .12}) {
            for (double x : {-.04, .001, .05, .12, .21}) {
                Felt m(p, model);
                const double u0 = m.law.energy(x0, 0);
                const auto f = m.solve(x0, x, .0001);
                const double y = x - .0001 * f.force;
                const double work = (y - x0) * f.force;
                const double delta = m.store(y) - u0;
                if (!(std::abs(f.residual) < 2.e-5 && f.force >= 0 && !f.limited &&
                      (model == Model::midpoint || delta <= work + 1.e-10)))
                    throw std::logic_error("invalid load");
            }
        }
    }
}
}

int main() {
    for (int count : {1, 2, 3})
        for (double w : {0., .5, 1., 1.5})
            for (double f : {0., 1., 240.})
                for (double d : {.93, 1.}) {
                    verify<Wire::translated>(count, w, f, d);
                    verify<Wire::velocity>(count, w, f, d);
                }
    checkSpring();
    std::cout << "144 affine transitions, 80 loads\n";
}
