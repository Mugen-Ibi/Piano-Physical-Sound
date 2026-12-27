// Added to the private ABI translation unit only in the R41i observation build.
// One serial test instance. No writes past this fixed buffer, no I/O from render.
#include "numerics/contact.h"
#include <cstring>
#include <type_traits>
namespace piano::physics {
namespace played {
struct Hit {
    Contact input;
    float force;
    unsigned key;
};
static_assert(sizeof(Hit) == 36 && std::is_trivially_copyable_v<Hit>);
static constexpr unsigned capacity = 1024u * 88u;
static Hit data[capacity];
static unsigned count = 0;
}
void playedCapture(const Contact &input, float force, unsigned key) {
    using namespace played;
    if (count < capacity)
        data[count] = {input, force, key};
    ++count;
}
} // namespace piano::physics

extern "C" __declspec(dllexport) unsigned playedRead(void *dest, unsigned capacityBytes) {
    using namespace piano::physics::played;
    const unsigned n = count;
    if (n > capacity || n > capacityBytes / sizeof(Hit) || !dest)
        return 0xffffffffu;
    std::memcpy(dest, data, n * sizeof(Hit));
    count = 0;
    return n;
}
