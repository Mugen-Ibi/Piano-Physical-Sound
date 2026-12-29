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
        ContactReadout contacts;
        UnisonReadout unisons;
        unsigned selection{};
        unsigned subscription{};
    };
    static constexpr unsigned fresh = 4;
    static_assert(std::atomic<unsigned>::is_always_lock_free);
    std::array<Packet, 3> slots{};
    std::atomic<unsigned> middle{2}, subscription{}, selection{};
    unsigned writer{}, reader{1};

  public:
    // UI thread. A new subscription cannot display a frame left over
    // from an earlier inspection, even if the audio thread was busy.
    void enable(bool on) noexcept {
        const auto value = subscription.load(std::memory_order_relaxed);
        if (bool(value & 1) != on)
            subscription.store(value + 1, std::memory_order_release);
    }
    // Keep the modal selection independent of the hammer history. The high
    // bits distinguish closing and reopening on the same key between blocks.
    void watchUnison(int midi) noexcept {
        const unsigned pitch = midi >= 21 && midi <= 108 ? unsigned(midi) : 0;
        const auto old = selection.load(std::memory_order_relaxed);
        if ((old & 127u) != pitch)
            selection.store(((old & ~127u) + 128u) | pitch, std::memory_order_relaxed);
    }
    bool read(Mechanism &out, KeyboardState &keyboard, ContactReadout &contacts, UnisonReadout &unisons) noexcept {
        contacts.clear();
        unisons = {};
        const auto current = subscription.load(std::memory_order_relaxed);
        if (current & 1) {
            if (middle.load(std::memory_order_acquire) & fresh)
                reader = middle.exchange(reader, std::memory_order_acq_rel) & ~fresh;
            if (slots[reader].subscription == current) {
                out = slots[reader].motion;
                keyboard = slots[reader].keyboard;
                const auto &traces = slots[reader].contacts;
                if (traces.focus.midi) {
                    contacts.focus = traces.focus;
                    contacts.focusRestored = traces.focusRestored;
                }
                if (traces.recent.midi) {
                    contacts.recent = traces.recent;
                    contacts.recentRestored = traces.recentRestored;
                }
                const auto selected = selection.load(std::memory_order_relaxed);
                if ((selected & 127u) && slots[reader].selection == selected) {
                    unisons = slots[reader].unisons;
                    unisons.watched = int(selected & 127u);
                }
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
    // Latch before each new launch as well as at the start of a block.
    // An off/on while rendering earlier notes
    // must never relabel the old instrument history as a new subscription.
    unsigned token() const noexcept {
        return subscription.load(std::memory_order_acquire);
    }
    template <class Sample> void publish(unsigned current, Sample sample) noexcept {
        if (!(current & 1))
            return;
        auto &packet = slots[writer];
        packet.contacts.clear();
        packet.selection = selection.load(std::memory_order_relaxed);
        const int midi = int(packet.selection & 127u);
        if (midi) packet.unisons = {};
        sample(packet.motion, packet.keyboard, packet.contacts, packet.unisons, midi);
        slots[writer].subscription = current;
        writer = middle.exchange(writer | fresh, std::memory_order_acq_rel) & ~fresh;
    }
};
} // namespace piano::host_detail
