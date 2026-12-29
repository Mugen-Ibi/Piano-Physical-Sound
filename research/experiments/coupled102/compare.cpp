// R102. Extension is disabled: this bank already includes residual compliance.
#define ATELIER_CLOSURE_DRIVER
#include "../closure98/closure.cpp"

int main() try {
    header();
    for (int key = 88; key <= 108; ++key)
        for (int velocity : {34, 78, 100, 111})
            for (int rate : {44100, 48000, 96000})
                piano::physics::strike(key, velocity, rate, 16000);
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R102: " << e.what() << '\n';
    return 1;
}
