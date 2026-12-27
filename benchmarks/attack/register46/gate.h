#pragma once
#include <intrin.h>
#include <cstdint>
#include <cstdio>

// Call from a baseline host before constructing any bank.
static bool canCompare() {
    int id[4]{};
    __cpuid(id, 0);
    if (id[0] < 7)
        return false;
    __cpuidex(id, 1, 0);
    const auto flags = static_cast<unsigned>(id[2]);
    constexpr unsigned os = (1u << 27) | (1u << 28) | (1u << 12);
    if ((flags & os) != os)
        return false;
    const std::uint64_t state = _xgetbv(0);
    __cpuidex(id, 7, 0);
    const auto wide = static_cast<unsigned>(id[1]);
    constexpr unsigned features = (1u << 5) | (1u << 16) | (1u << 17) |
                                  (1u << 28) | (1u << 30) | (1u << 31);
    std::printf("CPUID1.ECX=%08x CPUID7.EBX=%08x XCR0=%llx\n", flags, wide,
                static_cast<unsigned long long>(state));
    return (wide & features) == features && (state & 0xe6u) == 0xe6u;
}
