// Convert one existing example with the product's parser and timing convention.
#ifdef CAPACITY_A0
#include "score.h"
#else
#include "score/score.h"
#endif
#include <cmath>
#include <cstdio>

int wmain(int argc, wchar_t **argv) {
    if (argc != 2)
        return 2;
    const auto score = piano::loadScore(argv[1]);
    std::printf("%d\n", int(std::ceil((score.duration + 4) * 48000)));
    for (const auto &e : score.events)
        std::printf("%ld %d %d %d\n", std::lround(e.seconds * 48000), e.type, e.a, e.b);
}
