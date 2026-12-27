// R38e isolated experiment. A uses the original damped rotation about
// each constant-load equilibrium. Keep the radiation taps before L and d.
// All oscillator state belongs to one Key. The precision path is static.
namespace transport {
enum class Memory { full, force, step, release };
static constexpr Memory mode = Memory::R38_MODE;
static constexpr auto material = R38_HISTORY ? coupled::Model::corrected : coupled::Model::secant;
static constexpr bool fullTail = mode == Memory::full || mode == Memory::force;

struct Estimate {
    double position{}, response{};
};

// x = omega q, v = q'. b is omega q_eq per newton, prior to hammer shift.
struct Axis {
    double c{}, s{}, b{}, p{}, x{}, v{};
    double xp{}, vp{}, x0{}, v0{}, gx{}, gv{}, load{}, output{};
    void init(double cosine, double sine, double impulse, double projection) {
        c = cosine;
        s = sine;
        if (s || c)
            b = impulse / std::atan2(s, c);
        p = projection;
    }
    void predict(double weight) {
        load = weight * b;
        output = weight * p;
        x0 = c * x + s * v;
        v0 = c * v - s * x;
    }
    void response(Estimate &est, double d, double leakX = 0, double leakV = 0,
                  double leakGX = 0, double leakGV = 0) {
        xp = d * (x0 - leakX);
        vp = d * (v0 - leakV);
        gx = ((1. - c) + (1. - d) * c) * load + d * leakGX;
        gv = d * (s * load - leakGV);
        est.position += output * xp;
        est.response += output * gx;
    }
    void move(double force, double &position, double &tapX, double &tapV) {
        x = xp + gx * force;
        v = vp + gv * force;
        // M stores the rounded physical state before observing it or
        // passing it to the next time step. No independent correction.
        if constexpr (mode == Memory::step) {
            x = double(float(x));
            v = double(float(v));
        }
        position += x * output;
        tapX += x0 + (1. - c) * load * force;
        tapV += v0 + s * load * force;
    }
};

struct Partial {
    Axis normal[3]{}, side{};
    double loss{};
    float foot{};

    void init(const Group &z, int lane, int strings) {
        auto get = [lane](V a) { return simd::get(a, lane); };
        for (int j = 0; j < strings; ++j)
            normal[j].init(get(z.c[j]), get(z.s[j]), get(z.impulse), get(z.shape));
        side.init(get(z.hc), get(z.hs), get(z.impulse), get(z.hProjection));
        loss = get(z.commonLoss);
        foot = get(z.felt);
    }
    template<int S> void prepare(const float *w, double d, double slide, Estimate &est) {
        double a = 0, b = 0, ex = 0, ev = 0;
        for (int j = 0; j < S; ++j) {
            Axis &m = normal[j];
            m.predict(w[j]);
            a += m.x0;
            b += m.v0;
            ex += m.c * m.load;
            ev += m.s * m.load;
        }
        for (int j = 0; j < S; ++j)
            normal[j].response(est, d, loss*a, loss*b, loss*ex, loss*ev);
        side.predict(1);
        side.response(est, slide);
    }
};
} // namespace transport
