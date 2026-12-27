// R53c. Methods inserted into the frozen course, used only in research builds.
struct Shape {
    double g{}, massTimesG{};
};
std::array<Shape, 96> impedance{};
int coupled{}, slice{};
double reactionK{}, pointRatio{};

void configurePort(int n, float fn, float beta, float modalMass, float shapeOverW, float bridgeLoss) {
    const double taper = 1. - ease((fn - 700.f) / 400.f);
    if (taper <= 0. || strength == 0. || !connected)
        return;
    const double mass = (1. - double(beta)) * modalMass;
    const double alpha = std::sqrt(strength) * taper;
    // With velocity mobility Y the mean weak-loading amplitude decay is
    // S m g^2 Re(Y)/2. In the calibrated variant match the original rate.
    const double magnitude =
        calibrated ? std::sqrt(2. * bridgeLoss / (strings * mass * .0013)) : 4. * fn / n;
    const double factor = (n % 2 == 1 ? alpha : -alpha) * magnitude;
    if (!std::isfinite(factor))
        throw std::domain_error("Invalid modal coefficient");
    impedance[n - 1] = {factor, mass * factor};
    reactionK += strings * mass * factor * factor;
    pointRatio += shapeOverW * strings * factor;
    coupled = n;
}
study53::Port reaction() const {
    double total = 0.;
    for (int i = 0; i < coupled; ++i) {
        const auto &z = g[i / lanes];
        double x = 0.;
        for (int j = 0; j < strings; ++j)
            x += simd::get(z.x[j], i % lanes);
        total += impedance[i].massTimesG * x;
    }
    return {midi - 21, total, reactionK};
}
void translate(double delta) {
    for (int i = 0; i < coupled; ++i) {
        auto &z = g[i / lanes];
        const double dx = delta * impedance[i].g;
        for (int j = 0; j < strings; ++j) {
            auto &x = z.x[j];
            simd::set(x, i % lanes, float(double(simd::get(x, i % lanes)) - dx));
        }
    }
    // Keep current compression continuous across a change of string origin.
    // Una corda contact weights always sum to the number of strings.
    if (contact)
        xh = float(double(xh) - pointRatio * delta);
}
