// R58a. Compiled only in a separate observer, against the actual modified TU.
#include "physics/strings.cpp"
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using namespace piano;
using namespace piano::physics;

static void check(bool ok) {
    if (!ok)
        throw std::runtime_error("Bichord invariant failed");
}

static double tolerance = 0., maxRatio = 0.;
static void touch(const Key &k) {
    double sum = double(k.dt) * k.dt / k.felt.mass;
    check(k.strings == 2 && k.bShape == 0);
    for (int i = 0; i < k.count; ++i) {
        const auto &z = k.g[i];
        for (int l = 0; l < lanes; ++l) {
            const auto x = [l](V v) { return double(simd::get(v, l)); };
            for (int j = 0; j < 2; ++j) {
                const double w = k.contactWeight[j];
                sum += w * w * x(z.impulse) *
                       (x(z.s[j])*x(z.shape) + .5*x(z.ts[j])*x(z.hProjection));
            }
        }
    }
    const double relative = std::abs(k.compliance / sum - 1.);
    check(sum > 0. && relative < 4e-6);
    tolerance = std::max(tolerance, relative);
}

// Squared state norm, not radiated level. Orthogonal rotation, independent
// envelopes and the common-mode projection cannot increase this quantity.
static double norm(const Key &k) {
    double result = 0;
    for (int i = 0; i < k.count; ++i) {
        const auto &z = k.g[i];
        for (V v : {z.x[0],z.x[1],z.hx,z.ux,z.v[0],z.v[1],z.hv,z.uv})
            for (int l = 0; l < lanes; ++l) {
                double a = simd::get(v,l);
                result += a*a;
            }
    }
    return result;
}

int main(int argc, char **argv) {
    check(argc == 2);
    std::ofstream data(argv[1], std::ios::binary);
    int rate, count = 0;
    while (std::cin >> rate) {
        for (int key = 29; key <= 40; ++key) {
            Damper d{};
            Key k{};
            k.damperState = &d;
            k.init(key, float(rate));
            for (float soft : {0.f, .5f, 1.f}) {
                k.strike(91, soft, .5f);
                touch(k);
                for (int n = 0; n < rate/32; ++n) {
                    float load = 0, hi = 0;
                    float a = k.contact ? k.step<2,true>(0,load,hi) : k.step<2,false>(0,load,hi);
                    check(std::isfinite(a) && load >= 0 && load < 951.f);
                    data.write(reinterpret_cast<const char *>(&load), sizeof(load));
                }
                double prior = norm(k);
                check(prior > 0.);
                for (int i=0; i<240; ++i) {
                    float load=0, hi=0;
                    k.pedalLoss = i<120 ? 0.f : .001f;
                    k.slideLoss = k.pedalLoss * .8f;
                    k.step<2,false>(k.pedalLoss,load,hi);
                    const double now = norm(k);
                    check(now > 0. && now <= prior * 1.0000005);
                    maxRatio=std::max(maxRatio,now/prior);
                    prior=now;
                }
                ++count;
            }
            // Exercise the actual retirement path separately from full reset.
            k.life=1;
            float l=0, r=0, lift=0, bass=0, longer=0;
            BridgeField field{};
            k.run<2>(&l,&r,1,&lift,&bass,&longer,field);
            check(k.life == 0 && norm(k) == 0.);
            k.strike(64,.4f,.5f);
            k.step<2,true>(0,l,r);
            check(norm(k)>0.);
            k.reset();
            check(norm(k)==0.);
        }
    }
    data.close();
    check(data.good() && count==144);
    std::cout << lanes << " lanes, " << count << " strikes, max relative compliance error "
              << tolerance << ", max free ratio " << std::setprecision(12) << maxRatio << '\n';
}
