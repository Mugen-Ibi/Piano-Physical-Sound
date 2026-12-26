#include "atelier/piano.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <charconv>
#include <cmath>
#include <exception>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <vector>

namespace {
constexpr int first = 21, last = 108, levels = 127;
constexpr double inversionLimit = .05, jumpLimit = 6;
using Grid = std::array<std::array<double, levels + 1>, last - first + 1>;

void measure(int rate, int soft, int dynamics, int room, Grid &db, Grid &attack) {
    const int start = int(std::lround(rate * .02)), end = int(std::lround(rate * .2));
    std::atomic<int> next{first};
    std::array<std::exception_ptr, 6> errors{};
    auto work = [&](unsigned worker) {
        try {
            piano::Piano p(rate);
            p.setParams({1, 1, 1, room / 100.f, dynamics / 100.f});
            std::vector<float> audio(2 * end);
            for (int key; (key = next.fetch_add(1)) <= last;) {
                for (int v = 1; v <= levels; ++v) {
                    p.reset();
                    p.control(67, soft);
                    p.noteOn(key, v);
                    p.render(audio.data(), end);
                    double energy = 0, onset = 0;
                    for (int i = 0; i < 2 * end; ++i) {
                        double x = audio[i];
                        if (!std::isfinite(x) || std::abs(x) > .991)
                            throw std::runtime_error("invalid sample");
                        if (i >= 2 * start) energy += x * x;
                        else onset += x * x;
                    }
                    if (energy == 0 || onset == 0) throw std::runtime_error("silent strike");
                    db[key - first][v] = 10 * std::log10(energy / (2 * (end - start)));
                    attack[key - first][v] = 10 * std::log10(onset / (2 * start));
                }
            }
        } catch (...) {
            errors[worker] = std::current_exception();
        }
    };
    {
        std::vector<std::jthread> pool;
        unsigned count = std::clamp(std::thread::hardware_concurrency(), 1u, 6u);
        for (unsigned i = 1; i < count; ++i) pool.emplace_back(work, i);
        work(0);
    }
    for (auto &err : errors)
        if (err) std::rethrow_exception(err);
}

struct Step {
    double db;
    int key{}, velocity{};
};

std::ostream &operator<<(std::ostream &out, Step s) {
    return out << "{\"db\":" << s.db << ",\"key\":" << s.key << ",\"velocity\":" << s.velocity << "}";
}

bool report(int rate, int soft, int dynamics, int room, const Grid &db, const Grid &attack) {
    int inversions = 0, severe = 0, jumps = 0;
    Step minimum{1e6}, maximum{-1e6}, jump{-1};
    Step minAttack{1e6}, maxAttack{-1e6};
    int attackDips = 0;
    std::cout << std::setprecision(10);
    for (int key = first; key <= last; ++key) {
        const auto &row = db[key - first];
        for (int v = 1; v <= levels; ++v) {
            // Each comparison is labeled with its upper MIDI key and velocity.
            if (v > 1) {
                // The short treble impact is mostly gone by the start of
                // the usual 20–200 ms window. Check its response separately.
                const auto &early = attack[key - first];
                double onset = early[v] - early[v - 1];
                if (onset < minAttack.db) minAttack = {onset, key, v};
                if (onset > maxAttack.db) maxAttack = {onset, key, v};
                if (onset < 0) ++attackDips;
                double delta = row[v] - row[v - 1];
                if (delta < minimum.db) minimum = {delta, key, v};
                if (delta > maximum.db) maximum = {delta, key, v};
                if (delta < 0) {
                    ++inversions;
                    if (delta < -inversionLimit) ++severe;
                    std::cout << "{\"rate\":" << rate << ",\"inversion\":" << Step{delta, key, v} << "}\n";
                }
            }
            if (key > first) {
                double delta = row[v] - db[key - first - 1][v];
                if (std::abs(delta) > jump.db) jump = {std::abs(delta), key, v};
                if (std::abs(delta) > jumpLimit) {
                    ++jumps;
                    std::cout << "{\"rate\":" << rate << ",\"jump\":" << Step{delta, key, v} << "}\n";
                }
            }
        }
    }
    auto span = [&](int from, int to) {
        double low = 200, high = -200, mean = 0;
        for (const auto &row : db) {
            double range = row[to] - row[from];
            low = std::min(low, range);
            high = std::max(high, range);
            mean += range;
        }
        std::cout << ",\"span_" << from << "_" << to << "_db\":{\"min\":" << low
                  << ",\"mean\":" << mean / db.size() << ",\"max\":" << high << "}";
        return mean / db.size();
    };
    std::cout << "{\"rate\":" << rate << ",\"soft\":" << soft << ",\"dynamics\":" << dynamics
              << ",\"room\":" << room << ",\"strikes\":" << db.size() * levels
              << ",\"attack_0_20_ms\":{\"inversions\":" << attackDips << ",\"min_step\":" << minAttack
              << ",\"max_step\":" << maxAttack << "}"
              << ",\"inversions\":" << inversions << ",\"inversions_beyond_0_05_db\":" << severe
              << ",\"jumps_above_6_db\":" << jumps << ",\"min_velocity_step\":" << minimum
              << ",\"max_velocity_step\":" << maximum << ",\"max_adjacent_key_jump\":" << jump;
    const double full = span(1, 127);
    span(16, 120);
    span(32, 116);
    const double middle = span(60, 100);
    span(76, 116);
    // Regression margins for measured output, not psychoacoustic thresholds.
    const bool pass = minAttack.db > 0 && !inversions && !jumps &&
                      minimum.db > .01 && maximum.db < 2.2 && full > 42 &&
                      middle > (dynamics >= 100 ? 11.5 : 7.) &&
                      (dynamics != 100 || (minimum.db > .05 && maximum.db < 1.4));
    std::cout << ",\"pass\":" << std::boolalpha << pass << "}\n";
    return pass;
}
} // namespace

int main(int argc, char **argv) try {
    int rate = 48000, soft = 0, dynamics = 100, room = 100;
    if (argc >= 2 && argc <= 5) {
        std::string_view arg(argv[1]);
        auto [ptr, ec] = std::from_chars(arg.data(), arg.data() + arg.size(), rate);
        if (ec != std::errc{} || ptr != arg.data() + arg.size() || rate < 44100 || rate > 96000)
            throw std::invalid_argument("rate must be 44100 through 96000");
    } else if (argc != 1) {
        throw std::invalid_argument("usage: dynamics [sample_rate [soft_position [dynamics_percent [room_percent]]]]");
    }
    if (argc >= 3) {
        std::string_view arg(argv[2]);
        auto [ptr, ec] = std::from_chars(arg.data(), arg.data() + arg.size(), soft);
        if (ec != std::errc{} || ptr != arg.data() + arg.size() || soft < 0 || soft > 127)
            throw std::invalid_argument("soft position must be 0 through 127");
    }
    if (argc >= 4) {
        std::string_view arg(argv[3]);
        auto [ptr, ec] = std::from_chars(arg.data(), arg.data() + arg.size(), dynamics);
        if (ec != std::errc{} || ptr != arg.data() + arg.size() || dynamics < 60 || dynamics > 140)
            throw std::invalid_argument("dynamics percent must be 60 through 140");
    }
    if (argc == 5) {
        std::string_view arg(argv[4]);
        auto [ptr, ec] = std::from_chars(arg.data(), arg.data() + arg.size(), room);
        if (ec != std::errc{} || ptr != arg.data() + arg.size() || room < 0 || room > 200)
            throw std::invalid_argument("room percent must be 0 through 200");
    }
    Grid db{}, attack{};
    measure(rate, soft, dynamics, room, db, attack);
    return report(rate, soft, dynamics, room, db, attack) ? 0 : 1;
} catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 2;
}
