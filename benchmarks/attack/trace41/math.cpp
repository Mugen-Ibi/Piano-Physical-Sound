#include "original.h"
#include <array>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <immintrin.h>
#include <cstring>

namespace inspect {
using U = std::uint32_t;
struct Call { U x, y, z; };
static Call steps[7];
static int count, change, direction;
static float capture(float x, float y) {
    U z = std::bit_cast<U>(std::pow(x, y));
    if (change == count)
        z += direction;
    steps[count++] = {std::bit_cast<U>(x), std::bit_cast<U>(y), z};
    return std::bit_cast<float>(z);
}
}
#include "shadow.h"

int main() {
    using namespace inspect;
    static_assert(sizeof(Contact) == 28 && sizeof(piano::physics::Contact) == 28);
    auto *in = std::fopen("cases.bin", "rb");
    if (!in)
        return 1;
    _mm_setcsr(0x9fc0);
    for (int i = 0; i < 4; ++i) {
        Contact c;
        if (std::fread(&c, sizeof(c), 1, in) != 1)
            return 2;
        const U plain = std::bit_cast<U>(piano::physics::solveContact(std::bit_cast<piano::physics::Contact>(c)));
        change = -1;
        count = 0;
        const U traced = std::bit_cast<U>(solveContact(c));
        if (traced != plain || !count || count > 7)
            return 3;
        const int n = count;
        std::printf("%u %d", plain, n);
        for (int k = 0; k < n; ++k)
            std::printf(" %u %u %u", steps[k].x, steps[k].y, steps[k].z);
        for (change = 0; change < n; ++change) {
            for (direction = -1; direction <= 1; direction += 2) {
                count = 0;
                std::printf(" %u", std::bit_cast<U>(solveContact(c)));
            }
        }
        std::puts("");
    }
    return std::fgetc(in) != EOF || std::ferror(in) || std::fclose(in) || std::fflush(stdout);
}
