#include "acoustics/room.h"
#include <array>
#include <charconv>
#include <cmath>
#include <cstdio>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
using piano::physics::Room;
using Stereo = std::array<float, 2>;

std::vector<Stereo> impulse(Room &room, int rate, int percent) {
    room.reset();
    std::vector<Stereo> data(4 * rate);
    data[0] = {1, 1};
    for (auto &frame : data)
        room.process(frame[0], frame[1], percent / 100.f);
    return data;
}

void check(int rate) {
    Room room(rate);
    // Toggling the control must never change the room's hidden state.
    // Check the live value against a second room with different history.
    Room other(rate);
    for (int i = 0; i < rate; ++i) {
        const float dryL = i % 113 == 0 ? 1.f : 0.f;
        const float dryR = i % 79 == 0 ? -.4f : 0.f;
        float l = dryL, r = dryR, refL = l, refR = r;
        const float wet = (i % 201) * .01f;
        room.process(l, r, wet);
        other.process(refL, refR, i % 7 == 0 ? wet : 2.f - wet);
        if (i % 7 == 0 && (l != refL || r != refR))
            throw std::runtime_error("room control changes signal history");
        if (wet == 0 && (l != dryL || r != dryR))
            throw std::runtime_error("bypass leaks the filter tail");
    }
    for (int percent : {0, 100, 150, 200}) {
        auto x = impulse(room, rate, percent);
        if (x != impulse(room, rate, percent))
            throw std::runtime_error("delay reset");
        double early = 0, tail = 0, end = 0, side = 0;
        for (int i = 0; i < int(x.size()); ++i) {
            const double l = x[i][0] - (i == 0), r = x[i][1] - (i == 0);
            const double e = .5 * (l * l + r * r);
            if (!std::isfinite(e) || ((!percent || i < .017 * rate) && e != 0))
                throw std::runtime_error("room bypass, causality or stability");
            if (i < .08 * rate)
                early += e;
            if (i >= .4 * rate && i < .8 * rate)
                tail += e;
            if (i >= 3 * rate)
                end += e;
            side += .25 * (l - r) * (l - r);
        }
        if (percent && (early < .001 || early > .15 || side < .001 || end > 1.e-8))
            throw std::runtime_error("room energy or late decay");
        if (percent == 100 && tail > .0004)
            throw std::runtime_error("close position");
        if (percent >= 150 && tail < .0004)
            throw std::runtime_error("hall tail missing");
        std::cout << "{\"rate\":" << rate << ",\"room\":" << percent
                  << ",\"early\":" << early << ",\"tail\":" << tail
                  << ",\"end\":" << end << ",\"side\":" << side << "}\n";
    }
}

int number(std::string_view s, int lo, int hi) {
    int n = 0;
    const auto end = s.data() + s.size();
    const auto [p, ec] = std::from_chars(s.data(), end, n);
    if (ec != std::errc{} || p != end || n < lo || n > hi)
        throw std::invalid_argument("invalid impulse parameters");
    return n;
}
} // namespace

int main(int argc, char **argv) try {
    if (argc == 4 && std::string_view(argv[1]) == "--impulse") {
        const int rate = number(argv[2], 44100, 96000);
        Room room(rate);
        auto x = impulse(room, rate, number(argv[3], 0, 200));
        static_assert(sizeof(Stereo) == 8);
#ifdef _WIN32
        if (_setmode(_fileno(stdout), _O_BINARY) == -1)
            throw std::runtime_error("binary output");
#endif
        if (std::fwrite(x.data(), sizeof(Stereo), x.size(), stdout) != x.size())
            throw std::runtime_error("impulse output");
        return 0;
    }
    if (argc != 1)
        throw std::invalid_argument("room_test [--impulse rate room_percent]");
    for (int rate : {44100, 48000, 96000})
        check(rate);
} catch (const std::exception &ex) {
    std::cerr << ex.what() << '\n';
    return 1;
}
