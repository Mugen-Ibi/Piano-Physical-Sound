#pragma once
#include <bit>
#include <cstdint>

using piano::physics::Contact;
using Bits = std::uint32_t;
struct Result {
    Bits force, plain;
    int iterations, stalls;
    bool operator==(const Result &) const = default;
};
Result base(const Contact &);
Result first(const Contact &);
Result mutant(const Contact &);
