// Added only to the private ABI translation unit. One serial instance.
#include "numerics/contact.h"
#include <cstring>
#include <type_traits>
namespace piano::physics::trace41 {
struct Row {
    Contact input;
    float force, xh, vh, tone, side, drive;
    unsigned rendered;
};
static_assert(sizeof(Row) == 14 * 4 && std::is_trivially_copyable_v<Row>);
static Row data[512][88];
static unsigned cursor, block, activeKey, missed, errors;
static float donor[512];

void begin(int n) {
    block = cursor;
    cursor += unsigned(n);
    errors += cursor > 512;
}

float record(int midi, int i, const Contact &c, float f, float xh, float vh) {
    if (errors)
        return f;
    const unsigned t = block + i;
    Row &r = data[t][midi - 21];
    errors += r.input.dt != 0 || r.rendered != 0;
    r.input = c;
    r.xh = xh;
    r.vh = vh;
    r.force = activeKey == unsigned(midi) ? donor[t] : f;
    return r.force;
}

void emit(int midi, int i, float tone, float side, float drive) {
    if (errors)
        return;
    Row &r = data[block + i][midi - 21];
    r.tone = tone;
    r.side = side;
    r.drive = drive;
    errors += r.rendered++ != 0;
}
} // namespace piano::physics::trace41

extern "C" ATELIER_API unsigned trace41Begin(unsigned key, const float *input, unsigned n) {
    using namespace piano::physics::trace41;
    if (cursor || n > 512 || (key && (key < 21 || key > 108 || !input)))
        return 1;
    if (key)
        std::memcpy(donor, input, n * sizeof(float));
    activeKey = key;
    return 0;
}

extern "C" ATELIER_API unsigned trace41Read(void *dst, unsigned n, unsigned *skipped) {
    using namespace piano::physics::trace41;
    if (cursor != n || errors || n > 512)
        return 1;
    missed = 0;
    for (unsigned i = 0; i < n; ++i) {
        if (activeKey && data[i][activeKey - 21].force != donor[i])
            ++missed;
        if (!dst)
            for (const auto &r : data[i])
                if (r.input.dt != 0)
                    return 1;
    }
    *skipped = missed;
    if (dst)
        std::memcpy(dst, data, n * sizeof(data[0]));
    std::memset(data, 0, n * sizeof(data[0]));
    cursor = activeKey = 0;
    return 0;
}
