// Use the R98 force extractor, with the reduced modes under test enabled.
#define ATELIER_CLOSURE_DRIVER
#include "closure98/closure.cpp"

int main() try {
    std::cout << "variant,";
    header();
    for (int midi = 88; midi <= 108; ++midi)
        for (int velocity : {34, 78, 100, 111})
            for (int rate : {44100, 48000, 96000})
                for (int model = 0; model <= 4; ++model) {
                    piano::physics::residualVariant = model;
                    std::cout << "JABCD"[model] << ',';
                    piano::physics::strike(midi, velocity, rate, 16000);
                }
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R99: " << e.what() << '\n';
    return 1;
}
