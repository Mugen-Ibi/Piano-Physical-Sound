#pragma once
#include "atelier/piano.h"
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <iterator>
#include <limits>

namespace piano::parameters {
// MIDI and the public controls have nonnegative binary32 ranges. Positive
// encodings are ordered as unsigned integers. Signed zeros are equivalent.
// Other negative values, infinities and NaNs sort above every valid maximum.
// Integer classification also works when the audio host sets DAZ or FTZ.
static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
constexpr std::uint32_t encoding(float x) noexcept {
    const auto bits = std::bit_cast<std::uint32_t>(x);
    return bits == 0x80000000u ? 0 : bits;
}

// ABI 1 uses one-based IDs. These are dimensionless performance and mix
// controls. They do not change the string design or the integration rate.
struct Control {
    float Params::*field;
    float min, max;
    constexpr float initial() const noexcept { return Params{}.*field; }
    bool valid(float value) const noexcept {
        const auto v = encoding(value);
        return v >= encoding(min) && v <= encoding(max);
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
        if (!spec.valid(v)) {
            if (!std::isfinite(v))
                v = spec.initial();
            else
                v = (std::signbit(v) || encoding(v) < encoding(spec.min)) ? spec.min : spec.max;
        }
    }
    return p;
}
} // namespace piano::parameters
