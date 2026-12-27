#include "probe.h"
#include <cstring>
#include <algorithm>
#include "physics/strings.cpp"

namespace piano::physics {
namespace {
struct Reader final : Probe {
    Bank b;
    explicit Reader(int rate) : b(rate) {}
    float event(int key, Event op) override {
        auto &k = b.keys[key];
        switch (op) {
        case Event::reset: b.reset(); break;
        case Event::strike: return b.strike(key, 112.f, 0.f, 1.10f);
        case Event::shift: return b.strike(key, 75.f, 1.f, .61f);
        case Event::latch:
            b.dampers[key].latched = true;
            b.dampers[key].held = false;
            break;
        case Event::release: b.dampers[key].latched = false; break;
        case Event::stop: b.stopCourse(key); break;
        case Event::zeroBoundary:
            // Synthetic state, separately reported. Force all four zero sign
            // patterns at the first unloaded rotation and expire mid-block.
            b.strike(key, 75.f, 1.f, .61f);
            k.contact = 0;
            k.life = 5;
            for (int i = 0; i < k.count; ++i)
                for (int n = 0; n < lanes; ++n) {
                    auto &p = k.mechanical[i * lanes + n];
                    auto seed = [&](auto &axis, V &x, V &v, int pattern) {
                        axis.x = (pattern & 1) ? -0. : 0.;
                        axis.v = (pattern & 2) ? -0. : 0.;
                        simd::set(x, n, float(axis.x));
                        simd::set(v, n, float(axis.v));
                    };
                    auto &g = k.g[i];
                    for (int j = 0; j < k.strings; ++j)
                        seed(p.normal[j], g.x[j], g.v[j], n + j);
                    seed(p.side, g.hx, g.hv, n + 3);
                }
            break;
        }
        return 0.f;
    }

    void block(int key, int n, const float *pedal, Sample *dst) override {
        float l[64]{}, r[64]{}, bass[64]{}, high[64]{};
        b.block(l, r, n, pedal, bass, high);
        const auto &z = b.bridge;
        for (int i = 0; i < n; ++i)
            dst[i] = {{l[i], r[i], bass[i], high[i], z.common[i], z.contrast[i],
                       z.contact[i], z.upper[i], z.local[key][i]}};
    }

    void read(int key, State &s) const override {
        const auto &k = b.keys[key];
        const auto &d = b.dampers[key];
        const auto &a = k.axial;
        const auto &f = k.reaction38;
        int control[] = {k.count * lanes, k.strings, k.contact, k.life, k.precise, k.tracking,
                         d.held, d.latched, d.alwaysOpen, f.iterations, f.limited, a.groups};
        double hammer[] = {k.strikeX, k.strikeV, k.gap38, k.material.memory, f.force, f.residual,
                           k.auxiliary.x, k.auxiliary.v, k.compliance38};
        float scalar[40] = {k.pedalLoss, k.slideLoss, k.extraLoss, k.motion, k.liftFromKey, k.quiet,
                            k.ax, k.av, k.bx, k.bv, k.xh, k.vh, k.compression, k.retreat, k.across,
                            k.bridgeDrive, k.pendingAxial, k.targetTransmission, k.projectionNorm,
                            k.contactWeight[0], k.contactWeight[1], k.contactWeight[2],
                            a.z1, a.z2};
        std::memcpy(s.control, control, sizeof(control));
        std::memcpy(s.hammer, hammer, sizeof(hammer));
        std::memcpy(s.scalar, scalar, sizeof(scalar));
        std::memcpy(s.scalar + 24, &a.q, 16);
        std::memcpy(s.scalar + 28, &a.speed, 16);
        std::memcpy(s.delay, b.delay, sizeof(b.delay));
        s.packed = false;
#ifdef VECTOR_TAIL
        s.packed = k.precise && k.freeActive;
#endif
        s.pairs = 0;
        for (int i = 0; i < k.count; ++i) {
            const auto &g = k.g[i];
            auto append = [&](int j, const V &x, const V &v) {
                const int base = s.pairs * 2;
                std::memcpy(s.mirror + base, &x, sizeof(V));
                std::memcpy(s.mirror + base + lanes, &v, sizeof(V));
                if (k.precise) {
#ifdef VECTOR_TAIL
                    if (s.packed) {
                        const auto &m = j == 3 ? k.packed[i].side : k.packed[i].normal[j];
                        std::memcpy(s.xy + base, m.x, sizeof(m.x));
                        std::memcpy(s.xy + base + lanes, m.v, sizeof(m.v));
                    } else
#endif
                    for (int n = 0; n < lanes; ++n) {
                        const auto &p = k.mechanical[i * lanes + n];
                        const auto &m = j == 3 ? p.side : p.normal[j];
                        s.xy[base + n] = m.x;
                        s.xy[base + lanes + n] = m.v;
                    }
                }
                s.pairs += lanes;
            };
            for (int j = 0; j < k.strings; ++j)
                append(j, g.x[j], g.v[j]);
            append(3, g.hx, g.hv);
            float *color = s.color + i * lanes * 8;
            for (auto p : {&g.tint, &g.pickup, &g.hPickup, &g.side, &g.startTint,
                           &g.residual, &g.pulseX, &g.pulseV}) {
                std::memcpy(color, p, sizeof(V));
                color += lanes;
            }
        }
    }
};
}
}
std::unique_ptr<Probe> ENGINE(int rate) {
    return std::make_unique<piano::physics::Reader>(rate);
}
