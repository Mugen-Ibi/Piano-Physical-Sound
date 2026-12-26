#include "atelier/piano.h"
#include "parameters/controls.h"
#include "physics/passive.h"
#include "acoustics/radiation.h"
#include "acoustics/room.h"
#include "physics/strings.h"
#include "platform/cpu.h"
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include "platform/simd.h"
#include <numbers>
#include <stdexcept>
#include <vector>

namespace piano {
namespace {
using namespace physics;
constexpr int quantum = BridgeField::frames;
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
using V = __m128;
float sum(V x) {
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
// Four independent rotations, summed in the original scalar order.
struct Pole {
    V x{}, v{}, s{}, c{}, weight{};
    void tune(int lane, float f, float loss, float w, float dt) {
        float r = std::exp(-loss * dt);
        simd::set(c, lane, r * std::cos(2 * pi * f * dt));
        simd::set(s, lane, r * std::sin(2 * pi * f * dt));
        simd::set(weight, lane, w * dt);
    }
    V run(float input) {
        V p = _mm_add_ps(v, _mm_mul_ps(_mm_set1_ps(input), weight));
        v = _mm_sub_ps(_mm_mul_ps(c, p), _mm_mul_ps(s, x));
        x = _mm_add_ps(_mm_mul_ps(s, p), _mm_mul_ps(c, x));
        return v;
    }
};
struct ReceiverDamper {
    float remaining{}, step{}, loss{};
};
// Four passive modes per SIMD vector. The short and long bridges can
// excite each other through the body, most strongly on their own side.
struct Passive : PassiveModes {
    void tune(int k, int start, float dt) {
        for (int lane = 0; lane < 4; ++lane) {
            int n = start + lane;
            float f = partial(fundamental(k), stiffness(k), n);
            if (f > 16000)
                break;
            float a = std::exp(-(0.625f + f * 0.0004f + 0.014f * n) * dt);
            simd::set(c, lane, a * std::cos(2 * pi * f * dt));
            simd::set(s, lane, a * std::sin(2 * pi * f * dt));
            const float notch = std::log2(f / 172.f) / .51f;
            const float peak = std::log2(f / 640.f) / .85f;
            simd::set(drive, lane, (1 - .29f * std::exp(-.5f * notch * notch))
                                 * dt * 1.56f / std::pow(float(n), .65f)
                                 * (1 + .27f * std::exp(-.5f * std::pow(peak, 2.f))));
        }
    }
    bool silent() const {
        V energy = _mm_add_ps(_mm_mul_ps(x, x), _mm_mul_ps(v, v));
        return _mm_movemask_ps(_mm_cmpgt_ps(energy, _mm_set1_ps(1.e-24f))) == 0;
    }
    V next(V input, V damper) {
        V q = _mm_add_ps(v, _mm_mul_ps(input, drive));
        v = _mm_mul_ps(_mm_sub_ps(_mm_mul_ps(c, q), _mm_mul_ps(s, x)), damper);
        x = _mm_mul_ps(_mm_add_ps(_mm_mul_ps(s, q), _mm_mul_ps(c, x)), damper);
        return v;
    }
};
// The frame and undamped lengths ring after the short key-bed impulse.
// Four resonances share an update, with spatial weights at the two pickups.
struct Frame {
    V x{}, v{}, c{}, s{}, side{}, level{};
    void tune(int i, float f, float dt) {
        float loss = f < 1200 ? 5.45f + .017f * f : 2.7f + .00035f * f;
        tune(i, f, dt, loss, 1 / std::sqrt(1 + f * f / 270000.f), .73f * std::sin(.021f * f));
    }
    void tune(int i, float f, float dt, float loss, float gain, float width) {
        float a = std::exp(-dt * loss);
        simd::set(c, i, a * std::cos(2 * pi * f * dt));
        simd::set(s, i, a * std::sin(2 * pi * f * dt));
        simd::set(side, i, width);
        simd::set(level, i, gain);
    }
    V next() {
        V q = _mm_add_ps(_mm_mul_ps(c, x), _mm_mul_ps(s, v));
        v = _mm_sub_ps(_mm_mul_ps(c, v), _mm_mul_ps(s, x));
        x = q;
        return _mm_mul_ps(v, level);
    }
};
// A progressive handover from weighted dampers to the lighter upper
// action. The treble keys still return after the last damper.
float trebleReturn(int k) {
    return ease((k - 70.f) / 18.f);
}
// The case also responds when a descending damper reaches the rail or
// the strings. This is distinct from the light key-return noise. Keep
// the flight alive independently of the lifetime of a sounding string.
struct DamperReturn {
    struct Flight {
        V impulse{};
        float remaining{}, step{}, cushion{};
    };
    std::array<Flight, firstUndamped - 21> flights{};
    Frame ring, transfer, rise;
    V recent{}, energy[quantum]{};
    float memory{};

    void init(float dt) {
        constexpr float hz[] = {59.2f, 99.7f, 121.8f, 151.8f};
        constexpr float loss[] = {11, 15, 16, 17};
        constexpr float side[] = {-.26f, .13f, -.30f, .27f};
        for (int i = 0; i < 4; ++i) {
            ring.tune(i, hz[i], dt, loss[i], 1, side[i]);
            transfer.tune(i, hz[i], dt, loss[i] + 11, 1, side[i]);
            rise.tune(i, hz[i], dt, loss[i] + 22, 1, side[i]);
        }
        for (int k = 21; k < firstUndamped; ++k) {
            auto &key = flights[k - 21];
            key.step = damperStep(k, dt);
            key.cushion = .14f + .4f * ease((k - 57.f) / 14.f);
        }
        memory = std::exp(-dt / .004f);
    }
    void reset() {
        recent = ring.x = ring.v = transfer.x = transfer.v = rise.x = rise.v = _mm_setzero_ps();
        for (auto &key : flights)
            key.remaining = 0;
    }
    void arm(int k, float speed) {
        if (k >= firstUndamped)
            return;
        auto &key = flights[k - 21];
        // A restrike catches a falling damper. Only strike speed is
        // available, so cap the estimated return impulse at forte.
        key.remaining = damperLift(speed);
        float position = (.74f + .26f * ease((k - 43.f) / 12.f)) * (1 - trebleReturn(k));
        position *= 1 - .32f * ease((k - 62.f) / 8.f);
        float amount = .0064f * std::min(1.6f, std::pow(speed / 1.54f, .9f)) * position;
        const float low = 1 - ease((k - 43.f) / 14.f), high = ease((k - 54.f) / 10.f);
        const float middle = ease((k - 41.f) / 14.f);
        const float tip = .36f + .64f * ease((k - 48.f) / 15.f);
        V shape = _mm_setr_ps(.62f + .38f * low, (1.08f - .60f * high) * middle,
                              (.56f + .30f * high) * middle, (.43f + .67f * high) * tip);
        key.impulse = _mm_mul_ps(shape, _mm_set1_ps(amount));
    }
    void cancel(int k) {
        if (k < firstUndamped)
            flights[k - 21].remaining = 0;
    }
    void collect(const std::array<Damper, 88> &dampers, const float *lift, int n) {
        std::fill_n(energy, n, _mm_setzero_ps());
        for (size_t k = 0; k < flights.size(); ++k) {
            auto &key = flights[k];
            if (dampers[k].raised()) {
                settleDamper(key.remaining, key.step, n);
                continue;
            }
            if (key.remaining == 0)
                continue;
            for (int i = 0; i < n; ++i) {
                // Sample the actual moving rail at the first crossing.
                // In particular, pedal and key events can share a sample.
                if (damperHeight(key.remaining, key.step, false) > lift[i])
                    continue;
                const float drive = (1 - lift[i]) * (1 - key.cushion * lift[i]);
                const V force = _mm_mul_ps(key.impulse, _mm_set1_ps(drive));
                energy[i] = _mm_add_ps(energy[i], _mm_mul_ps(force, force));
                key.remaining = 0;
                break;
            }
        }
    }
    V next(int i) {
        if (_mm_movemask_ps(_mm_cmpgt_ps(energy[i], _mm_setzero_ps()))) {
            // Chord releases share four modes. Add only the increment in
            // the norm of recent impulses to avoid coherent pile-up.
            const V norm = _mm_sqrt_ps(_mm_add_ps(_mm_mul_ps(recent, recent), energy[i]));
            const V delta = _mm_sub_ps(recent, norm);
            recent = norm;
            ring.x = _mm_add_ps(ring.x, delta);
            transfer.x = _mm_add_ps(transfer.x, delta);
            rise.x = _mm_add_ps(rise.x, delta);
        }
        recent = _mm_mul_ps(recent, _mm_set1_ps(memory));
        // e^(-loss*t) (1 - e^(-11*t))^2 gives each resonant impulse
        // zero initial amplitude and slope without an envelope restart.
        const V y = transfer.next();
        return _mm_sub_ps(_mm_add_ps(ring.next(), rise.next()), _mm_add_ps(y, y));
    }
};

// Low-frequency motion shared by the key bed and case. The response
// starts at zero and develops over several cycles before dying away.
struct Keybed {
    Frame ring, rise;
    float recent{}, rebound{}, release{};
    static constexpr int start = 71;
    // A key can be caught before the back-rail felt is reached.
    // Pending landings have sample resolution and do not depend on
    // the lifetime of their string voices or on pedal support.
    static constexpr float pulseFloor = .00028f;
    using Mask = std::uint64_t;
    static_assert(109 - start <= 64);
    std::array<int, 109 - start> countdown{};
    Mask returning{};
    int travel{};
    void cancel(int midi) {
        if (midi >= start)
            returning &= ~(Mask(1) << (midi - start));
    }
    void arm(int midi) {
        if (midi < start)
            return;
        const auto index = midi - start;
        countdown[index] = travel;
        returning |= Mask(1) << index;
    }
    void collect(Mask *events, int frames) {
        for (auto bits = returning; bits; bits &= bits - 1) {
            const int i = std::countr_zero(bits);
            if (countdown[i] < frames) {
                events[countdown[i]] |= Mask(1) << i;
                returning &= ~(Mask(1) << i);
            } else {
                countdown[i] -= frames;
            }
        }
    }
    void init(float dt) {
        travel = int(std::lround(.036f / dt));
        auto mode = [&](int i, float hz, float loss, float weight, float side) {
            ring.tune(i, hz, dt, loss, weight, side);
            rise.tune(i, hz, dt, loss + 31.f, weight, side);
        };
        mode(0, 86.1f, 7.55f, 1.f, -.4f);
        mode(1, 108.3f, 14.3f, 1.03f, -.08f);
        mode(2, 67.f, 11.5f, .66f, -.72f);
        mode(3, 130.f, 14.5f, .85f, -.58f);
        release = std::exp(-dt / .004f);
    }
    void reset() {
        returning = 0;
        recent = rebound = 0;
        ring.x = ring.v = rise.x = rise.v = _mm_setzero_ps();
    }
    void excite(int key, float speed) {
        if (key <= 43 || key >= 84 || speed <= .44f)
            return;
        const float drive = .00925f * ease((key - 43.f) / 11.f) * (1 - ease((key - 69.f) / 15.f)) *
                            ease((speed - .44f) / 1.05f) * std::pow(speed / 3.65f, 1.15f);
        // Different points of impact do not apply perfectly coherent forces.
        // Add just the increment in the norm of recent strikes. A simultaneous
        // chord thus excites the modes with the root of the summed energies.
        const float next = std::sqrt(recent * recent + drive * drive);
        const V impulse = _mm_set1_ps(next - recent);
        recent = next;
        ring.x = _mm_add_ps(ring.x, impulse);
        rise.x = _mm_add_ps(rise.x, impulse);
    }
    float settle(int key, float pulse) {
        // The key tail meets the back rail. Its reaction has the opposite
        // sign from a strike. Use a separate short energy memory so that
        // a simultaneous release cannot suppress the next attack.
        const float drive = pulse * .84f * trebleReturn(key) * unit((pulse - pulseFloor) / .001f);
        if (drive <= 0)
            return 0;
        const float norm = std::sqrt(rebound * rebound + drive * drive);
        const float delta = rebound - norm;
        rebound = norm;
        const V impulse = _mm_set1_ps(delta);
        ring.x = _mm_add_ps(ring.x, impulse);
        rise.x = _mm_add_ps(rise.x, impulse);
        return delta;
    }
    V next() {
        rebound *= release;
        recent *= release;
        return _mm_sub_ps(ring.next(), rise.next());
    }
};
// Key position is fixed throughout a performance. Keep the projections
// separate from velocity and accumulated motion to preserve rounding.
struct ImpactDirection {
    V x, v;
    void init(int first, int k) {
        for (int i = 0; i < 4; ++i) {
            int j = first + i + 1;
            float at = .087f * j * (k - 74) + 1.31f * j * j;
            simd::set(x, i, std::sin(at));
            simd::set(v, i, std::cos(at));
        }
    }
};
struct KeyProjection {
    V action[3], frame[8];
    float kick, kickExponent, flex, flexExponent, tail, tailExponent, actionGain, frameGain;
    void init(int k) {
        for (int i = 0; i < 12; ++i)
            simd::set(action[i / 4], i % 4, std::sin((.1f + .8f * (k - 21.f) / 87.f) * pi * (i + 1)));
        const float at = (.09f + .82f * (k - 21.f) / 87.f) * pi;
        for (int j = 0; j < 32; ++j)
            simd::set(frame[j / 4], j % 4, std::sin(at * (j + 1) + .97f * j * j));
        kick = curve(k, {.0002f, .00028f, .00053f, .00158f, .0021f, .0041f, .0062f, .0115f, .015f});
        kickExponent = .82f - .085f * unit((k - 94.f) / 14.f);
        flex = curve(k, {.00013f, .00027f, .00038f, .00047f, .0006f, .00088f, .00138f, .00261f, .00284f});
        flexExponent = .8f - .30f * unit((k - 93.f) / 10.f);
        tail = curve(k, {.00024f, .00039f, .000255f, .00021f, .00020f, .00041f, .00255f, .00392f, .00408f});
        tailExponent = 1.13f - .35f * unit((k - 78.f) / 15.f);
        const float highWire = ease((k - 85.f) / 16.f);
        actionGain = 1 - .79f * highWire;
        frameGain = 1 - .85f * highWire;
    }
};
// Short treble impact radiated by the action and adjacent board.
// Two rotations in opposition let each band build up over several ms.
struct Impact {
    Frame ring, rise;
    void tune(int i, float f, float weight, float dt) {
        const float loss = 85.f + 145.f * ease((f - 1450.f) / 1900.f);
        const float side = -.47f * std::sin(.014f * f);
        ring.tune(i, f, dt, loss, weight, side);
        rise.tune(i, f, dt, loss * 4.f, weight, side);
    }
    void excite(const ImpactDirection &direction, float kick) {
        const V x = _mm_mul_ps(_mm_set1_ps(kick), direction.x);
        const V v = _mm_mul_ps(_mm_set1_ps(kick), direction.v);
        ring.x = _mm_add_ps(ring.x, x);
        rise.x = _mm_add_ps(rise.x, x);
        ring.v = _mm_add_ps(ring.v, v);
        rise.v = _mm_add_ps(rise.v, v);
    }
};
// A common long-wavelength pressure and a more directional upper field.
// Each input has its own integrator states. The two branches of the low
// crossover are phase matched (negative squared low-pass, squared high-pass).
struct Pickup {
    struct Channel {
        float low1{}, low2{}, lower{}, upper{};
    } common, difference;
    float near1{}, near2{};
    float crossover, lowerEdge, upperEdge, offAxis;
    static float coefficient(int rate, float f) {
        const float t = std::tan(pi * f / rate);
        return t / (1 + t);
    }
    explicit Pickup(int rate) {
        auto coeff = [rate](float f) { return coefficient(rate, f); };
        crossover = coeff(225.f);
        lowerEdge = coeff(530.f);
        upperEdge = coeff(1340.f);
        offAxis = coeff(2400.f);
    }
    void reset() {
        common = difference = {};
        near1 = near2 = 0;
    }
    static float lowpass(float x, float a, float &state) {
        const float v = (x - state) * a;
        const float y = v + state;
        state = v + y;
        return y;
    }
    float split(float x, Channel &ch, float trim) const {
        const float low = lowpass(x, crossover, ch.low1);
        return (x - 2 * low) - trim * lowpass(low, crossover, ch.low2);
    }
    float band(float x, Channel &ch) const {
        return lowpass(x - lowpass(x, lowerEdge, ch.lower), upperEdge, ch.upper);
    }
    void project(float &left, float &right) {
        const float m = split(.5f * (left + right), common, .385f);
        const float s = split(.5f * (left - right), difference, -.88f);
        const float h = m - lowpass(m, offAxis, near1);
        const float oblique = h - lowpass(h, offAxis, near2);
        const float mid = m - .135f * band(m, common);
        const float width = s + .455f * band(s, difference) + .15f * oblique;
        left = mid + width;
        right = mid - width;
    }
};
float limit(float a) {
    float x = std::abs(a);
    return x < .68f ? a : std::copysign(.68f + .31f * (x - .68f) / (.31f + x - .68f), a);
}
// The unresolved load projects onto low body modes even for strings
// with no partial in that band. Remove DC and roll off above the body
// resonance band. All struck strings drive this shared linear filter.
struct BridgeLoad {
    float highpass, lowpass;
    float bass{}, first{}, second{};
    explicit BridgeLoad(int rate)
        : highpass(Pickup::coefficient(rate, 85.f)), lowpass(Pickup::coefficient(rate, 1500.f)) {}
    void reset() { bass = first = second = 0; }
    float next(float x) {
        float y = x - Pickup::lowpass(x, highpass, bass);
        return Pickup::lowpass(Pickup::lowpass(y, lowpass, first), lowpass, second);
    }
};
} // namespace
struct Piano::Model {
    const bool wide;
    const int sampleRate;
    std::unique_ptr<Strings> strings;
    std::array<std::array<Passive, 2>, 88> sympathetic{};
    std::array<ReceiverDamper, 88> receiver{};
    std::array<Pole, 9> board{};
    std::array<Pole, 3> actionModes{};
    std::array<float, 12> railWidth{};
    Keybed bed;
    DamperReturn returns;
    std::array<Frame, 8> frame{};
    std::array<Impact, 4> impact{};
    int impactFrames{};
    std::array<float, 88> releaseStrength{};
    std::array<Delay, 3> diffuse{};
    std::array<Delay, 4> flexure{};
    Pickup pickup;
    BridgeLoad load;
    std::array<Delay, 2> rim{};
    float rimLow{};
    Room room;
    Radiation radiation;
    float dt, pedal{}, soft{}, sost{}, noise{}, knock{}, lp{}, slow{}, dcL{}, dcR{},
        gain = 1, returnLevel = 1, symLevel = 1, plateLevel = 1;
    float noiseScale, pedalImpulse{}, pedalBody{}, felt{}, keybed{}, railDepth{}, railSpeed{};
    float returnKick{}, returnThump{};
    unsigned rng = 12345;
    Params params;
    KeyProjection projection[88];
    static constexpr int firstImpact = 77;
    ImpactDirection direction[109 - firstImpact][4];
    V landingBand[5];
    Model(int rate, bool useWide)
        : wide(useWide), sampleRate(rate), strings(wide ? makeAVX(rate) : makeSSE(rate)),
          pickup(rate), load(rate), room(rate), radiation(rate, transfer(), std::size(plateMatrix) / 4, 48000),
          dt(1.f / rate) {
        for (int k = 21; k <= 108; ++k)
            projection[k - 21].init(k);
        for (int k = firstImpact; k <= 108; ++k)
            for (int group = 0; group < 4; ++group)
                direction[k - firstImpact][group].init(4 * group, k);
        for (int j = 4; j < 24; ++j)
            simd::set(landingBand[j / 4 - 1], j % 4, .62f / (1 + .034f * (j - 7) * (j - 7)));
        diffuse[0].tune(138, rate);
        diffuse[1].tune(228, rate);
        diffuse[2].tune(297, rate);
        for (int i : {0, 2}) {
            flexure[i].tune(62, rate);
            flexure[i + 1].tune(131, rate);
        }
        // Side-rim images of the action. The excess path lengths are
        // 0.344 and 0.481 m. The delay arguments are in 48 kHz samples.
        rim[0].tune(48, rate);
        rim[1].tune(67, rate);
        bed.init(dt);
        returns.init(dt);
        noiseScale = std::sqrt(rate / 48000.f);
        for (int i = 0; i < 88; ++i) {
            int k = i + 21;

            receiver[i] = {0, damperStep(k, dt), damperLoss(k, dt)};
            sympathetic[i][0].tune(k, 1, dt);
            sympathetic[i][1].tune(k, 5, dt);
        }
        // Short-lived flexure of the action rail / key bed. The broadband
        // impact drives this second path even for a very short treble string.
        int j = 0;
        for (float f :
             {113.f, 155.f, 197.f, 242.f, 295.f, 374.f, 441.f, 517.f, 629.f, 758.f, 916.f, 1194.f}) {
            // Half the difference of sin(n*pi*x/length) at the two
            // pickup positions used in plate.cu, 19 cm apart.
            railWidth[j] = -std::cos(.5f * pi * (j + 1)) * std::sin((.095f / 1.48f) * pi * (j + 1));
            actionModes[j / 4].tune(j % 4, f, 42 + .027f * f, 1, dt);
            ++j;
        }
        constexpr float modes[] = {53,   82,   107,  126,  155,  180,  212,  247,  268,  298,  324,  371,
                                   409,  458,  496,  527,  603,  662,  703,  797,  887,  960,  1030, 1171,
                                   1285, 1437, 1577, 1799, 1970, 2230, 2651, 3057, 3571, 4205, 5320, 6411};
        for (int i = 0; i < 36; ++i) {
            float f = modes[i];
            board[i / 4].tune(i % 4, f, 9 + (.098f + .080f * unit((f - 450) / 450)) * f, 9 + .12f * f, dt);
        }
        constexpr float frameHz[] = {84,  109, 137,  155,  171,  196,  206,  225,  246,  267, 296,
                                     315, 343, 368,  397,  437,  484,  521,  576,  615,  658, 734,
                                     841, 957, 1327, 1489, 1578, 1678, 1778, 2111, 2457, 3041};
        for (int i = 0; i < 32; ++i)
            frame[i / 4].tune(i % 4, frameHz[i], dt);
        constexpr float attackHz[] = {941, 997, 1181, 1393, 1651, 2183, 2897, 3671};
        constexpr float weights[] = {.83f * 1.10f, .71f * 1.10f, .36f, .30f, .27f, .60f, .48f, .54f};
        for (int i = 0; i < 8; ++i)
            impact[i / 4].tune(i % 4, attackHz[i], weights[i], dt);
        // Slow case response to the upper action. Paired rotations start
        // in opposition so a blow adds no instantaneous pressure step.
        auto caseMode = [&](int i, float f, float loss, float weight) {
            const float side = -.47f * std::sin(.014f * f);
            impact[2].ring.tune(i, f, dt, loss, weight, side);
            impact[2].rise.tune(i, f, dt, 3 * loss, weight, side);
        };
        caseMode(0, 88, 16, 1);
        caseMode(1, 146, 20, .84f);
        caseMode(2, 340, 32, 1.5f);
        caseMode(3, 565, 38, 1.35f);
        // The underside of the upper action also radiates below the
        // first string mode. These slightly longer resonances fill the
        // gaps between the slow case motion and the sharp impact.
        constexpr float actionHz[] = {442, 712, 873, 1510};
        constexpr float actionGain[] = {.64f, .72f, .77f, .92f};
        for (int i = 0; i < 4; ++i) {
            const float f = actionHz[i], loss = .4f * (130.f + .052f * f);
            const float weight = actionGain[i] * std::sqrt(.4f) * (i < 2 ? .65f : 1.f);
            const float side = -.47f * std::sin(.014f * f);
            impact[3].ring.tune(i, f, dt, loss, weight, side);
            impact[3].rise.tune(i, f, dt, 4 * loss, weight, side);
        }
    }
    void reset() {
        strings->reset();
        for (auto &key : receiver)
            key.remaining = 0;
        radiation.reset();
        pickup.reset();
        load.reset();
        for (auto &p : board)
            p.x = p.v = _mm_setzero_ps();
        for (auto &p : actionModes)
            p.x = p.v = _mm_setzero_ps();
        for (auto &p : frame)
            p.x = p.v = _mm_setzero_ps();
        bed.reset();
        returns.reset();
        impactFrames = 0;
        for (auto &p : impact)
            p.ring.x = p.ring.v = p.rise.x = p.rise.v = _mm_setzero_ps();
        for (auto &bank : sympathetic)
            for (auto &p : bank)
                p.x = p.v = _mm_setzero_ps();
        rimLow = 0;
        for (auto &d : rim)
            d.reset();
        room.reset();
        pedal = soft = sost = noise = knock = lp = slow = dcL = dcR = 0;
        pedalImpulse = pedalBody = felt = keybed = railDepth = railSpeed = 0;
        returnKick = returnThump = 0;
        releaseStrength.fill(0);
        for (auto &d : diffuse)
            d.reset();
        for (auto &d : flexure)
            d.reset();
        rng = 12345;
        gain = params.gain;
        returnLevel = params.room;
        symLevel = params.resonance;
        plateLevel = params.plate;
    }
    void landKey(int k) {
        const float back = bed.settle(k, releaseStrength[k - 21]);
        if (back != 0) {
            // Finite contact with the back-rail felt excites low frame
            // modes. Use the same key-position projection as at key-down.
            const auto &key = projection[k - 21];
            for (int i = 1; i < 6; ++i) {
                const V x = _mm_mul_ps(_mm_set1_ps(back), key.frame[i]);
                frame[i].x = _mm_add_ps(frame[i].x, _mm_mul_ps(x, landingBand[i - 1]));
            }
        }
    }
    void block(float *out, int n) {
        Keybed::Mask events[quantum]{};
        bed.collect(events, n);
        float l[quantum]{}, r[quantum]{}, sym[quantum]{}, symBass[quantum]{};
        float bass[quantum]{}, longBridge[quantum]{};
        float lift[quantum]{}, mechanical[quantum];
        bool railActive = false;
        for (int i = 0; i < n; ++i) {
            // Critically damped trapwork. A switch and a continuous sensor
            // follow the same trajectory for an identical target history.
            float w = pedal > railDepth ? 310.f : 245.f;
            railSpeed += dt * w * (w * (pedal - railDepth) - 2 * railSpeed);
            railDepth = unit(railDepth + dt * railSpeed);
            if (std::abs(pedal - railDepth) < .00004f && std::abs(railSpeed) < .02f) {
                railDepth = pedal;
                railSpeed = 0;
            }
            lift[i] = ease((railDepth - .12f) / .68f);
            railActive |= lift[i] != 0;
            // Noise follows actual motion, not the number of CC packets.
            float speed = std::abs(railSpeed);
            mechanical[i] = speed * dt * (railSpeed < 0 ? .0060f : .0045f) * (.24f + .76f * unit(speed / 75));
        }
        strings->block(l, r, n, lift, bass, longBridge);
        returns.collect(strings->dampers, lift, n);
        int openCourses = 0;
        float excess[quantum]{};
        for (int k = 0; k < firstUndamped - 21; ++k) {
            if (strings->dampers[k].raised()) {
                ++openCourses;
                settleDamper(receiver[k].remaining, receiver[k].step, n);
                continue;
            }
            // Include a key in flight until it meets the rail. Preview
            // here, advancing the actual state once in the receiver loop.
            float remaining = receiver[k].remaining;
            for (int i = 0; i < n && remaining > 0; ++i)
                excess[i] += std::max(0.f, damperHeight(remaining, receiver[k].step, false) - lift[i]);
        }
        // Scale the distributed hammer impulse with the fraction of
        // dampers lifted. An isolated held key retains pitch selectivity.
        const float opening = openCourses / float(firstUndamped - 21);
        ReceiverSupport onRail, held, falling[2];
        for (int i = 0; i < n; ++i) {
            onRail.set(i, lift[i]);
            held.set(i, 1);
            const float area = unit(mix(opening, 1.f, lift[i]) + excess[i] / (firstUndamped - 21));
            auto &upper = strings->bridge.upper[i];
            upper = load.next(upper);
            strings->bridge.contact[i] += 3.f * upper;
            strings->bridge.contact[i] *= .036f * area;
        }
        // Queue in key order. A falling damper needs its own support until
        // both courses have consumed the block. Short blocks stay on SSE.
        ReceiverInput jobs[2];
        int pending = 0;
        // Project bridge motion onto the passive strings without creating
        // a feedback loop through the output transfer function.
        // The drop in Q at damper contact is continuous for partial pedal positions.
        for (int k = 0; k < 88; ++k) {
            auto &key = strings->dampers[k];
            bool free = key.raised();
            auto &bank = sympathetic[k];
            auto &stop = receiver[k];
            if (!free && !railActive && stop.remaining == 0 && bank[0].silent() && bank[1].silent())
                continue;
            const float location = 1 - ease((k - 14.f) / 16.f);
            const auto &bridge = strings->bridge;
            const auto *support = free ? &held : &onRail;
            if (!free && stop.remaining > 0) {
                for (int i = 0; i < n; ++i)
                    falling[pending].set(i, std::max(lift[i], damperHeight(stop.remaining, stop.step, false)));
                support = &falling[pending];
            }
            if (wide && n >= 8) {
                jobs[pending++] = {&bank[0], &bank[1], support, bridge.local[k].data(), location, stop.loss};
                if (pending == 2) {
                    receiveAVX(jobs, pending, bridge, n, sym, symBass);
                    pending = 0;
                }
                continue;
            }
            const float position = 2 * location - 1;
            for (int i = 0; i < n; ++i) {
                V damp = _mm_set1_ps(1 - stop.loss * support->pressure[i]);
                const float own = bridge.local[k][i];
                const float remote = bridge.common[i] - own;
                const float gradient = bridge.contrast[i] - position * own;
                // Account separately for unresolved modes of this course.
                const float h = support->clearance[i];
                V force = _mm_set1_ps(support->height[i] * bridge.contact[i] + h * remote
                                      + h * (.18f * position * gradient) + h * (.385f * own));
                const float pressure = sum(_mm_add_ps(bank[0].next(force, damp), bank[1].next(force, damp)));
                sym[i] += pressure;
                symBass[i] += location * pressure;
            }
        }
        if (pending)
            receiveAVX(jobs, pending, strings->bridge, n, sym, symBass);
        for (int i = 0; i < n; ++i) {
            rng = 1664525 * rng + 1013904223;
            float white = noiseScale * ((int(rng >> 8) - 8388608) / 8388608.f);
            lp += dt * 10000 * (white - lp);
            slow += dt * 1840 * (white - slow);
            float rail = 0, railSide = 0;
            int lane = 0;
            for (auto &p : actionModes) {
                const V a = p.run(0);
                for (int j = 0; j < 4; ++j) {
                    const float y = simd::get(a, j);
                    rail += y;
                    railSide += y * railWidth[lane++];
                }
            }
            // The pedal train reaches the frame more slowly than a hammer.
            pedalImpulse = std::min(.014f, pedalImpulse + mechanical[i]);
            pedalBody += dt * 325 * (pedalImpulse - pedalBody);
            pedalImpulse *= 1 - 43 * dt;
            returnThump += dt * 680 * (returnKick - returnThump);
            returnKick *= 1 - 68 * dt;
            felt += dt * 10000 * (lp - felt);
            keybed += dt * 10000 * (slow - keybed);
            float action =
                .2f * mix(lp, felt, .9f) * noise +
                mix(slow, keybed, .9f) * (knock + pedalBody + returnThump) + rail;
            noise *= 1 - 190 * dt;
            knock *= 1 - 54 * dt;
            float bridge = .5f * (l[i] + r[i]);
            float direct = flexure[1].scatter(flexure[0].scatter(bridge, .57f), -.66f);
            // Project the same short transient onto the body modes.
            float input = direct + action - .5f * strings->bridge.upper[i];
            float body = 0, side = 0;
            for (auto &group : board) {
                const V a = group.run(input);
                for (int j = 0; j < 4; ++j) {
                    const float p = simd::get(a, j);
                    body += p;
                    side += j % 2 ? p : -p;
                }
            }
            symLevel += dt * 240 * (params.resonance - symLevel);
            returnLevel += dt * 240 * (params.room - returnLevel);
            float bodyOut = .56f * body + action + symLevel * .32f * sym[i];
            for (auto mask = events[i]; mask; mask &= mask - 1)
                landKey(Keybed::start + std::countr_zero(mask));
            V box = bed.next(), boxSide = _mm_mul_ps(box, bed.ring.side);
            const V fall = returns.next(i);
            box = _mm_add_ps(box, fall);
            boxSide = _mm_add_ps(boxSide, _mm_mul_ps(fall, returns.ring.side));
            for (auto &p : frame) {
                V a = p.next();
                box = _mm_add_ps(box, a);
                boxSide = _mm_add_ps(boxSide, _mm_mul_ps(a, p.side));
            }
            float mid = direct + bodyOut + sum(box);
            float field = diffuse[2].scatter(diffuse[1].scatter(diffuse[0].scatter(mid, .21f), -.58f), .65f);
            float lateral = flexure[3].scatter(flexure[2].scatter(.5f * (l[i] - r[i]), .57f), -.66f);
            float width = 1.11f * lateral + .16f * side + .214f * field + sum(boxSide);
            float plateL, plateR;
            radiation.tick(bass[i] + .22f * symLevel * symBass[i],
                           longBridge[i] + .18f * action + .22f * symLevel * (sym[i] - symBass[i]), plateL, plateR);
            float plateMid = .5f * (plateL + plateR);
            float plateSide = .5f * (plateL - plateR);
            plateLevel += dt * 240 * (params.plate - plateLevel);
            mid = .925f * mid + .245f * plateLevel * plateMid;
            width = .95f * width + .35f * plateLevel * plateSide;
            float left = mid + width, right = mid - width;
            dcL += dt * 175 * (left - dcL);
            dcR += dt * 175 * (right - dcR);
            left -= dcL;
            right -= dcR;
            room.process(left, right, returnLevel);
            // The two edges radiate the antisymmetric motion with opposite
            // signs. Use the oblique cutoff for both reflected paths. These
            // near-field images do not feed the action or the room.
            const float image = Pickup::lowpass(rim[0].tap() - rim[1].tap(), pickup.offAxis, rimLow);
            for (auto &d : rim)
                d.write(railSide);
            left += .855f * image;
            right -= .855f * image;
            pickup.project(left, right);
            // Near-field path. Sending the impact through the diffuse
            // room produced an excessive 1 kHz tail at 60–120 ms.
            if (impactFrames > 0) {
                --impactFrames;
                V strike = _mm_setzero_ps(), offAxis = strike;
                for (auto &p : impact) {
                    V a = _mm_sub_ps(p.ring.next(), p.rise.next());
                    strike = _mm_add_ps(strike, a);
                    offAxis = _mm_add_ps(offAxis, _mm_mul_ps(a, p.ring.side));
                }
                left += sum(strike) + sum(offAxis);
                right += sum(strike) - sum(offAxis);
            }
            gain += dt * 240 * (params.gain - gain);
            // Preserve the crest of fortissimo chords after adding the two
            // plate paths. Fixed headroom, independent of notes and history.
            constexpr float headroom = .70f;
            *out++ = limit(left * gain * headroom);
            *out++ = limit(right * gain * headroom);
        }
    }
};
bool available(Backend backend) noexcept {
    return backend == Backend::Auto || backend == Backend::SSE2 ||
           (backend == Backend::AVX2 && platform::avx2());
}
Piano::Piano(int rate) : Piano(rate, Backend::Auto) {}
Piano::Piano(int rate, Backend backend) {
    if (rate < 44100 || rate > 96000)
        throw std::invalid_argument("Unsupported sample rate");
    if (!available(backend))
        throw std::invalid_argument("Unsupported backend");
    m = std::make_unique<Model>(rate, backend == Backend::AVX2 ||
                                     (backend == Backend::Auto && platform::avx2()));
}
Piano::~Piano() = default;
void Piano::setSampleRate(int rate) {
    if (rate < 44100 || rate > 96000)
        throw std::invalid_argument("Unsupported sample rate");
    if (m->sampleRate != rate) {
        auto replacement = std::make_unique<Model>(rate, m->wide);
        replacement->params = m->params;
        m.swap(replacement);
    }
    reset();
}
Params Piano::params() const noexcept {
    return m->params;
}
Diagnostics Piano::diagnostics() const noexcept {
    Diagnostics d{m->sampleRate, m->wide ? Backend::AVX2 : Backend::SSE2};
    for (auto &key : m->strings->dampers) {
        d.held += key.held;
        d.latched += key.latched;
    }
    d.sustain = m->pedal;
    d.rail = m->railDepth;
    d.sostenuto = m->sost;
    d.soft = m->soft;
    return d;
}
void Piano::reset() {
    m->reset();
}
void Piano::setParams(const Params &p) {
    m->params = parameters::bounded(p);
}
void Piano::noteOn(int k, int v) {
    if (k < 21 || k > 108)
        return;
    if (v <= 0) {
        noteOff(k);
        return;
    }
    // This odd cubic fixes v=1,64,127 and changes the slope at 64. Its
    // derivative stays positive over the entire control range. Keep fractional
    // values so that adjacent MIDI velocities remain distinct at either end.
    float velocity = float(std::min(127, v));
    float x = (velocity - 64) / 63.f;
    velocity += (m->params.dynamics - 1) * (velocity - 64) * (1 - x * x);
    float speed = m->strings->strike(k - 21, velocity, m->soft, m->params.brightness);
    m->bed.cancel(k);
    m->bed.excite(k, speed);
    m->returns.arm(k, speed);
    m->receiver[k - 21].remaining = damperLift(speed);
    // No key-return sensor in the score. Estimate the released action's
    // energy from this key's attack, independent of subsequent chord tones.
    m->releaseStrength[k - 21] = Keybed::pulseFloor + .00172f * std::sqrt(unit(speed / 4.2f));
    const auto &key = m->projection[k - 21];
    const float kick = key.kick * std::pow(speed, key.kickExponent);
    if (k >= Model::firstImpact) {
        const auto &direction = m->direction[k - Model::firstImpact];
        if (k > 80) {
            const float impulse = .2f * std::pow(speed * .25f, 1.36f) * ease((k - 80.f) / 13.f) *
                                  (1 - .45f * ease((k - 98.f) / 9.f));
            m->impact[0].excite(direction[0], impulse);
            m->impact[1].excite(direction[1], impulse);
            if (k > 87)
                m->impact[2].excite(direction[2], .0045f * speed * ease((k - 87.f) / 16.f));
        }
        const float drive = std::pow(speed * .25f, 1.18f) * (.085f * ease((k - 76.f) / 18.f));
        m->impact[3].excite(direction[3], drive);
        // More than 30 time constants of the slowest mode.
        m->impactFrames = int(2.f / m->dt);
    }
    const V railGain = _mm_set1_ps(key.actionGain);
    for (int i = 0; i < 3; ++i) {
        const V impulse = _mm_mul_ps(_mm_set1_ps(kick), key.action[i]);
        auto &railVelocity = m->actionModes[i].v;
        railVelocity = _mm_add_ps(railVelocity, _mm_mul_ps(impulse, railGain));
    }
    const float flex = key.flex * std::pow(speed, key.flexExponent);
    const float tail = key.tail * std::pow(speed, key.tailExponent);
    const V frameGain = _mm_set1_ps(key.frameGain);
    for (int i = 0; i < 8; ++i) {
        const V impulse = _mm_mul_ps(key.frame[i], _mm_set1_ps(i < 6 ? flex : tail));
        auto &xFrame = m->frame[i].x;
        xFrame = _mm_add_ps(xFrame, _mm_mul_ps(impulse, frameGain));
    }
    m->noise = std::min(.08f, m->noise + .0032f * speed * (1.f + 1.25f * unit((speed - 2.f) / 2.5f)));
    m->knock = std::min(.08f, m->knock + .0039f * speed);
}
void Piano::noteOff(int k) {
    if (k < 21 || k > 108)
        return;
    auto &key = m->strings->dampers[k - 21];
    if (key.held) {
        float support = key.latched || key.alwaysOpen ? 1.f : m->railDepth;
        m->bed.arm(k);
        float pulse = m->releaseStrength[k - 21] * (1 - .43f * support);
        m->returnKick = std::min(.012f, m->returnKick + pulse);
        key.held = false;
    }
}
void Piano::stopCourse(int midi) {
    if (midi < 21 || midi > 108)
        return;
    const int index = midi - 21;
    m->strings->stopCourse(index);
    m->bed.cancel(midi);
    m->returns.cancel(midi);
    m->receiver[index].remaining = 0;
    m->releaseStrength[index] = 0;
    for (auto &p : m->sympathetic[index])
        p.x = p.v = _mm_setzero_ps();
}
void Piano::control(int cc, int value) {
    float u = unit(value / 127.f);
    if (cc == 64)
        m->pedal = u;
    if (cc == 66) {
        if ((u >= .5f) != (m->sost >= .5f))
            for (auto &key : m->strings->dampers)
                key.latched = u >= .5f && key.held;
        m->sost = u;
    }
    if (cc == 67)
        m->soft = u;
    if (cc == 123)
        for (auto &key : m->strings->dampers)
            key.held = false;
    if (cc == 120)
        m->reset();
    if (cc == 121) {
        control(64, 0);
        control(66, 0);
        control(67, 0);
    }
}
void Piano::render(float *out, int frames) {
    unsigned csr = _mm_getcsr();
    _mm_setcsr(csr | 0x8040u); // flush denormals locally
    while (frames > 0) {
        int n = std::min(frames, quantum);
        m->block(out, n);
        out += n * 2;
        frames -= n;
    }
    _mm_setcsr(csr);
}
} // namespace piano
