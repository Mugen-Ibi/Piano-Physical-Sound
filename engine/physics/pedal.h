#pragma once
#include "physics/termination.h"
#include <array>
#include <cmath>

namespace piano::physics {
struct Pedals {
    float pedal{}, soft{}, sost{}, railDepth{}, railSpeed{};
    float clearance() const noexcept { return ease((railDepth - .12f) / .68f); }

    void sostenuto(float value, std::array<Damper, 88> &dampers) {
        if ((value >= .5f) != (sost >= .5f))
            for (auto &key : dampers)
                key.latched = value >= .5f && key.held;
        sost = value;
    }

    bool advance(int n, float dt, float *lift, float *mechanical) {
        bool railActive = false;
        for (int i = 0; i < n; ++i) {
            // Critically damped trapwork. A switch and a continuous sensor
            // follow the same trajectory for an identical target history.
            float w = pedal > railDepth ? 310.f : 245.f;
            railSpeed += dt * w * (w * (pedal - railDepth) - 2 * railSpeed);
            railDepth = unit(railDepth + dt * railSpeed);
            if (std::abs(pedal - railDepth) < .00004f && std::abs(railSpeed) < .02f) {
                railDepth = pedal;
                railSpeed = 0;
            }
            lift[i] = clearance();
            railActive |= lift[i] != 0;
            // Noise follows actual motion, not the number of CC packets.
            float speed = std::abs(railSpeed);
            mechanical[i] = speed * dt * (railSpeed < 0 ? .0060f : .0045f) * (.24f + .76f * unit(speed / 75));
        }
        return railActive;
    }
};
} // namespace piano::physics
