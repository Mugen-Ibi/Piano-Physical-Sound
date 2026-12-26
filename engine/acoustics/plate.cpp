#include "acoustics/plate.h"
#include <iterator>
#include <vector>

namespace piano::acoustics {
namespace {
// The solver runs once per instrument design. No file, CUDA context,
// device transfer or allocation is needed on the audio thread.
constexpr int plateMatrix[] = {
#include "acoustics/board.inc"
};
static_assert(std::size(plateMatrix) % 4 == 0);
const float *transfer() {
    static const auto decoded = [] {
        std::vector<float> v(std::size(plateMatrix));
        for (size_t i = 0; i < v.size(); ++i)
            v[i] = plateMatrix[i] / 8388608.f;
        return v;
    }();
    return decoded.data();
}
} // namespace

Radiation plate(int rate) {
    return Radiation(rate, transfer(), std::size(plateMatrix) / 4, 48000);
}
} // namespace piano::acoustics
