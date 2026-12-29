// Compiled into the private ABI observer only. One serial instance and a
// fresh process per experiment. The host requests the intervention once.
namespace piano::physics::gap41 {
struct Probe {
    unsigned key{}, ordinal{}, microns{}, seen{}, applied{};
};
static Probe current;

void place(int key, float &x, float &compression) {
    if (unsigned(key) != current.key || ++current.seen != current.ordinal)
        return;
    ++current.applied;
    if (current.microns) {
        const float gap = float(current.microns) * 1.e-6f;
        x -= gap;
        compression = -gap;
    }
}
} // namespace piano::physics::gap41

extern "C" ATELIER_API unsigned gap41Start(unsigned key, unsigned ordinal, unsigned microns) {
    using namespace piano::physics::gap41;
    if (current.key || key < 21 || key > 108 || ordinal > 127 || microns > 200 || (!ordinal && microns))
        return 1;
    current = {key, ordinal, microns, 0, 0};
    return 0;
}

extern "C" ATELIER_API unsigned gap41End() {
    using namespace piano::physics::gap41;
    const bool correct = current.seen == 127 && current.applied == unsigned(current.ordinal != 0);
    current = {};
    return correct ? 0u : 1u;
}
