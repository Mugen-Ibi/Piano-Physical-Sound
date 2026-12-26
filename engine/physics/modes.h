#pragma once
#include "dsp/voice_lanes.h"

namespace piano::physics {
namespace {
// Adjacent partials per lane group. Coordinates are [omega*q, q'] (m/s).
struct Group {
    V x[3], v[3], hx, hv;
    V c[3], s[3], hc, hs;
    V commonLoss, pickup, hPickup, side, felt;
    V impulse, shape, hProjection;
    V contactBand, basePickup, baseSide, baseHPickup, bridgeRatio;
    V tint, startTint, residual;
    V pulseX, pulseV;
};

static V squaredAmplitude(V x, V v) {
    return add(mul(x, x), mul(v, v));
}
// The unknown common factor |phi| / omega cancels per partial.
// The fundamental never changes colour, so omit the secondary F1.
inline V energy(const Group &z, int strings) {
    V n = squaredAmplitude(z.x[0], z.v[0]);
    for (int j = 1; j < strings; ++j)
        n = add(n, squaredAmplitude(z.x[j], z.v[j]));
    V normal = mul(clearMask(splat(-0.f), z.shape), n);
    V tangential = mul(clearMask(splat(-0.f), z.hProjection), squaredAmplitude(z.hx, z.hv));
    return add(normal, tangential);
}
static void transmit(Group &z, V tint) {
    z.tint = tint;
    V gain = add(splat(1), mul(z.tint, z.contactBand));
    z.pickup = mul(z.basePickup, gain);
    z.hPickup = mul(z.baseHPickup, gain);
    z.side = mul(z.baseSide, gain);
}
} // namespace
} // namespace piano::physics
