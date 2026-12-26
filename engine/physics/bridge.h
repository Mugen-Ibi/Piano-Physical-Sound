#pragma once
#include <array>
#include <algorithm>

namespace piano::physics {
// Common motion and the difference between the two bridges. The local
// term makes it possible to exclude a course from its own receiver force.
struct BridgeField {
    static constexpr int frames = 64;
    using Buffer = std::array<float, frames>;
    Buffer common{}, contrast{}, contact{};
    Buffer upper{}; // Unresolved bridge reaction of short strings.
    std::array<Buffer, 88> local{};
    void reset(int n) {
        std::fill_n(common.begin(), n, 0.f);
        std::fill_n(contrast.begin(), n, 0.f);
        std::fill_n(contact.begin(), n, 0.f);
        std::fill_n(upper.begin(), n, 0.f);
        for (auto &row : local)
            std::fill_n(row.begin(), n, 0.f);
    }
};
} // namespace piano::physics
