#pragma once
#include "physics/bridge.h"
#include "physics/termination.h"
#include <memory>

namespace piano::physics {
// Chosen once on construction. Physical parameters and event processing
// remain shared between the two CPU implementations.
struct Strings {
    std::array<Damper, 88> dampers{};
    BridgeField bridge{};
    bool observing{};
    virtual ~Strings() = default;
    virtual void reset() = 0;
    virtual void inspect(Mechanism &out) const noexcept = 0;
    virtual bool inspectUnison(int key, Unison &out) const noexcept = 0;
    virtual void forgetContacts() noexcept = 0;
    virtual bool inspectContact(int key, HammerTrace &out) const noexcept = 0;
    virtual void stopCourse(int key) = 0;
    virtual float strike(int key, float velocity, float soft, float brightness) = 0;
    // One value per sample, shared with the passive resonators. All four
    // output buffers (l, r and both bridges) must start at zero.
    // Each call processes at most BridgeField::frames samples.
    virtual void block(float *l, float *r, int n, const float *lift, float *bass, float *longBridge) = 0;
};
std::unique_ptr<Strings> makeSSE(int rate);
std::unique_ptr<Strings> makeAVX(int rate);
} // namespace piano::physics
