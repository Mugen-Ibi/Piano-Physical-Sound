#ifdef MOVED
#include "shift.h"
#else
#include "physics/action.h"
#endif
#include <fstream>
#include <iostream>

using namespace piano::physics;
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    std::ofstream log(argv[1]);
    int rate;
    while (std::cin >> rate) {
        Action a(rate, 1.f / rate);
#ifdef MOVED
        for (float v : {.01f, .5f, 1.f, 5.f}) {
            a.reset();
            for (int i = 0; i < 23; ++i) {
                a.next(0, 0, 0);
                if (a.moved55 != 0.f) return 3;
            }
            a.strike(60, v);
            const int d = a.clock55.wait(v);
            std::vector<float> raw;
            float peak = 0;
            for (int i = 0; i < 2 * d + 500; ++i) {
                const float env = a.noise;
                a.next(0, 0, 0);
                raw.push_back(.2f * mix(a.lp, a.felt, .9f) * env);
                peak = std::max(peak, std::abs(a.moved55));
                if (a.moved55 != (i < d ? 0.f : raw[i - d])) return 4;
            }
            if (!(peak > 0)) return 5;
            log << rate << " " << v << " " << d << " " << peak << "\n";
        }
#else
        const int d = a.bottom.wait(1.f);
        a.strike(60, 1.f);
        a.strike(90, 1.f);
        a.strike(54, 1.f);
        a.stop(54);
        a.stop(60);
        a.strike(60, 1.f);
        float env = 0;
        for (int i = 0; i <= 3 * d; ++i) {
            if (i == 1) a.strike(90, 1.f);
            if (i == d + 2) a.stop(90);
            if (i == d) env += 2 * .0032f;
            if (i == d + 1) env += .0032f;
            env *= 1 - 190 * a.dt;
            a.next(0, 0, 0);
            if (a.noise != env) return 6;
        }
        a.strike(60, 1.f);
        a.reset();
        for (int i = 0; i <= 2 * d; ++i) {
            a.next(0, 0, 0);
            if (a.noise != 0) return 7;
        }
        log << rate << " " << d << " " << env << "\n";
#endif
    }
    log.close();
    return log ? 0 : 8;
}
