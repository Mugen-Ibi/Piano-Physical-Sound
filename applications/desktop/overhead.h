#pragma once

#include "atelier/mechanism.h"
#include <d2d1.h>
#include <algorithm>
#include <array>
#include <cmath>

namespace piano::desktop::overhead {
using Point = D2D1_POINT_2F;
constexpr float boardW = 560, boardH = 300;
// Drawing units for the inspection view. These are not measured scale lengths.
struct Range {
    int first, last;
    float nearLeft, nearRight, bridgeLeft, bridgeRight;
};
// Pass the struts between courses. Leave the overstrung crossing behind
// the first tenor damper, with clearance for the head in both positions.
constexpr Range ranges[] = {
    {21, 40, 34, 126, 116, 215},
    {41, 61, 170, 265, 57, 197},
    {62, 72, 270, 318, 232, 275},
    {73, 88, 337, 407, 293, 375},
    {89, 108, 426, 524, 395, 519},
};
static_assert(firstTriple == 41 && firstOpen == 89);

struct Course {
    Point front{}, bridge{};
    bool wound{};
    int wires{};

    Point at(float t) const {
        return {front.x + (bridge.x - front.x) * t, front.y + (bridge.y - front.y) * t};
    }
    Point hitch() const {
        // The treble speaking length gets very short. Give the back length
        // room to clear the bridge instead of shrinking it below one pin.
        return at(1 + (wound ? .073f : 16.f / (front.y - bridge.y)));
    }
    float thickness() const { return wires == 1 ? 2.8f : wound ? 1.55f : .76f; }
    float offset(int j) const { return (j - .5f * (wires - 1)) * (wound ? 2.35f : 1.46f); }
    Point tail(int j) const {
        auto p = hitch();
        return {p.x + offset(j) * .64f, p.y};
    }
    Point tuningPin(int j) const { return {front.x + offset(j), 235.f + 6.f * j}; }
    bool onWire(Point p) const {
        bool behind = p.y < bridge.y;
        auto pin = hitch();
        float px = (p.x - pin.x) / 1.5f, py = (p.y - pin.y) / 1.3f;
        if (px * px + py * py <= 1) return true;
        if (p.y < pin.y || p.y > front.y) return false;
        float radius = behind ? .39f : (thickness() + .6f) * .5f;
        for (int j = 0; j < wires; ++j) {
            Point a = behind ? tail(j) : Point{front.x + offset(j), front.y};
            float slope = (bridge.x + offset(j) - a.x) / (bridge.y - a.y);
            float d = p.x - (a.x + slope * (p.y - a.y));
            if (d * d <= radius * radius * (1 + slope * slope)) return true;
        }
        return false;
    }
};

// The static wire layer, moving parts and pointer map share one scale.
inline const Course& course(int index) {
    static const auto strings = [] {
        std::array<Course, 88> result{};
        for (Range r : ranges) {
            for (int key = r.first; key <= r.last; ++key) {
                int i = key - 21;
                float u = float(key - r.first) / (r.last - r.first);
                float t = (i - 20) / 67.f;
                float y = key < firstTriple ? 46 + i * 1.85f : 77 + 115 * t + 17 * std::sin(8 * t);
                result[i] = {{r.nearLeft + (r.nearRight - r.nearLeft) * u, 232 - 5 * (i / 87.f)},
                             {r.bridgeLeft + (r.bridgeRight - r.bridgeLeft) * u, y},
                             key < firstTriple, wireCount(key)};
            }
        }
        return result;
    }();
    return strings[index];
}

constexpr float damperHalfWidth = 2.12f, damperHalfHeight = 5.5f;
constexpr float hammerHalfWidth = 2.16f, hammerHeight = 11;

struct Strut {
    Point start, stop;
    float width;

    // Project the pointer onto the same two cubic edges used by Direct2D.
    // Their x coordinates increase strictly from the front of the plate.
    bool covers(Point p) const {
        float dx = stop.x - start.x, dy = stop.y - start.y;
        float length = std::hypot(dx, dy);
        float x = ((p.x - start.x) * dx + (p.y - start.y) * dy) / length;
        float y = ((p.y - start.y) * dx - (p.x - start.x) * dy) / length;
        if (x < 0 || x > length || std::abs(y) > 1.45f * width + 1) return false;
        auto cubic = [](float a, float b, float c, float d, float t) {
            float s = 1 - t;
            return s * s * (s * a + 3 * t * b) + t * t * (3 * s * c + t * d);
        };
        float lo = 0, hi = 1;
        for (int n = 0; n < 12; ++n) {
            float t = (lo + hi) * .5f;
            if (cubic(0, y < 0 ? 12.f : 11.f, length - (y < 0 ? 16.f : 14.f), length, t) < x)
                lo = t;
            else
                hi = t;
        }
        float size = cubic(1.45f, y < 0 ? .20f : .26f, y < 0 ? .35f : .48f, 1.2f, (lo + hi) * .5f);
        return std::abs(y) <= size * width + 1;
    }
};

constexpr Strut struts[] = {
    {{138, 232}, {248, 56}, 5.8f},
    {{328, 230}, {256, 60}, 5.5f},
    {{416, 230}, {376, 125}, 5.6f},
};
} // namespace piano::desktop::overhead
