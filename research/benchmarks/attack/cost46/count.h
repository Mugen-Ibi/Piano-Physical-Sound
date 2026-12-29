#pragma once
#include <cstdint>

namespace piano::physics {
struct Totals {
    std::uint64_t samples{}, modes{}, impacts{}, predicted{}, positive{}, iterations{}, tracked{},
        weighted{}, general{}, open{}, blow{}, oneGroup{}, capture{}, recheck{}, ongoing{},
        blowPredicted{}, blowCapture{};
};
// First or subsequent strike, post1 or post2, number of wires.
extern Totals bins[2][2][3];
extern int epoch, window;
} // namespace piano::physics
