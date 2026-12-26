#include "platform/cpu.h"
#if defined(_MSC_VER)
#include <intrin.h>
#endif

namespace piano::platform {
bool avx2() noexcept {
#if defined(_MSC_VER)
    int cpu[4]{};
    __cpuid(cpu, 0);
    if (cpu[0] < 7)
        return false;
    __cpuidex(cpu, 1, 0);
    constexpr int state = (1 << 27) | (1 << 28); // OSXSAVE, AVX
    if ((cpu[2] & state) != state || (_xgetbv(0) & 6) != 6)
        return false;
    __cpuidex(cpu, 7, 0);
    return (cpu[1] & (1 << 5)) != 0;
#else
    return __builtin_cpu_supports("avx2");
#endif
}
} // namespace piano::platform
