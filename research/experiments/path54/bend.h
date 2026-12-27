// R54c. Causal group delay of a flexural branch on an ideal thin plate.
// Pressure has already been projected. Only the travel phase is changed.
#pragma once
#include <array>
#include <cmath>
#include <stdexcept>

namespace piano::path54 {
enum class Shape { Air, Uniform, Bending };

class Path {
    static constexpr double pi = 3.14159265358979323846;
    static constexpr int capacity = 64;
    std::array<double, capacity> pole{}, memory{};
    std::array<float, 512> samples{};
    int size{}, delay{}, cursor{};

  public:
    void configure(int rate, double stiffness, Shape kind, bool air = true) {
        constexpr double mass = 3.6, r = .40;
        if (rate < 32000 || rate > 192000 || stiffness <= 0)
            throw std::domain_error("R54c parameters");
        const double b = std::sqrt(stiffness / mass);
        const double c = 2. * pi * pi * b / (r * r);
        double time = air ? (.89 - .70) / 343. : 0.;
        size = 0;
        if (kind == Shape::Bending) {
            size = int(std::round(std::sqrt(2. * rate / c)));
            if (size < 1 || size > capacity)
                throw std::length_error("R54c order");
            time += 2. / (size * c);
            for (int j = 0; j < size; ++j) {
                const double lambda = c * (j + .5) * (j + .5);
                pole[j] = (2. * rate - lambda) / (2. * rate + lambda);
            }
        } else if (kind == Shape::Uniform) {
            time += r / (2. * std::sqrt(b * 2. * pi * 1000.));
        }
        delay = int(std::round(time * rate));
        if (delay < 0 || delay > int(samples.size()))
            throw std::length_error("R54c delay");
        reset();
    }
    void reset() {
        cursor = 0;
        samples.fill(0.f);
        memory.fill(0.);
    }
    int count() const { return size; }
    int first() const { return delay; }
    double coefficient(int j) const { return pole[j]; }
    float travel(float value) {
        double x = value;
        for (int j = 0; j < size; j++) {
            const double y = memory[j] - pole[j] * x;
            memory[j] = x + pole[j] * y;
            x = y;
        }
        if (delay == 0)
            return float(x);
        const float previous = samples[cursor];
        samples[cursor] = float(x);
        if (++cursor == delay)
            cursor = 0;
        return previous;
    }
};
} // namespace piano::path54
