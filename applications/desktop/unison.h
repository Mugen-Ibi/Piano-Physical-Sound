#pragma once
#include "atelier/mechanism.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>

namespace piano::desktop {

// Polar form of one normal mode. Only phase differences between wires
// are observable at the refresh rate. The summed radius is not a level
// at the listener, nor does it include the lateral and passive systems.
struct Interference {
    int wires{}, reference{-1};
    float magnitude[3]{}, angle[3]{};
    float total{}, combined{}, largest{};
    static constexpr float threshold = 1.e-6f;
    bool active() const { return largest >= threshold; }

    Interference(const Unison* u, int mode, bool phases = true) {
        if (!u || mode < 0 || mode >= u->modes) return;
        wires = u->wires;
        float x = 0, v = 0;
        for (int i = 0; i < wires; ++i) {
            float a = u->x[mode][i], b = u->v[mode][i];
            x += a;
            v += b;
            magnitude[i] = std::hypot(a, b);
            total += magnitude[i];
            largest = std::max(largest, magnitude[i]);
            // Full shift unloads wire one. Use the last moving wire.
            if (magnitude[i] >= threshold) reference = i;
        }
        if (reference < 0) {
            total = 0;
            return;
        }
        combined = std::min(total, std::hypot(x, v));
        if (!phases) return;
        const double a = u->x[mode][reference], b = u->v[mode][reference];
        for (int i = 0; i < wires; ++i) {
            double s = u->x[mode][i], c = u->v[mode][i];
            angle[i] = float(std::atan2(s*b - c*a, c*b + s*a));
        }
    }
};

// UI snapshots only. The horizontal coordinate always uses audio time.
// A paint during pause leaves the curve untouched, a seek starts a new strip.
class UnisonTrail {
    static constexpr int capacity = 224;
    struct Sample {
        std::uint64_t frame{};
        float total[4]{}, combined[4]{};
    };
    std::vector<Sample> data;
    std::uint64_t lastReading{};
    int first{}, count{}, midi{}, rate{};
    std::uint32_t generation{};

  public:
    static constexpr int seconds = 3;
    void clear() {
        first = count = midi = 0;
        data.clear();
    }
    int size() const { return count; }
    const Sample& at(int i) const { return data[(first + i) % capacity]; }
    double age(int i) const { return double(at(count - 1).frame - at(i).frame) / rate; }
    bool current(int key, const Mechanism& m, int sampleRate) const {
        return count && midi == key && generation == m.generation && rate == sampleRate &&
               at(count - 1).frame <= m.frame;
    }
    bool record(int key, const Mechanism& m, int sampleRate, const Unison* reading) {
        if (key < 21 || key > 108 || sampleRate <= 0) {
            clear();
            return false;
        }
        if (!current(key, m, sampleRate)) clear();
        if (reading && (reading->midi != key || reading->strike != m.courses[key - 21].strike))
            reading = nullptr;
        if (!count && !reading) return false;
        if (count && at(count - 1).frame == m.frame) return false;
        if (reading)
            lastReading = m.frame;
        else if (m.frame - lastReading > std::uint64_t(seconds) * rate) {
            clear();
            return true;
        }
        if (data.empty()) data.resize(capacity);
        generation = m.generation;
        rate = sampleRate;
        midi = key;
        while (count && (count == capacity || m.frame - at(0).frame > std::uint64_t(seconds) * rate)) {
            first = (first + 1) % capacity;
            --count;
        }
        auto& row = data[(first + count++) % capacity];
        row = {};
        row.frame = m.frame;
        if (reading) {
            for (int n = 0; n < reading->modes; ++n) {
                const Interference mode(reading, n, false);
                row.total[n] = mode.total;
                row.combined[n] = mode.combined;
            }
        }
        return true;
    }
};

} // namespace piano::desktop
