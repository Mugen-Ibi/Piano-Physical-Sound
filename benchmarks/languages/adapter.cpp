// Compiled once by MSVC. Shared by *all* C ABI receiver candidates.
#include "passive.h"
#include "abi.h"
#include <cstddef>
#include <type_traits>

namespace piano::physics {
static_assert(BridgeField::frames == 64 && sizeof(float) == 4 && sizeof(int) == 4);
static_assert(std::is_standard_layout_v<PassiveModes> && std::is_trivially_copyable_v<PassiveModes>);
static_assert(sizeof(PassiveModes) == 80 && offsetof(PassiveModes, x) == 0 &&
              offsetof(PassiveModes, v) == 16 && offsetof(PassiveModes, c) == 32 &&
              offsetof(PassiveModes, s) == 48 && offsetof(PassiveModes, drive) == 64);
static_assert(sizeof(Bridge) == 24 && sizeof(Job) == 56 && offsetof(Job, location) == 48);

void receiveAVX(const ReceiverInput *in, int count, const BridgeField &field, int n,
                float *sym, float *bass) {
    Job jobs[2];
    for (int i = 0; i < count; ++i) {
        auto &j = in[i];
        jobs[i] = {reinterpret_cast<unsigned char *>(j.lo), reinterpret_cast<unsigned char *>(j.hi),
                   j.support->height, j.support->clearance, j.support->pressure, j.local,
                   j.location, j.loss};
    }
    Bridge b{field.common.data(), field.contrast.data(), field.contact.data()};
    receive(jobs, count, &b, n, sym, bass);
}
} // namespace piano::physics
