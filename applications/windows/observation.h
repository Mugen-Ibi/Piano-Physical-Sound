#pragma once
#include "windows/host.h"
#include <atomic>

namespace piano::host_detail {
// One audio writer, one UI reader. Each owns one slot. The third slot
// holds the newest complete observation or an unused buffer. Neither
// thread touches a buffer after returning it to the exchange.
class Observation {
    struct Packet {
        Mechanism motion;
        KeyboardState keyboard;
        unsigned subscription{};
    };
    static constexpr unsigned fresh = 4;
    static_assert(std::atomic<unsigned>::is_always_lock_free);
    std::array<Packet, 3> slots{};
    std::atomic<unsigned> middle{2}, subscription{};
    unsigned writer{}, reader{1};

  public:
    // UI thread. A new subscription cannot display a frame left over
    // from an earlier inspection, even if the audio thread was busy.
    void enable(bool on) noexcept {
        const auto value = subscription.load(std::memory_order_relaxed);
        if (bool(value & 1) != on)
            subscription.store(value + 1, std::memory_order_release);
    }
    bool read(Mechanism &out, KeyboardState &keyboard) noexcept {
        const auto current = subscription.load(std::memory_order_relaxed);
        if (current & 1) {
            if (middle.load(std::memory_order_acquire) & fresh)
                reader = middle.exchange(reader, std::memory_order_acq_rel) & ~fresh;
            if (slots[reader].subscription == current) {
                out = slots[reader].motion;
                keyboard = slots[reader].keyboard;
                return true;
            }
        }
        out = {};
        return false;
    }
    // Invalidate a stopped device without changing the user's preference.
    void disconnect() noexcept {
        subscription.fetch_add(2, std::memory_order_release);
    }

    // Audio thread. A stalled reader costs no retries, queue backlog,
    // pointer reclamation or allocation. The latest frame wins.
    template <class Sample> void publish(Sample sample) noexcept {
        const auto current = subscription.load(std::memory_order_acquire);
        if (!(current & 1))
            return;
        sample(slots[writer].motion, slots[writer].keyboard);
        slots[writer].subscription = current;
        writer = middle.exchange(writer | fresh, std::memory_order_acq_rel) & ~fresh;
    }
};
} // namespace piano::host_detail
