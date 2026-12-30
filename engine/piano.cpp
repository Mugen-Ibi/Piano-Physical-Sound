#include "atelier/piano.h"
#include "acoustics/field.h"
#include "parameters/controls.h"
#include "physics/action.h"
#include "physics/pedal.h"
#include "physics/receivers.h"
#include "physics/strings.h"
#include "platform/cpu.h"
#include <algorithm>
#include <stdexcept>

namespace piano {
using namespace physics;
constexpr int quantum = BridgeField::frames;
// Check for sleeping receivers every four quanta. An unaligned
// callback then needs at most one extra split per 256 samples.
constexpr int sleepPeriod = 4 * quantum;

struct Piano::Model {
    const bool wide;
    const int sampleRate;
    const float dt;
    Params params;
    Pedals pedals;
    std::unique_ptr<Strings> strings;
    Receivers receivers;
    Action action;
    acoustics::Field field;
    struct Stroke {
        std::uint64_t on{}, off{};
        std::uint32_t count{};
        float speed{}, soft{}, repetitionGap{};
        int releaseVelocity{};
    };
    std::array<Stroke, 88> strokes{};
    std::uint64_t clock{};
    std::uint32_t generation{};

    Model(int rate, bool useWide)
        : wide(useWide), sampleRate(rate), dt(1.f / rate), strings(wide ? makeAVX(rate) : makeSSE(rate)),
          receivers(rate, dt), action(rate, dt), field(rate, dt) {}

    void reset() {
        pedals = {};
        strings->reset();
        receivers.reset();
        action.reset();
        field.reset(params);
        strokes = {};
        clock = 0;
        ++generation;
    }

    void part(float *out, int n, const float *lift, const float *mechanical, bool railActive, bool check) {
        Keybed::Mask events[quantum]{};
        action.bed.collect(events, n);
        float l[quantum]{}, r[quantum]{}, sym[quantum]{}, symBass[quantum]{};
        float bass[quantum]{}, longBridge[quantum]{};
        strings->block(l, r, n, lift, bass, longBridge);
        action.returns.collect(strings->dampers, lift, n);
        auto &bridge = strings->bridge;
        // Strings and case took copies of the initial finger positions.
        // Receivers commit them once, even after a voice goes quiet.
        receivers.block(bridge, strings->dampers, lift, n, railActive, wide, sym, symBass, check);
        for (int i = 0; i < n; ++i) {
            const auto path = action.next(mechanical[i], events[i], i);
            const acoustics::StringField drive{l[i], r[i], bass[i], longBridge[i], bridge.upper[i], sym[i], symBass[i]};
            auto z = field.project(drive, {path.pressure, path.railSide, path.caseMid, path.caseSide}, params);
            action.addNearField(z.left, z.right);
            field.write(out + 2 * i, z, params);
        }
    }

    void block(float *out, int n) {
        float lift[quantum], mechanical[quantum];
        const bool active = pedals.advance(n, dt, lift, mechanical);
        // Retire only at fixed instants. A raised rail precludes retirement,
        // so a sustained chord can keep all its voices on full SIMD blocks.
        const int cut = sleepPeriod - int(clock % sleepPeriod);
        if (cut < n && lift[cut] == 0) {
            auto raised = [](float h) { return h != 0; };
            part(out, cut, lift, mechanical, active && std::any_of(lift, lift + cut, raised), false);
            part(out + 2 * cut, n - cut, lift + cut, mechanical + cut,
                 active && std::any_of(lift + cut, lift + n, raised), true);
        } else {
            part(out, n, lift, mechanical, active, cut == sleepPeriod);
        }
        clock += n;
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
        replacement->strings->observing = m->strings->observing;
        replacement->generation = m->generation;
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
    d.sustain = m->pedals.pedal;
    d.rail = m->pedals.railDepth;
    d.sostenuto = m->pedals.sost;
    d.soft = m->pedals.soft;
    return d;
}
void Piano::inspect(Mechanism &out) const noexcept {
    out.frame = m->clock;
    out.generation = m->generation;
    out.sustain = m->pedals.pedal;
    out.soft = m->pedals.soft;
    out.sostenuto = m->pedals.sost;
    out.rail = m->pedals.railDepth;
    const float railLift = m->pedals.clearance();
    for (int i = 0; i < 88; ++i) {
        const auto &stroke = m->strokes[i];
        const auto &damper = m->strings->dampers[i];
        auto &course = out.courses[i];
        course.held = damper.held;
        course.latched = damper.latched && !damper.alwaysOpen;
        course.undamped = damper.alwaysOpen;
        course.wires = wireCount(i + 21);
        // Receiver travel continues after the active voice goes quiet.
        // Sample without advancing a second time.
        float remaining = m->receivers.receiver[i].remaining;
        course.lift = std::max(railLift, damperHeight(remaining, 0, damper.raised()));
        // Both quadratures of all eight passive modes, even on unstruck courses.
        dsp::Vec4 energy = _mm_setzero_ps();
        for (const auto &p : m->receivers.sympathetic[i])
            energy = _mm_add_ps(energy, _mm_add_ps(_mm_mul_ps(p.x, p.x), _mm_mul_ps(p.v, p.v)));
        const float radius = std::sqrt(dsp::sum4(energy));
        // Exclude the residual below the receiver sleep floor. See tests/receiver_motion.md.
        course.sympathetic = radius > 3.e-12f ? radius / (.002f + radius) : 0.f;
        course.strike = stroke.count;
        course.speed = stroke.speed;
        course.attackSoft = stroke.soft;
        course.elapsed = stroke.count ? float(m->clock - stroke.on) * m->dt : -1.f;
        course.released = stroke.count && !damper.held ? float(m->clock - stroke.off) * m->dt : -1.f;
        course.releaseVelocity = stroke.releaseVelocity;
        course.returnDelay = returnDelay(stroke.releaseVelocity);
        course.repetitionGap = stroke.repetitionGap;
        course.landing = damper.seat.last;
        course.seatDelay = !damper.held && course.landing.closed > stroke.off
                               ? float(course.landing.closed - stroke.off) * m->dt
                               : -1.f;
    }
    m->strings->inspect(out);
}
bool Piano::inspectUnison(int midi, Unison &out) const noexcept {
    out = {};
    if (midi < 21 || midi > 108 || !m->strings->inspectUnison(midi - 21, out))
        return false;
    out.midi = midi;
    out.strike = m->strokes[midi - 21].count;
    return true;
}
void Piano::observeContacts(bool enable) noexcept {
    if (!enable && m->strings->observing)
        m->strings->forgetContacts();
    m->strings->observing = enable;
}
bool Piano::inspectContact(int midi, HammerTrace &out) const noexcept {
    if (midi < 21 || midi > 108 || !m->strings->inspectContact(midi - 21, out))
        return false;
    out.midi = midi;
    out.rate = m->sampleRate;
    out.strike = m->strokes[midi - 21].count;
    return true;
}
void Piano::reset() {
    m->reset();
}
void Piano::alignActionNoise(std::uint64_t frame) noexcept {
    m->action.rng = Action::noiseStateAt(frame);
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
    auto &stroke = m->strokes[k - 21];
    stroke.repetitionGap = stroke.count && !m->strings->dampers[k - 21].held
                               ? float(m->clock - stroke.off) * m->dt
                               : 0.f;
    float speed = m->strings->strike(k - 21, velocity, m->pedals.soft, m->params.brightness);
    stroke.on = m->clock;
    stroke.speed = speed;
    stroke.soft = m->pedals.soft;
    stroke.releaseVelocity = 0;
    ++stroke.count;
    m->action.strike(k, speed);
    m->receivers.arm(k - 21, speed);
}
void Piano::noteOff(int k) {
    releaseKey(k, 0);
}
void Piano::releaseKey(int k, int releaseVelocity) {
    if (k < 21 || k > 108)
        return;
    auto &key = m->strings->dampers[k - 21];
    if (key.held) {
        auto &stroke = m->strokes[k - 21];
        stroke.off = m->clock;
        stroke.releaseVelocity = releaseVelocity > 0 && releaseVelocity <= 127 ? releaseVelocity : 0;
        const float delay = returnDelay(stroke.releaseVelocity);
        if (delay > 0 && !key.alwaysOpen)
            key.finger.guide(delay, m->receivers.receiver[k - 21].step, m->dt);
        float support = key.latched || key.alwaysOpen ? 1.f : m->pedals.railDepth;
        m->action.release(k, support, delay);
        key.release(m->clock);
    }
}
void Piano::stopCourse(int midi) {
    if (midi < 21 || midi > 108)
        return;
    const int index = midi - 21;
    m->strings->stopCourse(index);
    m->action.stop(midi);
    m->receivers.stop(index);
    m->strokes[index] = {};
}
void Piano::control(int cc, int value) {
    float u = unit(value / 127.f);
    if (cc == 64)
        m->pedals.pedal = u;
    if (cc == 66)
        m->pedals.sostenuto(u, m->strings->dampers);
    if (cc == 67)
        m->pedals.soft = u;
    if (cc == 123)
        for (int i = 0; i < 88; ++i) {
            auto &key = m->strings->dampers[i];
            if (key.held) {
                m->strokes[i].off = m->clock;
                key.release(m->clock);
            }
        }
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
        const int n = std::min(frames, quantum);
        m->block(out, n);
        out += n * 2;
        frames -= n;
    }
    _mm_setcsr(csr);
}
} // namespace piano
