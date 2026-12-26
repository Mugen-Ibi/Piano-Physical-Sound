#pragma once
#include "atelier/piano.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iterator>

namespace piano::parameters {
// ABI 1 uses one-based IDs. These are dimensionless performance and mix
// controls. They do not change the string design or the integration rate.
struct Control {
    float Params::*field;
    float min, max;
    constexpr float initial() const noexcept { return Params{}.*field; }
    bool valid(float value) const noexcept {
        return std::isfinite(value) && value >= min && value <= max;
    }
};
inline constexpr Control controls[] = {
    {&Params::gain, 0, 2}, {&Params::brightness, .5f, 1.5f}, {&Params::resonance, 0, 2},
    {&Params::room, 0, 2}, {&Params::dynamics, .6f, 1.4f}, {&Params::plate, 0, 1}
};
constexpr const Control *lookup(std::uint32_t id) noexcept {
    return id >= 1 && id <= std::size(controls) ? &controls[id - 1] : nullptr;
}
// Existing native callers expect saturation and a finite default on NaN.
// The external event API instead rejects out-of-range values before use.
inline Params bounded(Params p) noexcept {
    for (const auto &spec : controls) {
        float &v = p.*spec.field;
        v = std::isfinite(v) ? std::clamp(v, spec.min, spec.max) : spec.initial();
    }
    return p;
}
} // namespace piano::parameters
