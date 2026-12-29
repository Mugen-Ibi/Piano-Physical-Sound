#include "channel.h"
#include <cstdlib>

namespace {
struct Channel {
    float exponent;
    Trace taken{};
    const Trace *foreign{};
    unsigned calls{}, status{};
    float power(float x, float y) {
        const unsigned i = calls++;
        if (i >= taken.argument.size() || std::bit_cast<Bits>(y) != std::bit_cast<Bits>(exponent))
            std::abort();
        const auto arg = std::bit_cast<Bits>(x);
        taken.argument[i] = arg;
        if (foreign) {
            if (i >= unsigned(foreign->result.iterations))
                status |= 1u;
            else if (arg != foreign->argument[i])
                status |= 2u;
            if (!status)
                return std::bit_cast<float>(foreign->returned[i]);
        }
        // If the intervention is invalid, finish locally and report it.
        float value = std::pow(x, y);
        taken.returned[i] = std::bit_cast<Bits>(value);
        return value;
    }
};
} // namespace

// Produced from the base header by injecting a Channel into the traced path.
// The production and first-step paths remain unmodified in separate units.
#include "observed.h"

namespace {
Result evaluate(const Contact &input, Channel &channel) {
    piano::physics::ContactTrace stats;
    float force = piano::physics::observed(input, stats, channel);
    auto word = std::bit_cast<Bits>(force);
    if (int(channel.calls) != stats.iterations)
        std::abort();
    return {word, word, stats.iterations, stats.stalls};
}
} // namespace

Trace observe(const Contact &input) {
    Channel channel{input.power};
    channel.taken.result = evaluate(input, channel);
    return channel.taken;
}

Check inject(const Contact &input, const Trace &foreign) {
    Channel channel{input.power, {}, &foreign};
    auto received = evaluate(input, channel);
    if (int(channel.calls) != foreign.result.iterations)
        channel.status |= 4u;
    if (received != foreign.result)
        channel.status |= 8u;
    return {channel.status, channel.calls, received};
}
