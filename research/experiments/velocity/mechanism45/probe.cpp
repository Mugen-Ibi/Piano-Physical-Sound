#include "acoustics/field.h"
#include "physics/action.h"
#include "physics/strings.h"
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <vector>

namespace piano {
namespace physics {
std::unique_ptr<Strings> makeProbeAVX(int);
extern BridgeField::Buffer force45;
}
using namespace acoustics;
constexpr int rate45 = 48000, frames45 = 11520;
struct Frame45 {
    StereoPressure full, wire, rail, box, near;
    float load;
};
static_assert(sizeof(Frame45) == 11 * sizeof(float));

struct Trace {
    static constexpr float dt = 1.f / rate45;
    Field wire{rate45, dt}, rail{rate45, dt}, box{rate45, dt};
    std::vector<Frame45> frames;
    float speed{};
    void reset(const Params &p) {
        frames.clear();
        frames.reserve(frames45);
        wire.reset(p);
        rail.reset(p);
        box.reset(p);
        speed = 0;
    }
    void split(StereoPressure &z, physics::Action &action, const StringField &drive,
               const CaseField &path, float load, const Params &p) {
        StereoPressure near{};
        action.addNearField(near.left, near.right);
        z.left += near.left;
        z.right += near.right;
        frames.push_back({z, wire.project(drive, {}, p),
                          rail.project({}, {path.pressure, path.railSide, 0, 0}, p),
                          box.project({}, {0, 0, path.frameMid, path.frameSide}, p), near, load});
    }
};
static Trace trace45;
} // namespace piano

// Generated from the same archived model as the uninstrumented library.
#include "instrument.inc"

int main() {
    using namespace piano;
    if (!available(Backend::AVX2)) throw std::runtime_error("AVX2 required");
    Piano reference(rate45, Backend::AVX2);
    Probe instrument(rate45, Backend::AVX2);
    std::vector<float> x(frames45 * 2), y(x.size());
    std::ofstream out;
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out.open("trace.bin", std::ios::binary);
    for (int k = 21; k <= 108; ++k) {
        for (int v : {12, 111}) {
            reference.reset();
            instrument.reset();
            trace45.reset(instrument.params());
            reference.noteOn(k, v);
            instrument.noteOn(k, v);
            reference.render(x.data(), frames45);
            instrument.render(y.data(), frames45);
            if (trace45.frames.size() != frames45 ||
                std::memcmp(x.data(), y.data(), x.size() * sizeof(float)) != 0)
                throw std::runtime_error("Instrument differs from Piano");
            const float header[] = {float(k), float(v), trace45.speed};
            out.write(reinterpret_cast<const char *>(header), sizeof(header));
            out.write(reinterpret_cast<const char *>(trace45.frames.data()), frames45 * sizeof(Frame45));
            out.write(reinterpret_cast<const char *>(x.data()), x.size() * sizeof(float));
        }
    }
    out.close();
}
