#pragma once

#include "session/performance.h"
#include <array>
#include <atomic>
#include <cstdint>
#include <type_traits>

namespace piano::host_detail {

// Single producer, single consumer. Only the producer writes head.
template <class T, unsigned N = 512, unsigned Limit = N> struct Ring {
    static_assert(N && !(N & (N - 1))); // Preserve the slot index when the unsigned counters wrap.
    static_assert(Limit && Limit <= N);
    static_assert(std::atomic<unsigned>::is_always_lock_free);
    static_assert(std::is_trivially_copyable_v<T>);

  private:
    std::atomic<unsigned> head{}, tail{};
    std::array<T, N> data{};

  public:
    bool send(const T& e, bool emergency = false) noexcept {
        auto h = head.load(std::memory_order_relaxed);
        if (h - tail.load(std::memory_order_acquire) >= Limit + unsigned(emergency && Limit < N)) return false;
        data[h % N] = e;
        head.store(h + 1, std::memory_order_release);
        return true;
    }
    // Panic marks each input stream at its publication boundary. Capture
    // only the producer's position. A consumer can already have advanced
    // beyond the mark by the time it observes the command.
    unsigned published() const noexcept { return head.load(std::memory_order_acquire); }
    unsigned upTo(unsigned mark) const noexcept {
        const auto n = mark - tail.load(std::memory_order_relaxed);
        return n <= N ? n : 0;
    }
    // Consumer only. A slot is published by send() and stays readable until
    // this consumer advances tail. Concurrent sends cannot extend a snapshot.
    unsigned pending() const noexcept {
        const auto t = tail.load(std::memory_order_relaxed);
        return published() - t;
    }
    bool read(T& e) noexcept {
        auto t = tail.load(std::memory_order_relaxed);
        if (t == head.load(std::memory_order_acquire)) return false;
        e = data[t % N];
        tail.store(t + 1, std::memory_order_release);
        return true;
    }
    void clear() { tail.store(head.load()); }
};

enum Action { Note, Pedal, Release, ResetPedals, SetParams, Begin, Pause, Resume, Halt, Panic };
struct PreparedStart;
struct PanicMark {
    unsigned local{}, midi{};
};
struct Transport {
    Action action{};
    PlaybackStart start{};
    std::uint64_t generation{}, take{}; // Only a fresh Begin starts a new take.
    PreparedStart* prepared{}; // Control thread owns this until the acknowledgement.
    PanicMark discard{};
};
// Preserve all 32 ordinary commands. A 33rd packet is for panic only.
using TransportQueue = Ring<Transport, 64, 32>;

// Control thread only. A pause can arrive before the audio thread consumes
// a seek, or even the first Begin for a replacement score.
struct PlaybackRequest {
    std::uint64_t generation{}, take{};
    const Score* score{};
    bool playing{}, paused{};
    double offset{};

    bool send(TransportQueue& queue, Transport& command) noexcept {
        command.generation = generation + 1;
        command.take = command.action == Begin ? command.generation : take;
        if (!queue.send(command, command.action == Panic)) return false;
        generation = command.generation;
        take = command.take;
        score = command.start.score;
        playing = command.action == Begin || command.action == Resume;
        paused = command.action == Pause;
        offset = command.start.offset;
        return true;
    }
    double position(const std::atomic<std::uint64_t>& seen, const std::atomic<double>& cursor) const noexcept {
        // The worker publishes the initial cursor before acknowledging Begin.
        if ((playing || paused) && seen.load(std::memory_order_acquire) != generation) return offset;
        return cursor.load();
    }
};

// Collapse only the commands already published at entry. Apply any panic
// before restoring the newest start, even if a later halt superseded it.
// Later publications belong to the next callback and must not be acknowledged.
template <class Queue>
bool readTransport(Queue& queue, Transport& latest, bool& panic) noexcept {
    const auto count = queue.pending();
    panic = false;
    PreparedStart* ready = nullptr;
    std::uint64_t take = 0;
    PanicMark discard{};
    for (unsigned i = 0; i < count; ++i) {
        if (!queue.read(latest)) return false;
        // An immediate pause or pause/resume must carry a queued entrance.
        // Do not retain any pointer outside this single drain.
        if ((latest.action == Pause || latest.action == Resume) && latest.take == take)
            latest.prepared = ready;
        ready = latest.prepared;
        take = latest.take;
        if (latest.action == Panic) {
            panic = true;
            discard = latest.discard;
        }
    }
    if (panic) latest.discard = discard;
    return count != 0;
}
} // namespace piano::host_detail
