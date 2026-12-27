// R40c. Record the actual state immediately after Key::strike. The mapping
// before Key is pinned to the noteOn and control code of the archived core.
#include "physics/strings.cpp"
#include <array>
#include <cmath>
#include <cstdio>
#include <limits>

int main() {
    using namespace piano::physics;
    constexpr auto pedals = std::array{0, 64, 127};
    struct Stats {
        int count = 0, reversed = 0, key = 0, width = 0, velocity = 0;
        double minimum = std::numeric_limits<double>::max();
        int rigidCount = 0, rigidSlower = 0;
    };
    std::array<Stats, pedals.size()> summary;
    std::puts("key,width,soft,velocity,mapped,speed,stiffness,power,tint");
    for (int k = 21; k <= 108; ++k) {
        Key course{};
        Damper damper{};
        course.damperState = &damper;
        course.init(k, 48000.f);
        for (int width = 60; width <= 140; ++width) {
            const float dynamics = width / 100.f;
            for (std::size_t j = 0; j < pedals.size(); ++j) {
                int soft = pedals[j];
                auto &s = summary[j];
                double last = 0., duration = 0.;
                for (int v = 1; v <= 127; ++v) {
                    float u = float(v);
                    const float x = (u - 64) / 63.f;
                    u += (dynamics - 1) * (u - 64) * (1 - x * x);
                    course.reset();
                    const double speed = course.strike(u, soft / 127.f, 1.f);
                    const double stiffness = course.stiffnessN, power = course.felt.power;
                    if (speed != course.vh || !(speed > 0) || !(stiffness > 0) ||
                        !std::isfinite(speed + stiffness + power + course.targetTransmission))
                        return 2;
                    if (v > 1) {
                        ++s.count;
                        const double step = speed - last;
                        s.reversed += step <= 0;
                        if (step < s.minimum) {
                            s.minimum = step;
                            s.key = k;
                            s.width = width;
                            s.velocity = v;
                        }
                    }
                    last = speed;
                    if (k >= 84 && u <= 76) {
                        // log duration, dropping additive constants fixed per key.
                        double rigid = ((1.0 - power) * std::log(speed) - std::log(stiffness)) / (1.0 + power);
                        if (v > 1) {
                            ++s.rigidCount;
                            s.rigidSlower += rigid > duration;
                        }
                        duration = rigid;
                    }
                    if ((width == 100 && !soft) ||
                        ((width == 60 || width == 100 || width == 140) && soft == 127 &&
                         (k == 84 || k == 86 || k == 87 || k == 88 || k == 90)))
                        std::printf("%d,%d,%d,%d,%.9g,%.9g,%.9g,%.9g,%.9g\n",
                                    k, width, soft, v, double(u), speed, stiffness, power,
                                    double(course.targetTransmission));
                }
            }
        }
    }
    for (std::size_t j = 0; j < pedals.size(); ++j) {
        const auto &s = summary[j];
        std::fprintf(stderr, "{\"soft\":%d,\"count\":%d,\"nonpositive\":%d,\"minimum\":%.17g,"
                     "\"key\":%d,\"width\":%d,\"velocity\":%d,\"rigid\":%d,\"longer\":%d}\n",
                     pedals[j], s.count, s.reversed, s.minimum, s.key, s.width, s.velocity, s.rigidCount, s.rigidSlower);
    }
    return std::ferror(stdout) || std::ferror(stderr) ? 3 : 0;
}
