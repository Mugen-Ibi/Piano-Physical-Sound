// R100. Compile this file alone. R98 owns the strike, checks and CSV fields.
#define ATELIER_QUADRATURE100
#define ATELIER_CLOSURE_DRIVER
#include "../closure98/closure.cpp"

int main() try {
    constexpr piano::physics::Trial100 cases[] = {
        //    R99 B  hammer  strings
        {'J', false, false, false},
        {'T', true,  false, false},
        {'H', true,  true,  false},
        {'S', true,  false, true },
        {'Z', true,  true,  true },
        {'N', false, true,  true },
    };
    std::cout << "variant,";
    header();
    for (int midi = 88; midi <= 108; ++midi)
        for (int velocity : {34, 78, 100, 111})
            for (int rate : {44100, 48000, 96000})
                for (const auto &trial : cases) {
                    piano::physics::trial100 = trial;
                    std::cout << trial.name << ',';
                    piano::physics::strike(midi, velocity, rate, 16000);
                }
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R100 (" << piano::physics::trial100.name << "): " << e.what() << '\n';
    return 1;
}
