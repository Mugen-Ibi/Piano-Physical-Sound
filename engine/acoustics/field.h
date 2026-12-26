#pragma once
#include "numerics/curves.h"
#include "acoustics/room.h"
#include "acoustics/pickup.h"
#include "acoustics/plate.h"
#include "dsp/modal.h"
#include "atelier/piano.h"
#include <array>

namespace piano::acoustics {
// Pressure contributions for a single frame. Passing these aggregates into
// inlined code avoids another buffer and keeps the exact accumulation order.
struct StringField {
    float left, right, bass, treble, upper, sympathetic, sympatheticBass;
};
struct CaseField {
    float pressure, railSide, frameMid, frameSide;
};
struct StereoPressure {
    float left, right;
};

class Field {
    const float dt;
    std::array<dsp::Pole, 9> board{};
    std::array<physics::Delay, 3> diffuse{};
    std::array<physics::Delay, 4> flexure{};
    std::array<physics::Delay, 2> rim{};
    float rimLow{};
    Pickup pickup;
    physics::Room room;
    Radiation radiation;
    float dcL{}, dcR{}, gain = 1, returnLevel = 1, symLevel = 1, plateLevel = 1;

  public:
    Field(int rate, float step) : dt(step), pickup(rate), room(rate), radiation(plate(rate)) {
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
        constexpr float modes[] = {53,   82,   107,  126,  155,  180,  212,  247,  268,  298,  324,  371,
                                   409,  458,  496,  527,  603,  662,  703,  797,  887,  960,  1030, 1171,
                                   1285, 1437, 1577, 1799, 1970, 2230, 2651, 3057, 3571, 4205, 5320, 6411};
        for (int i = 0; i < 36; ++i) {
            float f = modes[i];
            board[i / 4].tune(i % 4, f, 9 + (.098f + .080f * physics::unit((f - 450) / 450)) * f, 9 + .12f * f, dt);
        }
    }
    void reset(const Params &params) {
        dcL = dcR = 0;
        radiation.reset();
        pickup.reset();
        for (auto &p : board)
            p.x = p.v = _mm_setzero_ps();
        rimLow = 0;
        for (auto &d : rim)
            d.reset();
        room.reset();
        for (auto &d : diffuse)
            d.reset();
        for (auto &d : flexure)
            d.reset();
        gain = params.gain;
        returnLevel = params.room;
        symLevel = params.resonance;
        plateLevel = params.plate;
    }

    ATELIER_FORCE_INLINE StereoPressure project(const StringField &drive, const CaseField &path, const Params &params) {
        const float action = path.pressure;
        float bridge = .5f * (drive.left + drive.right);
        float direct = flexure[1].scatter(flexure[0].scatter(bridge, .57f), -.66f);
        // Project the same short transient onto the body modes.
        float input = direct + action - .5f * drive.upper;
        float body = 0, side = 0;
        for (auto &group : board) {
            const dsp::Vec4 a = group.run(input);
            for (int j = 0; j < 4; ++j) {
                const float p = simd::get(a, j);
                body += p;
                side += j % 2 ? p : -p;
            }
        }
        symLevel += dt * 240 * (params.resonance - symLevel);
        returnLevel += dt * 240 * (params.room - returnLevel);
        float bodyOut = .56f * body + action + symLevel * .32f * drive.sympathetic;
        float mid = direct + bodyOut + path.frameMid;
        float field = diffuse[2].scatter(diffuse[1].scatter(diffuse[0].scatter(mid, .21f), -.58f), .65f);
        float lateral = flexure[3].scatter(flexure[2].scatter(.5f * (drive.left - drive.right), .57f), -.66f);
        float width = 1.11f * lateral + .16f * side + .214f * field + path.frameSide;
        float plateL, plateR;
        radiation.tick(drive.bass + .22f * symLevel * drive.sympatheticBass,
                       drive.treble + .18f * action + .22f * symLevel * (drive.sympathetic - drive.sympatheticBass), plateL, plateR);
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
        const float image = dsp::lowpass(rim[0].tap() - rim[1].tap(), pickup.offAxis, rimLow);
        for (auto &d : rim)
            d.write(path.railSide);
        left += .855f * image;
        right -= .855f * image;
        pickup.project(left, right);
        return {left, right};
    }

    void write(float *out, const StereoPressure &sample, const Params &params) {
        gain += dt * 240 * (params.gain - gain);
        // Preserve the crest of fortissimo chords after adding the two
        // plate paths. Fixed headroom, independent of notes and history.
        constexpr float headroom = .70f;
        *out++ = limit(sample.left * gain * headroom);
        *out++ = limit(sample.right * gain * headroom);
    }
};
} // namespace piano::acoustics
