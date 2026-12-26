#pragma once
#include "physics/bridge.h"
#include "physics/termination.h"
#include "platform/simd.h"

namespace piano::physics {
struct PassiveModes {
    __m128 x{}, v{}, c{}, s{}, drive{};
};
// Approximate passive modes by the limit of small excursions.
// Use the seated (small-motion) branch of the same termination law.
// The coherent drive follows the cubic clearance approximation used
// by the primary modes. The broadband impulse still follows lift.
struct ReceiverSupport {
    float height[BridgeField::frames], clearance[BridgeField::frames], pressure[BridgeField::frames];
    void set(int i, float h) {
        height[i] = h;
        clearance[i] = h * h * h;
        const float d = 1 - h;
        pressure[i] = d * d * seatedPressure(d);
    }
};
struct ReceiverInput {
    PassiveModes *lo, *hi;
    const ReceiverSupport *support;
    const float *local;
    float location, loss;
};
// One or two independent courses, 8..BridgeField::frames samples.
void receiveAVX(const ReceiverInput *jobs, int count, const BridgeField &bridge, int n,
                float *sym, float *symBass);
} // namespace piano::physics
