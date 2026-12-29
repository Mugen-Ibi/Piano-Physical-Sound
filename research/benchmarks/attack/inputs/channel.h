#pragma once
#include "base.h"
#include "api.h"
#include <array>
#include <type_traits>

// R41f transfers raw little-endian words between x86-64 processes.
// The exponent is identical at every call, checked against the Contact.
struct Trace {
    Result result;
    std::array<Bits, 7> argument;
    std::array<Bits, 7> returned;
    bool operator==(const Trace &) const = default;
};
struct Check {
    Bits status, calls;
    Result obtained;
};
static_assert(std::endian::native == std::endian::little);
static_assert(sizeof(Contact) == 28 && sizeof(Trace) == 72 && sizeof(Check) == 24);
static_assert(std::is_trivially_copyable_v<Contact> && std::is_trivially_copyable_v<Trace> &&
              std::is_trivially_copyable_v<Check>);

Trace observe(const Contact &input);
Check inject(const Contact &input, const Trace &foreign);
