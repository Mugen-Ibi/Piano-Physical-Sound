// Insert inside piano::physics after Contact. Both coefficients multiply F.
struct Hold59 { double x, v; };
inline Hold59 hold59(double w, double a, double impulse) {
    // Average exp((-a + i*w)*s), 0 <= s <= 1. Inputs w = omega*dt, a = loss*dt.
    if (w == 0 && a == 0) return {0, impulse};
    const double r = std::exp(-a), h = std::sin(.5*w), y = r*std::sin(w);
    const double d = -std::expm1(-a) + 2*r*h*h, b = impulse/(a*a + w*w);
    return {b*(w*d - a*y), b*(a*d + w*y)};
}

struct Felt59 {
    double k, p, eta, limit; // limit in mm. Beyond it U continues linearly.
    explicit Felt59(const Contact &c)
        : k(c.stiffnessN), p(c.power), eta(c.hysteresis), limit(std::pow(950./k, 1./p)) {}
    double spring(double mm) const {
        return mm <= 0 ? 0 : mm >= limit ? 950 : k*std::pow(mm,p);
    }
    double potential(double m) const {
        const double u = std::clamp(1000*m, 0., limit);
        return .001*(spring(u)*u/(p+1) + 950*std::max(0.,1000*m-limit));
    }
    double secant(double x, double y) const {
        // Integral of the spring over the positive interval, divided by full travel.
        const double lo = 1000*std::min(x,y), hi = 1000*std::max(x,y);
        if (hi <= 0) return 0;
        if (lo >= limit) return 950;
        if (lo == hi) return spring(hi);
        const double a = std::max(0.,lo), b = std::min(limit,hi);
        const double part = a == 0 ? 1. : -std::expm1((p+1)*std::log1p((a-b)/b));
        return (spring(b)*b*part/(p+1) + 950*std::max(0.,hi-limit))/(hi-lo);
    }
    template<bool dg> double load(double x, double y, double dt) const {
        const double elastic = dg ? secant(x,y) : spring(500*(x+y));
        return std::min(950., elastic*std::clamp(1+eta*(y-x)/dt,.18,1.9));
    }
};

template<bool dg> inline double solve59(const Contact &c) {
    const double x = c.compression, free = c.freeCompression;
    // Offline only. Do not let a failed solve turn into a saturated strike.
    if (!(std::isfinite(x) && std::isfinite(free) &&
          std::isfinite(c.compliance) && c.compliance > 0 &&
          std::isfinite(c.dt) && c.dt > 0 &&
          std::isfinite(c.stiffnessN) && c.stiffnessN > 0 &&
          std::isfinite(c.power) && c.power > 0 &&
          std::isfinite(c.hysteresis) && c.hysteresis >= 0))
        return std::numeric_limits<double>::quiet_NaN();
    if (std::max(x,free) <= 0) return 0;
    const Felt59 law(c);
    double lo = 0, hi = law.load<dg>(x,free,c.dt);
    if (hi == 0) return 0;
    for (int i=0; i<48; ++i) {
        const double f = .5*(lo+hi);
        if (f < law.load<dg>(x,free-c.compliance*f,c.dt)) lo=f;
        else hi=f;
    }
    return .5*(lo+hi);
}
