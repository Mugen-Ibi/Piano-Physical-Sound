#pragma once
#include <cstdio>

// One process per schedule. Called only by the diagnostic host and the wide bank.
namespace coverage46 {
using Count = unsigned long long;
inline int position{-1};
// First or later, post1 or post2, unisons, loss, blow, observable.
inline Count hist[4][3][3][3][4]{};

inline void begin(int callback, int first, int rate, int block, int blocks) {
    position = -1;
    if (rate == 96000 && block == 64 && blocks == 90000) {
        const int d = callback % 750 - first / block;
        if (d == 1 || d == 2)
            position = int(callback >= 750) * 2 + d - 1;
    }
}

inline void sample(int wires, int loss, int blow, int groups, bool impact) {
    if (position >= 0) {
        auto &v = hist[position][wires - 1][loss][blow];
        ++v[0];
        v[1] += groups;
        if (impact) {
            ++v[2];
            v[3] += groups;
        }
    }
}

inline void emit() {
    std::printf(",\"path_calls\":[");
    bool comma = false;
    for (int p = 0; p < 4; ++p)
        for (int u = 0; u < 3; ++u)
            for (int m = 0; m < 3; ++m)
                for (int b = 0; b < 3; ++b) {
                    auto &v = hist[p][u][m][b];
                    if (!v[0])
                        continue;
                    std::printf("%s[%d,%d,%d,%d,%llu,%llu,%llu,%llu]", comma ? "," : "",
                                p, u + 1, m, b, v[0], v[1], v[2], v[3]);
                    comma = true;
                }
    std::printf("]");
}
} // namespace coverage46
